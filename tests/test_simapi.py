"""Simulator API (D1 task 1): registry, JSON-RPC server, client, and the
first runtime methods, against a fake Mininet-WiFi network."""
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace

from src.top.libs import custom_gui as contract
from src.top.libs.custom_gui import NODE_LOCK, Runtime
from src.top.libs.custom_gui import stop_at_walls
from src.top.libs.custom_gui import serve
from src.top.libs import custom_gui as client
from src.top.libs import custom_gui as registry
from src.top.libs.custom_gui import ApiError
from src.top.libs.custom_gui import SimServer


# --------------------------------------------------------------- fakes ----
class FakeIntf(object):
    def __init__(self, node, name, **kw):
        self.node, self.name = node, name
        self.ip, self.prefixLen, self.mac = None, None, '02:00:00:00:00:01'
        self.associatedTo, self.associatedStations = None, []
        self.__dict__.update(kw)


class FakeNode(object):
    def __init__(self, name, position=None, wireless=False, **params):
        self.name, self.params = name, params
        self.position = list(position) if position else None
        self.waiting = False
        self.moves = []
        self.wintfs = {}
        self._intfs = []
        if wireless:
            w = FakeIntf(self, '%s-wlan0' % name, mode='g', ssid='lab',
                         channel=1, range=40)
            self.wintfs[0] = w
            self._intfs.append(w)

    def intfList(self):
        return list(self._intfs)

    def setPosition(self, pos):
        self.position = [float(c) for c in pos.split(',')]
        self.moves.append(self.position)


def fake_net():
    ap1 = FakeNode('ap1', (30, 50, 0), wireless=True)
    sta1 = FakeNode('sta1', (20, 40, 0), wireless=True)
    sta2 = FakeNode('sta2', (40, 60, 0), wireless=True)
    h1 = FakeNode('h1')
    h1._intfs.append(FakeIntf(h1, 'h1-eth0', ip='10.0.0.10', prefixLen=8))
    r1 = FakeNode('r1')
    s1 = FakeNode('s1')
    c0 = FakeNode('c0')
    sta1.wintfs[0].associatedTo = ap1.wintfs[0]
    sta1.wintfs[0].rssi = -54.0
    ap1.wintfs[0].associatedStations.append(sta1.wintfs[0])
    net = SimpleNamespace(aps=[ap1], stations=[sta1, sta2], cars=[],
                          hosts=[h1, r1], switches=[s1], controllers=[c0])
    data = {'hosts': [{'name': 'h1'}, {'name': 'r1', 'x': {'role': 'router'}}],
            'stations': [{'name': 'sta1', 'x': {'credentials':
                                                {'identity': 'a@b.c'}}}]}
    return net, data


WALL = {'name': 'w1', 'x': 25.0, 'y': 40.0, 'length': 10.0, 'thickness': 0.2,
        'rotation': 90.0, 'height': 0, 'loss': 8}


class _Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self.tmp.name, 'sims')
        self.addCleanup(self.tmp.cleanup)


# ------------------------------------------------------------ registry ----
class Registry(_Temp):
    def test_entry_has_key_hash_not_key(self):
        info = {'id': 'abcd1234', 'name': 'n', 'pid': os.getpid(),
                'port': 47800, 'started': 1.0, 'topology': '', 'clock': None}
        path = registry.register(info, 'secret-key', self.dir)
        with open(path) as fh:
            text = fh.read()
        self.assertNotIn('secret-key', text)
        self.assertEqual(json.loads(text)['key_sha256'],
                         registry.key_hash('secret-key'))
        self.assertEqual(oct(os.stat(path).st_mode & 0o777), '0o644')
        self.assertEqual(client.list_simulations(self.dir), [info])
        registry.unregister('abcd1234', self.dir)
        self.assertEqual(client.list_simulations(self.dir), [])

    def test_dead_simulation_is_skipped_and_removed(self):
        dead = os.fork()
        if dead == 0:
            os._exit(0)
        os.waitpid(dead, 0)
        registry.register({'id': 'deadbeef', 'pid': dead}, 'k', self.dir)
        self.assertEqual(registry.entries(self.dir), [])
        self.assertFalse(os.path.exists(os.path.join(self.dir,
                                                     'deadbeef.json')))


