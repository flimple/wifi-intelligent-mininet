import copy
import importlib.util
import pathlib
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.top.libs import connectivity, custom_edit

PATH = pathlib.Path(__file__).resolve().parents[1] / 'src/top/libs/connectivity.py'
spec = importlib.util.spec_from_file_location('connectivity', PATH)
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class ConnectivityTests(unittest.TestCase):
    def test_defaults_and_override(self):
        self.assertTrue(c.parse_options({})['enabled'])
        self.assertFalse(c.parse_options({'connectivity': {'enabled': True}}, False)['enabled'])

    def test_invalid_options(self):
        for value in ({'enabled': 'false'}, {'timeout': -1}, {'timeout': float('nan')},
                      {'max_pairs': True}, {'command_timeout': 121}, {'typo': 2}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                c.parse_options({'connectivity': value})

    def test_invalid_ip(self):
        with self.assertRaises(ValueError):
            c.parse_options({'hosts': [{'params': {'ip': 'bad'}}]})

    def test_components(self):
        self.assertEqual(c.components({'a': {'b'}, 'b': {'a'}, 'c': set()}), [['a', 'b'], ['c']])

    def test_disabled_no_commands(self):
        net = Mock()
        self.assertEqual(c.validate_network(net, {}, False, lambda s: None), [])
        net.assert_not_called()
        self.assertEqual(net.mock_calls, [])

    def test_timeout_kills_process(self):
        v = c.Validator(Mock(), {}, c.parse_options({}), lambda s: None)
        p = Mock()
        p.__enter__ = Mock(return_value=p)
        p.__exit__ = Mock(return_value=False)
        p.communicate.side_effect = [subprocess.TimeoutExpired('ping', 1), (b'', b'')]
        with patch.object(c.subprocess, 'Popen', return_value=p), self.assertRaises(TimeoutError):
            v.command(['ping'])
        p.kill.assert_called_once()

    def test_missing_link_and_ip_and_failed_ping(self):
        data = {'hosts': [{'name': n, 'params': {'ip': ip}} for n, ip in
                         [('h1', '10.0.0.1/24'), ('h2', '10.0.0.2/24')]],
                'links': [{'type': 'wired', 'node1': 'h1', 'node2': 'h2'}]}
        original = copy.deepcopy(data)
        node = Mock()
        node.intfList.return_value = [Mock(name='intf')]
        node.wintfs = {}
        net = Mock(links=[])
        net.get.return_value = node
        v = c.Validator(net, data, c.parse_options(data), lambda s: None)
        def command(argv, node=None):
            if argv[0] == 'ping':
                raise RuntimeError('unreachable')
            return '[{"ifname":"eth0","addr_info":[{"family":"inet","scope":"global","local":"10.0.0.9","prefixlen":24}]}]'
        v.command = command
        results = v.run()
        self.assertTrue(any(s == 'FAIL' and 'static IP' in check for s, check, _ in results))
        self.assertTrue(any(s == 'FAIL' and 'wired link' in check for s, check, _ in results))
        self.assertTrue(any(s == 'FAIL' and '->' in check for s, check, _ in results))
        self.assertEqual(data, original)

    def test_association_failure_and_success(self):
        data = {'stations': [{'name': 'sta1'}], 'accessPoints': [{'name': 'ap1'}, {'name': 'ap2'}],
                'hosts': [{'name': 'h1'}],
                'links': [{'type': 'wifi', 'node1': 'sta1', 'node2': 'ap1'}]}
        radio = Mock()
        radio.name = 'sta1-wlan0'
        radio.associatedTo.node.name = 'ap1'
        node = Mock(wintfs={0: radio})
        node.intfList.return_value = []
        net = Mock(links=[])
        ap1 = Mock(wintfs={0: SimpleNamespace(mac='aa:bb:cc:dd:ee:01', name='ap1-wlan1')})
        ap2 = Mock(wintfs={0: SimpleNamespace(mac='aa:bb:cc:dd:ee:02', name='ap2-wlan1')})
        net.get.side_effect = {'sta1': node, 'ap1': ap1, 'ap2': ap2, 'h1': Mock(wintfs={})}.__getitem__
        for output, status in (
            ('Not connected.', 'FAIL'),
            ('Connected to aa:bb:cc:dd:ee:01', 'PASS'),
            ('Connected to aa:bb:cc:dd:ee:02', 'FAIL'),
        ):
            with self.subTest(output=output):
                v = c.Validator(net, data, c.parse_options(data), lambda s: None)
                def command(argv, node=None):
                    if argv[0] == 'ip':
                        return '[]'
                    if argv[0] == 'iw':
                        return output
                    if argv[0] == 'ovs-vsctl':
                        return '[]'
                    raise RuntimeError('tool unavailable')
                v.command = command
                results = v.run()
                self.assertIn((status, 'sta1 association'), [(s, check) for s, check, _ in results])
                if output == 'Not connected.':
                    self.assertIn(('UNKNOWN', 'sta1 -> h1', 'ping skipped; no Wi-Fi association for sta1'), results)
                    self.assertTrue(any(check == 'ap1 controller' for _, check, _ in results))

    def test_startup_retries_disconnected_open_station_and_updates_state(self):
        radio = Mock(name='station radio', associatedTo=None)
        radio.name = 'client-wlan0'
        station = SimpleNamespace(name='client', wintfs={0: radio})
        ap_radio = SimpleNamespace(name='radio-wlan1', mac='02:00:00:00:00:01',
                                   ssid='test network', associatedStations=[])
        ap = SimpleNamespace(wintfs={0: ap_radio})
        net = Mock()
        net.get.return_value = (station, ap)
        links = [{'type': 'wifi', 'node1': 'client', 'node2': 'radio'}]
        with patch.object(connectivity, 'run_command', side_effect=[
            'Not connected.', 'channel 1 (2412 MHz)',
            RuntimeError('command failed: Device or resource busy (-16)'),
            'Not connected.', '',
            RuntimeError('Operation already in progress (-114)'),
            'Connected to 02:00:00:00:00:01',
            'Connected to 02:00:00:00:00:01',
        ]) as command, patch.object(custom_edit.time, 'sleep'):
            custom_edit._retry_wifi_association(net, links)
        self.assertEqual([call.args[0][3] for call in command.call_args_list],
                         ['link', 'info', 'scan', 'link', 'scan', 'connect', 'link', 'link'])
        self.assertEqual(command.call_args_list[5].args[0][4:],
                         ['test network', '2412', ap_radio.mac])
        self.assertIs(radio.associatedTo, ap_radio)
        self.assertEqual(ap_radio.associatedStations, [radio])

    def test_wired_link_check_skips_incomplete_wireless_link(self):
        data = {'links': [{'type': 'wired', 'node1': 'ap1', 'node2': 'h1'}]}
        wireless = SimpleNamespace(intf1='ap1-wlan1')
        cable = SimpleNamespace(
            intf1=SimpleNamespace(node=SimpleNamespace(name='ap1')),
            intf2=SimpleNamespace(node=SimpleNamespace(name='h1')),
        )
        net = SimpleNamespace(links=[wireless, cable])
        results = c.validate_network(net, data, emit=lambda message: None)
        self.assertIn(('PASS', 'ap1--h1 wired link', 'runtime link exists'), results)

    def test_controller_connected_empty_flows_still_fail(self):
        data = {'switches': [{'name': 's1', 'params': {'protocols': 'OpenFlow13'}}], 'start': {'s1': ['c0']}}
        v = c.Validator(Mock(links=[]), data, c.parse_options(data), lambda s: None)
        def command(argv, node=None):
            if argv[0] == 'ip':
                return '[]'
            if argv[-1] == 'controller':
                return '[uuid]'
            if argv[-1] == 'is_connected':
                return 'true'
            self.assertIn('OpenFlow13', argv)
            return 'OFPST_FLOW reply'
        v.command = command
        results = v.run()
        self.assertIn(('PASS', 's1 controller'), [(s, check) for s, check, _ in results])
        self.assertIn(('FAIL', 's1 flow table'), [(s, check) for s, check, _ in results])

    def test_standalone_bridge_reports_controller_skip_and_flow_presence(self):
        data = {'switches': [{'name': 's1', 'params': {'failMode': 'standalone'}}],
                'start': {'s1': []}}
        validator = c.Validator(Mock(links=[]), data, c.parse_options(data), lambda s: None)
        validator.command = Mock(side_effect=['[]', '[]', 'actions=NORMAL'])
        results = validator.run()
        self.assertIn(('SKIP', 's1 controller'), [(s, check) for s, check, _ in results])
        self.assertIn(('PASS', 's1 flow table'), [(s, check) for s, check, _ in results])


if __name__ == '__main__':
    unittest.main()
