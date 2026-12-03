#!/usr/bin/env python3
"""Expériences reproductibles de la partie IA du rapport.

    python3 docs/rapport/experiments.py [--out docs/rapport]

Utilise uniquement les fonctions de src/ai/planner.py, src/ai/forest.py et
src/wifi/intelligent_wifi.py (aucune simulation Mininet, aucun droit root).
Écrit results.json et les figures PNG dans <out>/ et <out>/figures/.
Nécessite scikit-learn, numpy et matplotlib.
"""
import argparse
import copy
import json
import math
import os
import random
import sys
import time

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'src', 'ai'), os.path.join(ROOT, 'src', 'top', 'libs'),
                os.path.join(ROOT, 'src', 'wifi')]
os.environ.setdefault('MINIEDIT_DATA', os.path.join(ROOT, 'build', 'ai-data'))

import numpy as np  # noqa: E402
import matplotlib  # noqa: E402
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier  # noqa: E402
from sklearn.inspection import permutation_importance  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, f1_score,  # noqa: E402
                             precision_score, recall_score, roc_auc_score)
from sklearn.neighbors import KNeighborsClassifier  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from sklearn.tree import DecisionTreeClassifier  # noqa: E402

import planner as P  # noqa: E402
import intelligent_wifi as IW  # noqa: E402

SEEDS = (0, 1, 2, 3, 4)
INK, INK2, GRID = '#191919', '#666666', '#e6e6e6'
BLUE, ORANGE, AQUA = '#257de0', '#f47230', '#00b894'


# ------------------------------------------------------------ scenarios ----
def scenarios():
    base = P.load_topology(os.path.join(ROOT, 'src', 'top', 'resources', 'office_baseline.json'))
    deg = copy.deepcopy(base)
    # Scénario dégradé (dérivé, pour tester l'IA) : les 4 AP regroupés dans
    # les bureaux ouest, tous sur le canal 1, puissance réduite à 10 dBm.
    for ap, pos in zip(deg['accessPoints'], ('9,20,0', '9,5,0', '16,12,0', '19,21,0')):
        ap['params'].update(position=pos, channel='1', txpower=10)
    return {'A_office_baseline': base, 'B_office_degrade': deg}


# --------------------------------------------------------------- models ----
def models(seed):
    return {
        'Arbre de décision (prof. 3)': DecisionTreeClassifier(max_depth=3, min_samples_leaf=3, random_state=seed),
        'Régression logistique': make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
        'k-NN (k = 5)': make_pipeline(StandardScaler(), KNeighborsClassifier(5)),
        'Gradient boosting': GradientBoostingClassifier(random_state=seed),
        'Random forest (projet)': RandomForestClassifier(n_estimators=25, max_depth=8, min_samples_leaf=3,
                                                         max_features='sqrt', random_state=seed),
        'Random forest pondérée': RandomForestClassifier(n_estimators=25, max_depth=8, min_samples_leaf=3,
                                                         max_features='sqrt', class_weight='balanced',
                                                         random_state=seed),
    }


def metrics(y, pred, proba=None):
    out = {'accuracy': accuracy_score(y, pred), 'precision': precision_score(y, pred, zero_division=0),
           'recall': recall_score(y, pred, zero_division=0), 'f1': f1_score(y, pred, zero_division=0),
           'balanced_accuracy': balanced_accuracy_score(y, pred)}
    out['auc'] = roc_auc_score(y, proba) if proba is not None and len(set(y)) > 1 else None
    return out


def split(nd, seed, shadow=3.0):
    env = P.radio_env(nd)
    train = P.dataset_offline(nd, step=1.0, seed=seed, shadow_db=shadow)
    held = P.free_points(P.random_points(P.bounds_of(nd), 400, seed + 7), env['walls'])
    test = P.dataset_offline(nd, seed=seed + 1, points=held, shadow_db=shadow)
    Xtr, ytr = P.xy(train)
    Xte, yte = P.xy(test)
    return np.array(Xtr), np.array(ytr), np.array(Xte), np.array(yte), train


