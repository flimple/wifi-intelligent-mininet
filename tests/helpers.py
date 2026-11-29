"""Shared test helpers: fakes for Mininet / Mininet-WiFi, the office
topology, the viewer module loaded by path, display detection.
Owned by the merger (shared path)."""
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.top.libs import custom_gui as connectivity
from src.top.libs import custom_edit
from src.top.libs import custom_gui as fsutil
from src.top.libs import custom_gui as ui_common

# unit tests use fake networks: never wait for Wi-Fi / DHCP to settle
connectivity.WIFI_SETTLE = 0
from src.top.libs import custom_gui as walls

ROOT = Path(__file__).resolve().parents[1]
OFFICE = ROOT / 'src/top/resources/office_baseline.json'

spec = importlib.util.spec_from_file_location('custom_gui_fixes',
                                              ROOT / 'src/top/libs/custom_gui.py')
gui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gui)


# --------------------------------------------------------------- fakes ----


class FakePropagationModel:
    def __init__(self, intf, apintf, dist=0):
        self.rssi = -40.0


def fake_mininet(fail=None):
    """sys.modules entries for a fake Mininet / Mininet-WiFi. ``fail`` names
    the step that raises ('link', 'build' or 'start')."""
    created = []

    class Node:
        def __init__(self, name, **params):
            self.name, self.params = name, params

        def start(self, controllers=()):
            if fail == 'start':
                raise RuntimeError('start failed')

    class Net:
        def __init__(self, **kw):
            self.kw, self.stopped = kw, False
            self.controllers, self.stations, self.cars = [], [], []
            created.append(self)

        def _add(self, name, **params):
            return Node(name, **params)
        addStation = addAccessPoint = addHost = addSwitch = addCar = _add

        def addController(self, name, **params):
            node = Node(name, **params)
            self.controllers.append(node)
            return node

        def configureNodes(self):
            pass

        def setPropagationModel(self, **kw):
            pass

        def addLink(self, *a, **kw):
            if fail == 'link':
                raise RuntimeError('link failed')

        def build(self):
            if fail == 'build':
                raise RuntimeError('build failed')

        def stop(self):
            self.stopped = True

    def module(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        return m
    classes = dict((n, type(n, (), {})) for n in (
        'Controller', 'RemoteController', 'OVSController', 'OVSKernelSwitch',
        'OVSSwitch', 'UserSwitch', 'OVSKernelAP', 'UserAP'))
    pm = type('PropagationModel', (FakePropagationModel,), {})
    mods = {
        'mininet': module('mininet'),
        'mininet.node': module('mininet.node', **classes),
        'mininet.link': module('mininet.link', TCLink=object),
        'mininet.log': module('mininet.log', info=lambda *a: None),
        'mn_wifi': module('mn_wifi'),
        'mn_wifi.net': module('mn_wifi.net', Mininet_wifi=Net),
        'mn_wifi.node': module('mn_wifi.node', OVSKernelAP=classes['OVSKernelAP'],
                               UserAP=classes['UserAP']),
        'mn_wifi.link': module('mn_wifi.link', wmediumd=object(), adhoc=object(),
                               mesh=object()),
        'mn_wifi.wmediumdConnector': module('mn_wifi.wmediumdConnector',
                                            interference=object()),
        'mn_wifi.propagationModels': module('mn_wifi.propagationModels',
                                            PropagationModel=pm),
    }
    return mods, created


def small_topology():
    return {
        'network': {'wmediumd': False},
        'accessPoints': [{'name': 'ap1', 'params': {'cls': 'OVSKernelAP'}}],
        'hosts': [{'name': 'h1', 'params': {'ip': '10.0.0.1/24'}}],
        'controllers': [{'name': 'c0', 'params': {'controller': 'Controller'}}],
        'links': [{'type': 'wired', 'node1': 'ap1', 'node2': 'h1'}],
        'start': {'ap1': ['c0']},
    }


def _display():
    try:
        import tkinter
        tkinter.Tk().destroy()
        return True
    except Exception:
        return False
