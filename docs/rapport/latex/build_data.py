#!/usr/bin/env python3
"""Figures and tables of the LaTeX report, from the measured data.

    python3 docs/rapport/latex/build_data.py [COVERAGE.json]

Reads docs/rapport/data/*.json (measurements) and src/ai/loss_model.json,
writes docs/rapport/latex/data/*.dat (pgfplots tables), *.tex (numbers as
macros) and figures/*.pdf (maps). Nothing here is estimated: every number
comes from a data file, and each output names its source.
"""
import glob
import json
import math
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
DATA = os.path.join(ROOT, 'docs', 'rapport', 'data')
OUT = os.path.join(HERE, 'data')
FIG = os.path.join(HERE, 'figures')
sys.path.insert(0, os.path.join(ROOT, 'src', 'ai'))
import loss_model as LM  # noqa: E402

os.makedirs(OUT, exist_ok=True)
MACROS = []


def macro(name, value):
    MACROS.append('\\newcommand{\\%s}{%s}' % (name, value))


def num(v, d=1):
    return ('%.*f' % (d, v)).replace('.', '{,}')


def write(name, header, rows):
    with open(os.path.join(OUT, name), 'w') as f:
        f.write(' '.join(header) + '\n')
        for r in rows:
            f.write(' '.join(str(x) for x in r) + '\n')


# ------------------------------------------------------------ loss model --
def loss_figures():
    m = LM.load()
    samples = []
    for p in sorted(glob.glob(os.path.join(DATA, 'moving-*.json'))):
        samples += [r for r in LM._samples(p) if not r[3]]
    bins = {}
    for dbm, n, k, _ in samples:
        b = int(math.floor(dbm / 2.0) * 2)
        bins.setdefault(b, [0, 0])
        bins[b][0] += n
        bins[b][1] += k
    rows = [(b + 1, round(100.0 * k / n, 2), int(n / LM.PING_HZ))
            for b, (n, k) in sorted(bins.items()) if n >= 3 * LM.PING_HZ]
    write('loss_bins.dat', ['dbm', 'loss', 'seconds'], rows)
    write('loss_curve.dat', ['dbm', 'loss'],
          [(d, round(100 * LM.loss_prob(m, d), 3)) for d in
           [x / 2.0 for x in range(-180, -109)]])
    macro('lossSamples', m['samples'])
    macro('lossChanges', m['changes_seen'])
    macro('lossRoamCost', num(m['roam_cost_pings'], 1))
    for d in (70, 75, 78, 80):
        macro('lossAt%s' % {70: 'Seventy', 75: 'SeventyFive',
                            78: 'SeventyEight', 80: 'Eighty'}[d],
              num(100 * LM.loss_prob(m, -d), 1))
    macro('lossA', num(m['a'], 2))
    macro('lossB', num(m['b'], 3))


# ------------------------------------------------------ moving off / on --
def moving_runs(cond):
    out = []
    for p in sorted(glob.glob(os.path.join(DATA, 'moving-%s-2*.json'
                                           % cond))):
        out.append(json.load(open(p)))
    return out


def loss_pct(m):
    """Loss %, not counting pings not yet sent when the run was read (a
    final missing block starting at >= 125 s: the ping started late)."""
    gaps = m.get('gap_list') or []
    late = gaps[-1]['lost'] if gaps and gaps[-1]['after_s'] >= 125 else 0
    sent = m['sent'] - late
    return 100.0 * (sent - m['received']) / sent


def metrics(m):
    sig = m.get('signal') or []
    weak = sum(1 for _, _, v in sig if v <= -76)
    changes = sum(1 for a, b in zip(sig, sig[1:]) if a[1] != b[1])
    return {'loss': loss_pct(m), 'weak': 100.0 * weak / max(1, len(sig)),
            'changes': changes, 'gap': m['longest_gap_s']}


