#!/usr/bin/env python3
"""Verify WPA2-Enterprise PEAP, DHCP, and VLAN isolation in the office VLAN pilot."""

import argparse
from contextlib import ExitStack
import ipaddress
import json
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

from check_segmentation import OFFICE, SERVER_IP, WAN_IP, configure_policy, pilot_topology, ping
from libs.connectivity import connected_bssid, run_command
from libs.custom_edit import _record_wifi_association, build_network


RADIUS_IP = '192.168.30.20'
RADIUS_NAME = 'radius.office.test'
ADMIN_AP = 'ap5'
ADMIN_STATION = 'sta5'
ADMIN_IDENTITY = 'admin@example.test'
SWITCH_IP = '192.168.50.110'
CLIENT_VLANS = (10, 20, 40)


def radius_config(work, source, password, secret, ap_ips, admin_password, demo_email_account=False):
    config = work / 'radius'
    shutil.copytree(source, config, symlinks=True)
    for name in ('mods-enabled', 'sites-enabled'):
        directory = config / name
        shutil.rmtree(directory)
        directory.mkdir()
    (config / 'clients.conf').write_text(
        ''.join(f'client {name} {{\n ipaddr = {ip}\n secret = {secret}\n}}\n'
                for name, ip in ap_ips.items()))
    users = f'staff Cleartext-Password := "{password}"\n'
    users += f'{ADMIN_IDENTITY} Cleartext-Password := "{admin_password}"\n'
    if demo_email_account:
        users += 'alice@example.test Cleartext-Password := "Demo-Wifi-42"\n'
    (config / 'users-pilot').write_text(users)
    key, ca = config / 'pilot.key', config / 'pilot.pem'
    run_command(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                 '-days', '1', '-sha256', '-subj', f'/CN={RADIUS_NAME}',
                 '-addext', f'subjectAltName=DNS:{RADIUS_NAME}',
                 '-addext', 'extendedKeyUsage=serverAuth',
                 '-keyout', str(key), '-out', str(ca)], 15)
    modules = config / 'mods-enabled'
    (modules / 'files').write_text(f'files {{\n filename = "{config / "users-pilot"}"\n}}\n')
    # The stock always module defines the reject action used by pilot-inner.
    (modules / 'always').symlink_to('../mods-available/always')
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
        if (&outer.request:Called-Station-Id =~ /:Corp-Admin$/) {{
            if (&User-Name != "{ADMIN_IDENTITY}") {{
                reject
            }}
        }}
        elsif (&outer.request:Called-Station-Id =~ /:Corp-Staff$/) {{
            if (&User-Name == "{ADMIN_IDENTITY}") {{
                reject
            }}
        }}
        else {{
            reject
        }}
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


def wait_for(process, log, ready, description, seconds=20, related_logs=()):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        if ready():
            return
        time.sleep(0.25)
    excerpts = []
    for path in (log, *related_logs):
        contents = path.read_text(errors='replace')[-1800:].strip()
        if contents:
            excerpts.append(f'{path.name}:\n{contents}')
    details = '\n\n'.join(excerpts)
    raise RuntimeError(f'{description} failed:\n{details}')


def ovs_port(bridge, interface, vlan, internal=False):
    command = ['ovs-vsctl', '--timeout=3', '--', '--may-exist', 'add-port', bridge, interface]
    if internal:
        command += ['--', 'set', 'Interface', interface, 'type=internal']
    command += ['--', 'set', 'Port', interface, 'vlan_mode=access', f'tag={vlan}']
    run_command(command, 4)


