"""The launcher chooses the topology main.py runs ([run] topology)."""
import configparser
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('launcher_topo',
                                              ROOT / 'src/top/launcher.py')
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)


class TopologyChoiceTests(unittest.TestCase):
    def test_choice_is_saved_where_main_reads_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            ini = os.path.join(tmp, 'profile', 'launcher.ini')
            with mock.patch.object(L, 'INI', ini), \
                    mock.patch.object(L, 'PROFILE', os.path.dirname(ini)), \
                    mock.patch.object(L, 'match_owner', lambda p: None):
                s = L.Settings()
                self.assertEqual(s.topology(), '')
                s.set('theme', 'dark')
                s.set_topology('/x/data/topologies/lab.json')
                cp = configparser.ConfigParser()
                cp.read(ini)
                # main.py reads exactly this key
                self.assertEqual(cp.get('run', 'topology'),
                                 '/x/data/topologies/lab.json')
                self.assertEqual(cp.get('launcher', 'theme'), 'dark')
                self.assertEqual(L.Settings().topology(),
                                 '/x/data/topologies/lab.json')

    def test_main_has_no_command_line_options(self):
        src = (ROOT / 'src/top/main.py').read_text(encoding='utf-8')
        self.assertNotIn('argparse', src)
        self.assertIn("ini.get('run', 'topology'", src)
        self.assertLess(len(src.splitlines()), 70)

    def test_top_folder_has_only_the_app(self):
        top = ROOT / 'src' / 'top'
        tracked_py = sorted(p.name for p in top.glob('*.py'))
        self.assertEqual(tracked_py, ['launcher.py', 'main.py'])
        self.assertEqual(list(top.glob('experiments/*.py')), [])


if __name__ == '__main__':
    unittest.main()
