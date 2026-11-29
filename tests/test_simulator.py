"""Simulator runtime: builder, diagnostics, Wi-Fi joins, SDN controller, launcher. Owner: D1."""
from tests.helpers import *  # noqa: F401,F403  (imports, ROOT, OFFICE, gui, fakes)
from tests.helpers import (FakePropagationModel, fake_mininet, small_topology,
                           _display, ROOT, OFFICE, gui)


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


if __name__ == '__main__':
    unittest.main()
