#!/usr/bin/env python3
"""Collect Wi-Fi measurements from an office topology."""

# Experiments live in src/top/experiments/; the shared code is in src/top/libs.
import sys
from pathlib import Path
TOP = Path(__file__).resolve().parents[1]                  # src/top
if str(TOP) not in sys.path:
    sys.path.insert(1, str(TOP))

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import csv
from datetime import datetime, timezone
import ipaddress
import json
import math
import multiprocessing
from pathlib import Path
import re
import shutil
import subprocess
import time
from uuid import uuid4

from libs.connectivity import connected_bssid, run_command
from libs.fsutil import makedirs_owned, match_owner
from libs.custom_edit import (
    _retry_wifi_association, apply_walls, build_network, load_normalized, wall_loss,
)


DEFAULT_TOPOLOGY = TOP / 'resources' / 'office_baseline.json'
RESULTS = TOP / 'data' / 'results'           # local, never committed
FIELDS = (
    'run_id', 'scenario', 'load', 'requested_clients', 'traffic_clients',
    'tcp_streams_per_client',
    'timestamp_utc', 'wireless_mode', 'station', 'x', 'y', 'z',
    'status', 'ap', 'bssid', 'channel', 'ap_clients', 'reported_rssi_dbm',
    'target_ap', 'wall_loss_db', 'modeled_rssi_dbm', 'sent_snr_db',
    'tcp_mbps', 'ping_avg_ms', 'ping_sent', 'ping_received', 'ping_loss_pct', 'error',
)


def sample_link(station, ap_radios, row):
    radio = next(iter(station.wintfs.values()), None)
    if radio is None:
        raise RuntimeError('station has no wireless interface')

    link = run_command(['iw', 'dev', radio.name, 'link'], 3, station)
    bssid = connected_bssid(link)
    if not bssid:
        row['status'] = 'disconnected'
        return

    row['bssid'] = bssid
    signal = re.search(r'signal:\s*(-?[\d.]+)\s*dBm', link)
    if signal:
        row['reported_rssi_dbm'] = float(signal[1])

    errors = []
    try:
        ap, ap_radio = ap_radios[bssid]
        row['ap'] = ap.name
        info = run_command(['iw', 'dev', ap_radio.name, 'info'], 3, ap)
        channel = re.search(r'channel\s+(\d+)', info)
        if channel:
            row['channel'] = int(channel[1])
        clients = run_command(['iw', 'dev', ap_radio.name, 'station', 'dump'], 3, ap)
        row['ap_clients'] = len(re.findall(r'^Station\s', clients, re.MULTILINE))
    except (KeyError, OSError, RuntimeError) as exc:
        errors.append(f'AP metrics: {exc}')

    if errors:
        row.update(status='error', error=' | '.join(errors))


def measure_ping(station, host_ip):
    try:
        ping = run_command(['ping', '-n', '-c', '10', '-i', '0.2', '-W', '1', host_ip],
                           7, station)
    except (OSError, RuntimeError) as exc:
        # ping exits nonzero when every probe is lost. run_command preserves its summary.
        ping = str(exc)
    loss = re.search(r'([\d.]+)% packet loss', ping.replace(',', '.'))
    latency = re.search(r'= [\d.]+/([\d.]+)/', ping)
    if not loss:
        return {}, f'ping: {ping.strip()}'
    metrics = {'ping_loss_pct': float(loss[1])}
    counts = re.search(r'(\d+) packets transmitted, (\d+) (?:packets )?received', ping)
    if counts:
        metrics.update(ping_sent=int(counts[1]), ping_received=int(counts[2]))
    if latency:
        metrics['ping_avg_ms'] = float(latency[1])
    return metrics, ''


def measure_tcp(station, host_ip, seconds, port, streams):
    try:
        result = json.loads(run_command(
            ['iperf3', '-c', host_ip, '-p', str(port), '-t', str(seconds),
             '-P', str(streams), '-J'],
            seconds + 8, station))
        if result.get('error'):
            raise RuntimeError(result['error'])
        mbps = result['end']['sum_received']['bits_per_second'] / 1e6
        return {'tcp_mbps': round(mbps, 3)}, ''
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        return {}, f'iperf3: {exc}'


