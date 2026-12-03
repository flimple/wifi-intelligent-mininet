#!/usr/bin/env python3
"""Wi-Fi planning AI: signal dataset, random-forest good / bad service
model, heatmaps, AP layout optimiser, channel / band policy and traffic-zone
prediction.

    python3 src/ai/planner.py report topo.json            everything offline
    python3 src/ai/planner.py dataset topo.json [--live ID KEY --station sta1]
    python3 src/ai/planner.py train data/ai/dataset.csv
    python3 src/ai/planner.py heatmap topo.json [--model M] [--push ID KEY]
    python3 src/ai/planner.py layout topo.json [--model M]
    python3 src/ai/planner.py channels topo.json [--apply ID KEY] [--auto N]
    python3 src/ai/planner.py zones topo.json

Offline, the signal is modeled like Mininet-WiFi's logDistance model plus
the walls (custom_gui.py) and log-normal shadowing for the "truth". Live, rows
come from a running simulation through simapi (contracts/simapi.py).
Outputs go to src/top/data/ai/ (local, not in Git).
"""
import argparse
import csv
import json
import math
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LIBS = os.path.normpath(os.path.join(HERE, '..', 'top', 'libs'))
if LIBS not in sys.path:
    sys.path.insert(0, LIBS)
sys.path.insert(0, HERE)

from custom_gui import wall_loss, wall_contains_point  # noqa: E402
from forest import RandomForest, scores  # noqa: E402

DATA_DIR = os.environ.get('MINIEDIT_DATA') or os.path.normpath(
    os.path.join(HERE, '..', 'top', 'data'))
AI_DIR = os.path.join(DATA_DIR, 'ai')

FEATURES = ('best_rssi_dbm', 'second_rssi_dbm', 'best_wall_db',
            'best_distance_m', 'audible_aps', 'cochannel_dbm', 'best_5ghz')
GOOD_RSSI = -67.0           # coverage: signal good enough for voice / video
AUDIBLE = -82.0             # an AP this strong is heard (and interferes)
TARGET_MBPS = 10.0          # poor service = below this, or no signal
CH24 = (1, 6, 11)
CH5 = (36, 40, 44, 48, 149, 153, 157, 161)
# SINR (dB) -> 802.11 PHY rate (Mbit/s), a/g/n single stream
RATES = ((25, 65.0), (22, 54.0), (18, 36.0), (14, 24.0), (11, 18.0),
         (8, 12.0), (6, 9.0), (4, 6.0))


# ========================================================== topology ====
def load_topology(path):
    with open(path) as fh:
        d = json.load(fh)
    if d.get('schema') == 'custom':
        from custom_edit import load_normalized
        return load_normalized(path)
    return d


def _pos(params):
    p = params.get('position') or '0,0,0'
    v = [float(x) for x in str(p).split(',')] + [0.0, 0.0, 0.0]
    return tuple(v[:3])


def freq_mhz(channel):
    ch = int(channel)
    return 2407 + 5 * ch if ch <= 14 else 5000 + 5 * ch


def aps_of(nd):
    out = []
    for e in nd.get('accessPoints') or []:
        p = e.get('params') or {}
        ch = int(p.get('channel') or 1)
        out.append({'name': e['name'], 'xyz': _pos(p), 'channel': ch,
                    'band': '5' if ch > 14 else '2.4',
                    'txpower': p.get('txpower'), 'range': p.get('range'),
                    'gain': float(p.get('antennaGain') or 5.0),
                    'mode': p.get('mode') or 'g'})
    return out


def radio_env(nd):
    nw = nd.get('network') or {}
    mw = nw.get('mininet_wifi') or {}
    prop = nw.get('propagation') or {}
    return {'noise': float(mw.get('noise_th', -91) or -91),
            'exp': float(prop.get('exp') or 3.0),
            'walls': list(nd.get('walls') or [])}


