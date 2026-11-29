#!/usr/bin/env python3
"""Train and evaluate a Wi-Fi poor-service classifier from collector CSV data."""

import argparse
import csv
import math
from pathlib import Path


FEATURES = ('modeled_rssi_dbm', 'requested_clients', 'tcp_streams_per_client')
BASELINE_RSSI = -72.0


def load_samples(path, target_mbps):
    features, labels, runs = [], [], []
    skipped = 0
    with path.open(newline='', encoding='utf-8') as source:
        reader = csv.DictReader(source)
        required = {*FEATURES, 'run_id', 'status', 'tcp_mbps'}
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f'missing CSV columns: {", ".join(sorted(missing))}')
        for row in reader:
            try:
                if row['status'] not in ('ok', 'disconnected') or not row['run_id']:
                    raise ValueError
                values = [float(row[name]) for name in FEATURES]
                throughput = 0.0 if row['status'] == 'disconnected' else float(row['tcp_mbps'])
                if not all(math.isfinite(value) for value in (*values, throughput)):
                    raise ValueError
            except (TypeError, ValueError):
                skipped += 1
                continue
            features.append(values)
            labels.append(int(row['status'] == 'disconnected' or throughput < target_mbps))
            runs.append(row['run_id'])
    return features, labels, runs, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv', type=Path)
    parser.add_argument('--target-mbps', type=float, default=10.0,
                        help='minimum acceptable TCP throughput (default: 10)')
    parser.add_argument('--model-output', type=Path, help='optional trained model file')
    args = parser.parse_args()
    if not math.isfinite(args.target_mbps) or args.target_mbps <= 0:
        parser.error('--target-mbps must be a finite positive number')

    try:
        import joblib
        import numpy as np
        from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score
        from sklearn.model_selection import LeaveOneGroupOut
        from sklearn.tree import DecisionTreeClassifier, export_text
    except ImportError:
        parser.exit(1, 'Install the model dependencies with: python3 -m pip install scikit-learn\n')

    try:
        samples, outcomes, runs, skipped = load_samples(args.csv, args.target_mbps)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if len(set(runs)) < 2 or len(set(outcomes)) < 2:
        parser.error('evaluation requires at least two run IDs and both service outcomes')

    x, y, groups = np.array(samples), np.array(outcomes), np.array(runs)
    baseline = (x[:, 0] < BASELINE_RSSI).astype(int)
    predictions = np.empty(len(y), dtype=int)
    model = DecisionTreeClassifier(max_depth=3, min_samples_leaf=3, random_state=0)
    print(f'{len(y)} rows, {len(set(runs))} starts, {int(y.sum())} poor-service rows, {skipped} skipped')
    print(f'Poor service = disconnected or TCP below {args.target_mbps:g} Mbps')
    for train, test in LeaveOneGroupOut().split(x, y, groups):
        if len(set(y[train])) < 2 or len(set(y[test])) < 2:
            parser.error('each held-out start and its training set must include both outcomes')
        model.fit(x[train], y[train])
        predictions[test] = model.predict(x[test])
        print(f'Run {groups[test[0]]}: '
              f'RSSI F1 {f1_score(y[test], baseline[test], zero_division=0):.3f}, '
              f'tree F1 {f1_score(y[test], predictions[test], zero_division=0):.3f}')

    for name, results in ((f'RSSI < {BASELINE_RSSI:g} dBm', baseline), ('Decision tree', predictions)):
        tn, fp, fn, tp = confusion_matrix(y, results, labels=[0, 1]).ravel()
        print(f'{name}: F1 {f1_score(y, results, zero_division=0):.3f}, '
              f'balanced accuracy {balanced_accuracy_score(y, results):.3f}, '
              f'TN={tn} FP={fp} FN={fn} TP={tp}')

    model.fit(x, y)
    print('\nTree fitted on all rows after evaluation')
    print(export_text(model, feature_names=list(FEATURES)), end='')
    if args.model_output:
        with args.model_output.open('xb') as output:
            joblib.dump({'model': model, 'features': FEATURES,
                         'target_mbps': args.target_mbps}, output)
        print(f'Wrote {args.model_output}')


if __name__ == '__main__':
    main()
