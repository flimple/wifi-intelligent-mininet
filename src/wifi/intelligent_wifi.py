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
  Optimize connections   loss-aware AI (default, src/ai/loss_model.json):
                         from each station's own scan (measured signal of
                         every AP it hears) and a loss model fitted on
                         measured runs (pings lost vs signal, cost of an
                         AP change), it predicts the pings the station
                         would lose on each AP over the next 6 s (moving:
                         signal trends) or 60 s (parked), and moves it
                         only when that saves at least 1 ping and 25 % of
                         its losses; parked, only for 10 dB more. Stations
                         with a strong signal are not touched.
                         Without the loss model (and for Balance load):
                         throughput handoff: for every station, two random-forest
                         models (src/ai) predict, on each AP it can join,
                         the throughput it would get (Mbit/s) and the risk
                         of poor service (< 10 Mbit/s), now and a few
                         seconds ahead on its routine. The station goes to
                         the AP with the best predicted throughput per
                         client, or with more signal headroom when the
                         throughputs are equal; at once when its current AP
                         is about to give poor service. It moves only for a
                         clear gain (hysteresis), never out of range or to
                         an SSID it cannot join; if the join fails, the
                         next best AP is tried. Without models, or if the
                         AI fails: the rule below (estimated signal minus
                         crowding penalty).
  Balance load           the same with a stronger crowding penalty
  Reconnect lost         stations without a connection join the best AP
  Fix channels           APs whose ranges overlap get different channels
                         (1 / 6 / 11 on 2.4 GHz, separate ones on 5 GHz)
  Auto-pilot on / off    optimizes on its own every AUTO_S seconds
  Network report         each station: AP, signal, predicted Mbit/s and
                         risk, verdict
  AI model               status; retrains the handoff model on the
                         simulation's topology

The models are src/top/data/ai/model_handoff.json (risk) and
model_throughput.json next to it (--model PATH sets the first; the second
sits in the same folder). Missing ones are trained in the background on the
running topology (rows per point and per AP,
planner.dataset_offline(per_ap=True)); the rule is used meanwhile. --no-ai
keeps the rule only.

