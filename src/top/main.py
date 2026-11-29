#!/usr/bin/env python3
from pathlib import Path

from mn_wifi.net import Mininet_wifi
from mn_wifi.cli import CLI
from libs.custom_gui import WifiGUI

import json
import os
HERE = Path(__file__).resolve().parent
USER_TOPOLOGY = HERE / "data" / "topology.json"      # yours, local (editor)
EXAMPLE_TOPOLOGY = HERE / "resources" / "topology.json"
TOPOLOGY_FILE = USER_TOPOLOGY if USER_TOPOLOGY.exists() else EXAMPLE_TOPOLOGY

def default_topology_test(net : Mininet_wifi):
    ap1 = net.addAccessPoint('ap1', ssid='lab', mode='g', channel='1',
                             position='30,50,0', range=40)
    ap2 = net.addAccessPoint('ap2', ssid='lab', mode='g', channel='6',
                             position='90,50,0', range=40)
    sta1 = net.addStation('sta1', ip='10.0.0.1/8', position='20,40,0')
    sta2 = net.addStation('sta2', ip='10.0.0.2/8', position='40,60,0')
    sta3 = net.addStation('sta3', ip='10.0.0.3/8', position='95,55,0')
    h1 = net.addHost('h1', ip='10.0.0.10/8', position='120,50,0')
    c0 = net.addController('c0')

    net.setPropagationModel(model='logDistance', exp=3)
    configure = getattr(net, 'configureNodes', None) or net.configureWifiNodes
    configure()

    net.addLink(ap1, ap2)      # wired backbone between the APs (dots!)
    net.addLink(ap2, h1)       # a wired host behind ap2

    net.build()
    c0.start()
    from libs.custom_edit import wait_for_controllers
    wait_for_controllers([c0])
    ap1.start([c0])
    ap2.start([c0])


def json_topology(json_file, validate=None):
    """(net, data): the network built by the editor's builder (no second
    loader to maintain) and the normalized topology it came from."""
    from libs.custom_edit import build_network, load_normalized
    data = load_normalized(json_file)
    return build_network(data, validate=validate), data


def topology(json_file=TOPOLOGY_FILE, validate=None, api=True):
    net = None
    gui = None
    server = None
    data = None
    try:
        if os.path.exists(json_file):
            net, data = json_topology(json_file, validate)
        else:
            from libs.custom_edit import install_wifi_fixes
            install_wifi_fixes()
            net = Mininet_wifi()
            default_topology_test(net)
            from libs.connectivity import validate_network
            fallback = {
                'stations': [{'name': 'sta%d' % i, 'params': {'ip': '10.0.0.%d/8' % i}}
                             for i in (1, 2, 3)],
                'hosts': [{'name': 'h1', 'params': {'ip': '10.0.0.10/8'}}],
                'accessPoints': [{'name': name} for name in ('ap1', 'ap2')],
                'links': [{'type': 'wired', 'node1': a, 'node2': b}
                          for a, b in (('ap1', 'ap2'), ('ap2', 'h1'))],
                'start': {'ap1': ['c0'], 'ap2': ['c0']}}
            validate_network(net, fallback, validate)
        gui = WifiGUI(net)
        if os.path.exists(json_file):
            gui.load_json(json_file, apply_walls=False)
        if api:
            # The simulator as a library: outside modules list and control
            # this simulation with the id and key printed here and shown
            # in the viewer (src/top/libs/simapi/client.py).
            from libs.simapi import serve
            server = serve(net, gui=gui, data=data,
                           topology=json_file if data is not None else '')
        gui.start()
        CLI(net)
    finally:
        if server:
            server.stop()
        if gui:
            gui.stop()
        if net:
            net.stop()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--topology', type=Path, default=TOPOLOGY_FILE)
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument('--validate-connectivity', dest='validate', action='store_true')
    flags.add_argument('--no-validate-connectivity', dest='validate', action='store_false')
    parser.add_argument('--no-api', dest='api', action='store_false',
                        help='do not start the simulator API (simapi)')
    parser.set_defaults(validate=None)
    args = parser.parse_args()
    topology(args.topology, args.validate, args.api)