def compare_models(nd):
    per = {}
    for s in SEEDS:
        Xtr, ytr, Xte, yte, _ = split(nd, s)
        per.setdefault('Seuil RSSI < -72 dBm (référence)', []).append(
            metrics(yte, (Xte[:, 0] < -72.0).astype(int), -Xte[:, 0]))
        for name, m in models(s).items():
            m.fit(Xtr, ytr)
            per.setdefault(name, []).append(metrics(yte, m.predict(Xte), m.predict_proba(Xte)[:, 1]))
    agg = {}
    for name, runs in per.items():
        agg[name] = {}
        for k in runs[0]:
            vals = [r[k] for r in runs if r[k] is not None]
            agg[name][k] = (float(np.mean(vals)), float(np.std(vals))) if vals else None
    return agg


def dataset_stats(nd):
    Xtr, ytr, Xte, yte, rows = split(nd, 0)
    tp = [float(r['throughput_mbps']) for r in rows]
    return {'train_rows': int(len(ytr)), 'train_poor': int(ytr.sum()), 'test_rows': int(len(yte)),
            'test_poor': int(yte.sum()),
            'feature_ranges': {f: (float(Xtr[:, i].min()), float(Xtr[:, i].max()), float(Xtr[:, i].mean()))
                               for i, f in enumerate(P.FEATURES)},
            'throughput_mean': float(np.mean(tp)), 'example_rows': rows[:: max(1, len(rows) // 5)][:5]}


def importances(nd):
    Xtr, ytr, Xte, yte, _ = split(nd, 0)
    rf = RandomForestClassifier(n_estimators=25, max_depth=8, min_samples_leaf=3, random_state=0).fit(Xtr, ytr)
    perm = permutation_importance(rf, Xte, yte, scoring='f1', n_repeats=10, random_state=0)
    return {f: {'gini': float(g), 'perm_f1': float(p)}
            for f, g, p in zip(P.FEATURES, rf.feature_importances_, perm.importances_mean)}


def shadow_sensitivity(nd):
    out = {}
    for sh in (0.0, 2.0, 4.0, 6.0, 8.0):
        rf_f1, base_f1, poor = [], [], []
        for s in SEEDS[:3]:
            Xtr, ytr, Xte, yte, _ = split(nd, s, sh)
            rf = RandomForestClassifier(n_estimators=25, max_depth=8, min_samples_leaf=3,
                                        random_state=s).fit(Xtr, ytr)
            rf_f1.append(f1_score(yte, rf.predict(Xte), zero_division=0))
            base_f1.append(f1_score(yte, (Xte[:, 0] < -72).astype(int), zero_division=0))
            poor.append(100.0 * yte.mean())
        out[sh] = {'rf_f1': float(np.mean(rf_f1)), 'rssi_f1': float(np.mean(base_f1)),
                   'poor_pct': float(np.mean(poor))}
    return out


# --------------------------------------------------- layout / channels ----
def layout_and_channels(nd):
    train_rows = P.dataset_offline(nd, step=1.0, seed=0)
    model = P.train(train_rows, seed=0)
    t0 = time.time()
    proposed = P.optimise_layout(nd, model, seed=0)
    cmp = P.compare_layouts(nd, proposed, seed=7)
    aps, env = P.aps_of(nd), P.radio_env(nd)
    plan = P.plan_channels(aps, env)
    # Même plan de canaux, appliqué à la disposition proposée
    plan_after = P.plan_channels(proposed, env)
    return model, proposed, {
        'layout': cmp, 'optim_seconds': round(time.time() - t0, 1),
        'before': [(a['name'], a['xyz'][:2], a['channel']) for a in aps],
        'channels': {'plan': plan, 'conflicts': P.conflicts(aps, env),
                     'cochannel_before': P.cochannel_pairs(aps, env),
                     'cochannel_after': P.cochannel_pairs(aps, env, plan),
                     'plan_on_proposed': plan_after,
                     'cochannel_proposed_after': P.cochannel_pairs(proposed, env, plan_after)},
        'zones': P.predict_zones(nd)['ap_load']}


def ablation(nd, moves):
    """Actuel / canaux seuls / placement seul / placement + canaux, sur
    les mêmes points tenus à l'écart que compare_layouts."""
    env = P.radio_env(nd)
    held = P.free_points(P.random_points(P.bounds_of(nd), 400, 7), env['walls'])
    cur = P.aps_of(nd)
    moved = [dict(a, xyz=tuple(moves[a['name']])) for a in cur]

    def with_plan(aps):
        plan = P.plan_channels(aps, env)
        return [dict(a, channel=plan[a['name']]['channel'], band=plan[a['name']]['band']) for a in aps]
    out = {}
    for label, aps in (('Disposition actuelle', cur), ('Plan de canaux seul', with_plan(cur)),
                       ('Placement optimisé seul', moved), ('Placement + plan de canaux', with_plan(moved))):
        m = P.layout_metrics(aps, env, held)
        m['cochannel_pairs'] = len([1 for a, b in P.conflicts(aps, env)
                                    if dict((x['name'], x['channel']) for x in aps)[a] ==
                                    dict((x['name'], x['channel']) for x in aps)[b]])
        tp = [P.throughput(f[0], f[5], env['noise']) for f in (P.features_at(q, aps, env)[0] for q in held)]
        m['mean_tput'] = float(np.mean(tp))
        m['p10_tput'] = float(np.percentile(tp, 10))
        out[label] = m
    return out


# -------------------------------------------------------- load balancing ----
def balancing(nd, n_sta=14, seed=3):
    rng = random.Random(seed)
    aps = {}
    for a in P.aps_of(nd):
        aps[a['name']] = {'pos': list(a['xyz']), 'range': 30.0, 'txpower': float(a['txpower'] or 14),
                          'channel': a['channel'], 'ssids': ['Corp'], 'clients': []}
    stas = {}
    for i in range(n_sta):      # 10 stations groupées en salle ouverte ouest, 4 dispersées
        if i < 10:
            p = [rng.uniform(8, 16), rng.uniform(14, 23), 0.0]
        else:
            p = [rng.uniform(24, 48), rng.uniform(1, 22), 0.0]
        stas['sta%d' % (i + 1)] = {'pos': p, 'ap': None, 'rssi': None, 'ssid': 'Corp', 'auto': True, 'off': False}
    res = {}
    for label, load_db in (('Signal le plus fort (sans charge)', 0.0), ('Optimize connections (3 dB/client)', IW.LOAD_DB),
                           ('Balance load (8 dB/client)', IW.BALANCE_LOAD_DB)):
        moves = IW.plan(aps, stas, load_db=load_db)
        assign = dict((m[0], m[2]) for m in moves)
        load = dict((a, 0) for a in aps)
        for s in assign.values():
            load[s] += 1
        rssi, tput = [], []
        for st, ap in assign.items():
            r = IW.estimate(aps[ap], stas[st]['pos'])
            rssi.append(r)
            tput.append(P.throughput(r, -200.0, -91.0) / load[ap])
        x = list(load.values())
        jain = sum(x) ** 2 / (len(x) * sum(v * v for v in x))
        res[label] = {'load': load, 'max_load': max(x), 'jain': jain, 'mean_rssi': float(np.mean(rssi)),
                      'min_rssi': float(np.min(rssi)), 'mean_tput': float(np.mean(tput)),
                      'min_tput': float(np.min(tput)), 'assigned': len(assign)}
    return res, aps, stas


# --------------------------------------------------------------- figures ----
def _style(ax, title):
    ax.set_title(title, loc='left', fontsize=10, color=INK)
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=8)


def _walls(ax, nd):
    for w in nd['walls']:
        a = math.radians(w['rotation'])
        dx, dy = math.cos(a) * w['length'] / 2, math.sin(a) * w['length'] / 2
        ax.plot([w['x'] - dx, w['x'] + dx], [w['y'] - dy, w['y'] + dy], color='#333333', lw=2.2)


def rssi_map(nd, aps, ax, title):
    env = P.radio_env(nd)
    xmin, ymin, xmax, ymax = P.bounds_of(nd)
    xs, ys = np.arange(xmin, xmax, 0.5), np.arange(ymin, ymax, 0.5)
    Z = np.array([[P.features_at((x, y, 1.0), aps, env)[0][0] for x in xs] for y in ys])
    cmap = LinearSegmentedColormap.from_list('rssi', ['#ec4647', '#f2a600', '#f7f7f7', '#7fb6ef', '#257de0'])
    im = ax.imshow(Z, origin='lower', extent=(xmin, xmax, ymin, ymax), vmin=-90, vmax=-30, cmap=cmap, aspect='equal')
    ax.contour(xs, ys, Z, levels=[-67], colors=INK, linewidths=0.8, linestyles='--')
    _walls(ax, nd)
    for a in aps:
        ax.plot(a['xyz'][0], a['xyz'][1], marker='^', ms=9, color=INK, mec='white', mew=1.2)
        ax.annotate('%s (ch %s)' % (a['name'], a['channel']), a['xyz'][:2], xytext=(5, 5),
                    textcoords='offset points', fontsize=7, color=INK)
    _style(ax, title)
    return im


def fig_layout(nd, proposed, path, title):
    fig, axs = plt.subplots(1, 2, figsize=(11, 3.6), constrained_layout=True)
    rssi_map(nd, P.aps_of(nd), axs[0], 'Disposition actuelle')
    im = rssi_map(nd, proposed, axs[1], 'Disposition proposée par l\'optimiseur')
    cb = fig.colorbar(im, ax=axs, shrink=0.85)
    cb.set_label('RSSI du meilleur AP (dBm) — pointillés : -67 dBm', fontsize=8, color=INK2)
    fig.suptitle(title, fontsize=11, color=INK, x=0.01, ha='left')
    fig.savefig(path, dpi=170)
    plt.close(fig)


def fig_ppoor(nd, model, path):
    h = P.heatmap(nd, model, step=0.5)
    fig, ax = plt.subplots(figsize=(6.5, 3.6), constrained_layout=True)
    xs = [p['x'] for p in h['points']]
    ys = [p['y'] for p in h['points']]
    vs = [p['value'] for p in h['points']]
    sc = ax.scatter(xs, ys, c=vs, s=9, marker='s', cmap='Oranges', vmin=0, vmax=1, linewidths=0)
    _walls(ax, nd)
    for a in P.aps_of(nd):
        ax.plot(a['xyz'][0], a['xyz'][1], marker='^', ms=9, color=INK, mec='white', mew=1.2)
    ax.set_aspect('equal')
    _style(ax, 'Probabilité prédite de mauvais service (random forest)')
    fig.colorbar(sc, ax=ax, shrink=0.85).set_label('P(mauvais service)', fontsize=8, color=INK2)
    fig.savefig(path, dpi=170)
    plt.close(fig)


def fig_models(agg, path, title):
    names = list(agg)
    f1 = [agg[n]['f1'][0] for n in names]
    err = [agg[n]['f1'][1] for n in names]
    fig, ax = plt.subplots(figsize=(7.5, 3.3), constrained_layout=True)
    y = np.arange(len(names))
    colors = [ORANGE if n.startswith('Seuil') else BLUE for n in names]
    ax.barh(y, f1, xerr=err, color=colors, height=0.55, error_kw={'ecolor': INK2, 'lw': 1})
    for i, v in enumerate(f1):
        ax.text(v + err[i] + 0.02, i, '%.2f' % v, va='center', fontsize=8, color=INK)
    ax.set_yticks(y, names, fontsize=8)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.08)
    ax.set_xlabel('F1 de la classe « mauvais service » (moyenne ± écart-type, 5 graines)', fontsize=8, color=INK2)
    ax.grid(axis='x', color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    _style(ax, title)
    fig.savefig(path, dpi=170)
    plt.close(fig)


def fig_importance(imp, path):
    names = sorted(imp, key=lambda f: imp[f]['gini'])
    fig, axs = plt.subplots(1, 2, figsize=(9, 3), constrained_layout=True, sharey=True)
    y = np.arange(len(names))
    axs[0].barh(y, [imp[n]['gini'] for n in names], color=BLUE, height=0.55)
    axs[1].barh(y, [imp[n]['perm_f1'] for n in names], color=AQUA, height=0.55)
    axs[0].set_yticks(y, names, fontsize=8)
    _style(axs[0], 'Importance Gini (impureté)')
    _style(axs[1], 'Importance par permutation (baisse du F1)')
    for ax in axs:
        ax.grid(axis='x', color=GRID, lw=0.6)
        ax.set_axisbelow(True)
    fig.savefig(path, dpi=170)
    plt.close(fig)


def fig_shadow(sens, path):
    xs = sorted(sens)
    fig, ax = plt.subplots(figsize=(6.5, 3), constrained_layout=True)
    ax.plot(xs, [sens[x]['rf_f1'] for x in xs], color=BLUE, lw=2, marker='o', ms=6, label='Random forest')
    ax.plot(xs, [sens[x]['rssi_f1'] for x in xs], color=ORANGE, lw=2, marker='o', ms=6, label='Seuil RSSI < -72 dBm')
    ax.set_xlabel('Écart-type du shadowing log-normal (dB)', fontsize=8, color=INK2)
    ax.set_ylabel('F1 (classe mauvais service)', fontsize=8, color=INK2)
    ax.set_ylim(0, 1.05)
    ax.grid(color=GRID, lw=0.6)
    ax.legend(fontsize=8, frameon=False)
    _style(ax, 'Robustesse au bruit de mesure — scénario B')
    fig.savefig(path, dpi=170)
    plt.close(fig)


def fig_balance(bal, path):
    labels = list(bal)
    aps = sorted(bal[labels[0]]['load'])
    fig, ax = plt.subplots(figsize=(7.5, 3), constrained_layout=True)
    w = 0.26
    for i, (lab, col) in enumerate(zip(labels, (ORANGE, BLUE, AQUA))):
        ax.bar(np.arange(len(aps)) + (i - 1) * w, [bal[lab]['load'][a] for a in aps], w * 0.92, color=col, label=lab)
    ax.set_xticks(np.arange(len(aps)), aps, fontsize=8)
    ax.set_ylabel('Clients associés', fontsize=8, color=INK2)
    ax.grid(axis='y', color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.legend(fontsize=7.5, frameon=False)
    _style(ax, 'Répartition de 14 stations selon la stratégie d\'association')
    fig.savefig(path, dpi=170)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.dirname(os.path.abspath(__file__)))
    a = ap.parse_args()
    figs = os.path.join(a.out, 'figures')
    os.makedirs(figs, exist_ok=True)
    results = {'generated': time.strftime('%Y-%m-%d %H:%M'), 'scenarios': {}}
    for key, nd in scenarios().items():
        print('==', key, flush=True)
        r = {'aps': [(x['name'], x['xyz'][:2], x['channel'], x['txpower']) for x in P.aps_of(nd)],
             'bounds': P.bounds_of(nd), 'walls': len(nd['walls'])}
        r['dataset'] = dataset_stats(nd)
        r['models'] = compare_models(nd)
        fig_models(r['models'], os.path.join(figs, '%s_models.png' % key), 'Comparaison des modèles — %s' % key[:1])
        model, proposed, lc = layout_and_channels(nd)
        r.update(lc)
        r['ablation'] = ablation(nd, lc['layout']['moves'])
        fig_layout(nd, proposed, os.path.join(figs, '%s_layout.png' % key),
                   'Couverture RSSI modélisée — scénario %s' % key[:1])
        fig_ppoor(nd, model, os.path.join(figs, '%s_ppoor.png' % key))
        if key.startswith('B'):
            r['importance'] = importances(nd)
            fig_importance(r['importance'], os.path.join(figs, 'importance.png'))
            r['shadow'] = shadow_sensitivity(nd)
            fig_shadow(r['shadow'], os.path.join(figs, 'shadow.png'))
        else:
            r['balancing'], _, _ = balancing(nd)
            fig_balance(r['balancing'], os.path.join(figs, 'balancing.png'))
        results['scenarios'][key] = r
    with open(os.path.join(a.out, 'results.json'), 'w') as fh:
        json.dump(results, fh, indent=1, default=str)
    print('wrote', os.path.join(a.out, 'results.json'))


if __name__ == '__main__':
    main()
