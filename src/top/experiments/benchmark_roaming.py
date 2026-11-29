#!/usr/bin/env python3
"""Run paired WPA-EAP and FT-EAP comparisons in the enterprise office."""

# Experiments live in src/top/experiments/; the shared code is in src/top/libs.
import sys
from pathlib import Path
TOP = Path(__file__).resolve().parents[1]                  # src/top
if str(TOP) not in sys.path:
    sys.path.insert(1, str(TOP))

import argparse
import csv
import os
from pathlib import Path
import re
from statistics import median
import subprocess
import sys

from libs.fsutil import makedirs_owned, match_owner


METHODS = ('wpa-eap', 'ft')
SCENARIOS = ('across-office', 'cross-band')
METRICS = ('reassociation_ms', 'ping_gap_ms', 'missed_replies')
FIELDS = ('scenario', 'pair', 'order', 'method', 'status', 'exit_code', *METRICS, 'log')
TIMING = re.compile(r'^Roam request to completed reassociation: ([\d.]+) ms$', re.MULTILINE)
PING = re.compile(
    r'^Longest ping reply gap during handoff: (\d+) ms '
    r'\(100 ms probe interval\), (\d+) missed replies$', re.MULTILINE
)


def extract_metrics(log):
    timing, ping = TIMING.search(log), PING.search(log)
    if timing and ping:
        return dict(reassociation_ms=float(timing[1]), ping_gap_ms=int(ping[1]),
                    missed_replies=int(ping[2]))
    return {}


def summarize(scenario, rows):
    print(f'\n{scenario}')
    for method in METHODS:
        attempts = [row for row in rows if row['method'] == method]
        passed = [row for row in attempts if row['status'] == 'pass']
        print(f'  {method}: {len(passed)}/{len(attempts)} passed')
        if passed:
            for metric in METRICS:
                values = [row[metric] for row in passed]
                print(f'    {metric}: median {median(values):g}, max {max(values):g}')

    controls = {row['pair']: row for row in rows
                if row['status'] == 'pass' and row['method'] == 'wpa-eap'}
    pairs = [(controls[row['pair']], row) for row in rows
             if row['status'] == 'pass' and row['method'] == 'ft' and row['pair'] in controls]
    if pairs:
        print(f'  Median paired difference (FT minus WPA-EAP, {len(pairs)} complete pairs)')
        for metric in METRICS:
            print(f'    {metric}: {median(ft[metric] - control[metric] for control, ft in pairs):+g}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pairs', type=int, default=5, help='pairs per scenario (default: 5)')
    parser.add_argument('--scenario', choices=SCENARIOS, help='run only one path')
    parser.add_argument('--output', required=True, type=Path,
                        help='new directory for CSV and logs; a bare name goes in data/results/')
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error('--pairs must be at least 1')
    if os.geteuid() != 0:
        parser.error('run with sudo to start Mininet-WiFi')
    if args.output.parent == Path('.') and not args.output.is_absolute():
        args.output = TOP / 'data' / 'results' / args.output
    makedirs_owned(str(args.output.parent))
    try:
        args.output.mkdir(mode=0o700)
    except OSError as exc:
        parser.error(str(exc))
    match_owner(str(args.output))          # results readable without sudo

    script = Path(__file__).with_name('check_enterprise.py')
    rows = []
    with (args.output / 'results.csv').open('x', newline='') as output:
        match_owner(str(args.output / 'results.csv'))
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        for scenario in ((args.scenario,) if args.scenario else SCENARIOS):
            scenario_rows = []
            for pair in range(1, args.pairs + 1):
                methods = METHODS if (pair + SCENARIOS.index(scenario)) % 2 else METHODS[::-1]
                for order, method in enumerate(methods, start=1):
                    name = f'{scenario}-{pair:02d}-{method}.log'
                    print(f'{scenario} pair {pair}/{args.pairs}: {method}', flush=True)
                    command = [sys.executable, str(script), '--office', '--roam-scenario',
                               scenario, '--roam-policy', 'directed', '--roam-method', method]
                    log = args.output / name
                    with log.open('x') as stream:
                        match_owner(str(log))
                        result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT)
                    metrics = extract_metrics(log.read_text(errors='replace'))
                    status = 'failed' if result.returncode else ('pass' if metrics else 'missing_metrics')
                    row = dict(scenario=scenario, pair=pair, order=order, method=method,
                               status=status, exit_code=result.returncode, log=name, **metrics)
                    scenario_rows.append(row)
                    writer.writerow(row)
                    output.flush()
                    print(f'  {status} ({name})', flush=True)
            summarize(scenario, scenario_rows)
            rows.extend(scenario_rows)
    print(f'\nResults saved to {args.output / "results.csv"}')
    return int(any(row['status'] != 'pass' for row in rows))


if __name__ == '__main__':
    sys.exit(main())
