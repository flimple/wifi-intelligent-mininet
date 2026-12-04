"""A small random forest (CART trees, bootstrap, feature sampling):
classification (Gini, leaves hold P(class 1)) or regression (variance,
leaves hold the mean target, e.g. the throughput in Mbit/s).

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


def _grow_reg(X, y, idx, depth, max_depth, min_leaf, n_feat, rng):
    """Regression tree: splits that most reduce the squared error."""
    n = len(idx)
    tot = sum(y[i] for i in idx)
    if depth >= max_depth or n < 2 * min_leaf:
        return {'p': tot / n if n else 0.0}
    tot2 = sum(y[i] * y[i] for i in idx)
    parent = tot2 - tot * tot / n
    if parent <= 1e-12:
        return {'p': tot / n}
    best = None
    for f in rng.sample(range(len(X[0])), n_feat):
        col = [X[i][f] for i in idx]
        for t in _thresholds(col):
            ln = 0
            ls = ls2 = 0.0
            for i, v in zip(idx, col):
                if v <= t:
                    ln += 1
                    ls += y[i]
                    ls2 += y[i] * y[i]
            rn = n - ln
            if ln < min_leaf or rn < min_leaf:
                continue
            rs, rs2 = tot - ls, tot2 - ls2
            sse = (ls2 - ls * ls / ln) + (rs2 - rs * rs / rn)
            gain = parent - sse
            if best is None or gain > best[0]:
                best = (gain, f, t)
    if best is None or best[0] <= 1e-9:
        return {'p': tot / n}
    _, f, t = best
    left = [i for i in idx if X[i][f] <= t]
    right = [i for i in idx if X[i][f] > t]
    return {'f': f, 't': t,
            'l': _grow_reg(X, y, left, depth + 1, max_depth, min_leaf, n_feat,
                           rng),
            'r': _grow_reg(X, y, right, depth + 1, max_depth, min_leaf,
                           n_feat, rng)}


def _leaf(node, x):
    while 'f' in node:
        node = node['l'] if x[node['f']] <= node['t'] else node['r']
    return node['p']


class RandomForest(object):
    def __init__(self, n_trees=25, max_depth=8, min_leaf=3, max_features=None,
                 seed=0, features=(), task='classification', target=''):
        if task not in ('classification', 'regression'):
            raise ValueError('task: classification or regression')
        self.task, self.target = task, target
        self.n_trees, self.max_depth, self.min_leaf = n_trees, max_depth, \
            min_leaf
        self.max_features, self.seed = max_features, seed
        self.features = list(features)
        self.trees = []
        self.trainer = 'pure-python'

    def fit(self, X, y):
        if not X or len(set(y)) < 2:
            raise ValueError('training needs rows of both classes'
                             if self.task == 'classification' else
                             'training needs varied target values')
        rng = random.Random(self.seed)
        grow = _grow if self.task == 'classification' else _grow_reg
        n_feat = self.max_features or max(1, int(round(math.sqrt(len(X[0])))))
        n_feat = min(n_feat, len(X[0]))
        self.trees = []
        for _ in range(self.n_trees):
            idx = [rng.randrange(len(X)) for _ in range(len(X))]
            self.trees.append(grow(X, y, idx, 0, self.max_depth,
                                   self.min_leaf, n_feat, rng))
        return self

    def fit_sklearn(self, X, y):
        """Train with scikit-learn's RandomForestClassifier, keep its trees
        in this JSON form (so model files never need pickle)."""
        from sklearn.ensemble import (RandomForestClassifier,
                                      RandomForestRegressor)
        if not X or len(set(y)) < 2:
            raise ValueError('training needs rows of both classes')
        reg = self.task == 'regression'
        clf = (RandomForestRegressor if reg else RandomForestClassifier)(
            n_estimators=self.n_trees, max_depth=self.max_depth,
            min_samples_leaf=self.min_leaf,
            max_features=self.max_features or 'sqrt',
            random_state=self.seed).fit(X, y)
        pos = None if reg else list(clf.classes_).index(1)

        def node(t, i):
            if t.children_left[i] == -1:            # leaf
                v = t.value[i][0]
                if reg:
                    return {'p': float(v[0])}
                return {'p': float(v[pos] / v.sum()) if v.sum() else 0.0}
            return {'f': int(t.feature[i]), 't': float(t.threshold[i]),
                    'l': node(t, t.children_left[i]),
                    'r': node(t, t.children_right[i])}
        self.trees = [node(e.tree_, 0) for e in clf.estimators_]
        self.trainer = 'scikit-learn'
        return self

    def predict_proba(self, X):
        """Classification: P(class 1). Regression: the predicted value."""
        return [sum(_leaf(t, x) for t in self.trees) / len(self.trees)
                for x in X]

    def predict_value(self, X):
        return self.predict_proba(X)

    def predict(self, X, threshold=0.5):
        return [int(p >= threshold) for p in self.predict_proba(X)]

    def to_dict(self):
        return {'kind': 'random_forest', 'features': self.features,
                'trainer': self.trainer, 'task': self.task,
                'target': self.target,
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
        m = cls(features=d.get('features') or (),
                task=d.get('task', 'classification'),
                target=d.get('target', ''), **d['params'])
        m.trees = d['trees']
        m.trainer = d.get('trainer', 'pure-python')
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


# ---------------------------------------------------------- regression ----
def _grow_reg(X, y, idx, depth, max_depth, min_leaf, n_feat, rng):
    """A regression tree: splits that most reduce the variance of y;
    a leaf holds the mean value."""
    n = len(idx)
    mean = sum(y[i] for i in idx) / n if n else 0.0
    if depth >= max_depth or n < 2 * min_leaf:
        return {'p': mean}
    tot = sum(y[i] for i in idx)
    tot2 = sum(y[i] * y[i] for i in idx)
    parent = tot2 - tot * tot / n            # n x variance
    if parent <= 1e-12:
        return {'p': mean}
    best = None
    for f in rng.sample(range(len(X[0])), n_feat):
        col = [X[i][f] for i in idx]
        for t in _thresholds(col):
            ls = ls2 = 0.0
            ln = 0
            for i, v in zip(idx, col):
                if v <= t:
                    ln += 1
                    ls += y[i]
                    ls2 += y[i] * y[i]
            rn = n - ln
            if ln < min_leaf or rn < min_leaf:
                continue
            rs, rs2 = tot - ls, tot2 - ls2
            sse = (ls2 - ls * ls / ln) + (rs2 - rs * rs / rn)
            if best is None or sse < best[0]:
                best = (sse, f, t)
    if best is None or parent - best[0] <= 1e-12:
        return {'p': mean}
    _, f, t = best
    left = [i for i in idx if X[i][f] <= t]
    right = [i for i in idx if X[i][f] > t]
    return {'f': f, 't': t,
            'l': _grow_reg(X, y, left, depth + 1, max_depth, min_leaf, n_feat,
                           rng),
            'r': _grow_reg(X, y, right, depth + 1, max_depth, min_leaf,
                           n_feat, rng)}


class RandomForestRegressor(RandomForest):
    """The same forest predicting a number (e.g. throughput in Mb/s): the
    mean of its trees' leaf means. Saved as JSON like the classifier."""
    KIND = 'random_forest_regressor'

    def fit(self, X, y):
        if not X:
            raise ValueError('training needs rows')
        rng = random.Random(self.seed)
        n_feat = self.max_features or max(1, len(X[0]) // 3 or 1)
        n_feat = min(n_feat, len(X[0]))
        self.trees = []
        for _ in range(self.n_trees):
            idx = [rng.randrange(len(X)) for _ in range(len(X))]
            self.trees.append(_grow_reg(X, y, idx, 0, self.max_depth,
                                        self.min_leaf, n_feat, rng))
        return self

    def fit_sklearn(self, X, y):
        """Train with scikit-learn, keep the trees in this JSON form."""
        from sklearn.ensemble import RandomForestRegressor as SkRF
        reg = SkRF(n_estimators=self.n_trees, max_depth=self.max_depth,
                   min_samples_leaf=self.min_leaf,
                   max_features=self.max_features or 1.0,
                   random_state=self.seed).fit(X, y)

        def node(t, i):
            if t.children_left[i] == -1:
                return {'p': float(t.value[i][0][0])}
            return {'f': int(t.feature[i]), 't': float(t.threshold[i]),
                    'l': node(t, t.children_left[i]),
                    'r': node(t, t.children_right[i])}
        self.trees = [node(e.tree_, 0) for e in reg.estimators_]
        self.trainer = 'scikit-learn'
        return self

    def predict(self, X):
        return [sum(_leaf(t, x) for t in self.trees) / len(self.trees)
                for x in X]

    def to_dict(self):
        d = RandomForest.to_dict(self)
        d['kind'] = self.KIND
        return d

    @classmethod
    def from_dict(cls, d):
        if d.get('kind') != cls.KIND:
            raise ValueError('not a random forest regressor')
        m = cls(features=d.get('features') or (), **d['params'])
        m.trees = d['trees']
        m.trainer = d.get('trainer', 'pure-python')
        return m


def regression_scores(y, pred):
    """mean absolute error and R^2."""
    n = max(len(y), 1)
    mae = sum(abs(a - b) for a, b in zip(y, pred)) / n
    mean = sum(y) / n
    ss = sum((a - mean) ** 2 for a in y)
    r2 = 1 - sum((a - b) ** 2 for a, b in zip(y, pred)) / ss if ss else 0.0
    return {'mae': mae, 'r2': r2}
