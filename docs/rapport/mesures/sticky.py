"""Sticky-client test: parked stations forced onto a distant (in-range) AP,
then 60 s of pings at 0.2 s to their gateway; AP and signal every 2 s.
Usage: SIM_ID/SIM_KEY env, python3 sticky.py <cond>. Restores the stations
to their best AP at the end."""
import os, sys, time, json, threading, datetime, re
R = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, R + '/src/top/libs')
import custom_gui as g
CASES = [('sta6', 'ap1', 'ap6', '192.168.10.1'), ('sta5', 'ap4', 'ap5', '192.168.40.1'),
         ('sta10', 'ap7', 'ap4', '192.168.10.1')]
cond = sys.argv[1]
sim = g.connect(os.environ['SIM_ID'], os.environ['SIM_KEY'], timeout_s=120)
sys.path.insert(0, R + '/src/wifi')
import intelligent_wifi as W
aps, _ = W.snapshot(sim)
W._CHANNEL.update((a, v.get('channel')) for a, v in aps.items())
for st, far, _, _ in CASES:
    ok = False
    for _ in range(3):
        W.prepare_roam(sim, st, far)
        try:
            ok = sim.force_connect(station=st, ap=far)
        except Exception as e:
            print(st, e)
        if ok:
            break
    print(st, '->', far, ok, flush=True)
time.sleep(4)
res = {}
def ping(st, gw):
    c = g.connect(os.environ['SIM_ID'], os.environ['SIM_KEY'], timeout_s=120)
    out = c.run_commands(device=st, commands=['ping -c 200 -i 0.2 -W 1 %s | tail -2' % gw], timeout_s=55)[0]
    m = re.search(r'(\d+) packets transmitted, (\d+) received', out or '')
    if not m:
        res[st] = {'sent': 0, 'received': 0, 'loss_pct': None}; return
    res[st] = {'sent': int(m[1]), 'received': int(m[2]), 'loss_pct': round(100 * (1 - int(m[2]) / int(m[1])), 1)}
track = dict((st, []) for st, *_ in CASES)
stop = threading.Event()
def sampler():
    c = g.connect(os.environ['SIM_ID'], os.environ['SIM_KEY'], timeout_s=120)
    t0 = time.time()
    while not stop.is_set():
        for st, *_ in CASES:
            try:
                out = c.run_commands(device=st, commands=['iw dev %s-wlan0 link' % st])[0]
                b = re.search(r'Connected to (\S+)', out); d = g.link_signal(out)
                track[st].append([round(time.time() - t0, 1), b[1][-5:] if b else None, d])
            except Exception:
                pass
        stop.wait(2)
ths = [threading.Thread(target=ping, args=(st, gw)) for st, _, _, gw in CASES]
sp = threading.Thread(target=sampler); sp.start()
for t in ths: t.start()
for t in ths: t.join()
stop.set(); sp.join()
for st, far, home, _ in CASES:
    res.setdefault(st, {'sent': 0, 'received': 0, 'loss_pct': None})
    res[st].update(forced_to=far, track=track[st],
                   first_dbm=next((x[2] for x in track[st] if x[2] is not None), None),
                   last=track[st][-1] if track[st] else None)
    print(st, res[st]['loss_pct'], '% lost; first', res[st]['first_dbm'], 'last', res[st]['last'], flush=True)
    try: sim.force_connect(station=st, ap=home)
    except Exception as e: print('restore', st, e)
p = R + '/docs/rapport/data/sticky-%s-%s.json' % (cond, datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
json.dump({'condition': cond, 'simulation': os.environ['SIM_ID'], 'about': 'parked stations forced onto a distant in-range AP, then 200 pings at 0.2 s; track: [t, bssid tail, dBm] every 2 s', 'stations': res}, open(p, 'w'), indent=1)
print('written', p)
