#!/usr/bin/env python3
"""Simulator API demo (D1 task 9): drive a running simulation from outside.

    python3 tests/live_simapi_demo.py KEY            # the only running one
    python3 tests/live_simapi_demo.py KEY --id 1a2b3c4d

No root needed: start a simulation first (launcher, or sudo python3
src/top/main.py), then run this with the key its viewer shows. Every group
of contracts/simapi.py is called once; what the demo changes (a position,
a ban, a routine) is put back at the end; a clock that was off stays on
after set_clock (the API turns it on). Exit 1 if a call fails.

Not part of `python3 -m unittest discover -s tests` (no TestCase here).
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src', 'top', 'libs'))
import custom_gui as client  # noqa: E402  (list_simulations, connect, ApiError)

FAILED = []


def step(title, fn, *args, **kw):
    try:
        out = fn(*args, **kw)
    except Exception as e:                    # report and go on
        FAILED.append(title)
        print('FAIL  %-34s %s: %s' % (title, type(e).__name__, e), flush=True)
        return None
    text = json.dumps(out, default=str)
    print('ok    %-34s %s' % (title, text if len(text) < 140 else
                                 text[:137] + '...'), flush=True)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('key', help='access key shown in the viewer')
    ap.add_argument('--id', help='simulation id (default: the only one)')
    a = ap.parse_args(argv)
    sims = step('list_simulations', client.list_simulations)
    if not sims:
        sys.exit('no running simulation')
    sim_id = a.id or (sims[0]['id'] if len(sims) == 1 else None)
    if sim_id is None:
        sys.exit('several simulations run: give --id')
    sim = client.connect(sim_id, a.key, timeout_s=120)
    d = step('devices', sim.devices)
    sta, ap1 = d['stations'][0], d['aps'][0]
    host = (d['hosts'] or d['routers'] or [None])[0]
    step('get_stats(%s)' % sta, lambda: {
        k: v for k, v in sim.get_stats(device=sta).items()
        if k in ('kind', 'association', 'position')})
    step('get_measures(%s rssi, ping)' % sta, lambda: [
        (m['kind'], m.get('values') or m.get('error'))
        for m in sim.get_measures(device=sta, kinds=['rssi', 'ping'],
                                  count=2)])
    step('get_measures(%s clients)' % ap1, lambda: sim.get_measures(
        device=ap1, kinds=['clients'])[0]['values'])
    home = sim.get_position(station=sta)
    p = sim.get_position(station=ap1)
    step('set_position(%s near %s)' % (sta, ap1), sim.set_position,
         station=sta, x=p['x'] + 2, y=p['y'] + 2)
    step('refresh_network', sim.refresh_network)
    if host:
        ip = sim.get_stats(device=host)['interfaces']
        ip = next((v['ip'] for v in ip.values() if v.get('ip')), None)
        if ip:
            step('ban_ip(%s, %s)' % (ap1, ip), sim.ban_ip, device=ap1, ip=ip)
            step('get_ip_list(banned)', sim.get_ip_list, device=ap1,
                 which='banned')
            step('unban_ip', sim.unban_ip, device=ap1, ip=ip)
    step('run_commands(%s)' % sta, sim.run_commands, device=sta,
         commands=['ip -br addr'])
    # a loop around the station's own spot; walls may block a direction, so
    # try a few until the planner finds a wall-free routine
    made = None
    for dx, dy in ((6, 0), (-6, 0), (0, 6), (0, -6)):
        try:
            made = sim.create_routine(
                station=sta, play='loop', speed_mps=3.0,
                waypoints=[[home['x'], home['y']],
                           [home['x'] + dx, home['y'] + dy]])
            break
        except client.ApiError as e:
            last = e
    if made:
        print('ok    %-34s %s' % ('create_routine(%s loop)' % sta, made))
    else:
        FAILED.append('create_routine')
        print('FAIL  %-34s %s' % ('create_routine(%s loop)' % sta, last))
    time.sleep(2)
    step('get_routine', lambda: {k: v for k, v in (sim.get_routine(
        station=sta) or {}).items() if k in ('state', 'progress', 'planner')})
    step('stop_routine()', sim.stop_routine)
    clock = step('get_clock', sim.get_clock)
    step('set_clock(12:00)', sim.set_clock, time='12:00')
    step('heatmap_load', sim.heatmap_load, data={
        'name': 'demo', 'metric': 'rssi_dbm', 'vmin': -90, 'vmax': -40,
        'points': [{'x': p['x'], 'y': p['y'], 'value': -45},
                   {'x': p['x'] + 10, 'y': p['y'], 'value': -80}]})
    step('heatmap_list', sim.heatmap_list)
    step('heatmap_clear', sim.heatmap_clear, name='demo')
    step('auth_reload', sim.auth_reload)
    # put back what changed
    if clock and clock.get('enabled'):
        step('set_clock(back)', sim.set_clock, time=clock['time'])
    step('set_position(back)', sim.set_position, station=sta, x=home['x'],
         y=home['y'], z=home['z'])
    sim.close()
    print('ALL OK' if not FAILED else 'FAILED: ' + ', '.join(FAILED))
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
