#!/usr/bin/env python3
"""Verify WPA2-Enterprise PEAP and guest isolation in the office VLAN pilot."""

import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import pwd
import re
from secrets import token_hex
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
import time

from check_segmentation import OFFICE, STAFF_IP, SERVER_IP, WAN_IP, configure_policy, pilot_topology, ping
from libs.connectivity import connected_bssid, run_command
from libs.custom_edit import _record_wifi_association, build_network


RADIUS_IP = '192.168.30.20'
RADIUS_NAME = 'radius.office.test'


def radius_config(work, source, password, secret, ap_ips):
    config = work / 'radius'
    shutil.copytree(source, config, symlinks=True)
    for name in ('mods-enabled', 'sites-enabled'):
        directory = config / name
        shutil.rmtree(directory)
        directory.mkdir()
    (config / 'clients.conf').write_text(
        ''.join(f'client {name} {{\n ipaddr = {ip}\n secret = {secret}\n}}\n'
                for name, ip in ap_ips.items()))
    (config / 'users-pilot').write_text(f'staff Cleartext-Password := "{password}"\n')
    key, ca = config / 'pilot.key', config / 'pilot.pem'
    run_command(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                 '-days', '1', '-sha256', '-subj', f'/CN={RADIUS_NAME}',
                 '-addext', f'subjectAltName=DNS:{RADIUS_NAME}',
                 '-addext', 'extendedKeyUsage=serverAuth',
                 '-keyout', str(key), '-out', str(ca)], 15)
    modules = config / 'mods-enabled'
    (modules / 'files').write_text(f'files {{\n filename = "{config / "users-pilot"}"\n}}\n')
    (modules / 'mschap').symlink_to('../mods-available/mschap')
    (modules / 'eap').write_text(f'''eap {{
    default_eap_type = peap
    tls-config pilot {{
        private_key_file = "{key}"
        certificate_file = "{ca}"
        ca_file = "{ca}"
    }}
    peap {{
        tls = pilot
        default_eap_type = mschapv2
        virtual_server = pilot-inner
    }}
    mschapv2 {{
    }}
}}
''')
    (config / 'sites-enabled' / 'pilot').write_text(f'''server pilot {{
    listen {{
        type = auth
        ipaddr = {RADIUS_IP}
        port = 1812
    }}
    authorize {{
        eap
    }}
    authenticate {{
        eap
    }}
}}
server pilot-inner {{
    authorize {{
        files
        mschap
        eap
    }}
    authenticate {{
        Auth-Type MS-CHAP {{
            mschap
        }}
        eap
    }}
}}
''')
    account = pwd.getpwnam('freerad')
    work.chmod(0o750)
    shutil.chown(work, group=account.pw_gid)
    for path in (config, *config.rglob('*')):
        if not path.is_symlink():
            shutil.chown(path, user=account.pw_uid, group=account.pw_gid)
    return config, ca


def start_process(stack, node, command, log):
    stream = stack.enter_context(log.open('w'))
    process = stack.enter_context(node.popen(command, stdout=stream, stderr=subprocess.STDOUT))
    stack.callback(process.terminate)
    return process


def wait_for(process, log, ready, description, seconds=20):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        if ready():
            return
        time.sleep(0.25)
    raise RuntimeError(f'{description} failed:\n{log.read_text(errors="replace")[-1800:]}')


