"""2 min of pings from the moving stations; gaps with their times; station log events.
Writes docs/rapport/data/moving-<cond>-<time>.json (names, numbers and times only)."""
import os, sys, time, json, datetime, re
R = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, R + '/src/top/libs'); import custom_gui as g
cond = sys.argv[1]
sim = g.connect(os.environ['SIM_ID'], os.environ['SIM_KEY'], timeout_s=60)
gw = {'sta1': '192.168.10.1', 'sta2': '192.168.20.1', 'sta3': '192.168.10.1'}
routines = {s: (sim.get_routine(station=s) or {}).get('state') for s in gw}
out = {'condition': cond, 'simulation': os.environ['SIM_ID'], 'code': 'signal roaming + keep-link fixes',
       'started': datetime.datetime.now().isoformat(timespec='seconds'), 'routines': routines, 'moving': {}}
tag = '%s-%d' % (cond, int(time.time()))
for s, ip in gw.items():
    sim.run_commands(device=s, commands=['(ping -n -D -i 0.2 -W 1 -c 600 %s > /tmp/wim-mv-%s-%s.txt 2>&1 &)' % (ip, s, tag)])
for s in gw:   # signal and BSSID once a second
    sim.run_commands(device=s, commands=["(for i in $(seq 126); do echo $(date +%%s.%%N) $(iw dev %s-wlan0 link | awk '/^Connected/{print $3} /signal/{print $2}'); sleep 1; done > /tmp/wim-sig-%s-%s.txt 2>&1 &)" % (s, s, tag)])
t0 = time.time(); time.sleep(133)
for s in gw:
    o = sim.run_commands(device=s, commands=['cat /tmp/wim-mv-%s-%s.txt' % (s, tag)])[0]
    rows = dict((int(q), float(ts)) for ts, q in re.findall(r'\[(\d+\.\d+)\][^\n]*icmp_seq=(\d+)', o))
    seqs = sorted(rows); gaps = []; prev = 0
    for q in seqs + [601]:
        if q - prev > 1:
            at = rows.get(prev, t0)
            gaps.append({'after_s': round(at - t0, 1), 'lost': q - prev - 1, 'gap_s': round((q - prev - 1) * 0.2, 1)})
        prev = q
    ev = sim.run_commands(device='ap1', commands=[
        "f=$(ls -t /tmp/wim-config-*/sta-%s.log | head -1); awk -v t=%d '$1+0>=t' $f | "
        "grep -oE 'CTRL-EVENT-(DISCONNECTED|CONNECTED)' | sort | uniq -c" % (s, int(t0))])[0]
    m = {'sent': 600, 'received': len(seqs), 'loss_pct': round(100 * (600 - len(seqs)) / 600, 1),
         'gaps': len(gaps), 'longest_gap_s': max([x['gap_s'] for x in gaps] or [0.0]),
         'gap_total_s': round(sum(x['gap_s'] for x in gaps), 1), 'gap_list': gaps,
         'log_events': dict((k, int(n)) for n, k in re.findall(r'(\d+)\s+(\S+)', ev))}
    sig = sim.run_commands(device=s, commands=['cat /tmp/wim-sig-%s-%s.txt' % (s, tag)])[0]
    m['signal'] = [[round(float(a) - t0, 1), b, float(c)] for a, b, c in re.findall(r'^(\d+\.\d+) (\S+) (-?\d+)', sig, re.M)]
    out['moving'][s] = m
    print(s, {k: v for k, v in m.items() if k != 'gap_list'}, flush=True)
    big = [x for x in gaps if x['lost'] >= 3]
    if big: print('   gaps of >= 3 pings:', big, flush=True)
    lost_at = [x['after_s'] for x in gaps]
    near = [x for x in m['signal'] if any(abs(x[0] - a) <= 1.5 for a in lost_at)]
    if near: print('   signal near losses: min %.0f, median %.0f dBm (n=%d); overall median %.0f' % (
        min(x[2] for x in near), sorted(x[2] for x in near)[len(near)//2], len(near), sorted(x[2] for x in m['signal'])[len(m['signal'])//2]), flush=True)
p = R + '/docs/rapport/data/moving-%s-%s.json' % (cond, datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
json.dump(out, open(p, 'w'), indent=1); print('written', p)
