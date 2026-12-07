"""custom_gui: the simulator library.

Everything the simulator runs on, in one module (compiled as a library):
files, walls, routes, the topology schema, the authentication database,
connectivity checks, the run-time network operations (measures, heatmaps,
routines, VLANs / security / DHCP / firewalls), the simulator API (server
and client), the design system shared with the editor and launcher, the
GPU view, viewer tools and add-ons, and the simulator viewer itself.

Outside programs:

    from custom_gui import connect, list_simulations
    sim = connect(sim_id, key)          # both shown in the viewer
    sim.devices()

The simulation (main.py) starts with build_network (custom_edit), then
WifiGUI(net) and serve(net, gui, data, topology). Importing this module
needs neither Mininet nor root.
"""
import csv
import hashlib
import heapq
import hmac
import importlib.util
import inspect
import io
import ipaddress
import itertools
import json
import math
import multiprocessing as mp
import os
import queue
import random
import re
import secrets
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import types
from concurrent.futures import ThreadPoolExecutor
from typing import (Any, Dict, List, Literal, Optional, Protocol, Sequence,
                    TypedDict, Union)


def _dpi_aware():
    """Windows display scaling (125 %, 150 %...): draw at the real
    resolution instead of letting Windows stretch a blurry bitmap. Must run
    before the first Tk window. Returns the scale (1.0 = 96 dpi): fonts in
    points follow it by themselves, pixel sizes are multiplied by it."""
    if not sys.platform.startswith('win'):
        return 1.0
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)   # system aware
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
        try:
            dpi = ctypes.windll.user32.GetDpiForSystem()
        except Exception:
            dc = ctypes.windll.user32.GetDC(0)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(dc, 88)  # LOGPIXELSX
            ctypes.windll.user32.ReleaseDC(0, dc)
        return max(1.0, dpi / 96.0)
    except Exception:
        return 1.0


DPI = _dpi_aware()


# ==========================================================================
# files: atomic writes, owner of files made as root 
# ==========================================================================
# Small file helpers shared by the editor, the viewer and the scripts.
#
# The simulator runs under sudo, so every file it writes is owned by root
# unless we hand it back. ``match_owner`` gives a file the owner of the file
# it replaces, or of the user who ran sudo. It does nothing for normal users.


def _sudo_owner():
    try:
        return int(os.environ['SUDO_UID']), int(os.environ['SUDO_GID'])
    except (KeyError, ValueError):
        return None


def match_owner(path, like=None):
    """Give ``path`` the owner of ``like`` (when it exists) or of the sudo
    user. Only root can change owners; errors are ignored."""
    if not hasattr(os, 'geteuid') or os.geteuid() != 0:
        return
    owner = None
    if like and os.path.exists(like):
        st = os.stat(like)
        owner = (st.st_uid, st.st_gid)
    if owner is None:
        owner = _sudo_owner()
    if owner is None:
        return
    try:
        os.chown(path, *owner)
    except OSError:
        pass


def atomic_write(path, text):
    """Write text to path through a temporary file (no half-written file on
    a crash) and keep the original owner when running as root."""
    tmp = path + '.tmp'
    with open(tmp, 'w') as fh:
        fh.write(text)
    match_owner(tmp, like=path)
    os.replace(tmp, path)


def makedirs_owned(path):
    """os.makedirs(exist_ok=True), handing every new directory to the sudo
    user."""
    missing = []
    p = os.path.abspath(path)
    while p and not os.path.isdir(p):
        missing.append(p)
        p = os.path.dirname(p)
    os.makedirs(path, exist_ok=True)
    for d in missing:
        match_owner(d)


# ==========================================================================
# walls: geometry, signal loss, active walls 
# ==========================================================================
# Wall geometry and wall attenuation, shared by the editor (custom_edit.py),
# the viewer (custom_gui.py) and the running simulation.
#
# Pure math except apply_walls() / update_active_wall(), which talk to
# Mininet-WiFi. No Tkinter here.


def wall_corners(w):
    """Footprint corners (x, y), counter-clockwise."""
    a = math.radians(float(w['rotation']))
    ca, sa = math.cos(a), math.sin(a)
    L, T = float(w['length']) / 2, float(w['thickness']) / 2
    return [(w['x'] + lx * ca - ly * sa, w['y'] + lx * sa + ly * ca)
            for lx, ly in ((-L, -T), (L, -T), (L, T), (-L, T))]


def wall_db(w):
    """Attenuation of one wall (dB), thickness multiplier included."""
    loss = float(w.get('loss') or 0)
    if w.get('material', 'custom') == 'custom':
        return loss
    k = float(w.get('thick_mult') or 0)
    ref = float(w.get('ref_thickness') or 0)
    if not k or ref <= 0:
        return loss
    return max(0.0, loss * (1 + k * (float(w['thickness']) / ref - 1)))


def wall_crossed(w, a, b):
    """(t0, t1) part of the segment a -> b (x, y, z) inside the wall, or
    None. Height 0 = 2D wall (any height). Pure math, also used at run
    time."""
    ang = math.radians(float(w['rotation']))
    ca, sa = math.cos(ang), math.sin(ang)

    def local(p):
        dx, dy = p[0] - w['x'], p[1] - w['y']
        return dx * ca + dy * sa, -dx * sa + dy * ca
    (ax, ay), (bx, by) = local(a), local(b)
    dx, dy = bx - ax, by - ay
    t0, t1 = 0.0, 1.0
    L, T = float(w['length']) / 2, float(w['thickness']) / 2
    for p, q in ((-dx, ax + L), (dx, L - ax), (-dy, ay + T), (dy, T - ay)):
        if abs(p) < 1e-12:
            if q < 0:
                return None
            continue
        r = q / p
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return None
    h = float(w.get('height') or 0)
    if h <= 0:
        return (t0, t1)
    za = a[2] + (b[2] - a[2]) * t0
    zb = a[2] + (b[2] - a[2]) * t1
    base = float(w.get('z') or 0)
    if max(za, zb) >= base and min(za, zb) <= base + h:
        return (t0, t1)
    return None


def wall_loss(walls, a, b):
    """(total dB, walls counted) between two points. Walls that overlap
    along the path (same stretch of the path inside both) are counted once,
    with the highest loss, so overlapping walls never double the loss."""
    segs = []
    for w in walls or []:
        iv = wall_crossed(w, a, b)
        if iv:
            segs.append((iv[0], iv[1], wall_db(w), w))
    segs.sort(key=lambda s: s[0])
    total, hit, cur = 0.0, [], None
    for s in segs:
        if cur is not None and s[0] < cur[1] - 1e-6:
            cur[1] = max(cur[1], s[1])
            if s[2] > cur[2]:
                cur[2], cur[3] = s[2], s[3]
            continue
        if cur is not None:
            total += cur[2]
            hit.append(cur[3])
        cur = [s[0], s[1], s[2], s[3]]
    if cur is not None:
        total += cur[2]
        hit.append(cur[3])
    return total, hit


def wall_contains_point(w, p, eps=1e-6):
    """True when point p (x, y, z) is inside the wall's volume
    (flat 2D walls: inside the footprint, any height)."""
    a = math.radians(float(w['rotation']))
    dx, dy = p[0] - w['x'], p[1] - w['y']
    lx = dx * math.cos(a) + dy * math.sin(a)
    ly = -dx * math.sin(a) + dy * math.cos(a)
    if abs(lx) >= float(w['length']) / 2 - eps or \
            abs(ly) >= float(w['thickness']) / 2 - eps:
        return False
    h = float(w.get('height') or 0)
    if h <= 0:
        return True
    z0 = float(w.get('z') or 0)
    return z0 - eps <= p[2] <= z0 + h + eps


def wall_zrange(w):
    h = float(w.get('height') or 0)
    if h <= 0:                                   # flat 2D wall: any height
        return (-1e9, 1e9)
    z = float(w.get('z') or 0)
    return (z, z + h)


def _poly_overlap(A, B, eps=0.005):
    """Convex polygons overlap by more than eps (touching is fine)."""
    for P in (A, B):
        for i in range(len(P)):
            x1, y1 = P[i]
            x2, y2 = P[(i + 1) % len(P)]
            nx, ny = y1 - y2, x2 - x1
            L = math.hypot(nx, ny)
            if L < 1e-12:
                continue
            nx, ny = nx / L, ny / L
            pa = [x * nx + y * ny for x, y in A]
            pb = [x * nx + y * ny for x, y in B]
            if min(max(pa), max(pb)) - max(min(pa), min(pb)) <= eps:
                return False
    return True


def walls_overlap(w1, w2, eps=0.005):
    za, zb = wall_zrange(w1), wall_zrange(w2)
    if min(za[1], zb[1]) - max(za[0], zb[0]) <= eps:
        return False
    return _poly_overlap(wall_corners(w1), wall_corners(w2), eps)


def apply_walls(walls):
    """Make Mininet-WiFi subtract wall losses from its RSSI.

    Mininet-WiFi computes RSSI in PropagationModel.__init__; this wraps it
    once. The walls in effect live in PropagationModel.project_walls, so
    calling again (also with an empty list) replaces them, and
    update_active_wall() can move one while the network runs.
    Effective without wmediumd (tc mode) and with wmediumd in its default
    SNR mode. In interference mode wmediumd computes signals itself (C
    code), so walls cannot be applied there."""
    from mn_wifi.propagationModels import PropagationModel as PM
    if getattr(PM, 'project_walls', None) is None:
        PM.project_walls = []
    PM.project_walls[:] = [dict(w) for w in walls or []]
    if getattr(PM.__init__, 'project_walls_hook', False):
        return
    orig = getattr(PM.__init__, '_orig', PM.__init__)

    def pos(node):
        try:
            return [float(v) for v in node.getxyz()]
        except Exception:
            return [float(v) for v in node.position]

    def __init__(self, intf, apintf, dist=0):
        orig(self, intf, apintf, dist)
        if not PM.project_walls:
            return
        try:
            loss = wall_loss(PM.project_walls, pos(intf.node),
                             pos(apintf.node))[0]
            if loss:
                self.rssi = self.rssi - loss
        except Exception:
            pass
    __init__._orig = orig
    __init__.project_walls_hook = True
    PM.__init__ = __init__


def active_walls():
    """The walls Mininet-WiFi currently applies ([] when none / no
    Mininet-WiFi)."""
    try:
        from mn_wifi.propagationModels import PropagationModel as PM
    except ImportError:
        return []
    return getattr(PM, 'project_walls', None) or []


def update_active_wall(name, **changes):
    """Change one applied wall (e.g. x / y after a drag in the viewer).
    True when a wall with that name is applied."""
    for w in active_walls():
        if w.get('name') == name:
            w.update(changes)
            return True
    return False


# ==========================================================================
# routes: wall-aware path planning (routines) 
# ==========================================================================
# Walls-aware path planning (contract: contracts/routes.py).
#
# Pure Python: no Tk, no Mininet. A* on a grid of `step` metres, with every wall
# grown by `clearance` on each side, then string-pulled into few waypoints.


_MARGIN = 2.0


def _grow(w, c):
    g = dict(w)
    g['length'] = float(w['length']) + 2 * c
    g['thickness'] = float(w['thickness']) + 2 * c
    return g


def _free(walls, a, b):
    return not any(wall_crossed(w, a, b) for w in walls)


def _bounds_of(walls, pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    for w in walls:
        r = (float(w['length']) + float(w['thickness'])) / 2
        xs += [w['x'] - r, w['x'] + r]
        ys += [w['y'] - r, w['y'] + r]
    return (min(xs) - _MARGIN, min(ys) - _MARGIN,
            max(xs) + _MARGIN, max(ys) + _MARGIN)


_GRIDS = {}          # walls + bounds -> blocked grid (planning is repeated)


def _walls_key(walls):
    return tuple((float(w['x']), float(w['y']), float(w['length']),
                  float(w['thickness']), float(w.get('rotation') or 0),
                  float(w.get('height') or 0), float(w.get('z') or 0))
                 for w in walls)


class _Grid(object):
    """Nodes every `step` metres; blocked = inside a wall grown by
    `clearance`. Built once per walls / bounds / height and cached, so a
    plan is a cheap A* on a byte array (it used to test every wall for
    every move: seconds per leg, minutes for a random walk)."""

    def __init__(self, walls, bounds, clearance, step, z):
        self.xmin, self.ymin, xmax, ymax = (float(v) for v in bounds)
        self.step, self.z = step, z
        self.nx = max(1, int(math.ceil((xmax - self.xmin) / step)))
        self.ny = max(1, int(math.ceil((ymax - self.ymin) / step)))
        self.blocked = bytearray((self.nx + 1) * (self.ny + 1))
        for w in walls:
            g = _grow(w, clearance)
            r = math.hypot(float(g['length']), float(g['thickness'])) / 2
            i0, j0 = self.near((float(w['x']) - r, float(w['y']) - r))
            i1, j1 = self.near((float(w['x']) + r, float(w['y']) + r))
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    k = self.idx(i, j)
                    if not self.blocked[k]:
                        p = self.pt(i, j)
                        if wall_crossed(g, p, p):
                            self.blocked[k] = 1

    def idx(self, i, j):
        return i * (self.ny + 1) + j

    def pt(self, i, j):
        return (self.xmin + i * self.step, self.ymin + j * self.step, self.z)

    def near(self, p):
        i = min(self.nx, max(0, int(round((p[0] - self.xmin) / self.step))))
        j = min(self.ny, max(0, int(round((p[1] - self.ymin) / self.step))))
        return i, j

    def free(self, n):
        return (0 <= n[0] <= self.nx and 0 <= n[1] <= self.ny
                and not self.blocked[self.idx(*n)])

    def neighbours(self, cur):
        i, j = cur
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                if not (di or dj):
                    continue
                nb = (i + di, j + dj)
                if not self.free(nb):
                    continue
                # diagonal: no cutting the corner of a wall
                if di and dj and not (self.free((i + di, j))
                                      and self.free((i, j + dj))):
                    continue
                yield nb, (1.4142135623730951 if di and dj else 1.0)

    def link(self, p, walls, rings=3):
        """A free node the point reaches without crossing a real wall."""
        ci, cj = self.near(p)
        best = None
        for i in range(ci - rings, ci + rings + 1):
            for j in range(cj - rings, cj + rings + 1):
                if self.free((i, j)) and _free(walls, p, self.pt(i, j)):
                    q = self.pt(i, j)
                    d = math.hypot(q[0] - p[0], q[1] - p[1])
                    if best is None or d < best[0]:
                        best = (d, (i, j))
        return best and best[1]

    def reachable(self, s):
        seen, todo = {s}, [s]
        while todo:
            cur = todo.pop()
            for nb, _ in self.neighbours(cur):
                if nb not in seen:
                    seen.add(nb)
                    todo.append(nb)
        return seen


def _grid(walls, bounds, clearance, step, z):
    key = (_walls_key(walls), tuple(round(float(v), 6) for v in bounds),
           clearance, step, round(float(z), 3))
    g = _GRIDS.get(key)
    if g is None:
        if len(_GRIDS) > 16:
            _GRIDS.clear()
        g = _GRIDS[key] = _Grid(walls, bounds, clearance, step, z)
    return g


def _pull(raw, walls, grown):
    """String pulling: grid points keep the clearance, the ends only need
    to miss the real walls."""
    # keep only the turns of the grid path first (few points to pull)
    pts = [raw[0]]
    for k in range(1, len(raw) - 1):
        a, b, c = pts[-1], raw[k], raw[k + 1]
        if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) \
                > 1e-9:
            pts.append(b)
    pts.append(raw[-1])
    out = [pts[0]]
    i = 0
    while i < len(pts) - 1:
        j = len(pts) - 1
        while j > i + 1:
            check = walls if (i == 0 or j == len(pts) - 1) else grown
            if _free(check, pts[i], pts[j]) and _free(walls, pts[i], pts[j]):
                break
            j -= 1
        out.append(pts[j])
        i = j
    return out


def plan_path(start, goal, walls, bounds=None, clearance=0.5, step=0.5):
    start = tuple(float(v) for v in start)
    goal = tuple(float(v) for v in goal)
    walls = list(walls or ())
    if _free(walls, start, goal):
        return [start, goal]
    grid = _grid(walls, bounds or _bounds_of(walls, (start, goal)),
                 clearance, step, start[2])
    s, g = grid.link(start, walls), grid.link(goal, walls)
    if s is None or g is None:
        return []
    gx, gy = g
    came = {s: None}
    cost = {s: 0.0}
    heap = [(0.0, s)]
    while heap:
        _, cur = heapq.heappop(heap)
        if cur == g:
            break
        for nb, d in grid.neighbours(cur):
            c = cost[cur] + d
            if c < cost.get(nb, float('inf')):
                cost[nb] = c
                came[nb] = cur
                heapq.heappush(heap, (c + math.hypot(nb[0] - gx,
                                                     nb[1] - gy), nb))
    if g not in came:
        return []
    cells = []
    n = g
    while n is not None:
        cells.append(grid.pt(*n))
        n = came[n]
    cells.reverse()
    grown = [_grow(w, clearance) for w in walls]
    return _pull([start] + cells + [goal], walls, grown)


def _inside_walls(walls):
    """Box of the wall ends (the building), or None without walls."""
    xs, ys = [], []
    for w in walls:
        a = math.radians(float(w.get('rotation') or 0))
        h = float(w['length']) / 2
        for s in (-1, 1):
            xs.append(float(w['x']) + s * h * math.cos(a))
            ys.append(float(w['y']) + s * h * math.sin(a))
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def random_routine(start, walls, legs, bounds, seed=None, targets=()):
    rng = random.Random(seed)
    walls = list(walls or ())
    pos = tuple(float(v) for v in start)
    stops = [tuple(float(v) for v in t) + (pos[2],) * (3 - len(t))
             for t in targets]
    grid = _grid(walls, bounds, 0.5, 0.5, pos[2])
    # random goals: free nodes the station can walk to, inside the
    # building when there are walls (never a goal behind closed walls)
    s = grid.link(pos, walls)
    cells = sorted(grid.reachable(s)) if s is not None else []
    box = _inside_walls(walls)
    if box:
        inner = [c for c in cells
                 if box[0] < grid.pt(*c)[0] < box[2]
                 and box[1] < grid.pt(*c)[1] < box[3]]
        cells = inner or cells
    path = [pos]
    for k in range(int(legs)):
        leg = []
        if k < len(stops):
            leg = plan_path(pos, stops[k], walls, bounds)
        tries = 0
        while not leg and cells and tries < 10:
            tries += 1
            goal = grid.pt(*rng.choice(cells))
            if math.dist(goal[:2], pos[:2]) < 3.0:
                continue
            leg = plan_path(pos, goal, walls, bounds)
        if not leg:
            break
        path += leg[1:]
        pos = leg[-1]
    for t in stops[int(legs):]:               # targets beyond the legs
        leg = plan_path(pos, t, walls, bounds)
        if leg:
            path += leg[1:]
            pos = leg[-1]
    return path


def path_length(points):
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


# A cable (wired link) may have bend points ("route" in the topology file:
# {"bends": [[x, y, z]...], "curve": bool}); editor and viewer draw it
# through them, in straight steps or as a smooth curve.
CABLE_CURVE_STEPS = 12


def cable_route(l):
    """(bends [(x, y, z)], curve) of a link."""
    r = l.get('route') or {}
    bends = []
    for b in r.get('bends') or []:
        try:
            v = [float(c) for c in b]
        except (TypeError, ValueError):
            continue
        bends.append(tuple((v + [0.0, 0.0, 0.0])[:3]))
    return bends, bool(r.get('curve'))


def cable_path(a, b, bends=(), curve=False, steps=CABLE_CURVE_STEPS):
    """World points of a cable from a to b through its bends: straight
    steps, or a Catmull-Rom curve that passes through every bend."""
    pts = [tuple(a)] + [tuple(p) for p in bends] + [tuple(b)]
    if not curve or len(pts) < 3:
        return pts
    out = [pts[0]]
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else pts[i + 1]
        for s in range(1, steps + 1):
            t = s / steps
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (
                2 * p1[k] + (p2[k] - p0[k]) * t
                + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                + (3 * p1[k] - p0[k] - 3 * p2[k] + p3[k]) * t3)
                for k in range(3)))
    return out


def polyline_middle(pts):
    """The point halfway along a screen polyline [(x, y)]."""
    total = sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))
    left = total / 2
    for p, q in zip(pts, pts[1:]):
        d = math.dist(p, q)
        if d >= left and d > 0:
            t = left / d
            return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
        left -= d
    return pts[len(pts) // 2]



CORNER_RADIUS_M = 2.5       # how far before a turn a routine starts to curve
CORNER_STEPS = 8            # points per rounded corner


def smooth_corners(points, keep=(), walls=(), radius=CORNER_RADIUS_M,
                   steps=CORNER_STEPS):
    """Round the turns of a path (routines walk curves, not sharp angles).

    Each interior corner P between A and B becomes a quadratic Bezier from
    the point `d` before P to the point `d` after it, P being the control
    point (d = radius, at most half of each leg). A corner whose index is in
    `keep` (a waypoint with a pause or a time) stays sharp: the station
    stops there anyway. A curve that would cross a wall is tightened (d
    halved, three times), then left sharp. Returns (points, where): where[i]
    is the new index of old point i (the middle of its curve)."""
    pts = [tuple(float(v) for v in p) for p in points]
    if len(pts) < 3 or radius <= 0:
        return pts, list(range(len(pts)))
    out, where = [pts[0]], [0]
    for i in range(1, len(pts) - 1):
        a, p, b = pts[i - 1], pts[i], pts[i + 1]
        la, lb = math.dist(a, p), math.dist(p, b)
        curve = None
        if i not in keep and la > 1e-6 and lb > 1e-6:
            ua = tuple((a[k] - p[k]) / la for k in range(3))
            ub = tuple((b[k] - p[k]) / lb for k in range(3))
            straight_on = sum(ua[k] * ub[k] for k in range(3)) < -0.999
            d = min(radius, la / 2, lb / 2)
            while not straight_on and d > 0.05:
                p0 = tuple(p[k] + ua[k] * d for k in range(3))
                p2 = tuple(p[k] + ub[k] * d for k in range(3))
                c = [tuple((1 - t) ** 2 * p0[k] + 2 * (1 - t) * t * p[k]
                           + t * t * p2[k] for k in range(3))
                     for t in (j / steps for j in range(steps + 1))]
                if not any(wall_crossed(w, s, e) for w in walls
                           for s, e in zip(c, c[1:])):
                    curve = c
                    break
                d /= 2
                if d < radius / 8:
                    break
        if curve is None:
            out.append(p)
            where.append(len(out) - 1)
        else:
            out.extend(curve)
            where.append(len(out) - 1 - steps // 2)
    out.append(pts[-1])
    where.append(len(out) - 1)
    return out, where


def sample(points, speed_mps, dt):
    points = [tuple(float(v) for v in p) for p in points]
    if not points:
        return []
    stride = float(speed_mps) * float(dt)
    if stride <= 0 or len(points) == 1:
        return [points[0]]
    out = [points[0]]
    seg, into, left = 0, 0.0, stride
    while seg < len(points) - 1:
        a, b = points[seg], points[seg + 1]
        d = math.dist(a, b)
        if d - into >= left:
            into += left
            t = into / d
            out.append(tuple(a[k] + (b[k] - a[k]) * t for k in range(3)))
            left = stride
        else:
            left -= d - into
            seg, into = seg + 1, 0.0
    if out[-1] != points[-1]:
        out.append(points[-1])
    return out


# ==========================================================================
# topology file format (schema) 
# ==========================================================================
# Contract: the topology file (normalized JSON) — new top-level sections.
#
# The editor (D2) writes these sections; the simulator (D1, build_network and
# src/top/libs/runtime/) applies them. Every section is optional: a file
# without it behaves as today. Unknown keys are kept by the editor (see
# custom_edit.NORMALIZED_KEYS / doc['meta']) so either side may add keys inside
# a section, never rename or remove one listed here.
#
# Existing sections (format, network, accessPoints, stations, cars, hosts,
# switches, controllers, links, start, walls, editor, view, connectivity) are
# unchanged. Node params stay Mininet-WiFi keyword arguments; the new per-node
# settings below live under the node entry's "x" key, never inside "params"
# (params must stay valid net.addX() kwargs).
#
# Units: positions in metres, times in seconds, sim clock "HH:MM[:SS]",
# rates in Mbit/s.

FORMAT_VERSION = 2          # "version" written by an editor that knows these sections


# ------------------------------------------------------------- VLANs ----
class Vlan(TypedDict, total=False):
    id: int                         # 1..4094
    name: str                       # e.g. "staff"
    subnet: str                     # "192.168.10.0/24"
    gateway: str                    # "192.168.10.1"; router interface address
    router: str                     # node name of the router (a host) that routes it
    dhcp: str                       # name of a DhcpServer entry, or "" for static
    ssids: List[str]                # SSIDs mapped to this VLAN on every AP that serves them
    isolated: bool                  # clients of this VLAN cannot reach each other
    dmz: bool                       # public servers: may not open connections
                                    # to the other VLANs; reached from the
                                    # Internet through NAT port forwards


class PortVlan(TypedDict, total=False):
    """One switch/AP port: from the link entry's params["x"]["vlan"]."""
    mode: Literal['access', 'trunk']
    vlan: int                       # access mode
    trunks: List[int]               # trunk mode


# ------------------------------------------------------------ firewall ----
class FirewallRule(TypedDict, total=False):
    action: Literal['accept', 'drop', 'reject']
    src: str                        # CIDR, node name, "vlan:<name>" or "any"
    dst: str
    proto: Literal['any', 'tcp', 'udp', 'icmp']
    port: str                       # "53", "1000-2000", "" = any
    comment: str


class Firewall(TypedDict, total=False):
    node: str                       # router / host / AP / switch it runs on
    default: Literal['accept', 'drop']
    rules: List[FirewallRule]       # first match wins, applied in order
    banned: List[str]               # IPs / CIDRs always dropped (simapi ban list)
    allowed: List[str]              # whitelist; non-empty => everything else dropped


# ---------------------------------------------------------------- DHCP ----
DHCP_SERVERS = ('dnsmasq', 'udhcpd', 'kea', 'isc-dhcpd')   # dnsmasq = default


class DhcpServer(TypedDict, total=False):
    name: str
    software: Literal['dnsmasq', 'udhcpd', 'kea', 'isc-dhcpd']
    node: str                       # host/router that runs it
    vlan: str                       # Vlan name it serves ("" = untagged network)
    range: List[str]                # ["192.168.10.100", "192.168.10.199"]
    lease_s: int                    # default 3600
    gateway: str
    dns: List[str]
    static: Dict[str, str]          # MAC -> IP reservations


# ------------------------------------------------------------ security ----
class Ssid(TypedDict, total=False):
    """A network an AP broadcasts; listed under the AP entry's x["ssids"]."""
    ssid: str
    bssid: str                      # "" = automatic
    vlan: str                       # Vlan name; "" = untagged
    security: Literal['open', 'wpa2-psk', 'wpa3-sae', 'wpa2-wpa3',
                      'wpa2-enterprise', 'wpa3-enterprise']
    passphrase: str                 # *-psk / sae only; never real secrets in tracked files
    auth: str                       # AuthService name for *-enterprise
    eap: Literal['peap', 'ttls', 'tls']
    hidden: bool


class AuthService(TypedDict, total=False):
    name: str
    kind: Literal['internal', 'freeradius']   # internal = hostapd's own EAP server
    node: str                       # freeradius: host that runs it
    database: str                   # auth DB path, relative to src/top/data/ (default "auth/auth.json")
    secret_env: str                 # environment variable holding the RADIUS secret


class DevicePort(TypedDict, total=False):
    """One Ethernet port of a device (x.ports, in port order)."""
    label: str                      # what it is for; a simple word also
                                    # names the interface (r1-wan)
    speed: str                      # Mb/s: 10, 100, 1000, 2500, 10000
    enabled: bool                   # False = shut down (link down)


class StationCredentials(TypedDict, total=False):
    """Under a station entry's x["credentials"]."""
    identity: str                   # e-mail / user name
    password: str                   # demo only; real ones come from the auth DB
    ssid: str                       # preferred SSID
    auto: bool                      # auto-connect to what is in range (default on)
    manual: bool                    # joins only when told (no auto-connect)


# ------------------------------------------------- preplanned commands ----
class DeviceCommands(TypedDict, total=False):
    """Under any node entry's x["commands"]: run once the network is up."""
    when: Literal['start', 'after_build']          # default "start"
    delay_s: float
    commands: List[str]             # shell lines run in the node (node.cmd)


# ------------------------------------------------------------ routines ----
class Waypoint(TypedDict, total=False):
    x: float
    y: float
    z: float
    pause_s: float                  # wait here before the next leg
    at: str                         # sim clock "HH:MM" (day/night only): leave this point at that time


class Routine(TypedDict, total=False):
    name: str
    station: str
    waypoints: List[Waypoint]       # already wall-free (routes.plan_path output)
    speed_mps: float                # default 1.2
    play: Literal['start', 'after', 'loop', 'clock', 'manual']
    after_s: float                  # play == "after"
    start_at: str                   # play == "clock": "HH:MM"
    repeat_days: bool               # play == "clock": again every simulated day
    smooth: bool                    # curves at the turns (default True)
    generated: Literal['manual', 'random']   # how the editor made it


# ----------------------------------------------------------- day / night ----
class DayNight(TypedDict, total=False):
    enabled: bool
    start: str                      # clock at simulation start, "HH:MM"
    speed: float                    # simulated seconds per real second (default 60)
    day_from: str                   # "07:00"
    night_from: str                 # "20:00"


# ------------------------------------------------------------ heatmaps ----
class HeatPoint(TypedDict, total=False):
    x: float
    y: float
    z: float
    value: float                    # any scale; mapped through vmin..vmax
    radius: float                   # metres of influence (default 3)


class Heatmap(TypedDict, total=False):
    """simapi.heatmap_load() payload, and the JSON/CSV the AI writes.
    CSV columns: x,y[,z],value[,radius] with a header row."""
    name: str
    metric: str                     # e.g. "rssi_dbm", "p_poor_service"
    vmin: float
    vmax: float
    colormap: Literal['rdylgn', 'viridis', 'heat']
    mode: Literal['2d', '3d']
    points: List[HeatPoint]


# ------------------------------------------------------ top-level keys ----
class NatForward(TypedDict, total=False):
    """Port forward (PAT / DNAT): public port -> inside server."""
    proto: Literal['tcp', 'udp']
    port: str                       # public port or range: "80", "8000-8010"
    to: str                         # inside node name or IP (a DMZ server)
    to_port: str                    # "" = the same port
    comment: str


class Nat(TypedDict, total=False):
    """Address translation on a router, towards the Internet (cloud).
    pat: many inside addresses share the outside address (masquerade /
    overload). static: one inside address = one public address (1:1).
    dynamic: inside addresses take free addresses from a public pool."""
    name: str
    router: str                     # host that routes (has the outside link)
    mode: Literal['pat', 'static', 'dynamic']
    inside: List[str]               # CIDRs / "vlan:<name>" / node names
    outside: str                    # interface; "" = the link to the cloud
    public_ip: str                  # pat: "" = the outside address
    pool: List[str]                 # dynamic: public addresses (a-b ranges ok)
    static: Dict[str, str]          # static: inside IP / node -> public IP
    forwards: List[NatForward]      # port forwards (DMZ servers)


class TopologyExtras(TypedDict, total=False):
    vlans: List[Vlan]
    nat: List[Nat]
    firewalls: List[Firewall]
    dhcp: List[DhcpServer]
    auth: List[AuthService]
    routines: List[Routine]
    daynight: DayNight
    heatmaps: List[Heatmap]


TOP_LEVEL_KEYS = ('vlans', 'firewalls', 'dhcp', 'auth', 'routines',
                  'daynight', 'heatmaps', 'nat')
NODE_X_KEYS = ('ssids', 'credentials', 'commands', 'firewall', 'role',
               'ports')
LINK_X_KEYS = ('vlan',)


# ==========================================================================
# simulator API: formats and error codes 
# ==========================================================================
# Contract: the simulator as a library (external control API).
#
# Implemented by D1 in src/top/libs/simapi/ (server inside the simulation
# process, client for outside modules). Used by D2 (AI, checks) and by any
# outside program, also when the simulator runs as a compiled binary: the
# client talks to the running simulation over a local socket, so it never needs
# the simulator's code.
#
# Discovery and access:
# - Each running simulation has an id (8 hex chars) and an access key (24 url-safe
#   chars). Both are shown in the viewer's status panel and printed at startup.
# - list_simulations() needs no key; every other call needs the matching key.
# - Registry: one JSON file per running simulation in REGISTRY_DIR, holding
#   id, name, pid, host, port, started, topology, and a SHA-256 of the key
#   (never the key itself). Removed when the simulation stops.
# - Transport: newline-delimited JSON-RPC 2.0 over TCP on 127.0.0.1.
#   Request {"jsonrpc":"2.0","id":n,"method":m,"params":{...},"key":k}.
#   Errors use the codes below.
#
# Every call that changes the network (force_connect, force_disconnect,
# ban/allow, set_channel, set_band, apply_vlan...) triggers refresh_network()
# before returning, as the user asked.
#
# Measurement dictionaries are documented on get_measures(); they always carry
# "device", "kind", "time" (sim clock), "wall_time" (epoch) and "values".

REGISTRY_DIR = '/tmp/wifi-intelligent-mininet/simulations'   # world-readable dir, files 0644
# start-up stage of the simulation being built: the launcher's progress bar
# reads it, whether the simulation runs hidden or in a terminal
STARTUP_FILE = '/tmp/wifi-intelligent-mininet/startup.json'


def startup_progress(fraction, text, state='starting'):
    """Record how far the start-up is (0..1) and what it is doing; state is
    starting, ready or failed. Never fails the simulation."""
    try:
        d = os.path.dirname(STARTUP_FILE)
        os.makedirs(d, exist_ok=True)
        os.chmod(d, 0o755)
        tmp = '%s.%d' % (STARTUP_FILE, os.getpid())
        with open(tmp, 'w') as fh:
            json.dump({'pid': os.getpid(), 'time': time.time(),
                       'fraction': max(0.0, min(1.0, float(fraction))),
                       'text': text, 'state': state}, fh)
        os.chmod(tmp, 0o644)
        os.replace(tmp, STARTUP_FILE)
    except (OSError, TypeError, ValueError):
        pass
DEFAULT_PORT_RANGE = (47800, 47899)

# JSON-RPC error codes
E_BAD_KEY = -32001
E_NO_DEVICE = -32002
E_NOT_SUPPORTED = -32003
E_BUSY = -32004          # the node's shell is running a command; retry


class SimulationInfo(TypedDict):
    id: str
    name: str
    pid: int
    port: int
    started: float                  # epoch seconds
    topology: str                   # path of the topology file
    clock: Optional[str]            # "HH:MM:SS" when day/night is on


class Position(TypedDict):
    x: float
    y: float
    z: float


# ---------------------------------------------------------- measures ----
MEASURE_KINDS = {
    # device kind -> measurement kinds get_measures() accepts for it
    'station': ('rssi', 'association', 'bitrate', 'ping', 'packet_loss',
                'throughput', 'jitter', 'retries', 'position', 'ip',
                'interfaces', 'traffic'),
    'ap': ('clients', 'channel', 'txpower', 'noise', 'airtime', 'traffic',
           'retries', 'controller', 'flows', 'interfaces', 'position'),
    'switch': ('ports', 'flows', 'controller', 'traffic', 'interfaces'),
    'host': ('ping', 'packet_loss', 'throughput', 'jitter', 'ip',
             'interfaces', 'traffic', 'services'),
    'router': ('routes', 'interfaces', 'traffic', 'firewall', 'dhcp_leases',
               'ping'),
    'controller': ('connections', 'flows'),
}
# values per kind (all numbers are floats unless said otherwise):
#   rssi:         {"dbm": -54.0, "ap": "ap1", "bssid": "02:..", "freq_mhz": 2412}
#   association:  {"ap": "ap1" | None, "ssid": str, "bssid": str, "since": float}
#   bitrate:      {"tx_mbps": 54.0, "rx_mbps": 54.0}
#   ping:         {"target": ip, "sent": int, "received": int, "avg_ms": float, "min_ms": float, "max_ms": float}
#   packet_loss:  {"target": ip, "pct": 0.0}
#   throughput:   {"target": ip, "tcp_mbps": float, "duration_s": float}
#   jitter:       {"target": ip, "ms": float}             (UDP iperf3)
#   retries:      {"tx_retries": int, "tx_failed": int}
#   position:     Position
#   ip:           {"<intf>": "a.b.c.d/nn"}
#   interfaces:   {"<intf>": {"up": bool, "mac": str, "rx_bytes": int, "tx_bytes": int}}
#   traffic:      {"rx_bps": float, "tx_bps": float, "rx_pps": float, "tx_pps": float}
#   clients:      {"count": int, "stations": [names]}
#   channel:      {"channel": int, "freq_mhz": int, "band": "2.4" | "5" | "6"}
#   txpower:      {"dbm": float}
#   noise:        {"dbm": float}
#   airtime:      {"busy_pct": float}
#   controller:   {"targets": [str], "connected": bool}
#   flows:        {"count": int, "rules": [str]}
#   ports:        {"<port>": {"vlan": ..., "rx_bytes": int, "tx_bytes": int}}
#   routes:       {"lines": [str]}
#   firewall:     {"default": str, "rules": [...], "banned": [ip], "allowed": [ip]}
#   dhcp_leases:  {"leases": [{"mac": str, "ip": str, "host": str, "expires": float}]}
#   services:     {"listening": [port]}
#   connections:  {"switches": [names]}


class Measure(TypedDict):
    device: str
    kind: str
    time: Optional[str]             # sim clock, if day/night is on
    wall_time: float
    values: Dict[str, Any]


# --------------------------------------------------------------- API ----
class Simulation(Protocol):
    """What an outside module gets from connect(sim_id, key)."""

    info: SimulationInfo

    # -- network --
    def refresh_network(self) -> Dict[str, Any]:
        """Stop all ongoing traffic (iperf/ping started through the API, routines
        paused), re-check every link and association, and report impossible
        connections: {"stopped": [..], "problems": [{"device", "problem"}]}."""

    def devices(self) -> Dict[str, List[str]]:
        """{"stations": [...], "aps": [...], "switches": [...], "hosts": [...],
        "routers": [...], "controllers": [...]}"""

    def get_stats(self, device: str) -> Dict[str, Any]:
        """Everything the editor's Inspector shows for this device, live:
        kind, position, params, interfaces, association / clients, VLANs,
        security, firewall, routine state."""

    def get_measures(self, device: str, kinds: Sequence[str] = (),
                     target: Optional[str] = None,
                     count: int = 5) -> List[Measure]:
        """Collect measurements. kinds = () means every kind valid for the
        device (MEASURE_KINDS). target: destination for ping / throughput /
        jitter (default: the gateway or h1). count: pings / seconds."""

    def force_connect(self, station: str, ap: str,
                      ssid: Optional[str] = None) -> bool: ...

    def force_disconnect(self, station: str) -> bool: ...

    def set_autoconnect(self, station: str, enabled: bool) -> bool:
        """enabled=False: the station connects only when told
        (force_connect, or Connect in the viewer); it does not join, roam
        or reconnect by itself. Returns the new setting."""

    def get_autoconnect(self, station: str) -> bool: ...

    def ban_ip(self, device: str, ip: str) -> List[str]:
        """Add to the device's ban list; returns the whole ban list."""

    def unban_ip(self, device: str, ip: str) -> List[str]: ...

    def allow_ip(self, device: str, ip: str) -> List[str]:
        """Add to the whitelist (non-empty whitelist = all else dropped)."""

    def disallow_ip(self, device: str, ip: str) -> List[str]: ...

    def get_ip_list(self, device: str, which: str) -> List[str]:
        """which: "banned" | "allowed"."""

    def set_channel(self, ap: str, channel: int) -> bool: ...

    def set_band(self, ap: str, band: str) -> bool:
        """band "2.4" | "5"; picks a free channel in that band."""

    # -- positions and routines --
    def get_position(self, station: str) -> Position: ...

    def set_position(self, station: str, x: float, y: float,
                     z: float = 0.0) -> Position:
        """Move now (walls block: the station stops at the wall)."""

    def take_control(self, station: str) -> bool:
        """Stop the station's routine; from now on only API calls move it."""

    def release_control(self, station: str) -> bool: ...

    def create_routine(self, station: str, waypoints: List[Dict[str, float]],
                       play: str = 'start', speed_mps: float = 1.2,
                       plan: bool = True, **options: Any) -> str:
        """Add a routine (schema.Routine fields). plan=True routes each leg
        around walls with routes.plan_path. Returns the routine name."""

    def start_routine(self, station: Optional[str] = None) -> List[str]: ...

    def stop_routine(self, station: Optional[str] = None) -> List[str]:
        """No argument: stop every routine of every station. Returns the
        stations whose routine stopped."""

    def get_routine(self, station: str) -> Optional[Dict[str, Any]]:
        """The routine with its planned path and progress (for display)."""

    # -- day / night clock --
    def get_clock(self) -> Dict[str, Any]:
        """{"enabled": bool, "time": "HH:MM:SS", "day": int, "phase": "day"|"night",
        "speed": float}"""

    def set_clock(self, time: str, speed: Optional[float] = None) -> Dict[str, Any]:
        """Jump the clock. Stops ongoing traffic and routines (then routines tied
        to the clock restart from the new time). Other simulations are not
        affected."""

    # -- heatmaps --
    def heatmap_load(self, data: Any, fmt: str = 'json',
                     name: Optional[str] = None) -> str:
        """data: a schema.Heatmap dict, a JSON string, CSV text, or a path to
        a .json / .csv file. Returns the heatmap name."""

    def heatmap_enable(self, enabled: bool = True,
                       name: Optional[str] = None) -> bool:
        """Show or hide (visual only; hidden heatmaps are not drawn)."""

    def heatmap_list(self) -> List[str]: ...

    def heatmap_clear(self, name: Optional[str] = None) -> None: ...

    # -- auth / security --
    def auth_reload(self) -> int:
        """Re-read the auth database now (it is also read on every login).
        Returns the number of accounts."""

    def run_commands(self, device: str, commands: List[str]) -> List[str]:
        """Run shell lines in a node (preplanned-command style); outputs."""


class Client(Protocol):
    """Module-level functions of src/top/libs/simapi/client.py."""

    def list_simulations(self) -> List[SimulationInfo]: ...

    def connect(self, sim_id: str, key: str,
                timeout_s: float = 10.0) -> Simulation: ...


# ==========================================================================
# authentication database (also a FreeRADIUS program) 
# ==========================================================================
# FreeRADIUS runs this text as its own program (rlm_exec, as the freerad
# user): start_radius writes it to the simulation's work folder. The same
# text is the in-process module `authdb`.
AUTHDB_PROGRAM = '''#!/usr/bin/env python3
"""The authentication database (contract: contracts/authdb.py).

Accounts with attributes and ordered access rules, in one JSON file read at
run time: decide() re-reads the file when it changed, so an edit applies at
the next login without restarting anything. Pure Python (no Tk, no
Mininet).

FreeRADIUS calls this file at every login (rlm_exec, see
runtime/security.py):

    authdb.py radius-authorize DB VLANS_JSON    (env USER_NAME, CALLED_STATION_ID)
        prints  Cleartext-Password := "..."      exit 0, or exit 1 (refused)
    authdb.py radius-post-auth DB VLANS_JSON
        prints  the Tunnel-* attributes of the decided VLAN
"""
import hashlib
import hmac
import json
import os
import re
import sys

OPERATORS = ('==', '!=', '>', '>=', '<', '<=', 'in', 'not_in', 'contains',
             'matches')
DEFAULT_PATH = 'auth/auth.json'          # relative to src/top/data/
DATA_DIR = os.path.normpath(os.path.join(os.path.dirname(
    os.path.abspath(__file__)), '..', 'data'))


def _empty():
    return {'version': 1, 'accounts': [], 'rules': [],
            'default': {'allow': False}}


def hash_password(password, salt=None, rounds=100000):
    """pbkdf2_sha256$rounds$salt$hex. Only for PSK-free logins: MSCHAPv2
    (PEAP) needs the clear password, so EAP accounts keep it in clear."""
    salt = salt or os.urandom(8).hex()
    dk = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(),
                             rounds)
    return 'pbkdf2_sha256$%d$%s$%s' % (rounds, salt, dk.hex())


def _check(stored, given):
    if stored is None or given is None:
        return False
    if stored.startswith('pbkdf2_sha256$'):
        try:
            _, rounds, salt, want = stored.split('$')
            dk = hashlib.pbkdf2_hmac('sha256', given.encode(), salt.encode(),
                                     int(rounds)).hex()
        except ValueError:
            return False
        return hmac.compare_digest(dk, want)
    return hmac.compare_digest(str(stored), str(given))


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def condition_holds(cond, attrs):
    """[attribute, op, value]; a missing attribute is false."""
    try:
        attr, op, value = cond
    except (TypeError, ValueError):
        return False
    if attr not in attrs or op not in OPERATORS:
        return False
    a = attrs[attr]
    if op in ('==', '!='):
        same = a == value or (_num(a) is not None and _num(a) == _num(value))
        return same if op == '==' else not same
    if op in ('>', '>=', '<', '<='):
        x, y = _num(a), _num(value)
        if x is None or y is None:
            return False
        return {'>': x > y, '>=': x >= y, '<': x < y, '<=': x <= y}[op]
    if op in ('in', 'not_in'):
        vals = value if isinstance(value, (list, tuple)) else [value]
        found = a in vals or str(a) in [str(v) for v in vals]
        return found if op == 'in' else not found
    if op == 'contains':
        return str(value) in a if isinstance(a, str) else \\
            (value in a if isinstance(a, (list, tuple)) else False)
    try:                                         # matches
        return re.search(str(value), str(a)) is not None
    except re.error:
        return False


def rule_matches(rule, attrs, ssid):
    ssids = rule.get('ssids') or []
    if ssids and ssid not in ssids:
        return False
    if not all(condition_holds(c, attrs) for c in rule.get('when') or []):
        return False
    group = rule.get('any') or []
    return not group or any(condition_holds(c, attrs) for c in group)


class JsonAuthDB(object):
    def __init__(self, path):
        self.path = path
        self.data = _empty()
        self._mtime = None
        self.load()

    # -- storage
    def load(self):
        try:
            st = os.stat(self.path)
            with open(self.path) as fh:
                d = json.load(fh)
        except FileNotFoundError:
            self.data, self._mtime = _empty(), None
            return
        self.data = dict(_empty(), **d)
        self._mtime = (st.st_mtime_ns, st.st_size)

    def _fresh(self):
        try:
            st = os.stat(self.path)
            now = (st.st_mtime_ns, st.st_size)
        except FileNotFoundError:
            now = None
        if now != self._mtime:
            self.load()

    def save(self):
        d = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(d, exist_ok=True)
        tmp = self.path + '.tmp'
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as fh:
            json.dump(self.data, fh, indent=2)
            fh.write('\\n')
        os.replace(tmp, self.path)
        st = os.stat(self.path)
        self._mtime = (st.st_mtime_ns, st.st_size)

    # -- accounts
    def accounts(self):
        return self.data['accounts']

    def _account(self, identity):
        for a in self.data['accounts']:
            if a.get('identity') == identity:
                return a
        return None

    def add_account(self, identity, password, attributes=None):
        if not identity:
            raise ValueError('an account needs an identity')
        self.remove_account(identity)
        self.data['accounts'].append({'identity': identity,
                                      'password': password,
                                      'attributes': dict(attributes or {})})

    def update_account(self, identity, **changes):
        a = self._account(identity)
        if a is None:
            raise KeyError(identity)
        a.update(changes)

    def remove_account(self, identity):
        self.data['accounts'] = [a for a in self.data['accounts']
                                 if a.get('identity') != identity]

    # -- rules
    def rules(self):
        return self.data['rules']

    def set_rules(self, rules):
        self.data['rules'] = [dict(r) for r in rules]

    # -- decisions (read at every login)
    def check_password(self, identity, password):
        self._fresh()
        a = self._account(identity)
        return bool(a) and _check(a.get('password'), password)

    def decide(self, identity, ssid, password=None):
        self._fresh()
        a = self._account(identity)
        if a is None:
            return {'allow': False, 'vlan': None, 'rule': None,
                    'reason': 'unknown identity %s' % identity}
        if password is not None and not _check(a.get('password'), password):
            return {'allow': False, 'vlan': None, 'rule': None,
                    'reason': 'wrong password'}
        attrs = a.get('attributes') or {}
        for r in self.data.get('rules') or []:
            if rule_matches(r, attrs, ssid):
                allow = bool(r.get('allow', True))
                return {'allow': allow,
                        'vlan': r.get('vlan') if allow else None,
                        'rule': r.get('name'),
                        'reason': 'rule %s %s' % (
                            r.get('name'), 'allows' if allow else 'refuses')}
        dflt = self.data.get('default') or {}
        allow = bool(dflt.get('allow', False))
        return {'allow': allow, 'vlan': dflt.get('vlan') if allow else None,
                'rule': None, 'reason': 'default policy'}


def resolve(path=None):
    path = path or DEFAULT_PATH
    return os.path.normpath(path if os.path.isabs(path) else
                            os.path.join(DATA_DIR, path))


def open_db(path=None):
    """Open (or create empty) the database; path relative to src/top/data/
    unless absolute."""
    return JsonAuthDB(resolve(path))


# ------------------------------------------------------ FreeRADIUS exec ----
def _ssid_of(called_station_id):
    """Called-Station-Id is 'aa-bb-cc-dd-ee-ff:SSID'."""
    s = (called_station_id or '').strip('"')
    return s.split(':', 1)[1] if ':' in s else ''


def _radius_quote(s):
    return '"%s"' % str(s).replace('\\\\', '\\\\\\\\').replace('"', '\\\\"')


def radius_main(argv):
    if len(argv) != 3 or argv[0] not in ('radius-authorize',
                                         'radius-post-auth'):
        sys.stderr.write(__doc__)
        return 2
    cmd, db_path, vlans_path = argv
    ident = os.environ.get('USER_NAME', '').strip('"')
    ssid = _ssid_of(os.environ.get('CALLED_STATION_ID'))
    d = JsonAuthDB(db_path).decide(ident, ssid)
    if not d['allow']:
        sys.stderr.write('authdb: %s refused on %s: %s\\n'
                         % (ident, ssid, d['reason']))
        return 1
    if cmd == 'radius-authorize':
        a = JsonAuthDB(db_path)._account(ident)
        print('Cleartext-Password := %s' % _radius_quote(a['password']))
        return 0
    try:
        with open(vlans_path) as fh:
            ids = dict((v['name'], int(v['id'])) for v in json.load(fh))
    except (OSError, ValueError, KeyError):
        ids = {}
    if d['vlan'] in ids:
        print('Tunnel-Type := VLAN, Tunnel-Medium-Type := IEEE-802, '
              'Tunnel-Private-Group-Id := "%d"' % ids[d['vlan']])
    return 0


if __name__ == '__main__':
    sys.exit(radius_main(sys.argv[1:]))
'''
authdb = types.ModuleType('authdb')
authdb.__file__ = __file__
exec(compile(AUTHDB_PROGRAM, 'authdb.py', 'exec'), authdb.__dict__)
open_db = authdb.open_db


# ==========================================================================
# start-up connectivity checks 
# ==========================================================================
# Bounded, read-only startup diagnostics; construction stays in custom_edit.


NODE_GROUPS = ('stations', 'cars', 'hosts', 'accessPoints', 'switches')
PING_WORKERS = 16  # parallel probes: each waits up to ~1.2 s when it fails
CONTROLLER_SETTLE = 10  # seconds a bridge may take to reach its controller
WIFI_SETTLE = 20  # seconds stations may take to associate and get a DHCP lease
WIFI_SETTLE_ENTERPRISE = 60  # the same with WPA2/3-Enterprise (RADIUS login)
ASSOC_SYNC_S = 2  # how often the viewer reads associations from the radios
LOCAL_HOLD_S = 10  # a dragged device keeps its place until the simulator reports it


def _manual_entry(e):
    """A saved station with auto-connect off (Connect only when told)."""
    return bool(((e.get('x') or {}).get('credentials') or {}).get('manual'))


def connected_bssid(output):
    match = re.match(r'Connected to ((?:[0-9a-f]{2}:){5}[0-9a-f]{2})\b',
                     output.strip(), re.IGNORECASE)
    return match[1].lower() if match else None


def run_command(argv, timeout, node=None):
    # Keep probes off the node's interactive CLI shell.
    launch = node.popen if node is not None else subprocess.Popen
    with launch(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise TimeoutError('command timed out: %s' % ' '.join(argv)) from None
        output = out.decode(errors='replace')
        if proc.returncode:
            detail = err.decode(errors='replace').strip() or output.strip()
            raise RuntimeError(detail or 'command failed: %s' % ' '.join(argv))
        return output


def parse_options(data, enabled=None):
    raw = data.get('connectivity', {})
    if not isinstance(raw, dict):
        raise ValueError('connectivity must be an object')
    result = dict(enabled=True, timeout=20, command_timeout=2, max_pairs=64)
    if set(raw) - set(result):
        raise ValueError('unknown connectivity option')
    result.update(raw)
    if enabled is not None:
        result['enabled'] = enabled
    if not isinstance(result['enabled'], bool):
        raise ValueError('connectivity.enabled must be boolean')
    for key in ('timeout', 'command_timeout'):
        value = result[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= 120:
            raise ValueError('%s must be a finite number in (0, 120]' % key)
    if type(result['max_pairs']) is not int or not 0 < result['max_pairs'] <= 4096:
        raise ValueError('max_pairs must be an integer in [1, 4096]')
    for group in NODE_GROUPS:
        for entry in data.get(group, []):
            address = entry.get('params', {}).get('ip')
            if address:
                parsed = ipaddress.ip_interface(address)
                if parsed.version != 4:
                    raise ValueError('startup connectivity supports IPv4 addresses only')
    return result


def components(graph):
    remaining, groups = set(graph), []
    while remaining:
        todo, found = [min(remaining)], set()
        while todo:
            name = todo.pop()
            if name in found:
                continue
            found.add(name)
            todo.extend(graph[name] - found)
        remaining -= found
        groups.append(sorted(found))
    return groups


class Validator:
    def __init__(self, net, data, options, emit=print):
        self.net, self.data, self.options, self.emit = net, data, options, emit
        self.results = []
        self.unsettled = {}      # station -> 'association' / 'IPv4' (settle)
        self.deadline = time.monotonic() + options['timeout']

    def report(self, status, check, explanation):
        self.results.append((status, check, explanation))
        self.emit('[%s] %s: %s' % (status, check, explanation))

    def command(self, argv, node=None):
        timeout = min(self.options['command_timeout'], self.deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError('startup validation budget exhausted; rerun checks in CLI')
        return run_command(argv, timeout, node)

    def settle(self, limit=None):
        """Wait until every Wi-Fi station is associated and, without a
        static IP, has an IPv4 address (wpa_supplicant and DHCP finish a few
        seconds after the build), so the checks below do not fail early."""
        wifi = set(l['node1'] for l in self.data.get('links', [])
                   if l.get('type') == 'wifi')
        dhcp = dhcp_station_names(self.data)
        waiting = {}
        for group in ('stations', 'cars'):
            for e in self.data.get(group, []):
                if _manual_entry(e):         # joins only when told
                    continue
                if e['name'] not in wifi and \
                        station_ssid(self.data, e)[0] is None:
                    continue
                try:
                    node = self.net.get(e['name'])
                except Exception:
                    node = None
                if node is not None:
                    waiting[e['name']] = (node, e['name'] in dhcp)
        if limit is None:
            # WPA2/3-Enterprise logs in through RADIUS before DHCP can start:
            # 20 s was too short for 8 such stations (all got leases later).
            # The wait ends as soon as every station is ready.
            enterprise = any(s.get('security') in ENTERPRISE
                             for ap in self.data.get('accessPoints', [])
                             for s in (ap.get('x') or {}).get('ssids') or [])
            limit = WIFI_SETTLE_ENTERPRISE if enterprise else WIFI_SETTLE
        try:
            # every BSSID, extra SSIDs included: enforce_range ignores those
            # too, so without them a station with no AP in range was never
            # seen as such and the wait ran to its limit
            all_aps = set(mac for ap in getattr(self.net, 'aps', None) or []
                          for mac in ap_bssids(ap))
        except Exception:                  # a network without APs (tests)
            all_aps = set()
        start = time.monotonic()
        total = len(waiting)
        stage = dict((n, 'association') for n in waiting)  # what it waits for
        while waiting and time.monotonic() - start < limit:
            startup_progress(0.84 + 0.1 * (total - len(waiting)) / max(total, 1),
                             'Waiting for Wi-Fi and DHCP: %d of %d stations '
                             'ready' % (total - len(waiting), total))
            try:
                enforce_range(self.net)
            except Exception:
                pass
            for name, (node, dhcp) in list(waiting.items()):
                radios = list(getattr(node, 'wintfs', {}).values())
                if radios and all_aps and all(
                        getattr(i, 'wim_ignored', None) == all_aps
                        for i in radios):
                    del waiting[name]          # no AP in range: nothing to wait
                    continue
                try:
                    up = any(connected_bssid(run_command(
                        ['iw', 'dev', i.name, 'link'], 2, node))
                        for i in getattr(node, 'wintfs', {}).values())
                    stage[name] = 'association' if not up else 'IPv4'
                    if up and dhcp:
                        up = any(a.get('family') == 'inet' and
                                 a.get('scope') != 'host'
                                 for i in json.loads(run_command(
                                     ['ip', '-j', 'address', 'show'], 2, node))
                                 for a in i.get('addr_info', []))
                except Exception:
                    up = False
                if up:
                    del waiting[name]
                    if dhcp:             # pingall / snapshot read the cache
                        for i in getattr(node, 'wintfs', {}).values():
                            try:
                                i.updateIP()
                            except Exception:
                                pass
            if waiting:
                time.sleep(0.5)
        try:
            sync_associations(self.net)
        except Exception:
            pass
        took = time.monotonic() - start
        self.unsettled = dict((n, stage.get(n, 'association'))
                              for n in waiting)
        if took >= 1:
            parts = []
            for what, label in (('association', 'not associated'),
                                ('IPv4', 'associated, no DHCP address')):
                names = sorted(n for n, s in self.unsettled.items()
                               if s == what)
                if names:
                    parts.append('%s: %s' % (label, ', '.join(names)))
            self.emit('*** startup: waited %.0f s for Wi-Fi association and '
                      'DHCP%s' % (took, ' (%s)' % '; '.join(parts)
                                  if parts else ''))
        self.deadline = time.monotonic() + self.options['timeout']

    def run(self):
        self.settle()
        dhcp = dhcp_station_names(self.data)
        entries = {e['name']: e for g in NODE_GROUPS for e in self.data.get(g, [])}
        nodes = {}
        graph = {name: set() for name in entries}
        addresses = {}
        all_addresses = {}       # name -> [ip_interface] (routers have many)
        incomplete_graph = False

        def target_address(dst, src):
            """dst's address on src's subnet when it has one (a router's
            gateway address for that VLAN, what one pings by hand; its WAN
            address is often closed to ICMP), else its probe address."""
            for mine in all_addresses.get(src, ()):
                for theirs in all_addresses.get(dst, ()):
                    if theirs.ip in mine.network:
                        return str(theirs.ip)
            return addresses[dst]

        for name, entry in entries.items():
            try:
                node = nodes[name] = self.net.get(name)
                live = json.loads(self.command(['ip', '-j', 'address', 'show'], node))
                interfaces = {i['ifname']: i for i in live}
                expected = [i.name for i in node.intfList() if i.name != 'lo']
                expected += [i.name for i in getattr(node, 'wintfs', {}).values()]
                missing = sorted(set(expected) - set(interfaces))
                self.report('FAIL' if missing or not expected else 'PASS', name + ' interfaces',
                            'missing interfaces: %s; check node/link initialization' % (missing or 'all')
                            if missing or not expected else 'declared runtime interfaces exist')
                configured = entry.get('params', {}).get('ip')
                actual = [a for i in live for a in i.get('addr_info', []) if a.get('family') == 'inet' and a.get('scope') != 'host']
                ok = False
                if configured:
                    wanted = ipaddress.ip_interface(configured)
                    ok = any(a['local'] == str(wanted.ip) and a['prefixlen'] == wanted.network.prefixlen for a in actual)
                    self.report('PASS' if ok else 'FAIL', name + ' static IP',
                                str(wanted) if ok else 'expected %s; check params.ip and interface configuration' % wanted)
                if not actual and name in [e['name'] for g in ('hosts', 'stations', 'cars') for e in self.data.get(g, [])]:
                    if configured:
                        why = 'no endpoint IPv4 address; check params.ip'
                    elif name in dhcp:
                        why = ('no DHCP lease%s' % (
                            ' (not associated: see the association check)'
                            if self.unsettled.get(name) == 'association' else
                            '; check the DHCP server, the SSID VLAN and the '
                            'path to its interface'))
                    else:
                        why = 'no IPv4 address: set params.ip or a DHCP server'
                    self.report('FAIL', name + ' IPv4', why)
                if actual:
                    # Probe the configured address when it is present; a node
                    # can also carry VLAN or management addresses.
                    addresses[name] = str(wanted.ip) if configured and ok \
                        else actual[0]['local']
                    all_addresses[name] = [ipaddress.ip_interface(
                        '%s/%s' % (a['local'], a['prefixlen'])) for a in actual]
            except Exception as exc:
                incomplete_graph = True
                self.report('UNKNOWN', name + ' interfaces/IP', str(exc))
        runtime_pairs = set()
        for link in self.net.links:
            try:
                pair = frozenset((link.intf1.node.name, link.intf2.node.name))
            except AttributeError:
                # Wireless bookkeeping entries can hold a string instead of an Intf.
                continue
            runtime_pairs.add(pair)
        for link in self.data.get('links', []):
            if link.get('type') != 'wired':
                continue
            a, b = link['node1'], link['node2']
            ok = frozenset((a, b)) in runtime_pairs
            self.report('PASS' if ok else 'FAIL', '%s--%s wired link' % (a, b),
                        'runtime link exists' if ok else 'declared cable missing; check builder errors')
            if ok and a in graph and b in graph:
                graph[a].add(b)
                graph[b].add(a)
        ap_by_bssid = {}
        for ap in self.data.get('accessPoints', []):
            name = ap['name']
            radios = list(getattr(nodes.get(name), 'wintfs', {}).values())
            for radio in radios:
                mac = getattr(radio, 'mac', None)
                if isinstance(mac, str):
                    ap_by_bssid[mac.lower()] = name
            # the AP's 2nd, 3rd... SSID answers from its own BSSID
            base = getattr(radios[0], 'mac', None) if radios else None
            for k, s in enumerate(((ap.get('x') or {}).get('ssids') or [])[1:],
                                  1):
                mac = s.get('bssid') or (bss_mac(base, k)
                                         if isinstance(base, str) else None)
                if mac:
                    ap_by_bssid[mac.lower()] = name
        # AP readiness before association: an AP whose hostapd failed (e.g.
        # "Failed to set beacon parameters") still has its interfaces.
        for ap in self.data.get('accessPoints', []):
            name = ap['name']
            radios = list(getattr(nodes.get(name), 'wintfs', {}).values())
            if not radios:
                continue
            ssids = (ap.get('x') or {}).get('ssids') or []
            names = bss_names(radios[0].name, ssids) if ssids else \
                [r.name for r in radios]
            try:
                try:
                    text = self.command(['hostapd_cli', '-i', names[0],
                                         'status'], nodes[name])
                except RuntimeError:
                    text = ''           # no control socket: hostapd is down
                states = hostapd_bss_states(text, names)
                for bss, st in states.items():
                    if st == 'ENABLED':     # e.g. NetworkManager took it over
                        try:
                            t = iw_type(self.command(['iw', 'dev', bss,
                                                      'info'], nodes[name]))
                        except RuntimeError:
                            t = ''
                        if t and t != 'AP':
                            states[bss] = ('type %s (not an access point: '
                                           'NetworkManager or another '
                                           'program changed it)' % t)
                bad = ['%s %s' % (b, s or 'not running in hostapd')
                       for b, s in states.items() if s != 'ENABLED']
                self.report('FAIL' if bad else 'PASS', name + ' AP readiness',
                            'not serving: %s; check hostapd output for this '
                            'AP (channel, mode, driver)' % ', '.join(bad)
                            if bad else 'hostapd ENABLED on %s'
                            % ', '.join(names))
            except Exception as exc:
                self.report('UNKNOWN', name + ' AP readiness', str(exc))
        disconnected = set()
        unassociated = set()
        links = self.data.get('links', [])
        alternate_paths = set().union(*runtime_pairs)
        alternate_paths.update(name for link in links
                               if link.get('type') not in ('wired', 'wifi')
                               for name in link.get('nodes', []))
        for group in ('stations', 'cars'):
            for entry in self.data.get(group, []):
                name = entry['name']
                if _manual_entry(entry):
                    self.report('SKIP', name + ' association',
                                'auto-connect off: joins only when told')
                    continue
                try:
                    intfs = list(getattr(nodes[name], 'wintfs', {}).values())
                    outputs = [self.command(['iw', 'dev', intf.name, 'link'], nodes[name])
                               for intf in intfs]
                    bssids = {mac for output in outputs if (mac := connected_bssid(output))}
                    if not bssids:
                        unassociated.add(name)
                    peers = {ap_by_bssid[mac] for mac in bssids if mac in ap_by_bssid}
                    expected = {l['node2'] for l in links if l.get('type') == 'wifi' and l['node1'] == name}
                    if (expected and name not in alternate_paths and outputs
                            and all(output.strip() == 'Not connected.' for output in outputs)):
                        disconnected.add(name)
                    ok = bool(peers) and expected <= peers
                    self.report('PASS' if ok else 'FAIL', name + ' association',
                                'associated with %s' % sorted(peers) if ok else
                                'expected %s, observed %s (BSSIDs %s); check range and SSID/security'
                                % (sorted(expected) or 'an AP', sorted(peers), sorted(bssids)))
                    for ap in peers:
                        graph[name].add(ap)
                        graph[ap].add(name)
                except Exception as exc:
                    incomplete_graph = True
                    self.report('UNKNOWN', name + ' association', str(exc))

        # Gateway reachability, apart from association and IPv4: a station
        # can show WPA COMPLETED and an address yet get no ARP reply.
        def gateway(name):
            check = name + ' gateway'
            if name not in nodes or name not in addresses:
                return ('UNKNOWN', check, 'skipped: no IPv4 address')
            if name in unassociated:
                return ('UNKNOWN', check, 'skipped: not associated')
            try:
                routes = json.loads(self.command(
                    ['ip', '-4', '-j', 'route', 'show', 'default'],
                    nodes[name]) or '[]')
                gw = next((r['gateway'] for r in routes
                           if r.get('gateway')), None)
                if not gw:
                    return ('FAIL' if name in dhcp else 'SKIP', check,
                            'no default route%s; destinations outside the '
                            'subnet are unreachable' % (
                                ' (the DHCP lease gave no router)'
                                if name in dhcp else ''))
                try:
                    self.command(['ping', '-n', '-c', '2', '-i', '0.3',
                                  '-W', '1', gw], nodes[name])
                    return ('PASS', check, '%s replied' % gw)
                except RuntimeError:
                    try:
                        neigh = json.loads(self.command(
                            ['ip', '-j', 'neigh', 'show', gw], nodes[name])
                            or '[]')
                        arp = ','.join(s for n in neigh
                                       for s in n.get('state', [])) or 'none'
                    except Exception:
                        arp = 'unknown'
                    if arp in ('REACHABLE', 'STALE', 'DELAY', 'PROBE',
                               'PERMANENT'):
                        hint = ('the layer-2 path works (ARP resolved): the '
                                'gateway drops or does not answer ICMP; '
                                'check its firewall rules')
                    else:
                        hint = ('check the AP SSID port VLAN, switch trunks '
                                'and the router interface')
                    return ('FAIL', check, '%s did not reply; ARP entry: '
                            '%s; %s' % (gw, arp, hint))
            except Exception as exc:
                return ('UNKNOWN', check, str(exc))

        endpoints_ip = [e['name'] for g in ('stations', 'cars', 'hosts')
                        for e in self.data.get(g, [])]
        if endpoints_ip:
            with ThreadPoolExecutor(max_workers=min(
                    PING_WORKERS, len(endpoints_ip))) as pool:
                for result in pool.map(gateway, endpoints_ip):
                    self.report(*result)
        if any(l.get('type') not in ('wired', 'wifi') for l in self.data.get('links', [])):
            incomplete_graph = True
            self.report('UNKNOWN', 'graph coverage', 'mesh/ad-hoc connectivity requires separate radio checks')
        groups = components(graph)
        self.report('UNKNOWN' if incomplete_graph else 'FAIL' if len(groups) > 1 else 'PASS', 'components',
                    '%s; disconnected groups require explicitly defined links or routing' % groups if len(groups) > 1 else str(groups))
        endpoints = [e['name'] for g in ('stations', 'cars', 'hosts') for e in self.data.get(g, [])]
        pairs = []
        for a, b in itertools.permutations(endpoints, 2):
            offline = disconnected.intersection((a, b))
            if offline:
                self.report('UNKNOWN', a + ' -> ' + b, 'ping skipped; no Wi-Fi association for '
                            + ', '.join(sorted(offline)))
            else:
                pairs.append((a, b))
        # devices with several addresses route between their subnets; the
        # policy (DMZ block, firewall rules) of these decides what a ping
        # that fails was meant to do
        routers = dict((n, v) for n, v in all_addresses.items() if len(v) > 1)

        def blocked_by_policy(a, dst):
            if a not in addresses:
                return None
            try:
                return policy_verdict(self.data, addresses, addresses[a], dst,
                                      routers)
            except Exception:
                return None

        def ping_once(a, dst, count):
            # Any reply passes: one lost frame on the simulated air does not
            # fail a pair. (No -w: with -c and -w, ping exits 1 when fewer
            # than -c replies arrive.)
            try:
                out = self.command(['ping', '-n', '-c', str(count), '-i', '0.2',
                                    '-W', '1', dst], nodes[a])
            except RuntimeError as exc:
                return False, str(exc)
            m = re.search(r'(\d+) (?:packets )?received', out)
            return bool(m and int(m.group(1)) > 0), out.strip()

        def probe(pair):
            a, b = pair
            name = a + ' -> ' + b
            try:
                if a not in nodes:
                    raise ValueError('missing source node')
                if a not in addresses:
                    raise ValueError('source has no IPv4 address')
                if b not in addresses:
                    raise ValueError('destination has no IPv4 address')
                dst = target_address(b, a)
                ok, out = ping_once(a, dst, 2)
                if not ok:
                    # second chance: the first frames of a pair often go to
                    # ARP and to stations that are still settling (16 probes
                    # share the simulated air), which made results flip
                    # between runs; a real outage fails both rounds
                    ok, out = ping_once(a, dst, 3)
                why = blocked_by_policy(a, dst)
                if ok:
                    if why:
                        # the policy says drop, yet a reply came back: the
                        # firewall / DMZ block is not doing its job
                        return ('FAIL', name, 'reply received, but the '
                                'policy should drop it (%s): check the '
                                'firewall rules on the router. ICMP probe: %s'
                                % (why, out))
                    return ('PASS', name, 'ICMP probe: ' + out)
                if why:
                    return ('BLOCKED', name, 'dropped as the policy intends: '
                            + why)
                return ('FAIL', name, 'ping failed; check association, '
                        'IP/subnet, cables and forwarding: ' + out)
            except Exception as exc:
                return ('UNKNOWN', name, str(exc))

        # Probes run in parallel (each in its own process, never through the
        # node's interactive shell), so failing pings no longer use up the
        # time budget the controller and flow-table checks below need.
        # Results are reported in pair order.
        probes = pairs[:self.options['max_pairs']]
        if probes:
            with ThreadPoolExecutor(max_workers=min(PING_WORKERS, len(probes))) as pool:
                for result in pool.map(probe, probes):
                    self.report(*result)
        if len(pairs) > self.options['max_pairs']:
            self.report('UNKNOWN', 'ping coverage', '%d directed pairs omitted by max_pairs' % (len(pairs) - self.options['max_pairs']))
        # Inspect after probes so reactive controllers have had a chance to install flows.
        for group in ('accessPoints', 'switches'):
            for entry in self.data.get(group, []):
                name = entry['name']
                try:
                    refs = self.command(['ovs-vsctl', '--timeout=1', 'get', 'Bridge', name, 'controller'])
                    refs = [r.strip() for r in refs.strip().strip('[]').replace('"', '').split(',') if r.strip()]
                    expected = self.data.get('start', {}).get(name, [])

                    def connection_states():
                        return [self.command(['ovs-vsctl', '--timeout=1', 'get', 'Controller', r, 'is_connected']).strip() for r in refs]
                    states = connection_states()
                    # A controller that came up a moment after the bridge is
                    # retried with backoff: give it a few seconds (within the
                    # budget) before calling it a failure.
                    settle = time.monotonic() + CONTROLLER_SETTLE
                    while expected and states and not all(s == 'true' for s in states) \
                            and time.monotonic() < min(settle, self.deadline - 1):
                        time.sleep(0.5)
                        states = connection_states()
                    if not states and not expected and entry.get('params', {}).get('failMode') == 'standalone':
                        self.report('SKIP', name + ' controller', 'standalone bridge has no controller')
                    else:
                        status = 'PASS' if states and all(s == 'true' for s in states) else 'FAIL' if expected else 'UNKNOWN'
                        self.report(status, name + ' controller',
                                    'connection states %s; expected controllers %s' % (states, expected))
                except Exception as exc:
                    self.report('UNKNOWN', name + ' controller', str(exc))
                try:
                    protocols = entry.get('params', {}).get('protocols')
                    argv = ['ovs-ofctl']
                    if protocols:
                        argv += ['-O', protocols if isinstance(protocols, str) else ','.join(protocols)]
                    out = self.command(argv + ['dump-flows', name])
                    rules = [line for line in out.splitlines() if 'actions=' in line]
                    usable = [r for r in rules if r.split('actions=', 1)[1].strip() not in ('', 'drop')]
                    self.report('PASS' if usable else 'FAIL', name + ' flow table',
                                '%d non-drop rules present; endpoint reachability is reported by ping' % len(usable)
                                if usable else 'no non-drop OpenFlow rules; check controller application and failMode')
                except Exception as exc:
                    self.report('UNKNOWN', name + ' flow table', str(exc))
        if len(endpoints) < 2:
            self.report('UNKNOWN', 'ping coverage', 'fewer than two endpoints')
        counts = {}
        for status, _, _ in self.results:
            counts[status] = counts.get(status, 0) + 1
        order = ('PASS', 'FAIL', 'BLOCKED', 'UNKNOWN', 'SKIP')
        self.emit('*** validation summary: ' + ', '.join(
            '%d %s' % (counts[k], k) for k in order + tuple(
                sorted(set(counts) - set(order))) if counts.get(k)) +
            ('  (BLOCKED = dropped by the firewall / DMZ policy, as '
             'intended)' if counts.get('BLOCKED') else ''))
        return self.results


def validate_network(net, data, enabled=None, emit=print):
    startup_progress(0.84, 'Checking the network (startup validation)')
    options = parse_options(data, enabled)
    if not options['enabled']:
        emit('[SKIP] connectivity: startup validation disabled')
        return []
    return Validator(net, data, options, emit).run()


# ==========================================================================
# simulator API: errors 
# ==========================================================================
# Errors of the simulator API, shared by the server and the client.
#
# Standard library only, so an outside program can copy client.py,
# registry.py and this file without the rest of the simulator.

# JSON-RPC 2.0 standard codes
E_PARSE = -32700
E_INVALID_REQUEST = -32600
E_NO_METHOD = -32601
E_INVALID_PARAMS = -32602
E_INTERNAL = -32603
E_FAILED = -32000                       # the method raised an error


class ApiError(Exception):
    """An error of the simulator API. .code is a JSON-RPC error code
    (E_BAD_KEY, E_NO_DEVICE, E_NOT_SUPPORTED, E_BUSY, or a standard one)."""

    def __init__(self, code, message, data=None):
        Exception.__init__(self, '%s (%s)' % (message, code))
        self.code, self.message, self.data = code, message, data


class BadKey(ApiError):
    def __init__(self, message='wrong key'):
        ApiError.__init__(self, E_BAD_KEY, message)


class NoDevice(ApiError):
    def __init__(self, name, wanted=None):
        ApiError.__init__(self, E_NO_DEVICE, 'no %s called %r' % (
            wanted or 'device', name), {'device': name})


class Busy(ApiError):
    def __init__(self, name):
        ApiError.__init__(self, E_BUSY, '%s is running a command (the Mininet '
                          'CLI or a terminal): retry when it is idle' % name,
                          {'device': name})


class NotSupported(ApiError):
    def __init__(self, message):
        ApiError.__init__(self, E_NOT_SUPPORTED, message)


# ==========================================================================
# simulator API: registry of running simulations 
# ==========================================================================
# Registry of running simulations (contracts/simapi.py, "Discovery").
#
# One JSON file per running simulation in REGISTRY_DIR. It holds what an
# outside module needs to find a simulation (id, name, port, pid...) and a
# SHA-256 of its key, never the key itself. The simulation runs as root; the
# directory and files are world-readable so normal users can list them.


def key_hash(key):
    return hashlib.sha256(key.encode()).hexdigest()


def _dir(directory=None):
    return directory or os.environ.get('WIM_SIM_REGISTRY') or REGISTRY_DIR


def register(info, key, directory=None):
    """Write the registry entry of a running simulation."""
    d = _dir(directory)
    os.makedirs(d, exist_ok=True)
    try:
        os.chmod(d, 0o755)
        os.chmod(os.path.dirname(d), 0o755)
    except OSError:
        pass
    entry = dict(info, key_sha256=key_hash(key))
    path = os.path.join(d, '%s.json' % info['id'])
    tmp = path + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(entry, fh, indent=2)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    return path


def unregister(sim_id, directory=None):
    try:
        os.remove(os.path.join(_dir(directory), '%s.json' % sim_id))
    except OSError:
        pass


def update(sim_id, directory=None, **changes):
    """Change fields of an entry (e.g. the clock) without touching the key hash."""
    path = os.path.join(_dir(directory), '%s.json' % sim_id)
    try:
        with open(path) as fh:
            entry = json.load(fh)
    except (OSError, ValueError):
        return
    entry.update(changes)
    tmp = path + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(entry, fh, indent=2)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:              # alive, owned by root
        return True
    except (OSError, TypeError):
        return False
    return True


def entries(directory=None):
    """Registry entries of running simulations (stale ones skipped)."""
    d = _dir(directory)
    out = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for name in names:
        if not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(d, name)) as fh:
                entry = json.load(fh)
        except (OSError, ValueError):
            continue
        if not _alive(entry.get('pid')):
            try:                         # left by a killed simulation
                os.remove(os.path.join(d, name))
            except OSError:
                pass
            continue
        out.append(entry)
    out.sort(key=lambda e: e.get('started', 0))
    return out


def find(sim_id, directory=None):
    for e in entries(directory):
        if e.get('id') == sim_id:
            return e
    return None


def public(entry):
    """The SimulationInfo fields (no key hash)."""
    return dict((k, entry.get(k)) for k in
                ('id', 'name', 'pid', 'port', 'started', 'topology', 'clock'))


# ==========================================================================
# run time: node lock 
# ==========================================================================
# The one lock every thread takes before running commands on a node's
# shell from outside the Mininet CLI (the API worker, the viewer's bridge
# thread). Mininet's node.cmd() is not thread-safe.

NODE_LOCK = threading.RLock()


# ==========================================================================
# run time: network operations 
# ==========================================================================
# Network operations of the simulator API (D1 task 3).
#
# refresh_network, force_connect / force_disconnect, ban / allow IP lists,
# run_commands, set_channel / set_band. Every change ends with a refresh, as
# the user asked.
#
# Nothing here types into a node's shell except force_connect and the
# re-association after a band change (Mininet-WiFi's setAssociation): every
# other command runs through node.pexec() (mnexec into the node's namespace,
# its own process) or ovs-ofctl in the root namespace, so a busy Mininet CLI
# never mixes output with an API call.
#
# IP lists:
# - OVS APs and switches (root namespace): OpenFlow rules tagged with
#   COOKIE, above any controller rule. Banned = drop, both directions. A
#   non-empty whitelist lets IP traffic from / to its entries through
#   (NORMAL forwarding), DHCP too, and drops other IP; ARP is never touched.
# - Routers, hosts, stations (own namespace): the iptables chain CHAIN,
#   jumped to first from INPUT, OUTPUT and FORWARD, with the same meaning.


COOKIE = '0x57494d'                     # "WIM": our OpenFlow rules
CHAIN = 'WIM-LISTS'
PRIO_BAN, PRIO_DHCP, PRIO_ALLOW, PRIO_DENY = 65000, 64900, 64800, 64700
TRAFFIC_PROGRAMS = ('ping', 'ping6', 'iperf', 'iperf3', 'hping3', 'fping',
                    'arping', 'nping', 'curl', 'wget', 'tcpreplay')
SERVER_FLAGS = ('-s', '--server', '-D', '--daemon')
CHANNELS = {'2.4': (1, 6, 11),                 # set_band picks from these
            '5': (36, 40, 44, 48)}
VALID_CHANNELS = {'2.4': tuple(range(1, 14)),
                  '5': tuple(range(36, 65, 4)) + tuple(range(100, 145, 4)) +
                  tuple(range(149, 166, 4))}
OF_ALL = 'OpenFlow10,OpenFlow11,OpenFlow12,OpenFlow13,OpenFlow14,OpenFlow15'
CONNECT_WAIT_S = 8.0
LIST_KINDS = ('banned', 'allowed')


def band_of_mode(mode):
    """Band Mininet-WiFi derives from an interface mode (frequency.py):
    a, n, ac, ax5 -> 5 GHz; ax, be -> 6 GHz; anything else (g, b, n2...) 2.4."""
    mode = str(mode or 'g')
    if mode in ('a', 'n', 'ac', 'ax5'):
        return '5'
    if mode in ('ax', 'be'):
        return '6'
    return '2.4'


def band_of_channel(channel):
    c = int(channel)
    if 1 <= c <= 14:
        return '2.4'
    if 36 <= c <= 185:
        return '5'
    return None


def freq_ghz(channel):
    c = int(channel)
    if c == 14:
        return 2.484
    if 1 <= c <= 13:
        return round(2.407 + 0.005 * c, 3)
    return round(5.0 + 0.005 * c, 3)


def mode_for_band(mode, band):
    """The mode to give an AP moved to another band."""
    n = 'n' in str(mode or '')
    if band == '5':
        return 'n' if n else 'a'
    return 'n2' if n else 'g'


def norm_ip(ip):
    """'10.0.0.1' or '10.0.0.0/24' as a canonical string (ValueError if not)."""
    net = ipaddress.ip_network(str(ip).strip(), strict=False)
    if net.prefixlen == net.max_prefixlen:
        return str(net.network_address)
    return str(net)


def _proc_table():
    """{pid: (ppid, argv)} of every process (Linux /proc)."""
    table = {}
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        try:
            with open('/proc/%s/stat' % name) as fh:
                stat = fh.read()
            with open('/proc/%s/cmdline' % name, 'rb') as fh:
                argv = [a.decode(errors='replace')
                        for a in fh.read().split(b'\0') if a]
        except OSError:
            continue
        ppid = int(stat.rsplit(')', 1)[1].split()[1])
        table[int(name)] = (ppid, argv)
    return table


# Processes a simulation starts, recognised by their arguments: a hostapd
# file of Mininet-WiFi (mn<pid>_<intf>.apconf), a file in a work folder of
# ours (/tmp/wim-config-*), or a DHCP client on a Mininet interface. The
# system's own wpa_supplicant / NetworkManager never match.
_LEFT_IFACE = re.compile(r'^[\w.]+-(eth|wlan|mp|wifi)\d+(\.\d+)?$')


def leftover_pids(table=None):
    """[pid] of processes earlier simulations left running."""
    out = []
    for pid, (_, argv) in (table if table is not None
                           else _proc_table()).items():
        if not argv or pid == os.getpid():
            continue
        prog = os.path.basename(argv[0])
        if prog == 'busybox' and len(argv) > 1:
            prog = argv[1]
        line = ' '.join(argv)
        if prog == 'hostapd' and re.search(r'mn\d+_\S+\.apconf', line):
            out.append(pid)
        elif prog in ('hostapd', 'wpa_supplicant', 'udhcpc', 'dnsmasq',
                      'freeradius', 'radiusd', 'dhcpd', 'kea-dhcp4',
                      'udhcpd') and '/wim-config-' in line:
            out.append(pid)
        elif prog == 'udhcpc' and any(_LEFT_IFACE.match(a) for a in argv):
            out.append(pid)
    return out


def leftover_interfaces(names=None):
    """Network interfaces of an earlier simulation (h1-eth0, ap1-wlan1...)."""
    if names is None:
        try:
            names = os.listdir('/sys/class/net')
        except OSError:
            return []
    return sorted(n for n in names if _LEFT_IFACE.match(n) or n == 'hwsim0')


def cleanup_leftovers(say=print):
    """Before a simulation starts: stop what earlier ones left behind
    (hostapd holding a radio, wpa_supplicant, DHCP, RADIUS), remove their
    interfaces (mn -c) and work folders. Nothing is touched while another
    simulation is running, or without root."""
    if os.geteuid() != 0 or os.environ.get('WIM_NO_CLEANUP'):
        return []
    others = [e for e in entries() if e.get('pid') != os.getpid()]
    if others:
        say('*** another simulation is running (%s): no clean-up'
            % ', '.join(str(e.get('name') or e.get('id')) for e in others))
        return []
    done = []
    pids = leftover_pids()
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    if pids:
        time.sleep(0.5)
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        done.append('%d process%s' % (len(pids), '' if len(pids) == 1
                                      else 'es'))
    left = leftover_interfaces()
    if left:
        try:
            subprocess.run(['mn', '-c'], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=120)
            done.append('%d interface%s (mn -c)' % (
                len(left), '' if len(left) == 1 else 's'))
        except (OSError, subprocess.SubprocessError) as e:
            say('*** clean-up: mn -c failed (%s)' % e)
    import glob
    import shutil
    olds = glob.glob(os.path.join(tempfile.gettempdir(), 'wim-config-*'))
    for d in olds:
        shutil.rmtree(d, ignore_errors=True)
    if olds:
        done.append('%d old work folder%s' % (len(olds), '' if len(olds) == 1
                                              else 's'))
    if done:
        say('*** cleaned up an earlier simulation: %s' % ', '.join(done))
    return done


class NetOps(object):
    """Mixin of runtime.Runtime: needs self.net, self.node(), self._groups(),
    self._xyz_of(), self.check_idle(), self.walls(), self._entries."""

    NETOPS_API = ('refresh_network', 'force_connect', 'force_disconnect',
                  'set_autoconnect', 'get_autoconnect',
                  'ban_ip', 'unban_ip', 'allow_ip', 'disallow_ip',
                  'get_ip_list', 'run_commands', 'set_channel', 'set_band')
    NETOPS_DIRECT = ('get_ip_list',)

    def _init_netops(self):
        self.ip_lists = {}              # device -> {'banned': [], 'allowed': []}
        self.forced_off = set()         # stations force_disconnect()ed
        self.refresh_hooks = []         # fn() -> [names stopped] (routines)
        self.refresh_done_hooks = []    # fn() after a refresh (resume)
        self.last_refresh = None
        for fw in self.data.get('firewalls') or []:
            name = fw.get('node') if isinstance(fw, dict) else None
            if name:
                self._lists(name).update(
                    banned=self._norm_all(fw.get('banned')),
                    allowed=self._norm_all(fw.get('allowed')))
        for name, entry in self._entries.items():
            fw = (entry.get('x') or {}).get('firewall') or {}
            if fw.get('banned') or fw.get('allowed'):
                self._lists(name).update(
                    banned=self._norm_all(fw.get('banned')),
                    allowed=self._norm_all(fw.get('allowed')))

    # ------------------------------------------------- system access ----
    # Small seams so the unit tests can replace the system.
    def _pexec(self, node, argv, timeout=30, cwd=None):
        """(out, err, code) of argv run in the node's namespace, without its
        shell. Root-namespace nodes (OVS) run it in the root namespace."""
        popen = node.popen(argv, stdin=subprocess.DEVNULL, cwd=cwd)
        try:
            out, err = popen.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            popen.kill()
            out, err = popen.communicate()
            return (_text(out), _text(err) + '\n[timed out after %ss]' % timeout,
                    -9)
        return _text(out), _text(err), popen.returncode

    def _run(self, argv, timeout=15):
        """(out, err, code) of argv in the root namespace."""
        try:
            p = subprocess.run(argv, capture_output=True, text=True,
                               timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            return '', str(e), -1
        return p.stdout, p.stderr, p.returncode

    def _processes(self):
        return _proc_table()

    def _kill(self, pid, sig=signal.SIGTERM):
        try:
            os.kill(pid, sig)
            return True
        except OSError:
            return False

    @staticmethod
    def _sleep(s):
        time.sleep(s)

    # ---------------------------------------------------------- helpers ----
    def _lists(self, device):
        return self.ip_lists.setdefault(device, {'banned': [], 'allowed': []})

    @staticmethod
    def _norm_all(ips):
        out = []
        for ip in ips or []:
            try:
                n = norm_ip(ip)
            except ValueError:
                continue
            if n not in out:
                out.append(n)
        return out

    @staticmethod
    def _wintf(node, ssid=None):
        wintfs = list((getattr(node, 'wintfs', None) or {}).values())
        if not wintfs:
            return None
        if ssid is None:
            return wintfs[0]
        for w in wintfs:
            if str(getattr(w, 'ssid', '')) == str(ssid):
                return w
        return None

    @staticmethod
    def _assoc_intf(intf):
        a = getattr(intf, 'associatedTo', None)
        return None if isinstance(a, str) else a

    @staticmethod
    def _is_ovs(node):
        return 'ovs' in type(node).__name__.lower() or \
            hasattr(node, 'vsctl')

    def _in_namespace(self, node):
        return bool(getattr(node, 'inNamespace', True)) and \
            not self._is_ovs(node)

    def _distance(self, a, b):
        pa, pb = self._xyz_of(a), self._xyz_of(b)
        if pa is None or pb is None:
            return None
        return sum((pa[i] - pb[i]) ** 2 for i in range(3)) ** 0.5

    def _wpa_socket(self, intf):
        return os.path.exists('/var/run/wpa_supplicant/%s' % intf.name)

    def _wpa_state(self, sta, intf):
        """wpa_supplicant's wpa_state for the interface ('' if unknown)."""
        try:
            out = _wpa_cli(sta, intf.name, 'status')
        except Exception:
            return ''
        for line in out.splitlines():
            k, _, v = line.partition('=')
            if k.strip() == 'wpa_state':
                return v.strip()
        return ''

    # ---------------------------------------------------------- refresh ----
    def refresh_network(self):
        """Stop ongoing traffic (ping / iperf ... running in any node, iperf
        servers kept; routines paused), re-apply the IP lists, re-check every
        association and fix the impossible ones (a station associated with
        an AP out of its range is disconnected, as Mininet-WiFi does when it
        moves). {"stopped": [...], "problems": [{"device", "problem"}],
        "fixed": [{"device", "action"}]}."""
        return self._refresh(reapply=True)

    def _refresh(self, reapply=True):
        stopped = self._stop_traffic()
        for hook in list(self.refresh_hooks):
            try:
                stopped += ['routine:%s' % n for n in hook() or []]
            except Exception as e:
                stopped.append('routine hook failed: %s' % e)
        problems, fixed = [], []
        for device in sorted(self.ip_lists) if reapply else ():
            try:
                self._apply_lists(device)
            except ApiError as e:
                problems.append({'device': device, 'problem': e.message})
        groups = self._groups()
        aps = groups['ap']
        for sta in groups['station']:
            self._check_station(sta, aps, problems, fixed)
        self._check_ips(groups, problems)
        for ap in aps:
            for w in (getattr(ap, 'wintfs', None) or {}).values():
                ch = getattr(w, 'channel', None)
                try:
                    band = band_of_channel(ch)
                except (TypeError, ValueError):
                    band = None
                mband = band_of_mode(getattr(w, 'mode', 'g'))
                if band is not None and band != mband:
                    problems.append({'device': ap.name, 'problem':
                                     'channel %s (%s GHz) does not match mode '
                                     '%s (%s GHz)' % (ch, band, w.mode, mband)})
        for hook in list(self.refresh_done_hooks):
            try:
                hook()
            except Exception as e:
                problems.append({'device': '-', 'problem':
                                 'resume after refresh failed: %s' % e})
        self.last_refresh = {'stopped': stopped, 'problems': problems,
                             'fixed': fixed, 'time': time.time()}
        return {'stopped': stopped, 'problems': problems, 'fixed': fixed}

    def _stop_traffic(self):
        """Kill traffic programs started from a node's shell (CLI commands,
        xterms, & jobs). Returns "node:program(pid)" for each."""
        stopped = []
        for proc in list(getattr(self, '_spawned', [])):   # API's iperf servers
            try:
                proc.kill()
                stopped.append('api:iperf3(%s)' % getattr(proc, 'pid', '?'))
            except Exception:
                pass
        table = self._processes()
        children = {}
        for pid, (ppid, _) in table.items():
            children.setdefault(ppid, []).append(pid)
        seen = set()
        for nodes in self._groups().values():
            for node in nodes:
                root = getattr(node, 'pid', None)
                if not root or root in seen:
                    continue
                seen.add(root)
                todo = list(children.get(root, []))
                while todo:
                    pid = todo.pop()
                    todo += children.get(pid, [])
                    argv = table.get(pid, (0, []))[1]
                    if not argv:
                        continue
                    prog = os.path.basename(argv[0])
                    if prog not in TRAFFIC_PROGRAMS:
                        continue
                    if prog.startswith('iperf') and \
                            any(a in SERVER_FLAGS for a in argv[1:]):
                        continue
                    if self._kill(pid):
                        stopped.append('%s:%s(%d)' % (node.name, prog, pid))
        return stopped

    def _check_station(self, sta, aps, problems, fixed):
        p = self._xyz_of(sta)
        if p is not None:
            for w in self.walls() or []:
                if wall_contains_point(w, p):
                    problems.append({'device': sta.name, 'problem':
                                     'inside wall %s' % w.get('name')})
        for intf in (getattr(sta, 'wintfs', None) or {}).values():
            ap_intf = self._assoc_intf(intf)
            if ap_intf is not None:
                ap = getattr(ap_intf, 'node', None)
                d = self._distance(sta, ap) if ap is not None else None
                rng = float(getattr(ap_intf, 'range', 0) or 0)
                if d is not None and rng and d > rng:
                    problems.append({'device': sta.name, 'problem':
                                     'associated with %s at %.1f m, beyond '
                                     'its %g m range' % (ap.name, d, rng)})
                    self._disconnect_intf(sta, intf, ap_intf)
                    fixed.append({'device': sta.name,
                                  'action': 'disconnected from %s' % ap.name})
                continue
            if sta.name in self.forced_off:
                continue
            ssid = getattr(intf, 'ssid', None)
            for ap in aps:
                ap_intf = self._wintf(ap)
                if ap_intf is None or (ssid and str(ap_intf.ssid) != str(ssid)):
                    continue
                d = self._distance(sta, ap)
                rng = float(getattr(ap_intf, 'range', 0) or 0)
                if d is not None and rng and d <= rng:
                    problems.append({'device': sta.name, 'problem':
                                     'not connected although %s is in range '
                                     '(%.1f m)' % (ap.name, d)})
                    break

    def _check_ips(self, groups, problems):
        owners = {}
        for kind in ('station', 'host', 'router'):
            for node in groups[kind]:
                for intf in self._intfs(node):
                    ip = getattr(intf, 'ip', None)
                    if ip and str(intf.name) != 'lo':
                        owners.setdefault(str(ip), set()).add(node.name)
        for ip, names in sorted(owners.items()):
            if len(names) > 1:
                for n in sorted(names):
                    problems.append({'device': n, 'problem':
                                     'IP %s is also used by %s' % (
                                         ip, ', '.join(sorted(names - {n})))})

    # --------------------------------------------------- associations ----
    def _disconnect_intf(self, sta, intf, ap_intf, stay=False):
        if stay and self._wpa_socket(intf):  # stop wpa_supplicant retrying
            self._pexec(sta, ['wpa_cli', '-i', intf.name, 'disconnect'])
        self._pexec(sta, ['iw', 'dev', intf.name, 'disconnect'])
        if ap_intf is not None and hasattr(intf, 'setDisconnected'):
            intf.setDisconnected(ap_intf)
        else:
            intf.associatedTo = None
            stations = getattr(ap_intf, 'associatedStations', None)
            if stations is not None and intf in stations:
                stations.remove(intf)

    def _link(self, sta, intf):
        """(bssid, freq MHz) the station's radio is connected to, or
        (None, None)."""
        out, _, _ = self._pexec(sta, ['iw', 'dev', intf.name, 'link'])
        bssid = freq = None
        for line in out.splitlines():
            line = line.strip()
            if line.startswith('Connected to '):
                bssid = line.split()[2].lower()
            elif line.startswith('freq:'):
                try:
                    freq = int(float(line.split()[1]))
                except (IndexError, ValueError):
                    pass
        return bssid, freq

    def _linked_bssid(self, sta, intf):
        return self._link(sta, intf)[0]

    def _reassociate(self, apn, ap_intf, clients, only_stale=False):
        """Associate clients with the AP again after its channel changed.
        only_stale: skip the ones whose radio already followed. Returns the
        names that did not come back."""
        want = int(round(freq_ghz(ap_intf.channel) * 1000))
        mac = str(getattr(ap_intf, 'mac', '') or '').lower()
        lost = []
        for sta in clients:
            if sta.name in self.forced_off:
                continue
            intf = self._wintf(sta)
            if only_stale:
                bssid, freq = self._link(sta, intf)
                if bssid == mac and freq == want:
                    continue
            if getattr(sta, 'waiting', False):
                lost.append(sta.name)
                continue
            self._disconnect_intf(sta, intf, self._assoc_intf(intf))
            try:
                sta.setAssociation(apn, intf=intf.name)
            except Exception as e:
                print('*** simapi: %s did not re-associate (%s)' % (sta.name, e))
            for attempt in range(int(CONNECT_WAIT_S / 0.5) + 1):
                if self._linked_bssid(sta, intf) == mac:
                    break
                self._sleep(0.5)
            else:
                lost.append(sta.name)
        return lost

    def force_connect(self, station, ap, ssid=None):
        """Associate a station with an AP now (and keep Mininet-WiFi's
        bookkeeping in step). Refused when the AP is out of range. True when
        the station's radio reports the AP's BSSID."""
        sta, _ = self.node(station, ('station',))
        apn, _ = self.node(ap, ('ap',))
        ap_intf, target = self._ap_bss(apn, ssid)
        if ap_intf is None:
            raise NoDevice('%s/%s' % (ap, ssid), 'SSID')
        intf = self._wintf(sta)
        if intf is None:
            raise NotSupported('%s has no wireless interface' % station)
        d = self._distance(sta, apn)
        rng = float(getattr(ap_intf, 'range', 0) or 0)
        if d is not None and rng and d > rng:
            raise ApiError(E_FAILED, '%s is out of range of %s (%.1f m > '
                           '%g m)' % (station, ap, d, rng),
                           {'distance_m': d, 'range_m': rng})
        self.check_idle([sta, apn])
        self.forced_off.discard(sta.name)
        wpa = self._wpa_socket(intf)
        pinned = None
        t0 = time.monotonic()
        was = self._wpa_state(sta, intf) if wpa else ''
        intf.wim_joining = t0        # enforce_range leaves the join alone
        if wpa:
            # wpa_supplicant joins (an iw connect cannot do WPA / EAP).
            # A plain reconnect lets it pick the strongest BSS of the SSID,
            # often not the AP asked for: pin the target BSSID while joining.
            # A connected station only roams: a reconnect or scan first
            # would delay it, and 802.11r needs the current link.
            wpa_rejoin(sta, intf, target=apn, kick=was != 'COMPLETED')
            try:
                pinned = wpa_pin_bssid(sta, intf, target, ssid)
            except (RuntimeError, TimeoutError) as e:
                print('*** simapi: %s could not aim at %s (%s)'
                      % (sta.name, target, e))
        elif self._assoc_intf(intf) is not ap_intf:
            sta.setAssociation(apn, intf=intf.name)
        mac = target or str(getattr(ap_intf, 'mac', '') or '').lower()
        # an EAP login (enterprise SSID) takes longer than a WPA2-PSK one
        wait = MANUAL_GRACE_S if wpa else CONNECT_WAIT_S
        ok = False
        try:
            for attempt in range(int(wait / 0.5) + 1):
                bssid = self._linked_bssid(sta, intf)
                # with wpa_supplicant, associated is not enough: the EAP
                # login and the key exchange come after it, and a join that
                # fails there drops the station a few seconds later
                if bssid and (not mac or bssid == mac) and (
                        not wpa or self._wpa_state(sta, intf) == 'COMPLETED'):
                    ok = True
                    break
                self._sleep(0.5)
        finally:
            intf.wim_joining = 0
            if pinned is not None:     # roaming stays free afterwards
                try:
                    _wpa_cli(sta, intf.name, 'bssid', pinned, 'any')
                except (RuntimeError, TimeoutError):
                    pass
        if wpa:
            self._report_join(sta, intf, ap, ok, time.monotonic() - t0, was)
        self.refresh_network()
        return ok

    def _report_join(self, sta, intf, ap, ok, secs, was):
        """One line per handoff: how (802.11r or full login) and how long;
        when it failed, wpa_supplicant's last events say why."""
        st = {}
        try:
            for line in _wpa_cli(sta, intf.name, 'status').splitlines():
                k, _, v = line.partition('=')
                st[k.strip()] = v.strip()
        except Exception:
            pass
        how = ('802.11r' if st.get('key_mgmt', '').startswith('FT-') else
               st.get('key_mgmt') or '?')
        if ok:
            print('*** roam: %s -> %s in %.1f s (%s, from %s)' % (
                sta.name, ap, secs, how, 'connected' if was == 'COMPLETED'
                else 'not connected'), flush=True)
            return
        why = []
        try:
            with open(getattr(intf, 'wim_log', '') or os.devnull) as fh:
                for line in fh.readlines()[-200:]:
                    if 'CTRL-EVENT' in line or 'FT:' in line or \
                            'reason=' in line or 'status_code' in line:
                        why.append(line.strip()[:160])
        except OSError:
            pass
        print('*** roam: %s -> %s FAILED after %.1f s (state %s); last '
              'events:\n    %s' % (sta.name, ap, secs, st.get('wpa_state'),
                                    '\n    '.join(why[-6:]) or '(none)'),
              flush=True)

    def _ap_bss(self, apn, ssid=None):
        """(radio interface, BSSID) of the AP's BSS serving `ssid`. The
        first SSID is the radio itself; the 2nd, 3rd... are extra BSSes
        (hostapd bss=, BSSIDs in wim_extra_bss) that Mininet-WiFi does not
        list in wintfs, so a lookup in wintfs alone missed them.
        (None, None) when the AP does not serve that SSID."""
        radio = self._wintf(apn)
        if radio is None:
            return None, None
        own = str(getattr(radio, 'mac', '') or '').lower() or None
        if ssid is None:
            return radio, own
        hit = self._wintf(apn, ssid)
        if hit is not None:
            return hit, str(getattr(hit, 'mac', '') or '').lower() or None
        ssids = next(([str(s.get('ssid')) for s in
                       ((e.get('x') or {}).get('ssids') or [])]
                      for e in (getattr(self, 'data', None) or {})
                      .get('accessPoints') or []
                      if e.get('name') == apn.name), [])
        extra = list(getattr(apn, 'wim_extra_bss', None) or [])
        if str(ssid) in ssids[1:]:
            k = ssids.index(str(ssid), 1)
            if k - 1 < len(extra):
                return radio, extra[k - 1].lower()
        return None, None

    def force_disconnect(self, station):
        """Disconnect a station; it stays off (also with WPA) until
        force_connect() or until Mininet-WiFi re-associates it after a move."""
        sta, _ = self.node(station, ('station',))
        was = False
        for intf in (getattr(sta, 'wintfs', None) or {}).values():
            ap_intf = self._assoc_intf(intf)
            was = was or ap_intf is not None
            self._disconnect_intf(sta, intf, ap_intf, stay=True)
        self.forced_off.add(sta.name)
        self.refresh_network()
        return was

    def set_autoconnect(self, station, enabled=True):
        """Off: the station connects only when told (force_connect, or
        Connect in the viewer). It keeps a connection it has, but does not
        join, roam or reconnect by itself."""
        sta, _ = self.node(station, ('station',))
        set_manual(sta, not bool(enabled))
        return bool(enabled)

    def get_autoconnect(self, station):
        sta, _ = self.node(station, ('station',))
        return not is_manual(sta)

    # --------------------------------------------------------- IP lists ----
    def _list_change(self, device, ip, which, add):
        node, _ = self.node(device)
        try:
            ip = norm_ip(ip)
        except ValueError:
            raise ApiError(-32602, 'not an IP address or network: %r' % ip)
        lst = self._lists(node.name)[which]
        if add and ip not in lst:
            lst.append(ip)
        elif not add and ip in lst:
            lst.remove(ip)
        self._apply_lists(node.name)          # errors reach the caller
        self._refresh(reapply=False)
        return list(lst)

    def ban_ip(self, device, ip):
        """Add to the device's ban list (dropped both ways); the whole list."""
        return self._list_change(device, ip, 'banned', True)

    def unban_ip(self, device, ip):
        return self._list_change(device, ip, 'banned', False)

    def allow_ip(self, device, ip):
        """Add to the whitelist (a non-empty whitelist drops all other IP
        traffic through the device; ARP and DHCP still pass)."""
        return self._list_change(device, ip, 'allowed', True)

    def disallow_ip(self, device, ip):
        return self._list_change(device, ip, 'allowed', False)

    def get_ip_list(self, device, which):
        """which: "banned" | "allowed"."""
        node, _ = self.node(device)
        if which not in LIST_KINDS:
            raise ApiError(-32602, 'which must be "banned" or "allowed"')
        return list(self.ip_lists.get(node.name, {}).get(which, []))

    def _apply_lists(self, device):
        node, kind = self.node(device)
        lists = self._lists(node.name)
        if self._is_ovs(node):
            return self._apply_ovs(node, lists)
        if kind in ('switch', 'ap'):
            raise NotSupported('%s is not an Open vSwitch device: IP lists '
                               'need OVS or a namespace' % device)
        return self._apply_iptables(node, lists)

    def _ofctl(self, node, *args):
        protos = getattr(node, 'protocols', None) or OF_ALL
        out, err, code = self._run(['ovs-ofctl', '-O', str(protos)] +
                                   list(args))
        if code != 0:
            raise ApiError(E_FAILED, 'ovs-ofctl %s on %s failed: %s' % (
                args[0], node.name, (err or out).strip()))
        return out

    def _apply_ovs(self, node, lists):
        br = node.name
        self._ofctl(node, 'del-flows', br, 'cookie=%s/-1' % COOKIE)
        flows = []
        for ip in lists['banned']:
            for field in ('nw_src', 'nw_dst'):
                flows.append('priority=%d,ip,%s=%s,actions=drop'
                             % (PRIO_BAN, field, ip))
        if lists['allowed']:
            for port in (67, 68):
                flows.append('priority=%d,udp,tp_dst=%d,actions=NORMAL'
                             % (PRIO_DHCP, port))
            for ip in lists['allowed']:
                for field in ('nw_src', 'nw_dst'):
                    flows.append('priority=%d,ip,%s=%s,actions=NORMAL'
                                 % (PRIO_ALLOW, field, ip))
            flows.append('priority=%d,ip,actions=drop' % PRIO_DENY)
        for f in flows:
            self._ofctl(node, 'add-flow', br, 'cookie=%s,%s' % (COOKIE, f))
        return len(flows)

    def _ipt(self, node, *args, check=True):
        out, err, code = self._pexec(node, ['iptables', '-w'] + list(args))
        if check and code != 0:
            raise ApiError(E_FAILED, 'iptables %s on %s failed: %s' % (
                ' '.join(args), node.name, (err or out).strip()))
        return code

    def _apply_iptables(self, node, lists):
        self._ipt(node, '-N', CHAIN, check=False)       # exists: fine
        self._ipt(node, '-F', CHAIN)
        for hook in ('INPUT', 'OUTPUT', 'FORWARD'):
            if self._ipt(node, '-C', hook, '-j', CHAIN, check=False) != 0:
                self._ipt(node, '-I', hook, '1', '-j', CHAIN)
        rules = []
        for ip in lists['banned']:
            rules += [['-s', ip, '-j', 'DROP'], ['-d', ip, '-j', 'DROP']]
        if lists['allowed']:
            rules += [['-i', 'lo', '-j', 'RETURN'], ['-o', 'lo', '-j', 'RETURN'],
                      ['-p', 'udp', '--dport', '67:68', '-j', 'RETURN']]
            for ip in lists['allowed']:
                rules += [['-s', ip, '-j', 'RETURN'], ['-d', ip, '-j', 'RETURN']]
            rules.append(['-j', 'DROP'])
        for r in rules:
            self._ipt(node, '-A', CHAIN, *r)
        return len(rules)

    # --------------------------------------------------------- commands ----
    def run_commands(self, device, commands, timeout_s=30):
        """Run shell lines in a device's namespace (each line on its own,
        like a preplanned command; not in the Mininet CLI's shell, so a busy
        CLI does not matter). Returns one output (stdout + stderr) per line.
        A line still running after timeout_s is killed."""
        node, _ = self.node(device)
        if isinstance(commands, str):
            commands = [commands]
        outs = []
        for line in commands:
            out, err, code = self._pexec(node, ['sh', '-c', str(line)],
                                         timeout=float(timeout_s))
            text = out + (err if err else '')
            if code not in (0, None) and not text.strip():
                text = '[exit %s]' % code
            outs.append(text.rstrip('\n'))
        return outs

    # -------------------------------------------------- channel / band ----
    def _hostapd_status(self, ap, intf):
        out, _, code = self._pexec(ap, ['hostapd_cli', '-i', intf.name,
                                        'status'])
        status = {}
        for line in out.splitlines():
            k, _, v = line.partition('=')
            status[k.strip()] = v.strip()
        return status if code == 0 else {}

    def _follow(self, ap_intf):
        """Associated stations take the AP's new channel in Mininet-WiFi's
        bookkeeping (the radios follow the channel switch announcement)."""
        for s in list(getattr(ap_intf, 'associatedStations', None) or []):
            s.channel, s.freq = ap_intf.channel, ap_intf.freq
            if hasattr(s, 'mode'):
                s.mode = ap_intf.mode

    def set_channel(self, ap, channel):
        """Switch an AP to another channel of its band (hostapd channel
        switch announcement; clients follow). Another band: set_band()."""
        apn, _ = self.node(ap, ('ap',))
        intf = self._wintf(apn)
        if intf is None:
            raise NotSupported('%s has no wireless interface' % ap)
        channel = int(channel)
        band = band_of_mode(getattr(intf, 'mode', 'g'))
        if channel not in VALID_CHANNELS.get(band, ()):
            raise ApiError(-32602, 'channel %d is not a %s GHz channel of '
                           'mode %s: use set_band() to change band'
                           % (channel, band, intf.mode))
        if int(getattr(intf, 'channel', 0) or 0) == channel:
            self.refresh_network()
            return True
        old = (intf.channel, intf.freq)
        clients = [s.node for s in list(getattr(intf, 'associatedStations',
                                                None) or [])
                   if getattr(s, 'node', None) is not None]
        apn.setChannel(channel, intf=intf.name)   # hostapd_cli chan_switch
        want = int(round(freq_ghz(channel) * 1000))
        ok = self._wait_freq(apn, intf, want)
        if not ok:                               # no CSA: restart hostapd
            ok = self._restart_hostapd(apn, intf, channel, intf.mode)
        if ok:
            intf.channel, intf.freq = channel, freq_ghz(channel)
            self._follow(intf)
            # mac80211_hwsim stations do not always follow the channel switch
            # announcement: associate the ones left behind again.
            self._reassociate(apn, intf, clients, only_stale=True)
        else:
            intf.channel, intf.freq = old
        self.refresh_network()
        return ok

    def _wait_freq(self, ap, intf, want_mhz, timeout=4.0):
        for attempt in range(int(timeout / 0.4) + 1):
            st = self._hostapd_status(ap, intf)
            if st.get('freq') == str(want_mhz) and st.get('state') in (
                    None, 'ENABLED'):
                return True
            self._sleep(0.4)
        return False

    def set_band(self, ap, band):
        """Move an AP to the 2.4 or 5 GHz band, on the channel of that band
        the fewest other APs use. Its clients re-associate. True when
        hostapd runs on the new channel."""
        band = str(band).replace(' GHz', '').strip()
        band = {'2': '2.4', '2.4g': '2.4', '5g': '5'}.get(band.lower(), band)
        if band not in CHANNELS:
            raise ApiError(-32602, 'band must be "2.4" or "5"')
        apn, _ = self.node(ap, ('ap',))
        intf = self._wintf(apn)
        if intf is None:
            raise NotSupported('%s has no wireless interface' % ap)
        if band_of_mode(intf.mode) == band:
            self.refresh_network()
            return True
        used = {}
        for other in self._groups()['ap']:
            if other is apn:
                continue
            for w in (getattr(other, 'wintfs', None) or {}).values():
                try:
                    used[int(w.channel)] = used.get(int(w.channel), 0) + 1
                except (TypeError, ValueError):
                    pass
        choices = CHANNELS[band]
        channel = min(choices, key=lambda c: (used.get(c, 0),
                                               choices.index(c)))
        clients = [s.node for s in list(getattr(intf, 'associatedStations',
                                                None) or [])
                   if getattr(s, 'node', None) is not None]
        self.check_idle(clients)
        mode = mode_for_band(intf.mode, band)
        old = (intf.channel, intf.freq, intf.mode)
        ok = self._restart_hostapd(apn, intf, channel, mode)
        if not ok:
            intf.channel, intf.freq, intf.mode = old
            self.refresh_network()
            return False
        intf.channel, intf.freq, intf.mode = channel, freq_ghz(channel), mode
        self._reassociate(apn, intf, clients)   # dropped by the restart
        self.refresh_network()
        return ok

    def _apconf(self, ap, intf):
        name = 'mn%d_%s-wlan%d.apconf' % (os.getpid(), ap.name,
                                          int(getattr(intf, 'id', 0)) + 1)
        dirs = []
        try:
            dirs.append(os.readlink('/proc/%d/cwd' % ap.pid))
        except (OSError, TypeError, AttributeError):
            pass
        dirs.append(os.getcwd())
        for d in dirs:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
        raise NotSupported('hostapd configuration of %s not found (%s)'
                           % (ap.name, name))

    def _restart_hostapd(self, ap, intf, channel, mode):
        """Edit the AP's hostapd file (channel, hw_mode, country) and start
        hostapd again on it."""
        conf = self._apconf(ap, intf)
        with open(conf) as fh:
            lines = fh.read().splitlines()
        hw = 'a' if band_of_mode(mode) == '5' else 'g'
        cc = getattr(intf, 'country_code', None) or 'US'
        keep = [l for l in lines if not l.startswith(
            ('channel=', 'hw_mode=', 'country_code='))]
        keep += ['channel=%d' % channel, 'hw_mode=%s' % hw]
        if hw == 'a':
            keep.append('country_code=%s' % cc)
            self._pexec(ap, ['iw', 'reg', 'set', cc])
        with open(conf, 'w') as fh:
            fh.write('\n'.join(keep) + '\n')
        base = os.path.basename(conf)
        pids = [pid for pid, (_, argv) in self._processes().items()
                if argv and os.path.basename(argv[0]) == 'hostapd' and
                any(os.path.basename(a) == base for a in argv[1:])]
        for pid in pids:
            self._kill(pid)
        # Same race as NetConfig._restart_hostapd: the old hostapd removes
        # the extra SSID interfaces as it exits; a new one started before
        # that fails with "<intf>-1: Could not connect to kernel driver".
        for _ in range(25):
            if not os.path.exists('/var/run/hostapd/%s' % intf.name) and \
                    not any(os.path.exists('/proc/%d' % p) for p in pids):
                break
            self._sleep(0.2)
        for name in extra_bss_intfs(intf.name):   # left behind: remove it
            self._run(['iw', 'dev', name, 'del'])
        flags = str((getattr(ap, 'params', None) or {})
                    .get('hostapd_flags', '') or '').split()
        out, err, code = self._pexec(ap, ['hostapd', '-B', conf] + flags,
                                     cwd=os.path.dirname(conf))
        if code != 0:
            print('*** simapi: hostapd restart on %s failed: %s'
                  % (ap.name, (err or out).strip()))
            return False
        ok = self._wait_freq(ap, intf,
                             int(round(freq_ghz(channel) * 1000)), 8.0)
        if ok:
            ssids = next((((e.get('x') or {}).get('ssids') or [])
                          for e in (getattr(self, 'data', None) or {})
                          .get('accessPoints') or []
                          if e.get('name') == ap.name), [])
            names = bss_names(intf.name, ssids)
            text, _, c = self._pexec(ap, ['hostapd_cli', '-i', intf.name,
                                          'status'])
            states = hostapd_bss_states(text if c == 0 else '', names)
            bad = ['%s %s' % (n, s or 'not running')
                   for n, s in states.items() if s != 'ENABLED']
            if bad:
                print('*** simapi: hostapd on %s restarted but these SSIDs '
                      'are not serving: %s' % (ap.name, ', '.join(bad)))
        return ok


def _text(b):
    if b is None:
        return ''
    return b.decode(errors='replace') if isinstance(b, bytes) else str(b)


# ==========================================================================
# run time: measures 
# ==========================================================================
# Measurements of the simulator API (D1 task 4): get_measures().
#
# Every kind of contracts/simapi.MEASURE_KINDS, with the value formats written
# there. Each result is a Measure: {"device", "kind", "time" (sim clock or
# None), "wall_time", "values"}; a kind that could not be measured has
# "values": None and an "error" text, the others still come back.
#
# All commands run through pexec (own process in the node's namespace) or in
# the root namespace for Open vSwitch, never in a node's shell.
#
# RSSI is Mininet-WiFi's modelled value (propagation model, walls included:
# what decides the link quality in the simulation); the radio's own signal
# (iw) is used only when there is no modelled value.


MAX_COUNT = 30                  # pings / seconds of iperf, at most
IPERF_PORTS = (52000, 52999)
UDP_RATE = '10M'                # jitter probe
TRAFFIC_SAMPLE_S = 1.0


class MeasureError(Exception):
    pass


# ------------------------------------------------------------ parsers ----
def parse_iw_block(text):
    """'key: value' lines of iw output -> dict (first block)."""
    d = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('Connected to ') or line.startswith('Station '):
            if 'bssid' in d:
                break
            d['bssid'] = line.split()[2 if line.startswith('C') else 1].lower()
            continue
        k, sep, v = line.partition(':')
        if sep:
            d.setdefault(k.strip(), v.strip())
    return d


def parse_station_dump(text):
    """iw station dump -> [{"mac", key: value ...}]."""
    out, cur = [], None
    for line in text.splitlines():
        if line.startswith('Station '):
            cur = {'mac': line.split()[1].lower()}
            out.append(cur)
        elif cur is not None:
            k, sep, v = line.strip().partition(':')
            if sep:
                cur[k.strip()] = v.strip()
    return out


def num(text, default=None):
    """First number in a text ('-65 dBm' -> -65.0)."""
    m = re.search(r'-?\d+(?:\.\d+)?', str(text or ''))
    return float(m.group()) if m else default


def parse_ping(text):
    sent = received = 0
    m = re.search(r'(\d+) packets transmitted, (\d+) (?:packets )?received',
                  text)
    if m:
        sent, received = int(m.group(1)), int(m.group(2))
    mn = avg = mx = None
    m = re.search(r'= ([\d.]+)/([\d.]+)/([\d.]+)', text)
    if m:
        mn, avg, mx = (float(x) for x in m.groups())
    return {'sent': sent, 'received': received, 'avg_ms': avg,
            'min_ms': mn, 'max_ms': mx}


def parse_survey(text, freq_mhz):
    """(noise dBm, busy %) of the survey entry for freq_mhz."""
    entries, cur = [], None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('Survey data'):
            cur = {}
            entries.append(cur)
            continue
        if cur is None:
            continue
        k, sep, v = line.partition(':')
        if sep:
            cur[k.strip()] = v.strip()
    for e in entries:
        f = e.get('frequency', '')
        if num(f) == float(freq_mhz) or '[in use]' in f:
            noise = num(e.get('noise'))
            active = num(e.get('channel active time'))
            busy = num(e.get('channel busy time'))
            pct = round(100.0 * busy / active, 2) if active and busy is \
                not None else None
            return noise, pct
    return None, None


def parse_ip_link(text):
    """ip -j -s link -> {ifname: {"up", "mac", "rx_bytes", "tx_bytes",
    "rx_packets", "tx_packets"}}."""
    out = {}
    for e in json.loads(text or '[]'):
        st = e.get('stats64') or e.get('stats') or {}
        out[e['ifname']] = {
            'up': 'UP' in (e.get('flags') or []),
            'mac': e.get('address'),
            'rx_bytes': int((st.get('rx') or {}).get('bytes', 0)),
            'tx_bytes': int((st.get('tx') or {}).get('bytes', 0)),
            'rx_packets': int((st.get('rx') or {}).get('packets', 0)),
            'tx_packets': int((st.get('tx') or {}).get('packets', 0))}
    return out


def parse_ip_addr(text):
    """ip -j addr -> {ifname: "a.b.c.d/nn"} (first IPv4 per interface)."""
    out = {}
    for e in json.loads(text or '[]'):
        for a in e.get('addr_info') or []:
            if a.get('family') == 'inet':
                out.setdefault(e['ifname'], '%s/%s' % (a['local'],
                                                       a['prefixlen']))
    return out


def parse_listening(text):
    ports = set()
    for line in text.splitlines():
        cols = line.split()
        if len(cols) >= 5:
            m = re.search(r':(\d+)$', cols[4])
            if m:
                ports.add(int(m.group(1)))
    return sorted(ports)


def parse_dnsmasq_leases(text):
    out = []
    for line in text.splitlines():
        cols = line.split()
        if len(cols) >= 4:
            out.append({'mac': cols[1].lower(), 'ip': cols[2],
                        'host': '' if cols[3] == '*' else cols[3],
                        'expires': float(cols[0])})
    return out


def parse_isc_leases(text):
    """ISC dhcpd leases file (last entry per IP wins)."""
    by_ip = {}
    for m in re.finditer(r'lease ([\d.]+) \{(.*?)\}', text, re.S):
        body = m.group(2)
        mac = re.search(r'hardware ethernet ([0-9a-fA-F:]+);', body)
        host = re.search(r'client-hostname "([^"]*)";', body)
        ends = re.search(r'ends \d+ (\d+/\d+/\d+ \d+:\d+:\d+);', body)
        expires = None
        if ends:
            expires = float(time.mktime(time.strptime(
                ends.group(1), '%Y/%m/%d %H:%M:%S')) - time.timezone)
        by_ip[m.group(1)] = {'mac': mac.group(1).lower() if mac else '',
                             'ip': m.group(1),
                             'host': host.group(1) if host else '',
                             'expires': expires}
    return list(by_ip.values())


def parse_kea_leases(text):
    """Kea memfile CSV (address,hwaddr,client_id,valid_lifetime,expire,
    subnet_id,fqdn_fwd,fqdn_rev,hostname,state,...)."""
    lines = text.splitlines()
    if not lines:
        return []
    head = lines[0].split(',')
    out = []
    for line in lines[1:]:
        row = dict(zip(head, line.split(',')))
        if not row.get('address'):
            continue
        out.append({'mac': row.get('hwaddr', '').lower(),
                    'ip': row['address'], 'host': row.get('hostname', ''),
                    'expires': float(row['expire']) if row.get('expire')
                    else None})
    return out


LEASE_PARSERS = {'dnsmasq': parse_dnsmasq_leases,
                 'isc-dhcpd': parse_isc_leases, 'kea': parse_kea_leases}


class Measures(object):
    """Mixin of runtime.Runtime (uses NetOps' system seams)."""

    MEASURES_API = ('get_measures',)

    def _init_measures(self):
        self.lease_files = {}           # node -> [(software, path)] (task 6)
        self._spawned = []              # iperf servers we started

    # ------------------------------------------------------- the API ----
    def get_measures(self, device, kinds=(), target=None, count=5):
        """Collect measurements. kinds = () or None: every kind valid for
        the device (contracts/simapi.MEASURE_KINDS); a string is one kind.
        target: destination of ping / packet_loss / throughput / jitter, an
        IP or a device name (default: the gateway, else the first host).
        count: pings, or seconds of iperf (1-30)."""
        node, kind = self.node(device)
        valid = MEASURE_KINDS[kind]
        if isinstance(kinds, str):
            kinds = [kinds]
        kinds = list(kinds or valid)
        bad = [k for k in kinds if k not in valid]
        if bad:
            raise NotSupported('%s (%s) has no measure %s; it has: %s' % (
                device, kind, ', '.join(bad), ', '.join(valid)))
        count = max(1, min(int(count), MAX_COUNT))
        ctx = {'target': target, 'count': count}
        clock = None
        get_clock = getattr(self, 'get_clock', None)
        if get_clock is not None:
            try:
                c = get_clock()
                clock = c.get('time') if c.get('enabled') else None
            except Exception:
                clock = None
        out = []
        for k in kinds:
            m = {'device': node.name, 'kind': k, 'time': clock,
                 'wall_time': time.time(), 'values': None}
            try:
                m['values'] = getattr(self, '_m_' + k)(node, kind, ctx)
            except (MeasureError, ApiError) as e:
                m['error'] = getattr(e, 'message', None) or str(e)
            except Exception as e:      # never lose the other kinds
                m['error'] = '%s: %s' % (type(e).__name__, e)
            out.append(m)
        return out

    # ------------------------------------------------------- helpers ----
    def _cmd(self, node, argv, timeout=15):
        out, err, code = self._pexec(node, argv, timeout=timeout)
        if code != 0:
            raise MeasureError('%s failed: %s' % (' '.join(argv[:3]),
                                                  (err or out).strip()[:200]))
        return out

    def _ovs(self, node, *args):
        out, err, code = self._run(list(args))
        if code != 0:
            raise MeasureError('%s failed: %s' % (' '.join(args[:3]),
                                                  (err or out).strip()[:200]))
        return out

    def _cached(self, ctx, key, fn):
        if key not in ctx:
            ctx[key] = fn()
        return ctx[key]

    def _wlan(self, node):
        w = self._wintf(node)
        if w is None:
            raise MeasureError('%s has no wireless interface' % node.name)
        return w

    def _own_intf_names(self, node):
        return [str(i.name) for i in self._intfs(node) if str(i.name) != 'lo']

    def _links(self, node, ctx, key='links'):
        def get():
            names = None if self._in_namespace(node) else \
                set(self._own_intf_names(node))
            data = parse_ip_link(self._cmd(node, ['ip', '-j', '-s', 'link',
                                                  'show']))
            return dict((n, v) for n, v in data.items()
                        if n != 'lo' and (names is None or n in names))
        return self._cached(ctx, key, get)

    def _mac_owner(self):
        owners = {}
        for kind_nodes in self._groups().values():
            for n in kind_nodes:
                for w in (getattr(n, 'wintfs', None) or {}).values():
                    mac = str(getattr(w, 'mac', '') or '').lower()
                    if mac:
                        owners[mac] = n.name
                # an AP's 2nd and 3rd SSIDs: without them a station on such
                # a BSS measured as associated to "none"
                for mac in getattr(n, 'wim_extra_bss', None) or []:
                    owners[str(mac).lower()] = n.name
        return owners

    def _ip_owner(self, ip):
        for kind in ('host', 'router', 'station'):
            for n in self._groups()[kind]:
                for intf in self._intfs(n):
                    if str(getattr(intf, 'ip', '') or '') == ip:
                        return n
        return None

    def _target(self, node, ctx):
        """IP to probe: ctx target (IP or device name), else the default
        gateway, else the first host that is not this node."""
        t = ctx.get('target')
        if t:
            try:
                other, _ = self.node(t)
            except ApiError:
                return str(t)
            ip = next((str(i.ip) for i in self._intfs(other)
                       if getattr(i, 'ip', None)), None)
            if not ip:
                raise MeasureError('%s has no IP address' % t)
            return ip
        out, _, _ = self._pexec(node, ['ip', 'route', 'show', 'default'])
        m = re.search(r'default via ([\d.]+)', out)
        if m:
            return m.group(1)
        g = self._groups()
        for n in g['host'] + g['router'] + g['station']:
            if n is node:
                continue
            ip = next((str(i.ip) for i in self._intfs(n)
                       if getattr(i, 'ip', None)), None)
            if ip:
                return ip
        raise MeasureError('no target: give target= (no gateway, no other '
                           'device with an IP)')

    def _ping(self, node, ctx):
        def run():
            target = self._target(node, ctx)
            n = ctx['count']
            out, err, _ = self._pexec(node, ['ping', '-n', '-c', str(n), '-i',
                                             '0.2', '-W', '1', target],
                                      timeout=n + 5)
            res = parse_ping(out)
            if not res['sent'] and err.strip():
                raise MeasureError('ping failed: %s' % err.strip()[:200])
            res['target'] = target
            return res
        return self._cached(ctx, 'ping', run)

    def _spawn(self, node, argv):
        return node.popen(argv)

    def _iperf(self, node, ctx, udp):
        target = self._target(node, ctx)
        server = self._ip_owner(target)
        if server is None:
            raise MeasureError('no device of the simulation has %s, so no '
                               'iperf3 server can run there' % target)
        port = random.randint(*IPERF_PORTS)
        srv = self._spawn(server, ['iperf3', '-s', '-1', '-p', str(port)])
        self._spawned.append(srv)
        try:
            # a fixed 0.5 s was too short on a busy host: "unable to connect
            # to server" (sta1, 2026-12-03). Wait until it listens (3 s max)
            for _ in range(15):
                self._sleep(0.2)
                try:
                    lst, _, _ = self._pexec(server, ['ss', '-Hltn',
                                                     'sport = :%d' % port],
                                            timeout=2)
                except Exception:
                    break                  # no ss: the waits so far suffice
                if lst.strip():
                    break
            argv = ['iperf3', '-c', target, '-p', str(port), '-t',
                    str(ctx['count']), '-J']
            if udp:
                argv += ['-u', '-b', UDP_RATE]
            out, err, code = self._pexec(node, argv, timeout=ctx['count'] + 15)
            if 'unable to connect' in (out + err) and srv.poll() is None:
                self._sleep(1.0)           # one retry: the server is still up
                out, err, code = self._pexec(node, argv,
                                             timeout=ctx['count'] + 15)
            try:
                res = json.loads(out)
            except ValueError:
                raise MeasureError('iperf3 failed: %s' % (err or out)[:200])
            if res.get('error'):
                raise MeasureError('iperf3: %s' % res['error'])
            return target, res.get('end') or {}
        finally:
            try:
                srv.kill()
                srv.wait()
            except Exception:
                pass
            if srv in self._spawned:
                self._spawned.remove(srv)

    def _sta_link(self, node, ctx):
        w = self._wlan(node)
        return self._cached(ctx, 'iwlink', lambda: parse_iw_block(
            self._cmd(node, ['iw', 'dev', w.name, 'link'])))

    def _sta_dump(self, node, ctx):
        w = self._wlan(node)
        return self._cached(ctx, 'stadump', lambda: parse_station_dump(
            self._cmd(node, ['iw', 'dev', w.name, 'station', 'dump'])))

    def _ap_status(self, node, ctx):
        w = self._wlan(node)
        return self._cached(ctx, 'hapd', lambda: self._hostapd_status(node, w))

    def _ap_freq(self, node, ctx):
        st = self._ap_status(node, ctx)
        if st.get('freq'):
            return int(st['freq'])
        w = self._wlan(node)
        return int(round(float(getattr(w, 'freq', 0) or
                               freq_ghz(w.channel)) * 1000))

    def _bridge_controllers(self, ctx):
        """{bridge: [(target, connected)]} from OVSDB."""
        def get():
            bridges = json.loads(self._ovs(
                None, 'ovs-vsctl', '--format=json', '--columns=name,controller',
                'list', 'bridge'))['data']
            ctrls = json.loads(self._ovs(
                None, 'ovs-vsctl', '--format=json',
                '--columns=_uuid,target,is_connected', 'list',
                'controller'))['data']
            by_uuid = dict((c[0][1], (c[1], c[2] is True)) for c in ctrls)
            out = {}
            for name, ref in bridges:
                uuids = [ref[1]] if ref[0] == 'uuid' else \
                    [u[1] for u in ref[1]]
                out[name] = [by_uuid[u] for u in uuids if u in by_uuid]
            return out
        return self._cached(ctx, 'ovsctl', get)

    def _flows(self, node):
        protos = getattr(node, 'protocols', None) or OF_ALL
        out = self._ovs(node, 'ovs-ofctl', '-O', str(protos), 'dump-flows',
                        node.name)
        return [l.strip() for l in out.splitlines()
                if l.strip() and 'cookie=' in l]

    # ------------------------------------------------- station kinds ----
    def _m_rssi(self, node, kind, ctx):
        w = self._wlan(node)
        link = self._sta_link(node, ctx)
        bssid = link.get('bssid')
        dbm = getattr(w, 'rssi', None)
        if not dbm:                     # Mininet-WiFi has no model value
            dbm = num(link.get('signal'))
        return {'dbm': float(dbm) if dbm is not None and bssid else None,
                'ap': self._mac_owner().get(bssid) if bssid else None,
                'bssid': bssid or '',
                'freq_mhz': int(num(link.get('freq'))) if link.get('freq')
                else None}

    def _m_association(self, node, kind, ctx):
        link = self._sta_link(node, ctx)
        bssid = link.get('bssid')
        if not bssid:
            return {'ap': None, 'ssid': '', 'bssid': '', 'since': None}
        since = None
        for st in self._sta_dump(node, ctx):
            if st['mac'] == bssid and st.get('connected time'):
                since = round(time.time() - num(st['connected time'], 0), 1)
        return {'ap': self._mac_owner().get(bssid), 'ssid': link.get('SSID', ''),
                'bssid': bssid, 'since': since}

    def _m_bitrate(self, node, kind, ctx):
        dump = self._sta_dump(node, ctx)
        st = dump[0] if dump else {}
        return {'tx_mbps': num(st.get('tx bitrate')),
                'rx_mbps': num(st.get('rx bitrate'))}

    def _m_retries(self, node, kind, ctx):
        if kind == 'ap':
            w = self._wlan(node)
            dump = parse_station_dump(self._cmd(
                node, ['iw', 'dev', w.name, 'station', 'dump']))
        else:
            dump = self._sta_dump(node, ctx)
        return {'tx_retries': int(sum(num(s.get('tx retries'), 0) for s in dump)),
                'tx_failed': int(sum(num(s.get('tx failed'), 0) for s in dump))}

    def _m_ping(self, node, kind, ctx):
        r = self._ping(node, ctx)
        return {'target': r['target'], 'sent': r['sent'],
                'received': r['received'], 'avg_ms': r['avg_ms'],
                'min_ms': r['min_ms'], 'max_ms': r['max_ms']}

    def _m_packet_loss(self, node, kind, ctx):
        r = self._ping(node, ctx)
        pct = 100.0 * (r['sent'] - r['received']) / r['sent'] if r['sent'] \
            else 100.0
        return {'target': r['target'], 'pct': round(pct, 2)}

    def _m_throughput(self, node, kind, ctx):
        target, end = self._iperf(node, ctx, udp=False)
        bps = (end.get('sum_received') or {}).get('bits_per_second')
        dur = (end.get('sum_received') or {}).get('seconds')
        return {'target': target,
                'tcp_mbps': round(bps / 1e6, 3) if bps is not None else None,
                'duration_s': float(dur) if dur is not None else
                float(ctx['count'])}

    def _m_jitter(self, node, kind, ctx):
        target, end = self._iperf(node, ctx, udp=True)
        s = next((b for b in (end.get('sum'), end.get('sum_received'))
                  if isinstance(b, dict) and 'jitter_ms' in b), {})
        return {'target': target, 'ms': s.get('jitter_ms')}

    def _m_position(self, node, kind, ctx):
        p = self._xyz_of(node)
        return None if p is None else {'x': p[0], 'y': p[1], 'z': p[2]}

    def _m_ip(self, node, kind, ctx):
        data = parse_ip_addr(self._cmd(node, ['ip', '-j', 'addr', 'show']))
        data.pop('lo', None)
        return data

    def _m_interfaces(self, node, kind, ctx):
        return dict((n, {'up': v['up'], 'mac': v['mac'],
                         'rx_bytes': v['rx_bytes'], 'tx_bytes': v['tx_bytes']})
                    for n, v in self._links(node, ctx).items())

    def _m_traffic(self, node, kind, ctx):
        a = self._links(node, ctx)
        t0 = time.time()
        self._sleep(TRAFFIC_SAMPLE_S)
        b = self._links(node, ctx, key='links2')
        dt = max(time.time() - t0, TRAFFIC_SAMPLE_S)
        tot = dict.fromkeys(('rx_bytes', 'tx_bytes', 'rx_packets',
                             'tx_packets'), 0)
        for n in b:
            if n in a:
                for k in tot:
                    tot[k] += max(0, b[n][k] - a[n][k])
        return {'rx_bps': round(8 * tot['rx_bytes'] / dt, 1),
                'tx_bps': round(8 * tot['tx_bytes'] / dt, 1),
                'rx_pps': round(tot['rx_packets'] / dt, 2),
                'tx_pps': round(tot['tx_packets'] / dt, 2)}

    # ------------------------------------------------------ AP kinds ----
    def _m_clients(self, node, kind, ctx):
        w = self._wlan(node)
        dump = parse_station_dump(self._cmd(
            node, ['iw', 'dev', w.name, 'station', 'dump']))
        # the clients of its other SSIDs (hostapd BSS apN-wlan1-1, -2, ...)
        for k in range(1, len(getattr(node, 'wim_extra_bss', None) or []) + 1):
            try:
                dump += parse_station_dump(self._cmd(
                    node, ['iw', 'dev', '%s-%d' % (w.name, k), 'station',
                           'dump']))
            except Exception:
                pass
        owners = self._mac_owner()
        names = sorted(owners.get(s['mac'], s['mac']) for s in dump)
        return {'count': len(names), 'stations': names}

    def _m_channel(self, node, kind, ctx):
        st = self._ap_status(node, ctx)
        w = self._wlan(node)
        ch = int(st.get('channel') or w.channel)
        return {'channel': ch, 'freq_mhz': self._ap_freq(node, ctx),
                'band': band_of_channel(ch)}

    def _m_txpower(self, node, kind, ctx):
        w = self._wlan(node)
        out = self._cmd(node, ['iw', 'dev', w.name, 'info'])
        m = re.search(r'txpower ([-\d.]+) dBm', out)
        return {'dbm': float(m.group(1)) if m else
                num(getattr(w, 'txpower', None))}

    def _survey(self, node, ctx):
        w = self._wlan(node)
        freq = self._ap_freq(node, ctx)
        return self._cached(ctx, 'survey', lambda: parse_survey(self._cmd(
            node, ['iw', 'dev', w.name, 'survey', 'dump']), freq))

    def _m_noise(self, node, kind, ctx):
        return {'dbm': self._survey(node, ctx)[0]}

    def _m_airtime(self, node, kind, ctx):
        return {'busy_pct': self._survey(node, ctx)[1]}

    def _m_controller(self, node, kind, ctx):
        ctrls = self._bridge_controllers(ctx).get(node.name)
        if ctrls is None:
            raise MeasureError('%s is not an Open vSwitch bridge' % node.name)
        return {'targets': [t for t, _ in ctrls],
                'connected': any(c for _, c in ctrls)}

    def _m_flows(self, node, kind, ctx):
        if kind == 'controller':
            rules = []
            for br in self._m_connections(node, kind, ctx)['switches']:
                sw, _ = self.node(br)
                rules += ['%s: %s' % (br, r) for r in self._flows(sw)]
            return {'count': len(rules), 'rules': rules}
        if not self._is_ovs(node):
            raise MeasureError('%s is not an Open vSwitch bridge' % node.name)
        rules = self._flows(node)
        return {'count': len(rules), 'rules': rules}

    # -------------------------------------------------- switch kinds ----
    def _m_ports(self, node, kind, ctx):
        if not self._is_ovs(node):
            raise MeasureError('%s is not an Open vSwitch bridge' % node.name)
        names = [p for p in self._ovs(node, 'ovs-vsctl', 'list-ports',
                                      node.name).split() if p]
        rows = json.loads(self._ovs(node, 'ovs-vsctl', '--format=json',
                                    '--columns=name,tag,trunks', 'list',
                                    'port'))['data']
        vlans = {}
        for name, tag, trunks in rows:
            t = tag if isinstance(tag, int) else None
            tr = trunks[1] if isinstance(trunks, list) and \
                trunks[0] == 'set' else [trunks]
            tr = [x for x in tr if isinstance(x, int)]
            vlans[name] = tr if tr else t
        links = parse_ip_link(self._ovs(node, 'ip', '-j', '-s', 'link', 'show'))
        return dict((p, {'vlan': vlans.get(p),
                         'rx_bytes': links.get(p, {}).get('rx_bytes', 0),
                         'tx_bytes': links.get(p, {}).get('tx_bytes', 0)})
                    for p in names)

    # ---------------------------------------------- router / host kinds ----
    def _m_routes(self, node, kind, ctx):
        return {'lines': [l.strip() for l in self._cmd(
            node, ['ip', 'route', 'show']).splitlines() if l.strip()]}

    def _m_firewall(self, node, kind, ctx):
        out = self._cmd(node, ['iptables', '-w', '-S'])
        default = 'accept'
        rules = []
        for line in out.splitlines():
            if line.startswith('-P FORWARD'):
                default = line.split()[-1].lower()
            elif line.startswith('-A'):
                rules.append(line)
        lists = getattr(self, 'ip_lists', {}).get(node.name) or {}
        return {'default': default, 'rules': rules,
                'banned': list(lists.get('banned', [])),
                'allowed': list(lists.get('allowed', []))}

    def _lease_sources(self, node):
        """[(software, path)]: registered files plus the lease files of DHCP
        servers running in the node's network namespace."""
        found = list(self.lease_files.get(node.name, []))
        try:
            mine = os.readlink('/proc/%d/ns/net' % node.pid)
        except (OSError, TypeError):
            mine = None
        if mine:
            for pid, (_, argv) in self._processes().items():
                if not argv:
                    continue
                prog = os.path.basename(argv[0])
                if prog not in ('dnsmasq', 'dhcpd'):
                    continue
                try:
                    if os.readlink('/proc/%d/ns/net' % pid) != mine:
                        continue
                except OSError:
                    continue
                if prog == 'dnsmasq':
                    path = '/var/lib/misc/dnsmasq.leases'
                    for i, a in enumerate(argv):
                        if a.startswith('--dhcp-leasefile='):
                            path = a.split('=', 1)[1]
                        elif a in ('-l', '--dhcp-leasefile') and \
                                i + 1 < len(argv):
                            path = argv[i + 1]
                    found.append(('dnsmasq', path))
                else:
                    path = '/var/lib/dhcp/dhcpd.leases'
                    if '-lf' in argv and argv.index('-lf') + 1 < len(argv):
                        path = argv[argv.index('-lf') + 1]
                    found.append(('isc-dhcpd', path))
        seen, out = set(), []
        for s in found:
            if s not in seen:
                seen.add(s)
                out.append(s)
        return out

    def _m_dhcp_leases(self, node, kind, ctx):
        leases = []
        for software, path in self._lease_sources(node):
            parser = LEASE_PARSERS.get(software)
            if parser is None:
                continue
            try:
                with open(path) as fh:
                    leases += parser(fh.read())
            except OSError:
                continue
        return {'leases': leases}

    def _m_services(self, node, kind, ctx):
        return {'listening': parse_listening(self._cmd(node, ['ss', '-Hltnu']))}

    # ---------------------------------------------- controller kinds ----
    def _m_connections(self, node, kind, ctx):
        ip = getattr(node, 'ip', None) or '127.0.0.1'
        port = getattr(node, 'port', None)
        single = len(self._groups()['controller']) == 1
        out = []
        for br, ctrls in sorted(self._bridge_controllers(ctx).items()):
            for target, connected in ctrls:
                ok = target.endswith(':%s:%s' % (ip, port)) if port else True
                if connected and (ok or single):        # one controller: all
                    out.append(br)
                    break
        return {'switches': out}


# ==========================================================================
# run time: heatmaps 
# ==========================================================================
# Heatmaps of the simulator API (D1 task 8): heatmap_load / enable / list /
# clear. A heatmap is a static viewer layer (schema.Heatmap); hidden ones are
# not drawn at all. Data comes as a dict, a JSON string, CSV text
# (x,y[,z],value[,radius] with a header) or a path to a .json / .csv file.


COLORMAPS = ('rdylgn', 'viridis', 'heat', 'signal')
E_PARAMS = -32602


def _bad(msg):
    return ApiError(E_PARAMS, 'heatmap: %s' % msg)


def _points_from_csv(text):
    rows = list(csv.reader(io.StringIO(text.strip())))
    if not rows:
        raise _bad('empty CSV')
    head = [h.strip().lower() for h in rows[0]]
    if 'x' not in head or 'y' not in head or 'value' not in head:
        raise _bad('CSV header needs x, y and value (got %s)' % ','.join(head))
    out = []
    for r in rows[1:]:
        if not r or not ''.join(r).strip():
            continue
        d = dict(zip(head, r))
        try:
            p = {'x': float(d['x']), 'y': float(d['y']),
                 'z': float(d.get('z') or 0), 'value': float(d['value'])}
            if d.get('radius'):
                p['radius'] = float(d['radius'])
        except ValueError:
            raise _bad('not a number in row %s' % ','.join(r))
        out.append(p)
    return {'points': out}


def parse_heatmap(data, fmt='json', name=None):
    """-> a clean schema.Heatmap dict (vmin / vmax filled in)."""
    if isinstance(data, str) and data.strip() and not data.lstrip().startswith(
            ('{', 'x', 'X')) and os.path.isfile(data):
        path = data
        with open(path) as fh:
            data = fh.read()
        fmt = 'csv' if path.lower().endswith('.csv') else 'json'
        name = name or os.path.splitext(os.path.basename(path))[0]
    if isinstance(data, str):
        if fmt == 'csv':
            data = _points_from_csv(data)
        else:
            try:
                data = json.loads(data)
            except ValueError as e:
                raise _bad('invalid JSON: %s' % e)
    if not isinstance(data, dict):
        raise _bad('expected an object with "points"')
    pts = []
    for i, p in enumerate(data.get('points') or []):
        try:
            q = {'x': float(p['x']), 'y': float(p['y']),
                 'z': float(p.get('z') or 0), 'value': float(p['value']),
                 'radius': float(p.get('radius') or 3.0)}
        except (KeyError, TypeError, ValueError):
            raise _bad('point %d needs numeric x, y and value' % i)
        pts.append(q)
    if not pts:
        raise _bad('no points')
    vals = [p['value'] for p in pts]
    h = {'name': str(name or data.get('name') or 'heatmap'),
         'metric': str(data.get('metric') or 'value'),
         'vmin': float(data['vmin']) if data.get('vmin') is not None
         else min(vals),
         'vmax': float(data['vmax']) if data.get('vmax') is not None
         else max(vals),
         'colormap': data.get('colormap') if data.get('colormap') in COLORMAPS
         else 'rdylgn',
         'mode': '3d' if data.get('mode') == '3d' else '2d',
         'points': pts}
    if h['vmax'] <= h['vmin']:
        h['vmax'] = h['vmin'] + 1.0
    return h


def _lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


# colour stops, low value first (any number of stops, evenly spaced)
_STOPS = {'rdylgn': ((215, 48, 39), (254, 224, 139), (26, 152, 80)),
          'viridis': ((68, 1, 84), (33, 145, 140), (253, 231, 37)),
          'heat': ((255, 255, 178), (253, 141, 60), (189, 0, 38)),
          # Wi-Fi coverage: bad = red, then orange, yellow, best = green
          'signal': ((200, 35, 35), (235, 110, 40), (245, 200, 55),
                     (160, 205, 70), (40, 165, 75))}


def color_rgb(h, value):
    """(r, g, b) of a value through the heatmap's colormap."""
    t = (value - h['vmin']) / (h['vmax'] - h['vmin'])
    t = min(1.0, max(0.0, t))
    s = _STOPS.get(h.get('colormap'), _STOPS['rdylgn'])
    f = t * (len(s) - 1)
    i = min(int(f), len(s) - 2)
    return _lerp(s[i], s[i + 1], f - i)


def color(h, value):
    """'#rrggbb' of a value through the heatmap's colormap."""
    return '#%02x%02x%02x' % color_rgb(h, value)


HEAT_CELLS = 72            # cells along the longer side of a 2D heatmap


def heat_image(h, cells=HEAT_CELLS, upscale=8):
    """A 2D heatmap as one smooth RGBA picture lying on the ground:
    (PIL image, (x0, y0, x1, y1) world box), or None without Pillow. Same
    blending as heat_surface; the edge fades to transparent, and the
    picture is scaled up with bilinear filtering, so colours merge with no
    visible cells."""
    try:
        from PIL import Image
    except ImportError:
        return None
    grid = _heat_grid(h, cells)
    if grid is None:
        return None
    (x0, y0, step, nx, ny), vals = grid
    img = Image.new('RGBA', (nx, ny), (0, 0, 0, 0))
    px = img.load()
    for (i, j), (rgb, fade) in vals.items():
        px[i, ny - 1 - j] = tuple(rgb) + (int(round(225 * fade)),)
    img = img.resize((nx * upscale, ny * upscale), Image.BILINEAR)
    return img, (x0, y0, x0 + nx * step, y0 + ny * step)


def heat_volume(h, project, size, unit_px, shrink=3, opacity=0.75):
    """A 3D heatmap as one translucent merged volume, seen from the camera:
    (PIL RGBA image, (x, y) screen offset), or None without numpy / Pillow.

    Every point is a Gaussian cloud splatted on the screen; where clouds
    overlap their values blend (colour) and their densities add up
    (opacity), so the points merge into one soft blob. Computed at
    1/shrink resolution, then scaled up with bilinear filtering.
    project(x, y, z) -> (sx, sy, ...); unit_px: screen pixels per metre."""
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return None
    pts = h.get('points') or []
    if not pts:
        return None
    W, H = size
    w, hh = max(1, W // shrink), max(1, H // shrink)
    acc_w = np.zeros((hh, w), np.float32)
    acc_v = np.zeros((hh, w), np.float32)
    for p in pts:
        sx, sy = project(p['x'], p['y'], float(p.get('z') or 0.0))[:2]
        sigma = max(1.0, float(p.get('radius') or 3.0) * 0.85 *
                    unit_px / shrink)
        cx, cy, r = sx / shrink, sy / shrink, int(3 * sigma) + 1
        x0, x1 = max(0, int(cx) - r), min(w, int(cx) + r + 1)
        y0, y1 = max(0, int(cy) - r), min(hh, int(cy) + r + 1)
        if x0 >= x1 or y0 >= y1:
            continue
        gx = np.arange(x0, x1, dtype=np.float32) - cx
        gy = np.arange(y0, y1, dtype=np.float32) - cy
        k = np.exp(-(gy[:, None] ** 2 + gx[None, :] ** 2) /
                   (2 * sigma * sigma))
        acc_w[y0:y1, x0:x1] += k
        acc_v[y0:y1, x0:x1] += k * float(p['value'])
    seen = acc_w > 1e-3
    if not seen.any():
        return None
    ys, xs = np.nonzero(seen)
    bx0, bx1, by0, by1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    cw, cv = acc_w[by0:by1, bx0:bx1], acc_v[by0:by1, bx0:bx1]
    val = np.where(cw > 1e-6, cv / np.maximum(cw, 1e-6), h.get('vmin', 0))
    lo, hi = float(h['vmin']), float(h['vmax'])
    idx = np.clip(((val - lo) / max(hi - lo, 1e-9) * 255), 0, 255)
    lut = np.array([color_rgb(dict(h, vmin=0.0, vmax=255.0), i)
                    for i in range(256)], np.uint8)
    rgb = lut[idx.astype(np.uint8)]
    # density -> opacity: thin at the edges, solid where clouds pile up
    alpha = (1.0 - np.exp(-cw * 1.2)) * opacity * 255
    rgba = np.dstack([rgb, alpha.astype(np.uint8)])
    img = Image.fromarray(rgba, 'RGBA')
    img = img.resize((img.size[0] * shrink, img.size[1] * shrink),
                     Image.BILINEAR)
    return img, (int(bx0) * shrink, int(by0) * shrink)


def heat_floor(h):
    """Height (z) a 2D heatmap lies at: its points' median z, so each
    floor of a building can have its own map (0 = the ground)."""
    zs = sorted(float(p.get('z') or 0.0) for p in h.get('points') or [])
    return zs[len(zs) // 2] if zs else 0.0


def _heat_grid(h, cells=HEAT_CELLS):
    """((x0, y0, step, nx, ny), {(i, j): ((r, g, b), fade 0-1)}) of a 2D
    heatmap: Gaussian-blended values on a grid, fade towards the edge of
    the measured area. None without points."""
    pts = h.get('points') or []
    if not pts:
        return None
    if h.get('vmin') is None or h.get('vmax') is None:
        vs = [p['value'] for p in pts]
        h = dict(h, vmin=h.get('vmin', min(vs)), vmax=h.get('vmax', max(vs)))
        if h['vmax'] <= h['vmin']:
            h['vmax'] = h['vmin'] + 1.0
    rad = max(float(p.get('radius') or 3.0) for p in pts)
    sigma = rad * 1.2                     # blending width
    reach = rad * 2.5                     # how far the surface extends
    two_s2 = 2 * sigma * sigma
    xs = [p['x'] for p in pts]
    ys = [p['y'] for p in pts]
    x0, x1 = min(xs) - reach, max(xs) + reach
    y0, y1 = min(ys) - reach, max(ys) + reach
    step = max(x1 - x0, y1 - y0) / float(cells)
    nx = int(math.ceil((x1 - x0) / step))
    ny = int(math.ceil((y1 - y0) / step))
    cut = (3 * sigma) ** 2                # ignore points beyond 3 sigma
    vals = {}
    for j in range(ny):
        cy = y0 + (j + 0.5) * step
        row = [p for p in pts if abs(p['y'] - cy) <= 3 * sigma]
        for i in range(nx):
            cx = x0 + (i + 0.5) * step
            num = den = 0.0
            near = float('inf')
            for p in row:
                d2 = (p['x'] - cx) ** 2 + (p['y'] - cy) ** 2
                if d2 < near:
                    near = d2
                if d2 <= cut:
                    w = math.exp(-d2 / two_s2)
                    num += w * p['value']
                    den += w
            near = math.sqrt(near)
            if near > reach or den <= 0:
                continue
            # fade only over the outer part of the reach
            vals[(i, j)] = (color_rgb(h, num / den),
                            min(1.0, (reach - near) / (reach * 0.45)))
    return (x0, y0, step, nx, ny), vals


def heat_surface(h, cells=HEAT_CELLS, bg=None):
    """A continuous 2D heatmap as cells on the ground, for a viewer without
    Pillow: [(x0, y0, x1, y1, '#rrggbb')], neighbours of one colour merged
    into strips, the edge blended into the background bg (r, g, b)."""
    grid = _heat_grid(h, cells)
    if grid is None:
        return []
    (gx0, gy0, step, nx, ny), vals = grid
    out = []
    for j in range(ny):
        for i in range(nx):
            if (i, j) not in vals:
                continue
            rgb, fade = vals[(i, j)]
            if bg is not None and fade < 1.0:
                rgb = _lerp(bg, rgb, fade)
            col = '#%02x%02x%02x' % tuple(min(255, (v + 1) // 3 * 3)
                                          for v in rgb)
            left, bottom = gx0 + i * step, gy0 + j * step
            last = out[-1] if out else None
            if last and last[4] == col and last[1] == bottom and \
                    abs(last[2] - left) < 1e-9:
                out[-1] = (last[0], last[1], left + step, last[3], col)
            else:
                out.append((left, bottom, left + step, bottom + step, col))
    return out


class Heatmaps(object):
    HEATMAP_API = ('heatmap_load', 'heatmap_enable', 'heatmap_list',
                   'heatmap_clear')
    HEATMAP_DIRECT = HEATMAP_API          # Python state only, no shell

    def _init_heatmaps(self):
        self._hlock = threading.Lock()
        self.heatmaps = {}                # name -> heatmap (+ 'enabled')
        for h in self.data.get('heatmaps') or []:
            try:
                self.heatmap_load(h)
            except ApiError as e:
                print('*** simapi: topology heatmap skipped: %s' % e)

    def heatmap_load(self, data, fmt='json', name=None):
        """data: a schema.Heatmap dict, a JSON string, CSV text, or a path
        to a .json / .csv file. Shown at once; returns the heatmap name."""
        h = parse_heatmap(data, fmt, name)
        with self._hlock:
            h['enabled'] = True
            self.heatmaps[h['name']] = h
        return h['name']

    def heatmap_enable(self, enabled=True, name=None):
        """Show or hide one heatmap (name) or all of them (no name)."""
        with self._hlock:
            if name is not None and name not in self.heatmaps:
                raise _bad('no heatmap named %r' % name)
            for n, h in self.heatmaps.items():
                if name is None or n == name:
                    h['enabled'] = bool(enabled)
        return bool(enabled)

    def heatmap_list(self):
        with self._hlock:
            return sorted(self.heatmaps)

    def heatmap_clear(self, name=None):
        with self._hlock:
            if name is None:
                self.heatmaps.clear()
            else:
                self.heatmaps.pop(name, None)

    def viewer_state(self):
        state = super(Heatmaps, self).viewer_state()
        with self._hlock:
            state['heatmaps'] = [dict(h, points=[dict(p, color=color(h, p[
                'value'])) for p in h['points']])
                for h in self.heatmaps.values() if h['enabled']]
        return state


# ==========================================================================
# run time: routines and clock 
# ==========================================================================
# Routines and the day/night clock (D1 task 5).
#
# A routine walks one station along waypoints (schema.Routine). Play modes:
# start (when the simulation starts), after (after_s seconds later), loop
# (start at once, forever), clock (at start_at on the simulated clock, again
# every day with repeat_days), manual (only start_routine()). One routine per
# station; a new one replaces the old.
#
# The engine is one thread ticking every TICK_S. Each running routine has a
# cursor (leg, metres along it, wait); the thread advances it by elapsed
# time x speed and moves the station under NODE_LOCK. When the lock is held
# (an API call) or the station's shell is busy, the move waits for the next
# tick and the station catches up, so the timing stays right.
#
# Paths: create_routine(plan=True) routes every leg with routes.plan_path
# (D2's walls-aware planner) when it is installed; until then legs are
# straight lines (marked "planner": "straight"). Topology routines are
# already wall-free (the editor planned them).
#
# Clock: simulated seconds = base + real seconds x speed. get_clock() /
# set_clock(); set_clock stops ongoing traffic and every routine, then the
# clock-bound routines are scheduled again from the new time.


TICK_S = 0.5
RT_ALL = 'All routines'         # Routines tab: the slider moves every one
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
        pass
    except ImportError:
        try:
            pass
        except ImportError:
            return None
    return plan_path


class Routines(object):
    """Mixin of runtime.Runtime."""

    ROUTINES_API = ('take_control', 'release_control', 'create_routine',
                    'start_routine', 'stop_routine', 'get_routine',
                    'get_clock', 'set_clock', 'play_routines',
                    'seek_routine', 'set_routines_auto')
    ROUTINES_DIRECT = ('get_routine', 'get_clock')

    def _init_routines(self):
        self.routines = {}              # station -> routine state
        self.controlled = set()
        self._rlock = threading.RLock()
        self._engine = None
        self.armed = False              # routines wait for play_routines()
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
                              'generated', 'smooth') if k in r))
            except ApiError as e:
                print('*** simapi: routine of %s skipped (%s)'
                      % (r.get('station'), e.message))

    # ------------------------------------------------------- lifetime ----
    def start(self):
        """Simulation started: start the clock and the engine thread.
        Routines stay waiting until play_routines() (the viewer's
        "Play routines" button)."""
        with self._rlock:
            self.running = True
            self.clock['t0'] = self._now()
            for r in self.routines.values():
                r['state'] = 'waiting'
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
                if self.armed and r['play'] == 'clock' and \
                        r['station'] not in self.controlled:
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
        c = self.get_clock()
        update(server.id, server.directory, clock=c['time'])

    # ------------------------------------------------------- routines ----
    def _plan_leg(self, a, b, plan, r):
        if _dist(a, b) < SAME_POINT_M:
            return [a, b]
        if not plan:
            # waypoints from a file are meant to be wall-free, but the leg
            # from the station to its first point, the loop's way back and
            # hand-picked points may still cross a wall: route those legs
            walls = self.walls() or []
            if not any(wall_crossed(w, a, b) for w in walls
                       if not wall_contains_point(w, a)):
                return [a, b]
            fn = _planner()
            try:
                pts = fn(a, b, walls) if fn is not None else None
            except NotImplementedError:
                pts = None
            if not pts:
                print('*** simapi: %s: no wall-free way from %s to %s, '
                      'walking straight' % (r.get('name'), tuple(
                          round(c, 1) for c in a), tuple(
                          round(c, 1) for c in b)), flush=True)
                return [a, b]
            r['planner'] = 'routes.plan_path (legs through walls)'
            return [tuple(float(c) for c in (list(p) + [0.0])[:3])
                    for p in pts]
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
        if r.get('smooth', True):
            # curves instead of sharp turns; a waypoint where the station
            # pauses (or waits for a time) keeps its corner
            stops = set(index[k] for k, w in enumerate(r['waypoints'])
                        if k < len(index) and (w.get('pause_s') or w.get('at')))
            pts, where = smooth_corners(pts, stops, self.walls() or [])
            index = [where[i] for i in index]
            lap_start = where[lap_start] if lap_start < len(where) else 0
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
             'smooth': options.get('smooth', True) is not False,
             'planner': 'given' if not plan else None,
             'state': 'waiting', 'laps': 0, 'cursor': None,
             'next_start': None, 'position': None}
        self._build_path(r, self._xyz_of(node))
        with self._rlock:
            old = self.routines.get(node.name)
            if old is not None:
                old['state'] = 'stopped'
            self.routines[node.name] = r
            if self.running and self.armed:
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
        options: name, after_s, start_at, repeat_days, smooth (default
        True: curves at the turns). Returns the name."""
        return self._add(station, waypoints, play, speed_mps, plan,
                         options)['name']

    def play_routines(self):
        """Arm the routines: each starts or is scheduled by its play mode
        (start / loop now, after from now, clock at its time; manual ones
        still wait for start_routine). Stations under take_control() are
        skipped. Returns the stations activated."""
        with self._rlock:
            self.armed = True
            out = []
            for name, r in sorted(self.routines.items()):
                if name in self.controlled or r['state'] == 'running':
                    continue
                self._activate(r)
                out.append(name)
            return out

    def seek_routine(self, station, progress):
        """Put the station at a point of its routine: progress 0-1 along the
        path. The routine is paused there (set_routines_auto(True) or
        start_routine() goes on). Returns get_routine()."""
        node, _ = self.node(station, ('station',))
        f = min(1.0, max(0.0, float(progress)))
        with self._rlock:
            r = self.routines.get(node.name)
            if r is None:
                raise ApiError(E_FAILED, '%s has no routine' % node.name)
            path = r['path']
            want, leg, s = f * (r['length_m'] or 0.0), 0, 0.0
            while leg < len(path) - 1:
                seg = _dist(path[leg], path[leg + 1])
                if want <= seg:
                    s = want
                    break
                want -= seg
                leg += 1
            if leg >= len(path) - 1:
                leg, s = max(0, len(path) - 1), 0.0
                xyz = path[-1]
            else:
                a, b = path[leg], path[leg + 1]
                t = s / (_dist(a, b) or 1.0)
                xyz = tuple(a[k] + (b[k] - a[k]) * t for k in range(3))
            r['cursor'] = {'leg': leg, 's': s, 'wait_until': None,
                           'wait_clock': None, 'last': self._now()}
            r['state'], r['next_start'] = 'paused', None
            r['position'] = tuple(xyz)
        self._move_routine(node.name, xyz)
        return self.get_routine(node.name)

    def set_routines_auto(self, on):
        """on: routines walk by themselves (paused ones go on from where
        they are, the others start by their play mode). off: every running
        routine pauses where it is. Returns the stations changed."""
        with self._rlock:
            out = []
            if not on:
                for name, r in sorted(self.routines.items()):
                    if r['state'] in ('running', 'scheduled'):
                        r['state'] = 'paused'
                        out.append(name)
                return out
            self.armed = True
            now = self._now()
            for name, r in sorted(self.routines.items()):
                if name in self.controlled or r['state'] == 'running':
                    continue
                if r['state'] == 'paused' and r.get('cursor'):
                    r['cursor']['last'] = now
                    r['state'] = 'running'
                else:
                    self._activate(r)
                out.append(name)
            return out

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
                'smooth': r.get('smooth', True), 'planner': r['planner'],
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


# ==========================================================================
# run time: VLANs, security, DHCP, firewalls 
# ==========================================================================
# The topology's new sections applied at run time (D1 tasks 6 and 7).
#
#     cfg = apply_sections(net, nd)       # build_network calls it; net.stop() undoes it
#
# Order: SSIDs + security (hostapd, FreeRADIUS) -> switch / AP port VLANs ->
# router VLAN interfaces -> DHCP servers -> firewalls + IP lists -> station
# credentials and DHCP leases -> preplanned commands.
#
# Everything that writes a config is a pure function (tested without root);
# NetConfig only runs them through the Runtime's system seams (_pexec, _run,
# _processes, _kill), so tests replace the system the same way as netops.
#
# Security
# - open / wpa2-psk / wpa3-sae / wpa2-wpa3 / wpa2-enterprise / wpa3-enterprise
#   per SSID; the first SSID of an AP is its radio's main BSS, the others
#   extra BSSes (hostapd "bss=") on the same radio, each on its VLAN's port.
# - Enterprise, internal: hostapd's own EAP server (PEAP / TTLS, MSCHAPv2).
#   Its user file holds only the accounts authdb.decide() allows on that
#   SSID; a watcher rewrites it when the auth DB changes and sends hostapd a
#   SIGHUP, so decisions follow the database at run time.
# - Enterprise, freeradius: FreeRADIUS in the service's host, reached from
#   hostapd (root namespace) through a veth pair; every login runs
#   authdb.py through rlm_exec, so nothing is baked in.


FW_CHAIN = 'WIM-FW'
RADIUS_NET = ('10.254.254.1', '10.254.254.2')   # hostapd side, RADIUS side
RADIUS_LINK = ('wim-rad0', 'wim-rad1')
# Real Internet for a host marked x.uplink (the cloud): a veth to the host
# computer. The cloud host masquerades onto it, so the computer only sees
# UPLINK_NET[1] and needs no route into the simulation (whose 192.168.x
# subnets may sit next to the computer's own LAN); the computer masquerades
# that address out of its default-route interface.
UPLINK_NET = ('10.254.255.1', '10.254.255.2')    # computer side, host side
UPLINK_PLEN = 30
UPLINK_ROOT = 'wim-up0'
UPLINK_FWD = 'WIM-UPLINK-FWD'        # filter FORWARD, before ufw / docker
UPLINK_NAT = 'WIM-UPLINK-NAT'        # nat POSTROUTING
# DNS with the uplink: every simulated device shares the computer's
# /etc/resolv.conf (nameserver 127.0.0.53, systemd-resolved, which exists
# only in the computer's own namespace). The uplink host runs a resolver
# (dnsmasq, forwarding to these servers), and each device gets a private
# /etc/resolv.conf naming it: a bind mount inside the device's own mount
# namespace (mnexec -n), never the computer's.
UPLINK_DNS_DEFAULT = ['1.1.1.1', '9.9.9.9']


def uplink_dns_argv(listen, upstream, base):
    """dnsmasq as a caching DNS forwarder only (no DHCP, no hosts file)."""
    return (['dnsmasq', '--conf-file=/dev/null', '--keep-in-foreground',
             '--no-resolv', '--no-hosts', '--bind-interfaces',
             '--listen-address=%s' % listen, '--cache-size=1000',
             '--log-facility=-', '--pid-file=%s.pid' % base] +
            ['--server=%s' % s for s in upstream])


def same_mount_ns(pid):
    """True when process pid shares this process's mount namespace (a bind
    mount there would change the computer's own files)."""
    try:
        return os.stat('/proc/%d/ns/mnt' % pid).st_ino == \
            os.stat('/proc/self/ns/mnt').st_ino
    except (OSError, TypeError):
        return True                       # unknown: treat as unsafe
PSK = ('wpa2-psk', 'wpa3-sae', 'wpa2-wpa3')
ENTERPRISE = ('wpa2-enterprise', 'wpa3-enterprise')
WATCH_S = 2.0
SIGHUP = getattr(signal, 'SIGHUP', 1)       # tests also run on Windows


# ====================================================== pure: security ====
def security_lines(rec, auth=None, files=None, radius_secret=''):
    """hostapd lines for one SSID record (schema.Ssid)."""
    sec = rec.get('security') or 'open'
    L = []
    if rec.get('hidden'):
        L.append('ignore_broadcast_ssid=1')
    if sec == 'open':
        return L
    L += ['wpa=2', 'rsn_pairwise=CCMP']
    pw = rec.get('passphrase') or ''
    if sec in PSK and len(pw) < 8:
        raise ValueError('SSID %s: the passphrase needs 8 characters or more'
                         % rec.get('ssid'))
    if sec == 'wpa2-psk':
        L += ['wpa_key_mgmt=WPA-PSK', 'wpa_passphrase=%s' % pw]
    elif sec == 'wpa3-sae':
        L += ['wpa_key_mgmt=SAE', 'sae_password=%s' % pw, 'ieee80211w=2']
    elif sec == 'wpa2-wpa3':
        L += ['wpa_key_mgmt=WPA-PSK SAE', 'wpa_passphrase=%s' % pw,
              'sae_password=%s' % pw, 'ieee80211w=1']
    elif sec in ENTERPRISE:
        if not auth:
            raise ValueError('SSID %s: enterprise security needs an auth '
                             'service' % rec.get('ssid'))
        L += ['ieee8021x=1', 'wpa_key_mgmt=%s' % (
            'WPA-EAP-SHA256' if sec == 'wpa3-enterprise' else 'WPA-EAP')]
        if sec == 'wpa3-enterprise':
            L.append('ieee80211w=2')
        if (auth.get('kind') or 'internal') == 'internal':
            L += ['eap_server=1', 'eap_user_file=%s' % files['eap_user'],
                  'ca_cert=%s' % files['ca'], 'server_cert=%s' % files['cert'],
                  'private_key=%s' % files['key']]
        else:
            L += ['own_ip_addr=%s' % RADIUS_NET[0],
                  'auth_server_addr=%s' % RADIUS_NET[1],
                  'auth_server_port=1812',
                  'auth_server_shared_secret=%s' % radius_secret]
    else:
        raise ValueError('SSID %s: unknown security %r' % (rec.get('ssid'),
                                                           sec))
    if rec.get('_ft'):
        L = [('wpa_key_mgmt=' + ft_akms(l.split('=', 1)[1]))
             if l.startswith('wpa_key_mgmt=') else l for l in L]
        L += ft_lines(rec, rec['_ft'])
    return L


# 802.11r (Fast BSS Transition), option "C": one hostapd per AP, as on
# standalone APs (OpenWrt). The APs exchange FT keys (RRB frames, ethertype
# 0x890d / OUI) over a separate network: a Linux bridge FT_BRIDGE in the
# root namespace with one veth per AP. hostapd's bridge= names the AP's
# veth end: it cannot put its Wi-Fi interface there (not a bridge) and
# carries on, as it does with Open vSwitch, using it only for RRB. The OVS
# trunks carry tagged VLANs only, so they could not carry these frames.
FT_BRIDGE = 'wimft0'
FT_AKM = {'WPA-PSK': 'FT-PSK', 'SAE': 'FT-SAE', 'WPA-EAP': 'FT-EAP',
          'WPA-EAP-SHA256': 'FT-EAP'}


def ft_on(nd, rec):
    """802.11r for this SSID record: its own "ft", else the topology's
    "roaming": {"ft": true}; never for open SSIDs (FT needs RSN)."""
    if (rec.get('security') or 'open') == 'open':
        return False
    if 'ft' in rec:
        return bool(rec['ft'])
    return bool(((nd or {}).get('roaming') or {}).get('ft'))


def ft_mobility_domain(ssid):
    """4 hex digits shared by every BSS of the SSID (the roaming area)."""
    return hashlib.sha256(('wim-ft:%s' % ssid).encode()).hexdigest()[:4]


def ft_akms(key_mgmt):
    """'WPA-EAP' -> 'WPA-EAP FT-EAP': FT added, the plain AKM kept so a
    client without 802.11r still joins (mixed mode, as vendors ship)."""
    out = key_mgmt.split()
    for a in list(out):
        ft = FT_AKM.get(a)
        if ft and ft not in out:
            out.append(ft)
    return ' '.join(out)


def ft_lines(rec, ft):
    """hostapd lines of one BSS for 802.11r. ft: {md, key, nas, iface}.
    Wildcard key holders: any AP of the mobility domain holding the shared
    key may pull a client's PMK-R1 (no per-AP lists to keep in step)."""
    psk = (rec.get('security') or '') not in ENTERPRISE
    L = ['mobility_domain=%s' % ft['md'],
         'nas_identifier=%s' % ft['nas'],
         'r0kh=ff:ff:ff:ff:ff:ff * %s' % ft['key'],
         'r1kh=00:00:00:00:00:00 00:00:00:00:00:00 %s' % ft['key'],
         'ft_over_ds=0',                  # over the air: no RRB to the old AP
         'pmk_r1_push=0',                 # pulled on demand (wildcards)
         'bridge=%s' % ft['iface']]
    if psk:
        L.append('ft_psk_generate_local=1')   # no key exchange needed
    return L


def bss_mac(base, i):
    """BSSID of the i-th extra BSS: locally administered, last byte + i."""
    b = [int(x, 16) for x in base.split(':')]
    b[0] |= 0x02
    b[5] = (b[5] + i) % 256
    return ':'.join('%02x' % x for x in b)


_EXTRA_BSS = {}           # AP name -> [bssid override or None] per extra SSID


def install_wmediumd_bss(nd):
    """Give wmediumd every AP's extra SSIDs when it starts.

    wmediumd forwards frames only between the addresses in its start-up
    configuration: the radios Mininet-WiFi created. The 2nd, 3rd... SSID of
    an AP sends from its own BSSID (bss_mac), so its beacons were dropped
    and only the first SSID of each AP could be heard. Adding them at run
    time (w_server.send_add) crashed wmediumd. Instead Mininet-WiFi's call
    that starts wmediumd is wrapped once: each AP's extra BSSIDs are added
    with the AP's position and power, and to the AP's wmIfaces so they
    follow the AP when it moves (Node.set_pos_wmediumd)."""
    _EXTRA_BSS.clear()
    for e in nd.get('accessPoints') or []:
        ssids = (e.get('x') or {}).get('ssids') or []
        if len(ssids) > 1:
            _EXTRA_BSS[e['name']] = [s.get('bssid') for s in ssids[1:]]
    try:
        import mn_wifi.link as mlink
        from mn_wifi.wmediumdConnector import (
            WmediumdIntfRef, w_pos, w_txpower)
    except ImportError:
        return                        # no Mininet-WiFi (tests, editor only)
    original = mlink.WStarter
    if getattr(original, 'wim_bss', False):
        return

    def WStarter(**kw):
        refs = kw.get('intfrefs') or []
        pos = kw.get('pos') or []
        txp = kw.get('txpowers') or []
        aps = kw.get('isnodeaps') or []
        aligned = len(pos) == len(refs) == len(txp)   # interference mode
        seen = set()
        for i, ref in enumerate(list(refs)):
            name = ref.get_station_name()
            if name not in _EXTRA_BSS or name in seen:
                continue
            seen.add(name)                # the AP's first radio only
            node = getattr(ref, '_DynamicIntfRef__sta', None)
            base, intf = ref.get_mac(), ref.get_intf_name()
            if not base:
                continue
            for k, override in enumerate(_EXTRA_BSS[name], 1):
                new = WmediumdIntfRef(name, '%s-%d' % (intf, k),
                                      override or bss_mac(base, k))
                if node is not None:              # for enforce_range
                    node.wim_extra_bss = getattr(node, 'wim_extra_bss',
                                                 []) + [new.get_mac()]
                refs.append(new)
                aps.append(1)
                wm = getattr(node, 'wmIfaces', None)
                if wm is not None:
                    wm.append(new)
                n = wm.index(new) if wm is not None else k
                if aligned:
                    x, y, z = pos[i].sta_pos
                    pos.append(w_pos(new, [float(x) + n, y, z]))
                    txp.append(w_txpower(new, txp[i].sta_txpower))
        return original(**kw)
    WStarter.wim_bss = True
    mlink.WStarter = WStarter


def hostapd_conf(base_lines, intf, ssids, sec_of, base_mac=None):
    """The AP's hostapd file with its SSIDs. base_lines: Mininet-WiFi's
    file (radio settings kept, SSID and security lines replaced)."""
    drop = ('ssid=', 'wpa', 'rsn_pairwise=', 'ieee8021x=', 'eap_', 'ca_cert=',
            'server_cert=', 'private_key=', 'auth_server', 'own_ip_addr=',
            'sae_', 'ieee80211w=', 'ignore_broadcast_ssid=', 'bss=',
            'bssid=', 'ap_isolate=', 'bridge=', 'mobility_domain=',
            'nas_identifier=', 'r0kh=', 'r1kh=', 'r1_key_holder=',
            'pmk_r1_push=', 'ft_', 'rsn_preauth')
    keep, stop = [], False
    for l in base_lines:
        if l.startswith('bss='):           # earlier extra BSSes: rewritten
            stop = True
        if not stop and not l.startswith(drop):
            keep.append(l)
    out = list(keep)
    for i, rec in enumerate(ssids):
        if i:
            name = '%s-%d' % (intf, i)
            out += ['', 'bss=%s' % name]
            mac = rec.get('bssid') or (bss_mac(base_mac, i) if base_mac
                                       else '')
            if mac:
                out.append('bssid=%s' % mac)
        elif rec.get('bssid'):
            out.append('bssid=%s' % rec['bssid'])
        out.append('ssid=%s' % rec['ssid'])
        if rec.get('_isolated'):
            out.append('ap_isolate=1')
        out += sec_of(rec)
    return out


def bss_names(intf, ssids):
    return [intf if i == 0 else '%s-%d' % (intf, i) for i in range(len(ssids))]


HOSTAPD_READY_S = 10       # seconds an AP's SSIDs may take to reach ENABLED


def hostapd_state(status_text):
    """The state= value of `hostapd_cli status` output ('' if absent)."""
    for line in (status_text or '').splitlines():
        k, _, v = line.partition('=')
        if k.strip() == 'state':
            return v.strip()
    return ''


def hostapd_bss_states(status_text, names):
    """{interface: state} for the AP's SSID interfaces, read from the
    `hostapd_cli -i <first interface> status` output: the 2nd, 3rd...
    SSIDs have no control socket of their own (their bss= sections set no
    ctrl_interface), but hostapd lists every BSS it set up as bss[i]=name.
    '' = hostapd does not run that SSID."""
    state = hostapd_state(status_text)
    up = set()
    for line in (status_text or '').splitlines():
        k, _, v = line.partition('=')
        if re.match(r'^bss\[\d+\]$', k.strip()):
            up.add(v.strip())
    return dict((n, state if (n in up or (i == 0 and state)) else '')
                for i, n in enumerate(names))


# NetworkManager managed the 2nd, 3rd... SSID interfaces hostapd creates in
# the root namespace (Ubuntu ships unmanaged-devices=none; Mininet-WiFi marks
# only the radios it creates unmanaged): it switched them to station mode
# ("type managed", NO-CARRIER), so only each AP's first SSID was heard.
# A NetworkManager conf.d drop-in in /run does not help: NM reads /usr/lib,
# then /run, then /etc, so /etc's unmanaged-devices=none wins. NM leaves a
# device alone when udev tags it NM_UNMANAGED=1, whatever its config says:
# a runtime-only udev rule (/run, gone at reboot, removed at stop) tags the
# simulated Wi-Fi interfaces as they appear.
NM_UDEV_RULE = '/run/udev/rules.d/99-wim-hwsim-nm-unmanaged.rules'
NM_UDEV_TEXT = ('# written by wifi-intelligent-mininet for one simulation\n'
                'ACTION=="add|change", SUBSYSTEM=="net", KERNEL=="*-wlan*", '
                'ENV{NM_UNMANAGED}="1"\n'
                'ACTION=="add|change", SUBSYSTEM=="net", '
                'ENV{ID_NET_DRIVER}=="mac80211_hwsim", '
                'ENV{NM_UNMANAGED}="1"\n'
                # the 802.11r key network (FT_BRIDGE and its veths)
                'ACTION=="add|change", SUBSYSTEM=="net", '
                'KERNEL=="wimft*|*-ft|*-ftb", ENV{NM_UNMANAGED}="1"\n')


def nm_unmanage_hwsim(run):
    """Install NM_UDEV_RULE when NetworkManager runs. run(argv) -> (out,
    err, code) in the root namespace. Returns a cleanup function, or None
    when NetworkManager is not in use."""
    if not shutil.which('nmcli') or not shutil.which('udevadm'):
        return None
    if run(['nmcli', '-t', '-f', 'RUNNING', 'general'])[0].strip() != \
            'running':
        return None
    try:
        os.makedirs(os.path.dirname(NM_UDEV_RULE), exist_ok=True)
        with open(NM_UDEV_RULE, 'w') as fh:
            fh.write(NM_UDEV_TEXT)
    except OSError:
        return None
    run(['udevadm', 'control', '--reload-rules'])

    def undo():
        try:
            os.remove(NM_UDEV_RULE)
        except OSError:
            pass
        run(['udevadm', 'control', '--reload-rules'])
    return undo


def iw_type(info_text):
    """The interface type in `iw dev <intf> info` output ('' if absent)."""
    m = re.search(r'^\s*type\s+(.+?)\s*$', info_text or '', re.M)
    return m.group(1) if m else ''


def extra_bss_intfs(intf):
    """Interfaces of an AP radio's 2nd, 3rd... SSIDs that exist now
    (<intf>-1, <intf>-2...), root namespace."""
    pat = re.compile(r'^%s-\d+$' % re.escape(intf))
    try:
        return sorted(n for n in os.listdir('/sys/class/net') if pat.match(n))
    except OSError:
        return []


def eap_user_file(db, ssid):
    """hostapd eap_user: phase 1 PEAP / TTLS for anyone, phase 2 only for
    the accounts the rules allow on this SSID (passwords must be clear
    text: MSCHAPv2)."""
    lines = ['* PEAP,TTLS']
    for a in db.accounts():
        ident, pw = a.get('identity'), a.get('password') or ''
        if not ident or pw.startswith('pbkdf2_sha256$'):
            continue
        if db.decide(ident, ssid)['allow']:
            lines.append('"%s" MSCHAPV2,TTLS-MSCHAPV2,TTLS-PAP "%s" [2]' % (
                ident.replace('"', ''), pw.replace('"', '')))
    return '\n'.join(lines) + '\n'


# busybox udhcpc applies a lease through a script. Ubuntu's busybox-static
# ships /usr/share/udhcpc/default.script, Arch's busybox none: the
# simulation writes its own and passes it with -s. DNS is left alone (the
# stations share the host's /etc/resolv.conf).
UDHCPC_SCRIPT = """#!/bin/sh
case "$1" in
  deconfig)
    ip -4 addr flush dev "$interface" scope global
    ip link set "$interface" up ;;
  bound|renew)
    ip -4 addr flush dev "$interface" scope global
    ip addr add "$ip/${mask:-24}" ${broadcast:+broadcast "$broadcast"} \\
        dev "$interface"
    [ -n "$router" ] && ip -4 route replace default \\
        via "${router%% *}" dev "$interface"
    echo "lease $ip/${mask:-24} router ${router:-none}" ;;
esac
exit 0
"""
DHCP_SETTLE_S = 1.0              # a server that cannot start dies by then
WHOLE_DEVICE_DHCP = ('kea', 'isc-dhcpd')   # bind UDP 67 on every address


def dhcp_device_conflicts(nd):
    """Problems of DHCP servers sharing one device: Kea and ISC dhcpd hold
    UDP port 67 for the whole device, so beside another server only one of
    them answers (dnsmasq and udhcpd bind per interface and can share)."""
    by_node, out = {}, []
    for d in nd.get('dhcp') or []:
        by_node.setdefault(d.get('node'), []).append(d)
    for name, ds in sorted(by_node.items(), key=lambda kv: str(kv[0])):
        greedy = sorted(set(d.get('software') for d in ds
                            if d.get('software') in WHOLE_DEVICE_DHCP))
        if greedy and len(ds) > 1:
            out.append(
                'DHCP %s run on the same device %s; %s hold%s UDP port 67 '
                'for the whole device, so only one of them can answer: put '
                'each on its own device' % (
                    ' and '.join('%s (%s)' % (d.get('name'),
                                              d.get('software') or 'dnsmasq')
                                 for d in ds), name, ' and '.join(greedy),
                    's' if len(greedy) == 1 else ''))
    return out


def ssid_records(nd):
    """[(SSID record, AP name)] of every AP, in topology order."""
    return [(s, e['name']) for e in nd.get('accessPoints') or []
            for s in (e.get('x') or {}).get('ssids') or [] if s.get('ssid')]


def station_candidates(nd, entry):
    """[(SSID record, AP name)] a station may join, best first.

    - Preferred SSID (credentials): only that SSID (the linked AP's copy
      first).
    - Otherwise the first SSID of the AP its Wi-Fi link goes to, then, with
      auto-connect on (credentials "auto", on by default), every SSID it can
      join: a PSK / SAE passphrase equal to its password, an enterprise SSID
      when it has an identity, any open SSID; nearest AP first, fitting
      credentials before open. wpa_supplicant then connects only when the
      station is not connected, to the strongest in range, and searches
      again when it loses the signal."""
    recs = ssid_records(nd)
    cred = (entry.get('x') or {}).get('credentials') or {}
    link = next((l['node2'] for l in nd.get('links') or []
                 if l.get('type') == 'wifi' and l.get('node1') ==
                 entry.get('name')), None)
    if cred.get('ssid'):
        same = [(s, ap) for s, ap in recs if s['ssid'] == cred['ssid']]
        same.sort(key=lambda r: r[1] != link)
        return same
    out = [r for r in recs if r[1] == link][:1]
    if cred.get('auto', True) is False:
        return out

    def fits(s):
        sec = s.get('security') or 'open'
        if sec.endswith('enterprise'):
            return bool(cred.get('identity'))
        if sec != 'open':
            return bool(cred.get('password')) and \
                s.get('passphrase') == cred.get('password')
        return False

    def pos(e):
        try:
            return [float(v) for v in str((e.get('params') or {}).get(
                'position') or '').split(',')[:3]]
        except ValueError:
            return None
    here = pos(entry)
    where = dict((e['name'], pos(e)) for e in nd.get('accessPoints') or [])

    def dist(ap):
        there = where.get(ap)
        if not here or not there or len(here) != len(there):
            return float('inf')
        return math.dist(here, there)
    ranked = sorted(
        ((0 if fits(s) else 1, dist(ap), i, s, ap)
         for i, (s, ap) in enumerate(recs)
         if fits(s) or (s.get('security') or 'open') == 'open'),
        key=lambda r: r[:3])
    for *_, s, ap in ranked:
        if (s, ap) not in out:
            out.append((s, ap))
    return out


def station_ssid(nd, entry):
    """(SSID record, AP name) a station tries first, or (None, None)."""
    found = station_candidates(nd, entry)
    return found[0] if found else (None, None)


def dhcp_vlan_names(nd):
    """VLAN names served by a DHCP server: a VLAN names its server
    (vlan.dhcp, what the editor saves) or a server names its VLAN."""
    nodes = set(e.get('name') for g in ('hosts', 'stations', 'cars',
                                         'switches', 'accessPoints')
                for e in nd.get(g) or [])
    # a server on a missing node never starts: its clients keep a static IP
    dhcp = [d for d in nd.get('dhcp') or [] if d.get('node') in nodes]
    names = set(d['name'] for d in dhcp if d.get('name'))
    return set(d['vlan'] for d in dhcp if d.get('vlan')) | set(
        v['name'] for v in nd.get('vlans') or []
        if v.get('name') and v.get('dhcp') in names)


def dhcp_untagged(nd):
    """True when a DHCP server serves the untagged network: it names no
    VLAN and no VLAN names it (DHCP without VLANs)."""
    nodes = set(e.get('name') for g in ('hosts', 'stations', 'cars',
                                         'switches', 'accessPoints')
                for e in nd.get(g) or [])
    named = set(v.get('dhcp') for v in nd.get('vlans') or [] if v.get('dhcp'))
    return any(d.get('node') in nodes and not d.get('vlan') and
               d.get('name') not in named for d in nd.get('dhcp') or [])


def dhcp_station_names(nd):
    """Stations / cars without a static IP that get one from DHCP: on a
    VLAN with a server, or (a server on the untagged network) on an SSID
    without VLAN or joined without any SSID set in the editor."""
    vlans = dhcp_vlan_names(nd)
    untagged = dhcp_untagged(nd)
    out = set()
    for e in (nd.get('stations') or []) + (nd.get('cars') or []):
        if (e.get('params') or {}).get('ip'):
            continue
        cands = station_candidates(nd, e)
        if any(rec.get('vlan') in vlans for rec, _ in cands):
            out.add(e['name'])
        elif untagged and (not cands or any(not rec.get('vlan')
                                            for rec, _ in cands)):
            out.add(e['name'])
    return out


def supplicant_network(rec, cred, priority=0):
    """One wpa_supplicant network block for SSID rec with cred."""
    sec = rec.get('security') or 'open'

    def km(akm):                  # 802.11r when the SSID offers it
        return ft_akms(akm) if rec.get('_ft') else akm
    n = ['ssid="%s"' % rec['ssid'], 'scan_ssid=1']
    if priority:
        n.append('priority=%d' % priority)
    pw = (cred or {}).get('password') or rec.get('passphrase') or ''
    if sec == 'open':
        n.append('key_mgmt=NONE')
    elif sec == 'wpa2-psk':
        n += ['key_mgmt=%s' % km('WPA-PSK'), 'psk="%s"' % pw]
    elif sec in ('wpa3-sae', 'wpa2-wpa3'):
        n += ['key_mgmt=%s' % km('SAE'), 'sae_password="%s"' % pw,
              'ieee80211w=2']
    else:
        n += ['key_mgmt=%s' % km('WPA-EAP-SHA256' if sec == 'wpa3-enterprise'
                                 else 'WPA-EAP'),
              'eap=%s' % (rec.get('eap') or 'peap').upper(),
              'identity="%s"' % (cred or {}).get('identity', ''),
              'password="%s"' % pw, 'phase2="auth=MSCHAPV2"']
        if sec == 'wpa3-enterprise':
            n.append('ieee80211w=2')
    return 'network={\n%s\n}\n' % '\n'.join('    ' + l for l in n)


def supplicant_conf(recs, cred, ctrl='/var/run/wpa_supplicant'):
    """wpa_supplicant file for a station: one SSID record, or a list (best
    first: higher priority). Each SSID appears once; wpa_supplicant picks
    the strongest access point that carries it."""
    if isinstance(recs, dict):
        recs = [recs]
    seen, blocks = set(), []
    for i, rec in enumerate(recs):
        if rec['ssid'] in seen:
            continue
        seen.add(rec['ssid'])
        blocks.append(supplicant_network(rec, cred, len(recs) - i
                                         if len(recs) > 1 else 0))
    return 'ctrl_interface=%s\n%s' % (ctrl, ''.join(blocks))


FREERADIUS_DIRS = ('/etc/freeradius/3.0',     # Debian / Ubuntu
                   '/etc/raddb')               # Arch, Fedora, upstream


def freeradius_layout(conf_dirs=FREERADIUS_DIRS, which=shutil.which):
    """(config folder, program) of the installed FreeRADIUS: Debian /
    Ubuntu ship /etc/freeradius/3.0 and "freeradius", Arch and Fedora
    /etc/raddb and "radiusd". FREERADIUS_CONFIG overrides the folder."""
    src = os.environ.get('FREERADIUS_CONFIG') or next(
        (d for d in conf_dirs if os.path.isdir(d)), None)
    prog = next((p for p in ('freeradius', 'radiusd') if which(p)), None)
    if not src or not prog:
        raise ValueError('FreeRADIUS is not installed (no %s, no '
                         'freeradius / radiusd program)'
                         % ' or '.join(conf_dirs))
    return src, prog


def freeradius_user(radiusd_conf):
    """User FreeRADIUS switches to ("user = freerad" on Debian), or None
    when it keeps the user that started it (root, Arch's default)."""
    try:
        with open(radiusd_conf) as fh:
            for line in fh:
                m = re.match(r'\s*user\s*=\s*(\S+)', line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return None


def freeradius_files(conf_dir, db_path, vlans_path, secret, certs,
                     python=None, script=None):
    """{relative path: text} for a minimal FreeRADIUS 3 configuration:
    PEAP / MSCHAPv2, every inner login decided by authdb.py (rlm_exec).
    script / db_path must be readable by the freerad user FreeRADIUS runs
    as: start_radius passes copies inside the simulation's work folder."""
    py = python or sys.executable
    script = script or os.path.join(conf_dir, 'authdb.py')

    def ex(name, cmd, out):
        return ('exec %s {\n    wait = yes\n    program = "%s %s %s %s %s"\n'
                '    input_pairs = request\n    output_pairs = %s\n'
                '    shell_escape = yes\n    timeout = 10\n}\n' % (
                    name, py, script, cmd, db_path, vlans_path, out))
    return {
        'clients.conf': 'client hostapd {\n    ipaddr = %s\n    secret = %s\n'
                        '}\n' % (RADIUS_NET[0], secret),
        'mods-enabled/authdb': ex('authdb_authorize', 'radius-authorize',
                                  'control') +
        ex('authdb_vlan', 'radius-post-auth', 'reply'),
        'mods-enabled/always': None,          # symlinks to mods-available
        'mods-enabled/mschap': None,
        'mods-enabled/eap': '''eap {
    default_eap_type = peap
    tls-config wim {
        private_key_file = "%(key)s"
        certificate_file = "%(cert)s"
        ca_file = "%(ca)s"
    }
    peap {
        tls = wim
        default_eap_type = mschapv2
        copy_request_to_tunnel = yes
        use_tunneled_reply = yes
        virtual_server = wim-inner
    }
    mschapv2 {
    }
}
''' % certs,
        'sites-enabled/wim': '''server wim {
    listen {
        type = auth
        ipaddr = %s
        port = 1812
    }
    authorize {
        eap
    }
    authenticate {
        eap
    }
}
server wim-inner {
    authorize {
        authdb_authorize
        mschap
        eap
    }
    authenticate {
        Auth-Type MS-CHAP {
            mschap
        }
        eap
    }
    post-auth {
        authdb_vlan
    }
}
''' % RADIUS_NET[1]}


# ========================================================= pure: VLANs ====
def vlan_by_name(nd):
    return dict((v.get('name'), v) for v in nd.get('vlans') or [])


def ovs_port_cmd(port, pv):
    """ovs-vsctl argv for one port (schema.PortVlan)."""
    if pv.get('mode') == 'trunk':
        trunks = ','.join(str(int(v)) for v in pv.get('trunks') or [])
        return ['ovs-vsctl', '--timeout=5', 'set', 'Port', port,
                'vlan_mode=trunk', 'trunks=%s' % trunks]
    return ['ovs-vsctl', '--timeout=5', 'set', 'Port', port,
            'vlan_mode=access', 'tag=%d' % int(pv['vlan'])]


def router_plan(nd, router, intf, port_mode):
    """[(argv)] that give the router its gateway on every VLAN it routes:
    VLAN subinterfaces on a trunk port, extra addresses on an access one."""
    cmds = [['sysctl', '-w', 'net.ipv4.ip_forward=1']]
    for v in nd.get('vlans') or []:
        if v.get('router') != router or not v.get('subnet'):
            continue
        net = ipaddress.ip_network(v['subnet'], strict=False)
        gw = v.get('gateway') or str(net.network_address + 1)
        addr = '%s/%d' % (gw, net.prefixlen)
        if port_mode == 'trunk':
            sub = vlan_intf(intf, v)
            cmds += [['ip', 'link', 'add', 'link', intf, 'name', sub, 'type',
                      'vlan', 'id', str(int(v['id']))],
                     ['ip', 'addr', 'replace', addr, 'dev', sub],
                     ['ip', 'link', 'set', sub, 'up']]
        else:
            cmds.append(['ip', 'addr', 'replace', addr, 'dev', intf])
    return cmds


def vlan_intf(intf, v):
    """Name of a VLAN subinterface (Linux names stop at 15 characters)."""
    return ('%s.%d' % (intf, int(v['id'])))[-15:]


# ========================================================== pure: DHCP ====
def dhcp_setup(d, vlan, intf, work, own=None):
    """(argv, {path: text}) to run one DhcpServer on interface intf.
    own: the server's address with prefix ("192.168.30.10/24"): without a
    VLAN or a range it serves its own network (DHCP without VLANs)."""
    net = ipaddress.ip_network(vlan['subnet'], strict=False) if vlan and \
        vlan.get('subnet') else None
    if net is None and not d.get('range') and own:
        net = ipaddress.ip_interface(own).network
    rng = d.get('range') or []
    if len(rng) != 2:
        if net is None:
            raise ValueError('DHCP %s: needs a range, a VLAN subnet or an '
                             'address on its host' % d.get('name'))
        hosts = list(net.hosts())
        rng = [str(hosts[min(99, len(hosts) // 2)]), str(hosts[-2])]
    if net is None:
        net = ipaddress.ip_network(rng[0] + '/24', strict=False)
    gw = d.get('gateway') or (vlan or {}).get('gateway') or \
        str(net.network_address + 1)
    dns = d.get('dns') or [gw]
    lease = int(d.get('lease_s') or 3600)
    static = d.get('static') or {}
    sw = d.get('software') or 'dnsmasq'
    base = os.path.join(work, 'dhcp-%s' % d.get('name', 'dhcp'))
    files = {}
    if sw == 'dnsmasq':
        argv = ['dnsmasq', '--conf-file=/dev/null', '--keep-in-foreground',
                '--port=0', '--bind-interfaces', '--interface=%s' % intf,
                '--except-interface=lo', '--dhcp-authoritative',
                '--dhcp-leasefile=%s.leases' % base, '--log-facility=-',
                # own pid file: the default /var/run/dnsmasq.pid is shared by
                # every server (and a system dnsmasq), so all but one died
                '--pid-file=%s.pid' % base,
                '--dhcp-range=%s,%s,%s,%ds' % (rng[0], rng[1], net.netmask,
                                               lease),
                '--dhcp-option=option:router,%s' % gw,
                '--dhcp-option=option:dns-server,%s' % ','.join(dns)]
        argv += ['--dhcp-host=%s,%s' % (m, ip) for m, ip in static.items()]
        files[base + '.leases'] = ''
    elif sw == 'udhcpd':
        conf = ['start %s' % rng[0], 'end %s' % rng[1], 'interface %s' % intf,
                'lease_file %s.leases' % base, 'opt router %s' % gw,
                'opt subnet %s' % net.netmask, 'opt dns %s' % ' '.join(dns),
                'opt lease %d' % lease]
        conf += ['static_lease %s %s' % kv for kv in static.items()]
        files[base + '.conf'] = '\n'.join(conf) + '\n'
        files[base + '.leases'] = ''
        argv = ['busybox', 'udhcpd', '-f', base + '.conf']
    elif sw == 'kea':
        cfg = {'Dhcp4': {
            'interfaces-config': {'interfaces': [intf]},
            'lease-database': {'type': 'memfile', 'persist': True,
                               'name': base + '.leases'},
            'valid-lifetime': lease,
            'subnet4': [{'id': 1, 'subnet': str(net),
                         'pools': [{'pool': '%s - %s' % tuple(rng)}],
                         'option-data': [
                             {'name': 'routers', 'data': gw},
                             {'name': 'domain-name-servers',
                              'data': ', '.join(dns)}],
                         'reservations': [{'hw-address': m, 'ip-address': ip}
                                          for m, ip in static.items()]}],
            'loggers': [{'name': 'kea-dhcp4', 'severity': 'INFO',
                         'output-options': [{'output': 'stdout'}]}]}}
        files[base + '.json'] = json.dumps(cfg, indent=2)
        # Kea 3 keeps lease, pid and lock files only in these directories;
        # on Ubuntu AppArmor allows the work folder (install_deps.sh).
        argv = ['env', 'KEA_DHCP_DATA_DIR=%s' % work,
                'KEA_PIDFILE_DIR=%s' % work, 'KEA_LOCKFILE_DIR=%s' % work,
                'kea-dhcp4', '-c', base + '.json']
    elif sw == 'isc-dhcpd':
        conf = ['authoritative;', 'default-lease-time %d;' % lease,
                'max-lease-time %d;' % lease,
                'subnet %s netmask %s {' % (net.network_address, net.netmask),
                '  range %s %s;' % tuple(rng),
                '  option routers %s;' % gw,
                '  option domain-name-servers %s;' % ', '.join(dns), '}']
        for i, (m, ip) in enumerate(static.items()):
            conf.append('host static%d { hardware ethernet %s; '
                        'fixed-address %s; }' % (i, m, ip))
        files[base + '.conf'] = '\n'.join(conf) + '\n'
        files[base + '.leases'] = ''
        argv = ['dhcpd', '-d', '-4', '-cf', base + '.conf', '-lf',
                base + '.leases', '-pf', base + '.pid', intf]
    else:
        raise ValueError('DHCP %s: unknown software %r' % (d.get('name'), sw))
    return argv, files


# ====================================================== pure: firewall ====
def _addr(spec, nd, ips):
    """'any' / CIDR / node name / vlan:<name> -> iptables address or None."""
    if not spec or spec == 'any':
        return None
    if spec.startswith('vlan:'):
        v = vlan_by_name(nd).get(spec[5:])
        if not v or not v.get('subnet'):
            raise ValueError('firewall: unknown VLAN %s' % spec)
        return str(ipaddress.ip_network(v['subnet'], strict=False))
    if spec in ips:
        return ips[spec]
    sta = next((e for g in ('stations', 'cars') for e in nd.get(g) or []
                if e.get('name') == spec), None)
    if sta is not None:                  # DHCP station: no address yet
        rec, _ = station_ssid(nd, sta)
        v = vlan_by_name(nd).get((rec or {}).get('vlan'))
        if v and v.get('subnet'):
            return str(ipaddress.ip_network(v['subnet'], strict=False))
        raise ValueError('firewall: %s has no address yet (DHCP) and its '
                         'VLAN has no subnet' % spec)
    ipaddress.ip_network(spec, strict=False)      # raises on garbage
    return spec


def firewall_rules(fw, nd, ips):
    """iptables -A argument lists for chain FW_CHAIN (schema.Firewall)."""
    act = {'accept': 'ACCEPT', 'drop': 'DROP', 'reject': 'REJECT'}
    # Answers first (most packets of a flow stop at rule 2), then packets
    # conntrack cannot place (out-of-window TCP, stray RSTs, scans): never
    # useful, dropped before any accept rule can let them through.
    out = [['-i', 'lo', '-j', 'ACCEPT'],
           ['-m', 'conntrack', '--ctstate', 'ESTABLISHED,RELATED', '-j',
            'ACCEPT'],
           ['-m', 'conntrack', '--ctstate', 'INVALID', '-j', 'DROP']]
    for r in fw.get('rules') or []:
        a = []
        src, dst = _addr(r.get('src'), nd, ips), _addr(r.get('dst'), nd, ips)
        if src:
            a += ['-s', src]
        if dst:
            a += ['-d', dst]
        proto = r.get('proto') or 'any'
        if proto != 'any':
            a += ['-p', proto]
            if r.get('port') and proto in ('tcp', 'udp'):
                a += ['--dport', str(r['port']).replace('-', ':')]
        if r.get('comment'):
            a += ['-m', 'comment', '--comment', str(r['comment'])[:200]]
        out.append(a + ['-j', act.get(r.get('action') or 'accept', 'ACCEPT')])
    out.append(['-j', 'DROP' if fw.get('default') == 'drop' else 'ACCEPT'])
    return out


# ========================================================== pure: NAT ====
def _expand_pool(items, limit=64):
    """Public pool entries ("a", "a-b") -> addresses (at most limit)."""
    out = []
    for it in items or []:
        a, _, b = str(it).partition('-')
        lo = ipaddress.ip_address(a.strip())
        hi = ipaddress.ip_address(b.strip()) if b else lo
        while lo <= hi and len(out) < limit:
            out.append(str(lo))
            lo += 1
    return out


def nat_inside(nat, nd, ips):
    """Inside networks of a NAT entry as CIDRs (blank: every VLAN subnet
    the router routes)."""
    items = nat.get('inside') or ['vlan:%s' % v['name']
                                  for v in nd.get('vlans') or []
                                  if v.get('router') == nat.get('router')
                                  and v.get('subnet') and v.get('name')]
    return [a for a in (_addr(i, nd, ips) for i in items) if a]


def nat_plan(nat, nd, ips, outside):
    """(addresses to add on the outside interface, iptables argv lists)
    for one NAT entry on its router. Chains: WIM-NAT-PRE / WIM-NAT-POST
    (nat table), WIM-NAT-FWD (filter FORWARD, before the firewall)."""
    mode = nat.get('mode') or 'pat'
    inside = nat_inside(nat, nd, ips)
    adds, rules = [], []
    post = ['-t', 'nat', '-A', 'WIM-NAT-POST']
    pre = ['-t', 'nat', '-A', 'WIM-NAT-PRE']
    fwd = ['-A', 'WIM-NAT-FWD']
    if mode == 'pat':
        pub = nat.get('public_ip')
        if pub:
            adds.append(pub)
        for src in inside:
            rules.append(post + ['-s', src, '-o', outside, '-j'] + (
                ['SNAT', '--to-source', pub] if pub else ['MASQUERADE']))
    elif mode == 'dynamic':
        pool = _expand_pool(nat.get('pool'))
        if not pool:
            raise ValueError('NAT %s: dynamic mode needs a public pool'
                             % nat.get('name'))
        adds += pool
        rng = pool[0] if len(pool) == 1 else '%s-%s' % (pool[0], pool[-1])
        for src in inside:
            rules.append(post + ['-s', src, '-o', outside, '-j', 'SNAT',
                                 '--to-source', rng])
    else:                                                   # static 1:1
        for inner, pub in (nat.get('static') or {}).items():
            ip = _addr(inner, nd, ips)
            if not ip:
                continue
            ip = ip.split('/')[0]
            adds.append(pub)
            rules += [post + ['-s', ip, '-o', outside, '-j', 'SNAT',
                              '--to-source', pub],
                      pre + ['-i', outside, '-d', pub, '-j', 'DNAT',
                             '--to-destination', ip],
                      fwd + ['-i', outside, '-d', ip, '-j', 'ACCEPT']]
    for f in nat.get('forwards') or []:
        ip = _addr(f.get('to'), nd, ips)
        if not ip:
            raise ValueError('NAT %s: forward %s/%s has no inside server'
                             % (nat.get('name'), f.get('proto'),
                                f.get('port')))
        ip = ip.split('/')[0]
        proto = f.get('proto') or 'tcp'
        port = str(f.get('port') or '').replace('-', ':')
        to_port = str(f.get('to_port') or '')
        dest = ip + (':' + to_port if to_port else '')
        rules += [pre + ['-i', outside, '-p', proto, '--dport', port, '-j',
                         'DNAT', '--to-destination', dest] +
                  (['-m', 'comment', '--comment', str(f['comment'])[:200]]
                   if f.get('comment') else []),
                  fwd + ['-i', outside, '-p', proto, '-d', ip, '--dport',
                         (to_port or port).replace('-', ':'), '-m',
                         'conntrack', '--ctstate', 'DNAT', '-j', 'ACCEPT']]
    return adds, rules


def dmz_rules(nd, router):
    """FORWARD rules (chain WIM-DMZ) on a router: DMZ VLANs may not open
    connections to its other VLANs (answers still pass)."""
    vl = [v for v in nd.get('vlans') or []
          if v.get('router') == router and v.get('subnet')]
    out = []
    for d in (v for v in vl if v.get('dmz')):
        for o in vl:
            if o is d or o.get('dmz'):
                continue
            out.append(['-A', 'WIM-DMZ', '-s', d['subnet'], '-d',
                        o['subnet'], '-m', 'conntrack', '--ctstate', 'NEW',
                        '-j', 'DROP'])
    return out


def _in_net(ip, cidr):
    try:
        return ipaddress.ip_address(ip) in ipaddress.ip_network(cidr,
                                                                strict=False)
    except ValueError:
        return False


def policy_verdict(nd, ips, src, dst, router_nets, proto='icmp', port=None):
    """Why the topology's own policy drops a NEW packet src -> dst, or None
    when it lets it through. Used by the startup validator so a ping that
    the firewall is meant to drop reads BLOCKED, not FAIL.

    router_nets: {device: [ip_interface]} of the devices that route (their
    addresses). A firewall filters a packet when it is addressed to the
    firewall (INPUT), or when it routes it: src is on one of its subnets
    and dst is not on the same subnet as src (FORWARD). Same order as the
    chains on the router: DMZ block (WIM-DMZ), then the rules (WIM-FW)."""
    fws = list(nd.get('firewalls') or [])
    for g in ('hosts', 'stations', 'accessPoints', 'switches'):
        for e in nd.get(g) or []:
            fw = (e.get('x') or {}).get('firewall')
            if fw:
                fws.append(dict(fw, node=e['name']))
    vlans = nd.get('vlans') or []
    for v in vlans:                       # isolated VLAN (isolation_flows)
        if v.get('isolated') and v.get('subnet') and \
                _in_net(src, v['subnet']) and _in_net(dst, v['subnet']) and \
                v.get('gateway') not in (src, dst):
            return 'VLAN %s isolates its clients' % v.get('name')
    for name, mine in router_nets.items():
        own = any(str(i.ip) == dst for i in mine)
        nets = [i.network for i in mine]
        sn = next((n for n in nets if _in_net(src, n)), None)
        mine_src = any(str(i.ip) == src for i in mine)   # OUTPUT: open
        routed = sn is not None and not _in_net(dst, sn) and not own \
            and not mine_src
        if not (own or routed):
            continue
        if routed:
            for d in (v for v in vlans if v.get('dmz') and
                      v.get('router') == name and v.get('subnet')):
                if _in_net(src, d['subnet']) and any(
                        _in_net(dst, o['subnet']) for o in vlans
                        if o is not d and not o.get('dmz') and
                        o.get('router') == name and o.get('subnet')):
                    return '%s: DMZ %s may not open connections inward' % (
                        name, d.get('name'))
        for fw in fws:
            if fw.get('node') != name:
                continue
            if not (fw.get('rules') or fw.get('default') == 'drop'):
                continue
            verdict = None
            for k, r in enumerate(fw.get('rules') or [], 1):
                try:
                    s = _addr(r.get('src'), nd, ips)
                    t = _addr(r.get('dst'), nd, ips)
                except ValueError:
                    continue
                if s and not _in_net(src, s):
                    continue
                if t and not _in_net(dst, t):
                    continue
                rp = r.get('proto') or 'any'
                if rp != 'any' and rp != proto:
                    continue
                if r.get('port') and rp in ('tcp', 'udp'):
                    lo, _, hi = str(r['port']).partition('-')
                    if port is None or not (int(lo) <= int(port) <=
                                            int(hi or lo)):
                        continue
                verdict = (r.get('action') or 'accept', k, r.get('comment'))
                break
            if verdict is None:
                verdict = (fw.get('default') or 'accept', 0, 'default policy')
            action, k, why = verdict
            if action in ('drop', 'reject'):
                return '%s firewall %s %s%s' % (
                    name, 'rule %d' % k if k else 'default', action,
                    ' (%s)' % why if why else '')
    return None


ISO_COOKIE = '0x57494d49'          # "WIMI": client-isolation flows
PRIO_ISO_ALLOW, PRIO_ISO_DROP = 64600, 64500


def isolation_flows(nd):
    """OpenFlow rules that keep the clients of an isolated VLAN apart on
    the switches. hostapd's ap_isolate only stops traffic between clients
    of one AP; two guests on different APs still met through the wired
    switch (a guest pinged another guest). Same-subnet IP and ARP are
    dropped unless the gateway is one end, so DHCP (0.0.0.0 / broadcast)
    and the way out through the router keep working."""
    out = []
    for v in nd.get('vlans') or []:
        if not v.get('isolated') or not v.get('subnet'):
            continue
        net = str(ipaddress.ip_network(v['subnet'], strict=False))
        gw = v.get('gateway')
        if gw:
            out += ['priority=%d,ip,nw_src=%s,nw_dst=%s,actions=NORMAL'
                    % (PRIO_ISO_ALLOW, net, gw),
                    'priority=%d,ip,nw_src=%s,actions=NORMAL'
                    % (PRIO_ISO_ALLOW, gw),
                    'priority=%d,arp,arp_tpa=%s,actions=NORMAL'
                    % (PRIO_ISO_ALLOW, gw),
                    'priority=%d,arp,arp_spa=%s,actions=NORMAL'
                    % (PRIO_ISO_ALLOW, gw)]
        out += ['priority=%d,ip,nw_src=%s,nw_dst=%s,actions=drop'
                % (PRIO_ISO_DROP, net, net),
                'priority=%d,arp,arp_spa=%s,arp_tpa=%s,actions=drop'
                % (PRIO_ISO_DROP, net, net)]
    return out


# ================================================================ apply ====
class NetConfig(object):
    """Applies the sections on a built network; stop() undoes what lives
    outside the nodes (processes, root-namespace links, temp files)."""

    def __init__(self, net, nd, rt=None, work=None):
        self.net, self.nd = net, nd
        if rt is None:
            rt = Runtime(net, data=nd)
        self.rt = rt
        self.work = work or tempfile.mkdtemp(prefix='wim-config-')
        os.makedirs(self.work, exist_ok=True)
        os.chmod(self.work, 0o700)          # secrets and EAP users live here
        self.procs = []                   # (node, Popen)
        self.cleanups = []                # fn()
        self.problems = []
        self.hostapd = {}                 # ap name -> (conf, ssids, intf)
        self.failed_aps = {}              # ap name -> {bss intf: state}
        self.radius_secret = ''
        self._ft_keys = {}                # ssid -> shared FT key (per run)
        self._ft_ports = {}               # ap name -> its FT veth end
        self._watch = None
        self._stop = threading.Event()
        self._db_stamp = None

    # -- helpers
    @staticmethod
    def _sleep(s):
        time.sleep(s)

    def say(self, msg):
        print('*** config: %s' % msg, flush=True)

    def problem(self, msg):
        self.problems.append(msg)
        self.say('PROBLEM: ' + msg)

    def write(self, path, text, mode=0o600):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, 'w') as fh:
            fh.write(text)
        return path

    def run(self, node, argv, timeout=20):
        if node is None:
            out, err, code = self.rt._run(argv, timeout)
        else:
            out, err, code = self.rt._pexec(node, argv, timeout=timeout)
        if code not in (0, None):
            self.problem('%s on %s: %s' % (' '.join(argv[:3]), getattr(
                node, 'name', 'root'), (err or out).strip()[:200]))
        return code in (0, None)

    def spawn(self, node, argv, log):
        fh = open(log, 'w')
        try:
            p = node.popen(argv, stdin=subprocess.DEVNULL, stdout=fh,
                           stderr=subprocess.STDOUT)
        finally:
            fh.close()
        self.procs.append((node, p))
        return p

    def node(self, name):
        try:
            return self.rt.node(name)[0]
        except Exception:
            return None

    def entries(self, key):
        return self.nd.get(key) or []

    def ips(self):
        out = {}
        for n in list(getattr(self.net, 'hosts', []) or []) + list(
                getattr(self.net, 'stations', []) or []):
            try:
                if n.IP():
                    out[n.name] = n.IP()
            except Exception:
                pass
        return out

    def auth(self, name):
        for a in self.entries('auth'):
            if a.get('name') == name:
                return a
        return None

    # -- main
    def apply(self):
        # before hostapd creates the extra SSID interfaces (apply_security)
        if any((e.get('x') or {}).get('ssids')
               for e in self.entries('accessPoints')):
            try:
                undo = nm_unmanage_hwsim(self.rt._run)
            except Exception as e:
                undo = None
                self.problem('NetworkManager udev rule: %s' % e)
            if undo is not None:
                self.cleanups.append(undo)
                self.say('NetworkManager told to leave simulated radios '
                         'alone (%s, removed at stop)' % NM_UDEV_RULE)
        steps = (self.apply_security, self.apply_ports, self.apply_routers,
                 self.apply_dhcp, self.apply_firewalls,
                 self.apply_isolation, self.apply_dmz,
                 self.apply_nat, self.apply_uplink, self.apply_stations,
                 self.apply_commands)
        what = {'apply_security': 'Wi-Fi security and SSIDs (hostapd)',
                'apply_ports': 'switch ports and VLANs',
                'apply_routers': 'routers', 'apply_dhcp': 'DHCP servers',
                'apply_firewalls': 'firewalls',
                'apply_isolation': 'client isolation on the switches',
                'apply_dmz': 'DMZ', 'apply_nat': 'NAT / PAT',
                'apply_uplink': 'real Internet uplink',
                'apply_stations': 'stations joining Wi-Fi',
                'apply_commands': 'preplanned commands'}
        for i, step in enumerate(steps):
            startup_progress(0.62 + 0.2 * i / len(steps), 'Network settings: '
                             + what.get(step.__name__, step.__name__))
            try:
                step()
            except Exception as e:     # one broken section never kills the sim
                self.problem('%s: %s' % (step.__name__, e))
        if self.radius_secret or (self.hostapd and any(
                self._internal_ssids(c[1]) for c in self.hostapd.values())):
            self._watch = threading.Thread(target=self._watch_db,
                                           name='authdb-watch', daemon=True)
            self._watch.start()
        return self

    def stop(self):
        self._stop.set()
        for node, p in reversed(self.procs):
            # a refused signal (e.g. an AppArmor profile that only accepts
            # signals from unconfined processes) must not stop the rest
            try:
                if p.poll() is None:
                    p.terminate()
                    try:
                        p.wait(3)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait(3)
            except (OSError, subprocess.TimeoutExpired) as e:
                print('*** config: could not stop %s (pid %s): %s' % (
                    ' '.join(map(str, getattr(p, 'args', [])[-3:])),
                    getattr(p, 'pid', '?'), e), flush=True)
        # the stations' wpa_supplicant run as daemons (-B): not in procs
        try:
            for pid, (_, argv) in self.rt._processes().items():
                if argv and os.path.basename(argv[0]) == 'wpa_supplicant' \
                        and any(str(a).startswith(self.work) for a in argv):
                    self.rt._kill(pid)
        except Exception:
            pass
        for fn in reversed(self.cleanups):
            try:
                fn()
            except Exception:
                pass
        shutil.rmtree(self.work, ignore_errors=True)

    # -- task 7: SSIDs and security
    def _certs(self):
        c = dict((k, os.path.join(self.work, k + '.pem'))
                 for k in ('ca', 'cert'))
        c['key'] = os.path.join(self.work, 'key.pem')
        if not os.path.exists(c['cert']):
            self.run(None, ['openssl', 'req', '-x509', '-newkey', 'rsa:2048',
                            '-nodes', '-days', '2', '-sha256', '-subj',
                            '/CN=wim-auth.test', '-keyout', c['key'], '-out',
                            c['cert']], timeout=30)
            shutil.copy(c['cert'], c['ca'])
        return c

    def _db(self, auth):
        return authdb.open_db((auth or {}).get('database'))

    @staticmethod
    def _internal_ssids(ssids):
        return [s for s in ssids if s.get('_auth_kind') == 'internal']

    def _eap_file(self, ap, rec, auth):
        path = os.path.join(self.work, 'eap-%s-%s.users' % (ap, rec['ssid']))
        self.write(path, eap_user_file(self._db(auth), rec['ssid']))
        return path

    def _ft_port(self, ap_name):
        """The AP's end of the FT network (created on first use)."""
        if ap_name in self._ft_ports:
            return self._ft_ports[ap_name]
        if not self._ft_ports:
            self.rt._run(['ip', 'link', 'del', FT_BRIDGE], 5)   # stale
            if not self.run(None, ['ip', 'link', 'add', FT_BRIDGE, 'type',
                                   'bridge']):
                return None
            self.run(None, ['ip', 'link', 'set', FT_BRIDGE, 'up'])
            self.cleanups.append(lambda: self.rt._run(
                ['ip', 'link', 'del', FT_BRIDGE], 5))
        end, peer = '%s-ft' % ap_name, '%s-ftb' % ap_name
        self.rt._run(['ip', 'link', 'del', end], 5)
        ok = (self.run(None, ['ip', 'link', 'add', end, 'type', 'veth',
                              'peer', 'name', peer]) and
              self.run(None, ['ip', 'link', 'set', peer, 'master',
                              FT_BRIDGE]))
        if not ok:
            return None
        for i in (end, peer):
            self.run(None, ['ip', 'link', 'set', i, 'up'])
        self.cleanups.append(lambda end=end: self.rt._run(
            ['ip', 'link', 'del', end], 5))
        self._ft_ports[ap_name] = end
        return end

    def apply_security(self):
        vlans = vlan_by_name(self.nd)
        for e in self.entries('accessPoints'):
            ssids = [dict(s) for s in ((e.get('x') or {}).get('ssids') or [])]
            ap = self.node(e['name'])
            if not ssids or ap is None:
                continue
            intf = self.rt._wintf(ap)
            if intf is None:
                continue
            certs = None
            for i, s in enumerate(ssids):
                s['_isolated'] = bool((vlans.get(s.get('vlan')) or {}).get(
                    'isolated'))
                if ft_on(self.nd, s):
                    port = self._ft_port(ap.name)
                    if port is None:
                        self.problem('%s: no FT network; %s without 802.11r'
                                     % (e['name'], s['ssid']))
                    else:
                        key = self._ft_keys.setdefault(
                            s['ssid'], secrets.token_hex(32))
                        s['_ft'] = {'md': ft_mobility_domain(s['ssid']),
                                    'key': key, 'iface': port,
                                    'nas': '%s.%d.wim' % (e['name'], i)}
                if s.get('security') in ENTERPRISE:
                    a = self.auth(s.get('auth'))
                    if a is None:
                        raise ValueError('SSID %s: auth service %r does not '
                                         'exist' % (s['ssid'], s.get('auth')))
                    s['_auth_kind'] = a.get('kind') or 'internal'
                    if s['_auth_kind'] == 'freeradius':
                        self.start_radius(a)
                    certs = certs or self._certs()

            def sec_of(rec, ap_name=e['name'], certs=certs):
                auth = self.auth(rec.get('auth'))
                files = None
                if rec.get('_auth_kind') == 'internal':
                    files = dict(certs, eap_user=self._eap_file(ap_name, rec,
                                                                auth))
                return security_lines(rec, auth, files, self.radius_secret)
            conf = self.rt._apconf(ap, intf)
            with open(conf) as fh:
                base = fh.read().splitlines()
            mac = getattr(intf, 'mac', None)
            lines = hostapd_conf(base, intf.name, ssids, sec_of, mac)
            self.write(conf, '\n'.join(lines) + '\n')
            names = bss_names(intf.name, ssids)
            started = self._restart_hostapd(ap, conf, intf.name, names[1:])
            # hostapd -B can exit 0 and fail a moment later (e.g. "Failed to
            # set beacon parameters"): only an AP whose every SSID reports
            # ENABLED serves stations (apply_stations, auth_reload).
            states = self._wait_bss(ap, names) if started else {}
            if started and all(s == 'ENABLED' for s in states.values()):
                self.hostapd[e['name']] = (conf, ssids, intf.name)
            else:
                self.failed_aps[e['name']] = states
                self.problem('%s: hostapd is not serving its SSIDs (%s); '
                             'stations will not be offered this AP' % (
                                 e['name'], ', '.join(
                                     '%s %s' % (n, s or 'not running')
                                     for n, s in states.items())
                                 or 'hostapd did not start'))
            intf.ssid = ssids[0]['ssid']
            for name, rec in zip(bss_names(intf.name, ssids), ssids):
                v = vlans.get(rec.get('vlan'))
                if name != intf.name:
                    self.run(None, ['ovs-vsctl', '--timeout=5', '--may-exist',
                                    'add-port', ap.name, name])
                if v:
                    self.run(None, ovs_port_cmd(name, {'mode': 'access',
                                                       'vlan': v['id']}))
            self.say('%s: %s%s' % (e['name'], ', '.join(
                '%s (%s%s)' % (s['ssid'], s.get('security', 'open'),
                               ', 802.11r' if s.get('_ft') else '')
                for s in ssids), '' if e['name'] in self.hostapd
                else ' -- NOT SERVING (hostapd failed)'))

    def _bss_states(self, ap, names):
        """{interface: hostapd state} of the AP's SSIDs; '' when hostapd
        does not run that SSID (see hostapd_bss_states)."""
        text, _, code = self.rt._pexec(
            ap, ['hostapd_cli', '-i', names[0], 'status'], timeout=3)
        states = hostapd_bss_states(text if code == 0 else '', names)
        for name, st in states.items():     # hostapd keeps listing a BSS
            if st == 'ENABLED':             # something switched to station
                info, _, c = self.rt._pexec(ap, ['iw', 'dev', name, 'info'],
                                            timeout=3)
                t = iw_type(info) if c == 0 else ''
                if t and t != 'AP':
                    states[name] = 'type %s' % t
        return states

    def _wait_bss(self, ap, names, timeout=HOSTAPD_READY_S):
        """Poll until every SSID of the AP is ENABLED or timeout; returns
        the last states. hostapd passes through COUNTRY_UPDATE / HT_SCAN /
        ACS before ENABLED."""
        end = time.monotonic() + timeout
        while True:
            states = self._bss_states(ap, names)
            if all(s == 'ENABLED' for s in states.values()) or \
                    time.monotonic() >= end:
                return states
            self.rt._sleep(0.3)

    def _hostapd_pids(self, conf, intf=None):
        """hostapd processes on this file, and (intf given) leftovers of
        earlier simulations on the same interface (mn<pid>_<intf>.apconf):
        they hold the radio and the new one fails with "Match already
        configured"."""
        base = os.path.basename(conf)
        tail = '_%s.apconf' % intf if intf else None
        return [pid for pid, (_, argv) in self.rt._processes().items()
                if argv and os.path.basename(argv[0]) == 'hostapd' and
                any(os.path.basename(a) == base or
                    (tail and os.path.basename(a).endswith(tail))
                    for a in argv[1:])]

    def _kill_supplicant(self, conf):
        """End the wpa_supplicant started on this station file."""
        for pid, (_, argv) in self.rt._processes().items():
            if argv and os.path.basename(argv[0]) == 'wpa_supplicant' and \
                    conf in argv:
                self.rt._kill(pid)

    def _restart_hostapd(self, ap, conf, intf, extra=()):
        """extra: the interfaces of the AP's other SSIDs (intf-1, intf-2...).
        The old hostapd removes them as it exits; a new one started before
        that fails with "Could not connect to kernel driver" on one of them
        (seen on a random AP each run)."""
        pids = self._hostapd_pids(conf, intf)
        for pid in pids:
            self.rt._kill(pid)
        for _ in range(25):
            if not os.path.exists('/var/run/hostapd/%s' % intf) and \
                    not any(os.path.exists('/proc/%d' % p) for p in pids):
                break
            self.rt._sleep(0.2)
        for name in extra:                   # left behind: remove it
            if os.path.exists('/sys/class/net/%s' % name):
                self.rt._run(['iw', 'dev', name, 'del'])
        return self.run(ap, ['hostapd', '-B', conf], timeout=20)

    def start_radius(self, auth):
        if self.radius_secret:
            return                         # one FreeRADIUS per simulation
        host = self.node(auth.get('node'))
        if host is None:
            raise ValueError('auth %s: FreeRADIUS host %r does not exist'
                             % (auth.get('name'), auth.get('node')))
        env = auth.get('secret_env') or 'RADIUS_SECRET'
        self.radius_secret = os.environ.get(env) or os.urandom(12).hex()
        a, b = RADIUS_LINK
        self.run(None, ['ip', 'link', 'add', a, 'type', 'veth', 'peer',
                        'name', b])
        self.cleanups.append(lambda: self.rt._run(['ip', 'link', 'del', a]))
        self.run(None, ['ip', 'link', 'set', b, 'netns', str(host.pid)])
        self.run(None, ['ip', 'addr', 'add', RADIUS_NET[0] + '/30', 'dev', a])
        self.run(None, ['ip', 'link', 'set', a, 'up'])
        self.run(host, ['ip', 'addr', 'add', RADIUS_NET[1] + '/30', 'dev', b])
        self.run(host, ['ip', 'link', 'set', b, 'up'])
        src, prog = freeradius_layout()
        conf = os.path.join(self.work, 'radius')
        shutil.copytree(src, conf, symlinks=True)
        for d in ('mods-enabled', 'sites-enabled'):
            shutil.rmtree(os.path.join(conf, d))
            os.mkdir(os.path.join(conf, d))
        vlans = self.write(os.path.join(self.work, 'vlans.json'),
                           json.dumps(self.entries('vlans')), 0o644)
        # FreeRADIUS runs its exec program as freerad, who cannot read a
        # home folder (0750) or a root-only database: it gets copies in the
        # work folder, and auth_reload() / the watcher keep the DB copy fresh.
        script = self.write(os.path.join(self.work, 'authdb.py'),
                            AUTHDB_PROGRAM, 0o644)
        db = os.path.join(self.work, 'radius-auth.json')
        self._radius_db = (authdb.resolve(auth.get('database')), db)
        self._sync_radius_db(chown=False)        # the walk below chowns it
        for rel, text in freeradius_files(conf, db, vlans,
                                          self.radius_secret,
                                          self._certs(),
                                          script=script).items():
            p = os.path.join(conf, rel)
            if text is None:
                os.symlink('../mods-available/%s' % os.path.basename(rel), p)
            else:
                self.write(p, text, 0o640)
        self._radius_user = freeradius_user(os.path.join(conf,
                                                         'radiusd.conf'))
        try:                               # freeradius drops root
            import pwd
            u = pwd.getpwnam(self._radius_user or '')
            for root, dirs, files in os.walk(self.work):
                for x in dirs + files:
                    p = os.path.join(root, x)
                    if not os.path.islink(p):
                        os.chown(p, u.pw_uid, u.pw_gid)
            os.chown(self.work, u.pw_uid, u.pw_gid)
            os.chmod(self.work, 0o750)
        except (ImportError, KeyError):
            pass
        self.spawn(host, [prog, '-f', '-l', 'stdout', '-d', conf],
                   os.path.join(self.work, 'radius.log'))
        self.say('FreeRADIUS on %s (%s)' % (host.name, RADIUS_NET[1]))

    def _sync_radius_db(self, chown=True):
        """Copy the auth DB next to FreeRADIUS (readable by freerad)."""
        src, dst = getattr(self, '_radius_db', None) or (None, None)
        if not src:
            return
        tmp = dst + '.tmp'
        try:
            shutil.copyfile(src, tmp)
        except OSError as e:
            self.problem('auth DB %s: %s' % (src, e))
            return
        os.chmod(tmp, 0o640)
        if chown:
            try:
                import pwd
                u = pwd.getpwnam(getattr(self, '_radius_user', None) or '')
                os.chown(tmp, u.pw_uid, u.pw_gid)
            except (ImportError, KeyError, OSError):
                pass
        os.replace(tmp, dst)

    def auth_reload(self):
        """Rewrite the internal-EAP user files from the auth DB and make
        hostapd read them (SIGHUP); refresh FreeRADIUS's copy of the DB.
        Returns the number of accounts."""
        self._sync_radius_db()
        n = 0
        for ap, (conf, ssids, intf) in self.hostapd.items():
            internal = self._internal_ssids(ssids)
            for rec in internal:
                auth = self.auth(rec.get('auth'))
                self._eap_file(ap, rec, auth)
                n = max(n, len(self._db(auth).accounts()))
            if internal:
                for pid in self._hostapd_pids(conf):
                    self.rt._kill(pid, SIGHUP)
        for a in self.entries('auth'):
            n = max(n, len(self._db(a).accounts()))
        return n

    def _db_paths(self):
        return sorted(set(authdb.resolve(a.get('database'))
                          for a in self.entries('auth')))

    def _stamp(self):
        out = []
        for p in self._db_paths():
            try:
                st = os.stat(p)
                out.append((p, st.st_mtime_ns, st.st_size))
            except OSError:
                out.append((p, None, None))
        return out

    def _watch_db(self):
        self._db_stamp = self._stamp()
        while not self._stop.wait(WATCH_S):
            now = self._stamp()
            if now != self._db_stamp:
                self._db_stamp = now
                try:
                    self.auth_reload()
                    self.say('auth database changed: EAP users reloaded')
                except Exception as e:
                    self.problem('auth reload: %s' % e)

    # -- task 6: VLANs
    def _links(self):
        """[(link entry, intf on node1, intf on node2)] of wired links."""
        by_pair = {}
        for l in getattr(self.net, 'links', None) or []:
            i1, i2 = getattr(l, 'intf1', None), getattr(l, 'intf2', None)
            # Wi-Fi associations sit in net.links too, with interface names
            # (str) instead of interface objects: only wired links count.
            if getattr(i1, 'node', None) is None or \
                    getattr(i2, 'node', None) is None:
                continue
            key = (i1.node.name, i2.node.name)
            by_pair.setdefault(key, []).append((i1, i2))
            by_pair.setdefault(key[::-1], []).append((i2, i1))
        out = []
        for e in self.entries('links'):
            if e.get('type') != 'wired':
                continue
            pair = by_pair.get((e['node1'], e['node2'])) or []
            if pair:
                out.append((e, pair.pop(0)))
        return out

    def apply_ports(self):
        for e, (i1, i2) in self._links():
            pv = ((e.get('params') or {}).get('x') or {}).get('vlan')
            if not pv:
                continue
            for intf in (i1, i2):
                if self.rt._is_ovs(intf.node):
                    self.run(None, ovs_port_cmd(intf.name, pv))

    def apply_routers(self):
        routers = set(v.get('router') for v in self.entries('vlans')
                      if v.get('router'))
        for name in routers:
            node = self.node(name)
            if node is None:
                self.problem('router %s does not exist' % name)
                continue
            intf, mode = None, 'access'
            for e, (i1, i2) in self._links():
                mine = i1 if i1.node.name == name else (
                    i2 if i2.node.name == name else None)
                if mine is not None:
                    intf = mine.name
                    pv = ((e.get('params') or {}).get('x') or {}).get('vlan')
                    mode = (pv or {}).get('mode', 'access')
                    break
            if intf is None:
                self.problem('router %s has no wired link' % name)
                continue
            if sum(1 for v in self.entries('vlans')
                   if v.get('router') == name) > 1:
                mode = 'trunk'
            for argv in router_plan(self.nd, name, intf, mode):
                self.run(node, argv)
            if mode == 'trunk':
                self._move_trunk_ip(node, intf)
            self.router_intf = getattr(self, 'router_intf', {})
            self.router_intf[name] = (intf, mode)

    def _move_trunk_ip(self, node, intf):
        """A trunk carries tagged frames only: the router's own address
        (params.ip, on the untagged port) shares a VLAN subnet with the
        VLAN interface, so replies left untagged and the switch dropped
        them (h1 -> r1 failed). Move it onto that VLAN's interface."""
        try:
            ip, plen = node.intf(intf).IP(), node.intf(intf).prefixLen
        except Exception:
            return
        if not ip:
            return
        for v in self.entries('vlans'):
            if not v.get('subnet') or v.get('id') is None:
                continue
            if ipaddress.ip_address(ip) in ipaddress.ip_network(
                    v['subnet'], strict=False):
                self.run(node, ['ip', 'addr', 'del', '%s/%s' % (ip, plen),
                                'dev', intf])
                self.run(node, ['ip', 'addr', 'add', '%s/%s' % (ip, plen),
                                'dev', vlan_intf(intf, v)])
                return

    def _dhcp_intf(self, node, vlan):
        ri = getattr(self, 'router_intf', {}).get(node.name)
        if ri and vlan:
            return vlan_intf(ri[0], vlan) if ri[1] == 'trunk' else ri[0]
        return node.defaultIntf().name

    def apply_dhcp(self):
        vlans = vlan_by_name(self.nd)
        for text in dhcp_device_conflicts(self.nd):
            self.problem(text)
        started = []
        for d in self.entries('dhcp'):
            node = self.node(d.get('node'))
            if node is None:
                self.problem('DHCP %s: host %r does not exist'
                             % (d.get('name'), d.get('node')))
                continue
            # the server names its VLAN (dhcp.vlan) or the VLAN names its
            # server (vlan.dhcp, what the editor saves): both count
            vlan = vlans.get(d.get('vlan')) or next(
                (v for v in vlans.values() if d.get('name') and
                 v.get('dhcp') == d.get('name')), None)
            intf = self._dhcp_intf(node, vlan)
            own = None
            try:                          # the server's own network
                i = node.intf(intf)
                if i.IP():
                    own = '%s/%s' % (i.IP(), i.prefixLen)
            except Exception:
                pass
            argv, files = dhcp_setup(d, vlan, intf, self.work, own)
            for p, text in files.items():
                self.write(p, text, 0o644)
            log = os.path.join(self.work, 'dhcp-%s.log' % d.get('name'))
            started.append((d, self.spawn(node, argv, log), log))
            prog = next(a for a in argv if '=' not in a and a != 'env')
            self.say('DHCP %s (%s) on %s %s' % (d.get('name'), prog,
                                                node.name, intf))
        if started:
            self._sleep(DHCP_SETTLE_S)
        for d, proc, log in started:       # a server that died says why
            code = proc.poll()
            if code is None:
                continue
            try:
                with open(log, errors='replace') as fh:
                    tail = fh.read().strip().splitlines()[-1:]
            except OSError:
                tail = []
            hint = ''
            if d.get('software') in WHOLE_DEVICE_DHCP:
                hint = (' (on Ubuntu, AppArmor confines this server to its '
                        'own folders: run ./install_deps.sh, which allows '
                        "the simulator's /tmp/wim-config-* folders)")
            self.problem('DHCP %s (%s) stopped at once with code %s: %s%s' % (
                d.get('name'), d.get('software') or 'dnsmasq',
                code, tail[0] if tail else 'no output', hint))

    def _chain(self, node, table, chain, hook, first=False):
        """An own iptables chain, emptied, jumped to from hook once."""
        ipt = ['iptables', '-w'] + (['-t', table] if table else [])
        self.rt._pexec(node, ipt + ['-N', chain])
        self.run(node, ipt + ['-F', chain])
        if self.rt._pexec(node, ipt + ['-C', hook, '-j', chain])[2] != 0:
            self.run(node, ipt + (['-I', hook, '1'] if first else
                                  ['-A', hook]) + ['-j', chain])
        if first and not table and self.rt._pexec(
                node, ipt + ['-C', hook, '-j', CHAIN])[2] == 0:
            # the ban / allow lists (WIM-LISTS) must stay in front: a chain
            # inserted at 1 after them (WIM-DMZ, WIM-NAT-FWD) put its ACCEPT
            # first, so a banned address still reached a forwarded port
            self.run(node, ipt + ['-D', hook, '-j', CHAIN])
            self.run(node, ipt + ['-I', hook, '1', '-j', CHAIN])

    def _outside(self, router, nat):
        """The router's interface towards the Internet: the one named, else
        its link to the host with the cloud role."""
        if nat.get('outside'):
            return nat['outside']
        clouds = set(h['name'] for h in self.entries('hosts')
                     if (h.get('x') or {}).get('role') == 'cloud')
        for _e, (i1, i2) in self._links():
            for mine, other in ((i1, i2), (i2, i1)):
                if mine.node.name == router and other.node.name in clouds:
                    return mine.name
        raise ValueError('NAT %s: no outside interface (link %s to a host '
                         'marked as the Internet, or set Outside interface)'
                         % (nat.get('name'), router))

    def apply_dmz(self):
        for router in sorted(set(v.get('router') for v in self.entries(
                'vlans') if v.get('dmz') and v.get('router'))):
            node = self.node(router)
            if node is None:
                self.problem('DMZ: router %s does not exist' % router)
                continue
            self._chain(node, None, 'WIM-DMZ', 'FORWARD', first=True)
            for r in dmz_rules(self.nd, router):
                self.run(node, ['iptables', '-w'] + r)
            self.say('DMZ on %s: %s' % (router, ', '.join(
                v['name'] for v in self.entries('vlans')
                if v.get('dmz') and v.get('router') == router)))

    def apply_nat(self):
        ips = self.ips()
        for nat in self.entries('nat'):
            router = nat.get('router')
            node = self.node(router)
            if node is None:
                self.problem('NAT %s: router %r does not exist'
                             % (nat.get('name'), router))
                continue
            out = self._outside(router, nat)
            adds, rules = nat_plan(nat, self.nd, ips, out)
            self.run(node, ['sysctl', '-w', 'net.ipv4.ip_forward=1'])
            self._chain(node, 'nat', 'WIM-NAT-PRE', 'PREROUTING')
            self._chain(node, 'nat', 'WIM-NAT-POST', 'POSTROUTING')
            self._chain(node, None, 'WIM-NAT-FWD', 'FORWARD', first=True)
            for ip in adds:                   # the router answers for them
                self.run(node, ['ip', 'addr', 'replace', ip + '/32', 'dev',
                                out])
            for r in rules:
                self.run(node, ['iptables', '-w'] + r)
            self.say('NAT %s on %s (%s via %s): %d rule%s, %d port forward%s'
                     % (nat.get('name'), router, nat.get('mode') or 'pat',
                        out, len(rules), '' if len(rules) == 1 else 's',
                        len(nat.get('forwards') or []),
                        '' if len(nat.get('forwards') or []) == 1 else 's'))

    def apply_uplink(self):
        """Real Internet through the host computer for the host marked
        x.uplink (opt-in). Undone at stop: the veth, both rule chains and
        the computer's ip_forward setting. Names (DNS) are not handled:
        reach the Internet by IP address."""
        hosts = [e for e in self.entries('hosts')
                 if (e.get('x') or {}).get('uplink')]
        if not hosts:
            return
        if len(hosts) > 1:
            self.problem('uplink: only one host can have the real Internet '
                         '(%s); using %s' % (', '.join(h['name'] for h in
                                                       hosts),
                                             hosts[0]['name']))
        name = hosts[0]['name']
        node = self.node(name)
        if node is None:
            self.problem('uplink: host %s does not exist' % name)
            return
        if not self.entries('nat'):
            self.problem('uplink: no NAT section: inside addresses reach %s '
                         'untranslated and its replies now leave through the '
                         'computer; add PAT on the router towards %s'
                         % (name, name))
        transit = ipaddress.ip_network('%s/%d' % (UPLINK_NET[0], UPLINK_PLEN),
                                       strict=False)
        for v in self.entries('vlans'):
            if v.get('subnet') and ipaddress.ip_network(
                    v['subnet'], strict=False).overlaps(transit):
                self.problem('uplink: VLAN %s (%s) overlaps the uplink link '
                             '%s; not connected' % (v.get('name'),
                                                    v['subnet'], transit))
                return
        out, _, code = self.rt._run(['ip', '-j', 'route', 'show', 'default'])
        try:
            dev = json.loads(out)[0]['dev'] if code == 0 else None
        except (ValueError, IndexError, KeyError):
            dev = None
        if not dev:
            self.problem('uplink: this computer has no default route (is it '
                         'online?); %s stays a simulated Internet' % name)
            return
        peer = ('%s-up' % name)[:15]
        # leftovers of a simulation that did not stop cleanly
        self.rt._run(['ip', 'link', 'del', UPLINK_ROOT])
        ok = (self.run(None, ['ip', 'link', 'add', UPLINK_ROOT, 'type',
                              'veth', 'peer', 'name', peer]) and
              self.run(None, ['ip', 'link', 'set', peer, 'netns',
                              str(node.pid)]))
        self.cleanups.append(
            lambda: self.rt._run(['ip', 'link', 'del', UPLINK_ROOT]))
        if not ok:
            return
        cidr = lambda ip: '%s/%d' % (ip, UPLINK_PLEN)
        steps = [
            (None, ['ip', 'addr', 'add', cidr(UPLINK_NET[0]), 'dev',
                    UPLINK_ROOT]),
            (None, ['ip', 'link', 'set', UPLINK_ROOT, 'up']),
            (node, ['ip', 'addr', 'add', cidr(UPLINK_NET[1]), 'dev', peer]),
            (node, ['ip', 'link', 'set', peer, 'up']),
            # the cloud host: everything not local goes to the computer,
            # translated to its uplink address
            (node, ['ip', 'route', 'replace', 'default', 'via',
                    UPLINK_NET[0], 'dev', peer]),
            (node, ['sysctl', '-w', 'net.ipv4.ip_forward=1']),
            (node, ['iptables', '-w', '-t', 'nat', '-A', 'POSTROUTING',
                    '-o', peer, '-j', 'MASQUERADE'])]
        for where, argv in steps:
            if not self.run(where, argv):
                return
        # the computer: forward and translate the uplink address only
        fwd_before = self.rt._run(['sysctl', '-n',
                                   'net.ipv4.ip_forward'])[0].strip()
        ipt = ['iptables', '-w']
        for table, chain, hook in ((None, UPLINK_FWD, 'FORWARD'),
                                   ('nat', UPLINK_NAT, 'POSTROUTING')):
            t = ['-t', table] if table else []
            self.rt._run(ipt + t + ['-N', chain])
            self.rt._run(ipt + t + ['-F', chain])
            while self.rt._run(ipt + t + ['-D', hook, '-j', chain])[2] == 0:
                pass                                # stale hooks
            if not self.run(None, ipt + t + ['-I', hook, '1', '-j', chain]):
                return

            def undo(t=t, chain=chain, hook=hook):
                while self.rt._run(ipt + t + ['-D', hook, '-j',
                                              chain])[2] == 0:
                    pass
                self.rt._run(ipt + t + ['-F', chain])
                self.rt._run(ipt + t + ['-X', chain])
            self.cleanups.append(undo)
        src = str(transit)
        rules = [
            ipt + ['-A', UPLINK_FWD, '-i', UPLINK_ROOT, '-o', dev, '-s', src,
                   '-j', 'ACCEPT'],
            ipt + ['-A', UPLINK_FWD, '-i', dev, '-o', UPLINK_ROOT, '-m',
                   'conntrack', '--ctstate', 'ESTABLISHED,RELATED', '-j',
                   'ACCEPT'],
            ipt + ['-t', 'nat', '-A', UPLINK_NAT, '-s', src, '-o', dev, '-j',
                   'MASQUERADE']]
        for argv in rules:
            if not self.run(None, argv):
                return
        if fwd_before != '1':
            self.run(None, ['sysctl', '-w', 'net.ipv4.ip_forward=1'])
            self.cleanups.append(lambda v=fwd_before or '0': self.rt._run(
                ['sysctl', '-w', 'net.ipv4.ip_forward=%s' % v]))
        self.say('uplink: %s reaches the real Internet through this computer '
                 '(%s via %s); undone at stop' % (name, UPLINK_ROOT, dev))
        self._uplink_dns(node, hosts[0])

    def _uplink_dns(self, node, entry):
        """A resolver on the uplink host and a private /etc/resolv.conf in
        every simulated device naming it (see UPLINK_DNS_DEFAULT)."""
        x = entry.get('x') or {}
        upstream = [s for s in (x.get('uplink_dns') or UPLINK_DNS_DEFAULT)
                    if s]
        ip = ((entry.get('params') or {}).get('ip') or '').split('/')[0]
        if not ip:
            try:
                ip = node.IP()
            except Exception:
                ip = None
        if not ip:
            self.problem('uplink DNS: %s has no address for a resolver; '
                         'names do not resolve (IP addresses work)'
                         % entry['name'])
            return
        base = os.path.join(self.work, 'dns-%s' % entry['name'])
        self.spawn(node, uplink_dns_argv(ip, upstream, base), base + '.log')
        resolv = self.write(os.path.join(self.work, 'resolv.conf'),
                            '# simulated devices (wifi-intelligent-mininet)\n'
                            'nameserver %s\n' % ip, 0o644)
        try:
            with open('/etc/resolv.conf') as fh:
                host_before = fh.read()
        except OSError:
            host_before = None
        done, skipped = [], []
        nodes = (list(getattr(self.net, 'hosts', None) or []) +
                 list(getattr(self.net, 'stations', None) or []) +
                 list(getattr(self.net, 'cars', None) or []))
        for n in nodes:
            if same_mount_ns(getattr(n, 'pid', None)):
                skipped.append(n.name)      # e.g. an AP in the root namespace
                continue
            if not self.run(n, ['mount', '--bind', resolv,
                                '/etc/resolv.conf']):
                continue
            done.append(n)
            if len(done) == 1 and host_before is not None:
                with open('/etc/resolv.conf') as fh:
                    if fh.read() != host_before:    # it leaked: undo, stop
                        self.rt._pexec(n, ['umount', '/etc/resolv.conf'])
                        self.problem('uplink DNS: the private resolv.conf '
                                     'reached this computer; undone, DNS '
                                     'left as it was')
                        return
        self.say('uplink DNS: resolver on %s (%s, forwarding to %s); %d '
                 'devices use it%s' % (
                     entry['name'], ip, ', '.join(upstream), len(done),
                     '' if not skipped else ' (not in a namespace: %s)'
                     % ', '.join(sorted(skipped))))

    def apply_firewalls(self):
        ips = self.ips()
        fws = list(self.entries('firewalls'))
        for e in [x for k in ('hosts', 'stations', 'accessPoints', 'switches')
                  for x in self.entries(k)]:
            fw = (e.get('x') or {}).get('firewall')
            if fw:
                fws.append(dict(fw, node=e['name']))
        for fw in fws:
            node = self.node(fw.get('node'))
            if node is None:
                self.problem('firewall: device %r does not exist'
                             % fw.get('node'))
                continue
            if fw.get('rules') or fw.get('default') == 'drop':
                if self.rt._is_ovs(node):
                    self.problem('firewall rules on %s: not supported on '
                                 'Open vSwitch devices (ban / allow lists '
                                 'are)' % node.name)
                else:
                    ipt = ['iptables', '-w']
                    self.rt._pexec(node, ipt + ['-N', FW_CHAIN])
                    self.run(node, ipt + ['-F', FW_CHAIN])
                    for hook in ('INPUT', 'FORWARD'):
                        if self.rt._pexec(node, ipt + ['-C', hook, '-j',
                                                       FW_CHAIN])[2] != 0:
                            self.run(node, ipt + ['-A', hook, '-j', FW_CHAIN])
                    for r in firewall_rules(fw, self.nd, ips):
                        self.run(node, ipt + ['-A', FW_CHAIN] + r)
            if self.rt.ip_lists.get(node.name, {}).get('banned') or \
                    self.rt.ip_lists.get(node.name, {}).get('allowed'):
                self.rt._apply_lists(node.name)   # WIM-LISTS, before WIM-FW

    def apply_isolation(self):
        """isolation_flows on every Open vSwitch switch and AP bridge."""
        flows = isolation_flows(self.nd)
        if not flows:
            return
        done = []
        for e in self.entries('switches') + self.entries('accessPoints'):
            node = self.node(e['name'])
            if node is None or not self.rt._is_ovs(node):
                continue
            self.rt._ofctl(node, 'del-flows', node.name,
                           'cookie=%s/-1' % ISO_COOKIE)
            for f in flows:
                self.rt._ofctl(node, 'add-flow', node.name,
                               'cookie=%s,%s' % (ISO_COOKIE, f))
            done.append(node.name)
        if done:
            self.say('client isolation (%s) on %s' % (', '.join(
                v['name'] for v in self.nd.get('vlans') or []
                if v.get('isolated')), ', '.join(done)))

    def _ssid_rec(self, ssid):
        for e in self.entries('accessPoints'):
            for s in (e.get('x') or {}).get('ssids') or []:
                if s.get('ssid') == ssid:
                    return s, e['name']
        return None, None

    def _dhcp_client(self, sta, name, intf=None):
        """busybox udhcpc on the station's Wi-Fi radio (or first one)."""
        intf = intf or self.rt._wintf(sta)
        if intf is None:
            return self.problem('%s: no Wi-Fi interface for DHCP' % name)
        hook = os.path.join(self.work, 'udhcpc.script')
        if not os.path.exists(hook):
            self.write(hook, UDHCPC_SCRIPT, 0o755)
        # busybox defaults (3 discovers, then 20 s idle) lost a whole round
        # while an EAP login was still running, so a station of an
        # enterprise SSID could miss the startup window: 5 discovers 2 s
        # apart, 3 s pause, i.e. a new try every ~13 s.
        self.spawn(sta, ['busybox', 'udhcpc', '-f', '-i', intf.name,
                         '-t', '5', '-T', '2', '-A', '3',
                         '-s', hook, '-x', 'hostname:%s' % name],
                   os.path.join(self.work, 'udhcpc-%s.log' % name))

    def apply_stations(self):
        vlans = vlan_by_name(self.nd)
        dhcp_names = dhcp_station_names(self.nd)
        for e in self.entries('stations') + self.entries('cars'):
            cred = (e.get('x') or {}).get('credentials') or {}
            # SSIDs an AP really serves first (one whose security step
            # failed broadcasts nothing new). If none of them serves, keep
            # all: wpa_supplicant matches SSIDs, not APs, and a station
            # left unconfigured hides the real fault.
            every = station_candidates(self.nd, e)
            cands = [(r, ap) for r, ap in every if ap in self.hostapd]
            if every and not cands:
                failed = sorted(set(ap for _, ap in every
                                    if ap in self.failed_aps))
                if failed:
                    self.problem('%s: no serving AP offers its SSIDs (not '
                                 'serving: %s); joining anyway' % (
                                     e['name'], ', '.join(failed)))
                    cands = every
            sta = self.node(e['name'])
            if sta is not None and not cands and e['name'] in dhcp_names:
                self._dhcp_client(sta, e['name'])   # untagged DHCP, no SSID
            if not cands or sta is None:
                continue
            rec, ap = cands[0]
            ssid = rec['ssid']
            intf = self.rt._wintf(sta)
            if intf is None:
                self.problem('%s: no Wi-Fi interface' % e['name'])
                continue
            # wpa_supplicant decides when to connect and where: Mininet-WiFi
            # must not "iw connect" this radio on every move (see
            # install_wifi_fixes)
            intf.wim_managed = True
            self.rt._run(['pkill', '-f', 'wpa_supplicant.*%s' % intf.name])
            recs = [dict(r, _ft=True) if ft_on(self.nd, r) else r
                    for r, _ in cands]
            conf = self.write(os.path.join(self.work, 'sta-%s.conf'
                                           % e['name']),
                              supplicant_conf(recs, cred))
            # its log (-f, info level: events, no keys) tells why a join
            # failed (force_connect prints the last events)
            log = os.path.join(self.work, 'sta-%s.log' % e['name'])
            intf.wim_log = log
            self.run(sta, ['wpa_supplicant', '-B', '-t', '-D', 'nl80211',
                           '-i', intf.name, '-c', conf, '-f', log])
            # -B detaches it from self.procs: stop() kills it by its file
            self.cleanups.append(lambda conf=conf: self._kill_supplicant(
                conf))
            if cred.get('manual'):           # joins only when told
                intf.wim_manual = True
                self.run(sta, ['wpa_cli', '-i', intf.name, 'disconnect'])
            if e['name'] in dhcp_names:
                self._dhcp_client(sta, e['name'], intf)
            v = vlans.get(rec.get('vlan'))
            others = sorted(set(r['ssid'] for r, _ in cands) - {ssid})
            if others:
                self.say('%s may also join: %s' % (e['name'],
                                                   ', '.join(others)))
            self.say('%s joins %s (%s%s)' % (e['name'], ssid,
                                             rec.get('security', 'open'),
                                             ', VLAN %s' % v['name'] if v
                                             else ''))
        # no connection beyond the drawn range, from the first scan on
        for _ in range(5):                 # control sockets take a moment
            self.rt._sleep(0.2)
            try:
                if enforce_range(self.net):
                    break
            except Exception:
                break

    def apply_commands(self):
        for key in ('accessPoints', 'stations', 'cars', 'hosts', 'switches'):
            for e in self.entries(key):
                c = (e.get('x') or {}).get('commands') or {}
                if not c.get('commands'):
                    continue
                delay = float(c.get('delay_s') or 0)
                name, cmds = e['name'], list(c['commands'])

                def go(name=name, cmds=cmds):
                    if self._stop.is_set():
                        return
                    try:
                        for line, out in zip(cmds, self.rt.run_commands(
                                name, cmds)):
                            self.say('%s$ %s\n%s' % (name, line, out))
                    except Exception as ex:
                        self.problem('commands on %s: %s' % (name, ex))
                if c.get('when') == 'after_build' and not delay:
                    go()
                else:
                    t = threading.Timer(delay, go)
                    t.daemon = True
                    t.start()
                    self.cleanups.append(t.cancel)


def has_sections(nd):
    if any(nd.get(k) for k in ('vlans', 'firewalls', 'dhcp', 'auth', 'nat')):
        return True
    return any((e.get('x') or {}) for k in ('accessPoints', 'stations', 'cars',
                                           'hosts', 'switches')
               for e in nd.get(k) or [])


def apply_sections(net, nd, work=None):
    """Apply everything; net.stop() also stops what was started here.
    A topology without the new sections is left exactly as it was."""
    if not has_sections(nd):
        return None
    cfg = NetConfig(net, nd, work=work).apply()
    net.wim_config = cfg
    stop = net.stop

    def stop_all(*a, **k):
        cfg.stop()
        return stop(*a, **k)
    net.stop = stop_all
    return cfg


class ConfigAPI(object):
    """auth_reload for the simulator API."""
    CONFIG_API = ('auth_reload',)

    def auth_reload(self):
        """Re-read the auth database now (also read at every login).
        Returns the number of accounts."""
        cfg = getattr(self.net, 'wim_config', None)
        if cfg is not None:
            return cfg.auth_reload()
        n = 0
        for a in self.data.get('auth') or []:
            n = max(n, len(authdb.open_db(a.get('database')).accounts()))
        return n


# ==========================================================================
# run time: Runtime 
# ==========================================================================
# Runtime: the backend of the simulator API (contracts/simapi.Simulation).
#
# Each public method in API is callable from outside through simapi. Methods
# in DIRECT only read Python attributes (no shell command) and run on the
# caller's thread; the others run on the API worker under NODE_LOCK.


KINDS = ('station', 'ap', 'switch', 'host', 'router', 'controller')
API_GROUPS = {'station': 'stations', 'ap': 'aps', 'switch': 'switches',
          'host': 'hosts', 'router': 'routers', 'controller': 'controllers'}
WALL_MARGIN = 0.05          # metres kept between a stopped station and a wall
TOPOLOGY_SECTIONS = ('stations', 'accessPoints', 'switches', 'hosts',
                     'controllers', 'cars', 'routers')


def _plain_value(v):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (list, tuple)):
        return [_plain_value(x) for x in v]
    if isinstance(v, dict):
        return dict((str(k), _plain_value(x)) for k, x in v.items())
    try:
        return float(v)
    except (TypeError, ValueError):
        return str(v)


def _pos_xyz(pos):
    """(x, y, z) floats from a Mininet-WiFi position (list or 'x,y,z')."""
    if pos is None:
        return None
    if isinstance(pos, str):
        pos = pos.split(',')
    try:
        p = [float(c) for c in pos]
    except (TypeError, ValueError):
        return None
    if len(p) < 2:
        return None
    return (p[0], p[1], p[2] if len(p) > 2 else 0.0)


def _position(p):
    return None if p is None else {'x': p[0], 'y': p[1], 'z': p[2]}


def _assoc_name(intf):
    a = getattr(intf, 'associatedTo', None)
    if a is None:
        return None
    if isinstance(a, str):
        return a
    node = getattr(a, 'node', None)
    return getattr(node, 'name', None) or getattr(a, 'name', None)


def stop_at_walls(walls, a, b, margin=WALL_MARGIN):
    """The point where a station walking from a to b stops: b itself, or
    just before the first wall in the way (walls it starts inside are
    ignored, so it can walk out of them)."""
    seg = math.dist(a, b)
    if seg <= 1e-9:
        return b
    first = None
    for w in walls or []:
        if wall_contains_point(w, a):
            continue
        iv = wall_crossed(w, a, b)
        if iv and (first is None or iv[0] < first):
            first = iv[0]
    if first is None:
        return b
    t = max(0.0, first - margin / seg)
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


# ==========================================================================
# simulator API: add-on connections
# ==========================================================================
# An outside script (an add-on) connects with the id and key, then asks for
# an add-on connection: addon_register(name, description, functions=[...]).
# The user confirms it in the 3D viewer; accepted, the add-on gets a panel
# with a button per function. Buttons reach the script through
# addon_wait() (long poll), the script answers with addon_result() and can
# write to the panel with addon_log(). Either side closes it at any time
# (addon_close(), or the panel's Disconnect / its window closed). While it
# is connected the script uses the whole API: every device, every setting.
#
# A function: {"name": "optimize", "label": "Optimize now", "description":
#   "...", "color": "#2563eb", "text_color": "#ffffff",
#   "icon": "wifi" | {"builtin": "wifi"} | {"path": "/x/y.png"} |
#           {"data": "<base64 PNG / GIF>"}}
ADDON_TIMEOUT_S = 45.0      # no addon_wait for this long: the script is gone
ADDON_MAX_FUNCTIONS = 24


def _clean_icon(icon):
    """Accepted icon specs (see above), anything else dropped."""
    if isinstance(icon, str):
        return {'builtin': icon} if icon in ICON_NAMES else None
    if not isinstance(icon, dict):
        return None
    if icon.get('builtin') in ICON_NAMES:
        return {'builtin': icon['builtin']}
    if isinstance(icon.get('path'), str):
        return {'path': icon['path']}
    if isinstance(icon.get('data'), str) and len(icon['data']) < 400000:
        return {'data': icon['data']}
    return None


def _clean_color(c, default):
    return c if isinstance(c, str) and re.fullmatch(
        r'#[0-9a-fA-F]{6}', c) else default


class Addons(object):
    """Add-on connections of the simulator API (mixed into Runtime)."""

    ADDON_API = ('addon_register', 'addon_wait', 'addon_result', 'addon_log',
                 'addon_close', 'addon_list')
    ADDON_DIRECT = ADDON_API              # no node access: never queued

    def _addons(self):
        if not hasattr(self, '_addon_tab'):
            self._addon_tab = {}
            self._addon_lock = threading.Condition()
            self._addon_ids = itertools.count(1)
            threading.Thread(target=self._addon_sweep, daemon=True,
                             name='simapi-addons').start()
        return self._addon_tab

    def _to_viewer(self, msg):
        q = getattr(self.gui, '_to_win', None)
        if q is None:
            return False
        try:
            q.put(msg)
            return True
        except Exception:
            return False

    def addon_register(self, name, description='', functions=(),
                       version='', author='', icon=None, color=None):
        """Ask for an add-on connection; the user confirms it in the viewer.
        Returns {"addon_id": ..., "state": "pending"}; addon_wait() then
        reports "accepted" or "rejected"."""
        tab = self._addons()
        if getattr(self.gui, '_to_win', None) is None:
            raise ApiError(E_FAILED, 'no 3D viewer to confirm the add-on in')
        fns, seen = [], set()
        for f in list(functions or [])[:ADDON_MAX_FUNCTIONS]:
            if not isinstance(f, dict) or not f.get('name') or \
                    f['name'] in seen:
                continue
            seen.add(f['name'])
            fns.append({'name': str(f['name'])[:64],
                        'label': str(f.get('label') or f['name'])[:48],
                        'description': str(f.get('description') or '')[:400],
                        'color': _clean_color(f.get('color'), '#2563eb'),
                        'text_color': _clean_color(f.get('text_color'),
                                                   '#ffffff'),
                        'icon': _clean_icon(f.get('icon'))})
        if not fns:
            raise ApiError(-32602, 'an add-on needs at least one function')
        with self._addon_lock:
            aid = 'a%d' % next(self._addon_ids)
            tab[aid] = {'id': aid, 'state': 'pending', 'events': [],
                        'seen': time.time(),
                        'info': {'name': str(name)[:60],
                                 'description': str(description)[:1000],
                                 'version': str(version)[:20],
                                 'author': str(author)[:60],
                                 'icon': _clean_icon(icon),
                                 'color': _clean_color(color, '#2563eb')},
                        'functions': fns, 'calls': itertools.count(1)}
        self._to_viewer({'type': 'addon_request', 'id': aid,
                         'info': tab[aid]['info'], 'functions': fns})
        return {'addon_id': aid, 'state': 'pending'}

    def _addon(self, addon_id):
        a = self._addons().get(addon_id)
        if a is None:
            raise ApiError(-32602, 'no add-on %r' % addon_id)
        return a

    def _addon_push(self, a, event):
        with self._addon_lock:
            a['events'].append(event)
            self._addon_lock.notify_all()

    def addon_wait(self, addon_id, timeout_s=20.0):
        """Next events for the add-on (waits up to timeout_s): accepted,
        rejected, invoke {function, call_id}, closed {reason}."""
        a = self._addon(addon_id)
        end = time.time() + max(0.0, min(float(timeout_s), 30.0))
        with self._addon_lock:
            a['seen'] = time.time()
            while not a['events'] and time.time() < end and \
                    a['state'] != 'gone':
                self._addon_lock.wait(min(1.0, end - time.time()))
                a['seen'] = time.time()
            out, a['events'] = a['events'], []
        return out

    def addon_result(self, addon_id, call_id, ok=True, message=''):
        """The function the user pressed has finished: shown on its panel."""
        a = self._addon(addon_id)
        self._to_viewer({'type': 'addon_event', 'id': addon_id,
                         'call_id': call_id, 'ok': bool(ok),
                         'text': str(message)[:2000], 'done': True})
        return True

    def addon_log(self, addon_id, message, level='info'):
        """A line in the add-on's panel log (level info / warn / error)."""
        a = self._addon(addon_id)
        if a['state'] != 'accepted':
            return False
        self._to_viewer({'type': 'addon_event', 'id': addon_id,
                         'text': str(message)[:2000],
                         'level': level if level in ('info', 'warn', 'error')
                         else 'info'})
        return True

    def addon_close(self, addon_id, reason='closed by the add-on'):
        a = self._addons().get(addon_id)
        if a is None or a['state'] == 'gone':
            return False
        self._addon_end(a, reason, tell_script=False)
        return True

    def addon_list(self):
        return [{'id': a['id'], 'name': a['info']['name'],
                 'state': a['state']} for a in self._addons().values()
                if a['state'] != 'gone']

    # -- from the viewer (WifiGUI._handle)
    def addon_decision(self, addon_id, accepted):
        a = self._addons().get(addon_id)
        if a is None or a['state'] != 'pending':
            return
        a['state'] = 'accepted' if accepted else 'gone'
        self._addon_push(a, {'type': 'accepted' if accepted else 'rejected'})
        if accepted:
            self._to_viewer({'type': 'addon_panel', 'id': addon_id,
                             'info': a['info'], 'functions': a['functions']})

    def addon_invoke(self, addon_id, function):
        a = self._addons().get(addon_id)
        if a is None or a['state'] != 'accepted':
            return
        if function not in [f['name'] for f in a['functions']]:
            return
        call = next(a['calls'])
        self._addon_push(a, {'type': 'invoke', 'function': function,
                             'call_id': call})

    def addon_user_close(self, addon_id):
        a = self._addons().get(addon_id)
        if a is not None and a['state'] != 'gone':
            self._addon_end(a, 'closed in the simulation', tell_script=True)

    def _addon_end(self, a, reason, tell_script):
        a['state'] = 'gone'
        if tell_script:
            self._addon_push(a, {'type': 'closed', 'reason': reason})
        else:
            with self._addon_lock:
                self._addon_lock.notify_all()
        self._to_viewer({'type': 'addon_closed', 'id': a['id'],
                         'reason': reason})

    def _addon_sweep(self):
        while True:
            time.sleep(5)
            now = time.time()
            for a in list(self._addon_tab.values()):
                if a['state'] != 'gone' and now - a['seen'] > ADDON_TIMEOUT_S:
                    self._addon_end(a, 'the add-on stopped answering',
                                    tell_script=True)


class Runtime(Heatmaps, ConfigAPI, Routines, Measures, NetOps, Addons):
    """Live view and control of one Mininet-WiFi network."""

    API = ('devices', 'get_stats', 'get_position', 'set_position') + \
        NetOps.NETOPS_API + Measures.MEASURES_API + Routines.ROUTINES_API + \
        Heatmaps.HEATMAP_API + ConfigAPI.CONFIG_API + Addons.ADDON_API
    DIRECT = ('devices', 'get_position') + NetOps.NETOPS_DIRECT + \
        Routines.ROUTINES_DIRECT + Heatmaps.HEATMAP_DIRECT + \
        Addons.ADDON_DIRECT

    def __init__(self, net, gui=None, data=None, walls=None):
        self.net = net
        self.gui = gui
        self.data = data or {}
        self._walls = walls                 # None: the applied walls
        self.overrides = {}                 # positions of nodes Mininet can't move
        self.server = None
        self._entries = {}
        for section in TOPOLOGY_SECTIONS:
            for entry in self.data.get(section) or []:
                if isinstance(entry, dict) and entry.get('name'):
                    self._entries[entry['name']] = entry
        self._init_netops()
        self._init_measures()
        self._init_routines()
        self._init_heatmaps()

    # ----------------------------------------------------------- nodes ----
    def walls(self):
        return active_walls() if self._walls is None else self._walls

    def _is_router(self, node):
        entry = self._entries.get(node.name) or {}
        x = entry.get('x') or {}
        params = getattr(node, 'params', None) or {}
        return (x.get('role') == 'router' or params.get('role') == 'router'
                or 'router' in type(node).__name__.lower())

    def _groups(self):
        """kind -> [node], each node once, in the network's order."""
        net, seen = self.net, set()
        out = dict((k, []) for k in KINDS)

        def add(kind, nodes):
            for n in nodes or []:
                if n.name not in seen:
                    seen.add(n.name)
                    out[kind].append(n)
        add('ap', getattr(net, 'aps', None))
        add('station', list(getattr(net, 'stations', None) or []) +
            list(getattr(net, 'cars', None) or []))
        add('controller', getattr(net, 'controllers', None))
        add('switch', getattr(net, 'switches', None))
        hosts = list(getattr(net, 'hosts', None) or [])
        add('router', [h for h in hosts if self._is_router(h)])
        add('host', hosts)
        return out

    def node(self, name, kinds=None):
        """(node, kind) for a name, or NoDevice."""
        for kind, nodes in self._groups().items():
            if kinds and kind not in kinds:
                continue
            for n in nodes:
                if n.name == name:
                    return n, kind
        raise NoDevice(name, '/'.join(kinds) if kinds else None)

    @staticmethod
    def check_idle(nodes):
        """Busy(name) when a node's shell is running a command."""
        for n in nodes:
            if n is not None and getattr(n, 'waiting', False):
                raise Busy(n.name)

    def _xyz_of(self, node):
        name = node.name
        if self.gui is not None and name in getattr(self.gui, 'overrides', {}):
            return tuple(self.gui.overrides[name])
        if name in self.overrides:
            return self.overrides[name]
        p = _pos_xyz(getattr(node, 'position', None))
        if p is None:
            p = _pos_xyz((getattr(node, 'params', None) or {}).get('position'))
        if p is None and self.gui is not None:
            fb = getattr(self.gui, 'fallback', {}).get(name)
            p = tuple(fb) if fb else None
        return p

    # ------------------------------------------------------------- API ----
    def devices(self):
        """{"stations": [...], "aps": [...], "switches": [...], "hosts": [...],
        "routers": [...], "controllers": [...]}"""
        return dict((API_GROUPS[k], [n.name for n in v])
                    for k, v in self._groups().items())

    def get_position(self, station):
        """Position {"x", "y", "z"} of any device (None if it has none)."""
        node, _ = self.node(station)
        return _position(self._xyz_of(node))

    def set_position(self, station, x, y, z=0.0):
        """Move a device now. A wireless node walking into a wall stops just
        before it; returns where it actually is."""
        node, kind = self.node(station)
        if any(e.get('name') == node.name and e.get('locked')
               for key in _KIND_OF_LIST for e in self.data.get(key) or []):
            raise ValueError('%s is locked in the editor: unlock it there '
                             'to move it' % node.name)
        goal = (float(x), float(y), float(z))
        wireless = bool(getattr(node, 'wintfs', None))
        if wireless:
            involved = [node]
            if kind == 'ap':
                involved += self._groups()['station']
            self.check_idle(involved)
            start = self._xyz_of(node)
            if start is not None and kind == 'station':
                goal = stop_at_walls(self.walls(), start, goal)
        self._place(node, kind, goal)
        return _position(self._xyz_of(node) or goal)

    def _place(self, node, kind, xyz):
        """Put a node at xyz: Mininet-WiFi moves wireless nodes (links,
        RSSI, association follow); others are only drawn there."""
        if getattr(node, 'wintfs', None) and hasattr(node, 'setPosition'):
            node.setPosition('%.2f,%.2f,%.2f' % tuple(xyz))
            self.overrides.pop(node.name, None)
            if self.gui is not None:
                getattr(self.gui, 'overrides', {}).pop(node.name, None)
                getattr(self.gui, '_pending_moves', {}).pop(node.name, None)
        elif self.gui is not None and hasattr(self.gui, 'overrides'):
            self.gui.overrides[node.name] = tuple(xyz)   # drawn there
        else:
            self.overrides[node.name] = tuple(xyz)

    def get_stats(self, device):
        """What the editor's Inspector shows, live: kind, class, position,
        params, interfaces, wireless settings, association (stations),
        clients and controllers (APs, switches), and the topology's extra
        settings (x: VLANs, SSIDs, security, firewall, commands)."""
        node, kind = self.node(device)
        params = dict((k, _plain_value(v)) for k, v in
                      (getattr(node, 'params', None) or {}).items()
                      if k not in ('wlans', 'position'))
        stats = {'name': node.name, 'kind': kind,
                 'class': type(node).__name__,
                 'position': _position(self._xyz_of(node)),
                 'params': params, 'interfaces': {}, 'wireless': []}
        for intf in self._intfs(node):
            n = str(getattr(intf, 'name', '?'))
            if n == 'lo':
                continue
            stats['interfaces'][n] = {
                'ip': _plain_value(getattr(intf, 'ip', None)),
                'prefix': _plain_value(getattr(intf, 'prefixLen', None)),
                'mac': _plain_value(getattr(intf, 'mac', None))}
        for intf in (getattr(node, 'wintfs', None) or {}).values():
            w = {'name': str(getattr(intf, 'name', '?'))}
            for k in ('mode', 'ssid', 'channel', 'freq', 'txpower',
                      'antennaGain', 'antennaHeight', 'range', 'encrypt'):
                v = getattr(intf, k, None)
                if v not in (None, ''):
                    w[k] = _plain_value(v)
            if kind == 'station':
                w['associated'] = _assoc_name(intf)
                rssi = getattr(intf, 'rssi', None)
                w['rssi_dbm'] = _plain_value(rssi) if rssi not in (None, 0) else None
            stats['wireless'].append(w)
        if kind == 'station':
            aps = [w.get('associated') for w in stats['wireless']]
            stats['association'] = next((a for a in aps if a), None)
        if kind == 'ap':
            stats['clients'] = self._clients_of(node)
        if kind in ('ap', 'switch'):
            stats['controllers'] = [c.name for c in
                                    getattr(self.net, 'controllers', None) or []]
            stats['fail_mode'] = _plain_value(getattr(node, 'failMode', None) or
                                        params.get('failMode'))
        entry = self._entries.get(node.name) or {}
        stats['x'] = _plain_value(entry.get('x') or {})
        lists = self.ip_lists.get(node.name) or {}
        stats['ip_lists'] = {'banned': list(lists.get('banned', [])),
                             'allowed': list(lists.get('allowed', []))}
        if kind == 'station':
            stats['forced_off'] = node.name in self.forced_off
            # wpa_supplicant's state: COMPLETED = logged in; AUTHENTICATING,
            # ASSOCIATING, ASSOCIATED, 4WAY_HANDSHAKE... = a join in progress
            # (an optimizer must not interrupt it); None when not managed
            stats['wpa_state'] = None
            radio = self._wintf(node)
            if radio is not None and self._wpa_socket(radio):
                stats['wpa_state'] = self._wpa_state(node, radio)
        stats['routine'] = None
        if kind == 'station':
            r = self.get_routine(node.name)
            if r is not None:
                stats['routine'] = dict((k, r[k]) for k in (
                    'name', 'play', 'state', 'progress', 'laps', 'planner'))
            stats['controlled'] = node.name in self.controlled
        return stats

    # --------------------------------------------------------- helpers ----
    @staticmethod
    def _intfs(node):
        try:
            return list(node.intfList())
        except Exception:
            return list((getattr(node, 'intfs', None) or {}).values())

    def _clients_of(self, ap):
        names = set()
        for intf in (getattr(ap, 'wintfs', None) or {}).values():
            for sta in getattr(intf, 'associatedStations', None) or []:
                node = getattr(sta, 'node', None)       # station interfaces
                names.add(getattr(node, 'name', None) or
                          getattr(sta, 'name', None))
        for sta in self._groups()['station']:
            for intf in (getattr(sta, 'wintfs', None) or {}).values():
                if _assoc_name(intf) == ap.name:
                    names.add(sta.name)
        return sorted(n for n in names if n)


# ==========================================================================
# runtime/__init__.py 
# ==========================================================================
# Run-time side of the simulator: what the API (simapi) and the viewer do
# to a running Mininet-WiFi network. No Tkinter; Mininet objects are only
# used, never imported, so the unit tests run with fakes.


# ==========================================================================
# simulator API: server 
# ==========================================================================
# Server side of the simulator API (contracts/simapi.py, ADR-3).
#
# Runs inside the simulation process: a TCP listener on 127.0.0.1 only,
# newline-delimited JSON-RPC 2.0, every request checked against the access
# key. Methods come from a backend object (runtime.Runtime) that names them
# in API; the ones in DIRECT never touch a node's shell and run at once, all
# the others run one at a time on a single worker thread holding NODE_LOCK,
# the lock the viewer's bridge thread holds too. Mininet's node.cmd() is not
# thread-safe, so this is what keeps API calls, the viewer and each other from
# mixing commands on one shell.


HOST = '127.0.0.1'                      # never anything else (quality bar)
MAX_LINE = 64 * 1024 * 1024             # a heatmap CSV can be large


def new_id():
    return secrets.token_hex(4)          # 8 hex characters


def new_key():
    return secrets.token_urlsafe(18)     # 24 url-safe characters


def _json_default(v):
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
        register(entry, self.key, self.directory)
        return self

    def stop(self):
        if self._stop.is_set():
            return
        self._stop.set()
        unregister(self.id, self.directory)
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
        conn.sendall((json.dumps(resp, default=_json_default) + '\n').encode())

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


# ==========================================================================
# simulator API: client (outside programs) 
# ==========================================================================
# Client of the simulator API (contracts/simapi.py, `Client`).
#
# Pure standard library: an outside module copies or imports only this file
# (with registry.py and errors.py) to list and control running simulations, also when the
# simulator itself is a compiled program.
#
#     from src.top.libs.simapi import client
#     print(client.list_simulations())
#     sim = client.connect('1a2b3c4d', '<key shown in the viewer>')
#     sim.devices()
#     sim.set_position('sta1', 20, 15)




def list_simulations(directory=None):
    """Every running simulation on this computer (no key needed)."""
    return [public(e) for e in entries(directory)]


class SimulationClient(object):
    """A connection to one running simulation. Any method of
    contracts/simapi.Simulation can be called on it."""

    def __init__(self, info, key, host='127.0.0.1', timeout_s=10.0):
        self.info = public(info)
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


class Addon(object):
    """Write an add-on for a running simulation:

        addon = Addon(sim_id, key, 'Intelligent Wi-Fi', 'What it does',
                      version='1.0', author='me', icon='wifi')

        @addon.function('Optimize now', color='#2563eb', icon='bolt',
                        description='Move every station to its best AP')
        def optimize(sim, addon):
            ...                        # sim: the whole simulator API
            return 'moved 3 stations'  # shown on the panel

        addon.run()                    # asks the user, then serves buttons

    icon: a built-in name (ICON_NAMES), {"path": "x.png"} or {"data":
    base64 PNG / GIF bytes}. Functions run one at a time in a worker
    thread; addon.log() writes to the panel while they run. run() returns
    when the user disconnects, the simulation ends or Ctrl+C."""

    def __init__(self, sim_id, key, name, description='', version='',
                 author='', icon=None, color=None, directory=None):
        self.sim_id, self.key, self.directory = sim_id, key, directory
        self.info = dict(name=name, description=description, version=version,
                         author=author, icon=icon, color=color)
        self.functions, self._fns = [], {}
        self.addon_id = None
        self.sim = None                   # API for the functions
        self._events = self._logc = None
        self._lock = threading.Lock()
        self._jobs = queue.Queue()
        self.connected = threading.Event()
        self.stopped = threading.Event()

    def function(self, label=None, description='', color='#2563eb',
                 text_color='#ffffff', icon=None, name=None):
        """Decorator: fn(sim, addon) becomes a button on the panel."""
        def wrap(fn):
            n = name or fn.__name__
            self.functions.append({'name': n, 'label': label or n,
                                   'description': description,
                                   'color': color, 'text_color': text_color,
                                   'icon': icon})
            self._fns[n] = fn
            return fn
        return wrap

    def log(self, text, level='info'):
        """A line on the add-on's panel (and in this terminal)."""
        print('[%s] %s' % (level, text), flush=True)
        if self.addon_id is None or self.stopped.is_set():
            return
        try:
            with self._lock:
                self._logc.addon_log(addon_id=self.addon_id,
                                     message=str(text), level=level)
        except Exception:
            pass

    def client(self, timeout_s=10.0):
        """One more API connection (for a background thread of your own).
        timeout_s: how long one call may take; force_connect waits up to
        MANUAL_GRACE_S for an EAP login, so use ADDON_CALL_TIMEOUT_S for
        connections that move stations."""
        return connect(self.sim_id, self.key, timeout_s=timeout_s,
                       directory=self.directory)

    def _worker(self):
        while not self.stopped.is_set():
            job = self._jobs.get()
            if job is None:
                return
            name, call = job
            try:
                res = self._fns[name](self.sim, self)
                ok, msg = True, '' if res is None else str(res)
            except Exception as e:                      # shown, not fatal
                ok, msg = False, '%s: %s' % (type(e).__name__, e)
            print('[%s] %s: %s' % ('ok' if ok else 'error', name, msg),
                  flush=True)
            try:
                with self._lock:
                    self._logc.addon_result(addon_id=self.addon_id,
                                            call_id=call, ok=ok,
                                            message=msg)
            except Exception:
                pass

    def run(self):
        """Ask for the connection, then serve the panel's buttons."""
        self._events, self._logc, self.sim = (
            self.client(), self.client(),
            self.client(timeout_s=ADDON_CALL_TIMEOUT_S))
        r = self._events.addon_register(functions=self.functions,
                                        **self.info)
        self.addon_id = r['addon_id']
        print('*** waiting for the user to allow "%s" in the simulation '
              '(3D viewer)...' % self.info['name'], flush=True)
        worker = threading.Thread(target=self._worker, daemon=True)
        worker.start()
        reason = 'stopped'
        try:
            while not self.stopped.is_set():
                # shorter than the client's 10 s socket timeout
                for ev in self._events.addon_wait(addon_id=self.addon_id,
                                                  timeout_s=8):
                    t = ev.get('type')
                    if t == 'accepted':
                        self.connected.set()
                        print('*** connected: the panel is open in the '
                              'simulation', flush=True)
                        self.on_connect()
                    elif t == 'rejected':
                        reason = 'refused by the user'
                        self.stopped.set()
                    elif t == 'closed':
                        reason = ev.get('reason') or 'closed'
                        self.stopped.set()
                    elif t == 'invoke':
                        self._jobs.put((ev['function'], ev['call_id']))
        except KeyboardInterrupt:
            reason = 'stopped with Ctrl+C'
            try:
                self._events.addon_close(addon_id=self.addon_id,
                                         reason='the add-on stopped')
            except Exception:
                pass
        except (OSError, ApiError) as e:
            reason = 'connection lost (%s)' % e
        finally:
            self.stopped.set()
            self._jobs.put(None)
            self.on_disconnect(reason)
            for c in (self._events, self._logc, self.sim):
                try:
                    c.close()
                except Exception:
                    pass
        print('*** disconnected: %s' % reason, flush=True)
        return reason

    # hooks for subclasses / scripts
    def on_connect(self):
        pass

    def on_disconnect(self, reason):
        pass


ADDON_CALL_TIMEOUT_S = 60.0   # > MANUAL_GRACE_S: a join may wait that long


def connect(sim_id, key, timeout_s=10.0, directory=None):
    """Connect to a running simulation by its id and key (both shown in the
    simulator's panel). Raises ApiError(E_BAD_KEY) for a wrong key."""
    info = find(sim_id, directory)
    if info is None:
        raise LookupError('no running simulation with id %r '
                          '(list_simulations() shows them)' % sim_id)
    if key_hash(key) != info.get('key_sha256'):
        raise ApiError(E_BAD_KEY, 'wrong key for simulation %s' % sim_id)
    client = SimulationClient(info, key, host=info.get('host') or '127.0.0.1',
                              timeout_s=timeout_s)
    client.call('ping')                  # fail early on a dead simulation
    return client


# ==========================================================================
# simulator API: serve() 
# ==========================================================================
# The simulator as a library (contracts/simapi.py).
#
# Outside modules use only the client:
#
#     from src.top.libs.simapi import client
#     client.list_simulations()
#     sim = client.connect(sim_id, key)      # both shown in the viewer
#     sim.devices()
#
# The simulation side starts the server with serve(net, gui, data, topology).
# Importing this package needs neither Mininet nor root.


def serve(net, gui=None, data=None, topology='', name=None, directory=None,
          quiet=False):
    """Start the API of a running simulation; returns the SimServer.
    The id and key are printed and shown in the viewer (gui)."""
    startup_progress(0.96, 'Opening the simulator API and the 3D viewer')
    runtime = Runtime(net, gui=gui, data=data)
    if not name:
        base = os.path.splitext(os.path.basename(str(topology or '')))[0]
        name = base or 'default'
    server = SimServer(runtime, name=name, topology=topology,
                       directory=directory).start()
    runtime.server = server
    runtime.start()                     # routines, clock
    if gui is not None and hasattr(gui, 'set_api'):
        gui.runtime = runtime           # clock and routine paths
        gui.set_api({'id': server.id, 'key': server.key, 'port': server.port,
                     'name': name})
    if not quiet:
        print(server.banner(), flush=True)
    return server


# ==========================================================================
# design system: palette, motion, icons, title bar, guide 
# ==========================================================================
# Design system shared by the editor, the simulator viewer and the launcher.
#
# - THEMES: one palette (light / dark) for every app, sharp-edged and flat.
# - Motion: eased tweens for panels, colours, toasts and the camera; one
#   setting ("animations": smooth | instant, shared by all apps) turns every
#   transition into an instant one.
# - Icons: crisp anti-aliased glyphs drawn with Pillow (4x supersampled),
#   cached; no icon (text only) when Pillow is missing.
# - flat_button / hoverable: visual feedback on hover and press.
# - toast: short confirmations that slide in and fade out.
# - TitleBar: a custom title bar like VS Code (no system decorations, square
#   corners, command centre in the middle); falls back to the system one.
# - Guide: next-step hints computed from what the user has done so far.
# - parse_intent: plain-text commands for the command palette ("add 3
#   stations", "connect sta1 to ap2", "dark mode"...).
#
# The top half has no Tk import (tested without a display).

# ================================================================ palette ===
# Every app uses these keys (ui_common.C). New keys: surface, border,
# accent*, ok, info, title*, focus. Old keys kept for the drawing code.
_LIGHT = {
    # surfaces
    'bg': '#f3f4f6', 'bar': '#ffffff', 'tabs': '#eceef2', 'btn': '#eef0f3',
    'surface': '#ffffff', 'surface2': '#f7f8fa', 'border': '#d3d7de',
    'title_bg': '#e4e7ec', 'title_fg': '#1a1d23', 'title_btn': '#d4d8df',
    'grid': '#e1e4e9', 'grid_major': '#c7ccd4', 'axis': '#8a909a',
    'shadow': '#d7dbe1', 'outline': '#ffffff',
    # text
    'text': '#1a1d23', 'muted': '#5c6370', 'tip_bg': '#1a1d23',
    'tip_fg': '#ffffff',
    # accent and states
    'accent': '#2563eb', 'accent_hover': '#1d4ed8', 'accent_soft': '#dbe6fd',
    'on_accent': '#ffffff',
    'focus': '#2563eb', 'ok': '#15803d', 'warn': '#c2261e', 'info': '#0e7490',
    'halo': '#a8c1f5', 'select': '#0b0d11', 'bad_entry': '#fde4e1',
    # devices and links
    'ap': '#2563eb', 'ap_fill': '#e3ebfd', 'ap_ring': '#7ea2f0',
    'sta': '#e8710a', 'sta_ring': '#f2a463', 'car': '#b7471b',
    'ctrl': '#7c3aed', 'switch': '#475063', 'host': '#64707f',
    'rf': '#16a34a', 'rf_glow': '#cdebd6', 'rf_bad': '#dc2626',
    'wired': '#475063', 'control': '#7c3aed', 'peer': '#0d9488',
    'pkt_wifi': '#16a34a', 'pkt_wired': '#2563eb', 'pkt_peer': '#0d9488',
    'x': '#dc2626', 'y': '#16a34a', 'z': '#2563eb', 'wall': '#b45c3d',
}
_DARK = {
    'bg': '#14161a', 'bar': '#1c1f24', 'tabs': '#16181c', 'btn': '#262a31',
    'surface': '#1c1f24', 'surface2': '#22262c', 'border': '#353b44',
    'title_bg': '#0f1114', 'title_fg': '#d7dbe1', 'title_btn': '#2a2f37',
    'grid': '#252930', 'grid_major': '#343a43', 'axis': '#7d848f',
    'shadow': '#202329', 'outline': '#14161a',
    'text': '#e4e7ec', 'muted': '#9aa2ae', 'tip_bg': '#eceef2',
    'tip_fg': '#14161a',
    'accent': '#4c8dff', 'accent_hover': '#6aa1ff', 'accent_soft': '#1d2c48',
    'on_accent': '#ffffff',
    'focus': '#4c8dff', 'ok': '#34d17a', 'warn': '#ff6259', 'info': '#38bdf8',
    'halo': '#35507f', 'select': '#f4f5f7', 'bad_entry': '#4f2626',
    'ap': '#4c8dff', 'ap_fill': '#1a2540', 'ap_ring': '#34589c',
    'sta': '#ff8a2a', 'sta_ring': '#8c5023', 'car': '#ee6430',
    'ctrl': '#a07af5', 'switch': '#a4adbb', 'host': '#8d97a5',
    'rf': '#34d17a', 'rf_glow': '#173826', 'rf_bad': '#ff6259',
    'wired': '#a4adbb', 'control': '#a07af5', 'peer': '#2dd4bf',
    'pkt_wifi': '#34d17a', 'pkt_wired': '#6aa1ff', 'pkt_peer': '#2dd4bf',
    'x': '#f0625a', 'y': '#34d17a', 'z': '#6aa1ff', 'wall': '#cf6c4e',
}
THEMES = {'light': _LIGHT, 'dark': _DARK}
FONT = ('Segoe UI', 9) if sys.platform.startswith('win') else \
    ('TkDefaultFont', 9)
FONT_BOLD = (FONT[0], FONT[1], 'bold')
FONT_SMALL = (FONT[0], 8)
FONT_TITLE = (FONT[0], 10)


def _rgb(c):
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def luminance(c):
    def ch(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in _rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return '#%02x%02x%02x' % tuple(int(round(a[i] + (b[i] - a[i]) * t))
                                   for i in range(3))


# ================================================================= motion ===
class Motion(object):
    """Global animation setting, shared by every app (ui prefs file)."""
    mode = 'smooth'            # 'smooth' | 'instant'
    speed = 1.0                # > 1 = slower
    fps = 60

    @classmethod
    def load(cls):
        p = load_prefs()
        cls.mode = 'instant' if p.get('animations') == 'instant' else 'smooth'

    @classmethod
    def set(cls, mode):
        cls.mode = 'instant' if mode == 'instant' else 'smooth'
        save_prefs(animations=cls.mode)

    @classmethod
    def on(cls):
        return cls.mode != 'instant'


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


class Tween(object):
    """step(eased t) every frame for dur_ms; instant mode: step(1) now."""

    def __init__(self, widget, dur_ms, step, done=None, ease=ease_out):
        self.w, self.step, self.done, self.ease = widget, step, done, ease
        self.dur = max(1.0, dur_ms * Motion.speed) / 1000.0
        self.job, self.alive = None, True
        if not Motion.on() or widget is None:
            self._finish()
            return
        self.t0 = time.time()
        self._frame()

    def _frame(self):
        if not self.alive:
            return
        t = min(1.0, (time.time() - self.t0) / self.dur)
        t_step = time.time()
        try:
            self.step(self.ease(t))
        except Exception:
            self.alive = False
            return
        if t >= 1.0:
            self.alive = False
            if self.done:
                self.done()
            return
        # never faster than a frame can be drawn: slow scenes skip frames
        # instead of piling up work (CPU stays low)
        cost = (time.time() - t_step) * 1000
        try:
            self.job = self.w.after(max(int(1000 / Motion.fps),
                                        int(cost * 1.3)), self._frame)
        except Exception:
            self.alive = False

    def _finish(self):
        self.alive = False
        self.step(1.0)
        if self.done:
            self.done()

    def cancel(self):
        self.alive = False
        if self.job is not None:
            try:
                self.w.after_cancel(self.job)
            except Exception:
                pass


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_angle(a, b, t):
    d = (b - a + math.pi) % (2 * math.pi) - math.pi
    return a + d * t


def camera_blend(a, b, t):
    """Blend two camera states (yaw, pitch, scale, pan, target)."""
    return {'yaw': lerp_angle(a['yaw'], b['yaw'], t),
            'pitch': lerp(a['pitch'], b['pitch'], t),
            'scale': math.exp(lerp(math.log(max(a['scale'], 1e-9)),
                                   math.log(max(b['scale'], 1e-9)), t)),
            'pan': [lerp(a['pan'][i], b['pan'][i], t) for i in (0, 1)],
            'target': tuple(lerp(a['target'][i], b['target'][i], t)
                            for i in range(3))}


def _cam(win):
    return {'yaw': win.yaw, 'pitch': win.pitch, 'scale': win.scale,
            'pan': list(win.pan), 'target': tuple(win.target)}


def _set_cam(win, c):
    win.yaw, win.pitch, win.scale = c['yaw'], c['pitch'], c['scale']
    win.pan, win.target = list(c['pan']), tuple(c['target'])


def smooth_camera(win, change, dur_ms=320):
    """Run change() (which moves the camera at once), then glide from the
    old view to the new one. Instant mode: just the change."""
    start = _cam(win)
    change()
    goal = _cam(win)
    if not Motion.on() or start == goal:
        return
    prev = getattr(win, '_cam_tween', None)
    if prev is not None:
        prev.cancel()
    _set_cam(win, start)

    perf = getattr(win, 'perf', None)

    def hold(on):                        # glide frames do not judge quality
        if perf is not None:
            perf.hold = on

    def step(t):
        _set_cam(win, camera_blend(start, goal, t))
        (getattr(win, 'redraw_now', None) or win.redraw)()

    def done():
        hold(False)
        win.redraw()
    hold(True)
    win._cam_tween = Tween(win.root, dur_ms, step, done, ease=ease_in_out)


def fade_in(top, dur_ms=160):
    """Fade a new window in (where the window manager supports alpha)."""
    try:
        top.attributes('-alpha', 0.0 if Motion.on() else 1.0)
    except Exception:
        return
    Tween(top, dur_ms, lambda t: top.attributes('-alpha', t))


def color_to(widget, opt, goal, dur_ms=120):
    try:
        start = widget.winfo_rgb(widget.cget(opt))
    except Exception:
        return
    s = '#%02x%02x%02x' % tuple(v // 256 for v in start)
    prev = getattr(widget, '_ct', {}).get(opt)
    if prev is not None:
        prev.cancel()
    t = Tween(widget, dur_ms,
              lambda k: widget.configure(**{opt: mix(s, goal, k)}))
    if not hasattr(widget, '_ct'):
        try:
            widget._ct = {}
        except Exception:
            return
    widget._ct[opt] = t


def slide_open(frame, show, dur_ms=180, pack=None):
    """Grow (show=True) or shrink a packed frame's height smoothly."""
    pack = pack or {'fill': 'x'}
    if not Motion.on():
        if show:
            frame.pack(**pack)
        else:
            frame.pack_forget()
        return
    frame.update_idletasks()
    if show:
        frame.pack(**pack)
        frame.update_idletasks()
    full = max(frame.winfo_reqheight(), 1)
    frame.pack_propagate(False)
    frame.configure(height=1 if show else full)

    def step(t):
        h = full * (t if show else 1 - t)
        frame.configure(height=max(1, int(h)))

    def done():
        frame.pack_propagate(True)
        if not show:
            frame.pack_forget()
    Tween(frame, dur_ms, step, done)


# ================================================================== icons ===
_ICON_CACHE = {}
ICON_NAMES = ('new', 'open', 'save', 'undo', 'redo', 'select', 'link', 'wall',
              'picture', 'delete', 'fit', 'top', 'view3d', 'play', 'stop',
              'check', 'settings', 'search', 'help', 'heat', 'route', 'clock',
              'eye', 'lock', 'wifi', 'export', 'auto', 'random', 'tree',
              'terminal', 'ap', 'sta', 'car', 'host', 'switch', 'ctrl',
              'minimize', 'maximize', 'restore', 'close', 'shield', 'vlan',
              'gpu', 'bolt')


def _drawn(d, name, s, col, w):
    """The more detailed glyphs, in fractions of the box (0..1)."""
    P = lambda fx, fy: (fx * s, fy * s)                     # noqa
    B = lambda x0, y0, x1, y1: [x0 * s, y0 * s, x1 * s, y1 * s]  # noqa
    L = lambda *pts: d.line([P(*q) for q in pts], fill=col, width=w,  # noqa
                            joint='curve')
    clear = (0, 0, 0, 0)
    if name in ('undo', 'redo'):
        f = (lambda x: x) if name == 'undo' else (lambda x: 1 - x)  # mirror
        L((f(.26), .34), (f(.56), .34))
        L((f(.56), .78), (f(.36), .78))
        x0, x1 = sorted((f(.34), f(.78)))
        d.arc(B(x0, .34, x1, .78), -90 if name == 'undo' else 90,
              90 if name == 'undo' else 270, fill=col, width=w)
        L((f(.38), .20), (f(.22), .34), (f(.38), .48))
    elif name == 'link':
        r = .14 * s
        d.rounded_rectangle(B(.10, .36, .58, .64), r, outline=col, width=w)
        d.rounded_rectangle(B(.42, .36, .90, .64), r, outline=col, width=w)
    elif name == 'wall':
        L((.14, .24), (.86, .24), (.86, .76), (.14, .76), (.14, .24))
        L((.14, .413), (.86, .413))
        L((.14, .587), (.86, .587))
        for x, y0, y1 in ((.5, .24, .413), (.32, .413, .587),
                          (.68, .413, .587), (.5, .587, .76)):
            L((x, y0), (x, y1))
    elif name == 'help':
        d.ellipse(B(.14, .14, .86, .86), outline=col, width=w)
        d.arc(B(.39, .27, .61, .49), 180, 400, fill=col, width=w)
        L((.585, .455), (.5, .52), (.5, .60))
        d.ellipse(B(.455, .67, .545, .76), fill=col)
    elif name == 'route':
        L((.24, .76), (.54, .76))
        d.arc(B(.40, .48, .68, .76), -90, 90, fill=col, width=w)
        L((.54, .48), (.40, .48))
        d.arc(B(.26, .26, .54, .48), 90, 270, fill=col, width=w)
        L((.40, .26), (.52, .26))
        d.ellipse(B(.14, .70, .26, .82), fill=col)
        d.ellipse(B(.60, .10, .86, .36), fill=col)          # pin
        d.polygon([P(.62, .28), P(.73, .46), P(.84, .28)], fill=col)
        d.ellipse(B(.69, .19, .77, .27), fill=clear)
    elif name == 'eye':
        n = 16
        top = [P(.12 + .76 * i / n, .5 - .24 * math.sin(math.pi * i / n))
               for i in range(n + 1)]
        bot = [P(.12 + .76 * i / n, .5 + .24 * math.sin(math.pi * i / n))
               for i in range(n, -1, -1)]
        d.line(top + bot, fill=col, width=w, joint='curve')
        d.ellipse(B(.37, .37, .63, .63), outline=col, width=w)
        d.ellipse(B(.45, .45, .55, .55), fill=col)
    elif name == 'settings':
        teeth, pts = 8, []
        for i in range(teeth * 2):
            ang = math.pi * i / teeth
            r = .36 if i % 2 == 0 else .27
            for da in (-.17, .17):
                pts.append(P(.5 + r * math.cos(ang + da),
                             .5 + r * math.sin(ang + da)))
        d.line(pts + pts[:1], fill=col, width=w, joint='curve')
        d.ellipse(B(.39, .39, .61, .61), outline=col, width=w)
    elif name == 'tree':
        L((.22, .16), (.22, .80))
        for y in (.30, .52, .74):
            L((.22, y), (.44, y))
            d.rectangle(B(.48, y - .07, .84, y + .07), outline=col, width=w)
        d.rectangle(B(.14, .10, .30, .22), fill=col)
    elif name == 'ap':
        d.rounded_rectangle(B(.12, .56, .88, .82), .05 * s, outline=col,
                            width=w)
        L((.28, .56), (.22, .20))
        L((.72, .56), (.78, .20))
        for x in (.32, .44, .56):
            d.ellipse(B(x - .035, .655, x + .035, .725), fill=col)
        L((.66, .69), (.76, .69))
        d.arc(B(.38, .18, .62, .42), 220, 320, fill=col, width=w)
        d.arc(B(.30, .10, .70, .50), 225, 315, fill=col, width=w)
    elif name == 'sta':
        d.rounded_rectangle(B(.22, .22, .78, .62), .03 * s, outline=col,
                            width=w)
        L((.22, .62), (.10, .76), (.90, .76), (.78, .62))
        L((.44, .69), (.56, .69))
    elif name == 'car':
        L((.10, .66), (.10, .52), (.24, .48), (.34, .32), (.66, .32),
          (.78, .48), (.90, .52), (.90, .66), (.82, .66))
        L((.42, .66), (.58, .66))
        L((.18, .66), (.10, .66))
        L((.30, .48), (.78, .48))
        L((.50, .32), (.50, .48))
        for x in (.30, .70):
            d.ellipse(B(x - .11, .55, x + .11, .77), outline=col, width=w)
    elif name == 'switch':
        d.rounded_rectangle(B(.08, .32, .92, .68), .04 * s, outline=col,
                            width=w)
        for i in range(5):
            x = .18 + i * .13
            d.rectangle(B(x, .43, x + .08, .53), fill=col)
        L((.18, .60), (.60, .60))
        d.ellipse(B(.76, .44, .84, .52), fill=col)
    elif name == 'gpu':
        L((.10, .18), (.10, .84))
        d.rectangle(B(.10, .26, .90, .68), outline=col, width=w)
        d.ellipse(B(.22, .33, .50, .61), outline=col, width=w)
        d.ellipse(B(.33, .44, .39, .50), fill=col)
        d.rectangle(B(.60, .38, .78, .56), fill=col)
        for x in (.30, .42, .54, .66):
            L((x, .68), (x, .78))
    else:
        return False
    return True


def _glyph(d, name, s, col, bg):
    """Draw icon `name` in a box of size s (ImageDraw d, already 4x)."""
    w = max(2, s // 12)
    m = s * 0.18                              # margin
    a, b = m, s - m
    mid = s / 2
    L = lambda pts: d.line(pts, fill=col, width=w, joint='curve')  # noqa
    R = lambda box, fill=None: d.rectangle(box, outline=col, width=w,  # noqa
                                           fill=fill)
    if _drawn(d, name, s, col, max(2, s // 14)):
        return
    if name == 'new':
        L([(a + s * .1, a), (b - s * .2, a), (b, a + s * .2), (b, b),
           (a + s * .1, b), (a + s * .1, a)])
        L([(mid, mid - s * .14), (mid, mid + s * .14)])
        L([(mid - s * .14, mid), (mid + s * .14, mid)])
    elif name == 'open':
        L([(a, b), (a, a + s * .1), (mid - s * .05, a + s * .1),
           (mid + s * .05, a + s * .22), (b, a + s * .22), (b, b), (a, b)])
        L([(a, mid), (b, mid)])
    elif name == 'save':
        R([a, a, b, b])
        R([a + s * .16, a, b - s * .16, a + s * .22])
        R([a + s * .12, mid + s * .04, b - s * .12, b])
    elif name == 'select':
        d.polygon([(a + s * .1, a), (a + s * .1, b - s * .08),
                   (mid - s * .04, mid + s * .14), (mid + s * .14, b),
                   (mid + s * .26, b - s * .1), (mid + s * .06, mid + s * .06),
                   (b - s * .08, mid + s * .04)], fill=col)
    elif name == 'picture':
        R([a, a + s * .06, b, b - s * .06])
        d.polygon([(a + s * .06, b - s * .12), (mid - s * .08, mid),
                   (mid + s * .1, b - s * .22), (mid + s * .2, mid + s * .06),
                   (b - s * .06, b - s * .12)], fill=col)
        d.ellipse([b - s * .26, a + s * .14, b - s * .12, a + s * .28],
                  fill=col)
    elif name == 'delete':
        L([(a, a + s * .14), (b, a + s * .14)])
        L([(mid - s * .1, a), (mid + s * .1, a)])
        L([(a + s * .1, a + s * .14), (a + s * .16, b), (b - s * .16, b),
           (b - s * .1, a + s * .14)])
    elif name == 'fit':
        for (x, y, dx, dy) in ((a, a, 1, 1), (b, a, -1, 1), (a, b, 1, -1),
                               (b, b, -1, -1)):
            L([(x, y + dy * s * .22), (x, y), (x + dx * s * .22, y)])
        R([mid - s * .12, mid - s * .12, mid + s * .12, mid + s * .12])
    elif name == 'top':
        R([a, a, b, b])
        L([(mid, a), (mid, b)])
        L([(a, mid), (b, mid)])
    elif name == 'view3d':
        d.polygon([(mid, a), (b, a + s * .18), (mid, mid), (a, a + s * .18)],
                  outline=col, width=w)
        L([(a, a + s * .18), (a, b - s * .18), (mid, b), (b, b - s * .18),
           (b, a + s * .18)])
        L([(mid, mid), (mid, b)])
    elif name == 'play':
        d.polygon([(a + s * .1, a), (b, mid), (a + s * .1, b)], fill=col)
    elif name == 'stop':
        d.rectangle([a + s * .06, a + s * .06, b - s * .06, b - s * .06],
                    fill=col)
    elif name == 'check':
        L([(a, mid), (mid - s * .08, b - s * .1), (b, a + s * .06)])
    elif name == 'search':
        d.ellipse([a, a, mid + s * .12, mid + s * .12], outline=col, width=w)
        L([(mid + s * .08, mid + s * .08), (b, b)])
    elif name == 'heat':
        for i, r in enumerate((.36, .24, .12)):
            d.ellipse([mid - s * r, mid - s * r, mid + s * r, mid + s * r],
                      outline=col, width=w)
    elif name == 'clock':
        d.ellipse([a, a, b, b], outline=col, width=w)
        L([(mid, a + s * .16), (mid, mid), (mid + s * .16, mid + s * .1)])
    elif name == 'lock':
        R([a + s * .06, mid - s * .04, b - s * .06, b])
        d.arc([mid - s * .2, a, mid + s * .2, mid + s * .24], 180, 0,
              fill=col, width=w)
    elif name == 'wifi':
        for r in (.4, .27, .14):
            d.arc([mid - s * r, b - s * r - s * .06, mid + s * r,
                   b + s * r - s * .06], 225, 315, fill=col, width=w)
        d.ellipse([mid - s * .06, b - s * .1, mid + s * .06, b + s * .02],
                  fill=col)
    elif name == 'export':
        R([a, mid - s * .04, b, b])
        L([(mid, a), (mid, mid + s * .14)])
        L([(mid - s * .14, a + s * .14), (mid, a), (mid + s * .14, a + s * .14)])
    elif name == 'auto':
        d.polygon([(mid + s * .06, a), (a + s * .1, mid + s * .06),
                   (mid, mid + s * .06), (mid - s * .06, b),
                   (b - s * .1, mid - s * .06), (mid, mid - s * .06)],
                  fill=col)
    elif name == 'bolt':
        d.polygon([(mid + s * .06, a), (a + s * .14, mid + s * .06),
                   (mid, mid + s * .06), (mid - s * .06, b),
                   (b - s * .14, mid - s * .06), (mid, mid - s * .06)],
                  fill=col)
    elif name == 'random':
        R([a, a, b, b])
        for (fx, fy) in ((.3, .3), (.7, .7), (.5, .5), (.3, .7), (.7, .3)):
            x, y = a + (b - a) * fx, a + (b - a) * fy
            d.ellipse([x - w, y - w, x + w, y + w], fill=col)
    elif name == 'terminal':
        R([a, a + s * .06, b, b - s * .06])
        L([(a + s * .14, mid - s * .12), (a + s * .3, mid),
           (a + s * .14, mid + s * .12)])
        L([(mid, mid + s * .14), (b - s * .14, mid + s * .14)])
    elif name == 'host':
        R([a, a, b, mid + s * .14])
        L([(mid, mid + s * .14), (mid, b)])
        L([(a + s * .14, b), (b - s * .14, b)])
    elif name == 'ctrl':
        pts = [(mid + s * .36 * math.cos(math.pi / 6 + i * math.pi / 3),
                mid + s * .36 * math.sin(math.pi / 6 + i * math.pi / 3))
               for i in range(6)]
        d.polygon(pts, outline=col, width=w)
        d.ellipse([mid - s * .1, mid - s * .1, mid + s * .1, mid + s * .1],
                  fill=col)
    elif name == 'minimize':
        L([(a + s * .1, mid), (b - s * .1, mid)])
    elif name == 'maximize':
        R([a + s * .1, a + s * .1, b - s * .1, b - s * .1])
    elif name == 'restore':
        R([a + s * .1, a + s * .26, b - s * .26, b - s * .1])
        L([(a + s * .26, a + s * .26), (a + s * .26, a + s * .1),
           (b - s * .1, a + s * .1), (b - s * .1, b - s * .26),
           (b - s * .26, b - s * .26)])
    elif name == 'close':
        L([(a + s * .1, a + s * .1), (b - s * .1, b - s * .1)])
        L([(b - s * .1, a + s * .1), (a + s * .1, b - s * .1)])
    elif name == 'shield':
        d.polygon([(mid, a), (b, a + s * .14), (b - s * .08, mid + s * .14),
                   (mid, b), (a + s * .08, mid + s * .14), (a, a + s * .14)],
                  outline=col, width=w)
    elif name == 'vlan':
        for y in (a + s * .1, mid, b - s * .1):
            L([(a, y), (b, y)])
        for x in (a + s * .2, b - s * .2):
            L([(x, a), (x, b)])
    else:                                    # unknown: a small square
        R([mid - s * .2, mid - s * .2, mid + s * .2, mid + s * .2])


def icon(name, size=16, color='#1a1d23', bg=None):
    """Tk PhotoImage of an icon (cached), or None without Pillow. size is
    in 96-dpi pixels; it follows Windows display scaling (DPI)."""
    size = max(1, int(round(size * DPI)))
    key = (name, size, color, bg)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    try:
        from PIL import Image, ImageDraw, ImageTk
    except ImportError:
        _ICON_CACHE[key] = None
        return None
    k = 4
    img = Image.new('RGBA', (size * k, size * k), (0, 0, 0, 0))
    _glyph(ImageDraw.Draw(img), name, size * k, color, bg)
    img = img.resize((size, size), Image.LANCZOS)
    try:
        ph = ImageTk.PhotoImage(img)
    except Exception:                         # no Tk root yet
        return None
    _ICON_CACHE[key] = ph
    return ph


def clear_icon_cache():
    _ICON_CACHE.clear()


_TINTED = []                 # (widget, name, size, colour key)


APP_CLASS = 'Mininet-wifi'        # WM_CLASS: taskbar name and grouping
APP_VERSION = '0.7.2'             # app version, also tagged into saved files


def app_icon_path():
    """resources/ico.png next to the sources, or next to a compiled tool."""
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.path.dirname(here), here,
                 os.path.dirname(os.path.realpath(sys.argv[0]))):
        p = os.path.join(base, 'resources', 'ico.png')
        if os.path.isfile(p):
            return p
    return None


def set_app_icon(root):
    """The app's icon on every window of this Tk (taskbar, Alt+Tab),
    instead of the generic Python / Tk one. Tk 8.6 reads PNG itself."""
    p = app_icon_path()
    if not p:
        return
    try:
        import tkinter
        img = tkinter.PhotoImage(master=root, file=p)
        big = img.subsample(max(1, img.width() // 128))
        small = img.subsample(max(1, img.width() // 32))
        root.iconphoto(True, big, small)
        root._wim_icon = (img, big, small)        # keep them alive
    except Exception:                    # never block a window over an icon
        pass


def bind_icon(w, name, size, key):
    """Give widget w icon `name` in palette colour C[key]; retint() redoes
    it after a theme change."""
    img = icon(name, size, _C()[key])
    if img is None:
        return None
    try:
        w.configure(image=img)
    except Exception:
        return None
    w._img = img
    _TINTED.append((w, name, size, key))
    return img


def retint():
    """Re-colour every bound icon with the current palette."""
    alive = []
    for w, name, size, key in _TINTED:
        try:
            if not w.winfo_exists():
                continue
            img = icon(name, size, _C()[key])
            w.configure(image=img)
            w._img = img
            alive.append((w, name, size, key))
        except Exception:
            continue
    _TINTED[:] = alive


# ================================================================= guide ===
def editor_steps(s):
    """Next steps for the editor. s: counts and flags summarising the
    network. Returns [(text, action)] most urgent first; action is a key
    the editor maps to a method (see Editor.guide_action)."""
    out = []
    aps, stas = s.get('ap', 0), s.get('sta', 0) + s.get('car', 0)
    if not aps:
        out.append(('Start here: place an access point. Press A (or Insert '
                    '> Access point), then click the floor.', 'tool:ap'))
    if aps and not stas:
        out.append(('Add stations: press S, then click where users sit. '
                    'They join the strongest AP in range.', 'tool:sta'))
    if s.get('out_of_range'):
        out.append(('%d station%s out of range of every AP: move them '
                    'closer or raise the AP range.' % (
                        s['out_of_range'], '' if s['out_of_range'] == 1
                        else 's'), 'select:out_of_range'))
    if aps > 1 and not s.get('ap_links'):
        out.append(('Your APs are not cabled together: Auto-configure adds '
                    'the cables, a controller and channels in one go.',
                    'autoconf'))
    if s.get('problems'):
        out.append(('%d problem%s would stop the simulation: open Check '
                    'network to see and fix them.' % (
                        s['problems'], '' if s['problems'] == 1 else 's'),
                    'check'))
    if aps and stas and not s.get('walls'):
        out.append(('Optional: draw walls (W) so the signal model knows '
                    'your floor plan.', 'tool:wall'))
    if aps and stas and not s.get('security'):
        out.append(('Optional: secure the network (Network > Network '
                    'settings: SSIDs, WPA3, accounts, VLANs).', 'netsettings'))
    if s.get('dirty'):
        out.append(('Unsaved changes: press Ctrl+S to save into data/.',
                    'save'))
    if aps and stas and not s.get('problems') and not s.get('dirty'):
        out.append(('Ready: run it from the launcher, or Export .py for a '
                    'stand-alone script.', 'export'))
    return out


def viewer_steps(s):
    out = []
    if not s.get('nodes'):
        out.append(('Waiting for the network: the simulator is still '
                    'starting.', None))
        return out
    if s.get('disconnected'):
        out.append(('%d station%s not connected: drag it next to an AP, or '
                    'right-click > Connect to.' % (
                        s['disconnected'],
                        '' if s['disconnected'] == 1 else 's'),
                    'select:disconnected'))
    if s.get('api') and not s.get('heatmaps'):
        out.append(('Coverage map: run src/ai/planner.py heatmap topo.json '
                    '--push ID KEY to show a heatmap here.', 'api'))
    if s.get('routines') and not s.get('routines_running'):
        out.append(('Routines are paused: press Play in the Routines group '
                    'to walk the stations.', 'routines'))
    if not out:
        out.append(('All stations connected. Click a device to inspect it, '
                    'or press C for the Mininet CLI.', None))
    return out


# ================================================================ intents ===
_KIND_WORDS = {
    'ap': ('ap', 'aps', 'access point', 'access points', 'accesspoint',
           'router', 'routers'),
    'sta': ('station', 'stations', 'sta', 'stas', 'laptop', 'laptops',
            'phone', 'phones', 'client', 'clients', 'user', 'users'),
    'car': ('car', 'cars', 'vehicle', 'vehicles'),
    'host': ('host', 'hosts', 'server', 'servers', 'pc', 'pcs'),
    'switch': ('switch', 'switches'),
    'ctrl': ('controller', 'controllers'),
}
KIND_TEXT = {'ap': 'access point', 'sta': 'station', 'car': 'car',
             'host': 'host', 'switch': 'switch', 'ctrl': 'controller'}
_NUM = {'a': 1, 'an': 1, 'one': 1, 'two': 2, 'three': 3, 'four': 4,
        'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10}


def _kind(word):
    w = word.strip().lower()
    for k, words in _KIND_WORDS.items():
        if w in words:
            return k
    return None


def parse_intent(text, names=()):
    """Plain text -> [(label, spec)] the app can run. spec is a tuple:
    ('add', kind, n) ('link', a, b) ('move', name, x, y) ('select', name)
    ('delete', name) ('tool', kind) ('theme', 'dark'|'light')
    ('animations', 'smooth'|'instant') ('do', what) where what is one of
    save open new fit top 3d check autoconf export undo redo help run."""
    t = ' '.join(text.lower().replace(',', ' ').split())
    if not t:
        return []
    names = list(names)
    lower = dict((n.lower(), n) for n in names)
    out = []
    num = r'(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten)'
    m = re.match(r'^(?:add|place|create|new|insert|put)\s+(?:%s\s+)?(.+?)'
                 r'(?:\s+here)?$' % num, t)
    if m:
        n = m.group(1)
        k = _kind(m.group(2))
        if k:
            count = int(n) if n and n.isdigit() else _NUM.get(n or '', 1)
            count = max(1, min(count, 50))
            word = KIND_TEXT[k]
            out.append(('Add %d %s' % (count, word if count == 1 else
                                       word + ('es' if word.endswith('h')
                                               else 's')),
                        ('add', k, count)))
    m = re.match(r'^(?:connect|link|join|associate|attach)\s+(\S+)\s+'
                 r'(?:to|with|and|on)\s+(\S+)$', t)
    if m and m.group(1) in lower and m.group(2) in lower:
        a, b = lower[m.group(1)], lower[m.group(2)]
        out.append(('Link %s to %s' % (a, b), ('link', a, b)))
    m = re.match(r'^(?:move|put|place|go)\s+(\S+)\s+(?:to\s+)?\(?'
                 r'(-?[\d.]+)\s+(-?[\d.]+)\)?$', t)
    if m and m.group(1) in lower:
        n = lower[m.group(1)]
        x, y = float(m.group(2)), float(m.group(3))
        out.append(('Move %s to (%g, %g)' % (n, x, y), ('move', n, x, y)))
    m = re.match(r'^(?:select|find|show|go to|goto|where is|zoom to)\s+(\S+)$',
                 t)
    if m and m.group(1) in lower:
        out.append(('Select %s' % lower[m.group(1)],
                    ('select', lower[m.group(1)])))
    m = re.match(r'^(?:delete|remove|erase)\s+(\S+)$', t)
    if m and m.group(1) in lower:
        out.append(('Delete %s' % lower[m.group(1)],
                    ('delete', lower[m.group(1)])))
    if re.search(r'\b(dark)\b', t) and re.search(r'mode|theme|dark$', t):
        out.append(('Switch to dark mode', ('theme', 'dark')))
    if re.search(r'\b(light)\b', t) and re.search(r'mode|theme|light$', t):
        out.append(('Switch to light mode', ('theme', 'light')))
    if re.search(r'(no|disable|stop|turn off|without)\s+anim', t) or \
            re.search(r'\binstant\b', t):
        out.append(('Instant transitions (no animations)',
                    ('animations', 'instant')))
    elif re.search(r'(enable|turn on|smooth)\s*anim|smooth', t):
        out.append(('Smooth animations', ('animations', 'smooth')))
    verbs = (('save', r'^save( it| file| topology)?$'),
             ('open', r'^open( a)?( file| topology)?$'),
             ('new', r'^(new|blank)( file| network| topology)?$'),
             ('fit', r'^(fit|fit view|show all|zoom (to )?fit|see everything)$'),
             ('top', r'^(top|top view|from above|2d)$'),
             ('3d', r'^(3d|3d view|perspective)$'),
             ('check', r'^(check|check network|validate|verify|problems?)$'),
             ('autoconf', r'^(auto ?config(ure)?|fix (it|everything|all))$'),
             ('export', r'^export( py| script)?$'),
             ('undo', r'^undo$'), ('redo', r'^redo$'),
             ('help', r'^(help|shortcuts|controls|\?)$'),
             ('run', r'^(run|start|simulate)( it| network| simulation)?$'))
    for what, rx in verbs:
        if re.match(rx, t):
            out.append((what.capitalize() if what != '3d' else '3D view',
                        ('do', what)))
    m = re.match(r'^(?:tool\s+)?(\w[\w ]*?)(?:\s+tool)?$', t)
    if m and not out:
        k = _kind(m.group(1))
        if k:
            out.append(('Place a %s (click the floor)' % KIND_TEXT[k],
                        ('tool', k)))
    return out


# ===================================================================== Tk ===
def _C():
    return C


_HOVERS = []                 # (widget, colours, opt): apply_theme recolours


def hoverable(w, normal, hover, press=None, opt='bg'):
    """Colour feedback: smooth on hover, instant on press. The colours
    follow theme changes (apply_theme)."""
    col = {'normal': normal, 'hover': hover, 'press': press or hover}
    _HOVERS.append((w, col, opt))

    def enter(e=None):
        if str(w.cget('state')) != 'disabled':
            color_to(w, opt, col['hover'])

    def leave(e=None):
        color_to(w, opt, col['normal'])

    def down(e=None):
        try:
            w.configure(**{opt: col['press']})
        except Exception:
            pass
    w.bind('<Enter>', enter, add='+')
    w.bind('<Leave>', leave, add='+')
    w.bind('<ButtonPress-1>', down, add='+')
    w.bind('<ButtonRelease-1>', enter, add='+')
    return w


def flat_button(tk, parent, text, cmd, accent=False, icon_name=None,
                width=None, compact=False):
    """Sharp, flat button with a 1 px border and hover / press feedback."""
    C = _C()
    bg = C['accent'] if accent else C['btn']
    fg = '#ffffff' if accent else C['text']
    hov = C['accent_hover'] if accent else C['accent_soft']
    b = tk.Button(parent, text=text, command=cmd, relief='flat', bd=0,
                  bg=bg, fg=fg, activebackground=hov,
                  activeforeground=fg, highlightthickness=1,
                  highlightbackground=C['accent'] if accent else C['border'],
                  highlightcolor=C['focus'], padx=4 if compact else 8,
                  pady=0 if compact else 2, cursor='hand2', font=FONT,
                  takefocus=1)
    img = bind_icon(b, icon_name, 16,
        'on_accent' if accent else 'text') if icon_name else None
    if img is not None:
        b.configure(compound='left' if text else 'center')
    if width and img is None:          # with an icon: as wide as its content
        b.configure(width=width)
    hoverable(b, bg, hov)
    return b


class Toasts(object):
    """Short messages at the bottom right: slide up, stay, fade out."""
    COL = {'info': 'accent', 'ok': 'ok', 'warn': 'warn'}

    def __init__(self, root):
        self.root, self.items = root, []

    def show(self, text, kind='info', ms=2600):
        import tkinter as tk
        C = _C()
        f = tk.Frame(self.root, bg=C['surface'], highlightthickness=1,
                     highlightbackground=C['border'])
        tk.Frame(f, width=3, bg=C[self.COL.get(kind, 'accent')]).pack(
            side='left', fill='y')
        lb = tk.Label(f, text=text, bg=C['surface'], fg=C['text'], font=FONT,
                      padx=10, pady=6, justify='left', wraplength=360)
        lb.pack(side='left')
        f.bind('<Button-1>', lambda e: self.hide(f))
        lb.bind('<Button-1>', lambda e: self.hide(f))
        self.items.append(f)
        self.layout(f)
        self.root.after(ms, lambda: self.hide(f))
        return f

    def layout(self, new=None):
        y = 16
        for f in reversed(self.items):
            f.update_idletasks()
            h = f.winfo_reqheight()
            goal = 1.0 - (y + h) / max(self.root.winfo_height(), 1)
            if f is new and Motion.on():
                Tween(f, 180, lambda t, f=f, g=goal: f.place(
                    relx=1.0, rely=g + 0.04 * (1 - t), x=-16, anchor='ne'))
            else:
                f.place(relx=1.0, rely=goal, x=-16, anchor='ne')
            y += h + 8

    def hide(self, f):
        if f not in self.items:
            return
        self.items.remove(f)
        try:
            f.destroy()
        except Exception:
            pass
        self.layout()


class TitleBar(object):
    """Custom title bar (VS Code style): app icon, menus area, a command
    centre, window buttons. The system decorations are removed while the
    window stays a normal managed window (taskbar, Alt+Tab, focus):
    Windows: caption style bits + square corners (DWM), X11 / XWayland:
    _MOTIF_WM_HINTS. Any failure keeps the system title bar."""

    H = int(round(32 * DPI))

    def __init__(self, tk, root, title, on_close, on_search=None,
                 app_icon='wifi', resizable=True):
        self.tk, self.root, self.on_close = tk, root, on_close
        C = _C()
        self.frame = tk.Frame(root, bg=C['title_bg'], height=self.H)
        self.frame.pack(side='top', fill='x')
        self.frame.pack_propagate(False)
        self.logo = tk.Label(self.frame, bg=C['title_bg'], padx=10)
        bind_icon(self.logo, app_icon, 16, 'accent')
        self.logo.pack(side='left')
        self.menus = tk.Frame(self.frame, bg=C['title_bg'])
        self.menus.pack(side='left')
        self.btns = tk.Frame(self.frame, bg=C['title_bg'])
        self.btns.pack(side='right', fill='y')
        for name, fn, danger in (('minimize', self.minimize, False),
                                 ('maximize', self.toggle_max, False),
                                 ('close', on_close, True)):
            b = tk.Label(self.btns, bg=C['title_bg'], width=44,
                         cursor='hand2')
            bind_icon(b, name, 12, 'title_fg')
            b.pack(side='left', fill='y')
            b.bind('<ButtonRelease-1>', lambda e, f=fn: f())
            hoverable(b, C['title_bg'], '#e81123' if danger
                      else C['title_btn'])
            if name == 'maximize':
                self.max_btn = b
        self.center = tk.Label(self.frame, text='', bg=C['title_btn'],
                               fg=C['muted'], font=FONT_SMALL, padx=40,
                               pady=2, cursor='hand2')
        self.title = tk.Label(self.frame, text=title, bg=C['title_bg'],
                              fg=C['title_fg'], font=FONT_TITLE)
        self.searchable = bool(on_search)
        if on_search:                    # command centre shows the title
            self.center.configure(compound='left', padx=16)
            bind_icon(self.center, 'search', 12, 'muted')
            self.center.place(relx=0.5, rely=0.5, anchor='center')
            self.center.bind('<Button-1>', lambda e: on_search())
            hoverable(self.center, C['title_btn'], C['border'])
            self.set_title(title)
        else:
            self.title.place(relx=0.5, rely=0.5, anchor='center')
        for w in (self.frame, self.title, self.logo, self.menus):
            w.bind('<ButtonPress-1>', self.start_move)
            w.bind('<B1-Motion>', self.move)
            w.bind('<Double-Button-1>', lambda e: self.toggle_max())
        self.maxed, self.normal_geo = False, None
        self.active = strip_decorations(root)
        if self.active:              # every pop-up window gets one too
            install_dialog_chrome(root)
        if not self.active:                     # system bar stays: no copy
            self.frame.pack_forget()
        self.grips = ResizeGrips(root) if (self.active and
                                            resizable) else None
        if self.active:                         # saved size too big: maximize
            root.after_idle(self._fit_screen)

    def _fit_screen(self):
        x, y, w, h = win_rect(self.root)
        ax, ay, aw, ah = work_area(self.root)
        if tiny_geometry(w, h):
            # removing the system bar maps the window while it is still
            # empty; KWin / XWayland can then keep that size (8x36)
            root = self.root
            root.update_idletasks()
            w = min(max(root.winfo_reqwidth(), 640), aw)
            h = min(max(root.winfo_reqheight(), 480), ah)
            root.geometry('%dx%d+%d+%d' % (w, h, ax + (aw - w) // 2,
                                           ay + (ah - h) // 2))
            return
        if w > aw or h > ah or x < ax - 8 or y < ay - 8:
            self.toggle_max()

    def attach_menu(self, menu):
        """Show a menu bar's cascades in the title bar (File, Edit...).
        Without a custom bar the system menu bar is used."""
        if not self.active:
            self.root.config(menu=menu)
            return
        C = _C()
        for w in self.menus.winfo_children():
            w.destroy()
        end = menu.index('end')
        for i in range(0 if end is None else end + 1):
            if menu.type(i) != 'cascade':
                continue
            sub = self.root.nametowidget(menu.entrycget(i, 'menu'))
            lb = self.tk.Label(self.menus, text=menu.entrycget(i, 'label'),
                               bg=C['title_bg'], fg=C['title_fg'], font=FONT,
                               padx=8, pady=6, cursor='hand2')
            lb.pack(side='left', fill='y')
            hoverable(lb, C['title_bg'], C['title_btn'])
            lb.bind('<Button-1>', lambda e, m=sub, w=lb: m.tk_popup(
                w.winfo_rootx(), w.winfo_rooty() + w.winfo_height()))

    def set_title(self, text):
        self.title.configure(text=text)
        if self.searchable:
            self.center.configure(text='  %s   |   search or type what you '
                                       'want (Ctrl+K)' % text)
        self.root.title(text)

    def start_move(self, e):
        self._off = (e.x_root - self.root.winfo_x(),
                     e.y_root - self.root.winfo_y())

    def move(self, e):
        if self.maxed:
            self.toggle_max()
            self._off = (self.root.winfo_width() // 2, self.H // 2)
        _, _, w, h = win_rect(self.root)
        win_place(self.root, e.x_root - self._off[0],
                  e.y_root - self._off[1], w, h)

    def minimize(self):
        self.root.iconify()

    def toggle_max(self):
        if not self.active:
            return
        r = self.root
        C = _C()
        if self.maxed:
            ax, ay, aw, ah = work_area(r)
            x, y, w, h = self.normal_geo or (ax + aw // 8, ay + ah // 8,
                                             aw * 3 // 4, ah * 3 // 4)
            if w >= aw or h >= ah:              # was full size: shrink
                x, y, w, h = ax + aw // 8, ay + ah // 8, aw * 3 // 4, \
                    ah * 3 // 4
            win_place(r, x, y, w, h)
            self.maxed = False
            bind_icon(self.max_btn, 'maximize', 12, 'title_fg')
        else:
            self.normal_geo = win_rect(r)
            win_place(r, *work_area(r))
            self.maxed = True
            bind_icon(self.max_btn, 'restore', 12, 'title_fg')


def work_area(root):
    """(x, y, width, height) of the screen without the taskbar / panels,
    in Tk's coordinates."""
    if sys.platform.startswith('win'):
        try:
            import ctypes
            from ctypes import wintypes
            rc = wintypes.RECT()
            # SPI_GETWORKAREA: same (DPI-scaled) units as Tk's geometry
            if ctypes.windll.user32.SystemParametersInfoW(
                    48, 0, ctypes.byref(rc), 0):
                return (rc.left, rc.top, rc.right - rc.left,
                        rc.bottom - rc.top)
        except Exception:
            pass
    else:
        try:                            # X11: _NET_WORKAREA of the desktop
            out = root.tk.call('exec', 'xprop', '-root', '_NET_WORKAREA')
            nums = [int(n) for n in
                    str(out).split('=', 1)[1].replace(',', ' ').split()[:4]]
            if len(nums) == 4 and nums[2] > 0 and nums[3] > 0:
                return tuple(nums)
        except Exception:
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def _hwnd(root):
    import ctypes
    return ctypes.windll.user32.GetParent(root.winfo_id())


def win_rect(root):
    """(x, y, width, height) of the whole window."""
    if sys.platform.startswith('win'):
        try:
            import ctypes
            from ctypes import wintypes
            rc = wintypes.RECT()
            if ctypes.windll.user32.GetWindowRect(_hwnd(root),
                                                  ctypes.byref(rc)):
                return (rc.left, rc.top, rc.right - rc.left,
                        rc.bottom - rc.top)
        except Exception:
            pass
    return (root.winfo_x(), root.winfo_y(), root.winfo_width(),
            root.winfo_height())


def win_place(root, x, y, w, h):
    """Put the whole window at x, y with size w x h. On Windows Tk still
    adds the removed caption and borders to `wm geometry`, so the window
    is placed by the system instead."""
    if sys.platform.startswith('win'):
        try:
            import ctypes
            # SWP_NOZORDER | SWP_NOACTIVATE
            if ctypes.windll.user32.SetWindowPos(_hwnd(root), 0, int(x),
                                                 int(y), int(w), int(h),
                                                 0x0004 | 0x0010):
                return
        except Exception:
            pass
    root.geometry('%dx%d+%d+%d' % (w, h, x, y))


def tiny_geometry(w, h):
    """True for a window too small to be a real size (never save it)."""
    return w < 200 or h < 150


def saved_geometry(root):
    """root.geometry(), or None when the window is collapsed to a sliver."""
    root.update_idletasks()
    if tiny_geometry(root.winfo_width(), root.winfo_height()):
        return None
    return root.geometry()


class DialogBar(object):
    """The app's own compact title bar on a pop-up window (settings,
    forms, checks, message boxes): icon, title, close; drag to move. The
    system bar is removed as on the main windows."""

    H = int(round(28 * DPI))

    def __init__(self, top):
        tk = top.tk
        import tkinter
        C = _C()
        self.top = top
        f = self.frame = tkinter.Frame(top, bg=C['title_bg'], height=self.H)
        f.pack_propagate(False)
        logo = tkinter.Label(f, bg=C['title_bg'], padx=8)
        bind_icon(logo, 'wifi', 14, 'accent')
        logo.pack(side='left')
        self.title = tkinter.Label(f, text=top.tk.call('wm', 'title',
                                                       str(top)),
                                   bg=C['title_bg'],
                                   fg=C['title_fg'], font=FONT_TITLE)
        self.title.pack(side='left')
        close = tkinter.Label(f, bg=C['title_bg'], width=40, cursor='hand2')
        bind_icon(close, 'close', 11, 'title_fg')
        close.pack(side='right', fill='y')
        close.bind('<ButtonRelease-1>', lambda e: self.close())
        hoverable(close, C['title_bg'], '#e81123')
        for w in (f, logo, self.title):
            w.bind('<ButtonPress-1>', self.start_move)
            w.bind('<B1-Motion>', self.move)
        self._attach()

    def _attach(self):
        """Put the bar above the window's content, whichever geometry
        manager the content uses. Through Tk itself, so it also works on
        windows Tk builds (message boxes)."""
        top, f, tk = self.top, self.frame, self.top.tk
        path, bar = str(top), str(f)
        packed = [w for w in tk.splitlist(tk.call('pack', 'slaves', path))
                  if str(w) != bar]
        gridded = [str(w) for w in tk.splitlist(tk.call('grid', 'slaves',
                                                       path))]

        def ginfo(w):
            v = tk.splitlist(tk.call('grid', 'info', w))
            return dict((str(v[i])[1:], str(v[i + 1]))
                        for i in range(0, len(v) - 1, 2))
        if gridded and not packed:
            # grid: move every row down by one, the bar takes row 0
            infos = dict((w, ginfo(w)) for w in gridded)
            cols = max([int(i['column']) + int(i['columnspan'])
                        for i in infos.values()] + [1])
            rows = sorted({int(i['row']) for i in infos.values()},
                          reverse=True)
            conf = {}
            for r in rows:
                v = tk.splitlist(tk.call('grid', 'rowconfigure', path, r))
                conf[r] = [str(x) for x in v]
            for w, i in infos.items():
                tk.call('grid', 'configure', w, '-row', int(i['row']) + 1)
            for r in rows:
                tk.call('grid', 'rowconfigure', path, r + 1, *conf[r])
                tk.call('grid', 'rowconfigure', path, r, '-weight', 0,
                        '-minsize', 0, '-pad', 0)
            tk.call('grid', bar, '-row', 0, '-column', 0, '-columnspan',
                    cols, '-sticky', 'ew')
        elif packed:
            tk.call('pack', bar, '-side', 'top', '-fill', 'x', '-before',
                    packed[0])
        else:
            # mapped while still empty (update_idletasks before the content
            # is built): content packed later would cover a placed bar, so
            # attach again once it is there
            f.place(x=0, y=0, relwidth=1, height=self.H)
            f.lift()
            if not getattr(self, '_retried', False):
                self._retried = True
                top.after(1, self._reattach)   # not after_idle: that runs
                # inside the same update_idletasks, still before the content

    def _reattach(self):
        try:
            self.frame.place_forget()
            self._attach()
        except Exception:                # window already gone
            pass

    def close(self):
        cmd = self.top.protocol('WM_DELETE_WINDOW')
        if cmd:
            self.top.tk.call(cmd)
        else:
            self.top.destroy()

    def start_move(self, e):
        self._off = (e.x_root - self.top.winfo_rootx(),
                     e.y_root - self.top.winfo_rooty())

    def move(self, e):
        ox, oy = getattr(self, '_off', (0, 0))
        self.top.geometry('+%d+%d' % (e.x_root - ox, e.y_root - oy))


def _tk_toplevel(root, path):
    """A Python handle on a toplevel Tk built itself (message boxes)."""
    import tkinter
    w = tkinter.Toplevel.__new__(tkinter.Toplevel)
    w.tk, w.master, w._w = root.tk, root, path
    w._name, w.children, w.widgetName = path.rsplit('.', 1)[-1], {}, \
        'toplevel'
    w._last_child_ids = None
    return w


_FIELDS = ('Entry', 'Text', 'Listbox', 'Spinbox')


def theme_window(top):
    """Give a pop-up window the current palette (dark or light): the window
    and every plain Tk widget still on Tk's default colours (the light grey
    band around notebooks, message boxes, fields). Widgets given a colour on
    purpose, and ttk widgets (styled by style_ttk), are left as they are."""
    C = _C()
    tk = top.tk
    bg, fg = C.get('surface', C['bg']), C['text']
    field = C.get('surface2', bg)
    todo = [str(top)]
    while todo:
        w = todo.pop()
        todo.extend(str(c) for c in tk.splitlist(tk.call('winfo', 'children',
                                                          w)))
        cls = str(tk.call('winfo', 'class', w))
        try:
            opts = dict((str(o[0]), o) for o in
                        (tk.splitlist(x) for x in
                         tk.splitlist(tk.call(w, 'configure')))
                        if len(o) == 5)
        except Exception:                # ttk and others: no such options
            continue
        want = {'-background': field if cls in _FIELDS else bg,
                '-foreground': fg, '-highlightbackground': bg,
                '-activebackground': C['btn'], '-activeforeground': fg,
                '-insertbackground': fg, '-selectbackground': C['accent'],
                '-selectforeground': C['on_accent'],
                '-disabledforeground': C['muted'],
                '-selectcolor': field, '-troughcolor': field}
        args = []
        for name, value in want.items():
            o = opts.get(name)
            # only colours still at Tk's default: never one set on purpose
            if o is not None and str(o[4]) == str(o[3]):
                args += [name, value]
        if args:
            try:
                tk.call(w, 'configure', *args)
            except Exception:
                pass


def install_dialog_chrome(root):
    """Give every pop-up window (Toplevel, message box, file picker) the
    app's own title bar when it first appears. Tooltips, drop-down lists and other borderless windows
    (overrideredirect) are left alone. Once per Tk interpreter."""
    if getattr(root, '_wim_dialog_chrome', False):
        return
    root._wim_dialog_chrome = True
    done = set()

    def on_map(e):
        top = e.widget
        try:
            if isinstance(top, str):     # a window Tk builds (message box)
                top = _tk_toplevel(root, top)
            path = str(top)
            # any top-level window but the main one: Toplevel, and the
            # ones Tk builds (message boxes: Dialog, file pickers...)
            if path in done or path == str(root) or \
                    str(root.tk.call('winfo', 'toplevel', path)) != path \
                    or top.wm_overrideredirect():
                return
            done.add(path)
            top.bind('<Destroy>', lambda ev, p=path: ev.widget is top and
                     done.discard(p), add='+')
            theme_window(top)
            if not strip_decorations(top):
                return
            DialogBar(top)
        except Exception:                # never break a dialog
            pass
    root.bind_all('<Map>', on_map, add='+')


def strip_decorations(root):
    """Remove the system title bar and rounded corners; True on success."""
    root.update_idletasks()
    try:
        if sys.platform.startswith('win'):
            import ctypes
            u32 = ctypes.windll.user32
            hwnd = u32.GetParent(root.winfo_id()) or root.winfo_id()
            GWL_STYLE, WS_CAPTION = -16, 0x00C00000
            WS_THICKFRAME = 0x00040000
            st = u32.GetWindowLongW(hwnd, GWL_STYLE)
            # no caption and no system frame: ResizeGrips resize it
            u32.SetWindowLongW(hwnd, GWL_STYLE,
                               st & ~(WS_CAPTION | WS_THICKFRAME))
            u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)  # FRAMECHANGED
            try:                                 # Windows 11: square corners
                pref = ctypes.c_int(1)            # DWMWCP_DONOTROUND
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
            except Exception:
                pass
            return True
        if root.tk.call('tk', 'windowingsystem') == 'x11':
            return _motif_hints(root)
    except Exception:
        return False
    return False


def _x11_toplevel(x, dpy, win):
    """The X window the window manager manages: walk up from a Tk window
    to the direct child of the screen's root. Tk's wm_frame() can return
    the inner window (seen on KDE / XWayland), and a hint set there is
    ignored, so the system title bar stayed above the app's own."""
    import ctypes
    for _ in range(8):
        root, parent = ctypes.c_ulong(), ctypes.c_ulong()
        kids, n = ctypes.c_void_p(), ctypes.c_uint()
        if not x.XQueryTree(dpy, win, ctypes.byref(root), ctypes.byref(parent),
                            ctypes.byref(kids), ctypes.byref(n)):
            break
        if kids.value:
            x.XFree(kids)
        if not parent.value or parent.value == root.value:
            break
        win = parent.value
    return win


def _motif_hints(root):
    """Ask the window manager for no decorations (_MOTIF_WM_HINTS), on the
    window it really manages. Works on X11 and XWayland (GNOME, KDE...)."""
    import ctypes.util
    lib = ctypes.util.find_library('X11')
    if not lib:
        return False
    x = ctypes.cdll.LoadLibrary(lib)
    x.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XInternAtom.restype = ctypes.c_ulong
    x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                                  ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    x.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                             ctypes.POINTER(ctypes.c_ulong),
                             ctypes.POINTER(ctypes.c_ulong),
                             ctypes.POINTER(ctypes.c_void_p),
                             ctypes.POINTER(ctypes.c_uint)]
    x.XFree.argtypes = [ctypes.c_void_p]
    x.XFlush.argtypes = [ctypes.c_void_p]
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    dpy = x.XOpenDisplay(None)
    if not dpy:
        return False
    try:
        inner = int(root.wm_frame(), 16)
        atom = x.XInternAtom(dpy, b'_MOTIF_WM_HINTS', 0)
        hints = (ctypes.c_long * 5)(2, 0, 0, 0, 0)   # decorations = 0
        for win in sorted({inner, _x11_toplevel(x, dpy, inner)}):
            x.XChangeProperty(dpy, win, atom, atom, 32, 0, hints, 5)
        x.XFlush(dpy)
    finally:
        x.XCloseDisplay(dpy)
    if not getattr(root, '_wim_motif_bound', False):
        # set again whenever the window is shown (a window shown later, or
        # hidden and shown again, gets a new top-level on some systems)
        root._wim_motif_bound = True
        root.bind('<Map>', lambda e: e.widget is root and _motif_hints(root),
                  add='+')
    return True


class ResizeGrips(object):
    """Resize from the window edges once the system frame is gone."""
    EDGE = 6

    def __init__(self, root):
        self.root, self.mode = root, None
        root.bind('<Motion>', self.hover, add='+')
        root.bind('<ButtonPress-1>', self.start, add='+')
        root.bind('<B1-Motion>', self.drag, add='+')
        root.bind('<ButtonRelease-1>', lambda e: setattr(self, 'mode', None),
                  add='+')

    def edge(self, e):
        x, y = e.x_root - self.root.winfo_rootx(), \
            e.y_root - self.root.winfo_rooty()
        w, h = self.root.winfo_width(), self.root.winfo_height()
        m = ''
        if y >= h - self.EDGE:
            m += 's'
        if x >= w - self.EDGE:
            m += 'e'
        elif x <= self.EDGE:
            m += 'w'
        return m

    def hover(self, e):
        if self.mode:
            return
        cur = {'s': 'sb_v_double_arrow', 'e': 'sb_h_double_arrow',
               'w': 'sb_h_double_arrow', 'se': 'bottom_right_corner',
               'sw': 'bottom_left_corner'}.get(self.edge(e), '')
        try:
            self.root.configure(cursor=cur)
        except Exception:
            pass

    def start(self, e):
        m = self.edge(e)
        if m:
            self.mode = (m, e.x_root, e.y_root) + win_rect(self.root)

    def drag(self, e):
        if not self.mode:
            return
        m, x0, y0, wx, wy, w, h = self.mode
        dx, dy = e.x_root - x0, e.y_root - y0
        if 'e' in m:
            w = max(480, w + dx)
        if 'w' in m:
            w2 = max(480, w - dx)
            wx, w = wx + (w - w2), w2
        if 's' in m:
            h = max(360, h + dy)
        win_place(self.root, wx, wy, w, h)


class Guide(object):
    """One-line next-step strip under the ribbon: what to do now, with a
    button that does it. steps_fn() -> [(text, action)]; act(action)."""

    def __init__(self, tk, parent, steps_fn, act):
        C = _C()
        self.tk, self.steps_fn, self.act = tk, steps_fn, act
        self.frame = tk.Frame(parent, bg=C['accent_soft'], height=28)
        self.bar = tk.Frame(self.frame, width=3, bg=C['accent'])
        self.bar.pack(side='left', fill='y')
        self.ic = tk.Label(self.frame, bg=C['accent_soft'])
        self.ic.pack(side='left', padx=(8, 4))
        self.text = tk.Label(self.frame, bg=C['accent_soft'], fg=C['text'],
                             font=FONT, anchor='w')
        self.text.pack(side='left', fill='x', expand=True)
        self.count = tk.Label(self.frame, bg=C['accent_soft'], fg=C['muted'],
                              font=FONT_SMALL)
        self.count.pack(side='right', padx=8)
        self.go = flat_button(tk, self.frame, 'Do it', self.do, accent=True,
                              compact=True)
        self.go.pack(side='right', padx=4, pady=3)
        self.hide_btn = tk.Label(self.frame, text='Hide', bg=C['accent_soft'],
                                 fg=C['muted'], font=FONT_SMALL,
                                 cursor='hand2')
        self.hide_btn.pack(side='right', padx=4)
        self.hide_btn.bind('<Button-1>', lambda e: self.set_visible(False))
        self.current, self.visible, self.last = None, True, None

    def set_visible(self, on):
        self.visible = on
        slide_open(self.frame, on, pack={'fill': 'x', 'side': 'top'})

    def refresh(self):
        if not self.visible:
            return
        steps = self.steps_fn() or []
        cur = steps[0] if steps else ('Nothing to do: everything is set.',
                                      None)
        if cur == self.last:
            return
        self.last = cur
        self.current = cur[1]
        C = _C()
        if Motion.on():
            self.text.configure(fg=C['accent_soft'])
            color_to(self.text, 'fg', C['text'], 220)
        self.text.configure(text=cur[0])
        bind_icon(self.ic, 'bolt' if cur[1] else 'check', 14, 'accent')
        self.count.configure(text='%d more' % (len(steps) - 1)
                             if len(steps) > 1 else '')
        if cur[1]:
            self.go.pack(side='right', padx=4, pady=3)
        else:
            self.go.pack_forget()

    def do(self):
        if self.current:
            self.act(self.current)


# ==========================================================================
# shared UI: themes, camera, ribbon, device icons, labels 
# ==========================================================================
# Shared UI toolkit for the editor (custom_edit.py) and the viewer
# (custom_gui.py): themes (light / dark), Word-like collapsible ribbon,
# git-graph device tree, picture adjustments, device icons and small drawing
# helpers. Tkinter and Pillow are imported only inside the functions that
# need them, so importing this module never requires a display.


C = dict(THEMES['light'])


_BG_KEYS = ('bg', 'bar', 'btn', 'tabs', 'grid', 'grid_major', 'ap', 'ap_ring',
            'halo', 'bad_entry', 'select', 'tip_bg', 'axis', 'surface2',
            'border', 'title_bg', 'title_btn', 'accent_soft')


_FG_KEYS = ('text', 'muted', 'warn', 'ap', 'tip_fg', 'title_fg')


_BG_OPTS = ('background', 'activebackground', 'highlightbackground',
            'troughcolor', 'selectcolor', 'disabledbackground',
            'readonlybackground', 'selectbackground')


_FG_OPTS = ('foreground', 'activeforeground', 'insertbackground',
            'disabledforeground', 'highlightcolor', 'selectforeground')


PREFS_PATH = os.path.expanduser('~/.config/mininet_custom_ui.json')


def load_prefs():
    try:
        with open(PREFS_PATH) as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_prefs(**kw):
    p = load_prefs()
    p.update(kw)
    try:
        makedirs_owned(os.path.dirname(PREFS_PATH))
        with open(PREFS_PATH, 'w') as fh:
            json.dump(p, fh, indent=2)
        match_owner(PREFS_PATH)
    except Exception:
        pass


def _norm_col(root, c):
    try:
        r, g, b = root.winfo_rgb(c)
        return '#%02x%02x%02x' % (r // 256, g // 256, b // 256)
    except Exception:
        return str(c).lower()


def style_ttk(root):
    """ttk widgets (comboboxes) follow the palette."""
    from tkinter import ttk
    st = ttk.Style(root)
    try:
        st.theme_use('clam')
    except Exception:
        pass
    st.configure('TCombobox', fieldbackground=C['btn'], background=C['bar'],
                 foreground=C['text'], arrowcolor=C['text'],
                 bordercolor=C['grid_major'], lightcolor=C['bar'],
                 darkcolor=C['bar'], selectbackground=C['ap'],
                 selectforeground='white')
    st.map('TCombobox',
           fieldbackground=[('readonly', C['btn']), ('disabled', C['bar'])],
           foreground=[('readonly', C['text']), ('disabled', C['muted'])],
           background=[('readonly', C['bar'])])
    root.option_add('*TCombobox*Listbox.background', C['btn'])
    root.option_add('*TCombobox*Listbox.foreground', C['text'])
    root.option_add('*TCombobox*Listbox.selectBackground', C['ap'])
    # flat, square, one palette for every ttk widget (dialogs, tables)
    flat = dict(bordercolor=C['border'], lightcolor=C['surface'],
                darkcolor=C['surface'], relief='flat', borderwidth=1)
    st.configure('.', background=C['surface'], foreground=C['text'],
                 font=FONT, focuscolor=C['focus'], troughcolor=C['surface2'],
                 fieldbackground=C['surface2'], **flat)
    st.configure('TFrame', background=C['surface'])
    st.configure('TLabel', background=C['surface'], foreground=C['text'])
    st.configure('TButton', background=C['btn'], padding=(10, 3), **flat)
    st.map('TButton', background=[('pressed', C['accent']),
                                  ('active', C['accent_soft'])],
           foreground=[('pressed', C['on_accent'])],
           bordercolor=[('focus', C['focus'])])
    st.configure('Accent.TButton', background=C['accent'],
                 foreground=C['on_accent'], bordercolor=C['accent'])
    st.map('Accent.TButton', background=[('active', C['accent_hover'])])
    st.configure('TEntry', fieldbackground=C['surface2'],
                 insertcolor=C['text'], padding=3, **flat)
    st.map('TEntry', bordercolor=[('focus', C['focus'])])
    st.configure('TCheckbutton', background=C['surface'],
                 indicatorbackground=C['surface2'],
                 indicatorforeground=C['accent'])
    st.configure('TNotebook', background=C['surface'], tabmargins=0,
                 bordercolor=C['border'], lightcolor=C['surface'],
                 darkcolor=C['surface'])
    st.configure('TNotebook.Tab', background=C['tabs'],
                 foreground=C['muted'], padding=(12, 4), **flat)
    st.map('TNotebook.Tab', background=[('selected', C['surface'])],
           foreground=[('selected', C['accent'])],
           # clam's own light edge on tabs, in every state
           lightcolor=[('selected', C['surface']), ('!selected', C['tabs'])],
           darkcolor=[('selected', C['surface']), ('!selected', C['tabs'])],
           bordercolor=[('selected', C['border']), ('!selected', C['border'])],
           expand=[('selected', (0, 0, 0, 0))])
    st.configure('Treeview', background=C['surface'],
                 fieldbackground=C['surface'], foreground=C['text'],
                 rowheight=24, **flat)
    st.map('Treeview', background=[('selected', C['accent'])],
           foreground=[('selected', C['on_accent'])])
    st.configure('Treeview.Heading', background=C['tabs'],
                 foreground=C['muted'], font=FONT_BOLD, **flat)
    st.configure('Vertical.TScrollbar', background=C['surface2'],
                 arrowcolor=C['muted'], gripcount=0, **flat)
    root.option_add('*Font', FONT)
    return st


def apply_theme(root, name):
    """Switch palette and recolour every Tk widget already on screen."""
    old = dict(C)
    C.clear()
    C.update(THEMES[name])
    bgmap, fgmap = {}, {}
    for keys, m in ((_BG_KEYS, bgmap), (_FG_KEYS, fgmap)):
        for k in keys:
            m[_norm_col(root, old[k])] = C[k]

    def walk(w):
        for opts, m in ((_BG_OPTS, bgmap), (_FG_OPTS, fgmap)):
            for o in opts:
                try:
                    v = w.cget(o)
                except Exception:
                    continue
                if not v:
                    continue
                nv = m.get(_norm_col(root, v))
                if nv:
                    try:
                        w.configure(**{o: nv})
                    except Exception:
                        pass
        for ch in w.winfo_children():
            walk(ch)
    walk(root)
    alive = []                          # hover colours follow too
    for w, col, opt in _HOVERS:
        try:
            if not w.winfo_exists():
                continue
        except Exception:
            continue
        m = fgmap if opt in ('fg', 'foreground') else bgmap
        for k, v in col.items():
            col[k] = m.get(_norm_col(root, v), v)
        alive.append((w, col, opt))
    _HOVERS[:] = alive
    style_ttk(root)
    retint()                            # icons follow the palette


def _app_dir():
    """Folder for profile/ and data/. Next to this file when it runs as
    a script; for a compiled program (Nuitka / PyInstaller), which may run
    from a temporary or read-only place, a per-user folder."""
    import sys
    compiled = '__compiled__' in globals() or getattr(sys, 'frozen', False)
    if not compiled:
        return os.path.dirname(os.path.abspath(__file__))
    if sys.platform.startswith('win'):
        base = os.environ.get('APPDATA') or os.path.expanduser('~')
        return os.path.join(base, 'MiniEdit-WiFi')
    if sys.platform == 'darwin':
        return os.path.expanduser('~/Library/Application Support/'
                                  'MiniEdit-WiFi')
    base = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser(
        '~/.config')
    return os.path.join(base, 'miniedit-wifi')


APP_DIR = _app_dir()


class Properties(object):
    """profile/<app>.ini next to the program: options that are not part of a
    topology file (theme, toggles, window size, recent files...)."""

    def __init__(self, app):
        import configparser
        self.path = os.path.join(APP_DIR, 'profile', '%s.ini' % app)
        self.cp = configparser.ConfigParser(interpolation=None)
        try:
            self.cp.read(self.path)
        except Exception:
            pass

    def get(self, sec, key, default=None):
        try:
            v = self.cp.get(sec, key)
        except Exception:
            return default
        try:
            if isinstance(default, bool):
                return v.strip().lower() in ('1', 'true', 'yes', 'on')
            if isinstance(default, int):
                return int(float(v))
            if isinstance(default, float):
                return float(v)
        except ValueError:
            return default
        return v

    def set(self, sec, key, value):
        if not self.cp.has_section(sec):
            self.cp.add_section(sec)
        self.cp.set(sec, key, str(value))

    def items(self, sec):
        try:
            return self.cp.items(sec)
        except Exception:
            return []

    def clear(self, sec):
        if self.cp.has_section(sec):
            self.cp.remove_section(sec)

    def save(self):
        try:
            makedirs_owned(os.path.dirname(self.path))
            tmp = self.path + '.tmp'
            with open(tmp, 'w') as fh:
                self.cp.write(fh)
            match_owner(tmp, like=self.path)
            os.replace(tmp, self.path)
        except Exception:
            pass

    def bind(self, sec, pairs):
        """Load tk variables from the file, and save them on every change."""
        for key, var in pairs:
            cur = var.get()
            var.set(self.get(sec, key, cur))

            def store(*a, k=key, v=var):
                try:
                    self.set(sec, k, v.get())
                    self.save()
                except Exception:
                    pass
            var.trace_add('write', store)


def camera_state(win):
    """Camera as plain data, independent of the window size."""
    w, h = win.size()
    s = max(win.scale, 1e-9)
    return {'yaw': round(win.yaw, 5), 'pitch': round(win.pitch, 5),
            'target': [round(float(v), 3) for v in win.target],
            'span': round(min(w, h) / s, 4),
            'pan': [round(win.pan[0] / s, 4), round(win.pan[1] / s, 4)]}


def apply_camera(win, cam):
    try:
        w, h = win.size()
        win.scale = min(w, h) / max(float(cam.get('span') or 100), 1e-6)
        win.yaw = float(cam.get('yaw', win.yaw))
        win.pitch = float(cam.get('pitch', win.pitch))
        t = cam.get('target') or win.target
        win.target = (float(t[0]), float(t[1]), float(t[2]))
        p = cam.get('pan') or [0, 0]
        win.pan = [float(p[0]) * win.scale, float(p[1]) * win.scale]
        win.user_view = True
        return True
    except (TypeError, ValueError, IndexError, AttributeError):
        return False


class _FlowBar(object):
    """A frame whose child groups flow left-to-right and wrap to new rows."""

    def __init__(self, tk, parent, bg, gap=10, vgap=4):
        self.tk, self.bg, self.gap, self.vgap = tk, bg, gap, vgap
        self.frame = tk.Frame(parent, bg=bg, height=40)
        self.groups = []
        self.frame.bind('<Configure>', lambda e: self.layout())
        self.frame.after_idle(self.layout)

    def group(self):
        g = self.tk.Frame(self.frame, bg=self.bg)
        self.groups.append(g)
        return g

    def layout(self):
        W = self.frame.winfo_width()
        if W <= 1:
            W = self.frame.winfo_toplevel().winfo_width()
        x, y, row_h = 6, self.vgap, 0
        for g in self.groups:
            w, h = g.winfo_reqwidth(), g.winfo_reqheight()
            if x > 6 and x + w > W - 6:            # wrap to a new row
                x, y, row_h = 6, y + row_h + self.vgap, 0
            g.place(x=x, y=y)
            x += w + self.gap
            row_h = max(row_h, h)
        total = y + row_h + self.vgap
        if int(self.frame.cget('height')) != total:
            self.frame.config(height=total)


class _Ribbon(object):
    """Word-like ribbon: tabs (categories) with captioned groups.
    Collapse with the button on the right, double-click on a tab, or
    Ctrl+F1; clicking a tab while collapsed opens it again."""

    def __init__(self, tk, parent):
        self.tk = tk
        self.frame = tk.Frame(parent, bg=C['bar'])
        self.head = tk.Frame(self.frame, bg=C['tabs'])
        self.head.pack(fill='x')
        self.body = tk.Frame(self.frame, bg=C['bar'])
        self.body.pack(fill='x')
        self.tabs, self.current, self.collapsed = {}, None, False
        self.btn = tk.Label(self.head, text='Collapse ribbon', bg=C['tabs'],
                            fg=C['muted'], cursor='hand2',
                            font=('TkDefaultFont', 8))
        self.btn.pack(side='right', padx=10)
        self.btn.bind('<Button-1>', lambda e: self.toggle())
        self.extra = tk.Frame(self.head, bg=C['tabs'])  # right side widgets
        self.extra.pack(side='right')

    def tab(self, name):
        tk = self.tk
        box = tk.Frame(self.head, bg=C['tabs'])
        box.pack(side='left')
        lb = tk.Label(box, text=name, padx=14, pady=5, bg=C['tabs'],
                      fg=C['muted'], cursor='hand2', font=FONT_BOLD)
        lb.pack(side='top')
        line = tk.Frame(box, height=2, bg=C['tabs'])    # active underline
        line.pack(side='top', fill='x')
        lb.bind('<Button-1>', lambda e, n=name: self.select(n))
        lb.bind('<Double-Button-1>', lambda e: self.toggle())
        lb.bind('<Enter>', lambda e: self.current != name and lb.config(
            fg=C['text']))
        lb.bind('<Leave>', lambda e: self.current != name and lb.config(
            fg=C['muted']))
        page = _FlowBar(tk, self.body, C['bar'])
        lb.line = line
        self.tabs[name] = (lb, page)
        if self.current is None:
            self.select(name)
        return page

    def group(self, page, caption):
        """Captioned group inside a tab page (caption under it, like Word)."""
        tk = self.tk
        outer = page.group()
        tk.Frame(outer, width=1, bg=C['border']).pack(side='right', fill='y',
                                                      padx=(8, 0), pady=4)
        col = tk.Frame(outer, bg=C['bar'])
        col.pack(side='left', fill='y')
        tk.Label(col, text=caption.upper(), bg=C['bar'], fg=C['muted'],
                 font=(FONT_SMALL[0], 7, 'bold')).pack(side='bottom')
        body = tk.Frame(col, bg=C['bar'])
        body.pack(side='top', expand=True)
        return body

    def select(self, name):
        if self.collapsed:
            self.toggle()
        for n, (lb, page) in self.tabs.items():
            if n == name:
                lb.config(bg=C['bar'], fg=C['accent'])
                lb.master.config(bg=C['bar'])
                lb.line.config(bg=C['accent'])
                page.frame.pack(fill='x')
                page.frame.after_idle(page.layout)
            else:
                lb.config(bg=C['tabs'], fg=C['muted'])
                lb.master.config(bg=C['tabs'])
                lb.line.config(bg=C['tabs'])
                page.frame.pack_forget()
        self.current = name

    def toggle(self):
        self.collapsed = not self.collapsed
        slide_open(self.body, not self.collapsed)       # smooth or instant
        self.btn.config(text='Expand ribbon' if self.collapsed
                        else 'Collapse ribbon')


LANE_COL = {'wifi': 'rf', 'auto': 'rf', 'wired': 'wired',
            'control': 'control', 'adhoc': 'peer', 'mesh': 'peer'}


KIND_RANK = {'ctrl': 0, 'switch': 1, 'ap': 2, 'host': 3, 'sta': 3, 'car': 3}


def build_tree(nodes, edges):
    """Turn devices + links into git-graph rows.
    nodes: [(name, kind)]; edges: [(a, b, link_type, text)].
    Each device appears once; parents are higher in the hierarchy
    (controller > switch > AP > host / station). Extra links of an already
    placed device are listed in its 'also' field."""
    kind = dict(nodes)
    kids, also = {}, {}
    for a, b, lt, txt in edges:
        if a not in kind or b not in kind:
            continue
        ra, rb = KIND_RANK.get(kind[a], 9), KIND_RANK.get(kind[b], 9)
        if (rb, b) < (ra, a):
            a, b = b, a
        kids.setdefault(a, []).append((b, lt, txt))
    order = sorted(kind, key=lambda n: (KIND_RANK.get(kind[n], 9), n))
    rows, placed = [], {}

    def visit(n, depth, parent, lt, txt):
        placed[n] = len(rows)
        rows.append({'name': n, 'kind': kind[n], 'depth': depth,
                     'parent': parent, 'link': lt, 'link_text': txt,
                     'also': []})
        me = placed[n]
        for c, clt, ctxt in sorted(kids.get(n, []),
                                   key=lambda k: (KIND_RANK.get(kind[k[0]], 9),
                                                  k[0])):
            if c in placed:
                rows[placed[c]]['also'].append('%s %s' % (clt, n))
                rows[me]['also'].append('%s %s' % (clt, c))
                continue
            visit(c, depth + 1, me, clt, ctxt)
    for n in order:
        if n not in placed:
            visit(n, 0, None, None, '')
    return rows


class _TreePanel(object):
    """Device / connection list drawn like `git log --graph`.
    provider must offer: tree_rows() -> rows (see build_tree, plus
    optional 'detail'), tree_menu(menu, row), tree_activate(row),
    tree_select(row), draw_kind_icon(canvas, kind, x, y)."""
    ROW = 30

    def __init__(self, tk, root, provider, title='Devices & connections'):
        self.tk, self.p = tk, provider
        top = self.top = tk.Toplevel(root)
        top.title(title)
        top.configure(bg=C['bg'])
        top.geometry('460x620')
        head = tk.Frame(top, bg=C['bar'], padx=8, pady=6)
        head.pack(fill='x')
        tk.Label(head, text=title, bg=C['bar'], fg=C['text'],
                 font=('TkDefaultFont', 11, 'bold')).pack(side='left')
        self.filter = tk.StringVar()
        e = tk.Entry(head, textvariable=self.filter, width=14, relief='flat',
                     bg=C['btn'], fg=C['text'], insertbackground=C['text'],
                     highlightthickness=1, highlightbackground=C['grid_major'])
        e.pack(side='right')
        tk.Label(head, text='filter', bg=C['bar'], fg=C['muted']).pack(
            side='right', padx=4)
        self.filter.trace_add('write', lambda *a: self.refresh())
        tk.Label(top, text='click: select   double-click: go to + inspect   '
                 'right-click: actions', bg=C['bg'], fg=C['muted'],
                 font=('TkDefaultFont', 8)).pack(fill='x')
        wrap = tk.Frame(top, bg=C['bg'])
        wrap.pack(fill='both', expand=True)
        self.cv = tk.Canvas(wrap, bg=C['bg'], highlightthickness=0)
        sb = tk.Scrollbar(wrap, orient='vertical', command=self.cv.yview)
        self.cv.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.cv.pack(side='left', fill='both', expand=True)
        self.cv.bind('<Button-1>', self.on_click)
        self.cv.bind('<Double-Button-1>', self.on_double)
        self.cv.bind('<Button-3>', self.on_menu)
        for ev, d in (('<Button-4>', -1), ('<Button-5>', 1)):
            self.cv.bind(ev, lambda e, d=d: self.cv.yview_scroll(d * 2, 'units'))
        self.cv.bind('<MouseWheel>', lambda e: self.cv.yview_scroll(
            -1 if e.delta > 0 else 1, 'units'))
        top.protocol('WM_DELETE_WINDOW', self.close)
        self.rows, self.sel = [], None
        self.alive = True
        self.refresh()

    def close(self):
        self.alive = False
        self.top.destroy()

    def row_at(self, y):
        i = int(self.cv.canvasy(y) // self.ROW)
        return self.rows[i] if 0 <= i < len(self.rows) else None

    def on_click(self, e):
        r = self.row_at(e.y)
        if r:
            self.sel = r['name']
            self.p.tree_select(r)
            self.refresh()

    def on_double(self, e):
        r = self.row_at(e.y)
        if r:
            self.p.tree_activate(r)

    def on_menu(self, e):
        r = self.row_at(e.y)
        if not r:
            return
        self.sel = r['name']
        self.refresh()
        m = self.tk.Menu(self.top, tearoff=0, bg=C['btn'], fg=C['text'],
                         activebackground=C['ap'], activeforeground='white')
        self.p.tree_menu(m, r)
        popup_menu(m, e.x_root, e.y_root)

    def refresh(self):
        if not self.alive or not self.top.winfo_exists():
            return
        rows = self.p.tree_rows()
        f = self.filter.get().strip().lower()
        if f:
            keep = set()
            for i, r in enumerate(rows):
                if f in (r['name'] + ' ' + r.get('detail', '')).lower():
                    j = i
                    while j is not None:               # keep the branch
                        keep.add(j)
                        j = rows[j]['parent']
            remap, out = {}, []
            for i, r in enumerate(rows):
                if i in keep:
                    remap[i] = len(out)
                    out.append(dict(r))
            for r in out:
                r['parent'] = remap.get(r['parent'])
            rows = out
        self.rows = rows
        cv, R = self.cv, self.ROW
        cv.delete('all')
        cv.configure(bg=C['bg'])
        maxd = max([r['depth'] for r in rows] or [0])
        tx = 22 + (maxd + 1) * 22
        for i, r in enumerate(rows):
            y = i * R + R / 2
            if r['name'] == self.sel:
                cv.create_rectangle(0, i * R + 1, 2000, (i + 1) * R - 1,
                                    fill=C['halo'], outline='')
        for i, r in enumerate(rows):                       # branches
            if r['parent'] is None:
                continue
            p = r['parent']
            px, py = 18 + rows[p]['depth'] * 22, p * R + R / 2
            cx, cy = 18 + r['depth'] * 22, i * R + R / 2
            col = C.get(LANE_COL.get(r['link'] or '', ''), C['axis'])
            cv.create_line(px, py + 7, px, cy - 12, px, cy - 2, px + 4, cy,
                           cx - 7, cy, fill=col, width=2.5, smooth=True,
                           dash=(4, 3) if r['link'] in ('control', 'auto',
                                                        'adhoc', 'mesh')
                           else None)
        for i, r in enumerate(rows):                       # dots + text
            x, y = 18 + r['depth'] * 22, i * R + R / 2
            self.p.draw_kind_icon(cv, r['kind'], x, y)
            cv.create_text(tx, y - 6, anchor='w', text=r['name'],
                           fill=C['text'], font=('TkDefaultFont', 10, 'bold'))
            sub = r.get('detail', '')
            if r['link']:
                sub = ('%s %s' % (r['link'], r.get('link_text') or '')).strip() \
                    + ('  ·  ' + sub if sub else '')
            if r['also']:
                sub += '  ·  also: ' + ', '.join(r['also'])
            cv.create_text(tx, y + 8, anchor='w', text=sub, fill=C['muted'],
                           font=('TkDefaultFont', 8))
        cv.configure(scrollregion=(0, 0, 600, max(len(rows) * R, 10)))


PIC_EDIT_KEYS = ('crop_l', 'crop_t', 'crop_r', 'crop_b', 'brightness',
                 'contrast', 'saturation', 'grayscale', 'invert', 'flip_h',
                 'flip_v', 'rot90', 'key_white', 'key_level')


PIC_EDIT_DEFAULTS = {'crop_l': 0.0, 'crop_t': 0.0, 'crop_r': 0.0,
                     'crop_b': 0.0, 'brightness': 100.0, 'contrast': 100.0,
                     'saturation': 100.0, 'grayscale': False, 'invert': False,
                     'flip_h': False, 'flip_v': False, 'rot90': '0',
                     'key_white': False, 'key_level': 235.0}


def pic_edits_key(p):
    return tuple(p.get(k, PIC_EDIT_DEFAULTS[k]) for k in PIC_EDIT_KEYS)


def apply_pic_edits(img, p):
    """Non-destructive picture adjustments (RGBA in, RGBA out):
    rotate (clockwise), flips, crop (% of each side), grayscale,
    brightness / contrast / saturation (%), invert, white -> transparent."""
    from PIL import Image, ImageChops, ImageEnhance, ImageOps
    g = lambda k: p.get(k, PIC_EDIT_DEFAULTS[k])
    rot = str(g('rot90'))
    if rot == '90':
        img = img.transpose(Image.ROTATE_270)
    elif rot == '180':
        img = img.transpose(Image.ROTATE_180)
    elif rot == '270':
        img = img.transpose(Image.ROTATE_90)
    if g('flip_h'):
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
    if g('flip_v'):
        img = img.transpose(Image.FLIP_TOP_BOTTOM)
    w, h = img.size  # crop what you see (after rotate / flip)
    l, t = float(g('crop_l')) / 100.0, float(g('crop_t')) / 100.0
    r, b = float(g('crop_r')) / 100.0, float(g('crop_b')) / 100.0
    if (l or t or r or b) and l + r < 0.98 and t + b < 0.98:
        img = img.crop((int(w * l), int(h * t), max(int(w * (1 - r)),
                                                     int(w * l) + 1),
                        max(int(h * (1 - b)), int(h * t) + 1)))
    alpha = img.getchannel('A')
    rgb = img.convert('RGB')
    if g('grayscale'):
        rgb = ImageOps.grayscale(rgb).convert('RGB')
    for key, enh in (('brightness', ImageEnhance.Brightness),
                     ('contrast', ImageEnhance.Contrast),
                     ('saturation', ImageEnhance.Color)):
        v = float(g(key))
        if abs(v - 100.0) > 1e-6:
            rgb = enh(rgb).enhance(max(v, 0.0) / 100.0)
    if g('invert'):
        rgb = ImageOps.invert(rgb)
    if g('key_white'):
        lvl = int(float(g('key_level')))
        mask = rgb.convert('L').point(lambda v: 0 if v >= lvl else 255)
        alpha = ImageChops.multiply(alpha, mask)
    out = rgb.convert('RGBA')
    out.putalpha(alpha)
    return out


def _mix(c1, c2, t):
    """Blend two #rrggbb colours (t=0 -> c1, t=1 -> c2)."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return '#%02x%02x%02x' % tuple(int(a[i] + (b[i] - a[i]) * t)
                                   for i in range(3))


def _nice_step(span, target=8):
    raw = max(span, 1e-9) / target
    p = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * p:
            return m * p
    return 10 * p


def _in_poly(x, y, pts):
    inside, j = False, len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and \
                x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            inside = not inside
        j = i
    return inside


def _shade(col, t):
    """Lighter (t > 0) or darker (t < 0) version of a #rrggbb colour."""
    return _mix(col, '#ffffff', t) if t > 0 else _mix(col, '#000000', -t)


def _gear(cv, x, y, r, col, teeth=8):
    pts = []
    for i in range(teeth * 2):
        a = math.pi * i / teeth
        rr = r if i % 2 == 0 else r * 0.72
        for da in (-0.18, 0.18):
            pts += [x + rr * math.cos(a + da), y + rr * math.sin(a + da)]
    cv.create_polygon(pts, fill=col, outline='')
    cv.create_oval(x - r * 0.35, y - r * 0.35, x + r * 0.35, y + r * 0.35,
                   fill=_shade(col, -0.45), outline='')


# ------------------------------------------- what a host is used for ----
SERVICE_NAMES = {'router': 'router', 'nat': 'NAT / PAT', 'firewall':
                 'firewall', 'dhcp': 'DHCP server', 'radius':
                 'RADIUS server', 'dmz': 'DMZ server', 'server': 'server',
                 'cloud': 'WAN / Internet'}
# mini badges under the mixed-services icon: letter, colour
SERVICE_DOTS = {'router': ('R', '#0ea5e9'), 'firewall': ('F', '#dc2626'),
                'dhcp': ('D', '#16a34a'), 'nat': ('N', '#7c3aed'),
                'dmz': ('Z', '#ea580c'), 'radius': ('A', '#ca8a04'),
                'server': ('S', '#64748b')}


def host_services(nd):
    """{host: [service, ...]} from the topology: router (routes a VLAN),
    nat, firewall, dhcp, radius (FreeRADIUS), dmz (address in a DMZ VLAN
    or the target of a NAT port forward), cloud (the Internet)."""
    hosts = dict((h['name'], h) for h in nd.get('hosts') or []
                 if h.get('name'))
    out = dict((n, []) for n in hosts)

    def add(name, svc):
        if name in out and svc not in out[name]:
            out[name].append(svc)
    for h in hosts.values():             # marked as the Internet
        if (h.get('x') or {}).get('role') == 'cloud':
            add(h['name'], 'cloud')
    # the WAN side of a router: its cable leaves the router on a WAN port
    # (intfName "<router>-wan...") or on a NAT entry's outside interface
    routers = set(v.get('router') for v in nd.get('vlans') or []) | set(
        n.get('router') for n in nd.get('nat') or [])
    outside = set((n.get('router'), n.get('outside'))
                  for n in nd.get('nat') or [] if n.get('outside'))
    for l in nd.get('links') or []:
        if l.get('type') != 'wired':
            continue
        p = l.get('params') or {}
        for me, other, port in ((l.get('node1'), l.get('node2'),
                                 p.get('intfName1')),
                                (l.get('node2'), l.get('node1'),
                                 p.get('intfName2'))):
            if me in routers and port and (
                    str(port).split('-')[-1].startswith('wan') or
                    (me, port) in outside):
                add(other, 'cloud')
        if (h.get('x') or {}).get('firewall'):
            add(h['name'], 'firewall')
    for v in nd.get('vlans') or []:
        add(v.get('router'), 'router')
    for n in nd.get('nat') or []:
        add(n.get('router'), 'nat')
        for f in n.get('forwards') or []:
            add(f.get('to'), 'dmz')
    for f in nd.get('firewalls') or []:
        add(f.get('node'), 'firewall')
    for d in nd.get('dhcp') or []:
        add(d.get('node'), 'dhcp')
    for a in nd.get('auth') or []:
        if a.get('kind') == 'freeradius':
            add(a.get('node'), 'radius')
    dmz = []
    for v in nd.get('vlans') or []:
        if v.get('dmz') and v.get('subnet'):
            try:
                dmz.append(ipaddress.ip_network(v['subnet'], strict=False))
            except ValueError:
                pass
    for h in hosts.values():
        ip = str((h.get('params') or {}).get('ip') or '').split('/')[0]
        try:
            if ip and any(ipaddress.ip_address(ip) in n for n in dmz):
                add(h['name'], 'dmz')
        except ValueError:
            pass
    return out


def service_icon(services):
    """Icon kind for a host's services: cloud first, one service ->
    its icon, several -> mixed, none -> None (the plain host)."""
    if 'cloud' in services:
        return 'cloud'
    if len(services) > 1 and 'server' in services:
        services = [s for s in services if s != 'server']   # it serves
    if len(services) == 1:
        return 'svc_' + services[0]
    return 'svc_mixed:' + ','.join(services) if services else None


def service_icons(nd):
    """{host: icon kind} for the hosts that have a service icon."""
    return dict((h, ic) for h, ic in ((h, service_icon(s)) for h, s in
                                      host_services(nd).items()) if ic)


def vlan_tag(port, vlans):
    """Text of a link's VLAN badge from its port settings (x.vlan):
    "VLAN 20 · guest" (access) or "trunk · staff, guest" (trunk)."""
    if not port:
        return ''
    names = dict((int(v['id']), v.get('name') or str(v['id']))
                 for v in vlans or [] if v.get('id') is not None)
    if port.get('mode') == 'trunk':           # ids keep it short
        ids = port.get('trunks') or sorted(names)
        return 'trunk ' + '·'.join(str(i) for i in ids)
    vid = port.get('vlan')
    if vid is None:
        return ''
    return 'VLAN %s · %s' % (vid, names.get(int(vid), '?'))


def tag_point(p1, p2, deg1, deg2):
    """Where a cable's VLAN badge goes: towards the end with fewer cables
    (an AP, not the switch every trunk meets), so badges do not pile up."""
    t = 0.5 if deg1 == deg2 else (0.72 if deg1 > deg2 else 0.28)
    return p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t


def draw_vlan_tag(cv, x, y, text, trunk=False):
    """A pill badge on a link: tag icon + the VLAN(s)."""
    col = '#d97706' if trunk else '#0d9488'
    w = 7 + 5.6 * len(text) + 12
    cv.create_rectangle(x - w / 2, y - 8, x + w / 2, y + 8, fill=col,
                        outline=C['outline'])
    tx = x - w / 2 + 8                                    # tag icon
    cv.create_polygon(tx - 4, y - 3, tx + 1, y - 3, tx + 4, y, tx + 1, y + 3,
                      tx - 4, y + 3, fill='#ffffff', outline='')
    cv.create_oval(tx - 3, y - 1, tx - 1, y + 1, fill=col, outline='')
    cv.create_text(tx + 7, y, text=text, anchor='w', fill='#ffffff',
                   font=('TkDefaultFont', 8, 'bold'))


def _server(cv, x, y, k, col, ow, lw):
    """Server tower used by the service icons; returns the emblem centre."""
    cv.create_rectangle(x - 8 * k, y - 12 * k, x + 8 * k, y + 7 * k,
                        fill=col, outline=ow, width=lw)
    for i in range(3):                                   # drive bays
        yy = y + (-9 + i * 4) * k
        cv.create_line(x - 6 * k, yy, x + 6 * k, yy,
                       fill=_shade(col, -0.35), width=max(1.0, k))
    cv.create_oval(x + 4 * k, y + 2.5 * k, x + 6 * k, y + 4.5 * k,
                   fill='#4ade80', outline='')
    return x + 8 * k, y - 11 * k


def _emblem(cv, x, y, k, col):
    cv.create_oval(x - 6 * k, y - 6 * k, x + 6 * k, y + 6 * k, fill=col,
                   outline='#ffffff', width=max(1.0, k))


def draw_service_icon(cv, kind, x, y, ow, k, lw):
    """Icons of hosts used for a service (host_services)."""
    if kind == 'svc_router':                             # puck + 4 arrows
        col = '#0ea5e9'
        cv.create_oval(x - 13 * k, y - 7 * k, x + 13 * k, y + 7 * k,
                       fill=col, outline=ow, width=lw)
        cv.create_oval(x - 13 * k, y - 9 * k, x + 13 * k, y + 3 * k,
                       fill=_shade(col, 0.25), outline=ow, width=lw)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            cv.create_line(x + dx * 2 * k, y - 3 * k + dy * 1 * k,
                           x + dx * 8 * k, y - 3 * k + dy * 3.5 * k,
                           fill='#ffffff', width=max(1.2, 1.4 * k),
                           arrow='last', arrowshape=(3 * k, 3 * k, 1.5 * k))
    elif kind == 'svc_firewall':                         # bricks + flame
        col = '#dc2626'
        cv.create_rectangle(x - 13 * k, y - 8 * k, x + 13 * k, y + 7 * k,
                            fill=col, outline=ow, width=lw)
        for row in range(3):
            yy = y + (-8 + row * 5) * k
            cv.create_line(x - 13 * k, yy, x + 13 * k, yy, fill='#fecaca')
            off = 0 if row % 2 else 4.3
            for c in range(4):
                xx = x + (-13 + off + c * 8.6) * k
                if x - 13 * k < xx < x + 13 * k:
                    cv.create_line(xx, yy, xx, yy + 5 * k, fill='#fecaca')
        cv.create_polygon(x, y - 17 * k, x + 4 * k, y - 10 * k,
                          x + 2 * k, y - 7 * k, x - 2 * k, y - 7 * k,
                          x - 4 * k, y - 10 * k, fill='#f59e0b', outline='')
    elif kind == 'svc_nat':                              # box + swap arrows
        col = '#7c3aed'
        cv.create_rectangle(x - 13 * k, y - 9 * k, x + 13 * k, y + 7 * k,
                            fill=col, outline=ow, width=lw)
        a = (3 * k, 3 * k, 1.5 * k)
        cv.create_line(x - 8 * k, y - 4 * k, x + 8 * k, y - 4 * k,
                       fill='#ffffff', width=max(1.2, 1.5 * k), arrow='last',
                       arrowshape=a)
        cv.create_line(x + 8 * k, y + 2 * k, x - 8 * k, y + 2 * k,
                       fill='#ffffff', width=max(1.2, 1.5 * k), arrow='last',
                       arrowshape=a)
    elif kind.startswith('svc_mixed'):                   # rack, many lights
        col = '#475569'
        cv.create_rectangle(x - 10 * k, y - 13 * k, x + 10 * k, y + 7 * k,
                            fill=col, outline=ow, width=lw)
        for i, led in enumerate(('#0ea5e9', '#dc2626', '#16a34a',
                                 '#7c3aed')):
            yy = y + (-11 + i * 4.5) * k
            cv.create_rectangle(x - 8 * k, yy, x + 8 * k, yy + 3.5 * k,
                                fill=_shade(col, -0.3), outline='')
            cv.create_oval(x + 4.5 * k, yy + 0.7 * k, x + 6.5 * k,
                           yy + 2.7 * k, fill=led, outline='')
        svcs = [s for s in kind.partition(':')[2].split(',') if s]
        r = 4.2 * k                                     # one dot each
        x0 = x - (len(svcs) - 1) * (r * 2.3) / 2
        for i, s in enumerate(svcs):
            letter, c = SERVICE_DOTS.get(s, ('?', '#64748b'))
            cx, cy = x0 + i * r * 2.3, y + 11 * k
            cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=c,
                           outline='#ffffff', width=max(1.0, 0.8 * k))
            cv.create_text(cx, cy, text=letter, fill='#ffffff',
                           font=('TkDefaultFont', max(5, int(4.6 * k)),
                                 'bold'))
    else:                                                # server + emblem
        col, emb = {'svc_dhcp': ('#16a34a', '#15803d'),
                    'svc_radius': ('#ca8a04', '#a16207'),
                    'svc_dmz': ('#ea580c', '#c2410c'),
                    'svc_server': ('#64748b', '#334155')}.get(
                        kind, ('#64748b', '#475569'))
        ex, ey = _server(cv, x, y, k, col, ow, lw)
        _emblem(cv, ex, ey, k, emb)
        w = '#ffffff'
        if kind == 'svc_dhcp':                           # "IP"
            cv.create_text(ex, ey, text='IP', fill=w,
                           font=('TkDefaultFont', max(5, int(5.5 * k)),
                                 'bold'))
        elif kind == 'svc_radius':                       # key
            cv.create_oval(ex - 3.5 * k, ey - 2 * k, ex - 0.5 * k,
                           ey + 1 * k, outline=w, width=max(1.0, k))
            cv.create_line(ex - 0.5 * k, ey - 0.5 * k, ex + 4 * k,
                           ey - 0.5 * k, fill=w, width=max(1.0, k))
            cv.create_line(ex + 3 * k, ey - 0.5 * k, ex + 3 * k, ey + 2 * k,
                           fill=w, width=max(1.0, k))
        elif kind == 'svc_server':                       # stacked lines
            for dy in (-2.5, 0, 2.5):
                cv.create_line(ex - 3 * k, ey + dy * k, ex + 3 * k,
                               ey + dy * k, fill=w, width=max(1.0, k))
        elif kind == 'svc_dmz':                          # shield
            cv.create_polygon(ex - 3.5 * k, ey - 3.5 * k, ex + 3.5 * k,
                              ey - 3.5 * k, ex + 3.5 * k, ey, ex,
                              ey + 4 * k, ex - 3.5 * k, ey, fill=w,
                              outline='')


def popup_menu(m, x, y):
    """Show a right-click menu that closes again: on the next click
    anywhere in the window or Escape. With
    only tk_popup + grab_release the menu stayed open (X11 / XWayland)."""
    top = m.winfo_toplevel()
    root = m.nametowidget('.')
    binds = []

    def close(e=None):
        try:
            m.unpost()
        except Exception:
            pass
        for w, seq, fid in binds:
            try:
                w.unbind(seq, fid)
            except Exception:
                pass
        del binds[:]
    try:
        m.tk_popup(x, y)
    finally:
        try:
            m.grab_release()
        except Exception:
            pass
    for w in {root, top}:
        for seq in ('<ButtonPress>', '<Escape>'):
            # after the click that opened it
            binds.append((w, seq, w.bind(seq, close, '+')))
    m.bind('<Unmap>', lambda e: close(), '+')


def draw_icon(cv, kind, x, y, ow='white', s=1.0):
    """Device icons shared by the editor and the viewer: small drawings of
    the real thing (router with antennas, laptop, car, desktop, rack
    switch, controller server), shaded, with a soft shadow. ow: outline
    colour (selection / hover highlight)."""
    k = s
    lw = max(1.0, 1.2 * k)
    cv.create_oval(x - 12 * k, y + 7 * k, x + 12 * k, y + 11 * k,
                   fill=C['shadow'], outline='')                # shadow
    if kind == 'ap':
        col = C['ap']
        for ax, tilt in ((-7, -3), (7, 3)):                     # antennas
            cv.create_line(x + ax * k, y - 3 * k, x + (ax + tilt) * k,
                           y - 16 * k, fill=_shade(col, -0.35),
                           width=max(1.5, 2.4 * k), capstyle='round')
            cv.create_oval(x + (ax + tilt) * k - 1.8 * k, y - 18 * k,
                           x + (ax + tilt) * k + 1.8 * k, y - 14.4 * k,
                           fill=_shade(col, -0.2), outline='')
        body = [x - 12 * k, y - 1 * k, x - 10 * k, y - 4 * k,
                x + 10 * k, y - 4 * k, x + 12 * k, y - 1 * k,
                x + 12 * k, y + 6 * k, x - 12 * k, y + 6 * k]
        cv.create_polygon(body, fill=col, outline=ow, width=lw)
        cv.create_polygon(x - 10 * k, y - 3 * k, x + 10 * k, y - 3 * k,
                          x + 11 * k, y - 1 * k, x - 11 * k, y - 1 * k,
                          fill=_shade(col, 0.35), outline='')   # top light
        cv.create_line(x - 11 * k, y + 5 * k, x + 11 * k, y + 5 * k,
                       fill=_shade(col, -0.35), width=max(1.0, k))
        for i, led in enumerate(('#4ade80', '#4ade80', '#facc15', '#4ade80')):
            lx = x + (-7.5 + i * 4) * k
            cv.create_rectangle(lx, y + 1 * k, lx + 2 * k, y + 3 * k,
                                fill=led, outline='')
        for r in (3.5 * k, 6.5 * k):                            # waves
            cv.create_arc(x - r, y - 23 * k - r, x + r, y - 23 * k + r,
                          start=55, extent=70, style='arc',
                          outline=_shade(col, 0.15),
                          width=max(1.0, 1.4 * k))
    elif kind == 'sta':
        col = C['sta']
        bez = _shade('#2b2f36', 0.0)
        cv.create_polygon(x - 9 * k, y - 12 * k, x + 9 * k, y - 12 * k,
                          x + 10 * k, y + 1 * k, x - 10 * k, y + 1 * k,
                          fill=bez, outline=ow, width=lw)       # lid
        cv.create_polygon(x - 7.5 * k, y - 10.5 * k, x + 7.5 * k,
                          y - 10.5 * k, x + 8.3 * k, y - 0.5 * k,
                          x - 8.3 * k, y - 0.5 * k,
                          fill='#7dd3fc', outline='')           # display
        cv.create_polygon(x - 7.5 * k, y - 10.5 * k, x + 1 * k,
                          y - 10.5 * k, x - 4 * k, y - 0.5 * k,
                          x - 8.3 * k, y - 0.5 * k,
                          fill='#bae6fd', outline='')           # glare
        cv.create_polygon(x - 10 * k, y + 1 * k, x + 10 * k, y + 1 * k,
                          x + 14 * k, y + 7 * k, x - 14 * k, y + 7 * k,
                          fill=col, outline=ow, width=lw)       # deck
        for i, yy in enumerate((2.6, 4.0)):                     # key rows
            cv.create_line(x - (10.5 + i * 1.2) * k, y + yy * k,
                           x + (10.5 + i * 1.2) * k, y + yy * k,
                           fill=_shade(col, -0.3), width=max(1.0, k),
                           dash=(2, 1))
        cv.create_rectangle(x - 3 * k, y + 5 * k, x + 3 * k, y + 6.4 * k,
                            fill=_shade(col, 0.35), outline='')  # trackpad
    elif kind == 'car':
        col = C['car']
        body = [x - 14 * k, y + 3 * k, x - 13 * k, y - 2 * k,
                x - 8 * k, y - 4 * k, x - 4 * k, y - 10 * k,
                x + 6 * k, y - 10 * k, x + 10 * k, y - 4 * k,
                x + 14 * k, y - 2.5 * k, x + 14.5 * k, y + 3 * k]
        cv.create_polygon(body, fill=col, outline=ow, width=lw,
                          smooth=True)
        cv.create_polygon(x - 3 * k, y - 8.5 * k, x + 0.5 * k, y - 8.5 * k,
                          x + 0.5 * k, y - 4.2 * k, x - 6 * k, y - 4.2 * k,
                          fill='#cbd5e1', outline='')           # windows
        cv.create_polygon(x + 2 * k, y - 8.5 * k, x + 5.5 * k, y - 8.5 * k,
                          x + 8.5 * k, y - 4.2 * k, x + 2 * k, y - 4.2 * k,
                          fill='#e2e8f0', outline='')
        cv.create_line(x - 13 * k, y - 0.5 * k, x + 14 * k, y - 0.5 * k,
                       fill=_shade(col, 0.3), width=max(1.0, k))
        cv.create_oval(x + 12 * k, y - 2 * k, x + 14.5 * k, y,
                       fill='#fde68a', outline='')              # headlight
        for wx in (-8, 8):                                      # wheels
            cv.create_oval(x + (wx - 3.8) * k, y + 0.5 * k,
                           x + (wx + 3.8) * k, y + 8 * k,
                           fill='#1f2329', outline=ow, width=1)
            cv.create_oval(x + (wx - 1.6) * k, y + 2.7 * k,
                           x + (wx + 1.6) * k, y + 5.8 * k,
                           fill='#94a3b8', outline='')
    elif kind == 'ctrl':
        col = C['ctrl']
        for i, yy in enumerate((-9, -2)):                      # server stack
            cv.create_rectangle(x - 11 * k, y + yy * k, x + 11 * k,
                                y + (yy + 6) * k, fill=_shade(col, -0.1 * i),
                                outline=ow, width=lw)
            cv.create_line(x - 9 * k, y + (yy + 3) * k, x - 1 * k,
                           y + (yy + 3) * k, fill=_shade(col, 0.4),
                           width=max(1.0, k))
            cv.create_oval(x - 9.5 * k, y + (yy + 1) * k, x - 8 * k,
                           y + (yy + 2.5) * k, fill='#4ade80', outline='')
        _gear(cv, x + 7 * k, y + 5 * k, 6 * k, _shade(col, 0.55))
    elif kind == 'switch':
        col = C['switch']
        cv.create_polygon(x - 14 * k, y - 5 * k, x - 12 * k, y - 7 * k,
                          x + 12 * k, y - 7 * k, x + 14 * k, y - 5 * k,
                          x + 14 * k, y + 6 * k, x - 14 * k, y + 6 * k,
                          fill=col, outline=ow, width=lw)
        cv.create_line(x - 12 * k, y - 6 * k, x + 12 * k, y - 6 * k,
                       fill=_shade(col, 0.4), width=max(1.0, k))
        for i in range(6):                                      # ports
            px = x + (-11.5 + i * 3.9) * k
            cv.create_rectangle(px, y - 2.5 * k, px + 3 * k, y + 1.5 * k,
                                fill='#111418', outline=_shade(col, 0.3))
            cv.create_rectangle(px + 0.4 * k, y + 2.6 * k, px + 1.4 * k,
                                y + 3.6 * k, fill='#4ade80' if i % 3 != 2
                                else '#facc15', outline='')
    elif kind.startswith('svc_'):               # a host used for a service
        draw_service_icon(cv, kind, x, y, ow, k, lw)
    elif kind == 'cloud':                       # the Internet (a host)
        col = '#60a5fa'
        for cx, cy, r in ((-7, 1, 6.5), (0, -4, 8.5), (8, 0, 6.5),
                          (2, 3, 6)):
            cv.create_oval(x + (cx - r) * k, y + (cy - r) * k,
                           x + (cx + r) * k, y + (cy + r) * k,
                           fill=col, outline=ow, width=lw)
        for cx, cy, r in ((-7, 1, 5.5), (0, -4, 7.5), (8, 0, 5.5),
                          (2, 3, 5)):                   # hide inner edges
            cv.create_oval(x + (cx - r) * k, y + (cy - r) * k,
                           x + (cx + r) * k, y + (cy + r) * k,
                           fill=col, outline='')
        cv.create_oval(x - 9 * k, y - 8 * k, x + 1 * k, y - 3 * k,
                       fill=_shade(col, 0.45), outline='')   # highlight
        g = _shade(col, -0.45)                          # globe lines
        cv.create_oval(x - 4 * k, y - 5 * k, x + 4 * k, y + 3 * k,
                       outline=g, width=max(1.0, k))
        cv.create_line(x - 4 * k, y - 1 * k, x + 4 * k, y - 1 * k, fill=g)
        cv.create_oval(x - 1.6 * k, y - 5 * k, x + 1.6 * k, y + 3 * k,
                       outline=g)
    else:                                                       # host
        col = C['host']
        cv.create_rectangle(x - 13 * k, y - 11 * k, x + 3 * k, y + 0 * k,
                            fill='#2b2f36', outline=ow, width=lw)  # monitor
        cv.create_rectangle(x - 11.5 * k, y - 9.5 * k, x + 1.5 * k,
                            y - 1.5 * k, fill='#93c5fd', outline='')
        cv.create_polygon(x - 11.5 * k, y - 9.5 * k, x - 4 * k, y - 9.5 * k,
                          x - 8 * k, y - 1.5 * k, x - 11.5 * k, y - 1.5 * k,
                          fill='#bfdbfe', outline='')
        cv.create_polygon(x - 7 * k, y, x - 3 * k, y, x - 2 * k, y + 5 * k,
                          x - 8 * k, y + 5 * k, fill=col, outline='')  # stand
        cv.create_rectangle(x + 5 * k, y - 11 * k, x + 12 * k, y + 6 * k,
                            fill=col, outline=ow, width=lw)     # tower
        cv.create_line(x + 6.5 * k, y - 8 * k, x + 10.5 * k, y - 8 * k,
                       fill=_shade(col, -0.4), width=max(1.0, k))
        cv.create_oval(x + 7.6 * k, y + 1.5 * k, x + 9.4 * k, y + 3.3 * k,
                       fill='#4ade80', outline='')


# ==========================================================================
# Labels: level of detail by zoom + decluttering; off-screen culling
# ==========================================================================
LABEL_MODES = [('auto', 'Labels: auto (by zoom)'), ('all', 'Labels: all'),
               ('names', 'Labels: names only'), ('off', 'Labels: off')]
# level 1: device names  2: + device details, link labels
#         3: + wall labels, control-link labels


def detail_level(mode, px_per_m, visible):
    """How much text to show. auto: by zoom (pixels per metre) and by
    how many devices are on screen."""
    if mode == 'off':
        return 0
    if mode == 'names':
        return 1
    if mode == 'all':
        return 3
    lvl = 3 if px_per_m >= 14 else 2 if px_per_m >= 6 else \
        1 if px_per_m >= 2.5 else 0
    if visible > 60:
        lvl = min(lvl, 1)
    elif visible > 25:
        lvl = min(lvl, 2)
    return lvl


class Declutter(object):
    """Greedy label placement: a label is drawn only where it does not
    cover one already placed. Callers queue labels with a priority (0 =
    selected / hovered: always drawn) and flush most important first."""
    CELL = 48

    def __init__(self):
        self.cells, self.queue = {}, []

    @staticmethod
    def box(x, y, text, size, anchor='center'):
        lines = str(text).split('\n')
        w = max(len(l) for l in lines) * size * 0.62 + 4
        h = len(lines) * size * 1.55 + 2
        x0 = x - w / 2 if anchor == 'center' else x
        return (x0, y - h / 2, x0 + w, y + h / 2)

    def fits(self, b):
        c = self.CELL
        for i in range(int(b[0] // c), int(b[2] // c) + 1):
            for j in range(int(b[1] // c), int(b[3] // c) + 1):
                for o in self.cells.get((i, j), ()):
                    if b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and \
                            o[1] < b[3]:
                        return False
        return True

    def take(self, b):
        c = self.CELL
        for i in range(int(b[0] // c), int(b[2] // c) + 1):
            for j in range(int(b[1] // c), int(b[3] // c) + 1):
                self.cells.setdefault((i, j), []).append(b)

    def add(self, prio, x, y, text, size=8, **kw):
        if text:
            self.queue.append((prio, len(self.queue), x, y, text, size, kw))

    def flush(self, cv, W=None, H=None):
        """Draw the queued labels that fit; returns how many were hidden."""
        hidden = 0
        for prio, _, x, y, text, size, kw in sorted(self.queue,
                                                    key=lambda q: q[:2]):
            b = self.box(x, y, text, size, kw.get('anchor', 'center'))
            if W is not None and (b[2] < 0 or b[0] > W or b[3] < 0 or
                                  b[1] > H):
                continue                                # off screen
            if prio > 0 and not self.fits(b):
                hidden += 1
                continue
            self.take(b)
            font = kw.pop('font', None) or (FONT[0], size)
            chip = kw.pop('chip', True)
            tid = cv.create_text(x, y, text=text, font=font, **kw)
            if chip:                   # readable on floor plans and ranges
                bb = cv.bbox(tid)
                if bb:
                    r = cv.create_rectangle(bb[0] - 3, bb[1], bb[2] + 3,
                                            bb[3], fill=C['surface'],
                                            outline=C['border'])
                    cv.tag_lower(r, tid)
        self.queue = []
        return hidden


def on_screen(xs, ys, W, H, margin=40):
    """True when the box around the points touches the canvas."""
    return not (max(xs) < -margin or min(xs) > W + margin or
                max(ys) < -margin or min(ys) > H + margin)


WALL_MODES = [('solid', 'Walls always visible'),
              ('fade', 'Front walls transparent'),
              ('cutaway', 'Front walls cut down'),
              ('outline', 'Walls as outlines')]


# ==========================================================================
# Shared: navigation (mouse, touchpad, keyboard, on-screen buttons),
# camera auto-save, performance levels, UI size, hints, command palette,
# help window. Used by custom_edit.py and custom_gui.py.
# ==========================================================================

QUALITY = {
    'high': {'circle': 56, 'rings': (-60, -30, 0, 30, 60), 'ring_seg': 40,
             'meridians': 3, 'stipple': True, 'fps': 30, 'dots': 900,
             'waves': 3},
    'balanced': {'circle': 40, 'rings': (-45, 0, 45), 'ring_seg': 28,
                 'meridians': 2, 'stipple': True, 'fps': 20, 'dots': 400,
                 'waves': 2},
    'low': {'circle': 28, 'rings': (0,), 'ring_seg': 20, 'meridians': 0,
            'stipple': False, 'fps': 12, 'dots': 150, 'waves': 1},
}
QUALITY_ORDER = ('high', 'balanced', 'low')
QUALITY_LABELS = [('auto', 'Auto (adapts)'), ('high', 'High'),
                  ('balanced', 'Balanced'), ('low', 'Low (slow PCs)')]
UI_SCALES = ['100%', '115%', '125%', '150%', '175%', '200%']
NAV_MODES = [('mouse', 'Mouse'), ('touchpad', 'Touchpad')]
PITCH_MAX = math.radians(85)


def label_of(pairs, key):
    return dict(pairs).get(key, pairs[0][1])


def key_of(pairs, label):
    for k, l in pairs:
        if l == label:
            return k
    return pairs[0][0]


class Perf(object):
    """Drawing-time meter and quality level. 'auto' lowers the quality
    when frames get slow and raises it again when there is room."""

    def __init__(self, mode='auto'):
        self.avg, self.fps = 0.0, 0.0
        self._frames, self._t = 0, time.time()
        self.set_mode(mode)

    def set_mode(self, mode):
        self.mode = mode if mode in ('auto',) + QUALITY_ORDER else 'auto'
        self.level = 'high' if self.mode == 'auto' else self.mode

    hold = False                       # True while a camera glide runs

    def record(self, dt):
        if self.hold:
            return
        self.avg = dt if not self.avg else self.avg * 0.85 + dt * 0.15
        self._frames += 1
        now = time.time()
        if now - self._t >= 1.0:
            self.fps = self._frames / (now - self._t)
            self._frames, self._t = 0, now
        if self.mode != 'auto':
            self.level = self.mode
            return
        i = QUALITY_ORDER.index(self.level)
        if self.avg > 0.045 and i < 2:
            self.level = QUALITY_ORDER[i + 1]
            self.avg *= 0.6
        elif self.avg < 0.010 and i > 0:
            self.level = QUALITY_ORDER[i - 1]
            self.avg = 0.02

    def q(self, key):
        return QUALITY[self.level][key]

    def text(self):
        return '%.0f ms / frame   %.0f fps   quality: %s%s' % (
            self.avg * 1000, self.fps, self.level,
            ' (auto)' if self.mode == 'auto' else '')


def apply_ui_scale(root, label):
    """Bigger fonts and widgets (accessibility). Call before building the
    window; a change needs a restart."""
    try:
        f = float(str(label).rstrip('%')) / 100.0
    except ValueError:
        return
    if abs(f - 1.0) < 1e-3 or not 0.5 <= f <= 3.0:
        return
    try:
        import tkinter.font as tkfont
        root.tk.call('tk', 'scaling', float(root.tk.call('tk', 'scaling')) * f)
        for name in tkfont.names(root):
            fnt = tkfont.nametofont(name)
            size = int(fnt.cget('size'))
            fnt.configure(size=int(round(size * f)) if size < 0 else size)
    except Exception:
        pass


def write_view(path, cam, by):
    """Store the camera as view.last in a topology file. Only that key
    changes; owner and permissions of the file are kept."""
    try:
        st = os.stat(path)
        with open(path) as fh:
            d = json.load(fh)
        if not isinstance(d, dict):
            return False
        v = d.get('view') if isinstance(d.get('view'), dict) else {}
        v['last'] = dict(cam, by=by, time=time.strftime('%Y-%m-%dT%H:%M:%S'))
        d['view'] = v
        tmp = path + '.view.tmp'
        with open(tmp, 'w') as fh:
            json.dump(d, fh, indent=2)
        try:
            os.chmod(tmp, st.st_mode & 0o7777)
            os.chown(tmp, st.st_uid, st.st_gid)
        except (OSError, AttributeError):
            pass
        os.replace(tmp, path)
        return True
    except Exception:
        return False


class _CamSaver(object):
    """Saves the camera by itself: shortly after it stops moving, and when
    the program closes (flush). win.persist_camera() does the writing."""

    def __init__(self, win, delay=700):
        self.win, self.delay = win, delay
        self.last, self.job, self.ready = None, None, False

    def key(self):
        w = self.win
        return (round(w.yaw, 4), round(w.pitch, 4), round(w.scale, 5),
                round(w.pan[0], 1), round(w.pan[1], 1),
                tuple(round(float(t), 3) for t in w.target))

    def arm(self):
        """From now on camera changes are saved (call once the initial
        camera of a file was applied)."""
        self.last, self.ready = self.key(), True

    def check(self):
        if not self.ready:
            return
        k = self.key()
        if k == self.last:
            return
        self.last = k
        if self.job is not None:
            self.win.root.after_cancel(self.job)
        self.job = self.win.root.after(self.delay, self.save)

    def save(self):
        self.job = None
        try:
            self.win.persist_camera()
        except Exception:
            pass

    def flush(self):
        """Write now if a save is pending (or the camera moved)."""
        if not self.ready:
            return
        pending = self.job is not None or self.key() != self.last
        if self.job is not None:
            try:
                self.win.root.after_cancel(self.job)
            except Exception:
                pass
            self.job = None
        if pending:
            self.last = self.key()
            self.save()


# ------------------------------------------------------------ navigation ----
def cam_pan(win, dx, dy):
    win.user_view = True
    win.pan[0] += dx
    win.pan[1] += dy
    win.redraw()


def cam_zoom(win, k, x=None, y=None):
    win.user_view = True
    w, h = win.size()
    x = w / 2 if x is None else x
    y = h / 2 if y is None else y
    k = max(min(k, 4.0), 0.25)
    if not 1e-4 < win.scale * k < 1e5:
        return
    mx, my = x - w / 2, y - h / 2
    win.pan[0] = mx - (mx - win.pan[0]) * k        # zoom toward the point
    win.pan[1] = my - (my - win.pan[1]) * k
    win.scale *= k
    win.redraw()


def cam_rotate(win, dyaw=0.0, dpitch=0.0):
    win.user_view = True
    win.yaw += dyaw
    win.pitch = min(max(win.pitch + dpitch, 0.0), PITCH_MAX)
    win.redraw()


NAV_ACTIONS = {
    'pan_left': lambda w: cam_pan(w, 60, 0),
    'pan_right': lambda w: cam_pan(w, -60, 0),
    'pan_up': lambda w: cam_pan(w, 0, 60),
    'pan_down': lambda w: cam_pan(w, 0, -60),
    'zoom_in': lambda w: cam_zoom(w, 1.2),
    'zoom_out': lambda w: cam_zoom(w, 1 / 1.2),
    'rot_l': lambda w: cam_rotate(w, -0.12),
    'rot_r': lambda w: cam_rotate(w, 0.12),
    'tilt_up': lambda w: cam_rotate(w, 0, 0.08),
    'tilt_down': lambda w: cam_rotate(w, 0, -0.08),
    'fit': lambda w: w.fit(),
}
NAV_TIPS = {'pan_left': 'Pan left (Left)', 'pan_right': 'Pan right (Right)',
            'pan_up': 'Pan up (Up)', 'pan_down': 'Pan down (Down)',
            'zoom_in': 'Zoom in (+)', 'zoom_out': 'Zoom out (-)',
            'rot_l': 'Rotate left (Shift+Left)',
            'rot_r': 'Rotate right (Shift+Right)',
            'tilt_up': 'Tilt up (Shift+Up)', 'tilt_down': 'Tilt down (Shift+Down)',
            'fit': 'Fit everything (Home)'}


def scroll_event(win, e, dx, dy):
    """Mouse wheel and touchpad scrolling.
    mouse mode:    wheel zoom, horizontal scroll pan
    touchpad mode: two-finger scroll pans
    both:          Ctrl zoom (pinch on many touchpads), Shift rotate,
                   Alt tilt"""
    st = getattr(e, 'state', 0) or 0
    ctrl, shift = st & 0x0004, st & 0x0001
    alt = st & 0x0008 or st & 0x20000
    touch = win.nav_mode.get() == 'touchpad'
    if ctrl:
        v = dy or dx
        if v:
            cam_zoom(win, 1.12 if v > 0 else 1 / 1.12, e.x, e.y)
    elif shift and dy:
        cam_rotate(win, dy * 0.08)
    elif alt and dy:
        cam_rotate(win, 0, dy * 0.05)
    elif touch:
        cam_pan(win, dx * 35, dy * 35)
    elif dy:
        cam_zoom(win, 1.15 if dy > 0 else 1 / 1.15, e.x, e.y)
    elif dx:
        cam_pan(win, dx * 35, 0)
    return 'break'


def _wheel_steps(delta):
    if not delta:
        return 0
    n = delta / 120.0 if abs(delta) >= 30 else delta / 4.0
    return max(min(n, 3.0), -3.0)


def bind_navigation(win, cv):
    """Wheel / touchpad bindings for a canvas (X11, Windows, macOS, Tk 9
    touchpad events)."""
    cv.bind('<MouseWheel>', lambda e: scroll_event(
        win, e, 0, _wheel_steps(e.delta)))
    cv.bind('<Shift-MouseWheel>', lambda e: scroll_event(   # horizontal
        win, _NoShift(e), _wheel_steps(e.delta), 0))
    for seq, dx, dy in (('<Button-4>', 0, 1), ('<Button-5>', 0, -1),
                        ('<Button-6>', 1, 0), ('<Button-7>', -1, 0)):
        try:
            cv.bind(seq, lambda e, a=dx, b=dy: scroll_event(win, e, a, b))
        except Exception:
            pass
    try:                                       # Tk 9: precise touchpad
        cv.bind('<TouchpadScroll>', lambda e: _touchpad(win, e))
    except Exception:
        pass


class _NoShift(object):
    """Event copy without the Shift bit (Shift+wheel = horizontal scroll
    on Windows and macOS)."""

    def __init__(self, e):
        self.x, self.y = e.x, e.y
        self.state = (getattr(e, 'state', 0) or 0) & ~0x0001


def _touchpad(win, e):
    d = int(e.delta)
    dx, dy = (d >> 16) & 0xFFFF, d & 0xFFFF
    dx = dx - 0x10000 if dx & 0x8000 else dx
    dy = dy - 0x10000 if dy & 0x8000 else dy
    st = getattr(e, 'state', 0) or 0
    if st & 0x0004:
        if dy:
            cam_zoom(win, 1.0 + max(min(dy, 30), -30) * 0.01, e.x, e.y)
    elif st & 0x0001:
        cam_rotate(win, dy * 0.01)
    else:
        cam_pan(win, -dx, -dy)
    return 'break'


def nav_key(win, e):
    """Keyboard camera: arrows pan, Shift+arrows rotate / tilt, + / -
    (or Page Up / Down) zoom, Home fit. True when the key was used."""
    k = e.keysym
    shift = (getattr(e, 'state', 0) or 0) & 0x0001
    if k in ('Left', 'Right', 'Up', 'Down'):
        if shift:
            NAV_ACTIONS[{'Left': 'rot_l', 'Right': 'rot_r', 'Up': 'tilt_up',
                         'Down': 'tilt_down'}[k]](win)
        else:
            NAV_ACTIONS[{'Left': 'pan_left', 'Right': 'pan_right',
                         'Up': 'pan_up', 'Down': 'pan_down'}[k]](win)
    elif k in ('plus', 'equal', 'KP_Add', 'Prior'):
        NAV_ACTIONS['zoom_in'](win)
    elif k in ('minus', 'underscore', 'KP_Subtract', 'Next'):
        NAV_ACTIONS['zoom_out'](win)
    elif k in ('Home', 'KP_Home'):
        NAV_ACTIONS['fit'](win)
    else:
        return False
    return True


def typing_in(widget):
    try:
        return widget.winfo_class() in ('Entry', 'TEntry', 'TCombobox', 'Text',
                                        'Spinbox', 'TSpinbox', 'Listbox')
    except Exception:
        return False


class _NavPad(object):
    """On-screen camera buttons (bottom right of the canvas): pan pad,
    zoom, rotate, tilt, fit. Hold a button to repeat. For touchpads,
    touch screens and anyone without a mouse wheel / right button."""
    R = 13

    def __init__(self, win):
        self.win, self.hits, self.hover, self.job = win, [], None, None

    def layout(self, w, h):
        g = 31
        ox, oy = w - 128, h - 118
        zx = ox + 78
        by = oy + 64
        return [('pan_up', ox, oy - g), ('pan_down', ox, oy + g),
                ('pan_left', ox - g, oy), ('pan_right', ox + g, oy),
                ('fit', ox, oy), ('zoom_in', zx, oy - 16),
                ('zoom_out', zx, oy + 16),
                ('rot_l', ox - 47, by), ('rot_r', ox - 16, by),
                ('tilt_up', ox + 16, by), ('tilt_down', ox + 47, by)]

    def draw(self, cv, w, h):
        self.hits = []
        if w < 420 or h < 300:
            return
        R = self.R
        lay = self.layout(w, h)
        xs = [x for _, x, _ in lay]
        ys = [y for _, _, y in lay]
        cv.create_rectangle(min(xs) - R - 8, min(ys) - R - 8, max(xs) + R + 8,
                            max(ys) + R + 8, fill=C['bar'],
                            outline=C['grid_major'])
        for act, x, y in lay:
            hov = act == self.hover
            cv.create_oval(x - R, y - R, x + R, y + R,
                           fill=C['ap_fill'] if hov else C['bg'],
                           outline=C['ap'] if hov else C['grid_major'])
            col = C['ap'] if hov else C['text']
            self.glyph(cv, act, x, y, col)
            self.hits.append((act, x, y))

    @staticmethod
    def glyph(cv, act, x, y, col):
        a = 5
        if act.startswith('pan_'):
            pts = {'pan_up': (x, y - a, x - a, y + 3, x + a, y + 3),
                   'pan_down': (x, y + a, x - a, y - 3, x + a, y - 3),
                   'pan_left': (x - a, y, x + 3, y - a, x + 3, y + a),
                   'pan_right': (x + a, y, x - 3, y - a, x - 3, y + a)}[act]
            cv.create_polygon(*pts, fill=col, outline='')
        elif act == 'fit':
            for sx in (-1, 1):
                for sy in (-1, 1):
                    cv.create_line(x + sx * 5, y + sy * 2, x + sx * 5,
                                   y + sy * 5, x + sx * 2, y + sy * 5,
                                   fill=col, width=2)
        elif act in ('zoom_in', 'zoom_out'):
            cv.create_line(x - 5, y, x + 6, y, fill=col, width=2)
            if act == 'zoom_in':
                cv.create_line(x, y - 5, x, y + 6, fill=col, width=2)
        elif act in ('rot_l', 'rot_r'):
            s = 1 if act == 'rot_r' else -1
            pts = []
            for i in range(9):
                t = math.radians(200 - i * 25) if s > 0 else \
                    math.radians(-20 + i * 25)
                pts += [x + 6 * math.cos(t), y - 6 * math.sin(t) + 1]
            cv.create_line(*pts, fill=col, width=2, arrow='last',
                           arrowshape=(5, 6, 3), smooth=True)
        else:                                            # tilt
            up = act == 'tilt_up'
            cv.create_line(x - 6, y + 4, x + 6, y + 4, fill=col, width=2)
            yy = y - 6 if up else y + 1
            cv.create_line(x, y + 1 if up else y - 6, x, yy, fill=col,
                           width=2, arrow='last', arrowshape=(5, 6, 3))

    def at(self, x, y):
        for act, hx, hy in self.hits:
            if math.hypot(x - hx, y - hy) <= self.R + 2:
                return act
        return None

    def press(self, act):
        self.release()
        NAV_ACTIONS[act](self.win)
        if act != 'fit':
            self.job = self.win.root.after(380, self.repeat, act)

    def repeat(self, act):
        NAV_ACTIONS[act](self.win)
        self.job = self.win.root.after(70, self.repeat, act)

    def release(self):
        if self.job is not None:
            try:
                self.win.root.after_cancel(self.job)
            except Exception:
                pass
            self.job = None


class _LongPress(object):
    """Press and hold (left button / one-finger touchpad press) opens the
    context menu, like a right click."""

    def __init__(self, win, delay=800):
        self.win, self.delay, self.job, self.start = win, delay, None, None

    def begin(self, e):
        self.cancel()
        if self.win.nav_mode.get() != 'touchpad':
            return                  # mouse users have the right button
        self.start = (e.x, e.y, getattr(e, 'x_root', e.x),
                      getattr(e, 'y_root', e.y))
        self.job = self.win.root.after(self.delay, self.fire)

    def moved(self, e):
        if self.job is not None and self.start and math.hypot(
                e.x - self.start[0], e.y - self.start[1]) > 6:
            self.cancel()

    def cancel(self):
        if self.job is not None:
            try:
                self.win.root.after_cancel(self.job)
            except Exception:
                pass
        self.job = None

    def fire(self):
        self.job = None
        x, y, xr, yr = self.start
        self.win.drag = None
        self.win.context_menu(x, y, xr, yr)


def addon_icon(spec, size=18, color='#ffffff'):
    """PhotoImage for an add-on icon spec: built-in name, file path or
    base64 image bytes (PNG / GIF). None when it cannot be read."""
    if not spec:
        return None
    if spec.get('builtin'):
        return icon(spec['builtin'], size, color)
    import tkinter
    try:
        if spec.get('path'):
            try:                                  # any format, scaled
                from PIL import Image, ImageTk
                img = Image.open(os.path.expanduser(spec['path']))
                img.thumbnail((size, size))
                return ImageTk.PhotoImage(img)
            except ImportError:
                ph = tkinter.PhotoImage(file=os.path.expanduser(spec['path']))
        else:
            try:
                import base64
                import io
                from PIL import Image, ImageTk
                img = Image.open(io.BytesIO(base64.b64decode(spec['data'])))
                img.thumbnail((size, size))
                return ImageTk.PhotoImage(img)
            except ImportError:
                ph = tkinter.PhotoImage(data=spec['data'])
        k = max(1, ph.width() // size)
        return ph.subsample(k) if k > 1 else ph
    except Exception:
        return None


class AddonPanel(object):
    """The window of a connected add-on: its information, a button per
    function (the add-on's colours and icons), a log, Disconnect."""

    def __init__(self, win, aid, info, functions):
        tk = win.tk
        self.win, self.aid, self.info = win, aid, info
        self.busy = {}                           # function -> button
        top = self.top = tk.Toplevel(win.root)
        top.title('Add-on: %s' % info.get('name'))
        top.configure(bg=C['bg'])
        top.minsize(360, 300)
        top.protocol('WM_DELETE_WINDOW', self.disconnect)
        head = tk.Frame(top, bg=C['bar'], padx=14, pady=10)
        head.pack(fill='x')
        self._imgs = []
        hi = addon_icon(info.get('icon'), 36, info.get('color') or C['ap']) \
            or icon('auto', 36, info.get('color') or C['ap'])
        if hi is not None:
            self._imgs.append(hi)
            tk.Label(head, image=hi, bg=C['bar']).pack(side='left',
                                                       padx=(0, 10))
        txt = tk.Frame(head, bg=C['bar'])
        txt.pack(side='left', fill='x', expand=True)
        tk.Label(txt, text=info.get('name') or 'Add-on', bg=C['bar'],
                 fg=C['text'], font=(FONT[0], 13, 'bold')).pack(anchor='w')
        meta = '  ·  '.join(x for x in (
            ('version %s' % info['version']) if info.get('version') else '',
            ('by %s' % info['author']) if info.get('author') else '') if x)
        if meta:
            tk.Label(txt, text=meta, bg=C['bar'], fg=C['muted'],
                     font=FONT_SMALL).pack(anchor='w')
        self.status = tk.Label(head, text='● connected', bg=C['bar'],
                               fg='#16a34a', font=FONT_SMALL)
        self.status.pack(side='right', anchor='n')
        if info.get('description'):
            tk.Label(top, text=info['description'], bg=C['bg'],
                     fg=C['muted'], wraplength=420, justify='left',
                     padx=14, pady=6).pack(anchor='w')
        grid = tk.Frame(top, bg=C['bg'], padx=12, pady=4)
        grid.pack(fill='x')
        for i, f in enumerate(functions):
            b = tk.Label(grid, text='  ' + f['label'], bg=f['color'],
                         fg=f['text_color'], font=(FONT[0], 10, 'bold'),
                         padx=12, pady=8, anchor='w', cursor='hand2',
                         compound='left')
            im = addon_icon(f.get('icon'), 18, f['text_color'])
            if im is not None:
                self._imgs.append(im)
                b.configure(image=im)
            b.grid(row=i // 2, column=i % 2, sticky='we', padx=4, pady=4)
            grid.columnconfigure(i % 2, weight=1)
            hoverable(b, f['color'], _shade(f['color'], 0.15),
                      _shade(f['color'], -0.15))
            b.bind('<ButtonRelease-1>', lambda e, f=f, b=b: self.invoke(f, b))
            if f.get('description'):
                _Hint(b, f['description'])
            b._fn = f
        tk.Label(top, text='ACTIVITY', bg=C['bg'], fg=C['muted'],
                 font=(FONT[0], 7, 'bold'), padx=14).pack(anchor='w',
                                                           pady=(8, 0))
        lw = tk.Frame(top, bg=C['bg'], padx=12)
        lw.pack(fill='both', expand=True)
        self.log = tk.Text(lw, height=8, bg=C.get('surface2', C['bar']),
                           fg=C['text'], relief='flat', wrap='word',
                           font=('TkFixedFont', 9), padx=6, pady=4)
        self.log.pack(fill='both', expand=True)
        for tag, col in (('warn', C['warn']), ('error', '#dc2626'),
                         ('ok', '#16a34a'), ('muted', C['muted'])):
            self.log.tag_configure(tag, foreground=col)
        self.log.configure(state='disabled')
        bar = tk.Frame(top, bg=C['bg'], padx=12, pady=10)
        bar.pack(fill='x')
        d = tk.Label(bar, text='Disconnect', bg='#dc2626', fg='#ffffff',
                     padx=12, pady=4, cursor='hand2')
        d.pack(side='right')
        d.bind('<ButtonRelease-1>', lambda e: self.disconnect())
        hoverable(d, '#dc2626', '#b91c1c')
        tk.Label(bar, text='While connected it may read and change every '
                 'device.', bg=C['bg'], fg=C['muted'],
                 font=FONT_SMALL).pack(side='left')
        self.write('Connected. Choose an action.', 'muted')

    def write(self, text, tag=None):
        self.log.configure(state='normal')
        self.log.insert('end', time.strftime('%H:%M:%S  ') + text + '\n', tag)
        self.log.see('end')
        self.log.configure(state='disabled')

    def invoke(self, f, b):
        if self.status.cget('text').endswith('disconnected'):
            return
        self.busy.setdefault(f['name'], []).append(b)
        b.configure(text='  %s  …' % f['label'])
        self.write('▶ %s' % f['label'], 'muted')
        self.win.send(('addon_invoke', self.aid, f['name']))

    def event(self, item):
        text = item.get('text') or ''
        if item.get('done'):
            for name, bs in list(self.busy.items()):
                if bs:
                    b = bs.pop(0)
                    b.configure(text='  ' + b._fn['label'])
                    break
            self.write(('✔ ' if item.get('ok') else '✖ ') +
                       (text or 'done'), 'ok' if item.get('ok') else 'error')
        elif text:
            lvl = item.get('level')
            self.write(text, lvl if lvl in ('warn', 'error') else None)

    def closed(self, reason):
        self.status.configure(text='● disconnected', fg=C['muted'])
        self.write('Disconnected: %s' % reason, 'warn')

    def disconnect(self):
        if not self.status.cget('text').endswith('disconnected'):
            self.win.send(('addon_close', self.aid))
            self.closed('closed here')
        try:
            self.top.destroy()
        except Exception:
            pass


class _Hint(object):
    """Hover help for a widget (shows after a short delay)."""

    def __init__(self, widget, text, delay=550):
        self.w, self.text, self.delay = widget, text, delay
        self.tip, self.job = None, None
        widget.bind('<Enter>', self.enter, add='+')
        widget.bind('<Leave>', self.leave, add='+')
        widget.bind('<ButtonPress>', self.leave, add='+')

    def enter(self, e=None):
        self.leave()
        self.job = self.w.after(self.delay, self.show)

    def leave(self, e=None):
        if self.job is not None:
            try:
                self.w.after_cancel(self.job)
            except Exception:
                pass
            self.job = None
        if self.tip is not None:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None

    def show(self):
        self.job = None
        try:
            import tkinter
            top = self.tip = tkinter.Toplevel(self.w)
            top.wm_overrideredirect(True)
            tkinter.Label(top, text=self.text, bg=C['tip_bg'], fg=C['tip_fg'],
                          padx=10, pady=6, justify='left', wraplength=340,
                          font=FONT).pack()
            x = self.w.winfo_rootx() + 4
            y = self.w.winfo_rooty() + self.w.winfo_height() + 4
            top.wm_geometry('+%d+%d' % (x, y))
            fade_in(top, 120)
        except Exception:
            self.tip = None


class _Palette(object):
    """Command palette (Ctrl+K): type a few letters, Enter runs the action.
    Every ribbon button and option is in it, so the whole program can be
    used from the keyboard."""

    def __init__(self, root, actions, title='Command palette', intents=None):
        """intents(text) -> [(label, fn)]: what the typed words ask for
        ("add 3 stations", "connect sta1 to ap2"), listed first."""
        import tkinter as tk
        self.actions, self.intents = actions, intents
        top = self.top = tk.Toplevel(root)
        top.title(title)
        top.configure(bg=C['surface'], highlightthickness=1,
                      highlightbackground=C['border'])
        top.transient(root)
        w = 600
        x = root.winfo_rootx() + max((root.winfo_width() - w) // 2, 0)
        y = root.winfo_rooty() + 60
        top.geometry('%dx400+%d+%d' % (w, x, y))
        self.v = tk.StringVar()
        ent = self.ent = tk.Entry(top, textvariable=self.v, relief='flat',
                                  bg=C['surface2'], fg=C['text'],
                                  insertbackground=C['text'],
                                  highlightthickness=1,
                                  highlightbackground=C['border'],
                                  highlightcolor=C['focus'],
                                  font=(FONT[0], 12))
        ent.pack(fill='x', padx=10, pady=(10, 4), ipady=5)
        self.hint = tk.Label(top, text='Search a command, or just say what '
                             'you want: "add 3 stations", "connect sta1 to '
                             'ap2", "dark mode"', bg=C['surface'],
                             fg=C['muted'], font=FONT_SMALL, anchor='w')
        self.hint.pack(fill='x', padx=12)
        self.lb = tk.Listbox(top, relief='flat', bg=C['surface'],
                             fg=C['text'], selectbackground=C['accent'],
                             selectforeground='#ffffff', highlightthickness=0,
                             activestyle='none', bd=0, font=(FONT[0], 10))
        self.lb.pack(fill='both', expand=True, padx=10, pady=(4, 0))
        tk.Label(top, text='Type to search    Up / Down: choose    Enter: run'
                 '    Esc: close', bg=C['surface'], fg=C['muted'],
                 font=FONT_SMALL).pack(pady=4)
        fade_in(top, 140)
        self.v.trace_add('write', lambda *a: self.fill())
        for w_ in (ent, self.lb):
            w_.bind('<Return>', self.run)
            w_.bind('<KP_Enter>', self.run)
            w_.bind('<Escape>', lambda e: top.destroy())
        ent.bind('<Down>', lambda e: self.move(1))
        ent.bind('<Up>', lambda e: self.move(-1))
        self.lb.bind('<Double-Button-1>', self.run)
        self.fill()
        ent.focus_set()

    def fill(self):
        words = self.v.get().lower().split()
        res = []
        for label, fn in self.actions:
            low = label.lower()
            if all(wd in low for wd in words):
                name = low.split(': ', 1)[-1]
                res.append((0 if words and name.startswith(words[0]) else 1,
                            label, fn))
        res.sort(key=lambda r: (r[0], r[1].lower()))
        smart = []
        if self.intents and words:
            try:
                smart = list(self.intents(self.v.get()))
            except Exception:
                smart = []
        self.shown = [('Do: ' + l, f) for l, f in smart] + \
            [(l, f) for _, l, f in res]
        self.lb.delete(0, 'end')
        for i, (l, _) in enumerate(self.shown):
            self.lb.insert('end', '  ' + l)
            if i < len(smart):
                self.lb.itemconfig(i, fg=C['accent'])
        if self.shown:
            self.lb.selection_set(0)

    def move(self, d):
        if not self.shown:
            return 'break'
        cur = self.lb.curselection()
        i = (cur[0] if cur else 0) + d
        i = max(0, min(len(self.shown) - 1, i))
        self.lb.selection_clear(0, 'end')
        self.lb.selection_set(i)
        self.lb.see(i)
        return 'break'

    def run(self, e=None):
        cur = self.lb.curselection()
        if not self.shown:
            return
        fn = self.shown[cur[0] if cur else 0][1]
        root = self.top.master
        self.top.destroy()
        root.after(20, fn)


def show_help(root, title, sections):
    """Readable controls / shortcuts window. sections: [(heading,
    [(keys, what)])]."""
    import tkinter as tk
    top = tk.Toplevel(root)
    top.title(title)
    top.configure(bg=C['bar'])
    top.transient(root)
    top.geometry('720x560')
    txt = tk.Text(top, bg=C['bg'], fg=C['text'], relief='flat', wrap='word',
                  padx=18, pady=12, highlightthickness=0,
                  font=('TkDefaultFont', 10), spacing1=2, spacing3=2)
    sb = tk.Scrollbar(top, command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    bar = tk.Frame(top, bg=C['bar'])
    bar.pack(side='bottom', fill='x')
    tk.Button(bar, text='Close', relief='flat', bg=C['ap'], fg='white',
              activebackground=C['ap_ring'], command=top.destroy, padx=14
              ).pack(side='right', padx=10, pady=8)
    sb.pack(side='right', fill='y')
    txt.pack(fill='both', expand=True)
    txt.tag_configure('h', font=('TkDefaultFont', 12, 'bold'),
                      foreground=C['ap'], spacing1=12, spacing3=4)
    txt.tag_configure('k', font=('TkFixedFont', 10, 'bold'), lmargin1=8)
    txt.tag_configure('d', lmargin1=8, lmargin2=230)
    for head, rows in sections:
        txt.insert('end', head + '\n', 'h')
        for keys, what in rows:
            txt.insert('end', '%-30s' % keys, 'k')
            txt.insert('end', what + '\n', 'd')
    txt.config(state='disabled')
    top.bind('<Escape>', lambda e: top.destroy())
    return top


NAV_HELP = [
    ('Mouse', [
        ('drag empty space', 'rotate the view'),
        ('right-drag / middle-drag', 'pan'),
        ('Shift + drag empty space', 'pan (no right button needed)'),
        ('wheel', 'zoom toward the pointer'),
        ('right-click', 'context menu (device or empty space)'),
        ('double-click empty space', 'fit everything')]),
    ('Touchpad  (Settings tab > Navigation: Touchpad)', [
        ('two-finger scroll', 'pan (both directions)'),
        ('Ctrl + scroll / pinch', 'zoom'),
        ('Shift + scroll', 'rotate'),
        ('Alt + scroll', 'tilt'),
        ('one-finger drag', 'rotate'),
        ('two-finger tap', 'context menu'),
        ('hold (touchpad mode)', 'context menu too')]),
    ('Keyboard (camera)', [
        ('arrow keys', 'pan'),
        ('Shift + arrows', 'rotate (left / right), tilt (up / down)'),
        ('+ / -   Page Up / Down', 'zoom'),
        ('Home', 'fit everything'),
        ('T / 3 / F', 'top view / 3D view / fit'),
        ('Menu key / Shift+F10', 'context menu of the selection'),
        ('Ctrl+K', 'command palette: search and run any action'),
        ('F1', 'this help')]),
    ('On-screen buttons (bottom right)', [
        ('arrows / square', 'pan / fit'),
        ('+ / -', 'zoom'),
        ('curved arrows', 'rotate'),
        ('up / down on a line', 'tilt'),
        ('hold a button', 'repeat')]),
]


# ==========================================================================
# GPU (OpenGL) view 
# ==========================================================================
# GPU (OpenGL) 3D view for the editor and the simulator viewer.
#
# Optional: needs PyOpenGL and pyopengltk (install_deps.sh installs them; on
# Linux the GPU is reached through GLX, Mesa or the vendor driver, also under
# XWayland). Without them, or without a working GL context, the apps keep the
# Tk canvas and say why.
#
# The GPU view is a window that shows the same scene as the main view, from
# the same camera: devices, links, walls (3D boxes), radio ranges and
# heatmaps. The camera math is the canvas projection (project()) written as
# one 4x4 matrix, so both views always match; dragging in the GPU view moves
# the shared camera. While it is open the simulator can pause its own canvas
# drawing (Settings > Window & GPU) to save CPU.


FPS = 30


# ============================================================ pure math ===
def view_matrix(cam, w, h):
    """Row-major 4x4 matrix M with M * (x, y, z, 1) = (sx, sy, -depth*scale,
    1): the same mapping as Editor.project() / _Window.project() for a
    w x h view. cam: yaw, pitch, scale, pan, target."""
    cy, sy = math.cos(cam['yaw']), math.sin(cam['yaw'])
    cp, sp = math.cos(cam['pitch']), math.sin(cam['pitch'])
    s = cam['scale']
    tx, ty, tz = cam['target']
    ox, oy = w / 2 + cam['pan'][0], h / 2 + cam['pan'][1]
    # x1 = cy dx - sy dy ; y1 = sy dx + cy dy
    # sx = ox + s x1 ; sy = oy - s (cp y1 + sp dz) ; z = -s (sp y1 - cp dz)
    r0 = [s * cy, -s * sy, 0.0]
    r1 = [-s * cp * sy, -s * cp * cy, -s * sp]
    r2 = [-s * sp * sy, -s * sp * cy, s * cp]
    rows = []
    for r, off in ((r0, ox), (r1, oy), (r2, 0.0)):
        rows.append(r + [off - (r[0] * tx + r[1] * ty + r[2] * tz)])
    rows.append([0.0, 0.0, 0.0, 1.0])
    return rows


def apply(m, p):
    return tuple(sum(m[i][j] * v for j, v in enumerate((p[0], p[1], p[2],
                                                        1.0)))
                 for i in range(3))


def column_major(m):
    return [m[r][c] for c in range(4) for r in range(4)]


def rgb(c, a=1.0):
    return (int(c[1:3], 16) / 255.0, int(c[3:5], 16) / 255.0,
            int(c[5:7], 16) / 255.0, a)


def circle(x, y, z, r, n=64):
    return [(x + r * math.cos(2 * math.pi * i / n),
             y + r * math.sin(2 * math.pi * i / n), z) for i in range(n)]


# ======================================================== scene builders ===
def editor_scene(ed):
    """Scene of the editor (custom_edit.Editor)."""
    nodes, ranges, links, walls = [], [], [], []
    for n in ed.nodes.values():
        p = tuple(n['xyz'])
        nodes.append((p, C.get(n['kind'], C['ap']), n['kind']))
        r = ed.rng(n)
        if r > 0 and ed.v_ranges.get():
            ranges.append((p, r, C['ap'] if n['kind'] == 'ap'
                           else C.get(n['kind'], C['sta'])))
    for l in ed.links.values():
        a, b = ed.nodes.get(l['a']), ed.nodes.get(l['b'])
        if a and b:
            links.append((tuple(a['xyz']), tuple(b['xyz']),
                          C['rf'] if l['kind'] == 'wifi' else C['wired']))
    for w in ed.walls.values():
        walls.append((wall_corners(w), float(w.get('z') or 0),
                      float(w.get('height') or 0), w.get('color') or
                      C['wall']))
    return {'nodes': nodes, 'ranges': ranges, 'links': links,
            'walls': walls, 'heat': []}


def viewer_scene(win):
    """Scene of the simulator viewer (custom_gui._Window)."""
    pos = win.positions()
    nodes, ranges, links, walls, heat = [], [], [], [], []
    for n in win.data.get('nodes') or []:
        p = pos.get(n['name'])
        if p is None:
            continue
        nodes.append((tuple(p), C.get(n['kind'], C['ap']), n['kind']))
        if n.get('range', 0) > 0 and win.v_ranges.get():
            ranges.append((tuple(p), n['range'], C['ap'] if n['kind'] == 'ap'
                           else C.get(n['kind'], C['sta'])))
    for l in win.data.get('links') or []:
        a, b = pos.get(l[0]), pos.get(l[1])
        if a and b:
            kind = l[2] if len(l) > 2 else 'wired'
            links.append((tuple(a), tuple(b),
                          C['rf'] if kind in ('wifi', 'auto') else
                          C['peer'] if kind in ('adhoc', 'mesh') else
                          C['control'] if kind == 'control' else
                          C['wired']))
    if win.v_walls.get():
        for w in win.walls():
            walls.append((wall_corners(w), float(w.get('z') or 0),
                          float(w.get('height') or 0),
                          w.get('color') or C['wall']))
    for h in win.data.get('heatmaps') or []:
        for p in h.get('points') or []:
            heat.append(((p['x'], p['y'], p.get('z', 0.0)),
                         float(p.get('radius') or 3) * 0.6,
                         p.get('color') or '#888888'))
    return {'nodes': nodes, 'ranges': ranges, 'links': links,
            'walls': walls, 'heat': heat}


# ===================================================================== GL ===
def available():
    """(True, '') or (False, why)."""
    try:
        import OpenGL.GL  # noqa: F401
    except Exception as e:
        return False, 'PyOpenGL is not installed (%s)' % e
    try:
        from pyopengltk import OpenGLFrame  # noqa: F401
    except Exception as e:
        return False, 'pyopengltk is not installed (%s)' % e
    return True, ''


def _frame_class():
    from OpenGL import GL
    from pyopengltk import OpenGLFrame

    class SceneFrame(OpenGLFrame):
        def __init__(self, master, win, scene_fn, **kw):
            OpenGLFrame.__init__(self, master, **kw)
            self.win, self.scene_fn = win, scene_fn
            self.frames, self.ms = 0, 0.0

        def initgl(self):
            GL.glClearColor(*rgb(C['bg']))
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDepthFunc(GL.GL_LEQUAL)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glEnable(GL.GL_LINE_SMOOTH)
            GL.glHint(GL.GL_LINE_SMOOTH_HINT, GL.GL_NICEST)

        def redraw(self):
            t0 = time.time()
            w, h = max(self.winfo_width(), 1), max(self.winfo_height(), 1)
            win = self.win
            cam = {'yaw': win.yaw, 'pitch': win.pitch, 'scale': win.scale,
                   'pan': list(win.pan), 'target': tuple(win.target)}
            GL.glViewport(0, 0, w, h)
            GL.glClearColor(*rgb(C['bg']))
            GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
            GL.glMatrixMode(GL.GL_PROJECTION)
            GL.glLoadIdentity()
            depth = 1e6
            GL.glOrtho(0, w, h, 0, -depth, depth)
            GL.glMatrixMode(GL.GL_MODELVIEW)
            GL.glLoadMatrixf(column_major(view_matrix(cam, w, h)))
            sc = self.scene_fn(win)
            px = 1.0 / max(cam['scale'], 1e-6)       # one pixel in metres
            self.grid(sc, px)
            GL.glDepthMask(GL.GL_FALSE)              # translucent layers
            for p, r, col in sc['heat']:
                GL.glColor4f(*rgb(col, 0.45))
                GL.glBegin(GL.GL_TRIANGLE_FAN)
                GL.glVertex3f(*p)
                for q in circle(p[0], p[1], p[2], r, 24) + [
                        (p[0] + r, p[1], p[2])]:
                    GL.glVertex3f(*q)
                GL.glEnd()
            for (corners, z0, hgt, col) in sc['walls']:
                GL.glColor4f(*rgb(col, 0.35 if hgt > 0 else 0.8))
                top = z0 + (hgt if hgt > 0 else 0.02)
                GL.glBegin(GL.GL_QUADS)
                for i in range(4):
                    a, b = corners[i], corners[(i + 1) % 4]
                    for (x, y, z) in ((a[0], a[1], z0), (b[0], b[1], z0),
                                      (b[0], b[1], top), (a[0], a[1], top)):
                        GL.glVertex3f(x, y, z)
                for (x, y) in corners:
                    GL.glVertex3f(x, y, top)
                GL.glEnd()
            GL.glDepthMask(GL.GL_TRUE)
            GL.glLineWidth(1.5)
            for p, r, col in sc['ranges']:
                GL.glColor4f(*rgb(col, 0.9))
                GL.glBegin(GL.GL_LINE_LOOP)
                for q in circle(p[0], p[1], p[2], r):
                    GL.glVertex3f(*q)
                GL.glEnd()
            GL.glLineWidth(2.0)
            GL.glBegin(GL.GL_LINES)
            for a, b, col in sc['links']:
                GL.glColor4f(*rgb(col))
                GL.glVertex3f(*a)
                GL.glVertex3f(*b)
            GL.glEnd()
            GL.glDisable(GL.GL_DEPTH_TEST)           # devices always on top
            for p, col, kind in sc['nodes']:
                s = 9 * px if kind in ('ap', 'switch', 'ctrl') else 7 * px
                GL.glColor4f(*rgb(col))
                self.billboard(p, s, cam)
            GL.glEnable(GL.GL_DEPTH_TEST)
            self.frames += 1
            self.ms = (time.time() - t0) * 1000

        def billboard(self, p, s, cam):
            """A screen-facing square of half-size s (metres) at p."""
            cy, sy = math.cos(cam['yaw']), math.sin(cam['yaw'])
            cp, sp = math.cos(cam['pitch']), math.sin(cam['pitch'])
            right = (cy * s, -sy * s, 0.0)               # screen x
            up = (sy * cp * s, cy * cp * s, sp * s)      # screen up
            GL.glBegin(GL.GL_QUADS)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                GL.glVertex3f(p[0] + a * right[0] + b * up[0],
                              p[1] + a * right[1] + b * up[1],
                              p[2] + a * right[2] + b * up[2])
            GL.glEnd()

        def grid(self, sc, px):
            pts = [n[0] for n in sc['nodes']] or [(0.0, 0.0, 0.0)]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            pad = 20.0
            lo_x, hi_x = min(xs) - pad, max(xs) + pad
            lo_y, hi_y = min(ys) - pad, max(ys) + pad
            step = 5.0 if (hi_x - lo_x) < 200 else 20.0
            GL.glLineWidth(1.0)
            GL.glColor4f(*rgb(C['grid']))
            GL.glBegin(GL.GL_LINES)
            x = math.floor(lo_x / step) * step
            while x <= hi_x:
                GL.glVertex3f(x, lo_y, 0)
                GL.glVertex3f(x, hi_y, 0)
                x += step
            y = math.floor(lo_y / step) * step
            while y <= hi_y:
                GL.glVertex3f(lo_x, y, 0)
                GL.glVertex3f(hi_x, y, 0)
                y += step
            GL.glEnd()
    return SceneFrame


class Preview(object):
    """The GPU view window."""

    def __init__(self, root, win, app):
        import tkinter as tk
        ok, why = available()
        if not ok:
            raise RuntimeError(why)
        self.win = win
        self.top = tk.Toplevel(root)
        self.top.title('GPU view (OpenGL)')
        self.top.geometry('900x620')
        self.top.configure(bg=C['bar'])
        scene = editor_scene if app == 'editor' else viewer_scene
        self.frame = _frame_class()(self.top, win, scene, width=900,
                                    height=600)
        self.frame.pack(fill='both', expand=True)
        self.info = tk.Label(self.top, bg=C['bar'], fg=C['muted'],
                             anchor='w', padx=8)
        self.info.pack(fill='x', side='bottom')
        f = self.frame
        f.bind('<ButtonPress-1>', self._press)
        f.bind('<B1-Motion>', lambda e: self._drag(e, 'rot'))
        f.bind('<ButtonPress-3>', self._press)
        f.bind('<B3-Motion>', lambda e: self._drag(e, 'pan'))
        f.bind('<MouseWheel>', self._wheel)
        f.bind('<Button-4>', lambda e: self._zoom(1.15))
        f.bind('<Button-5>', lambda e: self._zoom(1 / 1.15))
        self.top.protocol('WM_DELETE_WINDOW', self.close)
        self.alive, self.last = True, None
        self.top.after(200, self.tick)

    def _press(self, e):
        self.prev = (e.x, e.y)

    def _drag(self, e, mode):
        dx, dy = e.x - self.prev[0], e.y - self.prev[1]
        self.prev = (e.x, e.y)
        if mode == 'rot':
            cam_rotate(self.win, -dx * 0.01, dy * 0.01)
        else:
            cam_pan(self.win, dx, dy)
        self.win.user_view = True

    def _wheel(self, e):
        self._zoom(1.15 if e.delta > 0 else 1 / 1.15)

    def _zoom(self, k):
        cam_zoom(self.win, k)

    def tick(self):
        if not self.alive:
            return
        try:
            self.frame.tkExpose(None)            # draws one frame
            self.info.configure(text='GPU view  ·  %.1f ms / frame  ·  drag: '
                                'rotate   right-drag: pan   wheel: zoom'
                                % self.frame.ms)
        except Exception as e:
            self.info.configure(text='GPU view stopped: %s' % e)
            return
        self.top.after(int(1000 / FPS), self.tick)

    def close(self):
        self.alive = False
        try:
            self.top.destroy()
        except Exception:
            pass
        cb = getattr(self.win, 'on_gl_closed', None)
        if cb:
            cb()


def open_preview(root, win, app):
    return Preview(root, win, app)


# ==========================================================================
# viewer tools and add-ons 
# ==========================================================================
# Tools and add-ons that run inside the simulation (viewer: Tools tab).
#
# Built-in tools (what the old experiment scripts did, on any topology):
#   measure    one row per station: association, RSSI, ping, TCP throughput,
#              position -> data/results/measurements-<time>.csv (the columns
#              src/ai/main.py and src/ai/planner.py read)
#   walls      signal of every connected station with the walls as they are
#              and with every wall at 0 dB: what the walls cost
#   roaming    walks a station from its AP towards another one and back,
#              times each hand-off
#
# Add-ons: your own scripts in src/top/addons/*.py (the folder is yours; Git
# keeps only its .gitkeep). An add-on is a module with:
#
#     NAME = 'Smart channels'                  # shown in the Tools tab
#     DESCRIPTION = 'Moves busy APs to free channels.'
#     EVERY_S = 10                             # optional: run again every 10 s
#                                              # until stopped (an agent)
#     def run(sim, log):                       # sim: the simulator API
#         for ap in sim.devices()['aps']:      #      (contracts/simapi.py)
#             log(ap, sim.get_measures(ap, ['channel']))
#
# sim is the same object outside programs get from simapi.client.connect(),
# so an add-on can later run as a separate program unchanged. "New add-on"
# in the Tools tab writes this template.

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.dirname(HERE)
ADDONS_DIR = os.path.join(TOP, 'addons')
RESULTS_DIR = os.path.join(TOP, 'data', 'results')

COLUMNS = ('run_id', 'timestamp_utc', 'station', 'x', 'y', 'z', 'status',
           'ap', 'bssid', 'channel', 'reported_rssi_dbm', 'modeled_rssi_dbm',
           'requested_clients', 'traffic_clients', 'tcp_streams_per_client',
           'tcp_mbps', 'ping_avg_ms', 'ping_loss_pct', 'error')

TEMPLATE = '''"""{name}: an add-on for the Wi-Fi simulator (Tools tab).

sim is the simulator API (src/top/libs/contracts/simapi.py): devices(),
get_measures(), set_position(), set_channel(), set_band(), force_connect(),
ban_ip(), create_routine(), heatmap_load()... log() prints in the viewer.
"""
NAME = {name!r}
DESCRIPTION = 'What it does, in one line.'
EVERY_S = 0          # > 0: run again every EVERY_S seconds until stopped


def run(sim, log):
    for station in sim.devices()['stations']:
        m = sim.get_measures(station, ['rssi', 'association'])
        values = dict((x['kind'], x['values']) for x in m)
        log('%s: %s dBm on %s' % (station, values['rssi'].get('dbm'),
                                  values['association'].get('ap')))
'''


def _values(measures):
    return dict((m['kind'], m['values']) for m in measures)


def _modeled_rssi(sim, station, ap):
    """Log-distance + walls estimate (same model as the editor)."""
    try:
        a, b = sim.get_position(station), sim.get_position(ap)
        st = sim.get_stats(ap)
        rng = float(next((w.get('range') for w in st.get('wireless') or []
                          if w.get('range')), 0) or 0)
    except Exception:
        return None
    if not a or not b or rng <= 0:
        return None
    pa, pb = (a['x'], a['y'], a['z']), (b['x'], b['y'], b['z'])
    d = max(math.dist(pa, pb), 0.1)
    loss = wall_loss(active_walls(), pa, pb)[0]
    return round(-91.0 + 30.0 * math.log10(rng / d) - loss, 2)


# ================================================================ tools ===
def measure(sim, log, throughput=True):
    """One CSV row per station (association, RSSI, ping, TCP)."""
    stations = sim.devices().get('stations') or []
    run_id = time.strftime('%Y%m%d-%H%M%S')
    rows = []
    for st in stations:
        row = dict.fromkeys(COLUMNS, '')
        row.update(run_id=run_id, station=st,
                   timestamp_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                               time.gmtime()),
                   requested_clients=len(stations),
                   traffic_clients=len(stations), tcp_streams_per_client=1)
        try:
            kinds = ['association', 'rssi', 'position', 'ping']
            if throughput:
                kinds.append('throughput')
            v = _values(sim.get_measures(st, kinds, count=3))
            pos = v.get('position') or {}
            row.update(x=pos.get('x'), y=pos.get('y'), z=pos.get('z'))
            ap = (v.get('association') or {}).get('ap')
            row['status'] = 'ok' if ap else 'disconnected'
            row['ap'] = ap or ''
            row['bssid'] = (v.get('association') or {}).get('bssid', '')
            row['reported_rssi_dbm'] = (v.get('rssi') or {}).get('dbm', '')
            row['channel'] = ''
            if ap:
                ch = _values(sim.get_measures(ap, ['channel'])).get(
                    'channel') or {}
                row['channel'] = ch.get('channel', '')
                row['modeled_rssi_dbm'] = _modeled_rssi(sim, st, ap)
            if row['modeled_rssi_dbm'] in ('', None):
                row['modeled_rssi_dbm'] = row['reported_rssi_dbm']
            ping = v.get('ping') or {}
            row['ping_avg_ms'] = ping.get('avg_ms', '')
            sent = ping.get('sent') or 0
            row['ping_loss_pct'] = round(100.0 * (sent - (ping.get(
                'received') or 0)) / sent, 1) if sent else ''
            row['tcp_mbps'] = (v.get('throughput') or {}).get('tcp_mbps',
                                                              0 if not ap
                                                              else '')
        except Exception as e:
            row['status'], row['error'] = 'error', str(e)[:200]
        rows.append(row)
        log('%-8s %-12s %s dBm  ping %s ms  %s Mbit/s' % (
            st, row['ap'] or '(none)', row['reported_rssi_dbm'],
            row['ping_avg_ms'], row['tcp_mbps']))
    os.makedirs(RESULTS_DIR, exist_ok=True)
    path = os.path.join(RESULTS_DIR, 'measurements-%s.csv' % run_id)
    with open(path, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    log('Saved %d rows to %s (train with: python3 src/ai/main.py %s)'
        % (len(rows), path, os.path.relpath(path, os.path.dirname(TOP))))
    return path


def walls(sim, log, settle_s=1.5):
    """Signal per station with the walls, then with every wall at 0 dB."""
    import copy
    current = copy.deepcopy(active_walls())
    if not current:
        return log('This topology has no walls.')

    def snapshot():
        out = {}
        for st in sim.devices().get('stations') or []:
            v = _values(sim.get_measures(st, ['rssi', 'association']))
            out[st] = ((v.get('association') or {}).get('ap'),
                       (v.get('rssi') or {}).get('dbm'))
        return out
    with_walls = snapshot()
    try:
        free = copy.deepcopy(current)
        for w in free:
            w['loss'], w['material'] = 0.0, 'custom'
        apply_walls(free)
        sim.refresh_network()
        time.sleep(settle_s)
        without = snapshot()
    finally:
        apply_walls(current)
        sim.refresh_network()
    log('%-8s %-10s %10s %10s %8s' % ('station', 'AP', 'walls', 'no walls',
                                      'cost'))
    for st, (ap, rssi) in sorted(with_walls.items()):
        ap0, rssi0 = without.get(st, (None, None))
        cost = (round(rssi0 - rssi, 1) if isinstance(rssi, (int, float)) and
                isinstance(rssi0, (int, float)) else '')
        log('%-8s %-10s %10s %10s %8s' % (st, ap or '-', rssi, rssi0,
                                          '%s dB' % cost if cost != '' else
                                          '-'))
    return with_walls, without


def roaming(sim, log, station=None, target_ap=None, steps=20, dwell_s=0.5,
            laps=2):
    """Walk a station towards another AP and back; time each hand-off."""
    dev = sim.devices()
    station = station or (dev.get('stations') or [None])[0]
    if not station:
        return log('No station to walk.')
    start = sim.get_position(station)
    first = _values(sim.get_measures(station, ['association'])).get(
        'association') or {}
    home = first.get('ap')
    aps = [a for a in dev.get('aps') or [] if a != home]
    if not home or not aps:
        return log('%s needs an AP now and another AP to roam to.' % station)
    target_ap = target_ap if target_ap in aps else min(
        aps, key=lambda a: math.dist(*[(p['x'], p['y']) for p in (
            sim.get_position(home), sim.get_position(a))]))
    a, b = sim.get_position(home), sim.get_position(target_ap)
    sim.take_control(station)
    results = []
    try:
        for lap in range(laps):
            for src, dst, want in ((a, b, target_ap), (b, a, home)):
                t_cross, done = None, None
                for i in range(steps + 1):
                    f = i / float(steps)
                    sim.set_position(station, src['x'] + (dst['x'] - src['x'])
                                     * f, src['y'] + (dst['y'] - src['y']) * f,
                                     start['z'])
                    if f >= 0.5 and t_cross is None:
                        t_cross = time.time()
                    time.sleep(dwell_s)
                    now = (_values(sim.get_measures(
                        station, ['association'])).get('association') or
                        {}).get('ap')
                    if now == want and t_cross is not None:
                        done = time.time() - t_cross
                        break
                results.append(done)
                log('lap %d -> %s: %s' % (lap + 1, want,
                                          '%.2f s after the midpoint' % done
                                          if done is not None else
                                          'no hand-off'))
    finally:
        sim.set_position(station, start['x'], start['y'], start['z'])
        sim.release_control(station)
    ok = [r for r in results if r is not None]
    log('%d / %d hand-offs, mean %s' % (
        len(ok), len(results), '%.2f s' % (sum(ok) / len(ok)) if ok else '-'))
    return results


BUILTIN = {
    'measure': ('Measure all stations (CSV)', measure),
    'walls': ('What the walls cost (signal with / without)', walls),
    'roaming': ('Roaming benchmark (selected or first station)', roaming),
}


# =============================================================== add-ons ===
def addon_files(folder=ADDONS_DIR):
    try:
        return sorted(f for f in os.listdir(folder)
                      if f.endswith('.py') and not f.startswith('_'))
    except OSError:
        return []


def load_addon(path):
    name = 'wim_addon_' + os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not callable(getattr(mod, 'run', None)):
        raise ValueError('%s has no run(sim, log)' % os.path.basename(path))
    return mod


def list_tools(folder=ADDONS_DIR):
    """[(key, label, description)] for the viewer."""
    out = [(k, v[0], (v[1].__doc__ or '').strip().splitlines()[0])
           for k, v in BUILTIN.items()]
    for f in addon_files(folder):
        try:
            mod = load_addon(os.path.join(folder, f))
            out.append(('addon:' + f, getattr(mod, 'NAME', f[:-3]),
                        getattr(mod, 'DESCRIPTION', '')))
        except Exception as e:
            out.append(('addon:' + f, f[:-3] + ' (broken)', str(e)[:120]))
    return out


def new_addon(name, folder=ADDONS_DIR):
    """Write the template as addons/<name>.py (never overwrites)."""
    safe = ''.join(c if c.isalnum() else '_' for c in name.lower()).strip(
        '_') or 'my_addon'
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, safe + '.py')
    i = 2
    while os.path.exists(path):
        path = os.path.join(folder, '%s_%d.py' % (safe, i))
        i += 1
    with open(path, 'w') as fh:
        fh.write(TEMPLATE.format(name=name))
    return path


class Runner(object):
    """Runs tools / add-ons in threads; agents (EVERY_S > 0) repeat until
    stopped. log(key, text) receives every output line."""

    def __init__(self, sim, log, folder=ADDONS_DIR):
        self.sim, self.log, self.folder = sim, log, folder
        self.running = {}                 # key -> threading.Event (stop)

    def run(self, key, **args):
        if key in self.running:
            return self.log(key, 'already running (Stop it first)')
        stop = threading.Event()
        self.running[key] = stop
        t = threading.Thread(target=self._work, args=(key, stop, args),
                             name='tool-' + key, daemon=True)
        t.start()
        return t

    def stop(self, key=None):
        for k in ([key] if key else list(self.running)):
            ev = self.running.get(k)
            if ev is not None:
                ev.set()

    def _work(self, key, stop, args):
        say = lambda *a: self.log(key, ' '.join(str(x) for x in a))  # noqa
        try:
            if key.startswith('addon:'):
                mod = load_addon(os.path.join(self.folder, key[6:]))
                every = float(getattr(mod, 'EVERY_S', 0) or 0)
                while True:
                    mod.run(self.sim, say)
                    if every <= 0 or stop.wait(every):
                        break
            else:
                BUILTIN[key][1](self.sim, say, **args)
            say('done.')
        except Exception as e:
            say('failed: %s' % e)
            self.log(key, traceback.format_exc(limit=3))
        finally:
            self.running.pop(key, None)


# ==========================================================================
# simulator viewer 
# ==========================================================================
#!/usr/bin/env python3
# custom_gui.py  -  interactive 3D viewer for Mininet-WiFi  (version 4)
#
# No matplotlib. Pure Tkinter (Ubuntu: python3-tk, Arch: tk).
# Pictures need Pillow (Ubuntu: python3-pil python3-pil.imagetk, Arch: python-pillow).
#
# What you get
#   - 3D view you can rotate, pan and zoom, plus a flat top view
#   - Word-like ribbon (View / Show / Packets / Tools), collapsible
#     (button on the right, double-click a tab, or Ctrl+F1), dark mode
#   - Drag any device to move it, and Mininet-WiFi moves it too (Shift +
#     drag: height). Devices can never be dragged inside a wall
#   - Every device of the editor: access points, stations, cars, hosts,
#     switches, controllers; AP badges with the number of connected devices
#   - Wireless connections as animated radio waves (colour = RSSI simulated
#     by Mininet-WiFi), ad-hoc / mesh groups, cables, control links
#   - Live packets: dots travel along the links at the rate the interfaces
#     really send (read from /proc, no shell commands), with speed
#     (real time ... 0.05x, paused) and multiplier settings
#   - Walls and pictures from a custom_edit.py file (camera modes, picture
#     adjustments). Locked walls / pictures are fixed; unlocked ones can be
#     dragged (moving a wall updates the simulated wall losses)
#   - Tooltips: basic or advanced (everything the editor shows: radio,
#     addressing, walls on the path, traffic...), and wall tooltips with
#     the connections that cross each wall
#   - Devices list in a git-graph style: go to a device, see its details,
#     change the AP of a station, open its terminal (xterm)
#   - Live config (Tools tab / devices list): change range, tx power,
#     antenna, channel, mode, IP, position and tc (bandwidth, delay, jitter,
#     loss) of a running device, for testing - nothing is saved
#   - CLI terminal (Tools tab, C): a Mininet CLI inside the viewer; commands
#     run in the Mininet process and their output is shown in the window
#   - Show / hide the links (Show tab); options are kept in
#     profile/gui.ini next to this file; the camera starts where the editor
#     left it (topology 'view'), View > Save view writes it back to the file
#
# Bridge with custom_edit.py
#   The editor saves a JSON file (normalized or custom format). Devices are
#   created in YOUR script (net.addStation(...) etc.); the viewer only takes
#   the non-device elements from the file:
#
#       gui = WifiGUI(net)
#       gui.load_json('topo.json')      # walls + pictures (+ wall losses)
#       ...
#       net.build()
#       gui.start()
#
#   load_json(path, apply_walls=True, fill_positions=True)
#       apply_walls     make Mininet-WiFi subtract the walls' dB loss from
#                       its RSSI (works without wmediumd and with wmediumd
#                       SNR mode; wmediumd interference mode ignores walls).
#                       Call load_json BEFORE net.build() for this to count
#                       from the first association.
#       fill_positions  devices of the file that have no position in your
#                       net (controllers, usually) are drawn where the
#                       editor placed them
#   It also compares the device names of the file with your net and lists
#   the differences in the status bar.
#   load_layout(dict) does the same from data already in memory
#   ({'walls': [...], 'pictures': [...]}), used by scripts the editor exports.
#
#   WifiGUI(net, theme=None, exit_on_close=True)
#       theme          'light' / 'dark' (None = last used)
#       exit_on_close  closing the window (or typing exit in its CLI
#                      terminal) sends "exit" to the Mininet CLI of your
#                      script, so the rest of it (gui.stop(), net.stop())
#                      runs and everything closes
#   gui.wait()         blocks until the window is closed (for scripts that
#                      do not use the Mininet CLI)
#
# Mouse & keys
#   drag empty space ......... rotate          right-drag ....... pan
#   mouse wheel .............. zoom            double-click ..... fit to screen
#   drag a device ............ move it         Shift + drag ..... change height
#   drag an unlocked wall / picture .......... move it
#   keys: T = top view, 3 = 3D view, F = fit, A = animation on/off,
#         S = sphere on/off, W = walls on/off, P = pictures on/off,
#         K = packets on/off, D = devices list, C = CLI terminal,
#         Ctrl+F1 = ribbon
#   Navigation (same as the editor): Shift+drag pans, arrows pan,
#   Shift+arrows rotate / tilt, + / - zoom, Home fits, touchpad gestures
#   (Settings tab > Navigation: Touchpad), on-screen camera buttons,
#   right-click / two-finger tap / Menu key: context menu, Ctrl+K: command
#   palette, F1: all controls. Settings tab: quality (auto / high /
#   balanced / low), UI size, camera memory
#
# Terminals and "change AP" (devices list) run in your Mininet process:
# use them while the CLI is waiting at its prompt.
#
#   Run with:  sudo -E python3 your_script.py     (-E lets root open a window)
#   Don't also call net.plotGraph(): use one viewer or the other.
#   Keep walls.py, ui_common.py and fsutil.py next to this file: the wall
#   math and the UI toolkit are shared with custom_edit.py.


# Shared code: wall math (walls.py), UI toolkit (ui_common.py) and file
# ownership helpers (fsutil.py) live next to this file.


# Part 1 - walls: wall math is imported from walls.py (see the top).


# ==========================================================================
# Part 2 - the bridge: read a custom_edit.py file
# ==========================================================================

_WALL_DEFAULTS = {'name': 'wall', 'material': 'custom', 'loss': 0.0,
                  'thick_mult': 0.0, 'ref_thickness': 0.2,
                  'color': '#9c9a94', 'height': 3.0, 'z': 0.0,
                  'length': 1.0, 'thickness': 0.2, 'rotation': 0.0,
                  'x': 0.0, 'y': 0.0, 'locked': False, 'group': ''}
_PIC_DEFAULTS = {'path': '', 'x': 0.0, 'y': 0.0, 'z': 0.0, 'width': 100.0,
                 'rotation': 0.0, 'opacity': 100.0, 'visible': True,
                 'locked': False, 'crop_l': 0.0, 'crop_t': 0.0,
                 'crop_r': 0.0, 'crop_b': 0.0, 'brightness': 100.0,
                 'contrast': 100.0, 'saturation': 100.0, 'grayscale': False,
                 'invert': False, 'flip_h': False, 'flip_v': False,
                 'rot90': '0', 'key_white': False, 'key_level': 235.0}
_KIND_OF_LIST = {'accessPoints': 'ap', 'stations': 'sta', 'cars': 'car',
                 'hosts': 'host', 'switches': 'switch', 'controllers': 'ctrl'}
_KIND_OF_NAME = {'access_point': 'ap', 'station': 'sta', 'car': 'car',
                 'host': 'host', 'switch': 'switch', 'controller': 'ctrl'}


def _xyz_of(pos):
    if pos is None:
        return None
    if isinstance(pos, dict):
        pos = [pos.get('x', 0), pos.get('y', 0), pos.get('z', 0)]
    if isinstance(pos, str):
        pos = pos.split(',')
    try:
        vals = [float(v) for v in pos]
    except (TypeError, ValueError):
        return None
    while len(vals) < 3:
        vals.append(0.0)
    return tuple(vals[:3])


def _norm_wall(w):
    d = dict(_WALL_DEFAULTS)
    fp = w.get('footprint') if isinstance(w.get('footprint'), dict) else {}
    src = dict(w, **fp)
    if 'loss_db' in src and 'loss' not in src:
        src['loss'] = src['loss_db']
    if 'thickness_multiplier' in src and 'thick_mult' not in src:
        src['thick_mult'] = src['thickness_multiplier']
    for k, v in _WALL_DEFAULTS.items():
        if src.get(k) is None:
            continue
        if isinstance(v, bool):
            d[k] = bool(src[k])
        elif isinstance(v, float):
            d[k] = float(src[k])
        else:
            d[k] = str(src[k])
    return d


def _norm_pic(p, base):
    d = dict(_PIC_DEFAULTS)
    for k, v in _PIC_DEFAULTS.items():
        if p.get(k) is None:
            continue
        d[k] = bool(p[k]) if isinstance(v, bool) else (
            float(p[k]) if isinstance(v, float) else str(p[k]))
    if d['path'] and not os.path.isabs(d['path']):
        d['path'] = os.path.normpath(os.path.join(base, d['path']))
    return d


def read_layout(path):
    """Parse a custom_edit.py file (normalized or custom schema).
    -> {'walls': [...], 'pictures': [...], 'devices': {name: (kind, xyz)},
        'locked_devices': [...], 'source': path}"""
    with open(path) as fh:
        d = json.load(fh)
    base = os.path.dirname(os.path.abspath(path))
    devices, locked = {}, []
    if d.get('schema') == 'custom':
        walls = d.get('walls') or []
        pics = d.get('pictures') or []
        for dev in d.get('devices') or []:
            devices[dev['name']] = (_KIND_OF_NAME.get(dev.get('kind'),
                                                      dev.get('kind')),
                                    _xyz_of(dev.get('position')))
            if dev.get('locked'):
                locked.append(dev['name'])
    else:
        walls = d.get('walls') or []
        pics = (d.get('editor') or {}).get('pictures') or []
        for key, kind in _KIND_OF_LIST.items():
            for e in d.get(key) or []:
                devices[e['name']] = (kind, _xyz_of(
                    (e.get('params') or {}).get('position')))
                if e.get('locked'):
                    locked.append(e['name'])
    icons, tags = {}, {}
    if d.get('schema') != 'custom':
        try:                             # hosts used for a service
            icons = service_icons(d)
        except Exception:
            icons = {}
        for l in d.get('links') or []:   # VLANs on cables
            port = ((l.get('params') or {}).get('x') or {}).get('vlan')
            tag = vlan_tag(port, d.get('vlans')) if port else ''
            if tag and l.get('node1') and l.get('node2'):
                tags['%s|%s' % (l['node1'], l['node2'])] = (
                    tag, port.get('mode') == 'trunk')
    routes = {}                          # cable shapes (bends)
    for l in d.get('links') or []:
        if l.get('route') and l.get('node1') and l.get('node2'):
            routes['%s|%s' % (l['node1'], l['node2'])] = l['route']
    return {'walls': [_norm_wall(w) for w in walls],
            'pictures': [_norm_pic(p, base) for p in pics],
            'devices': devices, 'locked_devices': locked,
            'view': d.get('view') or {}, 'icons': icons, 'vlan_tags': tags,
            'cable_routes': routes, 'source': os.path.abspath(path)}


# ==========================================================================
# Part 3 - reading the network (runs inside your Mininet script)
# ==========================================================================

WIRELESS_LINK_WORDS = ('wifi', 'wireless', 'wmediumd', 'assoc', 'adhoc',
                       'mesh', 'its', 'direct', 'mode')


def _rssi(node):
    """RSSI of the first Wi-Fi interface of a station."""
    try:
        if node.wintfs:
            return float(node.wintfs[0].rssi)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        pass
    return None


def _xyz(node, overrides, fallback=None):
    """(x, y, z) of a node, or None if it has no position."""
    if node.name in overrides:
        return overrides[node.name]
    pos = None
    try:
        pos = node.getxyz()
    except Exception:
        pos = getattr(node, 'position', None) or \
            getattr(node, 'params', {}).get('position')
    xyz = _xyz_of(pos)
    if xyz is None and fallback:
        xyz = fallback.get(node.name)
    return xyz


def _range(node):
    """Biggest wireless range of a node (0 for wired-only nodes)."""
    ranges = []
    for intf in getattr(node, 'wintfs', {}).values():
        try:
            ranges.append(float(intf.range))
        except (AttributeError, TypeError, ValueError):
            pass
    return max(ranges) if ranges else 0.0


def _wpa_cli(node, intf, *args, timeout=2):
    return run_command(['wpa_cli', '-p', '/var/run/wpa_supplicant', '-i',
                        intf] + list(args), timeout, node)


SCAN_FRESH_MS = 8000        # scan entries older than this are not used


def scan_dump_results(dump, max_age_ms=SCAN_FRESH_MS):
    """The kernel's scan cache ("iw dev X scan dump") as wpa_cli
    scan_results text, keeping only BSSs heard in the last max_age_ms.
    wpa_supplicant's own list can keep a BSS long after it was last heard
    (and miss others), which made roaming pick far APs."""
    rows, e = [], {}

    def flush():
        if e.get('bssid') and e.get('dbm') is not None and \
                e.get('age', 1e12) <= max_age_ms:
            rows.append('%s\t%s\t%d\t[ESS]\t%s' % (
                e['bssid'], e.get('freq', '0'), int(round(e['dbm'])),
                e.get('ssid', '')))
    for line in (dump or '').splitlines():
        t = line.strip()
        if line.startswith('BSS '):
            flush()
            e = {'bssid': line[4:21].lower()}
        elif t.startswith('freq:'):
            e['freq'] = t.split()[1].split('.')[0]
        elif t.startswith('SSID:'):
            e['ssid'] = t[5:].strip()
        elif t.startswith('signal:'):
            try:
                e['dbm'] = float(t.split()[1])
            except (IndexError, ValueError):
                pass
        elif t.startswith('last seen:') and t.endswith('ago'):
            try:
                e['age'] = float(t.split()[2])
            except (IndexError, ValueError):
                pass
    flush()
    return '\n'.join(['bssid / frequency / signal level / flags / ssid'] +
                     rows)


def fresh_scan(node, intf, timeout=2):
    """Scan results heard in the last SCAN_FRESH_MS, wpa_cli format."""
    return scan_dump_results(run_command(
        ['iw', 'dev', intf, 'scan', 'dump'], timeout, node))


MANUAL_GRACE_S = 25.0       # a manual join may take this long (EAP login)


def is_manual(sta):
    """Auto-connect off: the station joins only when told."""
    return any(getattr(i, 'wim_manual', False)
               for i in getattr(sta, 'wintfs', {}).values())


def set_manual(sta, manual):
    """Turn auto-connect off (manual=True) or on for a station."""
    for intf in getattr(sta, 'wintfs', {}).values():
        intf.wim_manual = bool(manual)
        intf.wim_join_until = 0
        if not getattr(intf, 'wim_managed', False):
            continue
        try:
            if manual:
                linked = connected_bssid(run_command(
                    ['iw', 'dev', intf.name, 'link'], 2, sta))
                if not linked:               # stop trying; keep a link
                    _wpa_cli(sta, intf.name, 'disconnect')
            else:
                wpa_rejoin(sta, intf)
        except Exception:
            pass


def manual_join(sta, intf):
    """A join the user asked for: allowed for MANUAL_GRACE_S seconds."""
    intf.wim_join_until = time.time() + MANUAL_GRACE_S


def ap_bssids(ap):
    """Every BSSID an AP answers from: its radios and its extra SSIDs."""
    out = [str(i.mac).lower() for i in getattr(ap, 'wintfs', {}).values()
           if isinstance(getattr(i, 'mac', None), str)]
    return out + [m.lower() for m in getattr(ap, 'wim_extra_bss', [])]


def wpa_rejoin(sta, intf, target=None, timeout=2, kick=True):
    """Make wpa_supplicant try again now. After failed attempts it waits
    longer and longer between scans and can switch a network off for a
    while, so a station brought back into range sat there disconnected.
    target: an AP to allow again (its BSSIDs leave the ignore list)."""
    if target is not None:
        manual_join(sta, intf)
        keep = set(getattr(intf, 'wim_ignored', None) or ()) - set(
            ap_bssids(target))
        out = _wpa_cli(sta, intf.name, 'bssid_ignore', 'clear')
        cmd = 'blacklist' if 'UNKNOWN' in out.upper() else 'bssid_ignore'
        if cmd == 'blacklist':
            _wpa_cli(sta, intf.name, cmd, 'clear')
        for mac in sorted(keep):
            _wpa_cli(sta, intf.name, cmd, mac)
        intf.wim_ignored = keep
    _wpa_cli(sta, intf.name, 'enable_network', 'all')
    if kick:                     # kick=False: connected, about to roam
        _wpa_cli(sta, intf.name, 'reconnect')
        _wpa_cli(sta, intf.name, 'scan')


def wpa_pin_bssid(sta, intf, bssid, ssid=None):
    """Make wpa_supplicant join this BSSID (one AP's BSS) instead of the
    strongest BSS of the SSID. Connected: ROAM to it. Not connected: set
    the network's bssid and reconnect. Returns the network id to unpin
    (wpa_cli bssid <id> any) once joined, or None when nothing was pinned."""
    if not bssid:
        return None
    status = _wpa_cli(sta, intf.name, 'status')
    if 'wpa_state=COMPLETED' in status:
        # ROAM needs the target in the scan results: scan once and retry
        # when it was not seen yet (with 802.11r the roam itself is fast)
        if 'FAIL' in _wpa_cli(sta, intf.name, 'roam', bssid):
            _wpa_cli(sta, intf.name, 'scan')
            time.sleep(2.0)
            _wpa_cli(sta, intf.name, 'roam', bssid)
        return None
    net = None
    for line in _wpa_cli(sta, intf.name, 'list_networks').splitlines()[1:]:
        cols = line.split('\t')
        if not cols or not cols[0].strip().isdigit():
            continue
        if net is None or (ssid is not None and len(cols) > 1 and
                           cols[1] == str(ssid)):
            net = cols[0].strip()
    if net is None:
        return None
    _wpa_cli(sta, intf.name, 'bssid', net, bssid)
    _wpa_cli(sta, intf.name, 'reconnect')
    return net


SEARCH_COOLDOWN_S = 8.0    # a searching station scans again this often
STATE_S = 1.0               # how often station activity is read
CONNECTING = {'AUTHENTICATING': 'authenticating',
              'ASSOCIATING': 'associating', 'ASSOCIATED': 'logging in',
              '4WAY_HANDSHAKE': 'exchanging keys',
              'GROUP_HANDSHAKE': 'exchanging keys'}


def _fmt_rate(bps):
    bits = bps * 8
    for unit, div in (('Gb/s', 1e9), ('Mb/s', 1e6), ('kb/s', 1e3)):
        if bits >= div:
            return '%.1f %s' % (bits / div, unit)
    return '%d b/s' % bits


def station_activity(net, traffic=(), forced_off=(), memo=None, now=None):
    """{station: {state, text, target, ...}} for the viewer's badges.

    state: idle (connected, quiet) | traffic (connected, sending or
    receiving: up / down bytes/s) | connecting (to target, with the stage) |
    searching (APs in range; until = wall time of the next scan) | no_ap
    (disconnected, no AP in range) | off (disconnected on purpose).
    memo keeps the search cooldowns between calls; a station that searches
    is told to scan again every SEARCH_COOLDOWN_S seconds (wpa_rejoin)."""
    memo = {} if memo is None else memo
    now = time.time() if now is None else now
    aps, by_bssid = [], {}
    for ap in getattr(net, 'aps', None) or []:
        rng = 0.0
        for i in getattr(ap, 'wintfs', {}).values():
            try:
                rng = rng or float(getattr(i, 'range', 0) or 0)
            except (TypeError, ValueError):
                pass
        aps.append((ap.name, getattr(ap, 'position', None), rng))
        for mac in ap_bssids(ap):
            by_bssid[mac] = ap.name
    up, down = {}, {}
    for a, b, _kind, pps, bps in traffic or ():
        if pps and pps > 0.5:
            up[a] = up.get(a, 0) + bps
            down[b] = down.get(b, 0) + bps
    out = {}
    for sta in list(getattr(net, 'stations', None) or []) + list(
            getattr(net, 'cars', None) or []):
        radios = list(getattr(sta, 'wintfs', {}).values())
        if not radios:
            continue
        intf = radios[0]
        here = getattr(sta, 'position', None)
        near = sorted(name for name, pos, rng in aps
                      if here and pos and rng and len(pos) == len(here) and
                      math.dist([float(v) for v in here],
                                [float(v) for v in pos]) <= rng)
        wpa = {}
        if getattr(intf, 'wim_managed', False):
            try:
                for line in _wpa_cli(sta, intf.name, 'status').splitlines():
                    k, _, v = line.partition('=')
                    wpa[k.strip()] = v.strip()
            except Exception:
                wpa = {}
        try:
            bssid = connected_bssid(run_command(
                ['iw', 'dev', intf.name, 'link'], 2, sta))
        except Exception:
            bssid = None
        st = wpa.get('wpa_state', '')
        ssid = wpa.get('ssid', '')
        rec = {'near': near}
        if bssid and st in ('', 'COMPLETED'):
            ap = by_bssid.get(bssid, bssid)
            u, d = up.get(sta.name, 0), down.get(sta.name, 0)
            if u or d:
                rec.update(state='traffic', target=ap, up=u, down=d,
                           text='%s%s%s via %s' % (
                               'sending %s' % _fmt_rate(u) if u else '',
                               ', ' if u and d else '',
                               'receiving %s' % _fmt_rate(d) if d else '',
                               ap))
            else:
                rec.update(state='idle', target=ap,
                           text='connected to %s%s' % (
                               ap, ' (%s)' % ssid if ssid else ''))
            memo.pop(sta.name, None)
        elif getattr(intf, 'wim_manual', False) and \
                time.time() > getattr(intf, 'wim_join_until', 0):
            if st not in ('DISCONNECTED', 'INACTIVE', ''):
                try:                         # it started on its own: stop
                    _wpa_cli(sta, intf.name, 'disconnect')
                except Exception:
                    pass
            rec.update(state='manual', text='auto-connect off: joins only '
                                            'when told (%s in range)' % (
                                                ', '.join(near) or 'no AP'))
            memo.pop(sta.name, None)
        elif st in CONNECTING:
            ap = by_bssid.get(wpa.get('bssid', '').lower())
            rec.update(state='connecting', target=ap,
                       text='connecting to %s: %s' % (
                           ap or ssid or 'an access point', CONNECTING[st]))
        elif sta.name in forced_off:
            rec.update(state='off', text='disconnected (by you)')
        elif not near:
            rec.update(state='no_ap', text='disconnected: no access point '
                                           'in range')
            memo.pop(sta.name, None)
        else:
            due = memo.get(sta.name)
            if due is None or now >= due:
                if due is not None and getattr(intf, 'wim_managed', False):
                    try:                    # cooldown over: scan again
                        wpa_rejoin(sta, intf)
                    except Exception:
                        pass
                due = memo[sta.name] = now + SEARCH_COOLDOWN_S
            rec.update(state='searching', until=due, targets=near,
                       text='searching: %s in range' % ', '.join(near))
        rec['manual'] = bool(getattr(intf, 'wim_manual', False))
        out[sta.name] = rec
    return out


RANGE_EARLY = 0.85   # past this share of its AP's range a station roams
RANGE_GOOD = 0.70    # ... to an AP of its SSID it is well inside of
ROAM_DBM = -75.0     # below this measured signal a station looks for ...
ROAM_GAIN_DB = 8.0   # ... an AP of its SSID heard this much stronger
ROAM_HOLD_S = 10.0   # no new signal roam this soon after one
ROAM_SCAN_S = 30.0   # a weak station rescans at most this often: a scan
                     # takes the radio off its channel (measured: one scan
                     # every 6 s cost a parked station 43 % of its pings)


def link_ssid(output):
    """SSID from "iw dev X link" output, or None."""
    m = re.search(r'^\s*SSID: (.*)$', output or '', re.M)
    return m[1].strip() if m else None


def link_signal(output):
    """Signal in dBm from "iw dev X link" output, or None."""
    m = re.search(r'^\s*signal:\s*(-?\d+(?:\.\d+)?)', output or '', re.M)
    return float(m[1]) if m else None


def signal_roam_target(scan, ssid, current, ratio, min_dbm, limit):
    """Strongest BSSID of `ssid` in wpa_supplicant's scan results, other
    than `current`, heard at min_dbm or more, whose AP the station is
    inside of (distance / range below limit). None when there is none."""
    best = None
    for line in (scan or '').splitlines()[1:]:
        cols = line.split('\t')
        if len(cols) < 5 or cols[4] != ssid:
            continue
        mac = cols[0].strip().lower()
        try:
            dbm = float(cols[2])
        except ValueError:
            continue
        r = ratio.get(mac)
        if mac == current or r is None or r >= limit or dbm < min_dbm:
            continue
        if best is None or dbm > best[0]:
            best = (dbm, mac)
    return best[1] if best else None


def range_roam_target(scan, ssid, current, ratio, limit):
    """Best BSSID to move to before (or after) leaving the drawn range:
    a BSS of the same SSID seen in wpa_supplicant's scan results whose AP
    the station is well inside of (distance / range below limit), the
    deepest first. scan: "wpa_cli scan_results" text; ratio: {bssid:
    distance / range}. None when there is none."""
    best = None
    for line in (scan or '').splitlines()[1:]:
        cols = line.split('\t')
        if len(cols) < 5 or cols[4] != ssid:
            continue
        mac = cols[0].strip().lower()
        r = ratio.get(mac)
        if mac == current or r is None or r >= limit:
            continue
        if best is None or r < best[0]:
            best = (r, mac)
    return best[1] if best else None


def heard_in_range(scan, ssid, ratio, limit=1.0):
    """BSSIDs of `ssid` (any SSID when None) in wpa_supplicant's scan
    results whose AP the station is within range of (distance / range
    below limit)."""
    out = []
    for line in (scan or '').splitlines()[1:]:
        cols = line.split('\t')
        if len(cols) < 5 or (ssid and cols[4] != ssid):
            continue
        mac = cols[0].strip().lower()
        if ratio.get(mac) is not None and ratio[mac] < limit:
            out.append(mac)
    return out


def enforce_range(net, timeout=2):
    """No connection beyond the drawn range. With small ranges even the
    lowest transmit power (1 dBm) carries further in the simulated air than
    the range drawn, so wpa_supplicant connected to APs out of range. For
    every radio wpa_supplicant manages: tell it to ignore the access points
    farther than their range (bssid_ignore), and if it is connected to one,
    disconnect so it searches again among those in range. Returns the
    number of radios changed."""
    aps = []
    for ap in getattr(net, 'aps', None) or []:
        pos = getattr(ap, 'position', None)
        rng0 = 0
        for i in getattr(ap, 'wintfs', {}).values():
            mac = getattr(i, 'mac', None)
            try:
                rng = float(getattr(i, 'range', 0) or 0)
            except (TypeError, ValueError):
                rng = 0
            rng0 = rng0 or rng
            if isinstance(mac, str) and pos and rng:
                aps.append((mac.lower(), pos, rng))
        for mac in getattr(ap, 'wim_extra_bss', []):   # its other SSIDs
            if pos and rng0:
                aps.append((mac.lower(), pos, rng0))
    changed = 0
    for sta in list(getattr(net, 'stations', None) or []) + list(
            getattr(net, 'cars', None) or []):
        here = getattr(sta, 'position', None)
        if not here:
            continue
        for intf in getattr(sta, 'wintfs', {}).values():
            if not getattr(intf, 'wim_managed', False):
                continue
            ratio = {mac: math.dist([float(v) for v in here],
                                    [float(v) for v in pos]) / rng
                     for mac, pos, rng in aps if len(pos) == len(here)}
            far = set(mac for mac, r in ratio.items() if r > 1.0)
            try:
                link = run_command(['iw', 'dev', intf.name, 'link'],
                                   timeout, sta)
                bssid = connected_bssid(link)
            except Exception:
                link, bssid = '', None
            manual = getattr(intf, 'wim_manual', False)
            ssid = link_ssid(link) if bssid else None
            if ssid:
                intf.wim_last_ssid = ssid
            # no AP within its range is heard (walls, 5 GHz: the drawn range
            # can promise more than the radio gives): ignoring every AP
            # heard left the station with nothing to join, and
            # wpa_supplicant sat about 14 s before trying the ignored ones
            # anyway. Then keep what works: ignore nothing until an AP in
            # range is heard again.
            if far and (not bssid or bssid in far):
                try:
                    if not heard_in_range(
                            fresh_scan(sta, intf.name),
                            ssid or getattr(intf, 'wim_last_ssid', None),
                            ratio):
                        if bssid and not getattr(intf, 'wim_kept', False):
                            print('*** range: %s out of range of %s, but no AP '
                                  'in range is heard: keeping the link' % (
                                      sta.name, bssid), flush=True)
                        intf.wim_kept = True
                        far = set()
                        if time.monotonic() - getattr(
                                intf, 'wim_scan_t', -1e9) > ROAM_SCAN_S:
                            intf.wim_scan_t = time.monotonic()
                            _wpa_cli(sta, intf.name, 'scan')
                    else:
                        intf.wim_kept = False
                except Exception:
                    pass
            # a join asked through the API (auto-pilot, Connect) is under
            # way: roaming the station elsewhere made it fail after 28 s
            joining = time.monotonic() - (
                getattr(intf, 'wim_joining', 0) or -1e9) < 40
            # make before break: a station walking out of its AP's range
            # moves (802.11r when offered) to an AP of its SSID it is well
            # inside of, before the link is lost, as bgscan / 802.11k-v
            # steering do on real networks
            if bssid and not manual and not joining and bssid not in far \
                    and ratio.get(bssid, 0) > RANGE_EARLY:
                try:
                    target = range_roam_target(
                        fresh_scan(sta, intf.name),
                        link_ssid(link), bssid, ratio, RANGE_GOOD)
                    if target and 'FAIL' not in _wpa_cli(
                            sta, intf.name, 'roam', target):
                        print('*** range: %s leaving %s (%.0f%% of its '
                              'range): roaming to %s' % (
                                  sta.name, bssid, 100 * ratio[bssid],
                                  target), flush=True)
                        intf.wim_roam_t = time.monotonic()
                        changed += 1
                except Exception:
                    pass
            # make before break on the measured signal too: walls make the
            # radio weaker than the drawn range promises; sta1 stayed 40 s
            # on ap3, inside its range at a weak signal, and lost 57 pings.
            # Below ROAM_DBM, roam to an AP of its SSID (inside its range)
            # heard ROAM_GAIN_DB stronger, as wpa_supplicant's bgscan does
            dbm = link_signal(link) if bssid else None
            if dbm is not None and dbm >= ROAM_DBM:
                intf.wim_weak_said = False
            if bssid and ssid and dbm is not None and dbm < ROAM_DBM and \
                    not manual and not joining and bssid not in far and \
                    time.monotonic() - getattr(intf, 'wim_roam_t', -1e9) > \
                    ROAM_HOLD_S:
                try:
                    # any AP inside its drawn range: limited to RANGE_EARLY
                    # (85 %), a weak sta2 found none for 30 s at -76..-80
                    # dBm, losing a quarter of its pings. No ping-pong: the
                    # range rule only moves it on to an AP well inside its
                    # range (RANGE_GOOD), which is better anyway
                    scan = fresh_scan(sta, intf.name)
                    target = signal_roam_target(scan, ssid, bssid, ratio,
                                                dbm + ROAM_GAIN_DB, 1.0)
                    if target and 'FAIL' not in _wpa_cli(
                            sta, intf.name, 'roam', target):
                        intf.wim_roam_t = time.monotonic()
                        intf.wim_weak_said = False
                        print('*** range: %s weak on %s (%.0f dBm): roaming '
                              'to %s' % (sta.name, bssid, dbm, target),
                              flush=True)
                        changed += 1
                    elif not target and not getattr(intf, 'wim_weak_said',
                                                    False):
                        # once per weak stretch: why it stays
                        alt = signal_roam_target(scan, ssid, bssid, ratio,
                                                 -200.0, 1.0)
                        alt_dbm = next((float(c[2]) for c in (
                            l.split('\t') for l in scan.splitlines()[1:])
                            if len(c) > 2 and c[0].lower() == alt), None) \
                            if alt else None
                        print('*** range: %s weak on %s (%.0f dBm), staying: '
                              'best other AP in range heard: %s' % (
                                  sta.name, bssid, dbm,
                                  '%s at %.0f dBm' % (alt, alt_dbm)
                                  if alt and alt_dbm is not None else 'none'),
                              flush=True)
                        intf.wim_weak_said = True
                    if not target and time.monotonic() - getattr(
                            intf, 'wim_scan_t', -1e9) > ROAM_SCAN_S:
                        intf.wim_scan_t = time.monotonic()
                        _wpa_cli(sta, intf.name, 'scan')
                except Exception:
                    pass
            before = getattr(intf, 'wim_ignored', None)
            if far == before and bssid not in far:
                continue
            # an AP came back in range of a station that is not connected
            back = before is not None and bool(before - far) and not bssid
            try:
                out = _wpa_cli(sta, intf.name, 'bssid_ignore', 'clear')
                cmd = 'bssid_ignore'
                if 'UNKNOWN' in out.upper():        # wpa_supplicant < 2.10
                    cmd = 'blacklist'
                    _wpa_cli(sta, intf.name, cmd, 'clear')
                for mac in sorted(far):
                    _wpa_cli(sta, intf.name, cmd, mac)
                if bssid in far:                    # connected out of range
                    # roam to an AP in range (fast with 802.11r); only
                    # without one drop the link, and then search at once:
                    # after a bare disconnect / reconnect wpa_supplicant sat
                    # idle about 13 s before its next scan
                    target = None if manual or joining else range_roam_target(
                        fresh_scan(sta, intf.name),
                        link_ssid(link), bssid, ratio, 1.0)
                    if target and 'FAIL' not in _wpa_cli(
                            sta, intf.name, 'roam', target):
                        print('*** range: %s out of range of %s: roaming '
                              'to %s' % (sta.name, bssid, target),
                              flush=True)
                    else:
                        _wpa_cli(sta, intf.name, 'disconnect')
                        if not manual:
                            _wpa_cli(sta, intf.name, 'reconnect')
                            _wpa_cli(sta, intf.name, 'scan')
                intf.wim_ignored = far
                if back and not manual:
                    wpa_rejoin(sta, intf, timeout=timeout)
            except Exception:
                continue
            intf.wim_ignored = far
            changed += 1
    return changed


def sync_associations(net, timeout=2):
    """Make Mininet-WiFi's association records (intf.associatedTo, AP
    associatedStations) match the radios. Stations that join through
    wpa_supplicant (SSIDs with security) connect without Mininet-WiFi
    knowing, so the viewer showed them unconnected. Returns the number of
    records changed."""
    ap_by_mac = {}
    for ap in getattr(net, 'aps', None) or []:
        radio = None
        for i in getattr(ap, 'wintfs', {}).values():
            mac = getattr(i, 'mac', None)
            if isinstance(mac, str):
                ap_by_mac[mac.lower()] = i
                radio = radio or i
        # the 2nd, 3rd... SSID of an AP sends from its own BSSID (hostapd
        # bss=), not listed in wintfs: a station on one of them was recorded
        # as not connected (or still on the AP it left), so the API said
        # "association: None" and the optimizer kept moving it
        for mac in getattr(ap, 'wim_extra_bss', None) or []:
            if radio is not None:
                ap_by_mac.setdefault(mac.lower(), radio)
    changed = 0
    for sta in list(getattr(net, 'stations', None) or []) + list(
            getattr(net, 'cars', None) or []):
        for intf in getattr(sta, 'wintfs', {}).values():
            cur = getattr(intf, 'associatedTo', None)
            if isinstance(cur, str):           # adhoc / mesh
                continue
            try:
                out = run_command(['iw', 'dev', intf.name, 'link'],
                                  timeout, sta)
                bssid = connected_bssid(out)
            except Exception:
                continue
            want = ap_by_mac.get(bssid.lower()) if bssid else None
            # Mininet-WiFi computes the signal only when it moves a station
            # it connected itself: the viewer showed 0 dBm until a move.
            # Use its model (the value a move gives), else the radio's.
            rssi = None
            if want is not None and hasattr(intf, 'get_rssi'):
                try:
                    rssi = float(intf.get_rssi(
                        want, sta.get_distance_to(want.node)))
                except Exception:
                    rssi = None
            if rssi is None and bssid:
                m = re.search(r'signal:\s*(-?\d+(?:\.\d+)?)\s*dBm',
                              out or '')
                rssi = float(m.group(1)) if m else None
            if rssi is not None:
                try:
                    intf.rssi = rssi
                except AttributeError:
                    pass
            if want is cur or (bssid and want is None):
                continue                       # same, or an AP we do not know
            if cur is not None:
                stations = getattr(cur, 'associatedStations', None)
                if stations is not None and intf in stations:
                    stations.remove(intf)
            intf.associatedTo = want
            if want is not None:
                stations = getattr(want, 'associatedStations', None)
                if stations is not None and intf not in stations:
                    stations.append(intf)
            changed += 1
    return changed


def _associated_ap(node):
    """Name of the AP a station is connected to, or None."""
    for intf in getattr(node, 'wintfs', {}).values():
        ap_intf = getattr(intf, 'associatedTo', None)
        # it can also be a word like 'adhoc' or 'mesh': ignore those
        if ap_intf is not None and not isinstance(ap_intf, str):
            ap_node = getattr(ap_intf, 'node', None)
            if ap_node is not None:
                return ap_node.name
    return None


def _peer_mode(intf):
    """'adhoc' / 'mesh' when the interface is in that mode, else None."""
    cls = type(intf).__name__.lower()
    for m in ('adhoc', 'mesh'):
        if m in cls:
            return m
    a = getattr(intf, 'associatedTo', None)
    if isinstance(a, str) and a.lower() in ('adhoc', 'mesh'):
        return a.lower()
    return None


def _prefix_len(node, intf=None):
    """Current prefix length of an interface (kept when an IP is typed
    without '/n'): the interface's own, else the node's configured ip,
    else Mininet's default /8."""
    for cand in (intf, getattr(node, 'defaultIntf', lambda: None)()
                 if getattr(node, 'intfs', None) else None):
        plen = getattr(cand, 'prefixLen', None)
        if plen not in (None, ''):
            try:
                return int(plen)
            except (TypeError, ValueError):
                pass
    _, _, plen = str((getattr(node, 'params', None) or {}).get('ip')
                     or '').partition('/')
    return int(plen) if plen.isdigit() else 8


def _plain(v):
    """Something safe to send to the window process."""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return str(v)


def _info(node, kind):
    """Static details for the advanced tooltip."""
    d = {}
    for k in ('failMode', 'dpid', 'protocols'):
        v = getattr(node, k, None) or getattr(node, 'params', {}).get(k)
        if v:
            d[k] = _plain(v)
    if kind == 'ctrl':
        for k in ('ip', 'port', 'protocol'):
            if getattr(node, k, None) is not None:
                d[k] = _plain(getattr(node, k))
        d['class'] = type(node).__name__
    intfs = []
    for intf in getattr(node, 'wintfs', {}).values():
        e = {'name': getattr(intf, 'name', '?')}
        for k in ('mode', 'ssid', 'channel', 'freq', 'txpower',
                  'antennaGain', 'antennaHeight', 'range', 'ip', 'prefixLen',
                  'mac'):
            v = getattr(intf, k, None)
            if v not in (None, ''):
                e[k] = _plain(v)
        a = getattr(intf, 'associatedTo', None)
        if isinstance(a, str):
            e['assoc'] = a
        elif a is not None and getattr(a, 'node', None) is not None:
            e['assoc'] = a.node.name
        pm = _peer_mode(intf)
        if pm:
            e['peer'] = pm
        intfs.append(e)
    d['wintfs'] = intfs
    wired = []
    try:
        for intf in node.intfList():
            n = str(intf.name)
            if 'wlan' in n or n == 'lo':
                continue
            wired.append({'name': n, 'ip': _plain(getattr(intf, 'ip', None)),
                          'mac': _plain(getattr(intf, 'mac', None))})
    except Exception:
        pass
    d['intfs'] = wired
    # IP() resolves defaultIntf(), which logs a warning before failing on an
    # unlinked host. Snapshots repeat; do not probe an absent interface (or
    # present the configured params['ip'] as an assigned runtime address).
    # Wireless nodes can have interfaces in wintfs rather than intfs.
    if kind in ('host', 'sta', 'car') and (
            getattr(node, 'intfs', None) or getattr(node, 'wintfs', None)):
        try:
            d['ip'] = _plain(node.IP())
        except Exception:
            pass
    d['class'] = d.get('class') or type(node).__name__
    return d


def snapshot(net, overrides=None, fallback=None):
    """Everything the window needs, as plain data (dicts/lists/tuples)."""
    overrides = overrides or {}
    groups = [('ap', 'aps'), ('car', 'cars'), ('sta', 'stations'),
              ('switch', 'switches'), ('host', 'hosts'),
              ('ctrl', 'controllers')]
    nodes, by_name = [], {}
    for kind, attr in groups:
        for node in getattr(net, attr, None) or []:
            if node.name in by_name:
                continue
            client = kind in ('sta', 'car')
            item = {'name': node.name, 'kind': kind,
                    'icon': getattr(node, 'wim_icon', None),
                    'xyz': _xyz(node, overrides, fallback),
                    'range': _range(node),
                    'ap': _associated_ap(node) if client else None,
                    'rssi': _rssi(node) if client else None,
                    'info': _info(node, kind)}
            by_name[node.name] = node
            nodes.append(item)

    links = []
    # wired links (cables between APs, switches, hosts)
    for link in getattr(net, 'links', None) or []:
        try:
            n1, n2 = link.intf1.node, link.intf2.node
            names = (str(link.intf1.name) + str(link.intf2.name)).lower()
        except AttributeError:
            continue
        cls = type(link).__name__.lower()
        if any(w in cls for w in WIRELESS_LINK_WORDS) or 'wlan' in names:
            continue
        if n1.name in by_name and n2.name in by_name:
            links.append((n1.name, n2.name, 'wired'))

    # ad-hoc / mesh: nodes sharing a mode + ssid talk to each other
    for (mode, ssid), names in _peer_groups(by_name).items():
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                links.append((names[i][0], names[j][0], mode, ssid))

    # control links: controller -> every AP/switch that isn't standalone
    ctrls = [n['name'] for n in nodes if n['kind'] == 'ctrl']
    for n in nodes:
        if n['kind'] in ('ap', 'switch') and ctrls:
            node = by_name[n['name']]
            fail = str(getattr(node, 'failMode', '') or
                       node.params.get('failMode', '')).lower()
            if fail != 'standalone':
                for c in ctrls:
                    links.append((c, n['name'], 'control'))
    return {'nodes': nodes, 'links': links}


def _peer_groups(by_name):
    """(mode, ssid) -> [(node name, interface)] for ad-hoc / mesh."""
    peers = {}
    for name, node in by_name.items():
        for intf in getattr(node, 'wintfs', {}).values():
            mode = _peer_mode(intf)
            if mode:
                key = (mode, str(getattr(intf, 'ssid', None) or ''))
                peers.setdefault(key, []).append((name, intf))
    return peers


def _read_netdev(path):
    """iface -> (rx_bytes, rx_packets, tx_bytes, tx_packets)."""
    out = {}
    try:
        with open(path) as fh:
            for line in fh.readlines()[2:]:
                if ':' not in line:
                    continue
                name, rest = line.split(':', 1)
                f = rest.split()
                out[name.strip()] = (int(f[0]), int(f[1]), int(f[8]),
                                     int(f[9]))
    except (OSError, ValueError, IndexError):
        pass
    return out


# ------------------------------------------------- closing the Mininet CLI
EXIT_WORDS = ('exit', 'quit', 'EOF')


def _main_cli(thread):
    """The Mininet CLI object the given thread is running, or None."""
    f = sys._current_frames().get(thread.ident)
    while f is not None:
        obj = f.f_locals.get('self')
        if obj is not None and hasattr(obj, 'onecmd') and \
                hasattr(obj, 'mn') and f.f_code.co_name in (
                    'cmdloop', 'run', '__init__', 'onecmd'):
            return obj
        f = f.f_back
    return None


def _in_wait(thread):
    f = sys._current_frames().get(thread.ident)
    while f is not None:
        if f.f_code.co_name == 'wait' and \
                isinstance(f.f_locals.get('self'), WifiGUI):
            return True
        f = f.f_back
    return False


def _left(thread, cli, timeout):
    """Wait until the thread is out of that CLI."""
    end = time.time() + timeout
    while time.time() < end:
        if not thread.is_alive() or _main_cli(thread) is not cli:
            return True
        time.sleep(0.1)
    return False


def _type_into_stdin(text):
    """Type text into this process' standard input: a terminal (TIOCSTI,
    allowed for root) or a pipe (used by launcher.py)."""
    try:
        if os.isatty(0):
            import fcntl
            import termios
            for ch in text.encode():
                fcntl.ioctl(0, termios.TIOCSTI, bytes([ch]))
            return True
        if stat.S_ISFIFO(os.fstat(0).st_mode):
            fd = os.open('/proc/self/fd/0', os.O_WRONLY | os.O_NONBLOCK)
            try:
                os.write(fd, text.encode())
            finally:
                os.close(fd)
            return True
    except Exception as e:
        print('*** custom_gui: could not type into the CLI (%s)' % e,
              flush=True)
    return False


class _ThreadStdout(object):
    """sys.stdout stand-in: writes from one thread go to a callback, all
    other threads keep writing to the real stream."""

    def __init__(self, real, thread, send):
        self.real, self.thread, self.send = real, thread, send

    def write(self, text):
        if threading.current_thread() is self.thread:
            self.send(text)
            return len(text)
        return self.real.write(text)

    def flush(self):
        self.real.flush()

    def __getattr__(self, name):
        return getattr(self.real, name)


def _interrupt(thread):
    """Ctrl+C for that thread (interrupts a blocking read too)."""
    try:
        signal.pthread_kill(thread.ident, signal.SIGINT)
    except Exception:
        pass


class TrafficMeter(object):
    """Packet / byte rates on every link, from the interface counters of
    each node's network namespace (/proc/<pid>/net/dev). No shell command
    is sent to the nodes, so it never disturbs the CLI."""

    def __init__(self, net):
        self.net = net
        self.prev = {}
        self.t = None

    def _stats(self, node, cache):
        pid = getattr(node, 'pid', None)
        path = '/proc/%d/net/dev' % pid if pid and \
            getattr(node, 'inNamespace', True) else '/proc/net/dev'
        if path not in cache:
            cache[path] = _read_netdev(path)
        return cache[path]

    def rates(self):
        """[(src, dst, kind, packets/s, bytes/s)] for active links."""
        now = time.time()
        dt = (now - self.t) if self.t else None
        self.t = now
        cache, flows, cur = {}, {}, {}

        def delta(key, node, ifname):
            c = self._stats(node, cache).get(ifname)
            if c is None:
                return None
            cur[key] = c
            p = self.prev.get(key)
            if p is None or not dt or dt <= 0:
                return None
            return tuple(max(c[i] - p[i], 0) / dt for i in range(4))

        def flow(a, b, kind, pk, by):
            if pk > 0:
                f = flows.setdefault((a, b, kind), [0.0, 0.0])
                f[0] += pk
                f[1] += by

        by_name = {}
        for attr in ('aps', 'stations', 'cars', 'hosts', 'switches'):
            for node in getattr(self.net, attr, None) or []:
                by_name[node.name] = node
        aps = set(n.name for n in getattr(self.net, 'aps', None) or [])
        try:
            for node in list(by_name.values()):            # Wi-Fi clients
                if node.name in aps:
                    continue
                for intf in getattr(node, 'wintfs', {}).values():
                    ap = getattr(intf, 'associatedTo', None)
                    apn = None if isinstance(ap, str) else \
                        getattr(ap, 'node', None)
                    if apn is None:
                        continue
                    d = delta((node.name, intf.name), node, intf.name)
                    if d:
                        flow(node.name, apn.name, 'wifi', d[3], d[2])
                        flow(apn.name, node.name, 'wifi', d[1], d[0])
            for link in getattr(self.net, 'links', None) or []:  # cables
                try:
                    i1, i2 = link.intf1, link.intf2
                    n1, n2 = i1.node, i2.node
                except AttributeError:
                    continue
                names = (str(i1.name) + str(i2.name)).lower()
                cls = type(link).__name__.lower()
                if any(w in cls for w in WIRELESS_LINK_WORDS) or \
                        'wlan' in names:
                    continue
                d = delta((n1.name, str(i1.name)), n1, str(i1.name))
                if d:
                    flow(n1.name, n2.name, 'wired', d[3], d[2])
                    flow(n2.name, n1.name, 'wired', d[1], d[0])
            for (mode, ssid), members in _peer_groups(by_name).items():
                for name, intf in members:                 # ad-hoc / mesh
                    others = [o for o, _ in members if o != name]
                    d = delta((name, intf.name), by_name[name], intf.name)
                    if d and others:
                        for o in others:
                            flow(name, o, mode, d[3] / len(others),
                                 d[2] / len(others))
        except Exception:
            pass
        self.prev = cur
        return [(a, b, kind, round(v[0], 2), round(v[1], 1))
                for (a, b, kind), v in sorted(flows.items())]


class WifiGUI(object):
    """Interactive window showing the Mininet-WiFi network."""

    def __init__(self, net, refresh=0.3, size=(1100, 780),
                 title='Mininet-WiFi 3D View', allow_move=True, theme=None,
                 exit_on_close=True, hidden_nodes=()):
        self.net = net
        self.hidden_nodes = set(hidden_nodes)
        self.exit_on_close = exit_on_close
        self._exiting = False
        self.closed = threading.Event()      # set when the window is gone
        self.refresh = refresh
        self.allow_move = allow_move
        self.cfg = {'size': size, 'title': title, 'allow_move': allow_move,
                    'theme': theme}
        self.overrides = {}          # positions for nodes without setPosition
        self.fallback = {}           # positions from the editor's file
        self.layout = None           # walls + pictures
        self.roam = None
        self.meter = TrafficMeter(net)
        self._cli, self._cli_thread = None, None
        self._cli_q = queue.Queue()
        self._to_win = None
        self._from_win = None
        self._proc = None
        self._stop = threading.Event()
        self._thread = None
        self._pending_moves = {}     # name -> xyz, while its shell is busy
        self._walls_dirty = False    # a wall moved; stations not re-linked
        self.api = None              # {'id', 'key', 'port', 'name'} (simapi)
        self.runtime = None          # simapi runtime: clock, routine paths

    # ------------------------------------------------------- bridge ----
    def load_json(self, path, apply_walls=True, fill_positions=True):
        """Take walls and pictures from a custom_edit.py file.
        Devices are NOT created: add them to your net as usual."""
        layout = read_layout(path)
        self.load_layout(layout, apply_walls=apply_walls,
                         fill_positions=fill_positions)
        return self.layout

    def load_layout(self, layout, apply_walls=False, fill_positions=True):
        """Same as load_json, from a dict {'walls': [...], 'pictures': [...],
        'devices': {name: (kind, xyz)} (optional)}."""
        base = os.getcwd()
        walls = [_norm_wall(w) for w in layout.get('walls') or []]
        pics = [_norm_pic(p, base) for p in layout.get('pictures') or []]
        devices = layout.get('devices') or {}
        if apply_walls:
            try:
                globals()['apply_walls'](walls)   # [] removes earlier walls
            except ImportError:
                if walls:
                    print('\n*** custom_gui: Mininet-WiFi not found, wall '
                          'losses are only drawn, not simulated')
        warnings = []
        if devices:
            ours = set()
            for attr in ('aps', 'stations', 'cars', 'switches', 'hosts',
                         'controllers'):
                ours.update(n.name for n in getattr(self.net, attr, None)
                            or [])
            missing = sorted(set(devices) - ours)
            extra = sorted(ours - set(devices) - self.hidden_nodes)
            if missing:
                warnings.append('In the file but not in your net: ' +
                                ', '.join(missing))
            if extra:
                warnings.append('In your net but not in the file: ' +
                                ', '.join(extra))
        if fill_positions:
            self.fallback = dict((name, xyz) for name, (kind, xyz)
                                 in devices.items() if xyz is not None)
        for p in pics:
            if p['path'] and not os.path.isfile(p['path']):
                warnings.append('Picture not found: %s' % p['path'])
        self.layout = {'type': 'layout', 'walls': walls, 'pictures': pics,
                       'warnings': warnings,
                       'view': layout.get('view') or {},
                       'locked_devices': list(layout.get('locked_devices')
                                              or []),
                       # service icons of hosts, VLAN badges on cables
                       'icons': dict(layout.get('icons') or {}),
                       'vlan_tags': dict(layout.get('vlan_tags') or {}),
                       'cable_routes': dict(layout.get('cable_routes')
                                            or {}),
                       'source': layout.get('source', '')}
        if self._to_win is not None:
            self._to_win.put(self.layout)
        return self.layout

    # ------------------------------------------------------ process ----
    def start(self):
        ctx = mp.get_context('fork')           # Linux only, like Mininet
        self._to_win, self._from_win = ctx.Queue(), ctx.Queue()
        if self.layout:
            self._to_win.put(self.layout)
        self._to_win.put(self._data())
        self._proc = ctx.Process(target=_window_main,
                                 args=(self._to_win, self._from_win, self.cfg),
                                 daemon=True)
        self._proc.start()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        startup_progress(1, 'Ready', state='ready')
        return self

    def _data(self):
        data = snapshot(self.net, self.overrides, self.fallback)
        if self.hidden_nodes:
            data['nodes'] = [node for node in data['nodes'] if node['name'] not in self.hidden_nodes]
            data['links'] = [link for link in data['links'] if self.hidden_nodes.isdisjoint(link[:2])]
        if self.roam:
            data['roam'] = self.roam
        if self.api:
            data['api'] = self.api
        if self.runtime is not None:
            try:
                vs = self.runtime.viewer_state()
            except Exception:
                vs = {}
            if vs.get('clock'):
                data['clock'] = vs['clock']
            if vs.get('routes'):
                # a path (hundreds of points once smoothed) only when it
                # changed: sent on every update it slowed the viewer down
                # while routines walk; the window keeps the last one
                sent = self.__dict__.setdefault('_sent_paths', {})
                routes = {}
                for n, r in vs['routes'].items():
                    sig = tuple(map(tuple, r.get('path') or ()))
                    if sent.get(n) == sig:
                        r = dict(r, path=None, path_same=True)
                    else:
                        sent[n] = sig
                    routes[n] = r
                data['routes'] = routes
            if vs.get('heatmaps'):
                data['heatmaps'] = vs['heatmaps']
        try:
            data['traffic'] = self.meter.rates()
        except Exception:
            data['traffic'] = []
        now = time.time()
        if now - getattr(self, '_state_t', 0) >= STATE_S:
            self._state_t = now
            try:
                off = getattr(self.runtime, 'forced_off', ()) or ()
                self._states = station_activity(
                    self.net, data['traffic'], off,
                    self.__dict__.setdefault('_search', {}), now)
            except Exception:
                pass
        if getattr(self, '_states', None):
            data['sta_state'] = self._states
        return data

    def set_api(self, api):
        """Show the simulator API id and key in the status panel
        (simapi.serve() calls it)."""
        self.api = dict(api) if api else None

    def show_roam(self, station, message, candidates=()):
        self.roam = {'station': station, 'message': message, 'candidates': tuple(candidates)}

    def _notice(self, text):
        print('\n*** custom_gui: %s' % text)
        try:
            self._to_win.put({'type': 'notice', 'text': text})
        except Exception:
            pass

    def _node(self, name):
        return getattr(self.net, 'nameToNode', {}).get(name)

    def _clients(self):
        return list(getattr(self.net, 'stations', None) or []) + \
            list(getattr(self.net, 'cars', None) or [])

    @staticmethod
    def _busy(nodes):
        """Name of the first node whose shell is running a command (the
        Mininet CLI or the viewer's CLI terminal), or None. Mininet's
        node.cmd() is not thread-safe: two commands at once on one shell
        mix their output and can hang the CLI, so this thread waits."""
        for n in nodes:
            if n is not None and getattr(n, 'waiting', False):
                return n.name
        return None

    def _apply_move(self, name, x, y, z):
        node = self._node(name)
        if node is None:
            return
        involved = [node] + (self._clients() if node in (
            getattr(self.net, 'aps', None) or []) else [])
        if getattr(node, 'wintfs', None) and self._busy(involved):
            self._pending_moves[name] = (x, y, z)   # retried by _loop
            return
        self._pending_moves.pop(name, None)
        pos = '%.2f,%.2f,%.2f' % (x, y, z)
        if getattr(node, 'wintfs', None) and hasattr(node, 'setPosition'):
            try:
                node.setPosition(pos)          # Mininet-WiFi moves the node
                self.overrides.pop(name, None)
                self._synced = 0               # range rule on the next turn
                return
            except Exception as e:
                print('\n*** custom_gui: could not move %s (%s)' % (name, e))
        self.overrides[name] = (x, y, z)       # controllers, wired hosts...

    def _term(self, name):
        node = self._node(name)
        if node is None:
            return self._notice('no device called %s' % name)
        title = '%s - custom_gui' % name
        try:
            if shutil.which('xhost'):
                from mininet.term import makeTerm
                makeTerm(node, title=title)
            else:                       # Mininet's makeTerm needs xhost
                self._xterm(node, title)
            self._notice('terminal opened for %s' % name)
        except Exception as e:
            self._notice('could not open a terminal for %s (%s) - is xterm '
                         'installed?' % (name, e))

    @staticmethod
    def _xterm(node, title):
        """xterm in the node's namespace without xhost: root reaches the
        user's X server with the user's XAUTHORITY (sudo keeps SUDO_USER)."""
        if not shutil.which('xterm'):
            raise OSError('xterm not found')
        env = dict(os.environ, DISPLAY=os.environ.get('DISPLAY') or ':0')
        if not os.path.exists(env.get('XAUTHORITY') or ''):
            user = os.environ.get('SUDO_USER')
            home = os.path.expanduser('~%s' % user) if user else ''
            uid = os.environ.get('SUDO_UID')
            cands = [os.path.join(home, '.Xauthority')] if home else []
            if uid:
                run = '/run/user/%s' % uid
                try:
                    cands += [os.path.join(run, f) for f in os.listdir(run)
                              if 'auth' in f.lower()]
                except OSError:
                    pass
            for c in cands:
                if os.path.isfile(c):
                    env['XAUTHORITY'] = c
                    break
        node.popen(['xterm', '-title', title, '-e', 'env TERM=ansi bash'],
                   env=env)

    def _busy_notice(self, nodes):
        busy = self._busy(nodes)
        if busy:
            self._notice('%s is running a command: try again when the CLI '
                         'is idle' % busy)
        return busy

    def _assoc(self, sta, ap):
        node, apn = self._node(sta), self._node(ap)
        if node is None or apn is None:
            return self._notice('unknown device %s / %s' % (sta, ap))
        if self._busy_notice([node, apn]):
            return
        try:
            intf = list(node.wintfs.values())[0]
        except Exception:
            return self._notice('%s has no wireless interface' % sta)
        if os.path.exists('/var/run/wpa_supplicant/%s' % intf.name):
            # wpa_supplicant joins (an iw connect cannot do WPA / EAP);
            # say what really happened once it has had time
            try:
                wpa_rejoin(node, intf, target=apn)
            except Exception as e:
                return self._notice('could not ask %s to join %s (%s)'
                                    % (sta, ap, e))
            self._notice('%s: joining %s...' % (sta, ap))
            want = set(ap_bssids(apn))

            def check(left=16):
                try:
                    got = connected_bssid(run_command(
                        ['iw', 'dev', intf.name, 'link'], 2, node))
                except Exception:
                    got = None
                if got in want:
                    self._synced = 0                # badges, link line
                    return self._notice('%s associated with %s' % (sta, ap))
                if left:
                    return threading.Timer(0.5, check, (left - 1,)).start()
                self._notice('%s did not join %s%s' % (
                    sta, ap, ' (it joined another AP)' if got else
                    ' (out of range, or login refused: see the RADIUS log)'))
            threading.Timer(0.5, check).start()
            return
        try:
            node.setAssociation(apn, intf=intf.name)
            self._notice('%s associated with %s' % (sta, ap))
        except Exception as e:
            try:
                ssid = list(apn.wintfs.values())[0].ssid
                node.cmd('iw dev %s connect %s' % (intf.name, ssid))
                self._notice('%s: iw connect %s sent' % (sta, ssid))
            except Exception as e2:
                self._notice('could not associate %s with %s (%s / %s)'
                             % (sta, ap, e, e2))

    def _disassoc(self, sta):
        node = self._node(sta)
        if node is None:
            return self._notice('no device called %s' % sta)
        if self._busy_notice([node]):
            return
        try:
            intf = list(node.wintfs.values())[0]
            node.cmd('iw dev %s disconnect' % intf.name)
            self._notice('%s disconnected' % sta)
        except Exception as e:
            self._notice('could not disconnect %s (%s)' % (sta, e))

    # ----------------------------------------------- live configuration ----
    def _live(self, name, changes):
        """Change a running device (not saved anywhere)."""
        node = self._node(name)
        if node is None:
            return self._notice('no device called %s' % name)
        if self._busy_notice([node] + self._clients()):
            return
        try:
            wintf = list(node.wintfs.values())[0]
        except Exception:
            wintf = None
        wname = wintf.name if wintf is not None else None
        done, failed = [], []
        for k, v in changes.items():
            try:
                if k == 'position':
                    self._apply_move(name, *[float(c) for c in v])
                elif k == 'ip':
                    ip, _, plen = str(v).partition('/')
                    plen = int(plen or _prefix_len(node, wintf))
                    if wname:
                        node.setIP(ip, prefixLen=plen, intf=wname)
                    else:
                        node.setIP(ip, prefixLen=plen)
                elif k in ('range', 'txpower', 'antennaGain',
                           'antennaHeight', 'channel', 'mode'):
                    fn = {'range': 'setRange', 'txpower': 'setTxPower',
                          'antennaGain': 'setAntennaGain',
                          'antennaHeight': 'setAntennaHeight',
                          'channel': 'setChannel', 'mode': 'setMode'}[k]
                    val = v if k == 'mode' else (
                        int(float(v)) if k == 'channel' else float(v))
                    getattr(node, fn)(val, intf=wname)
                else:
                    raise ValueError('unknown setting')
                done.append('%s=%s' % (k, v))
            except Exception as e:
                failed.append('%s (%s)' % (k, e))
        self._notice('%s live: %s%s' % (
            name, ', '.join(done) or 'nothing changed',
            ('   FAILED: ' + '; '.join(failed)) if failed else ''))

    def _relink(self):
        """Re-evaluate every station's link (RSSI, association) after a
        wall moved. Waits while a station's shell is busy."""
        clients = self._clients()
        if not self._walls_dirty or self._busy(clients):
            return
        self._walls_dirty = False
        for sta in clients:
            try:
                sta.configLinks()
            except Exception as e:
                print('\n*** custom_gui: could not update %s (%s)'
                      % (sta.name, e))

    def _retry_pending(self):
        for name, xyz in list(self._pending_moves.items()):
            self._apply_move(name, *xyz)
        self._relink()

    def _live_tc(self, name, ifname, params):
        """bw (Mbit/s), delay, jitter, loss (%) on one interface."""
        node = self._node(name)
        if node is None:
            return
        if self._busy_notice([node]):
            return
        intf = getattr(node, 'nameToIntf', {}).get(ifname)
        p = dict((k, v) for k, v in params.items() if v not in (None, ''))
        for k in ('bw', 'loss'):                 # numbers for TCIntf
            if k in p:
                try:
                    p[k] = float(p[k])
                except ValueError:
                    return self._notice('%s must be a number' % k)
        try:
            intf.config(**p)                     # TCIntf (wired links)
            return self._notice('%s %s: %s' % (name, ifname, p))
        except Exception:
            pass
        try:
            netem = []
            if p.get('delay'):
                netem += ['delay', str(p['delay'])]
                if p.get('jitter'):
                    netem.append(str(p['jitter']))
            if p.get('loss') is not None:
                netem += ['loss', '%s%%' % p['loss']]
            if p.get('bw'):
                netem += ['rate', '%smbit' % p['bw']]
            out = node.cmd('tc qdisc replace dev %s root netem %s' % (
                ifname, ' '.join(netem) or 'delay 0ms'))
            self._notice('%s %s (netem): %s %s' % (name, ifname,
                                                   ' '.join(netem), out.strip()))
        except Exception as e:
            self._notice('traffic control on %s failed (%s)' % (ifname, e))

    def _save_view(self, cam):
        path = (self.layout or {}).get('source')
        if not path:
            return self._notice('no topology file loaded: the view can only '
                                'be saved with load_json(...)')
        try:
            with open(path) as fh:
                d = json.load(fh)
            d.setdefault('view', {})['saved'] = dict(
                cam, by='custom_gui', time=time.strftime('%Y-%m-%dT%H:%M:%S'))
            atomic_write(path, json.dumps(d, indent=2) + '\n')  # same owner
            self.layout.setdefault('view', {})['saved'] = d['view']['saved']
            self._notice('view saved in %s (the editor can restore it)' %
                         os.path.basename(path))
        except Exception as e:
            self._notice('could not save the view (%s)' % e)

    # ------------------------------------------------- CLI terminal ----
    def _cli_worker(self):
        while True:
            line = self._cli_q.get()
            if line is None:
                return
            self._cli_exec(line)

    def _cli_exec(self, line):
        """Run one Mininet CLI command and stream its output back."""
        import logging
        import tempfile
        out = self._to_win

        def send(text):
            if text:
                text = text.replace('\r\n', '\n').replace('\r', '')
                out.put({'type': 'cli_out', 'text': text})

        class Handler(logging.Handler):
            def emit(self, record):
                try:
                    send(record.getMessage())
                except Exception:
                    pass

        cmd = line.strip()
        if cmd in EXIT_WORDS:
            send('closing the simulation...\n')
            out.put({'type': 'cli_done'})
            out.put(None)
            self.exit_cli('exit typed in the viewer CLI')
            return
        if cmd == 'sh' or cmd.startswith('sh '):
            # Mininet's "sh" writes straight to the terminal, where this
            # window can't see it: run it here and stream the output
            try:
                self._cli_shell(cmd[2:].strip(), send)
            finally:
                out.put({'type': 'cli_done'})
            return
        lg = None
        h = Handler()
        try:
            from mininet.log import lg
            if self._cli is None:
                try:
                    from mn_wifi.cli import CLI
                except ImportError:
                    from mininet.cli import CLI
                fd, empty = tempfile.mkstemp(suffix='.cli')
                os.close(fd)
                try:
                    self._cli = CLI(self.net, script=empty)   # batch: returns
                finally:
                    os.remove(empty)
            lg.addHandler(h)
            # Only this thread's prints go to the window: the main CLI and
            # every other thread keep writing to the real terminal.
            real = sys.stdout
            sys.stdout = _ThreadStdout(real, threading.current_thread(), send)
            try:
                self._cli.onecmd(cmd)
            finally:
                sys.stdout = real
        except Exception as e:
            send('error: %s\n' % e)
        finally:
            if lg is not None:
                lg.removeHandler(h)
            out.put({'type': 'cli_done'})

    @staticmethod
    def _cli_shell(command, send, timeout=120):
        """'sh <command>' in the main namespace, output shown in the GUI."""
        import subprocess
        if not command:
            return send('usage: sh <shell command>\n')
        try:
            p = subprocess.Popen(command, shell=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
        except OSError as e:
            return send('error: %s\n' % e)
        timer = threading.Timer(timeout, p.kill)
        timer.start()
        try:
            for raw in iter(p.stdout.readline, b''):
                send(raw.decode('utf-8', 'replace'))
            code = p.wait()
        finally:
            timer.cancel()
        if code < 0:
            send('(stopped after %d s)\n' % timeout)
        elif code:
            send('(exit code %d)\n' % code)

    def _tools(self):
        """The tool / add-on runner (libs/tools.py), on the simulator API
        (simapi runtime when it runs, else a local one), each call under
        NODE_LOCK like the API's own worker."""
        if getattr(self, '_runner', None) is None:
            rt = self.runtime or Runtime(self.net, gui=self)

            class Locked(object):          # one node command at a time
                def __getattr__(_, name):
                    fn = getattr(rt, name)
                    if not callable(fn):
                        return fn

                    def call(*a, **k):
                        with NODE_LOCK:
                            return fn(*a, **k)
                    return call
            self._runner = Runner(Locked(), lambda key, text:
                                        self._to_win.put({'type': 'tool_out',
                                                          'key': key,
                                                          'text': text}))
        return self._runner

    def _tool(self, op, arg=None, args=None):
        run = self._tools()
        if op == 'list':
            self._to_win.put({'type': 'tools', 'items': list_tools()})
        elif op == 'run':
            run.run(arg, **(args or {}))
        elif op == 'stop':
            run.stop(arg)
        elif op == 'new':
            path = new_addon(arg or 'My add-on')
            self._to_win.put({'type': 'tool_out', 'key': 'new',
                              'text': 'Created %s: edit it, then Refresh.'
                                      % path})
            self._to_win.put({'type': 'tools', 'items': list_tools()})

    def _handle(self, msg):
        kind = msg[0]
        if kind == 'tool':                # runs in its own thread
            return self._tool(*msg[1:])
        if kind == 'routines':
            rt = self.runtime
            if rt is None:
                return self._to_win.put({'type': 'tool_out', 'key': 'routines',
                                         'text': 'No simulator API: no '
                                                 'routines to play.'})
            if msg[1] == 'seek':
                try:
                    if msg[2] == RT_ALL:
                        for n in list(rt.routines):
                            rt.seek_routine(n, msg[3])
                        return
                    rt.seek_routine(msg[2], msg[3])
                except Exception as e:
                    print('*** routines: seek %s: %s' % (msg[2], e),
                          flush=True)
                return
            if msg[1] == 'auto':
                names = rt.set_routines_auto(bool(msg[2]))
                return self._to_win.put({
                    'type': 'tool_out', 'key': 'routines',
                    'text': 'Auto routines %s: %s' % (
                        'on' if msg[2] else 'off (paused)',
                        ', '.join(names) or 'none')})
            names = rt.play_routines() if msg[1] == 'play' \
                else rt.stop_routine()
            return self._to_win.put({'type': 'tool_out', 'key': 'routines',
                                     'text': 'Routines %s: %s' % (
                                         'played' if msg[1] == 'play'
                                         else 'stopped',
                                         ', '.join(names) or 'none')})
        if kind == 'live':
            return self._live(msg[1], msg[2])
        if kind == 'live_tc':
            return self._live_tc(msg[1], msg[2], msg[3])
        if kind == 'save_view':
            return self._save_view(msg[1])
        if kind == 'cli':
            if msg[1].strip() in EXIT_WORDS:     # even while a command runs
                self._to_win.put(None)
                return self.exit_cli('exit typed in the viewer CLI')
            if self._cli_thread is None:
                self._cli_thread = threading.Thread(target=self._cli_worker,
                                                    daemon=True)
                self._cli_thread.start()
            return self._cli_q.put(msg[1])
        if kind == 'move' and self.allow_move:
            self._apply_move(*msg[1:])
        elif kind == 'wall_move' and self.layout:
            i, x, y = msg[1:]
            if 0 <= i < len(self.layout['walls']):
                w = self.layout['walls'][i]
                w.update(x=x, y=y)
                # Move the wall Mininet-WiFi applies too, then let every
                # station recompute its RSSI against the new wall position.
                if update_active_wall(w['name'], x=x, y=y):
                    self._walls_dirty = True
                    self._relink()
        elif kind == 'pic_move' and self.layout:
            i, x, y = msg[1:]
            if 0 <= i < len(self.layout['pictures']):
                self.layout['pictures'][i].update(x=x, y=y)
        elif kind == 'term':
            self._term(msg[1])
        elif kind == 'assoc':
            self._assoc(msg[1], msg[2])
        elif kind == 'disassoc':
            self._disassoc(msg[1])
        elif kind == 'addon_decision' and self.runtime is not None:
            self.runtime.addon_decision(msg[1], bool(msg[2]))
        elif kind == 'addon_invoke' and self.runtime is not None:
            self.runtime.addon_invoke(msg[1], msg[2])
        elif kind == 'addon_close' and self.runtime is not None:
            self.runtime.addon_user_close(msg[1])
        elif kind == 'autoconnect':
            node = self._node(msg[1])
            if node is None:
                return self._notice('no device called %s' % msg[1])
            set_manual(node, not msg[2])
            self._state_t = 0                   # badge on the next turn
            self._notice('%s: auto-connect %s' % (
                msg[1], 'on' if msg[2] else 'off (joins only when told)'))

    def _loop(self):
        last = None
        while not self._stop.is_set():
            # 1) requests from the window; of the moves of one device only
            # the latest counts (a drag sends ~7 a second: applying each in
            # turn made the simulator fall behind and the device jump back)
            msgs, moves = [], {}
            while True:
                try:
                    msg = self._from_win.get_nowait()
                except queue.Empty:
                    break
                except (EOFError, OSError):
                    break
                if msg and msg[0] == 'move':
                    if msg[1] not in moves:
                        msgs.append(msg[1])
                    moves[msg[1]] = msg
                else:
                    msgs.append(msg)
            for msg in msgs:
                if isinstance(msg, str):
                    msg = moves[msg]
                try:
                    with NODE_LOCK:            # never beside an API call
                        self._handle(msg)
                except Exception as e:         # keep serving the window
                    self._notice('request %s failed (%s)' % (msg[0], e))
            with NODE_LOCK:
                self._retry_pending()
                now = time.monotonic()
                if now - getattr(self, '_synced', 0) >= ASSOC_SYNC_S:
                    self._synced = now
                    try:                       # range rule, then records
                        enforce_range(self.net)
                        sync_associations(self.net)
                    except Exception:
                        pass
            # 2) send fresh data if something changed
            if not self._proc.is_alive():      # window was closed
                self.closed.set()
                if self.exit_on_close and not self._stop.is_set():
                    self.exit_cli('the viewer window was closed')
                return
            try:
                data = self._data()
                if data != last:
                    self._to_win.put(data)
                    last = data
            except Exception:
                pass
            self._stop.wait(self.refresh)

    # ------------------------------------------------------ shutdown ----
    def wait(self, timeout=None):
        """Block until the window is closed (returns True when it is)."""
        return self.closed.wait(timeout)

    def exit_cli(self, reason='closing'):
        """Make the Mininet CLI running in the main thread exit, as if
        "exit" had been typed in it: your script then goes on with
        gui.stop() / net.stop() and everything closes."""
        if self._exiting:
            return
        self._exiting = True
        threading.Thread(target=self._exit_worker, args=(reason,),
                         daemon=True).start()

    def _exit_worker(self, reason):
        main = threading.main_thread()
        if not main.is_alive():
            return
        cli = _main_cli(main)
        for _ in range(10):                    # the CLI may be starting
            if cli is not None or _in_wait(main):
                break
            time.sleep(0.2)
            cli = _main_cli(main)
        if cli is None:
            if _in_wait(main):
                return                         # gui.wait() returns by itself
            print('\n*** custom_gui: %s - no Mininet CLI running, sending '
                  'Ctrl+C to your script' % reason, flush=True)
            return _interrupt(main)
        print('\n*** custom_gui: %s - sending "exit" to the Mininet CLI'
              % reason, flush=True)
        if _type_into_stdin('exit\n') and _left(main, cli, 3.0):
            return
        try:                                   # plan B: Ctrl+C + no new loop
            cli.cmdloop = lambda *a, **k: None
        except Exception:
            pass
        _interrupt(main)
        if not _left(main, cli, 3.0):
            print('*** custom_gui: the CLI did not exit, type "exit" in it',
                  flush=True)

    def stop(self):
        self._stop.set()
        if self._proc is not None and self._proc.is_alive():
            self._to_win.put(None)
            self._proc.join(2)
            if self._proc.is_alive():
                self._proc.terminate()


# ==========================================================================
# Part 4 - the window (separate process, Tkinter only)
# ==========================================================================

# The shared UI toolkit (themes, ribbon, device tree, picture adjustments,
# icons) is imported from ui_common.py at the top of this file.


KIND_LABEL = {'ap': 'access point', 'sta': 'station', 'car': 'car',
              'ctrl': 'controller', 'switch': 'switch', 'host': 'host'}
CLIENT_KINDS = ('sta', 'car')
VIEW_ICONS = {'Controls (F1)': 'help', 'Search (Ctrl+K)': 'search',
              'GPU view': 'gpu'}
PKT_SPEEDS = [('Real time (1x)', 1.0), ('Slowed 0.5x', 0.5),
              ('Slowed 0.25x', 0.25), ('Slowed 0.1x', 0.1),
              ('Slowed 0.05x', 0.05), ('Paused', 0.0)]
PKT_MULTS = [('x0.01', 0.01), ('x0.1', 0.1), ('x0.25', 0.25), ('x0.5', 0.5),
             ('x1', 1.0), ('x2', 2.0), ('x5', 5.0), ('x10', 10.0)]
PKT_TRAVEL = 0.45          # seconds of "real time" a dot takes on a link
PKT_MAX_RATE = 40.0        # dots per second per link, at most


def _safe_color(c, default='#999999'):
    c = str(c or '')
    if len(c) == 7 and c[0] == '#':
        try:
            int(c[1:], 16)
            return c
        except ValueError:
            pass
    return default


def _g(v):
    try:
        return '%g' % round(float(v), 2)
    except (TypeError, ValueError):
        return str(v)


def _rate(pps, bps):
    if bps >= 1e6:
        b = '%.1f MB/s' % (bps / 1e6)
    elif bps >= 1e3:
        b = '%.1f kB/s' % (bps / 1e3)
    else:
        b = '%d B/s' % bps
    return '%s pkt/s, %s' % (_g(pps), b)


MOTION_MODES = [('smooth', 'Smooth'), ('instant', 'Instant (no animations)')]
TITLEBAR_MODES = [('custom', 'Custom (compact)'), ('system', 'System')]
IDLE_MS, BACKGROUND_MS = 250, 600       # tick when nothing moves / unfocused


class _Window(object):
    HIT = 16           # px radius for clicking a node

    def __init__(self, inq, outq, cfg):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.inq, self.outq, self.cfg = inq, outq, cfg
        self.props = Properties('gui')
        theme = cfg.get('theme') or self.props.get('ui', 'theme', 'light')
        if theme not in THEMES:
            theme = 'light'
        C.clear()
        C.update(THEMES[theme])
        self.data = {'nodes': [], 'links': [], 'traffic': []}
        self.layout = {'walls': [], 'pictures': [], 'warnings': [],
                       'locked_devices': []}
        self.local = {}            # name -> (xyz, until_time) while dragging
        self.auto_pos = {}         # auto-placed controllers
        self.hits, self.wall_hits = [], []
        self.hover = self.hover_wall = None
        self.mouse = (0, 0)
        self.drag = None
        self.t0 = time.time()
        self.fitted = False
        self.user_view = False     # becomes True once you rotate/pan/zoom
        self.pic_src, self.pic_tk, self.pic_raw = {}, {}, {}
        self.selected = None       # device chosen in the devices list
        self.sel_item = None       # ('wall' | 'pic', index)
        self.dots, self.acc = [], {}
        self.sim_t, self.last_frame = 0.0, time.time()
        self.notice = ('', 0)
        self.tree, self.details = None, {}
        self._tree_t = 0
        self._anim_fns, self._pkt_drawn, self._status_t = [], False, 0.0

        # camera
        self.yaw, self.pitch = math.radians(-30), math.radians(55)
        self.scale, self.pan = 1.0, [0.0, 0.0]
        self.target = (0.0, 0.0, 0.0)

        root = self.root = tk.Tk(className=APP_CLASS)
        set_app_icon(root)
        apply_ui_scale(root, self.props.get('ui', 'scale', '100%'))
        root.title(cfg['title'])
        root.configure(bg=C['bar'])
        style_ttk(root)
        Motion.load()
        self.v_motion = tk.StringVar(value=Motion.mode)
        self.v_motion.trace_add('write', lambda *a: (
            Motion.set(self.v_motion.get()),
            self.toasts.show('Animations: %s.' % self.v_motion.get())))
        self.v_titlebar = tk.StringVar(
            value='custom')      # always the app's own title bar
        self.v_gpu_pause = tk.BooleanVar(
            value=self.props.get('ui', 'gpu_pauses_canvas', True))
        self.v_guide = tk.BooleanVar(value=self.props.get('ui', 'guide',
                                                          True))
        self.props.bind('ui', [('gpu_pauses_canvas', self.v_gpu_pause),
                               ('guide', self.v_guide)])
        self.titlebar = None
        if self.v_titlebar.get() == 'custom':
            self.titlebar = TitleBar(tk, root, cfg['title'],
                                            self.on_close,
                                            on_search=self.open_palette)
            if not self.titlebar.active:
                self.titlebar = None
        self.toasts = Toasts(root)
        self.gl = None
        self.decl, self.lod = Declutter(), 3     # labels (see redraw)
        self.label_mode = tk.StringVar(
            value=self.props.get('ui', 'label_mode', 'auto'))
        self.props.bind('ui', [('label_mode', self.label_mode)])
        self._focused = True
        root.bind('<FocusIn>', lambda e: setattr(self, '_focused', True))
        root.bind('<FocusOut>', lambda e: setattr(self, '_focused', False))
        w, h = cfg['size']
        V = tk.BooleanVar
        self.v_ranges, self.v_outline = V(value=True), V(value=False)
        self.v_sphere, self.v_anim = V(value=True), V(value=True)
        self.v_labels, self.v_walls = V(value=True), V(value=True)
        self.v_pics, self.v_badges = V(value=True), V(value=True)
        self.v_pkts, self.v_rates = V(value=True), V(value=False)
        self.v_locks = V(value=False)
        self.v_links = V(value=True)
        self.v_wall_names = V(value=False)      # name, material, dB
        self.v_activity = V(value=True)         # station activity badges
        self.v_sta_text = V(value=False)        # their status text
        self.v_vlan_tags = V(value=True)        # VLANs on cables
        self.cli_win, self.live_wins = None, {}
        self.view_applied = False
        self.v_dark = V(value=theme == 'dark')
        self.wall_mode_label = tk.StringVar(value=WALL_MODES[1][1])
        self.pkt_speed = tk.StringVar(value=PKT_SPEEDS[0][0])
        self.pkt_mult = tk.StringVar(value='x1')
        self.tip_mode = tk.StringVar(value='basic')
        self.props.bind('ui', [
            ('ranges', self.v_ranges), ('outline', self.v_outline),
            ('sphere', self.v_sphere), ('animation', self.v_anim),
            ('labels', self.v_labels), ('walls', self.v_walls),
            ('wall_names', self.v_wall_names),
            ('activity', self.v_activity), ('status_text', self.v_sta_text),
            ('vlan_tags', self.v_vlan_tags),
            ('pictures', self.v_pics), ('badges', self.v_badges),
            ('links', self.v_links), ('packets', self.v_pkts),
            ('rates', self.v_rates), ('respect_locks', self.v_locks),
            ('wall_mode', self.wall_mode_label),
            ('packet_speed', self.pkt_speed), ('packet_mult', self.pkt_mult),
            ('tooltips', self.tip_mode)])
        # navigation, accessibility, performance: same code and settings
        # names as the editor (ui_common.py), kept in profile/gui.ini
        self.nav_mode = tk.StringVar(value='mouse')
        self.v_navpad, self.v_fps = V(value=True), V(value=False)
        self.ui_scale = tk.StringVar(value='100%')
        self.quality = tk.StringVar(value='auto')
        self.v_camsave = V(value=False)
        self.props.bind('input', [('mode', self.nav_mode),
                                  ('nav_buttons', self.v_navpad)])
        self.props.bind('ui', [('scale', self.ui_scale)])
        self.props.bind('performance', [('quality', self.quality),
                                        ('show_fps', self.v_fps)])
        self.props.bind('camera', [('remember', self.v_camsave)])
        self.perf = Perf(self.quality.get())
        self.quality.trace_add('write', lambda *a: (
            self.perf.set_mode(self.quality.get()), self.redraw()))
        self.navpad = _NavPad(self)
        self.longpress = _LongPress(self)
        self.cam_saver = _CamSaver(self)
        geo = self.props.get('window', 'geometry', '')
        if geo:
            root.geometry(geo)
        root.protocol('WM_DELETE_WINDOW', self.on_close)
        self.build_ribbon()
        tab = self.props.get('window', 'ribbon_tab', 'View')
        if tab in self.ribbon.tabs:
            self.ribbon.select(tab)
        if self.props.get('window', 'ribbon_collapsed', False):
            self.ribbon.toggle()
        self.guide = Guide(tk, root, self.guide_steps,
                                  self.guide_action)
        if self.v_guide.get():
            self.guide.frame.pack(side='top', fill='x')
        else:
            self.guide.visible = False

        self.status = tk.Label(root, anchor='nw', justify='left', padx=10,
                               pady=4, bg=C['bar'], fg=C['text'], height=6,
                               font=FONT)
        self.status.pack(side='bottom', fill='x')
        self.canvas = tk.Canvas(root, width=w, height=h, bg=C['bg'],
                                highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)

        cv = self.canvas
        cv.bind('<Configure>', self.on_resize)
        cv.bind('<ButtonPress-1>', self.on_press)
        cv.bind('<B1-Motion>', self.on_drag)
        cv.bind('<ButtonRelease-1>', self.on_release)
        for b in ('2', '3'):            # right / middle drag: pan; click: menu
            cv.bind('<ButtonPress-%s>' % b, self.on_pan_start)
            cv.bind('<B%s-Motion>' % b, self.on_pan)
            cv.bind('<ButtonRelease-%s>' % b, self.on_pan_end)
        cv.bind('<Motion>', self.on_motion)
        cv.bind('<Leave>', lambda e: (self.set_hover(None, None),
                                      self._nav_hover(None)))
        cv.bind('<Double-Button-1>', self.on_double)
        bind_navigation(self, cv)       # wheel, touchpad (ui_common.py)
        for key, fn in (('t', self.view_top), ('3', self.view_3d),
                        ('f', self.fit), ('d', self.open_tree),
                        ('c', self.open_cli)):
            root.bind('<Key-%s>' % key, lambda e, f=fn: f())
        for key, var in (('s', self.v_sphere), ('a', self.v_anim),
                         ('w', self.v_walls), ('p', self.v_pics),
                         ('k', self.v_pkts)):
            root.bind('<Key-%s>' % key, lambda e, v=var: (v.set(not v.get()),
                                                          self.on_toggle()))
        root.bind('<Control-F1>', lambda e: self.ribbon.toggle())
        root.bind('<Key>', self.on_key)  # camera keys (arrows, + / -, Home)
        for seq in ('<Control-k>', '<Control-K>', '<Control-space>'):
            root.bind(seq, lambda e: (self.open_palette(), 'break')[1])
        root.bind('<F1>', lambda e: self.show_controls())
        # F2 / F3, or Y / I where F-keys are brightness / media keys
        for seq in ('<F2>', '<Key-y>', '<Key-Y>'):
            root.bind(seq, lambda e: self.copy_api_key())
        for seq in ('<F3>', '<Key-i>', '<Key-I>'):
            root.bind(seq, lambda e: self.copy_wifi_command())
        root.bind('<Shift-F10>', lambda e: self.menu_for_selection())
        self.on_toggle()
        root.after(50, self.tick)
        root.after(400, lambda: self.send(('tool', 'list')))

    # ---------------------------------------------------------- ribbon ----
    def _btn(self, parent, text, cmd, width=None, side='left', accent=False):
        b = flat_button(self.tk, parent, text, cmd, accent=accent,
                               icon_name=VIEW_ICONS.get(text), width=width,
                               compact=True)
        b.pack(side=side, padx=2, pady=1)
        return b

    def _check(self, parent, text, var, cmd=None, side='left'):
        c = self.tk.Checkbutton(parent, text=text, variable=var, bg=C['bar'],
                                fg=C['text'], selectcolor=C['btn'],
                                activebackground=C['bar'],
                                activeforeground=C['text'],
                                highlightthickness=0,
                                font=('TkDefaultFont', 9),
                                command=cmd or self.on_toggle)
        c.pack(side=side, padx=2, anchor='w')
        return c

    def build_ribbon(self):
        tk, ttk = self.tk, self.ttk
        rb = self.ribbon = _Ribbon(tk, self.root)
        rb.frame.pack(fill='x')

        def rows(g):
            r1, r2 = tk.Frame(g, bg=C['bar']), tk.Frame(g, bg=C['bar'])
            r1.pack(anchor='w')
            r2.pack(anchor='w')
            return r1, r2

        def combo(parent, var, values, width):
            cb = ttk.Combobox(parent, textvariable=var, values=values,
                              state='readonly', width=width)
            cb.pack(side='left', padx=2)
            cb.bind('<<ComboboxSelected>>', lambda e: (
                self.on_toggle(), self.canvas.focus_set()))
            return cb

        vt = rb.tab('View')
        g = rb.group(vt, 'CAMERA')
        r1, r2 = rows(g)
        self._btn(r1, '3D view', self.view_3d, width=8)
        self._btn(r1, 'Top view', self.view_top, width=8)
        self._btn(r2, 'Fit', self.fit, width=8)
        self._btn(r2, 'Saved view', self.restore_view, width=8)
        self._btn(r1, 'Save view', self.save_view, width=8)
        g = rb.group(vt, 'WALLS IN FRONT OF THE CAMERA')
        self.cb_mode = combo(g, self.wall_mode_label,
                             [l for _, l in WALL_MODES], 24)
        g = rb.group(vt, 'THEME')
        self._check(g, 'Dark mode', self.v_dark, self.toggle_theme)

        st = rb.tab('Show')
        g = rb.group(st, 'RANGES')
        r1, r2 = rows(g)
        self.cb_ranges = self._check(r1, 'Ranges', self.v_ranges)
        self.cb_outline = self._check(r1, 'outline only', self.v_outline)
        self._check(r2, 'Sphere', self.v_sphere)
        g = rb.group(st, 'SCENE')
        r1, r2 = rows(g)
        self._check(r1, 'Labels', self.v_labels)
        labels_row = r1                  # label-mode box added below
        self._check(r1, 'Links', self.v_links)
        self._check(r1, 'Walls', self.v_walls)
        self._check(r2, 'Wall names', self.v_wall_names)
        self._check(r2, 'Pictures', self.v_pics)
        self._check(r2, 'Animation', self.v_anim)
        g = rb.group(st, 'ACCESS POINTS')
        self._check(g, 'Connected devices badge', self.v_badges)
        self._check(g, 'Station activity badges', self.v_activity)
        self._check(g, 'Station status text', self.v_sta_text)
        self._check(g, 'VLAN labels on cables', self.v_vlan_tags)

        pt = rb.tab('Packets')
        g = rb.group(pt, 'LIVE TRAFFIC  (K)')
        r1, r2 = rows(g)
        self._check(r1, 'Show packets', self.v_pkts)
        self._check(r2, 'Rates on links', self.v_rates)
        g = rb.group(pt, 'SPEED')
        combo(g, self.pkt_speed, [l for l, _ in PKT_SPEEDS], 14)
        g = rb.group(pt, 'MULTIPLIER  (dots per packet)')
        combo(g, self.pkt_mult, [l for l, _ in PKT_MULTS], 7)
        g = rb.group(pt, 'NOW')
        self.lbl_rate = tk.Label(g, text='no traffic', bg=C['bar'],
                                 fg=C['muted'], width=30, anchor='w',
                                 font=('TkDefaultFont', 9))
        self.lbl_rate.pack()

        self.build_routines_tab(rb, rows)
        tt = rb.tab('Tools')
        g = rb.group(tt, 'DEVICES  (D)')
        r1, r2 = rows(g)
        self._btn(r1, 'Devices list', self.open_tree, width=12, accent=True)
        self._btn(r2, 'Live config...', self.live_for_selected, width=12)
        g = rb.group(tt, 'MININET')
        self._btn(g, 'CLI terminal', self.open_cli, width=12, accent=True)
        g = rb.group(tt, 'TOOLTIPS')
        for val, text in (('basic', 'Basic'), ('advanced', 'Advanced')):
            tk.Radiobutton(g, text=text, value=val, variable=self.tip_mode,
                           bg=C['bar'], fg=C['text'], selectcolor=C['btn'],
                           activebackground=C['bar'],
                           activeforeground=C['text'], highlightthickness=0,
                           command=self.redraw).pack(side='left', padx=2)
        g = rb.group(tt, 'LOCKS')
        self._check(g, 'Respect device locks of the file', self.v_locks)
        g = rb.group(tt, 'MEASURE & TEST')
        r1, r2 = rows(g)
        self._btn(r1, 'Measure all', lambda: self.run_tool('measure'),
                  width=11, accent=True)
        self._btn(r1, 'Wall cost', lambda: self.run_tool('walls'), width=10)
        self._btn(r2, 'Roaming test', lambda: self.run_tool(
            'roaming', {'station': self.selected} if self.selected and
            self.node(self.selected) and self.node(self.selected)['kind']
            in CLIENT_KINDS else None), width=11)
        self._btn(r2, 'Output', self.show_tool_output, width=10)
        g = rb.group(tt, 'ADD-ONS  (your scripts in src/top/addons)')
        r1, r2 = rows(g)
        self.addon_var = tk.StringVar()
        self.addon_box = ttk.Combobox(r1, textvariable=self.addon_var,
                                      state='readonly', width=26)
        self.addon_box.pack(side='left', padx=2)
        self._btn(r1, 'Run', self.run_addon, width=6, accent=True)
        self._btn(r2, 'Stop', lambda: self.send(
            ('tool', 'stop', self.addon_key())), width=6)
        self._btn(r2, 'New...', self.new_addon, width=6)
        self._btn(r2, 'Refresh', lambda: self.send(('tool', 'list')),
                  width=7)
        self.tool_items, self.tool_win = [], None

        def pair_combo(parent, var, pairs, width, after=None):
            shown = tk.StringVar(value=label_of(pairs, var.get()))
            cb = ttk.Combobox(parent, textvariable=shown, state='readonly',
                              values=[l for _, l in pairs], width=width)
            cb.pack(side='left', padx=2)

            def picked(e=None):
                var.set(key_of(pairs, shown.get()))
                if after:
                    after()
                self.canvas.focus_set()
            cb.bind('<<ComboboxSelected>>', picked)
            var.trace_add('write', lambda *a: shown.set(
                label_of(pairs, var.get())))
            return cb

        pair_combo(labels_row, self.label_mode, LABEL_MODES, 20,
                   after=self.redraw)
        stt = rb.tab('Settings')
        g = rb.group(stt, 'NAVIGATION')
        r1, r2 = rows(g)
        pair_combo(r1, self.nav_mode, NAV_MODES, 10)
        self._check(r2, 'On-screen buttons', self.v_navpad)
        g = rb.group(stt, 'PERFORMANCE')
        r1, r2 = rows(g)
        tk.Label(r1, text='quality:', bg=C['bar'], fg=C['muted'],
                 font=('TkDefaultFont', 8)).pack(side='left')
        pair_combo(r1, self.quality, QUALITY_LABELS, 15)
        self._check(r2, 'Show frame time', self.v_fps)
        g = rb.group(stt, 'UI SIZE  (after a restart)')
        pair_combo(g, self.ui_scale, [(v, v) for v in UI_SCALES], 6,
                   after=lambda: setattr(self, 'notice', (
                       'UI size %s: restart the viewer to apply it'
                       % self.ui_scale.get(), time.time() + 6)))
        g = rb.group(stt, 'CAMERA')
        self._check(g, 'Remember in the topology file', self.v_camsave)
        g = rb.group(stt, 'MOTION')
        r1, r2 = rows(g)
        pair_combo(r1, self.v_motion, MOTION_MODES, 16)
        self._check(r2, 'Next-step guide', self.v_guide,
                    cmd=lambda: self.guide.set_visible(self.v_guide.get()))
        g = rb.group(stt, 'WINDOW & GPU')
        r1, r2 = rows(g)
        self._btn(r2, 'GPU view', self.toggle_gpu, width=10)
        self._check(r2, 'Pause canvas', self.v_gpu_pause, cmd=lambda: None)
        g = rb.group(stt, 'HELP')
        r1, r2 = rows(g)
        self._btn(r1, 'Controls (F1)', self.show_controls, width=13)
        self._btn(r2, 'Search (Ctrl+K)', self.open_palette, width=13)

    def on_toggle(self):
        if self.v_ranges.get():
            self.cb_outline.pack(side='left', after=self.cb_ranges)
        else:
            self.cb_outline.pack_forget()
        self.cb_mode.config(state='readonly' if self.v_walls.get()
                            else 'disabled')
        if not self.v_pkts.get():
            self.dots = []
        self.redraw()

    def toggle_theme(self):
        name = 'dark' if self.v_dark.get() else 'light'
        self.toasts.show('%s mode.' % name.capitalize())
        apply_theme(self.root, name)
        self.props.set('ui', 'theme', name)
        self.props.save()
        if self.tree and self.tree.alive:
            self.tree.refresh()
        self.redraw()

    def wall_mode(self):
        lab = self.wall_mode_label.get()
        for k, l in WALL_MODES:
            if l == lab:
                return k
        return 'solid'

    def on_resize(self, e):
        self._wh = (max(e.width, 200), max(e.height, 200))
        if self.user_view or not self.placed():
            self.redraw()
        else:
            self.fit(False)            # keep the network centred until you move the view

    # ------------------------------------------------------------ data ----
    def tick(self):
        changed = False
        try:
            while True:
                item = self.inq.get_nowait()
                if item is None:
                    self.on_close()            # keeps the window settings
                    return
                if isinstance(item, dict) and item.get('type') == 'layout':
                    self.layout = item
                    self.pic_src, self.pic_tk = {}, {}
                    visibility = (item.get('view') or {}).get('visibility') or {}
                    for key, toggle in (('pictures', self.v_pics), ('walls', self.v_walls)):
                        if isinstance(visibility.get(key), bool):
                            toggle.set(visibility[key])
                    if not self.user_view:
                        self.fitted = False
                elif isinstance(item, dict) and item.get('type') == 'cli_out':
                    if self.cli_win:
                        self.cli_win.append(item.get('text', ''))
                    continue
                elif isinstance(item, dict) and item.get('type') == 'cli_done':
                    if self.cli_win:
                        self.cli_win.done()
                    continue
                elif isinstance(item, dict) and item.get('type') == 'tools':
                    self.set_tools(item.get('items') or [])
                    continue
                elif isinstance(item, dict) and item.get('type') == 'tool_out':
                    self.tool_out(item.get('key', ''), item.get('text', ''))
                    continue
                elif isinstance(item, dict) and str(item.get('type', '')
                                                    ).startswith('addon_'):
                    self.addon_message(item)
                    continue
                elif isinstance(item, dict) and item.get('type') == 'notice':
                    self.notice = (item.get('text', ''), time.time() + 8)
                else:
                    old = self.data
                    self.data = item
                    self.data.setdefault('traffic', [])
                    olds = old.get('routes') or {}
                    for n, r in (item.get('routes') or {}).items():
                        if r.get('path_same'):  # unchanged: keep our copy
                            r['path'] = (olds.get(n) or {}).get('path') or []
                    self.update_rate_label()
                    if not self.v_rates.get() and _without_traffic(item) == \
                            _without_traffic(old):
                        continue    # only rates changed: the packet layer shows it
                changed = True
        except queue.Empty:
            pass
        except (EOFError, OSError):
            pass
        now = time.time()
        dt, self.last_frame = min(now - self.last_frame, 0.5), now
        self.update_packets(dt)
        if changed and not self.fitted and self.placed():
            cam = (self.layout.get('view') or {}).get('last')
            if not self.view_applied and cam and apply_camera(self, cam):
                self.view_applied = True        # where the editor left it
                self.redraw()
            else:
                self.fit()
            self.fitted = True
            self.root.after(700, self.cam_saver.arm)   # initial camera set
        gpu_only = self.gl is not None and self.v_gpu_pause.get()
        if gpu_only:
            pass                                # the GPU view draws
        elif changed or self.drag or self.gliding(now):
            self.redraw()
            self._pkt_drawn = bool(self.dots)
        elif self.v_anim.get():
            self.animate()
            self._pkt_drawn = bool(self.dots)
        elif self.dots or self._pkt_drawn:     # last frame clears the dots
            self.animate(('pkt',))
            self._pkt_drawn = bool(self.dots)
        if now - self._status_t > 0.5:          # notices expire on time
            self._status_t = now
            self.update_status(self.positions(),
                               dict((n['name'], n) for n in self.data['nodes']))
            self.guide.refresh()
            self._rt_refresh()
        if changed and self.tree and self.tree.alive and \
                now - self._tree_t > 1.0:
            self._tree_t = now
            self.tree.refresh()
        # frame rate follows the quality level (30 / 20 / 12 fps); with
        # nothing moving, or the window in the background, tick slower
        delay = max(20, int(1000 / self.perf.q('fps')))
        busy = changed or self.drag or self.dots or (
            self.v_anim.get() and not gpu_only)
        if not busy:
            delay = max(delay, IDLE_MS)
        if not self._app_focused() and not changed and not self.drag:
            delay = max(delay, BACKGROUND_MS)
        self.root.after(delay, self.tick)

    def _app_focused(self):
        """Any window of the viewer (main window, dialogs, panels) has the
        keyboard focus. Asked from Tk each time: the <FocusIn>/<FocusOut>
        flag also fired for child widgets and dialogs, and under Wayland it
        stayed False, so the viewer ran as if in the background."""
        try:
            return self.root.focus_displayof() is not None or \
                self._focused
        except Exception:
            return True

    def node(self, name):
        for n in self.data['nodes']:
            if n['name'] == name:
                return n
        return None

    GLIDE_MAX_S = 1.0       # longest glide between two position updates
    GLIDE_JUMP_M = 4.0      # farther than this in one update: a jump, no glide

    @property
    def _glides(self):
        g = self.__dict__.get('_glide_state')
        if g is None:
            g = self.__dict__['_glide_state'] = {}
        return g

    def _glide(self, name, xyz, now):
        """Where to draw a node that the simulator moves: a walking
        station's position arrives every half second or so; instead of
        jumping it glides there over the time between two updates."""
        xyz = tuple(float(v) for v in xyz)
        g = self._glides.get(name)
        if g is None or len(g['to']) != len(xyz):
            self._glides[name] = {'from': xyz, 'to': xyz, 't0': now,
                                  'dur': 0.0, 'last': now}
            return xyz
        if xyz != g['to']:
            cur = self._glide_at(g, now)
            gap = now - g['last']
            if not Motion.on() or math.dist(cur, xyz) > self.GLIDE_JUMP_M:
                g.update({'from': xyz, 'dur': 0.0})
            else:
                g.update({'from': cur,
                          'dur': min(max(gap, 0.15), self.GLIDE_MAX_S)})
            g.update({'to': xyz, 't0': now, 'last': now})
        return self._glide_at(g, now)

    @staticmethod
    def _glide_at(g, now):
        if g['dur'] <= 0:
            return g['to']
        k = min(1.0, (now - g['t0']) / g['dur'])
        return tuple(a + (b - a) * k for a, b in zip(g['from'], g['to']))

    def gliding(self, now=None):
        now = time.time() if now is None else now
        return any(g['dur'] > 0 and now < g['t0'] + g['dur']
                   for g in self._glides.values())

    def positions(self):
        """name -> xyz for every drawable node (incl. auto/local ones)."""
        now = time.time()
        pos = {}
        for n in self.data['nodes']:
            loc = self.local.get(n['name'])
            dragging = self.drag and self.drag.get('name') == n['name']
            if loc and not dragging and n['xyz'] is not None and \
                    len(n['xyz']) == len(loc[0]) and \
                    math.dist(loc[0], n['xyz']) < 0.05:
                self.local.pop(n['name'], None)   # the simulator caught up
                loc = None
            if loc and (loc[1] > now or (self.drag and self.drag.get('name') == n['name'])):
                pos[n['name']] = loc[0]
                self._glides.pop(n['name'], None)
            elif n['xyz'] is not None:
                pos[n['name']] = self._glide(n['name'], n['xyz'], now)
        # place controllers that have no position: behind the network
        placed = [p for name, p in pos.items()]
        if placed:
            xs = [p[0] for p in placed]; ys = [p[1] for p in placed]
            span = max(max(xs) - min(xs), max(ys) - min(ys), 50)
            cx, top = (min(xs) + max(xs)) / 2, max(ys)
        else:
            span, cx, top = 100, 50, 50
        ctrls = [n for n in self.data['nodes']
                 if n['kind'] == 'ctrl' and n['name'] not in pos]
        for i, n in enumerate(ctrls):
            off = (i - (len(ctrls) - 1) / 2) * span * 0.35
            pos[n['name']] = (cx + off, top + span * 0.45, 0.0)
            self.auto_pos[n['name']] = True
        return pos

    def placed(self):
        return any(n['xyz'] is not None for n in self.data['nodes']) or \
            bool(self.layout.get('walls') or self.layout.get('pictures'))

    def walls(self):
        return self.layout.get('walls') or []

    def in_wall(self, p):
        for w in self.walls():
            if wall_contains_point(w, p):
                return w
        return None

    def clients_of(self, ap):
        return [n for n in self.data['nodes']
                if n['kind'] in CLIENT_KINDS and n.get('ap') == ap]

    # ---------------------------------------------------------- camera ----
    def project(self, x, y, z):
        """world -> (screen x, screen y, depth). Bigger depth = farther."""
        tx, ty, tz = self.target
        dx, dy, dz = x - tx, y - ty, z - tz
        cy, sy = math.cos(self.yaw), math.sin(self.yaw)
        x1 = dx * cy - dy * sy
        y1 = dx * sy + dy * cy
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        up = y1 * cp + dz * sp
        depth = y1 * sp - dz * cp
        w, h = self.size()
        return (w / 2 + self.pan[0] + x1 * self.scale,
                h / 2 + self.pan[1] - up * self.scale, depth)

    def unproject(self, sx, sy, z):
        """screen point -> world (x, y) on the horizontal plane at height z."""
        w, h = self.size()
        x1 = (sx - w / 2 - self.pan[0]) / self.scale
        up = (h / 2 + self.pan[1] - sy) / self.scale
        dz = z - self.target[2]
        y1 = (up - dz * math.sin(self.pitch)) / max(math.cos(self.pitch), 0.05)
        cy, syw = math.cos(self.yaw), math.sin(self.yaw)
        dx = x1 * cy + y1 * syw
        dy = -x1 * syw + y1 * cy
        return dx + self.target[0], dy + self.target[1]

    def size(self):
        """Canvas size. Cached from <Configure> events: project() runs for
        every drawn point, and asking Tk each time cost two round trips
        per point (most of the redraw time)."""
        wh = getattr(self, '_wh', None)
        if wh is None:
            wh = (max(self.canvas.winfo_width(), 200),
                  max(self.canvas.winfo_height(), 200))
            if self.canvas.winfo_width() > 1:    # mapped: size is real
                self._wh = wh
        return wh

    def world_box(self):
        pos = self.positions()
        ranges = {n['name']: n['range'] for n in self.data['nodes']}
        xs_lo = [p[0] - ranges.get(k, 0) for k, p in pos.items()]
        xs_hi = [p[0] + ranges.get(k, 0) for k, p in pos.items()]
        ys_lo = [p[1] - ranges.get(k, 0) for k, p in pos.items()]
        ys_hi = [p[1] + ranges.get(k, 0) for k, p in pos.items()]
        for w in self.walls():
            for x, y in wall_corners(w):
                xs_lo.append(x); xs_hi.append(x)
                ys_lo.append(y); ys_hi.append(y)
        for p in self.layout.get('pictures') or []:
            if p.get('visible', True):
                for x, y, _ in self.pic_corners(p):
                    xs_lo.append(x); xs_hi.append(x)
                    ys_lo.append(y); ys_hi.append(y)
        if not xs_lo:
            return 0, 0, 100, 100
        return min(xs_lo), min(ys_lo), max(xs_hi), max(ys_hi)

    def fit(self, smooth=True):
        if smooth:
            return smooth_camera(self, lambda: self.fit(False))
        lo_x, lo_y, hi_x, hi_y = self.world_box()
        zs = [p[2] for p in self.positions().values()] or [0]
        self.target = ((lo_x + hi_x) / 2, (lo_y + hi_y) / 2, (min(zs) + max(zs)) / 2)
        w, h = self.size()
        span = max(hi_x - lo_x, hi_y - lo_y, 1)
        self.scale = 0.8 * min(w, h) / span
        self.pan = [0.0, 0.0]
        self.redraw()

    def view_top(self):
        def go():
            self.yaw, self.pitch = 0.0, 0.0
            self.fit(False)
        smooth_camera(self, go)

    def view_3d(self):
        def go():
            self.yaw, self.pitch = math.radians(-30), math.radians(55)
            self.fit(False)
        smooth_camera(self, go)

    def go_to(self, name):
        p = self.positions().get(name)
        if p is None:
            return

        def go():
            self.target = tuple(p)
            self.pan = [0.0, 0.0]
        self.user_view = True
        self.selected = name
        smooth_camera(self, go)
        self.redraw()

    # ----------------------------------------------------------- mouse ----
    def node_at(self, x, y):
        best, bd = None, self.HIT
        for name, sx, sy in self.hits:
            d = math.hypot(sx - x, sy - y)
            if d <= bd:
                best, bd = name, d
        return best

    def wall_at(self, x, y, unlocked=False):
        for i, pts in reversed(self.wall_hits):
            if _in_poly(x, y, pts) and not (
                    unlocked and self.walls()[i].get('locked')):
                return i
        return None

    def pic_at(self, x, y, unlocked=True):
        if not self.v_pics.get():
            return None
        pics = self.layout.get('pictures') or []
        for i in range(len(pics) - 1, -1, -1):
            p = pics[i]
            if not p.get('visible', True) or (unlocked and p.get('locked')):
                continue
            if _in_poly(x, y, [self.project(*c)[:2]
                               for c in self.pic_corners(p)]):
                return i
        return None

    def movable(self, name):
        return self.cfg.get('allow_move', True) and not (
            self.v_locks.get() and
            name in (self.layout.get('locked_devices') or []))

    def on_press(self, e):
        self.press = (e.x, e.y)
        act = self.navpad.at(e.x, e.y) if self.v_navpad.get() else None
        if act:                                  # on-screen camera button
            self.drag = None
            self.navpad.press(act)
            return
        self.longpress.begin(e)
        name = self.node_at(e.x, e.y)
        if name:
            self.selected = name          # a station shows its routine path
        if name and self.movable(name):
            xyz = self.positions()[name]
            self.drag = {'mode': 'node', 'name': name, 'xyz': xyz,
                         'orig': tuple(xyz), 'start': (e.x, e.y), 'sent': 0}
            return
        if name:
            self.notice = ('%s is locked in the file (Tools tab: '
                           '"Respect device locks")' % name, time.time() + 4)
        i = self.wall_at(e.x, e.y, unlocked=True) if self.v_walls.get() \
            else None
        if i is not None:
            w = self.walls()[i]
            mx, my = self.unproject(e.x, e.y, w['z'])
            self.sel_item = ('wall', i)
            self.drag = {'mode': 'wall', 'i': i, 'moved': False,
                         'off': (w['x'] - mx, w['y'] - my)}
            return
        i = self.pic_at(e.x, e.y)
        if i is not None:
            p = self.layout['pictures'][i]
            mx, my = self.unproject(e.x, e.y, p['z'])
            self.sel_item = ('pic', i)
            self.drag = {'mode': 'pic', 'i': i, 'moved': False,
                         'off': (p['x'] - mx, p['y'] - my)}
            return
        if e.state & 0x0001:            # Shift + drag empty space: pan
            self.drag = {'mode': 'pan', 'last': (e.x, e.y), 'moved': False}
            return
        self.drag = {'mode': 'rotate', 'last': (e.x, e.y), 'moved': False}

    def on_drag(self, e):
        self.longpress.moved(e)
        d = self.drag
        if not d:
            return
        self.mouse = (e.x, e.y)
        if d['mode'] == 'pan':
            d['moved'] = d['moved'] or math.hypot(
                e.x - self.press[0], e.y - self.press[1]) > 3
            lx, ly = d['last']
            d['last'] = (e.x, e.y)
            return cam_pan(self, e.x - lx, e.y - ly)
        if d['mode'] == 'rotate':
            d['moved'] = d['moved'] or math.hypot(
                e.x - self.press[0], e.y - self.press[1]) > 3
            self.user_view = True
            lx, ly = d['last']
            self.yaw += (e.x - lx) * 0.01
            self.pitch = min(max(self.pitch + (e.y - ly) * 0.01, 0.0),
                             PITCH_MAX)
            d['last'] = (e.x, e.y)
        elif d['mode'] in ('wall', 'pic'):
            d['moved'] = True
            obj = (self.walls() if d['mode'] == 'wall'
                   else self.layout['pictures'])[d['i']]
            mx, my = self.unproject(e.x, e.y, obj['z'])
            nx, ny = mx + d['off'][0], my + d['off'][1]
            if d['mode'] == 'wall':
                test = dict(obj, x=nx, y=ny)
                pos = self.positions()
                bad = any(walls_overlap(test, o) for j, o in
                          enumerate(self.walls()) if j != d['i']) or \
                    any(wall_contains_point(test, p) for p in pos.values())
                if bad:
                    self.notice = ('walls cannot overlap other walls or '
                                   'devices', time.time() + 2)
                    self.redraw()
                    return
            obj['x'], obj['y'] = round(nx, 3), round(ny, 3)
        else:
            x, y, z = d['xyz']
            if e.state & 0x0001:                       # Shift: change height
                z = z - (e.y - d['start'][1]) / self.scale
                z = max(z, 0.0)
                d['start'] = (e.x, e.y)
            else:
                x, y = self.unproject(e.x, e.y, z)
            new = (x, y, z)
            # never through a wall: a fast drag would jump over it otherwise
            stopped = tuple(stop_at_walls(self.walls(), tuple(d['xyz']), new))
            if stopped != new:
                new = stopped
                self.notice = ('walls block the way: go through a door',
                               time.time() + 2)
            if self.in_wall(new):                      # never inside a wall
                ox, oy, oz = d['xyz']
                for cand in ((x, oy, z), (ox, y, z), d['xyz']):
                    if not self.in_wall(cand):
                        new = cand
                        break
                self.notice = ('devices cannot go inside walls',
                               time.time() + 2)
            d['xyz'] = new
            self.local[d['name']] = (new, time.time() + LOCAL_HOLD_S)
            if time.time() - d['sent'] > 0.15:         # don't flood Mininet
                self.send_move(d['name'], new)
                d['sent'] = time.time()
        self.redraw()

    def on_release(self, e):
        self.longpress.cancel()
        self.navpad.release()
        d, self.drag = self.drag, None
        if d and d['mode'] == 'node':
            if tuple(d['xyz']) != d.get('orig'):    # a click is not a move
                self.send_move(d['name'], d['xyz'])
                self.local[d['name']] = (d['xyz'], time.time() + LOCAL_HOLD_S)
        elif d and d['mode'] in ('wall', 'pic') and d['moved']:
            obj = (self.walls() if d['mode'] == 'wall'
                   else self.layout['pictures'])[d['i']]
            self.send(('%s_move' % d['mode'], d['i'], obj['x'], obj['y']))
        elif d and d['mode'] in ('rotate', 'pan') and not d['moved']:
            self.sel_item = None
            self.selected = None
        self.redraw()

    def on_double(self, e):
        name = self.node_at(e.x, e.y)
        if name:
            self.open_details(name)
        else:
            self.fit()

    def send(self, msg):
        try:
            self.outq.put(msg)
        except Exception:
            pass

    # ------------------------------------------------------ add-ons ----
    def addon_message(self, item):
        panels = self.__dict__.setdefault('addon_panels', {})
        kind, aid = item.get('type'), item.get('id')
        if kind == 'addon_request':
            self.addon_confirm(aid, item.get('info') or {},
                               item.get('functions') or [])
        elif kind == 'addon_panel':
            panels[aid] = AddonPanel(self, aid, item.get('info') or {},
                                     item.get('functions') or [])
            self.notice = ('Add-on %s connected.' % (item.get('info') or {})
                           .get('name'), time.time() + 6)
        elif kind == 'addon_event' and aid in panels:
            try:
                panels[aid].event(item)
            except Exception:
                pass
        elif kind == 'addon_closed':
            p = panels.pop(aid, None)
            if p is not None:
                try:
                    p.closed(item.get('reason') or 'closed')
                except Exception:
                    pass
            dlg = self.__dict__.get('addon_dialogs', {}).pop(aid, None)
            if dlg is not None:
                try:
                    dlg.destroy()
                except Exception:
                    pass
            self.notice = ('Add-on disconnected: %s'
                           % (item.get('reason') or ''), time.time() + 6)

    def addon_confirm(self, aid, info, functions):
        """Ask the user before an add-on may control the simulation."""
        tk = self.tk
        top = tk.Toplevel(self.root)
        self.__dict__.setdefault('addon_dialogs', {})[aid] = top
        top.title('Add-on connection request')
        top.configure(bg=C['bg'])
        top.transient(self.root)
        fr = tk.Frame(top, bg=C['bg'], padx=16, pady=14)
        fr.pack(fill='both', expand=True)
        imgs = []
        row = tk.Frame(fr, bg=C['bg'])
        row.pack(fill='x')
        hi = addon_icon(info.get('icon'), 40, info.get('color') or C['ap']) \
            or icon('auto', 40, info.get('color') or C['ap'])
        if hi is not None:
            imgs.append(hi)
            tk.Label(row, image=hi, bg=C['bg']).pack(side='left',
                                                     padx=(0, 12))
        col = tk.Frame(row, bg=C['bg'])
        col.pack(side='left', fill='x', expand=True)
        tk.Label(col, text='%s wants to connect' % (info.get('name') or
                                                     'An add-on'),
                 bg=C['bg'], fg=C['text'], font=(FONT[0], 12, 'bold')
                 ).pack(anchor='w')
        meta = '  ·  '.join(x for x in (
            ('version %s' % info['version']) if info.get('version') else '',
            ('by %s' % info['author']) if info.get('author') else '') if x)
        if meta:
            tk.Label(col, text=meta, bg=C['bg'], fg=C['muted'],
                     font=FONT_SMALL).pack(anchor='w')
        if info.get('description'):
            tk.Label(fr, text=info['description'], bg=C['bg'], fg=C['text'],
                     wraplength=420, justify='left').pack(anchor='w',
                                                          pady=(10, 4))
        tk.Label(fr, text='FUNCTIONS', bg=C['bg'], fg=C['muted'],
                 font=(FONT[0], 7, 'bold')).pack(anchor='w', pady=(6, 2))
        for f in functions:
            r = tk.Frame(fr, bg=C['bg'])
            r.pack(fill='x', pady=1)
            sw = tk.Label(r, bg=f['color'], width=2)
            im = addon_icon(f.get('icon'), 14, f['text_color'])
            if im is not None:
                imgs.append(im)
                sw.configure(image=im, width=18)
            sw.pack(side='left', padx=(0, 8))
            tk.Label(r, text=f['label'], bg=C['bg'], fg=C['text'],
                     font=(FONT[0], 9, 'bold')).pack(side='left')
        tk.Label(fr, text='\u26a0 While connected it can read and change '
                 'every device and setting of this simulation. You can '
                 'disconnect it at any time.', bg=C['bg'], fg=C['warn'],
                 wraplength=420, justify='left').pack(anchor='w', pady=(10, 6))
        top._imgs = imgs
        decided = []

        def decide(ok):
            if decided:
                return
            decided.append(ok)
            self.__dict__.get('addon_dialogs', {}).pop(aid, None)
            self.send(('addon_decision', aid, ok))
            self.notice = ('%s add-on %s.' % ('Accepted' if ok else
                                              'Refused', info.get('name')),
                           time.time() + 6)
            try:
                top.destroy()
            except Exception:
                pass
        bar = tk.Frame(fr, bg=C['bg'])
        bar.pack(fill='x', pady=(6, 0))
        for text, ok, bgc in (('Allow', True, '#16a34a'),
                              ('Deny', False, C['btn'])):
            b = tk.Label(bar, text=text, bg=bgc, padx=16, pady=5,
                         fg='#ffffff' if ok else C['text'], cursor='hand2')
            b.pack(side='right', padx=(6, 0))
            b.bind('<ButtonRelease-1>', lambda e, ok=ok: decide(ok))
            hoverable(b, bgc, _shade(bgc, 0.12))
        top.protocol('WM_DELETE_WINDOW', lambda: decide(False))
        top.bind('<Escape>', lambda e: decide(False))
        # Never smaller than its content: Allow / Deny were cut off when the
        # window manager gave the dialog its first (too small) size.
        top.update_idletasks()
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        top.minsize(w, h)
        top.geometry('%dx%d' % (max(w, top.winfo_width()),
                                max(h, top.winfo_height())))
        top.lift()

    def send_move(self, name, xyz):
        self.send(('move', name) + tuple(round(v, 2) for v in xyz))

    def on_pan_start(self, e):
        self.pan_last = (e.x, e.y)
        self.pan_from, self.pan_moved = (e.x, e.y), False

    def on_pan(self, e):
        if math.hypot(e.x - self.pan_from[0], e.y - self.pan_from[1]) > 4:
            self.pan_moved = True
        lx, ly = self.pan_last
        self.pan_last = (e.x, e.y)
        cam_pan(self, e.x - lx, e.y - ly)

    def on_pan_end(self, e):
        """Right click (or two-finger tap) without dragging: menu."""
        right = 2 if self.root.tk.call('tk', 'windowingsystem') == 'aqua' \
            else 3                      # macOS numbers the right button 2
        if not getattr(self, 'pan_moved', True) and e.num == right:
            self.context_menu(e.x, e.y, e.x_root, e.y_root)

    def zoom(self, e, direction):
        cam_zoom(self, 1.15 if direction > 0 else 1 / 1.15, e.x, e.y)

    def _nav_hover(self, act):
        if act != self.navpad.hover:
            self.navpad.hover = act
            self.redraw()

    def on_key(self, e):
        """Camera keys (arrows pan, Shift+arrows rotate / tilt, + / -
        zoom, Home fit) and the Menu key."""
        if typing_in(e.widget):
            return
        if e.keysym in ('Menu', 'App'):
            return self.menu_for_selection()
        if (getattr(e, 'state', 0) or 0) & 0x0004:     # Ctrl combos
            return
        nav_key(self, e)

    def _menu(self, parent=None):
        return self.tk.Menu(parent or self.root, tearoff=0, bg=C['btn'],
                            fg=C['text'], activebackground=C['ap'],
                            activeforeground='white')

    def context_menu(self, x, y, xr, yr):
        """Right click / two-finger tap / press and hold / Menu key."""
        m = self._menu()
        name = self.node_at(x, y)
        if name:
            self.selected = name
            self.tree_menu(m, {'name': name})
        else:
            wl = self.wall_at(x, y) if self.v_walls.get() else None
            if wl is not None:
                m.add_command(label='Wall %s' % self.walls()[wl]['name'],
                              state='disabled')
                m.add_separator()
            for label, fn in (('3D view   (3)', self.view_3d),
                              ('Top view   (T)', self.view_top),
                              ('Fit   (F)', self.fit),
                              ('Save view', self.save_view)):
                m.add_command(label=label, command=fn)
            m.add_separator()
            m.add_command(label='Devices list   (D)', command=self.open_tree)
            m.add_command(label='CLI terminal   (C)', command=self.open_cli)
        m.add_separator()
        m.add_command(label='Command palette   (Ctrl+K)',
                      command=self.open_palette)
        m.add_command(label='Controls & shortcuts   (F1)',
                      command=self.show_controls)
        popup_menu(m, xr, yr)

    def menu_for_selection(self):
        """Menu key / Shift+F10: the context menu of the selected (or
        hovered) device, or of the view."""
        name = self.selected or self.hover
        p = self.positions().get(name) if name else None
        if p is not None:
            x, y, _ = self.project(*p)
        else:
            w, h = self.size()
            x, y = w / 2, h / 2
        cv = self.canvas
        self.context_menu(x, y, cv.winfo_rootx() + int(x),
                          cv.winfo_rooty() + int(y))

    def palette_actions(self):
        acts = [('View: 3D view (3)', self.view_3d),
                ('View: top view (T)', self.view_top),
                ('View: fit (F)', self.fit),
                ('View: save view', self.save_view),
                ('View: restore saved view', self.restore_view),
                ('View: dark mode on / off', lambda: (
                    self.v_dark.set(not self.v_dark.get()),
                    self.toggle_theme())),
                ('Tools: devices list (D)', self.open_tree),
                ('Tools: CLI terminal (C)', self.open_cli),
                ('Tools: live config of the selected device',
                 self.live_for_selected),
                ('Help: controls & shortcuts (F1)', self.show_controls)]
        for label, var in (
                ('ranges', self.v_ranges), ('sphere', self.v_sphere),
                ('labels', self.v_labels), ('links', self.v_links),
                ('walls', self.v_walls), ('wall names', self.v_wall_names),
                ('pictures', self.v_pics),
                ('animation', self.v_anim), ('packets', self.v_pkts),
                ('rates on links', self.v_rates),
                ('connected devices badge', self.v_badges),
                ('station activity badges', self.v_activity),
                ('station status text', self.v_sta_text),
                ('VLAN labels on cables', self.v_vlan_tags),
                ('on-screen camera buttons', self.v_navpad),
                ('frame time', self.v_fps)):
            acts.append(('Show: %s on / off' % label, lambda v=var: (
                v.set(not v.get()), self.on_toggle())))
        for k, l in NAV_MODES:
            acts.append(('Settings: navigation %s' % l,
                         lambda k=k: self.nav_mode.set(k)))
        for k, l in QUALITY_LABELS:
            acts.append(('Settings: quality %s' % l,
                         lambda k=k: self.quality.set(k)))
        for act, fn in NAV_ACTIONS.items():
            acts.append(('Camera: %s' % NAV_TIPS.get(act, act),
                         lambda f=fn: f(self)))
        if self.data.get('api'):
            acts.append(('API: copy simulation id and key (Python)',
                         self.copy_api))
            acts.append(('API: copy key (Y)', self.copy_api_key))
            acts.append(('Intelligent Wi-Fi: copy launch command (I)',
                         self.copy_wifi_command))
        for n in self.data['nodes']:
            acts.append(('Go to: %s' % n['name'], lambda nm=n['name']: (
                self.go_to(nm), self.open_details(nm))))
        return acts

    def open_palette(self):
        _Palette(self.root, self.palette_actions(), intents=self.intents)

    # ---------------------------------------------- tools and add-ons ----
    def run_tool(self, key, args=None):
        self.send(('tool', 'run', key, args or {}))
        self.show_tool_output()
        self.toasts.show('Running: %s' % dict(
            (k, l) for k, l, _ in self.tool_items).get(key, key))

    def addon_key(self):
        label = self.addon_var.get()
        for k, l, _ in self.tool_items:
            if l == label and k.startswith('addon:'):
                return k
        return None

    def run_addon(self):
        key = self.addon_key()
        if not key:
            return self.toasts.show('No add-on chosen: New... writes one in '
                                    'src/top/addons.', 'warn')
        self.run_tool(key)

    def new_addon(self):
        from tkinter import simpledialog
        name = simpledialog.askstring('New add-on', 'Name of the add-on '
                                      '(e.g. Smart channels):',
                                      parent=self.root)
        if name:
            self.send(('tool', 'new', name))
            self.show_tool_output()

    def set_tools(self, items):
        self.tool_items = [tuple(i) for i in items]
        addons = [l for k, l, _ in self.tool_items if k.startswith('addon:')]
        self.addon_box.configure(values=addons)
        if addons and self.addon_var.get() not in addons:
            self.addon_var.set(addons[0])

    def show_tool_output(self):
        if self.tool_win is not None and self.tool_win.winfo_exists():
            self.tool_win.deiconify()
            self.tool_win.lift()
            return
        tk = self.tk
        top = self.tool_win = tk.Toplevel(self.root)
        top.title('Tools output')
        top.configure(bg=C['surface'])
        top.geometry('720x360')
        self.tool_text = tk.Text(top, bg=C['surface2'], fg=C['text'],
                                 relief='flat', font=('TkFixedFont', 9),
                                 insertbackground=C['text'], wrap='none')
        self.tool_text.pack(fill='both', expand=True, padx=8, pady=8)
        fade_in(top)

    def tool_out(self, key, text):
        self.show_tool_output()
        self.tool_text.insert('end', '[%s] %s\n' % (key, text))
        self.tool_text.see('end')

    # ------------------------------------------- smart UI (ui_kit.py) ----
    def guide_summary(self):
        nodes = self.data.get('nodes') or []
        stas = [n for n in nodes if n.get('kind') in ('sta', 'car')]
        vs = {}
        rt = getattr(self, 'runtime', None)
        if rt is not None:
            try:
                rs = rt.viewer_state().get('routes') or {}
            except Exception:
                rs = {}
            vs = {'routines': len(rs), 'routines_running': sum(
                1 for r in rs.values() if r.get('state') == 'running')}
        self._disconnected = [n['name'] for n in stas if not n.get('ap')]
        return dict(vs, nodes=len(nodes),
                    disconnected=len(self._disconnected),
                    api=bool(self.data.get('api')),
                    heatmaps=bool(self.data.get('heatmaps')))

    def guide_steps(self):
        return viewer_steps(self.guide_summary())

    def guide_action(self, act):
        if act == 'select:disconnected' and getattr(self, '_disconnected',
                                                    None):
            name = self._disconnected[0]
            self.go_to(name)
            self.open_details(name)
        elif act == 'api':
            self.copy_api()
        elif act == 'routines':
            self.toasts.show('Start routines from Python: sim.start_routine()'
                             ' (simapi).')

    def intents(self, text):
        names = [n['name'] for n in self.data.get('nodes') or []]
        out = []
        for label, spec in parse_intent(text, names):
            fn = None
            if spec[0] == 'select':
                fn = lambda n=spec[1]: (self.go_to(n), self.open_details(n))
            elif spec[0] == 'theme':
                fn = lambda d=spec[1] == 'dark': (
                    self.v_dark.set(d), self.toggle_theme())
            elif spec[0] == 'animations':
                fn = lambda m=spec[1]: self.v_motion.set(m)
            elif spec[0] == 'do':
                fn = {'fit': self.fit, 'top': self.view_top,
                      '3d': self.view_3d, 'help': self.show_controls}.get(
                          spec[1])
            if fn is not None:
                out.append((label, fn))
        return out

    def toggle_gpu(self):
        if self.gl is not None:
            self.gl.close()
            return
        try:
            self.gl = open_preview(self.root, self, 'viewer')
            self.toasts.show('GPU view open%s.' % (
                ': canvas drawing paused' if self.v_gpu_pause.get() else ''),
                'ok')
        except Exception as e:
            self.gl = None
            self.toasts.show('GPU view not available: %s' % e, 'warn', 6000)

    def on_gl_closed(self):
        self.gl = None
        self.redraw()

    def _to_clipboard(self, text, what):
        if not (self.data.get('api') or {}).get('key'):
            self.toasts.show('No simulator API in this simulation.', 'warn')
            return False
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.notice = ('%s copied' % what, time.time() + 4)
        self.toasts.show('%s copied to the clipboard.' % what, 'ok')
        return True

    def copy_api(self):
        api = self.data.get('api') or {}
        text = ('import sys; sys.path.insert(0, %r)\n'
                'from custom_gui import connect\n'
                'sim = connect(%r, %r)\n' % (HERE, api.get('id'),
                                             api.get('key')))
        self._to_clipboard(text, 'API connection (Python)')

    def copy_api_key(self):
        """F2: the access key alone."""
        self._to_clipboard(str((self.data.get('api') or {}).get('key')),
                           'API key')

    def copy_wifi_command(self):
        """F3: the shell command that starts the Intelligent Wi-Fi add-on
        on this simulation (paste it in a terminal, then Allow)."""
        api = self.data.get('api') or {}
        script = os.path.normpath(os.path.join(HERE, '..', '..', 'wifi',
                                               'intelligent_wifi.py'))
        # --key=: a key may start with '-' (argparse would take it for an
        # option)
        cmd = 'python3 %s --id=%s --key=%s --every 3' % (
            shlex.quote(script), shlex.quote(str(api.get('id'))),
            shlex.quote(str(api.get('key'))))
        self._to_clipboard(cmd, 'Intelligent Wi-Fi command')

    def show_controls(self):
        show_help(self.root, 'Controls & shortcuts', NAV_HELP + VIEWER_HELP)

    def persist_camera(self):
        """Called by the camera saver: with Settings > Camera > Remember,
        view.last goes into the topology file (only that key, same owner),
        so the viewer and the editor open where you left."""
        path = (self.layout or {}).get('source')
        if self.v_camsave.get() and path and os.path.isfile(path):
            write_view(path, camera_state(self), 'custom_gui')

    def set_hover(self, node, wall):
        if (node, wall) != (self.hover, self.hover_wall):
            self.hover, self.hover_wall = node, wall
            self.redraw()                      # highlight + tooltip

    def on_motion(self, e):
        self.mouse = (e.x, e.y)
        act = self.navpad.at(e.x, e.y) if self.v_navpad.get() else None
        self._nav_hover(act)
        if act:
            self.canvas.config(cursor='hand2')
            return
        h = self.node_at(e.x, e.y)
        wl = None
        if h is None and self.v_walls.get():
            wl = self.wall_at(e.x, e.y)
        movable_item = (wl is not None and not self.walls()[wl].get('locked')) \
            or (h is None and wl is None and self.pic_at(e.x, e.y) is not None)
        self.canvas.config(cursor='fleur' if (h and self.movable(h)) or
                           movable_item else '')
        if (h, wl) != (self.hover, self.hover_wall):
            self.hover, self.hover_wall = h, wl
            self.redraw()                      # highlight changes
        elif h or wl is not None:
            self.animate(('tip',))             # the tooltip follows the mouse

    # --------------------------------------------------------- packets ----
    def speed(self):
        return dict(PKT_SPEEDS).get(self.pkt_speed.get(), 1.0)

    def mult(self):
        return dict(PKT_MULTS).get(self.pkt_mult.get(), 1.0)

    def update_rate_label(self):
        tr = self.data.get('traffic') or []
        if not tr:
            self.lbl_rate.config(text='no traffic')
            return
        pps = sum(t[3] for t in tr)
        bps = sum(t[4] for t in tr)
        self.lbl_rate.config(text='%d active link directions, %s' % (
            len(tr), _rate(pps, bps)))

    def update_packets(self, dt):
        """Spawn and move the packet dots (simulation clock = real time x
        speed, so 'slowed' also slows the rate at which dots appear)."""
        sp = self.speed()
        self.sim_t += dt * sp
        if not self.v_pkts.get():
            return
        if sp > 0:
            m = self.mult()
            for a, b, kind, pps, bps in self.data.get('traffic') or []:
                key = (a, b, kind)
                rate = min(pps * m * sp, PKT_MAX_RATE)
                acc = self.acc.get(key, 0.0) + rate * dt
                n = int(acc)
                self.acc[key] = acc - n
                size = bps / pps if pps else 100.0
                for i in range(n):
                    if len(self.dots) >= self.perf.q('dots'):
                        break
                    self.dots.append((a, b, kind,
                                      self.sim_t - dt * sp * i / max(n, 1),
                                      size))
        self.dots = [d for d in self.dots
                     if self.sim_t - d[3] <= PKT_TRAVEL]

    def draw_packets(self, pos):
        cv = self.canvas
        col = {'wifi': C['pkt_wifi'], 'wired': C['pkt_wired'],
               'adhoc': C['pkt_peer'], 'mesh': C['pkt_peer']}
        for a, b, kind, t0, size in self.dots:
            if a not in pos or b not in pos:
                continue
            f = max(0.0, min(1.0, (self.sim_t - t0) / PKT_TRAVEL))
            x1, y1, _ = self.project(*pos[a])
            x2, y2, _ = self.project(*pos[b])
            # lanes: each direction slightly offset so both are visible
            L = math.hypot(x2 - x1, y2 - y1) or 1
            ox, oy = -(y2 - y1) / L * 3, (x2 - x1) / L * 3
            x, y = x1 + (x2 - x1) * f + ox, y1 + (y2 - y1) * f + oy
            r = 2.5 if size < 200 else (3.5 if size < 1000 else 4.5)
            cv.create_oval(x - r, y - r, x + r, y + r,
                           fill=col.get(kind, C['pkt_wired']),
                           outline=C['bg'])

    def draw_rates(self, pos):
        pairs = {}
        for a, b, kind, pps, bps in self.data.get('traffic') or []:
            if a in pos and b in pos:
                k = tuple(sorted((a, b)))
                v = pairs.setdefault(k, [0.0, 0.0])
                v[0] += pps
                v[1] += bps
        for (a, b), (pps, bps) in pairs.items():
            x1, y1, _ = self.project(*pos[a])
            x2, y2, _ = self.project(*pos[b])
            self.canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2 + 13,
                                    text=_rate(pps, bps), fill=C['ap'],
                                    font=('TkDefaultFont', 8, 'bold'))

    # --------------------------------------------------------- drawing ----
    def circle_pts(self, x, y, z, r, n=None):
        n = n or self.perf.q('circle')
        pts = []
        for i in range(n):
            a = 2 * math.pi * i / n
            sx, sy, _ = self.project(x + r * math.cos(a), y + r * math.sin(a), z)
            pts += [sx, sy]
        return pts

    def sphere(self, p, r, color, width=1.5, dash=None, fill=None,
               rings=None, meridians=3, soft=0.55):
        """Wireframe sphere of radius r (world units) centred on p.
        Detail follows the quality level (Settings > Performance)."""
        cv = self.canvas
        x, y, z = p
        cx, cy, _ = self.project(x, y, z)
        R = r * self.scale
        if rings is None:
            rings = self.perf.q('rings')
        meridians = min(meridians, self.perf.q('meridians'))
        seg = self.perf.q('ring_seg')
        if fill and self.perf.q('stipple'):        # translucent body
            cv.create_oval(cx - R, cy - R, cx + R, cy + R,
                           fill=fill, stipple='gray12', outline='')
        inner = _mix(color, C['bg'], soft)         # lighter inner lines
        for lat in rings:                          # horizontal rings
            a = math.radians(lat)
            pts = self.circle_pts(x, y, z + r * math.sin(a),
                                  r * math.cos(a), seg)
            cv.create_polygon(pts, fill='', outline=inner,
                              width=1.5 if lat == 0 else 1, dash=dash)
        for k in range(meridians):                 # vertical great circles
            az = math.pi * k / meridians
            pts = []
            for i in range(seg + 1):
                t = 2 * math.pi * i / seg
                sx, sy, _ = self.project(x + r * math.cos(t) * math.cos(az),
                                         y + r * math.cos(t) * math.sin(az),
                                         z + r * math.sin(t))
                pts += [sx, sy]
            cv.create_line(*pts, fill=inner, dash=dash)
        cv.create_oval(cx - R, cy - R, cx + R, cy + R,     # silhouette
                       outline=color, width=width, dash=dash)

    # Animated layers: ripples, radio waves, packets and the tooltip change
    # every frame; everything else only when the data or the view changes.
    # redraw() draws all of it and leaves an invisible anchor item where each
    # animated layer sits in the stacking order; animate() redraws just the
    # animated layers and puts them back on their anchor.
    def _anim_layer(self, name, fn):
        self.canvas.create_line(0, 0, 0, 0, state='hidden',
                                tags=('anchor_' + name,))
        self._anim_fns.append((name, fn))
        self._draw_tagged(name, fn)

    def _draw_tagged(self, name, fn):
        real = self.canvas
        self.canvas = _Tagger(real, ('anim', 'anim_' + name))
        try:
            fn()
        finally:
            self.canvas = real

    def animate(self, names=None):
        if not hasattr(self, 'canvas'):
            return
        cv = self.canvas
        t0 = time.perf_counter()
        for name, fn in self._anim_fns:
            if names and name not in names:
                continue
            cv.delete('anim_' + name)
            self._draw_tagged(name, fn)
            cv.tag_raise('anim_' + name, 'anchor_' + name)
        if not names:                           # a full animation frame
            self.perf.record(time.perf_counter() - t0)

    def draw_ripples(self, pos, nodes):
        if not (self.v_ranges.get() and self.v_anim.get()):
            return
        cv = self.canvas
        t = time.time() - self.t0
        sphere = self.v_sphere.get()
        for name, p in pos.items():
            n = nodes[name]
            if n['range'] <= 0:
                continue
            is_ap = n['kind'] == 'ap'
            period = 2.4 if is_ap else 3.2
            count = min(3 if is_ap else 1, self.perf.q('waves'))
            base = C['ap_ring'] if is_ap else C['sta_ring']
            end = C['ap_fill'] if is_ap else C['bg']
            cx, cy, _ = self.project(*p)
            for k in range(count):
                f = ((t / period) + k / count) % 1.0
                r = n['range'] * f
                col = _mix(base, end, f)
                w = 2 if is_ap else 1
                if sphere:
                    R = r * self.scale
                    cv.create_oval(cx - R, cy - R, cx + R, cy + R,
                                   outline=col, width=w)
                cv.create_polygon(self.circle_pts(*p, r,
                                                  self.perf.q('ring_seg')),
                                  fill='', outline=col, width=w)

    def draw_rf_links(self, rf):
        t = (time.time() - self.t0) if self.v_anim.get() else 0
        for a, b, ok, rssi, nwalls, wl, screen in rf:
            self.draw_rf(a, b, t, ok, rssi, nwalls, wl, screen_points=screen)

    def redraw(self):
        if not hasattr(self, 'canvas'):
            return
        t0 = time.perf_counter()
        cv = self.canvas
        cv.delete('all')
        cv.configure(bg=C['bg'])
        self._anim_fns = []
        pos = self.positions()
        nodes = {n['name']: n for n in self.data['nodes']}
        projected = {name: self.project(*p) for name, p in pos.items()}
        W, H = self.size()
        self.decl = Declutter()
        nvis = sum(1 for q in projected.values()
                   if on_screen((q[0],), (q[1],), W, H, 0))
        self.lod = detail_level(self.label_mode.get() if self.v_labels.get()
                                else 'off', self.scale, nvis)
        colocated = {}
        for name, p in pos.items():
            if nodes[name]['kind'] == 'ap':
                colocated.setdefault(tuple(p), []).append(name)
        # Separate co-located radio icons in screen space only.
        for names in colocated.values():
            for index, name in enumerate(sorted(names)):
                x, y, depth = projected[name]
                projected[name] = (x + 60 * (index - (len(names) - 1) / 2), y, depth)

        self.pic_hits = []
        if self.v_pics.get():                      # pictures under all
            for i, pic in enumerate(self.layout.get('pictures') or []):
                self.draw_picture(i, pic)
        self.draw_grid()
        self.draw_heatmaps()                       # static layer (simapi)

        # ranges: spheres or flat circles, depending on the toggle
        if self.v_ranges.get():
            sphere = self.v_sphere.get()
            outline = self.v_outline.get()
            for name, p in pos.items():
                n = nodes[name]
                if n['range'] <= 0:
                    continue
                cx, cy = projected[name][:2]
                rr = n['range'] * self.scale
                if not on_screen((cx - rr, cx + rr), (cy - rr, cy + rr), W,
                                 H, 0):
                    continue                     # culled: off screen
                is_ap = n['kind'] == 'ap'
                col = C['ap'] if is_ap else C.get(n['kind'], C['sta'])
                if sphere:
                    if is_ap and outline:
                        self.sphere(p, n['range'], col, rings=(0,),
                                    meridians=0)
                    elif is_ap:
                        self.sphere(p, n['range'], col, fill=C['ap_fill'])
                    else:
                        self.sphere(p, n['range'], col, width=1.2,
                                    dash=(4, 4), rings=(0,), meridians=1)
                else:
                    pts = self.circle_pts(*p, n['range'])
                    if is_ap:
                        if not outline:
                            cv.create_polygon(pts, fill=C['ap_fill'],
                                              outline='')
                        cv.create_polygon(pts, fill='', outline=col, width=1.5)
                    else:
                        cv.create_polygon(pts, fill='', outline=col,
                                          dash=(4, 4))
        # expanding ripples (animated layer, redrawn every frame)
        self._anim_layer('ripple', lambda: self.draw_ripples(pos, nodes))

        # walls: flat ones drawn now, 3D faces depth-sorted with the nodes
        wall_items = self.wall_items(pos)

        # height stems + ground shadows (helps reading 3D)
        for name, p in pos.items():
            if abs(p[2]) > 1e-6:
                gx, gy, _ = self.project(p[0], p[1], 0)
                sx, sy, _ = self.project(*p)
                cv.create_oval(gx - 7, gy - 3, gx + 7, gy + 3,
                               fill=C['shadow'], outline='')
                cv.create_line(gx, gy, sx, sy, fill=C['axis'], dash=(2, 3))

        # links
        labels = self.v_labels.get()
        show_links = self.v_links.get()
        roam = self.data.get('roam')
        if show_links and roam and roam['station'] in pos:
            station = roam['station']
            x1, y1, _ = projected[station]
            for ap, signal in roam['candidates']:
                if ap not in pos or ap == nodes[station]['ap']:
                    continue
                x2, y2, _ = projected[ap]
                cv.create_line(x1, y1, x2, y2, fill=C['peer'], dash=(3, 5))
                if self.lod >= 2:
                    self.decl.add(4, (x1 + x2) / 2, (y1 + y2) / 2 - 10,
                                  f'{ap} {signal:.0f} dBm', 8, fill=C['peer'])
        for link in (self.data['links'] if show_links else ()):
            a, b, kind = link[0], link[1], link[2]
            if a in pos and b in pos:
                x1, y1, _ = projected[a]
                x2, y2, _ = projected[b]
                if not on_screen((x1, x2), (y1, y2), W, H, 10):
                    continue                     # culled: off screen
                if kind == 'wired':
                    routes = self.layout.get('cable_routes') or {}
                    route = routes.get('%s|%s' % (a, b))
                    pa, pb = pos[a], pos[b]
                    if route is None:            # stored the other way round
                        route = routes.get('%s|%s' % (b, a))
                        pa, pb = pos[b], pos[a]
                    sp = [(x1, y1), (x2, y2)]
                    if route:
                        bends, curve = cable_route({'route': route})
                        sp = [self.project(*p)[:2] for p in
                              cable_path(pa, pb, bends, curve)]
                    cv.create_line(*[v for q in sp for v in q],
                                   fill=C['wired'], width=3,
                                   joinstyle='round', capstyle='round')
                    tags = self.layout.get('vlan_tags') or {}
                    tag = tags.get('%s|%s' % (a, b)) or tags.get(
                        '%s|%s' % (b, a))
                    if tag and self.v_vlan_tags.get() and (
                            self.lod >= 2 or self.selected in (a, b)):
                        deg = {}
                        for lk in self.data['links']:
                            if lk[2] == 'wired':
                                for nm in lk[:2]:
                                    deg[nm] = deg.get(nm, 0) + 1
                        if len(sp) > 2:
                            mx, my = polyline_middle(sp)
                        else:
                            mx, my = tag_point((x1, y1), (x2, y2),
                                               deg.get(a, 0), deg.get(b, 0))
                        self._wall_late.append(
                            lambda mx=mx, my=my, t=tag:
                            draw_vlan_tag(cv, mx, my, t[0], t[1]))
                elif kind in ('adhoc', 'mesh'):
                    cv.create_line(x1, y1, x2, y2, fill=C['peer'], width=2.5,
                                   dash=(6, 4))
                    if self.lod >= 2:
                        self.decl.add(4, (x1 + x2) / 2, (y1 + y2) / 2 - 9,
                                      '%s %s' % (kind, link[3] if
                                                 len(link) > 3 else ''), 8,
                                      fill=C['peer'],
                                      font=(FONT[0], 8, 'bold'))
                else:
                    cv.create_line(x1, y1, x2, y2, fill=C['control'], width=2,
                                   dash=(8, 5))
                    if self.lod >= 3:
                        self.decl.add(6, (x1 + x2) / 2, (y1 + y2) / 2 - 8,
                                      'OpenFlow', 8, fill=C['control'])
        rf = []                  # wall losses computed once, not every frame
        for name, n in nodes.items():
            if n['kind'] in CLIENT_KINDS and n['ap'] in pos and name in pos \
                    and show_links:
                d = math.dist(pos[name][:3], pos[n['ap']][:3])
                ok = d <= max(nodes[n['ap']]['range'], 1e-9)
                wl, hit = wall_loss(self.walls(), pos[name], pos[n['ap']])
                rf.append((pos[name], pos[n['ap']], ok, n.get('rssi'),
                           len(hit), wl, (projected[name], projected[n['ap']])))
        self._anim_layer('rf', lambda: self.draw_rf_links(rf))
        self._anim_layer('pkt', lambda: self.draw_packets(pos)
                         if self.v_pkts.get() else None)
        if self.v_rates.get():
            self.draw_rates(pos)
        self.draw_route()

        # nodes and 3D wall faces, far ones first (painter's algorithm)
        self.hits = []
        items = list(wall_items)
        for name, (sx, sy, dd) in projected.items():
            items.append((dd, 'node', name, sx, sy))
        items.sort(key=lambda it: -it[0])
        for it in items:
            if it[1] == 'node':
                self.draw_node(nodes[it[2]], it[3], it[4])
            else:
                it[2]()
                self.wall_hits.append((it[3], it[4]))
        for fn in self._wall_late:                  # labels, ghost tops
            fn()
        if self.v_activity.get() and self.data.get('sta_state'):
            self._anim_layer('activity', lambda: self.draw_activity(projected))
        self.draw_selection()
        hidden = self.decl.flush(cv, W, H)
        if hidden:
            cv.create_text(12, H - 30, anchor='sw', fill=C['muted'],
                           font=FONT_SMALL,
                           text='%d labels hidden: zoom in, or Show > '
                           'Labels: all' % hidden)

        self.draw_overlay()
        self.update_status(pos, nodes)
        w, h = self.size()
        if self.v_navpad.get():                     # on-screen camera pad
            self.navpad.draw(cv, w, h)
        else:
            self.navpad.hits = []
        if self.v_fps.get():
            cv.create_text(w - 12, 34, anchor='ne', text=self.perf.text(),
                           fill=C['muted'], font=('TkFixedFont', 8))
        self.perf.record(time.perf_counter() - t0)
        self.cam_saver.check()

    def draw_heatmaps(self):
        """Heatmaps loaded through simapi (heatmap_load): 2D = a continuous
        surface on the ground (points blended, colours merging, fading out
        at the edge), 3D = spheres at the points' height. Hidden heatmaps
        are not in the data, so not drawn."""
        cv = self.canvas
        cache = self.__dict__.setdefault('_heat_cache', {})
        try:                               # fade into the canvas colour
            bg = tuple(int(round(v * 255)) for v in _rgb(C.get('bg')
                                                         or '#1e1e1e'))
        except (TypeError, ValueError):
            bg = None
        for h in self.data.get('heatmaps') or []:
            if h.get('mode') == '3d':
                if self._draw_heat_volume(h, cache):
                    continue
                for p in h.get('points') or []:    # no numpy / Pillow
                    r = float(p.get('radius') or 3.0)
                    self.sphere((p['x'], p['y'], p.get('z', 0.0)), r * 0.5,
                                p.get('color') or '#888888', width=1,
                                rings=(0,), meridians=0)
                continue
            pts = h.get('points') or []
            key = (h.get('name'), h.get('vmin'), h.get('vmax'),
                   h.get('colormap'), len(pts), bg,
                   tuple((p['x'], p['y'], p['value']) for p in pts[:3]),
                   tuple((p['x'], p['y'], p['value']) for p in pts[-3:]))
            if cache.get(h.get('name'), (None,))[0] != key:
                pic = heat_image(h)
                cache[h.get('name')] = (key, pic, None if pic else
                                        heat_surface(h, bg=bg), {})
            _, pic, cells_, warped = cache[h.get('name')]
            z = heat_floor(h)
            if pic is not None:
                self._draw_heat_picture(pic, warped, z)
                continue
            for x0, y0, x1, y1, col in cells_:
                q = []
                for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                    sx, sy, _ = self.project(x, y, z)
                    q += [sx, sy]
                # outline in the same colour: no hairline gaps between cells
                cv.create_polygon(q, fill=col, outline=col)

    def _draw_heat_volume(self, h, cache):
        """A 3D heatmap as one translucent merged volume (heat_volume),
        cached until the data or the view changes. False when it cannot be
        drawn that way (then spheres are drawn)."""
        pts = h.get('points') or []
        if not pts:
            return True
        o = self.project(0.0, 0.0, 0.0)
        unit = max(math.hypot(*(a - b for a, b in zip(
            self.project(*e)[:2], o[:2]))) for e in
            ((1, 0, 0), (0, 1, 0), (0, 0, 1)))
        view = (self.size(), tuple(round(v, 2) for v in o[:2]),
                tuple(round(v, 3) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))
                      for v in self.project(*e)[:2]))
        data = (h.get('name'), h.get('vmin'), h.get('vmax'),
                h.get('colormap'), len(pts),
                tuple((p['x'], p['y'], p.get('z'), p['value'])
                      for p in pts[:3] + pts[-3:]))
        slot = cache.get(('vol', h.get('name')))
        if not slot or slot[0] != (data, view):
            got = heat_volume(h, self.project, self.size(), unit)
            if got is None:
                return False
            img, off = got
            try:
                from PIL import ImageTk
                tkimg = ImageTk.PhotoImage(img, master=self.root)
            except ImportError:
                import base64
                import io
                buf = io.BytesIO()
                img.save(buf, 'PNG', compress_level=1)
                tkimg = self.tk.PhotoImage(
                    master=self.root,
                    data=base64.b64encode(buf.getvalue()).decode('ascii'))
            slot = ((data, view), tkimg, off)
            cache[('vol', h.get('name'))] = slot
        self.canvas.create_image(slot[2][0], slot[2][1], image=slot[1],
                                 anchor='nw')
        return True

    def _draw_heat_picture(self, pic, warped, z=0.0):
        """Lay a heatmap picture on the ground: one affine warp (the view
        is orthographic), cached until the view changes (as draw_picture)."""
        from PIL import Image
        src, (x0, y0, x1, y1) = pic
        corners = [self.project(x, y, z)[:2]
                   for x, y in ((x0, y1), (x1, y1), (x1, y0), (x0, y0))]
        (p0x, p0y), (p1x, p1y), _, (p3x, p3y) = corners
        iw, ih = src.size
        ax, ay = (p1x - p0x) / iw, (p1y - p0y) / iw
        bx, by = (p3x - p0x) / ih, (p3y - p0y) / ih
        det = ax * by - bx * ay
        if abs(det) < 1e-9:
            return
        W, H = self.size()
        xs, ys = [p[0] for p in corners], [p[1] for p in corners]
        sx0 = max(int(math.floor(min(xs))), 0)
        sy0 = max(int(math.floor(min(ys))), 0)
        sx1 = min(int(math.ceil(max(xs))), W)
        sy1 = min(int(math.ceil(max(ys))), H)
        if sx1 - sx0 < 1 or sy1 - sy0 < 1:
            return
        dx, dy = sx0 - p0x, sy0 - p0y
        coef = (by / det, -bx / det, (by * dx - bx * dy) / det,
                -ay / det, ax / det, (-ay * dx + ax * dy) / det)
        key = (sx1 - sx0, sy1 - sy0, tuple(round(c, 6) for c in coef))
        if warped.get('key') != key:
            out = src.transform((sx1 - sx0, sy1 - sy0), Image.AFFINE, coef,
                                resample=Image.BILINEAR)
            try:
                from PIL import ImageTk
                img = ImageTk.PhotoImage(out, master=self.root)
            except ImportError:
                import base64
                import io
                buf = io.BytesIO()
                out.save(buf, 'PNG', compress_level=1)
                img = self.tk.PhotoImage(
                    master=self.root,
                    data=base64.b64encode(buf.getvalue()).decode('ascii'))
            warped.update(key=key, img=img)
        self.canvas.create_image(sx0, sy0, image=warped['img'], anchor='nw')

    # -------------------------------------------------------- routines ----
    def build_routines_tab(self, rb, rows):
        """Routines tab: pick a station's routine and slide it to any point
        of its path; Auto lets the routines walk by themselves."""
        tk, ttk = self.tk, self.ttk
        rt = rb.tab('Routines')
        g = rb.group(rt, 'AUTO')
        r1, r2 = rows(g)
        self.v_rauto = tk.BooleanVar(value=False)
        self._check(r1, 'Auto routines', self.v_rauto,
                    cmd=lambda: self.send(('routines', 'auto',
                                           bool(self.v_rauto.get()))))
        self._btn(r2, 'Play all', lambda: (self.v_rauto.set(True),
                  self.send(('routines', 'play'))), width=8, accent=True)
        self._btn(r2, 'Stop all', lambda: (self.v_rauto.set(False),
                  self.send(('routines', 'stop'))), width=8)
        g = rb.group(rt, 'POSITION ON THE ROUTINE')
        r1, r2 = rows(g)
        self.rt_var = tk.StringVar()
        self.rt_box = ttk.Combobox(r1, textvariable=self.rt_var,
                                   state='readonly', width=14)
        self.rt_box.pack(side='left', padx=2)
        self.rt_box.bind('<<ComboboxSelected>>',
                         lambda e: self._rt_selected())
        self.rt_pct = tk.Label(r1, text='0 %', bg=C['bar'], fg=C['text'],
                               width=6, font=('TkDefaultFont', 9))
        self.rt_pct.pack(side='left', padx=4)
        self.rt_pos = tk.DoubleVar(value=0.0)
        self.rt_scale = tk.Scale(r2, from_=0, to=100, resolution=0.5,
                                 orient='horizontal', length=360,
                                 showvalue=False, variable=self.rt_pos,
                                 bg=C['bar'], fg=C['text'],
                                 troughcolor=C['btn'], highlightthickness=0,
                                 bd=0, sliderrelief='flat',
                                 command=self._rt_slide)
        self.rt_scale.pack(side='left', padx=2)
        self._rt_drag, self._rt_job = False, None
        self.rt_scale.bind('<ButtonPress-1>',
                           lambda e: setattr(self, '_rt_drag', True))
        self.rt_scale.bind('<ButtonRelease-1>', lambda e: (
            setattr(self, '_rt_drag', False), self._rt_send()))

    def _rt_progress(self, name):
        """0-1 along the routine; for All, the average of every routine."""
        routes = self.data.get('routes') or {}
        rs = list(routes.values()) if name == RT_ALL else \
            [routes.get(name) or {}]
        rs = [r for r in rs if r] or [{}]
        return sum(float(r.get('progress') or 0) for r in rs) / len(rs)

    def _rt_selected(self):
        name = self.rt_var.get()
        if name and name != RT_ALL and self.node(name):
            self.selected = name           # shows its path on the map
        self.rt_pos.set(round(100 * self._rt_progress(name), 1))
        self.rt_pct.configure(text='%.0f %%' % self.rt_pos.get())

    def _rt_slide(self, _value=None):
        """Slider moved: auto off (the routine stays where you put it),
        the station follows while you drag (at most every 120 ms)."""
        self.rt_pct.configure(text='%.0f %%' % self.rt_pos.get())
        if self.v_rauto.get():
            self.v_rauto.set(False)
            self.send(('routines', 'auto', False))
        if self._rt_job is None:
            self._rt_job = self.root.after(120, self._rt_send)

    def _rt_send(self):
        self._rt_job = None
        name = self.rt_var.get()
        if name:
            self.send(('routines', 'seek', name,
                       round(self.rt_pos.get() / 100.0, 4)))

    def _rt_refresh(self):
        """Keep the routine list and, while routines walk, the slider in
        step with the simulation (called from tick)."""
        if getattr(self, 'rt_box', None) is None:
            return
        routes = self.data.get('routes') or {}
        names = ([RT_ALL] if len(routes) > 1 else []) + sorted(routes)
        if list(self.rt_box.cget('values') or ()) != names:
            self.rt_box.configure(values=names)
            if names and self.rt_var.get() not in names:
                self.rt_var.set(names[0])
                self._rt_selected()
        name = self.rt_var.get()
        rs = list(routes.values()) if name == RT_ALL else \
            [routes.get(name)] if routes.get(name) else []
        if rs and not self._rt_drag and self._rt_job is None and \
                any(r.get('state') == 'running' for r in rs):
            self.rt_pos.set(round(100 * self._rt_progress(name), 1))
            self.rt_pct.configure(text='%.0f %%' % self.rt_pos.get())

    def draw_route(self):
        """The path the selected station's routine takes (simapi)."""
        r = (self.data.get('routes') or {}).get(self.selected)
        if not r or len(r.get('path') or ()) < 2:
            return
        cv = self.canvas
        pts = [self.project(*p)[:2] for p in r['path']]
        col = C.get('sta', '#e0761a')
        cv.create_line([v for q in pts for v in q], fill=col, width=2,
                       dash=(6, 4), arrow='last', arrowshape=(10, 12, 4))
        for x, y in pts[1:-1]:
            cv.create_oval(x - 3, y - 3, x + 3, y + 3, outline=col)
        x, y = pts[-1]
        cv.create_text(x + 8, y - 10, anchor='w', fill=col,
                       font=('TkDefaultFont', 8, 'bold'),
                       text='%s routine: %s, %d%% (%s)' % (
                           self.selected, r.get('state'),
                           round(100 * (r.get('progress') or 0)),
                           r.get('play')))

    def draw_selection(self):
        if not self.sel_item:
            return
        kind, i = self.sel_item
        cv = self.canvas
        try:
            if kind == 'wall':
                w = self.walls()[i]
                pts = [self.project(x, y, w['z'] + max(float(w['height']), 0))
                       [:2] for x, y in wall_corners(w)]
            else:
                pts = [self.project(*c)[:2] for c in
                       self.pic_corners(self.layout['pictures'][i])]
        except (IndexError, KeyError):
            self.sel_item = None
            return
        cv.create_polygon([v for q in pts for v in q], fill='',
                          outline=C['ap'], width=2, dash=(6, 3))

    # ------------------------------------------------------------ walls ----
    def view_grad(self):
        sy, cy = math.sin(self.yaw), math.cos(self.yaw)
        sp, cp = math.sin(self.pitch), math.cos(self.pitch)
        return (sy * sp, cy * sp, -cp)

    @staticmethod
    def box_faces(cs, z0, z1, rot):
        a = math.radians(rot)
        ux, uy = math.cos(a), math.sin(a)
        px, py = -uy, ux
        c0, c1, c2, c3 = cs
        return [
            ([c + (z1,) for c in cs], (0, 0, 1), 'top'),
            ([c + (z0,) for c in reversed(cs)], (0, 0, -1), 'bottom'),
            ([c0 + (z0,), c1 + (z0,), c1 + (z1,), c0 + (z1,)], (-px, -py, 0),
             'side'),
            ([c1 + (z0,), c2 + (z0,), c2 + (z1,), c1 + (z1,)], (ux, uy, 0),
             'side'),
            ([c2 + (z0,), c3 + (z0,), c3 + (z1,), c2 + (z1,)], (px, py, 0),
             'side'),
            ([c3 + (z0,), c0 + (z0,), c0 + (z1,), c3 + (z1,)], (-ux, -uy, 0),
             'side'),
        ]

    def wall_items(self, pos):
        """Draws flat walls now; returns depth-sorted items for 3D faces.
        Camera modes: solid, fade (walls in front of the camera become
        see-through), cutaway (lowered to a stub), outline."""
        cv = self.canvas
        self._wall_late, self.wall_hits = [], []
        items = []
        walls = self.walls()
        if not self.v_walls.get() or not walls:
            return items
        mode = self.wall_mode()
        g = self.view_grad()
        tdepth = self.project(*self.target)[2]
        light = (-0.40, -0.55, 0.73)
        labels = self.v_labels.get()
        node_scr = [self.project(*p) for p in pos.values()]
        tilted = self.pitch > math.radians(8)
        for wi, w in enumerate(walls):
            col = _safe_color(w.get('color'))
            dark = _mix(col, '#000000', 0.4)
            glass = w.get('material') == 'glass'
            h, z0 = float(w['height']), float(w['z'])
            cs = wall_corners(w)
            if h <= 0:                                   # flat 2D wall
                pts = [self.project(x, y, z0)[:2] for x, y in cs]
                cv.create_polygon([v for q in pts for v in q],
                                  fill='' if mode == 'outline' else col,
                                  stipple='gray50', outline=dark, width=1.2)
                self.wall_hits.append((wi, pts))
                if labels:
                    cx = sum(q[0] for q in pts) / 4
                    cy = sum(q[1] for q in pts) / 4
                    self._wall_late.append(lambda cx=cx, cy=cy, w=w, d=dark:
                                           self.wall_label(w, cx, cy, d))
                continue

            def visible(f):
                n = f[1]
                return n[0] * g[0] + n[1] * g[1] + n[2] * g[2] < -1e-6
            faces = [f for f in self.box_faces(cs, z0, z0 + h, w['rotation'])
                     if visible(f)]
            scr = [[self.project(*c) for c in f[0]] for f in faces]
            front = False
            if mode in ('fade', 'cutaway') and tilted:
                cdepth = self.project(w['x'], w['y'], z0 + h / 2)[2]
                if cdepth < tdepth - 0.5:
                    front = True
                else:
                    polys = [[q[:2] for q in sp] for sp in scr]
                    for sx, sy, dd in node_scr:
                        if dd > cdepth and any(_in_poly(sx, sy, pp)
                                               for pp in polys):
                            front = True
                            break
            top_h = h
            if front and mode == 'cutaway':
                top_h = min(h, 0.35)
                faces = [f for f in self.box_faces(cs, z0, z0 + top_h,
                                                   w['rotation']) if visible(f)]
                scr = [[self.project(*c) for c in f[0]] for f in faces]
                ghost = [self.project(x, y, z0 + h)[:2] for x, y in cs]
                self._wall_late.append(
                    lambda gp=ghost, d=dark: self.canvas.create_polygon(
                        [v for q in gp for v in q], fill='', outline=d,
                        dash=(2, 4)))
            for f, sp in zip(faces, scr):
                n = f[1]
                if f[2] == 'top':
                    fill = _mix(col, '#ffffff', 0.2)
                else:
                    k = 0.62 + 0.38 * max(0.0, n[0] * light[0] +
                                          n[1] * light[1] + n[2] * light[2])
                    fill = _mix('#000000', col, k)
                stipple, dash = '', None
                if mode == 'outline':
                    fill = ''
                elif front and mode == 'fade':
                    stipple, dash = 'gray12', (3, 3)
                elif glass:
                    stipple = 'gray50'
                pts = [q[:2] for q in sp]
                flat = [v for q in pts for v in q]
                depth = sum(q[2] for q in sp) / len(sp)

                def draw(flat=flat, fill=fill, stipple=stipple, dash=dash,
                         dark=dark):
                    kw = {'stipple': stipple} if stipple and fill else {}
                    self.canvas.create_polygon(flat, fill=fill, outline=dark,
                                               width=1, dash=dash, **kw)
                items.append((depth, 'face', draw, wi, pts))
            if labels:
                lx, ly, _ = self.project(w['x'], w['y'], z0 + top_h)
                self._wall_late.append(lambda lx=lx, ly=ly, w=w, d=dark:
                                       self.wall_label(w, lx, ly - 9, d))
        return items

    def wall_label(self, w, x, y, col):
        if self.lod < 3 or not self.v_wall_names.get():
            return
        self.decl.add(
            5, x, y, '%s · %s %s dB%s' % (
                w['name'], w['material'], _g(wall_db(w)),
                '' if w.get('locked') else '  (movable)'), 8,
            fill=col if not self.v_dark.get() else _mix(col, '#ffffff', 0.5),
            font=(FONT[0], 8, 'bold'))

    def wall_connections(self, w):
        """Connections (Wi-Fi associations, ad-hoc / mesh) crossing w."""
        pos = self.positions()
        out = []
        for n in self.data['nodes']:
            if n['kind'] in CLIENT_KINDS and n.get('ap') in pos and \
                    n['name'] in pos:
                if wall_crossed(w, pos[n['name']], pos[n['ap']]):
                    out.append('%s -> %s%s' % (
                        n['name'], n['ap'],
                        ('  (RSSI %.1f dBm)' % n['rssi'])
                        if n.get('rssi') is not None else ''))
        for link in self.data['links']:
            if link[2] in ('adhoc', 'mesh') and link[0] in pos and \
                    link[1] in pos and wall_crossed(w, pos[link[0]],
                                                    pos[link[1]]):
                out.append('%s <-> %s  (%s)' % (link[0], link[1], link[2]))
        return out

    # --------------------------------------------------------- pictures ----
    def pic_source(self, pic, reduce=1):
        key = (pic.get('path'), reduce, pic_edits_key(pic))
        if key in self.pic_src:
            return self.pic_src[key]
        img = None
        try:
            from PIL import Image
            if reduce == 1:
                raw = self.pic_raw.get(pic['path'])
                if raw is None:
                    im = Image.open(pic['path'])
                    im.load()
                    im = im.convert('RGBA')
                    m = max(im.size)
                    if m > 2048:
                        k = 2048.0 / m
                        im = im.resize((max(1, int(im.size[0] * k)),
                                        max(1, int(im.size[1] * k))),
                                       Image.LANCZOS)
                    raw = self.pic_raw[pic['path']] = im
                img = apply_pic_edits(raw, pic)
            else:
                base = self.pic_source(pic, 1)
                img = base.reduce(reduce) if base is not None else None
        except Exception:
            img = None
        self.pic_src[key] = img
        return img

    def pic_corners(self, pic):
        src = self.pic_source(pic)
        aspect = src.size[1] / float(src.size[0]) if src is not None else 0.75
        W = float(pic['width'])
        H = W * aspect
        a = math.radians(float(pic['rotation']))
        ca, sa = math.cos(a), math.sin(a)
        return [(pic['x'] + lx * ca - ly * sa, pic['y'] + lx * sa + ly * ca,
                 pic['z'])
                for lx, ly in ((-W / 2, H / 2), (W / 2, H / 2),
                               (W / 2, -H / 2), (-W / 2, -H / 2))]

    def draw_picture(self, idx, pic):
        """Picture lying on the plane z = pic['z'], mapped with one affine
        transform (orthographic view) and cached until the view changes."""
        if not pic.get('visible', True):
            return
        cv = self.canvas
        corners = [self.project(*c)[:2] for c in self.pic_corners(pic)]
        src = self.pic_source(pic)
        if src is None:
            cv.create_polygon([v for q in corners for v in q], fill='',
                              outline=C['axis'], dash=(4, 3))
            return
        try:
            from PIL import Image
        except ImportError:
            return
        (p0x, p0y), (p1x, p1y), _, (p3x, p3y) = corners
        ratio = src.size[0] / max(math.hypot(p1x - p0x, p1y - p0y), 1)
        k = 1
        while k < 8 and ratio / (k * 2) >= 1.5:
            k *= 2
        if k > 1:
            src = self.pic_source(pic, k) or src
        iw, ih = src.size
        ax, ay = (p1x - p0x) / iw, (p1y - p0y) / iw
        bx, by = (p3x - p0x) / ih, (p3y - p0y) / ih
        det = ax * by - bx * ay
        if abs(det) < 1e-9:
            return
        W, H = self.size()
        xs, ys = [p[0] for p in corners], [p[1] for p in corners]
        x0, y0 = max(int(math.floor(min(xs))), 0), max(int(math.floor(min(ys))), 0)
        x1, y1 = min(int(math.ceil(max(xs))), W), min(int(math.ceil(max(ys))), H)
        if x1 - x0 < 1 or y1 - y0 < 1:
            return
        dx, dy = x0 - p0x, y0 - p0y
        coef = (by / det, -bx / det, (by * dx - bx * dy) / det,
                -ay / det, ax / det, (-ay * dx + ax * dy) / det)
        op = max(0, min(100, int(round(float(pic.get('opacity', 100))))))
        key = (pic_edits_key(pic), k, x1 - x0, y1 - y0, op,
               tuple(round(c, 6) for c in coef))
        cached = self.pic_tk.get(idx)
        if cached and cached[0] == key:
            img = cached[1]
        else:
            out = src.transform((x1 - x0, y1 - y0), Image.AFFINE, coef,
                                resample=Image.BILINEAR)
            if op < 100:
                out.putalpha(out.getchannel('A').point(
                    lambda a: a * op // 100))
            try:
                from PIL import ImageTk
                img = ImageTk.PhotoImage(out, master=self.root)
            except ImportError:
                import base64
                import io
                buf = io.BytesIO()
                out.save(buf, 'PNG', compress_level=1)
                img = self.tk.PhotoImage(
                    master=self.root,
                    data=base64.b64encode(buf.getvalue()).decode('ascii'))
            self.pic_tk[idx] = (key, img)
        cv.create_image(x0, y0, image=img, anchor='nw')

    def draw_grid(self):
        cv = self.canvas
        lo_x, lo_y, hi_x, hi_y = self.world_box()
        step = _nice_step(max(hi_x - lo_x, hi_y - lo_y))
        gx0 = math.floor(lo_x / step) * step
        gy0 = math.floor(lo_y / step) * step
        gx1 = math.ceil(hi_x / step) * step
        gy1 = math.ceil(hi_y / step) * step
        v = gx0
        while v <= gx1 + 1e-9:
            a = self.project(v, gy0, 0); b = self.project(v, gy1, 0)
            major = abs(v) < 1e-9
            cv.create_line(a[0], a[1], b[0], b[1],
                           fill=C['grid_major'] if major else C['grid'])
            cv.create_text(a[0], a[1] + 12, text='%g' % v, fill=C['axis'],
                           font=('TkDefaultFont', 8))
            v += step
        v = gy0
        while v <= gy1 + 1e-9:
            a = self.project(gx0, v, 0); b = self.project(gx1, v, 0)
            major = abs(v) < 1e-9
            cv.create_line(a[0], a[1], b[0], b[1],
                           fill=C['grid_major'] if major else C['grid'])
            cv.create_text(a[0] - 14, a[1], text='%g' % v, fill=C['axis'],
                           font=('TkDefaultFont', 8))
            v += step
        o = self.project(gx0, gy0, 0)
        ex = self.project(gx0 + step, gy0, 0)
        ey = self.project(gx0, gy0 + step, 0)
        ez = self.project(gx0, gy0, step)
        for end, label, col in ((ex, 'x', C['x']), (ey, 'y', C['y']),
                                (ez, 'z', C['z'])):
            cv.create_line(o[0], o[1], end[0], end[1], fill=col, width=2,
                           arrow='last')
            cv.create_text(end[0] + 8, end[1] - 6, text=label, fill=col,
                           font=('TkDefaultFont', 9, 'bold'))

    def draw_rf(self, a, b, t, ok, rssi=None, nwalls=0, wl=0.0, screen_points=None):
        """A radio link: soft glow + a travelling sine wave."""
        cv = self.canvas
        (x1, y1, _), (x2, y2, _) = screen_points or (self.project(*a), self.project(*b))
        L = math.hypot(x2 - x1, y2 - y1)
        if L < 2:
            return
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        nx, ny = -uy, ux
        dark = self.v_dark.get()

        if not ok:
            color, glow = '#cc3a2f', '#f3d0cc'
        elif rssi is None or rssi >= -50:
            color, glow = '#16a05a', '#cdebd9'          # excellent
        elif rssi >= -65:
            color, glow = '#7cb342', '#dcedc8'          # good
        elif rssi >= -75:
            color, glow = '#f39c12', '#fdebd0'          # fair
        else:
            color, glow = '#cc3a2f', '#f3d0cc'          # poor
        if dark:
            glow = _mix(glow, C['bg'], 0.8)

        cv.create_line(x1, y1, x2, y2, fill=glow,
                       width=8, capstyle='round')
        wl_, amp, speed = 16.0, 4.5, 40.0
        pts = []
        steps = max(int(L / 2.5), 8)
        for i in range(steps + 1):
            d = L * i / steps
            env = min(1.0, d / 12.0, (L - d) / 12.0)      # taper the ends
            off = amp * env * math.sin(2 * math.pi * (d - speed * t) / wl_)
            pts += [x1 + ux * d + nx * off, y1 + uy * d + ny * off]
        cv.create_line(*pts, fill=color, width=3, smooth=True)
        walls_txt = ('  %d wall%s -%s dB' % (nwalls, '' if nwalls == 1 else 's',
                                             _g(wl))) if nwalls else ''
        if rssi is not None and self.lod < 2:
            pass                                   # far away: line only
        elif rssi is not None:
            text = '%.1f dBm%s' % (rssi, walls_txt)
            cv.create_text((x1 + x2) / 2, (y1 + y2) / 2 - 15, text=text,
                           fill=color, font=('TkDefaultFont', 10, 'bold'))
        elif not ok:
            cv.create_text((x1 + x2) / 2, (y1 + y2) / 2 - 12,
                           text='OUT OF RANGE' + walls_txt, fill='#cc3a2f',
                           font=('TkDefaultFont', 8, 'bold'))
        elif walls_txt and self.lod >= 2:
            cv.create_text((x1 + x2) / 2, (y1 + y2) / 2 - 12,
                           text=walls_txt.strip(), fill=color,
                           font=('TkDefaultFont', 8, 'bold'))

    def draw_node(self, n, x, y):
        cv = self.canvas
        kind, name = n['kind'], n['name']
        W, H = self.size()
        if name != self.selected and not on_screen((x,), (y,), W, H, 30):
            return                               # culled: off screen
        hl = (self.hover == name) or (self.drag and self.drag.get('name') == name)
        if name == self.selected:
            cv.create_oval(x - 19, y - 19, x + 19, y + 19, fill='',
                           outline=C['select'], dash=(2, 3))
        draw_icon(cv, n.get('icon') or (self.layout.get('icons') or {}).get(
            name) or kind, x, y, ow=C['select'] if hl else C['outline'])
        if kind == 'ap' and self.v_badges.get():
            cnt = len(self.clients_of(name))
            bx, by = x + 15, y - 13
            cv.create_oval(bx - 8, by - 8, bx + 8, by + 8,
                           fill=C['rf'] if cnt else C['axis'],
                           outline=C['outline'], width=1.5)
            cv.create_text(bx, by, text=str(cnt), fill='white',
                           font=('TkDefaultFont', 8, 'bold'))
        must = name == self.selected or self.hover == name
        if self.lod >= 1 or must:
            label = name + (' (auto)' if kind == 'ctrl' and self.is_auto(name) else '')
            self.decl.add(0 if must else (1 if kind == 'ap' else 2), x, y + 20,
                          label, 10, fill=C['text'],
                          font=(FONT[0], 10, 'bold'))
        self.hits.append((name, x, y))

    # station activity badges: one icon and animation per state
    ACTIVITY = {      # state: (colour, label)
        'idle': ('#16a05a', 'Connected'),
        'traffic': ('#2d7ff9', 'Traffic'),
        'connecting': ('#8e5cf7', 'Connecting'),
        'searching': ('#f39c12', 'Searching'),
        'no_ap': ('#cc3a2f', 'No AP in range'),
        'off': ('#7f8c8d', 'Disconnected'),
        'manual': ('#7f8c8d', 'Manual'),
    }

    def draw_activity(self, projected):
        """A badge at the lower left of each station: icon + animation of
        what it is doing, a line of text under its name, and for a station
        connecting a moving dashed line to the AP it is trying."""
        cv = self.canvas
        t = (time.time() - self.t0) if self.v_anim.get() else 0.0
        states = self.data.get('sta_state') or {}
        for name, rec in states.items():
            if name not in projected:
                continue
            x, y = projected[name][:2]
            state = rec.get('state', 'idle')
            col, _ = self.ACTIVITY.get(state, ('#7f8c8d', ''))
            bx, by = x - 16, y - 13
            r = 8
            # -- per-state animation behind / around the badge
            if state == 'idle':                      # slow calm pulse
                f = (t / 2.4) % 1.0
                R = r + 7 * f
                cv.create_oval(bx - R, by - R, bx + R, by + R, outline=_mix(
                    col, C['bg'], f), width=1.5)
            elif state == 'traffic':                 # fast double ripple
                for k in (0, 0.5):
                    f = (t / 0.9 + k) % 1.0
                    R = r + 9 * f
                    cv.create_oval(bx - R, by - R, bx + R, by + R,
                                   outline=_mix(col, C['bg'], f), width=2)
            elif state == 'searching':               # radar sweep + cooldown
                a = (t * 240) % 360
                cv.create_arc(bx - r - 6, by - r - 6, bx + r + 6, by + r + 6,
                              start=-a, extent=50, style='pieslice',
                              fill=_mix(col, C['bg'], 0.55), outline='')
                left = max(0.0, float(rec.get('until', 0)) - time.time())
                frac = min(1.0, left / SEARCH_COOLDOWN_S)
                if frac > 0:                           # draining ring
                    cv.create_arc(bx - r - 3, by - r - 3, bx + r + 3,
                                  by + r + 3, start=90, extent=-360 * frac,
                                  style='arc', outline=col, width=2.5)
            elif state == 'connecting':              # spinner + dashes
                a = (t * 360) % 360
                cv.create_arc(bx - r - 4, by - r - 4, bx + r + 4, by + r + 4,
                              start=-a, extent=100, style='arc', outline=col,
                              width=2.5)
                tgt = projected.get(rec.get('target'))
                if tgt:
                    off = -(t * 30) % 12
                    cv.create_line(x, y, tgt[0], tgt[1], fill=col, width=2,
                                   dash=(6, 6), dashoffset=int(off))
            elif state == 'no_ap':                   # slow blink
                if int(t * 1.5) % 2 == 0:
                    cv.create_oval(bx - r - 4, by - r - 4, bx + r + 4,
                                   by + r + 4, outline=col, width=2)
            # -- the badge and its icon
            cv.create_oval(bx - r, by - r, bx + r, by + r, fill=col,
                           outline=C['outline'], width=1.5)
            self._activity_icon(state, bx, by, t, rec)
            # -- what it is doing (always while busy; when idle only up
            # close, hovered or selected)
            must = name == self.selected or self.hover == name
            if (self.v_sta_text.get() and (state != 'idle' or
                                            self.lod >= 3)) or must:
                text = rec.get('text', '')
                if state == 'searching':
                    left = max(0, float(rec.get('until', 0)) - time.time())
                    text += '\nnext scan in %d s' % math.ceil(left)
                cv.create_text(x, y + 31, text=text, fill=col, anchor='n',
                               width=150, justify='center',
                               font=(FONT[0], 8, 'bold'))

    def _activity_icon(self, state, x, y, t, rec):
        cv, w = self.canvas, '#ffffff'
        if state == 'idle':                          # check mark
            cv.create_line(x - 4, y, x - 1, y + 3, x + 4, y - 3, fill=w,
                           width=2, capstyle='round', joinstyle='round')
        elif state == 'traffic':                     # up / down arrows
            bob = 1.5 * math.sin(t * 8)
            upc = w if rec.get('up') else _mix(w, '#2d7ff9', 0.6)
            dnc = w if rec.get('down') else _mix(w, '#2d7ff9', 0.6)
            cv.create_line(x - 2.5, y + 4 - bob, x - 2.5, y - 4 - bob,
                           fill=upc, width=1.8, arrow='last',
                           arrowshape=(4, 4, 2))
            cv.create_line(x + 2.5, y - 4 + bob, x + 2.5, y + 4 + bob,
                           fill=dnc, width=1.8, arrow='last',
                           arrowshape=(4, 4, 2))
        elif state == 'searching':                   # magnifier
            cv.create_oval(x - 4, y - 4, x + 2, y + 2, outline=w, width=1.6)
            cv.create_line(x + 1.5, y + 1.5, x + 4.5, y + 4.5, fill=w,
                           width=2, capstyle='round')
        elif state == 'connecting':                  # three chasing dots
            for k in range(3):
                on = int(t * 4) % 3 == k
                cv.create_oval(x - 5 + 4 * k, y - 1 - (1 if on else 0),
                               x - 3 + 4 * k, y + 1 - (1 if on else 0),
                               fill=w if on else _mix(w, '#8e5cf7', 0.5),
                               outline='')
        elif state == 'no_ap':                       # Wi-Fi arcs, struck
            for k, rr in enumerate((5, 3)):
                cv.create_arc(x - rr, y - rr + 2, x + rr, y + rr + 2,
                              start=45, extent=90, style='arc', outline=w,
                              width=1.3)
            cv.create_line(x - 5, y + 4, x + 5, y - 5, fill=w, width=1.8)
        else:                                        # off / manual: pause
            cv.create_line(x - 2, y - 4, x - 2, y + 4, fill=w, width=2)
            cv.create_line(x + 2, y - 4, x + 2, y + 4, fill=w, width=2)

    def is_auto(self, name):
        for n in self.data['nodes']:
            if n['name'] == name:
                return n['xyz'] is None and name not in self.local
        return False

    def draw_overlay(self):
        cv = self.canvas
        w, h = self.size()
        # legend
        x, y = 12, 16
        for kind, text in (('ap', 'Access point'), ('sta', 'Station'),
                           ('car', 'Car'), ('host', 'Host'),
                           ('switch', 'Switch'), ('ctrl', 'Controller')):
            draw_icon(cv, kind, x + 7, y + (3 if kind == 'ap' else 0),
                      ow=C['outline'], s=0.55)
            cv.create_text(x + 18, y, text=text, anchor='w', fill=C['text'],
                           font=('TkDefaultFont', 9))
            x += 26 + 7 * len(text)
        for kind, text, dash, col, wd in (
                ('rf', 'Wireless', None, C['rf'], 2),
                ('peer', 'Ad-hoc / mesh', (6, 4), C['peer'], 2),
                ('wired', 'Cable', None, C['wired'], 3),
                ('control', 'Control', (6, 4), C['control'], 2),
                ('wall', 'Wall', None, C['wall'], 6),
                ('pkt', 'Packet', None, C['pkt_wifi'], 0)):
            if kind == 'rf':
                pts = []
                for i in range(13):
                    pts += [x + i * 2, y + 3 * math.sin(i * 1.1)]
                cv.create_line(*pts, fill=col, width=wd, smooth=True)
            elif kind == 'pkt':
                for i, c in enumerate((C['pkt_wifi'], C['pkt_wired'],
                                       C['pkt_peer'])):
                    cv.create_oval(x + i * 8, y - 3, x + i * 8 + 6, y + 3,
                                   fill=c, outline='')
            else:
                cv.create_line(x, y, x + 24, y, fill=col, width=wd, dash=dash)
            cv.create_text(x + 30, y, text=text, anchor='w', fill=C['text'],
                           font=('TkDefaultFont', 9))
            x += 40 + 7 * len(text)
        # help
        cv.create_text(12, h - 12, anchor='sw', fill=C['muted'],
                       font=('TkDefaultFont', 8),
                       text='drag: rotate   right-drag: pan   wheel: zoom   '
                            'drag device: move   Shift+drag: height   '
                            'double-click device: details   D: devices list'
                            '   T/3/F: top/3D/fit   F1: help   Ctrl+K: search')
        self._anim_layer('tip', self.draw_hover_tip)

    def draw_hover_tip(self):
        if not (self.drag and self.drag.get('mode') == 'rotate'):
            if self.hover:
                self.draw_tip(self.node_tip(self.hover))
            elif self.hover_wall is not None:
                self.draw_tip(self.wall_tip(self.hover_wall))

    def node_tip(self, name, advanced=None):
        """Tooltip lines. Basic: who / where / connection. Advanced: every
        detail the editor shows, with the values Mininet-WiFi simulates."""
        if advanced is None:
            advanced = self.tip_mode.get() == 'advanced'
        n = self.node(name)
        pos = self.positions()
        p = pos.get(name)
        if not n or not p:
            return []
        info = n.get('info') or {}
        L = ['%s  (%s)' % (n['name'], KIND_LABEL.get(n['kind'], n['kind'])),
             'position: %.1f, %.1f, %.1f' % tuple(p)]
        if n['kind'] in CLIENT_KINDS:
            L.append('connected to: %s' % (n['ap'] or 'nothing'))
            L.append('RSSI (simulated): %.1f dBm' % n['rssi']
                     if n.get('rssi') is not None else 'RSSI: unavailable')
        if n['kind'] == 'ap':
            cl = self.clients_of(name)
            L.append('connected devices: %d%s' % (
                len(cl), ('  (%s)' % ', '.join(c['name'] for c in cl))
                if cl else ''))
        if info.get('ip') and not advanced:
            L.append('ip: %s' % info['ip'])
        if not advanced:
            return L
        L.append('class: %s' % info.get('class', '?'))
        if n['range'] > 0:
            L.append('range: %s m' % _g(n['range']))
        for e in info.get('wintfs') or []:
            bits = [e['name']]
            for k, lab in (('mode', 'mode'), ('ssid', 'ssid'),
                           ('channel', 'ch'), ('freq', 'freq'),
                           ('txpower', 'txpower'), ('antennaGain', 'gain'),
                           ('ip', 'ip'), ('mac', 'mac')):
                if e.get(k) not in (None, ''):
                    bits.append('%s=%s' % (lab, _g(e[k])))
            if e.get('assoc'):
                bits.append('-> %s' % e['assoc'])
            L.append('  ' + '  '.join(bits))
        for e in info.get('intfs') or []:
            L.append('  %s  ip=%s  mac=%s' % (e['name'], e.get('ip') or '-',
                                              e.get('mac') or '-'))
        for k in ('dpid', 'failMode', 'protocols'):
            if info.get(k):
                L.append('%s: %s' % (k, info[k]))
        if n['kind'] == 'ctrl' and info.get('ip'):
            L.append('controller: %s:%s %s' % (info['ip'], _g(info.get(
                'port', '')), info.get('protocol', '')))
        if n['kind'] in CLIENT_KINDS and n.get('ap') in pos:
            ap = self.node(n['ap'])
            d = math.dist(p, pos[n['ap']])
            L.append('distance to %s: %s m  (AP range %s m)' % (
                n['ap'], _g(d), _g(ap['range'] if ap else 0)))
            wl, hit = wall_loss(self.walls(), p, pos[n['ap']])
            L.append('walls on the path: %s' % (
                '%s  (-%s dB)' % (', '.join(w['name'] for w in hit), _g(wl))
                if hit else 'none'))
        if n['kind'] == 'ap':
            for c in self.clients_of(name):
                if c['name'] in pos:
                    wl, hit = wall_loss(self.walls(), pos[c['name']], p)
                    L.append('  %s  %s m  RSSI %s%s' % (
                        c['name'], _g(math.dist(pos[c['name']], p)),
                        ('%.1f dBm' % c['rssi']) if c.get('rssi') is not None
                        else '?', ('  %d wall(s) -%s dB' % (len(hit), _g(wl)))
                        if hit else ''))
        out = [t for t in self.data.get('traffic') or [] if t[0] == name]
        inn = [t for t in self.data.get('traffic') or [] if t[1] == name]
        if out or inn:
            L.append('traffic out: %s' % _rate(sum(t[3] for t in out),
                                               sum(t[4] for t in out)))
            L.append('traffic in:  %s' % _rate(sum(t[3] for t in inn),
                                               sum(t[4] for t in inn)))
        if name in (self.layout.get('locked_devices') or []):
            L.append('locked in the editor file')
        return L

    def wall_tip(self, i):
        try:
            w = self.walls()[i]
        except IndexError:
            return []
        cr = self.wall_connections(w)
        L = ['%s  (wall, %s)' % (w['name'], w['material']),
             'loss: %s dB%s' % (_g(wall_db(w)), (
                 '  (base %s dB, thickness x%s)' % (_g(w['loss']),
                                                    _g(w['thick_mult'])))
                 if w.get('thick_mult') and w['material'] != 'custom' else ''),
             '%s x %s m, %s' % (_g(w['length']), _g(w['thickness']),
                                ('%s m high from z=%s' % (_g(w['height']),
                                                         _g(w['z'])))
                                if float(w['height']) > 0 else 'flat 2D wall'),
             'connections through it: %d' % len(cr)]
        L += ['  ' + c for c in cr[:12]]
        if len(cr) > 12:
            L.append('  ... %d more' % (len(cr) - 12))
        L.append('locked (fixed)' if w.get('locked') else
                 'unlocked: drag to move it')
        if w.get('group'):
            L.append('group: %s' % w['group'])
        return L

    def draw_tip(self, lines):
        if not lines:
            return
        cv = self.canvas
        mx, my = self.mouse
        tid = cv.create_text(mx + 16, my - 12, text='\n'.join(lines),
                             anchor='sw', fill=C['tip_fg'],
                             font=('TkDefaultFont', 9))
        b = cv.bbox(tid)
        W, H = self.size()
        dx = min(0, W - 6 - b[2])                  # keep it on screen
        dy = max(0, 6 - b[1])
        if dx or dy:
            cv.move(tid, dx, dy)
            b = cv.bbox(tid)
        bg = cv.create_rectangle(b[0] - 7, b[1] - 5, b[2] + 7, b[3] + 5,
                                 fill=C['tip_bg'], outline='')
        cv.tag_raise(tid, bg)

    def update_status(self, pos, nodes):
        lines, warn = [], False
        api = self.data.get('api')
        if api:                                  # always the first line
            lines.append('API  id %s   key %s   127.0.0.1:%s   (Y: copy '
                         'key   I: copy Intelligent Wi-Fi command)' % (
                             api.get('id'), api.get('key'), api.get('port')))
        clock = self.data.get('clock')
        if clock:
            lines.append('Clock  %s   day %s   %s   (x%g)' % (
                clock.get('time'), clock.get('day'), clock.get('phase'),
                clock.get('speed') or 1))
        roam = self.data.get('roam')
        if roam:
            lines.append(roam['message'])
        txt, until = self.notice
        if txt and until > time.time():
            lines.append('>  ' + txt)
        for wtxt in self.layout.get('warnings') or []:
            warn = True
            lines.append('!  ' + wtxt)
        for n in self.data['nodes']:
            if n['name'] not in pos:
                warn = True
                lines.append('!  %s has no position, so it is not drawn  '
                             '(add position="x,y,z")' % n['name'])
            elif n['kind'] in CLIENT_KINDS:
                ap = n['ap']
                if ap and ap in pos:
                    d = math.dist(pos[n['name']], pos[ap])
                    rng = nodes[ap]['range']
                    state = 'in range' if d <= rng else 'OUT OF RANGE'
                    wl, hit = wall_loss(self.walls(), pos[n['name']], pos[ap])
                    lines.append('%s  ->  %s    %.0f m   (%s, AP range %g m)%s'
                                 % (n['name'], ap, d, state, rng,
                                    ('   through %s (-%s dB)' % (
                                        ', '.join(w['name'] for w in hit),
                                        _g(wl))) if hit else ''))
                else:
                    lines.append('%s  ->  not connected' % n['name'])
        walls, pics = self.walls(), self.layout.get('pictures') or []
        if walls or pics:
            src = os.path.basename(self.layout.get('source') or '') or 'layout'
            lines.append('%s: %d wall%s, %d picture%s' % (
                src, len(walls), '' if len(walls) == 1 else 's', len(pics),
                '' if len(pics) == 1 else 's'))
        if not self.data['nodes']:
            lines.append('Waiting for network data...')
        text = '\n'.join(lines[:6]) or ' '
        if text != self.status.cget('text'):
            self.status.config(text=text, fg=C['warn'] if warn else C['text'])

    # ---------------------------------------------------- devices list ----
    def open_tree(self):
        if self.tree and self.tree.alive:
            self.tree.top.lift()
            self.tree.refresh()
        else:
            self.tree = _TreePanel(self.tk, self.root, self)

    def draw_kind_icon(self, cv, kind, x, y):
        draw_icon(cv, kind, x, y + (3 if kind == 'ap' else 0), s=0.6,
                  ow=C['outline'])

    def tree_rows(self):
        nodes = [(n['name'], n['kind']) for n in self.data['nodes']]
        edges = []
        for link in self.data['links']:
            edges.append((link[0], link[1], link[2],
                          link[3] if len(link) > 3 else ''))
        for n in self.data['nodes']:
            if n['kind'] in CLIENT_KINDS and n.get('ap'):
                edges.append((n['ap'], n['name'], 'wifi',
                              ('%.1f dBm' % n['rssi'])
                              if n.get('rssi') is not None else ''))
        rows = build_tree(nodes, edges)
        tr = self.data.get('traffic') or []
        for r in rows:
            n = self.node(r['name'])
            info = n.get('info') or {}
            bits = [KIND_LABEL.get(n['kind'], n['kind'])]
            if info.get('ip'):
                bits.append(str(info['ip']))
            if n['kind'] == 'ap':
                bits.append('%d clients' % len(self.clients_of(n['name'])))
            if n['kind'] in CLIENT_KINDS and not n.get('ap') and \
                    not any(l[2] in ('adhoc', 'mesh') and n['name'] in l[:2]
                            for l in self.data['links']):
                bits.append('not connected')
            pk = sum(t[3] for t in tr if r['name'] in t[:2])
            if pk:
                bits.append('%s pkt/s' % _g(pk))
            r['detail'] = '  '.join(bits)
        return rows

    def tree_select(self, row):
        self.selected = row['name']
        self.redraw()

    def tree_activate(self, row):
        self.go_to(row['name'])
        self.open_details(row['name'])

    def tree_menu(self, m, row):
        name = row['name']
        n = self.node(name)
        m.add_command(label='Go to %s' % name, command=lambda: self.go_to(name))
        m.add_command(label='Details...', command=lambda: self.open_details(
            name))
        if n and n['kind'] in CLIENT_KINDS:
            m.add_separator()
            sub = self.tk.Menu(m, tearoff=0, bg=C['btn'], fg=C['text'],
                               activebackground=C['ap'],
                               activeforeground='white')
            for ap in (x for x in self.data['nodes'] if x['kind'] == 'ap'):
                sub.add_command(label=ap['name'] + (
                    '  (current)' if ap['name'] == n.get('ap') else ''),
                    command=lambda a=ap['name']: self.request(
                        ('assoc', name, a),
                        'asking %s to associate with %s...' % (name, a)))
            m.add_cascade(label='Associate with', menu=sub)
            m.add_command(label='Disconnect', command=lambda: self.request(
                ('disassoc', name), 'disconnecting %s...' % name))
            manual = (self.data.get('sta_state') or {}).get(
                name, {}).get('manual', False)
            v = self.tk.BooleanVar(value=not manual)
            m.add_checkbutton(
                label='Auto-connect (off: joins only when told)', variable=v,
                command=lambda: self.request(
                    ('autoconnect', name, v.get()),
                    'auto-connect %s for %s...' % (
                        'on' if v.get() else 'off', name)))
        m.add_separator()
        m.add_command(label='Live config (not saved)...',
                      command=lambda: self.open_live(name))
        m.add_command(label='Open terminal (xterm)', command=lambda: self.request(
            ('term', name), 'opening a terminal for %s...' % name))

    def request(self, msg, text):
        self.notice = (text, time.time() + 6)
        self.send(msg)
        self.redraw()

    def open_details(self, name):
        """Live details window (advanced tooltip) for one device."""
        old = self.details.get(name)
        if old is not None and old.winfo_exists():
            old.lift()
            return
        tk = self.tk
        top = tk.Toplevel(self.root)
        top.title('%s - details' % name)
        top.configure(bg=C['bg'])
        top.geometry('430x420')
        txt = tk.Text(top, bg=C['btn'], fg=C['text'], relief='flat',
                      font=('TkFixedFont', 9), highlightthickness=0,
                      padx=8, pady=6, wrap='none')
        bar = tk.Frame(top, bg=C['bar'], padx=6, pady=6)
        bar.pack(side='bottom', fill='x')
        txt.pack(fill='both', expand=True)
        self._btn(bar, 'Go to', lambda: self.go_to(name))
        self._btn(bar, 'Terminal', lambda: self.request(
            ('term', name), 'opening a terminal for %s...' % name))
        self._btn(bar, 'Live config', lambda: self.open_live(name))
        self._btn(bar, 'Close', top.destroy, side='right')
        self.details[name] = top

        job = [None]

        def refresh():
            if not top.winfo_exists():
                return
            lines = self.node_tip(name, advanced=True) or ['(gone)']
            body = '\n'.join(lines)
            if txt.get('1.0', 'end-1c') != body:
                txt.config(state='normal')
                txt.delete('1.0', 'end')
                txt.insert('1.0', body)
                txt.config(state='disabled')
            job[0] = top.after(500, refresh)

        def cancel(e):
            if e.widget is top and job[0] is not None:
                try:
                    top.after_cancel(job[0])
                except Exception:
                    pass
        top.bind('<Destroy>', cancel, add='+')
        refresh()

    # ------------------------------------------------- camera / props ----
    def save_view(self):
        self.request(('save_view', camera_state(self)),
                     'saving the view in the topology file...')

    def restore_view(self):
        cam = (self.layout.get('view') or {}).get('saved')
        if cam and apply_camera(self, cam):
            self.notice = ('saved view restored', time.time() + 4)
        else:
            self.notice = ('no saved view in the topology file yet',
                           time.time() + 4)
        self.redraw()

    def on_close(self):
        try:
            self.cam_saver.flush()
        except Exception:
            pass
        try:
            geo = saved_geometry(self.root)
            if geo:
                self.props.set('window', 'geometry', geo)
            self.props.set('window', 'ribbon_tab', self.ribbon.current)
            self.props.set('window', 'ribbon_collapsed', self.ribbon.collapsed)
            self.props.save()
        except Exception:
            pass
        self.root.destroy()

    # --------------------------------------------- live config / CLI ----
    def live_for_selected(self):
        name = self.selected or self.hover
        if not name:
            self.notice = ('pick a device in the Devices list (or click its '
                           'row) first', time.time() + 5)
            return self.open_tree()
        self.open_live(name)

    def open_live(self, name):
        w = self.live_wins.get(name)
        if w is not None and w.top.winfo_exists():
            return w.top.lift()
        self.live_wins[name] = _LiveConfig(self, name)

    def open_cli(self):
        if self.cli_win is not None and self.cli_win.top.winfo_exists():
            return self.cli_win.top.lift()
        self.cli_win = _CliWindow(self)

    def run(self):
        self.root.mainloop()


VIEWER_HELP = [
    ('Viewer', [
        ('drag a device', 'move it (Mininet-WiFi moves it too)'),
        ('Shift + drag a device', 'change its height'),
        ('drag an unlocked wall / picture', 'move it (walls: simulated too)'),
        ('double-click a device', 'live details window'),
        ('right-click a device', 'go to, details, associate, terminal...'),
        ('D / C', 'devices list / CLI terminal'),
        ('Y or F2', 'copy the simulator API key'),
        ('I or F3', 'copy the command that starts Intelligent Wi-Fi'),
        ('S / A / W / P / K', 'sphere / animation / walls / pictures / '
                              'packets on or off'),
        ('Ctrl+F1', 'collapse / expand the ribbon')]),
]


def _without_traffic(data):
    return dict((k, v) for k, v in (data or {}).items() if k != 'traffic')


class _Tagger(object):
    """Canvas stand-in that adds tags to every item it creates."""

    def __init__(self, canvas, tags):
        self._canvas, self._tags = canvas, tags

    def __getattr__(self, name):
        attr = getattr(self._canvas, name)
        if not name.startswith('create_'):
            return attr
        tags = self._tags

        def create(*args, **kw):
            t = kw.get('tags', ())
            kw['tags'] = ((t,) if isinstance(t, str) else tuple(t)) + tags
            return attr(*args, **kw)
        return create


class _LiveConfig(object):
    """Change a running device for testing - nothing is saved."""
    WIRELESS = (('range', 'Range (m)'), ('txpower', 'Tx power (dBm)'),
                ('antennaGain', 'Antenna gain (dBi)'),
                ('antennaHeight', 'Antenna height (m)'),
                ('channel', 'Channel'), ('mode', 'Mode (a b g n ac ax)'))

    def __init__(self, win, name):
        tk = win.tk
        self.win, self.name = win, name
        n = win.node(name) or {'kind': '?', 'info': {}}
        info = n.get('info') or {}
        w0 = (info.get('wintfs') or [{}])[0]
        top = self.top = tk.Toplevel(win.root)
        top.title('%s - live config' % name)
        top.configure(bg=C['bg'])
        head = tk.Frame(top, bg=C['bar'], padx=10, pady=8)
        head.pack(fill='x')
        ic = tk.Canvas(head, width=34, height=30, bg=C['bar'],
                       highlightthickness=0)
        draw_icon(ic, n['kind'], 17, 17 + (3 if n['kind'] == 'ap' else 0),
                  ow=C['outline'])
        ic.pack(side='left')
        tk.Label(head, text='%s  -  live configuration' % name, bg=C['bar'],
                 fg=C['text'], font=('TkDefaultFont', 11, 'bold')).pack(
            side='left', padx=8)
        tk.Label(top, text='Changes go to the running network only, for '
                 'testing. Nothing is saved to any file.', bg=C['bg'],
                 fg=C['warn'], font=('TkDefaultFont', 8)).pack(anchor='w',
                                                              padx=10)
        body = tk.Frame(top, bg=C['bg'], padx=12, pady=6)
        body.pack(fill='both', expand=True)
        self.vars, self.orig, r = {}, {}, 0

        def section(t):
            nonlocal r
            tk.Label(body, text=t, bg=C['bg'], fg=C['muted'],
                     font=('TkDefaultFont', 8, 'bold')).grid(
                row=r, column=0, columnspan=2, sticky='w', pady=(8, 2))
            r += 1

        def field(key, label, value):
            nonlocal r
            tk.Label(body, text=label, bg=C['bg'], fg=C['text']).grid(
                row=r, column=0, sticky='w', pady=2, padx=(0, 10))
            v = tk.StringVar(value='' if value is None else _g(value)
                             if isinstance(value, float) else str(value))
            tk.Entry(body, textvariable=v, width=18, relief='flat',
                     bg=C['btn'], fg=C['text'], insertbackground=C['text'],
                     highlightthickness=1, highlightbackground=C['grid_major']
                     ).grid(row=r, column=1, sticky='w')
            self.vars[key], self.orig[key] = v, v.get()
            r += 1
        pos = win.positions().get(name)
        section('POSITION')
        field('position', 'x, y, z (m)', ', '.join(_g(c) for c in pos)
              if pos else '')
        if n['kind'] in ('ap', 'sta', 'car'):
            section('RADIO  (%s)' % w0.get('name', 'wlan'))
            for key, label in self.WIRELESS:
                field(key, label, n.get('range') if key == 'range'
                      else w0.get(key))
        if n['kind'] in ('sta', 'car', 'host'):
            section('ADDRESSING')
            ip = w0.get('ip') or info.get('ip')
            if ip and '/' not in str(ip) and w0.get('prefixLen') not in (
                    None, ''):
                ip = '%s/%s' % (ip, _g(w0['prefixLen']))
            field('ip', 'IP / mask', ip)
        ifnames = [e['name'] for e in (info.get('intfs') or [])] + \
            [e['name'] for e in (info.get('wintfs') or [])]
        self.v_if = tk.StringVar(value=ifnames[0] if ifnames else '')
        if ifnames:
            section('TRAFFIC CONTROL  (tc / netem)')
            tk.Label(body, text='Interface', bg=C['bg'], fg=C['text']).grid(
                row=r, column=0, sticky='w')
            win.ttk.Combobox(body, textvariable=self.v_if, values=ifnames,
                             state='readonly', width=16).grid(
                row=r, column=1, sticky='w')
            r += 1
            for key, label in (('bw', 'Bandwidth (Mbit/s)'),
                               ('delay', 'Delay (e.g. 20ms)'),
                               ('jitter', 'Jitter (e.g. 5ms)'),
                               ('loss', 'Loss (%)')):
                field('tc_' + key, label, '')
        bar = tk.Frame(top, bg=C['bar'], padx=6, pady=6)
        bar.pack(fill='x', side='bottom')
        win._btn(bar, 'Apply', self.apply, accent=True)
        win._btn(bar, 'Close', top.destroy, side='right')

    def apply(self):
        ch, tc = {}, {}
        for k, v in self.vars.items():
            val = v.get().strip()
            if val == self.orig[k] or val == '':
                continue
            if k == 'position':
                try:
                    ch[k] = [float(c) for c in val.replace(',', ' ').split()]
                    if len(ch[k]) != 3:
                        raise ValueError
                    if self.win.in_wall(ch[k]):
                        self.win.notice = ('that position is inside a wall',
                                           time.time() + 4)
                        ch.pop(k)
                except ValueError:
                    ch.pop(k, None)
            elif k.startswith('tc_'):
                tc[k[3:]] = val
            else:
                ch[k] = val
        if ch:
            self.win.request(('live', self.name, ch), 'applying %s to %s...'
                             % (', '.join(ch), self.name))
            if 'position' in ch:
                self.win.local[self.name] = (tuple(ch['position']),
                                             time.time() + 2.0)
        if tc and self.v_if.get():
            self.win.request(('live_tc', self.name, self.v_if.get(), tc),
                             'traffic control on %s...' % self.v_if.get())
        for k, v in self.vars.items():
            self.orig[k] = v.get().strip()


class _CliWindow(object):
    """A Mininet CLI inside the GUI: commands run in the Mininet process,
    their output is shown here."""

    def __init__(self, win):
        tk = win.tk
        self.win, self.hist, self.hpos, self.busy = win, [], 0, False
        top = self.top = tk.Toplevel(win.root)
        top.title('Mininet-WiFi CLI')
        top.configure(bg='#16171a')
        top.geometry('760x460')
        self.txt = tk.Text(top, bg='#16171a', fg='#d8d8d4', relief='flat',
                           insertbackground='#d8d8d4', highlightthickness=0,
                           font=('TkFixedFont', 10), padx=8, pady=6,
                           wrap='char')
        self.txt.tag_configure('cmd', foreground='#6fa0ff')
        self.txt.tag_configure('info', foreground='#8a8c93')
        bar = tk.Frame(top, bg='#22242a', padx=6, pady=6)
        bar.pack(side='bottom', fill='x')
        self.prompt = tk.Label(bar, text='mininet-wifi>', bg='#22242a',
                               fg='#6fa0ff', font=('TkFixedFont', 10, 'bold'))
        self.prompt.pack(side='left')
        self.v = tk.StringVar()
        self.ent = tk.Entry(bar, textvariable=self.v, bg='#16171a',
                            fg='#d8d8d4', insertbackground='#d8d8d4',
                            relief='flat', font=('TkFixedFont', 10),
                            highlightthickness=0)
        self.ent.pack(side='left', fill='x', expand=True, padx=6)
        tk.Button(bar, text='Clear', relief='flat', bg='#2c2f36',
                  fg='#d8d8d4', command=lambda: self.txt.delete('1.0', 'end')
                  ).pack(side='right')
        sb = tk.Scrollbar(top, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.txt.pack(fill='both', expand=True)
        self.ent.bind('<Return>', self.send)
        self.ent.bind('<KP_Enter>', self.send)
        self.ent.bind('<Up>', lambda e: self.recall(-1))
        self.ent.bind('<Down>', lambda e: self.recall(1))
        self.append('Mininet-WiFi CLI inside the viewer. Commands run in your '
                    'Mininet process\n(same as the CLI: nodes, net, pingall, '
                    'sta1 ping -c 3 sta2, iperf, py ...).\nUse it while the '
                    'real CLI is waiting at its prompt.\n"exit" closes the '
                    'viewer and the simulation.\n\n', 'info')
        self.ent.focus_set()

    def append(self, text, tag=None):
        text = text.replace('\r\n', '\n').replace('\r', '')
        self.txt.insert('end', text, tag)
        self.txt.see('end')

    def send(self, e=None):
        line = self.v.get()
        if not line.strip() or (self.busy and
                                line.strip() not in EXIT_WORDS):
            return
        self.hist.append(line)
        self.hpos = len(self.hist)
        self.v.set('')
        self.append('mininet-wifi> %s\n' % line, 'cmd')
        self.busy = True
        self.prompt.config(text='running...  ')
        self.win.send(('cli', line))

    def done(self):
        self.busy = False
        self.prompt.config(text='mininet-wifi>')

    def recall(self, d):
        if not self.hist:
            return
        self.hpos = max(0, min(len(self.hist), self.hpos + d))
        self.v.set(self.hist[self.hpos] if self.hpos < len(self.hist) else '')
        self.ent.icursor('end')


def _window_main(inq, outq, cfg):
    signal.signal(signal.SIGINT, signal.SIG_IGN)    # Ctrl+C belongs to the CLI
    try:
        win = _Window(inq, outq, cfg)
    except Exception as e:
        print('\n*** custom_gui: could not open the window (%s)\n'
              '*** Try: sudo -E python3 your_script.py\n'
              '*** or run "xhost +local:root" first.\n' % e)
        return
    win.run()
