"""AI (src/ai/forest.py, src/ai/planner.py). Owner: D2."""
import importlib.util
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(
        'ai_' + name, ROOT / 'src' / 'ai' / (name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


planner = _load('planner')
forest = sys.modules.get('forest') or _load('forest')
from src.top.libs import custom_edit as editor_ui  # noqa: E402


def topo(ap_xy=((5, 5), (15, 5)), channels=(1, 1), walls=()):
    return {
        'network': {'mininet_wifi': {'noise_th': -91},
                    'propagation': {'model': 'logDistance', 'exp': 3.2}},
        'accessPoints': [{'name': 'ap%d' % (i + 1), 'params': {
            'channel': str(ch), 'mode': 'n', 'txpower': 15,
            'antennaGain': 5, 'position': '%g,%g,0' % xy}}
            for i, (xy, ch) in enumerate(zip(ap_xy, channels))],
        'stations': [{'name': 'sta1', 'params': {'position': '1,1,0'}},
                     {'name': 'sta2', 'params': {'position': '19,9,0'}}],
        'walls': list(walls),
        'routines': [{'name': 'r', 'station': 'sta1', 'speed_mps': 1.0,
                      'waypoints': [{'x': 9.0, 'y': 1.0, 'z': 0.0,
                                     'pause_s': 30.0}]}]}


def wall(x, y, length, rotation=90, loss=20.0):
    return {'x': x, 'y': y, 'length': length, 'thickness': 0.2,
            'rotation': rotation, 'height': 0, 'z': 0, 'loss': loss,
            'material': 'custom'}


class ForestTests(unittest.TestCase):
    def test_learns_a_non_linear_rule_and_round_trips(self):
        rng = random.Random(0)
        X = [[rng.uniform(-1, 1), rng.uniform(-1, 1)] for _ in range(300)]
        y = [int((a > 0) != (b > 0)) for a, b in X]          # XOR
        m = forest.RandomForest(n_trees=15, max_depth=6, seed=1).fit(X, y)
        acc = forest.scores(y, m.predict(X))['accuracy']
        self.assertGreater(acc, 0.9)
        back = forest.RandomForest.from_dict(json.loads(json.dumps(
            m.to_dict())))
        self.assertEqual(back.predict(X), m.predict(X))
        with self.assertRaises(ValueError):
            forest.RandomForest().fit([[0.0]], [1])


class PlannerTests(unittest.TestCase):
    def test_walls_lower_the_modeled_signal(self):
        nd = topo()
        env = planner.radio_env(nd)
        ap = planner.aps_of(nd)[0]
        free = planner.modeled_rssi(ap, (9, 5, 1), env)
        env['walls'] = [wall(7, 5, 10)]
        self.assertAlmostEqual(free - planner.modeled_rssi(ap, (9, 5, 1), env),
                               20.0, places=3)

    def test_dataset_is_deterministic_and_written_as_csv(self):
        nd = topo()
        a = planner.dataset_offline(nd, step=2.0, seed=3)
        self.assertEqual(a, planner.dataset_offline(nd, step=2.0, seed=3))
        with tempfile.TemporaryDirectory() as tmp:
            path = planner.write_csv(a, os.path.join(tmp, 'ai', 'd.csv'))
            back = planner.read_csv(path)
        self.assertEqual(len(back), len(a))
        self.assertEqual(tuple(back[0]), planner.COLUMNS)

    def test_model_beats_nothing_and_heatmaps_match_the_schema(self):
        nd = topo(walls=[wall(10, 5, 6, loss=15.0)])
        rows = planner.dataset_offline(nd, step=1.0, seed=0)
        m = planner.train(rows, n_trees=8)
        ev = planner.evaluate_model(m, planner.dataset_offline(
            nd, step=1.0, seed=1))
        self.assertGreater(ev['forest']['accuracy'], 0.8)
        for model in (None, m):
            h = planner.heatmap(nd, model, step=2.0)
            self.assertEqual(editor_ui.schema_problems({'heatmaps': [h]}),
                             [])
            self.assertTrue(h['points'])
        with tempfile.TemporaryDirectory() as tmp:
            p = planner.write_heatmap(h, os.path.join(tmp, 'h.csv'))
            with open(p) as fh:
                self.assertEqual(fh.readline().strip(), 'x,y,z,value,radius')

    def test_layout_optimiser_improves_a_bad_layout_on_held_out_points(self):
        nd = topo(ap_xy=((0, 0), (1, 0)), channels=(1, 6))
        nd['stations'][1]['params']['position'] = '60,40,0'   # big area
        nd['network']['propagation']['exp'] = 4.0              # lossy
        proposed = planner.optimise_layout(nd, None, step=4.0, move=8.0,
                                           rounds=8)
        cmp_ = planner.compare_layouts(nd, proposed, n_points=150)
        self.assertGreater(cmp_['held_out_points'], 100)
        self.assertLess(cmp_['proposed']['poor_rate_pct'],
                        cmp_['current']['poor_rate_pct'])
        self.assertGreater(cmp_['proposed']['mean_rssi_dbm'],
                           cmp_['current']['mean_rssi_dbm'])

    def test_channel_plan_separates_neighbours(self):
        nd = topo(channels=(6, 6))
        aps, env = planner.aps_of(nd), planner.radio_env(nd)
        self.assertEqual(len(planner.cochannel_pairs(aps, env)), 1)
        plan = planner.plan_channels(aps, env)
        self.assertEqual(planner.cochannel_pairs(aps, env, plan), [])
        # a 4th neighbour on 2.4 GHz goes to 5 GHz (mode n allows it)
        nd = topo(ap_xy=((5, 5), (6, 5), (7, 5), (8, 5)), channels=(1,) * 4)
        plan = planner.plan_channels(planner.aps_of(nd), planner.radio_env(nd))
        self.assertEqual(sorted(c['band'] for c in plan.values()),
                         ['2.4', '2.4', '2.4', '5'])

    def test_switch_policy(self):
        plan = {'ap1': {'band': '2.4', 'channel': 6}}
        m = {'channel': {'channel': 1, 'band': '2.4'}}
        self.assertEqual(planner.decide_switch('ap1', m, plan),
                         ('channel', 6))
        busy = {'channel': {'channel': 6, 'band': '2.4'},
                'airtime': {'busy_pct': 90.0}}
        self.assertEqual(planner.decide_switch('ap1', busy, plan),
                         ('band', '5'))
        calm = {'channel': {'channel': 6, 'band': '2.4'},
                'airtime': {'busy_pct': 10.0}}
        self.assertIsNone(planner.decide_switch('ap1', calm, plan))

    def test_zones_follow_the_routines(self):
        z = planner.predict_zones(topo(), step=2.0)
        self.assertEqual(z['hot'][0]['x'], 20.0)    # sta2 never moves
        self.assertAlmostEqual(sum(z['ap_load'].values()), 2.0, places=3)
        self.assertEqual(editor_ui.schema_problems({'heatmaps': [
            z['heatmap']]}), [])


class FakeSim(object):
    def __init__(self):
        self.calls = []
        self.pos = (0, 0, 0)

    def __getattr__(self, name):
        def call(*a, **k):
            self.calls.append((name, a))
            return True
        return call

    def set_position(self, st, x, y, z=0.0):
        self.pos = (x, y, z)
        return {'x': x, 'y': y, 'z': z}

    def get_measures(self, device, kinds=(), target=None, count=5):
        if device.startswith('ap'):
            return [{'kind': 'channel', 'values': {'channel': 1,
                                                   'band': '2.4'}}]
        near = self.pos[0] < 10
        return [{'kind': 'association', 'values': {'ap': 'ap1' if near
                                                   else None}},
                {'kind': 'rssi', 'values': {'dbm': -50.0}},
                {'kind': 'throughput', 'values': {'tcp_mbps': 30.0}}]

    def devices(self):
        return {'aps': ['ap1', 'ap2']}

    def heatmap_load(self, data, fmt='json', name=None):
        self.calls.append(('heatmap_load', (fmt, name)))
        return name


class LiveTests(unittest.TestCase):
    def test_live_dataset_takes_and_releases_control(self):
        sim = FakeSim()
        planner.time.sleep = lambda s: None
        rows = planner.dataset_live(sim, topo(), 'sta1',
                                    [(1, 1, 1), (15, 1, 1)])
        self.assertEqual([r['poor'] for r in rows], [0, 1])
        self.assertEqual(rows[0]['best_rssi_dbm'], -50.0)
        names = [c[0] for c in sim.calls]
        self.assertEqual(names[0], 'take_control')
        self.assertEqual(names[-1], 'release_control')

    def test_auto_switch_and_heatmap_push(self):
        sim = FakeSim()
        plan = {'ap1': {'band': '2.4', 'channel': 6},
                'ap2': {'band': '5', 'channel': 36}}
        log = planner.auto_switch(sim, plan)
        self.assertEqual([(e['ap'], e['action'], e['value']) for e in log],
                         [('ap1', 'channel', 6), ('ap2', 'band', '5')])
        self.assertIn(('set_channel', ('ap1', 6)), sim.calls)
        self.assertEqual(planner.push_heatmap(sim, {'name': 'h'}), 'h')
        self.assertIn(('heatmap_enable', (True, 'h')), sim.calls)


class SklearnForestTests(unittest.TestCase):
    def setUp(self):
        try:
            import sklearn  # noqa: F401
        except ImportError:
            self.skipTest('scikit-learn not installed')

    def test_converted_trees_predict_like_sklearn(self):
        from sklearn.ensemble import RandomForestClassifier
        rng = random.Random(2)
        X = [[rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0, 5)]
             for _ in range(300)]
        y = [int((a > 0) != (b > 0)) for a, b, _ in X]
        m = forest.RandomForest(n_trees=10, max_depth=6, seed=4).fit_sklearn(
            X, y)
        ref = RandomForestClassifier(n_estimators=10, max_depth=6,
                                     min_samples_leaf=3, max_features='sqrt',
                                     random_state=4).fit(X, y)
        for a, b in zip(m.predict_proba(X), ref.predict_proba(X)[:, 1]):
            self.assertAlmostEqual(a, b, places=9)
        back = forest.RandomForest.from_dict(json.loads(json.dumps(
            m.to_dict())))
        self.assertEqual(back.trainer, 'scikit-learn')
        self.assertEqual(back.predict(X), m.predict(X))

    def test_planner_uses_sklearn_when_installed(self):
        rows = planner.dataset_offline(topo(), step=2.0, seed=0)
        self.assertEqual(planner.train(rows, n_trees=5).trainer,
                         'scikit-learn')
        self.assertEqual(planner.train(rows, n_trees=5, sklearn=False).trainer,
                         'pure-python')


if __name__ == '__main__':
    unittest.main()
