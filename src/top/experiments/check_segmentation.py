#!/usr/bin/env python3
"""Run the office staff/guest VLAN pilot on Mininet-WiFi."""

# Experiments live in src/top/experiments/; the shared code is in src/top/libs.
import sys
from pathlib import Path
TOP = Path(__file__).resolve().parents[1]                  # src/top
if str(TOP) not in sys.path:
    sys.path.insert(1, str(TOP))

import argparse
from pathlib import Path
import re
import shutil
import time

from libs.connectivity import run_command
from libs.custom_edit import build_network, load_normalized


OFFICE = TOP / 'resources' / 'office_baseline.json'
STAFF_IP = '192.168.10.11'
GUEST_IP = '192.168.20.11'
SERVER_IP = '192.168.30.10'
WAN_IP = '192.0.2.2'


def pilot_topology(office=False):
    config = load_normalized(OFFICE)
    excluded = set() if office else {'ap2', 'ap4', 'sta3'}
    config['accessPoints'] = [ap for ap in config['accessPoints'] if ap['name'] not in excluded]
    config['stations'] = [sta for sta in config['stations'] if sta['name'] not in excluded]
    for ap in config['accessPoints']:
        ap['params']['ssid'] = 'Corp-Staff' if ap['name'] in ('ap1', 'ap4') else 'Corp-Guest'
    if office:
        config['stations'].append({'name': 'sta4', 'params': {'position': '10,4,0', 'wlans': 1}})
    for sta in config['stations']:
        vlan = 10 if sta['name'] in ('sta1', 'sta3') else 20
        endpoint = 11 if sta['name'] in ('sta1', 'sta2') else 12
        sta['params'].update(ip=f'192.168.{vlan}.{endpoint}/24',
                             defaultRoute=f'via 192.168.{vlan}.1')

    config['hosts'][0]['params']['defaultRoute'] = 'via 192.168.30.1'
    config['hosts'] += [
        {'name': 'r1', 'params': {'ip': None, 'position': '44,7,0'}},
        {'name': 'hwan', 'params': {'ip': f'{WAN_IP}/24', 'defaultRoute': 'via 192.0.2.1'}},
    ]
    config['links'] = [link for link in config['links']
                       if {link['node1'], link['node2']}.isdisjoint(excluded)]
    if office:
        config['links'].append({'type': 'wifi', 'node1': 'sta4', 'node2': 'ap2'})
    config['links'] += [
        {'type': 'wired', 'node1': 'r1', 'node2': 's1',
         'params': {'intfName1': 'r1-lan'}},
        {'type': 'wired', 'node1': 'r1', 'node2': 'hwan',
         'params': {'intfName1': 'r1-wan'}},
    ]
    config['start'] = {name: [] for name in ('s1', *(ap['name'] for ap in config['accessPoints']))}
    return config


