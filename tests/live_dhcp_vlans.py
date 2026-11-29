#!/usr/bin/env python3
"""Live DHCP acceptance (D1 task 6): a two-VLAN topology gets leases from
each of the four DHCP servers.

    sudo python3 tests/live_dhcp_vlans.py            # both runs
    sudo python3 tests/live_dhcp_vlans.py --run A    # dnsmasq + udhcpd only

Router r1 routes VLANs staff (10) and guest (20) over a trunk to s1; ap1
serves SSID Staff (VLAN 10), ap2 SSID Guest (VLAN 20), each with one
station that has no static address. The staff server runs on the router,
the guest server on its own host dhcp2 (access port in VLAN 20): Kea and
ISC dhcpd each hold UDP port 67 for a whole device, so they cannot share
one. Run A: dnsmasq (staff), BusyBox udhcpd (guest). Run B: Kea (staff),
ISC dhcpd (guest); both need the AppArmor override ./install_deps.sh writes. A station passes when it holds an
address of its VLAN's range and pings its gateway.

Not part of `python3 -m unittest discover -s tests` (no TestCase here).
"""
import argparse
import ipaddress
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = {'A': ('dnsmasq', 'udhcpd'), 'B': ('kea', 'isc-dhcpd')}
VLANS = (('staff', 10, 'Staff', '192.168.10.0/24'),
         ('guest', 20, 'Guest', '192.168.20.0/24'))


def topology(staff_sw, guest_sw):
    def ap(name, ssid, channel, pos, dpid):
        return {'name': name, 'params': {
            'ssid': ssid, 'mode': 'g', 'channel': channel, 'txpower': 15,
            'wlans': 1, 'cls': 'OVSKernelAP', 'failMode': 'standalone',
            'dpid': dpid, 'position': pos},
            'x': {'ssids': [{'ssid': ssid, 'security': 'open',
                             'vlan': ssid.lower()}]}}

    def sta(name, ssid, pos):          # no "ip": the station uses DHCP
        return {'name': name, 'params': {'wlans': 1, 'position': pos},
                'x': {'credentials': {'ssid': ssid}}}

    def trunk(ids):
        return {'x': {'vlan': {'mode': 'trunk', 'trunks': ids}}}
    software = {'staff': staff_sw, 'guest': guest_sw}
    return {
        'network': {'mininet_wifi': {'autoAssociation': False,
                                     'noise_th': -91},
                    'wmediumd': False,
                    'propagation': {'model': 'logDistance', 'exp': 3}},
        'accessPoints': [ap('ap1', 'Staff', '1', '20,20,0', '0000000000000011'),
                         ap('ap2', 'Guest', '6', '60,20,0', '0000000000000012')],
        'stations': [sta('sta1', 'Staff', '22,22,0'),
                     sta('sta2', 'Guest', '62,22,0')],
        'hosts': [{'name': 'r1', 'params': {'ip': None, 'position': '40,40,0'},
                   'x': {'role': 'router'}},
                  {'name': 'dhcp2', 'params': {'ip': '192.168.20.2/24',
                                               'position': '60,40,0'}}],
        'switches': [{'name': 's1', 'params': {
            'cls': 'OVSKernelSwitch', 'failMode': 'standalone',
            'dpid': '0000000000000010', 'position': '40,30,0'}}],
        'controllers': [],
        'links': [
            {'type': 'wired', 'node1': 'ap1', 'node2': 's1',
             'params': trunk([10])},
            {'type': 'wired', 'node1': 'ap2', 'node2': 's1',
             'params': trunk([20])},
            {'type': 'wired', 'node1': 's1', 'node2': 'r1',
             'params': trunk([10, 20])},
            {'type': 'wired', 'node1': 's1', 'node2': 'dhcp2',
             'params': {'x': {'vlan': {'mode': 'access', 'vlan': 20}}}},
            {'type': 'wifi', 'node1': 'sta1', 'node2': 'ap1'},
            {'type': 'wifi', 'node1': 'sta2', 'node2': 'ap2'}],
        'start': {'ap1': [], 'ap2': [], 's1': []},
        'vlans': [{'id': vid, 'name': name, 'subnet': subnet,
                   'gateway': subnet.replace('0/24', '1'), 'router': 'r1',
                   'dhcp': 'd-' + name} for name, vid, _, subnet in VLANS],
        'dhcp': [{'name': 'd-' + name, 'software': software[name],
                  'node': 'r1' if name == 'staff' else 'dhcp2', 'vlan': name,
                  'range': [subnet.replace('0/24', '100'),
                            subnet.replace('0/24', '150')],
                  'lease_s': 600} for name, _, _, subnet in VLANS],
    }


def addresses(node):
    out = node.cmd('ip -j -4 addr show dev %s-wlan0' % node.name)
    try:
        return [ipaddress.ip_interface('%s/%s' % (a['local'], a['prefixlen']))
                for e in json.loads(out) for a in e.get('addr_info', [])]
    except ValueError:
        return []


def run(build_network, label, staff_sw, guest_sw, wait_s=30):
    subprocess.run(['mn', '-c'], capture_output=True)
    net = build_network(topology(staff_sw, guest_sw), validate=False)
    ok = True
    try:
        plan = (('sta1', staff_sw, VLANS[0][3]), ('sta2', guest_sw, VLANS[1][3]))
        deadline = time.time() + wait_s
        while time.time() < deadline and not all(
                any(a.ip in ipaddress.ip_network(subnet)
                    for a in addresses(net.get(s))) for s, _, subnet in plan):
            time.sleep(1)
        for s, software, subnet in plan:
            node = net.get(s)
            got = [str(a) for a in addresses(node)
                   if a.ip in ipaddress.ip_network(subnet)]
            gateway = subnet.replace('0/24', '1')
            reply = node.cmd('ping -c2 -W1 %s' % gateway)
            answered = ' 0 received' not in reply and 'received' in reply
            passed = bool(got) and answered
            ok &= passed
            print('%s  run %s  %-9s %s got %s, gateway %s %s' % (
                'PASS' if passed else 'FAIL', label, software, s,
                ', '.join(got) or 'no address', gateway,
                'answers' if answered else 'does not answer'), flush=True)
        for p in getattr(getattr(net, 'wim_config', None), 'problems', []):
            print('      problem: %s' % p, flush=True)
    finally:
        net.stop()
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--run', choices=sorted(RUNS), action='append')
    a = ap.parse_args(argv)
    if os.geteuid() != 0:
        sys.exit('run as root: sudo python3 tests/live_dhcp_vlans.py')
    sys.path.insert(0, os.path.join(ROOT, 'src', 'top', 'libs'))
    from custom_edit import build_network
    ok = True
    for label in a.run or sorted(RUNS):
        ok &= run(build_network, label, *RUNS[label])
    print('ALL PASS' if ok else 'SOME FAILED')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
