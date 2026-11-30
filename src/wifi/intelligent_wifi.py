#!/usr/bin/env python3
"""Intelligent Wi-Fi: an add-on that steers a running simulation.

    python3 src/wifi/intelligent_wifi.py [SIM_ID] [KEY]
    python3 src/wifi/intelligent_wifi.py --id SIM_ID --key KEY

Without them it asks in the terminal (the key is not echoed); with a single
simulation running its id is found by itself. The simulation shows a
request in its 3D viewer: allow it, and a panel opens with this add-on's
buttons. Close the panel (or press Ctrl+C here) to disconnect.

What it does, from measurements and the topology, through the simulator
API only:
  Optimize connections   every station to the AP that serves it best:
                         estimated signal (log-distance model, calibrated
                         on the measured RSSI) minus a penalty for crowded
                         APs; a station moves only for a clear gain
                         (hysteresis), never out of range or to an SSID it
                         cannot join
  Balance load           the same with a stronger crowding penalty
  Reconnect lost         stations without a connection join the best AP
  Fix channels           APs whose ranges overlap get different channels
                         (1 / 6 / 11 on 2.4 GHz, separate ones on 5 GHz)
  Auto-pilot on / off    optimizes on its own every AUTO_S seconds
  Network report         each station: AP, signal, best AP, verdict

Stations with auto-connect off ("connect only when told") and stations
disconnected on purpose are left alone.
"""
import argparse
import getpass
import math
import os
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'top', 'libs'))

import custom_gui as gui  # noqa: E402  (the simulator library)

NAME = 'Intelligent Wi-Fi'
VERSION = '0.1 (prototype)'
AUTO_S = 15.0               # auto-pilot period
HYSTERESIS_DB = 6.0         # a move must gain at least this much
LOAD_DB = 3.0               # crowding penalty per extra client (dB)
BALANCE_LOAD_DB = 8.0       # the same for Balance load
CAPACITY = 3                # clients an AP takes before the penalty starts
PATH_LOSS_EXP = 3.0         # indoor log-distance exponent
CH24 = (1, 6, 11)
CH5 = (36, 40, 44, 48, 149, 153, 157, 161)


# ------------------------------------------------------------- snapshot ----
def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _pos(stats):
    p = stats.get('position') or {}
    if isinstance(p, dict):
        return [_num(p.get(k)) for k in ('x', 'y', 'z')]
    return [_num(v) for v in list(p)[:3]] + [0.0] * (3 - len(list(p)[:3]))


def snapshot(sim):
    """Every AP and station with what the optimizer needs."""
    devs = sim.devices()
    aps, stas = {}, {}
    for name in devs.get('aps') or []:
        s = sim.get_stats(device=name)
        w = (s.get('wireless') or [{}])[0]
        ssids = [r.get('ssid') for r in (s.get('x') or {}).get('ssids') or []
                 if r.get('ssid')] or ([w['ssid']] if w.get('ssid') else [])
        aps[name] = {'pos': _pos(s), 'range': _num(w.get('range'), 30.0),
                     'txpower': _num(w.get('txpower'), 14.0),
                     'channel': int(_num(w.get('channel'), 1)),
                     'ssids': ssids, 'clients': list(s.get('clients') or [])}
    for name in devs.get('stations') or []:
        s = sim.get_stats(device=name)
        w = (s.get('wireless') or [{}])[0]
        cred = (s.get('x') or {}).get('credentials') or {}
        try:
            auto = sim.get_autoconnect(station=name)
        except Exception:
            auto = not cred.get('manual')
        stas[name] = {'pos': _pos(s), 'ap': s.get('association'),
                      'rssi': w.get('rssi_dbm'), 'ssid': cred.get('ssid'),
                      'auto': auto, 'off': bool(s.get('forced_off'))}
    return aps, stas


def estimate(ap, sta_pos):
    """Estimated RSSI (dBm) of an AP at a position (log-distance)."""
    d = max(1.0, math.dist(ap['pos'], sta_pos))
    return ap['txpower'] + 5.0 - (40.05 + 10 * PATH_LOSS_EXP * math.log10(d))


def candidates(aps, sta, ssids_of_sta):
    """APs in range that serve an SSID the station can use."""
    out = []
    for name, ap in aps.items():
        if math.dist(ap['pos'], sta['pos']) > ap['range']:
            continue
        if ssids_of_sta and not set(ssids_of_sta) & set(ap['ssids']):
            continue
        out.append(name)
    return out


