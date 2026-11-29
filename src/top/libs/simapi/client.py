"""Client of the simulator API (contracts/simapi.py, `Client`).

Pure standard library: an outside module copies or imports only this file
(with registry.py and errors.py) to list and control running simulations, also when the
simulator itself is a compiled program.

    from src.top.libs.simapi import client
    print(client.list_simulations())
    sim = client.connect('1a2b3c4d', '<key shown in the viewer>')
    sim.devices()
    sim.set_position('sta1', 20, 15)
"""
import itertools
import json
import socket

try:
    from . import registry
    from .errors import ApiError, E_BAD_KEY
except ImportError:                     # copied next to the caller
    import registry
    from errors import ApiError, E_BAD_KEY

__all__ = ['ApiError', 'SimulationClient', 'connect', 'list_simulations']


def list_simulations(directory=None):
    """Every running simulation on this computer (no key needed)."""
    return [registry.public(e) for e in registry.entries(directory)]


class SimulationClient(object):
    """A connection to one running simulation. Any method of
    contracts/simapi.Simulation can be called on it."""

    def __init__(self, info, key, host='127.0.0.1', timeout_s=10.0):
        self.info = registry.public(info)
        self._key, self._host, self._timeout = key, host, timeout_s
        self._ids = itertools.count(1)
        self._sock = None
        self._buf = b''

    # ------------------------------------------------------- transport ----
    def _connect(self):
        if self._sock is None:
            self._sock = socket.create_connection(
                (self._host, self.info['port']), timeout=self._timeout)
            self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return self._sock

    def call(self, method, **params):
        req = {'jsonrpc': '2.0', 'id': next(self._ids), 'method': method,
               'params': params, 'key': self._key}
        data = (json.dumps(req) + '\n').encode()
        try:
            sock = self._connect()
            sock.sendall(data)
            while b'\n' not in self._buf:
                chunk = sock.recv(65536)
                if not chunk:
                    raise ConnectionError('the simulation closed the connection')
                self._buf += chunk
        except OSError:                  # ConnectionError, timeout too
            self.close()
            raise
        line, self._buf = self._buf.split(b'\n', 1)
        resp = json.loads(line)
        if resp.get('error'):
            e = resp['error']
            raise ApiError(e.get('code'), e.get('message'), e.get('data'))
        return resp.get('result')

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock, self._buf = None, b''

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)

        def method(*args, **kwargs):
            if args:
                raise TypeError('simapi methods take keyword arguments only '
                                '(%s)' % name)
            return self.call(name, **kwargs)
        method.__name__ = name
        return method


def connect(sim_id, key, timeout_s=10.0, directory=None):
    """Connect to a running simulation by its id and key (both shown in the
    simulator's panel). Raises ApiError(E_BAD_KEY) for a wrong key."""
    info = registry.find(sim_id, directory)
    if info is None:
        raise LookupError('no running simulation with id %r '
                          '(list_simulations() shows them)' % sim_id)
    if registry.key_hash(key) != info.get('key_sha256'):
        raise ApiError(E_BAD_KEY, 'wrong key for simulation %s' % sim_id)
    client = SimulationClient(info, key, host=info.get('host') or '127.0.0.1',
                              timeout_s=timeout_s)
    client.call('ping')                  # fail early on a dead simulation
    return client
