#!/usr/bin/env python3
"""Verify WPA2-Enterprise PEAP, DHCP, and VLAN isolation in the office VLAN pilot."""

import argparse
from contextlib import ExitStack
from dataclasses import dataclass, field
import csv
import ipaddress
import json
import math
import os
from pathlib import Path
import pwd
import random
import re
from secrets import token_hex
import shlex
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from check_segmentation import OFFICE, SERVER_IP, WAN_IP, configure_policy, pilot_topology, ping
from libs.connectivity import connected_bssid, run_command
from libs.custom_edit import _record_wifi_association, build_network
from steering_model import CANDIDATES, choose_ap, load_rules


RADIUS_IP = '192.168.30.20'
RADIUS_NAME = 'radius.office.test'
ADMIN_AP = 'ap5'
STAFF_5GHZ_AP = 'ap6'
ADMIN_STATION = 'sta5'
ADMIN_IDENTITY = 'admin@example.test'
SWITCH_IP = '192.168.50.110'
CLIENT_VLANS = (10, 20, 40)
SHARED_OFFICE_STATIONS = (
    ('sta7', '12,7,0', 'ap2'),
    ('sta8', '25,5,0', 'ap3'),
    ('sta9', '33,10,0', 'ap3'),
    ('sta10', '43,19,0', 'ap4'),
)
EMPLOYEE_PROFILES = {
    'sta1': ('Sales', 'Employee'),
    'sta3': ('HR', 'Employee'),
    'sta6': ('Operations', 'Manager'),
    'sta7': ('Sales', 'Manager'),
    'sta8': ('Operations', 'Employee'),
    'sta9': ('HR', 'Manager'),
    'sta10': ('Sales', 'Employee'),
}


@dataclass(frozen=True)
class OfficeAccount:
    identity: str
    wifi_role: str
    password: str = field(repr=False)
    department: str = '—'
    job_level: str = '—'

def office_accounts(staff_names, demo_email_account=False):
    accounts = {
        name: OfficeAccount(f'{name}@example.test', 'staff', token_hex(16),
                            *EMPLOYEE_PROFILES.get(name, ('Operations', 'Employee')))
        for name in staff_names
    }
    accounts[ADMIN_STATION] = OfficeAccount(ADMIN_IDENTITY, 'admin', token_hex(16))
    if demo_email_account:
        accounts['demo'] = OfficeAccount('alice@example.test', 'staff', 'Demo-Wifi-42', 'Sales', 'Employee')
    return accounts


def radius_users(accounts):
    return ''.join(f'{account.identity} Cleartext-Password := "{account.password}", '
                   f'Tmp-String-0 := "{account.wifi_role}"\n'
                   for account in accounts.values())


def radius_config(work, source, accounts, secret, ap_ips):
    config = work / 'radius'
    shutil.copytree(source, config, symlinks=True)
    for name in ('mods-enabled', 'sites-enabled'):
        directory = config / name
        shutil.rmtree(directory)
        directory.mkdir()
    (config / 'clients.conf').write_text(
        ''.join(f'client {name} {{\n ipaddr = {ip}\n secret = {secret}\n}}\n'
                for name, ip in ap_ips.items()))
    users_file = config / 'users-pilot'
    users_file.touch(mode=0o600, exist_ok=False)
    users_file.write_text(radius_users(accounts))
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
        files
        if (!&control:Tmp-String-0) {{
            reject
        }}
        if (&outer.request:Called-Station-Id =~ /:Corp-Admin$/) {{
            if (&control:Tmp-String-0 != "admin") {{
                reject
            }}
        }}
        elsif (&outer.request:Called-Station-Id =~ /:Corp-Staff$/) {{
            if (&control:Tmp-String-0 != "staff") {{
                reject
            }}
        }}
        else {{
            reject
        }}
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


def add_guest_radios(topology):
    guest_names = {}
    for ap in tuple(topology['accessPoints']):
        if ap['name'] == ADMIN_AP:
            continue
        name = f'{ap["name"]}g'
        params = ap['params'].copy()
        params.update(ssid='Corp-Guest', dpid=f'{0x10 + int(ap["name"][2:]):016x}')
        topology['accessPoints'].append({'name': name, 'params': params, 'band': ap.get('band', '2.4')})
        topology['start'][name] = []
        guest_names[ap['name']] = name
    return guest_names


def prepare_ap(net, name, ap_ip, secret, work, ft_config, assisted=False):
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
wpa_key_mgmt={"WPA-EAP FT-EAP" if ft_config else "WPA-EAP"}
rsn_pairwise=CCMP
own_ip_addr={ap_ip}
radius_client_addr={ap_ip}
auth_server_addr={RADIUS_IP}
auth_server_port=1812
auth_server_shared_secret={secret}
"""
    control = work / f'{name}-control'
    hw_mode = 'a' if name == STAFF_5GHZ_AP else 'g'
    roaming = 'rrm_neighbor_report=1\nbss_transition=1\n' if assisted else ''
    config = f"""interface={radio}
driver=nl80211
ssid={ssid}
hw_mode={hw_mode}
channel={ap.wintfs[0].channel}
ctrl_interface={control}
{auth}{ft_config}{roaming}"""
    path.touch(mode=0o600, exist_ok=False)
    path.write_text(config)
    return ap, radio, vlan, path, control


def start_aps(stack, aps, log):
    node = aps[0][0]
    # FT peers share the emulated AP namespace. A single hostapd instance
    # delivers key-holder messages internally between its AP interfaces.
    process = start_process(stack, node, ['hostapd', *(str(ap[3]) for ap in aps)], log)
    for ap, radio, vlan, _, control in aps:
        wait_for(process, log, lambda: (control / radio).is_socket()
                 and f'{radio}: AP-ENABLED' in log.read_text(), f'{ap.name} enterprise AP')
        ovs_port(ap.name, radio, vlan)


def attach_guest_radios(net, guest_names):
    radios = {}
    for ap, guest in guest_names.items():
        node = net.get(guest)
        radio = node.wintfs[0]
        run_command(['ovs-vsctl', '--timeout=3', '--if-exists', 'del-port', guest, radio.name], 4)
        ovs_port(ap, radio.name, 20)
        radios[ap] = radio
    return radios


def scan_bssids(scan):
    return {bssid.lower() for bssid in re.findall(
        r'^BSS ((?:[0-9a-f]{2}:){5}[0-9a-f]{2})\b', scan, re.MULTILINE | re.IGNORECASE)}


def discover_shared_bss(station, ap, interface, ssid, bssid):
    radio = station.wintfs[0].name
    frequency = str(round(ap.wintfs[0].freq * 1000))
    link = ''
    for _ in range(3):
        try:
            scan = run_command(['iw', 'dev', radio, 'scan', 'freq', frequency, 'ssid', ssid],
                               4, station)
            if bssid in scan_bssids(scan):
                return
            link = ', '.join(sorted(scan_bssids(scan))) or 'no BSSIDs'
        except (RuntimeError, TimeoutError) as exc:
            link = str(exc)
        time.sleep(0.25)
    state = run_command(['iw', 'dev', interface, 'info'], 3, ap)
    raise RuntimeError(f'{station.name} could not discover {ssid} at {bssid} on {frequency} MHz '
                       f'before authentication. Scan returned {link}.\nAP interface:\n{state}')


def join_guest(station, ap, guest_radio=None):
    radio = station.wintfs[0]
    if guest_radio is None:
        return ap.wintfs[0].mac.lower()
    bssid = Path(f'/sys/class/net/{guest_radio.name}/address').read_text().strip().lower()
    freq = str(round(guest_radio.freq * 1000))
    run_command(['ip', 'link', 'set', 'dev', radio.name, 'up'], 3, station)
    discover_shared_bss(station, guest_radio.node, guest_radio.name, 'Corp-Guest', bssid)
    run_command(['iw', 'dev', radio.name, 'connect', '-w', 'Corp-Guest', freq, bssid], 12, station)
    return bssid


def ft_settings(net, names):
    bssids = {name: Path(f'/sys/class/net/{net.get(name).wintfs[0].name}/address')
              .read_text().strip().lower() for name in names}
    key = token_hex(32)
    settings = {}
    for name, own_bssid in bssids.items():
        lines = ['mobility_domain=a1b2', f'nas_identifier={name}',
                 f'r1_key_holder={own_bssid.replace(":", "")}', 'ft_over_ds=0']
        for peer, bssid in bssids.items():
            if peer != name:
                lines.extend((f'r0kh={bssid} {peer} {key}', f'r1kh={bssid} {bssid} {key}'))
        settings[name] = '\n'.join(lines) + '\n'
    return settings


def clear_wifi_association(radio):
    if radio.associatedTo:
        radio.setDisconnected(radio.associatedTo)
    radio.ssid = ''


def authenticate(staff, ap, work, ca, password, valid, stack, *,
                 identity, admin_network=False, ft=False, shared_staff=False):
    ssid = 'Corp-Admin' if admin_network else 'Corp-Staff'
    ap_interface = ap.wintfs[0].name
    # Read the BSSID after hostapd has configured the live interfaces.
    bssid = Path(f'/sys/class/net/{ap_interface}/address').read_text().strip().lower()
    radio = staff.wintfs[0]
    run_command(['ip', 'link', 'set', 'dev', radio.name, 'up'], 3, staff)
    if shared_staff:
        discover_shared_bss(staff, ap, ap_interface, ssid, bssid)
    label = f'{staff.name}-valid' if valid else f'{staff.name}-invalid-{ap.name}'
    control = work / f'wpa-{label}'
    path = work / f'{label}.conf'
    path.touch(mode=0o600, exist_ok=False)
    stack.callback(path.unlink, missing_ok=True)
    path.write_text(f'''ctrl_interface={control}
network={{
    ssid="{ssid}"
    bssid={bssid}
    scan_ssid={int(shared_staff)}
    key_mgmt={"FT-EAP" if ft else "WPA-EAP"}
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
    command = ['wpa_supplicant', '-t', '-i', radio.name, '-c', str(path)]
    if ft:
        command.append('-d')
    process = start_process(stack, staff, command, log)
    event = 'CTRL-EVENT-CONNECTED' if valid else 'CTRL-EVENT-EAP-FAILURE'
    try:
        wait_for(process, log, lambda: event in log.read_text(),
                 f'{label} authentication on {ssid} ({ap.name})',
                 related_logs=tuple(path for path in (work / f'{ap.name}-hostapd.log',
                                    work / 'staff-ft-hostapd.log', work / 'radius.log')
                                    if path.is_file()))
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
        stack.callback(clear_wifi_association, radio)
    print(f'[PASS] {label} {ssid} credentials {"accepted" if valid else "rejected"} on {ap.name}')
    return process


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
    hook.write_text(f'#!{sys.executable}\n' + """import ipaddress
