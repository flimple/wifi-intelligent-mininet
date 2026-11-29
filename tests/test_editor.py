"""Editor (custom_edit.py: file formats, script export, menus). Owner: D2."""
from tests.helpers import *  # noqa: F401,F403  (imports, ROOT, OFFICE, gui, fakes)
from tests.helpers import (FakePropagationModel, fake_mininet, small_topology,
                           _display, ROOT, OFFICE, gui)


class EditorRoundTripTests(unittest.TestCase):
    def roundtrip(self, data, fmt):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, 'in.json')
            out = os.path.join(tmp, 'out.json')
            with open(src, 'w') as fh:
                json.dump(data, fh)
            doc, _ = custom_edit.read_doc(src)
            custom_edit.write_doc(doc, out, fmt)
            return custom_edit.load_normalized(out), doc

    def test_unknown_keys_and_created_survive_both_formats(self):
        data = json.loads(OFFICE.read_text())
        data['connectivity'] = {'enabled': True, 'timeout': 30}
        data['network']['mininet_wifi']['mode'] = 'g'
        data['network']['future_flag'] = 1
        data['editor']['notes'] = 'keep me'
        for fmt in ('normalized', 'custom'):
            with self.subTest(fmt=fmt):
                back, _ = self.roundtrip(data, fmt)
                self.assertEqual(back['connectivity'], data['connectivity'])
                self.assertEqual(back['network']['mininet_wifi']['mode'], 'g')
                self.assertEqual(back['network']['future_flag'], 1)
                self.assertEqual(back['editor']['notes'], 'keep me')
                self.assertEqual(back['created'], data['created'])

    def test_missing_medium_flags_mean_off_like_the_builder(self):
        data = json.loads(OFFICE.read_text())
        del data['network']['wmediumd'], data['network']['interference']
        back, doc = self.roundtrip(data, 'normalized')
        self.assertFalse(doc['net']['wmediumd'])
        self.assertFalse(back['network']['wmediumd'])
        self.assertFalse(back['network']['interference'])

    def test_compiled_fallback_wall_source_matches_walls_py(self):
        import ast
        src = (ROOT / 'src/top/libs/walls.py').read_text()
        funcs = dict((n.name, ast.get_source_segment(src, n))
                     for n in ast.parse(src).body
                     if isinstance(n, ast.FunctionDef))
        expected = '\n\n\n'.join(funcs[k] for k in (
            'wall_db', 'wall_crossed', 'wall_loss', 'apply_walls'))
        self.assertEqual(custom_edit.WALL_FUNCS_SRC, expected)

    def test_exported_script_keeps_strings_exactly(self):
        nd = custom_edit.load_normalized(str(OFFICE))
        nd['walls'][0]['name'] = 'untrue null wall'
        nd['editor']['pictures'][0]['path'] = '/home/null/true_plan.png'
        src = custom_edit.script_from_normalized(nd)
        compile(src, 'generated.py', 'exec')
        consts = '\n'.join(line for line in src.split('def topology')[0].splitlines()
                           if not line.startswith(('from mininet', 'from mn_wifi')))
        ns = {}
        exec(consts, ns)
        self.assertEqual(ns['WALLS'][0]['name'], 'untrue null wall')
        self.assertEqual(ns['PICTURES'][0]['path'], '/home/null/true_plan.png')
        self.assertIn('    finally:\n', src)                  # always stops


@unittest.skipUnless(os.environ.get('DISPLAY') and _display(),
                     'needs Tkinter and a display')
class EditorMenuTests(unittest.TestCase):
    def test_devices_list_menu_opens_for_every_device(self):
        import tkinter
        with tempfile.TemporaryDirectory() as home, \
                patch.dict(os.environ, {'HOME': home}):
            ed = custom_edit.Editor(str(OFFICE))
            try:
                ed.root.update()
                for n in list(ed.nodes.values()):
                    row = next(r for r in ed.tree_rows() if r['name'] == n['name'])
                    menu = tkinter.Menu(ed.root, tearoff=0)
                    ed.tree_menu(menu, row)            # raised before the fix
                    self.assertGreater(menu.index('end'), 2)
            finally:
                ed.dirty = False
                ed.root.destroy()


if __name__ == '__main__':
    unittest.main()


class EditorDataDirTests(unittest.TestCase):
    def test_data_dir_is_src_top_data(self):
        self.assertEqual(os.path.normcase(custom_edit.DATA_DIR),
                         os.path.normcase(str(ROOT / 'src/top/data')))

    def test_default_save_dir(self):
        self.assertEqual(custom_edit.default_save_dir('/x/y/t.json'),
                         os.path.abspath('/x/y'))
        self.assertIn(custom_edit.default_save_dir(),
                      (custom_edit.DATA_DIR, custom_edit.TOPOLOGIES_DIR))

    def test_no_mininet_import_at_module_level(self):
        import ast
        src = (ROOT / 'src/top/libs/custom_edit.py').read_text(encoding='utf-8')
        for node in ast.parse(src).body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [getattr(node, 'module', '') or ''] + [
                    a.name for a in node.names]
                self.assertFalse(any(n.startswith(('mininet', 'mn_wifi'))
                                     for n in names), names)
