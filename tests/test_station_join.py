import unittest

from src.top.libs import custom_gui as g


def topo(**kw):
    nd = {
        'accessPoints': [
            {'name': 'ap1', 'x': {'ssids': [
                {'ssid': 'Guest', 'security': 'open', 'vlan': 'guest'},
                {'ssid': 'Staff', 'security': 'wpa2-psk',
                 'passphrase': 'secret1', 'vlan': 'staff'}]}},
            {'name': 'ap2', 'x': {'ssids': [
                {'ssid': 'Corp', 'security': 'wpa2-enterprise',
                 'vlan': 'staff'}]}}],
        'vlans': [{'name': 'staff', 'dhcp': 'd1'}, {'name': 'guest'}],
        'dhcp': [{'name': 'd1', 'node': 'h1'}],
        'hosts': [{'name': 'h1'}],
        'stations': [], 'links': []}
    nd.update(kw)
    return nd


def sta(name, **cred):
    e = {'name': name, 'params': {}}
    if cred:
        e['x'] = {'credentials': cred}
    return e


class StationSsidTests(unittest.TestCase):
    def ssid(self, nd, e):
        rec, ap = g.station_ssid(nd, e)
        return rec and rec['ssid'], ap

    def test_preferred_ssid_wins(self):
        self.assertEqual(self.ssid(topo(), sta('s', ssid='Corp')),
                         ('Corp', 'ap2'))

    def test_preferred_ssid_prefers_linked_ap(self):
        nd = topo(links=[{'type': 'wifi', 'node1': 's', 'node2': 'ap2'}])
        nd['accessPoints'][1]['x']['ssids'].append(
            {'ssid': 'Guest', 'security': 'open'})
        self.assertEqual(self.ssid(nd, sta('s', ssid='Guest')),
                         ('Guest', 'ap2'))

    def test_unknown_preferred_ssid(self):
        self.assertEqual(self.ssid(topo(), sta('s', ssid='Nope')),
                         (None, None))

    def test_wifi_link_uses_first_ssid_of_that_ap(self):
        nd = topo(links=[{'type': 'wifi', 'node1': 's', 'node2': 'ap2'}])
        self.assertEqual(self.ssid(nd, sta('s')), ('Corp', 'ap2'))

    def test_no_link_password_matches_psk(self):
        self.assertEqual(self.ssid(topo(), sta('s', password='secret1')),
                         ('Staff', 'ap1'))

    def test_no_link_identity_picks_enterprise(self):
        self.assertEqual(
            self.ssid(topo(), sta('s', identity='bob', password='x')),
            ('Corp', 'ap2'))

    def test_no_link_wrong_password_falls_back_to_open(self):
        self.assertEqual(self.ssid(topo(), sta('s', password='wrong')),
                         ('Guest', 'ap1'))

    def test_no_link_no_credentials_left_alone(self):
        self.assertEqual(self.ssid(topo(), sta('s')), (None, None))


class DhcpStationTests(unittest.TestCase):
    def test_vlan_names_server_both_ways(self):
        nd = topo(dhcp=[{'name': 'd1', 'node': 'h1'},
                        {'name': 'd2', 'node': 'h1', 'vlan': 'guest'}])
        self.assertEqual(g.dhcp_vlan_names(nd), {'staff', 'guest'})

    def test_server_on_missing_node_is_ignored(self):
        nd = topo(dhcp=[{'name': 'd1', 'node': 'gone'}])
        self.assertEqual(g.dhcp_vlan_names(nd), set())

    def test_ssid_without_vlan_is_not_dhcp(self):
        nd = topo()
        nd['accessPoints'][0]['x']['ssids'][0].pop('vlan')   # Guest
        nd['stations'] = [sta('s', password='wrong')]        # -> Guest
        self.assertEqual(g.dhcp_station_names(nd), set())

    def test_dhcp_stations(self):
        nd = topo(stations=[
            sta('a', password='secret1'),             # Staff -> DHCP VLAN
            sta('b', password='wrong'),               # Guest, no DHCP
            dict(sta('c', password='secret1'),        # static IP
                 params={'ip': '10.0.0.9/8'}),
            sta('d')])                                # nothing to join
        self.assertEqual(g.dhcp_station_names(nd), {'a'})


class FirewallAddrTests(unittest.TestCase):
    def test_dhcp_station_resolves_to_vlan_subnet(self):
        nd = topo(stations=[sta('s', password='secret1')])
        nd['vlans'][0]['subnet'] = '10.20.0.0/24'
        self.assertEqual(g._addr('s', nd, {}), '10.20.0.0/24')


class SyncAssociationTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace as NS
        self.ap_i = NS(mac='02:00:00:00:02:00', associatedStations=[])
        self.ap = NS(name='ap1', wintfs={0: self.ap_i})
        self.sta_i = NS(name='sta1-wlan0', associatedTo=None)
        self.sta = NS(name='sta1', wintfs={0: self.sta_i})
        self.net = NS(aps=[self.ap], stations=[self.sta], cars=[])

    def run_sync(self, output):
        from unittest.mock import patch
        with patch.object(g, 'run_command', return_value=output):
            return g.sync_associations(self.net)

    def test_radio_link_is_recorded(self):
        self.assertEqual(self.run_sync(
            'Connected to 02:00:00:00:02:00 (on sta1-wlan0)\n'), 1)
        self.assertIs(self.sta_i.associatedTo, self.ap_i)
        self.assertEqual(self.ap_i.associatedStations, [self.sta_i])
        self.assertEqual(self.run_sync(
            'Connected to 02:00:00:00:02:00 (on sta1-wlan0)\n'), 0)

    def test_lost_link_is_cleared(self):
        self.sta_i.associatedTo = self.ap_i
        self.ap_i.associatedStations.append(self.sta_i)
        self.assertEqual(self.run_sync('Not connected.'), 1)
        self.assertIsNone(self.sta_i.associatedTo)
        self.assertEqual(self.ap_i.associatedStations, [])


if __name__ == '__main__':
    unittest.main()
