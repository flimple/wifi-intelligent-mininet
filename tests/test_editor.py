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

    def test_compiled_fallback_wall_source_matches_the_library(self):
        import ast
        src = (ROOT / 'src/top/libs/custom_gui.py').read_text(encoding='utf-8')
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


from src.top.libs import custom_edit as editor_ui  # noqa: E402
from src.top.libs import custom_gui  # noqa: E402


def extras_topology():
    """The office sample with every new section and x key set."""
    d = json.loads(OFFICE.read_text())
    d['vlans'] = [
        {'id': 10, 'name': 'staff', 'subnet': '192.168.10.0/24',
         'gateway': '192.168.10.1', 'router': 'h1', 'dhcp': 'd-staff',
         'ssids': ['Corp-Staff'], 'isolated': False},
        {'id': 20, 'name': 'guest', 'subnet': '192.168.20.0/24',
         'gateway': '192.168.20.1', 'isolated': True}]
    d['dhcp'] = [{'name': 'd-staff', 'software': 'dnsmasq', 'node': 'h1',
                  'vlan': 'staff', 'range': ['192.168.10.100',
                                             '192.168.10.199'],
                  'lease_s': 3600, 'gateway': '192.168.10.1',
                  'dns': ['192.168.10.1'],
                  'static': {'02:00:00:00:00:01': '192.168.10.5'}}]
    d['firewalls'] = [{'node': 'h1', 'default': 'drop', 'rules': [
        {'action': 'accept', 'src': 'vlan:staff', 'dst': 'any',
         'proto': 'tcp', 'port': '80', 'comment': 'web'}],
        'banned': ['10.0.0.66'], 'allowed': []}]
    d['auth'] = [{'name': 'corp', 'kind': 'internal',
                  'database': 'auth/auth.json', 'secret_env': 'RADIUS_SECRET'}]
    d['routines'] = [{'name': 'r1', 'station': 'sta1', 'play': 'clock',
                      'start_at': '09:00', 'repeat_days': True,
                      'speed_mps': 1.2, 'generated': 'manual',
                      'waypoints': [{'x': 1.0, 'y': 2.0, 'z': 0.0,
                                     'pause_s': 5.0, 'at': '09:30'}]}]
    d['daynight'] = {'enabled': True, 'start': '08:00', 'speed': 60.0,
                     'day_from': '07:00', 'night_from': '20:00'}
    d['heatmaps'] = [{'name': 'h', 'metric': 'rssi_dbm', 'vmin': -90.0,
                      'vmax': -30.0, 'colormap': 'rdylgn', 'mode': '2d',
                      'points': [{'x': 0.0, 'y': 0.0, 'value': -50.0}]}]
    d['accessPoints'][0]['x'] = {
        'ssids': [{'ssid': 'Corp-Staff', 'bssid': '', 'vlan': 'staff',
                   'security': 'wpa3-enterprise', 'auth': 'corp',
                   'eap': 'peap', 'hidden': False},
                  {'ssid': 'Corp-Guest', 'vlan': 'guest',
                   'security': 'wpa3-sae', 'passphrase': 'guestpass1'}],
        'commands': {'when': 'start', 'delay_s': 1.0,
                     'commands': ['iw dev ap1-wlan1 info']}}
    d['stations'][0]['x'] = {'credentials': {
        'identity': 'alice@example.test', 'password': 'demo',
        'ssid': 'Corp-Staff'}}
    for l in d['links']:
        if l.get('node1') == 'ap1':
            l['params']['x'] = {'vlan': {'mode': 'trunk', 'trunks': [10, 20]}}
        if l.get('node2') == 'h1':
            l['params']['x'] = {'vlan': {'mode': 'access', 'vlan': 10}}
    return d


