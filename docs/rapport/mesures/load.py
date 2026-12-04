"""Background load: parked stations send UDP to hwan iperf3 servers, all at
once. iperf3 runs in the background in each station (the API runs one
command at a time) and its result is read from a file at the end.
Usage: SIM_ID/SIM_KEY env, python3 load.py <seconds> <tag>."""
import os, sys, re, json, time, datetime
R = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, R + '/src/top/libs')
import custom_gui as g
FLOWS = [('sta4', 5202), ('sta8', 5203), ('sta6', 5204), ('sta5', 5205)]
RATE = '4M'
secs, tag = int(sys.argv[1]), sys.argv[2]
c = g.connect(os.environ['SIM_ID'], os.environ['SIM_KEY'], timeout_s=60)
for st, port in FLOWS:
    c.run_commands(device=st, commands=[
        '(iperf3 -c 192.0.2.2 -p %d -u -b %s -t %d > /tmp/wim-load-%s.txt 2>&1 &)'
        % (port, RATE, secs, st)])
print('started', time.strftime('%T'), flush=True)
time.sleep(secs + 6)
res = {}
for st, port in FLOWS:
    out = c.run_commands(device=st, commands=['tail -5 /tmp/wim-load-%s.txt' % st])[0]
    m = re.search(r'([\d.]+) Mbits/sec\s+([\d.]+) ms\s+(\d+)/(\d+) \(([\d.]+)%\)\s+receiver', out or '')
    res[st] = {'port': port, 'raw': (out or '').strip().splitlines()[-3:]}
    if m:
        res[st].update(mbps=float(m[1]), jitter_ms=float(m[2]), lost=int(m[3]), sent=int(m[4]), loss_pct=float(m[5]))
p = R + '/docs/rapport/data/load-%s-%s.json' % (tag, datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
json.dump({'about': 'background UDP load during a moving test: %s per flow to hwan, 4 flows at once' % RATE,
           'seconds': secs, 'flows': res}, open(p, 'w'), indent=1)
for st, v in res.items():
    print(st, v.get('mbps'), 'Mbit/s', v.get('loss_pct'), '% lost', v.get('jitter_ms'), 'ms jitter')
