"""Coverage holes and AP placement, from a calibration walk.

A probe station walks a grid and records the signal of every AP it hears
(docs/rapport/data/calib-*.json). This module

  1. fits a propagation model on those measurements:
         signal = P0[band] - 10 * n * log10(d) - walls(d) * k
     (d: AP-to-point distance in metres; walls: the layout's wall loss on
     the straight line, as the simulator computes it), and reports its
     error on the measured points (and on points it did not see:
     leave-one-out by AP);
  2. maps the expected packet loss over the floor and along the stations'
     routines, with the measured loss model (src/ai/loss_model.json):
     every point served by the AP it hears best;
  3. searches where moving one AP (or adding one) removes the most loss,
     and reports the predicted gain.

    python3 src/ai/coverage.py LAYOUT.json CALIB.json [--json OUT]

LAYOUT.json: {'aps': {name: {position, band, txpower, ...}}, 'walls': [...],
'routines': [{station, waypoints}]}: positions and walls only (no
credentials), extracted from a topology.
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'top', 'libs'))
sys.path.insert(0, HERE)

import loss_model as LM  # noqa: E402

try:
    from custom_gui import wall_loss  # the simulator's own wall model
except Exception:                     # pragma: no cover
    wall_loss = None

CELL_M = 1.0        # floor map resolution
ROUTE_STEP_M = 0.5  # route sampling
AUDIBLE_DBM = -90.0


def xyz(p):
    if isinstance(p, str):
        p = [float(v) for v in p.split(',')]
    elif isinstance(p, dict):
        p = [p['x'], p['y'], p.get('z', 0.0)]
    return (float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0)


class Layout:
    def __init__(self, data):
        self.aps = dict((n, dict(a, pos=xyz(a['position'])))
                        for n, a in data['aps'].items())
        self.walls = data.get('walls') or []
        self.routines = data.get('routines') or []
        xs = [w['x'] for w in self.walls] + [a['pos'][0] for a in
                                              self.aps.values()]
        ys = [w['y'] for w in self.walls] + [a['pos'][1] for a in
                                              self.aps.values()]
        self.bounds = (min(xs), min(ys), max(xs), max(ys))
        self._wl = {}

    def walls_db(self, a, b):
        key = (round(a[0], 1), round(a[1], 1), round(b[0], 1),
               round(b[1], 1))
        if key not in self._wl:
            self._wl[key] = wall_loss(self.walls, a, b)[0] \
                if wall_loss else 0.0
        return self._wl[key]

    def cells(self):
        x0, y0, x1, y1 = self.bounds
        y = y0 + CELL_M / 2
        while y < y1:
            x = x0 + CELL_M / 2
            while x < x1:
                yield (x, y, 0.0)
                x += CELL_M
            y += CELL_M

    def route_points(self):
        out = []
        for r in self.routines:
            wps = [xyz(w) for w in r['waypoints']]
            for a, b in zip(wps, wps[1:]):
                d = math.dist(a[:2], b[:2])
                n = max(1, int(d / ROUTE_STEP_M))
                for i in range(n):
                    t = i / n
                    out.append((r['station'], (a[0] + (b[0] - a[0]) * t,
                                               a[1] + (b[1] - a[1]) * t,
                                               0.0)))
        return out


class Model:
    """signal = p0[band] - 10 n log10(d) - k * walls."""

    def __init__(self, p0, n, k):
        self.p0, self.n, self.k = p0, n, k

    def signal(self, layout, ap, pos, point):
        d = max(1.0, math.dist(pos[:2], point[:2]))
        band = str(ap.get('band') or '2.4')
        tx = float(ap.get('txpower') or 15) - 15.0
        walls = self.k * layout.walls_db(pos, point) if self.k else 0.0
        return self.p0.get(band, max(self.p0.values())) + tx - \
            10.0 * self.n * math.log10(d) - walls

    def to_dict(self):
        return {'p0': self.p0, 'n': round(self.n, 3), 'k': round(self.k, 3)}


def _solve(rows, ys):
    """Least squares by normal equations (small systems)."""
    m = len(rows[0])
    A = [[sum(r[i] * r[j] for r in rows) for j in range(m)]
         for i in range(m)]
    b = [sum(r[i] * y for r, y in zip(rows, ys)) for i in range(m)]
    for i in range(m):                       # Gauss-Jordan
        piv = max(range(i, m), key=lambda r: abs(A[r][i]))
        A[i], A[piv], b[i], b[piv] = A[piv], A[i], b[piv], b[i]
        for r in range(m):
            if r != i and A[i][i]:
                f = A[r][i] / A[i][i]
                A[r] = [x - f * y for x, y in zip(A[r], A[i])]
                b[r] -= f * b[i]
    return [b[i] / A[i][i] if A[i][i] else 0.0 for i in range(m)]


NEAR_M = 2.0        # closer than this the log-distance law does not hold
OUTLIER_DB = 6.0    # residuals beyond this are dropped (stale scan entries)
WALLS_MIN = 0.05    # a fitted wall factor below this: walls do not count


def samples(layout, calib):
    out = []
    for pt in calib['points']:
        at = (pt['at'][0], pt['at'][1], 0.0)
        for ap, dbm in pt['heard'].items():
            if ap in layout.aps and dbm > AUDIBLE_DBM and \
                    math.dist(layout.aps[ap]['pos'][:2], at[:2]) >= NEAR_M:
                out.append((ap, at, float(dbm)))
    return out


def robust_fit(layout, data, rounds=3):
    """Fit, drop residuals beyond OUTLIER_DB, refit. Returns the model and
    the samples kept."""
    kept = list(data)
    for _ in range(rounds):
        m = fit(layout, kept)
        nxt = [r for r in data if abs(m.signal(
            layout, layout.aps[r[0]], layout.aps[r[0]]['pos'], r[1]) -
            r[2]) <= OUTLIER_DB]
        if len(nxt) == len(kept):
            break
        kept = nxt
    m = fit(layout, kept)
    if abs(m.k) < WALLS_MIN:           # walls do not count: refit without
        m = fit(layout, kept, walls=False)
    return m, kept


def fit(layout, data, walls=True):
    bands = sorted(set(str(layout.aps[a].get('band') or '2.4')
                       for a, _, _ in data))
    rows, ys = [], []
    for ap, at, dbm in data:
        a = layout.aps[ap]
        d = max(1.0, math.dist(a['pos'][:2], at[:2]))
        band = str(a.get('band') or '2.4')
        tx = float(a.get('txpower') or 15) - 15.0
        rows.append([1.0 if band == b else 0.0 for b in bands] +
                    [-10.0 * math.log10(d)] +
                    ([-layout.walls_db(a['pos'], at)] if walls else []))
        ys.append(dbm - tx)
    sol = _solve(rows, ys)
    if not walls:
        sol = sol + [0.0]
    return Model(dict(zip(bands, [round(v, 2) for v in sol[:-2]])),
                 sol[-2], sol[-1])


def errors(layout, model, data):
    e = [model.signal(layout, layout.aps[ap], layout.aps[ap]['pos'], at) -
         dbm for ap, at, dbm in data]
    mae = sum(abs(x) for x in e) / len(e)
    return mae, sorted(abs(x) for x in e)[int(0.9 * (len(e) - 1))]


def loo_by_ap(layout, data):
    """Fit without one AP, predict that AP: error on an AP never seen,
    the case of a moved or added AP."""
    errs = []
    for ap in sorted(set(a for a, _, _ in data)):
        train = [r for r in data if r[0] != ap]
        test = [r for r in data if r[0] == ap]
        if len(train) < 10 or not test:
            continue
        m, _ = robust_fit(layout, train)
        errs += [abs(m.signal(layout, layout.aps[a], layout.aps[a]['pos'],
                              at) - dbm) for a, at, dbm in test]
    return sum(errs) / len(errs) if errs else None


def best_signal(layout, model, aps, point):
    best = AUDIBLE_DBM - 10
    for name, (a, pos) in aps.items():
        best = max(best, model.signal(layout, a, pos, point))
    return best


def score(layout, model, loss, aps, points):
    """Mean P(ping lost) over the points, and share of points in a hole
    (more than 20 % of pings lost)."""
    ps = [LM.loss_prob(loss, best_signal(layout, model, aps, p))
          for p in points]
    return (sum(ps) / len(ps), sum(1 for p in ps if p > 0.20) / len(ps))


def free(layout, p, clearance=0.6):
    """Not inside a wall's footprint (an AP mounts against a wall)."""
    for w in layout.walls:
        a = math.radians(float(w['rotation']))
        dx, dy = p[0] - w['x'], p[1] - w['y']
        lx = dx * math.cos(a) + dy * math.sin(a)
        ly = -dx * math.sin(a) + dy * math.cos(a)
        if abs(lx) <= float(w['length']) / 2 and \
                abs(ly) <= float(w['thickness']) / 2 + clearance * 0.2:
            return False
    return True