Stations with auto-connect off ("connect only when told") and stations
disconnected on purpose are left alone.
"""
import argparse
import getpass
import math
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'top', 'libs'))
sys.path.insert(0, os.path.join(HERE, '..', 'ai'))

import custom_gui as gui  # noqa: E402  (the simulator library)

try:                        # measured loss model (src/ai/loss_model.json)
    import loss_model as LM  # noqa: E402
    LOSS = LM.load()
    LOSS_ERROR = None
except Exception as _e:     # pragma: no cover - not fitted yet
    LM = LOSS = None
    LOSS_ERROR = _e

try:                        # calibrated radio map (src/ai/coverage_model.json)
    import json as _json
    with open(os.path.join(HERE, '..', 'ai', 'coverage_model.json')) as _f:
        COVERAGE = _json.load(_f)
except Exception:           # pragma: no cover - no calibration walk yet
    COVERAGE = None

try:                        # the AI (src/ai); the rule works without it
    import planner as P  # noqa: E402
    from forest import RandomForest  # noqa: E402
    AI_ERROR = None
except Exception as _e:     # pragma: no cover - missing / broken AI files
    P = RandomForest = None
    AI_ERROR = _e

NAME = 'Intelligent Wi-Fi'
VERSION = '0.3 (AI throughput handoff, rule fallback)'
AUTO_S = 15.0               # auto-pilot period
HYSTERESIS_DB = 6.0         # a move must gain at least this much
LOAD_DB = 3.0               # crowding penalty per extra client (dB)
BALANCE_LOAD_DB = 8.0       # the same for Balance load
CAPACITY = 3                # clients an AP takes before the penalty starts
BACKOFF_S = (15.0, 60.0)    # a station whose joins all failed waits this
                            # long (doubling up to the max) before a retry
SETTLE_S = 10.0             # no new move for a station moved this recently
DOWN_GRACE_S = 6.0          # a disconnected station with auto-connect on is
                            # left to wpa_supplicant for this long first
JOINING = ('AUTHENTICATING', 'ASSOCIATING', 'ASSOCIATED', '4WAY_HANDSHAKE',
           'GROUP_HANDSHAKE')   # wpa_state of a join in progress
TARGET_EDGE = 0.80          # move only to an AP within this share of its
                            # range (simulator: RANGE_EARLY 0.85 roams away)
PATH_LOSS_EXP = 3.0         # indoor log-distance exponent
# AI handoff
GAIN_RATIO = 0.20           # move for >= 20 % more predicted throughput ...
GAIN_MIN_MBPS = 3.0         # ... and at least this many Mbit/s more
SAME_MBPS = 1.0             # throughputs this close count as equal: then
                            # signal headroom decides (HYSTERESIS_DB)
RISK_SWITCH = 0.5           # current AP this risky: move at once ...
RISK_MARGIN = 0.15          # ... to an AP at least this much less risky
BALANCE_CAPACITY = 1        # Balance load: per-client share from 1 client
LOOKAHEAD_S = 6.0           # predict this far ahead on a running routine
NOW_WEIGHT = 0.5            # score = w * now + (1 - w) * ahead
CALIBRATION_MAX_DB = 10.0   # measured - modeled RSSI offset, clipped
TRAIN_STEP_M = 2.0          # grid of the background training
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
                      'auto': auto, 'off': bool(s.get('forced_off')),
                      'state': s.get('wpa_state')}
    return aps, stas


def estimate(ap, sta_pos):
    """Estimated RSSI (dBm) of an AP at a position (log-distance)."""
    d = max(1.0, math.dist(ap['pos'], sta_pos))
    return ap['txpower'] + 5.0 - (40.05 + 10 * PATH_LOSS_EXP * math.log10(d))


def candidates(aps, sta, ssids_of_sta):
    """APs in range that serve an SSID the station can use. An AP other
    than the station's own counts only within TARGET_EDGE of its range:
    the simulator roams a station away past 85 % of its AP's range, so
    the auto-pilot sending it to an AP at 90 % made the two bounce it
    back and forth (sta1 ap3 <-> ap5, 17.8 % ping loss)."""
    out = []
    for name, ap in aps.items():
        edge = 1.0 if name == sta.get('ap') else TARGET_EDGE
        if math.dist(ap['pos'], sta['pos']) > ap['range'] * edge:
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


def hold(moves, stas, asked=False, now=None):
    """The moves to make now, and {station: reason} for those held back.

    Without this the auto-pilot fought wpa_supplicant: a station logging in
    by itself (EAP takes seconds) showed as "not connected", got sent to
    another AP, which aborted the login, and so on every period. Held back:
    a join in progress (always); with asked=False (auto-pilot) also a
    station moved less than SETTLE_S ago, and a disconnected station with
    auto-connect on during its first DOWN_GRACE_S (wpa_supplicant may
    still join it)."""
    now = time.monotonic() if now is None else now
    for name, st in stas.items():        # how long each has been down
        if st.get('ap') or st.get('off'):
            _DOWN_SINCE.pop(name, None)
        else:
            _DOWN_SINCE.setdefault(name, now)
    keep, held = [], {}
    for m in moves:
        name = m[0]
        st = stas.get(name) or {}
        if st.get('state') in JOINING:
            held[name] = 'logging in (%s)' % st['state'].lower()
        elif not asked and now - _MOVED.get(name, -1e9) < SETTLE_S:
            held[name] = 'moved %.0f s ago' % (now - _MOVED[name])
        elif not asked and st.get('ap') and len(m) > 2 and \
                _LEFT.get(name, (None, -1e9))[0] == m[2] and \
                now - _LEFT[name][1] < PINGPONG_S:
            held[name] = 'not back to %s (left %.0f s ago)' % (
                m[2], now - _LEFT[name][1])
        elif not asked and not st.get('ap') and st.get('auto', True) and \
                now - _DOWN_SINCE.get(name, now) < DOWN_GRACE_S:
            held[name] = 'down %.0f s, wpa_supplicant first' % (
                now - _DOWN_SINCE.get(name, now))
        else:
            keep.append(m)
    return keep, held


def _held_text(held):
    return '; '.join('%s %s' % kv for kv in sorted(held.items()))


_MOVED = {}         # station -> monotonic time of its last move attempt
_LEFT = {}          # station -> (AP it was moved away from, monotonic time)
# a connected station is not sent back to the AP it left this recently
# (auto-pilot): the AI bounced stations ap3 <-> ap1 every ~30 s
PINGPONG_S = 60.0
_DOWN_SINCE = {}    # station -> monotonic time it was first seen without AP


def apply_moves(sim, addon, moves):
    """Hand each station off. A move is (station, from, to, ssid, gain,
    why[, alternates]): when the join fails, the alternates [(ap, ssid)]
    are tried in order, so the station keeps connectivity."""
    done = 0
    now = time.monotonic()
    for m in moves:
        name, cur, best, ssid, gain, why = m[:6]
        wait = _BACKOFF.get(name)
        if wait and now < wait[0]:
            continue                       # failed recently: no retry storm
        tries = [(best, ssid)] + list(m[6] if len(m) > 6 else [])
        addon.log('%s: %s -> %s (%s)' % (name, cur or 'none', best, why))
        _MOVED[name] = time.monotonic()
        if cur and cur != best:
            _LEFT[name] = (cur, _MOVED[name])
        joined = False
        for i, (ap, sd) in enumerate(tries):
            if ap == cur:
                joined = True
                break                      # staying is fine
            try:
                prepare_roam(sim, name, ap)
                if sim.force_connect(station=name, ap=ap, ssid=sd):
                    done += 1
                    joined = True
                    if i:
                        addon.log('%s joined %s instead' % (name, ap))
                    break
                addon.log('%s did not join %s yet' % (name, ap), 'warn')
            except Exception as e:
                addon.log('%s: %s' % (name, e), 'error')
        if joined:
            _BACKOFF.pop(name, None)
        else:
            step = min(BACKOFF_S[1], (wait[1] * 2) if wait else BACKOFF_S[0])
            _BACKOFF[name] = (time.monotonic() + step, step)
            addon.log('%s: next try in %.0f s' % (name, step), 'warn')
    return done


_BACKOFF = {}       # station -> (monotonic time of the next try, last wait)
_CHANNEL = {}       # ap -> channel, from the last snapshot


def channel_mhz(ch):
    ch = int(ch)
    return 5000 + 5 * ch if ch > 14 else (2484 if ch == 14 else
                                          2407 + 5 * ch)


def prepare_roam(sim, name, ap):
    """Let the station hear the target AP before roaming to it: a scan
    of that one channel (measured: no ping lost at one every 6 s, where a
    full scan every 6 s lost 43 %). wpa_supplicant only roams to a BSS
    in its scan results."""
    ch = _CHANNEL.get(ap)
    if not ch:
        return
    try:
        sim.run_commands(device=name, commands=[
            'wpa_cli -p /var/run/wpa_supplicant -i %s-wlan0 scan freq=%d'
            % (name, channel_mhz(ch))])
        time.sleep(0.6)
    except Exception:
        pass


def ssid_for(aps, ap, ssids):
    return next((x for x in (ssids or aps[ap]['ssids'])
                 if x in aps[ap]['ssids']), None)


# ------------------------------------------------------------- the AI ----
class Brain(object):
    """The two handoff models and the radio environment of the topology:
    `tput` predicts the throughput (Mbit/s) a station would get on an AP,
    `risk` the probability of poor service there.

    Thread-safe for the add-on: decisions only read it; training runs in a
    background thread and swaps the models in when it is done."""

    def __init__(self, model_path=None, enabled=True):
        self.enabled = enabled and P is not None
        self.model_path = model_path or (
            os.path.join(P.AI_DIR, 'model_handoff.json') if P else None)
        self.tput_path = os.path.join(os.path.dirname(self.model_path),
                                      'model_throughput.json') \
            if self.model_path else None
        self.model = None                  # risk (classification)
        self.tput = None                   # throughput (regression)
        self.env = {'noise': -91.0, 'exp': 3.0, 'walls': []}
        self.topo_aps = {}
        self.nd = None
        self.prepared = False
        self.training = None
        self.status = ('rule only (--no-ai)' if not enabled else
                       'rule only (AI unavailable: %s)' % AI_ERROR
                       if P is None else 'rule (models not loaded yet)')

    @property
    def ready(self):
        return self.enabled and self.model is not None and \
            self.tput is not None

    def _load(self, path, task, log):
        if not path or not os.path.isfile(path):
            return None
        try:
            m = RandomForest.load(path)
        except Exception as e:
            log('AI: cannot load %s (%s)' % (path, e), 'warn')
            return None
        if getattr(m, 'task', 'classification') != task:
            log('AI: %s is not a %s model' % (path, task), 'warn')
            return None
        return m

    def prepare(self, sim, log):
        """Once: read the topology of the simulation, load the models, or
        train them in the background."""
        if self.prepared or not self.enabled:
            return
        self.prepared = True
        path = (getattr(sim, 'info', None) or {}).get('topology')
        try:
            if path:
                self.nd = P.load_topology(path)
                self.env = P.radio_env(self.nd)
                self.topo_aps = dict((a['name'], a)
                                     for a in P.aps_of(self.nd))
        except Exception as e:
            log('AI: cannot read the topology %s (%s); no walls' % (path, e),
                'warn')
        risk = self._load(self.model_path, 'classification', log)
        tput = self._load(self.tput_path, 'regression', log)
        if risk is not None and tput is not None:
            self.model, self.tput = risk, tput
            self.status = 'AI (%s, %s)' % (os.path.basename(self.model_path),
                                           os.path.basename(self.tput_path))
            log('AI: models loaded (%s)' % os.path.dirname(self.model_path))
            return
        self.train(log)

    def train(self, log):
        if self.nd is None:
            self.status = 'rule (no topology to train on)'
            log('AI: no models and no topology: rule only', 'warn')
            return False
        if self.training is not None and self.training.is_alive():
            return False
        self.status = 'rule (training the AI models...)'
        log('AI: training the handoff models in the background; '
            'the rule is used meanwhile')

        def work():
            try:
                rows = P.dataset_offline(self.nd, step=TRAIN_STEP_M, seed=0,
                                         per_ap=True)
                risk = P.train(rows, seed=0)
                tput = P.train_throughput(rows, seed=0)
                try:
                    os.makedirs(os.path.dirname(self.model_path),
                                exist_ok=True)
                    risk.save(self.model_path)
                    tput.save(self.tput_path)
                except OSError as e:
                    log('AI: models not saved (%s)' % e, 'warn')
                self.model, self.tput = risk, tput
                self.status = 'AI (trained on %d rows, %s)' % (
                    len(rows), tput.trainer)
                log('AI: models ready (%d rows, %s)' % (len(rows),
                                                        tput.trainer))
            except Exception as e:
                self.status = 'rule (training failed: %s)' % e
                log('AI: training failed (%s): rule only' % e, 'error')
        self.training = threading.Thread(target=work, daemon=True)
        self.training.start()
        return True

    # -- radio
    def entries(self, aps):
        """Planner AP entries: the topology's radio parameters, the live
        position and channel."""
        out = {}
        for name, ap in aps.items():
            e = dict(self.topo_aps.get(name) or {
                'name': name, 'gain': 5.0, 'mode': 'g', 'range': None,
                'txpower': ap['txpower']})
            ch = int(ap['channel'] or e.get('channel') or 1)
            e.update(name=name, xyz=tuple(ap['pos']), channel=ch,
                     band='5' if ch > 14 else '2.4')
            out[name] = e
        return out

    def offset(self, entry, pos, measured):
        """Measured minus modeled RSSI on the current AP (clipped): the
        models are corrected by what the station really receives."""
        if entry is None or measured is None:
            return 0.0
        try:
            d = _num(measured) - P.modeled_rssi(entry, pos, self.env)
        except Exception:
            return 0.0
        return max(-CALIBRATION_MAX_DB, min(CALIBRATION_MAX_DB, d))

    def features(self, entry, entries, pos, offset=0.0):
        f = P.features_via(tuple(pos), entry, list(entries.values()),
                           self.env)
        f[0] += offset
        f[1] += offset
        return f

    def risk(self, entry, entries, pos, offset=0.0):
        """P(poor service) for a station at pos associated with entry."""
        return self.model.predict_proba(
            [self.features(entry, entries, pos, offset)])[0]

    def predict(self, entry, entries, pos, offset=0.0):
        """(throughput Mbit/s, risk, signal dBm) on entry at pos."""
        f = self.features(entry, entries, pos, offset)
        return (max(0.0, self.tput.predict_value([f])[0]),
                self.model.predict_proba([f])[0], f[0])


def future_position(sim, name, ahead_s=LOOKAHEAD_S):
    """Where a station on a running routine will be in ahead_s seconds
    (along its planned path), else None."""
    try:
        r = sim.get_routine(station=name)
    except Exception:
        return None
    if not r or r.get('state') != 'running' or not r.get('path'):
        return None
    path, length = r['path'], float(r.get('length_m') or 0)
    if length <= 0 or len(path) < 2:
        return None
    s = float(r.get('progress') or 0) * length + \
        float(r.get('speed_mps') or 1.2) * ahead_s
    s = min(s, length)
    for a, b in zip(path, path[1:]):
        seg = math.dist(a, b)
        if s <= seg and seg > 0:
            t = s / seg
            return [a[i] + (b[i] - a[i]) * t for i in range(3)]
        s -= seg
    return list(path[-1])


def ai_plan(sim, aps, stas, brain, capacity=CAPACITY):
    """Same contract as plan(), decided by the models. For each AP the
    station can join: predicted throughput, risk and signal, now and
    LOOKAHEAD_S ahead on its routine (weighted by NOW_WEIGHT). The
    throughput is shared when the AP has more than `capacity` clients.
    Worst served first."""
    ents = brain.entries(aps)
    load = dict((a, len(ap['clients'])) for a, ap in aps.items())
    info = {}
    for name, sta in stas.items():
        cur = sta['ap'] if sta['ap'] in aps else None
        off = brain.offset(ents.get(cur), sta['pos'], sta['rssi'])
        now = brain.predict(ents[cur], ents, sta['pos'], off)[0] \
            if cur else -1.0
        info[name] = (cur, off, now)
    moves = []
    for name in sorted(stas, key=lambda n: info[n][2]):
        sta = stas[name]
        if not sta['auto'] or sta['off']:
            continue
        ssids = sta_ssids(aps, sta)
        cands = candidates(aps, sta, ssids)
        if not cands:
            continue
        cur, off, _ = info[name]
        fut = future_position(sim, name) if sim is not None else None
        cache = {}

        def pred(a):
            """(throughput, risk, signal, risk now, risk ahead)."""
            if a not in cache:
                n = brain.predict(ents[a], ents, sta['pos'], off)
                l = brain.predict(ents[a], ents, fut, off) \
                    if fut is not None else n
                w = NOW_WEIGHT
                cache[a] = (w * n[0] + (1 - w) * l[0],
                            w * n[1] + (1 - w) * l[1],
                            w * n[2] + (1 - w) * l[2], n[1], l[1])
            return cache[a]

        def share(a):
            clients = load[a] - (1 if a == cur else 0) + 1
            return pred(a)[0] * min(1.0, float(capacity) / max(1, clients))

        def better(a, b):
            """a clearly better than b (b may be None)."""
            if b is None:
                return True
            sa, sb = share(a), share(b)
            if sa >= sb * (1 + GAIN_RATIO) and sa - sb >= GAIN_MIN_MBPS:
                return True
            return abs(sa - sb) <= SAME_MBPS and \
                pred(a)[2] - pred(b)[2] >= HYSTERESIS_DB

        # rank: throughput share, then signal headroom, then lower risk
        ranked = sorted(cands, key=lambda a: (-round(share(a) / SAME_MBPS),
                                              -pred(a)[2], pred(a)[1]))
        best = ranked[0]
        ahead = ''
        if cur is None:
            why = 'not connected'
        elif best == cur:
            continue
        elif cur not in cands:
            why = '%s out of range' % cur
        elif pred(cur)[1] >= RISK_SWITCH and \
                pred(cur)[1] - pred(best)[1] >= RISK_MARGIN:
            why = 'poor service risk %.2f -> %.2f' % (pred(cur)[1],
                                                      pred(best)[1])
            if fut is not None and pred(cur)[4] > pred(cur)[3] + 0.05:
                ahead = ' (predicted, %gs ahead)' % LOOKAHEAD_S
        elif better(best, cur):
            why = '%.0f -> %.0f Mbit/s' % (share(cur), share(best))
            if abs(share(best) - share(cur)) <= SAME_MBPS:
                why = 'same %.0f Mbit/s, signal %+.0f dB' % (
                    share(best), pred(best)[2] - pred(cur)[2])
        else:
            continue
        why = 'AI: %s%s' % (why, ahead) if cur is not None else \
            'AI: not connected, %.0f Mbit/s predicted' % share(best)
        gain = share(best) - (share(cur) if cur in cands else 0.0)
        alts = [(a, ssid_for(aps, a, ssids)) for a in ranked[1:3]]
        moves.append((name, cur, best, ssid_for(aps, best, ssids), gain, why,
                      alts))
        load[best] += 1
        if cur:
            load[cur] -= 1
    return moves


# ------------------------------------------------- loss-aware handoff ----
# What hurts a station here is lost packets near a signal cliff, not Mbit/s
# (the emulation caps throughput near 20 Mbit/s whatever the signal). The
# planner predicts, from each station's own scan (measured signal of every
# AP it hears), the pings it would lose on each AP over a horizon, and moves
# it only when that saves more than the cost of the change.
PING_HZ = 5.0               # loss counted in pings at 0.2 s (as measured)
HORIZON_MOVING_S = 6.0      # a station on a running routine: look this far
HORIZON_PARKED_S = 60.0     # a parked station stays: the gain lasts
TREND_WINDOW_S = 12.0       # signal slope from this much history ...
TREND_MAX_DB_S = 3.0        # ... clipped to this many dB per second
SAVING_MIN_PINGS = 1.0      # move only to save at least this many pings,
SAVING_MIN_SHARE = 0.25     # and this share of those it would lose ...
PARKED_GAIN_DB = 10.0       # ... and, parked, for at least 10 dB (ClientMatch)
CHECK_BELOW_DBM = -68.0     # stronger than this: nothing to gain, no scan
USABLE_LOSS = 0.20          # never move to an AP losing more than this
SCAN_FRESH_MS = 8000        # scan entries older than this are ignored
SCAN_EVERY_S = 30.0         # without a radio map: a scan costs pings (measured)
_SIG = {}                   # station -> [(monotonic time, ap, dBm)]
_SCANNED = {}               # station -> time of its last scan request
_AP_PREFIX = {}             # ap -> first 5 bytes of its radio MAC


def _ap_prefixes(sim, aps):
    """AP of each BSSID prefix (an AP's SSIDs share its first 5 bytes)."""
    for name in aps:
        if name in _AP_PREFIX:
            continue
        try:
            st = sim.get_stats(device=name)
            radio = ((st.get('wireless') or [{}])[0]).get('name') or \
                name + '-wlan1'
            mac = sim.run_commands(device=name, commands=[
                'cat /sys/class/net/%s/address' % radio])[0].strip().lower()
            if mac.count(':') == 5:
                _AP_PREFIX[name] = mac[:14]
        except Exception:
            pass
    return dict((v, k) for k, v in _AP_PREFIX.items())


def scan_signals(sim, name, ssid, by_prefix):
    """{ap: dBm} of the APs serving `ssid` that the station heard in the
    last SCAN_FRESH_MS (the kernel's scan cache, each entry with its age;
    wpa_supplicant's own list can hold one stale entry). Asks for a new
    scan at most every SCAN_EVERY_S, for the next tick."""
    cmds = ['iw dev %s-wlan0 scan dump | grep -E "^BSS|SSID:|signal:|'
            'last seen: .* ago"' % name]
    now = time.monotonic()
    if now - _SCANNED.get(name, 0.0) >= SCAN_EVERY_S:
        _SCANNED[name] = now
        cmds.append('wpa_cli -p /var/run/wpa_supplicant -i %s-wlan0 scan'
                    % name)
    try:
        out = sim.run_commands(device=name, commands=cmds)[0]
    except Exception:
        return {}
    heard = {}

    def keep(e):
        ap = by_prefix.get((e.get('bssid') or '')[:14])
        if not ap or e.get('dbm') is None or e.get('age', 1e9) > \
                SCAN_FRESH_MS or (ssid and e.get('ssid') != ssid):
            return
        if e['dbm'] > heard.get(ap, -200.0):
            heard[ap] = e['dbm']
    e = {}
    for line in out.splitlines():
        t = line.strip()
        if line.startswith('BSS'):
            keep(e)
            e = {'bssid': line[4:21].lower()}
        elif t.startswith('SSID:'):
            e['ssid'] = t[5:].strip()
        elif t.startswith('signal:'):
            try:
                e['dbm'] = float(t.split()[1])
            except (IndexError, ValueError):
                pass
        elif t.startswith('last seen:') and t.endswith('ago'):
            try:
                e['age'] = float(t.split()[2])
            except (IndexError, ValueError):
                pass
    keep(e)
    return heard


def signal_trend(name, ap, now):
    """dB per second of the station's signal on `ap` (least squares over
    TREND_WINDOW_S), 0 without enough history."""
    pts = [(t, d) for t, a, d in _SIG.get(name, [])
           if a == ap and now - t <= TREND_WINDOW_S]
    if len(pts) < 2:
        return 0.0
    mt = sum(t for t, _ in pts) / len(pts)
    md = sum(d for _, d in pts) / len(pts)
    var = sum((t - mt) ** 2 for t, _ in pts)
    if var <= 0:
        return 0.0
    slope = sum((t - mt) * (d - md) for t, d in pts) / var
    return max(-TREND_MAX_DB_S, min(TREND_MAX_DB_S, slope))


def expected_lost(dbm_now, slope, horizon):
    """Pings lost over the horizon, the signal following its trend."""
    steps = 6
    total = 0.0
    for i in range(steps):
        t = horizon * (i + 0.5) / steps
        total += LM.loss_prob(LOSS, dbm_now + slope * t)
    return total / steps * PING_HZ * horizon


def map_signal(ap, pos):
    """Signal (dBm) of an AP at a position, from the calibrated radio map
    (log-distance fitted on a measurement walk; walls had no measurable
    effect there)."""
    band = '5' if int(ap.get('channel') or 1) > 14 else '2.4'
    p0 = COVERAGE['p0'].get(band, max(COVERAGE['p0'].values()))
    d = max(1.0, math.dist(ap['pos'][:2], pos[:2]))
    # p0 was measured on the running radios: it already holds their real
    # transmit power (the API reports 1 dBm for all APs, the topology 15)
    return p0 - 10.0 * COVERAGE['n'] * math.log10(d)


def link_dbm(sim, name):
    """The station's signal now, as its radio reports it (iw link)."""
    try:
        out = sim.run_commands(device=name, commands=[
            'iw dev %s-wlan0 link' % name])[0]
    except Exception:
        return None
    return gui.link_signal(out)


def is_moving(sim, name):
    try:
        r = sim.get_routine(station=name)
    except Exception:
        return False
    return bool(r) and r.get('state') == 'running'


def loss_plan(sim, aps, stas):
    """Moves that save lost packets, from the measured loss model and the
    calibrated radio map (each station's scan without a map). Same move
    tuples as plan()."""
    now = time.monotonic()
    _CHANNEL.update((a, v.get('channel')) for a, v in aps.items())
    by_prefix = _ap_prefixes(sim, aps) if COVERAGE is None else {}
    moves = []
    for name, sta in stas.items():
        cur = sta['ap'] if sta['ap'] in aps else None
        rssi = sta['rssi']
        if cur and rssi is not None:
            hist = _SIG.setdefault(name, [])
            hist.append((now, cur, _num(rssi)))
            del hist[:-40]
        if not sta['auto'] or sta['off'] or not cur or rssi is None:
            continue                    # not connected: wpa_supplicant /
        rssi = _num(rssi)               # Reconnect lost handle it
        moving = is_moving(sim, name)
        slope = signal_trend(name, cur, now) if moving else 0.0
        horizon = HORIZON_MOVING_S if moving else HORIZON_PARKED_S
        future = future_position(sim, name, horizon) if moving else None
        use_map = COVERAGE is not None and bool(sta.get('pos'))
        if use_map and future is not None:
            # where its route takes it: the map's change of signal
            slope = (map_signal(aps[cur], future) -
                     map_signal(aps[cur], sta['pos'])) / horizon
        ahead = rssi + slope * horizon
        if rssi > CHECK_BELOW_DBM and ahead > CHECK_BELOW_DBM:
            continue                    # strong now and ahead: no scan
        live = link_dbm(sim, name)      # the API's value can be stale
        if live is not None:
            rssi = live
            ahead = rssi + slope * horizon
            if rssi > CHECK_BELOW_DBM and ahead > CHECK_BELOW_DBM:
                continue
        ssids = sta_ssids(aps, sta)
        allowed = set(candidates(aps, sta, ssids))
        if use_map:
            # the map instead of a scan: a scan takes the radio off its
            # channel and costs pings (measured); the map is within
            # ~1.5 dB of what the station would hear
            heard = dict((a, map_signal(aps[a], sta['pos']))
                         for a in allowed if a != cur)
            ahead_of = dict((a, (map_signal(aps[a], future) - heard[a]) /
                             horizon) for a in heard) if future else {}
        else:
            heard = scan_signals(sim, name, (ssids or [None])[0], by_prefix)
            ahead_of = None
        stay = expected_lost(rssi, slope, horizon)
        hist = _SIG.setdefault(name, [])
        for ap, dbm in heard.items():   # every AP's history: its own trend
            if ap != cur:
                hist.append((now, ap, dbm))
        del hist[:-40]
        best, best_lost, best_dbm = None, stay, None
        for ap, dbm in heard.items():
            if ap == cur or ap not in allowed or \
                    LM.loss_prob(LOSS, dbm) > USABLE_LOSS:
                continue                # a hole is a hole on every AP
            # moving: the AP's own trend from earlier scans (none yet:
            # assume it holds)
            if ahead_of is not None:
                trend = ahead_of.get(ap, 0.0)
            else:
                trend = signal_trend(name, ap, now) if moving else 0.0
            lost = expected_lost(dbm, trend, horizon) + \
                LOSS['roam_cost_pings']
            if lost < best_lost:
                best, best_lost, best_dbm = ap, lost, dbm
        if best is None or stay - best_lost < max(SAVING_MIN_PINGS,
                                                  SAVING_MIN_SHARE * stay):
            continue
        if not moving and best_dbm - rssi < PARKED_GAIN_DB:
            continue
        why = 'AI: %.0f -> %.0f pings lost in %.0f s (%s %.0f dBm%s, %s ' \
              '%.0f dBm)' % (stay, best_lost, horizon, cur, rssi,
                             ', %+.1f dB/s' % slope if slope else '', best,
                             best_dbm)
        moves.append((name, cur, best, ssid_for(aps, best, ssids),
                      stay - best_lost, why,
                      [(a, ssid_for(aps, a, ssids)) for a in sorted(
                          heard, key=lambda a: -heard[a])
                       if a not in (cur, best) and a in allowed][:2]))
    return moves


def decide(sim, addon, brain, aps, stas, balance=False):
    """Loss-aware AI (measured model) by default; Balance load and a
    missing loss model use the throughput AI when it is ready, else (or if
    it fails) the rule."""
    if LOSS is not None and not balance:
        try:
            moves = loss_plan(sim, aps, stas)
            # stations without a connection: the rule picks an AP to join
            down = dict((n, s) for n, s in stas.items()
                        if s['ap'] not in aps)
            moves += plan(aps, down) if down else []
            return moves, 'AI-loss'
        except Exception as e:
            addon.log('loss AI failed (%s): falling back' % e, 'warn')
    brain.prepare(sim, addon.log)
    if brain.ready:
        try:
            return ai_plan(sim, aps, stas, brain,
                           BALANCE_CAPACITY if balance else CAPACITY), 'AI'
        except Exception as e:
            addon.log('AI failed (%s): rule used' % e, 'warn')
    return plan(aps, stas, BALANCE_LOAD_DB if balance else LOAD_DB), 'rule'


# ------------------------------------------------------------ the add-on ----
def make_addon(sim_id, key, brain=None):
    addon = gui.Addon(
        sim_id, key, NAME,
        'Keeps every station on the access point that serves it best: '
        'signal, load and channel planning, by hand or on auto-pilot.',
        version=VERSION, author='wifi-intelligent-mininet', icon='wifi',
        color='#2563eb')
    auto = {'thread': None, 'stop': threading.Event()}
    brain = brain or Brain()

    @addon.function('Optimize connections', icon='bolt', color='#2563eb',
                    description='AI handoff: each station to the AP with the '
                                'best predicted throughput per client (risk '
                                'of poor service decides urgent moves, now '
                                'and ahead on its route); rule if no model.')
    def optimize(sim, addon):
        aps, stas = snapshot(sim)
        moves, how = decide(sim, addon, brain, aps, stas)
        moves, held = hold(moves, stas, asked=True)
        if not moves:
            return '[%s] %s' % (how, ('Waiting for ' + _held_text(held))
                                if held else 'Already optimal: %d stations '
                                'on their best AP.' % len(stas))
        return '[%s] Moved %d of %d stations.' % (
            how, apply_moves(sim, addon, moves), len(moves))

    @addon.function('Balance load', icon='tree', color='#7c3aed',
                    description='Spread stations over the APs: crowded APs '
                                'count much worse.')
    def balance(sim, addon):
        aps, stas = snapshot(sim)
        moves, how = decide(sim, addon, brain, aps, stas, balance=True)
        moves, _ = hold(moves, stas, asked=True)
        before = dict((a, len(ap['clients'])) for a, ap in aps.items())
        n = apply_moves(sim, addon, moves)
        return '[%s] Load before: %s. Moved %d stations.' % (
            how, ', '.join('%s %d' % kv for kv in sorted(before.items())), n)

    @addon.function('Reconnect lost stations', icon='wifi', color='#0d9488',
                    description='Stations without a connection join the '
                                'best AP in range.')
    def reconnect(sim, addon):
        aps, stas = snapshot(sim)
        lost = dict((n, s) for n, s in stas.items() if not s['ap'])
        if not lost:
            return 'Every station is connected.'
        moves, how = decide(sim, addon, brain, aps, lost)
        moves = [m for m in moves if m[1] is None]
        moves, _ = hold(moves, stas, asked=True)
        n = apply_moves(sim, addon, moves)
        left = len(lost) - n
        return '[%s] Reconnected %d; %d still without an AP in range.' % (
            how, n, left)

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
            last_held = [None]
            # its own API connection; one join may take MANUAL_GRACE_S
            own = addon.client(timeout_s=getattr(
                gui, 'ADDON_CALL_TIMEOUT_S', 60.0))
            try:
                while not stop.wait(AUTO_S) and not addon.stopped.is_set():
                    try:
                        aps, stas = snapshot(own)
                        moves, how = decide(own, addon, brain, aps, stas)
                        moves, held = hold(moves, stas)
                        if held and held.keys() != (last_held[0] or {}).keys():
                            addon.log('auto-pilot: waiting for ' +
                                      _held_text(held))
                        last_held[0] = held
                        if moves:
                            addon.log('auto-pilot [%s]: %d move(s)' % (
                                how, len(moves)))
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
        moves, how = decide(sim, addon, brain, aps, stas)
        best = dict((m[0], m[2]) for m in moves)
        ents = brain.entries(aps) if brain.ready else {}
        addon.log('decisions: %s' % brain.status)
        for n in sorted(stas):
            s = stas[n]
            rssi = '%.0f dBm' % _num(s['rssi']) if s['rssi'] is not None \
                else '-'
            risk = '-'
            if ents and s['ap'] in ents:
                try:
                    t, r, _ = brain.predict(
                        ents[s['ap']], ents, s['pos'], brain.offset(
                            ents[s['ap']], s['pos'], s['rssi']))
                    risk = '%2.0f Mbit/s risk %.2f' % (t, r)
                except Exception:
                    pass
            verdict = ('manual' if not s['auto'] else 'off' if s['off'] else
                       'move to %s' % best[n] if n in best else
                       'not connected, no AP to try' if not s['ap'] else 'ok')
            addon.log('%-7s %-6s %-9s %-22s %s' % (n, s['ap'] or '-', rssi,
                                                   risk, verdict))
        bad = sum(1 for n in stas if n in best)
        return '[%s] %d stations, %d could do better.' % (how, len(stas),
                                                          bad)

    @addon.function('AI model', icon='tree', color='#0f766e',
                    description='Show which decides (AI or rule) and '
                                'retrain the handoff models on this topology.')
    def ai_model(sim, addon):
        if not brain.enabled:
            return brain.status
        if not brain.prepared:
            brain.prepare(sim, addon.log)
            return brain.status
        brain.train(addon.log)
        return brain.status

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


def _key_args(argv):
    """API keys are url-safe base64 and may start with '-', which argparse
    takes for an option: pass such a word (or the word after --key) as
    --key=WORD."""
    known = ('-h', '--help', '--id', '--key', '--model', '--no-ai',
             '--every')
    out, after_key = [], False
    for a in argv:
        if after_key:
            out.append('--key=' + a)
            after_key = False
        elif a == '--key':
            after_key = True
        elif a.startswith('-') and a.split('=')[0] not in known \
                and len(a) > 2:
            out.append('--key=' + a)
        else:
            out.append(a)
    if after_key:
        out.append('--key')
    return out


def main(argv=None):
    global AUTO_S
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('sim_id', nargs='?')
    ap.add_argument('key_pos', nargs='?', metavar='key')
    ap.add_argument('--id')
    ap.add_argument('--key')
    ap.add_argument('--model', help='handoff model JSON (default: '
                    'src/top/data/ai/model_handoff.json, trained if missing)')
    ap.add_argument('--no-ai', action='store_true',
                    help='decide with the rule only')
    ap.add_argument('--every', type=float, metavar='SECONDS',
                    help='auto-pilot period (default %g s)' % AUTO_S)
    args = ap.parse_args(_key_args(sys.argv[1:] if argv is None else argv))
    if args.every:
        AUTO_S = max(1.0, args.every)
    sim_id, key = ask_credentials(args)
    try:
        addon = make_addon(sim_id, key, Brain(args.model, not args.no_ai))
        addon.run()
    except (LookupError, gui.ApiError) as e:
        sys.exit('Cannot connect: %s' % e)


if __name__ == '__main__':
    main()
