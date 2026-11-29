"""Network operations (D1 task 3) against a fake network and a fake
system: every command the runtime would run is recorded, nothing runs."""
import os
import signal
import tempfile
import unittest
from types import SimpleNamespace
import itertools

_MACS = itertools.count(1)

from src.top.libs.contracts import simapi as contract
from src.top.libs.runtime import Runtime
from src.top.libs.runtime import netops
from src.top.libs.simapi.errors import ApiError


class Intf(object):
    def __init__(self, node, name, **kw):
        self.node, self.name, self.id = node, name, 0
        self.ip, self.mac = None, '02:00:00:00:%02x:%02x' % divmod(
            next(_MACS), 256)            # unique: a clash mixed up APs
        self.associatedTo, self.associatedStations = None, []
        self.mode, self.channel, self.freq, self.range = 'g', 1, 2.412, 40
        self.ssid = 'lab'
        self.__dict__.update(kw)

    def setDisconnected(self, ap_intf):
        self.associatedTo = None
        if self in ap_intf.associatedStations:
            ap_intf.associatedStations.remove(self)


class Node(object):
    inNamespace = True

    def __init__(self, name, pos=None, wireless=False, pid=None, **params):
        self.name, self.params, self.pid = name, params, pid
        self.position = list(pos) if pos else None
        self.waiting = False
        self.wintfs, self.intfs_ = {}, []
        self.calls = []
        if wireless:
            w = Intf(self, '%s-wlan0' % name)
            self.wintfs[0] = w
            self.intfs_.append(w)

    def intfList(self):
        return list(self.intfs_)

    def setPosition(self, pos):
        self.position = [float(c) for c in pos.split(',')]

    def setAssociation(self, ap, intf=None):
        self.calls.append(('setAssociation', ap.name, intf))
        mine, theirs = self.wintfs[0], ap.wintfs[0]
        mine.associatedTo = theirs
        theirs.associatedStations.append(mine)

    def setChannel(self, channel, intf=None):
        self.calls.append(('setChannel', channel, intf))


class OVSAP(Node):
    inNamespace = False
    protocols = 'OpenFlow13'


class OVSSwitch(Node):
    inNamespace = False
    protocols = None


class UserAP(Node):
    inNamespace = False


def link(sta, ap):
    sta.wintfs[0].associatedTo = ap.wintfs[0]
    ap.wintfs[0].associatedStations.append(sta.wintfs[0])


class FakeRuntime(Runtime):
    """Runtime with the system replaced by recorders."""

    def __init__(self, *a, **kw):
        self.pexecs, self.runs, self.killed = [], [], []
        self.procs = {}
        self.wpa = set()
        self.replies = []               # (predicate(node, argv), (out, err, code))
        Runtime.__init__(self, *a, **kw)

    def _pexec(self, node, argv, timeout=30, cwd=None):
        self.pexecs.append((node.name, list(argv)))
        for pred, reply in self.replies:
            if pred(node, argv):
                return reply
        return ('', '', 0)

    def _run(self, argv, timeout=15):
        self.runs.append(list(argv))
        return ('', '', 0)

    def _processes(self):
        return dict(self.procs)

    def _kill(self, pid, sig=signal.SIGTERM):
        self.killed.append(pid)
        self.procs.pop(pid, None)
        return True

    def _sleep(self, s):
        pass

    def _wpa_socket(self, intf):
        return intf.name in self.wpa


def build(data=None):
    ap1 = OVSAP('ap1', (30, 50, 0), wireless=True, pid=50)
    ap2 = OVSAP('ap2', (90, 50, 0), wireless=True, pid=51)
    ap2.wintfs[0].channel = 6
    sta1 = Node('sta1', (20, 40, 0), wireless=True, pid=100)
    sta2 = Node('sta2', (40, 60, 0), wireless=True, pid=101)
    sta3 = Node('sta3', (95, 55, 0), wireless=True, pid=102)
    h1 = Node('h1', pid=110)
    h1.intfs_.append(Intf(h1, 'h1-eth0', ip='10.0.0.10'))
    r1 = Node('r1', pid=111)
    s1 = OVSSwitch('s1', pid=120)
    c0 = Node('c0', pid=130)
    for i, s in enumerate((sta1, sta2, sta3), 1):
        s.wintfs[0].ip = '10.0.0.%d' % i
    link(sta1, ap1)
    link(sta3, ap2)
    net = SimpleNamespace(aps=[ap1, ap2], stations=[sta1, sta2, sta3],
                          cars=[], hosts=[h1, r1], switches=[s1],
                          controllers=[c0])
    data = data or {'hosts': [{'name': 'r1', 'x': {'role': 'router'}}]}
    rt = FakeRuntime(net, data=data, walls=[])
    return rt, net