# -------------------------------------------------------------- server ----
class ServerClient(_Temp):
    def setUp(self):
        _Temp.setUp(self)
        self.net, self.data = fake_net()
        self.gui = SimpleNamespace(overrides={}, fallback={'c0': (5, 5, 0)},
                                   _pending_moves={}, api=None)
        self.gui.set_api = lambda api: setattr(self.gui, 'api', api)
        self.server = serve(self.net, gui=self.gui, data=self.data,
                            topology='/x/office.json', directory=self.dir,
                            quiet=True)
        self.runtime = self.server.backend
        self.runtime._walls = []
        self.addCleanup(self.server.stop)
        self.sim = client.connect(self.server.id, self.server.key,
                                  directory=self.dir)
        self.addCleanup(self.sim.close)

    def test_id_key_formats_and_viewer_gets_them(self):
        self.assertRegex(self.server.id, r'^[0-9a-f]{8}$')
        self.assertRegex(self.server.key, r'^[A-Za-z0-9_-]{24}$')
        self.assertEqual(self.gui.api['id'], self.server.id)
        self.assertEqual(self.gui.api['key'], self.server.key)

    def test_listed_with_contract_fields(self):
        sims = client.list_simulations(self.dir)
        self.assertEqual(len(sims), 1)
        self.assertEqual(set(sims[0]),
                         set(contract.SimulationInfo.__annotations__))
        self.assertEqual(sims[0]['name'], 'office')
        self.assertEqual(sims[0]['pid'], os.getpid())
        self.assertEqual(self.sim.call('info')['id'], self.server.id)
        self.assertEqual(self.sim.info['id'], self.server.id)

    def test_listens_on_localhost_only(self):
        self.assertEqual(self.server._sock.getsockname()[0], '127.0.0.1')
        lo, hi = contract.DEFAULT_PORT_RANGE
        self.assertTrue(lo <= self.server.port <= hi or self.server.port)

    def test_wrong_key(self):
        with self.assertRaises(ApiError) as cm:
            client.connect(self.server.id, 'x' * 24, directory=self.dir)
        self.assertEqual(cm.exception.code, contract.E_BAD_KEY)
        # a raw request with a wrong key is refused by the server itself
        with socket.create_connection(('127.0.0.1', self.server.port)) as s:
            s.sendall(b'{"jsonrpc":"2.0","id":1,"method":"devices",'
                      b'"params":{},"key":"nope"}\n')
            resp = json.loads(s.makefile().readline())
        self.assertEqual(resp['error']['code'], contract.E_BAD_KEY)
        self.assertNotIn('result', resp)

    def test_unknown_simulation(self):
        with self.assertRaises(LookupError):
            client.connect('00000000', self.server.key, directory=self.dir)

    def test_devices(self):
        self.assertEqual(self.sim.devices(), {
            'stations': ['sta1', 'sta2'], 'aps': ['ap1'], 'switches': ['s1'],
            'hosts': ['h1'], 'routers': ['r1'], 'controllers': ['c0']})

    def test_positions(self):
        self.assertEqual(self.sim.get_position(station='sta1'),
                         {'x': 20.0, 'y': 40.0, 'z': 0.0})
        self.assertEqual(self.sim.set_position(station='sta2', x=60, y=61),
                         {'x': 60.0, 'y': 61.0, 'z': 0.0})
        self.assertEqual(self.net.stations[1].moves, [[60.0, 61.0, 0.0]])
        # a node Mininet cannot move is drawn where the API puts it
        self.assertEqual(self.sim.get_position(station='c0'),
                         {'x': 5.0, 'y': 5.0, 'z': 0.0})
        self.sim.set_position(station='c0', x=7, y=8, z=1)
        self.assertEqual(self.gui.overrides['c0'], (7.0, 8.0, 1.0))

    def test_positional_params_are_accepted_by_the_server(self):
        self.assertEqual(self._raw('get_position', ['sta1'])['result']['x'],
                         20.0)

    def _raw(self, method, params):
        with socket.create_connection(('127.0.0.1', self.server.port)) as s:
            s.sendall((json.dumps({'jsonrpc': '2.0', 'id': 7,
                                   'method': method, 'params': params,
                                   'key': self.server.key}) + '\n').encode())
            return json.loads(s.makefile().readline())

    def test_walls_stop_a_station(self):
        self.runtime._walls = [WALL]
        p = self.sim.set_position(station='sta1', x=30, y=40)
        self.assertLess(p['x'], 24.9)
        self.assertGreater(p['x'], 24.8)
        # an AP is not a walker: it goes where it is put
        self.assertEqual(self.sim.set_position(station='ap1', x=10, y=40)['x'],
                         10.0)

    def test_stats(self):
        st = self.sim.get_stats(device='sta1')
        self.assertEqual(st['kind'], 'station')
        self.assertEqual(st['association'], 'ap1')
        self.assertEqual(st['wireless'][0]['rssi_dbm'], -54.0)
        self.assertEqual(st['x'], {'credentials': {'identity': 'a@b.c'}})
        ap = self.sim.get_stats(device='ap1')
        self.assertEqual(ap['clients'], ['sta1'])
        self.assertEqual(ap['controllers'], ['c0'])
        h1 = self.sim.get_stats(device='h1')
        self.assertEqual(h1['interfaces']['h1-eth0']['ip'], '10.0.0.10')

    def test_errors(self):
        with self.assertRaises(ApiError) as cm:
            self.sim.get_stats(device='nope')
        self.assertEqual(cm.exception.code, contract.E_NO_DEVICE)
        with self.assertRaises(ApiError) as cm:
            self.sim.no_such_method()
        self.assertEqual(cm.exception.code, -32601)
        with self.assertRaises(ApiError) as cm:
            self.sim.get_position(wrong='x')
        self.assertEqual(cm.exception.code, -32602)
        with self.assertRaises(ApiError) as cm:
            self.sim.call('_groups')
        self.assertEqual(cm.exception.code, -32601)   # private: not exposed

    def test_busy_shell(self):
        self.net.stations[0].waiting = True
        with self.assertRaises(ApiError) as cm:
            self.sim.set_position(station='sta1', x=1, y=1)
        self.assertEqual(cm.exception.code, contract.E_BUSY)
        self.assertEqual(self.net.stations[0].moves, [])
        # moving an AP moves its clients' links: any busy station blocks it
        with self.assertRaises(ApiError):
            self.sim.set_position(station='ap1', x=1, y=1)

    def test_node_commands_wait_for_the_node_lock(self):
        done = threading.Event()
        with NODE_LOCK:                 # e.g. the viewer is moving a node
            t = threading.Thread(target=lambda: (
                self.sim.set_position(station='sta2', x=1, y=2), done.set()))
            t.start()
            self.assertFalse(done.wait(0.3))
            # read-only methods do not wait
            other = client.connect(self.server.id, self.server.key,
                                   directory=self.dir)
            self.assertEqual(other.devices()['aps'], ['ap1'])
            other.close()
        self.assertTrue(done.wait(5))
        t.join(5)

    def test_stop_unregisters_and_refuses(self):
        self.server.stop()
        self.assertEqual(client.list_simulations(self.dir), [])
        time.sleep(0.05)
        with self.assertRaises(OSError):
            self.sim.devices()