def offon(conds, tag):
    rows = []
    for cond in conds:
        runs = moving_runs(cond)
        for s in ('sta1', 'sta2'):
            ms = [metrics(r['moving'][s]) for r in runs if s in r['moving']]
            if not ms:
                continue
            key = '%s%s%s' % (tag, cond.replace('-', '').replace('v', 'V')
                              .replace('0', 'O').replace('1', 'I')
                              .replace('2', 'II').replace('3', 'III'),
                              s.replace('sta', 'S').replace('1', 'one')
                              .replace('2', 'two'))
            macro(key + 'Loss', num(st.mean(x['loss'] for x in ms), 1))
            macro(key + 'LossMin', num(min(x['loss'] for x in ms), 1))
            macro(key + 'LossMax', num(max(x['loss'] for x in ms), 1))
            macro(key + 'Weak', num(st.mean(x['weak'] for x in ms), 0))
            macro(key + 'Changes', num(st.mean(x['changes'] for x in ms), 1))
            macro(key + 'Runs', len(ms))
            rows.append((cond, s, len(ms), round(st.mean(
                x['loss'] for x in ms), 2), round(st.mean(
                    x['weak'] for x in ms), 1), round(st.mean(
                        x['changes'] for x in ms), 1)))
    return rows


# ------------------------------------------------------------- coverage --
def coverage(path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import BoundaryNorm, ListedColormap
    r = json.load(open(path))
    macro('covN', num(r['model']['n'], 2))
    macro('covPzero', num(r['model']['p0']['2.4'], 1))
    macro('covPfive', num(r['model']['p0'].get('5', float('nan')), 1))
    macro('covMae', num(r['fit_mae_db'], 1))
    macro('covPninety', num(r['fit_p90_db'], 1))
    macro('covUnseen', num(r['unseen_ap_mae_db'], 1))
    macro('covSamples', r['samples'])
    macro('covDropped', r['samples_dropped'])
    macro('covFloorLoss', num(r['now']['floor_loss_pct'], 1))
    macro('covFloorHole', num(r['now']['floor_hole_pct'], 1))
    for st_, v in r['now']['routes'].items():
        macro('covRoute%s' % st_.replace('sta', 'S').replace('1', 'one')
              .replace('2', 'two').replace('3', 'three'),
              num(v['loss_pct'], 1))
    cols = r['grid']['columns']
    cells = r['grid']['cells']
    x0, y0, x1, y1 = r['grid']['bounds']
    xs = sorted(set(c[0] for c in cells))
    ys = sorted(set(c[1] for c in cells))
    levels = [-200, -80, -77, -75, -70, -65, -55, 0]
    cmap = ListedColormap(['#8c2d04', '#d94801', '#fd8d3c', '#c7e9c0',
                           '#74c476', '#31a354', '#006d2c'])
    norm = BoundaryNorm(levels, cmap.N)
    for k, name in enumerate(cols[2:]):
        grid = [[None] * len(xs) for _ in ys]
        for c in cells:
            grid[ys.index(c[1])][xs.index(c[0])] = c[2 + k]
        fig, ax = plt.subplots(figsize=(7.2, 3.9))
        im = ax.pcolormesh([x - 0.5 for x in xs] + [xs[-1] + 0.5],
                           [y - 0.5 for y in ys] + [ys[-1] + 0.5], grid,
                           cmap=cmap, norm=norm, shading='flat')
        for x1_, y1_, x2_, y2_ in r.get('walls_xy') or []:
            ax.plot([x1_, x2_], [y1_, y2_], color='#4a4a4a', lw=1.1,
                    alpha=0.55, solid_capstyle='butt')
        for st_, pts in r['routes_xy'].items():
            ax.plot([p[0] for p in pts], [p[1] for p in pts], lw=1.0,
                    color='#7a1f5c', alpha=0.8, ls='--')
        for ap, (x, y, band) in r['aps'].items():
            ax.plot(x, y, marker='^', ms=9, color='#1F4E79',
                    markeredgecolor='white', markeredgewidth=1.2, zorder=5)
            ax.annotate(ap, (x, y), xytext=(5, -11),
                        textcoords='offset points', fontsize=7.5,
                        color='#1F4E79', weight='bold', zorder=6,
                        bbox=dict(boxstyle='round,pad=0.15', fc='white',
                                  ec='none', alpha=0.85))
        if name == 'move' and r.get('move'):
            fx, fy = r['move']['frm']
            tx, ty = r['move']['to']
            ax.annotate('', (tx, ty), (fx, fy), arrowprops=dict(
                arrowstyle='->', color='#1F4E79', lw=1.4))
        if name == 'add' and r.get('add'):
            ax.plot(*r['add']['at'], marker='*', ms=13, color='#C0571B',
                    markeredgecolor='white')
        if name == 'now':
            mx = [m[1] for m in r['measured']]
            my = [m[2] for m in r['measured']]
            ax.scatter(mx, my, s=6, color='white', edgecolor='#333333',
                       linewidth=0.4, zorder=3)
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        ax.set_aspect('equal')
        ax.set_xlabel('x (m)', fontsize=9)
        ax.set_ylabel('y (m)', fontsize=9)
        ax.tick_params(labelsize=8)
        cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.02,
                          ticks=levels[1:-1])
        cb.set_label('meilleur signal (dBm)', fontsize=8)
        cb.ax.tick_params(labelsize=7)
        fig.tight_layout()
        fig.savefig(os.path.join(FIG, 'couverture_%s.pdf' % name))
        plt.close(fig)
    # measured vs predicted
    meas = r['measured']
    write('calib_scatter.dat', ['measured', 'predicted', 'ap'],
          [(m[3], m[4], m[0]) for m in meas])
    for key in ('move', 'add'):
        v = r.get(key)
        if not v:
            continue
        cap = key.capitalize()
        macro('cov%sFloorLoss' % cap, num(v['floor_loss_pct'], 1))
        for st_, w in v['routes'].items():
            macro('cov%sRoute%s' % (cap, st_.replace('sta', 'S')
                                    .replace('1', 'one').replace('2', 'two')
                                    .replace('3', 'three')),
                  num(w['loss_pct'], 1))
    if r.get('move'):
        macro('covMoveAp', r['move']['ap'])
        macro('covMoveFrom', '(%s ; %s)' % tuple(num(v, 1) for v in
                                                 r['move']['frm']))
        macro('covMoveTo', '(%s ; %s)' % tuple(num(v, 1) for v in
                                               r['move']['to']))
    if r.get('add'):
        macro('covAddAt', '(%s ; %s)' % tuple(num(v, 1) for v in
                                              r['add']['at']))
        macro('covAddBand', num(float(r['add']['band']), 1)
              if r['add']['band'] != '2.4' else '2{,}4')


