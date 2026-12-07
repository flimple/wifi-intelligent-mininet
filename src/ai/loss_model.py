"""Measured loss model for the Intelligent Wi-Fi auto-pilot.

What hurts a station in this network is not throughput (the emulation caps
it near 20 Mbit/s whatever the signal) but a loss cliff: about 3 % of pings
lost at -75 dBm or better, a quarter below it (moving-station runs of
2026-12-04). This module learns two things from those runs:

  * P(loss | signal): a logistic curve fitted on per-second samples
    (signal of the current AP, pings lost in that second), seconds with an
    AP change left out;
  * the cost of an AP change: pings lost in the seconds around each change.

Usage:
    python3 src/ai/loss_model.py fit docs/rapport/data/moving-*.json
    python3 src/ai/loss_model.py show

The model is a few numbers (loss_model.json beside this file), read by
src/wifi/intelligent_wifi.py.
"""
import glob
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, 'loss_model.json')
PING_HZ = 5.0           # the runs ping every 0.2 s


def _samples(path):
    """[(signal dBm, pings sent, pings lost, AP changed)] per second, from
    one moving-*.json run."""
    d = json.load(open(path))
    out = []
    for m in (d.get('moving') or {}).values():
        sig = m.get('signal') or []
        if not sig:
            continue
        lost_t = []
        for g in m.get('gap_list') or []:
            lost_t += [g['after_s'] + 0.2 * (i + 1) for i in range(g['lost'])]
        for i, (t, bssid, dbm) in enumerate(sig):
            changed = (i > 0 and sig[i - 1][1] != bssid) or \
                (i + 1 < len(sig) and sig[i + 1][1] != bssid)
            lost = sum(1 for u in lost_t if t - 0.5 <= u < t + 0.5)
            out.append((float(dbm), PING_HZ, min(lost, PING_HZ), changed))
    return out


def fit(paths, iters=4000, lr=0.05):
    rows = []
    for p in paths:
        rows += _samples(p)
    steady = [r for r in rows if not r[3]]
    if len(steady) < 30:
        raise SystemExit('not enough samples (%d): need moving runs with '
                         'per-second signal' % len(steady))
    # logistic regression on binomial counts, signal centred at -75 dBm
    a, b = -3.0, -0.3
    for _ in range(iters):
        ga = gb = 0.0
        for dbm, n, k, _ch in steady:
            x = dbm + 75.0
            p = 1.0 / (1.0 + math.exp(-(a + b * x)))
            ga += k - n * p
            gb += (k - n * p) * x
        a += lr * ga / len(steady)
        b += lr * gb / len(steady)
    changes = [r for r in rows if r[3]]
    # each change shows in two samples (the second before and after it)
    per_change = 2.0 * sum(r[2] for r in changes) / max(1, len(changes)) - \
        2.0 * PING_HZ * prob(a, b, -60.0)
    model = {'about': 'P(ping lost | signal dBm) = 1 / (1 + exp(-(a + b * '
                      '(signal + 75)))); roam_cost_pings: pings lost per AP '
                      'change. Fitted by src/ai/loss_model.py.',
             'a': round(a, 4), 'b': round(b, 4),
             'roam_cost_pings': round(max(0.5, per_change), 2),
             'samples': len(steady), 'changes_seen': len(changes) // 2,
             'sources': [os.path.basename(p) for p in paths]}
    return model


def prob(a, b, dbm):
    return 1.0 / (1.0 + math.exp(-(a + b * (float(dbm) + 75.0))))


def load(path=MODEL_PATH):
    with open(path) as f:
        m = json.load(f)
    return m


def loss_prob(model, dbm):
    """Probability that a ping is lost at this signal."""
    if dbm is None:
        return 1.0
    return prob(model['a'], model['b'], dbm)


def main(argv):
    if len(argv) >= 2 and argv[1] == 'fit':
        paths = sorted(set(sum((glob.glob(p) for p in argv[2:]), [])))
        m = fit(paths)
        with open(MODEL_PATH, 'w') as f:
            json.dump(m, f, indent=1)
        print('written', MODEL_PATH)
    m = load()
    print('samples %d, AP changes %d, cost of a change %.1f pings' % (
        m['samples'], m['changes_seen'], m['roam_cost_pings']))
    for dbm in (-60, -70, -73, -75, -76, -78, -80, -85):
        print('  %4d dBm: %5.1f %% of pings lost' % (
            dbm, 100 * loss_prob(m, dbm)))


if __name__ == '__main__':
    main(sys.argv)