def configure_policy(net, radius=None, ap_trunks=None):
    s1, router, h1 = net.get('s1', 'r1', 'h1')
    if not router.inNamespace:
        raise RuntimeError('r1 must run in its own network namespace')
    enterprise = ap_trunks is not None
    if enterprise and radius is None:
        raise ValueError('enterprise policy (ap_trunks) needs the RADIUS host')
    vlans = (10, 20, 30, 40, 50) if enterprise else (10, 20, 30)
    command = ['ovs-vsctl', '--timeout=3']
    access = [(ap, 10 if ap.name in ('ap1', 'ap4') else 20) for ap in net.aps]

    def uplink_port(peer):
        links = s1.connectionsTo(peer)
        if not links:
            raise RuntimeError(f'{peer.name} has no direct wired link to {s1.name}')
        return links[0][0].name

    for peer, vlan in [*access, (h1, 30)]:
        # Companion guest radios attach to the parent AP bridge, not to s1.
        if (enterprise and peer is not h1 and peer.name not in ap_trunks
                and not s1.connectionsTo(peer)):
            continue
        port = uplink_port(peer)
        if enterprise and peer.name in ap_trunks:
            command += ['--', 'set', 'Port', port, 'vlan_mode=trunk',
                        f'trunks={ap_trunks[peer.name]}']
        elif radius is not None and vlan == 10:
            command += ['--', 'set', 'Port', port, 'vlan_mode=trunk', 'trunks=10,30']
        else:
            command += ['--', 'set', 'Port', port, 'vlan_mode=access', f'tag={vlan}']
    if radius is not None:
        port = uplink_port(radius)
        command += ['--', 'set', 'Port', port, 'vlan_mode=access', 'tag=30']
    port = uplink_port(router)
    command += ['--', 'set', 'Port', port, 'vlan_mode=trunk', 'trunks=' + ','.join(map(str, vlans))]
    run_command(command, 4)

    def router_command(*args):
        return run_command(list(args), 3, router)

    for vlan in vlans:
        interface = f'r1-lan.{vlan}'
        router_command('ip', 'link', 'add', 'link', 'r1-lan', 'name', interface,
                       'type', 'vlan', 'id', str(vlan))
        router_command('ip', 'addr', 'add', f'192.168.{vlan}.1/24', 'dev', interface)
        router_command('ip', 'link', 'set', interface, 'up')
    router_command('ip', 'addr', 'add', '192.0.2.1/24', 'dev', 'r1-wan')

    router_command('iptables', '-P', 'FORWARD', 'DROP')
    router_command('iptables', '-A', 'FORWARD', '-m', 'conntrack',
                   '--ctstate', 'ESTABLISHED,RELATED', '-j', 'ACCEPT')
    for inbound, outbound, source, destination in (
        ('r1-lan.10', 'r1-lan.30', '192.168.10.0/24', f'{SERVER_IP}/32'),
        ('r1-lan.10', 'r1-wan', '192.168.10.0/24', f'{WAN_IP}/32'),
        ('r1-lan.20', 'r1-wan', '192.168.20.0/24', f'{WAN_IP}/32'),
    ):
        router_command('iptables', '-A', 'FORWARD', '-i', inbound, '-o', outbound,
                       '-s', source, '-d', destination, '-j', 'ACCEPT')
    if enterprise:
        router_command('iptables', '-A', 'FORWARD', '-i', 'r1-lan.40', '-o', 'r1-lan.50',
                       '-s', '192.168.40.0/24', '-d', '192.168.50.0/24', '-j', 'ACCEPT')
        router_command('iptables', '-A', 'FORWARD', '-i', 'r1-lan.50', '-o', 'r1-lan.30',
                       '-s', '192.168.50.0/24', '-d', f'{radius.IP()}/32',
                       '-p', 'udp', '--dport', '1812', '-j', 'ACCEPT')
    for vlan in ((10, 20, 40) if enterprise else (20,)):
        interface = f'r1-lan.{vlan}'
        if enterprise:
            router_command('iptables', '-A', 'INPUT', '-i', interface,
                           '-p', 'udp', '--sport', '68', '--dport', '67', '-j', 'ACCEPT')
        router_command('iptables', '-A', 'INPUT', '-i', interface, '-d', f'192.168.{vlan}.1',
                       '-p', 'icmp', '--icmp-type', 'echo-request', '-j', 'ACCEPT')
        router_command('iptables', '-A', 'INPUT', '-i', interface, '-j', 'DROP')
    router_command('sysctl', '-w', 'net.ipv4.ip_forward=1')


def ping(node, destination, allowed):
    attempts = 4 if allowed else 1
    for attempt in range(attempts):
        count = '1' if allowed else '3'
        try:
            run_command(['ping', '-n', '-c', count, '-W', '1', destination], 5, node)
            if allowed:
                print(f'[PASS] {node.name} can reach {destination}')
                return
        except RuntimeError as exc:
            if not allowed and re.search(r'3 packets transmitted, 0 (?:packets )?received', str(exc)):
                print(f'[PASS] {node.name} is blocked from {destination}')
                return
            if not allowed:
                raise
        if attempt + 1 < attempts:
            time.sleep(0.5)
    expectation = 'reachable' if allowed else 'blocked'
    raise RuntimeError(f'{node.name} → {destination}: expected {expectation}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', action='store_true', help='open Mininet-WiFi CLI after checks')
    args = parser.parse_args()
    for tool in ('ovs-vsctl', 'ip', 'iptables', 'ping', 'iw', 'sysctl'):
        if not shutil.which(tool):
            parser.error(f'{tool} is required')

    net = build_network(pilot_topology(), validate=False)
    try:
        configure_policy(net)
        staff, guest = net.get('sta1', 'sta2')
        ping(staff, SERVER_IP, allowed=True)
        ping(guest, WAN_IP, allowed=True)
        ping(guest, STAFF_IP, allowed=False)
        ping(guest, SERVER_IP, allowed=False)
        if args.cli:
            from mn_wifi.cli import CLI
            CLI(net)
    finally:
        net.stop()


if __name__ == '__main__':
    main()
