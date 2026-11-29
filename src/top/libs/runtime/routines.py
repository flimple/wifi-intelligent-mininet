"""Routines and the day/night clock (D1 task 5).

A routine walks one station along waypoints (schema.Routine). Play modes:
start (when the simulation starts), after (after_s seconds later), loop
(start at once, forever), clock (at start_at on the simulated clock, again
every day with repeat_days), manual (only start_routine()). One routine per
station; a new one replaces the old.

The engine is one thread ticking every TICK_S. Each running routine has a
cursor (leg, metres along it, wait); the thread advances it by elapsed
time x speed and moves the station under NODE_LOCK. When the lock is held
(an API call) or the station's shell is busy, the move waits for the next
tick and the station catches up, so the timing stays right.

Paths: create_routine(plan=True) routes every leg with routes.plan_path
(D2's walls-aware planner) when it is installed; until then legs are
straight lines (marked "planner": "straight"). Topology routines are
already wall-free (the editor planned them).

Clock: simulated seconds = base + real seconds x speed. get_clock() /
set_clock(); set_clock stops ongoing traffic and every routine, then the
clock-bound routines are scheduled again from the new time.
"""
import math
import re
import threading
import time

try:
    from ..simapi.errors import ApiError, E_FAILED
    from .locks import NODE_LOCK
except ImportError:                     # libs/ on sys.path
    from simapi.errors import ApiError, E_FAILED
    from runtime.locks import NODE_LOCK

TICK_S = 0.5
PLAY_MODES = ('start', 'after', 'loop', 'clock', 'manual')
DEFAULT_SPEED = 1.2
DAY = 86400.0
SAME_POINT_M = 0.1


def parse_clock(text):
    """'HH:MM' or 'HH:MM:SS' -> seconds of the day."""
    m = re.fullmatch(r'\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s*', str(text or ''))
    if not m:
        raise ApiError(-32602, 'time must be "HH:MM" or "HH:MM:SS", not %r'
                       % (text,))
    h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if h > 23 or mi > 59 or s > 59:
        raise ApiError(-32602, 'no such time of day: %r' % (text,))
    return float(h * 3600 + mi * 60 + s)


