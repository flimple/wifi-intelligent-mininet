"""Collect paired Staff AP trials for training and evaluating a steering model."""

from contextlib import ExitStack
import csv
import random
from uuid import uuid4

from collect_wifi import FIELDS, measure_group, start_server


CANDIDATES = ('ap1', 'ap6')
POSITIONS = ('9,18,0', '11,16,0', '13,18,0', '15,17,0', '17,20,0')
HOLDOUT_POSITIONS = ('10,20,0', '14,16,0', '18,18,0')
LOADS = (1, 3, 6, 10)
STEERING_FIELDS = FIELDS + (
    'pair_id', 'trial', 'repeat', 'seed', 'candidate_ap', 'candidate_channel', 'candidate_freq_mhz',
    'candidate_in_range', 'candidate_modeled_rssi_dbm', 'candidate_ap_traffic',
    'candidate_channel_traffic', 'is_probe', 'poor_service', 'traffic_profile', 'point_set',
    'planned_ap', 'planned_ap_traffic', 'planned_channel_traffic', 'background_valid',
)


def traffic_profiles(stations, assigned, modeled_signals, staff_aps):
    movable = [sta for sta in stations[1:] if assigned[sta.name] == 'ap6'
               and set(CANDIDATES).issubset(modeled_signals(sta, staff_aps))]
    if len(movable) < 2:
        raise RuntimeError('Full collection requires at least two background clients in ap1/ap6 overlap')
    remaining = [sta for sta in stations[1:] if sta not in movable]
    ordered = [stations[0], *movable, *remaining]
    return ordered, {
        'ap6_heavy': assigned.copy(),
        'balanced': dict(assigned, **{sta.name: 'ap1' for sta in movable[::2]}),
        'ap1_heavy': dict(assigned, **{sta.name: 'ap1' for sta in movable}),
    }


def collect_steering(net, staff_links, staff_aps, place_probe, modeled_signals,
                     host_ip, output, repeats, seed, *, place_background=None, holdout=False):
    """Measure both AP assignments with the same clients and offered traffic."""
    stations = [net.get(name) for name, _ in staff_links[:max(LOADS)]]
    probe = stations[0]
    assigned = dict(staff_links)
    profiles = {'startup': assigned}
    if place_background:
        stations, profiles = traffic_profiles(stations, assigned, modeled_signals, staff_aps)
    positions = HOLDOUT_POSITIONS if holdout else POSITIONS
    point_set = 'holdout' if holdout else 'training'
    ap_radios = {ap.wintfs[0].mac.lower(): (ap, ap.wintfs[0]) for ap in staff_aps}
    frequencies = {ap.name: round(ap.wintfs[0].freq * 1000) for ap in staff_aps}
    channels = {ap.name: ap.wintfs[0].channel for ap in staff_aps}
    ports = {sta.name: 5201 + index for index, sta in enumerate(stations)}
    original_position = ','.join(map(str, probe.position))
    run_id = uuid4().hex
    rng = random.Random(seed)
    schedules = {
        profile: [(position, count, rng.randrange(2)) for position in positions for count in LOADS
                  if count > 1 or profile == next(iter(profiles))]
        for profile in profiles
    }
    current = assigned.copy()

    def apply_profile(layout):
        for station in stations[1:]:
            target = layout[station.name]
            if target == current[station.name]:
                continue
            _, error = place_background(station, target)
            if error:
                raise RuntimeError(f'{station.name} could not join {target}: {error}. Partial CSV: {output}')
            current[station.name] = target

    def collect_profile(profile, layout, scenarios, repeat, writer, stream):
        for position, count, first in scenarios:
            pair_id = uuid4().hex
            group = stations[:count]
            order = CANDIDATES if (first + repeat) % 2 else CANDIDATES[::-1]
            for trial, candidate in enumerate(order, 1):
                _, error = place_probe(position, candidate)
                signals = modeled_signals(probe, staff_aps)
                freq = frequencies[candidate]
                planned = [candidate, *(layout[sta.name] for sta in group[1:])]
                background = planned[1:]
                metadata = dict(
                    run_id=run_id, pair_id=pair_id, trial=trial, repeat=repeat, seed=seed,
                    scenario=f'overlap_{position}', wireless_mode='enterprise_office',
                    load='steering', requested_clients=count, tcp_streams_per_client=1,
                    traffic_profile=profile, point_set=point_set,
                    candidate_ap=candidate, candidate_channel=channels[candidate],
                    candidate_freq_mhz=freq,
                    candidate_in_range=int(candidate in signals),
                    candidate_modeled_rssi_dbm=signals[candidate][0] if candidate in signals else '',
                    candidate_ap_traffic=1 + background.count(candidate),
                    candidate_channel_traffic=1 + sum(frequencies[ap] == freq for ap in background),
                )
                rows = measure_group(group, ap_radios, host_ip, 5, metadata, ports, sweep=True)
                background_valid = all(row['status'] == 'ok' and row.get('ap') == target
                                       for row, target in zip(rows[1:], background))
                for index, (row, target) in enumerate(zip(rows, planned)):
                    row.update(is_probe=int(index == 0), planned_ap=target,
                               planned_ap_traffic=planned.count(target),
                               planned_channel_traffic=sum(frequencies[ap] == frequencies[target]
                                                           for ap in planned),
                               background_valid=int(background_valid))
                    if index == 0 and error:
                        row.update(status='error' if candidate in signals else 'disconnected', error=error)
                    elif row.get('bssid') and row.get('ap') != target:
                        row.update(status='error', error='station associated to an unexpected AP')
                    if not background_valid:
                        continue
                    if row['status'] == 'disconnected':
                        row['poor_service'] = 1
                    elif row['status'] == 'ok' and 'tcp_mbps' in row:
                        row['poor_service'] = int(row['tcp_mbps'] < 10)
                writer.writerows(rows)
                stream.flush()
                print(f'Steering repeat {repeat}/{repeats}, {position}, '
                      f'{count} clients, {profile}, {candidate}: {rows[0]["status"]}', flush=True)

    with output.open('x', newline='', encoding='utf-8') as stream, ExitStack() as traffic:
        writer = csv.DictWriter(stream, fieldnames=STEERING_FIELDS)
        writer.writeheader()
        for port in ports.values():
            start_server(traffic, net.get('h1'), host_ip, port)

        for repeat in range(1, repeats + 1):
            order = list(profiles)
            rng.shuffle(order)
            for profile in order:
                layout = profiles[profile]
                apply_profile(layout)
                scenarios = schedules[profile]
                rng.shuffle(scenarios)
                collect_profile(profile, layout, scenarios, repeat, writer, stream)

    apply_profile(assigned)
    _, error = place_probe(original_position)
    if error:
        print(f'[WARN] Could not restore {probe.name}: {error}')
    print(f'Wrote paired steering measurements to {output}')
