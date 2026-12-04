"""Calibration walk: probe sta7 over a 4 m grid (lifted over the 3 m walls
between points). At each point: fresh scan, then the signal of every AP it
hears (all SSIDs; per AP the strongest BSSID). Puts sta7 back. Writes
docs/rapport/data/calib-<time>.json (names, positions, dBm only)."""
import os, sys, time, json, datetime, signal
signal.signal(signal.SIGTERM, lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
R = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, R + '/src/top/libs'); sys.path.insert(0, R + '/src/wifi')
import custom_gui as g, intelligent_wifi as W
sim = g.connect(os.environ['SIM_ID'], os.environ['SIM_KEY'], timeout_s=120)
probe = 'sta7'
aps, _ = W.snapshot(sim)
by_prefix = W._ap_prefixes(sim, aps)
home = sim.get_position(station=probe)
xs = [8 + 4 * i for i in range(11)]; ys = [2 + 4 * j for j in range(6)]
if os.environ.get('CAL_TEST'): xs, ys = [12, 32], [18]
cli = 'wpa_cli -p /var/run/wpa_supplicant -i %s-wlan0 ' % probe
out = {'probe': probe, 'grid_m': 4, 'simulation': os.environ['SIM_ID'],
       'started': datetime.datetime.now().isoformat(timespec='seconds'),
       'aps': dict((a, aps[a]['pos']) for a in aps), 'points': []}
sim.take_control(station=probe)
try:
    for y in ys:
        for x in xs:
            cur = sim.get_position(station=probe)
            sim.set_position(station=probe, x=cur['x'], y=cur['y'], z=4.0)
            sim.set_position(station=probe, x=x, y=y, z=4.0)
            got = sim.set_position(station=probe, x=x, y=y, z=0.0)
            t0 = time.time()
            heard, why = {}, ''
            time.sleep(2.0)                       # let the link settle
            for attempt in range(2):              # two scan cycles, merged
                sim.run_commands(device=probe, commands=[cli + 'scan'])
                time.sleep(5.0)
                res = sim.run_commands(device=probe, commands=[
                    'iw dev %s-wlan0 scan dump | grep -E "^BSS|signal:|last seen: .* ago"' % probe])[0]
                bss = dbm = None
                for line in res.splitlines():
                    t = line.strip()
                    if line.startswith('BSS'):
                        bss, dbm = line[4:21].lower(), None
                    elif t.startswith('signal:'):
                        dbm = float(t.split()[1])
                    elif t.startswith('last seen:') and bss and dbm is not None:
                        age = float(t.split()[2])        # ms
                        ap = by_prefix.get(bss[:14])
                        if ap and age < 5500 and dbm > heard.get(ap, -200): heard[ap] = dbm
            if not heard: print('no scan at', x, y, why, flush=True)
            pt = {'x': x, 'y': y, 'at': [round(got['x'], 2), round(got['y'], 2)], 'heard': heard}
            pt['scan_s'] = round(time.time() - t0, 1)
            out['points'].append(pt); print(pt, flush=True)
finally:
    cur = sim.get_position(station=probe)
    sim.set_position(station=probe, x=cur['x'], y=cur['y'], z=4.0)
    sim.set_position(station=probe, x=home['x'], y=home['y'], z=4.0)
    sim.set_position(station=probe, x=home['x'], y=home['y'], z=home.get('z', 0.0))
    sim.release_control(station=probe)
out['finished'] = datetime.datetime.now().isoformat(timespec='seconds')
p = os.environ.get('CAL_TEST') or R + '/docs/rapport/data/calib-%s.json' % datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
json.dump(out, open(p, 'w'), indent=1); print('written', p)
