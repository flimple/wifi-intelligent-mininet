"""Run-time network config (D1 tasks 6 and 7): src/top/libs/runtime/
netconfig.py against a fake network and system. Nothing runs for real."""
import json
import os

import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from src.top.libs.custom_gui import authdb
from src.top.libs import custom_gui as nc
from tests.test_runtime_netops import FakeRuntime, Intf, Node, OVSAP, OVSSwitch


class Proc(object):
    def __init__(self, argv):
        self.argv, self.done = argv, False

    def poll(self):
        return 0 if self.done else None

    def terminate(self):
        self.done = True

    def wait(self, t=None):
        return 0

    kill = terminate


class PNode(Node):
    def __init__(self, *a, **kw):
        Node.__init__(self, *a, **kw)
        self.spawned = []

    def popen(self, argv, **kw):
        p = Proc(list(argv))
        self.spawned.append(p)
        return p

    def IP(self):
        for i in self.intfs_:
            if i.ip:
                return i.ip
        return None

    def defaultIntf(self):
        return self.intfs_[0]


class OVSPAP(OVSAP, PNode):
    pass


class OVSPSwitch(OVSSwitch, PNode):
    pass


VLANS = [{'id': 10, 'name': 'staff', 'subnet': '192.168.10.0/24',
          'gateway': '192.168.10.1', 'router': 'r1'},
         {'id': 20, 'name': 'guest', 'subnet': '192.168.20.0/24',
          'router': 'r1', 'isolated': True}]