def sta_ssids(aps, sta):
    if sta.get('ssid'):
        return [sta['ssid']]
    if sta.get('ap') in aps:           # keep the network it is on
        return aps[sta['ap']]['ssids'][:1] or None
    return None


def plan(aps, stas, load_db=LOAD_DB):
    """[(station, from, to, ssid, gain dB, why)] greedy assignment: worst
    served first, best score = signal - crowding."""
    load = dict((a, len(ap['clients'])) for a, ap in aps.items())
    moves = []
    # calibration: measured minus estimated, per station on its AP
    order = sorted(stas, key=lambda s: _num(stas[s]['rssi'], -200))
    for name in order:
        sta = stas[name]
        if not sta['auto'] or sta['off']:
            continue
        ssids = sta_ssids(aps, sta)
        cands = candidates(aps, sta, ssids)
        if not cands:
            continue
        cur = sta['ap'] if sta['ap'] in aps else None
        offset = 0.0
        if cur and sta['rssi'] is not None:
            offset = _num(sta['rssi']) - estimate(aps[cur], sta['pos'])

        def score(a):
            extra = max(0, load[a] - (1 if a == cur else 0) + 1 - CAPACITY)
            return estimate(aps[a], sta['pos']) + offset - load_db * extra
        best = max(cands, key=score)
        if cur is None:
            why, gain = 'not connected', score(best)
        elif best == cur:
            continue
        else:
            gain = score(best) - score(cur)
            if cur not in cands:
                why = '%s out of range' % cur
            elif gain >= HYSTERESIS_DB:
                why = '+%.0f dB' % gain
            else:
                continue
        ssid = next((x for x in (ssids or aps[best]['ssids'])
                     if x in aps[best]['ssids']), None)
        moves.append((name, cur, best, ssid, gain, why))
        load[best] += 1
        if cur:
            load[cur] -= 1
    return moves


def apply_moves(sim, addon, moves):
    done = 0
    for name, cur, best, ssid, gain, why in moves:
        addon.log('%s: %s -> %s (%s)' % (name, cur or 'none', best, why))
        try:
            if sim.force_connect(station=name, ap=best, ssid=ssid):
                done += 1
            else:
                addon.log('%s did not join %s yet' % (name, best), 'warn')
        except Exception as e:
            addon.log('%s: %s' % (name, e), 'error')
    return done