def configure_management(bridge, address, stack, radius_client=False):
    interface = f'{bridge}-mgmt'
    ovs_port(bridge, interface, 50, internal=True)
    run_command(['ip', 'addr', 'add', f'{address}/24', 'dev', interface, 'noprefixroute'], 3)
    run_command(['sysctl', '-w', f'net.ipv4.conf.{interface}.arp_ignore=1',
                 f'net.ipv4.conf.{interface}.rp_filter=2'], 3)
    run_command(['ip', 'link', 'set', interface, 'up'], 3)

    # The AP and switch OVS bridges share the host namespace. Pin replies
    # to the VLAN 50 port that owns the management source address.
    table = str(31000 + int(address.rsplit('.', 1)[1]))
    destinations = ['192.168.40.0/24']
    if radius_client:
        destinations.append(f'{RADIUS_IP}/32')
    for destination in destinations:
        route = [destination, 'via', '192.168.50.1', 'dev', interface,
                 'onlink', 'src', address, 'table', table]
        rule = ['from', f'{address}/32', 'to', destination, 'lookup', table]
        run_command(['ip', 'route', 'add', *route], 3)
        stack.callback(run_command, ['ip', 'route', 'del', *route], 3)
        run_command(['ip', 'rule', 'add', *rule], 3)
        stack.callback(run_command, ['ip', 'rule', 'del', *rule], 3)


def configure_ap(net, name, ap_ip, secret, work, stack):
    ap = net.get(name)
    radio = ap.wintfs[0].name
    ssid, vlan = ('Corp-Admin', 40) if name == ADMIN_AP else ('Corp-Staff', 10)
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
    auth = f"""ieee8021x=1
wpa=2
wpa_key_mgmt=WPA-EAP
rsn_pairwise=CCMP
own_ip_addr={ap_ip}
radius_client_addr={ap_ip}
auth_server_addr={RADIUS_IP}
auth_server_port=1812
auth_server_shared_secret={secret}
"""
    control = work / f'{name}-control'
    config = f"""interface={radio}
driver=nl80211
ssid={ssid}
hw_mode=g
channel={ap.wintfs[0].channel}
ctrl_interface={control}
{auth}"""
    path.write_text(config)
    log = work / f'{name}-hostapd.log'
    process = start_process(stack, ap, ['hostapd', str(path)], log)
    wait_for(process, log, lambda: (control / radio).is_socket()
             and f'{radio}: AP-ENABLED' in log.read_text(), f'{name} enterprise AP')
    ovs_port(name, radio, vlan)


def authenticate(staff, ap, work, ca, password, valid, stack, *,
                 admin_network=False, identity='staff'):
    ssid = 'Corp-Admin' if admin_network else 'Corp-Staff'
    ap_interface = ap.wintfs[0].name
    # Read the BSSID after hostapd has configured the live interfaces.
    bssid = Path(f'/sys/class/net/{ap_interface}/address').read_text().strip().lower()
    radio = staff.wintfs[0]
    run_command(['ip', 'link', 'set', 'dev', radio.name, 'up'], 3, staff)
    label = f'{staff.name}-{"valid" if valid else "invalid"}'
    control = work / f'wpa-{label}'
    path = work / f'{label}.conf'
    path.write_text(f'''ctrl_interface={control}
network={{
    ssid="{ssid}"
    bssid={bssid}
    key_mgmt=WPA-EAP
    proto=RSN
    eap=PEAP
    identity="{identity}"
    password="{password}"
    phase2="auth=MSCHAPV2"
    ca_cert="{ca}"
    domain_match="{RADIUS_NAME}"
}}
''')
    log = work / f'{label}.log'
    process = start_process(stack, staff, ['wpa_supplicant', '-i', radio.name, '-c', str(path)], log)
    event = 'CTRL-EVENT-CONNECTED' if valid else 'CTRL-EVENT-EAP-FAILURE'
    try:
        wait_for(process, log, lambda: event in log.read_text(),
                 f'{label} authentication on {ssid} ({ap.name})',
                 related_logs=(work / f'{ap.name}-hostapd.log', work / 'radius.log'))
    except RuntimeError as exc:
        try:
            scan = run_command(['iw', 'dev', radio.name, 'scan', 'dump'], 3, staff)
            bss_list = [line.strip() for line in scan.splitlines()
                        if line.startswith('BSS ') or line.lstrip().startswith('SSID:')]
            summary = '\n'.join(bss_list) or '(no BSS entries in the station scan cache)'
        except (OSError, RuntimeError, TimeoutError) as scan_error:
            summary = str(scan_error)
        raise RuntimeError(f'{exc}\n\n{radio.name} expected {ssid} at {bssid}. '
                           f'Station scan cache:\n{summary}') from None
    if not valid and 'CTRL-EVENT-CONNECTED' in log.read_text():
        raise RuntimeError('invalid credentials unexpectedly connected')
    if valid:
        observed = connected_bssid(run_command(['iw', 'dev', radio.name, 'link'], 3, staff))
        if observed != bssid.lower():
            raise RuntimeError(f'{staff.name} authenticated on an unexpected BSSID')
        ap.wintfs[0].mac = bssid
        _record_wifi_association(radio, ap.wintfs[0])
        stack.callback(radio.setDisconnected, ap.wintfs[0])
    print(f'[PASS] {label} {ssid} credentials {"accepted" if valid else "rejected"} on {ap.name}')