import json
import os
import subprocess
import sys

device = os.environ['interface']
event = sys.argv[1]


def ip_command(*args):
    subprocess.run(['ip', '-4', *args], check=True)


def remove_default():
    ip_command('route', 'flush', 'exact', '0.0.0.0/0', 'dev', device)


if event == 'deconfig':
    remove_default()
    ip_command('addr', 'flush', 'dev', device, 'scope', 'global')
elif event in ('bound', 'renew'):
    lease = ipaddress.IPv4Interface((os.environ['ip'], os.environ['subnet']))
    gateway = ipaddress.IPv4Address(os.environ['router'].split()[0])
    reserved = (lease.network.network_address, lease.network.broadcast_address)
    if lease.ip in reserved:
        raise ValueError(f'DHCP address {lease.ip} is reserved on {lease.network}')
    if gateway not in lease.network or gateway == lease.ip or gateway in reserved:
        raise ValueError(f'DHCP gateway {gateway} is invalid for {lease.network}')
    interfaces = json.loads(subprocess.check_output(
        ['ip', '-j', '-4', 'addr', 'show', 'dev', device, 'scope', 'global']))
    current = [ipaddress.IPv4Interface(f"{item['local']}/{item['prefixlen']}")
               for entry in interfaces for item in entry.get('addr_info', [])]
    stale = [address for address in current if address != lease]
    if stale:
        remove_default()
        for address in stale:
            ip_command('addr', 'del', str(address), 'dev', device)
    if lease not in current:
        ip_command('addr', 'replace', str(lease), 'dev', device)
    ip_command('route', 'replace', 'default', 'via', str(gateway), 'dev', device)
    print(f'DHCP address and route configured: {lease} on {lease.network} via {gateway}')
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


def measure_staff_bands(net, mode):
    from collect_wifi import measure_group, start_server

    stations = net.get('sta1', 'sta6')
    links = [('ap1', 2412), (STAFF_5GHZ_AP, 5180) if mode == 'split' else ('ap1', 2412)]
    ap_radios = {}
    for station, (name, frequency) in zip(stations, links):
        ap = net.get(name)
        radio = ap.wintfs[0]
        ap_radios[radio.mac.lower()] = (ap, radio)
        link = run_command(['iw', 'dev', station.wintfs[0].name, 'link'], 3, station)
        observed = re.search(r'^\s*freq:\s*(\d+)', link, re.MULTILINE)
        if (connected_bssid(link) != radio.mac.lower()
                or not observed or int(observed[1]) != frequency):
            raise RuntimeError(f'{station.name} expected {name} on {frequency} MHz:\n{link}')
        print(f'[PASS] {station.name} uses {name} on {frequency} MHz')
    ports = {'sta1': 5201, 'sta6': 5202}
    with ExitStack() as traffic:
        for port in ports.values():
            start_server(traffic, net.get('h1'), SERVER_IP, port)
        results = measure_group(stations, ap_radios, SERVER_IP, 5,
                                {'tcp_streams_per_client': 1}, ports, sweep=True)
    for row, (name, _) in zip(results, links):
        if row['status'] != 'ok' or row.get('ap') != name or row['traffic_clients'] != 2:
            raise RuntimeError(f'Band test failed for {row["station"]}: {row}')
        print(f'{row["station"]} via {name}: {row["tcp_mbps"]:.2f} Mbps TCP, '
              f'{row["ping_loss_pct"]:.0f}% ping loss under load')
    total = sum(row['tcp_mbps'] for row in results)
    print(f'Total TCP throughput ({mode}): {total:.2f} Mbps')


OFFICE_SURVEY_POINTS = (
    ('bureaux_nord', '10,17,0'),
    ('bureaux_sud', '10,5,0'),
    ('bureaux_ouest', '3,12,0'),
    ('reception_centre', '29,5,0'),
    ('reception_entree', '24,3,0'),
    ('conference_centre', '38,15,0'),
    ('conference_est', '47,22,0'),
    ('passage_cloison', '20,18,0'),
    ('toilettes', '25,18,0'),
    ('acces_local_technique', '35,8,0'),
)
OFFICE_LOADS = (1, 3, 6, 10)


def measure_office_survey(net, staff_names, staff_aps, place_probe, args):
    from collect_wifi import FIELDS, measure_group, start_server

    stations = [net.get(name) for name in staff_names[:max(OFFICE_LOADS)]]
    probe = stations[0]
    original_position = ','.join(map(str, probe.position))
    ports = {station.name: 5201 + index for index, station in enumerate(stations)}
    ap_radios = {ap.wintfs[0].mac.lower(): (ap, ap.wintfs[0]) for ap in staff_aps}
    results = {}

    with args.coverage_capacity.open('x', newline='', encoding='utf-8') as output, ExitStack() as traffic:
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        for port in ports.values():
            start_server(traffic, net.get('h1'), SERVER_IP, port)

        def measure(scenario, load, group, run_id, intended_ap=None, error=None):
            metadata = dict(scenario=scenario, load=load, run_id=run_id,
                            wireless_mode='enterprise_office', requested_clients=len(group),
                            tcp_streams_per_client=1)
            rows = measure_group(group, ap_radios, SERVER_IP, 5, metadata, ports, sweep=True)
            if load == 'coverage':
                row = rows[0]
                row['target_ap'] = intended_ap
                if error:
                    row.update(status='error' if row.get('bssid') else 'disconnected', error=error)
            writer.writerows(rows)
            output.flush()
            results.setdefault(scenario, []).extend(rows)

        for repeat in range(3):
            run_id = uuid4().hex
            print(f'Office coverage and capacity trial {repeat + 1}/3', flush=True)
            for name, position in OFFICE_SURVEY_POINTS:
                target, error = place_probe(position)
                measure(name, 'coverage', [probe], run_id, target, error)
            _, error = place_probe(original_position)
            if error:
                print(f'[WARN] {probe.name} could not rejoin at its starting position: {error}')
            for count in OFFICE_LOADS:
                measure(f'capacity_{count}', 'capacity', stations[:count], run_id)

    print(f'Per-client TCP target: {args.target_mbps:g} Mbps')
    passing_loads = []
    for scenario, rows in results.items():
        rates = [row['tcp_mbps'] for row in rows if row['status'] == 'ok' and 'tcp_mbps' in row]
        passing = sum(rate >= args.target_mbps for rate in rates)
        disconnected = sum(row['status'] == 'disconnected' for row in rows)
        errors = len(rows) - len(rates) - disconnected
        worst = f'{min(rates):.2f} Mbps' if rates else 'unavailable'
        signals = [row['reported_rssi_dbm'] for row in rows if 'reported_rssi_dbm' in row]
        lowest_rssi = f'{min(signals):g} dBm' if signals else 'unavailable'
        sent = sum(row.get('ping_sent', 0) for row in rows)
        received = sum(row.get('ping_received', 0) for row in rows)
        print(f'{scenario}: {passing}/{len(rows)} meet target, lowest TCP {worst}, '
              f'{len(rates) - passing} below target, {disconnected} disconnected, {errors} errors, '
              f'lowest RSSI {lowest_rssi}, ping replies {received}/{sent}')
        if scenario.startswith('capacity_') and passing == len(rows):
            passing_loads.append(int(scenario.split('_')[1]))
    print(f'Highest tested load meeting target in all trials: {max(passing_loads, default="none")}')
    print(f'Wrote {args.coverage_capacity}')


