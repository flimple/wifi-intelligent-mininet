import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / 'src/top/experiments/check_enterprise.py'
SPEC = importlib.util.spec_from_file_location('check_enterprise', SCRIPT)
enterprise = importlib.util.module_from_spec(SPEC)
with patch.object(sys, 'path', [str(SCRIPT.parent), *sys.path]):
    SPEC.loader.exec_module(enterprise)


class OfficeAccountTests(unittest.TestCase):
    def test_unique_accounts_with_department_and_job_level(self):
        accounts = enterprise.office_accounts(iter(('sta1', 'sta3', 'sta6', 'sta7')))
        self.assertEqual(len({account.identity for account in accounts.values()}), 5)
        self.assertEqual(len({account.password for account in accounts.values()}), 5)
        self.assertEqual((accounts['sta3'].department, accounts['sta3'].job_level), ('HR', 'Employee'))
        self.assertEqual((accounts['sta6'].department, accounts['sta6'].job_level), ('Operations', 'Manager'))
        self.assertEqual(accounts['sta6'].wifi_role, 'staff')
        self.assertEqual(accounts[enterprise.ADMIN_STATION].wifi_role, 'admin')
        self.assertNotIn(accounts['sta1'].password, repr(accounts['sta1']))

    def test_radius_users_contains_one_authorization_role_per_identity(self):
        accounts = enterprise.office_accounts(('sta1',), demo_email_account=True)
        lines = enterprise.radius_users(accounts).splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith('sta1@example.test '))
        self.assertTrue(lines[0].endswith('Tmp-String-0 := "staff"'))
        self.assertTrue(lines[1].endswith('Tmp-String-0 := "admin"'))
        self.assertTrue(lines[2].startswith('alice@example.test '))
        self.assertTrue(lines[2].endswith('Tmp-String-0 := "staff"'))


class SharedOfficeTests(unittest.TestCase):
    def test_switch_policy_requires_uplinks_only_for_wired_aps(self):
        nodes = {name: SimpleNamespace(name=name) for name in ('ap1', 'ap1g', 'r1', 'h1', 's1', 'radius')}
        nodes['r1'].inNamespace = True
        nodes['radius'].IP = lambda: '192.168.30.20'
        nodes['s1'].connectionsTo = lambda peer: (
            [] if peer.name == 'ap1g' else [(SimpleNamespace(name=f's1-{peer.name}'), None)]
        )
        net = SimpleNamespace(aps=[nodes['ap1'], nodes['ap1g']],
                              get=lambda *names: tuple(nodes[name] for name in names))
        with patch.object(sys.modules['check_segmentation'], 'run_command') as run:
            enterprise.configure_policy(net, nodes['radius'], ap_trunks={'ap1': '10,20,50'})
            switch_command = run.call_args_list[0].args[0]
            self.assertIn('s1-ap1', switch_command)
            self.assertIn('trunks=10,20,50', switch_command)
            self.assertNotIn('s1-ap1g', switch_command)
            with self.assertRaisesRegex(RuntimeError, 'ap1g has no direct wired link to s1'):
                enterprise.configure_policy(net, nodes['radius'], ap_trunks={'ap1g': '20,50'})

    def test_guest_joins_companion_radio_bssid(self):
        ap = SimpleNamespace(name='ap2', wintfs=[SimpleNamespace(freq=2.412)])
        guest_radio = SimpleNamespace(name='ap2g-wlan1', freq=2.412)
        guest_radio.node = SimpleNamespace(wintfs=[guest_radio])
        station = SimpleNamespace(wintfs=[SimpleNamespace(name='sta4-wlan0')])
        with patch.object(Path, 'read_text', return_value='02:00:00:00:07:01\n') as read:
            with patch.object(enterprise, 'run_command',
                              return_value='BSS 02:00:00:00:07:01(on sta4-wlan0)\n') as command:
                bssid = enterprise.join_guest(station, ap, guest_radio)
        read.assert_called_once_with()
        command.assert_called_with(
            ['iw', 'dev', 'sta4-wlan0', 'connect', '-w', 'Corp-Guest', '2412', bssid], 12, station)
        self.assertEqual(bssid, '02:00:00:00:07:01')

    def test_guest_radio_is_colocated_and_attached_to_parent_bridge(self):
        topology = {'accessPoints': [
            {'name': 'ap1', 'params': {'position': '17,18,0', 'ssid': 'Corp-Staff'}},
            {'name': 'ap5', 'params': {'position': '35,12,0', 'ssid': 'Corp-Admin'}},
        ], 'start': {}}
        mapping = enterprise.add_guest_radios(topology)
        self.assertEqual(mapping, {'ap1': 'ap1g'})
        self.assertEqual(topology['accessPoints'][-1]['params']['position'], '17,18,0')
        self.assertEqual(topology['accessPoints'][-1]['params']['ssid'], 'Corp-Guest')
        radio = SimpleNamespace(name='ap1g-wlan1')
        net = SimpleNamespace(get=lambda name: SimpleNamespace(wintfs=[radio]))
        with patch.object(enterprise, 'run_command'), patch.object(enterprise, 'ovs_port') as port:
            self.assertEqual(enterprise.attach_guest_radios(net, mapping), {'ap1': radio})
        port.assert_called_once_with('ap1', 'ap1g-wlan1', 20)

    def test_missing_staff_bssid_is_reported_before_authentication(self):
        ap = SimpleNamespace(wintfs=[SimpleNamespace(freq=2.412)])
        station = SimpleNamespace(name='sta1', wintfs=[SimpleNamespace(name='sta1-wlan0')])
        with patch.object(enterprise.time, 'sleep'), patch.object(
                enterprise, 'run_command', side_effect=['BSS 02:00:00:00:07:01(on sta1-wlan0)\n'] * 3
                + ['type AP\nchannel 1 (2412 MHz)']):
            with self.assertRaisesRegex(RuntimeError, 'before authentication.*02:00:00:00:07:01'):
                enterprise.discover_shared_bss(station, ap, 'ap1-wlan1', 'Corp-Staff', '02:00:00:00:07:00')