def bounds_of(nd, margin=1.0):
    xs, ys = [], []
    for w in nd.get('walls') or []:
        r = (float(w['length']) + float(w['thickness'])) / 2
        xs += [w['x'] - r, w['x'] + r]
        ys += [w['y'] - r, w['y'] + r]
    for key in ('accessPoints', 'stations', 'hosts', 'cars'):
        for e in nd.get(key) or []:
            x, y, _ = _pos(e.get('params') or {})
            xs.append(x)
            ys.append(y)
    if not xs:
        return (0.0, 0.0, 20.0, 20.0)
    return (min(xs) - margin, min(ys) - margin, max(xs) + margin,
            max(ys) + margin)


# ============================================================= model ====
def modeled_rssi(ap, p, env):
    """Mininet-WiFi logDistance: pt + gt + gr - (PL(1 m) + 10 n log10 d),
    minus the walls. With only a range set, the editor's estimate (signal
    reaches the noise floor at the range)."""
    d = max(math.dist(ap['xyz'], p), 0.1)
    loss = wall_loss(env['walls'], ap['xyz'], p)[0]
    if ap.get('txpower') is None and ap.get('range'):
        return env['noise'] + 10 * env['exp'] * math.log10(
            float(ap['range']) / d) - loss
    pt = float(ap['txpower'] if ap.get('txpower') is not None else 14.0)
    pl0 = 20 * math.log10(4 * math.pi * freq_mhz(ap['channel']) * 1e6 /
                          3e8)
    return pt + 2 * ap['gain'] - (pl0 + 10 * env['exp'] * math.log10(d)) \
        - loss


def _sum_dbm(values):
    return 10 * math.log10(sum(10 ** (v / 10) for v in values)) \
        if values else -200.0


def features_at(p, aps, env):
    sig = sorted(((modeled_rssi(a, p, env), a) for a in aps),
                 key=lambda s: -s[0])
    if not sig:
        return [-120.0, -120.0, 0.0, 99.0, 0, -200.0, 0], None
    best_r, best = sig[0]
    second = sig[1][0] if len(sig) > 1 else -120.0
    co = [r for r, a in sig[1:] if a['channel'] == best['channel']
          and r >= AUDIBLE]
    return [best_r, second, wall_loss(env['walls'], best['xyz'], p)[0],
            math.dist(best['xyz'], p), sum(1 for r, _ in sig if r >= AUDIBLE),
            _sum_dbm(co), int(best['band'] == '5')], best


def features_via(p, target, aps, env):
    """features_at as if the station at p were associated with `target`
    (an entry of aps), whether or not it is the strongest AP: the target
    plays the "best" AP, the strongest other AP the second one, and the
    co-channel term sums the other APs on the target's channel. Used to
    score every candidate AP of a handoff."""
    r_t = modeled_rssi(target, p, env)
    others = sorted((modeled_rssi(a, p, env) for a in aps
                     if a['name'] != target['name'] and a['channel'] !=
                     target['channel']), reverse=True)
    co_r = [modeled_rssi(a, p, env) for a in aps
            if a['name'] != target['name'] and
            a['channel'] == target['channel']]
    second = max(others + co_r) if others or co_r else -120.0
    co = [r for r in co_r if r >= AUDIBLE]
    audible = int(r_t >= AUDIBLE) + sum(1 for r in others + co_r
                                        if r >= AUDIBLE)
    return [r_t, second, wall_loss(env['walls'], target['xyz'], p)[0],
            math.dist(target['xyz'], p), audible, _sum_dbm(co),
            int(target['band'] == '5')]


def throughput(best_rssi, cochannel_dbm, noise):
    """Modeled TCP Mbit/s from the SINR (0 below the noise floor)."""
    if best_rssi < noise:
        return 0.0
    interf = _sum_dbm([noise, cochannel_dbm])
    sinr = best_rssi - interf
    for th, rate in RATES:
        if sinr >= th:
            return rate * 0.6           # MAC / TCP efficiency
    return 0.0


def truth_at(p, aps, env, rng, shadow_db=3.0):
    """Modeled measurement with shadowing: (throughput, poor)."""
    return truth_of(features_at(p, aps, env)[0], env, rng, shadow_db)