CONDITIONS = [  # (label, file patterns)
    ('Sans auto-pilote', ['off-v2', 'off-v3']),
    ('IA, liste de wpa\\_supplicant', ['on-v2']),
    ('IA, balayage toutes les \\SI{6}{s}', ['on-v3']),
    ('IA, carte calibrée', ['on-v4']),
    ('IA, carte + balayage ciblé (finale)', ['on-v5']),
    ('Sans auto-pilote (contrôle, après la finale)', ['off-v5']),
]


def offon_table():
    rows, summary = [], {}
    for label, pats in CONDITIONS:
        runs = []
        for pat in pats:
            runs += moving_runs(pat)
        if not runs:
            continue
        for s in ('sta1', 'sta2'):
            ms = [metrics(r['moving'][s]) for r in runs if s in r['moving']]
            if not ms:
                continue
            losses = [x['loss'] for x in ms]
            summary[(label, s)] = st.mean(losses)
            rows.append('%s & %s & %d & %s & %s & %s & %s\\\\' % (
                label if s == 'sta1' else '', s, len(ms),
                num(st.mean(losses), 1),
                '%s--%s' % (num(min(losses), 1), num(max(losses), 1)),
                num(st.mean(x['weak'] for x in ms), 0),
                num(st.mean(x['changes'] for x in ms), 1)))
        rows.append('\\addlinespace[2pt]')
    with open(os.path.join(OUT, 'offon_rows.tex'), 'w') as f:
        f.write('\n'.join(rows[:-1]) + '\n')
    pts = []
    for i, (l, pats) in enumerate(CONDITIONS):
        runs = []
        for pat in pats:
            runs += moving_runs(pat)
        for r in runs:
            for k, s in enumerate(('sta1', 'sta2')):
                if s in r['moving']:
                    pts.append((round(i + (k - 0.5) * 0.17, 2), k,
                                round(metrics(r['moving'][s])['loss'], 2)))
    write('offon_runs.dat', ['x', 'sta', 'loss'], pts)
    write('offon_bars.dat', ['cond', 'sta1', 'sta2'],
          [(i, round(summary.get((l, 'sta1'), 0), 2),
            round(summary.get((l, 'sta2'), 0), 2))
           for i, (l, _) in enumerate(CONDITIONS)])
    return summary


