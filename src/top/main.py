#!/usr/bin/env python3
"""Run the simulation of a topology made in the editor.

Started by the launcher (mininet-launcher) as root. The topology is the one
chosen in the launcher, else data/topology.json (the editor's default
save), else the example in resources/.
"""
import configparser
import os

from mn_wifi.cli import CLI

from libs.custom_edit import build_network, load_normalized
from libs.custom_gui import WifiGUI
from libs.simapi import serve

HERE = os.path.dirname(os.path.abspath(__file__))


def topology_file():
    ini = configparser.ConfigParser()
    ini.read(os.path.join(HERE, 'profile', 'launcher.ini'))
    for path in (ini.get('run', 'topology', fallback=''),
                 os.path.join(HERE, 'data', 'topology.json'),
                 os.path.join(HERE, 'resources', 'topology.json')):
        if path and os.path.isfile(path):
            return path


def topology():
    path = topology_file()
    data = load_normalized(path)
    net = build_network(data)
    gui = server = None
    try:
        gui = WifiGUI(net)
        gui.load_json(path, apply_walls=False)      # build_network did it
        server = serve(net, gui=gui, data=data, topology=path)
        gui.start()
        CLI(net)
    finally:
        if server:
            server.stop()
        if gui:
            gui.stop()
        net.stop()


if __name__ == '__main__':
    topology()