class Refresh(unittest.TestCase):
    def setUp(self):
        self.rt, self.net = build()
        self.sta1, self.sta2, self.sta3 = self.net.stations
        self.ap1, self.ap2 = self.net.aps

    def test_stops_traffic_from_node_shells_only(self):
        self.rt.procs = {
            200: (100, ['ping', '10.0.0.10']),          # sta1: ping h1 &
            201: (100, ['bash', '-c', 'x']),            # sta1: a script
            202: (201, ['/usr/bin/iperf3', '-c', 'h1']),  # ... running iperf
            203: (110, ['iperf3', '-s']),               # h1: server, kept
            204: (1, ['ping', '8.8.8.8']),              # not in a node
            205: (110, ['sleep', '100']),               # not traffic
        }
        out = self.rt.refresh_network()
        self.assertEqual(sorted(self.rt.killed), [200, 202])
        self.assertEqual(sorted(out['stopped']),
                         ['sta1:iperf3(202)', 'sta1:ping(200)'])

    def test_problems_and_fixes(self):
        self.sta1.position = [100, 40, 0]           # 70 m from ap1 (range 40)
        self.sta2.position = [35, 55, 0]            # in range, not connected
        self.net.hosts[0].intfs_[0].ip = '10.0.0.3'  # h1 duplicates sta3
        self.ap2.wintfs[0].channel = 36             # 5 GHz channel, mode g
        out = self.rt.refresh_network()
        problems = dict((p['device'], []) for p in out['problems'])
        for p in out['problems']:
            problems[p['device']].append(p['problem'])
        self.assertIn('beyond its 40 m range', problems['sta1'][0])
        self.assertIn('not connected although ap1 is in range',
                      problems['sta2'][0])
        self.assertIn('IP 10.0.0.3 is also used by h1', problems['sta3'][0])
        self.assertIn('also used by sta3', problems['h1'][0])
        self.assertIn('channel 36 (5 GHz) does not match mode g (2.4 GHz)',
                      ' '.join(problems['ap2']))
        self.assertEqual(out['fixed'], [{'device': 'sta1',
                                         'action': 'disconnected from ap1'}])
        self.assertIsNone(self.sta1.wintfs[0].associatedTo)
        self.assertEqual(self.ap1.wintfs[0].associatedStations, [])
        self.assertIn(('sta1', ['iw', 'dev', 'sta1-wlan0', 'disconnect']),
                      self.rt.pexecs)

    def test_station_in_a_wall(self):
        self.rt._walls = [{'name': 'w1', 'x': 20.0, 'y': 40.0, 'length': 4.0,
                           'thickness': 1.0, 'rotation': 0.0}]
        out = self.rt.refresh_network()
        self.assertIn({'device': 'sta1', 'problem': 'inside wall w1'},
                      out['problems'])

    def test_hooks_pause_routines(self):
        self.rt.refresh_hooks.append(lambda: ['sta2'])
        self.assertIn('routine:sta2', self.rt.refresh_network()['stopped'])

    def test_clean_network_has_no_problems(self):
        self.sta2.position = [60, 100, 0]           # out of every AP's range
        out = self.rt.refresh_network()
        self.assertEqual(out, {'stopped': [], 'problems': [], 'fixed': []})


