"""Tools and add-ons that run inside the simulation (viewer: Tools tab).

Built-in tools (what the old experiment scripts did, on any topology):
  measure    one row per station: association, RSSI, ping, TCP throughput,
             position -> data/results/measurements-<time>.csv (the columns
             src/ai/main.py and src/ai/planner.py read)
  walls      signal of every connected station with the walls as they are
             and with every wall at 0 dB: what the walls cost
  roaming    walks a station from its AP towards another one and back,
             times each hand-off

Add-ons: your own scripts in src/top/addons/*.py (the folder is yours; Git
keeps only its .gitkeep). An add-on is a module with:

    NAME = 'Smart channels'                  # shown in the Tools tab
    DESCRIPTION = 'Moves busy APs to free channels.'
    EVERY_S = 10                             # optional: run again every 10 s
                                             # until stopped (an agent)
    def run(sim, log):                       # sim: the simulator API
        for ap in sim.devices()['aps']:      #      (contracts/simapi.py)
            log(ap, sim.get_measures(ap, ['channel']))

sim is the same object outside programs get from simapi.client.connect(),
so an add-on can later run as a separate program unchanged. "New add-on"
in the Tools tab writes this template.
"""
import csv
import importlib.util
import math
import os
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.dirname(HERE)
ADDONS_DIR = os.path.join(TOP, 'addons')
RESULTS_DIR = os.path.join(TOP, 'data', 'results')

COLUMNS = ('run_id', 'timestamp_utc', 'station', 'x', 'y', 'z', 'status',
           'ap', 'bssid', 'channel', 'reported_rssi_dbm', 'modeled_rssi_dbm',
           'requested_clients', 'traffic_clients', 'tcp_streams_per_client',
           'tcp_mbps', 'ping_avg_ms', 'ping_loss_pct', 'error')

TEMPLATE = '''"""{name}: an add-on for the Wi-Fi simulator (Tools tab).

sim is the simulator API (src/top/libs/contracts/simapi.py): devices(),
get_measures(), set_position(), set_channel(), set_band(), force_connect(),
ban_ip(), create_routine(), heatmap_load()... log() prints in the viewer.
"""
NAME = {name!r}
DESCRIPTION = 'What it does, in one line.'
EVERY_S = 0          # > 0: run again every EVERY_S seconds until stopped


def run(sim, log):
    for station in sim.devices()['stations']:
        m = sim.get_measures(station, ['rssi', 'association'])
        values = dict((x['kind'], x['values']) for x in m)
        log('%s: %s dBm on %s' % (station, values['rssi'].get('dbm'),
                                  values['association'].get('ap')))
'''


def _values(measures):
    return dict((m['kind'], m['values']) for m in measures)


def _modeled_rssi(sim, station, ap):
    """Log-distance + walls estimate (same model as the editor)."""
    try:                         # the package module: one walls state
        from .walls import active_walls, wall_loss
    except ImportError:
        from walls import active_walls, wall_loss
    try:
        a, b = sim.get_position(station), sim.get_position(ap)
        st = sim.get_stats(ap)
        rng = float(next((w.get('range') for w in st.get('wireless') or []
                          if w.get('range')), 0) or 0)
    except Exception:
        return None
    if not a or not b or rng <= 0:
        return None
    pa, pb = (a['x'], a['y'], a['z']), (b['x'], b['y'], b['z'])
    d = max(math.dist(pa, pb), 0.1)
    loss = wall_loss(active_walls(), pa, pb)[0]
    return round(-91.0 + 30.0 * math.log10(rng / d) - loss, 2)


