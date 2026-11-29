"""Walls-aware path planning (contract: contracts/routes.py).

Pure Python: no Tk, no Mininet. A* on a grid of `step` metres, with every wall
grown by `clearance` on each side, then string-pulled into few waypoints.
"""
import heapq
import math
import random

try:
    from .walls import wall_crossed
except ImportError:                     # run as a script / loaded by path
    from walls import wall_crossed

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


def plan_path(start, goal, walls, bounds=None, clearance=0.5, step=0.5):
    start = tuple(float(v) for v in start)
    goal = tuple(float(v) for v in goal)
    walls = list(walls or ())
    if _free(walls, start, goal):
        return [start, goal]
    grown = [_grow(w, clearance) for w in walls]
    xmin, ymin, xmax, ymax = bounds or _bounds_of(walls, (start, goal))
    nx = max(1, int(math.ceil((xmax - xmin) / step)))
    ny = max(1, int(math.ceil((ymax - ymin) / step)))
    z = start[2]

    def pt(i, j):
        return (xmin + i * step, ymin + j * step, z)

    def near(p):
        i = min(nx, max(0, int(round((p[0] - xmin) / step))))
        j = min(ny, max(0, int(round((p[1] - ymin) / step))))
        return i, j

    def ok_node(n):
        p = pt(*n)
        return _free(grown, p, p)

    def link(p, rings=3):
        """A free grid node the point reaches without crossing a real wall."""
        ci, cj = near(p)
        best = None
        for i in range(ci - rings, ci + rings + 1):
            for j in range(cj - rings, cj + rings + 1):
                if 0 <= i <= nx and 0 <= j <= ny and ok_node((i, j)) \
                        and _free(walls, p, pt(i, j)):
                    d = math.hypot(pt(i, j)[0] - p[0], pt(i, j)[1] - p[1])
                    if best is None or d < best[0]:
                        best = (d, (i, j))
        return best and best[1]

    s, g = link(start), link(goal)
    if s is None or g is None:
        return []
    gx, gy = g
    came = {s: None}
    cost = {s: 0.0}
    heap = [(0.0, s)]
    moves = [(di, dj) for di in (-1, 0, 1) for dj in (-1, 0, 1)
             if di or dj]
    while heap:
        _, cur = heapq.heappop(heap)
        if cur == g:
            break
        for di, dj in moves:
            nb = (cur[0] + di, cur[1] + dj)
            if not (0 <= nb[0] <= nx and 0 <= nb[1] <= ny):
                continue
            if not ok_node(nb) or not _free(grown, pt(*cur), pt(*nb)):
                continue
            c = cost[cur] + math.hypot(di, dj)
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
        cells.append(pt(*n))
        n = came[n]
    cells.reverse()
    # string pulling: grid points keep the clearance, the ends only need to
    # miss the real walls
    raw = [start] + cells + [goal]
    out = [start]
    i = 0
    while i < len(raw) - 1:
        j = len(raw) - 1
        while j > i + 1:
            check = walls if (i == 0 or j == len(raw) - 1) else grown
            if _free(check, raw[i], raw[j]) and _free(walls, raw[i], raw[j]):
                break
            j -= 1
        out.append(raw[j])
        i = j
    return out


def random_routine(start, walls, legs, bounds, seed=None, targets=()):
    rng = random.Random(seed)
    walls = list(walls or ())
    xmin, ymin, xmax, ymax = bounds
    pos = tuple(float(v) for v in start)
    stops = [tuple(float(v) for v in t) + (pos[2],) * (3 - len(t))
             for t in targets]
    path = [pos]
    for k in range(int(legs)):
        leg = []
        if k < len(stops):
            leg = plan_path(pos, stops[k], walls, bounds)
        tries = 0
        while not leg and tries < 50:
            tries += 1
            goal = (rng.uniform(xmin, xmax), rng.uniform(ymin, ymax), pos[2])
            if not _free(walls, goal, goal):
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