def sticky_table():
    rows = []
    for cond in ('off', 'on'):
        for p in sorted(glob.glob(os.path.join(DATA, 'sticky-%s-*.json'
                                               % cond))):
            d = json.load(open(p))
            for s, v in sorted(d['stations'].items()):
                last = v.get('last') or [None, None, None]
                rows.append((cond, s, v['forced_to'], v['loss_pct'],
                             v.get('first_dbm'), last[2]))
    agg = {}
    for cond, s, ap, loss, first, last in rows:
        agg.setdefault((s, cond), []).append((loss, first, last))
    out = []
    for s in ('sta6', 'sta5', 'sta10'):
        a, b = agg.get((s, 'off')), agg.get((s, 'on'))
        if not a or not b:
            continue
        ap = next(r[2] for r in rows if r[1] == s)
        f = lambda xs, i: num(st.mean(x[i] for x in xs if x[i] is not None),
                              0) if any(x[i] is not None for x in xs) \
            else '---'
        out.append('%s & %s & %s & %s & %s & %s & %s\\\\' % (
            s, ap, f(a, 1), num(st.mean(x[0] for x in a), 1), f(a, 2),
            num(st.mean(x[0] for x in b), 1), f(b, 2)))
        macro('sticky%sOff' % s.replace('sta', 'S').replace('10', 'ten')
              .replace('5', 'five').replace('6', 'six'),
              num(st.mean(x[0] for x in a), 1))
        macro('sticky%sOn' % s.replace('sta', 'S').replace('10', 'ten')
              .replace('5', 'five').replace('6', 'six'),
              num(st.mean(x[0] for x in b), 1))
    with open(os.path.join(OUT, 'sticky_rows.tex'), 'w') as f:
        f.write('\n'.join(out) + '\n')
    allo = [x[0] for k, v in agg.items() if k[1] == 'off' for x in v]
    alln = [x[0] for k, v in agg.items() if k[1] == 'on' for x in v]
    if allo and alln:
        macro('stickyOffMean', num(st.mean(allo), 1))
        macro('stickyOnMean', num(st.mean(alln), 1))
        macro('stickyRuns', len(glob.glob(os.path.join(DATA,
                                                       'sticky-on-*.json'))))


def perm_p(off, on):
    """One-sided permutation test: share of relabellings whose mean
    difference (off - on) is at least the observed one."""
    import itertools
    obs = st.mean(off) - st.mean(on)
    allv = off + on
    k = tot = 0
    for idx in itertools.combinations(range(len(allv)), len(on)):
        sel = set(idx)
        a = [allv[i] for i in sel]
        b = [allv[i] for i in range(len(allv)) if i not in sel]
        tot += 1
        k += st.mean(b) - st.mean(a) >= obs - 1e-9
    return k / tot, tot


def ai_test():
    """Final AI (on-v5) against every run without the auto-pilot."""
    def per_run(pats, key):
        out = []
        for pat in pats:
            for r in moving_runs(pat):
                out.append(st.mean(metrics(r['moving'][s])[key]
                                   for s in ('sta1', 'sta2')))
        return out
    offp, onp = ['off-v2', 'off-v3', 'off-v5'], ['on-v5']
    for key, name in (('loss', 'Loss'), ('weak', 'Weak')):
        off, on = per_run(offp, key), per_run(onp, key)
        if not off or not on:
            return
        p, tot = perm_p(off, on)
        macro('test%sOff' % name, num(st.mean(off), 1))
        macro('test%sOn' % name, num(st.mean(on), 1))
        macro('test%sOffMax' % name, num(max(off), 1))
        macro('test%sOnMax' % name, num(max(on), 1))
        macro('test%sOffMin' % name, num(min(off), 1))
        macro('test%sOnMin' % name, num(min(on), 1))
        macro('test%sP' % name, '$<0{,}001$' if p < 0.001
              else ('%.3f' % p).replace('.', '{,}'))
        macro('test%sGain' % name, num(100 * (1 - st.mean(on) / st.mean(off)), 0))
    macro('testRunsOff', len(off))
    macro('testRunsOn', len(on))
    macro('testPerms', tot)
    print('test loss/weak', per_run(offp, 'loss'), per_run(onp, 'loss'))


