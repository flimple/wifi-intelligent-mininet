"""Regression tests for the 2026-11-28 review fixes (docs/REVIEW_FIXES.md).

No root, Mininet-WiFi or Ryu needed: those modules are replaced by small
fakes. The editor menu test needs Tkinter and a display and is skipped
otherwise.
"""
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.top.libs import connectivity, custom_edit, fsutil, ui_common, walls

ROOT = Path(__file__).resolve().parents[1]
OFFICE = ROOT / 'src/top/resources/office_baseline.json'

spec = importlib.util.spec_from_file_location('custom_gui_fixes',
                                              ROOT / 'src/top/libs/custom_gui.py')
gui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gui)


# --------------------------------------------------------------- fakes ----
class FakePropagationModel:
    def __init__(self, intf, apintf, dist=0):
        self.rssi = -40.0


def fake_mininet(fail=None):
    """sys.modules entries for a fake Mininet / Mininet-WiFi. ``fail`` names
    the step that raises ('link', 'build' or 'start')."""
    created = []

    class Node:
        def __init__(self, name, **params):
            self.name, self.params = name, params

        def start(self, controllers=()):
            if fail == 'start':
                raise RuntimeError('start failed')

    class Net:
        def __init__(self, **kw):
            self.kw, self.stopped = kw, False
            self.controllers, self.stations, self.cars = [], [], []
            created.append(self)

        def _add(self, name, **params):
            return Node(name, **params)
        addStation = addAccessPoint = addHost = addSwitch = addCar = _add

        def addController(self, name, **params):
            node = Node(name, **params)
            self.controllers.append(node)
            return node

        def configureNodes(self):
            pass

        def setPropagationModel(self, **kw):
            pass

        def addLink(self, *a, **kw):
            if fail == 'link':
                raise RuntimeError('link failed')

        def build(self):
            if fail == 'build':
                raise RuntimeError('build failed')

        def stop(self):
            self.stopped = True

    def module(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        return m
    classes = dict((n, type(n, (), {})) for n in (
        'Controller', 'RemoteController', 'OVSController', 'OVSKernelSwitch',
        'OVSSwitch', 'UserSwitch', 'OVSKernelAP', 'UserAP'))
    pm = type('PropagationModel', (FakePropagationModel,), {})
    mods = {
        'mininet': module('mininet'),
        'mininet.node': module('mininet.node', **classes),
        'mininet.link': module('mininet.link', TCLink=object),
        'mininet.log': module('mininet.log', info=lambda *a: None),
        'mn_wifi': module('mn_wifi'),
        'mn_wifi.net': module('mn_wifi.net', Mininet_wifi=Net),
        'mn_wifi.node': module('mn_wifi.node', OVSKernelAP=classes['OVSKernelAP'],
                               UserAP=classes['UserAP']),
        'mn_wifi.link': module('mn_wifi.link', wmediumd=object(), adhoc=object(),
                               mesh=object()),
        'mn_wifi.wmediumdConnector': module('mn_wifi.wmediumdConnector',
                                            interference=object()),
        'mn_wifi.propagationModels': module('mn_wifi.propagationModels',
                                            PropagationModel=pm),
    }
    return mods, created


def small_topology():
    return {
        'network': {'wmediumd': False},
        'accessPoints': [{'name': 'ap1', 'params': {'cls': 'OVSKernelAP'}}],
        'hosts': [{'name': 'h1', 'params': {'ip': '10.0.0.1/24'}}],
        'controllers': [{'name': 'c0', 'params': {'controller': 'Controller'}}],
        'links': [{'type': 'wired', 'node1': 'ap1', 'node2': 'h1'}],
        'start': {'ap1': ['c0']},
    }


# ------------------------------------------------------- build_network ----
class BuildNetworkCleanupTests(unittest.TestCase):
    def test_failed_build_stops_the_half_built_network(self):
        for step in ('link', 'build', 'start'):
            with self.subTest(step=step):
                mods, created = fake_mininet(fail=step)
                with patch.dict(sys.modules, mods):
                    with self.assertRaisesRegex(RuntimeError, step):
                        custom_edit.build_network(small_topology(), validate=False)
                self.assertEqual(len(created), 1)
                self.assertTrue(created[0].stopped)

    def test_bad_file_is_rejected_before_anything_is_created(self):
        bad_class = small_topology()
        bad_class['accessPoints'][0]['params']['cls'] = 'OVSKernalAP'
        bad_link = small_topology()
        bad_link['links'].append({'type': 'wired', 'node1': 'ap1', 'node2': 'h9'})
        bad_start = small_topology()
        bad_start['start']['ap1'] = ['c9']
        for nd, message in ((bad_class, 'unknown cls'), (bad_link, 'h9'),
                            (bad_start, 'c9')):
            with self.subTest(message=message):
                mods, created = fake_mininet()
                with patch.dict(sys.modules, mods):
                    with self.assertRaisesRegex(ValueError, message):
                        custom_edit.build_network(nd, validate=False)
                self.assertEqual(created, [])

    def test_successful_build_returns_running_network(self):
        mods, created = fake_mininet()
        with patch.dict(sys.modules, mods):
            net = custom_edit.build_network(small_topology(), validate=False)
        self.assertIs(net, created[0])
        self.assertFalse(net.stopped)


# ------------------------------------------------------------- walls ----
class WallRegistryTests(unittest.TestCase):
    def setUp(self):
        self.mods, _ = fake_mininet()
        self.pm = self.mods['mn_wifi.propagationModels'].PropagationModel
        self.patcher = patch.dict(sys.modules, self.mods)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def rssi(self):
        node = lambda x: SimpleNamespace(getxyz=lambda: (x, 0.0, 0.0))
        return self.pm(SimpleNamespace(node=node(0.0)),
                       SimpleNamespace(node=node(10.0))).rssi

    def test_apply_move_and_clear(self):
        wall = {'name': 'w1', 'x': 5.0, 'y': 0.0, 'z': 0.0, 'length': 4.0,
                'thickness': 0.2, 'rotation': 90.0, 'height': 0.0,
                'loss': 8.0, 'material': 'custom'}
        walls.apply_walls([wall])
        self.assertEqual(self.rssi(), -48.0)
        self.assertTrue(walls.update_active_wall('w1', y=50.0))   # moved away
        self.assertEqual(self.rssi(), -40.0)
        self.assertFalse(walls.update_active_wall('nope', y=0.0))
        walls.update_active_wall('w1', y=0.0)
        walls.apply_walls([])                                   # clears
        self.assertEqual(self.rssi(), -40.0)
        walls.apply_walls([wall])                               # hook once
        walls.apply_walls([wall])
        self.assertEqual(self.rssi(), -48.0)


# ------------------------------------------------------- file formats ----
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


# --------------------------------------------------------- validator ----
class ValidatorTests(unittest.TestCase):
    def test_pings_configured_address_and_reports_in_order(self):
        data = {'hosts': [{'name': n, 'params': {'ip': ip}} for n, ip in
                          (('h1', '10.0.0.1/24'), ('h2', '10.0.0.2/24'),
                           ('h3', '10.0.0.3/24'))]}
        node = Mock()
        node.intfList.return_value = []
        node.wintfs = {}
        net = Mock(links=[])
        net.get.return_value = node
        v = connectivity.Validator(net, data, connectivity.parse_options(data),
                                   lambda s: None)
        pinged = []
        own = iter(['10.0.0.1', '10.0.0.2', '10.0.0.3'])   # one per node

        def command(argv, node=None):
            if argv[0] == 'ip':
                # A management address first, the configured one second.
                return json.dumps([{'ifname': 'eth0', 'addr_info': [
                    {'family': 'inet', 'scope': 'global',
                     'local': '192.168.50.9', 'prefixlen': 24},
                    {'family': 'inet', 'scope': 'global',
                     'local': next(own), 'prefixlen': 24}]}])
            if argv[0] == 'ping':
                pinged.append(argv[-1])
                return '1 packets transmitted, 1 received'
            return '[]'
        v.command = command
        results = v.run()
        self.assertTrue(pinged)
        self.assertFalse(any(a == '192.168.50.9' for a in pinged))
        checks = [check for _, check, _ in results if '->' in check]
        self.assertEqual(checks, ['h1 -> h2', 'h1 -> h3', 'h2 -> h1',
                                  'h2 -> h3', 'h3 -> h1', 'h3 -> h2'])


# --------------------------------------------------------------- viewer ----
class ViewerTests(unittest.TestCase):
    def test_prefix_is_kept_when_ip_typed_without_mask(self):
        intf = SimpleNamespace(name='sta1-wlan0', prefixLen=24)
        node = SimpleNamespace(name='sta1', wintfs={0: intf}, intfs={},
                               params={'ip': '192.168.10.11/24'},
                               waiting=False, setIP=Mock())
        g = gui.WifiGUI.__new__(gui.WifiGUI)
        g.net = SimpleNamespace(nameToNode={'sta1': node}, stations=[node],
                                cars=[], aps=[])
        g._notice = Mock()
        g._live('sta1', {'ip': '192.168.10.50'})
        node.setIP.assert_called_once_with('192.168.10.50', prefixLen=24,
                                           intf='sta1-wlan0')
        self.assertEqual(gui._prefix_len(SimpleNamespace(params={'ip': '1.2.3.4/16'})), 16)
        self.assertEqual(gui._prefix_len(SimpleNamespace(params={})), 8)

    def test_moves_wait_while_a_shell_is_busy(self):
        node = SimpleNamespace(name='sta1', wintfs={0: object()}, waiting=True,
                               setPosition=Mock())
        g = gui.WifiGUI.__new__(gui.WifiGUI)
        g.net = SimpleNamespace(nameToNode={'sta1': node}, stations=[node],
                                cars=[], aps=[])
        g.overrides, g._pending_moves, g._walls_dirty = {}, {}, False
        g._apply_move('sta1', 1.0, 2.0, 0.0)
        node.setPosition.assert_not_called()
        node.waiting = False
        g._retry_pending()
        node.setPosition.assert_called_once_with('1.00,2.00,0.00')
        self.assertEqual(g._pending_moves, {})

    def test_wall_drag_moves_the_applied_wall_and_relinks(self):
        sta = SimpleNamespace(name='sta1', waiting=False, configLinks=Mock())
        g = gui.WifiGUI.__new__(gui.WifiGUI)
        g.net = SimpleNamespace(nameToNode={}, stations=[sta], cars=[], aps=[])
        g.layout = {'walls': [{'name': 'w1', 'x': 0.0, 'y': 0.0}]}
        g._walls_dirty, g.allow_move = False, True
        with patch.object(gui, 'update_active_wall', return_value=True) as upd:
            g._handle(('wall_move', 0, 3.0, 4.0))
        upd.assert_called_once_with('w1', x=3.0, y=4.0)
        sta.configLinks.assert_called_once_with()
        self.assertEqual(g.layout['walls'][0]['x'], 3.0)

    def test_viewer_cli_output_only_captures_its_own_thread(self):
        real, got = io.StringIO(), []
        proxy = gui._ThreadStdout(real, threading.current_thread(), got.append)
        proxy.write('mine')
        t = threading.Thread(target=lambda: proxy.write('other'))
        t.start()
        t.join()
        self.assertEqual(got, ['mine'])
        self.assertEqual(real.getvalue(), 'other')


# ------------------------------------------------------------ fsutil ----
class FsutilTests(unittest.TestCase):
    def test_atomic_write_and_owner_matching(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'a.json')
            fsutil.atomic_write(path, 'one')
            fsutil.atomic_write(path, 'two')
            self.assertEqual(Path(path).read_text(), 'two')
            self.assertFalse(os.path.exists(path + '.tmp'))
            with patch.object(fsutil.os, 'geteuid', return_value=0), \
                    patch.dict(os.environ, {'SUDO_UID': '1234', 'SUDO_GID': '99'}), \
                    patch.object(fsutil.os, 'chown') as chown:
                fsutil.match_owner(os.path.join(tmp, 'new'))
                chown.assert_called_once_with(os.path.join(tmp, 'new'), 1234, 99)
                chown.reset_mock()
                fsutil.match_owner(path + '.x', like=path)
                st = os.stat(path)
                chown.assert_called_once_with(path + '.x', st.st_uid, st.st_gid)


# --------------------------------------------------------- controller ----
class RyuControllerTests(unittest.TestCase):
    def load(self):
        def module(name, **attrs):
            m = types.ModuleType(name)
            m.__dict__.update(attrs)
            return m

        class RyuApp:
            def __init__(self, *a, **kw):
                self.logger = Mock()

        def set_ev_cls(*a, **kw):
            return lambda f: f

        class Ethernet:
            pass
        mods = {
            'ryu': module('ryu'), 'ryu.base': module('ryu.base'),
            'ryu.base.app_manager': module('ryu.base.app_manager', RyuApp=RyuApp),
            'ryu.controller': module('ryu.controller'),
            'ryu.controller.ofp_event': module('ryu.controller.ofp_event',
                                               EventOFPSwitchFeatures=1,
                                               EventOFPPacketIn=2),
            'ryu.controller.handler': module('ryu.controller.handler',
                                             CONFIG_DISPATCHER=1, MAIN_DISPATCHER=2,
                                             set_ev_cls=set_ev_cls),
            'ryu.ofproto': module('ryu.ofproto'),
            'ryu.ofproto.ofproto_v1_3': module('ryu.ofproto.ofproto_v1_3',
                                               OFP_VERSION=4),
            'ryu.lib': module('ryu.lib'),
            'ryu.lib.packet': module('ryu.lib.packet'),
        }
        mods['ryu.lib.packet'].packet = module('packet')
        mods['ryu.lib.packet'].ethernet = module('ethernet', ethernet=Ethernet)
        mods['ryu.lib.packet'].ether_types = module('ether_types', ETH_TYPE_LLDP=0x88cc)
        with patch.dict(sys.modules, mods):
            spec = importlib.util.spec_from_file_location(
                'sdn_controller_test', ROOT / 'src/wifi/sdn_controller.py')
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
        return m, mods

    def test_roaming_station_flows_expire_and_are_deleted(self):
        m, mods = self.load()
        app = m.LearningSwitch13()
        sent = []
        ofproto = SimpleNamespace(OFPP_FLOOD=0xfffb, OFP_NO_BUFFER=0xffffffff,
                                  OFPIT_APPLY_ACTIONS=4, OFPFC_DELETE=3,
                                  OFPTT_ALL=0xff, OFPP_ANY=0xffffffff,
                                  OFPG_ANY=0xffffffff)
        parser = SimpleNamespace(
            OFPMatch=lambda **kw: kw, OFPActionOutput=lambda port, *a: ('out', port),
            OFPInstructionActions=lambda t, acts: acts,
            OFPFlowMod=lambda **kw: ('flowmod', kw),
            OFPPacketOut=lambda **kw: ('packetout', kw))
        dp = SimpleNamespace(id=1, ofproto=ofproto, ofproto_parser=parser,
                             send_msg=sent.append)

        def packet_in(src, dst, port):
            eth = SimpleNamespace(src=src, dst=dst, ethertype=0x0800)
            mods['ryu.lib.packet'].packet.Packet = lambda data: SimpleNamespace(
                get_protocol=lambda cls: eth)
            m.packet = mods['ryu.lib.packet'].packet
            msg = SimpleNamespace(datapath=dp, match={'in_port': port}, data=b'',
                                  buffer_id=ofproto.OFP_NO_BUFFER)
            app.packet_in_handler(SimpleNamespace(msg=msg))

        packet_in('aa', 'bb', 1)          # learn aa on port 1
        packet_in('bb', 'aa', 2)          # learn bb, install flow to aa
        flows = [kw for kind, kw in sent if kind == 'flowmod']
        self.assertEqual(flows[-1]['idle_timeout'], m.IDLE_TIMEOUT)
        self.assertEqual(flows[-1]['hard_timeout'], m.HARD_TIMEOUT)
        sent.clear()
        packet_in('aa', 'bb', 3)          # aa roamed to port 3
        deletes = [kw for kind, kw in sent
                   if kind == 'flowmod' and kw.get('command') == ofproto.OFPFC_DELETE]
        self.assertEqual(len(deletes), 1)
        self.assertEqual(deletes[0]['match'], {'eth_dst': 'aa'})
        self.assertEqual(app.mac_to_port[1]['aa'], 3)


# ------------------------------------------------- editor (needs Tk) ----
def _display():
    try:
        import tkinter
        tkinter.Tk().destroy()
        return True
    except Exception:
        return False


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


# ------------------------------------------- shared navigation (both apps) ----
class SharedNavigationTests(unittest.TestCase):
    def win(self):
        w = SimpleNamespace(yaw=0.0, pitch=0.5, scale=10.0, pan=[0.0, 0.0],
                            user_view=False, redraws=0)
        w.size = lambda: (800, 600)
        w.redraw = lambda: setattr(w, 'redraws', w.redraws + 1)
        w.fit = Mock()
        return w

    def test_camera_helpers_and_keys(self):
        w = self.win()
        ui_common.cam_pan(w, 10, -5)
        self.assertEqual(w.pan, [10.0, -5.0])
        ui_common.cam_zoom(w, 2.0, 400, 300)           # zoom at the centre
        self.assertEqual(w.scale, 20.0)
        ui_common.cam_rotate(w, 0.1, 10.0)               # pitch is clamped
        self.assertEqual(w.pitch, ui_common.PITCH_MAX)
        self.assertTrue(w.user_view)
        key = lambda k, state=0: SimpleNamespace(keysym=k, state=state)
        self.assertTrue(ui_common.nav_key(w, key('Home')))
        w.fit.assert_called_once_with()
        self.assertTrue(ui_common.nav_key(w, key('Left', 0x0001)))  # rotate
        self.assertFalse(ui_common.nav_key(w, key('q')))

    def test_quality_levels_adapt(self):
        perf = ui_common.Perf('auto')
        for _ in range(5):
            perf.record(0.2)                             # slow frames
        self.assertNotEqual(perf.level, 'high')
        perf.set_mode('low')
        self.assertEqual(perf.q('rings'), (0,))


@unittest.skipUnless(os.environ.get('DISPLAY') and _display(),
                     'needs Tkinter and a display')
class ViewerNavigationTests(unittest.TestCase):
    def test_viewer_has_the_editor_controls(self):
        import queue
        with tempfile.TemporaryDirectory() as home, \
                patch.dict(os.environ, {'HOME': home}):
            inq = queue.Queue()
            inq.put({'nodes': [{'name': 'ap1', 'kind': 'ap', 'xyz': (0, 0, 0),
                                'range': 20.0, 'ap': None, 'rssi': None,
                                'info': {}}], 'links': [], 'traffic': []})
            w = gui._Window(inq, queue.Queue(), {'size': (800, 600),
                                                 'title': 't', 'theme': None,
                                                 'allow_move': True})
            try:
                import time
                end = time.time() + 5            # first tick runs after 50 ms
                while not w.data['nodes'] and time.time() < end:
                    w.root.update()
                    time.sleep(0.02)
                self.assertIn('Settings', w.ribbon.tabs)
                labels = [l for l, _ in w.palette_actions()]
                self.assertIn('Go to: ap1', labels)
                scale = w.scale
                w.navpad.press('zoom_in')
                w.navpad.release()
                self.assertGreater(w.scale, scale)
                w.quality.set('low')
                self.assertEqual(w.perf.level, 'low')
            finally:
                w.root.destroy()


# ---------------------------------------------------- recreated launcher ----
class LauncherTests(unittest.TestCase):
    def load(self):
        spec = importlib.util.spec_from_file_location(
            'launcher_test', ROOT / 'src/top/launcher.py')
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def test_how_programs_are_started(self):
        L = self.load()
        with patch.object(L, 'is_root', return_value=True), \
                patch.object(L, 'find_terminal', return_value=('xterm', '/x')):
            self.assertEqual(L.plan('/p/main.py', 't', True, True)[1], 'hidden')
            argv, how = L.plan('/p/main.py', 't', True, False)
            self.assertEqual((how, argv[0], argv[-1]), ('root-term', '/x', '/p/main.py'))
        with patch.object(L, 'is_root', return_value=False), \
                patch.object(L, 'find_terminal', return_value=('gnome-terminal', '/g')):
            argv, how = L.plan('/p/main.py', 't', True, True)
            self.assertEqual(how, 'term')
            self.assertIn('sudo', argv)                  # password in the window
            self.assertEqual(L.plan('/p/libs/miniedit', 'e', False, False),
                             (['/p/libs/miniedit'], 'direct'))

    def test_system_check_reports_problems_with_fixes(self):
        L = self.load()
        answers = {'systemctl is-active openvswitch-switch': (3, 'inactive'),
                   'modinfo': (1, '')}

        def run(cmd, timeout=20):
            for k, v in answers.items():
                if k in cmd:
                    return v
            return (0, '0')
        res = L.system_checks(run=run)
        levels = dict((what, (lvl, fix)) for lvl, what, fix in res)
        self.assertEqual(levels['Kernel module mac80211_hwsim not found'][0], 'bad')
        self.assertTrue(levels['Kernel module mac80211_hwsim not found'][1])
        self.assertTrue(any(w.startswith('Open vSwitch service is not running')
                            for w in levels))


class ReliableConnectTests(unittest.TestCase):
    def fake(self, link_outputs):
        calls = []
        outputs = iter(link_outputs)

        def pexec(cmd):
            calls.append(cmd)
            if ' link' in cmd:
                return (next(outputs, 'Not connected.'), '', 0)
            return ('', '', 0)
        intf = SimpleNamespace(name='sta1-wlan0', pexec=pexec, setConnected=Mock())
        ap = SimpleNamespace(ssid='my lab', mac='02:00:00:00:03:00', freq=2.412)
        return intf, ap, calls

    def test_scans_connects_to_bssid_and_records_only_when_joined(self):
        intf, ap, calls = self.fake(['Not connected.',
                                     'Connected to 02:00:00:00:03:00 (on sta1-wlan0)'])
        with patch.object(custom_edit.time, 'sleep'):
            self.assertTrue(custom_edit._reliable_iw_connect(intf, ap))
        self.assertIn('iw dev sta1-wlan0 scan freq 2412', calls)
        self.assertIn("iw dev sta1-wlan0 connect 'my lab' 2412 02:00:00:00:03:00", calls)
        intf.setConnected.assert_called_once_with(ap)

    def test_failed_join_is_not_recorded_so_a_move_retries(self):
        intf, ap, calls = self.fake([])
        with patch.object(custom_edit.time, 'sleep'):
            self.assertFalse(custom_edit._reliable_iw_connect(intf, ap, budget=0.05))
        intf.setConnected.assert_not_called()


if __name__ == '__main__':
    unittest.main()