# ================================================================ tools ===
def measure(sim, log, throughput=True):
    """One CSV row per station (association, RSSI, ping, TCP)."""
    stations = sim.devices().get('stations') or []
    run_id = time.strftime('%Y%m%d-%H%M%S')
    rows = []
    for st in stations:
        row = dict.fromkeys(COLUMNS, '')
        row.update(run_id=run_id, station=st,
                   timestamp_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                               time.gmtime()),
                   requested_clients=len(stations),
                   traffic_clients=len(stations), tcp_streams_per_client=1)
        try:
            kinds = ['association', 'rssi', 'position', 'ping']
            if throughput:
                kinds.append('throughput')
            v = _values(sim.get_measures(st, kinds, count=3))
            pos = v.get('position') or {}
            row.update(x=pos.get('x'), y=pos.get('y'), z=pos.get('z'))
            ap = (v.get('association') or {}).get('ap')
            row['status'] = 'ok' if ap else 'disconnected'
            row['ap'] = ap or ''
            row['bssid'] = (v.get('association') or {}).get('bssid', '')
            row['reported_rssi_dbm'] = (v.get('rssi') or {}).get('dbm', '')
            row['channel'] = ''
            if ap:
                ch = _values(sim.get_measures(ap, ['channel'])).get(
                    'channel') or {}
                row['channel'] = ch.get('channel', '')
                row['modeled_rssi_dbm'] = _modeled_rssi(sim, st, ap)
            if row['modeled_rssi_dbm'] in ('', None):
                row['modeled_rssi_dbm'] = row['reported_rssi_dbm']
            ping = v.get('ping') or {}
            row['ping_avg_ms'] = ping.get('avg_ms', '')
            sent = ping.get('sent') or 0
            row['ping_loss_pct'] = round(100.0 * (sent - (ping.get(
                'received') or 0)) / sent, 1) if sent else ''
            row['tcp_mbps'] = (v.get('throughput') or {}).get('tcp_mbps',
                                                              0 if not ap
                                                              else '')
        except Exception as e:
            row['status'], row['error'] = 'error', str(e)[:200]
        rows.append(row)
        log('%-8s %-12s %s dBm  ping %s ms  %s Mbit/s' % (
            st, row['ap'] or '(none)', row['reported_rssi_dbm'],
            row['ping_avg_ms'], row['tcp_mbps']))
    os.makedirs(RESULTS_DIR, exist_ok=True)
    path = os.path.join(RESULTS_DIR, 'measurements-%s.csv' % run_id)
    with open(path, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    log('Saved %d rows to %s (train with: python3 src/ai/main.py %s)'
        % (len(rows), path, os.path.relpath(path, os.path.dirname(TOP))))
    return path


def walls(sim, log, settle_s=1.5):
    """Signal per station with the walls, then with every wall at 0 dB."""
    try:                         # the package module: one walls state
        from .walls import active_walls, apply_walls
    except ImportError:
        from walls import active_walls, apply_walls
    import copy
    current = copy.deepcopy(active_walls())
    if not current:
        return log('This topology has no walls.')

    def snapshot():
        out = {}
        for st in sim.devices().get('stations') or []:
            v = _values(sim.get_measures(st, ['rssi', 'association']))
            out[st] = ((v.get('association') or {}).get('ap'),
                       (v.get('rssi') or {}).get('dbm'))
        return out
    with_walls = snapshot()
    try:
        free = copy.deepcopy(current)
        for w in free:
            w['loss'], w['material'] = 0.0, 'custom'
        apply_walls(free)
        sim.refresh_network()
        time.sleep(settle_s)
        without = snapshot()
    finally:
        apply_walls(current)
        sim.refresh_network()
    log('%-8s %-10s %10s %10s %8s' % ('station', 'AP', 'walls', 'no walls',
                                      'cost'))
    for st, (ap, rssi) in sorted(with_walls.items()):
        ap0, rssi0 = without.get(st, (None, None))
        cost = (round(rssi0 - rssi, 1) if isinstance(rssi, (int, float)) and
                isinstance(rssi0, (int, float)) else '')
        log('%-8s %-10s %10s %10s %8s' % (st, ap or '-', rssi, rssi0,
                                          '%s dB' % cost if cost != '' else
                                          '-'))
    return with_walls, without


def roaming(sim, log, station=None, target_ap=None, steps=20, dwell_s=0.5,
            laps=2):
    """Walk a station towards another AP and back; time each hand-off."""
    dev = sim.devices()
    station = station or (dev.get('stations') or [None])[0]
    if not station:
        return log('No station to walk.')
    start = sim.get_position(station)
    first = _values(sim.get_measures(station, ['association'])).get(
        'association') or {}
    home = first.get('ap')
    aps = [a for a in dev.get('aps') or [] if a != home]
    if not home or not aps:
        return log('%s needs an AP now and another AP to roam to.' % station)
    target_ap = target_ap if target_ap in aps else min(
        aps, key=lambda a: math.dist(*[(p['x'], p['y']) for p in (
            sim.get_position(home), sim.get_position(a))]))
    a, b = sim.get_position(home), sim.get_position(target_ap)
    sim.take_control(station)
    results = []
    try:
        for lap in range(laps):
            for src, dst, want in ((a, b, target_ap), (b, a, home)):
                t_cross, done = None, None
                for i in range(steps + 1):
                    f = i / float(steps)
                    sim.set_position(station, src['x'] + (dst['x'] - src['x'])
                                     * f, src['y'] + (dst['y'] - src['y']) * f,
                                     start['z'])
                    if f >= 0.5 and t_cross is None:
                        t_cross = time.time()
                    time.sleep(dwell_s)
                    now = (_values(sim.get_measures(
                        station, ['association'])).get('association') or
                        {}).get('ap')
                    if now == want and t_cross is not None:
                        done = time.time() - t_cross
                        break
                results.append(done)
                log('lap %d -> %s: %s' % (lap + 1, want,
                                          '%.2f s after the midpoint' % done
                                          if done is not None else
                                          'no hand-off'))
    finally:
        sim.set_position(station, start['x'], start['y'], start['z'])
        sim.release_control(station)
    ok = [r for r in results if r is not None]
    log('%d / %d hand-offs, mean %s' % (
        len(ok), len(results), '%.2f s' % (sum(ok) / len(ok)) if ok else '-'))
    return results


BUILTIN = {
    'measure': ('Measure all stations (CSV)', measure),
    'walls': ('What the walls cost (signal with / without)', walls),
    'roaming': ('Roaming benchmark (selected or first station)', roaming),
}


# =============================================================== add-ons ===
def addon_files(folder=ADDONS_DIR):
    try:
        return sorted(f for f in os.listdir(folder)
                      if f.endswith('.py') and not f.startswith('_'))
    except OSError:
        return []


def load_addon(path):
    name = 'wim_addon_' + os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not callable(getattr(mod, 'run', None)):
        raise ValueError('%s has no run(sim, log)' % os.path.basename(path))
    return mod


def list_tools(folder=ADDONS_DIR):
    """[(key, label, description)] for the viewer."""
    out = [(k, v[0], (v[1].__doc__ or '').strip().splitlines()[0])
           for k, v in BUILTIN.items()]
    for f in addon_files(folder):
        try:
            mod = load_addon(os.path.join(folder, f))
            out.append(('addon:' + f, getattr(mod, 'NAME', f[:-3]),
                        getattr(mod, 'DESCRIPTION', '')))
        except Exception as e:
            out.append(('addon:' + f, f[:-3] + ' (broken)', str(e)[:120]))
    return out


def new_addon(name, folder=ADDONS_DIR):
    """Write the template as addons/<name>.py (never overwrites)."""
    safe = ''.join(c if c.isalnum() else '_' for c in name.lower()).strip(
        '_') or 'my_addon'
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, safe + '.py')
    i = 2
    while os.path.exists(path):
        path = os.path.join(folder, '%s_%d.py' % (safe, i))
        i += 1
    with open(path, 'w') as fh:
        fh.write(TEMPLATE.format(name=name))
    return path