def truth_of(f, env, rng, shadow_db=3.0):
    """(throughput, poor) of a feature vector, with shadowing."""
    best = f[0] + rng.gauss(0, shadow_db)
    co = f[5] + rng.gauss(0, shadow_db) if f[5] > -200 else f[5]
    mbps = throughput(best, co, env['noise'])
    return mbps, int(mbps < TARGET_MBPS)


def grid(bounds, step, offset=0.0):
    xmin, ymin, xmax, ymax = bounds
    out = []
    y = ymin + offset
    while y <= ymax:
        x = xmin + offset
        while x <= xmax:
            out.append((round(x, 3), round(y, 3), 1.0))
            x += step
        y += step
    return out


def random_points(bounds, n, seed):
    rng = random.Random(seed)
    xmin, ymin, xmax, ymax = bounds
    return [(rng.uniform(xmin, xmax), rng.uniform(ymin, ymax), 1.0)
            for _ in range(n)]


def free_points(points, walls):
    return [p for p in points
            if not any(wall_contains_point(w, p) for w in walls)]


# =========================================================== dataset ====
COLUMNS = ('x', 'y', 'z') + FEATURES + ('ap', 'throughput_mbps', 'poor',
                                        'source')


def dataset_offline(nd, step=1.0, seed=0, shadow_db=3.0, points=None,
                    per_ap=False):
    """One row per point (the best AP), or with per_ap one row per point
    and per AP heard there (features_via): the handoff model must also
    know what a weaker AP would give."""
    aps, env = aps_of(nd), radio_env(nd)
    rng = random.Random(seed)
    pts = points if points is not None else free_points(
        grid(bounds_of(nd), step), env['walls'])
    rows = []
    for p in pts:
        if per_ap:
            for a in aps:
                f = features_via(p, a, aps, env)
                if f[0] < AUDIBLE - 10:
                    continue
                mbps, poor = truth_of(f, env, rng, shadow_db)
                rows.append(dict(zip(COLUMNS, list(p) + f + [
                    a['name'], round(mbps, 2), poor, 'model-ap'])))
            continue
        f, best = features_at(p, aps, env)
        mbps, poor = truth_at(p, aps, env, rng, shadow_db)
        rows.append(dict(zip(COLUMNS, list(p) + f + [
            best['name'] if best else '', round(mbps, 2), poor, 'model'])))
    return rows


def dataset_live(sim, nd, station, points, settle_s=2.0, count=3):
    """Walk `station` over the points in a running simulation; label each
    point from the measured throughput / association, features from the
    topology model (so offline and live rows train the same model)."""
    aps, env = aps_of(nd), radio_env(nd)
    rows = []
    sim.take_control(station=station)
    try:
        for p in points:
            sim.set_position(station=station, x=p[0], y=p[1], z=p[2])
            time.sleep(settle_s)
            got = dict((m['kind'], m['values']) for m in sim.get_measures(
                device=station, kinds=['association', 'rssi', 'throughput'],
                count=count))
            assoc = (got.get('association') or {}).get('ap')
            mbps = float((got.get('throughput') or {}).get('tcp_mbps') or 0) \
                if assoc else 0.0
            f, best = features_at(p, aps, env)
            rssi = (got.get('rssi') or {}).get('dbm')
            if rssi is not None:
                f[0] = float(rssi)          # measured beats modeled
            rows.append(dict(zip(COLUMNS, list(p) + f + [
                assoc or '', round(mbps, 2), int(mbps < TARGET_MBPS),
                'live'])))
    finally:
        sim.release_control(station=station)
    return rows