def measure_group(stations, ap_radios, host_ip, seconds, metadata, ports, sweep, rf=None):
    samples = []
    for station in stations:
        row = dict(metadata, timestamp_utc=datetime.now(timezone.utc).isoformat(),
                   station=station.name, status='ok')
        row.update(zip(('x', 'y', 'z'), getattr(station, 'position', None) or ()))
        row.update((rf or {}).get(station.name, {}))
        try:
            sample_link(station, ap_radios, row)
        except (OSError, RuntimeError) as exc:
            row.update(status='error', error=str(exc))
        samples.append((station, row))

    active = [(station, row) for station, row in samples if row.get('bssid')]
    for _, row in samples:
        row['traffic_clients'] = len(active)
    if active:
        streams = metadata['tcp_streams_per_client']
        with ThreadPoolExecutor(max_workers=2 * len(active)) as pool:
            if sweep:
                tcp = [pool.submit(measure_tcp, station, host_ip, seconds, ports[station.name], streams)
                       for station, _ in active]
                time.sleep(0.5)
                pings = [pool.submit(measure_ping, station, host_ip) for station, _ in active]
            else:
                pings = [pool.submit(measure_ping, station, host_ip) for station, _ in active]
                for ping in pings:
                    ping.result()
                tcp = [pool.submit(measure_tcp, station, host_ip, seconds, ports[station.name], streams)
                       for station, _ in active]
            for (_, row), ping, throughput in zip(active, pings, tcp):
                for result in (ping.result(), throughput.result()):
                    metrics, error = result
                    row.update(metrics)
                    if error:
                        previous = row.get('error')
                        row.update(status='error', error=f'{previous} | {error}' if previous else error)
    return [row for _, row in samples]


