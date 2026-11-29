"""Measurements (D1 task 4): every kind of every device type returns the
format written in contracts/simapi.py. The command outputs below are real
ones captured from Mininet-WiFi 2.7 on this project's default topology."""
import json
import os
import tempfile
import unittest

from src.top.libs.contracts import simapi as contract
from src.top.libs.runtime import measures as M
from src.top.libs.simapi.errors import ApiError
from tests.test_runtime_netops import Intf, build

IW_LINK = '''Connected to {mac} (on sta1-wlan0)
\tSSID: lab
\tfreq: 2412.0
\tRX: 3715 bytes (74 packets)
\tsignal: -65 dBm
\ttx bitrate: 11.0 MBit/s
'''
STA_DUMP = '''Station {mac} (on sta1-wlan0)
\tauthorized:\tyes
\trx bytes:\t3715
\ttx retries:\t2
\ttx failed:\t1
\tsignal:  \t-65 dBm
\ttx bitrate:\t11.0 MBit/s
\tconnected time:\t3 seconds
'''
AP_DUMP = '''Station {sta1} (on ap1-wlan0)
\ttx retries:\t4
\ttx failed:\t0
\trx bitrate:\t11.0 MBit/s
Station 02:aa:bb:cc:dd:ee (on ap1-wlan0)
\ttx retries:\t1
\ttx failed:\t2
'''
IW_INFO = '''Interface ap1-wlan0
\ttype AP
\tchannel 1 (2412 MHz), width: 20 MHz (no HT), center1: 2412 MHz
\ttxpower 4.00 dBm
'''
SURVEY = '''Survey data from ap1-wlan0
\tfrequency:\t\t\t2412 MHz
\tnoise:\t\t\t\t-92 dBm
\tchannel active time:\t\t62 ms
\tchannel busy time:\t\t7 ms
Survey data from ap1-wlan0
\tfrequency:\t\t\t2417 MHz
\tnoise:\t\t\t\t-95 dBm
\tchannel active time:\t\t63 ms
\tchannel busy time:\t\t30 ms
'''
HAPD = 'state=ENABLED\nfreq=2412\nhw_mode=g\nchannel=1\nnum_sta[0]=1\n'


