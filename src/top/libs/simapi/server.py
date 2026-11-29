"""Server side of the simulator API (contracts/simapi.py, ADR-3).

Runs inside the simulation process: a TCP listener on 127.0.0.1 only,
newline-delimited JSON-RPC 2.0, every request checked against the access
key. Methods come from a backend object (runtime.Runtime) that names them
in API; the ones in DIRECT never touch a node's shell and run at once, all
the others run one at a time on a single worker thread holding NODE_LOCK,
the lock the viewer's bridge thread holds too. Mininet's node.cmd() is not
thread-safe, so this is what keeps API calls, the viewer and each other from
mixing commands on one shell.
"""
import hmac
import inspect
import json
import os
import queue
import secrets
import socket
import sys
import threading
import time

try:
    from . import registry
    from .errors import (ApiError, E_BAD_KEY, E_FAILED, E_INVALID_PARAMS,
                         E_INVALID_REQUEST, E_NO_METHOD, E_PARSE)
    from ..contracts.simapi import DEFAULT_PORT_RANGE
    from ..runtime.locks import NODE_LOCK
except ImportError:                     # run with libs/ on sys.path
    from simapi import registry
    from simapi.errors import (ApiError, E_BAD_KEY, E_FAILED,
                               E_INVALID_PARAMS, E_INVALID_REQUEST,
                               E_NO_METHOD, E_PARSE)
    from contracts.simapi import DEFAULT_PORT_RANGE
    from runtime.locks import NODE_LOCK

HOST = '127.0.0.1'                      # never anything else (quality bar)
MAX_LINE = 64 * 1024 * 1024             # a heatmap CSV can be large


def new_id():
    return secrets.token_hex(4)          # 8 hex characters


def new_key():
    return secrets.token_urlsafe(18)     # 24 url-safe characters


def _plain(v):
    """json.dumps fallback: tuples are lists already; sets, numpy numbers,
    anything else becomes a list, a number or text."""
    if isinstance(v, (set, frozenset)):
        return sorted(v)
    try:
        return float(v)
    except (TypeError, ValueError):
        return str(v)


class _Call(object):
    __slots__ = ('fn', 'kwargs', 'done', 'result', 'error')

    def __init__(self, fn, kwargs):
        self.fn, self.kwargs = fn, kwargs
        self.done = threading.Event()
        self.result = self.error = None