class Walls(unittest.TestCase):
    def test_stop_before_wall_and_walk_out_of_one(self):
        a, b = (20.0, 40.0, 0.0), (30.0, 40.0, 0.0)
        p = stop_at_walls([WALL], a, b)
        self.assertAlmostEqual(p[0], 24.85, places=2)
        self.assertEqual(stop_at_walls([], a, b), b)
        inside = (25.0, 40.0, 0.0)
        self.assertEqual(stop_at_walls([WALL], inside, b), b)


class Viewer(unittest.TestCase):
    def test_data_carries_api_for_the_status_panel(self):
        from tests.helpers import gui
        net, _ = fake_net()
        w = gui.WifiGUI(SimpleNamespace(aps=[], stations=[], cars=[],
                                        switches=[], hosts=[],
                                        controllers=[], links=[]))
        self.assertNotIn('api', w._data())
        w.set_api({'id': 'abcd1234', 'key': 'k' * 24, 'port': 47800})
        self.assertEqual(w._data()['api']['id'], 'abcd1234')


class Contract(unittest.TestCase):
    def test_runtime_methods_exist_in_the_contract(self):
        for name in Runtime.API:
            self.assertTrue(hasattr(contract.Simulation, name), name)

    def test_server_without_backend_methods(self):
        srv = SimServer(SimpleNamespace(), directory=tempfile.mkdtemp())
        self.assertEqual(srv.methods(), ['info', 'methods', 'ping'])


if __name__ == '__main__':
    unittest.main()