def _signals(layout, model, ap, pos, points):
    import numpy as np
    return np.array([model.signal(layout, ap, pos, q) for q in points])


def search(layout, model, loss, floor, route, step=2.0):
    """Best single move of one AP, and best added AP. Objective: mean
    P(loss) along the routines (where stations move) and over the floor,
    half each. Signals of every candidate spot are computed once."""
    import numpy as np
    pts = list(route) + list(floor)
    w = np.array([0.5 / max(1, len(route))] * len(route) +
                 [0.5 / len(floor)] * len(floor))
    a, b = loss['a'], loss['b']

    def obj(best):
        return float((w / (1.0 + np.exp(-(a + b * (best + 75.0))))).sum())
    base = dict((n, (ap, ap['pos'])) for n, ap in layout.aps.items())
    sig = dict((n, _signals(layout, model, ap, pos, pts))
               for n, (ap, pos) in base.items())
    cand = []
    x0, y0, x1, y1 = layout.bounds
    y = y0 + step / 2
    while y < y1:
        x = x0 + step / 2
        while x < x1:
            if free(layout, (x, y)):
                cand.append((x, y, 0.0))
            x += step
        y += step
    allbest = np.max(np.vstack(list(sig.values())), axis=0)
    b0 = obj(allbest)
    best_move, best_add = (b0, None, None), (b0, None, None)
    ref = dict(base['ap1'][0])
    for band in ('2.4', '5'):
        for c in cand:
            cs = _signals(layout, model, dict(ref, band=band, txpower=15),
                          c, pts)
            v = obj(np.maximum(allbest, cs))
            if v < best_add[0]:
                best_add = (v, band, c)
            for name, (ap, _) in base.items():
                if str(ap.get('band') or '2.4') != band:
                    continue
                others = np.max(np.vstack([sig[n] for n in sig
                                           if n != name]), axis=0)
                v = obj(np.maximum(others, cs + (float(ap.get('txpower')
                                                       or 15) - 15.0)))
                if v < best_move[0]:
                    best_move = (v, name, c)
    return b0, best_move, best_add