def write_csv(rows, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return path


def read_csv(path):
    with open(path, newline='') as fh:
        return list(csv.DictReader(fh))


def xy(rows):
    return ([[float(r[k]) for k in FEATURES] for r in rows],
            [int(float(r['poor'])) for r in rows])


# ============================================================ train ====
def train(rows, seed=0, n_trees=25, sklearn=None):
    """scikit-learn when installed (sklearn=None), else pure Python."""
    X, y = xy(rows)
    m = RandomForest(n_trees=n_trees, max_depth=8, min_leaf=3, seed=seed,
                     features=FEATURES)
    if sklearn is not False:
        try:
            return m.fit_sklearn(X, y)
        except ImportError:
            if sklearn:
                raise
    return m.fit(X, y)


def train_throughput(rows, seed=0, n_trees=25, sklearn=None):
    """Regression forest: FEATURES -> throughput_mbps (the quality of a
    connection, not only good / bad)."""
    X = [[float(r[k]) for k in FEATURES] for r in rows]
    y = [float(r['throughput_mbps']) for r in rows]
    m = RandomForest(n_trees=n_trees, max_depth=10, min_leaf=3, seed=seed,
                     features=FEATURES, task='regression',
                     target='throughput_mbps')
    if sklearn is not False:
        try:
            return m.fit_sklearn(X, y)
        except ImportError:
            if sklearn:
                raise
    return m.fit(X, y)


def evaluate_model(model, rows):
    X, y = xy(rows)
    base = [int(x[0] < -72.0) for x in X]          # plain RSSI threshold
    return {'rows': len(y), 'poor_rows': sum(y), 'trainer': model.trainer,
            'forest': scores(y, model.predict(X)),
            'rssi_baseline': scores(y, base)}


# ========================================================== heatmap ====
def heatmap(nd, model=None, step=1.0, name=None):
    """schema.Heatmap: best modeled RSSI, or P(poor service) with a model."""
    aps, env = aps_of(nd), radio_env(nd)
    pts = free_points(grid(bounds_of(nd), step), env['walls'])
    feats = [features_at(p, aps, env)[0] for p in pts]
    if model is None:
        vals, metric, vmin, vmax = [f[0] for f in feats], 'rssi_dbm', -90.0, \
            -30.0
    else:
        vals, metric, vmin, vmax = model.predict_proba(feats), \
            'p_poor_service', 0.0, 1.0
    return {'name': name or metric, 'metric': metric, 'vmin': vmin,
            'vmax': vmax,
            'colormap': 'rdylgn' if model is None else 'heat', 'mode': '2d',
            'points': [{'x': p[0], 'y': p[1], 'z': 0.0,
                        'value': round(float(v), 3), 'radius': step}
                       for p, v in zip(pts, vals)]}


def write_heatmap(h, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if path.endswith('.csv'):
        with open(path, 'w', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(('x', 'y', 'z', 'value', 'radius'))
            for p in h['points']:
                w.writerow((p['x'], p['y'], p.get('z', 0), p['value'],
                            p.get('radius', 3)))
    else:
        with open(path, 'w') as fh:
            json.dump(h, fh)
    return path


def push_heatmap(sim, h):
    """Show it live in the viewer (simapi.heatmap_load / heatmap_enable)."""
    name = sim.heatmap_load(data=h, fmt='json', name=h.get('name'))
    sim.heatmap_enable(enabled=True, name=name)
    return name


# =========================================================== layout ====
def layout_metrics(aps, env, points, rng_seed=1, shadow_db=3.0):
    """coverage %, mean best RSSI and poor-service rate at the points."""
    rng = random.Random(rng_seed)
    best = []
    poor = 0
    for p in points:
        f, _ = features_at(p, aps, env)
        best.append(f[0])
        poor += truth_at(p, aps, env, rng, shadow_db)[1]
    n = max(len(points), 1)
    return {'coverage_pct': 100.0 * sum(1 for r in best if r >= GOOD_RSSI) / n,
            'mean_rssi_dbm': sum(best) / n,
            'poor_rate_pct': 100.0 * poor / n}


def _objective(aps, env, points, model):
    feats = [features_at(p, aps, env)[0] for p in points]
    if model is not None:
        return sum(model.predict_proba(feats)) / len(points)
    return sum(throughput(f[0], f[5], env['noise']) < TARGET_MBPS
               for f in feats) / len(points)


def optimise_layout(nd, model=None, step=2.0, move=4.0, rounds=12, seed=0):
    """Hill climbing on the AP positions (inside the area, never in a wall)
    that lowers the predicted poor-service rate on a training grid."""
    aps = [dict(a) for a in aps_of(nd)]
    env = radio_env(nd)
    b = bounds_of(nd)
    train_pts = free_points(grid(b, step), env['walls'])
    cur = _objective(aps, env, train_pts, model)
    rng = random.Random(seed)
    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1),
            (-1, 1)]
    for _ in range(rounds):
        improved = False
        order = list(range(len(aps)))
        rng.shuffle(order)
        for i in order:
            x, y, z = aps[i]['xyz']
            for dx, dy in dirs:
                nx, ny = x + dx * move, y + dy * move
                if not (b[0] <= nx <= b[2] and b[1] <= ny <= b[3]):
                    continue
                if any(wall_contains_point(w, (nx, ny, z))
                       for w in env['walls']):
                    continue
                old = aps[i]['xyz']
                aps[i]['xyz'] = (round(nx, 2), round(ny, 2), z)
                val = _objective(aps, env, train_pts, model)
                if val < cur - 1e-9:
                    cur, improved = val, True
                    x, y = nx, ny
                else:
                    aps[i]['xyz'] = old
        if not improved:
            move /= 2
            if move < 0.5:
                break
    return aps


def compare_layouts(nd, proposed, n_points=400, seed=7):
    """Before / after on held-out random positions (not the training grid)."""
    env = radio_env(nd)
    held = free_points(random_points(bounds_of(nd), n_points, seed),
                       env['walls'])
    return {'held_out_points': len(held),
            'current': layout_metrics(aps_of(nd), env, held),
            'proposed': layout_metrics(proposed, env, held),
            'moves': dict((a['name'], a['xyz']) for a in proposed)}


# ========================================================= channels ====
def conflicts(aps, env):
    """Pairs of APs on one band that hear each other (co-channel risk)."""
    out = []
    for i, a in enumerate(aps):
        for b in aps[i + 1:]:
            if modeled_rssi(a, b['xyz'], env) >= AUDIBLE:
                out.append((a['name'], b['name']))
    return out


def cochannel_pairs(aps, env, plan=None):
    ch = dict((a['name'], (plan or {}).get(a['name'], {}).get(
        'channel', a['channel'])) for a in aps)
    return [(a, b) for a, b in conflicts(aps, env) if ch[a] == ch[b]]


def plan_channels(aps, env, allow_5ghz=True):
    """Greedy colouring: neighbours (APs that hear each other) get
    different channels; 1 / 6 / 11 first, then 5 GHz when 2.4 is full."""
    nbrs = dict((a['name'], set()) for a in aps)
    for a, b in conflicts(aps, env):
        nbrs[a].add(b)
        nbrs[b].add(a)
    plan = {}
    for a in sorted(aps, key=lambda a: (-len(nbrs[a['name']]), a['name'])):
        used = set(plan[n]['channel'] for n in nbrs[a['name']] if n in plan)
        free24 = [c for c in CH24 if c not in used]
        free5 = [c for c in CH5 if c not in used]
        five_ok = allow_5ghz and a.get('mode', 'g') not in ('b', 'g')
        if a['band'] == '5' and free5:
            plan[a['name']] = {'band': '5', 'channel': free5[0]}
        elif free24:
            plan[a['name']] = {'band': '2.4', 'channel': free24[0]}
        elif five_ok and free5:
            plan[a['name']] = {'band': '5', 'channel': free5[0]}
        else:                                   # least used 2.4 channel
            counts = dict((c, 0) for c in CH24)
            for n in nbrs[a['name']]:
                if n in plan and plan[n]['channel'] in counts:
                    counts[plan[n]['channel']] += 1
            plan[a['name']] = {'band': '2.4',
                               'channel': min(CH24, key=counts.get)}
    return plan


def decide_switch(ap, measures, plan, busy_pct=70.0, noise_dbm=-80.0):
    """One AP's measures -> ('band', '5') / ('channel', n) / None."""
    ch = (measures.get('channel') or {})
    busy = float((measures.get('airtime') or {}).get('busy_pct') or 0)
    noise = float((measures.get('noise') or {}).get('dbm') or -95)
    want = plan.get(ap) or {}
    if want and int(ch.get('channel') or 0) != int(want['channel']):
        if str(ch.get('band')) != want['band']:
            return ('band', want['band'])
        return ('channel', int(want['channel']))
    if busy >= busy_pct or noise >= noise_dbm:
        if str(ch.get('band')) == '2.4':
            return ('band', '5')
        cur = int(ch.get('channel') or 0)
        pool = CH5 if str(ch.get('band')) == '5' else CH24
        return ('channel', pool[(pool.index(cur) + 1) % len(pool)]
                if cur in pool else pool[0])
    return None


def apply_switch(sim, ap, action):
    if action[0] == 'band':
        return sim.set_band(ap=ap, band=action[1])
    return sim.set_channel(ap=ap, channel=action[1])


def auto_switch(sim, plan, rounds=1, interval_s=30.0):
    """Measure every AP, switch channel / band where decide_switch says."""
    log = []
    for k in range(int(rounds)):
        for ap in sim.devices().get('aps') or []:
            got = dict((m['kind'], m['values']) for m in sim.get_measures(
                device=ap, kinds=['channel', 'airtime', 'noise', 'clients']))
            act = decide_switch(ap, got, plan)
            if act:
                log.append({'round': k, 'ap': ap, 'action': act[0],
                            'value': act[1],
                            'ok': bool(apply_switch(sim, ap, act))})
        if k + 1 < rounds:
            time.sleep(interval_s)
    return log


# ============================================================ zones ====
def occupancy(nd, step=2.0, dt=1.0):
    """Seconds spent per grid cell: routines (sampled along their walls-free
    waypoints, pauses included) and stations without a routine (one period
    at their position)."""
    from custom_gui import sample
    cells = {}
    period = 0.0

    def add(p, s):
        k = (round(p[0] / step) * step, round(p[1] / step) * step)
        cells[k] = cells.get(k, 0.0) + s
    with_routine = set()
    starts = dict((e['name'], _pos(e.get('params') or {}))
                  for e in (nd.get('stations') or []) + (nd.get('cars') or []))
    walks = []
    for r in nd.get('routines') or []:
        st = r.get('station')
        with_routine.add(st)
        pts = [starts.get(st, (0.0, 0.0, 0.0))] + [
            (w['x'], w['y'], w.get('z', 0.0)) for w in r.get('waypoints') or []]
        speed = float(r.get('speed_mps') or 1.2)
        samples = sample(pts, speed, dt)
        pause = sum(float(w.get('pause_s') or 0) for w in
                    r.get('waypoints') or [])
        walks.append((samples, r.get('waypoints') or []))
        period = max(period, len(samples) * dt + pause)
    period = period or 60.0
    for samples, wps in walks:
        for p in samples:
            add(p, dt)
        for w in wps:
            add((w['x'], w['y']), float(w.get('pause_s') or 0))
    for name, p in starts.items():
        if name not in with_routine:
            add(p, period)
    return cells, period


def predict_zones(nd, step=2.0, top=5):
    """Expected clients per cell and per AP (the AP heard best there)."""
    cells, period = occupancy(nd, step)
    aps, env = aps_of(nd), radio_env(nd)
    load = dict((a['name'], 0.0) for a in aps)
    zones = []
    for (x, y), s in cells.items():
        clients = s / period
        _, best = features_at((x, y, 1.0), aps, env)
        if best:
            load[best['name']] += clients
        zones.append({'x': x, 'y': y, 'clients': round(clients, 3),
                      'ap': best['name'] if best else ''})
    zones.sort(key=lambda z: -z['clients'])
    hm = {'name': 'traffic_zones', 'metric': 'predicted_clients',
          'vmin': 0.0, 'vmax': max([z['clients'] for z in zones] or [1.0]),
          'colormap': 'heat', 'mode': '2d',
          'points': [{'x': z['x'], 'y': z['y'], 'z': 0.0,
                      'value': z['clients'], 'radius': step} for z in zones]}
    return {'hot': zones[:top], 'ap_load': dict(
        (k, round(v, 3)) for k, v in load.items()), 'heatmap': hm}


# =========================================================== report ====
def run_report(nd, name='topology', seed=0, step=1.0):
    t0 = time.time()
    env = radio_env(nd)
    b = bounds_of(nd)
    train_rows = dataset_offline(nd, step=step, seed=seed)
    held_pts = free_points(random_points(b, 400, seed + 7), env['walls'])
    test_rows = dataset_offline(nd, seed=seed + 1, points=held_pts)
    model = train(train_rows, seed=seed)
    ev = evaluate_model(model, test_rows)
    proposed = optimise_layout(nd, model, seed=seed)
    lay = compare_layouts(nd, proposed, seed=seed + 7)
    aps = aps_of(nd)
    plan = plan_channels(aps, env)
    zones = predict_zones(nd)
    return {'topology': name, 'seed': seed, 'grid_step_m': step,
            'train_rows': len(train_rows), 'model': ev, 'layout': lay,
            'channels': {'plan': plan,
                         'cochannel_pairs_before': cochannel_pairs(aps, env),
                         'cochannel_pairs_after': cochannel_pairs(
                             aps, env, plan)},
            'zones': {'hot': zones['hot'], 'ap_load': zones['ap_load']},
            'seconds': round(time.time() - t0, 1)}, model, proposed


def report_markdown(r):
    m, lay = r['model'], r['layout']
    L = ['# AI report: %s' % r['topology'], '',
         'Generated by `python3 src/ai/planner.py report`, seed %d, offline '
         'model (logDistance + walls + 3 dB shadowing), %d training points '
         '(%.1f m grid), %d held-out random points. Runtime %.1f s.' % (
             r['seed'], r['train_rows'], r['grid_step_m'],
             lay['held_out_points'], r['seconds']), '',
         '## Good / bad signal model (held-out positions)', '',
         '| Model | Accuracy | Precision | Recall | F1 |', '|---|---|---|---|---|']
    for k, label in (('forest', 'Random forest (25 trees, %s)'
                      % m.get('trainer', 'pure-python')),
                     ('rssi_baseline', 'RSSI < -72 dBm baseline')):
        s = m[k]
        L.append('| %s | %.3f | %.3f | %.3f | %.3f |' % (
            label, s['accuracy'], s['precision'], s['recall'], s['f1']))
    L += ['', '%d held-out rows, %d with poor service (< %g Mbit/s or no '
          'signal).' % (m['rows'], m['poor_rows'], TARGET_MBPS), '',
          '## AP layout (held-out positions)', '',
          '| Layout | Coverage (>= %g dBm) | Mean RSSI | Poor-service rate |'
          % GOOD_RSSI, '|---|---|---|---|']
    for k in ('current', 'proposed'):
        s = lay[k]
        L.append('| %s | %.1f %% | %.1f dBm | %.1f %% |' % (
            k, s['coverage_pct'], s['mean_rssi_dbm'], s['poor_rate_pct']))
    L += ['', 'Proposed positions: ' + ', '.join(
        '%s (%g, %g)' % (n, p[0], p[1]) for n, p in lay['moves'].items()),
        '', '## Channels', '',
        'Plan: ' + ', '.join('%s %s GHz ch %s' % (n, c['band'], c['channel'])
                             for n, c in sorted(r['channels']['plan'].items())),
        '', 'Co-channel pairs that hear each other: %d before, %d after.' % (
            len(r['channels']['cochannel_pairs_before']),
            len(r['channels']['cochannel_pairs_after'])),
        '', '## Traffic zones', '',
        'Expected clients per AP: ' + ', '.join(
            '%s %.2f' % kv for kv in sorted(r['zones']['ap_load'].items())),
        '', 'Busiest cells: ' + ', '.join(
            '(%g, %g) %.2f' % (z['x'], z['y'], z['clients'])
            for z in r['zones']['hot']), '']
    return '\n'.join(L)


# ============================================================== CLI ====
def connect(sim_id, key):
    try:
        from custom_gui import connect as _connect
    except ImportError:
        sys.exit('the simulator library is not available '
                 '(src/top/libs/custom_gui.py)')
    return _connect(sim_id, key)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('command', choices=('report', 'dataset', 'train',
                                        'heatmap', 'layout', 'channels',
                                        'zones'))
    ap.add_argument('input', help='topology JSON (train: dataset CSV)')
    ap.add_argument('--model', help='model JSON (default data/ai/model.json)')
    ap.add_argument('--out', help='output file')
    ap.add_argument('--step', type=float, default=1.0)
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--live', nargs=2, metavar=('ID', 'KEY'))
    ap.add_argument('--station', default='sta1')
    ap.add_argument('--push', nargs=2, metavar=('ID', 'KEY'))
    ap.add_argument('--apply', nargs=2, metavar=('ID', 'KEY'))
    ap.add_argument('--auto', type=int, default=0,
                    help='channels --apply: rounds of automatic switching')
    a = ap.parse_args(argv)
    model_path = a.model or os.path.join(AI_DIR, 'model.json')
    if a.command == 'train':
        rows = read_csv(a.input)
        rng = random.Random(a.seed)
        rng.shuffle(rows)
        cut = max(1, len(rows) // 5)
        model = train(rows[cut:], seed=a.seed)
        print(json.dumps(evaluate_model(model, rows[:cut]), indent=2))
        os.makedirs(os.path.dirname(os.path.abspath(model_path)),
                    exist_ok=True)
        model.save(model_path)
        print('wrote', model_path)
        return
    nd = load_topology(a.input)
    model = RandomForest.load(model_path) if os.path.exists(model_path) \
        else None
    if a.command == 'report':
        r, model, _ = run_report(nd, os.path.basename(a.input), a.seed,
                                 a.step)
        os.makedirs(AI_DIR, exist_ok=True)
        model.save(model_path)
        with open(a.out or os.path.join(AI_DIR, 'report.md'), 'w') as fh:
            fh.write(report_markdown(r))
        print(report_markdown(r))
    elif a.command == 'dataset':
        if a.live:
            sim = connect(*a.live)
            pts = free_points(grid(bounds_of(nd), a.step * 2),
                              radio_env(nd)['walls'])
            rows = dataset_live(sim, nd, a.station, pts)
        else:
            rows = dataset_offline(nd, a.step, a.seed)
        print('wrote', write_csv(rows, a.out or os.path.join(
            AI_DIR, 'dataset.csv')), len(rows), 'rows')
    elif a.command == 'heatmap':
        h = heatmap(nd, model, a.step)
        print('wrote', write_heatmap(h, a.out or os.path.join(
            AI_DIR, 'heatmap_%s.json' % h['metric'])))
        if a.push:
            print('shown live as', push_heatmap(connect(*a.push), h))
    elif a.command == 'layout':
        proposed = optimise_layout(nd, model, seed=a.seed)
        print(json.dumps(compare_layouts(nd, proposed), indent=2))
    elif a.command == 'channels':
        aps, env = aps_of(nd), radio_env(nd)
        plan = plan_channels(aps, env)
        print(json.dumps({'plan': plan, 'cochannel_before': cochannel_pairs(
            aps, env), 'cochannel_after': cochannel_pairs(aps, env, plan)},
            indent=2))
        if a.apply:
            print(json.dumps(auto_switch(connect(*a.apply), plan,
                                         rounds=max(1, a.auto)), indent=2))
    elif a.command == 'zones':
        z = predict_zones(nd)
        write_heatmap(z['heatmap'], a.out or os.path.join(
            AI_DIR, 'heatmap_zones.json'))
        print(json.dumps({'hot': z['hot'], 'ap_load': z['ap_load']},
                         indent=2))


if __name__ == '__main__':
    main()