class IpLists(unittest.TestCase):
    def setUp(self):
        self.rt, self.net = build()

    def flows(self):
        return [r[-1] for r in self.rt.runs if r[3] == 'add-flow']

    def test_ban_on_an_ovs_ap(self):
        self.assertEqual(self.rt.ban_ip(device='ap1', ip='10.0.0.5/32'),
                         ['10.0.0.5'])
        self.assertEqual(self.rt.runs[0], ['ovs-ofctl', '-O', 'OpenFlow13',
                                           'del-flows', 'ap1',
                                           'cookie=0x57494d/-1'])
        self.assertEqual(self.flows(), [
            'cookie=0x57494d,priority=65000,ip,nw_src=10.0.0.5,actions=drop',
            'cookie=0x57494d,priority=65000,ip,nw_dst=10.0.0.5,actions=drop'])
        self.assertIsNotNone(self.rt.last_refresh)       # change -> refresh
        self.assertEqual(self.rt.ban_ip(device='ap1', ip='10.0.1.0/24'),
                         ['10.0.0.5', '10.0.1.0/24'])
        self.assertEqual(self.rt.ban_ip(device='ap1', ip='10.0.0.5'),
                         ['10.0.0.5', '10.0.1.0/24'])    # no duplicates
        self.assertEqual(self.rt.get_ip_list(device='ap1', which='banned'),
                         ['10.0.0.5', '10.0.1.0/24'])
        self.assertEqual(self.rt.unban_ip(device='ap1', ip='10.0.0.5'),
                         ['10.0.1.0/24'])

    def test_whitelist_on_a_switch(self):
        self.rt.allow_ip(device='s1', ip='10.0.0.10')
        self.assertEqual(self.rt.runs[0][2], netops.OF_ALL)  # no protocols set
        flows = self.flows()
        self.assertIn('cookie=0x57494d,priority=64900,udp,tp_dst=67,'
                      'actions=NORMAL', flows)
        self.assertIn('cookie=0x57494d,priority=64800,ip,nw_dst=10.0.0.10,'
                      'actions=NORMAL', flows)
        self.assertEqual(flows[-1], 'cookie=0x57494d,priority=64700,ip,'
                                    'actions=drop')
        self.rt.runs.clear()
        self.assertEqual(self.rt.disallow_ip(device='s1', ip='10.0.0.10'), [])
        self.assertEqual(self.flows(), [])               # all removed

    def test_router_uses_iptables_in_its_namespace(self):
        self.rt.replies.append((lambda n, a: '-C' in a, ('', 'no', 1)))
        self.rt.ban_ip(device='r1', ip='192.0.2.9')
        cmds = [a for n, a in self.rt.pexecs if n == 'r1']
        self.assertEqual(cmds[0], ['iptables', '-w', '-N', 'WIM-LISTS'])
        self.assertEqual(cmds[1], ['iptables', '-w', '-F', 'WIM-LISTS'])
        self.assertIn(['iptables', '-w', '-I', 'FORWARD', '1', '-j',
                       'WIM-LISTS'], cmds)
        self.assertIn(['iptables', '-w', '-A', 'WIM-LISTS', '-s', '192.0.2.9',
                       '-j', 'DROP'], cmds)
        self.assertEqual(self.rt.runs, [])               # no ovs-ofctl

    def test_errors(self):
        with self.assertRaises(ApiError) as cm:
            self.rt.ban_ip(device='ap1', ip='not-an-ip')
        self.assertEqual(cm.exception.code, -32602)
        with self.assertRaises(ApiError) as cm:
            self.rt.get_ip_list(device='ap1', which='grey')
        self.assertEqual(cm.exception.code, -32602)
        with self.assertRaises(ApiError) as cm:
            self.rt.ban_ip(device='nope', ip='10.0.0.1')
        self.assertEqual(cm.exception.code, contract.E_NO_DEVICE)

    def test_user_space_ap_is_not_supported(self):
        self.net.aps.append(UserAP('ap9', (0, 0, 0), wireless=True))
        with self.assertRaises(ApiError) as cm:
            self.rt.ban_ip(device='ap9', ip='10.0.0.1')
        self.assertEqual(cm.exception.code, contract.E_NOT_SUPPORTED)

    def test_lists_from_the_topology(self):
        rt, _ = build({'firewalls': [{'node': 'ap1', 'banned': ['10.0.0.7'],
                                      'allowed': ['bad']}],
                       'hosts': [{'name': 'r1', 'x': {
                           'role': 'router',
                           'firewall': {'allowed': ['10.0.0.0/8']}}}]})
        self.assertEqual(rt.get_ip_list(device='ap1', which='banned'),
                         ['10.0.0.7'])
        self.assertEqual(rt.get_ip_list(device='ap1', which='allowed'), [])
        self.assertEqual(rt.get_ip_list(device='r1', which='allowed'),
                         ['10.0.0.0/8'])
        self.assertEqual(rt.get_stats(device='r1')['ip_lists'],
                         {'banned': [], 'allowed': ['10.0.0.0/8']})