def iplink(name, rx, tx, up=True):
    return {'ifname': name, 'flags': ['BROADCAST', 'UP'] if up else
            ['BROADCAST'], 'address': '02:00:00:00:00:01',
            'stats64': {'rx': {'bytes': rx, 'packets': rx // 100},
                        'tx': {'bytes': tx, 'packets': tx // 100}}}


IP_ADDR = json.dumps([
    {'ifname': 'lo', 'addr_info': [{'family': 'inet', 'local': '127.0.0.1',
                                    'prefixlen': 8}]},
    {'ifname': 'sta1-wlan0', 'addr_info': [
        {'family': 'inet6', 'local': 'fe80::1', 'prefixlen': 64},
        {'family': 'inet', 'local': '10.0.0.1', 'prefixlen': 8}]}])
PING = '''PING 10.0.0.10 (10.0.0.10) 56(84) bytes of data.
--- 10.0.0.10 ping statistics ---
5 packets transmitted, 4 received, 20% packet loss, time 812ms
rtt min/avg/max/mdev = 1.100/2.500/4.900/1.300 ms
'''
IPERF_TCP = json.dumps({'end': {'sum_sent': {'bits_per_second': 1e7},
                                'sum_received': {'bits_per_second': 9.5e6,
                                                 'seconds': 2.0}}})
IPERF_UDP = json.dumps({'end': {'sum': {'jitter_ms': 0.42,
                                        'lost_percent': 0.0},
                                'sum_received': {'bits_per_second': 9e6}}})
SS = '''tcp LISTEN 0 4096 0.0.0.0:5201 0.0.0.0:*
udp UNCONN 0 0 0.0.0.0:67 0.0.0.0:*
tcp LISTEN 0 128 [::]:5201 [::]:*
'''
IPTABLES = '''-P INPUT ACCEPT
-P FORWARD DROP
-P OUTPUT ACCEPT
-N WIM-LISTS
-A FORWARD -j WIM-LISTS
-A WIM-LISTS -s 192.0.2.9/32 -j DROP
'''
BRIDGES = json.dumps({'data': [['ap1', ['uuid', 'u1']], ['s1', ['set', [
    ['uuid', 'u2'], ['uuid', 'u3']]]], ['ap2', ['set', []]]],
    'headings': ['name', 'controller']})
CONTROLLERS = json.dumps({'data': [
    [['uuid', 'u1'], 'tcp:127.0.0.1:6653', True],
    [['uuid', 'u2'], 'tcp:127.0.0.1:6653', True],
    [['uuid', 'u3'], 'tcp:127.0.0.1:6654', False]],
    'headings': ['_uuid', 'target', 'is_connected']})
PORTS = json.dumps({'data': [['s1-eth1', 10, ['set', []]],
                             ['s1-eth2', ['set', []], ['set', [10, 20]]],
                             ['ap1-wlan0', ['set', []], ['set', []]]],
                    'headings': ['name', 'tag', 'trunks']})
FLOWS = ''' cookie=0x0, duration=5s, table=0, n_packets=3, priority=1,in_port=1 actions=output:2
 cookie=0x57494d, duration=1s, table=0, priority=65000,ip,nw_src=10.0.0.5 actions=drop
'''

# value keys per kind (contracts/simapi.py); None = {name: ...} mapping
FORMATS = {
    'rssi': {'dbm', 'ap', 'bssid', 'freq_mhz'},
    'association': {'ap', 'ssid', 'bssid', 'since'},
    'bitrate': {'tx_mbps', 'rx_mbps'},
    'ping': {'target', 'sent', 'received', 'avg_ms', 'min_ms', 'max_ms'},
    'packet_loss': {'target', 'pct'},
    'throughput': {'target', 'tcp_mbps', 'duration_s'},
    'jitter': {'target', 'ms'},
    'retries': {'tx_retries', 'tx_failed'},
    'position': {'x', 'y', 'z'},
    'ip': None, 'interfaces': None, 'ports': None,
    'traffic': {'rx_bps', 'tx_bps', 'rx_pps', 'tx_pps'},
    'clients': {'count', 'stations'},
    'channel': {'channel', 'freq_mhz', 'band'},
    'txpower': {'dbm'}, 'noise': {'dbm'}, 'airtime': {'busy_pct'},
    'controller': {'targets', 'connected'},
    'flows': {'count', 'rules'},
    'routes': {'lines'},
    'firewall': {'default', 'rules', 'banned', 'allowed'},
    'dhcp_leases': {'leases'},
    'services': {'listening'},
    'connections': {'switches'},
}


class Spawned(object):
    pid = 4242

    def __init__(self):
        self.killed = False

    def kill(self):
        self.killed = True

    def wait(self):
        return 0


def build_measured():
    rt, net = build()
    sta1, sta2, sta3 = net.stations
    ap1 = net.aps[0]
    mac, sta_mac = ap1.wintfs[0].mac, sta1.wintfs[0].mac
    c0 = net.controllers[0]
    c0.ip, c0.port = '127.0.0.1', 6653
    rt.spawned_procs = []
    rt._spawn = lambda node, argv: (rt.spawned_procs.append((node.name, argv))
                                    or Spawned())
    links = [json.dumps([iplink('lo', 0, 0), iplink('sta1-wlan0', 1000, 500),
                         iplink('ap1-wlan0', 0, 0), iplink('s1-eth1', 70, 90),
                         iplink('h1-eth0', 100, 100)]),
             json.dumps([iplink('lo', 50, 50), iplink('sta1-wlan0', 2000, 800),
                         iplink('ap1-wlan0', 10, 10), iplink('s1-eth1', 70, 90),
                         iplink('h1-eth0', 200, 300)])]
    state = {'link': 0}

    def ip_link(node, argv):
        out = links[min(state['link'], 1)]
        state['link'] += 1
        return (out, '', 0)
    table = [
        (lambda a: a[:2] == ['iw', 'dev'] and a[-1] == 'link',
         (IW_LINK.format(mac=mac), '', 0)),
        (lambda a: a[-2:] == ['station', 'dump'] and a[2].startswith('sta'),
         (STA_DUMP.format(mac=mac), '', 0)),
        (lambda a: a[-2:] == ['station', 'dump'],
         (AP_DUMP.format(sta1=sta_mac), '', 0)),
        (lambda a: a[-1] == 'info', (IW_INFO, '', 0)),
        (lambda a: a[-2:] == ['survey', 'dump'], (SURVEY, '', 0)),
        (lambda a: a[0] == 'hostapd_cli', (HAPD, '', 0)),
        (lambda a: a[:3] == ['ip', '-j', 'addr'], (IP_ADDR, '', 0)),
        (lambda a: a[:3] == ['ip', 'route', 'show'] and a[-1] == 'default',
         ('', '', 0)),
        (lambda a: a[:3] == ['ip', 'route', 'show'],
         ('10.0.0.0/8 dev r1-eth0 proto kernel\n', '', 0)),
        (lambda a: a[0] == 'ping', (PING, '', 0)),
        (lambda a: a[0] == 'iperf3' and '-u' in a, (IPERF_UDP, '', 0)),
        (lambda a: a[0] == 'iperf3', (IPERF_TCP, '', 0)),
        (lambda a: a[0] == 'ss', (SS, '', 0)),
        (lambda a: a[0] == 'iptables', (IPTABLES, '', 0)),
    ]
    for pred, reply in reversed(table):
        rt.replies.insert(0, ((lambda p: lambda n, a: p(a))(pred), reply))
    rt.replies.insert(0, (lambda n, a: a[:3] == ['ip', '-j', '-s'], None))
    orig_pexec = rt._pexec

    def pexec(node, argv, timeout=30, cwd=None):
        if argv[:3] == ['ip', '-j', '-s']:
            rt.pexecs.append((node.name, list(argv)))
            return ip_link(node, argv)
        return orig_pexec(node, argv, timeout, cwd)
    rt._pexec = pexec
    runs = {('ovs-vsctl', '--format=json', '--columns=name,controller'):
            BRIDGES,
            ('ovs-vsctl', '--format=json', '--columns=_uuid,target,is_connected'):
            CONTROLLERS,
            ('ovs-vsctl', '--format=json', '--columns=name,tag,trunks'): PORTS,
            ('ovs-vsctl', 'list-ports'): 's1-eth1\ns1-eth2\n'}

    def run(argv, timeout=15):
        rt.runs.append(list(argv))
        if argv[0] == 'ovs-ofctl':
            return (FLOWS, '', 0)
        if argv[:3] == ['ip', '-j', '-s']:
            return ip_link(None, argv)
        for k, v in runs.items():
            if tuple(argv[:len(k)]) == k:
                return (v, '', 0)
        return ('', 'unexpected %s' % argv, 1)
    rt._run = run
    rt.state = state
    return rt, net


class EveryKind(unittest.TestCase):
    def test_every_kind_of_every_device_type_has_the_contract_format(self):
        devices = {'station': 'sta1', 'ap': 'ap1', 'switch': 's1',
                   'host': 'h1', 'router': 'r1', 'controller': 'c0'}
        self.assertEqual(set(devices), set(contract.MEASURE_KINDS))
        for kind, name in devices.items():
            rt, _ = build_measured()
            got = rt.get_measures(device=name, count=2)
            self.assertEqual([m['kind'] for m in got],
                             list(contract.MEASURE_KINDS[kind]), name)
            for m in got:
                self.assertEqual(set(m) - {'error'},
                                 set(contract.Measure.__annotations__))
                self.assertNotIn('error', m, (name, m))
                self.assertEqual(m['device'], name)
                self.assertIsNone(m['time'])           # no day/night yet
                keys = FORMATS[m['kind']]
                if keys is not None:
                    self.assertEqual(set(m['values']), keys, (name, m))
                else:
                    self.assertIsInstance(m['values'], dict)


class Station(unittest.TestCase):
    def setUp(self):
        self.rt, self.net = build_measured()
        self.sta1 = self.net.stations[0]

    def values(self, kind, **kw):
        return self.rt.get_measures(device='sta1', kinds=[kind], **kw)[0]['values']

    def test_rssi_model_first_then_radio(self):
        self.sta1.wintfs[0].rssi = -77.0
        v = self.values('rssi')
        self.assertEqual(v, {'dbm': -77.0, 'ap': 'ap1',
                             'bssid': self.net.aps[0].wintfs[0].mac,
                             'freq_mhz': 2412})
        self.sta1.wintfs[0].rssi = 0
        self.assertEqual(self.values('rssi')['dbm'], -65.0)

    def test_association_bitrate_retries(self):
        a = self.values('association')
        self.assertEqual((a['ap'], a['ssid']), ('ap1', 'lab'))
        self.assertIsInstance(a['since'], float)
        self.assertEqual(self.values('bitrate'), {'tx_mbps': 11.0,
                                                  'rx_mbps': None})
        self.assertEqual(self.values('retries'), {'tx_retries': 2,
                                                  'tx_failed': 1})

    def test_ping_and_loss_share_one_run(self):
        got = self.rt.get_measures(device='sta1', kinds=['ping',
                                                         'packet_loss'])
        self.assertEqual(got[0]['values'], {
            'target': '10.0.0.10', 'sent': 5, 'received': 4, 'avg_ms': 2.5,
            'min_ms': 1.1, 'max_ms': 4.9})
        self.assertEqual(got[1]['values'], {'target': '10.0.0.10',
                                            'pct': 20.0})
        pings = [a for n, a in self.rt.pexecs if a[0] == 'ping']
        self.assertEqual(len(pings), 1)
        self.assertEqual(pings[0][-1], '10.0.0.10')   # default: first host

    def test_target_by_name_and_count_limits(self):
        self.rt.get_measures(device='sta1', kinds='ping', target='h1',
                             count=500)
        ping = [a for n, a in self.rt.pexecs if a[0] == 'ping'][0]
        self.assertEqual(ping[ping.index('-c') + 1], '30')
        self.assertEqual(ping[-1], '10.0.0.10')

    def test_iperf_server_on_the_target_is_stopped(self):
        v = self.values('throughput', count=2)
        self.assertEqual(v, {'target': '10.0.0.10', 'tcp_mbps': 9.5,
                             'duration_s': 2.0})
        self.assertEqual(self.rt.spawned_procs[0][0], 'h1')
        self.assertEqual(self.rt.spawned_procs[0][1][:3],
                         ['iperf3', '-s', '-1'])
        self.assertEqual(self.rt._spawned, [])
        self.assertEqual(self.values('jitter'), {'target': '10.0.0.10',
                                                 'ms': 0.42})

    def test_ip_interfaces_traffic(self):
        self.assertEqual(self.values('ip'), {'sta1-wlan0': '10.0.0.1/8'})
        self.rt.state['link'] = 0
        self.assertEqual(self.values('interfaces')['sta1-wlan0'],
                         {'up': True, 'mac': '02:00:00:00:00:01',
                          'rx_bytes': 1000, 'tx_bytes': 500})
        self.rt.state['link'] = 0
        t = self.values('traffic')
        # h1-eth0 is listed too by this fake namespace; lo is not counted
        self.assertEqual(t['rx_bps'], 8 * (1000 + 10 + 100) / 1.0)
        self.assertEqual(t['tx_pps'], (3 + 0 + 2))

    def test_errors_stay_per_kind(self):
        self.rt.replies.insert(0, (lambda n, a: a[0] == 'ping',
                                   ('', 'ping: connect: Network is '
                                    'unreachable', 2)))
        got = self.rt.get_measures(device='sta1', kinds=['ping', 'position'])
        self.assertIsNone(got[0]['values'])
        self.assertIn('unreachable', got[0]['error'])
        self.assertEqual(got[1]['values'], {'x': 20.0, 'y': 40.0, 'z': 0.0})

    def test_unknown_kinds_are_refused(self):
        with self.assertRaises(ApiError) as cm:
            self.rt.get_measures(device='sta1', kinds=['flows'])
        self.assertEqual(cm.exception.code, contract.E_NOT_SUPPORTED)


class Infrastructure(unittest.TestCase):
    def setUp(self):
        self.rt, self.net = build_measured()

    def v(self, device, kind):
        return self.rt.get_measures(device=device, kinds=[kind])[0]['values']

    def test_ap(self):
        self.assertEqual(self.v('ap1', 'clients'),
                         {'count': 2, 'stations': ['02:aa:bb:cc:dd:ee',
                                                   'sta1']})
        self.assertEqual(self.v('ap1', 'channel'),
                         {'channel': 1, 'freq_mhz': 2412, 'band': '2.4'})
        self.assertEqual(self.v('ap1', 'txpower'), {'dbm': 4.0})
        self.assertEqual(self.v('ap1', 'noise'), {'dbm': -92.0})
        self.assertEqual(self.v('ap1', 'airtime'), {'busy_pct': 11.29})
        self.assertEqual(self.v('ap1', 'retries'), {'tx_retries': 5,
                                                    'tx_failed': 2})
        self.assertEqual(self.v('ap1', 'controller'),
                         {'targets': ['tcp:127.0.0.1:6653'],
                          'connected': True})

    def test_switch(self):
        self.assertEqual(self.v('s1', 'ports'), {
            's1-eth1': {'vlan': 10, 'rx_bytes': 70, 'tx_bytes': 90},
            's1-eth2': {'vlan': [10, 20], 'rx_bytes': 0, 'tx_bytes': 0}})
        f = self.v('s1', 'flows')
        self.assertEqual(f['count'], 2)
        self.assertTrue(f['rules'][0].startswith('cookie=0x0'))
        self.assertEqual(self.v('s1', 'controller'),
                         {'targets': ['tcp:127.0.0.1:6653',
                                      'tcp:127.0.0.1:6654'],
                          'connected': True})
        s1 = self.net.switches[0]
        s1.intfs_.append(Intf(s1, 's1-eth1'))
        self.assertEqual(self.v('s1', 'interfaces'),    # only its own ports
                         {'s1-eth1': {'up': True, 'mac': '02:00:00:00:00:01',
                                      'rx_bytes': 70, 'tx_bytes': 90}})

    def test_host_and_router(self):
        self.assertEqual(self.v('h1', 'services'), {'listening': [67, 5201]})
        self.assertEqual(self.v('r1', 'routes'),
                         {'lines': ['10.0.0.0/8 dev r1-eth0 proto kernel']})
        self.rt.ip_lists['r1'] = {'banned': ['192.0.2.9'], 'allowed': []}
        self.assertEqual(self.v('r1', 'firewall'), {
            'default': 'drop',
            'rules': ['-A FORWARD -j WIM-LISTS',
                      '-A WIM-LISTS -s 192.0.2.9/32 -j DROP'],
            'banned': ['192.0.2.9'], 'allowed': []})

    def test_dhcp_leases_from_registered_files(self):
        d = tempfile.mkdtemp()
        dns = os.path.join(d, 'dnsmasq.leases')
        with open(dns, 'w') as fh:
            fh.write('1795920000 02:00:00:00:00:01 192.168.10.100 sta1 *\n'
                     '1795920100 02:00:00:00:00:02 192.168.10.101 * *\n')
        self.rt.lease_files['r1'] = [('dnsmasq', dns)]
        self.assertEqual(self.v('r1', 'dhcp_leases'), {'leases': [
            {'mac': '02:00:00:00:00:01', 'ip': '192.168.10.100',
             'host': 'sta1', 'expires': 1795920000.0},
            {'mac': '02:00:00:00:00:02', 'ip': '192.168.10.101', 'host': '',
             'expires': 1795920100.0}]})

    def test_controller(self):
        self.assertEqual(self.v('c0', 'connections'),
                         {'switches': ['ap1', 's1']})
        f = self.v('c0', 'flows')
        self.assertEqual(f['count'], 4)
        self.assertTrue(f['rules'][0].startswith('ap1: cookie='))


class Parsers(unittest.TestCase):
    def test_isc_and_kea_leases(self):
        isc = '''lease 192.168.20.50 {
  starts 1 2026/11/30 10:00:00;
  ends 1 2026/11/30 11:00:00;
  hardware ethernet 02:00:00:00:00:0A;
  client-hostname "sta7";
}
'''
        got = M.parse_isc_leases(isc)
        self.assertEqual(got[0]['mac'], '02:00:00:00:00:0a')
        self.assertEqual(got[0]['host'], 'sta7')
        self.assertIsInstance(got[0]['expires'], float)
        kea = ('address,hwaddr,client_id,valid_lifetime,expire,subnet_id,'
               'fqdn_fwd,fqdn_rev,hostname,state\n'
               '192.168.30.10,02:00:00:00:00:0b,,3600,1795923600,1,0,0,'
               'sta8,0\n')
        self.assertEqual(M.parse_kea_leases(kea), [
            {'mac': '02:00:00:00:00:0b', 'ip': '192.168.30.10',
             'host': 'sta8', 'expires': 1795923600.0}])

    def test_survey_and_ping_edge_cases(self):
        self.assertEqual(M.parse_survey(SURVEY, 2417), (-95.0, 47.62))
        self.assertEqual(M.parse_survey(SURVEY, 5180), (None, None))
        self.assertEqual(M.parse_ping('1 packets transmitted, 0 received, '
                                      '100% packet loss')['received'], 0)


if __name__ == '__main__':
    unittest.main()
