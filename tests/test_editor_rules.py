import unittest

from src.top.libs import custom_edit as ce


def ssid(**kw):
    r = {'ssid': 'Corp', 'security': 'open'}
    r.update(kw)
    return r


class RecordRuleTests(unittest.TestCase):
    def probs(self, fields, rec):
        return ce.record_problems(fields, rec)

    def test_personal_passphrase_length(self):
        for sec in ('wpa2-psk', 'wpa3-sae', 'wpa2-wpa3'):
            with self.subTest(sec=sec):
                self.assertTrue(self.probs(ce.SSID_FIELDS, ssid(
                    security=sec, passphrase='123456')))
                self.assertTrue(self.probs(ce.SSID_FIELDS, ssid(
                    security=sec, passphrase='x' * 64)))
                self.assertFalse(self.probs(ce.SSID_FIELDS, ssid(
                    security=sec, passphrase='12345678')))

    def test_open_needs_no_passphrase(self):
        self.assertFalse(self.probs(ce.SSID_FIELDS, ssid()))

    def test_ssid_name_and_bssid(self):
        self.assertTrue(self.probs(ce.SSID_FIELDS, ssid(ssid='')))
        self.assertTrue(self.probs(ce.SSID_FIELDS, ssid(ssid='x' * 33)))
        self.assertTrue(self.probs(ce.SSID_FIELDS, ssid(bssid='nope')))
        self.assertFalse(self.probs(ce.SSID_FIELDS,
                                    ssid(bssid='02:00:00:00:02:00')))

    def test_enterprise_needs_auth(self):
        self.assertTrue(self.probs(ce.SSID_FIELDS,
                                   ssid(security='wpa3-enterprise')))
        self.assertFalse(self.probs(ce.SSID_FIELDS, ssid(
            security='wpa3-enterprise', auth='corp-auth')))

    def test_vlan_record(self):
        good = {'id': 1, 'name': 'v', 'subnet': '10.0.0.0/24',
                'gateway': '10.0.0.1'}
        self.assertFalse(self.probs(ce.VLAN_FIELDS, good))
        self.assertTrue(self.probs(ce.VLAN_FIELDS, dict(good, id=5000)))
        self.assertTrue(self.probs(ce.VLAN_FIELDS,
                                   dict(good, gateway='10.9.9.9')))

    def test_dhcp_record(self):
        good = {'name': 'd', 'node': 'h1', 'range': ['10.0.0.10', '10.0.0.20']}
        self.assertFalse(self.probs(ce.DHCP_FIELDS, good))
        self.assertTrue(self.probs(ce.DHCP_FIELDS, dict(good, range=['x'])))
        self.assertTrue(self.probs(ce.DHCP_FIELDS, dict(good, node='')))

    def test_short_station_password(self):
        self.assertTrue(self.probs(ce.CRED_FIELDS, {'password': '123456'}))
        # enterprise account passwords have no length rule
        self.assertFalse(self.probs(ce.CRED_FIELDS, {
            'identity': 'bob', 'password': '1'}))


def topo():
    return {
        'accessPoints': [{'name': 'ap1', 'x': {'ssids': [
            {'ssid': 'Home', 'security': 'wpa3-sae', 'passphrase': '12345678',
             'vlan': 'v1'}]}}],
        'hosts': [{'name': 'h1', 'params': {'ip': '192.168.1.1/24'}}],
        'switches': [{'name': 's1'}],
        'vlans': [{'id': 1, 'name': 'v1', 'subnet': '192.168.1.0/24',
                   'router': 'h1', 'dhcp': 'd1', 'ssids': ['Home']}],
        'dhcp': [{'name': 'd1', 'node': 'h1'}],
        'stations': [], 'links': [
            {'type': 'wired', 'node1': 's1', 'node2': 'h1', 'params': {}}]}