class Associations(unittest.TestCase):
    def setUp(self):
        self.rt, self.net = build()
        self.sta1, self.sta2, self.sta3 = self.net.stations
        self.ap1, self.ap2 = self.net.aps

    def test_force_disconnect_stays_off(self):
        self.rt.wpa.add('sta1-wlan0')
        self.assertTrue(self.rt.force_disconnect(station='sta1'))
        self.assertIn(('sta1', ['wpa_cli', '-i', 'sta1-wlan0', 'disconnect']),
                      self.rt.pexecs)
        self.assertIsNone(self.sta1.wintfs[0].associatedTo)
        self.assertNotIn('sta1', [p['device'] for p in
                                  self.rt.last_refresh['problems']])
        self.assertTrue(self.rt.get_stats(device='sta1')['forced_off'])
        self.assertFalse(self.rt.force_disconnect(station='sta2'))  # was off

    def test_force_connect(self):
        mac = self.ap1.wintfs[0].mac
        self.rt.replies.append((lambda n, a: a[-1] == 'link',
                                ('Connected to %s (on sta2-wlan0)\n' % mac,
                                 '', 0)))
        self.rt.forced_off.add('sta2')
        self.assertTrue(self.rt.force_connect(station='sta2', ap='ap1'))
        self.assertEqual(self.sta2.calls, [('setAssociation', 'ap1',
                                            'sta2-wlan0')])
        self.assertNotIn('sta2', self.rt.forced_off)

    def test_force_connect_reports_failure(self):
        self.assertFalse(self.rt.force_connect(station='sta2', ap='ap1'))

    def test_force_connect_refusals(self):
        with self.assertRaises(ApiError) as cm:
            self.rt.force_connect(station='sta2', ap='ap2')   # 50 m > 40 m
        self.assertEqual(cm.exception.code, -32000)
        self.assertIn('out of range', cm.exception.message)
        self.sta2.waiting = True
        with self.assertRaises(ApiError) as cm:
            self.rt.force_connect(station='sta2', ap='ap1')
        self.assertEqual(cm.exception.code, contract.E_BUSY)
        with self.assertRaises(ApiError) as cm:
            self.rt.force_connect(station='ap1', ap='ap2')
        self.assertEqual(cm.exception.code, contract.E_NO_DEVICE)
        with self.assertRaises(ApiError) as cm:
            self.rt.force_connect(station='sta1', ap='ap1', ssid='other')
        self.assertEqual(cm.exception.code, contract.E_NO_DEVICE)


class Commands(unittest.TestCase):
    def test_run_commands_outside_the_cli_shell(self):
        rt, net = build()
        rt.replies.append((lambda n, a: a[-1] == 'ip -br a',
                           ('lo UNKNOWN\n', '', 0)))
        rt.replies.append((lambda n, a: a[-1] == 'false', ('', '', 1)))
        net.hosts[0].waiting = True                 # the CLI is busy: fine
        self.assertEqual(rt.run_commands(device='h1',
                                         commands=['ip -br a', 'false']),
                         ['lo UNKNOWN', '[exit 1]'])
        self.assertEqual(rt.pexecs[0], ('h1', ['sh', '-c', 'ip -br a']))
        self.assertEqual(rt.run_commands(device='h1', commands='true'), [''])


