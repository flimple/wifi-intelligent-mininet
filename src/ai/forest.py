"""A small random forest (CART trees, Gini, bootstrap, feature sampling).

Pure Python so the AI runs where scikit-learn is not installed (the check
command, the compiled tools). Saved as JSON, never pickle: a model file is
data, loading it cannot run code.
"""
import json
import math
import random


def _gini(pos, n):
    if n == 0:
        return 0.0
    p = pos / n
    return 2 * p * (1 - p)


def _thresholds(values, k=16):
    vs = sorted(set(values))
    if len(vs) <= 1:
        return []
    mids = [(a + b) / 2 for a, b in zip(vs, vs[1:])]
    if len(mids) <= k:
        return mids
    step = len(mids) / k
    return [mids[int(i * step)] for i in range(k)]


def _grow(X, y, idx, depth, max_depth, min_leaf, n_feat, rng):
    pos = sum(y[i] for i in idx)
    n = len(idx)
    if depth >= max_depth or n < 2 * min_leaf or pos in (0, n):
        return {'p': pos / n if n else 0.0}
    best = None
    parent = _gini(pos, n)
    feats = rng.sample(range(len(X[0])), n_feat)
    for f in feats:
        col = [X[i][f] for i in idx]
        for t in _thresholds(col):
            lp = ln = 0
            for i, v in zip(idx, col):
                if v <= t:
                    ln += 1
                    lp += y[i]
            rn = n - ln
            if ln < min_leaf or rn < min_leaf:
                continue
            gain = parent - (ln * _gini(lp, ln) + rn * _gini(pos - lp, rn)) / n
            if best is None or gain > best[0]:
                best = (gain, f, t)
    if best is None or best[0] <= 1e-12:
        return {'p': pos / n}
    _, f, t = best
    left = [i for i in idx if X[i][f] <= t]
    right = [i for i in idx if X[i][f] > t]
    return {'f': f, 't': t,
            'l': _grow(X, y, left, depth + 1, max_depth, min_leaf, n_feat, rng),
            'r': _grow(X, y, right, depth + 1, max_depth, min_leaf, n_feat,
                       rng)}


def _leaf(node, x):
    while 'f' in node:
        node = node['l'] if x[node['f']] <= node['t'] else node['r']
    return node['p']


class RandomForest(object):
    def __init__(self, n_trees=25, max_depth=8, min_leaf=3, max_features=None,
                 seed=0, features=()):
        self.n_trees, self.max_depth, self.min_leaf = n_trees, max_depth, \
            min_leaf
        self.max_features, self.seed = max_features, seed
        self.features = list(features)
        self.trees = []

    def fit(self, X, y):
        if not X or len(set(y)) < 2:
            raise ValueError('training needs rows of both classes')
        rng = random.Random(self.seed)
        n_feat = self.max_features or max(1, int(round(math.sqrt(len(X[0])))))
        n_feat = min(n_feat, len(X[0]))
        self.trees = []
        for _ in range(self.n_trees):
            idx = [rng.randrange(len(X)) for _ in range(len(X))]
            self.trees.append(_grow(X, y, idx, 0, self.max_depth,
                                    self.min_leaf, n_feat, rng))
        return self

    def predict_proba(self, X):
        return [sum(_leaf(t, x) for t in self.trees) / len(self.trees)
                for x in X]

    def predict(self, X, threshold=0.5):
        return [int(p >= threshold) for p in self.predict_proba(X)]

    def to_dict(self):
        return {'kind': 'random_forest', 'features': self.features,
                'params': {'n_trees': self.n_trees,
                           'max_depth': self.max_depth,
                           'min_leaf': self.min_leaf,
                           'max_features': self.max_features,
                           'seed': self.seed},
                'trees': self.trees}

    @classmethod
    def from_dict(cls, d):
        if d.get('kind') != 'random_forest':
            raise ValueError('not a random forest model')
        m = cls(features=d.get('features') or (), **d['params'])
        m.trees = d['trees']
        return m

    def save(self, path):
        with open(path, 'w') as fh:
            json.dump(self.to_dict(), fh)

    @classmethod
    def load(cls, path):
        with open(path) as fh:
            return cls.from_dict(json.load(fh))


def scores(y, pred):
    """accuracy, precision, recall, F1 of the positive (poor) class."""
    tp = sum(1 for a, b in zip(y, pred) if a and b)
    fp = sum(1 for a, b in zip(y, pred) if not a and b)
    fn = sum(1 for a, b in zip(y, pred) if a and not b)
    acc = sum(1 for a, b in zip(y, pred) if a == b) / max(len(y), 1)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {'accuracy': acc, 'precision': prec, 'recall': rec, 'f1': f1}
