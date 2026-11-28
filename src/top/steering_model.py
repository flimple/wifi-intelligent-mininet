"""Score the two office steering candidates with exported decision-tree rules."""

import json
import math
import struct


CANDIDATES = ('ap1', 'ap6')
FEATURES = (
    'candidate_modeled_rssi_dbm',
    'candidate_freq_mhz',
    'requested_clients',
    'candidate_ap_traffic',
    'candidate_channel_traffic',
)


def load_rules(path):
    with path.open(encoding='utf-8') as source:
        artifact = json.load(source)
    if artifact['features'] != list(FEATURES):
        raise ValueError('unexpected steering model features')
    nodes = artifact['nodes']
    if not isinstance(nodes, list) or not nodes:
        raise ValueError('missing steering model nodes')
    for index, node in enumerate(nodes):
        if isinstance(node, (int, float)) and 0 <= node <= 1:
            continue
        if not isinstance(node, list) or len(node) != 4:
            raise ValueError(f'invalid steering node {index}')
        feature, threshold, left, right = node
        if (type(feature) is not int or not 0 <= feature < len(FEATURES)
                or not isinstance(threshold, (int, float)) or not math.isfinite(threshold)
                or any(type(child) is not int or not index < child < len(nodes)
                       for child in (left, right))):
            raise ValueError(f'invalid steering node {index}')
    return nodes


def predict_risk(nodes, features):
    node = nodes[0]
    while isinstance(node, list):
        feature, threshold, left, right = node
        value = struct.unpack('f', struct.pack('f', features[feature]))[0]
        node = nodes[left if value <= threshold else right]
    return node


def choose_ap(nodes, signals, background_aps, frequencies):
    risks = {}
    for ap in CANDIDATES:
        if ap not in signals:
            continue
        rssi, frequency = signals[ap]
        features = (
            rssi, frequency, 1 + len(background_aps), 1 + background_aps.count(ap),
            1 + sum(frequencies[background] == frequency for background in background_aps),
        )
        risks[ap] = predict_risk(nodes, features)
    selected = min(risks, key=lambda ap: (risks[ap], -signals[ap][0], ap != 'ap6'))
    return selected, risks