ROAM_SCENARIOS = {
    'across-office': ('ap4', '38,17,0'),
    'cross-band': (STAFF_5GHZ_AP, '9,18,0'),
}


def position_candidate(current, signals, prefer_5ghz=False):
    """Select one eligible AP from {name: (modeled dBm, frequency MHz)}."""
    if not signals:
        return current
    strongest = max(signals, key=lambda name: signals[name][0])
    best_signal = signals[strongest][0]
    if prefer_5ghz:
        preferred = {name: signal for name, (signal, freq) in signals.items()
                     if freq >= 5000 and signal >= -55 and signal >= best_signal - 8}
        if preferred:
            return max(preferred, key=preferred.get)
    if current in signals and best_signal < signals[current][0] + 5:
        return current
    return strongest


def walk_positions(start, end, seed):
    rng = random.Random(seed)
    bend = rng.uniform(-2.0, 2.0)
    length = math.hypot(end[0] - start[0], end[1] - start[1])
    lateral = ((start[1] - end[1]) / length, (end[0] - start[0]) / length, 0) if length else (0, 0, 0)
    for frame in range(1, 61):
        progress = frame / 60
        offset = bend * math.sin(math.pi * progress)
        yield tuple(a + (b - a) * progress + direction * offset
                    for a, b, direction in zip(start, end, lateral))


def random_walk_targets(aps, legs, rng):
    """Sample near different APs to exercise more than one coverage area."""
    previous = None
    for _ in range(legs):
        candidates = [ap for ap in aps if ap is not previous] or aps
        previous = rng.choice(candidates)
        x, y, _ = previous.position
        yield previous.name, x + rng.uniform(-2, 2), y + rng.uniform(-2, 2), rng.getrandbits(32)


def modeled_signals(station, aps):
    radio = station.wintfs[0]
    signals = {}
    for ap in aps:
        ap_radio = ap.wintfs[0]
        distance = math.dist(station.position, ap.position)
        if distance <= ap_radio.range:
            freq = int(round(ap_radio.freq * 1000))
            # Mininet's log-distance model uses the station's current frequency.
            signal = radio.get_rssi(ap_radio, distance) - 20 * math.log10(ap_radio.freq / radio.freq)
            signals[ap.name] = (signal, freq)
    return signals


def startup_ap(station, aps, fallback):
    signals = modeled_signals(station, aps)
    selected = position_candidate(None, signals)
    if selected is None:
        print(f'[START] {station.name}: no modeled AP in range; trying {fallback}')
        return fallback
    signal, frequency = signals[selected]
    print(f'[START] {station.name}: {selected} ({signal:.0f} dBm modeled, {frequency} MHz)')
    return selected


def staff_neighbor(ap):
    radio = ap.wintfs[0]
    bssid = Path(f'/sys/class/net/{radio.name}/address').read_text().strip().lower()
    channel = int(radio.channel)
    # The office uses 20 MHz channels on legacy ERP and OFDM APs.
    operating_class, phy = (115, 4) if radio.freq >= 5 else (81, 6)
    info = 3  # Reachable according to the configured office neighbor list.
    return bssid, info, operating_class, channel, phy


def ap_control(ap, work, *args):
    return run_command(['hostapd_cli', '-p', str(work / f'{ap.name}-control'),
                        '-i', ap.wintfs[0].name, *args], 3, ap).strip()


def configure_staff_neighbors(aps, work):
    neighbors = {ap.name: staff_neighbor(ap) for ap in aps}
    for ap in aps:
        for name, (bssid, info, operating_class, channel, phy) in neighbors.items():
            if name == ap.name:
                continue
            report = bytes.fromhex(bssid.replace(':', '')) + info.to_bytes(4, 'little')
            report += bytes((operating_class, channel, phy))
            result = ap_control(ap, work, 'set_neighbor', bssid,
                                f'ssid={b"Corp-Staff".hex()}', f'nr={report.hex()}')
            if result != 'OK':
                raise RuntimeError(f'{ap.name} could not register neighbor {name}: {result}')
    print(f'[PASS] 802.11k neighbor tables configured on {", ".join(neighbors)}')


def events_since(log, offset):
    with log.open('rb') as stream:
        stream.seek(offset)
        return stream.read().decode(errors='replace')


def request_bss_transition(station, source, target, work, process, command, network_id):
    log = work / f'{station.name}-valid.log'
    neighbor = staff_neighbor(target)
    bssid = neighbor[0]
    offset = log.stat().st_size
    command('neighbor_rep_request')
    wait_for(process, log, lambda: f'RRM-NEIGHBOR-REP-RECEIVED bssid={bssid}' in
             events_since(log, offset), f'{station.name} 802.11k report containing {target.name}',
             seconds=5)
    print(f'[PASS] {station.name} received an 802.11k report for {target.name}')

    mac = run_command(['cat', f'/sys/class/net/{station.wintfs[0].name}/address'], 3, station).strip()
    command('set_network', network_id, 'bssid', 'any')
    candidate = ','.join(map(str, neighbor))
    offset = log.stat().st_size
    requested_at = time.time()
    result = ap_control(source, work, 'bss_tm_req', mac, 'pref=1', 'abridged=1', 'valid_int=30',
                        f'neighbor={candidate},0301ff')
    if result != 'OK':
        raise RuntimeError(f'{source.name} could not send an 802.11v request: {result}')
    response = re.compile(r'Send BSS Transition Management Response .* status=(\d+)\b')
    wait_for(process, log, lambda: response.search(events_since(log, offset)),
             f'{station.name} response to 802.11v steering from {source.name}', seconds=10)
    status_code = response.search(events_since(log, offset))[1]
    print(f'[11v] {source.name} recommended {target.name} to {station.name}; '
          f'station response status={status_code}')
    if status_code != '0':
        raise RuntimeError(f'{station.name} declined the 802.11v transition (status {status_code})')
    return requested_at, offset


def verify_bss_transition(events, bssid):
    if (f'Transition to BSS {bssid} based on BSS Transition Management Request'
            not in events):
        raise RuntimeError(f'No 802.11v steering event for the transition to {bssid}')