class EditorExtrasTests(unittest.TestCase):
    roundtrip = EditorRoundTripTests.roundtrip

    def test_round_trip_keeps_every_new_key(self):
        data = extras_topology()
        for fmt in ('normalized', 'custom'):
            with self.subTest(fmt=fmt):
                back, _ = self.roundtrip(data, fmt)
                for k in custom_gui.TOP_LEVEL_KEYS:
                    self.assertEqual(back[k], data[k], k)
                self.assertEqual(back['accessPoints'][0]['x'],
                                 data['accessPoints'][0]['x'])
                self.assertEqual(back['stations'][0]['x'],
                                 data['stations'][0]['x'])
                self.assertNotIn('x', back['accessPoints'][0]['params'])
                links = dict(((l.get('node1'), l.get('node2')),
                              l['params'].get('x')) for l in back['links'])
                self.assertEqual(links[('ap1', 's1')]['vlan']['trunks'],
                                 [10, 20])
                self.assertEqual(links[('s1', 'h1')]['vlan'],
                                 {'mode': 'access', 'vlan': 10})
                self.assertEqual(back['version'], 2)
                self.assertEqual(editor_ui.schema_problems(back), [])

    def test_script_export_ignores_x_keys(self):
        _, doc = self.roundtrip(extras_topology(), 'normalized')
        src = custom_edit.script_from_normalized(
            custom_edit.doc_to_normalized(doc))
        compile(src, 'generated.py', 'exec')
        self.assertNotIn("'ssids'", src)

    def test_schema_problems_types_and_references(self):
        d = extras_topology()
        d['vlans'][0]['id'] = 'ten'
        d['accessPoints'][0]['x']['ssids'][0]['security'] = 'wpa9'
        probs = editor_ui.schema_problems(d)
        self.assertTrue(any('vlans[0].id' in p for p in probs), probs)
        self.assertTrue(any('wpa9' in p for p in probs), probs)
        d = extras_topology()
        d['vlans'][0]['gateway'] = '10.0.0.1'
        d['dhcp'][0]['range'] = ['192.168.99.1', '192.168.99.9']
        d['accessPoints'][0]['x']['ssids'][0]['auth'] = 'missing'
        d['accessPoints'][0]['x']['ssids'][1]['passphrase'] = 'short'
        d['routines'][0]['station'] = 'nobody'
        probs = editor_ui.schema_problems(d)
        for frag in ('outside 192.168.10.0/24', '192.168.99.1',
                     'needs an auth service', '8 characters', 'nobody'):
            self.assertTrue(any(frag in p for p in probs), (frag, probs))

    def test_field_text_round_trip(self):
        fm = dict((f['key'], f) for f in editor_ui.RULE_FIELDS)
        self.assertEqual(editor_ui.from_text(fm['when'],
                                             'level >= 3\ndept in a,b'),
                         [['level', '>=', 3], ['dept', 'in', ['a', 'b']]])
        with self.assertRaises(ValueError):
            editor_ui.from_text(fm['when'], 'level ~ 3')
        am = dict((f['key'], f) for f in editor_ui.ACCOUNT_FIELDS)
        attrs = {'level': 3, 'admin': False, 'department': 'sales'}
        txt = editor_ui.to_text(am['attributes'], attrs)
        self.assertEqual(editor_ui.from_text(am['attributes'], txt), attrs)
        lf = editor_ui.UF('dns', 'DNS', 'list')
        self.assertEqual(editor_ui.from_text(lf, ' a, b ,'), ['a', 'b'])

    def test_port_vlan_prompt_rules_and_new_vlan(self):
        self.assertTrue(editor_ui.needs_port_vlan('switch', 'host'))
        self.assertTrue(editor_ui.needs_port_vlan('ap', 'switch'))
        self.assertFalse(editor_ui.needs_port_vlan('ap', 'host'))
        self.assertFalse(editor_ui.needs_port_vlan('switch', 'ctrl'))
        v1 = editor_ui.new_vlan([])
        v2 = editor_ui.new_vlan([v1])
        self.assertNotEqual(v1['id'], v2['id'])
        self.assertNotEqual(v1['subnet'], v2['subnet'])
        link = {'p': {'extra': {}}}
        editor_ui.set_link_vlan(link, {'mode': 'access', 'vlan': 10})
        self.assertEqual(editor_ui.link_vlan_text(link), 'access VLAN 10')
        editor_ui.set_link_vlan(link, None)
        self.assertEqual(link['p']['extra'], {})

    def test_auth_db_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'auth', 'a.json')
            db = editor_ui.JsonAuthDB(path)
            db.add_account('bob@x', 'pw', {'level': 1})
            db.set_rules([{'name': 'all', 'when': [], 'vlan': 'staff',
                           'allow': True}])
            db.save()
            db2 = editor_ui.open_auth_db(tmp, path)
            self.assertEqual(db2.accounts()[0]['identity'], 'bob@x')
            self.assertEqual(db2.rules()[0]['vlan'], 'staff')

    def test_manual_path_is_planned_around_walls(self):
        w = custom_edit.default_wall()
        w.update(x=5.0, y=9.0, length=20.0, rotation=90.0, thickness=0.2,
                 height=0.0, z=0.0)     # x=5 from y=-1 to 19, open below
        pts = [{'x': 2.0, 'y': 5.0, 'z': 0.0},
               {'x': 8.0, 'y': 5.0, 'z': 0.0, 'pause_s': 3.0}]
        out = editor_ui.plan_waypoints(pts, [w], (-5, -5, 12, 22))
        self.assertGreater(len(out), 2)
        self.assertEqual(out[-1]['pause_s'], 3.0)
        path = editor_ui.routine_path({'waypoints': out})
        self.assertFalse(any(custom_edit.wall_crossed(w, a, b)
                             for a, b in zip(path, path[1:])))


class CheckScenarioTests(unittest.TestCase):
    """tests/checks/scenario.py is valid and keeps its secrets out."""

    def test_scenario_validates_and_hides_secrets(self):
        sys.path.insert(0, str(ROOT / 'tests' / 'checks'))
        try:
            import scenario
        finally:
            sys.path.pop(0)
        nd, s = scenario.make('/tmp/x/auth.json')
        self.assertEqual(editor_ui.schema_problems(nd), [])
        shown = json.dumps(scenario.copy_without_secrets(nd))
        for v in s.values():
            self.assertNotIn(v, shown)
        db = scenario.auth_db(s)
        self.assertEqual(len(db['accounts']), 3)
        self.assertFalse(db['default']['allow'])