class SimServer(object):
    """The API endpoint of one running simulation.

    server = SimServer(backend, name='office', topology=path).start()
    server.id, server.key  -> show them to the user
    server.stop()          -> also removes the registry entry
    """

    def __init__(self, backend, name='simulation', topology='',
                 directory=None, port_range=DEFAULT_PORT_RANGE,
                 sim_id=None, key=None):
        self.backend = backend
        self.name, self.topology = name, str(topology or '')
        self.directory = directory
        self.port_range = port_range
        self.id = sim_id or new_id()
        self.key = key or new_key()
        self.port = None
        self.started = None
        self._sock = None
        self._stop = threading.Event()
        self._jobs = queue.Queue()
        self._threads = []
        self._conns = set()
        self._conns_lock = threading.Lock()
        api = set(getattr(backend, 'API', ()))
        self._direct = set(getattr(backend, 'DIRECT', ())) & api
        self._methods = dict((m, getattr(backend, m)) for m in sorted(api))
        self._methods.update(ping=self.ping, info=self.info,
                             methods=self.methods)
        self._direct.update(('ping', 'info', 'methods'))

    # ------------------------------------------------------ built-ins ----
    def ping(self):
        return 'pong'

    def info(self):
        """SimulationInfo of this simulation (contracts/simapi.py)."""
        clock = None
        get_clock = getattr(self.backend, 'get_clock', None)
        if get_clock is not None:
            try:
                c = get_clock()
                clock = c.get('time') if c.get('enabled') else None
            except Exception:
                clock = None
        return {'id': self.id, 'name': self.name, 'pid': os.getpid(),
                'port': self.port, 'started': self.started,
                'topology': self.topology, 'clock': clock}

    def methods(self):
        return sorted(self._methods)

    # ------------------------------------------------------- lifetime ----
    def _bind(self):
        lo, hi = self.port_range
        for port in list(range(lo, hi + 1)) + [0]:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            # reuse a port left in TIME_WAIT by an earlier simulation (Linux
            # still refuses two listeners on one port)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((HOST, port))
            except OSError:
                s.close()
                continue
            s.listen(16)
            return s
        raise OSError('no free port for the simulator API')

    def start(self):
        self._sock = self._bind()
        self.port = self._sock.getsockname()[1]
        self.started = time.time()
        for target in (self._accept_loop, self._worker):
            t = threading.Thread(target=target, daemon=True,
                                 name='simapi-%s' % target.__name__.strip('_'))
            t.start()
            self._threads.append(t)
        entry = self.info()
        entry['host'] = HOST
        registry.register(entry, self.key, self.directory)
        return self

    def stop(self):
        if self._stop.is_set():
            return
        self._stop.set()
        registry.unregister(self.id, self.directory)
        stop = getattr(self.backend, 'stop', None)
        if callable(stop):
            try:
                stop()                  # e.g. the routine engine
            except Exception:
                pass
        try:
            self._sock.close()
        except (OSError, AttributeError):
            pass
        with self._conns_lock:
            conns = list(self._conns)
        for c in conns:
            try:
                c.shutdown(socket.SHUT_RDWR)
                c.close()
            except OSError:
                pass
        self._jobs.put(None)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    # ------------------------------------------------------- transport ----
    def _accept_loop(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return                         # closed by stop()
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self._conns_lock:
                self._conns.add(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True,
                             name='simapi-conn').start()

    def _serve(self, conn):
        try:
            rfile = conn.makefile('rb')
            while not self._stop.is_set():
                line = rfile.readline(MAX_LINE + 1)
                if not line:
                    break
                if len(line) > MAX_LINE:
                    self._send(conn, self._error(None, E_INVALID_REQUEST,
                                                 'request too large'))
                    break
                if not line.strip():
                    continue
                resp = self.handle_line(line)
                if resp is not None:
                    self._send(conn, resp)
        except OSError:
            pass
        finally:
            with self._conns_lock:
                self._conns.discard(conn)
            try:
                conn.close()
            except OSError:
                pass

    @staticmethod
    def _send(conn, resp):
        conn.sendall((json.dumps(resp, default=_plain) + '\n').encode())

    # -------------------------------------------------------- requests ----
    @staticmethod
    def _error(rid, code, message, data=None):
        err = {'code': code, 'message': message}
        if data is not None:
            err['data'] = data
        return {'jsonrpc': '2.0', 'id': rid, 'error': err}

    def handle_line(self, line):
        """One request line -> one response dict (None for notifications)."""
        try:
            req = json.loads(line)
        except ValueError as e:
            return self._error(None, E_PARSE, 'parse error: %s' % e)
        if not isinstance(req, dict):
            return self._error(None, E_INVALID_REQUEST,
                               'a request is a JSON object (no batches)')
        rid = req.get('id')
        notify = 'id' not in req
        resp = self.handle(req)
        if notify:
            return None
        resp['id'] = rid
        return resp

    def handle(self, req):
        if req.get('jsonrpc') != '2.0' or not isinstance(req.get('method'), str):
            return self._error(req.get('id'), E_INVALID_REQUEST,
                               'invalid request')
        key = req.get('key')
        if not isinstance(key, str) or not hmac.compare_digest(
                key.encode(), self.key.encode()):
            return self._error(req.get('id'), E_BAD_KEY, 'wrong key')
        name = req['method']
        fn = self._methods.get(name)
        if fn is None:
            return self._error(req.get('id'), E_NO_METHOD,
                               'no method %r (methods() lists them)' % name)
        params = req.get('params')
        args, kwargs = (), {}
        if isinstance(params, dict):
            kwargs = params
        elif isinstance(params, list):
            args = tuple(params)
        elif params is not None:
            return self._error(req.get('id'), E_INVALID_PARAMS,
                               'params must be an object or a list')
        try:
            bound = inspect.signature(fn).bind(*args, **kwargs)
        except TypeError as e:
            return self._error(req.get('id'), E_INVALID_PARAMS,
                               '%s: %s' % (name, e))
        try:
            if name in self._direct:
                result = fn(*bound.args, **bound.kwargs)
            else:
                result = self._run_on_worker(fn, bound)
        except ApiError as e:
            return self._error(req.get('id'), e.code, e.message, e.data)
        except Exception as e:
            print('*** simapi: %s failed: %s: %s' % (name, type(e).__name__, e),
                  file=sys.stderr)
            return self._error(req.get('id'), E_FAILED,
                               '%s failed: %s' % (name, e),
                               {'type': type(e).__name__})
        return {'jsonrpc': '2.0', 'id': req.get('id'), 'result': result}

    # ---------------------------------------------------------- worker ----
    def _run_on_worker(self, fn, bound):
        if self._stop.is_set():
            raise ApiError(E_FAILED, 'the simulation is stopping')
        call = _Call(lambda: fn(*bound.args, **bound.kwargs), None)
        self._jobs.put(call)
        while not call.done.wait(0.5):
            if self._stop.is_set():
                raise ApiError(E_FAILED, 'the simulation is stopping')
        if call.error is not None:
            raise call.error
        return call.result

    def _worker(self):
        while True:
            call = self._jobs.get()
            if call is None:
                return
            try:
                with NODE_LOCK:
                    call.result = call.fn()
            except BaseException as e:      # handed back to the caller
                call.error = e if isinstance(e, Exception) else \
                    ApiError(E_FAILED, repr(e))
            finally:
                call.done.set()

    def banner(self):
        return ('*** Simulator API: id %s   key %s   (127.0.0.1:%s)\n'
                '*** From Python: from src.top.libs.simapi import client; '
                'sim = client.connect(%r, %r)' % (self.id, self.key, self.port,
                                                  self.id, self.key))