def move_staff_link(station, source, target, work, lease, process, ft, assisted=False):
    radio = station.wintfs[0]
    target_radio = target.wintfs[0]
    bssid = Path(f'/sys/class/net/{target_radio.name}/address').read_text().strip().lower()
    expected_freq = str(int(round(target_radio.freq * 1000)))
    cli = ['wpa_cli', '-p', str(work / f'wpa-{station.name}-valid'), '-i', radio.name]
    log = work / f'{station.name}-valid.log'

    def status():
        return dict(line.split('=', 1) for line in
                    run_command([*cli, 'status'], 3, station).splitlines() if '=' in line)

    def command(*args):
        result = run_command([*cli, *args], 3, station).strip()
        if result != 'OK':
            raise RuntimeError(f'wpa_cli {" ".join(args)} returned {result}')

    def target_cached():
        return f'bssid={bssid}' in run_command([*cli, 'bss', bssid], 3, station).splitlines()

    before = status()
    if before.get('wpa_state') != 'COMPLETED' or before.get('ip_address') != str(lease):
        raise RuntimeError(f'{station.name} has no active staff association with its lease: {before}')
    if not assisted and not target_cached():
        command('set_network', before['id'], 'bssid', before['bssid'])
        command('scan', f'freq={expected_freq}')
        wait_for(process, log, target_cached, f'{station.name} scan for {target.name}', seconds=8)

    if assisted:
        requested_at, offset = request_bss_transition(
            station, source, target, work, process, command, before['id'])
    else:
        offset = log.stat().st_size
        command('set_network', before['id'], 'bssid', 'any')
        requested_at = time.time()
        command('roam', bssid)

    def joined():
        current = status()
        return (current.get('bssid') == bssid and current.get('freq') == expected_freq
                and current.get('wpa_state') == 'COMPLETED')

    wait_for(process, log, joined, f'{station.name} handoff to {target.name}')
    events = events_since(log, offset)
    if assisted:
        verify_bss_transition(events, bssid)
    completed_at = roam_completion_time(events, bssid, requested_at)
    after = status()
    if completed_at is None or (ft and (after.get('key_mgmt') != 'FT-EAP'
                                        or 'FT: Completed successfully' not in events)):
        raise RuntimeError(f'{station.name} handoff to {target.name} lacks protocol evidence')
    if after.get('ip_address') != str(lease):
        raise RuntimeError(f'{station.name} did not retain {lease}')
    command('set_network', before['id'], 'bssid', bssid)
    target_radio.mac = bssid
    _record_wifi_association(radio, target_radio)
    ping(station, SERVER_IP, allowed=True)
    return (completed_at - requested_at) * 1000


def reset_client_network(station):
    radio = station.wintfs[0]
    run_command(['ip', 'link', 'set', 'dev', radio.name, 'down'], 3, station)
    clear_wifi_association(radio)
    run_command(['ip', '-4', 'route', 'flush', 'exact', '0.0.0.0/0', 'dev', radio.name], 3, station)
    run_command(['ip', '-4', 'addr', 'flush', 'dev', radio.name, 'scope', 'global'], 3, station)
    station.defaultIntf().updateIP()


def office_cli(net, viewer, work, leases, staff_processes, staff_aps, ft, accounts,
               assisted=False, switch_network=None, steering_rules=None):
    from mininet.log import output
    from mininet.term import makeTerm
    from mn_wifi.cli import CLI

    frequencies = {ap.name: round(ap.wintfs[0].freq * 1000) for ap in staff_aps}

    class OfficeCLI(CLI):
        steering_peers = ()

        def read_staff_bssids(self):
            return {
                Path(f'/sys/class/net/{ap.wintfs[0].name}/address').read_text().strip().lower(): ap.name
                for ap in staff_aps
            }

        def staff_ap(self, station, staff_bssids):
            link = run_command(['iw', 'dev', station.wintfs[0].name, 'link'], 3, station)
            return staff_bssids.get(connected_bssid(link))

        def steering_choice(self, signals, staff_bssids):
            background = []
            for name in self.steering_peers:
                if name not in staff_processes:
                    raise RuntimeError(f'{name} is no longer on Staff; update ml_load')
                ap = self.staff_ap(net.get(name), staff_bssids)
                if ap is None:
                    raise RuntimeError(f'{name} has no active Staff link; update ml_load')
                background.append(ap)
            selected, risks = choose_ap(steering_rules, signals, background, frequencies)
            readings = ', '.join(f'{ap} risk {risk:.1%}' for ap, risk in risks.items())
            return selected, f'ML ({1 + len(background)} clients): {readings}'

        def set_steering_peers(self, peers):
            if steering_rules is None:
                output('Launch with --steering-model to enable ML steering.\n')
                return False
            if (len(peers) not in (0, 2, 5, 9) or len(set(peers)) != len(peers)
                    or 'sta1' in peers or any(name not in staff_processes for name in peers)):
                output('Specify 0, 2, 5, or 9 unique Staff peers other than sta1.\n')
                return False
            self.steering_peers = tuple(peers)
            return True

        def do_ml_load(self, line):
            """Set offered load for ML steering: ml_load [Staff peers]; empty means sta1 alone."""
            if self.set_steering_peers(line.split()):
                output(f'ML steering load: sta1 and {len(self.steering_peers)} Staff peers\n')

        def do_pingall(self, line):
            """Ping every host and station with a one-second timeout by default: pingall [seconds]"""
            timeout = line.strip() or '1'
            if not timeout.isascii() or not timeout.isdecimal() or int(timeout) < 1:
                output('Usage: pingall [positive timeout in seconds]\n')
                return

            addresses = {'h1': SERVER_IP, 'hwan': WAN_IP, 'h_radius': RADIUS_IP, **leases}
            nodes = net.hosts + [sta for sta in net.stations if sta.name in leases]
            sent = received = 0
            output('*** Ping: testing ping reachability\n')
            for source in nodes:
                output(f'{source.name} -> ')
                for destination in nodes:
                    if source is destination:
                        continue
                    if destination.name == 'r1':
                        # Use the router address on the source's own subnet.
                        subnet = str(addresses[source.name]).rsplit('.', 1)[0]
                        address = f'{subnet}.1'
                    else:
                        address = addresses[destination.name]
                    result = source.cmd(f'ping -n -c 1 -W {timeout} {address}')
                    _, replies = net._parsePing(result)
                    sent += 1
                    received += replies
                    output(f'{destination.name} ' if replies else 'X ')
                output('\n')
            output(f'*** Results: {100 * (sent - received) // sent}% dropped '
                   f'({received}/{sent} received)\n')

        def do_wifi_xterm(self, line):
            """Open a station xterm with Wi-Fi shortcuts: wifi_xterm sta1"""
            station = self.find_station(line.strip())
            if station is None:
                output('Usage: wifi_xterm <station>\n')
                return
            interface = station.wintfs[0].name
            rcfile = work / f'{station.name}-xterm.bashrc'
            if station.name in staff_processes or station.name == ADMIN_STATION:
                control = work / f'wpa-{station.name}-valid'
                client = shlex.join(['wpa_cli', '-p', str(control), '-i', interface])
                shell = (f'wifi() {{ {client} "$@"; }}\n'
                         'status() { wifi status; }\n'
                         "printf '%s\\n' 'Use status for Wi-Fi state or wifi for the supplicant prompt.'\n")
            else:
                link = shlex.join(['iw', 'dev', interface, 'link'])
                shell = (f'status() {{ {link}; }}\n'
                         "printf '%s\\n' 'Use status for the current guest Wi-Fi link.'\n")
            rcfile.write_text(shell)
            self.mn.terms += makeTerm(station, title='Office Wi-Fi',
                                      cmd=shlex.join(['bash', '--rcfile', str(rcfile), '-i']))

        def do_switch_network(self, line):
            """Move a staff station between VLANs: switch_network sta1 guest|staff"""
            parts = line.split()
            if switch_network is None:
                output('Network switching requires the shared office demo.\n')
                return
            if (len(parts) != 2 or parts[0] not in accounts or parts[0] == ADMIN_STATION
                    or parts[1] not in ('guest', 'staff')):
                output('Usage: switch_network <staff-station> guest|staff\n')
                return
            try:
                switch_network(self.find_station(parts[0]), parts[1])
            except (OSError, RuntimeError, TimeoutError) as exc:
                output(f'{parts[0]}: network switch failed: {exc}\n')

        def do_accounts(self, line):
            """Show the simulated office accounts and their group memberships."""
            if line.strip():
                output('Usage: accounts\n')
                return
            output(f'{"Station":<10} {"Identity":<26} {"Department":<12} {"Job level":<12} Wi-Fi role\n')
            for name in sorted({sta.name for sta in net.stations} | accounts.keys(),
                               key=lambda name: int(name[3:]) if name.startswith('sta') else math.inf):
                account = accounts.get(name)
                if account:
                    output(f'{name:<10} {account.identity:<26} {account.department:<12} '
                           f'{account.job_level:<12} {account.wifi_role}\n')
                else:
                    output(f'{name:<10} {"—":<26} {"—":<12} {"—":<12} guest\n')

        def do_random_move(self, line):
            """Move a station smoothly to a random office position: random_move sta1"""
            station = self.find_station(line.strip())
            if station is None:
                output('Usage: random_move <station>\n')
                return
            xs, ys = zip(*(ap.position[:2] for ap in net.aps))
            rng = random.SystemRandom()
            self.move_station(station, rng.uniform(min(xs), max(xs)), rng.uniform(min(ys), max(ys)),
                              seed=rng.getrandbits(32))

        def do_random_walk(self, line):
            """Walk a staff station through random AP coverage areas: random_walk sta6 [legs] [seed]"""
            parts = line.split()
            if not 1 <= len(parts) <= 3 or parts[0] not in staff_processes:
                output('Usage: random_walk <staff-station> [legs] [seed]\n')
                return
            try:
                legs = int(parts[1]) if len(parts) >= 2 else 6
                seed = int(parts[2]) if len(parts) == 3 else random.SystemRandom().getrandbits(32)
                if not 1 <= legs <= 20:
                    raise ValueError
            except ValueError:
                output('Legs must be an integer from 1 to 20, and the seed must be an integer.\n')
                return
            station = self.find_station(parts[0])
            output(f'{station.name}: random walk, {legs} legs, seed {seed}\n')
            for leg, (area, x, y, bend_seed) in enumerate(
                    random_walk_targets(staff_aps, legs, random.Random(seed)), 1):
                output(f'Leg {leg}/{legs}: walking toward the {area} area\n')
                if not self.move_station(station, x, y, seed=bend_seed):
                    output(f'{station.name}: walk stopped on leg {leg}/{legs}\n')
                    return
            output(f'{station.name}: completed {legs} legs\n')

        def do_ml_steer(self, line):
            """Score ap1 and ap6 and apply the model decision: ml_steer sta1 [active Staff peers]"""
            names = line.split()
            if not names or names[0] != 'sta1':
                output('Use ml_steer sta1 [active Staff peers].\n')
                return
            if not self.set_steering_peers(names[1:]):
                return

            station = net.get('sta1')
            signals = modeled_signals(station, staff_aps)
            if not set(CANDIDATES).issubset(signals):
                output('Move sta1 into the modeled ap1/ap6 overlap first.\n')
                return
            try:
                bssids = self.read_staff_bssids()
                current = self.staff_ap(station, bssids)
                if current is None or 'sta1' not in staff_processes:
                    raise RuntimeError('sta1 has no active Staff link')
                selected, readings = self.steering_choice(signals, bssids)
                output(f'sta1: {readings}, selected {selected}\n')
                if selected == current:
                    ping(station, SERVER_IP, allowed=True)
                    output(f'sta1 stayed on {current}; h1 reachable\n')
                else:
                    target = net.get(selected)
                    elapsed = move_staff_link(station, net.get(current), target, work,
                                              leases['sta1'], staff_processes['sta1'], ft, assisted)
                    output(f'sta1 joined {selected} on channel {target.wintfs[0].channel} '
                           f'in {elapsed:.1f} ms; retained {leases["sta1"]}; h1 reachable\n')
            except (OSError, RuntimeError, TimeoutError) as exc:
                output(f'sta1: ML steering failed: {exc}\n')

        def do_move_to(self, line):
            """Walk to a chosen position with the roaming policy: move_to sta1 9 18"""
            parts = line.split()
            if len(parts) == 3:
                station = self.find_station(parts[0])
                try:
                    x, y = map(float, parts[1:])
                    if station is not None and math.isfinite(x) and math.isfinite(y):
                        self.move_station(station, x, y)
                        return
                except ValueError:
                    pass
            output('Usage: move_to <station> <x> <y>\n')

        def find_station(self, name):
            return next((sta for sta in net.stations if sta.name == name), None)

        def move_station(self, station, x, y, seed=0):
            name = station.name
            start = tuple(station.position)
            destination = (x, y, start[2])
            output(f'Moving {name} to ({destination[0]:.1f}, {destination[1]:.1f})\n')
            viewer.show_roam(name, f'{name} moving to ({x:.1f}, {y:.1f})')
            process = staff_processes.get(name)
            staff_bssids = self.read_staff_bssids() if process else {}
            current = None
            for frame, position in enumerate(walk_positions(start, destination, seed), 1):
                station.setPosition(','.join(f'{coordinate:.3f}' for coordinate in position))
                time.sleep(0.05)
                if process is None or frame % 10:
                    continue
                current = self.staff_ap(station, staff_bssids)
                if current is None:
                    output(f'{name}: no active staff link at waypoint {frame // 10}\n')
                    viewer.show_roam(name, f'{name} has no active staff link')
                    return False
                signals = modeled_signals(station, staff_aps)
                selected = position_candidate(current, signals)
                readings = ', '.join(f'{ap}={signal:.0f} dBm' for ap, (signal, _) in signals.items())
                if steering_rules is not None and name == 'sta1' and set(CANDIDATES).issubset(signals):
                    try:
                        selected, detail = self.steering_choice(signals, staff_bssids)
                    except (OSError, RuntimeError, TimeoutError) as exc:
                        detail = f'position policy ({exc})'
                    readings = f'{readings} | {detail}'
                decision = f'stay on {current}' if selected == current else f'roam {current} -> {selected}'
                output(f'{name}: {readings or "no AP in range"} | {decision}\n')
                viewer.show_roam(name, f'{name} | {decision} | {readings}',
                                 [(ap, signal) for ap, (signal, _) in signals.items()])
                if selected != current:
                    target = net.get(selected)
                    try:
                        elapsed = move_staff_link(station, net.get(current), target, work,
                                                  leases[name], process, ft, assisted)
                    except (OSError, RuntimeError, TimeoutError) as exc:
                        output(f'{name}: {exc}\n')
                        viewer.show_roam(name, f'{name} handoff to {selected} failed')
                        return False
                    output(f'{name}: {"FT-EAP" if ft else "WPA-EAP"} {current} -> {selected}, '
                           f'channel {target.wintfs[0].channel}, {elapsed:.1f} ms, IP retained\n')
                    current = selected
            association = f' | connected to {current}' if current else ''
            viewer.show_roam(name, f'{name} reached ({destination[0]:.1f}, {destination[1]:.1f}){association}')
            return True

    OfficeCLI(net)


