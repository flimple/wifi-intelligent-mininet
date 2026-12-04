#!/usr/bin/env python3
"""Measure the quality of service of a RUNNING simulation (real numbers).

    python3 docs/rapport/qos_measure.py [--id SIM_ID] [--rounds 3]
            [--target hwan] [--seconds 5] [--pings 20]
            [--out docs/rapport/data]
    python3 docs/rapport/qos_measure.py --summary docs/rapport/data/qos-....json

The first form connects to the simulator API (the key is asked for, never
taken from the command line, so it stays out of shell history and logs),
and for every Wi-Fi station, round after round, reads through get_measures:

    association, rssi, bitrate, retries    (radio, from the station)
    ping + packet_loss  (--pings ICMP echoes to --target, 0.2 s apart)
    throughput          (TCP iperf3, --seconds, station -> --target)
    jitter              (UDP iperf3, --seconds, station -> --target)

and for every AP: clients, channel, airtime, noise. Every value is what the
simulator measured; nothing is estimated or filled in. A failed measure is
kept with its error text. The JSON written to --out holds device names, IP
addresses and numbers only (no keys, passphrases or credentials).

--target: where traffic goes. Default hwan (the Internet host): the path
crosses the AP, the switch, the router, its firewall and the NAT, as user
traffic does. The router's own addresses are closed to TCP/UDP by the
office firewall, so they make a poor target.

Measures are taken one at a time (the simulator serves API calls in order),
so a throughput figure is what one station gets while the others are idle.
Stop routines and the Intelligent Wi-Fi auto-pilot during a run, or note
that they were on: stations moving between rounds change the radio values.

--summary prints Markdown tables (per station, per SSID, per AP) from a
saved file: median over the rounds, and min to max.
"""
import argparse
import datetime
import getpass
import json
import os
import statistics
import subprocess
import sys
import time

ROOT = os.path.normpath(os.path.join(os.path.dirname(
    os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'src', 'top', 'libs'))

STA_RADIO = ['association', 'rssi', 'bitrate', 'retries']
AP_KINDS = ['clients', 'channel', 'airtime', 'noise']


def _connect(sim_id):
    import custom_gui as gui
    if not sim_id:
        sims = gui.list_simulations()
        if len(sims) == 1:
            sim_id = sims[0].get('id')
        else:
            for s in sims:
                print('  %s  %s' % (s.get('id'), s.get('name')))
            sim_id = input('Simulation id: ').strip()
    key = getpass.getpass('Simulation key (shown in the simulator): ').strip()
    return gui.connect(sim_id, key, timeout_s=120.0)


def _measure(sim, device, kinds, **kw):
    t0 = time.time()
    try:
        out = sim.get_measures(device=device, kinds=kinds, **kw)
    except Exception as e:                  # the whole call failed
        out = [{'device': device, 'kind': k, 'values': None,
                'error': str(e)} for k in kinds]
    for m in out:
        m['call_s'] = round(time.time() - t0, 3)
    return out


def _ssid_of(sim, station):
    """Only the SSID name of the station's credentials (never the rest)."""
    try:
        s = sim.get_stats(device=station)
    except Exception:
        return None
    return ((s.get('x') or {}).get('credentials') or {}).get('ssid')


def run(args):
    sim = _connect(args.id)
    info = sim.call('info')
    devs = sim.devices()
    stations = sorted(devs.get('stations') or [],
                      key=lambda n: (len(n), n))
    aps = sorted(devs.get('aps') or [], key=lambda n: (len(n), n))
    try:
        commit = subprocess.run(['git', '-C', ROOT, 'rev-parse', '--short',
                                 'HEAD'], capture_output=True, text=True,
                                timeout=5).stdout.strip()
    except Exception:
        commit = ''
    doc = {'meta': {'started': datetime.datetime.now().isoformat(
                        timespec='seconds'),
                    'simulation': {'name': info.get('name'),
                                   'topology': os.path.basename(
                                       info.get('topology') or '')},
                    'git_commit': commit, 'rounds': args.rounds,
                    'target': args.target, 'iperf_seconds': args.seconds,
                    'pings': args.pings,
                    'note': args.note or ''},
           'ssid': dict((s, _ssid_of(sim, s)) for s in stations),
           'measures': []}
    total = args.rounds * (len(stations) + len(aps))
    done = 0
    for r in range(1, args.rounds + 1):
        for ap in aps:
            for m in _measure(sim, ap, AP_KINDS):
                m['round'] = r
                doc['measures'].append(m)
            done += 1
        for st in stations:
            batch = _measure(sim, st, STA_RADIO)
            batch += _measure(sim, st, ['ping', 'packet_loss'],
                              target=args.target, count=args.pings)
            batch += _measure(sim, st, ['throughput'], target=args.target,
                              count=args.seconds)
            batch += _measure(sim, st, ['jitter'], target=args.target,
                              count=args.seconds)
            for m in batch:
                m['round'] = r
            doc['measures'] += batch
            done += 1
            bad = [m['kind'] for m in batch if m.get('error')]
            print('[%3d%%] round %d %-6s %s' % (
                100 * done // total, r, st,
                'ok' if not bad else 'errors: ' + ', '.join(bad)),
                flush=True)
    doc['meta']['finished'] = datetime.datetime.now().isoformat(
        timespec='seconds')
    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, 'qos-%s.json' % datetime.datetime.now()
                        .strftime('%Y%m%d-%H%M%S'))
    with open(path, 'w') as f:
        json.dump(doc, f, indent=1, sort_keys=True)
    print('written: %s' % path)
    summary(path)