def run(layout_path, calib_paths, out=None):
    layout = Layout(json.load(open(layout_path)))
    data = []
    for p in calib_paths:
        data += samples(layout, json.load(open(p)))
    loss = LM.load()
    model, kept = robust_fit(layout, data)
    mae, p90 = errors(layout, model, kept)
    data_all, data = data, kept
    loo = loo_by_ap(layout, data)
    floor = list(layout.cells())
    route = [p for _, p in layout.route_points()]
    base = dict((n, (a, a['pos'])) for n, a in layout.aps.items())
    f_loss, f_hole = score(layout, model, loss, base, floor)
    per_route = {}
    for st in sorted(set(s for s, _ in layout.route_points())):
        pts = [p for s, p in layout.route_points() if s == st]
        per_route[st] = score(layout, model, loss, base, pts)
    b0, mv, add = search(layout, model, loss, floor, route)
    res = {'model': model.to_dict(), 'samples': len(data),
           'samples_dropped': len(data_all) - len(data),
           'fit_mae_db': round(mae, 2), 'fit_p90_db': round(p90, 2),
           'unseen_ap_mae_db': round(loo, 2) if loo else None,
           'now': {'floor_loss_pct': round(100 * f_loss, 1),
                   'floor_hole_pct': round(100 * f_hole, 1),
                   'routes': dict((s, {'loss_pct': round(100 * v[0], 1),
                                       'hole_pct': round(100 * v[1], 1)})
                                  for s, v in per_route.items())}}

    def detail(aps):
        fl, fh = score(layout, model, loss, aps, floor)
        rt = {}
        for st in per_route:
            pts = [p for s, p in layout.route_points() if s == st]
            v = score(layout, model, loss, aps, pts)
            rt[st] = {'loss_pct': round(100 * v[0], 1),
                      'hole_pct': round(100 * v[1], 1)}
        return {'floor_loss_pct': round(100 * fl, 1),
                'floor_hole_pct': round(100 * fh, 1), 'routes': rt}
    if mv[1]:
        aps = dict(base)
        aps[mv[1]] = (base[mv[1]][0], mv[2])
        res['move'] = dict(ap=mv[1], to=[round(v, 1) for v in mv[2][:2]],
                           frm=[round(v, 1) for v in
                                layout.aps[mv[1]]['pos'][:2]],
                           **detail(aps))
    if add[1]:
        aps = dict(base)
        aps['new'] = (dict(base['ap1'][0], band=add[1], txpower=15), add[2])
        res['add'] = dict(band=add[1], at=[round(v, 1) for v in add[2][:2]],
                          **detail(aps))
    variants = {'now': base}
    if mv[1]:
        v = dict(base)
        v[mv[1]] = (base[mv[1]][0], mv[2])
        variants['move'] = v
    if add[1]:
        v = dict(base)
        v['new'] = (dict(base['ap1'][0], band=add[1], txpower=15), add[2])
        variants['add'] = v
    res['grid'] = {'cell_m': CELL_M, 'bounds': layout.bounds,
                   'cells': [[round(c[0], 2), round(c[1], 2)] +
                             [round(best_signal(layout, model, v, c), 1)
                              for v in variants.values()]
                             for c in floor],
                   'columns': ['x', 'y'] + list(variants)}
    res['routes_xy'] = dict((st, [[round(p[0], 2), round(p[1], 2)]
                                  for s2, p in layout.route_points()
                                  if s2 == st]) for st in per_route)
    res['measured'] = [[r[0], r[1][0], r[1][1], r[2],
                        round(model.signal(layout, layout.aps[r[0]],
                                           layout.aps[r[0]]['pos'], r[1]), 1)]
                       for r in data]
    res['aps'] = dict((n, [round(v, 2) for v in a['pos'][:2]] +
                       [str(a.get('band'))]) for n, a in layout.aps.items())
    with open(os.path.join(HERE, 'coverage_model.json'), 'w') as f:
        json.dump(dict(model.to_dict(), mae_db=res['fit_mae_db'],
                       unseen_ap_mae_db=res['unseen_ap_mae_db'],
                       samples=res['samples'],
                       sources=[os.path.basename(p) for p in calib_paths],
                       about='signal = p0[band] + (txpower - 15) - 10 n '
                             'log10(d) - k * walls(dB); src/ai/coverage.py'),
                  f, indent=1)
    if out:
        json.dump(res, open(out, 'w'), indent=1)
    return res


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    out = sys.argv[sys.argv.index('--json') + 1] if '--json' in sys.argv \
        else None
    if out in args:
        args.remove(out)
    r = run(args[0], args[1:], out)
    print(json.dumps(dict((k, v) for k, v in r.items()
                          if k not in ('grid', 'routes_xy', 'measured')),
                     indent=1))