def walk_for_roam(net, station, source, destination, prefer_5ghz, viewer=None, seed=None):
    aps = [ap for ap in net.aps if ap.wintfs[0].ssid == 'Corp-Staff']
    start = tuple(station.position)
    end = tuple(map(float, destination.split(',')))
    print(f'[ROAM] walk seed: {seed}', flush=True)
    for frame, position in enumerate(walk_positions(start, end, seed), start=1):
        time.sleep(0.12 if viewer else 0.025)
        station.setPosition(','.join(f'{coordinate:.3f}' for coordinate in position))
        if frame % 10:
            continue
        step = frame // 10
        signals = modeled_signals(station, aps)
        selected = position_candidate(source.name, signals, prefer_5ghz)
        readings = ', '.join(f'{name}={signal:.0f} dBm' for name, (signal, _) in signals.items())
        print(f'[ROAM] waypoint {station.position}: {readings or "no AP in range"}, selected {selected}',
              flush=True)
        if viewer:
            decision = f'stay on {source.name}' if selected == source.name else f'roam to {selected}'
            viewer.show_roam(station.name, f'{station.name} waypoint {step}/6 | {decision} | {readings}',
                             [(name, signal) for name, (signal, _) in signals.items()])
        if selected != source.name:
            return net.get(selected)
    return source


def roam_completion_time(log, target_bssid, requested_at):
    event = re.compile(
        rf'^([0-9]+\.[0-9]+): [^\r\n]*CTRL-EVENT-CONNECTED\s+- Connection to '
        rf'{re.escape(target_bssid)} completed\b', re.MULTILINE | re.IGNORECASE)
    return next((timestamp for timestamp in map(float, event.findall(log))
                 if timestamp >= requested_at), None)