def format_clock(seconds_of_day):
    s = int(seconds_of_day) % int(DAY)
    return '%02d:%02d:%02d' % (s // 3600, s % 3600 // 60, s % 60)


def _pt(w):
    if isinstance(w, dict):
        return (float(w['x']), float(w['y']), float(w.get('z') or 0.0))
    return (float(w[0]), float(w[1]), float(w[2]) if len(w) > 2 else 0.0)


def _dist(a, b):
    return math.dist(a, b)


def straight(a, b, walls=None):
    return [a, b]


def _planner():
    """routes.plan_path when D2's module is installed, else None."""
    try:
        from .. import routes as r          # src/top/libs/routes.py (D2)
    except ImportError:
        try:
            import routes as r
        except ImportError:
            return None
    fn = getattr(r, 'plan_path', None)
    return fn if callable(fn) else None


class Routines(object):
    """Mixin of runtime.Runtime."""

    ROUTINES_API = ('take_control', 'release_control', 'create_routine',
                    'start_routine', 'stop_routine', 'get_routine',
                    'get_clock', 'set_clock')
    ROUTINES_DIRECT = ('get_routine', 'get_clock')

    def _init_routines(self):
        self.routines = {}              # station -> routine state
        self.controlled = set()
        self._rlock = threading.RLock()
        self._engine = None
        self._engine_stop = threading.Event()
        self._now = time.monotonic      # replaced in the unit tests
        self.running = False
        self._paused_at = None
        dn = self.data.get('daynight') or {}
        start = dn.get('start') or '08:00'
        try:
            base = parse_clock(start)
        except ApiError:
            base = 8 * 3600.0
        self.clock = {'enabled': bool(dn.get('enabled')), 'base': base,
                      't0': self._now(), 'speed': float(dn.get('speed') or 60),
                      'day_from': dn.get('day_from') or '07:00',
                      'night_from': dn.get('night_from') or '20:00'}
        self.refresh_hooks.append(self._pause_all)
        self.refresh_done_hooks.append(self._resume_all)
        self._last_registry = 0.0
        for r in self.data.get('routines') or []:
            try:
                self._add(r.get('station'), r.get('waypoints') or [],
                          r.get('play') or 'start',
                          r.get('speed_mps'), plan=False,
                          options=dict((k, r[k]) for k in (
                              'name', 'after_s', 'start_at', 'repeat_days',
                              'generated') if k in r))
            except ApiError as e:
                print('*** simapi: routine of %s skipped (%s)'
                      % (r.get('station'), e.message))

    # ------------------------------------------------------- lifetime ----
    def start(self):
        """Simulation started: begin start / loop / after / clock routines
        and the engine thread."""
        with self._rlock:
            self.running = True
            self.clock['t0'] = self._now()
            for r in self.routines.values():
                self._activate(r)
        if self._engine is None:
            self._engine_stop.clear()
            self._engine = threading.Thread(target=self._engine_loop,
                                            daemon=True, name='routines')
            self._engine.start()

    def stop(self):
        self._engine_stop.set()
        if self._engine is not None:
            self._engine.join(2)
        self._engine = None

    def _engine_loop(self):
        while not self._engine_stop.wait(TICK_S):
            try:
                self.tick()
            except Exception as e:          # never kill the engine
                print('*** simapi: routine engine: %s: %s'
                      % (type(e).__name__, e))

    # ---------------------------------------------------------- clock ----
    def _clock_abs(self, now=None):
        c = self.clock
        now = self._now() if now is None else now
        return c['base'] + (now - c['t0']) * c['speed']

    def get_clock(self):
        """{"enabled", "time" "HH:MM:SS", "day" (1 = first), "phase"
        "day" | "night", "speed" (simulated s per real s)}. Disabled: time,
        day and phase are None."""
        c = self.clock
        if not c['enabled']:
            return {'enabled': False, 'time': None, 'day': None,
                    'phase': None, 'speed': c['speed']}
        s = self._clock_abs()
        tod = s % DAY
        d0, n0 = parse_clock(c['day_from']), parse_clock(c['night_from'])
        is_day = d0 <= tod < n0 if d0 < n0 else not (n0 <= tod < d0)
        return {'enabled': True, 'time': format_clock(tod),
                'day': int(s // DAY) + 1, 'phase': 'day' if is_day else 'night',
                'speed': c['speed']}

    def set_clock(self, time, speed=None):
        """Jump the clock to a time of the current simulated day (turns the
        clock on). Stops ongoing traffic and every routine; clock-bound
        routines are then scheduled from the new time. Other simulations
        are not affected. Returns get_clock()."""
        tod = parse_clock(time)
        if speed is not None and float(speed) <= 0:
            raise ApiError(-32602, 'speed must be > 0')
        stopped = self._stop_traffic()
        with self._rlock:
            now = self._now()
            day = int(self._clock_abs(now) // DAY) if self.clock['enabled'] \
                else 0
            self.clock.update(enabled=True, base=day * DAY + tod, t0=now)
            if speed is not None:
                self.clock['speed'] = float(speed)
            for r in self.routines.values():
                if r['state'] in ('running', 'paused', 'scheduled'):
                    r['state'] = 'stopped'
            for r in self.routines.values():
                if r['play'] == 'clock' and r['station'] not in \
                        self.controlled:
                    self._schedule_clock(r)
        self._registry_clock(force=True)
        out = self.get_clock()
        out['stopped_traffic'] = stopped
        return out

    def _registry_clock(self, force=False):
        server = getattr(self, 'server', None)
        if server is None:
            return
        now = self._now()
        if not force and now - self._last_registry < 5:
            return
        self._last_registry = now
        try:
            from ..simapi import registry
        except ImportError:
            from simapi import registry
        c = self.get_clock()
        registry.update(server.id, server.directory, clock=c['time'])

    # ------------------------------------------------------- routines ----
    def _plan_leg(self, a, b, plan, r):
        if not plan or _dist(a, b) < SAME_POINT_M:
            return [a, b]
        fn = _planner()
        if fn is None:
            r['planner'] = 'straight'
            return [a, b]
        try:
            pts = fn(a, b, self.walls() or [])
        except NotImplementedError:
            r['planner'] = 'straight'
            return [a, b]
        if not pts:
            raise ApiError(E_FAILED, 'no wall-free path from %s to %s' % (
                tuple(round(c, 2) for c in a), tuple(round(c, 2) for c in b)))
        r['planner'] = 'routes.plan_path'
        return [tuple(float(c) for c in (list(p) + [0.0])[:3]) for p in pts]

    def _build_path(self, r, start=None):
        """Path (points), the path index of each waypoint, and where a lap
        starts again (loop)."""
        wps = [_pt(w) for w in r['waypoints']]
        pts, index = [], []
        if start is not None and _dist(start, wps[0]) >= SAME_POINT_M:
            pts = self._plan_leg(start, wps[0], r['plan'], r)[:-1]
        lap_start = len(pts)
        cur = wps[0]
        pts.append(cur)
        index.append(len(pts) - 1)
        legs = wps[1:] + ([wps[0]] if r['play'] == 'loop' and len(wps) > 1
                          else [])
        for i, w in enumerate(legs):
            pts += self._plan_leg(cur, w, r['plan'], r)[1:]
            if i < len(wps) - 1:
                index.append(len(pts) - 1)
            cur = w
        r['path'], r['wp_index'], r['lap_start'] = pts, index, lap_start
        r['length_m'] = sum(_dist(pts[i], pts[i + 1])
                            for i in range(len(pts) - 1))

    def _add(self, station, waypoints, play, speed_mps, plan, options):
        node, _ = self.node(station, ('station',))
        if play not in PLAY_MODES:
            raise ApiError(-32602, 'play must be one of %s' % ', '.join(
                PLAY_MODES))
        if not waypoints:
            raise ApiError(-32602, 'a routine needs at least one waypoint')
        try:
            wps = []
            for w in waypoints:
                p = _pt(w)
                d = dict(w) if isinstance(w, dict) else {}
                d.update(x=p[0], y=p[1], z=p[2])
                if d.get('at'):
                    parse_clock(d['at'])
                wps.append(d)
        except (KeyError, TypeError, ValueError, IndexError):
            raise ApiError(-32602, 'waypoints are {"x", "y", "z"?, '
                           '"pause_s"?, "at"?} or [x, y, z?]')
        speed = DEFAULT_SPEED if speed_mps is None else float(speed_mps)
        if speed <= 0:
            raise ApiError(-32602, 'speed_mps must be > 0')
        if play == 'clock':
            parse_clock(options.get('start_at'))
        r = {'name': options.get('name') or '%s-routine' % node.name,
             'station': node.name, 'waypoints': wps, 'play': play,
             'speed_mps': speed, 'plan': bool(plan),
             'after_s': float(options.get('after_s') or 0),
             'start_at': options.get('start_at'),
             'repeat_days': bool(options.get('repeat_days')),
             'generated': options.get('generated') or 'api',
             'planner': 'given' if not plan else None,
             'state': 'waiting', 'laps': 0, 'cursor': None,
             'next_start': None, 'position': None}
        self._build_path(r, self._xyz_of(node))
        with self._rlock:
            old = self.routines.get(node.name)
            if old is not None:
                old['state'] = 'stopped'
            self.routines[node.name] = r
            if self.running:
                self._activate(r)
        return r

    def _activate(self, r):
        """Start or schedule a routine by its play mode."""
        play = r['play']
        if play in ('start', 'loop'):
            self._begin(r)
        elif play == 'after':
            r['state'] = 'scheduled'
            r['next_start'] = ('wall', self._now() + r['after_s'])
        elif play == 'clock':
            self._schedule_clock(r)
        else:
            r['state'] = 'waiting'

    def _schedule_clock(self, r):
        if not self.clock['enabled']:
            r['state'], r['next_start'] = 'waiting', None
            return
        now = self._clock_abs()
        at = parse_clock(r['start_at'])
        t = (now // DAY) * DAY + at
        if t < now - 1e-6:
            if not r['repeat_days'] and r['laps']:
                r['state'] = 'done'
                return
            t += DAY
        r['state'], r['next_start'] = 'scheduled', ('clock', t)

    def _begin(self, r):
        node, _ = self.node(r['station'])
        self._build_path(r, self._xyz_of(node))
        r['state'] = 'running'
        r['cursor'] = {'leg': 0, 's': 0.0, 'wait_until': None,
                       'wait_clock': None, 'last': self._now()}
        r['next_start'] = None
        self._arrive(r, 0, self._now())

    def _arrive(self, r, i, now):
        """The station reached path point i: waits of that waypoint."""
        cur = r['cursor']
        if i in r['wp_index']:
            w = r['waypoints'][r['wp_index'].index(i)]
            if w.get('pause_s'):
                cur['wait_until'] = now + float(w['pause_s'])
            if w.get('at') and self.clock['enabled']:
                at = parse_clock(w['at'])
                c = self._clock_abs(now)
                t = (c // DAY) * DAY + at
                if t < c:
                    t += DAY
                cur['wait_clock'] = t

    def tick(self, now=None):
        """Advance every running routine to `now` and move the stations."""
        now = self._now() if now is None else now
        moves = []
        with self._rlock:
            if self._paused_at is not None:
                return []
            for r in list(self.routines.values()):
                ns = r.get('next_start')
                if r['state'] == 'scheduled' and ns is not None:
                    due = now >= ns[1] if ns[0] == 'wall' else \
                        self.clock['enabled'] and self._clock_abs(now) >= ns[1]
                    if due:
                        self._begin(r)
                if r['state'] != 'running':
                    continue
                self._advance(r, now)
                if r['position'] is not None:
                    moves.append((r['station'], r['position']))
        for name, xyz in moves:
            self._move_routine(name, xyz)
        if self.clock['enabled']:
            self._registry_clock()
        return moves

    def _advance(self, r, now):
        cur, path = r['cursor'], r['path']
        dt = max(0.0, now - cur['last'])
        cur['last'] = now
        if cur['wait_until'] is not None:
            if now < cur['wait_until']:
                r['position'] = path[cur['leg']] if cur['s'] == 0 else \
                    r['position']
                return
            dt = now - cur['wait_until']
            cur['wait_until'] = None
        if cur['wait_clock'] is not None:
            if self._clock_abs(now) < cur['wait_clock']:
                return
            cur['wait_clock'] = None
        step = dt * r['speed_mps']
        while step > 1e-9:
            i = cur['leg']
            if i >= len(path) - 1:
                break
            seg = _dist(path[i], path[i + 1])
            left = seg - cur['s']
            if step < left:
                cur['s'] += step
                step = 0.0
                break
            step -= left
            cur['leg'], cur['s'] = i + 1, 0.0
            if cur['leg'] >= len(path) - 1:          # end of a lap
                r['laps'] += 1
                if r['play'] == 'loop' and len(r['wp_index']) > 1:
                    cur['leg'] = r['lap_start']
                    self._arrive(r, cur['leg'], now)
                else:
                    self._finish(r)
                    break
            else:
                self._arrive(r, cur['leg'], now)
            if cur['wait_until'] is not None or cur['wait_clock'] is not None:
                break
        i = min(cur['leg'], len(path) - 1)
        if i >= len(path) - 1:
            r['position'] = path[-1]
        else:
            a, b = path[i], path[i + 1]
            seg = _dist(a, b) or 1.0
            t = cur['s'] / seg
            r['position'] = tuple(a[k] + (b[k] - a[k]) * t for k in range(3))

    def _finish(self, r):
        if r['play'] == 'clock' and r['repeat_days']:
            r['state'] = 'running'          # _schedule_clock decides
            self._schedule_clock(r)
        else:
            r['state'] = 'done'

    def _move_routine(self, name, xyz):
        """Move a walking station; skipped (caught up next tick) while an
        API call holds the node lock or its shell is busy."""
        try:
            node, kind = self.node(name)
        except ApiError:
            return False
        if getattr(node, 'waiting', False):
            return False
        if not NODE_LOCK.acquire(timeout=0.05):
            return False
        try:
            self._place(node, kind, xyz)
        finally:
            NODE_LOCK.release()
        return True

    # ----------------------------------------------- refresh: pause ----
    def _pause_all(self):
        with self._rlock:
            names = [r['station'] for r in self.routines.values()
                     if r['state'] == 'running']
            self._paused_at = self._now()
        return ['%s (paused)' % n for n in names]

    def _resume_all(self):
        with self._rlock:
            if self._paused_at is None:
                return
            gap = self._now() - self._paused_at
            self._paused_at = None
            for r in self.routines.values():
                cur = r.get('cursor')
                if r['state'] == 'running' and cur:
                    cur['last'] += gap
                    if cur['wait_until'] is not None:
                        cur['wait_until'] += gap
                ns = r.get('next_start')
                if r['state'] == 'scheduled' and ns and ns[0] == 'wall':
                    r['next_start'] = ('wall', ns[1] + gap)

    # ------------------------------------------------------------ API ----
    def create_routine(self, station, waypoints, play='start',
                       speed_mps=DEFAULT_SPEED, plan=True, **options):
        """Add (or replace) the station's routine. waypoints: [{"x", "y",
        "z"?, "pause_s"?, "at"? "HH:MM"}] or [[x, y, z?]]. play: start |
        after (after_s=) | loop | clock (start_at="HH:MM", repeat_days=) |
        manual. plan=True routes every leg around walls (routes.plan_path).
        options: name, after_s, start_at, repeat_days. Returns the name."""
        return self._add(station, waypoints, play, speed_mps, plan,
                         options)['name']

    def start_routine(self, station=None):
        """Start now, from the beginning. No argument: every routine that is
        not running, except stations under take_control(). Returns the
        stations started."""
        with self._rlock:
            if station is not None:
                node, _ = self.node(station, ('station',))
                r = self.routines.get(node.name)
                if r is None:
                    raise ApiError(E_FAILED, '%s has no routine '
                                   '(create_routine first)' % node.name)
                self._begin(r)
                return [node.name]
            started = []
            for name, r in sorted(self.routines.items()):
                if r['state'] != 'running' and name not in self.controlled:
                    self._begin(r)
                    started.append(name)
            return started

    def stop_routine(self, station=None):
        """No argument: stop every routine of every station. Returns the
        stations whose routine stopped (running or scheduled)."""
        with self._rlock:
            if station is not None:
                node, _ = self.node(station, ('station',))
                targets = [self.routines.get(node.name)]
            else:
                targets = list(self.routines.values())
            stopped = []
            for r in targets:
                if r is not None and r['state'] in ('running', 'paused',
                                                    'scheduled'):
                    r['state'] = 'stopped'
                    stopped.append(r['station'])
            return sorted(stopped)

    def get_routine(self, station):
        """The routine with its planned path and progress (for display):
        name, station, play, state (waiting / scheduled / running / stopped /
        done), speed_mps, waypoints, path [[x, y, z]], length_m, progress
        (0-1 of the current lap), laps, position, next_start, planner,
        controlled. None when the station has none."""
        node, _ = self.node(station, ('station',))
        with self._rlock:
            r = self.routines.get(node.name)
            if r is None:
                return None
            return self._view(r)

    def _view(self, r):
        cur = r.get('cursor') or {}
        done = 0.0
        path = r['path']
        for i in range(min(cur.get('leg', 0), len(path) - 1)):
            done += _dist(path[i], path[i + 1])
        done += cur.get('s', 0.0)
        ns = r.get('next_start')
        nxt = None
        if ns and ns[0] == 'clock':
            nxt = {'clock': format_clock(ns[1] % DAY),
                   'day': int(ns[1] // DAY) + 1}
        elif ns:
            nxt = {'in_s': round(max(0.0, ns[1] - self._now()), 1)}
        return {'name': r['name'], 'station': r['station'],
                'play': r['play'], 'state': r['state'],
                'speed_mps': r['speed_mps'],
                'waypoints': [dict(w) for w in r['waypoints']],
                'path': [list(p) for p in path],
                'length_m': round(r['length_m'], 2),
                'progress': round(done / r['length_m'], 3)
                if r['length_m'] and r['state'] in ('running', 'paused')
                else (1.0 if r['state'] == 'done' else 0.0),
                'laps': r['laps'],
                'position': list(r['position']) if r['position'] else None,
                'next_start': nxt, 'after_s': r['after_s'],
                'start_at': r['start_at'], 'repeat_days': r['repeat_days'],
                'planner': r['planner'],
                'controlled': r['station'] in self.controlled}

    def take_control(self, station):
        """Stop the station's routine; from now on only API calls move it
        (start_routine() without a station skips it)."""
        node, _ = self.node(station, ('station',))
        with self._rlock:
            r = self.routines.get(node.name)
            if r is not None and r['state'] in ('running', 'paused',
                                                'scheduled'):
                r['state'] = 'stopped'
            self.controlled.add(node.name)
        return True

    def release_control(self, station):
        node, _ = self.node(station, ('station',))
        with self._rlock:
            was = node.name in self.controlled
            self.controlled.discard(node.name)
        return was

    # ---------------------------------------------------------- viewer ----
    def viewer_state(self):
        """What the viewer draws: the clock and every routine's path."""
        with self._rlock:
            routes = dict((name, {'path': [list(p) for p in r['path']],
                                  'state': r['state'],
                                  'position': list(r['position'])
                                  if r['position'] else None,
                                  'progress': self._view(r)['progress'],
                                  'play': r['play']})
                          for name, r in self.routines.items())
        c = self.get_clock()
        return {'clock': c if c['enabled'] else None, 'routes': routes}
