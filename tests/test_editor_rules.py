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


if __name__ == '__main__':
    unittest.main()