def load_test():
    """Moving stations under 16 Mbit/s of background load, off vs on."""
    off, on = moving_runs('off-load'), moving_runs('on-load')
    if not off or not on:
        return
    rows = []
    for s in ('sta1', 'sta2'):
        a = [metrics(r['moving'][s])['loss'] for r in off]
        b = [metrics(r['moving'][s])['loss'] for r in on]
        rows.append('%s & %s & %s & %s & %s\\\\' % (
            s, ' / '.join(num(x, 1) for x in a), num(st.mean(a), 1),
            ' / '.join(num(x, 1) for x in b), num(st.mean(b), 1)))
    per = lambda rs: [st.mean(metrics(r['moving'][s])['loss']
                              for s in ('sta1', 'sta2')) for r in rs]
    po, pn = per(off), per(on)
    p, _ = perm_p(po, pn)
    rows.append('\\midrule')
    rows.append('Moyenne & & %s & & %s\\\\' % (num(st.mean(po), 1),
                                                 num(st.mean(pn), 1)))
    with open(os.path.join(OUT, 'load_rows.tex'), 'w') as f:
        f.write('\n'.join(rows) + '\n')
    macro('loadOff', num(st.mean(po), 1))
    macro('loadOn', num(st.mean(pn), 1))
    macro('loadP', ('%.2f' % p).replace('.', '{,}'))
    gap = lambda rs: max(g['gap_s'] for r in rs for s in ('sta1', 'sta2')
                         for g in (r['moving'][s]['gap_list'] or [{'gap_s': 0}])
                         if g.get('after_s', 0) < 125)
    macro('loadGapOff', num(gap(off), 1))
    macro('loadGapOn', num(gap(on), 1))
    d = json.load(open(os.path.join(DATA, 'load-summary-20261204.json')))
    for k, name in (('final_ai_no_load', 'Calm'), ('final_ai_under_load', 'Load')):
        macro('joins%s' % name, d[k]['moves'])
        macro('joinsFail%s' % name, d[k]['failed_joins'])
        macro('joinsPct%s' % name,
              num(100.0 * d[k]['failed_joins'] / d[k]['moves'], 0))
    # same-signal loss, with and without load
    import loss_model as LM_
    def bins(pats):
        rs = []
        for pat in pats:
            for path in sorted(glob.glob(os.path.join(DATA, 'moving-%s-2*.json'
                                                      % pat))):
                rs += [r for r in LM_._samples(path) if not r[3]]
        return rs
    calm, load = bins(['off-v2', 'off-v3', 'off-v5', 'on-v5']), \
        bins(['off-load', 'on-load'])
    out = []
    for lo, hi in ((-70, -60), (-75, -70), (-80, -75)):
        cells = []
        for rs in (calm, load):
            sel = [r for r in rs if lo <= r[0] < hi]
            cells.append(num(100.0 * sum(r[2] for r in sel)
                             / sum(r[1] for r in sel), 1))
        out.append('\\SIrange{%d}{%d}{dBm} & %s & %s\\\\' % (lo, hi, *cells))
    with open(os.path.join(OUT, 'load_bins_rows.tex'), 'w') as f:
        f.write('\n'.join(out) + '\n')


def model_compare():
    d = json.load(open(os.path.join(DATA, 'model-compare-20261204.json')))
    shipped = LM.load()
    rows = ['%s & %s & %s\\\\' % (q, num(100 * LM.loss_prob(shipped, float(q)), 1),
                                    num(v['forest'], 1))
            for q, v in d['curve'].items() if q in ('-70', '-74', '-75', '-76',
                                                    '-78', '-80', '-86', '-90')]
    with open(os.path.join(OUT, 'model_rows.tex'), 'w') as f:
        f.write('\n'.join(rows) + '\n')
    macro('cmpRuns', d['held_out_runs'])
    macro('cmpForestBetter', d['forest_better_runs'])
    macro('cmpGain', num(d['mean_gain_pct'], 0))
    macro('cmpMinDbm', '%d' % round(d['min_dbm_seen']))
    macro('cmpBelow', d['seconds_below_82'])


def main():
    loss_figures()
    summary = offon_table()
    for (label, s), v in summary.items():
        pass
    sticky_table()
    ai_test()
    load_test()
    model_compare()
    if len(sys.argv) > 1:
        coverage(sys.argv[1])
    extra = os.path.join(OUT, 'extra_macros.tex')
    with open(os.path.join(OUT, 'macros.tex'), 'w') as f:
        f.write('% Generated by build_data.py from docs/rapport/data and '
                'src/ai/loss_model.json\n')
        f.write('\n'.join(MACROS) + '\n')
        if os.path.exists(extra):
            f.write('\\input{data/extra_macros}\n')
    print('\n'.join(MACROS))


if __name__ == '__main__':
    main()