def configure_ap(net, name, ap_ip, secret, work, stack):
    s1, ap = net.get('s1', name)
    radio = ap.wintfs[0].name
    uplink = ap.connectionsTo(s1)[0][0].name
    management = f'{name}-radius'
    run_command(['ovs-vsctl', '--timeout=3',
                 '--', 'set', 'Port', uplink, 'vlan_mode=trunk', 'trunks=10,30',
                 '--', '--may-exist', 'add-port', name, radio,
                 '--', 'set', 'Port', radio, 'vlan_mode=access', 'tag=10',
                 '--', 'add-port', name, management,
                 '--', 'set', 'Interface', management, 'type=internal',
                 '--', 'set', 'Port', management, 'vlan_mode=access', 'tag=30'], 4)
    run_command(['ip', 'addr', 'add', f'{ap_ip}/24', 'dev', management, 'noprefixroute'], 3)
    run_command(['sysctl', '-w', f'net.ipv4.conf.{management}.arp_ignore=1',
                 f'net.ipv4.conf.{management}.rp_filter=2'], 3)
    run_command(['ip', 'link', 'set', management, 'up'], 3)
    # Both emulated APs share the host namespace. Select each AP's VLAN 30
    # interface using the source address hostapd binds to.
    table = str(31000 + int(name[2:]))
    route = [f'{RADIUS_IP}/32', 'dev', management, 'src', ap_ip, 'table', table]
    rule = ['from', f'{ap_ip}/32', 'to', f'{RADIUS_IP}/32', 'lookup', table]
    run_command(['ip', 'route', 'add', *route], 3)
    stack.callback(run_command, ['ip', 'route', 'del', *route], 3)
    run_command(['ip', 'rule', 'add', *rule], 3)
    stack.callback(run_command, ['ip', 'rule', 'del', *rule], 3)
    selected = run_command(['ip', 'route', 'get', RADIUS_IP, 'from', ap_ip], 3)
    if not re.search(rf'\bdev {re.escape(management)}\b', selected):
        raise RuntimeError(f'{name} RADIUS traffic did not select {management}: {selected.strip()}')

    # Replace only the open hostapd instance created for this emulated AP.
    pid_file = work / f'initial-{name}.pid'
    pid = int(pid_file.read_text().strip())
    cmdline = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
    config_name = f'mn{os.getpid()}_{radio}.apconf'.encode()
    if pid <= 1 or config_name not in cmdline or not any(
            Path(os.fsdecode(arg)).name == 'hostapd' for arg in cmdline if arg):
        raise RuntimeError(f'PID {pid} does not belong to the initial {radio} hostapd instance')
    os.kill(pid, signal.SIGTERM)
    for _ in range(20):
        if not (Path('/var/run/hostapd') / radio).exists():
            break
        time.sleep(0.1)
    else:
        raise RuntimeError(f'the initial {radio} hostapd instance did not stop')
    path = work / f'{name}-hostapd.conf'
    path.write_text(f'''interface={radio}
driver=nl80211
ssid=Corp-Staff
hw_mode=g
channel={ap.wintfs[0].channel}
ieee8021x=1
wpa=2
wpa_key_mgmt=WPA-EAP
rsn_pairwise=CCMP
own_ip_addr={ap_ip}
radius_client_addr={ap_ip}
auth_server_addr={RADIUS_IP}
auth_server_port=1812
auth_server_shared_secret={secret}
ctrl_interface={work / f"{name}-control"}
''')
    log = work / f'{name}-hostapd.log'
    process = start_process(stack, ap, ['hostapd', str(path)], log)
    wait_for(process, log, lambda: 'AP-ENABLED' in log.read_text(), f'{name} staff AP')


