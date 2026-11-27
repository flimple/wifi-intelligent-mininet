import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / 'src/top/check_enterprise.py'
SPEC = importlib.util.spec_from_file_location('check_enterprise', SCRIPT)
enterprise = importlib.util.module_from_spec(SPEC)
with patch.object(sys, 'path', [str(SCRIPT.parent), *sys.path]):
    SPEC.loader.exec_module(enterprise)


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