def start_dhcp(router, work, stack):
    command = ['dnsmasq', '--conf-file=/dev/null', '--keep-in-foreground', '--port=0',
               '--bind-interfaces', '--dhcp-authoritative', '--dhcp-leasefile=' + str(work / 'leases'),
               '--dhcp-option=option:dns-server', '--log-facility=-']
    for vlan in CLIENT_VLANS:
        subnet = f'192.168.{vlan}'
        command.extend([f'--interface=r1-lan.{vlan}',
                        f'--dhcp-range={subnet}.100,{subnet}.199,255.255.255.0,1h'])
    log = work / 'dhcp.log'
    process = start_process(stack, router, command, log)
    wait_for(process, log, lambda: bool(run_command(
        ['ss', '-Hlun', 'sport', '=', ':67'], 2, router).strip()), 'DHCP server')

    # Client hooks run in each station's namespace. Keep host DNS untouched.
    hook = work / 'station-dhcp'
    hook.write_text("""#!/bin/sh
set -eu
case "$1" in
    deconfig)
        ip -4 addr flush dev "$interface" scope global
        ;;
    bound|renew)
        ip -4 addr replace "$ip/24" dev "$interface"
        ip -4 route replace default via "${router%% *}" dev "$interface"
        echo 'DHCP address and route configured'
        ;;
esac
""")
    hook.chmod(0o755)
    return hook