# ------------------------------------------------------------ summary ----
def _vals(doc, device, kind, field):
    out = []
    for m in doc['measures']:
        if m.get('device') == device and m.get('kind') == kind and \
                isinstance(m.get('values'), dict):
            v = m['values'].get(field)
            if isinstance(v, (int, float)):
                out.append(float(v))
    return out


def _cell(vals, fmt='%.1f'):
    if not vals:
        return 'n/a'
    med = statistics.median(vals)
    if len(vals) == 1 or min(vals) == max(vals):
        return fmt % med
    return (fmt + ' (' + fmt + ' to ' + fmt + ')') % (med, min(vals),
                                                      max(vals))


def _errors(doc, device):
    return sorted(set('%s: %s' % (m['kind'], m['error'][:60])
                      for m in doc['measures']
                      if m.get('device') == device and m.get('error')))


def _assoc(doc, device):
    seen = []
    for m in doc['measures']:
        if m.get('device') == device and m.get('kind') == 'association' \
                and isinstance(m.get('values'), dict):
            seen.append(m['values'].get('ap') or 'none')
    return '/'.join(sorted(set(seen), key=seen.index)) or 'n/a'


def summary(path):
    with open(path) as f:
        doc = json.load(f)
    meta = doc['meta']
    print('\n## QoS measured %s -> %s (%s, commit %s)\n' % (
        meta.get('started'), meta.get('finished'),
        meta['simulation'].get('topology'), meta.get('git_commit')))
    print('Target %s, %d rounds, %d pings, %d s iperf3 per test. Values: '
          'median (min to max) over the rounds.%s\n' % (
              meta['target'], meta['rounds'], meta['pings'],
              meta['iperf_seconds'],
              (' Note: ' + meta['note']) if meta.get('note') else ''))
    stas = sorted(doc['ssid'], key=lambda n: (len(n), n))
    print('| Station | SSID | AP | RSSI dBm | PHY rate Mb/s | RTT avg ms '
          '| Loss % | TCP Mb/s | UDP jitter ms | TX retries |')
    print('|---|---|---|---|---|---|---|---|---|---|')
    for s in stas:
        print('| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            s, doc['ssid'].get(s) or '?', _assoc(doc, s),
            _cell(_vals(doc, s, 'rssi', 'dbm')),
            _cell(_vals(doc, s, 'bitrate', 'tx_mbps')),
            _cell(_vals(doc, s, 'ping', 'avg_ms'), '%.2f'),
            _cell(_vals(doc, s, 'packet_loss', 'pct')),
            _cell(_vals(doc, s, 'throughput', 'tcp_mbps')),
            _cell(_vals(doc, s, 'jitter', 'ms'), '%.3f'),
            _cell(_vals(doc, s, 'retries', 'tx_retries'), '%.0f')))
    print('\n| SSID | Stations | RTT avg ms | Loss % | TCP Mb/s | '
          'UDP jitter ms |')
    print('|---|---|---|---|---|---|')
    for ssid in sorted(set(v for v in doc['ssid'].values() if v)):
        group = [s for s in stas if doc['ssid'].get(s) == ssid]

        def pool(kind, field):
            return [v for s in group for v in _vals(doc, s, kind, field)]
        print('| %s | %d | %s | %s | %s | %s |' % (
            ssid, len(group), _cell(pool('ping', 'avg_ms'), '%.2f'),
            _cell(pool('packet_loss', 'pct')),
            _cell(pool('throughput', 'tcp_mbps')),
            _cell(pool('jitter', 'ms'), '%.3f')))
    aps = sorted(set(m['device'] for m in doc['measures']
                     if m.get('kind') == 'airtime'), key=lambda n: (len(n), n))
    print('\n| AP | Channel | Clients | Airtime busy % | Noise dBm |')
    print('|---|---|---|---|---|')
    for a in aps:
        print('| %s | %s | %s | %s | %s |' % (
            a, _cell(_vals(doc, a, 'channel', 'channel'), '%.0f'),
            _cell(_vals(doc, a, 'clients', 'count'), '%.0f'),
            _cell(_vals(doc, a, 'airtime', 'busy_pct')),
            _cell(_vals(doc, a, 'noise', 'dbm'))))
    errs = [(d, _errors(doc, d)) for d in stas + aps]
    errs = [(d, e) for d, e in errs if e]
    if errs:
        print('\nFailed measures (kept as failures, not filled in):\n')
        for d, e in errs:
            for line in e:
                print('- %s %s' % (d, line))


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--id', help='simulation id (asked when several run)')
    p.add_argument('--rounds', type=int, default=3)
    p.add_argument('--target', default='hwan',
                   help='device name or IP the traffic goes to')
    p.add_argument('--seconds', type=int, default=5,
                   help='iperf3 seconds per test (1-30)')
    p.add_argument('--pings', type=int, default=20, help='1-30')
    p.add_argument('--note', help='free text kept in the file (e.g. '
                   '"auto-pilot off, no routines")')
    p.add_argument('--out', default=os.path.join(ROOT, 'docs', 'rapport',
                                                 'data'))
    p.add_argument('--summary', metavar='FILE',
                   help='print the tables of a saved file and exit')
    args = p.parse_args()
    if args.summary:
        summary(args.summary)
    else:
        run(args)


if __name__ == '__main__':
    main()
