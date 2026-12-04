"""Off vs on: per station, mean over runs of loss %, seconds below -75 dBm, AP changes."""
import os, json, glob, sys, statistics as st
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', '')
def runs(cond): return [json.load(open(p)) for p in sorted(glob.glob(R + 'moving-%s-2*.json' % cond))]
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
    return loss_pct(m), 100.0 * weak / max(1, len(sig)), changes, m['longest_gap_s']
out = {}
for cond in sys.argv[1:]:
    rs = runs(cond)
    for s in ('sta1', 'sta2'):
        ms = [metrics(r['moving'][s]) for r in rs if s in r['moving']]
        out[(cond, s)] = ms
        if ms:
            print('%-7s %s  runs %d | loss %% %s (mean %.1f) | time < -75 dBm %% mean %.0f | AP changes mean %.1f | longest gap max %.1f s' % (
                cond, s, len(ms), [round(x[0], 1) for x in ms], st.mean(x[0] for x in ms),
                st.mean(x[1] for x in ms), st.mean(x[2] for x in ms), max(x[3] for x in ms)))
