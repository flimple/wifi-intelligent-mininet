"""In-simulation tools and add-ons (src/top/libs/tools.py) on a fake
simulator API. Nothing runs for real."""
import csv
import os
import tempfile
import threading
import unittest
from unittest import mock

from src.top.libs import custom_gui as tools


class FakeSim(object):
    """Two APs 20 m apart, sta1 on ap1; association follows the nearest AP
    once the station passes the middle."""

    def __init__(self):
        self.pos = {'ap1': {'x': 0.0, 'y': 0.0, 'z': 0.0},
                    'ap2': {'x': 20.0, 'y': 0.0, 'z': 0.0},
                    'sta1': {'x': 2.0, 'y': 0.0, 'z': 0.0}}
        self.calls = []

    def devices(self):
        return {'stations': ['sta1'], 'aps': ['ap1', 'ap2'], 'hosts': []}

    def get_position(self, name):
        return dict(self.pos[name])

    def set_position(self, name, x, y, z=0.0):
        self.pos[name] = {'x': x, 'y': y, 'z': z}
        return self.pos[name]

    def ap_of(self, name):
        return 'ap1' if self.pos[name]['x'] < 10 else 'ap2'

    def get_measures(self, device, kinds=(), target=None, count=5):
        out = []
        for k in kinds:
            v = {'association': {'ap': self.ap_of(device), 'bssid': '02:01'},
                 'rssi': {'dbm': -50.0},
                 'position': self.pos.get(device),
                 'ping': {'sent': 3, 'received': 3, 'avg_ms': 1.5},
                 'throughput': {'tcp_mbps': 42.0},
                 'channel': {'channel': 6, 'band': '2.4'}}[k]
            out.append({'kind': k, 'values': v, 'device': device})
        return out

    def get_stats(self, device):
        return {'wireless': [{'range': 40}]}

    def take_control(self, s):
        self.calls.append('take')

    def release_control(self, s):
        self.calls.append('release')

    def refresh_network(self):
        self.calls.append('refresh')


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lines = []

    def tearDown(self):
        self.tmp.cleanup()

    def log(self, *a):
        self.lines.append(' '.join(str(x) for x in a))

    def test_measure_writes_the_collector_columns(self):
        with mock.patch.object(tools, 'RESULTS_DIR', self.tmp.name):
            path = tools.measure(FakeSim(), self.log)
        with open(path) as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(tuple(rows[0]), tools.COLUMNS)
        r = rows[0]
        self.assertEqual((r['station'], r['status'], r['ap'], r['tcp_mbps'],
                          r['channel'], r['ping_loss_pct']),
                         ('sta1', 'ok', 'ap1', '42.0', '6', '0.0'))
        self.assertTrue(r['modeled_rssi_dbm'])
        # the classifier reads these
        for col in ('modeled_rssi_dbm', 'requested_clients',
                    'tcp_streams_per_client', 'run_id'):
            self.assertTrue(r[col], col)

    def test_roaming_times_both_hand_offs_and_gives_control_back(self):
        sim = FakeSim()
        with mock.patch.object(tools.time, 'sleep', lambda s: None):
            res = tools.roaming(sim, self.log, steps=10, laps=1)
        self.assertEqual(len(res), 2)
        self.assertTrue(all(r is not None for r in res))
        self.assertEqual(sim.calls, ['take', 'release'])
        self.assertEqual(sim.pos['sta1']['x'], 2.0)            # put back

    def test_walls_restores_the_walls(self):
        sim = FakeSim()
        applied = []
        wall = {'name': 'w', 'loss': 8.0, 'material': 'brick'}
        with mock.patch('src.top.libs.custom_gui.active_walls',
                        lambda: [dict(wall)]), \
                mock.patch('src.top.libs.custom_gui.apply_walls',
                           lambda w: applied.append(w)), \
                mock.patch.object(tools.time, 'sleep', lambda s: None):
            tools.walls(sim, self.log)
        self.assertEqual(applied[0][0]['loss'], 0.0)
        self.assertEqual(applied[-1][0]['loss'], 8.0)          # restored
        self.assertIn('refresh', sim.calls)

    def test_addons_template_list_and_agent_runner(self):
        folder = self.tmp.name
        path = tools.new_addon('Smart channels', folder)
        self.assertTrue(path.endswith('smart_channels.py'))
        self.assertTrue(tools.new_addon('Smart channels', folder).endswith(
            'smart_channels_2.py'))                       # never overwrites
        with open(os.path.join(folder, 'broken.py'), 'w') as fh:
            fh.write('x = 1\n')
        items = dict((k, l) for k, l, _ in tools.list_tools(folder))
        self.assertEqual(items['addon:smart_channels.py'], 'Smart channels')
        self.assertIn('broken', items['addon:broken.py'])
        self.assertIn('measure', items)
        out, done = [], threading.Event()

        def log(key, text):
            out.append((key, text))
            if text == 'done.':
                done.set()
        run = tools.Runner(FakeSim(), log, folder)
        run.run('addon:smart_channels.py').join(5)
        self.assertTrue(done.is_set())
        self.assertIn(('addon:smart_channels.py', 'sta1: -50.0 dBm on ap1'),
                      out)
        # an agent repeats until stopped
        with open(os.path.join(folder, 'agent.py'), 'w') as fh:
            fh.write('EVERY_S = 0.01\nN = []\n'
                     'def run(sim, log):\n    N.append(1)\n')
        t = run.run('addon:agent.py')
        import time
        time.sleep(0.15)
        run.stop('addon:agent.py')
        t.join(2)
        self.assertFalse(t.is_alive())
        self.assertNotIn('addon:agent.py', run.running)


if __name__ == '__main__':
    unittest.main()
