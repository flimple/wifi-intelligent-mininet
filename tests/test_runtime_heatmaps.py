"""Heatmaps of the simulator API (D1 task 8): src/top/libs/runtime/
heatmaps.py through the Runtime, against a fake network."""
import json
import os
import tempfile
import unittest

from src.top.libs.runtime import heatmaps as hm
from src.top.libs.simapi.errors import ApiError
from tests.test_runtime_netops import build

H = {'name': 'rssi', 'metric': 'rssi_dbm', 'vmin': -90, 'vmax': -30,
     'colormap': 'rdylgn', 'mode': '2d',
     'points': [{'x': 1, 'y': 2, 'value': -90}, {'x': 3, 'y': 4, 'z': 1,
                                                 'value': -30, 'radius': 2}]}
CSV = 'x,y,z,value,radius\n1,2,0,0.1,3\n4,5,0,0.9,\n'


class HeatmapTests(unittest.TestCase):
    def setUp(self):
        self.rt, _ = build()

    def test_every_input_form(self):
        self.assertEqual(self.rt.heatmap_load(H), 'rssi')
        self.assertEqual(self.rt.heatmap_load(json.dumps(H), name='j'), 'j')
        self.assertEqual(self.rt.heatmap_load(CSV, 'csv', 'c'), 'c')
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, 'zones.csv')
            with open(p, 'w') as fh:
                fh.write(CSV)
            self.assertEqual(self.rt.heatmap_load(p), 'zones')
            p = os.path.join(tmp, 'h.json')
            with open(p, 'w') as fh:
                json.dump(dict(H, name='from-file'), fh)
            self.assertEqual(self.rt.heatmap_load(p), 'h')
        self.assertEqual(self.rt.heatmap_list(), ['c', 'h', 'j', 'rssi',
                                                  'zones'])
        c = self.rt.heatmaps['c']
        self.assertEqual((c['vmin'], c['vmax']), (0.1, 0.9))   # from the data
        self.assertEqual(c['points'][1]['radius'], 3.0)       # default

    def test_hidden_heatmaps_are_not_drawn(self):
        self.rt.heatmap_load(H)
        self.rt.heatmap_load(CSV, 'csv', 'c')
        drawn = [h['name'] for h in self.rt.viewer_state()['heatmaps']]
        self.assertEqual(sorted(drawn), ['c', 'rssi'])
        self.rt.heatmap_enable(False, 'rssi')
        self.assertEqual([h['name'] for h in
                          self.rt.viewer_state()['heatmaps']], ['c'])
        self.rt.heatmap_enable(False)
        self.assertEqual(self.rt.viewer_state()['heatmaps'], [])
        self.rt.heatmap_enable(True)
        self.assertEqual(len(self.rt.viewer_state()['heatmaps']), 2)
        self.rt.heatmap_clear('c')
        self.assertEqual(self.rt.heatmap_list(), ['rssi'])
        self.rt.heatmap_clear()
        self.assertEqual(self.rt.heatmap_list(), [])
        with self.assertRaises(ApiError):
            self.rt.heatmap_enable(True, 'nope')

    def test_colors_follow_the_colormap(self):
        self.rt.heatmap_load(H)
        pts = self.rt.viewer_state()['heatmaps'][0]['points']
        self.assertEqual(pts[0]['color'], '#d73027')            # vmin: red
        self.assertEqual(pts[1]['color'], '#1a9850')            # vmax: green
        h = hm.parse_heatmap(dict(H, colormap='heat'))
        self.assertEqual(hm.color(h, 1000), '#bd0026')          # clamped

    def test_bad_input_and_api_lists(self):
        for bad in ({'points': []}, {'points': [{'x': 1}]}, '{nope',
                    'a,b\n1,2'):
            with self.assertRaises(ApiError):
                hm.parse_heatmap(bad, 'csv' if isinstance(bad, str) and
                                 ',' in bad else 'json')
        for m in hm.Heatmaps.HEATMAP_API:
            self.assertIn(m, self.rt.API)
            self.assertIn(m, self.rt.DIRECT)

    def test_topology_heatmaps_load_at_start(self):
        rt, _ = build({'heatmaps': [H]})
        self.assertEqual(rt.heatmap_list(), ['rssi'])


if __name__ == '__main__':
    unittest.main()
