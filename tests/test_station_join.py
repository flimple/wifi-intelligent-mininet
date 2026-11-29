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

    def test_no_link_picks_nearest_fitting_ap(self):
        nd = topo()
        nd['accessPoints'][0]['x']['ssids'].append(
            {'ssid': 'Corp1', 'security': 'wpa3-enterprise'})
        nd['accessPoints'][0]['params'] = {'position': '0,0,0'}
        nd['accessPoints'][1]['params'] = {'position': '50,0,0'}
        e = sta('s', identity='bob', password='x')
        e['params']['position'] = '45,0,0'
        self.assertEqual(self.ssid(nd, e), ('Corp', 'ap2'))
        e['params']['position'] = '5,0,0'
        self.assertEqual(self.ssid(nd, e), ('Corp1', 'ap1'))

    def test_no_credentials_auto_joins_open(self):
        self.assertEqual(self.ssid(topo(), sta('s')), ('Guest', 'ap1'))

    def test_auto_off_without_link_joins_nothing(self):
        self.assertEqual(self.ssid(topo(), sta('s', auto=False)),
                         (None, None))

    def test_auto_off_keeps_the_link(self):
        nd = topo(links=[{'type': 'wifi', 'node1': 's', 'node2': 'ap2'}])
        self.assertEqual([r['ssid'] for r, _ in g.station_candidates(
            nd, sta('s', auto=False, identity='bob'))], ['Corp'])

    def test_candidates_fitting_before_open(self):
        names = [r['ssid'] for r, _ in g.station_candidates(
            topo(), sta('s', password='secret1'))]
        self.assertEqual(names, ['Staff', 'Guest'])

    def test_preferred_ssid_is_the_only_candidate(self):
        names = [r['ssid'] for r, _ in g.station_candidates(
            topo(), sta('s', ssid='Corp', password='secret1'))]
        self.assertEqual(names, ['Corp'])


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


class SupplicantTests(unittest.TestCase):
    def test_one_block_per_ssid_with_priorities(self):
        nd = topo()
        recs = [r for r, _ in g.station_candidates(nd, sta('s', password='secret1'))]
        conf = g.supplicant_conf(recs, {'password': 'secret1'})
        self.assertEqual(conf.count('network={'), 2)
        self.assertLess(conf.index('ssid="Staff"'), conf.index('ssid="Guest"'))
        self.assertIn('priority=2', conf)
        self.assertIn('psk="secret1"', conf)

    def test_single_record_unchanged(self):
        conf = g.supplicant_conf({'ssid': 'A', 'security': 'open'}, {})
        self.assertNotIn('priority', conf)
        self.assertIn('key_mgmt=NONE', conf)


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
        self.run_sync('Connected to 02:00:00:00:02:00 (on sta1-wlan0)\n'
                      '\tsignal: -63 dBm\n')
        self.assertEqual(self.sta_i.rssi, -63.0)
        self.assertEqual(self.run_sync(
            'Connected to 02:00:00:00:02:00 (on sta1-wlan0)\n'), 0)

    def test_lost_link_is_cleared(self):
        self.sta_i.associatedTo = self.ap_i
        self.ap_i.associatedStations.append(self.sta_i)
        self.assertEqual(self.run_sync('Not connected.'), 1)
        self.assertIsNone(self.sta_i.associatedTo)
        self.assertEqual(self.ap_i.associatedStations, [])


class RangeRuleTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace as NS
        self.near = NS(mac='02:00:00:00:02:00', range=10)
        self.far = NS(mac='02:00:00:00:03:00', range=10)
        aps = [NS(name='a1', position=[0, 0, 0], wintfs={0: self.near}),
               NS(name='a2', position=[50, 0, 0], wintfs={0: self.far})]
        self.intf = NS(name='s-wlan0', wim_managed=True)
        self.sta = NS(name='s', position=[3, 0, 0], wintfs={0: self.intf})
        self.net = NS(aps=aps, stations=[self.sta], cars=[])

    def run_rule(self, link):
        from unittest.mock import patch
        calls = []

        def fake(argv, timeout, node=None):
            calls.append(argv)
            return link if argv[0] == 'iw' else 'OK'
        with patch.object(g, 'run_command', side_effect=fake):
            g.enforce_range(self.net)
        return [c[5:] for c in calls if c[0] == 'wpa_cli']

    def test_far_ap_is_ignored(self):
        cmds = self.run_rule('Not connected.')
        self.assertIn(['bssid_ignore', '02:00:00:00:03:00'], cmds)
        self.assertNotIn(['bssid_ignore', '02:00:00:00:02:00'], cmds)
        self.assertNotIn(['disconnect'], cmds)
        self.assertEqual(self.run_rule('Not connected.'), [])   # unchanged

    def test_connected_out_of_range_is_dropped(self):
        cmds = self.run_rule('Connected to 02:00:00:00:03:00 (on s-wlan0)')
        self.assertIn(['disconnect'], cmds)
        self.assertIn(['reconnect'], cmds)

    def test_unmanaged_radio_untouched(self):
        self.intf.wim_managed = False
        self.assertEqual(self.run_rule('Not connected.'), [])


class LeftoverTests(unittest.TestCase):
    TABLE = {
        959: (1, ['/usr/bin/wpa_supplicant', '-u', '-s', '-O',
                  '/run/wpa_supplicant']),                      # system
        89212: (1, ['hostapd', '-B', 'mn89022_ap1-wlan1.apconf']),
        59389: (1, ['wpa_supplicant', '-B', '-D', 'nl80211', '-i',
                    'sta2-wlan0', '-c', '/tmp/wim-config-qh25wl11/sta.conf']),
        53878: (1, ['busybox', 'udhcpc', '-f', '-i', 'sta1-wlan0', '-x',
                    'hostname:sta1']),
        53874: (1, ['dnsmasq', '--interface=h1-eth0',
                    '--dhcp-leasefile=/tmp/wim-config-vl0baqgl/d.leases']),
        700: (1, ['dnsmasq', '--conf-file=/etc/dnsmasq.conf']),  # system
        701: (1, ['hostapd', '/etc/hostapd/hostapd.conf']),     # system
    }

    def test_only_simulation_processes(self):
        self.assertEqual(sorted(g.leftover_pids(self.TABLE)),
                         [53874, 53878, 59389, 89212])

    def test_interfaces(self):
        self.assertEqual(g.leftover_interfaces(
            ['lo', 'wlan0', 'enp3s0', 'ap1-eth2', 's1-eth1', 'sta1-wlan0',
             'h1-eth0.10', 'hwsim0', 'docker0']),
            ['ap1-eth2', 'h1-eth0.10', 'hwsim0', 's1-eth1', 'sta1-wlan0'])

    def test_not_root_does_nothing(self):
        from unittest.mock import patch
        with patch.object(g.os, 'geteuid', return_value=1000):
            self.assertEqual(g.cleanup_leftovers(lambda s: None), [])


if __name__ == '__main__':
    unittest.main()