class Runner(object):
    """Runs tools / add-ons in threads; agents (EVERY_S > 0) repeat until
    stopped. log(key, text) receives every output line."""

    def __init__(self, sim, log, folder=ADDONS_DIR):
        self.sim, self.log, self.folder = sim, log, folder
        self.running = {}                 # key -> threading.Event (stop)

    def run(self, key, **args):
        if key in self.running:
            return self.log(key, 'already running (Stop it first)')
        stop = threading.Event()
        self.running[key] = stop
        t = threading.Thread(target=self._work, args=(key, stop, args),
                             name='tool-' + key, daemon=True)
        t.start()
        return t

    def stop(self, key=None):
        for k in ([key] if key else list(self.running)):
            ev = self.running.get(k)
            if ev is not None:
                ev.set()

    def _work(self, key, stop, args):
        say = lambda *a: self.log(key, ' '.join(str(x) for x in a))  # noqa
        try:
            if key.startswith('addon:'):
                mod = load_addon(os.path.join(self.folder, key[6:]))
                every = float(getattr(mod, 'EVERY_S', 0) or 0)
                while True:
                    mod.run(self.sim, say)
                    if every <= 0 or stop.wait(every):
                        break
            else:
                BUILTIN[key][1](self.sim, say, **args)
            say('done.')
        except Exception as e:
            say('failed: %s' % e)
            self.log(key, traceback.format_exc(limit=3))
        finally:
            self.running.pop(key, None)
