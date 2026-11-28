#!/usr/bin/env python3
"""Train an AP steering decision tree and evaluate it on paired holdout trials."""

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean


FEATURES = (
    'candidate_modeled_rssi_dbm',
    'candidate_freq_mhz',
    'requested_clients',
    'candidate_ap_traffic',
    'candidate_channel_traffic',
)
CANDIDATES = {'ap1', 'ap6'}


def load_pairs(path, split):
    pairs = defaultdict(list)
    with path.open(newline='', encoding='utf-8') as source:
        for row in csv.DictReader(source):
            if row['is_probe'] != '1':
                continue
            if row['point_set'] != split or not row['run_id'] or not row['pair_id']:
                raise ValueError(f'{path}: unexpected split or missing trial identifier')
            pairs[row['run_id'], row['pair_id']].append(row)

    usable = []
    for pair in pairs.values():
        if len(pair) != 2 or {row['candidate_ap'] for row in pair} != CANDIDATES:
            continue
        if any(row['candidate_in_range'] != '1' or row['background_valid'] != '1'
               or row['poor_service'] not in ('0', '1')
               or row['status'] not in ('ok', 'disconnected')
               or (row['status'] == 'ok' and row['ap'] != row['candidate_ap'])
               for row in pair):
            continue
        for key in ('x', 'y', 'z', 'requested_clients', 'traffic_profile'):
            if pair[0][key] != pair[1][key]:
                raise ValueError(f'{path}: paired trials differ in {key}')
        if not all(math.isfinite(float(row[name])) for row in pair for name in FEATURES):
            raise ValueError(f'{path}: nonfinite candidate feature')
        usable.append(pair)
    if not usable:
        raise ValueError(f'{path}: no usable AP pairs')
    print(f'{path}: {len(usable)}/{len(pairs)} usable pairs')
    return usable


def feature_values(row):
    return [float(row[name]) for name in FEATURES]


def throughput(row):
    return 0.0 if row['status'] == 'disconnected' else float(row['tcp_mbps'])


def strongest_key(row):
    return float(row['candidate_modeled_rssi_dbm']), row['candidate_ap'] == 'ap6'


def evaluate(model, pairs):
    picks = defaultdict(list)
    for pair in pairs:
        risks = model.predict_proba([feature_values(row) for row in pair])[:, 1]
        selected = max(zip(pair, risks), key=lambda item: (-item[1], *strongest_key(item[0])))[0]
        picks['Decision tree'].append(selected)
        picks['Strongest signal'].append(max(pair, key=strongest_key))
        picks['Always ap6'].append(next(row for row in pair if row['candidate_ap'] == 'ap6'))
        picks['Least AP load'].append(max(
            pair, key=lambda row: (-int(row['candidate_ap_traffic']), *strongest_key(row))))
    for policy, rows in picks.items():
        poor = sum(int(row['poor_service']) for row in rows)
        average = mean(map(throughput, rows))
        ap1 = sum(row['candidate_ap'] == 'ap1' for row in rows)
        print(f'{policy:16} {poor:2}/{len(rows)} poor service, '
              f'{average:5.2f} Mbit/s mean, {ap1:2} ap1 picks')


def export_rules(model, path):
    tree = model.tree_
    nodes = []
    for index, left in enumerate(tree.children_left):
        if left == -1:
            counts = tree.value[index, 0]
            nodes.append(float(counts[1] / counts.sum()))
        else:
            nodes.append([int(tree.feature[index]), float(tree.threshold[index]),
                          int(left), int(tree.children_right[index])])
    with path.open('x', encoding='utf-8') as output:
        json.dump({'features': FEATURES, 'nodes': nodes}, output, indent=2)
        output.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('train', type=Path)
    parser.add_argument('holdout', type=Path)
    parser.add_argument('--model-output', type=Path, required=True)
    parser.add_argument('--rules-output', type=Path, help='export decision rules for Mininet')
    args = parser.parse_args()

    try:
        import joblib
        from sklearn.tree import DecisionTreeClassifier
    except ImportError:
        parser.exit(1, 'Install scikit-learn in the training environment.\n')

    try:
        train = load_pairs(args.train, 'training')
        holdout = load_pairs(args.holdout, 'holdout')
        train_rows = [row for pair in train for row in pair]
        test_rows = [row for pair in holdout for row in pair]
        if {row['run_id'] for row in train_rows} & {row['run_id'] for row in test_rows}:
            raise ValueError('training and holdout runs overlap')
        train_points = {tuple(float(row[key]) for key in ('x', 'y', 'z')) for row in train_rows}
        test_points = {tuple(float(row[key]) for key in ('x', 'y', 'z')) for row in test_rows}
        if train_points & test_points:
            raise ValueError('training and holdout positions overlap')

        outcomes = [int(row['poor_service']) for row in train_rows]
        if set(outcomes) != {0, 1}:
            raise ValueError('training requires both service outcomes')
        model = DecisionTreeClassifier(max_depth=3, min_samples_leaf=3, random_state=0)
        model.fit([feature_values(row) for row in train_rows], outcomes)
        evaluate(model, holdout)
        with args.model_output.open('xb') as output:
            joblib.dump({'model': model, 'features': FEATURES, 'target_mbps': 10.0}, output)
        print(f'Wrote {args.model_output}')
        if args.rules_output:
            export_rules(model, args.rules_output)
            print(f'Wrote {args.rules_output}')
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
