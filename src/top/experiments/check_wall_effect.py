#!/usr/bin/env python3
"""Compare 0 dB and 8 dB wall attenuation on one live wmediumd SNR link."""

# Experiments live in src/top/experiments/; the shared code is in src/top/libs.
import sys
from pathlib import Path
TOP = Path(__file__).resolve().parents[1]                  # src/top
if str(TOP) not in sys.path:
    sys.path.insert(1, str(TOP))

import argparse
from copy import deepcopy
import json
import time

from collect_wifi import DEFAULT_TOPOLOGY, measure_ping, send_wall_snr
from libs.connectivity import connected_bssid, run_command
from libs.custom_edit import apply_walls, build_network, load_normalized, _retry_wifi_association


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    topology = load_normalized(DEFAULT_TOPOLOGY)
    topology['accessPoints'] = [ap for ap in topology['accessPoints'] if ap['name'] == 'ap1']
    topology['stations'] = [sta for sta in topology['stations'] if sta['name'] == 'sta1']
    topology['stations'][0]['params']['position'] = '25,18,0'
    topology['links'] = [
        link for link in topology['links']
        if {link['node1'], link['node2']} <= {'sta1', 'ap1', 's1', 'h1'}
    ]
    topology['start'] = {'ap1': [], 's1': []}
    topology['network'].update(wmediumd=True, interference=False)
    noise_dbm = topology['network']['mininet_wifi']['noise_th']
    h1 = next((h for h in topology['hosts'] if h['name'] == 'h1'), None)
    if h1 is None or not h1['params'].get('ip'):
        raise SystemExit('The office topology must define h1 with an IPv4 address.')
    host_ip = h1['params']['ip'].split('/')[0]

    net = build_network(topology, validate=False)
    try:
        sta, ap = net.get('sta1', 'ap1')
        radio, ap_radio = sta.wintfs[0], ap.wintfs[0]
        link_command = ['iw', 'dev', radio.name, 'link']
        results = []
        for trial, attenuation in enumerate((0, 8, 8, 0), 1):
            walls = deepcopy(topology['walls'])
            wall = next(w for w in walls if w['name'] == 'wall_bureaux_east')
            wall['loss'] = attenuation
            apply_walls(walls)
            rssi, snr = send_wall_snr(sta, ap, radio, ap_radio, noise_dbm)
            if connected_bssid(run_command(link_command, 3, sta)) is None:
                _retry_wifi_association(net, topology['links'])
            if trial == 1:
                # Establish forwarding and ARP before collecting timed samples.
                for attempt in range(10):
                    try:
                        run_command(['ping', '-n', '-c', '1', '-W', '1', host_ip],
                                    2, sta)
                        break
                    except (OSError, RuntimeError):
                        time.sleep(0.25)
                else:
                    raise SystemExit('The link did not pass the initial reachability probe.')
            time.sleep(1)
            ping, ping_error = measure_ping(sta, host_ip)
            link = run_command(link_command, 3, sta)
            result = dict(trial=trial, wall_db=attenuation, modeled_rssi_dbm=rssi, sent_snr_db=snr,
                          associated=connected_bssid(link) == ap_radio.mac.lower(),
                          **ping)
            if ping_error:
                result['ping_error'] = ping_error
            result['iw_signal'] = next(
                (line.strip() for line in link.splitlines() if line.strip().startswith('signal:')), None)
            results.append(result)
            print(json.dumps(result), flush=True)
        if not all(r['associated'] and 'ping_loss_pct' in r for r in results):
            raise SystemExit('The live comparison was incomplete. Check association and ping above.')
        if results[0]['sent_snr_db'] - results[1]['sent_snr_db'] != 8:
            raise SystemExit('The SNR sent to wmediumd did not drop by 8 dB.')
    finally:
        net.stop()


if __name__ == '__main__':
    main()