class FTSettingsTests(unittest.TestCase):
    def test_builds_settings_for_all_peers_from_one_shot_iterator(self):
        bssids = {'ap1': '02:00:00:00:06:00', 'ap4': '02:00:00:00:09:00',
                  'ap6': '02:00:00:00:0b:00'}
        aps = {name: SimpleNamespace(wintfs=[SimpleNamespace(name=f'{name}-wlan1')])
               for name in bssids}
        net = SimpleNamespace(get=aps.__getitem__)

        def read_address(path):
            return bssids[path.parent.name.removesuffix('-wlan1')] + '\n'

        key = '01' * 32
        with patch.object(Path, 'read_text', read_address), patch.object(enterprise, 'token_hex', return_value=key):
            settings = enterprise.ft_settings(net, iter(aps))

        self.assertEqual(settings.keys(), aps.keys())
        for name, config in settings.items():
            lines = config.splitlines()
            self.assertIn('mobility_domain=a1b2', lines)
            self.assertIn(f'nas_identifier={name}', lines)
            self.assertIn('r1_key_holder=' + bssids[name].replace(':', ''), lines)
            self.assertCountEqual(
                [line for line in lines if line.startswith(('r0kh=', 'r1kh='))],
                [line for peer, mac in bssids.items() if peer != name
                 for line in (f'r0kh={mac} {peer} {key}', f'r1kh={mac} {mac} {key}')],
            )


class RoamTimingTests(unittest.TestCase):
    def test_uses_first_target_completion_at_or_after_request(self):
        target = '02:00:00:00:09:00'
        log = (
            f'100.000000: sta6-wlan0: CTRL-EVENT-CONNECTED - Connection to {target} completed\n'
            '101.100000: sta6-wlan0: CTRL-EVENT-CONNECTED - Connection to 02:00:00:00:06:00 completed\n'
            f'101.250000: sta6-wlan0: CTRL-EVENT-CONNECTED - Connection to {target} completed [id=0]\n'
            f'101.500000: sta6-wlan0: CTRL-EVENT-CONNECTED - Connection to {target} completed\n'
        )
        self.assertEqual(enterprise.roam_completion_time(log, target, 101), 101.25)
        self.assertIsNone(enterprise.roam_completion_time(log, target, 102))


class PositionPolicyTests(unittest.TestCase):
    def test_random_walk_replays_and_changes_coverage_area(self):
        aps = [SimpleNamespace(name='ap1', position=(17, 18, 0)),
               SimpleNamespace(name='ap4', position=(40, 17, 0)),
               SimpleNamespace(name='ap6', position=(8, 19, 0))]
        first = list(enterprise.random_walk_targets(aps, 6, enterprise.random.Random(42)))
        self.assertEqual(first, list(enterprise.random_walk_targets(aps, 6, enterprise.random.Random(42))))
        self.assertEqual(len(first), 6)
        self.assertTrue(all(a[0] != b[0] for a, b in zip(first, first[1:])))

    def test_walk_varies_by_seed_and_replays_to_same_destination(self):
        start, end = (10, 16, 0), (38, 17, 0)
        first = list(enterprise.walk_positions(start, end, 1))
        second = list(enterprise.walk_positions(start, end, 2))
        self.assertEqual(len(first), 60)
        self.assertEqual(first, list(enterprise.walk_positions(start, end, 1)))
        self.assertNotEqual(first[29], second[29])
        self.assertEqual(first[-1], end)
        self.assertEqual(second[-1], end)

    def test_stays_through_small_changes_and_moves_for_clear_improvement(self):
        self.assertEqual(enterprise.position_candidate('ap1', {
            'ap1': (-59, 2412), 'ap4': (-56, 2412),
        }), 'ap1')
        self.assertEqual(enterprise.position_candidate('ap1', {
            'ap1': (-66, 2412), 'ap4': (-56, 2412),
        }), 'ap4')

    def test_prefers_a_strong_5ghz_candidate(self):
        signals = {'ap1': (-44, 2412), 'ap6': (-50, 5180)}
        self.assertEqual(enterprise.position_candidate('ap1', signals), 'ap1')
        self.assertEqual(enterprise.position_candidate('ap1', signals, True), 'ap6')
        signals['ap6'] = (-60, 5180)
        self.assertEqual(enterprise.position_candidate('ap1', signals, True), 'ap1')

    def test_ap1_can_be_selected_from_either_staff_neighbor(self):
        signals = {'ap1': (-43, 2412), 'ap4': (-72, 2412), 'ap6': (-50, 5180)}
        for current in ('ap4', 'ap6'):
            with self.subTest(current=current):
                self.assertEqual(enterprise.position_candidate(current, signals), 'ap1')