def authenticate(staff, ap, work, ca, password, valid, stack):
    radio = staff.wintfs[0]
    label = f'{staff.name}-{"valid" if valid else "invalid"}'
    control = work / f'wpa-{label}'
    path = work / f'{label}.conf'
    path.write_text(f'''ctrl_interface={control}
network={{
    ssid="Corp-Staff"
    bssid={ap.wintfs[0].mac}
    key_mgmt=WPA-EAP
    proto=RSN
    eap=PEAP
    identity="staff"
    password="{password}"
    phase2="auth=MSCHAPV2"
    ca_cert="{ca}"
    domain_match="{RADIUS_NAME}"
}}
''')
    log = work / f'{label}.log'
    process = start_process(stack, staff, ['wpa_supplicant', '-i', radio.name, '-c', str(path)], log)
    event = 'CTRL-EVENT-CONNECTED' if valid else 'CTRL-EVENT-EAP-FAILURE'
    wait_for(process, log, lambda: event in log.read_text(), f'{label} staff authentication on {ap.name}')
    if not valid and 'CTRL-EVENT-CONNECTED' in log.read_text():
        raise RuntimeError('invalid credentials unexpectedly connected')
    if valid:
        observed = connected_bssid(run_command(['iw', 'dev', radio.name, 'link'], 3, staff))
        if observed != ap.wintfs[0].mac.lower():
            raise RuntimeError(f'{staff.name} authenticated on an unexpected BSSID')
        _record_wifi_association(radio, ap.wintfs[0])
        stack.callback(radio.setDisconnected, ap.wintfs[0])
    print(f'[PASS] {label} staff credentials {"accepted" if valid else "rejected"} on {ap.name}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--radius-config', type=Path, default=Path('/etc/freeradius/3.0'))
    parser.add_argument('--office', action='store_true', help='test all four office APs')
    parser.add_argument('--gui', action='store_true', help='show the topology and pause in the CLI after access checks')
    args = parser.parse_args()
    for tool in ('ovs-vsctl', 'ip', 'iw', 'iptables', 'sysctl', 'ping', 'ss', 'openssl',
                 'freeradius', 'hostapd', 'wpa_supplicant'):
        if not shutil.which(tool):
            parser.error(f'{tool} is required')
    if not (args.radius_config / 'radiusd.conf').is_file():
        parser.error('provide a FreeRADIUS 3.x config directory via --radius-config')

    topology = pilot_topology(office=args.office)
    staff_links = [('sta1', 'ap1', STAFF_IP)]
    guest_links = [('sta2', 'ap3')]
    if args.office:
        staff_links.append(('sta3', 'ap4', '192.168.10.12'))
        guest_links.append(('sta4', 'ap2'))
    ap_ips = {ap: f'192.168.30.{100 + int(ap[2:])}' for _, ap, _ in staff_links}
    topology['hosts'].append({'name': 'h_radius', 'params': {'ip': f'{RADIUS_IP}/24'}})
    topology['links'].append({'type': 'wired', 'node1': 'h_radius', 'node2': 's1'})
    topology['links'] = [link for link in topology['links']
                         if link['type'] != 'wifi' or link['node2'] not in ap_ips]
    password, secret = token_hex(16), token_hex(24)
    with TemporaryDirectory(prefix='office-enterprise-') as tmp, ExitStack() as stack:
        work = Path(tmp)
        config, ca = radius_config(work, args.radius_config, password, secret, ap_ips)
        for ap in topology['accessPoints']:
            if ap['name'] in ap_ips:
                ap['params']['hostapd_flags'] = f'-P {work / ("initial-" + ap["name"] + ".pid")}'
        net = build_network(topology, validate=False)
        stack.callback(net.stop)
        radius = net.get('h_radius')
        configure_policy(net, radius)
        command = ['freeradius', '-d', str(config)]
        run_command(command + ['-XC'], 15, radius)
        log = work / 'radius.log'
        server = start_process(stack, radius, command + ['-f', '-l', 'stdout'], log)
        wait_for(server, log, lambda: bool(run_command(
            ['ss', '-Hlun', 'sport', '=', ':1812'], 2, radius).strip()), 'FreeRADIUS')
        for name, ip in ap_ips.items():
            configure_ap(net, name, ip, secret, work, stack)
        if args.gui:
            from libs.custom_gui import WifiGUI, read_layout

            layout = read_layout(OFFICE)
            layout['devices'] = {
                node['name']: (kind, tuple(map(float, node['params']['position'].split(','))))
                for group, kind in (('accessPoints', 'ap'), ('stations', 'sta'),
                                    ('hosts', 'host'), ('switches', 'switch'))
                for node in topology[group] if node['params'].get('position')
            }
            layout['devices'].update(h_radius=('host', (40, 8.2, 0)), hwan=('host', (55, 5, 0)))
            viewer = WifiGUI(net, title='Office Wi-Fi | WPA2-Enterprise and VLANs',
                             allow_move=False, exit_on_close=False)
            viewer.load_layout(layout)
            stack.callback(viewer.stop)
            viewer.start()
        with ExitStack() as staff_session:
            for sta, ap, _ in staff_links:
                staff = net.get(sta)
                authenticate(staff, net.get(ap), work, ca, password, valid=True, stack=staff_session)
                ping(staff, SERVER_IP, allowed=True)
            for sta, ap in guest_links:
                guest = net.get(sta)
                ping(guest, WAN_IP, allowed=True)
                radio = guest.wintfs[0].name
                observed = connected_bssid(run_command(['iw', 'dev', radio, 'link'], 3, guest))
                if observed != net.get(ap).wintfs[0].mac.lower():
                    raise RuntimeError(f'{sta} did not join its assigned AP {ap}')
                _record_wifi_association(guest.wintfs[0], net.get(ap).wintfs[0])
                for _, _, ip in staff_links:
                    ping(guest, ip, allowed=False)
                ping(guest, SERVER_IP, allowed=False)
            if args.gui:
                from mn_wifi.cli import CLI

                print('Inspect the authenticated network. Type exit to run the invalid-password checks.')
                CLI(net)
        for sta, ap, _ in staff_links:
            with ExitStack() as rejection:
                authenticate(net.get(sta), net.get(ap), work, ca, token_hex(16),
                             valid=False, stack=rejection)


if __name__ == '__main__':
    main()
