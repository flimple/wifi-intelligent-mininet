"""Permutation test on per-run loss (sta1+sta2 mean per run): off vs on-v5."""
import os, json, glob, itertools, statistics as st, sys
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', '')
def runs(pats):
    out = []
    for p in pats:
        for f in sorted(glob.glob(D + 'moving-%s-2*.json' % p)):
            m = json.load(open(f))['moving']
            import compare as C
            out.append(st.mean(C.loss_pct(m[s]) for s in ('sta1', 'sta2')))
    return out
off = runs(sys.argv[1].split(',')); on = runs(sys.argv[2].split(','))
obs = st.mean(off) - st.mean(on)
allv = off + on; n = len(on); k = 0; tot = 0
for idx in itertools.combinations(range(len(allv)), n):
    a = [allv[i] for i in idx]; b = [allv[i] for i in range(len(allv)) if i not in idx]
    tot += 1; k += (st.mean(b) - st.mean(a)) >= obs - 1e-9
print('off', [round(x, 2) for x in off], 'mean', round(st.mean(off), 2), 'max', max(off))
print('on ', [round(x, 2) for x in on], 'mean', round(st.mean(on), 2), 'max', max(on))
print('diff', round(obs, 2), 'one-sided p =', round(k / tot, 4), '(%d/%d)' % (k, tot))