def check_staff_handoff(net, work, lease, scenario=None, method='reconnect',
                        position_policy=False, viewer=None, seed=None, assisted=False):
    target_name, position = ROAM_SCENARIOS[scenario] if scenario else (STAFF_5GHZ_AP, None)
    station, source = net.get('sta6', 'ap1')
    radio = station.wintfs[0]
    control = work / 'wpa-sta6-valid'
    supplicant = ['wpa_cli', '-p', str(control), '-i', radio.name]

    def status():
        return dict(line.split('=', 1) for line in
                    run_command([*supplicant, 'status'], 3, station).splitlines() if '=' in line)

    before = status()
    if (before.get('bssid') != source.wintfs[0].mac.lower() or before.get('freq') != '2412'
            or before.get('wpa_state') != 'COMPLETED' or before.get('ip_address') != str(lease)):
        raise RuntimeError(f'sta6 did not start on ap1 at 2412 MHz with its DHCP lease: {before}')

    log = work / 'sta6-handoff-ping.log'
    client_log = work / 'sta6-valid.log'

    def control_command(*command):
        result = run_command([*supplicant, *command], 3, station).strip()
        if result != 'OK':
            raise RuntimeError(f'wpa_cli {" ".join(command)} returned {result}')

    def replies():
        return [(float(timestamp), int(sequence)) for timestamp, sequence in re.findall(
            r'^\[(\d+\.\d+)\].*icmp_seq=(\d+).*time[=<]', log.read_text(), re.MULTILINE)]

    with ExitStack() as probe:
        process = start_process(probe, station,
                                ['ping', '-n', '-D', '-O', '-i', '0.1', '-w', '45', SERVER_IP], log)
        wait_for(process, log, lambda: len(replies()) >= 3, 'sta6 ping before handoff', seconds=5)
        target = net.get(target_name)
        if position_policy:
            target = walk_for_roam(net, station, source, position,
                                   prefer_5ghz=scenario == 'cross-band', viewer=viewer, seed=seed)
            position = None
            if target == source:
                after = status()
                if after.get('bssid') != before['bssid'] or after.get('ip_address') != str(lease):
                    raise RuntimeError(f'sta6 changed its link or address during the walk: {after}')
                ping(station, SERVER_IP, allowed=True)
                print(f'[PASS] sta6 stayed on {source.name}; the policy found no better eligible AP')
                if viewer:
                    viewer.show_roam(station.name, f'{station.name} stayed connected to {source.name}')
                return
        target_name = target.name
        target_radio = target.wintfs[0]
        target_freq = str(int(round(target_radio.freq * 1000)))
        target_bssid = Path(f'/sys/class/net/{target_radio.name}/address').read_text().strip().lower()
        ap_log = work / ('staff-ft-hostapd.log' if method == 'ft' else f'{target_name}-hostapd.log')
        if method != 'reconnect' and not assisted:
            control_command('scan', f'freq={target_freq}')

            def target_cached():
                result = run_command([*supplicant, 'bss', target_bssid], 3, station)
                return f'bssid={target_bssid}' in result.splitlines()

            wait_for(process, log, target_cached, f'scan discovery of {target_name}',
                     seconds=8, related_logs=(client_log, ap_log))
            if status().get('bssid') != before['bssid']:
                raise RuntimeError('sta6 left the source AP before the roam request')

        with client_log.open('rb') as evidence:
            evidence.seek(0, os.SEEK_END)
            evidence_start = evidence.tell()
        triggered = time.time()
        requested_at = None
        if position:
            station.setPosition(position)
        if assisted:
            requested_at, evidence_start = request_bss_transition(
                station, source, target, work, process, control_command, before['id'])
            triggered = requested_at
        elif method == 'reconnect':
            control_command('disconnect')
            control_command('set_network', before['id'], 'bssid', target_bssid)
            control_command('set_network', before['id'], 'scan_freq', target_freq)
            control_command('reconnect')
        else:
            control_command('set_network', before['id'], 'bssid', 'any')
            requested_at = time.time()
            control_command('roam', target_bssid)

        def joined_target():
            current = status()
            return (current.get('bssid') == target_bssid and current.get('freq') == target_freq
                    and current.get('wpa_state') == 'COMPLETED')

        wait_for(process, log, joined_target, f'sta6 handoff to {target_name} on {target_freq} MHz',
                 related_logs=(client_log, ap_log))
        confirmed = time.time()
        wait_for(process, log, lambda: any(t >= confirmed for t, _ in replies()),
                 'sta6 ping after handoff', seconds=5)
        after = status()
        if after.get('ip_address') != str(lease) or not joined_target():
            raise RuntimeError(f'sta6 did not retain its association and DHCP lease: {after}')

        if requested_at is not None:
            events = events_since(client_log, evidence_start)
            if assisted:
                verify_bss_transition(events, target_bssid)
            completed_at = roam_completion_time(events, target_bssid, requested_at)
            if completed_at is None:
                raise RuntimeError(f'No timestamped completion event for the roam to {target_name}')
        if method == 'ft':
            if after.get('key_mgmt') != 'FT-EAP' or 'FT: Completed successfully' not in events:
                raise RuntimeError(f'sta6 reached {target_name} without verified FT-EAP: {after}')
            print(f'[PASS] sta6 completed an FT-EAP reassociation to {target_name}')
        if assisted:
            control_command('set_network', before['id'], 'bssid', target_bssid)

        samples = replies()
        last_before = max(sample for sample in samples if sample[0] < triggered)
        first_confirmed = min(sample for sample in samples if sample[0] >= confirmed)
        window = sorted(sample for sample in samples if last_before <= sample <= first_confirmed)
        longest_gap = max(right[0] - left[0] for left, right in zip(window, window[1:]))
        first_seq, last_seq = last_before[1], first_confirmed[1]
        received = {seq for _, seq in window if first_seq <= seq <= last_seq}
        missed = max(0, last_seq - first_seq + 1 - len(received))

    target_radio.mac = target_bssid
    _record_wifi_association(radio, target_radio)
    if viewer and position_policy:
        viewer.show_roam(station.name, f'{station.name} connected to {target_name} | '
                         f'{target_freq} MHz | channel {target_radio.channel} | IP retained')
    print(f'[PASS] sta6 moved from ap1 (2412 MHz) to {target_name} ({target_freq} MHz) and kept {lease}')
    if requested_at is not None:
        print(f'Roam request to completed reassociation: {(completed_at - requested_at) * 1000:.1f} ms')
    print(f'Longest ping reply gap during handoff: {longest_gap * 1000:.0f} ms '
          f'(100 ms probe interval), {missed} missed replies')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--radius-config', type=Path, default=Path('/etc/freeradius/3.0'))
    parser.add_argument('--office', action='store_true', help='test all four office APs')
    parser.add_argument('--gui', action='store_true', help='show the topology and pause in the CLI after access checks')
    parser.add_argument('--demo-email-account', action='store_true',
                        help='enable the example email login for the simulated staff network')
    parser.add_argument('--extra-staff', type=int, default=0,
                        help='number of additional staff stations to join ap1')
    measurements = parser.add_mutually_exclusive_group()
    measurements.add_argument('--coverage-capacity', type=Path, metavar='CSV',
                              help='measure office coverage and concurrent Staff loads')
    measurements.add_argument('--collect-steering', type=Path, metavar='CSV',
                              help='measure paired Staff AP choices for ML')
    parser.add_argument('--steering-model', type=Path, metavar='JSON',
                        help='enable the ml_steer command in the office CLI')
    parser.add_argument('--steering-repeats', type=int, default=3,
                        help='paired repeats per point and load (default: 3)')
    parser.add_argument('--steering-seed', type=int, default=42,
                        help='seed for ordering paired steering trials')
    parser.add_argument('--steering-full', action='store_true',
                        help='vary background Staff assignments across three load profiles')
    parser.add_argument('--steering-holdout', action='store_true',
                        help='collect at positions reserved for model evaluation')
    parser.add_argument('--target-mbps', type=float, default=10.0,
                        help='minimum per-client TCP rate for the office survey')
    parser.add_argument('--band-test', choices=('2.4-only', 'split', 'handoff'),
                        help='measure fixed band assignments or a live 2.4-to-5 GHz handoff')
    parser.add_argument('--roam-scenario', choices=ROAM_SCENARIOS,
                        help='move a staff station and measure its scripted reassociation')
    parser.add_argument('--roam-method', choices=('reconnect', 'wpa-eap', 'ft'),
                        help='choose authentication and trigger (defaults: ft for position, reconnect for directed)')
    parser.add_argument('--roam-policy', choices=('directed', 'position'),
                        help='select from modeled signal (default) or use a fixed target')
    parser.add_argument('--roam-only', action='store_true',
                        help='bring clients online and defer the full security regression')
    parser.add_argument('--roam-seed', type=int,
                        help='replay a position-driven walk using its printed seed')
    parser.add_argument('--roam-kv', action='store_true',
                        help='use 802.11k neighbor reports and 802.11v steering with FT-EAP')
    args = parser.parse_args()
    if (args.steering_full or args.steering_holdout) and not args.collect_steering:
        parser.error('steering profiles and holdout positions require --collect-steering')
    measurement_path = args.coverage_capacity or args.collect_steering
    steering_rules = None
    if args.steering_model:
        if not args.office or not args.gui or measurement_path or args.band_test or args.roam_policy == 'directed':
            parser.error('--steering-model requires the shared office CLI (--office --gui)')
        try:
            steering_rules = load_rules(args.steering_model)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.error(f'cannot load steering model: {exc}')
    if measurement_path:
        if not args.office or args.band_test or args.roam_scenario:
            parser.error('office measurements require --office and run separately from roaming and band tests')
        if args.coverage_capacity and (not math.isfinite(args.target_mbps) or args.target_mbps <= 0):
            parser.error('--target-mbps must be finite and positive')
        if args.collect_steering and args.steering_repeats < 1:
            parser.error('--steering-repeats must be positive')
        if measurement_path.exists():
            parser.error('office measurements require a new CSV filename')
    if (args.roam_policy or args.roam_only) and not args.roam_scenario:
        parser.error('--roam-policy and --roam-only require --roam-scenario')
    position_policy = bool(args.roam_scenario and args.roam_policy != 'directed')
    if args.roam_seed is not None and not position_policy:
        parser.error('--roam-seed requires --roam-policy position')
    roam_seed = args.roam_seed
    if position_policy and roam_seed is None:
        roam_seed = random.SystemRandom().getrandbits(32)
    if position_policy and args.roam_method == 'reconnect':
        parser.error('--roam-policy position requires wpa-eap or ft')
    if args.roam_method and not args.roam_scenario:
        parser.error('--roam-method requires --roam-scenario')
    roam_method = args.roam_method or ('ft' if position_policy else 'reconnect')
    ft = roam_method == 'ft'
    if args.roam_kv and (not position_policy or not ft):
        parser.error('--roam-kv requires a position-driven --roam-scenario with FT-EAP')
    if args.roam_kv and shutil.which('hostapd_cli') is None:
        parser.error('--roam-kv requires hostapd_cli')
    if args.roam_scenario and (not args.office or args.band_test):
        parser.error('--roam-scenario requires --office and cannot be combined with --band-test')
    dual_band = args.band_test in ('split', 'handoff') or (args.office and not args.band_test)
    second_staff = dual_band or args.band_test == '2.4-only'
    shared_office = args.office and not args.band_test and args.roam_policy != 'directed'
    office_staff = SHARED_OFFICE_STATIONS if shared_office else ()
    staff_slots = 100 - (2 if args.office else 1) - int(second_staff) - len(office_staff)
    if not 0 <= args.extra_staff <= staff_slots:
        parser.error('--extra-staff exceeds the staff DHCP pool or is negative')
    for tool in ('ovs-vsctl', 'ip', 'iw', 'iptables', 'sysctl', 'ping', 'ss', 'openssl',
                 'freeradius', 'hostapd', 'wpa_supplicant', 'dnsmasq', 'busybox'):
        if not shutil.which(tool):
            parser.error(f'{tool} is required')
    if (args.band_test in ('2.4-only', 'split') or measurement_path) and not shutil.which('iperf3'):
        parser.error('iperf3 is required for throughput measurements')
    if (args.band_test == 'handoff' or args.roam_scenario or args.gui) and not shutil.which('wpa_cli'):
        parser.error('wpa_cli is required for handoff, roaming scenarios, and interactive moves')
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
    if dual_band:
        # Keep the original radio placement in the fixed benchmark configurations.
        params = topology['accessPoints'][0]['params'].copy()
        params.update(band='5', mode='a', channel='36', dpid='0000000000000007')
        topology['accessPoints'].append({'name': STAFF_5GHZ_AP, 'params': params, 'band': '5'})
        topology['start'][STAFF_5GHZ_AP] = []
        topology['links'].append({'type': 'wired', 'node1': STAFF_5GHZ_AP, 'node2': 's1'})
    if shared_office:
        # Cover the open area west of the office partition while keeping ap6
        # in the northwest and ap2 in the southwest.
        topology['accessPoints'][0]['params']['position'] = '17,18,0'
        for ap in topology['accessPoints']:
            if ap['name'] != ADMIN_AP:
                ap['params']['ssid'] = 'Corp-Staff'
    if args.office and not args.band_test:
        # This plan had the lowest observed packet loss in the fixed-plan runs.
        for ap in topology['accessPoints'][:4]:
            ap['params']['channel'] = '1'
    if second_staff:
        topology['stations'].append({
            'name': 'sta6', 'params': {'position': '10,16,0', 'wlans': 1},
        })
        starts_on_5ghz = dual_band and args.band_test != 'handoff' and not args.roam_scenario
        staff_links.append(('sta6', STAFF_5GHZ_AP if starts_on_5ghz else 'ap1'))
    for name, position, ap in office_staff:
        topology['stations'].append({'name': name, 'params': {'position': position, 'wlans': 1}})
        staff_links.append((name, ap))
    first_extra = (7 if second_staff else 6) + len(office_staff)
    extra_staff = args.extra_staff
    if measurement_path or steering_rules is not None:
        extra_staff = max(extra_staff, max(OFFICE_LOADS) - len(staff_links))
    for index in range(extra_staff):
        name = f'sta{index + first_extra}'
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
    if dual_band:
        radius_clients[STAFF_5GHZ_AP] = ap_ips[STAFF_5GHZ_AP]
    ap_trunks = {ap: '20,50' for ap in ap_ips}
    ap_trunks.update({ap: '10,50' for ap in radius_clients})
    if shared_office:
        ap_trunks.update({ap: '10,20,50' for ap in ap_ips if ap != ADMIN_AP})
    ap_trunks[ADMIN_AP] = '40,50'
    topology['hosts'].append({'name': 'h_radius', 'params': {
        'ip': f'{RADIUS_IP}/24', 'defaultRoute': 'via 192.168.30.1',
    }})
    topology['links'].append({'type': 'wired', 'node1': 'h_radius', 'node2': 's1'})
    topology['links'] = [link for link in topology['links']
                         if link['type'] != 'wifi' or link['node2'] not in radius_clients]
    guest_names = add_guest_radios(topology) if shared_office else {}
    accounts = office_accounts((sta for sta, _ in staff_links), args.demo_email_account)
    admin_account = accounts[ADMIN_STATION]
    secret = token_hex(24)
    with TemporaryDirectory(prefix='office-enterprise-') as tmp, ExitStack() as stack:
        work = Path(tmp)
        config, ca = radius_config(work, args.radius_config, accounts, secret, radius_clients)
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
        guest_radios = attach_guest_radios(net, guest_names)
        configure_management('s1', SWITCH_IP, stack)
        hook = start_dhcp(net.get('r1'), work, stack)
        command = ['freeradius', '-d', str(config)]
        run_command(command + ['-XC'], 15, radius)
        log = work / 'radius.log'
        server = start_process(stack, radius, command + ['-f', '-l', 'stdout'], log)
        wait_for(server, log, lambda: bool(run_command(
            ['ss', '-Hlun', 'sport', '=', ':1812'], 2, radius).strip()), 'FreeRADIUS')
        ft_config = ft_settings(net, (name for name in radius_clients if name != ADMIN_AP)) if ft else {}
        ft_aps = []
        for name, ip in radius_clients.items():
            ap = prepare_ap(net, name, ip, secret, work, ft_config.get(name, ''),
                            assisted=args.roam_kv and name != ADMIN_AP)
            if name in ft_config:
                ft_aps.append(ap)
            else:
                start_aps(stack, [ap], work / f'{name}-hostapd.log')
        if ft_aps:
            start_aps(stack, ft_aps, work / 'staff-ft-hostapd.log')
            print(f'[PASS] FT-EAP enabled on {", ".join(ft_config)}')
        staff_aps = [net.get(name) for name in radius_clients if name != ADMIN_AP]
        if args.roam_kv:
            configure_staff_neighbors(staff_aps, work)
        if shared_office:
            staff_links = [
                (sta, ap if sta == 'sta6' and args.roam_scenario
                 else startup_ap(net.get(sta), staff_aps, ap))
                for sta, ap in staff_links
            ]
            guest_aps = [net.get(name) for name in guest_radios]
            guest_links = [(sta, startup_ap(net.get(sta), guest_aps, ap))
                           for sta, ap in guest_links]
        viewer = None
        if args.gui:
            from libs.custom_gui import WifiGUI, read_layout

            layout = read_layout(OFFICE)
            layout['devices'] = {
                node['name']: (kind, tuple(map(float, node['params']['position'].split(','))))
                for group, kind in (('accessPoints', 'ap'), ('stations', 'sta'),
                                    ('hosts', 'host'), ('switches', 'switch'))
                for node in topology[group] if node['params'].get('position')
                and node['name'] not in guest_names.values()
            }
            layout['devices'].update(h_radius=('host', (40, 8.2, 0)), hwan=('host', (55, 5, 0)))
            viewer = WifiGUI(net, refresh=0.1 if position_policy else 0.3, title='Office Wi-Fi | WPA2-Enterprise and VLANs',
                             allow_move=False, exit_on_close=False,
                             hidden_nodes=guest_names.values())
            viewer.load_layout(layout)
            stack.callback(viewer.stop)
            viewer.start()
        admin = net.get(ADMIN_STATION)
        with ExitStack() as clients:
            leases = {}
            staff_processes = {}
            staff_sessions = {}

            def connect_staff(station, ap, session):
                account = accounts[station.name]
                process = authenticate(
                    station, ap, work, ca, account.password, valid=True, stack=session,
                    identity=account.identity, ft=ft and (station.name == 'sta6' or args.gui),
                    shared_staff=shared_office)
                acquire_lease(station, 10, work, hook, session, leases)
                ping(station, SERVER_IP, allowed=True)
                return process

            def switch_network(station, role):
                name = station.name
                current = 'staff' if name in staff_processes else 'guest'
                if name in leases and current == role:
                    print(f'{name} is already on Corp-{role.title()} with {leases[name]}')
                    return

                aps = staff_aps if role == 'staff' else guest_aps
                selected = position_candidate(None, modeled_signals(station, aps))
                if selected is None:
                    raise RuntimeError(f'no Corp-{role.title()} AP is in modeled range')
                ap = net.get(selected)
                previous = leases.pop(name, None)
                session = staff_sessions[name]
                staff_processes.pop(name, None)
                session.close()
                reset_client_network(station)

                with ExitStack() as attempt:
                    attempt.callback(reset_client_network, station)
                    attempt.callback(leases.pop, name, None)
                    if role == 'staff':
                        process = connect_staff(station, ap, attempt)
                    else:
                        radio = station.wintfs[0]
                        expected = join_guest(station, ap, guest_radios[selected])
                        observed = connected_bssid(run_command(
                            ['iw', 'dev', radio.name, 'link'], 3, station))
                        if observed != expected:
                            raise RuntimeError(f'{name} did not join Corp-Guest on {selected}')
                        _record_wifi_association(radio, ap.wintfs[0])
                        radio.ssid = 'Corp-Guest'
                        acquire_lease(station, 20, work, hook, attempt, leases)
                        ping(station, WAN_IP, allowed=True)
                        ping(station, SERVER_IP, allowed=False)
                    session.enter_context(attempt.pop_all())
                if role == 'staff':
                    staff_processes[name] = process
                print(f'[PASS] {name} joined Corp-{role.title()} on {selected}: '
                      f'{previous or "no previous lease"} -> {leases[name]}')

            for sta, ap in staff_links:
                session = clients.enter_context(ExitStack())
                staff_sessions[sta] = session
                staff_processes[sta] = connect_staff(net.get(sta), net.get(ap), session)
            authenticate(admin, net.get(ADMIN_AP), work, ca, admin_account.password, valid=True,
                         stack=clients, admin_network=True, identity=admin_account.identity)
            acquire_lease(admin, 40, work, hook, clients, leases)
            ping(admin, SWITCH_IP, allowed=True)
            if not args.roam_only:
                for ip in ap_ips.values():
                    ping(admin, ip, allowed=True)
                ping(net.get('sta1'), SWITCH_IP, allowed=False)
            for sta, ap in guest_links:
                guest = net.get(sta)
                guest_ap = net.get(ap)
                expected_bssid = join_guest(guest, guest_ap, guest_radios.get(ap))
                acquire_lease(guest, 20, work, hook, clients, leases)
                ping(guest, WAN_IP, allowed=True)
                radio = guest.wintfs[0].name
                observed = connected_bssid(run_command(['iw', 'dev', radio, 'link'], 3, guest))
                if observed != expected_bssid:
                    raise RuntimeError(f'{sta} did not join its assigned AP {ap}')
                _record_wifi_association(guest.wintfs[0], guest_ap.wintfs[0])
                guest.wintfs[0].ssid = 'Corp-Guest'
                if shared_office:
                    print(f'[PASS] {sta} joined Corp-Guest on {ap} via {guest_radios[ap].name}')
                if not args.roam_only:
                    protected = [leases[name] for name in ('sta1', ADMIN_STATION)]
                    if args.office:
                        protected.append(leases['sta3'])
                    if shared_office:
                        protected.extend(leases[name] for name, staff_ap in staff_links
                                         if staff_ap == ap and leases[name] not in protected)
                    for destination in (*protected, SERVER_IP, SWITCH_IP):
                        ping(guest, str(destination), allowed=False)
            if measurement_path:
                probe = net.get(staff_links[0][0])

                def place_station(station, position, target):
                    session = staff_sessions[station.name]
                    staff_processes.pop(station.name, None)
                    leases.pop(station.name, None)
                    session.close()
                    reset_client_network(station)
                    if position is not None:
                        station.setPosition(position)
                    signals = modeled_signals(station, staff_aps)
                    if target is None:
                        target = position_candidate(None, signals)
                    if target not in signals:
                        return None, 'no modeled Staff AP in range'
                    with ExitStack() as attempt:
                        attempt.callback(reset_client_network, station)
                        attempt.callback(leases.pop, station.name, None)
                        try:
                            process = connect_staff(station, net.get(target), attempt)
                        except (OSError, RuntimeError, TimeoutError) as exc:
                            return target, str(exc)
                        session.enter_context(attempt.pop_all())
                    staff_processes[station.name] = process
                    return target, None

                def place_probe(position, target=None):
                    return place_station(probe, position, target)

                def place_background(station, target):
                    return place_station(station, None, target)

                if args.collect_steering:
                    from collect_steering import collect_steering

                    collect_steering(net, staff_links, staff_aps, place_probe, modeled_signals,
                                     SERVER_IP, args.collect_steering, args.steering_repeats,
                                     args.steering_seed,
                                     place_background=place_background if args.steering_full else None,
                                     holdout=args.steering_holdout)
                else:
                    measure_office_survey(net, [name for name, _ in staff_links],
                                          staff_aps, place_probe, args)
            elif args.band_test == 'handoff' or args.roam_scenario:
                check_staff_handoff(net, work, leases['sta6'], args.roam_scenario,
                                    roam_method, position_policy, viewer, roam_seed, args.roam_kv)
            elif args.band_test:
                measure_staff_bands(net, args.band_test)
            if args.gui:
                if args.roam_only:
                    print('Inspect the live topology. Type exit to stop the simulation.')
                else:
                    print('Inspect the active DHCP leases. Type exit to run the credential rejection checks.')
                print('Move a station with random_move <station> or move_to <station> <x> <y>.')
                print('Use random_walk <staff-station> [legs] [seed] for a multi-leg roaming simulation.')
                print('Use wifi_xterm <station> for a terminal with Wi-Fi shortcuts.')
                if shared_office:
                    print('Use switch_network <staff-station> guest|staff to change VLANs.')
                if steering_rules is not None:
                    print('ML steering is active during sta1 movement in the ap1/ap6 overlap.')
                    print('Use ml_load [Staff peers] to set the offered load for the model.')
                office_cli(net, viewer, work, leases, staff_processes, staff_aps, ft,
                           accounts, args.roam_kv, switch_network if shared_office else None,
                           steering_rules)
        if args.roam_only:
            print('[SKIP] full security regression checks were deferred')
            return
        for sta, ap in staff_links:
            with ExitStack() as rejection:
                authenticate(net.get(sta), net.get(ap), work, ca, token_hex(16),
                             valid=False, stack=rejection, identity=accounts[sta].identity)
        employee = accounts['sta1']
        with ExitStack() as rejection:
            authenticate(net.get('sta1'), net.get(ADMIN_AP), work, ca, employee.password,
                         valid=False, stack=rejection, admin_network=True, identity=employee.identity)
        with ExitStack() as rejection:
            authenticate(admin, net.get('ap1'), work, ca, admin_account.password,
                         valid=False, stack=rejection, identity=admin_account.identity)


if __name__ == '__main__':
    main()