# ------------------------------------------------------------ the add-on ----
def make_addon(sim_id, key):
    addon = gui.Addon(
        sim_id, key, NAME,
        'Keeps every station on the access point that serves it best: '
        'signal, load and channel planning, by hand or on auto-pilot.',
        version=VERSION, author='wifi-intelligent-mininet', icon='wifi',
        color='#2563eb')
    auto = {'thread': None, 'stop': threading.Event()}

    @addon.function('Optimize connections', icon='bolt', color='#2563eb',
                    description='Move stations to the AP that serves them '
                                'best (signal and load), only for a clear '
                                'gain.')
    def optimize(sim, addon):
        aps, stas = snapshot(sim)
        moves = plan(aps, stas)
        if not moves:
            return 'Already optimal: %d stations on their best AP.' % len(stas)
        return 'Moved %d of %d stations.' % (apply_moves(sim, addon, moves),
                                            len(moves))

    @addon.function('Balance load', icon='tree', color='#7c3aed',
                    description='Spread stations over the APs: crowded APs '
                                'count much worse.')
    def balance(sim, addon):
        aps, stas = snapshot(sim)
        moves = plan(aps, stas, load_db=BALANCE_LOAD_DB)
        before = dict((a, len(ap['clients'])) for a, ap in aps.items())
        n = apply_moves(sim, addon, moves)
        return 'Load before: %s. Moved %d stations.' % (
            ', '.join('%s %d' % kv for kv in sorted(before.items())), n)

    @addon.function('Reconnect lost stations', icon='wifi', color='#0d9488',
                    description='Stations without a connection join the '
                                'best AP in range.')
    def reconnect(sim, addon):
        aps, stas = snapshot(sim)
        lost = dict((n, s) for n, s in stas.items() if not s['ap'])
        moves = [m for m in plan(aps, lost) if m[1] is None]
        if not lost:
            return 'Every station is connected.'
        n = apply_moves(sim, addon, moves)
        left = len(lost) - n
        return 'Reconnected %d; %d still without an AP in range.' % (n, left)

    @addon.function('Fix channels', icon='settings', color='#d97706',
                    description='APs whose ranges overlap get different '
                                'channels (1/6/11 on 2.4 GHz).')
    def channels(sim, addon):
        aps, _ = snapshot(sim)
        changed = 0
        # most-overlapped first, each takes the channel least used nearby
        def near(a):
            return [b for b in aps if b != a and math.dist(
                aps[a]['pos'], aps[b]['pos']) < aps[a]['range'] +
                aps[b]['range']]
        new = {}
        for a in sorted(aps, key=lambda a: -len(near(a))):
            pool = CH5 if aps[a]['channel'] > 14 else CH24
            used = [new.get(b, aps[b]['channel']) for b in near(a)]
            ch = min(pool, key=lambda c: (used.count(c),
                                          c != aps[a]['channel']))
            new[a] = ch
            if ch != aps[a]['channel']:
                addon.log('%s: channel %d -> %d' % (a, aps[a]['channel'], ch))
                try:
                    sim.set_channel(ap=a, channel=ch)
                    changed += 1
                except Exception as e:
                    addon.log('%s: %s' % (a, e), 'error')
        return ('Changed %d AP channels.' % changed if changed else
                'Channels already do not overlap.')

    @addon.function('Auto-pilot on / off', icon='play', color='#16a34a',
                    description='Optimize on its own every %d s until '
                                'turned off.' % AUTO_S)
    def autopilot(sim, addon):
        t = auto['thread']
        if t is not None and t.is_alive():
            auto['stop'].set()
            return 'Auto-pilot off.'
        auto['stop'] = stop = threading.Event()

        def loop():
            own = addon.client()          # its own API connection
            try:
                while not stop.wait(AUTO_S) and not addon.stopped.is_set():
                    try:
                        aps, stas = snapshot(own)
                        moves = plan(aps, stas)
                        if moves:
                            addon.log('auto-pilot: %d move(s)' % len(moves))
                            apply_moves(own, addon, moves)
                    except Exception as e:
                        addon.log('auto-pilot: %s' % e, 'warn')
            finally:
                own.close()
        auto['thread'] = threading.Thread(target=loop, daemon=True)
        auto['thread'].start()
        return 'Auto-pilot on: every %d s.' % AUTO_S

    @addon.function('Network report', icon='eye', color='#475569',
                    description='Every station: AP, signal, best AP.')
    def report(sim, addon):
        aps, stas = snapshot(sim)
        best = dict((m[0], m[2]) for m in plan(aps, stas))
        for n in sorted(stas):
            s = stas[n]
            rssi = '%.0f dBm' % _num(s['rssi']) if s['rssi'] is not None \
                else '-'
            verdict = ('manual' if not s['auto'] else 'off' if s['off'] else
                       'move to %s' % best[n] if n in best else 'ok')
            addon.log('%-7s %-6s %-9s %s' % (n, s['ap'] or '-', rssi,
                                             verdict))
        bad = sum(1 for n in stas if n in best)
        return '%d stations, %d could do better.' % (len(stas), bad)

    addon.on_disconnect = lambda reason: auto['stop'].set()
    return addon


def ask_credentials(args):
    sim_id, key = args.id or args.sim_id, args.key or args.key_pos
    if not sim_id:
        sims = gui.list_simulations()
        if len(sims) == 1:
            sim_id = sims[0].get('id')
            print('Simulation found: %s (%s)' % (sim_id, sims[0].get('name')))
        else:
            for s in sims:
                print('  %s  %s' % (s.get('id'), s.get('name')))
            sim_id = input('Simulation id: ').strip()
    if not key:
        key = getpass.getpass('Simulation key (shown in the simulator): '
                              ).strip()
    return sim_id, key


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('sim_id', nargs='?')
    ap.add_argument('key_pos', nargs='?', metavar='key')
    ap.add_argument('--id')
    ap.add_argument('--key')
    args = ap.parse_args(argv)
    sim_id, key = ask_credentials(args)
    try:
        addon = make_addon(sim_id, key)
        addon.run()
    except (LookupError, gui.ApiError) as e:
        sys.exit('Cannot connect: %s' % e)


if __name__ == '__main__':
    main()