def start_server(stack, host, host_ip, port):
    process = stack.enter_context(host.popen(
        ['iperf3', '-s', '-B', host_ip, '-p', str(port)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    stack.callback(process.kill)
    for _ in range(20):
        if process.poll() is not None:
            break
        if run_command(['ss', '-Hltn', 'sport', '=', f':{port}'], 2, host).strip():
            return
        time.sleep(0.1)
    raise RuntimeError(f'iperf3 server failed to listen on h1 port {port}')


def send_wall_snr(station, ap, radio, ap_radio, noise_dbm):
    from mn_wifi.wmediumdConnector import SNRLink, w_server

    distance = math.dist(station.position, ap.position)
    rssi = radio.get_rssi(ap_radio, distance)
    snr = int(rssi - noise_dbm)
    w_server.update_link_snr(SNRLink(radio.wmIface, ap_radio.wmIface, snr))
    w_server.update_link_snr(SNRLink(ap_radio.wmIface, radio.wmIface, snr))
    return rssi, snr


def update_wall_links(net, topology):
    noise = topology['network']['mininet_wifi']['noise_th']
    walls = topology.get('walls', [])
    readings = {}
    for link in topology['links']:
        if link['type'] != 'wifi':
            continue
        station, ap = net.get(link['node1'], link['node2'])
        params = link.get('params') or {}
        port1, port2 = params.get('port1'), params.get('port2')
        if port1 is None or port2 is None:
            port1 = port2 = 0
        rssi, snr = send_wall_snr(station, ap, station.wintfs[port1], ap.wintfs[port2], noise)
        loss, _ = wall_loss(walls, station.position, ap.position)
        readings[station.name] = dict(target_ap=ap.name, wall_loss_db=loss,
                                      modeled_rssi_dbm=rssi, sent_snr_db=snr)
    return readings


def collect(topology, host_ip, mode, args):
    net = build_network(topology, validate=False if args.wall_snr else None)
    try:
        rf = {}
        if args.wall_snr:
            rf = update_wall_links(net, topology)
            _retry_wifi_association(net, topology['links'])
        ap_radios = {radio.mac.lower(): (ap, radio) for ap in net.aps
                     for radio in ap.wintfs.values() if radio.mac}
        stations = net.stations
        ports = {station.name: 5201 + index if args.sweep else 5201
                 for index, station in enumerate(stations)}
        run_id = uuid4().hex
        with ExitStack() as stack:
            for port in sorted(set(ports.values())):
                start_server(stack, net.get('h1'), host_ip, port)
            output = stack.enter_context(args.output.open('a', newline='', encoding='utf-8'))
            writer = csv.DictWriter(output, fieldnames=FIELDS)
            if args.stress:
                moving = net.get('sta1')
                moving.setPosition('25,18,0')
                wall = next(w for w in topology['walls'] if w['name'] == 'wall_bureaux_east')
                scenarios = [(f'wall_{db}db', None, db) for db in (8, 20, 32, 44)]
            elif args.sweep:
                moving = net.get('sta1')
                scenarios = [('start', None, None), ('near_wall', '20,18,0', None),
                             ('weak_spot', '25,18,0', None)]
            else:
                scenarios = [('start', None, None)]
            for scenario, position, attenuation in scenarios:
                if attenuation is not None:
                    wall.update(loss=attenuation, thick_mult=0)
                    apply_walls(topology['walls'])
                    rf = update_wall_links(net, topology)
                    time.sleep(2)
                if position:
                    moving.setPosition(position)
                    if args.wall_snr:
                        rf = update_wall_links(net, topology)
                    time.sleep(2)
                groups = ([('single', [moving], 1), ('concurrent', stations, 1)] if args.sweep
                          else [('single', [station], 1) for station in stations])
                if args.stress:
                    groups.append(('concurrent_4_streams', stations, 4))
                for load, group, streams in groups:
                    metadata = dict(run_id=run_id, wireless_mode=mode, scenario=scenario,
                                    load=load, requested_clients=len(group),
                                    tcp_streams_per_client=streams)
                    rows = measure_group(group, ap_radios, host_ip, args.seconds,
                                         metadata, ports, args.sweep, rf)
                    writer.writerows(rows)
                    output.flush()
                    for row in rows:
                        print(f"{scenario} {load} {row['station']}: {row['status']}", flush=True)
    finally:
        net.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--topology', type=Path, default=DEFAULT_TOPOLOGY)
    parser.add_argument('--output', type=Path,
                        help='CSV to create (default: data/results/wifi_measurements-<time>.csv)')
    parser.add_argument('--seconds', type=int, default=5, help='TCP test duration per station')
    parser.add_argument('--sweep', action='store_true', help='sweep office positions and traffic loads')
    parser.add_argument('--wall-snr', action='store_true',
                        help='send wall-adjusted link SNR to wmediumd during the sweep')
    parser.add_argument('--stress', action='store_true',
                        help='compare four wall losses and three TCP loads at the weak spot')
    parser.add_argument('--repeats', type=int, help='clean network starts (default: 3 for sweep, 1 otherwise)')
    args = parser.parse_args()
    if args.stress:
        args.sweep = args.wall_snr = True
    if args.seconds < 1:
        parser.error('--seconds must be at least 1')
    if args.sweep and args.seconds < 3:
        parser.error('--sweep requires --seconds of at least 3 for overlapping ping and TCP')
    if args.wall_snr and not args.sweep:
        parser.error('--wall-snr requires --sweep')
    repeats = args.repeats if args.repeats is not None else (3 if args.sweep else 1)
    if repeats < 1:
        parser.error('--repeats must be at least 1')
    for program in ('iw', 'ping', 'iperf3', 'ss'):
        if not shutil.which(program):
            parser.error(f'{program} is required')

    topology = load_normalized(args.topology)
    if args.stress and not any(w['name'] == 'wall_bureaux_east' for w in topology.get('walls', [])):
        parser.error('--stress requires wall_bureaux_east in the topology')
    if args.sweep and not any(node['name'] == 'sta1' for node in topology.get('stations', [])):
        parser.error('--sweep requires a station named sta1')
    host = next((node for node in topology.get('hosts', []) if node['name'] == 'h1'), None)
    if not host or not host.get('params', {}).get('ip'):
        parser.error('the topology must define h1 with an IPv4 address')
    host_ip = str(ipaddress.IPv4Interface(host['params']['ip']).ip)
    wireless = topology.setdefault('network', {})
    if args.wall_snr:
        wireless.update(wmediumd=True, interference=False)
        wireless.setdefault('mininet_wifi', {}).setdefault('noise_th', -91)
        if not shutil.which('wmediumd'):
            parser.error('wmediumd is required for --wall-snr')
    mode = 'tc'
    if wireless.get('wmediumd'):
        mode = 'wmediumd_interference' if wireless.get('interference') else 'wmediumd_snr'
    if args.wall_snr:
        mode = 'wmediumd_snr_wall_updates'

    if args.output is None:
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        args.output = RESULTS / f'wifi_measurements-{stamp}.csv'
    makedirs_owned(str(args.output.parent))
    with args.output.open('x', newline='', encoding='utf-8') as output:
        csv.DictWriter(output, fieldnames=FIELDS).writeheader()
    match_owner(str(args.output))          # readable without sudo afterwards
    # Fresh Python processes isolate Mininet-WiFi's module-level mobility state.
    context = multiprocessing.get_context('spawn')
    for _ in range(repeats):
        process = context.Process(target=collect, args=(topology, host_ip, mode, args))
        process.start()
        process.join()
        if process.exitcode:
            raise SystemExit(f'Collection run failed. Partial CSV is at {args.output}')
        process.close()
    print(f'Wrote {args.output}')


if __name__ == '__main__':
    main()