class ChannelBand(unittest.TestCase):
    def setUp(self):
        self.rt, self.net = build()
        self.ap1 = self.net.aps[0]
        self.rt.replies.append(None)            # hostapd_cli status, below
        self.status(2412)

    def status(self, mhz):
        self.rt.replies[-1] = (lambda n, a: a[-1] == 'status',
                               ('state=ENABLED\nfreq=%s\n' % mhz, '', 0))

    def test_set_channel(self):
        self.status(2437)
        self.assertTrue(self.rt.set_channel(ap='ap1', channel=6))
        self.assertEqual(self.ap1.calls, [('setChannel', 6, 'ap1-wlan0')])
        w = self.ap1.wintfs[0]
        self.assertEqual((w.channel, w.freq), (6, 2.437))
        sta1 = self.net.stations[0].wintfs[0]
        self.assertEqual((sta1.channel, sta1.freq), (6, 2.437))  # follows
        self.assertIsNotNone(self.rt.last_refresh)
        # sta1's radio did not follow the switch: associated again
        self.assertEqual(self.net.stations[0].calls,
                         [('setAssociation', 'ap1', 'sta1-wlan0')])

    def test_set_channel_leaves_followers_alone(self):
        self.status(2437)
        mac = self.ap1.wintfs[0].mac
        self.rt.replies.insert(0, (lambda n, a: a[-1] == 'link', (
            'Connected to %s (on sta1-wlan0)\n\tfreq: 2437.0\n' % mac, '', 0)))
        self.assertTrue(self.rt.set_channel(ap='ap1', channel=6))
        self.assertEqual(self.net.stations[0].calls, [])

    def test_set_channel_refuses_another_band(self):
        with self.assertRaises(ApiError) as cm:
            self.rt.set_channel(ap='ap1', channel=36)
        self.assertEqual(cm.exception.code, -32602)
        self.assertIn('set_band', cm.exception.message)
        with self.assertRaises(ApiError):
            self.rt.set_channel(ap='sta1', channel=6)

    def test_set_band_restarts_hostapd(self):
        tmp = tempfile.mkdtemp()
        conf = os.path.join(tmp, 'mn%d_ap1-wlan1.apconf' % os.getpid())
        with open(conf, 'w') as fh:
            fh.write('interface=ap1-wlan1\nssid=lab\nhw_mode=g\nchannel=1\n')
        self.rt._apconf = lambda ap, intf: conf
        self.rt.procs = {300: (1, ['hostapd', '-B', os.path.basename(conf)]),
                         301: (1, ['hostapd', '-B', 'mnX_ap2-wlan1.apconf'])}
        self.status(5180)
        self.assertTrue(self.rt.set_band(ap='ap1', band='5'))
        self.assertEqual(self.rt.killed, [300])           # only ap1's hostapd
        self.assertIn(('ap1', ['hostapd', '-B', conf]), self.rt.pexecs)
        with open(conf) as fh:
            text = fh.read()
        self.assertIn('channel=36\n', text)
        self.assertIn('hw_mode=a\n', text)
        self.assertIn('country_code=US\n', text)
        self.assertNotIn('channel=1\n', text)
        w = self.ap1.wintfs[0]
        self.assertEqual((w.channel, w.mode, w.freq), (36, 'a', 5.18))
        self.assertEqual(self.net.stations[0].calls,      # re-associated
                         [('setAssociation', 'ap1', 'sta1-wlan0')])
        self.assertTrue(self.rt.set_band(ap='ap1', band='5 GHz'))  # no-op

    def test_set_band_picks_the_least_used_channel(self):
        self.rt._restart_hostapd = lambda ap, intf, ch, mode: (
            setattr(self, 'picked', (ch, mode)) or True)
        self.net.aps[1].wintfs[0].channel = 36
        self.net.aps[1].wintfs[0].mode = 'a'
        self.ap1.wintfs[0].mode = 'n2'
        self.assertTrue(self.rt.set_band(ap='ap1', band='5'))
        self.assertEqual(self.picked, (40, 'n'))
        with self.assertRaises(ApiError):
            self.rt.set_band(ap='ap1', band='6')


class Helpers(unittest.TestCase):
    def test_bands_and_frequencies(self):
        self.assertEqual(netops.band_of_mode('n'), '5')
        self.assertEqual(netops.band_of_mode('n2'), '2.4')
        self.assertEqual(netops.freq_ghz(11), 2.462)
        self.assertEqual(netops.freq_ghz(149), 5.745)
        self.assertEqual(netops.mode_for_band('g', '5'), 'a')
        self.assertEqual(netops.norm_ip('10.0.0.9/24'), '10.0.0.0/24')

    def test_contract_names(self):
        for name in netops.NetOps.NETOPS_API:
            self.assertTrue(hasattr(contract.Simulation, name), name)
            self.assertIn(name, Runtime.API)


if __name__ == '__main__':
    unittest.main()