class PureTests(unittest.TestCase):
    def test_security_lines_per_mode(self):
        files = {'eap_user': '/u', 'ca': '/ca', 'cert': '/c', 'key': '/k'}
        sae = nc.security_lines({'ssid': 'S', 'security': 'wpa3-sae',
                                 'passphrase': 'longenough'})
        self.assertIn('wpa_key_mgmt=SAE', sae)
        self.assertIn('ieee80211w=2', sae)
        mix = nc.security_lines({'ssid': 'S', 'security': 'wpa2-wpa3',
                                 'passphrase': 'longenough'})
        self.assertIn('wpa_key_mgmt=WPA-PSK SAE', mix)
        ent = nc.security_lines({'ssid': 'S', 'security': 'wpa3-enterprise'},
                                {'kind': 'internal'}, files)
        self.assertIn('wpa_key_mgmt=WPA-EAP-SHA256', ent)
        self.assertIn('eap_server=1', ent)
        self.assertIn('eap_user_file=/u', ent)
        rad = nc.security_lines({'ssid': 'S', 'security': 'wpa2-enterprise'},
                                {'kind': 'freeradius'}, None, 'sec')
        self.assertIn('auth_server_addr=%s' % nc.RADIUS_NET[1], rad)
        self.assertIn('auth_server_shared_secret=sec', rad)
        self.assertEqual(nc.security_lines({'ssid': 'S'}), [])
        with self.assertRaises(ValueError):
            nc.security_lines({'ssid': 'S', 'security': 'wpa2-psk',
                               'passphrase': 'short'})
        with self.assertRaises(ValueError):
            nc.security_lines({'ssid': 'S', 'security': 'wpa2-enterprise'})

    def test_hostapd_conf_keeps_the_radio_and_adds_bsses(self):
        base = ['interface=ap1-wlan1', 'driver=nl80211', 'ssid=old',
                'channel=6', 'hw_mode=g', 'wpa=2', 'bss=old-1', 'ssid=x']
        out = nc.hostapd_conf(base, 'ap1-wlan1', [
            {'ssid': 'A', 'security': 'open'},
            {'ssid': 'B', 'security': 'open', '_isolated': True}],
            lambda r: ['# sec %s' % r['ssid']], '00:00:00:00:01:05')
        self.assertEqual(out[:4], ['interface=ap1-wlan1', 'driver=nl80211',
                                   'channel=6', 'hw_mode=g'])
        self.assertNotIn('ssid=old', out)
        self.assertNotIn('bss=old-1', out)
        i = out.index('bss=ap1-wlan1-1')
        self.assertEqual(out[i + 1:], ['bssid=02:00:00:00:01:06', 'ssid=B',
                                       'ap_isolate=1', '# sec B'])
        self.assertEqual(nc.bss_names('w', [{}, {}, {}]), ['w', 'w-1', 'w-2'])

    def test_eap_user_file_lists_only_allowed_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = authdb.open_db(os.path.join(tmp, 'a.json'))
            db.add_account('alice@x', 'apw', {'level': 3})
            db.add_account('carol@x', 'cpw', {'level': 1})
            db.add_account('hash@x', authdb.hash_password('x'), {'level': 3})
            db.set_rules([{'name': 'r', 'when': [['level', '>=', 2]],
                           'allow': True}])
            text = nc.eap_user_file(db, 'Corp')
        self.assertTrue(text.startswith('* PEAP,TTLS\n'))
        self.assertIn('"alice@x" MSCHAPV2,TTLS-MSCHAPV2,TTLS-PAP "apw" [2]',
                      text)
        self.assertNotIn('carol', text)
        self.assertNotIn('hash@x', text)          # MSCHAPv2 needs clear text

    def test_supplicant_conf(self):
        sae = nc.supplicant_conf({'ssid': 'S', 'security': 'wpa3-sae',
                                  'passphrase': 'pw12345678'}, {})
        self.assertIn('sae_password="pw12345678"', sae)
        eap = nc.supplicant_conf({'ssid': 'E', 'security': 'wpa2-enterprise',
                                  'eap': 'peap'},
                                 {'identity': 'a@x', 'password': 'p'})
        for s in ('key_mgmt=WPA-EAP\n', 'eap=PEAP', 'identity="a@x"',
                  'password="p"'):
            self.assertIn(s, eap)
        self.assertIn('key_mgmt=NONE', nc.supplicant_conf({'ssid': 'O'}, {}))

    def test_freeradius_files_decide_through_authdb(self):
        f = nc.freeradius_files('/r', '/db.json', '/v.json', 's3cret',
                                {'ca': '/ca', 'cert': '/c', 'key': '/k'},
                                python='/usr/bin/python3')
        self.assertIn('secret = s3cret', f['clients.conf'])
        self.assertIn('authdb.py radius-authorize /db.json /v.json',
                      f['mods-enabled/authdb'])
        self.assertIn('output_pairs = control', f['mods-enabled/authdb'])
        self.assertIn('copy_request_to_tunnel = yes', f['mods-enabled/eap'])
        self.assertIn('authdb_authorize', f['sites-enabled/wim'])
        self.assertIsNone(f['mods-enabled/mschap'])
        # FreeRADIUS runs as freerad: start_radius hands it copies it can read
        f = nc.freeradius_files('/r', '/w/db.json', '/v.json', 's', {
            'ca': '/ca', 'cert': '/c', 'key': '/k'}, python='/p',
            script='/w/authdb.py')
        self.assertIn('program = "/p /w/authdb.py radius-authorize '
                      '/w/db.json /v.json"', f['mods-enabled/authdb'])

    def test_radius_db_copy_follows_the_database(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = os.path.join(d, 'auth.json'), os.path.join(d, 'copy')
            with open(src, 'w') as fh:
                fh.write('{"accounts": [1]}')
            cfg = nc.NetConfig.__new__(nc.NetConfig)
            cfg.problems = []
            cfg._radius_db = (src, dst)
            cfg._sync_radius_db(chown=False)
            with open(src, 'w') as fh:
                fh.write('{"accounts": [1, 2]}')
            cfg._sync_radius_db(chown=False)
            with open(dst) as fh:
                self.assertEqual(fh.read(), '{"accounts": [1, 2]}')
            self.assertEqual(oct(os.stat(dst).st_mode & 0o777), '0o640')

    def test_ports_and_router(self):
        self.assertEqual(nc.ovs_port_cmd('s1-eth1', {'mode': 'access',
                                                     'vlan': 10})[-2:],
                         ['vlan_mode=access', 'tag=10'])
        self.assertEqual(nc.ovs_port_cmd('s1-eth2', {'mode': 'trunk',
                                                     'trunks': [10, 20]})[-1],
                         'trunks=10,20')
        cmds = nc.router_plan({'vlans': VLANS}, 'r1', 'r1-eth0', 'trunk')
        self.assertIn(['ip', 'link', 'add', 'link', 'r1-eth0', 'name',
                       'r1-eth0.10', 'type', 'vlan', 'id', '10'], cmds)
        self.assertIn(['ip', 'addr', 'replace', '192.168.20.1/24', 'dev',
                       'r1-eth0.20'], cmds)
        acc = nc.router_plan({'vlans': VLANS[:1]}, 'r1', 'r1-eth0', 'access')
        self.assertIn(['ip', 'addr', 'replace', '192.168.10.1/24', 'dev',
                       'r1-eth0'], acc)

    def test_dhcp_for_each_server(self):
        d = {'name': 'd', 'range': ['192.168.10.100', '192.168.10.199'],
             'lease_s': 600, 'static': {'02:00:00:00:00:07': '192.168.10.7'}}
        with tempfile.TemporaryDirectory() as w:
            argv, files = nc.dhcp_setup(dict(d, software='dnsmasq'),
                                        VLANS[0], 'r1-eth0.10', w)
            self.assertEqual(argv[0], 'dnsmasq')
            self.assertIn('--dhcp-range=192.168.10.100,192.168.10.199,'
                          '255.255.255.0,600s', argv)
            self.assertIn('--dhcp-host=02:00:00:00:00:07,192.168.10.7', argv)
            argv, files = nc.dhcp_setup(dict(d, software='udhcpd'),
                                        VLANS[0], 'x', w)
            conf = [t for p, t in files.items() if p.endswith('.conf')][0]
            self.assertIn('opt router 192.168.10.1', conf)
            self.assertIn('static_lease 02:00:00:00:00:07 192.168.10.7', conf)
            argv, files = nc.dhcp_setup(dict(d, software='kea'), VLANS[0],
                                        'x', w)
            self.assertEqual(argv[0], 'env')            # Kea 3 directories
            self.assertIn('kea-dhcp4', argv)
            self.assertIn('KEA_DHCP_DATA_DIR=%s' % argv[1].split('=', 1)[1],
                          argv)
            kea = json.loads([t for p, t in files.items()
                              if p.endswith('.json')][0])
            self.assertEqual(kea['Dhcp4']['subnet4'][0]['pools'][0]['pool'],
                             '192.168.10.100 - 192.168.10.199')
            argv, files = nc.dhcp_setup(dict(d, software='isc-dhcpd'),
                                        VLANS[0], 'x', w)
            self.assertEqual((argv[0], argv[-1]), ('dhcpd', 'x'))
            conf = [t for p, t in files.items() if p.endswith('.conf')][0]
            self.assertIn('subnet 192.168.10.0 netmask 255.255.255.0 {', conf)
            # no range: picked inside the VLAN subnet
            argv, _ = nc.dhcp_setup({'name': 'n'}, VLANS[1], 'x', w)
            self.assertTrue(any(a.startswith('--dhcp-range=192.168.20.')
                                for a in argv))
            with self.assertRaises(ValueError):
                nc.dhcp_setup({'name': 'n', 'software': 'nope'}, VLANS[0],
                              'x', w)

    def test_firewall_rules(self):
        fw = {'default': 'drop', 'rules': [
            {'action': 'accept', 'src': 'vlan:staff', 'dst': 'h1',
             'proto': 'tcp', 'port': '1000-2000', 'comment': 'app'},
            {'action': 'reject', 'src': '10.0.0.0/8', 'proto': 'icmp'}]}
        rules = nc.firewall_rules(fw, {'vlans': VLANS}, {'h1': '10.0.0.10'})
        self.assertEqual(rules[2], ['-s', '192.168.10.0/24', '-d', '10.0.0.10',
                                    '-p', 'tcp', '--dport', '1000:2000', '-m',
                                    'comment', '--comment', 'app', '-j',
                                    'ACCEPT'])
        self.assertEqual(rules[3], ['-s', '10.0.0.0/8', '-p', 'icmp', '-j',
                                    'REJECT'])
        self.assertEqual(rules[-1], ['-j', 'DROP'])
        with self.assertRaises(ValueError):
            nc.firewall_rules({'rules': [{'src': 'vlan:nope'}]}, {}, {})


def topology(db_path):
    return {
        'vlans': VLANS,
        'dhcp': [{'name': 'd1', 'software': 'dnsmasq', 'node': 'r1',
                  'vlan': 'staff'}],
        'firewalls': [{'node': 'h1', 'default': 'drop', 'rules': [
            {'action': 'accept', 'src': 'vlan:staff', 'proto': 'icmp'}],
            'banned': ['10.9.9.9']}],
        'auth': [{'name': 'corp', 'kind': 'internal', 'database': db_path}],
        'accessPoints': [{'name': 'ap1', 'x': {'ssids': [
            {'ssid': 'Corp-Staff', 'vlan': 'staff',
             'security': 'wpa2-enterprise', 'auth': 'corp'},
            {'ssid': 'Corp-Guest', 'vlan': 'guest', 'security': 'wpa3-sae',
             'passphrase': 'guest-pass-1'}]}}],
        'stations': [{'name': 'sta1', 'x': {'credentials': {
            'identity': 'alice@x', 'password': 'apw', 'ssid': 'Corp-Staff'}}},
            {'name': 'sta2', 'params': {}}],
        'hosts': [{'name': 'h1', 'x': {'commands': {
            'when': 'after_build', 'commands': ['echo hi']}}},
            {'name': 'r1', 'x': {'role': 'router'}}],
        'links': [
            {'type': 'wired', 'node1': 'ap1', 'node2': 's1',
             'params': {'x': {'vlan': {'mode': 'trunk', 'trunks': [10, 20]}}}},
            {'type': 'wired', 'node1': 's1', 'node2': 'r1',
             'params': {'x': {'vlan': {'mode': 'trunk', 'trunks': [10, 20]}}}},
            {'type': 'wifi', 'node1': 'sta2', 'node2': 'ap1'}]}


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.db_path = os.path.join(t, 'auth.json')
        db = authdb.open_db(self.db_path)
        db.add_account('alice@x', 'apw', {'level': 3})
        db.add_account('carol@x', 'cpw', {'level': 1})
        db.set_rules([{'name': 'staff', 'when': [['level', '>=', 2]],
                       'vlan': 'staff'}])
        db.save()
        self.apconf = os.path.join(t, 'mn1_ap1-wlan1.apconf')
        with open(self.apconf, 'w') as fh:
            fh.write('interface=ap1-wlan1\ndriver=nl80211\nssid=ap1-ssid\n'
                     'channel=1\nhw_mode=g\n')
        ap1 = OVSPAP('ap1', (10, 10, 0), wireless=True, pid=50)
        ap1.wintfs[0].name, ap1.wintfs[0].mac = 'ap1-wlan1', '00:00:00:00:00:a1'
        sta1 = PNode('sta1', (12, 10, 0), wireless=True, pid=100)
        sta2 = PNode('sta2', (12, 12, 0), wireless=True, pid=101)
        h1 = PNode('h1', pid=110)
        h1.intfs_.append(Intf(h1, 'h1-eth0', ip='10.0.0.10'))
        r1 = PNode('r1', pid=111)
        r1.intfs_.append(Intf(r1, 'r1-eth0', ip='10.0.0.1'))
        s1 = OVSPSwitch('s1', pid=120)
        s1.intfs_ += [Intf(s1, 's1-eth1'), Intf(s1, 's1-eth2')]
        links = [SimpleNamespace(intf1=Intf(ap1, 'ap1-eth2'),
                                 intf2=s1.intfs_[0]),
                 SimpleNamespace(intf1=s1.intfs_[1], intf2=r1.intfs_[0]),
                 # Mininet-WiFi also lists Wi-Fi associations in net.links,
                 # with interface names (str) instead of interface objects
                 SimpleNamespace(intf1='sta1-wlan0', intf2='wifiAssociation')]
        self.stopped = []
        self.net = SimpleNamespace(aps=[ap1], stations=[sta1, sta2], cars=[],
                                   hosts=[h1, r1], switches=[s1],
                                   controllers=[], links=links,
                                   stop=lambda: self.stopped.append(1))
        self.nd = topology(self.db_path)
        self.rt = FakeRuntime(self.net, data=self.nd, walls=[])
        self.rt._apconf = lambda ap, intf: self.apconf
        self.rt.procs = {77: ('hostapd', ['hostapd', '-B', self.apconf])}
        self.nodes = dict(ap1=ap1, sta1=sta1, h1=h1, r1=r1)

    def tearDown(self):
        self.tmp.cleanup()

    def apply(self):
        with mock.patch.object(nc.NetConfig, '_certs', lambda s: {
                'ca': '/ca', 'cert': '/c', 'key': '/k'}), \
                mock.patch('builtins.print'), \
                mock.patch.object(nc.NetConfig, '_sleep', lambda *a: None):
            cfg = nc.NetConfig(self.net, self.nd, rt=self.rt,
                               work=os.path.join(self.tmp.name, 'w'))
            os.makedirs(cfg.work, exist_ok=True)
            return cfg.apply()

    def test_everything_is_applied(self):
        cfg = self.apply()
        self.assertEqual(cfg.problems, [])
        with open(self.apconf) as fh:
            conf = fh.read()
        self.assertIn('ssid=Corp-Staff\n', conf)
        self.assertIn('eap_server=1', conf)
        self.assertIn('bss=ap1-wlan1-1\nbssid=02:00:00:00:00:a2\n'
                      'ssid=Corp-Guest\nap_isolate=1\n', conf)
        self.assertIn(77, self.rt.killed)                 # old hostapd
        pex = self.rt.pexecs
        self.assertIn(('ap1', ['hostapd', '-B', self.apconf]), pex)
        users = open(os.path.join(cfg.work, 'eap-ap1-Corp-Staff.users')).read()
        self.assertIn('alice@x', users)
        self.assertNotIn('carol@x', users)
        runs = [' '.join(r) for r in self.rt.runs]
        self.assertIn('ovs-vsctl --timeout=5 --may-exist add-port ap1 '
                      'ap1-wlan1-1', runs)
        self.assertIn('ovs-vsctl --timeout=5 set Port ap1-wlan1-1 '
                      'vlan_mode=access tag=20', runs)
        self.assertIn('ovs-vsctl --timeout=5 set Port s1-eth2 '
                      'vlan_mode=trunk trunks=10,20', runs)
        self.assertNotIn('r1-eth0', ' '.join(r for r in runs if 'ovs' in r))
        self.assertIn(('r1', ['ip', 'addr', 'replace', '192.168.10.1/24',
                              'dev', 'r1-eth0.10']), pex)
        dns = self.nodes['r1'].spawned[0].argv
        self.assertEqual(dns[0], 'dnsmasq')
        self.assertIn('--interface=r1-eth0.10', dns)
        h1 = [a for n, a in pex if n == 'h1']
        self.assertIn(['iptables', '-w', '-A', nc.FW_CHAIN, '-s',
                       '192.168.10.0/24', '-p', 'icmp', '-j', 'ACCEPT'], h1)
        self.assertIn(['iptables', '-w', '-A', 'WIM-LISTS', '-s', '10.9.9.9',
                       '-j', 'DROP'], h1)
        self.assertIn(['sh', '-c', 'echo hi'], h1)              # commands
        sta = [a for n, a in pex if n == 'sta1']
        self.assertEqual(sta[0][:3], ['wpa_supplicant', '-B', '-D'])
        sconf = open(os.path.join(cfg.work, 'sta-sta1.conf')).read()
        self.assertIn('identity="alice@x"', sconf)
        sconf2 = open(os.path.join(cfg.work, 'sta-sta2.conf')).read()
        self.assertIn('ssid="Corp-Staff"', sconf2)    # AP's first SSID
        cfg.stop()
        self.assertTrue(all(p.done for p in self.nodes['r1'].spawned))
        self.assertFalse(os.path.exists(cfg.work))

    def test_auth_reload_follows_the_database(self):
        cfg = self.apply()
        db = authdb.open_db(self.db_path)
        db.update_account('carol@x', attributes={'level': 5})
        db.save()
        self.rt.killed = []
        self.rt.procs = {77: ('hostapd', ['hostapd', '-B', self.apconf])}
        with mock.patch.object(self.rt, '_kill', lambda pid, sig=None:
                               self.rt.killed.append((pid, sig))):
            self.assertEqual(cfg.auth_reload(), 2)
        users = open(os.path.join(cfg.work, 'eap-ap1-Corp-Staff.users')).read()
        self.assertIn('carol@x', users)
        self.assertIn((77, nc.SIGHUP), self.rt.killed)
        cfg.stop()

    def test_a_dhcp_server_that_dies_is_reported(self):
        self.nd['dhcp'][0]['software'] = 'kea'
        r1 = self.nodes['r1']
        popen = r1.popen

        def dying(argv, **kw):              # AppArmor kills Kea at once
            p = popen(argv, **kw)
            if 'kea-dhcp4' in argv:
                p.done = True
            return p
        r1.popen = dying
        cfg = self.apply()
        self.assertEqual(len(cfg.problems), 1)
        self.assertIn('DHCP d1 (kea) stopped at once', cfg.problems[0])
        self.assertIn('install_deps.sh', cfg.problems[0])

    def test_one_broken_section_does_not_stop_the_rest(self):
        self.nd['dhcp'][0]['software'] = 'nope'
        cfg = self.apply()
        self.assertEqual(len(cfg.problems), 1)
        self.assertIn('unknown software', cfg.problems[0])
        self.assertTrue(any(a == ['sh', '-c', 'echo hi']
                            for _, a in self.rt.pexecs))
        cfg.stop()

    def test_a_server_named_only_by_its_vlan_serves_that_vlan(self):
        def dnsmasq_argv():
            self.nodes['r1'].spawned.clear()
            self.apply()
            return next(p.argv for p in self.nodes['r1'].spawned
                        if 'dnsmasq' in p.argv)
        named_by_server = dnsmasq_argv()
        del self.nd['dhcp'][0]['vlan']                # the editor's way
        self.nd['vlans'][0]['dhcp'] = 'd1'
        self.assertEqual(dnsmasq_argv(), named_by_server)

    def test_kea_or_isc_cannot_share_a_device_with_another_server(self):
        second = {'name': 'd2', 'software': 'udhcpd', 'node': 'r1',
                  'vlan': 'staff'}
        self.nd['dhcp'].append(second)                # dnsmasq + udhcpd: ok
        self.assertEqual(self.apply().problems, [])
        self.nd['dhcp'][0]['software'] = 'kea'
        problems = self.apply().problems
        self.assertEqual(len(problems), 1)
        self.assertIn('DHCP d1 (kea) and d2 (udhcpd) run on the same device '
                      'r1; kea holds UDP port 67', problems[0])

    def test_stop_goes_on_when_a_signal_is_refused(self):
        cfg = self.apply()
        refused, other = Proc(['kea-dhcp4']), Proc(['dhcpd'])

        def no(*a):
            raise PermissionError(1, 'Operation not permitted')
        refused.terminate = no
        cfg.procs = [(None, other), (None, refused)]   # stopped in reverse
        with mock.patch('builtins.print'):
            cfg.stop()
        self.assertTrue(other.done)                    # still stopped
        self.assertFalse(os.path.exists(cfg.work))     # still cleaned up

    def test_plain_topology_is_untouched_and_stop_is_chained(self):
        self.assertIsNone(nc.apply_sections(self.net, {'stations': [
            {'name': 'sta1', 'params': {}}]}))
        with mock.patch.object(nc.NetConfig, 'apply', lambda s: s), \
                mock.patch.object(nc.NetConfig, 'stop',
                                  lambda s: self.stopped.append('cfg')):
            nc.apply_sections(self.net, self.nd,
                              work=os.path.join(self.tmp.name, 'w2'))
            self.net.stop()
        self.assertEqual(self.stopped, ['cfg', 1])

    def test_runtime_auth_reload_api(self):
        self.assertIn('auth_reload', self.rt.API)
        self.assertEqual(self.rt.auth_reload(), 2)


if __name__ == '__main__':
    unittest.main()