def acquire_lease(station, vlan, work, hook, stack, leases):
    interface = station.wintfs[0].name
    log = work / f'{station.name}-dhcp.log'
    process = start_process(stack, station, [
        'busybox', 'udhcpc', '-f', '-n', '-i', interface, '-s', str(hook),
        '-x', f'hostname:{station.name}',
    ], log)

    def addresses():
        return json.loads(run_command(['ip', '-j', '-4', 'addr', 'show', 'dev', interface], 2,
                                      station))[0]['addr_info']

    wait_for(process, log, lambda: 'DHCP address and route configured' in log.read_text(),
             f'{station.name} DHCP lease')
    entries = addresses()
    if len(entries) != 1 or entries[0]['prefixlen'] != 24:
        raise RuntimeError(f'{station.name} should have one DHCP address with a /24 prefix')
    address = ipaddress.IPv4Address(entries[0]['local'])
    if (not ipaddress.IPv4Address(f'192.168.{vlan}.100') <= address
            <= ipaddress.IPv4Address(f'192.168.{vlan}.199') or address in leases.values()):
        raise RuntimeError(f'{station.name} got an unexpected or duplicate address {address}')
    gateway = f'192.168.{vlan}.1'
    routes = json.loads(run_command(['ip', '-j', '-4', 'route', 'show', 'default'], 2, station))
    if not any(route.get('gateway') == gateway and route.get('dev') == interface for route in routes):
        raise RuntimeError(f'{station.name} DHCP did not configure gateway {gateway}')
    station.defaultIntf().updateIP()
    leases[station.name] = address
    print(f'[PASS] {station.name} got DHCP {address}/24 via {gateway}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--radius-config', type=Path, default=Path('/etc/freeradius/3.0'))
    parser.add_argument('--office', action='store_true', help='test all four office APs')
    parser.add_argument('--gui', action='store_true', help='show the topology and pause in the CLI after access checks')
    parser.add_argument('--demo-email-account', action='store_true',
                        help='enable the example email login for the simulated staff network')
    parser.add_argument('--extra-staff', type=int, default=0,
                        help='number of additional staff stations to join ap1')
    args = parser.parse_args()
    if not 0 <= args.extra_staff <= (98 if args.office else 99):
        parser.error('--extra-staff exceeds the staff DHCP pool or is negative')
    for tool in ('ovs-vsctl', 'ip', 'iw', 'iptables', 'sysctl', 'ping', 'ss', 'openssl',
                 'freeradius', 'hostapd', 'wpa_supplicant', 'dnsmasq', 'busybox'):
        if not shutil.which(tool):
            parser.error(f'{tool} is required')
    if 'udhcpc' not in run_command(['busybox', '--list'], 3).splitlines():
        parser.error('BusyBox must include the udhcpc applet')
    if not (args.radius_config / 'radiusd.conf').is_file():
        parser.error('provide a FreeRADIUS 3.x config directory via --radius-config')

    topology = pilot_topology(office=args.office)
    staff_links = [('sta1', 'ap1')]
    guest_links = [('sta2', 'ap3')]
    if args.office:
        staff_links.append(('sta3', 'ap4'))
        guest_links.append(('sta4', 'ap2'))
    admin_params = topology['accessPoints'][0]['params'].copy()
    admin_params.update(ssid='Corp-Admin', position='35,12,0', channel='6',
                        dpid='0000000000000006')
    topology['accessPoints'].append({'name': ADMIN_AP, 'params': admin_params})
    topology['start'][ADMIN_AP] = []
    topology['links'].append({'type': 'wired', 'node1': ADMIN_AP, 'node2': 's1'})
    topology['stations'].append({
        'name': ADMIN_STATION, 'params': {'position': '36,13,0', 'wlans': 1},
    })
    for index in range(args.extra_staff):
        name = f'sta{index + 6}'
        position = f'{10 + index % 10 / 4},{16 + index // 10 / 4},0'
        topology['stations'].append({'name': name, 'params': {'position': position, 'wlans': 1}})
        staff_links.append((name, 'ap1'))
    for station in topology['stations']:
        # DHCP uses a stable, unique client MAC even on radios initialized
        # by the simulator without a usable Ethernet address.
        index = int(station['name'][3:])
        station['params'].update(ip=None, mac=f'02:10:00:00:00:{index:02x}')
        station['params'].pop('defaultRoute', None)

    ap_ips = {ap['name']: f'192.168.50.{100 + int(ap["name"][2:])}'
              for ap in topology['accessPoints']}
    radius_clients = {ap: ap_ips[ap] for _, ap in staff_links}
    radius_clients[ADMIN_AP] = ap_ips[ADMIN_AP]
    ap_trunks = {ap: '20,50' for ap in ap_ips}
    ap_trunks.update({ap: '10,50' for ap in radius_clients})
    ap_trunks[ADMIN_AP] = '40,50'
    topology['hosts'].append({'name': 'h_radius', 'params': {
        'ip': f'{RADIUS_IP}/24', 'defaultRoute': 'via 192.168.30.1',
    }})
    topology['links'].append({'type': 'wired', 'node1': 'h_radius', 'node2': 's1'})
    topology['links'] = [link for link in topology['links']
                         if link['type'] != 'wifi' or link['node2'] not in radius_clients]
    password, admin_password, secret = token_hex(16), token_hex(16), token_hex(24)
    with TemporaryDirectory(prefix='office-enterprise-') as tmp, ExitStack() as stack:
        work = Path(tmp)
        config, ca = radius_config(work, args.radius_config, password, secret, radius_clients,
                                   admin_password,
                                   demo_email_account=args.demo_email_account)
        for ap in topology['accessPoints']:
            if ap['name'] in radius_clients:
                ap['params']['hostapd_flags'] = f'-P {work / ("initial-" + ap["name"] + ".pid")}'
        net = build_network(topology, validate=False)
        stack.callback(net.stop)
        radius = net.get('h_radius')
        configure_policy(net, radius, ap_trunks=ap_trunks)
        for name, ip in ap_ips.items():
            configure_management(name, ip, stack, radius_client=name in radius_clients)
            if name not in radius_clients:
                ovs_port(name, net.get(name).wintfs[0].name, 20)
        configure_management('s1', SWITCH_IP, stack)
        hook = start_dhcp(net.get('r1'), work, stack)
        command = ['freeradius', '-d', str(config)]
        run_command(command + ['-XC'], 15, radius)
        log = work / 'radius.log'
        server = start_process(stack, radius, command + ['-f', '-l', 'stdout'], log)
        wait_for(server, log, lambda: bool(run_command(
            ['ss', '-Hlun', 'sport', '=', ':1812'], 2, radius).strip()), 'FreeRADIUS')
        for name, ip in radius_clients.items():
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
        admin = net.get(ADMIN_STATION)
        with ExitStack() as clients:
            leases = {}
            for sta, ap in staff_links:
                staff = net.get(sta)
                authenticate(staff, net.get(ap), work, ca, password, valid=True, stack=clients)
                acquire_lease(staff, 10, work, hook, clients, leases)
                ping(staff, SERVER_IP, allowed=True)
            authenticate(admin, net.get(ADMIN_AP), work, ca, admin_password, valid=True,
                         stack=clients, admin_network=True, identity=ADMIN_IDENTITY)
            acquire_lease(admin, 40, work, hook, clients, leases)
            ping(admin, SWITCH_IP, allowed=True)
            for ip in ap_ips.values():
                ping(admin, ip, allowed=True)
            ping(net.get('sta1'), SWITCH_IP, allowed=False)
            for sta, ap in guest_links:
                guest = net.get(sta)
                acquire_lease(guest, 20, work, hook, clients, leases)
                ping(guest, WAN_IP, allowed=True)
                radio = guest.wintfs[0].name
                observed = connected_bssid(run_command(['iw', 'dev', radio, 'link'], 3, guest))
                if observed != net.get(ap).wintfs[0].mac.lower():
                    raise RuntimeError(f'{sta} did not join its assigned AP {ap}')
                _record_wifi_association(guest.wintfs[0], net.get(ap).wintfs[0])
                protected = [leases[name] for name in ('sta1', ADMIN_STATION)]
                if args.office:
                    protected.append(leases['sta3'])
                for destination in (*protected, SERVER_IP, SWITCH_IP):
                    ping(guest, str(destination), allowed=False)
            if args.gui:
                from mn_wifi.cli import CLI

                print('Inspect the active DHCP leases. Type exit to run the credential rejection checks.')
                CLI(net)
        for sta, ap in staff_links:
            with ExitStack() as rejection:
                authenticate(net.get(sta), net.get(ap), work, ca, token_hex(16),
                             valid=False, stack=rejection)
        with ExitStack() as rejection:
            authenticate(admin, net.get(ADMIN_AP), work, ca, password, valid=False,
                         stack=rejection, admin_network=True)
        with ExitStack() as rejection:
            authenticate(net.get('sta1'), net.get(ADMIN_AP), work, ca, admin_password,
                         valid=False, stack=rejection, identity=ADMIN_IDENTITY)


if __name__ == '__main__':
    main()
