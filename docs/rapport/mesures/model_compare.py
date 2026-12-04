"""Logistic regression vs random forest on the loss samples: leave-one-run-out
log-loss, and the two curves. Writes docs/rapport/data/model-compare-20261204.json."""
import os, sys, json
os.chdir(os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..')))
import numpy as np
sys.path.insert(0, 'src/ai'); import loss_model as LM
files = ['docs/rapport/data/' + s for s in json.load(open('src/ai/loss_model.json'))['sources']]
runs = [[r for r in LM._samples(f) if not r[3]] for f in files]
runs = [r for r in runs if r]
def xy(rs): return np.array([r[0] for r in rs]), np.array([r[2] for r in rs]), np.array([r[1] for r in rs])
def fit_logit(x, k, n, it=4000, lr=0.05):
    a = b = 0.0; z = x + 75
    for _ in range(it):
        p = 1 / (1 + np.exp(-(a + b * z))); g = k - n * p
        a += lr * g.mean() / 5; b += lr * (g * z).mean() / 50
    return lambda q: 1 / (1 + np.exp(-(a + b * (np.asarray(q, float) + 75))))
def tree(x, y, w, depth, leaf):
    if depth == 0 or len(x) < 2 * leaf: return ('L', y.sum() / w.sum())
    o = np.argsort(x); xs, ys, ws = x[o], y[o], w[o]; cy, cw = np.cumsum(ys), np.cumsum(ws); best = None
    for i in range(leaf, len(xs) - leaf):
        if xs[i] == xs[i - 1]: continue
        s = cy[i - 1] ** 2 / cw[i - 1] + (cy[-1] - cy[i - 1]) ** 2 / (cw[-1] - cw[i - 1])
        if best is None or s > best[0]: best = (s, (xs[i] + xs[i - 1]) / 2)
    if best is None: return ('L', y.sum() / w.sum())
    m = x < best[1]
    return ('S', best[1], tree(x[m], y[m], w[m], depth - 1, leaf), tree(x[~m], y[~m], w[~m], depth - 1, leaf))
def pred(t, q):
    while t[0] == 'S': t = t[2] if q < t[1] else t[3]
    return t[1]
def fit_rf(x, k, n, trees=100, depth=6, leaf=20):
    rng = np.random.default_rng(0); ts = []
    for _ in range(trees):
        i = rng.integers(0, len(x), len(x)); ts.append(tree(x[i], k[i], n[i], depth, leaf))
    return lambda q: np.array([np.mean([pred(t, v) for t in ts]) for v in np.atleast_1d(q)])
def ll(p, k, n):
    p = np.clip(p, 1e-4, 1 - 1e-4); return float(-(k * np.log(p) + (n - k) * np.log(1 - p)).sum() / n.sum())
per = {'logistic': [], 'forest': []}
for i in range(len(runs)):
    tr = [r for j, rs in enumerate(runs) if j != i for r in rs]; x, k, n = xy(tr); xt, kt, nt = xy(runs[i])
    per['logistic'].append(ll(fit_logit(x, k, n)(xt), kt, nt)); per['forest'].append(ll(fit_rf(x, k, n)(xt), kt, nt))
x, k, n = xy([r for rs in runs for r in rs]); L = fit_logit(x, k, n); F = fit_rf(x, k, n)
grid = [-65, -70, -74, -75, -76, -78, -80, -83, -86, -90]
out = {'about': 'loss model choice: leave-one-run-out log-loss per ping and fitted curves (forest: 100 trees, depth 6, leaf 20, bootstrap)',
       'held_out_runs': len(runs), 'logloss': per,
       'forest_better_runs': sum(f < l for l, f in zip(per['logistic'], per['forest'])),
       'mean_gain_pct': round(100 * (1 - np.mean(per['forest']) / np.mean(per['logistic'])), 1),
       'curve': {str(q): {'logistic': round(100 * float(L(q)), 1), 'forest': round(100 * float(F(q)[0]), 1)} for q in grid},
       'min_dbm_seen': float(x.min()), 'seconds_below_82': int((x < -82).sum())}
json.dump(out, open('docs/rapport/data/model-compare-20261204.json', 'w'), indent=1)
print(out['forest_better_runs'], '/', len(runs), 'forest gain', out['mean_gain_pct'], '%'); print(out['curve'])
