"""Same signal, with vs without load: observed loss per signal bin against
the loss model (fitted without load)."""
import os, sys, glob, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'src', 'ai'))
import loss_model as LM
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', '')
M = LM.load()
def rows(pats):
    out = []
    for p in pats:
        for f in sorted(glob.glob(D + 'moving-%s-2*.json' % p)):
            out += [r for r in LM._samples(f) if not r[3]]
    return out
groups = {'no load (off+on v5)': rows(['off-v2', 'off-v3', 'off-v5', 'on-v5']),
          'load (off+on)': rows(['off-load', 'on-load'])}
bins = [(-60, -40), (-70, -60), (-75, -70), (-80, -75), (-90, -80)]
print('%-20s' % 'signal bin', *['%-30s' % g for g in groups])
for lo, hi in bins:
    cells = []
    for g, rs in groups.items():
        sel = [r for r in rs if lo <= r[0] < hi]
        n = sum(r[1] for r in sel); k = sum(r[2] for r in sel)
        pred = sum(LM.loss_prob(M, r[0]) * r[1] for r in sel)
        cells.append('%5.1f %% (model %4.1f %%, %4d s)' % (100 * k / n, 100 * pred / n, len(sel)) if n else '-')
    print('%-20s' % ('%d..%d dBm' % (lo, hi)), *['%-30s' % c for c in cells])