class StationProblemTests(unittest.TestCase):
    def texts(self, nd):
        return [t for _, t, _ in ce.station_problems(nd)]

    def test_wrong_password(self):
        nd = topo()
        nd['stations'] = [{'name': 's', 'params': {}, 'x': {'credentials': {
            'ssid': 'Home', 'password': 'other-pass'}}}]
        self.assertTrue(any('password differs' in t for t in self.texts(nd)))

    def test_unknown_preferred_ssid(self):
        nd = topo()
        nd['stations'] = [{'name': 's', 'params': {}, 'x': {'credentials': {
            'ssid': 'Nope'}}}]
        self.assertTrue(any('on no AP' in t for t in self.texts(nd)))

    def test_untagged_cable_to_vlan_host(self):
        self.assertTrue(any('untagged' in t for t in self.texts(topo())))
        nd = topo()
        nd['links'][0]['params'] = {'x': {'vlan': {'mode': 'access',
                                                   'vlan': 1}}}
        self.assertFalse(any('untagged' in t for t in self.texts(nd)))

    def test_vlan_lists_missing_ssid(self):
        nd = topo()
        nd['vlans'][0]['ssids'].append('Gone')
        self.assertTrue(any('"Gone"' in t for t in self.texts(nd)))

    def test_matching_station_is_clean(self):
        nd = topo()
        nd['links'][0]['params'] = {'x': {'vlan': {'mode': 'access',
                                                   'vlan': 1}}}
        nd['stations'] = [{'name': 's', 'params': {}, 'x': {'credentials': {
            'password': '12345678'}}}]
        self.assertEqual(ce.station_problems(nd), [])


class NameRuleTests(unittest.TestCase):
    def test_interface_name_limit(self):
        # Boss_phone-wlan0 is 16 characters: Linux refuses it
        self.assertFalse(ce.NAME_RE.match('Boss_phone'))
        self.assertTrue(ce.NAME_RE.match('Boss_ph'))
        self.assertTrue(ce.NAME_RE.match('a' * 9))
        nd = {'stations': [{'name': 'Boss_phone'}, {'name': 'ok1'}]}
        probs = ce.name_problems(nd)
        self.assertEqual(len(probs), 1)
        self.assertIn('Boss_phone', probs[0])
        self.assertTrue(any('Boss_phone' in p for p in ce.schema_problems(nd)))


class DistroTests(unittest.TestCase):
    def test_freeradius_layout(self):
        import os
        import tempfile
        from src.top.libs import custom_gui as g
        with tempfile.TemporaryDirectory() as d:
            raddb = os.path.join(d, 'raddb')
            os.mkdir(raddb)
            src, prog = g.freeradius_layout(
                ('/nonexistent/freeradius/3.0', raddb),
                which=lambda p: p == 'radiusd')
            self.assertEqual((src, prog), (raddb, 'radiusd'))
            with self.assertRaises(ValueError):
                g.freeradius_layout(('/nonexistent',), which=lambda p: None)
            conf = os.path.join(d, 'radiusd.conf')
            with open(conf, 'w') as fh:
                fh.write('#\tuser = radius\n')
            self.assertIsNone(g.freeradius_user(conf))       # Arch: root
            with open(conf, 'w') as fh:
                fh.write('\tuser = freerad\n')
            self.assertEqual(g.freeradius_user(conf), 'freerad')  # Ubuntu

    def test_udhcpc_script_is_valid_shell(self):
        import subprocess
        from src.top.libs import custom_gui as g
        r = subprocess.run(['sh', '-n'], input=g.UDHCPC_SCRIPT, text=True)
        self.assertEqual(r.returncode, 0)

    def test_install_hint(self):
        from unittest.mock import patch
        import importlib
        import sys
        sys.path.insert(0, 'src/top')
        launcher = importlib.import_module('launcher')
        with patch.object(launcher, 'distro', return_value='arch'):
            self.assertIn('pacman', launcher.install_hint('pillow'))
        with patch.object(launcher, 'distro', return_value='debian'):
            self.assertIn('apt install python3-pil',
                          launcher.install_hint('pillow'))


if __name__ == '__main__':
    unittest.main()
