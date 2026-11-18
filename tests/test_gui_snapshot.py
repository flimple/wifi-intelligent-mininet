"""Viewer polling regression tests; no Tk window or Mininet required."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock


PATH = Path(__file__).resolve().parents[1] / 'src/top/libs/custom_gui.py'
spec = importlib.util.spec_from_file_location('custom_gui', PATH)
gui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gui)


class SnapshotTests(unittest.TestCase):
    def test_unlinked_host_is_not_probed_and_can_gain_or_lose_interface(self):
        host = SimpleNamespace(
            name='h1', params={'ip': '10.0.0.4/8'}, intfs={},
            intfList=lambda: list(host.intfs.values()),
            IP=Mock(side_effect=AssertionError('defaultIntf would warn')))
        net = SimpleNamespace(hosts=[host], links=[])
        for _ in range(10):
            item = gui.snapshot(net)['nodes'][0]
            self.assertEqual(item['name'], 'h1')
            self.assertEqual(item['info']['intfs'], [])
            self.assertNotIn('ip', item['info'])
        host.IP.assert_not_called()

        # Check live state each time, rather than caching the missing IP.
        host.intfs[0] = SimpleNamespace(name='h1-eth0', ip='10.0.0.9', mac=None)
        host.IP.side_effect = None
        host.IP.return_value = '10.0.0.9'
        self.assertEqual(gui.snapshot(net)['nodes'][0]['info']['ip'], '10.0.0.9')
        host.IP.assert_called_once_with()
        host.intfs.clear()
        self.assertNotIn('ip', gui.snapshot(net)['nodes'][0]['info'])
        host.IP.assert_called_once_with()

    def test_wireless_endpoint_ip_is_preserved(self):
        for kind, group in (('sta', 'stations'), ('car', 'cars')):
            with self.subTest(kind=kind):
                node = SimpleNamespace(
                    name=kind + '1', params={}, intfs={},
                    wintfs={0: SimpleNamespace(name=kind + '1-wlan0')},
                    intfList=lambda: [], IP=Mock(return_value='10.0.0.2'))
                net = SimpleNamespace(**{group: [node]}, links=[])
                self.assertEqual(gui.snapshot(net)['nodes'][0]['info']['ip'],
                                 '10.0.0.2')
                node.IP.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
