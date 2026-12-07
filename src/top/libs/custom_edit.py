"""
custom_edit.py  -  MiniEdit-style topology editor for Mininet-WiFi

Same look as custom_gui.py (pure Tkinter, no matplotlib), but it is an
EDITOR: no simulation, no animation. You draw the network, set every
parameter, and save a file that Mininet-WiFi can run.

    sudo apt install python3-tk        (if Tkinter is missing; Arch: tk)

What you get
  - Start page (no file given): blank network, open, recent files (also
    File > Recent files), recovery copy. Auto-save (Home tab): saves the
    open file every couple of minutes, or a recovery copy when untitled
  - profile/editor.ini next to this file keeps your options (toggles,
    theme, window, ribbon, recent files, navigation, quality...); the
    topology file keeps the camera ('view.last'), saved by itself when the
    camera stops moving and when you close - custom_gui.py reads it too
  - Network tab: Auto-configure (unique IPs, non-overlapping channels,
    one SSID, controller or standalone APs, cables between APs, hosts
    wired, AP ranges), Random topology (APs, stations, cars, hosts, a
    building with rooms), Check network (what would stop the simulation)
  - Navigation for mouse, touchpad (two-finger scroll pans, Ctrl+scroll
    zooms, Shift+scroll rotates) and keyboard (arrows, Shift+arrows, + / -,
    Home), on-screen camera buttons, right-click / two-finger-tap menus,
    Ctrl+arrows move the selection, Ctrl+K command palette, F1 controls
  - Settings tab: input (mouse / touchpad), quality (auto / high /
    balanced / low, for slow computers), frame time, UI size, dark mode
  - Device presets (data/presets/<type>/*.json next to this file): save a
    device's configuration (Inspector > Save config as preset), choose it
    when placing a new device, apply it to one or all devices of a type,
    copy a configuration from the devices list
  - Duplicate any selection (Ctrl+D): devices, walls, pictures
  - Show / hide the links (View tab)
  - Word-like ribbon: Home / Insert / Walls / Picture / View tabs with
    captioned groups; collapse it (button on the right, double-click a
    tab, Ctrl+F1). Dark mode (View tab), shared with custom_gui.py
  - Devices list (Home tab or D) in a git-graph style: go to, inspect,
    re-link (Wi-Fi to another AP, wired links, remove links), lock, delete
  - Lock any device, wall or picture (Ctrl+L or Inspector): locked items
    cannot be clicked or moved; double-click still inspects them
  - Devices can never be placed or dragged inside a wall
  - Range: drag the diamond handle on a selected device's range circle,
    or type any value next to the range slider (Home tab)
  - Picture tools (Picture tab + Inspector): rotate 90, flip, crop,
    brightness / contrast / saturation, grayscale, invert, white to
    transparent, fit to network (non-destructive, saved in the file)
  - RSSI values in the editor are estimates (log-distance model + walls);
    the real RSSI is simulated by Mininet-WiFi and shown in custom_gui.py
  - 3D view you can rotate, pan and zoom, plus a flat top view
  - Menu bar (File / Edit / Insert / View / Help) and a toolbar of
    captioned groups (FILE, EDIT, DEVICES, CONNECT, PICTURE, VIEW, SHOW,
    RANGE) that wraps onto more rows when the window is narrow
  - Place access points, stations, cars, hosts, switches and controllers;
    connect them with links: wired cable, Wi-Fi (station/car -> AP),
    ad-hoc and mesh (station <-> station)
  - AP client badges: each AP shows how many devices are connected to it
    (Wi-Fi links + stations that would auto-associate because they are in
    its range). Details in the tooltip and in the Inspector
  - Walls: BUILD > Wall, drag a zone on the ground, then set its
    properties (material concrete / brick / wood / drywall / glass / metal
    with preset dB loss, or custom loss + color; height: 0 = flat 2D wall,
    > 0 = 3D wall; base Z for upper floors). Select a wall to move it,
    stretch its ends, change thickness, rotate it or drag its height;
    Ctrl+D duplicates, Del deletes. Each wall crossed subtracts its loss
    from the RSSI: in the editor's estimates (labels, AP clients) and in
    the simulation (tc mode and wmediumd SNR mode - wmediumd interference
    mode computes signals itself and cannot see walls)
  - WALLS > camera: walls always visible, front walls transparent, front
    walls cut down (like building games), or outlines. SHOW > Walls hides
    them. SHOW > Ranges > outline only draws just the range boundaries
  - Pictures (floor plans, maps): Insert > Picture, then drag to move,
    corner squares to scale, round handle to rotate; Inspector sets
    position, floor height, width, rotation, opacity, visible, locked.
    Needs Pillow (Ubuntu: sudo apt install python3-pil python3-pil.imagetk;
    Arch: sudo pacman -S python-pillow).
    Pictures are saved in the JSON (editor section) and ignored by Mininet
  - Range sphere / circle for every wireless node, and a range slider
  - Click a device: it gets local X / Y / Z axes. Drag an arrow to move the
    device along that axis only. Drag the device itself to move it on the
    ground plane, Shift + drag to change its height
  - "Inspector" button: a window that edits everything about the selected
    device or link (name, position, range, band, channel, mode, tx power,
    antenna, IP / MAC, security, OpenFlow, controller, link bw/delay...).
    With nothing selected it edits the network-wide settings (propagation
    model, wmediumd, association control, IP base...)
  - Labels with channel / band / range, undo / redo, snap to grid

Files
  Save asks which format to write:
    normalized  JSON whose "params" are exactly the keyword arguments of
                Mininet-WiFi:  net.addAccessPoint(name, **params) ...
                Ready to run, nothing to interpret.
    custom      JSON grouped by topic (radio / addressing / security /
                openflow ...), typed values, every field present (null when
                unset). Meant for your own interpreter.
  Export .py writes a stand-alone Mininet-WiFi script.
  Both JSON formats can be opened again in the editor.

Usage
  python3 custom_edit.py                          open the editor
  python3 custom_edit.py topo.json                open a file in the editor
  (simulate it from the launcher: Topology > Change..., then Simulate)
  python3 custom_edit.py --export topo.json out.py
                                                convert a file to a script

  With your own devices (net.addStation... in your main) and the viewer:
      from custom_gui import WifiGUI
      gui = WifiGUI(net)
      gui.load_json('topo.json')     # walls + pictures from this editor
      net.build(); gui.start()

  From your own script:
      from custom_edit import load_normalized, build_network
      net = build_network(load_normalized('topo.json'))   # built + started
      CLI(net); net.stop()

Mouse & keys
  click a device ........... select it (shows its local axes)
  drag a device ............ move it on the ground    Shift + drag .. height
  drag an axis arrow ....... move along X, Y or Z only
  drag empty space ......... rotate        right-drag ..... pan
  mouse wheel .............. zoom          double-click ... inspector / fit
  AP / Station / ... tool .. click the grid to place a device
  Link tool ................ drag from one device to another
  picture .................. drag: move   corners: scale   round: rotate
  Wall tool ................ drag a zone; selected wall: drag = move,
                             ends = length, side = thickness, round =
                             rotate, blue diamond = height
  Del delete   Esc select tool   I inspector   L link tool   P picture
  W wall tool   Ctrl+D duplicate wall
  T top view   3 3D view   F fit   Ctrl+Z / Ctrl+Y undo / redo
  Ctrl+S save  Ctrl+Shift+S save as  Ctrl+O open  Ctrl+N new  Ctrl+E export
"""
import ast
import copy
import datetime
import ipaddress
import json
import keyword
import math
import os
import pprint
import re
import sys
import time
import typing

try:                                    # imported as a package (libs.*)
    from .custom_gui import (
        _BG_KEYS, _BG_OPTS, _CamSaver, _FG_KEYS, _FG_OPTS, _FlowBar, _Hint,
        _in_poly, _LongPress, _mix, _NavPad, _nice_step, _norm_col, _NoShift,
        _Palette, _poly_overlap, _Ribbon, _touchpad, _TreePanel, _wheel_steps,
        APP_DIR, apply_camera, apply_pic_edits, apply_sections, apply_theme,
        apply_ui_scale, apply_walls, atomic_write, bind_navigation, build_tree,
        C, cam_pan, cam_rotate, cam_zoom, camera_state, connected_bssid,
        Declutter, detail_level, DeviceCommands, DHCP_SERVERS, draw_icon,
        editor_steps, fade_in, Firewall, DevicePort, flat_button, FONT, FONT_BOLD,
        FONT_SMALL, Guide, key_of, KIND_RANK, LABEL_MODES, label_of, LANE_COL,
        load_prefs, makedirs_owned, match_owner, Motion, NAV_ACTIONS, NAV_HELP,
        nav_key, NAV_MODES, NAV_TIPS, on_screen, open_db, open_preview,
        parse_intent, parse_options, path_length, Perf, PIC_EDIT_DEFAULTS,
        PIC_EDIT_KEYS, pic_edits_key, PITCH_MAX, plan_path, PortVlan,
        PREFS_PATH, Properties, QUALITY, QUALITY_LABELS, QUALITY_ORDER,
        random_routine, run_command, sample, save_prefs, scroll_event, smooth_corners, cable_route, cable_path, polyline_middle,
        show_help, smooth_camera, Ssid, StationCredentials, style_ttk, THEMES,
        TitleBar, APP_CLASS, APP_VERSION, popup_menu, set_app_icon, service_icons, vlan_tag, draw_vlan_tag, tag_point, SERVICE_NAMES, host_services, install_wmediumd_bss, startup_progress, saved_geometry, cleanup_leftovers, dhcp_device_conflicts, dhcp_station_names, dhcp_vlan_names, ssid_records, station_ssid, Toasts, TOP_LEVEL_KEYS, TopologyExtras, typing_in, UI_SCALES,
        validate_network, wall_contains_point, wall_corners, wall_crossed,
        wall_db, wall_loss, WALL_MODES, wall_zrange, walls_overlap, write_view)
except ImportError:                     # libs/ on sys.path
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from custom_gui import (
        _BG_KEYS, _BG_OPTS, _CamSaver, _FG_KEYS, _FG_OPTS, _FlowBar, _Hint,
        _in_poly, _LongPress, _mix, _NavPad, _nice_step, _norm_col, _NoShift,
        _Palette, _poly_overlap, _Ribbon, _touchpad, _TreePanel, _wheel_steps,
        APP_DIR, apply_camera, apply_pic_edits, apply_sections, apply_theme,
        apply_ui_scale, apply_walls, atomic_write, bind_navigation, build_tree,
        C, cam_pan, cam_rotate, cam_zoom, camera_state, connected_bssid,
        Declutter, detail_level, DeviceCommands, DHCP_SERVERS, draw_icon,
        editor_steps, fade_in, Firewall, DevicePort, flat_button, FONT, FONT_BOLD,
        FONT_SMALL, Guide, key_of, KIND_RANK, LABEL_MODES, label_of, LANE_COL,
        load_prefs, makedirs_owned, match_owner, Motion, NAV_ACTIONS, NAV_HELP,
        nav_key, NAV_MODES, NAV_TIPS, on_screen, open_db, open_preview,
        parse_intent, parse_options, path_length, Perf, PIC_EDIT_DEFAULTS,
        PIC_EDIT_KEYS, pic_edits_key, PITCH_MAX, plan_path, PortVlan,
        PREFS_PATH, Properties, QUALITY, QUALITY_LABELS, QUALITY_ORDER,
        random_routine, run_command, sample, save_prefs, scroll_event, smooth_corners, cable_route, cable_path, polyline_middle,
        show_help, smooth_camera, Ssid, StationCredentials, style_ttk, THEMES,
        TitleBar, APP_CLASS, APP_VERSION, popup_menu, set_app_icon, service_icons, vlan_tag, draw_vlan_tag, tag_point, SERVICE_NAMES, host_services, install_wmediumd_bss, startup_progress, saved_geometry, cleanup_leftovers, dhcp_device_conflicts, dhcp_station_names, dhcp_vlan_names, ssid_records, station_ssid, Toasts, TOP_LEVEL_KEYS, TopologyExtras, typing_in, UI_SCALES,
        validate_network, wall_contains_point, wall_corners, wall_crossed,
        wall_db, wall_loss, WALL_MODES, wall_zrange, walls_overlap, write_view)
#!/usr/bin/env python3


# Shared code: wall math (walls.py), UI toolkit (ui_common.py) and file
# ownership helpers (fsutil.py) live next to this file.


# ==========================================================================
# Part 1 - the data model (no Tkinter, no Mininet: usable anywhere)
# ==========================================================================

FORMAT = 'mininet-wifi-topology'
VERSION = 2          # contracts.schema.FORMAT_VERSION: knows vlans, x keys...
GENERATOR = 'custom_edit.py'
# APP_VERSION (custom_gui) is written silently into every file the editor
# saves. Files without it, or older, come from before cable ports (0.7.2)
# and are fixed up when read (migrate_normalized).

KINDS = ('ap', 'sta', 'car', 'host', 'switch', 'ctrl')
WIRELESS_KINDS = ('ap', 'sta', 'car')
LINK_KINDS = ('wired', 'wifi', 'adhoc', 'mesh')
LINK_LABEL = {'wired': 'Wired (cable)', 'wifi': 'Wi-Fi (station to AP)',
              'adhoc': 'Ad-hoc (station to station)',
              'mesh': 'Mesh (station to station)'}
LINK_HELP = {'wired': 'cable between any two', 'wifi': 'station / car -> AP',
             'adhoc': 'station <-> station', 'mesh': 'station <-> station'}

KIND_LABEL = {'ap': 'access point', 'sta': 'station', 'car': 'car',
              'host': 'host', 'switch': 'switch', 'ctrl': 'controller'}
KIND_NAME = {'ap': 'access_point', 'sta': 'station', 'car': 'car',
             'host': 'host', 'switch': 'switch', 'ctrl': 'controller'}
KIND_FROM_NAME = dict((v, k) for k, v in KIND_NAME.items())
KIND_FROM_NAME.update(dict((k, k) for k in KINDS))
PREFIX = {'ap': 'ap', 'sta': 'sta', 'car': 'car', 'host': 'h',
          'switch': 's', 'ctrl': 'c'}
LIST_KEY = {'ap': 'accessPoints', 'sta': 'stations', 'car': 'cars',
            'host': 'hosts', 'switch': 'switches', 'ctrl': 'controllers'}
ADD_CALL = {'ap': 'addAccessPoint', 'sta': 'addStation', 'car': 'addCar',
            'host': 'addHost', 'switch': 'addSwitch', 'ctrl': 'addController'}

CLASS_NAMES = ('OVSKernelAP', 'UserAP', 'OVSKernelSwitch', 'OVSSwitch',
               'UserSwitch', 'Controller', 'RemoteController',
               'OVSController')

CHANNELS = {
    '2.4': [str(c) for c in range(1, 15)],
    '5': [str(c) for c in (36, 40, 44, 48, 52, 56, 60, 64, 100, 104, 108,
                           112, 116, 120, 124, 128, 132, 136, 140, 144, 149,
                           153, 157, 161, 165)],
    '6': [str(c) for c in range(1, 234, 4)],
}
MODES = {'2.4': ['g', 'b', 'n', 'ax'], '5': ['a', 'n', 'ac', 'ax'],
         '6': ['ax']}
ALL_MODES = ['', 'a', 'b', 'g', 'n', 'ac', 'ax']
ENCRYPT = ['', 'wpa', 'wpa2', 'wpa3', 'wep']
FAILMODES = ['', 'secure', 'standalone']
PROTOCOLS = ['', 'OpenFlow10', 'OpenFlow13', 'OpenFlow10,OpenFlow13']

# <= 9 characters: Linux interface names stop at 15 and Mininet adds up to
# 6 ("-wlan0", "-eth10"); Boss_phone-wlan0 (16) is never created
NAME_MAX = 9
NAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,%d}$' % (NAME_MAX - 1))
NAME_RULE = ('a letter, then letters, digits or _, %d characters at most '
             '(Linux interface names are limited to 15)' % NAME_MAX)
RESERVED = set(CLASS_NAMES) | {
    'net', 'info', 'CLI', 'setLogLevel', 'topology', 'adhoc', 'mesh',
    'wmediumd', 'interference', 'TCLink', 'Mininet_wifi', 'sys', 'gui',
    'configure', 'WifiGUI'}


def F(key, label, typ, group, default=None, opts=None, hint=''):
    """One editable field. typ: str int float bool choice mode channel
    range text."""
    return {'key': key, 'label': label, 'type': typ, 'group': group,
            'default': default, 'opts': opts, 'hint': hint}


EXTRA = F('extra', 'key = value', 'text', 'extra', {},
          hint='any other parameter, passed as-is (one per line)')

_STA = [
    F('mode', 'Mode', 'choice', 'radio', '', ALL_MODES,
      hint='blank = follow the AP'),
    F('range', 'Range (m)', 'range', 'radio', 30.0),
    F('txpower', 'Tx power (dBm)', 'float', 'radio', None,
      hint='blank = computed from the range'),
    F('antennaGain', 'Antenna gain (dBi)', 'float', 'radio', 5.0),
    F('antennaHeight', 'Antenna height (m)', 'float', 'radio', 1.0),
    F('wlans', 'Wireless interfaces', 'int', 'radio', 1),
    F('ip', 'IP / mask', 'str', 'addressing', '{ip}'),
    F('mac', 'MAC', 'str', 'addressing', '', hint='blank = automatic'),
    F('defaultRoute', 'Default route', 'str', 'addressing', ''),
    F('encrypt', 'Encryption', 'choice', 'security', '', ENCRYPT),
    F('passwd', 'Password', 'str', 'security', ''),
    EXTRA,
]

SCHEMA = {
    'ap': [
        F('ssid', 'SSID', 'str', 'general', '{name}-ssid'),
        F('band', 'Band (GHz)', 'choice', 'radio', '2.4', ['2.4', '5', '6']),
        F('mode', 'Mode', 'mode', 'radio', 'g'),
        F('channel', 'Channel', 'channel', 'radio', '1'),
        F('range', 'Range (m)', 'range', 'radio', 40.0),
        F('txpower', 'Tx power (dBm)', 'float', 'radio', None,
          hint='blank = computed from the range'),
        F('antennaGain', 'Antenna gain (dBi)', 'float', 'radio', 5.0),
        F('antennaHeight', 'Antenna height (m)', 'float', 'radio', 1.0),
        F('wlans', 'Wireless interfaces', 'int', 'radio', 1),
        F('ht_cap', 'HT capabilities', 'str', 'radio', '',
          hint='e.g. HT40+'),
        F('mac', 'MAC', 'str', 'addressing', '', hint='blank = automatic'),
        F('encrypt', 'Encryption', 'choice', 'security', '', ENCRYPT),
        F('passwd', 'Password', 'str', 'security', ''),
        F('client_isolation', 'Client isolation', 'bool', 'security', False),
        F('cls', 'Class', 'choice', 'openflow', 'OVSKernelAP',
          ['OVSKernelAP', 'UserAP']),
        F('failMode', 'Fail mode', 'choice', 'openflow', '', FAILMODES,
          hint='blank = secure (standalone if there is no controller)'),
        F('protocols', 'OpenFlow version', 'choice', 'openflow', '',
          PROTOCOLS),
        F('dpid', 'DPID', 'str', 'openflow', '',
          hint='blank = from the name (clashes fixed on save)'),
        F('datapath', 'Datapath', 'choice', 'openflow', '',
          ['', 'kernel', 'user']),
        EXTRA,
    ],
    'sta': _STA,
    'car': copy.deepcopy(_STA),
    'host': [
        F('ip', 'IP / mask', 'str', 'addressing', '{ip}'),
        F('mac', 'MAC', 'str', 'addressing', '', hint='blank = automatic'),
        F('defaultRoute', 'Default route', 'str', 'addressing', ''),
        EXTRA,
    ],
    'switch': [
        F('cls', 'Class', 'choice', 'openflow', 'OVSKernelSwitch',
          ['OVSKernelSwitch', 'OVSSwitch', 'UserSwitch']),
        F('failMode', 'Fail mode', 'choice', 'openflow', '', FAILMODES,
          hint='blank = secure (standalone if there is no controller)'),
        F('protocols', 'OpenFlow version', 'choice', 'openflow', '',
          PROTOCOLS),
        F('dpid', 'DPID', 'str', 'openflow', '',
          hint='blank = from the name (clashes fixed on save)'),
        EXTRA,
    ],
    'ctrl': [
        F('cls', 'Class', 'choice', 'controller', 'Controller',
          ['Controller', 'RemoteController', 'OVSController']),
        F('ip', 'IP', 'str', 'controller', '127.0.0.1'),
        F('port', 'Port', 'int', 'controller', 6653),
        F('protocol', 'Protocol', 'choice', 'controller', 'tcp',
          ['tcp', 'ssl']),
        EXTRA,
    ],
}

_WLINK = [
    F('mode', 'Mode', 'choice', 'wireless', 'g', ALL_MODES),
    F('channel', 'Channel', 'str', 'wireless', '5'),
    F('ht_cap', 'HT capabilities', 'str', 'wireless', ''),
    F('intf1', 'Interface (1st)', 'str', 'wireless', '',
      hint='blank = <node>-wlan0'),
    F('intf2', 'Interface (2nd)', 'str', 'wireless', '',
      hint='blank = <node>-wlan0'),
    EXTRA,
]
LINK_SCHEMA = {
    'wired': [
        F('bw', 'Bandwidth (Mbit/s)', 'float', 'link', None),
        F('use_hfsc', 'Use HFSC shaping', 'bool', 'link', False),
        F('delay', 'Delay', 'str', 'link', '', hint="e.g. 5ms"),
        F('jitter', 'Jitter', 'str', 'link', '', hint="e.g. 1ms"),
        F('loss', 'Loss (%)', 'float', 'link', None),
        F('max_queue_size', 'Max queue (packets)', 'int', 'link', None),
        EXTRA,
    ],
    'adhoc': [F('ssid', 'SSID', 'str', 'wireless', 'adhocNet')] + _WLINK,
    'mesh': [F('ssid', 'SSID', 'str', 'wireless', 'meshNet')] +
            copy.deepcopy(_WLINK),
    'wifi': [F('extra', 'key = value', 'text', 'extra', {},
               hint='passed to net.addLink(station, ap, ...)')],
}

# pictures (floor plans, maps...) - editor only, Mininet ignores them
PIC_SCHEMA = [
    F('path', 'Image file', 'file', 'picture', ''),
    F('x', 'Center X (m)', 'pos', 'placement', 0.0),
    F('y', 'Center Y (m)', 'pos', 'placement', 0.0),
    F('z', 'Floor height Z (m)', 'pos', 'placement', 0.0),
    F('width', 'Width (m)', 'slider', 'size', 100.0, opts=(1, 500, 0.5)),
    F('rotation', 'Rotation (deg)', 'slider', 'size', 0.0,
      opts=(-180, 180, 1)),
    F('opacity', 'Opacity (%)', 'slider', 'look', 100.0, opts=(0, 100, 1)),
    F('visible', 'Visible', 'bool', 'look', True),
    F('locked', 'Locked', 'bool', 'look', False,
      hint='locked = can be selected but not moved'),
    F('rot90', 'Rotate image (clockwise)', 'choice', 'adjust', '0',
      ['0', '90', '180', '270']),
    F('flip_h', 'Flip horizontally', 'bool', 'adjust', False),
    F('flip_v', 'Flip vertically', 'bool', 'adjust', False),
    F('crop_l', 'Crop left (%)', 'slider', 'adjust', 0.0, opts=(0, 95, 1)),
    F('crop_r', 'Crop right (%)', 'slider', 'adjust', 0.0, opts=(0, 95, 1)),
    F('crop_t', 'Crop top (%)', 'slider', 'adjust', 0.0, opts=(0, 95, 1)),
    F('crop_b', 'Crop bottom (%)', 'slider', 'adjust', 0.0, opts=(0, 95, 1)),
    F('brightness', 'Brightness (%)', 'slider', 'adjust', 100.0,
      opts=(0, 300, 1)),
    F('contrast', 'Contrast (%)', 'slider', 'adjust', 100.0, opts=(0, 300, 1)),
    F('saturation', 'Saturation (%)', 'slider', 'adjust', 100.0,
      opts=(0, 300, 1)),
    F('grayscale', 'Grayscale', 'bool', 'adjust', False),
    F('invert', 'Invert colors', 'bool', 'adjust', False),
    F('key_white', 'White -> transparent', 'bool', 'adjust', False,
      hint='makes the white background of a plan see-through'),
    F('key_level', 'Transparency threshold', 'slider', 'adjust', 235.0,
      opts=(128, 255, 1)),
]
PIC_KEYS = [f['key'] for f in PIC_SCHEMA]


# walls - attenuation per crossing (typical values at 2.4 GHz; 5 GHz is
# usually a few dB worse). "custom" lets you type your own.
WALL_MATERIALS = {
    'concrete': (12.0, '#9c9a94'),
    'brick': (8.0, '#b4583d'),
    'wood': (4.0, '#a97a4b'),
    'drywall': (3.0, '#d8d0bd'),
    'glass': (3.0, '#86c5de'),
    'metal': (20.0, '#6e7c88'),
    'custom': (10.0, '#8c6bb1'),
}
# reference thickness (m) of each preset: with a thickness multiplier k,
#   loss = preset dB * (1 + k * (thickness / reference - 1))
# k = 0 (default): thickness is ignored. k = 1: loss proportional to it.
WALL_REF = {'concrete': 0.20, 'brick': 0.20, 'wood': 0.05, 'drywall': 0.10,
            'glass': 0.01, 'metal': 0.01, 'custom': 0.20}
MATERIAL_ORDER = ['concrete', 'brick', 'wood', 'drywall', 'glass', 'metal',
                  'custom']

WALL_SCHEMA = [
    F('name', 'Name', 'wallname', 'general', ''),
    F('material', 'Material', 'choice', 'wall', 'concrete', MATERIAL_ORDER),
    F('loss', 'Attenuation (dB)', 'float', 'wall', 12.0,
      hint='preset value, or your own for custom walls'),
    F('thick_mult', 'Thickness multiplier', 'float', 'wall', 0.0,
      hint='presets only: 0 = thickness ignored, 1 = loss grows with it'),
    F('color', 'Color', 'color', 'wall', '#9c9a94',
      hint='editable for custom walls'),
    F('height', 'Height (m)', 'slider', 'geometry', 3.0, opts=(0, 20, 0.1),
      hint='0 = flat 2D wall: blocks every path crossing it'),
    F('z', 'Base height Z (m)', 'pos', 'geometry', 0.0),
    F('length', 'Length (m)', 'slider', 'geometry', 10.0,
      opts=(0.1, 100, 0.1)),
    F('thickness', 'Thickness (m)', 'slider', 'geometry', 0.2,
      opts=(0.02, 5, 0.01)),
    F('rotation', 'Rotation (deg)', 'slider', 'geometry', 0.0,
      opts=(-180, 180, 1)),
    F('x', 'Center X (m)', 'pos', 'placement', 0.0),
    F('y', 'Center Y (m)', 'pos', 'placement', 0.0),
    F('locked', 'Locked', 'bool', 'general', False,
      hint='cannot be clicked, moved or rotated (double-click to inspect)'),
]
WALL_HIDDEN = {'group': '', 'ref_thickness': 0.20}   # saved, not edited here
WALL_KEYS = [f['key'] for f in WALL_SCHEMA] + list(WALL_HIDDEN)


def default_wall(material='concrete'):
    w = dict((f['key'], f['default']) for f in WALL_SCHEMA)
    w.update(WALL_HIDDEN)
    set_material(w, material)
    return w


def set_material(w, material):
    """Apply a material: presets set loss, color and reference thickness."""
    w['material'] = material
    if material != 'custom':
        w['loss'], w['color'] = WALL_MATERIALS[material]
    w['ref_thickness'] = WALL_REF.get(material, 0.20)


def _walls_in(lst):
    fm = field_map(WALL_SCHEMA)
    out = []
    for w in lst or []:
        mat = w.get('material') if w.get('material') in WALL_MATERIALS \
            else 'custom'
        d = default_wall(mat)
        for k, v in w.items():
            if v is None:
                continue
            f = fm.get(k)
            if k == 'group':
                d[k] = str(v)
            elif k == 'ref_thickness':
                d[k] = float(v)
            elif f is None:
                continue
            elif f['type'] == 'bool':
                d[k] = coerce(f, v)
            elif f['type'] in ('choice', 'color', 'wallname'):
                d[k] = str(v)
            else:
                d[k] = float(v)
        out.append(d)
    return out


def default_pic(path=''):
    p = dict((f['key'], f['default']) for f in PIC_SCHEMA)
    p['path'] = path
    return p

NET_SCHEMA = [
    F('propagation_model', 'Model', 'choice', 'propagation', 'logDistance',
      ['', 'logDistance', 'friis', 'logNormalShadowing', 'ITU',
       'twoRayGround', 'youngModel'], hint='blank = Mininet-WiFi default'),
    F('exp', 'Path-loss exponent', 'float', 'propagation', 4.0),
    F('sL', 'System loss', 'float', 'propagation', None),
    F('variance', 'Variance (logNormal)', 'float', 'propagation', None),
    F('nFloors', 'Floors (ITU)', 'int', 'propagation', None),
    F('lF', 'Floor loss (ITU)', 'float', 'propagation', None),
    F('pL', 'Power loss coef. (ITU)', 'float', 'propagation', None),
    F('wmediumd', 'Use wmediumd', 'bool', 'medium', True),
    F('interference', 'Interference mode', 'bool', 'medium', True,
      hint='walls are not applied in this mode (wmediumd computes signals)'),
    F('noise_th', 'Noise threshold (dBm)', 'float', 'medium', -91.0),
    F('fading_cof', 'Fading coefficient', 'float', 'medium', 0.0),
    F('autoAssociation', 'Auto association', 'bool', 'association', True),
    F('ac_method', 'Association control', 'choice', 'association', '',
      ['', 'ssf', 'llf']),
    F('ipBase', 'IP base', 'str', 'addressing', '10.0.0.0/8'),
]

GROUP_TITLE = {
    'general': 'General', 'position': 'Position', 'radio': 'Radio',
    'addressing': 'Addressing', 'security': 'Security',
    'openflow': 'OpenFlow / datapath', 'controller': 'Controller',
    'link': 'Link (traffic control)', 'wireless': 'Wireless link',
    'propagation': 'Propagation model', 'medium': 'Medium',
    'association': 'Association', 'extra': 'Extra parameters',
    'clients': 'Connected devices', 'picture': 'Picture',
    'placement': 'Placement', 'size': 'Size & rotation', 'look': 'Display',
    'wall': 'Material & signal loss', 'geometry': 'Geometry',
    'adjust': 'Image adjustments',
}

PROP_KEYS = ('exp', 'sL', 'variance', 'nFloors', 'lF', 'pL')
TC_KEYS = ('bw', 'use_hfsc', 'delay', 'jitter', 'loss', 'max_queue_size')


def field_map(schema):
    return dict((f['key'], f) for f in schema)


def _fill(default, name='', ip=''):
    if isinstance(default, str):
        return default.replace('{name}', name).replace('{ip}', ip)
    return copy.deepcopy(default)


def default_params(kind, name='', ip=''):
    return dict((f['key'], _fill(f['default'], name, ip))
                for f in SCHEMA[kind])


def default_link_params(kind):
    return dict((f['key'], _fill(f['default'])) for f in LINK_SCHEMA[kind])


def default_net():
    return dict((f['key'], _fill(f['default'])) for f in NET_SCHEMA)


def num(v):
    """float -> int when it is a whole number (nicer files)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v
    return int(f) if f.is_integer() else round(f, 4)


def fmt_num(v):
    if v is None:
        return ''
    if isinstance(v, float):
        s = ('%.2f' % v).rstrip('0').rstrip('.')
        return '0' if s in ('-0', '') else s
    return str(v)


def fmt_pos(xyz):
    return ','.join(fmt_num(float(v)) for v in xyz)


def parse_pos(pos):
    if pos is None:
        return None
    if isinstance(pos, str):
        pos = pos.split(',')
    try:
        vals = [float(v) for v in pos]
    except (TypeError, ValueError):
        return None
    while len(vals) < 3:
        vals.append(0.0)
    return vals[:3]


def draw_port_label(cv, x, y, text):
    """A small port tag near a cable end (eth3, wan)."""
    w = 6 * len(text) + 6
    cv.create_rectangle(x - w / 2, y - 7, x + w / 2, y + 7, fill=C['bar'],
                        outline=C['wired'])
    cv.create_text(x, y, text=text, fill=C['text'], font=(FONT[0], 7, 'bold'))


def node_icon(n):
    """Icon of an editor node: a host with the Internet role is a cloud."""
    if n['kind'] == 'host' and ((n['p'].get('_x') or {}).get('role')
                                == 'cloud'):
        return 'cloud'
    return n['kind']


def band_of_channel(ch):
    try:
        return '2.4' if int(ch) <= 14 else '5'
    except (TypeError, ValueError):
        return '2.4'


# The editor shows n / ax on every band; Mininet-WiFi derives the band from
# the mode name (frequency.py): n2 / ax2 = 2.4 GHz, n / ac / ax5 = 5 GHz,
# ax / be = 6 GHz. A 2.4 GHz "ax" AP became a 6 GHz radio on channel 1.
_MW_MODE = {('2.4', 'n'): 'n2', ('2.4', 'ax'): 'ax2', ('5', 'ax'): 'ax5'}


def mw_mode(band, mode):
    """Mininet-WiFi mode name for an editor (band, mode)."""
    return _MW_MODE.get((band or '2.4', mode), mode)


def mw_ap_params(entry):
    """params of a saved AP entry with the mode Mininet-WiFi expects."""
    params = dict(entry.get('params') or {})
    if params.get('mode'):
        band = entry.get('band') or band_of_channel(params.get('channel'))
        params['mode'] = mw_mode(band, params['mode'])
    # Security comes from the AP's SSID list (x.ssids): a leftover legacy
    # "encrypt" without a password only makes Mininet-WiFi write station
    # configs with no key, and those stations never join.
    if (entry.get('x') or {}).get('ssids') and params.get('encrypt') and \
            not params.get('passwd'):
        params.pop('encrypt')
    return params


def ap_problems(nd):
    """[(level, text, device name)]: AP channels that do not exist on the
    AP's band (hostapd then stops at once: no Wi-Fi from that AP)."""
    out = []
    for e in nd.get('accessPoints') or []:
        p = e.get('params') or {}
        band = e.get('band') or band_of_channel(p.get('channel'))
        ch = str(p.get('channel') or '')
        if ch and ch not in CHANNELS.get(band, []):
            out.append(('bad', '%s: channel %s does not exist on %s GHz '
                        '(use %s): the AP will not start.' % (
                            e['name'], ch, band,
                            ', '.join(CHANNELS.get(band, [])[:4]) + '...'),
                        e['name']))
        mode = p.get('mode')
        if mode and mode not in MODES.get(band, ALL_MODES) and \
                mode not in _MW_MODE.values():
            out.append(('bad', '%s: mode %s is not a %s GHz mode (use %s).'
                        % (e['name'], mode, band,
                           ', '.join(MODES.get(band, []))), e['name']))
    return out


def coerce(f, v):
    """Bring a value read from a file to the field's type."""
    if f is None or v is None:
        return v
    t = f['type']
    try:
        if t in ('float', 'range'):
            return None if v == '' else float(v)
        if t == 'int':
            return None if v == '' else int(float(v))
        if t == 'bool':
            if isinstance(v, str):
                return v.strip().lower() in ('1', 'true', 'yes', 'on')
            return bool(v)
        if t == 'text':
            return dict(v) if isinstance(v, dict) else {}
        return str(v)
    except (TypeError, ValueError):
        return v


def _clean(schema, p, skip=()):
    """Model params -> Mininet kwargs (drop blanks, cast numbers)."""
    out = {}
    for f in schema:
        k = f['key']
        if k in ('extra',) + tuple(skip):
            continue
        v = p.get(k)
        if v is None or v == '' or v is False:
            continue
        t = f['type']
        if t in ('float', 'range'):
            v = num(v)
        elif t == 'int':
            v = int(v)
        elif t == 'channel':
            v = str(v)
        out[k] = v
    for k, v in (p.get('extra') or {}).items():
        out[k] = v
    return out


def assign_dpids(nodes):
    """name -> dpid for APs / switches whose default dpid would clash
    (ap1 and s1 both get dpid 1 in Mininet) or can't be derived."""
    used, result, todo = set(), {}, []
    for n in nodes:
        if n['kind'] not in ('ap', 'switch'):
            continue
        d = str(n['p'].get('dpid') or '').strip()
        if d:
            try:
                used.add(int(d, 16))
            except ValueError:
                pass
        else:
            todo.append(n)
    for n in todo:
        digits = re.findall(r'\d+', n['name'])
        cand = int(digits[0]) if digits else None
        if cand is None or cand == 0 or cand in used:
            cand = max(used | {0}) + 1
            result[n['name']] = '%016x' % cand
        used.add(cand)
    return result


# Keys of a normalized file that the editor models. Everything else (for
# example the "connectivity" block read by libs/connectivity.py) is kept
# untouched in doc['meta'] and written back on save.
NORMALIZED_KEYS = {'format', 'schema', 'version', 'generator', 'created',
                   'network', 'links', 'start', 'walls', 'editor', 'view'} | \
    set(LIST_KEY.values())
NETWORK_KEYS = {'mininet_wifi', 'wmediumd', 'interference', 'propagation'}
MW_KEYS = {'ipBase', 'autoAssociation', 'ac_method', 'noise_th', 'fading_cof'}
CUSTOM_KEYS = {'format', 'schema', 'version', 'generator', 'created', 'units',
               'network', 'devices', 'links', 'pictures', 'view', 'walls',
               'extras'}


def _now():
    return datetime.datetime.now().isoformat(timespec='seconds')


def _meta_from_normalized(d):
    nw = d.get('network') or {}
    return {'created': d.get('created'),
            'top': dict((k, v) for k, v in d.items()
                        if k not in NORMALIZED_KEYS),
            'network': dict((k, v) for k, v in nw.items()
                            if k not in NETWORK_KEYS),
            'mininet_wifi': dict((k, v) for k, v in
                                 (nw.get('mininet_wifi') or {}).items()
                                 if k not in MW_KEYS),
            'editor': dict((k, v) for k, v in (d.get('editor') or {}).items()
                           if k != 'pictures')}


def doc_to_normalized(doc):
    """Editor document -> normalized file (Mininet-WiFi kwargs)."""
    net, nodes, links = doc['net'], doc['nodes'], doc['links']
    meta = doc.get('meta') or {}
    ctrls = [n['name'] for n in nodes if n['kind'] == 'ctrl']
    mw = copy.deepcopy(meta.get('mininet_wifi') or {})
    if net.get('ipBase'):
        mw['ipBase'] = net['ipBase']
    mw['autoAssociation'] = bool(net.get('autoAssociation', True))
    if net.get('ac_method'):
        mw['ac_method'] = net['ac_method']
    for k in ('noise_th', 'fading_cof'):
        if net.get(k) is not None:
            mw[k] = num(net[k])
    prop = {}
    if net.get('propagation_model'):
        prop['model'] = net['propagation_model']
        for k in PROP_KEYS:
            if net.get(k) is not None:
                prop[k] = num(net[k])
    out = {'format': FORMAT, 'schema': 'normalized', 'version': VERSION,
           'editor_version': APP_VERSION,
           'generator': GENERATOR,
           'created': meta.get('created') or _now(),
           'network': {'mininet_wifi': mw,
                       'wmediumd': bool(net.get('wmediumd')),
                       'interference': bool(net.get('interference')),
                       'propagation': prop}}
    for kind in KINDS:
        out[LIST_KEY[kind]] = []
    out['links'], out['start'] = [], {}
    dpids = assign_dpids(nodes)
    for n in nodes:
        kind, name = n['kind'], n['name']
        params = _clean(SCHEMA[kind], n['p'], skip=('band',))
        params['position'] = fmt_pos(n['xyz'])
        entry = {'name': name, 'params': params}
        if n.get('locked'):
            entry['locked'] = True             # editor only, not for Mininet
        if n['p'].get('_x'):                   # schema.NODE_X_KEYS, never params
            entry['x'] = copy.deepcopy(n['p']['_x'])
        if kind == 'ctrl':
            params['controller'] = params.pop('cls', 'Controller')
        if kind == 'ap':
            entry['band'] = n['p'].get('band') or '2.4'
        if kind in ('ap', 'switch'):
            if name in dpids:
                params['dpid'] = dpids[name]
            fm = params.get('failMode', '')
            if not ctrls and not fm:
                params['failMode'] = fm = 'standalone'
            out['start'][name] = [] if fm == 'standalone' else list(ctrls)
        out[LIST_KEY[kind]].append(entry)
    by_name = {}
    for kind in KINDS:
        for e in out[LIST_KEY[kind]]:
            by_name[e['name']] = e
    for l in links:
        if l['kind'] == 'wifi':
            out['links'].append({'type': 'wifi', 'node1': l['a'],
                                 'node2': l['b'],
                                 'params': _clean(LINK_SCHEMA['wifi'],
                                                  l['p'])})
            # a station joining an encrypted AP needs the same credentials
            sp = by_name[l['a']]['params']
            ap = by_name[l['b']]['params']
            if ap.get('encrypt') and not sp.get('encrypt'):
                sp['encrypt'] = ap['encrypt']
                if ap.get('passwd') and not sp.get('passwd'):
                    sp['passwd'] = ap['passwd']
            continue
        if l['kind'] == 'wired':
            params = _clean(LINK_SCHEMA['wired'], l['p'])
            tc = any(k in params for k in TC_KEYS)
            entry = {'type': 'wired', 'node1': l['a'], 'node2': l['b'],
                     'cls': 'TCLink' if tc else None, 'params': params}
            if l.get('route'):              # the cable's shape (editor only)
                entry['route'] = copy.deepcopy(l['route'])
            out['links'].append(entry)
        else:
            params = _clean(LINK_SCHEMA[l['kind']], l['p'],
                            skip=('intf1', 'intf2'))
            intf = {l['a']: l['p'].get('intf1') or l['a'] + '-wlan0',
                    l['b']: l['p'].get('intf2') or l['b'] + '-wlan0'}
            out['links'].append({'type': l['kind'], 'nodes': [l['a'], l['b']],
                                 'intf': intf, 'params': params})
    out['walls'] = [dict([(k, w[k]) for k in WALL_KEYS] +
                         [('effective_loss', round(wall_db(w), 3))])
                    for w in doc.get('walls', [])]
    out['editor'] = dict(copy.deepcopy(meta.get('editor') or {}),
                         pictures=[dict(pc) for pc in doc.get('pictures', [])])
    out['view'] = doc.get('view') or {}      # camera: 'last' / 'saved'
    out['network'].update(copy.deepcopy(meta.get('network') or {}))
    for k, v in (meta.get('top') or {}).items():
        out.setdefault(k, copy.deepcopy(v))
    return out


def normalized_to_doc(d):
    nw = d.get('network') or {}
    mw = nw.get('mininet_wifi') or {}
    prop = nw.get('propagation') or {}
    net = default_net()
    nf = field_map(NET_SCHEMA)
    for k in ('ipBase', 'autoAssociation', 'ac_method', 'noise_th',
              'fading_cof'):
        if k in mw:
            net[k] = coerce(nf[k], mw[k])
    # Missing flags mean what build_network does with them: off.
    net['wmediumd'] = bool(nw.get('wmediumd', False))
    net['interference'] = bool(nw.get('interference', False))
    net['propagation_model'] = prop.get('model', '')
    for k in PROP_KEYS:
        net[k] = coerce(nf[k], prop.get(k))
    nodes = []
    for kind in KINDS:
        fm = field_map(SCHEMA[kind])
        for e in d.get(LIST_KEY[kind]) or []:
            params = dict(e.get('params') or {})
            name = e['name']
            xyz = parse_pos(params.pop('position', None)) or [0.0, 0.0, 0.0]
            if kind == 'ctrl' and 'controller' in params:
                params['cls'] = params.pop('controller')
            p = default_params(kind, name, '')
            for k in list(params):
                if k in fm and k != 'extra':
                    p[k] = coerce(fm[k], params.pop(k))
            if kind == 'ap':
                p['band'] = e.get('band') or band_of_channel(p.get('channel'))
            p['extra'] = params
            if e.get('x'):
                p['_x'] = copy.deepcopy(e['x'])
            nodes.append({'kind': kind, 'name': name, 'xyz': xyz, 'p': p,
                          'locked': bool(e.get('locked'))})
    links = []
    kind_of = dict((n['name'], n['kind']) for n in nodes)
    for l in d.get('links') or []:
        t = l.get('type', 'wired')
        if t not in LINK_SCHEMA:
            continue
        params = dict(l.get('params') or {})
        if t in ('wired', 'wifi'):
            a, b = l['node1'], l['node2']
            # a Wi-Fi link is station -> AP everywhere (associations, check,
            # build): a file with AP -> station drew the line but counted
            # the station as unlinked (auto-joined to another AP)
            if t == 'wifi' and kind_of.get(a) == 'ap' and \
                    kind_of.get(b) in ('sta', 'car'):
                a, b = b, a
        else:
            a, b = l['nodes'][:2]
            intf = l.get('intf') or {}
            ia, ib = intf.get(a, ''), intf.get(b, '')
            params['intf1'] = '' if ia == a + '-wlan0' else ia
            params['intf2'] = '' if ib == b + '-wlan0' else ib
        fm = field_map(LINK_SCHEMA[t])
        p = default_link_params(t)
        for k in list(params):
            if k in fm and k != 'extra':
                p[k] = coerce(fm[k], params.pop(k))
        p['extra'] = params
        links.append(dict({'kind': t, 'a': a, 'b': b, 'p': p},
                          **({'route': copy.deepcopy(l['route'])}
                             if t == 'wired' and l.get('route') else {})))
    return {'net': net, 'nodes': nodes, 'links': links,
            'meta': _meta_from_normalized(d),
            'pictures': _pics_in((d.get('editor') or {}).get('pictures')),
            'walls': _walls_in(d.get('walls')),
            'view': d.get('view') or {}}


def _pics_in(lst):
    out = []
    for pc in lst or []:
        p = default_pic()
        for f in PIC_SCHEMA:
            if f['key'] in pc:
                p[f['key']] = coerce(f, pc[f['key']]) if f['type'] not in (
                    'pos', 'slider', 'file') else (
                    str(pc[f['key']]) if f['type'] == 'file'
                    else float(pc[f['key']]))
        out.append(p)
    return out


def doc_to_custom(doc):
    """Editor document -> custom file (grouped, typed, every field)."""
    norm = doc_to_normalized(doc)          # for start lists / dpids
    out = {'format': FORMAT, 'schema': 'custom', 'version': VERSION,
           'editor_version': APP_VERSION,
           'generator': GENERATOR,
           'created': (doc.get('meta') or {}).get('created') or _now(),
           'units': {'position': 'm', 'range': 'm', 'txpower': 'dBm',
                     'antennaGain': 'dBi', 'antennaHeight': 'm',
                     'bw': 'Mbit/s', 'loss': '%', 'noise_th': 'dBm'},
           'network': {}, 'devices': [], 'links': []}
    for f in NET_SCHEMA:
        out['network'].setdefault(f['group'], {})[f['key']] = \
            doc['net'].get(f['key'])
    for n in doc['nodes']:
        x, y, z = n['xyz']
        dev = {'name': n['name'], 'kind': KIND_NAME[n['kind']],
               'locked': bool(n.get('locked')),
               'position': {'x': num(x), 'y': num(y), 'z': num(z)}}
        for f in SCHEMA[n['kind']]:
            if f['key'] == 'extra':
                continue
            dev.setdefault(f['group'], {})[f['key']] = n['p'].get(f['key'])
        if n['kind'] in ('ap', 'switch'):
            dev['controllers'] = norm['start'].get(n['name'], [])
        dev['extra'] = dict(n['p'].get('extra') or {})
        if n['p'].get('_x'):
            dev['x'] = copy.deepcopy(n['p']['_x'])
        out['devices'].append(dev)
    for l in doc['links']:
        params = dict((f['key'], l['p'].get(f['key']))
                      for f in LINK_SCHEMA[l['kind']] if f['key'] != 'extra')
        out['links'].append({'kind': l['kind'], 'from': l['a'], 'to': l['b'],
                             'params': params,
                             'extra': dict(l['p'].get('extra') or {})})
    out['pictures'] = [dict(pc) for pc in doc.get('pictures', [])]
    out['view'] = doc.get('view') or {}
    meta = doc.get('meta') or {}
    extras = dict((k, copy.deepcopy(meta[k])) for k in
                  ('top', 'network', 'mininet_wifi', 'editor') if meta.get(k))
    if extras:
        out['extras'] = extras             # kept for the normalized format
    out['walls'] = [{'name': w['name'], 'material': w['material'],
                     'loss_db': w['loss'], 'color': w['color'],
                     'thickness_multiplier': w.get('thick_mult', 0.0),
                     'ref_thickness': w.get('ref_thickness', 0.2),
                     'effective_loss_db': round(wall_db(w), 3),
                     'locked': bool(w.get('locked')),
                     'group': w.get('group', ''),
                     'footprint': {'x': w['x'], 'y': w['y'],
                                   'length': w['length'],
                                   'thickness': w['thickness'],
                                   'rotation': w['rotation']},
                     'z': w['z'], 'height': w['height'],
                     'is_3d': float(w['height']) > 0}
                    for w in doc.get('walls', [])]
    return out


def custom_to_doc(d):
    net = default_net()
    nf = field_map(NET_SCHEMA)
    for group in (d.get('network') or {}).values():
        if isinstance(group, dict):
            for k, v in group.items():
                if k in nf:
                    net[k] = coerce(nf[k], v)
    nodes = []
    for dev in d.get('devices') or []:
        kind = KIND_FROM_NAME.get(dev.get('kind'), None)
        if kind is None:
            continue
        fm = field_map(SCHEMA[kind])
        pos = dev.get('position') or {}
        if isinstance(pos, dict):
            xyz = [float(pos.get(a, 0) or 0) for a in 'xyz']
        else:
            xyz = parse_pos(pos) or [0.0, 0.0, 0.0]
        p = default_params(kind, dev['name'], '')
        p['extra'] = dict(dev.get('extra') or {})
        if dev.get('x'):
            p['_x'] = copy.deepcopy(dev['x'])
        for g, vals in dev.items():
            if g in ('name', 'kind', 'position', 'controllers', 'extra',
                     'locked', 'x') \
                    or not isinstance(vals, dict):
                continue
            for k, v in vals.items():
                if k in fm:
                    p[k] = coerce(fm[k], v)
                else:
                    p['extra'][k] = v
        nodes.append({'kind': kind, 'name': dev['name'], 'xyz': xyz, 'p': p,
                      'locked': bool(dev.get('locked'))})
    links = []
    for l in d.get('links') or []:
        t = l.get('kind', 'wired')
        if t not in LINK_SCHEMA:
            continue
        fm = field_map(LINK_SCHEMA[t])
        p = default_link_params(t)
        p['extra'] = dict(l.get('extra') or {})
        for k, v in (l.get('params') or {}).items():
            if k in fm:
                p[k] = coerce(fm[k], v)
            else:
                p['extra'][k] = v
        links.append({'kind': t, 'a': l['from'], 'b': l['to'], 'p': p})
    meta = dict(copy.deepcopy(d.get('extras') or {}), created=d.get('created'))
    top = dict(meta.get('top') or {})
    top.update((k, v) for k, v in d.items() if k not in CUSTOM_KEYS)
    meta['top'] = top
    return {'net': net, 'nodes': nodes, 'links': links, 'meta': meta,
            'view': d.get('view') or {},
            'pictures': _pics_in(d.get('pictures')),
            'walls': _walls_in([dict(w.get('footprint') or {}, name=w.get('name'),
                                     material=w.get('material'),
                                     loss=w.get('loss_db', w.get('loss')),
                                     color=w.get('color'), z=w.get('z'),
                                     height=w.get('height'),
                                     thick_mult=w.get('thickness_multiplier'),
                                     ref_thickness=w.get('ref_thickness'),
                                     locked=w.get('locked'),
                                     group=w.get('group'))
                                for w in d.get('walls') or []])}


def read_doc(path, progress=None, notes=None):
    """Read a project file for the editor. A file from an older version is
    fixed up first (migrate_normalized; progress(fraction, text) follows
    it, notes collects what changed); a file that cannot be fixed raises
    CorruptFile."""
    with open(path) as fh:
        d = json.load(fh)
    if not isinstance(d, dict) or d.get('format') not in (None, FORMAT):
        raise CorruptFile('not a %s file' % FORMAT)
    schema = d.get('schema', 'normalized')
    fmt = 'custom' if schema == 'custom' else 'normalized'
    if needs_migration(d) or _ver(file_version(d)) > _ver(APP_VERSION):
        if fmt == 'custom':
            tag = d.get('editor_version')
            d = doc_to_normalized(custom_to_doc(d))
            d['editor_version'] = tag
        d, done = migrate_normalized(d, progress)
        if notes is not None:
            notes.extend(done or ['version tag added'])
        doc = normalized_to_doc(d)
    elif fmt == 'custom':
        doc = custom_to_doc(d)
    else:
        doc = normalized_to_doc(d)
    base = os.path.dirname(os.path.abspath(path))
    for pc in doc['pictures']:                 # paths are stored relative
        if pc['path'] and not os.path.isabs(pc['path']):
            pc['path'] = os.path.normpath(os.path.join(base, pc['path']))
    return doc, fmt


def write_doc(doc, path, fmt):
    if fmt == 'script':
        atomic_write(path, script_from_normalized(doc_to_normalized(doc)))
        try:
            os.chmod(path, 0o755)
        except OSError:
            pass
        return
    doc = dict(doc)
    base = os.path.dirname(os.path.abspath(path))
    pics = []
    for pc in doc.get('pictures', []):
        pc = dict(pc)
        if pc.get('path'):
            try:
                pc['path'] = os.path.relpath(pc['path'], base)
            except ValueError:                 # other drive on Windows
                pass
        pics.append(pc)
    doc['pictures'] = pics
    data = doc_to_custom(doc) if fmt == 'custom' else doc_to_normalized(doc)
    atomic_write(path, json.dumps(data, indent=2) + '\n')


class CorruptFile(ValueError):
    """A project file that cannot be fixed automatically."""


def _ver(text):
    try:
        return tuple(int(x) for x in str(text).split('.'))
    except ValueError:
        return (0,)


def file_version(d):
    """App version of a project file ('0' when it has no tag: older than
    0.7.2, the first version that writes one)."""
    return str(d.get('editor_version') or '0')


def needs_migration(d):
    return _ver(file_version(d)) < _ver(APP_VERSION)


def migrate_normalized(d, progress=None):
    """Bring a normalized project file from an older version up to
    APP_VERSION, filling in defaults. Returns (data, notes). Raises
    CorruptFile when it cannot be fixed. progress(fraction, text).

    Before 0.7.2 cables had no ports: Mininet numbered them itself in cable
    order. They get exactly those numbers, so old networks keep behaving
    the same (radios first on APs and stations, hosts from eth0, switches
    from eth1)."""
    say = progress or (lambda f, t: None)
    if not isinstance(d, dict):
        raise CorruptFile('the file is not a topology (no JSON object)')
    if d.get('format') not in (None, FORMAT):
        raise CorruptFile('not a %s file' % FORMAT)
    if _ver(file_version(d)) > _ver(APP_VERSION):
        raise CorruptFile('made by a newer version (%s) than this one (%s)'
                          % (file_version(d), APP_VERSION))
    d = copy.deepcopy(d)
    notes = []
    say(0.1, 'Reading devices')
    kinds = {}
    for key, kind in (('hosts', 'host'), ('switches', 'switch'),
                      ('accessPoints', 'ap'), ('stations', 'sta'),
                      ('cars', 'car'), ('controllers', 'ctrl')):
        items = d.get(key) or []
        if not isinstance(items, list):
            raise CorruptFile('"%s" is not a list' % key)
        for e in items:
            if not isinstance(e, dict) or not e.get('name'):
                raise CorruptFile('a device in "%s" has no name' % key)
            kinds[e['name']] = (kind, e)
    links = d.get('links') or []
    if not isinstance(links, list):
        raise CorruptFile('"links" is not a list')
    say(0.3, 'Checking cables and links')
    kept = []
    for l in links:
        ends = l.get('nodes') or [l.get('node1'), l.get('node2')]
        missing = [n for n in ends if n not in kinds]
        if missing:
            notes.append('removed a link to a missing device (%s)'
                         % ', '.join(map(str, missing)))
            continue
        kept.append(l)
    d['links'] = kept
    say(0.55, 'Giving cables the ports they used')
    used = {}                       # device -> port numbers taken
    count = 0
    for l in kept:
        if l.get('type') != 'wired':
            continue                # Wi-Fi, ad-hoc, mesh: no port
        p = l.setdefault('params', {})
        for end, key in (('node1', 'port1'), ('node2', 'port2')):
            name = l[end]
            taken = used.setdefault(name, [])
            if p.get(key) is None:
                kind, e = kinds[name]
                n = {'kind': kind, 'p': dict(e.get('params') or {})}
                p[key] = max(taken) + 1 if taken else port_base(n)
                count += 1
            taken.append(int(p[key]))
    if count:
        notes.append('%d cable end%s got the port Mininet gave them'
                     % (count, '' if count == 1 else 's'))
    say(0.85, 'Adding the version tag')
    d['editor_version'] = APP_VERSION
    say(1.0, 'Done')
    return d, notes


def load_normalized(path):
    """Any file saved by the editor -> normalized dict, fixed up when it
    comes from an older version."""
    with open(path) as fh:
        d = json.load(fh)
    if d.get('schema') == 'custom':
        tag = d.get('editor_version')
        d = doc_to_normalized(custom_to_doc(d))
        d['editor_version'] = tag
    if needs_migration(d):
        d = migrate_normalized(d)[0]
    return d


# ------------------------------------------------------------ script ----

def _pyvar(name):
    v = re.sub(r'\W', '_', name)
    if not v or v[0].isdigit() or keyword.iskeyword(v) or v in RESERVED:
        v = 'n_' + v
    return v


def _kwargs(params):
    parts, odd = [], {}
    for k, v in params.items():
        if k in ('cls', 'controller') and v in CLASS_NAMES:
            parts.append('%s=%s' % (k, v))
        elif k.isidentifier() and not keyword.iskeyword(k):
            parts.append('%s=%r' % (k, v))
        else:
            odd[k] = v
    if odd:
        parts.append('**%r' % odd)
    return parts


# Source of wall_db / wall_crossed / wall_loss / apply_walls (walls.py),
# copied into exported scripts. Used when the editor is compiled (no source
# to read).
WALL_FUNCS_SRC = r'''def wall_db(w):
    """Attenuation of one wall (dB), thickness multiplier included."""
    loss = float(w.get('loss') or 0)
    if w.get('material', 'custom') == 'custom':
        return loss
    k = float(w.get('thick_mult') or 0)
    ref = float(w.get('ref_thickness') or 0)
    if not k or ref <= 0:
        return loss
    return max(0.0, loss * (1 + k * (float(w['thickness']) / ref - 1)))


def wall_crossed(w, a, b):
    """(t0, t1) part of the segment a -> b (x, y, z) inside the wall, or
    None. Height 0 = 2D wall (any height). Pure math, also used at run
    time."""
    ang = math.radians(float(w['rotation']))
    ca, sa = math.cos(ang), math.sin(ang)

    def local(p):
        dx, dy = p[0] - w['x'], p[1] - w['y']
        return dx * ca + dy * sa, -dx * sa + dy * ca
    (ax, ay), (bx, by) = local(a), local(b)
    dx, dy = bx - ax, by - ay
    t0, t1 = 0.0, 1.0
    L, T = float(w['length']) / 2, float(w['thickness']) / 2
    for p, q in ((-dx, ax + L), (dx, L - ax), (-dy, ay + T), (dy, T - ay)):
        if abs(p) < 1e-12:
            if q < 0:
                return None
            continue
        r = q / p
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return None
    h = float(w.get('height') or 0)
    if h <= 0:
        return (t0, t1)
    za = a[2] + (b[2] - a[2]) * t0
    zb = a[2] + (b[2] - a[2]) * t1
    base = float(w.get('z') or 0)
    if max(za, zb) >= base and min(za, zb) <= base + h:
        return (t0, t1)
    return None


def wall_loss(walls, a, b):
    """(total dB, walls counted) between two points. Walls that overlap
    along the path (same stretch of the path inside both) are counted once,
    with the highest loss, so overlapping walls never double the loss."""
    segs = []
    for w in walls or []:
        iv = wall_crossed(w, a, b)
        if iv:
            segs.append((iv[0], iv[1], wall_db(w), w))
    segs.sort(key=lambda s: s[0])
    total, hit, cur = 0.0, [], None
    for s in segs:
        if cur is not None and s[0] < cur[1] - 1e-6:
            cur[1] = max(cur[1], s[1])
            if s[2] > cur[2]:
                cur[2], cur[3] = s[2], s[3]
            continue
        if cur is not None:
            total += cur[2]
            hit.append(cur[3])
        cur = [s[0], s[1], s[2], s[3]]
    if cur is not None:
        total += cur[2]
        hit.append(cur[3])
    return total, hit


def apply_walls(walls):
    """Make Mininet-WiFi subtract wall losses from its RSSI.

    Mininet-WiFi computes RSSI in PropagationModel.__init__; this wraps it
    once. The walls in effect live in PropagationModel.project_walls, so
    calling again (also with an empty list) replaces them, and
    update_active_wall() can move one while the network runs.
    Effective without wmediumd (tc mode) and with wmediumd in its default
    SNR mode. In interference mode wmediumd computes signals itself (C
    code), so walls cannot be applied there."""
    from mn_wifi.propagationModels import PropagationModel as PM
    if getattr(PM, 'project_walls', None) is None:
        PM.project_walls = []
    PM.project_walls[:] = [dict(w) for w in walls or []]
    if getattr(PM.__init__, 'project_walls_hook', False):
        return
    orig = getattr(PM.__init__, '_orig', PM.__init__)

    def pos(node):
        try:
            return [float(v) for v in node.getxyz()]
        except Exception:
            return [float(v) for v in node.position]

    def __init__(self, intf, apintf, dist=0):
        orig(self, intf, apintf, dist)
        if not PM.project_walls:
            return
        try:
            loss = wall_loss(PM.project_walls, pos(intf.node),
                             pos(apintf.node))[0]
            if loss:
                self.rssi = self.rssi - loss
        except Exception:
            pass
    __init__._orig = orig
    __init__.project_walls_hook = True
    PM.__init__ = __init__'''


def script_from_normalized(nd):
    nw = nd.get('network') or {}
    L = []
    w = L.append
    w('#!/usr/bin/env python3')
    w('"""')
    w('Mininet-WiFi topology generated by %s on %s' % (
        GENERATOR, datetime.datetime.now().strftime('%Y-%m-%d %H:%M')))
    w('')
    w('Run:  sudo -E python3 %s [--gui]' % 'this_script.py')
    w('      --gui opens custom_gui.py (it and walls.py, ui_common.py,')
    w('      fsutil.py must be next to this script)')
    w('"""')
    w('import sys')
    w('')
    w('from mininet.log import setLogLevel, info')
    w('from mininet.node import Controller, RemoteController, OVSController')
    w('from mininet.node import OVSKernelSwitch, OVSSwitch, UserSwitch')
    w('from mininet.link import TCLink')
    w('from mn_wifi.net import Mininet_wifi')
    w('from mn_wifi.node import OVSKernelAP, UserAP')
    w('from mn_wifi.cli import CLI')
    w('from mn_wifi.link import wmediumd, adhoc, mesh')
    w('from mn_wifi.wmediumdConnector import interference')
    walls = nd.get('walls') or []
    if walls:
        import inspect
        w('import math')
        w('')
        w('# Walls drawn in the editor: attenuation (dB) is subtracted from')
        w('# the RSSI of every path that crosses them (tc mode and wmediumd')
        w('# SNR mode; not in wmediumd interference mode).')
        w('WALLS = %s' % pprint.pformat(walls, width=78, sort_dicts=False))
        try:
            parts = [inspect.getsource(fn).rstrip() for fn in (
                wall_db, wall_crossed, wall_loss, apply_walls)]
        except (OSError, TypeError):      # compiled program: no source
            parts = [WALL_FUNCS_SRC]
        for part in parts:
            w('')
            w('')
            L.extend(part.split('\n'))
    pics = (nd.get('editor') or {}).get('pictures') or []
    if pics:
        w('')
        w('# Pictures (floor plans) shown by custom_gui.py with --gui')
        w('PICTURES = %s' % pprint.pformat(pics, width=78, sort_dicts=False))
    w('')
    w('')
    w('def topology(gui=False):')
    if walls:
        w('    apply_walls(WALLS)')
    args = []
    if nw.get('wmediumd'):
        args.append('link=wmediumd')
        if nw.get('interference'):
            args.append('wmediumd_mode=interference')
    args += _kwargs(nw.get('mininet_wifi') or {})
    w('    net = Mininet_wifi(%s)' % ', '.join(args))
    w('    viewer = None')
    w('    try:')
    I = '        '
    w(I + "info('*** Creating nodes\\n')")
    for kind in KINDS:
        for e in nd.get(LIST_KEY[kind]) or []:
            parts = [repr(e['name'])] + _kwargs(
                mw_ap_params(e) if kind == 'ap' else e.get('params') or {})
            w(I + '%s = net.%s(%s)' % (_pyvar(e['name']), ADD_CALL[kind],
                                      ', '.join(parts)))
    prop = nw.get('propagation') or {}
    if prop.get('model'):
        w('')
        w(I + "info('*** Configuring propagation model\\n')")
        w(I + 'net.setPropagationModel(%s)' % ', '.join(_kwargs(prop)))
    w('')
    w(I + "info('*** Configuring nodes\\n')")
    w(I + "configure = getattr(net, 'configureNodes', None) or "
      "net.configureWifiNodes")
    w(I + 'configure()')
    if nd.get('links'):
        w('')
        w(I + "info('*** Creating links\\n')")
    for l in nd.get('links') or []:
        params = l.get('params') or {}
        if l.get('type') == 'wifi':
            parts = [_pyvar(l['node1']), _pyvar(l['node2'])]
            w(I + 'net.addLink(%s)' % ', '.join(parts + _kwargs(params)))
        elif l.get('type') == 'wired':
            parts = [_pyvar(l['node1']), _pyvar(l['node2'])]
            if l.get('cls') == 'TCLink':
                parts.append('cls=TCLink')
            w(I + 'net.addLink(%s)' % ', '.join(parts + _kwargs(params)))
        else:
            for n in l['nodes']:
                parts = [_pyvar(n), 'cls=%s' % l['type'],
                         'intf=%r' % l['intf'][n]]
                w(I + 'net.addLink(%s)' % ', '.join(parts + _kwargs(params)))
    w('')
    w(I + "info('*** Starting network\\n')")
    w(I + 'net.build()')
    for e in nd.get('controllers') or []:
        w(I + '%s.start()' % _pyvar(e['name']))
    for name, cs in (nd.get('start') or {}).items():
        w(I + '%s.start([%s])' % (_pyvar(name),
                                  ', '.join(_pyvar(c) for c in cs)))
    w('')
    w(I + 'if gui:')
    w(I + '    from custom_gui import WifiGUI   # needs custom_gui.py, '
      'walls.py,')
    w(I + '    viewer = WifiGUI(net)            # ui_common.py, fsutil.py '
      'next to it')
    if walls or pics:
        w(I + '    viewer.load_layout({"walls": %s, "pictures": %s})' % (
            'WALLS' if walls else '[]', 'PICTURES' if pics else '[]'))
    w(I + '    viewer.start()')
    w('')
    w(I + "info('*** Running CLI\\n')")
    w(I + 'CLI(net)')
    w('    finally:')
    w("        info('*** Stopping network\\n')")
    w('        if viewer:')
    w('            viewer.stop()')
    w('        net.stop()')
    w('')
    w('')
    w("if __name__ == '__main__':")
    w("    setLogLevel('info')")
    w("    topology(gui='--gui' in sys.argv)")
    return '\n'.join(L) + '\n'


# tc:end


# ----------------------------------------------------------- running ----

def _retry_wifi_association(net, links):
    """Recover declared open infrastructure links after AP startup."""
    if __package__:
        pass
    else:
        pass

    startup_deadline = time.monotonic() + 12
    pending = []
    for link in links:
        if link.get('type') != 'wifi':
            continue
        station, ap = net.get(link['node1'], link['node2'])
        params = link.get('params') or {}
        port1, port2 = params.get('port1'), params.get('port2')
        if port1 is None or port2 is None:
            port1 = port2 = 0
        radio, ap_radio = station.wintfs.get(port1), ap.wintfs.get(port2)
        if radio is None or ap_radio is None or not ap_radio.mac or not ap_radio.ssid:
            continue
        if any(getattr(ap_radio, auth, None) for auth in ('encrypt', 'authmode', 'ieee80211r')):
            continue
        if (hasattr(station, 'position') and hasattr(ap, 'position')
                and station.get_distance_to(ap) > ap_radio.range):
            continue
        deadline = min(startup_deadline, time.monotonic() + 5)
        if deadline <= time.monotonic():
            break
        try:
            link_cmd = ['iw', 'dev', radio.name, 'link']
            if run_command(link_cmd, min(1, deadline - time.monotonic()), station).strip() != 'Not connected.':
                continue
            info = run_command(['iw', 'dev', ap_radio.name, 'info'],
                               min(1, deadline - time.monotonic()), ap)
            channel = re.search(r'channel\s+\d+\s+\((\d+) MHz\)', info)
            if channel is None:
                continue
            frequency = channel[1]
            bssid = ap_radio.mac.lower()
            operations = [
                (['scan', 'freq', frequency], 3),
                (['connect', ap_radio.ssid, frequency, bssid], 1),
            ]
            already_joined = False
            for args, timeout in operations:
                while not already_joined:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError('iw %s exceeded the startup retry budget' % args[0])
                    try:
                        run_command(['iw', 'dev', radio.name, *args],
                                    min(timeout, remaining), station)
                        break
                    except RuntimeError as exc:
                        if not any(message in str(exc) for message in (
                                'Device or resource busy', '(-16)',
                                'Operation already in progress', '(-114)')):
                            raise RuntimeError('iw %s: %s' % (args[0], exc)) from exc
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError('iw %s stayed busy' % args[0]) from exc
                        already_joined = connected_bssid(run_command(
                            link_cmd, min(1, remaining), station)) == bssid
                        if not already_joined:
                            time.sleep(min(0.25, max(0, deadline - time.monotonic())))
            while time.monotonic() < deadline:
                observed = connected_bssid(run_command(
                    link_cmd, min(1, deadline - time.monotonic()), station))
                if observed:
                    if observed == bssid:
                        _record_wifi_association(radio, ap_radio)
                    break
                time.sleep(min(0.2, max(0, deadline - time.monotonic())))
        except (OSError, RuntimeError) as exc:
            pending.append((station, radio, ap_radio, str(exc)))

    # An initial scan or connect may still finish while other stations start.
    for station, radio, ap_radio, error in pending:
        try:
            observed = connected_bssid(run_command(['iw', 'dev', radio.name, 'link'], 1, station))
            if observed == ap_radio.mac.lower():
                _record_wifi_association(radio, ap_radio)
                continue
        except (OSError, RuntimeError):
            pass
        print('[WARN] %s Wi-Fi startup retry: %s' % (station.name, error))


def _reliable_iw_connect(intf, ap_intf, budget=4.0):
    """Join an open AP the way the kernel needs it: scan its frequency,
    connect to its BSSID, retry while the radio is busy, and only record the
    association once `iw ... link` confirms it.

    Mininet-WiFi's own iw_connect sends a bare `iw connect` (no scan, no
    frequency), which fails silently in wmediumd interference mode, and then
    records the station as associated anyway: a station that started out of
    range never joined, however it was moved afterwards. Left unrecorded, the
    next move (setPosition -> configLinks) simply tries again."""
    import shlex
    bssid = (ap_intf.mac or '').lower()
    try:
        freq = str(int(round(float(ap_intf.freq) * 1000)))
    except (TypeError, ValueError):
        freq = ''
    name = intf.name

    def run(cmd):
        out = intf.pexec(cmd)
        return out[0] if isinstance(out, tuple) else str(out)
    deadline = time.monotonic() + budget
    connect = 'iw dev %s connect %s %s %s' % (name, shlex.quote(ap_intf.ssid),
                                               freq, bssid)
    while time.monotonic() < deadline:
        if freq:
            run('iw dev %s scan freq %s' % (name, freq))
        run(connect)
        settle = min(deadline, time.monotonic() + 1.5)
        while time.monotonic() < settle:
            link = run('iw dev %s link' % name)
            if bssid and bssid in link.lower():
                intf.setConnected(ap_intf)
                return True
            time.sleep(0.15)
    return False


def install_wifi_fixes():
    """Patch Mininet-WiFi once: _reliable_iw_connect for iw_connect, and no
    handover for stations wpa_supplicant manages."""
    try:
        from mn_wifi.link import IntfWireless
    except ImportError:
        return                        # no Mininet-WiFi (tests, editor only)
    if not getattr(IntfWireless.iw_connect, 'reliable', False):
        def iw_connect(self, ap_intf):
            _reliable_iw_connect(self, ap_intf)
        iw_connect.reliable = True
        IntfWireless.iw_connect = iw_connect
    # Stations that joined through wpa_supplicant (SSIDs set in the editor)
    # choose their AP themselves: it connects only when not connected, to
    # the strongest in range, and searches again when the signal is lost.
    # Mininet-WiFi's handover ran "iw connect" on every move and fought it.
    try:
        from mn_wifi.mobility import Mobility
    except ImportError:
        return
    if getattr(Mobility.do_handover, 'wim', False):
        return
    original = Mobility.do_handover

    def do_handover(self, intf, ap_intf):
        if getattr(intf, 'wim_managed', False):
            return
        return original(self, intf, ap_intf)
    do_handover.wim = True
    Mobility.do_handover = do_handover


def wait_for_controllers(controllers, timeout=5.0):
    """Wait until each started controller accepts connections. Switches and
    APs started before that fail their first attempt and Open vSwitch then
    backs off (1, 2, 4, 8 s...), so they stayed unconnected for ~15 s and the
    startup diagnostics reported them as failed."""
    import socket
    deadline = time.monotonic() + timeout
    for c in controllers:
        port = getattr(c, 'port', None)
        if not port:
            continue
        ip = getattr(c, 'ip', None) or '127.0.0.1'
        while time.monotonic() < deadline:
            try:
                with socket.create_connection((ip, int(port)), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.1)


def _record_wifi_association(radio, ap_radio):
    previous = radio.associatedTo
    if previous and previous is not ap_radio:
        radio.setDisconnected(previous)
    radio.update_client_params(ap_radio)
    radio.associatedTo = ap_radio
    if radio not in ap_radio.associatedStations:
        ap_radio.associatedStations.append(radio)


def entry_port(nd, name, port):
    """The settings of port number `port` of device `name` (x.ports), or
    the default port (1000 Mb/s, enabled)."""
    if port is None:
        return {}
    for key, kind in (('hosts', 'host'), ('switches', 'switch'),
                      ('accessPoints', 'ap'), ('stations', 'sta'),
                      ('cars', 'car')):
        for e in nd.get(key) or []:
            if e.get('name') != name:
                continue
            n = {'kind': kind, 'p': dict(e.get('params') or {},
                                         _x=e.get('x') or {})}
            ports = (e.get('x') or {}).get('ports') or []
            i = int(port) - port_base(n)
            return dict(ports[i]) if 0 <= i < len(ports) else {}
    return {}


def build_network(nd, validate=None):
    """Normalized dict -> built and started Mininet-WiFi network."""
    from mininet.node import (Controller, RemoteController, OVSController,
                              OVSKernelSwitch, OVSSwitch, UserSwitch)
    from mininet.link import TCLink
    from mn_wifi.net import Mininet_wifi
    from mn_wifi.node import OVSKernelAP, UserAP
    from mn_wifi.link import wmediumd, adhoc, mesh
    from mn_wifi.wmediumdConnector import interference
    classes = {'Controller': Controller, 'RemoteController': RemoteController,
               'OVSController': OVSController,
               'OVSKernelSwitch': OVSKernelSwitch, 'OVSSwitch': OVSSwitch,
               'UserSwitch': UserSwitch, 'OVSKernelAP': OVSKernelAP,
               'UserAP': UserAP}
    wl = {'adhoc': adhoc, 'mesh': mesh}

    parse_options(nd, validate)  # reject invalid settings before creating resources
    nw = nd.get('network') or {}
    # Resolve classes and check link endpoints before allocating anything,
    # so a typo in the file fails with a clear message and no leftovers.
    specs = []
    # stations that get their address from DHCP start without one (no
    # automatic 10.0.0.x address from Mininet-WiFi's ipBase)
    dhcp_names = dhcp_station_names(nd)
    for kind in KINDS:
        for e in nd.get(LIST_KEY[kind]) or []:
            params = mw_ap_params(e) if kind == 'ap' else \
                dict(e.get('params') or {})
            if e.get('name') in dhcp_names:
                params['ip'] = None
            for ck in ('cls', 'controller'):
                if isinstance(params.get(ck), str):
                    if params[ck] not in classes:
                        raise ValueError('%s: unknown %s %r (use one of %s)' % (
                            e['name'], ck, params[ck], ', '.join(sorted(classes))))
                    params[ck] = classes[params[ck]]
            specs.append((kind, e['name'], params))
    bad = name_problems(nd)
    if bad:                     # before Mininet-WiFi fails on a missing radio
        raise ValueError('rename these devices in the editor: '
                         + '; '.join(bad))
    names = set(name for _, name, _ in specs)
    for l in nd.get('links') or []:
        ends = l.get('nodes') or [l.get('node1'), l.get('node2')]
        unknown = [n for n in ends if n not in names]
        if unknown:
            raise ValueError('link %s refers to unknown node(s) %s' % (
                '-'.join(map(str, ends)), ', '.join(map(str, unknown))))
        if l.get('type') not in ('wifi', 'wired') and l.get('type') not in wl:
            raise ValueError('link %s has unknown type %r' % (
                '-'.join(map(str, ends)), l.get('type')))
    for name, cs in (nd.get('start') or {}).items():
        unknown = [n for n in [name] + list(cs) if n not in names]
        if unknown:
            raise ValueError('start list of %s refers to unknown node(s) %s'
                             % (name, ', '.join(unknown)))
    # Always (re)apply, so walls of an earlier network in this process
    # never leak into this one.
    apply_walls(nd.get('walls') or [])
    install_wifi_fixes()
    install_wmediumd_bss(nd)          # extra SSIDs audible (custom_gui)
    if nd.get('walls') and nw.get('wmediumd') and nw.get('interference'):
        from mininet.log import info
        info('*** Note: wmediumd interference mode computes signals '
             'itself; wall losses are not applied in this mode.\n')
    # leftovers of an earlier run (a hostapd holding a radio, interfaces)
    # break this one: clear them first (root only, never beside another
    # running simulation)
    startup_progress(0.03, 'Cleaning up after earlier simulations')
    cleanup_leftovers()
    kw = dict(nw.get('mininet_wifi') or {})
    if nw.get('wmediumd'):
        kw['link'] = wmediumd
        if nw.get('interference'):
            kw['wmediumd_mode'] = interference
    net = Mininet_wifi(**kw)
    try:
        nodes = {}
        for i, (kind, name, params) in enumerate(specs):
            startup_progress(0.08 + 0.22 * i / max(len(specs), 1),
                             'Creating devices: %s (%d of %d)'
                             % (name, i + 1, len(specs)))
            nodes[name] = getattr(net, ADD_CALL[kind])(name, **params)
        for e in nd.get('hosts') or []:          # the Internet: cloud icon
            if (e.get('x') or {}).get('role') == 'cloud' and \
                    e['name'] in nodes:
                nodes[e['name']].wim_icon = 'cloud'
        prop = dict(nw.get('propagation') or {})
        if prop.get('model'):
            net.setPropagationModel(**prop)
        startup_progress(0.32, 'Starting the radios%s' % (
            ' and wmediumd' if nw.get('wmediumd') else ''))
        (getattr(net, 'configureNodes', None) or net.configureWifiNodes)()
        startup_progress(0.42, 'Connecting cables and Wi-Fi links')
        down = []                                 # shut-down port ends
        for l in nd.get('links') or []:
            params = dict(l.get('params') or {})
            if l.get('type') == 'wifi':            # station -> AP association
                net.addLink(nodes[l['node1']], nodes[l['node2']], **params)
            elif l.get('type') == 'wired':
                cfg = [entry_port(nd, l.get(k), params.get(p))
                       for k, p in (('node1', 'port1'), ('node2', 'port2'))]
                # a cable runs at the slower port (auto-negotiation);
                # tc shapes up to 1000 Mb/s, faster runs unshaped
                speed = min(int(c.get('speed') or 1000) for c in cfg)
                if 'bw' not in params and speed < 1000:
                    params['bw'] = speed
                    l = dict(l, cls='TCLink')
                if l.get('cls') == 'TCLink':
                    params['cls'] = TCLink
                link = net.addLink(nodes[l['node1']], nodes[l['node2']],
                                   **params)
                for c, intf in zip(cfg, (getattr(link, 'intf1', None),
                                         getattr(link, 'intf2', None))):
                    if c.get('enabled') is False and intf is not None:
                        down.append(intf)
            else:
                for n in l['nodes']:
                    net.addLink(nodes[n], cls=wl[l['type']],
                                intf=l['intf'][n], **params)
        startup_progress(0.5, 'Building the network')
        net.build()
        for intf in down:                         # shut down: link down
            intf.node.cmd('ip link set dev %s down' % intf.name)
        startup_progress(0.56, 'Starting switches and access points')
        for c in net.controllers:
            c.start()
        wait_for_controllers(net.controllers)
        for name, cs in (nd.get('start') or {}).items():
            nodes[name].start([nodes[c] for c in cs])
        if not nw.get('wmediumd') or nw.get('interference'):
            _retry_wifi_association(net, nd.get('links') or [])
        # TC can recreate the interface object while the kernel retains its
        # IP. Mininet's pingall reads the default interface's cached address.
        for station in net.stations + net.cars:
            intf = station.defaultIntf() if station.intfs else None
            if intf is not None and not intf.IP():
                intf.updateIP()
        # VLANs, SSIDs / security, DHCP, firewalls, commands (schema.py);
        # net.stop() then also stops what this started
        apply_sections(net, nd)
    except BaseException as exc:
        startup_progress(1, 'Failed: %s' % exc, state='failed')
        # A half-built network keeps radios, bridges and processes alive
        # until "mn -c". Tear it down before passing the error on.
        try:
            net.stop()
        except Exception as exc:
            print('*** cleanup after a failed build also failed: %s' % exc)
        raise
    try:
        validate_network(net, nd, validate)
    except Exception as exc:
        print('[UNKNOWN] connectivity: unexpected diagnostic failure: %s' % exc)
    return net


# tc:end


# ==========================================================================
# Part 2 - the editor window (Tkinter only)
# ==========================================================================

# The shared UI toolkit (themes, ribbon, device tree, picture adjustments,
# icons) is imported from ui_common.py at the top of this file.
# The windows for VLANs, security, firewalls, DHCP, commands and routines
# are in editor_ui.py (Tk only; loaded on first use).


def _data_dir():
    """src/top/data/: where topologies are saved by default (made when
    needed). A compiled binary sits in src/top/libs/ (its __file__ is a temp
    dir), so look next to argv[0]; MINIEDIT_DATA overrides; APP_DIR/data
    when neither is in src/top/."""
    env = os.environ.get('MINIEDIT_DATA')
    if env:
        return os.path.abspath(env)
    for base in (os.path.dirname(os.path.abspath(__file__)),
                 os.path.dirname(os.path.abspath(sys.argv[0] or '.'))):
        top = os.path.normpath(os.path.join(base, '..'))
        # src/top/ (next to main.py): data/ is made on the first save
        if os.path.isfile(os.path.join(top, 'main.py')):
            return os.path.join(top, 'data')
    return os.path.join(APP_DIR, 'data')


DATA_DIR = _data_dir()
TOPOLOGY_PATH = os.path.join(DATA_DIR, 'topology.json')
TOPOLOGIES_DIR = os.path.join(DATA_DIR, 'topologies')


def default_save_dir(path=None):
    """Folder a save / export dialog opens in: the file's own folder, else
    data/ (untitled = topology.json) or data/topologies/ once it exists."""
    if path:
        return os.path.dirname(os.path.abspath(path))
    try:
        makedirs_owned(TOPOLOGIES_DIR)
    except OSError:
        pass
    return DATA_DIR if not os.path.exists(TOPOLOGY_PATH) else TOPOLOGIES_DIR


MOTION_MODES = [('smooth', 'Smooth'), ('instant', 'Instant (no animations)')]
TITLEBAR_MODES = [('custom', 'Custom (compact)'), ('system', 'System')]
RENDERERS = [('canvas', 'Canvas (CPU)'), ('gpu', 'GPU preview (OpenGL)')]
BTN_ICONS = {'Auto-configure...': 'auto', 'Random topology...': 'random',
             'Check network': 'check', 'Export .py': 'export',
             'Network options': 'settings', 'Network settings...': 'vlan',
             'Device settings...': 'shield', 'Controls (F1)': 'help',
             'Search (Ctrl+K)': 'search'}
PRESET_SKIP = ('ip', 'mac', 'dpid', '_x')  # identity + x keys (credentials)


def preset_dir(kind):
    return os.path.join(APP_DIR, 'data', 'presets', kind)


def list_presets(kind):
    try:
        return sorted(f[:-5] for f in os.listdir(preset_dir(kind))
                      if f.endswith('.json'))
    except OSError:
        return []


def load_preset(kind, name):
    with open(os.path.join(preset_dir(kind), name + '.json')) as fh:
        return json.load(fh).get('params') or {}


def save_preset(kind, name, params):
    makedirs_owned(preset_dir(kind))
    safe = re.sub(r'[^\w.-]+', '_', name).strip('_') or 'preset'
    atomic_write(os.path.join(preset_dir(kind), safe + '.json'), json.dumps(
        {'kind': kind, 'name': safe, 'params': params, 'created': _now()},
        indent=2))
    return safe


def delete_preset(kind, name):
    try:
        os.remove(os.path.join(preset_dir(kind), name + '.json'))
    except OSError:
        pass


def node_config(n):
    """The reusable part of a device's configuration (no name, IP, MAC,
    DPID; the SSID only if it is not the default <name>-ssid)."""
    p = copy.deepcopy(n['p'])
    for k in PRESET_SKIP:
        p.pop(k, None)
    if p.get('ssid') == n['name'] + '-ssid':
        p.pop('ssid', None)
    return p


def apply_config(n, params):
    keys = set(f['key'] for f in SCHEMA[n['kind']])
    for k, v in params.items():
        if k in keys and k not in PRESET_SKIP:
            n['p'][k] = copy.deepcopy(v)


TOOL_HINT = {
    'select': 'Select: click a device or link, drag to move it. Drag an '
              'axis arrow to move along X / Y / Z only.',
    'link': 'Link: drag from one device to another (%s link). Esc: back '
            'to select.',
    'picture': '',
    'wall': 'Wall: drag a zone on the ground (XY plane) to create a wall, '
            'then set its properties. Esc: back to select.',
}
HELP_TEXT = '''Mouse
  click a device ........ select it (local X / Y / Z axes appear)
  drag a device ......... move it on the ground   (Shift: change height)
  drag an axis arrow .... move along X, Y or Z only
  drag empty space ...... rotate the view   right-drag: pan   wheel: zoom
  double-click .......... Inspector for the device / link / picture
  Link tool ............. drag from one device to another
  picture (selected) .... drag: move   corner squares: scale
                          round handle: rotate (Shift: 15 degree steps)
  Wall tool ............. drag a zone on the ground, then set properties;
                          snaps to wall corners / edges, never crosses walls
  wall (selected) ....... drag: move   end squares: length
                          side dot: thickness   round: rotate
                          blue diamond (3D view): height

Walls subtract their attenuation (dB) from the RSSI of every path that
crosses them: in the editor estimates, and in the simulation (tc mode and
wmediumd SNR mode; not wmediumd interference mode).

Keys
  Del delete    Esc select tool    I inspector    L link tool
  W wall tool (drag a zone)   Ctrl+D duplicate (device / wall / picture)
  D devices list
  Ctrl+F1 collapse / expand the ribbon
  Shift+click walls: multi-select   Ctrl+G group   Ctrl+Shift+G ungroup
  Ctrl+L lock / unlock the selection (device, wall, picture);
         locked items: double-click to inspect
  Range handle: drag the diamond on a selected device's range circle,
         or type the range next to the slider (Home tab)
  P insert picture    T top view    3 3D view    F fit
  Ctrl+Z / Ctrl+Y undo / redo    Ctrl+S save    Ctrl+O open
  Ctrl+N new    Ctrl+E export Python script

AP badges show how many devices are connected to each AP:
explicit Wi-Fi links + stations auto-associating by range
(nearest AP whose range contains them, when auto association is on).'''

EDITOR_HELP = [
    ('Editing', [
        ('click a device', 'select it (local X / Y / Z axes appear)'),
        ('drag a device', 'move it   (Shift: change its height)'),
        ('drag an axis arrow', 'move along X, Y or Z only'),
        ('Ctrl + arrows', 'move the selection 1 m   (Ctrl+Shift: 0.1 m)'),
        ('double-click', 'Inspector for the device / link / wall / picture'),
        ('range diamond', 'drag it to change the range (or type it, Home tab)'),
        ('Link tool  (L)', 'drag from one device to another'),
        ('Wall tool  (W)', 'drag a zone on the ground, then set properties'),
        ('wall handles', 'squares: length   dot: thickness   round: rotate'),
        ('picture handles', 'corners: scale   round: rotate')]),
    ('Keys', [
        ('Del', 'delete the selection'),
        ('Esc', 'back to the Select tool'),
        ('I / D / P', 'Inspector / devices list / insert picture'),
        ('Ctrl+D', 'duplicate (device / wall / picture)'),
        ('Ctrl+G / Ctrl+Shift+G', 'group / ungroup walls'),
        ('Ctrl+L', 'lock / unlock the selection'),
        ('Ctrl+Z / Ctrl+Y', 'undo / redo'),
        ('Ctrl+S / Ctrl+O / Ctrl+N', 'save / open / new'),
        ('Ctrl+E', 'export a Python script'),
        ('Ctrl+F1', 'collapse / expand the ribbon')]),
    ('Network tab', [
        ('Auto-configure', 'IPs, channels, SSID, controller, cables'),
        ('Random topology', 'a random network to test with'),
        ('Check network', 'what would stop the simulation from working')]),
    ('Saved automatically', [
        ('camera', 'where you left it, in the topology file (view.last)'),
        ('options', 'profile/editor.ini next to the editor')]),
]

for _k in KINDS:
    TOOL_HINT[_k] = ('Click on the grid to place %s %s. Esc: back to select.'
                     % ('an' if KIND_LABEL[_k][0] in 'aeiou' else 'a',
                        KIND_LABEL[_k]))


def _seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 < 1e-9:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - x1 - t * dx, py - y1 - t * dy)


def _closest_on_seg(x, y, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    if L2 < 1e-12:
        return a
    t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / L2))
    return (a[0] + t * dx, a[1] + t * dy)


def icon_center(kind, w, h):
    """Where to put an icon so it sits nicely in a w x h box."""
    return (w / 2, h / 2 + (4 if kind == 'ap' else 0))


class Editor(object):
    HIT = 16           # px radius for clicking a node
    SNAP = 5.0         # metres, when "Snap" is on

    def __init__(self, path=None):
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
        self.tk, self.ttk = tk, ttk
        self.fd, self.mb = filedialog, messagebox

        # model
        self.nodes, self.links = {}, {}          # id -> dict
        self.pics = {}                           # id -> picture dict
        self.walls = {}                          # id -> wall dict
        self.wall_hits, self.wall_handles = [], []
        self._pic_src, self._pic_tk = {}, {}     # image caches
        self._pic_raw = {}
        self.pic_hits = []
        self.netp = default_net()
        self.meta = {}                           # file keys kept on save
        self.next_id = 1
        # state
        self.sel = None              # ('node'|'link'|'pic'|'wall', id)
        self.tool = 'select'
        self.hover = self.hover_axis = None
        self.mouse = (0, 0)
        self.hits, self.link_hits, self.axis_hits = [], [], []
        self.range_hit = None
        self.drag = None
        self.msg = ''
        self.undo_stack, self.redo_stack = [], []
        self._undo_key = None
        self.path, self.fmt, self.dirty = None, 'normalized', False
        self.inspector = None
        self.pick_cb, self.pick_z = None, 0.0   # editor_ui: click the ground
        self._lock = False
        self.user_view = False
        # camera
        self.yaw, self.pitch = math.radians(-30), math.radians(55)
        self.scale, self.pan = 1.0, [0.0, 0.0]
        self.target = (50.0, 50.0, 0.0)

        self.props = Properties('editor')
        root = self.root = tk.Tk(className=APP_CLASS)
        set_app_icon(root)
        apply_ui_scale(root, self.props.get('ui', 'scale', '100%'))
        root.geometry(self.props.get('window', 'geometry', '1300x840'))
        root.minsize(640, 480)
        if self.props.get('ui', 'theme', 'light') == 'dark':
            C.clear()
            C.update(THEMES['dark'])
        root.configure(bg=C['bar'])
        style_ttk(root)
        Motion.load()
        self.v_motion = tk.StringVar(value=Motion.mode)
        self.v_motion.trace_add('write', lambda *a: (
            Motion.set(self.v_motion.get()),
            self.toasts.show('Animations: %s.' % self.v_motion.get())))
        self.v_titlebar = tk.StringVar(
            value='custom')      # always the app's own title bar
        self.v_renderer = tk.StringVar(
            value=self.props.get('ui', 'renderer', 'canvas'))
        self.props.bind('ui', [('renderer', self.v_renderer)])
        self.titlebar = None
        if self.v_titlebar.get() == 'custom':
            self.titlebar = TitleBar(tk, root, 'MiniEdit-WiFi',
                                            self.on_close,
                                            on_search=self.open_palette)
            if not self.titlebar.active:
                self.titlebar = None
        self.toasts = Toasts(root)
        self.gl = None                           # GPU preview (gl_view.py)
        self.decl, self.lod = Declutter(), 3     # labels (redraw_now)
        # navigation, accessibility, performance (profile/editor.ini)
        self.nav_mode = tk.StringVar(value='mouse')
        self.v_navpad = tk.BooleanVar(value=True)
        self.ui_scale = tk.StringVar(value='100%')
        self.quality = tk.StringVar(value='auto')
        self.v_fps = tk.BooleanVar(value=False)
        self.props.bind('input', [('mode', self.nav_mode),
                                  ('nav_buttons', self.v_navpad)])
        self.props.bind('ui', [('scale', self.ui_scale)])
        self.props.bind('performance', [('quality', self.quality),
                                        ('show_fps', self.v_fps)])
        self.perf = Perf(self.quality.get())
        self.quality.trace_add('write', lambda *a: (
            self.perf.set_mode(self.quality.get()), self.redraw()))
        self.navpad = _NavPad(self)
        self.longpress = _LongPress(self)
        self.cam_saver = _CamSaver(self)
        self.actions, self._ptab = [], ''
        self._rd_pending = False
        self.v_ranges = tk.BooleanVar(value=True)
        self.v_sphere = tk.BooleanVar(value=True)
        self.v_labels = tk.BooleanVar(value=True)
        self.v_snap = tk.BooleanVar(value=False)
        self.v_clients = tk.BooleanVar(value=True)
        self.v_outline = tk.BooleanVar(value=False)
        self.v_walls = tk.BooleanVar(value=True)
        self.v_wall_names = tk.BooleanVar(value=False)  # name, material, dB
        self.v_vlan_tags = tk.BooleanVar(value=True)    # VLANs on cables
        self.v_port_labels = tk.BooleanVar(value=True)  # eth3 at cable ends
        self.v_ask_ports = tk.BooleanVar(value=True)    # pick ports on connect
        self.wall_mode_label = tk.StringVar(value=WALL_MODES[1][1])
        self.v_dark = tk.BooleanVar(
            value=self.props.get('ui', 'theme', 'light') == 'dark')
        self.v_links = tk.BooleanVar(value=True)
        self.v_autosave = tk.BooleanVar(value=True)
        self.autosave_min = max(self.props.get('autosave', 'minutes', 2.0),
                                0.25)
        self.view_saved, self._view_last = None, None
        self.spawn_choice = {}                   # kind -> preset name
        self.v_ask_spawn = tk.BooleanVar(value=True)
        self.tree = None                         # devices list panel
        self.wall_ask = self.props.get('ui', 'wall_ask', True)
        self.last_wall = default_wall()
        self.link_kind = tk.StringVar(value='wired')

        self.props.bind('ui', [
            ('ranges', self.v_ranges), ('outline', self.v_outline),
            ('sphere', self.v_sphere), ('labels', self.v_labels),
            ('clients', self.v_clients), ('walls', self.v_walls),
            ('wall_names', self.v_wall_names),
            ('vlan_tags', self.v_vlan_tags),
            ('port_labels', self.v_port_labels),
            ('ask_ports', self.v_ask_ports),
            ('links', self.v_links), ('snap', self.v_snap),
            ('wall_mode', self.wall_mode_label),
            ('link_kind', self.link_kind),
            ('ask_preset_on_spawn', self.v_ask_spawn)])
        self.props.bind('autosave', [('enabled', self.v_autosave)])
        self.build_toolbar()
        self.guide = Guide(tk, root, self.guide_steps,
                                  self.guide_action)
        if self.props.get('ui', 'guide', True):
            self.guide.frame.pack(side='top', fill='x')
        else:
            self.guide.visible = False
        tab = self.props.get('window', 'ribbon_tab', 'Home')
        if tab in self.ribbon.tabs:
            self.ribbon.select(tab)
        if self.props.get('window', 'ribbon_collapsed', False):
            self.ribbon.toggle()
        self.status = tk.Label(root, anchor='nw', justify='left', padx=10,
                               pady=4, bg=C['bar'], fg=C['text'], height=5,
                               font=('TkDefaultFont', 9))  # fixed height:
        #                                    no canvas resize / re-fit
        self.status.pack(side='bottom', fill='x')     # always visible
        self.canvas = tk.Canvas(root, width=1100, height=600, bg=C['bg'],
                                highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)

        cv = self.canvas
        cv.bind('<Configure>', self.on_resize)
        cv.bind('<ButtonPress-1>', self.on_press)
        cv.bind('<B1-Motion>', self.on_drag)
        cv.bind('<ButtonRelease-1>', self.on_release)
        cv.bind('<Double-Button-1>', self.on_double)
        for b in ('2', '3'):
            cv.bind('<ButtonPress-%s>' % b, self.on_pan_start)
            cv.bind('<B%s-Motion>' % b, self.on_pan)
            cv.bind('<ButtonRelease-%s>' % b, self.on_pan_end)
        cv.bind('<Motion>', self.on_motion)
        cv.bind('<Leave>', lambda e: (self.set_hover(None, None),
                                      self._nav_hover(None)))
        bind_navigation(self, cv)
        root.bind('<Key>', self.on_key)
        for seq in ('<Control-k>', '<Control-K>', '<Control-space>'):
            root.bind(seq, lambda e: (self.open_palette(), 'break')[1])
        root.bind('<F1>', lambda e: self.show_controls())
        root.bind('<Shift-F10>', lambda e: self.menu_for_selection())
        for seq, fn in (('<Control-s>', self.save), ('<Control-S>', self.save_as),
                        ('<Control-o>', self.open), ('<Control-n>', self.new),
                        ('<Control-e>', self.export_py),
                        ('<Control-z>', self.undo), ('<Control-y>', self.redo),
                        ('<Control-d>', self.duplicate_selection),
                        ('<Control-g>', self.group_walls),
                        ('<Control-G>', self.ungroup_walls),
                        ('<Control-l>', self.toggle_lock),
                        ('<Control-Z>', self.redo)):
            root.bind(seq, lambda e, f=fn: (f(), 'break')[1])
        root.protocol('WM_DELETE_WINDOW', self.on_close)

        self.set_tool('select')
        self.on_toggle()
        root.after(300, self.guide.refresh)
        if path:
            self.open_path(path)
        else:
            root.after(250, self.show_start)
        self.update_title()
        root.after(80, self.fit if not path else (lambda: None))
        root.after(700, self.cam_saver.arm)
        root.after(int(self.autosave_min * 60000), self.autosave_tick)

    # --------------------------------------------------------- toolbar ----
    def _btn(self, parent, text, cmd, accent=False, side='left', width=None,
             hint=None):
        b = flat_button(self.tk, parent, text, cmd, accent=accent,
                               icon_name=BTN_ICONS.get(text), width=width,
                               compact=True)
        b.pack(side=side, padx=2, pady=1)
        self.register(text, cmd)
        if hint:
            _Hint(b, hint)
        return b

    def register(self, text, cmd):
        """Make an action searchable in the command palette (Ctrl+K)."""
        label = ('%s: %s' % (self._ptab, text)) if self._ptab else text
        if all(l != label for l, _ in self.actions):
            self.actions.append((label, cmd))

    def open_palette(self):
        _Palette(self.root, self.actions + self.extra_actions(),
                 intents=self.intents)

    def extra_actions(self):
        acts = [('Camera: zoom in', lambda: NAV_ACTIONS['zoom_in'](self)),
                ('Camera: zoom out', lambda: NAV_ACTIONS['zoom_out'](self)),
                ('Camera: rotate left', lambda: NAV_ACTIONS['rot_l'](self)),
                ('Camera: rotate right', lambda: NAV_ACTIONS['rot_r'](self)),
                ('Camera: tilt up', lambda: NAV_ACTIONS['tilt_up'](self)),
                ('Camera: tilt down', lambda: NAV_ACTIONS['tilt_down'](self)),
                ('Help: controls & shortcuts (F1)', self.show_controls)]
        for kind in KINDS:
            acts.append(('Insert: %s (click to place)' % KIND_LABEL[kind],
                         lambda k=kind: self.set_tool(k)))
        for k, l in NAV_MODES:
            acts.append(('Settings: navigation for %s' % l.lower(),
                         lambda k=k: self.nav_mode.set(k)))
        for k, l in QUALITY_LABELS:
            acts.append(('Settings: quality %s' % l,
                         lambda k=k: self.quality.set(k)))
        return acts

    def _tab(self, rb, name):
        self._ptab = name
        return rb.tab(name)

    def _icon(self, cv, what):
        if what in KINDS:
            draw_icon(cv, what, *icon_center(what, 30, 24), s=0.8)
        elif what == 'select':
            cv.create_polygon(11, 2, 11, 19, 15, 15, 18, 22, 21, 21, 18, 14,
                              23, 14, fill=C['text'], outline='white')
        elif what == 'picture':
            cv.create_rectangle(4, 3, 26, 21, fill='white', outline=C['text'])
            cv.create_polygon(6, 19, 13, 10, 18, 16, 21, 13, 25, 19,
                              fill=C['y'], outline='')
            cv.create_oval(19, 5, 24, 10, fill=C['sta'], outline='')
        elif what == 'wall':
            col = WALL_MATERIALS['brick'][1]
            cv.create_polygon(5, 9, 19, 4, 26, 8, 12, 13, fill=_mix(
                col, '#ffffff', 0.35), outline=C['text'])
            cv.create_polygon(5, 9, 12, 13, 12, 22, 5, 18, fill=_mix(
                col, '#000000', 0.25), outline=C['text'])
            cv.create_polygon(12, 13, 26, 8, 26, 17, 12, 22, fill=col,
                              outline=C['text'])
            for y in (15, 18):
                cv.create_line(12, y + 1, 26, y - 4, fill=_mix(col, '#ffffff',
                                                               0.4))
        else:                                                   # link
            cv.create_line(7, 19, 23, 6, fill=C['wired'], width=3)
            for x, y in ((7, 19), (23, 6)):
                cv.create_oval(x - 4, y - 4, x + 4, y + 4, fill=C['ap'],
                               outline='white')

    def _tool(self, parent, tool, text, command=None):
        """Icon-over-label button. With command it is an action button,
        otherwise it selects an editing tool."""
        tk = self.tk
        f = tk.Frame(parent, bg=C['bar'], padx=2, pady=1,
                     highlightthickness=1, highlightbackground=C['bar'])
        cv = tk.Canvas(f, width=30, height=24, bg=C['bar'],
                       highlightthickness=0)
        self._icon(cv, tool)
        cv.pack(side='top')
        lb = tk.Label(f, text=text, bg=C['bar'], fg=C['text'],
                      font=('TkDefaultFont', 8), width=8)
        lb.pack(side='top')
        cb = command or (lambda t=tool: self.set_tool(t))
        self.register(text if command else 'Tool: %s' % text, cb)
        for w in (f, cv, lb):
            w.bind('<Button-1>', lambda e: cb())
            w.bind('<Enter>', lambda e, ww=(f, cv, lb): self._hl(ww, True))
            w.bind('<Leave>', lambda e, ww=(f, cv, lb): self._hl(ww, False))
        f.pack(side='left', padx=1)
        if command is None:
            self.tool_widgets[tool] = (f, cv, lb)
        return f

    def _hl(self, ww, on):
        f = ww[0]
        if f.cget('bg') == C['btn']:         # active tool keeps its look
            return
        f.config(highlightbackground=C['grid_major'] if on else C['bar'])

    def _menu(self, parent):
        return self.tk.Menu(parent, tearoff=0, bg=C['bar'], fg=C['text'],
                            activebackground=C['ap'],
                            activeforeground='white', selectcolor=C['ap'],
                            relief='flat', bd=0)

    def build_menu(self):
        tk = self.tk
        m = self._menu(self.root)
        fm = self._menu(m)
        for label, cmd, acc in (('New', self.new, 'Ctrl+N'),
                                ('New from template...',
                                 self.new_from_template, ''),
                                ('Open...', self.open, 'Ctrl+O'),
                                ('Save', self.save, 'Ctrl+S'),
                                ('Save as...', self.save_as, 'Ctrl+Shift+S'),
                                ('Export Python script...', self.export_py,
                                 'Ctrl+E')):
            fm.add_command(label=label, command=cmd, accelerator=acc)
        fm.add_separator()
        fm.add_command(label='Start page / recent files...',
                       command=self.show_start)
        self.recent_menu = self._menu(fm)
        fm.add_cascade(label='Recent files', menu=self.recent_menu)
        fm.configure(postcommand=self.fill_recent_menu)
        fm.add_checkbutton(label='Auto-save (every %g min)' % self.autosave_min,
                           variable=self.v_autosave)
        fm.add_separator()
        fm.add_command(label='Quit', command=self.on_close)
        m.add_cascade(label='File', menu=fm)
        em = self._menu(m)
        em.add_command(label='Undo', command=self.undo, accelerator='Ctrl+Z')
        em.add_command(label='Redo', command=self.redo, accelerator='Ctrl+Y')
        em.add_separator()
        em.add_command(label='Inspector', command=self.open_inspector,
                       accelerator='I')
        em.add_command(label='Devices & connections list',
                       command=self.open_tree, accelerator='D')
        em.add_command(label='Duplicate selection',
                       command=self.duplicate_selection, accelerator='Ctrl+D')
        em.add_command(label='Device presets...', command=self.manage_presets)
        em.add_command(label='Group selected walls', command=self.group_walls,
                       accelerator='Ctrl+G')
        em.add_command(label='Ungroup walls', command=self.ungroup_walls,
                       accelerator='Ctrl+Shift+G')
        em.add_command(label='Lock / unlock selection',
                       command=self.toggle_lock, accelerator='Ctrl+L')
        em.add_command(label='Delete selection', command=self.delete_selection,
                       accelerator='Del')
        m.add_cascade(label='Edit', menu=em)
        im = self._menu(m)
        for kind in KINDS:
            im.add_command(label=KIND_LABEL[kind].capitalize(),
                           command=lambda k=kind: self.set_tool(k))
        im.add_separator()
        for lk in LINK_KINDS:
            im.add_command(label='%s link' % LINK_LABEL[lk],
                           command=lambda k=lk: self.pick_link(k))
        im.add_separator()
        im.add_command(label='Wall (drag a zone)',
                       command=lambda: self.set_tool('wall'), accelerator='W')
        im.add_command(label='Picture...', command=self.insert_picture,
                       accelerator='P')
        m.add_cascade(label='Insert', menu=im)
        vm = self.view_menu = self._menu(m)
        vm.add_command(label='3D view', command=self.view_3d, accelerator='3')
        vm.add_command(label='Top view', command=self.view_top,
                       accelerator='T')
        vm.add_command(label='Fit', command=self.fit, accelerator='F')
        vm.add_separator()
        nav = self._menu(vm)
        for k, l in NAV_MODES:
            nav.add_radiobutton(label=l, value=k, variable=self.nav_mode)
        nav.add_separator()
        nav.add_checkbutton(label='On-screen camera buttons',
                            variable=self.v_navpad, command=self.redraw)
        vm.add_cascade(label='Navigation', menu=nav)
        qm = self._menu(vm)
        for k, l in QUALITY_LABELS:
            qm.add_radiobutton(label=l, value=k, variable=self.quality)
        qm.add_separator()
        qm.add_checkbutton(label='Show frame time', variable=self.v_fps,
                           command=self.redraw)
        vm.add_cascade(label='Performance', menu=qm)
        um = self._menu(vm)
        for v in UI_SCALES:
            um.add_radiobutton(label=v, value=v, variable=self.ui_scale,
                               command=lambda: self.say(
                                   'UI size %s: restart the editor to apply.'
                                   % self.ui_scale.get()))
        vm.add_cascade(label='UI size', menu=um)
        vm.add_separator()
        for label, var in self.toggles:
            vm.add_checkbutton(label=label, variable=var,
                               command=self.on_toggle)
        vm.add_separator()
        for key, label in WALL_MODES:
            vm.add_radiobutton(label=label, value=label,
                               variable=self.wall_mode_label,
                               command=self.redraw)
        vm.add_separator()
        vm.add_checkbutton(label='Dark mode', variable=self.v_dark,
                           command=self.toggle_theme)
        vm.add_command(label='Collapse / expand ribbon',
                       command=lambda: self.ribbon.toggle(),
                       accelerator='Ctrl+F1')
        m.add_cascade(label='View', menu=vm)
        nm = self._menu(m)
        nm.add_command(label='Auto-configure...',
                       command=self.auto_configure_dialog)
        nm.add_command(label='Generate random topology...',
                       command=self.random_dialog)
        nm.add_command(label='Check network', command=self.check_network)
        nm.add_separator()
        nm.add_command(label='Network options (Inspector)',
                       command=self.open_net_options)
        nm.add_command(label='Network settings (VLANs, DHCP, firewalls, '
                       'auth, accounts, routines, day/night)...',
                       command=self.open_net_settings)
        nm.add_command(label='Device settings...',
                       command=self.open_device_settings)
        m.add_cascade(label='Network', menu=nm)
        hm = self._menu(m)
        hm.add_command(label='Controls & shortcuts', command=self.show_controls,
                       accelerator='F1')
        hm.add_command(label='Command palette', command=self.open_palette,
                       accelerator='Ctrl+K')
        hm.add_command(label='Wall materials', command=lambda: self.mb.showinfo(
            'Wall materials', '\n'.join(
                '%-9s %5s dB' % (m_, fmt_num(WALL_MATERIALS[m_][0]))
                for m_ in MATERIAL_ORDER if m_ != 'custom') +
            '\n\nTypical attenuation per wall at 2.4 GHz (5 GHz is usually '
            'a few dB worse). Choose "custom" to type your own value.',
            parent=self.root))
        hm.add_separator()
        hm.add_command(label='About...', command=lambda: self.mb.showinfo(
            'About', 'MiniEdit-WiFi topology editor\nVersion %s\n\nFiles '
            'are saved with this version; files from older versions are '
            'fixed up when opened.' % APP_VERSION, parent=self.root))
        m.add_cascade(label='Help', menu=hm)
        if getattr(self, 'titlebar', None):
            self.titlebar.attach_menu(m)          # menus in the title bar
        else:
            self.root.config(menu=m)

    def fill_recent_menu(self):
        m = self.recent_menu
        m.delete(0, 'end')
        files = self.recent_files()
        if not files:
            m.add_command(label='(none yet)', state='disabled')
        for f in files:
            m.add_command(label='%s   -   %s' % (os.path.basename(f),
                                                os.path.dirname(f)),
                          command=lambda f=f: self.open_recent(f))

    def pick_link(self, kind):
        self.link_kind.set(kind)
        self.set_tool('link')

    def wall_mode(self):
        lab = self.wall_mode_label.get()
        for k, l in WALL_MODES:
            if l == lab:
                return k
        return 'solid'

    def on_toggle(self):
        """A SHOW checkbox changed: keep dependent controls in sync."""
        if self.v_ranges.get():
            self.cb_outline.pack(side='left', after=self.cb_ranges)
        else:
            self.cb_outline.pack_forget()
        st = 'normal' if self.v_ranges.get() else 'disabled'
        try:
            idx = self.view_menu.index('Ranges: outline only')
            self.view_menu.entryconfig(idx, state=st)
        except Exception:
            pass
        st = 'readonly' if self.v_walls.get() else 'disabled'
        self.cb_wallmode.config(state=st)
        self.redraw()

    def toggle_theme(self):
        name = 'dark' if self.v_dark.get() else 'light'
        apply_theme(self.root, name)
        self.props.set('ui', 'theme', name)
        self.props.save()
        self.set_tool(self.tool)
        if self.tree and self.tree.alive:
            self.tree.refresh()
        self.redraw()

    def build_toolbar(self):
        """Word-like ribbon: tabs Home / Insert / Walls / Picture / View,
        each with captioned groups. Collapse it with the button on the
        right, a double-click on a tab, or Ctrl+F1."""
        tk, ttk = self.tk, self.ttk
        self.toggles = (('Ranges', self.v_ranges),
                        ('Ranges: outline only', self.v_outline),
                        ('Sphere', self.v_sphere),
                        ('Labels', self.v_labels),
                        ('Links', self.v_links),
                        ('AP clients', self.v_clients),
                        ('Walls', self.v_walls),
                        ('Wall names', self.v_wall_names),
                        ('VLAN labels on cables', self.v_vlan_tags),
                        ('Port labels on cables', self.v_port_labels),
                        ('Ask for ports when connecting', self.v_ask_ports),
                        ('Snap %g m' % self.SNAP, self.v_snap))
        self.build_menu()
        self.tool_widgets = {}
        rb = self.ribbon = _Ribbon(tk, self.root)
        rb.frame.pack(fill='x')
        self.toolbar = rb

        def rows(g):
            r1, r2 = tk.Frame(g, bg=C['bar']), tk.Frame(g, bg=C['bar'])
            r1.pack(anchor='w')
            r2.pack(anchor='w')
            return r1, r2

        def check(parent, text, var, cmd=None, hint=None):
            c = tk.Checkbutton(parent, text=text, variable=var, bg=C['bar'],
                               fg=C['text'], selectcolor=C['btn'],
                               activebackground=C['bar'],
                               activeforeground=C['text'],
                               highlightthickness=0, font=('TkDefaultFont', 9),
                               command=cmd or self.on_toggle, cursor='hand2')
            c.pack(side='left', padx=2)
            fn = cmd or self.on_toggle
            self.register('Toggle %s' % text,
                          lambda v=var, f=fn: (v.set(not v.get()), f()))
            if hint:
                _Hint(c, hint)
            return c

        def combo(parent, var, pairs, width, cmd=None):
            """Read-only choice; the tk var holds the key, the box shows
            the label."""
            show = tk.StringVar(value=label_of(pairs, var.get()))
            cb = ttk.Combobox(parent, textvariable=show, state='readonly',
                              values=[l for _, l in pairs], width=width)
            cb.pack(side='left', padx=2)

            def picked(e=None):
                var.set(key_of(pairs, show.get()))
                if cmd:
                    cmd()
                self.canvas.focus_set() if hasattr(self, 'canvas') else None
            cb.bind('<<ComboboxSelected>>', picked)
            var.trace_add('write', lambda *a: show.set(
                label_of(pairs, var.get())))
            return cb

        # ---- Home
        home = self._tab(rb, 'Home')
        g = rb.group(home, 'FILE')
        r1, r2 = rows(g)
        self._btn(r1, 'New', self.new, width=5)
        self._btn(r1, 'Open', self.open, width=5)
        self._btn(r1, 'Recent', self.show_start, width=6)
        self._btn(r1, 'Save', self.save, width=5)
        self._btn(r2, 'Save as', self.save_as, width=8)
        self._btn(r2, 'Export .py', self.export_py, width=8)
        check(r2, 'Auto-save', self.v_autosave)
        g = rb.group(home, 'EDIT')
        r1, r2 = rows(g)
        self._btn(r1, 'Inspector', self.open_inspector, accent=True, width=8)
        self._btn(r1, 'Duplicate', self.duplicate_selection, width=8)
        self._btn(r2, 'Undo', self.undo, width=8)
        self._btn(r2, 'Redo', self.redo, width=8)
        self._btn(r2, 'Delete', self.delete_selection, width=6)
        g = rb.group(home, 'SELECT')
        self._tool(g, 'select', 'Select')
        col = tk.Frame(g, bg=C['bar'])
        col.pack(side='left', padx=2)
        self._btn(col, 'Devices list', self.open_tree, side='top', width=10)
        self._btn(col, 'Lock / unlock', self.toggle_lock, side='top', width=10)
        g = rb.group(home, 'RANGE  (selected device, or drag its range handle)')
        top = tk.Frame(g, bg=C['bar'])
        top.pack(side='top', fill='x')
        self.range_name = tk.Label(top, text='select an AP, station or car',
                                   bg=C['bar'], fg=C['muted'], anchor='w',
                                   font=('TkDefaultFont', 9))
        self.range_name.pack(side='left')
        bot = tk.Frame(g, bg=C['bar'])
        bot.pack(side='top', pady=(3, 0))
        self.slider = tk.Scale(bot, from_=0, to=300, orient='horizontal',
                               length=190, resolution=1, showvalue=0,
                               bg=C['ap_ring'], highlightthickness=0, bd=1,
                               troughcolor=C['btn'], sliderrelief='flat',
                               activebackground=C['ap'], sliderlength=14,
                               width=11, command=self.on_slider)
        self.slider.pack(side='left')
        self.range_var = tk.StringVar()
        self.range_entry = tk.Entry(bot, textvariable=self.range_var, width=7,
                                    relief='flat', bg=C['btn'], fg=C['text'],
                                    insertbackground=C['text'],
                                    highlightthickness=1,
                                    highlightbackground=C['grid_major'],
                                    highlightcolor=C['ap'], justify='right')
        self.range_entry.pack(side='left', padx=(6, 2))
        self.range_entry.bind('<Return>', self.on_range_entry)
        self.range_entry.bind('<KP_Enter>', self.on_range_entry)
        self.range_entry.bind('<FocusOut>', self.on_range_entry)
        tk.Label(bot, text='m', bg=C['bar'], fg=C['muted']).pack(side='left')

        # ---- Insert
        ins = self._tab(rb, 'Insert')
        g = rb.group(ins, 'DEVICES  (click the grid to place)')
        for kind, text in (('ap', 'AP'), ('sta', 'Station'), ('car', 'Car'),
                           ('host', 'Host'), ('switch', 'Switch'),
                           ('ctrl', 'Controller')):
            self._tool(g, kind, text)
        g = rb.group(ins, 'CONNECT  (drag device to device)')
        self._tool(g, 'link', 'Link')
        col = tk.Frame(g, bg=C['bar'])
        col.pack(side='left', padx=(2, 0))
        cb = ttk.Combobox(col, textvariable=self.link_kind,
                          values=LINK_KINDS, state='readonly', width=7)
        cb.pack(side='top', pady=(2, 1))
        cb.bind('<<ComboboxSelected>>', lambda e: (self.set_tool('link'),
                                                   self.canvas.focus_set()))
        self.link_help = tk.Label(col, bg=C['bar'], fg=C['muted'],
                                  font=('TkDefaultFont', 7), width=17,
                                  anchor='w')
        self.link_help.pack(side='top')
        self.link_kind.trace_add('write', lambda *a: self.link_help.config(
            text=LINK_HELP[self.link_kind.get()]))
        self.link_help.config(text=LINK_HELP['wired'])
        g = rb.group(ins, 'DEVICE PRESETS')
        r1, r2 = rows(g)
        check(r1, 'Ask on spawn', self.v_ask_spawn)
        self._btn(r2, 'Manage presets', self.manage_presets, width=13)
        g = rb.group(ins, 'BUILD')
        self._tool(g, 'wall', 'Wall')
        self._tool(g, 'picture', 'Picture', command=self.insert_picture)

        # ---- Walls
        wt = self._tab(rb, 'Walls')
        g = rb.group(wt, 'WALLS  (Shift+click: multi-select)')
        self._tool(g, 'wall', 'Draw wall', command=lambda: self.set_tool('wall'))
        r1, r2 = rows(g)
        self._btn(r1, 'Group', self.group_walls, width=8)
        self._btn(r1, 'Lock', self.toggle_lock, width=8)
        self._btn(r2, 'Ungroup', self.ungroup_walls, width=8)
        self._btn(r2, 'Duplicate', self.duplicate_wall, width=8)
        g = rb.group(wt, 'NEW WALLS  (extruded from base Z)')
        r1, r2 = rows(g)
        self.v_wall_z = tk.StringVar()
        self.v_wall_h = tk.StringVar()
        for row, label, var, key, hint in (
                (r1, 'base Z (m)', self.v_wall_z, 'z',
                 'Height the next walls start from: 0 = the floor, 3 = an '
                 'upper floor or a mezzanine. You draw them on that level.'),
                (r2, 'height (m)', self.v_wall_h, 'height',
                 'How tall the next walls are (0 = a flat 2D wall that '
                 'blocks at any height).')):
            tk.Label(row, text=label, bg=C['bar'], fg=C['muted'],
                     font=FONT_SMALL, width=10,
                     anchor='w').pack(side='left')
            ent = tk.Entry(row, textvariable=var, width=6, relief='flat',
                           bg=C['btn'], fg=C['text'], insertbackground=C[
                               'text'], highlightthickness=1,
                           highlightbackground=C['border'],
                           highlightcolor=C['focus'])
            ent.pack(side='left', padx=2)
            for seq in ('<Return>', '<FocusOut>', '<KP_Enter>'):
                ent.bind(seq, lambda e, k=key, v=var, w=ent:
                         self.set_new_wall(k, v, w))
            _Hint(ent, hint)
        self.sync_new_wall()
        g = rb.group(wt, 'DISPLAY')
        r1, r2 = rows(g)
        check(r1, 'Show walls', self.v_walls)
        check(r1, 'Names', self.v_wall_names,
              hint='Wall names, material and loss on the walls (a selected '
                   'wall always shows its own).')
        tk.Label(r2, text='camera:', bg=C['bar'], fg=C['muted'],
                 font=('TkDefaultFont', 8)).pack(side='left', padx=(2, 2))
        self.cb_wallmode = ttk.Combobox(
            r2, textvariable=self.wall_mode_label, state='readonly', width=22,
            values=[l for _, l in WALL_MODES])
        self.cb_wallmode.pack(side='left')
        self.cb_wallmode.bind('<<ComboboxSelected>>', lambda e: (
            self.redraw(), self.canvas.focus_set()))

        # ---- Picture
        pt = self._tab(rb, 'Picture')
        g = rb.group(pt, 'PICTURE')
        self._tool(g, 'picture', 'Insert', command=self.insert_picture)
        g = rb.group(pt, 'TRANSFORM  (selected picture)')
        r1, r2 = rows(g)
        self._btn(r1, 'Rotate 90°', lambda: self.pic_rotate(), width=10)
        self._btn(r1, 'Flip H', lambda: self.pic_flag('flip_h'), width=7)
        self._btn(r2, 'Crop...', self.open_inspector, width=10)
        self._btn(r2, 'Flip V', lambda: self.pic_flag('flip_v'), width=7)
        g = rb.group(pt, 'ADJUST')
        r1, r2 = rows(g)
        self._btn(r1, 'Grayscale', lambda: self.pic_flag('grayscale'), width=9)
        self._btn(r1, 'Invert', lambda: self.pic_flag('invert'), width=7)
        self._btn(r2, 'White to clear', lambda: self.pic_flag('key_white'),
                  width=11)
        self._btn(r2, 'Reset', self.pic_reset, width=5)
        g = rb.group(pt, 'ARRANGE')
        r1, r2 = rows(g)
        self._btn(r1, 'Fit to network', self.pic_fit, width=12)
        self._btn(r2, 'Lock / unlock', self.toggle_lock, width=12)

        # ---- View
        vt = self._tab(rb, 'View')
        g = rb.group(vt, 'CAMERA')
        r1, r2 = rows(g)
        self._btn(r1, '3D', self.view_3d, width=4)
        self._btn(r1, 'Top', self.view_top, width=4)
        self._btn(r1, 'Fit', self.fit, width=4)
        check(r2, 'Navigation buttons', self.v_navpad, self.redraw,
              hint='Camera buttons in the bottom-right corner: pan, zoom, '
              'rotate, tilt, fit. The camera is saved automatically.')
        g = rb.group(vt, 'SHOW')
        r1, r2 = rows(g)
        self.cb_ranges = check(r1, 'Ranges', self.v_ranges)
        self.cb_outline = check(r1, 'outline only', self.v_outline)
        check(r1, 'Sphere', self.v_sphere)
        check(r2, 'Labels', self.v_labels)
        self.label_mode = tk.StringVar(
            value=self.props.get('ui', 'label_mode', 'auto'))
        self.props.bind('ui', [('label_mode', self.label_mode)])
        combo(r2, self.label_mode, LABEL_MODES, 20, cmd=self.redraw)
        check(r2, 'Links', self.v_links)
        check(r2, 'AP clients', self.v_clients)
        check(r2, 'Snap %g m' % self.SNAP, self.v_snap)
        g = rb.group(vt, 'TEXT & BADGES')
        r1, r2 = rows(g)
        check(r1, 'VLAN labels', self.v_vlan_tags,
              hint='VLAN badges on cables: "VLAN 20 · guest" (access) or '
                   '"trunk · staff, guest".')
        check(r1, 'Wall names', self.v_wall_names,
              hint='Name, material and loss on each wall (a selected wall '
                   'always shows its own).')
        check(r2, 'Port labels', self.v_port_labels,
              hint='The port at each end of a cable (eth3, wan...).')
        check(r2, 'AP client count', self.v_clients,
              hint='The number badge on access points and the lines to '
                   'their clients.')
        g = rb.group(vt, 'THEME')
        check(g, 'Dark mode', self.v_dark, self.toggle_theme)

        # ---- Network
        nt = self._tab(rb, 'Network')
        g = rb.group(nt, 'AUTOMATIC')
        r1, r2 = rows(g)
        self._btn(r1, 'Auto-configure...', self.auto_configure_dialog,
                  accent=True, width=17,
                  hint='Fix the usual problems in one go: unique IPs, '
                  'non-overlapping channels, a controller (or standalone '
                  'APs), cables between the APs, same SSID for roaming.')
        self._btn(r2, 'Random topology...', self.random_dialog, width=17,
                  hint='Generate a random network (APs, stations, cars, '
                  'hosts, rooms with walls) to test the simulation.')
        g = rb.group(nt, 'CHECK')
        self._btn(g, 'Check network', self.check_network, width=13,
                  accent=True,
                  hint='Lists what would stop the simulation from working: '
                  'stations out of range, APs without a controller, APs '
                  'not connected to each other, duplicate IPs...')
        g = rb.group(nt, 'RUN')
        r1, r2 = rows(g)
        self._btn(r1, 'Export .py', self.export_py, width=15)
        self._btn(r2, 'Network options', self.open_net_options, width=15,
                  hint='Propagation model, wmediumd, auto association, IP '
                  'base... (Inspector with nothing selected)')
        g = rb.group(nt, 'CONFIGURE')
        r1, r2 = rows(g)
        self._btn(r1, 'Network settings...', self.open_net_settings,
                  width=17, hint='VLANs and subnets, DHCP servers, '
                  'firewalls, auth services, accounts and access rules, '
                  'routines, day/night.')
        self._btn(r2, 'Device settings...', self.open_device_settings,
                  width=17, hint='Selected device: SSIDs / BSSIDs / '
                  'security (AP), credentials (station), preplanned '
                  'commands.')

        # ---- Settings
        stt = self._tab(rb, 'Settings')
        g = rb.group(stt, 'NAVIGATION')
        r1, r2 = rows(g)
        tk.Label(r1, text='input:', bg=C['bar'], fg=C['muted'],
                 font=('TkDefaultFont', 8)).pack(side='left')
        combo(r1, self.nav_mode, NAV_MODES, 10)
        check(r2, 'On-screen buttons', self.v_navpad, self.redraw)
        g = rb.group(stt, 'PERFORMANCE')
        r1, r2 = rows(g)
        tk.Label(r1, text='quality:', bg=C['bar'], fg=C['muted'],
                 font=('TkDefaultFont', 8)).pack(side='left')
        combo(r1, self.quality, QUALITY_LABELS, 15)
        check(r2, 'Show frame time', self.v_fps, self.redraw)
        g = rb.group(stt, 'ACCESSIBILITY')
        r1, r2 = rows(g)
        tk.Label(r1, text='UI size:', bg=C['bar'], fg=C['muted'],
                 font=('TkDefaultFont', 8)).pack(side='left')
        combo(r1, self.ui_scale, [(v, v) for v in UI_SCALES], 6,
              cmd=lambda: self.say('UI size %s: restart the editor to apply.'
                                   % self.ui_scale.get()))
        check(r2, 'Dark mode', self.v_dark, self.toggle_theme)
        g = rb.group(stt, 'MOTION')
        r1, r2 = rows(g)
        tk.Label(r1, text='animations:', bg=C['bar'], fg=C['muted'],
                 font=FONT_SMALL).pack(side='left')
        combo(r1, self.v_motion, MOTION_MODES, 16)
        self.v_guide = tk.BooleanVar(value=self.props.get('ui', 'guide',
                                                          True))
        self.props.bind('ui', [('guide', self.v_guide)])
        check(r2, 'Next-step guide', self.v_guide,
              lambda: self.guide.set_visible(self.v_guide.get()))
        g = rb.group(stt, 'WINDOW & GPU')
        r1, r2 = rows(g)
        tk.Label(r2, text='3D view:', bg=C['bar'], fg=C['muted'],
                 font=FONT_SMALL).pack(side='left')
        combo(r2, self.v_renderer, RENDERERS, 18, cmd=self.apply_renderer)
        g = rb.group(stt, 'HELP')
        r1, r2 = rows(g)
        self._btn(r1, 'Controls (F1)', self.show_controls, width=13)
        self._btn(r2, 'Search (Ctrl+K)', self.open_palette, width=13)
        self._ptab = ''
        for text, fn in (('Help  F1', self.show_controls),
                         ('Search  Ctrl+K', self.open_palette)):
            lb = tk.Label(rb.extra, text=text, bg=C['tabs'], fg=C['ap'],
                          cursor='hand2', font=('TkDefaultFont', 8, 'bold'),
                          padx=8)
            lb.pack(side='right')
            lb.bind('<Button-1>', lambda e, f=fn: f())
        self.root.bind('<Control-F1>', lambda e: rb.toggle())
        self.register('Settings: instant transitions (no animations)',
                      lambda: self.v_motion.set('instant'))
        self.register('Settings: smooth animations',
                      lambda: self.v_motion.set('smooth'))
        self.register('View: GPU 3D preview (OpenGL)',
                      lambda: self.v_renderer.set('gpu') or
                      self.apply_renderer())

    # -------------------------------------------------- range entry ----
    def on_range_entry(self, e=None):
        n = self.sel_node()
        if not n or n['kind'] not in WIRELESS_KINDS:
            return
        try:
            v = float(self.range_var.get().replace('m', '').strip())
        except ValueError:
            self.range_entry.config(bg=C['bad_entry'])
            return
        self.range_entry.config(bg=C['btn'])
        if v < 0 or abs(v - self.rng(n)) < 1e-9:
            return
        self.push_undo()
        n['p']['range'] = round(v, 2)
        self.changed()

    # ------------------------------------------------ picture tools ----
    def _pic_or_msg(self):
        pic = self.sel_pic()
        if pic is None:
            self.msg = 'Select a picture first (click it with the Select tool).'
            self.redraw()
        elif pic.get('locked'):
            self.msg = '!  The picture is locked.'
            self.redraw()
            return None
        return pic

    def pic_flag(self, key):
        pic = self._pic_or_msg()
        if pic is None:
            return
        self.push_undo()
        pic[key] = not pic.get(key, False)
        self.changed()

    def pic_rotate(self):
        pic = self._pic_or_msg()
        if pic is None:
            return
        self.push_undo()
        pic['rot90'] = str((int(pic.get('rot90') or 0) + 90) % 360)
        self.changed()

    def pic_reset(self):
        pic = self._pic_or_msg()
        if pic is None:
            return
        self.push_undo()
        pic.update(PIC_EDIT_DEFAULTS)
        self.changed()

    def pic_fit(self):
        pic = self._pic_or_msg()
        if pic is None:
            return
        pts = [n['xyz'] for n in self.nodes.values()] + \
            [c for w in self.walls.values() for c in wall_corners(w)]
        if not pts:
            self.msg = 'Nothing to fit the picture to yet.'
            return self.redraw()
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.push_undo()
        pic['x'], pic['y'] = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        span = max(max(xs) - min(xs), (max(ys) - min(ys)) /
                   max(self.pic_aspect(pic), 1e-6), 10)
        pic['width'] = round(span * 1.1, 2)
        pic['rotation'] = 0.0
        self.changed()

    # ------------------------------------------------- devices tree ----
    def open_tree(self):
        if self.tree and self.tree.alive:
            self.tree.top.lift()
            self.tree.refresh()
        else:
            self.tree = _TreePanel(self.tk, self.root, self)

    def draw_kind_icon(self, cv, kind, x, y):
        draw_icon(cv, kind, x, y + (3 if kind == 'ap' else 0), s=0.6,
                  ow=C['outline'])

    def tree_rows(self):
        """Devices and connections for the git-graph list."""
        name = dict((i, n['name']) for i, n in self.nodes.items())
        nodes = [(n['name'], n['kind']) for n in self.nodes.values()]
        edges = []
        for l in self.links.values():
            txt = ''
            if l['kind'] == 'wifi':
                txt = 'est. %d dBm' % round(self.est_rssi(
                    self.nodes[l['a']], self.nodes[l['b']])[0])
            elif l['kind'] == 'wired' and l['p'].get('bw') is not None:
                txt = '%s Mb/s' % fmt_num(l['p']['bw'])
            elif l['kind'] in ('adhoc', 'mesh'):
                txt = l['p'].get('ssid') or ''
            edges.append((name[l['a']], name[l['b']], l['kind'], txt))
        for aid, lst in self.associations().items():
            for i, how in lst:
                if how == 'auto':
                    edges.append((name[aid], name[i], 'auto', 'est. %d dBm' %
                                  round(self.est_rssi(self.nodes[i],
                                                      self.nodes[aid])[0])))
        ctrls = [n for n in self.nodes.values() if n['kind'] == 'ctrl']
        for n in self.nodes.values():
            if n['kind'] in ('ap', 'switch') and \
                    n['p'].get('failMode') != 'standalone':
                for c in ctrls:
                    edges.append((c['name'], n['name'], 'control', ''))
        rows = build_tree(nodes, edges)
        by = dict((n['name'], n) for n in self.nodes.values())
        for r in rows:
            n = by[r['name']]
            bits = [KIND_LABEL[n['kind']]]
            if n['p'].get('ip'):
                bits.append(str(n['p']['ip']).split('/')[0])
            if n['kind'] == 'ap':
                bits.append('ch %s' % n['p'].get('channel'))
                bits.append('%d clients' % len(
                    self.associations().get(n['id'], [])))
            if n.get('locked'):
                bits.append('locked')
            r['detail'] = '  '.join(bits)
            r['id'] = n['id']
        return rows

    def center_on(self, nid):
        n = self.nodes.get(nid)
        if n is None:
            return
        self.target = tuple(n['xyz'])
        self.pan = [0.0, 0.0]
        self.user_view = True
        self.redraw()

    def tree_select(self, row):
        self.select(('node', row['id']))

    def tree_activate(self, row):
        self.center_on(row['id'])
        self.select(('node', row['id']))
        self.open_inspector()

    def set_wifi(self, sid, aid):
        """Station / car joins this AP (replaces its Wi-Fi links)."""
        self.push_undo()
        for lid in [i for i, l in self.links.items()
                    if l['kind'] == 'wifi' and l['a'] == sid]:
            del self.links[lid]
        if aid is not None:
            lid = self.next_id
            self.next_id += 1
            self.links[lid] = {'id': lid, 'kind': 'wifi', 'a': sid, 'b': aid,
                               'p': default_link_params('wifi')}
        self.msg = '%s: %s.' % (self.nodes[sid]['name'],
                                'Wi-Fi link to %s' % self.nodes[aid]['name']
                                if aid else 'auto association')
        self.changed()

    def tree_menu(self, m, row):
        nid = row['id']
        n = self.nodes[nid]
        m.add_command(label='Go to %s' % n['name'],
                      command=lambda: self.center_on(nid))
        m.add_command(label='Inspect', command=lambda: self.tree_activate(row))
        m.add_separator()
        others = sorted((o for o in self.nodes.values() if o['id'] != nid),
                        key=lambda o: o['name'])
        if n['kind'] in ('sta', 'car'):
            sub = self._menu(m)
            for ap in (o for o in others if o['kind'] == 'ap'):
                sub.add_command(label='%s  (est. %d dBm)' % (
                    ap['name'], round(self.est_rssi(n, ap)[0])),
                    command=lambda a=ap['id']: self.set_wifi(nid, a))
            m.add_cascade(label='Connect via Wi-Fi to', menu=sub)
            m.add_command(label='Use auto association (no Wi-Fi link)',
                          command=lambda: self.set_wifi(nid, None))
        if n['kind'] != 'ctrl':
            sub = self._menu(m)
            for o in others:
                if o['kind'] != 'ctrl':
                    sub.add_command(label=o['name'], command=lambda o=o: (
                        self.link_kind.set('wired'),
                        self.add_link(nid, o['id'])))
            m.add_cascade(label='Add wired link to', menu=sub)
        mine = [l for l in self.links.values() if nid in (l['a'], l['b'])]
        if mine:
            sub = self._menu(m)
            for l in mine:
                other = self.nodes[l['b'] if l['a'] == nid else l['a']]
                sub.add_command(label='%s link to %s' % (l['kind'],
                                                         other['name']),
                                command=lambda lid=l['id']: self.remove_link(
                                    lid))
            m.add_cascade(label='Remove link', menu=sub)
        m.add_separator()
        same = [o for o in others if o['kind'] == n['kind']]
        if same:
            sub = self._menu(m)
            for o in same:
                sub.add_command(label=o['name'], command=lambda o=o:
                                self.copy_config(n, [o]))
            sub.add_separator()
            sub.add_command(label='All other %ss' % KIND_LABEL[n['kind']],
                            command=lambda: self.copy_config(n, same))
            m.add_cascade(label='Copy configuration to', menu=sub)
        m.add_command(label='Save configuration as preset...',
                      command=lambda: self.save_node_preset(n))
        m.add_command(label='Duplicate', command=lambda: self.duplicate_node(
            n))
        if n['kind'] == 'host':
            m.add_cascade(label='Set as', menu=self.set_as_menu(m, n))
        m.add_command(label='Unlock' if n.get('locked') else 'Lock',
                      command=lambda: (self.select(('node', nid)),
                                       self.toggle_lock()))
        m.add_command(label='Delete', command=lambda: (
            self.select(('node', nid)), self.delete_selection()))

    # ------------------------------------------- right-click > Set as ----
    def set_as_menu(self, parent, n):
        """Attach a service to a host in one step: the same records as
        Network settings, filled in for this host. A tick marks what it
        already does; choosing it again offers to remove it."""
        name = n['name']
        top = self.meta.setdefault('top', {})
        m = self._menu(parent)

        def has(key, field):
            return [r for r in top.get(key) or [] if r.get(field) == name]

        def item(label, key, field, fields, title, extra=None):
            mine = has(key, field)
            if mine:
                m.add_command(label='\u2713 %s  (remove)' % label,
                              command=lambda: self.drop_service(
                                  name, key, field, label))
            else:
                m.add_command(label=label + '...', command=lambda: self.add_service(
                    name, key, field, fields, title, extra))
        item('DHCP server', 'dhcp', 'node', DHCP_FIELDS, 'DHCP server',
             {'name': 'dhcp-%s' % name})
        item('Firewall', 'firewalls', 'node', FIREWALL_FIELDS, 'Firewall')
        item('NAT / PAT router', 'nat', 'router', NAT_FIELDS, 'NAT / PAT',
             {'name': 'nat-%s' % name})
        item('RADIUS server', 'auth', 'node', AUTH_FIELDS,
             'Auth service (FreeRADIUS)',
             {'kind': 'freeradius', 'name': 'radius-%s' % name})
        # router of VLANs: one tick per VLAN
        vl = top.get('vlans') or []
        if vl:
            sub = self._menu(m)
            for v in vl:
                on = v.get('router') == name
                sub.add_command(label='%s%s (VLAN %s)' % (
                    '\u2713 ' if on else '', v.get('name'), v.get('id')),
                    command=lambda v=v, on=on: self.route_vlan(v, name, on))
            m.add_cascade(label='Router of VLAN', menu=sub)
        else:
            m.add_command(label='Router of VLAN (add VLANs first)',
                          state='disabled')
        # DMZ server: a port forward on a NAT entry
        nats = top.get('nat') or []
        if nats:
            sub = self._menu(m)
            for nt in nats:
                sub.add_command(label='through %s (%s)...' % (
                    nt.get('name'), nt.get('router')),
                    command=lambda nt=nt: self.add_forward(nt, name))
            m.add_cascade(label='DMZ server (port forward)', menu=sub)
        else:
            m.add_command(label='DMZ server (add a NAT / PAT first)',
                          state='disabled')
        m.add_separator()
        cloud = node_icon(n) == 'cloud'
        m.add_command(label='\u2713 Internet / WAN  (remove)' if cloud else
                      'Internet / WAN (cloud)',
                      command=lambda: self.set_cloud(n, not cloud))
        up = bool(node_x(n).get('uplink'))
        if cloud or up:
            m.add_command(label='\u2713 Real Internet via this computer  '
                          '(remove)' if up else
                          'Real Internet via this computer...',
                          command=lambda: self.set_uplink(n, not up))
        if up:
            m.add_command(label='DNS servers for the real Internet...',
                          command=lambda: self.set_uplink_dns(n))
        m.add_separator()
        m.add_command(label='All network settings...',
                      command=lambda: NetworkSettings(self))
        return m

    def add_service(self, name, key, field, fields, title, extra=None):
        rec = dict(new_record(fields), **(extra or {}))
        rec[field] = name
        dlg = RecordForm(self.root, '%s on %s' % (title, name), fields, rec)
        if dlg.result is None:
            return
        self.push_undo()
        section(self, key).append(dlg.result)
        self.changed()
        self.redraw()
        self.say('%s is now a %s.' % (name, title.split(' (')[0]))

    def drop_service(self, name, key, field, label):
        from tkinter import messagebox
        if not messagebox.askyesno('Remove', 'Remove the %s from %s?'
                                   % (label, name), parent=self.root):
            return
        self.push_undo()
        rows = section(self, key)
        rows[:] = [r for r in rows if r.get(field) != name]
        self.changed()
        self.redraw()
        self.say('%s is no longer a %s.' % (name, label))

    def route_vlan(self, v, name, on):
        self.push_undo()
        v['router'] = '' if on else name
        self.changed()
        self.redraw()
        self.say('%s %s VLAN %s.' % (name, 'no longer routes' if on else
                                     'routes', v.get('name')))

    def add_forward(self, nat, name):
        rec = dict(new_record(NAT_FORWARD_FIELDS), to=name)
        dlg = RecordForm(self.root, 'Port forward to %s' % name,
                         NAT_FORWARD_FIELDS, rec)
        if dlg.result is None:
            return
        self.push_undo()
        nat.setdefault('forwards', []).append(dlg.result)
        self.changed()
        self.redraw()
        self.say('%s/%s on %s now reaches %s.' % (
            dlg.result.get('proto'), dlg.result.get('port'), nat.get('router'),
            name))

    def set_uplink(self, n, on):
        """The Internet host reaches the real Internet through this
        computer while a simulation runs (custom_gui NetConfig.apply_uplink).
        Asks first: it changes the computer's forwarding while it runs."""
        if on and not self.mb.askyesno(
                'Real Internet via this computer',
                'While a simulation runs, %s will reach the real Internet '
                'through this computer:\n\n'
                '- a virtual cable from %s to this computer\n'
                '- this computer forwards and translates that traffic out of '
                'its own Internet connection (IP forwarding on, rules '
                'before ufw)\n'
                '- %s runs a DNS resolver; every simulated device uses it '
                '(its own private resolv.conf, this computer\'s is not '
                'touched)\n'
                '- everything is undone when the simulation stops\n\n'
                'Simulated devices then send real traffic on your network. '
                'Add NAT / PAT on the router towards %s.\n\nTurn it on?'
                % (n['name'], n['name'], n['name'], n['name'])):
            return
        self.push_undo()
        set_node_x(n, 'uplink', True if on else None)
        if not on:
            set_node_x(n, 'uplink_dns', None)
        if not n['p'].get('_x'):
            n['p'].pop('_x', None)
        self.changed()
        self.redraw()
        self.say('%s %s.' % (n['name'], 'reaches the real Internet in the '
                             'simulation' if on else
                             'is a simulated Internet only again'))

    def set_uplink_dns(self, n):
        """Upstream servers of the uplink host's resolver (x.uplink_dns);
        empty = the default (custom_gui.UPLINK_DNS_DEFAULT)."""
        import ipaddress
        from tkinter import simpledialog
        cur = node_x(n).get('uplink_dns') or []
        text = simpledialog.askstring(
            'DNS servers', 'Public DNS servers %s forwards names to\n'
            '(comma separated; empty = 1.1.1.1, 9.9.9.9):' % n['name'],
            initialvalue=', '.join(cur), parent=self.root)
        if text is None:
            return
        servers = [s.strip() for s in text.replace(';', ',').split(',')
                   if s.strip()]
        try:
            for s in servers:
                ipaddress.ip_address(s)
        except ValueError as e:
            self.mb.showerror('DNS servers', 'Not an IP address: %s' % e)
            return
        self.push_undo()
        set_node_x(n, 'uplink_dns', servers or None)
        self.changed()
        self.say('%s forwards DNS to %s.' % (
            n['name'], ', '.join(servers) or 'the default servers'))

    def set_cloud(self, n, on):
        """A host as the Internet: cloud icon in the editor and the viewer,
        the outside of NAT / PAT (Network settings > NAT). Give it a
        public-looking address (documentation ranges such as 203.0.113.10/24
        never reach the real Internet)."""
        self.push_undo()
        x = n['p'].setdefault('_x', {})
        if on:
            x['role'] = 'cloud'
            if not n['p'].get('ip'):
                n['p']['ip'] = '203.0.113.10/24'
        else:
            x.pop('role', None)
            x.pop('uplink', None)           # only the Internet host has it
            x.pop('uplink_dns', None)
            if not x:
                n['p'].pop('_x', None)
        self.changed()
        self.redraw()
        self.say('%s %s.' % (n['name'], 'is the Internet now (cloud, fake '
                             'public address %s)' % n['p'].get('ip')
                             if on else 'is a normal host again'))

    def remove_link(self, lid):
        if lid in self.links:
            self.push_undo()
            del self.links[lid]
            self.msg = 'Link removed.'
            self.changed()

    def set_tool(self, tool):
        self.tool = tool
        if self.drag and self.drag.get('mode') == 'link':
            self.drag = None
        for t, (f, cv, lb) in self.tool_widgets.items():
            on = t == tool
            bg = C['btn'] if on else C['bar']
            f.config(bg=bg, highlightbackground=C['axis'] if on else C['bar'])
            cv.config(bg=bg)
            lb.config(bg=bg)
        self.canvas.config(cursor='crosshair' if tool != 'select' else '')
        self.msg = ''
        self.redraw()

    # ----------------------------------------------------------- model ----
    def node_by_name(self, name):
        for n in self.nodes.values():
            if n['name'] == name:
                return n
        return None

    def sel_node(self):
        if self.sel and self.sel[0] == 'node':
            return self.nodes.get(self.sel[1])
        return None

    @staticmethod
    def rng(n):
        if n['kind'] not in WIRELESS_KINDS:
            return 0.0
        try:
            return max(float(n['p'].get('range') or 0), 0.0)
        except (TypeError, ValueError):
            return 0.0

    def unique_name(self, kind):
        names = set(n['name'] for n in self.nodes.values())
        i = 0 if kind == 'ctrl' else 1
        while '%s%d' % (PREFIX[kind], i) in names:
            i += 1
        return '%s%d' % (PREFIX[kind], i)

    def next_ip(self):
        try:
            netw = ipaddress.ip_network(self.netp.get('ipBase') or
                                        '10.0.0.0/8', strict=False)
        except ValueError:
            netw = ipaddress.ip_network('10.0.0.0/8')
        used = set()
        for n in self.nodes.values():
            ip = str(n['p'].get('ip') or '').split('/')[0]
            used.add(ip)
        for i, h in enumerate(netw.hosts()):
            if i > 5000:
                break
            if str(h) not in used:
                return '%s/%d' % (h, netw.prefixlen)
        return ''

    def point_in_wall(self, p):
        for w in self.walls.values():
            if wall_contains_point(w, p):
                return w
        return None

    def add_node(self, kind, sx, sy):
        x, y = self.unproject(sx, sy, 0.0)
        x, y = self.snap(x), self.snap(y)
        w = self.point_in_wall((x, y, 0.0))
        if w is not None:
            self.msg = '!  Cannot place a device inside %s.' % w['name']
            return self.redraw()
        preset = self.spawn_preset(kind)
        if preset is None:                       # dialog cancelled
            return self.redraw()
        self.push_undo()
        name = self.unique_name(kind)
        nid = self.next_id
        self.next_id += 1
        ip = self.next_ip() if kind in ('sta', 'car', 'host') else ''
        self.nodes[nid] = {'id': nid, 'kind': kind, 'name': name,
                           'xyz': [round(x, 2), round(y, 2), 0.0],
                           'p': default_params(kind, name, ip)}
        if preset:
            try:
                apply_config(self.nodes[nid], load_preset(kind, preset))
            except Exception as e:
                self.msg = '!  Preset %s could not be read (%s).' % (preset, e)
        self.msg = 'Added %s %s%s.' % (KIND_LABEL[kind], name,
                                       ' with preset %s' % preset if preset
                                       else '')
        self.select(('node', nid), quiet=True)
        self.changed()

    def add_link(self, a, b, port_a=None):
        """port_a: (port, name) already picked on a (link tool)."""
        kind = self.link_kind.get()
        na, nb = self.nodes[a], self.nodes[b]
        ks = (na['kind'], nb['kind'])
        if 'ctrl' in ks:
            self.msg = ('!  Controllers are connected automatically to every '
                        'AP / switch that is not standalone.')
            return self.redraw()
        if kind == 'wifi':
            if ks[0] == 'ap':                     # store as station -> AP
                a, b, na, nb = b, a, nb, na
                ks = ks[::-1]
            if ks[0] not in ('sta', 'car') or ks[1] != 'ap':
                self.msg = ('!  A Wi-Fi link connects a station or car to an '
                            'access point.')
                return self.redraw()
            used = sum(1 for l in self.links.values()
                       if l['kind'] == 'wifi' and l['a'] == a)
            wl = int(na['p'].get('wlans') or 1)
            if used >= wl:
                self.msg = ('!  %s has %d wireless interface%s, all in use. '
                            'Raise "Wireless interfaces" in the Inspector.'
                            % (na['name'], wl, '' if wl == 1 else 's'))
                return self.redraw()
        elif kind != 'wired' and not all(k in ('sta', 'car') for k in ks):
            self.msg = '!  %s links connect stations / cars only.' % kind
            return self.redraw()
        for l in self.links.values():
            if l['kind'] == kind and {l['a'], l['b']} == {a, b}:
                self.msg = '!  %s and %s already have a %s link.' % (
                    na['name'], nb['name'], kind)
                return self.redraw()
        ports = None
        if kind == 'wired':                 # only cables use ports
            fix_ports(self, a)              # old automatic ends get numbers
            fix_ports(self, b)
            if self.v_ask_ports.get():
                pa = port_a or pick_port(self, a, 'Cable from %s: which '
                                         'port?' % na['name'])
                if pa is None:
                    self.msg = 'No cable: no port chosen on %s.' % na['name']
                    return self.redraw()
                pb = pick_port(self, b, 'Cable to %s: which port?'
                               % nb['name'])
                if pb is None:
                    self.msg = 'No cable: no port chosen on %s.' % nb['name']
                    return self.redraw()
            else:
                fa, fb = free_port(self, a), free_port(self, b)
                if fa is None or fb is None:
                    self.msg = ('!  %s has no free port: add one in Device '
                                'settings > Ports.' % (
                                    na if fa is None else nb)['name'])
                    return self.redraw()
                pa, pb = (fa, None), (fb, None)
            ports = (pa[0], pa[1], pb[0], pb[1])
        self.push_undo()
        lid = self.next_id
        self.next_id += 1
        self.links[lid] = {'id': lid, 'kind': kind, 'a': a, 'b': b,
                           'p': default_link_params(kind)}
        self.msg = 'Linked %s and %s (%s).' % (na['name'], nb['name'], kind)
        self.select(('link', lid), quiet=True)
        self.changed()
        if kind == 'wired':
            set_link_ports(self.links[lid], *ports)
            self.msg = 'Cable %s %s - %s %s.' % (
                na['name'], port_label(na['name'], ports[0], ports[1]),
                nb['name'], port_label(nb['name'], ports[2], ports[3]))
            ask_port_vlan(self, lid)

    def delete_selection(self):
        if not self.sel:
            return
        kind, oid = self.sel
        self.push_undo()
        if kind == 'node' and oid in self.nodes and \
                self.nodes[oid].get('locked'):
            self.undo_stack.pop()
            self.msg = '!  Unlock %s before deleting it.' % \
                self.nodes[oid]['name']
            return self.redraw()
        if kind == 'node' and oid in self.nodes:
            name = self.nodes[oid]['name']
            for lid in [l for l, v in self.links.items()
                        if oid in (v['a'], v['b'])]:
                del self.links[lid]
            del self.nodes[oid]
            self.msg = 'Deleted %s.' % name
        elif kind == 'link' and oid in self.links:
            del self.links[oid]
            self.msg = 'Deleted link.'
        elif kind == 'pic' and oid in self.pics:
            del self.pics[oid]
            self._pic_tk.pop(oid, None)
            self.msg = 'Deleted picture.'
        elif kind in ('wall', 'walls'):
            ids = self.sel_wall_ids()
            locked = [self.walls[i]['name'] for i in ids
                      if self.walls[i].get('locked')]
            if locked:
                self.undo_stack.pop()
                self.msg = '!  Unlock %s before deleting.' % ', '.join(locked)
                return self.redraw()
            for i in ids:
                del self.walls[i]
            self.msg = 'Deleted %d wall%s.' % (len(ids),
                                               '' if len(ids) == 1 else 's')
        self.sel = None
        self.changed()

    # ---------------------------------------------------- associations ----
    def associations(self):
        """Cached: recomputed only when devices, links, walls or network
        options change (camera moves and hovers reuse it)."""
        key = self._assoc_key()
        if key != getattr(self, '_assoc_ckey', None):
            self._assoc_cval = self._associations_calc()
            self._assoc_ckey = key
        return self._assoc_cval

    def _assoc_key(self):
        rk = ('range', 'txpower', 'antennaGain', 'antennaHeight', 'wlans',
              'band', 'channel')
        return (tuple((i, n['kind'], tuple(n['xyz'])) + tuple(
                    n['p'].get(k) for k in rk)
                      for i, n in sorted(self.nodes.items())
                      if n['kind'] in WIRELESS_KINDS),
                tuple((l['kind'], l['a'], l['b'])
                      for _, l in sorted(self.links.items())),
                tuple(tuple(w.get(k) for k in WALL_KEYS)
                      for _, w in sorted(self.walls.items())),
                repr(sorted(self.netp.items())))

    def _associations_calc(self):
        """ap id -> [(device id, 'link' | 'auto')].
        'link' = explicit Wi-Fi link. 'auto' = no link but inside an AP's
        range while auto association is on (nearest AP wins, like a
        station picking the strongest signal). Pure geometry, no RF."""
        res = dict((i, []) for i, n in self.nodes.items() if n['kind'] == 'ap')
        linked, busy = set(), set()
        for l in self.links.values():
            if l['kind'] == 'wifi' and l['b'] in res:
                res[l['b']].append((l['a'], 'link'))
                linked.add(l['a'])
            elif l['kind'] in ('adhoc', 'mesh'):
                busy.update((l['a'], l['b']))
        if self.netp.get('autoAssociation', True):
            for i, n in self.nodes.items():
                if n['kind'] not in ('sta', 'car') or i in linked:
                    continue
                if i in busy and int(n['p'].get('wlans') or 1) <= 1:
                    continue
                best, br = None, None
                for a in res:
                    r = self.est_rssi(n, self.nodes[a])[0]
                    if r >= self.noise_th() and (br is None or r > br):
                        best, br = a, r
                if best is not None:
                    res[best].append((i, 'auto'))
        return res

    def noise_th(self):
        v = self.netp.get('noise_th')
        return -91.0 if v is None else float(v)

    def est_rssi(self, sta, ap):
        """Estimated RSSI (dBm) at sta from ap, with wall losses.
        Log-distance model like Mininet-WiFi: the AP range is the distance
        where the signal reaches the noise threshold, so
            rssi = noise_th + 10 * exp * log10(range / d) - walls.
        Returns (rssi, wall dB, walls crossed)."""
        exp = self.netp.get('exp') or 3.0
        d = max(math.dist(sta['xyz'], ap['xyz']), 0.1)
        r = max(self.rng(ap), 0.1)
        loss, hit = wall_loss(list(self.walls.values()), sta['xyz'], ap['xyz'])
        rssi = self.noise_th() + 10 * float(exp) * math.log10(r / d) - loss
        return rssi, loss, hit

    def link_ok(self, sta, ap):
        return self.est_rssi(sta, ap)[0] >= self.noise_th()

    def client_of(self, nid, assoc=None):
        """[(ap id, how)] a station / car is connected to."""
        assoc = assoc if assoc is not None else self.associations()
        return [(a, how) for a, lst in assoc.items()
                for (i, how) in lst if i == nid]

    def clients_text(self, aid):
        lst = self.associations().get(aid, [])
        if not lst:
            return 'No device connected.'
        ap = self.nodes[aid]
        lines = ['%d device%s connected' % (len(lst),
                                            '' if len(lst) == 1 else 's')]
        for i, how in lst:
            n = self.nodes[i]
            d = math.dist(n['xyz'], ap['xyz'])
            rssi, loss, hit = self.est_rssi(n, ap)
            lines.append('  %s  -  %s, %s m, est. %d dBm%s%s' % (
                n['name'], 'Wi-Fi link' if how == 'link' else 'auto',
                fmt_num(round(d, 1)), round(rssi),
                ('  (%d wall%s, -%s dB)' % (len(hit), '' if len(hit) == 1
                                            else 's', fmt_num(loss)))
                if hit else '',
                '  NO SIGNAL' if rssi < self.noise_th() else ''))
        return '\n'.join(lines)

    # -------------------------------------------------------- pictures ----
    # ----------------------------------------------------------- walls ----
    def sel_wall(self):
        if self.sel and self.sel[0] == 'wall':
            return self.walls.get(self.sel[1])
        return None

    def sel_wall_ids(self):
        if self.sel and self.sel[0] == 'wall':
            return [self.sel[1]] if self.sel[1] in self.walls else []
        if self.sel and self.sel[0] == 'walls':
            return [i for i in self.sel[1] if i in self.walls]
        return []

    def set_wall_selection(self, ids, quiet=False):
        ids = sorted(set(ids))
        if not ids:
            self.select(None, quiet)
        elif len(ids) == 1:
            self.select(('wall', ids[0]), quiet)
        else:
            self.select(('walls', tuple(ids)), quiet)

    def group_members(self, wid):
        g = self.walls[wid].get('group')
        if not g:
            return [wid]
        return [i for i, w in self.walls.items() if w.get('group') == g]

    def unique_wall_name(self):
        names = set(w['name'] for w in self.walls.values())
        i = 1
        while 'wall%d' % i in names:
            i += 1
        return 'wall%d' % i

    def overlapping_wall(self, w, ignore=()):
        """First other wall that w would overlap, or a device it would
        swallow (None = fine)."""
        for i, o in self.walls.items():
            if i in ignore or i == w.get('id'):
                continue
            if walls_overlap(w, o):
                return o
        for n in self.nodes.values():
            if wall_contains_point(w, n['xyz']):
                return {'name': 'device %s' % n['name']}
        return None

    def check_wall(self, w):
        o = self.overlapping_wall(w)
        if o is not None:
            return ('overlaps %s - change thickness, height or base Z'
                    % o['name'])
        return None

    def add_wall(self, w):
        self.push_undo()
        wid = self.next_id
        self.next_id += 1
        w['id'] = wid
        self.walls[wid] = w
        self.msg = ('Added %s (%s, %s dB%s). Keep drawing, or Esc / Select '
                    'to move it and use its handles.'
                    % (w['name'], w['material'], fmt_num(round(wall_db(w), 2)),
                       ', %s m high' % fmt_num(w['height'])
                       if float(w['height']) > 0 else ', flat 2D'))
        self.select(('wall', wid), quiet=True)
        self.changed()

    # -------- drawing helpers: snapping and no-overlap clamping
    def _blockers(self, zr, ignore=()):
        out = []
        for i, w in self.walls.items():
            if i in ignore:
                continue
            o = wall_zrange(w)
            if min(o[1], zr[1]) - max(o[0], zr[0]) > 0.005:
                out.append(w)
        return out

    def snap_wall_point(self, x, y, zr, ignore=()):
        """Snap to a nearby wall corner (first) or edge, and never inside a
        wall. Returns ((x, y), snapped?)."""
        tol = 12.0 / max(self.scale, 1e-9)
        blockers = self._blockers(zr, ignore)
        best, bd = None, tol * 1.4
        for w in blockers:
            for c in wall_corners(w):
                d = math.hypot(c[0] - x, c[1] - y)
                if d < bd:
                    best, bd = c, d
        if best is None:
            bd = tol
            for w in blockers:
                cs = wall_corners(w)
                for i in range(4):
                    q = _closest_on_seg(x, y, cs[i], cs[(i + 1) % 4])
                    d = math.hypot(q[0] - x, q[1] - y)
                    if d < bd:
                        best, bd = q, d
        pt = best or (x, y)
        for w in blockers:                       # pushed out of any wall
            cs = wall_corners(w)
            if _in_poly(pt[0], pt[1], cs):
                cands = [_closest_on_seg(pt[0], pt[1], cs[i], cs[(i + 1) % 4])
                         for i in range(4)]
                pt = min(cands, key=lambda q: math.hypot(q[0] - pt[0],
                                                         q[1] - pt[1]))
                best = pt
        return (round(pt[0], 3), round(pt[1], 3)), best is not None

    def clamp_zone(self, p0, p1, zr):
        """Largest zone from p0 toward p1 that crosses no other wall."""
        blockers = [wall_corners(w) for w in self._blockers(zr)]

        def ok(q):
            rect = [(p0[0], p0[1]), (q[0], p0[1]), (q[0], q[1]), (p0[0], q[1])]
            return not any(_poly_overlap(rect, b, eps=0.0) for b in blockers)
        if ok(p1):
            return p1, False
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        lo, hi = 0.0, 1.0
        for _ in range(24):
            mid = (lo + hi) / 2
            if ok((p0[0] + mid * dx, p0[1] + mid * dy)):
                lo = mid
            else:
                hi = mid
        q = [p0[0] + lo * dx, p0[1] + lo * dy]
        for ax in ((0, 1) if abs(dx) >= abs(dy) else (1, 0)):
            lo2, hi2 = q[ax], p1[ax]
            for _ in range(24):
                mid = (lo2 + hi2) / 2
                t = list(q)
                t[ax] = mid
                if ok(t):
                    lo2 = mid
                else:
                    hi2 = mid
            q[ax] = lo2
        return (round(q[0], 3), round(q[1], 3)), True

    def zone_zrange(self):
        return wall_zrange(self.last_wall)

    def wall_base(self):
        """Base Z of the walls being drawn (Walls tab, default 0)."""
        try:
            return max(0.0, float(self.last_wall.get('z') or 0))
        except (TypeError, ValueError):
            return 0.0

    def sync_new_wall(self):
        if hasattr(self, 'v_wall_z'):
            self.v_wall_z.set(fmt_num(self.last_wall.get('z') or 0))
            self.v_wall_h.set(fmt_num(self.last_wall.get('height') or 0))

    def set_new_wall(self, key, var, widget=None):
        try:
            v = float(var.get().replace('m', '').strip() or 0)
            if v < 0 or v > 1000:
                raise ValueError
        except ValueError:
            if widget is not None:
                widget.config(bg=C['bad_entry'])
            return self.say('!  %s: a number of metres, 0 or more.' % (
                'Base Z' if key == 'z' else 'Height'))
        if widget is not None:
            widget.config(bg=C['btn'])
        if abs(float(self.last_wall.get(key) or 0) - v) > 1e-9:
            self.last_wall[key] = round(v, 3)
            self.toasts.show('New walls: base %s m, height %s m.' % (
                fmt_num(self.last_wall.get('z') or 0),
                fmt_num(self.last_wall.get('height') or 0)))
        self.sync_new_wall()
        self.redraw()

    def wall_from_zone(self, p0, p1):
        (x0, y0), (x1, y1) = p0, p1
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        if max(dx, dy) < 0.3:
            self.msg = ('Wall: press and drag on the ground to draw a zone '
                        '(it stops at other walls).')
            return self.redraw()
        w = copy.deepcopy(self.last_wall)
        w.pop('id', None)
        w['name'] = self.unique_wall_name()
        w['group'], w['locked'] = '', False
        w['x'], w['y'] = round((x0 + x1) / 2, 3), round((y0 + y1) / 2, 3)
        if dx >= dy:
            w['length'], w['thickness'], w['rotation'] = dx, dy, 0.0
        else:
            w['length'], w['thickness'], w['rotation'] = dy, dx, 90.0
        w['length'] = round(max(w['length'], 0.1), 3)
        w['thickness'] = round(max(w['thickness'], 0.02), 3)
        if self.overlapping_wall(w):          # tiny min-thickness overlap
            w['thickness'] = round(max(dy if dx >= dy else dx, 0.001), 3)
        if self.wall_ask:
            res = WallDialog(self, w).result
            if res is None:
                self.msg = 'Wall cancelled.'
                return self.redraw()
            w = res
        elif self.check_wall(w):
            self.msg = '!  Wall not created: %s.' % self.check_wall(w)
            return self.redraw()
        keep = dict((k, w[k]) for k in ('material', 'loss', 'color', 'height',
                                         'z', 'thick_mult', 'ref_thickness'))
        self.last_wall.update(keep)
        self.sync_new_wall()
        self.add_wall(w)

    # --------------------------------------------- presets / duplicate ----
    def spawn_preset(self, kind):
        """'' = default config, a preset name, or None = cancelled."""
        names = list_presets(kind)
        if not names:
            return ''
        if kind in self.spawn_choice:
            return self.spawn_choice[kind]
        if not self.v_ask_spawn.get():
            return ''
        d = SpawnDialog(self, kind, names)
        if d.result is not None and d.remember:
            self.spawn_choice[kind] = d.result
        return d.result

    def save_node_preset(self, n=None):
        from tkinter import simpledialog
        n = n or self.sel_node()
        if n is None:
            self.msg = 'Select a device to save its configuration.'
            return self.redraw()
        name = simpledialog.askstring(
            'Save configuration', 'Preset name for this %s configuration:'
            % KIND_LABEL[n['kind']], initialvalue='%s-%s' % (
                n['kind'], n['p'].get('ssid') or n['name']),
            parent=self.inspector.top if self.inspector else self.root)
        if not name:
            return
        safe = save_preset(n['kind'], name, node_config(n))
        self.msg = ('Saved preset %s (%s) in data/presets/%s/. New %ss can '
                    'use it.' % (safe, KIND_LABEL[n['kind']], n['kind'],
                                 KIND_LABEL[n['kind']]))
        if self.inspector:
            self.inspector.config_changed(False)
        self.redraw()

    def apply_preset(self, kind, preset, targets):
        try:
            params = load_preset(kind, preset)
        except Exception as e:
            self.msg = '!  Could not read preset %s (%s).' % (preset, e)
            return self.redraw()
        self.push_undo()
        for n in targets:
            apply_config(n, params)
        self.msg = 'Preset %s applied to %s.' % (
            preset, ', '.join(n['name'] for n in targets))
        self.changed()

    def copy_config(self, src, targets):
        if not targets:
            return
        self.push_undo()
        cfg = node_config(src)
        for n in targets:
            apply_config(n, cfg)
        self.msg = 'Configuration of %s copied to %s.' % (
            src['name'], ', '.join(n['name'] for n in targets))
        self.changed()

    def manage_presets(self):
        PresetManager(self)

    def duplicate_selection(self):
        """Ctrl+D: duplicate the selected device, wall or picture."""
        n, pic = self.sel_node(), self.sel_pic()
        if n is not None:
            return self.duplicate_node(n)
        if pic is not None:
            return self.duplicate_pic(pic)
        if self.sel_wall():
            return self.duplicate_wall()
        self.msg = 'Select a device, wall or picture to duplicate it.'
        self.redraw()

    def duplicate_node(self, n):
        x, y, z = n['xyz']
        others = [o['xyz'] for o in self.nodes.values()]
        spot = None
        for r in (5, 10, 15, 20, 30):
            for dx, dy in ((r, 0), (0, -r), (-r, 0), (0, r), (r, r),
                           (-r, -r), (r, -r), (-r, r)):
                q = [round(x + dx, 2), round(y + dy, 2), z]
                if not self.point_in_wall(q) and all(
                        math.dist(q, o) > 1.0 for o in others):
                    spot = q
                    break
            if spot:
                break
        if spot is None:
            self.msg = '!  No free spot next to %s.' % n['name']
            return self.redraw()
        self.push_undo()
        name = self.unique_name(n['kind'])
        nid = self.next_id
        self.next_id += 1
        p = copy.deepcopy(n['p'])
        if p.get('ssid') == n['name'] + '-ssid':
            p['ssid'] = name + '-ssid'
        if 'mac' in p:
            p['mac'] = ''
        if 'dpid' in p:
            p['dpid'] = ''
        if p.get('ip'):
            p['ip'] = self.next_ip()
        self.nodes[nid] = {'id': nid, 'kind': n['kind'], 'name': name,
                           'xyz': spot, 'p': p, 'locked': False}
        self.msg = 'Duplicated %s as %s (same configuration, new name / IP; '\
            'links are not copied).' % (n['name'], name)
        self.select(('node', nid), quiet=True)
        self.changed()

    def duplicate_pic(self, pic):
        new = copy.deepcopy(dict((k, pic[k]) for k in PIC_KEYS if k in pic))
        new['x'] = round(pic['x'] + float(pic['width']) * 0.1, 2)
        new['y'] = round(pic['y'] - float(pic['width']) * 0.1, 2)
        new['locked'] = False
        self.push_undo()
        pid = self.next_id
        self.next_id += 1
        new['id'] = pid
        self.pics[pid] = new
        self.msg = 'Picture duplicated.'
        self.select(('pic', pid), quiet=True)
        self.changed()

    def duplicate_wall(self):
        w = self.sel_wall()
        if not w:
            self.msg = 'Select one wall to duplicate it.'
            return self.redraw()
        n = copy.deepcopy(w)
        n.pop('id', None)
        n['group'], n['locked'] = '', False
        a = math.radians(float(w['rotation']))
        step = max(float(w['thickness']) * 2, 1.0)
        for k in range(1, 40):                # first free spot beside it
            n['x'] = round(w['x'] - math.sin(a) * step * k, 3)
            n['y'] = round(w['y'] + math.cos(a) * step * k, 3)
            if not self.overlapping_wall(n):
                break
        n['name'] = self.unique_wall_name()
        self.add_wall(n)

    def wall_at(self, x, y, include_locked=False):
        for wid, pts in reversed(self.wall_hits):
            if _in_poly(x, y, pts) and (include_locked or
                                        not self.walls[wid].get('locked')):
                return wid
        return None

    def wall_handle_at(self, x, y):
        for h in self.wall_handles:
            if math.hypot(h[1] - x, h[2] - y) <= 8:
                return h
        return None

    # -------- groups and locks
    def group_walls(self):
        ids = self.sel_wall_ids()
        if len(ids) < 2:
            self.msg = ('Shift+click walls to select several, then Group '
                        '(Ctrl+G).')
            return self.redraw()
        names = set(w.get('group') for w in self.walls.values())
        i = 1
        while 'group%d' % i in names:
            i += 1
        self.push_undo()
        for wid in ids:
            self.walls[wid]['group'] = 'group%d' % i
        self.msg = 'Grouped %d walls as group%d: click one to select and ' \
                   'move them together.' % (len(ids), i)
        self.changed()

    def ungroup_walls(self):
        ids = self.sel_wall_ids()
        if not ids or not any(self.walls[i].get('group') for i in ids):
            self.msg = 'Select a grouped wall to ungroup it.'
            return self.redraw()
        self.push_undo()
        for wid in ids:
            for m in self.group_members(wid):
                self.walls[m]['group'] = ''
        self.msg = 'Ungrouped.'
        self.changed()

    def toggle_lock(self):
        """Lock / unlock the selection: walls, a device or a picture."""
        ids = self.sel_wall_ids()
        n, pic = self.sel_node(), self.sel_pic()
        if not ids and n is None and pic is None:
            self.msg = ('Select a device, wall or picture (double-click works '
                        'on locked ones).')
            return self.redraw()
        self.push_undo()
        if ids:
            new = not all(self.walls[i].get('locked') for i in ids)
            for i in ids:
                self.walls[i]['locked'] = new
            what = '%d wall%s' % (len(ids), '' if len(ids) == 1 else 's')
        elif n is not None:
            new = n['locked'] = not n.get('locked', False)
            what = n['name']
        else:
            new = pic['locked'] = not pic.get('locked', False)
            what = 'picture'
        self.msg = '%s %s.' % ('Locked' if new else 'Unlocked', what)
        self.changed()

    def wall_click(self, wid, shift):
        """Select on click: whole group unless Shift adds / removes."""
        ids = set(self.sel_wall_ids())
        members = set(self.group_members(wid))
        if shift:
            ids = ids - members if wid in ids else ids | members
        elif not (wid in ids and len(ids) > 1):
            ids = members
        self.set_wall_selection(ids)
        return ids

    def move_snap(self, moving, dx, dy):
        """Adjust (dx, dy) so a moving corner docks onto a nearby wall."""
        tol = 12.0 / max(self.scale, 1e-9)
        ids = set(w['id'] for w in moving)
        best, bd = (0.0, 0.0), tol
        others = [o for i, o in self.walls.items() if i not in ids]
        for w in moving:
            zr = wall_zrange(w)
            for c in wall_corners(dict(w, x=w['x'] + dx, y=w['y'] + dy)):
                for o in others:
                    oz = wall_zrange(o)
                    if min(oz[1], zr[1]) - max(oz[0], zr[0]) <= 0.005:
                        continue
                    cs = wall_corners(o)
                    for i in range(4):
                        q = _closest_on_seg(c[0], c[1], cs[i], cs[(i + 1) % 4])
                        d = math.hypot(q[0] - c[0], q[1] - c[1])
                        if d < bd:
                            best, bd = (q[0] - c[0], q[1] - c[1]), d
        return dx + best[0], dy + best[1]

    def walls_crossing(self, w):
        """Station / car -> AP pairs (links or auto) that cross wall w."""
        out = []
        for aid, lst in self.associations().items():
            for i, how in lst:
                if wall_crossed(w, self.nodes[i]['xyz'], self.nodes[aid]['xyz']):
                    out.append('%s -> %s' % (self.nodes[i]['name'],
                                             self.nodes[aid]['name']))
        return out

    def sel_pic(self):
        if self.sel and self.sel[0] == 'pic':
            return self.pics.get(self.sel[1])
        return None

    def pil(self):
        """(Image, ImageTk or None) or None when Pillow is missing."""
        try:
            from PIL import Image
        except ImportError:
            return None
        try:
            from PIL import ImageTk
        except ImportError:
            ImageTk = None
        return Image, ImageTk

    def pic_source(self, pic, reduce=1):
        """Loaded + adjusted RGBA image (cached, max 2048 px), or None."""
        key = (pic.get('path'), reduce, pic_edits_key(pic))
        if key in self._pic_src:
            return self._pic_src[key]
        img = None
        lib = self.pil()
        path = pic.get('path')
        if lib and path:
            Image = lib[0]
            try:
                if reduce == 1:
                    raw = self._pic_raw.get(path)
                    if raw is None:
                        im = Image.open(path)
                        im.load()
                        im = im.convert('RGBA')
                        m = max(im.size)
                        if m > 2048:
                            k = 2048.0 / m
                            im = im.resize((max(1, int(im.size[0] * k)),
                                            max(1, int(im.size[1] * k))),
                                           Image.LANCZOS)
                        raw = self._pic_raw[path] = im
                    img = apply_pic_edits(raw, pic)
                else:
                    base = self.pic_source(pic, 1)
                    if base is not None:
                        img = base.reduce(reduce)
            except Exception:
                img = None
        if len(self._pic_src) > 60:
            self._pic_src.clear()
        self._pic_src[key] = img
        return img

    def pic_aspect(self, pic):
        src = self.pic_source(pic)
        if src is None:
            return 0.75
        return src.size[1] / float(src.size[0])

    def pic_corners(self, pic):
        """World corners: top-left, top-right, bottom-right, bottom-left."""
        W = float(pic['width'])
        H = W * self.pic_aspect(pic)
        a = math.radians(float(pic['rotation']))
        ca, sa = math.cos(a), math.sin(a)
        out = []
        for lx, ly in ((-W / 2, H / 2), (W / 2, H / 2), (W / 2, -H / 2),
                       (-W / 2, -H / 2)):
            out.append((pic['x'] + lx * ca - ly * sa,
                        pic['y'] + lx * sa + ly * ca, pic['z']))
        return out

    def insert_picture(self):
        if self.pil() is None:
            self.mb.showerror(
                'Insert picture', 'Pictures need Pillow:\n\n'
                '    Ubuntu: sudo apt install python3-pil python3-pil.imagetk\n'
                '    Arch:   sudo pacman -S python-pillow\n'
                'or  pip install pillow', parent=self.root)
            return
        path = self.fd.askopenfilename(
            parent=self.root, title='Insert picture',
            filetypes=[('Images', '*.png *.jpg *.jpeg *.gif *.bmp *.tif '
                        '*.tiff *.webp'), ('All files', '*')])
        if not path:
            return
        pic = default_pic(path)
        if self.pic_source(pic) is None:
            self._pic_src.pop((path, 1), None)
            self.mb.showerror('Insert picture', 'Could not open %s' % path,
                              parent=self.root)
            return
        self.add_picture(pic)

    def add_picture(self, pic):
        lo_x, lo_y, hi_x, hi_y = self.world_box()
        if not self.nodes and not self.pics:
            lo_x, lo_y, hi_x, hi_y = 0, 0, 100, 100
        pic['x'] = round((lo_x + hi_x) / 2, 2)
        pic['y'] = round((lo_y + hi_y) / 2, 2)
        pic['width'] = round(max(hi_x - lo_x, hi_y - lo_y, 20), 1)
        self.push_undo()
        pid = self.next_id
        self.next_id += 1
        pic['id'] = pid
        self.pics[pid] = pic
        self.msg = ('Inserted %s. Drag it to move, corner squares to scale, '
                    'the round handle to rotate.' % os.path.basename(
                        pic['path']))
        self.select(('pic', pid), quiet=True)
        self.changed()

    def select(self, sel, quiet=False):
        self.sel = sel
        self.sync_slider()
        if self.inspector:
            self.inspector.refresh()
        if not quiet:
            self.redraw()

    def changed(self, src=None):
        """Call after every model change."""
        if self.tree is not None and self.tree.alive:
            self.root.after_idle(self.tree.refresh)
        self.dirty = True
        self.update_title()
        self.sync_slider()
        if not getattr(self, '_guide_job', None) and hasattr(self, 'guide'):
            self._guide_job = self.root.after(250, self._guide_tick)
        if self.inspector and src != 'inspector':
            self.inspector.refresh()
        self.redraw()

    def snap(self, v):
        if self.v_snap.get():
            return round(v / self.SNAP) * self.SNAP
        return v

    # ------------------------------------------------------------ undo ----
    def snapshot(self):
        return copy.deepcopy((self.nodes, self.links, self.netp,
                              self.next_id, self.pics, self.walls))

    def push_undo(self, key=None):
        """Save state before a change. Edits with the same key in a row
        (typing in one field, moving one slider) make a single undo step."""
        if key is not None and key == self._undo_key:
            return
        self.undo_stack.append(self.snapshot())
        del self.undo_stack[:-200]
        self.redo_stack = []
        self._undo_key = key

    def _restore(self, snap):
        (self.nodes, self.links, self.netp, self.next_id, self.pics,
         self.walls) = snap
        self._undo_key = None
        pool = {'node': self.nodes, 'link': self.links, 'pic': self.pics,
                'wall': self.walls}
        if self.sel and self.sel[0] == 'walls':
            ids = [i for i in self.sel[1] if i in self.walls]
            self.sel = ('walls', tuple(ids)) if len(ids) > 1 else (
                ('wall', ids[0]) if ids else None)
        elif self.sel and self.sel[1] not in pool[self.sel[0]]:
            self.sel = None
        self.changed()

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.snapshot())
            self._restore(self.undo_stack.pop())

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.snapshot())
            self._restore(self.redo_stack.pop())

    # ----------------------------------------------------- range slider ----
    def sync_slider(self):
        n = self.sel_node()
        self._lock = True
        try:
            if n and n['kind'] in WIRELESS_KINDS:
                r = self.rng(n)
                self.slider.config(state='normal',
                                   to=max(300, int(math.ceil(r * 1.5 / 50))
                                          * 50))
                self.slider.set(r)
                self.range_name.config(text='%s  (%s)' % (
                    n['name'], KIND_LABEL[n['kind']]), fg=C['text'])
                if self.root.focus_get() is not self.range_entry:
                    self.range_var.set(fmt_num(r))
            else:
                self.slider.set(0)
                self.slider.config(state='disabled')
                self.range_name.config(text='select an AP, station or car',
                                       fg=C['muted'])
                self.range_var.set('')
        finally:
            self._lock = False

    def on_slider(self, val):
        if self._lock:
            return
        n = self.sel_node()
        if not n or n['kind'] not in WIRELESS_KINDS:
            return
        v = float(val)
        if v == self.rng(n):
            return
        self.push_undo(('slider', n['id']))
        n['p']['range'] = v
        self.range_var.set(fmt_num(v))
        self.dirty = True
        self.update_title()
        if self.inspector:
            self.inspector.refresh()
        self.redraw()

    # ---------------------------------------------------------- camera ----
    def positions(self):
        return dict((nid, tuple(n['xyz'])) for nid, n in self.nodes.items())

    def project(self, x, y, z):
        """world -> (screen x, screen y, depth). Bigger depth = farther."""
        tx, ty, tz = self.target
        dx, dy, dz = x - tx, y - ty, z - tz
        k = (self.yaw, self.pitch)
        if k != getattr(self, '_trig_k', None):    # once per camera change
            self._trig_k = k
            self._trig = (math.cos(self.yaw), math.sin(self.yaw),
                          math.cos(self.pitch), math.sin(self.pitch))
        cy, sy, cp, sp = self._trig
        x1 = dx * cy - dy * sy
        y1 = dx * sy + dy * cy
        up = y1 * cp + dz * sp
        depth = y1 * sp - dz * cp
        w, h = self.size()
        return (w / 2 + self.pan[0] + x1 * self.scale,
                h / 2 + self.pan[1] - up * self.scale, depth)

    def unproject(self, sx, sy, z):
        """screen point -> world (x, y) on the horizontal plane at height z."""
        w, h = self.size()
        x1 = (sx - w / 2 - self.pan[0]) / self.scale
        up = (h / 2 + self.pan[1] - sy) / self.scale
        dz = z - self.target[2]
        y1 = (up - dz * math.sin(self.pitch)) / max(math.cos(self.pitch), 0.05)
        cy, syw = math.cos(self.yaw), math.sin(self.yaw)
        dx = x1 * cy + y1 * syw
        dy = -x1 * syw + y1 * cy
        return dx + self.target[0], dy + self.target[1]

    def size(self):
        """Canvas size, cached until the canvas is resized (asking Tk for
        it thousands of times per frame was the slowest part of drawing)."""
        sz = getattr(self, '_sz', None)
        if sz is None:
            w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
            sz = (max(w, 200), max(h, 200))
            if w > 1 and h > 1:
                self._sz = sz
        return sz

    def world_box(self):
        if not self.nodes and not self.pics and not self.walls:
            return 0.0, 0.0, 100.0, 100.0
        xs_lo, xs_hi, ys_lo, ys_hi = [], [], [], []
        for w in self.walls.values():
            for x, y in wall_corners(w):
                xs_lo.append(x); xs_hi.append(x)
                ys_lo.append(y); ys_hi.append(y)
        for pic in self.pics.values():
            if pic.get('visible', True):
                for x, y, _ in self.pic_corners(pic):
                    xs_lo.append(x); xs_hi.append(x)
                    ys_lo.append(y); ys_hi.append(y)
        for n in self.nodes.values():
            r = self.rng(n)
            x, y, _ = n['xyz']
            xs_lo.append(x - r); xs_hi.append(x + r)
            ys_lo.append(y - r); ys_hi.append(y + r)
        if not xs_lo:
            return 0.0, 0.0, 100.0, 100.0
        lo_x, hi_x, lo_y, hi_y = min(xs_lo), max(xs_hi), min(ys_lo), max(ys_hi)
        for lo, hi, i in ((lo_x, hi_x, 0), (lo_y, hi_y, 1)):
            if hi - lo < 40:
                c = (lo + hi) / 2
                if i == 0:
                    lo_x, hi_x = c - 20, c + 20
                else:
                    lo_y, hi_y = c - 20, c + 20
        return lo_x, lo_y, hi_x, hi_y

    def fit(self, smooth=True):
        if smooth:
            return smooth_camera(self, lambda: self.fit(False))
        lo_x, lo_y, hi_x, hi_y = self.world_box()
        zs = [n['xyz'][2] for n in self.nodes.values()] or [0]
        self.target = ((lo_x + hi_x) / 2, (lo_y + hi_y) / 2,
                       (min(zs) + max(zs)) / 2)
        w, h = self.size()
        span = max(hi_x - lo_x, hi_y - lo_y, 1)
        self.scale = 0.75 * min(w, h) / span
        self.pan = [0.0, 0.0]
        self.redraw()

    def view_top(self):
        def go():
            self.yaw, self.pitch = 0.0, 0.0
            self.fit(False)
        smooth_camera(self, go)

    def view_3d(self):
        def go():
            self.yaw, self.pitch = math.radians(-30), math.radians(55)
            self.fit(False)
        smooth_camera(self, go)

    def on_resize(self, e):
        self._sz = None
        if self.user_view:
            self.redraw()
        else:
            self.fit(False)

    # ----------------------------------------------------------- mouse ----
    def node_at(self, x, y, include_locked=False):
        best, bd = None, self.HIT
        for nid, sx, sy in self.hits:
            if not include_locked and self.nodes[nid].get('locked'):
                continue
            d = math.hypot(sx - x, sy - y)
            if d <= bd:
                best, bd = nid, d
        return best

    def link_at(self, x, y):
        best, bd = None, 6.0
        for lid, x1, y1, x2, y2 in self.link_hits:
            d = _seg_dist(x, y, x1, y1, x2, y2)
            if d <= bd:
                best, bd = lid, d
        return best

    # ------------------------------------------------ cable bends ----
    def cable_controls(self, lid):
        """[device a, bend..., device b] (world) of a cable."""
        l = self.links[lid]
        bends, _ = cable_route(l)
        return [tuple(self.nodes[l['a']]['xyz'])] + bends + \
            [tuple(self.nodes[l['b']]['xyz'])]

    def draw_bend_handles(self, lid, pos):
        """Selected cable: a square on every bend (drag it; right-click to
        remove) and a small circle in the middle of every step (drag it to
        add a bend there)."""
        self.bend_hits = []
        if lid not in self.links or self.tool != 'select' or \
                self.links[lid]['kind'] != 'wired':
            return
        l = self.links[lid]
        if l['a'] not in pos or l['b'] not in pos:
            return
        cv = self.canvas
        pts = self.cable_controls(lid)
        for i in range(len(pts) - 1):
            m = tuple((pts[i][k] + pts[i + 1][k]) / 2 for k in range(3))
            sx, sy, _ = self.project(*m)
            cv.create_oval(sx - 4, sy - 4, sx + 4, sy + 4, fill=C['bg'],
                           outline=C['wired'], width=1.5)
            cv.create_line(sx - 2, sy, sx + 2, sy, fill=C['wired'])
            cv.create_line(sx, sy - 2, sx, sy + 2, fill=C['wired'])
            self.bend_hits.append(('mid', lid, i, sx, sy))
        for i, b in enumerate(pts[1:-1]):
            sx, sy, _ = self.project(*b)
            cv.create_rectangle(sx - 5, sy - 5, sx + 5, sy + 5,
                                fill=C['select'], outline=C['bg'], width=1.5)
            self.bend_hits.append(('bend', lid, i, sx, sy))

    def bend_handle_at(self, x, y):
        for h in reversed(getattr(self, 'bend_hits', [])):
            if math.hypot(h[3] - x, h[4] - y) <= 7:
                return h
        return None

    def add_bend(self, lid, x, y):
        """A bend where the user clicked, in the step closest to it."""
        pts = self.cable_controls(lid)
        scr = [self.project(*p)[:2] for p in pts]
        i = min(range(len(pts) - 1), key=lambda k: _seg_dist(
            x, y, scr[k][0], scr[k][1], scr[k + 1][0], scr[k + 1][1]))
        z = (pts[i][2] + pts[i + 1][2]) / 2
        wx, wy = self.unproject(x, y, z)
        if self.v_snap.get():
            wx, wy = self.snap(wx), self.snap(wy)
        self.push_undo()
        l = self.links[lid]
        bends, curve = cable_route(l)
        bends.insert(i, (wx, wy, z))
        set_cable_route(l, bends, curve)
        self.changed()
        return i

    def remove_bend(self, lid, i):
        l = self.links[lid]
        bends, curve = cable_route(l)
        if 0 <= i < len(bends):
            self.push_undo()
            del bends[i]
            set_cable_route(l, bends, curve)
            self.changed()

    def set_cable_curve(self, lid, curve):
        l = self.links[lid]
        bends, _ = cable_route(l)
        self.push_undo()
        set_cable_route(l, bends, curve)
        self.say('Cable %s.' % ('curved through its bends' if curve
                                else 'in straight steps'))
        self.changed()

    def straighten_cable(self, lid):
        self.push_undo()
        self.links[lid].pop('route', None)
        self.changed()

    def pic_at(self, x, y):
        """Topmost picture whose screen quad contains (x, y)."""
        for pid in sorted(self.pics, reverse=True):
            pic = self.pics[pid]
            if not pic.get('visible', True):
                continue
            pts = [self.project(*c)[:2] for c in self.pic_corners(pic)]
            inside = False
            j = len(pts) - 1
            for i in range(len(pts)):
                xi, yi = pts[i]
                xj, yj = pts[j]
                if (yi > y) != (yj > y) and \
                        x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
                    inside = not inside
                j = i
            if inside:
                return pid
        return None

    def pic_handle_at(self, x, y):
        for h in self.pic_hits:
            if math.hypot(h[1] - x, h[2] - y) <= 8:
                return h
        return None

    def axis_at(self, x, y):
        for h in self.axis_hits:
            axis, x1, y1, x2, y2, L = h
            if _seg_dist(x, y, x1, y1, x2, y2) <= 7:
                return h
        return None

    def on_press(self, e):
        self.canvas.focus_set()
        self.press = (e.x, e.y)
        act = self.navpad.at(e.x, e.y) if self.v_navpad.get() else None
        if act:                                  # on-screen camera button
            self.drag = None
            self.navpad.press(act)
            return
        if self.pick_cb:                         # routine: point on the map
            self.drag = None
            self.pick_cb(*self.unproject(e.x, e.y, self.pick_z))
            return self.redraw()
        self.longpress.begin(e)
        h = self.bend_handle_at(e.x, e.y) if self.tool == 'select' else None
        if h:                                    # a cable's bend or step
            kind, lid, i = h[:3]
            if kind == 'mid':                    # new bend in that step
                pts = self.cable_controls(lid)
                m = tuple((pts[i][k] + pts[i + 1][k]) / 2 for k in range(3))
                self.push_undo()
                l = self.links[lid]
                bends, curve = cable_route(l)
                bends.insert(i, m)
                set_cable_route(l, bends, curve)
                self.drag = {'mode': 'bend', 'lid': lid, 'i': i,
                             'moved': True, 'undone': True}
            else:
                self.drag = {'mode': 'bend', 'lid': lid, 'i': i,
                             'moved': False, 'undone': False}
            return
        w = self.sel_wall()
        if w and self.tool == 'select' and not w.get('locked'):
            h = self.wall_handle_at(e.x, e.y)
            if h:
                c = self.project(w['x'], w['y'], w['z'])
                u = self.project(w['x'], w['y'], w['z'] + 1.0)
                mx, my = self.unproject(e.x, e.y, w['z'])
                self.drag = {'mode': 'wall_' + h[0], 'id': w['id'],
                             'moved': False, 'w0': dict(w), 'sign': h[3],
                             'start': (e.x, e.y),
                             'zv': (u[0] - c[0], u[1] - c[1]),
                             'a0': math.atan2(my - w['y'], mx - w['x'])}
                return
        if self.tool == 'wall':
            x, y = self.unproject(e.x, e.y, self.wall_base())  # on its level
            p, snapped = self.snap_wall_point(self.snap(x), self.snap(y),
                                              self.zone_zrange())
            self.drag = {'mode': 'wall_draw', 'p0': p, 'p1': p,
                         'moved': False, 'snap': p if snapped else None,
                         'snap0': snapped, 'blocked': False}
            return
        n = self.sel_node()
        if n and self.tool == 'select' and not n.get('locked') and \
                self.range_hit and math.hypot(
                    e.x - self.range_hit[0], e.y - self.range_hit[1]) <= 9:
            self.drag = {'mode': 'range', 'id': n['id'], 'moved': False}
            return
        if self.tool != 'link' and n and not n.get('locked'):
            h = self.axis_at(e.x, e.y)
            if h:
                axis, x1, y1, x2, y2, L = h
                n = self.sel_node()
                o = self.project(*n['xyz'])
                self.drag = {'mode': 'axis', 'id': n['id'], 'axis': axis,
                             'start': (e.x, e.y), 'xyz0': list(n['xyz']),
                             'v': ((x2 - o[0]) / L, (y2 - o[1]) / L),
                             'moved': False}
                return
        nid = self.node_at(e.x, e.y, include_locked=self.tool == 'link')
        if self.tool == 'link':
            sticky = self.drag if self.drag and self.drag.get('sticky') \
                else None
            if sticky:                      # second click: the other end
                # a click that leaks out of the port dialog as it closes
                # (some desktops pass it on to the map) must not count
                if time.monotonic() - sticky.get('since', 0) < 0.5:
                    return
                if nid and nid != sticky['from']:
                    # finish on the release: no dialog inside a mouse press
                    self.drag = dict(sticky, mode='link_end', sticky=False,
                                     target=nid)
                else:                       # empty spot: keep the cable
                    self.msg = ('Click the device to plug the other end '
                                'into (Esc or right-click cancels).')
                    self.redraw()
                return
            if nid and self.link_kind.get() == 'wired' and \
                    self.ed_ask_ports():
                # the port picker opens on the release: a dialog opened
                # inside the press kept the mouse grabbed by the map on
                # X11 / XWayland and the cable never followed
                self.longpress.cancel()
                self.drag = {'mode': 'link_wait', 'from': nid}
                return
            if nid:
                self.drag = {'mode': 'link', 'from': nid, 'to': (e.x, e.y)}
            else:
                self.drag = {'mode': 'rotate', 'last': (e.x, e.y),
                             'moved': False}
            return
        if nid:
            if self.sel != ('node', nid):
                self.select(('node', nid))
            n = self.nodes[nid]
            self.drag = {'mode': 'node', 'id': nid, 'xyz': list(n['xyz']),
                         'start': (e.x, e.y), 'moved': False}
            return
        pic = self.sel_pic()
        if pic and self.tool == 'select' and not pic.get('locked'):
            h = self.pic_handle_at(e.x, e.y)
            if h:
                mx, my = self.unproject(e.x, e.y, pic['z'])
                c = (pic['x'], pic['y'])
                self.drag = {'mode': 'pic_' + h[0], 'id': pic['id'],
                             'moved': False, 'w0': pic['width'],
                             'r0': pic['rotation'],
                             'd0': max(math.hypot(mx - c[0], my - c[1]), 1e-6),
                             'a0': math.atan2(my - c[1], mx - c[0])}
                return
        lid = self.link_at(e.x, e.y)
        if lid and self.tool == 'select':
            self.select(('link', lid))
            self.drag = None
            return
        if self.tool in KINDS:
            self.add_node(self.tool, e.x, e.y)
            return
        wid = self.wall_at(e.x, e.y) if self.tool == 'select' else None
        if wid is not None:
            ids = self.wall_click(wid, bool(e.state & 0x0001))
            if e.state & 0x0001 or wid not in ids:   # Shift: just (de)select
                self.drag = None
                return
            moving = [self.walls[i] for i in ids]
            locked = [w['name'] for w in moving if w.get('locked')]
            if locked:
                self.msg = '!  Cannot move: %s locked.' % ', '.join(locked)
                self.drag = None
                return self.redraw()
            z = self.walls[wid]['z']
            mx, my = self.unproject(e.x, e.y, z)
            self.drag = {'mode': 'walls_move', 'ids': sorted(ids),
                         'moved': False, 'm0': (mx, my), 'z': z,
                         'orig': dict((w['id'], (w['x'], w['y']))
                                      for w in moving)}
            return
        pid = self.pic_at(e.x, e.y) if self.tool == 'select' else None
        if pid is not None and pic is not None and pid == pic['id'] and \
                not pic.get('locked'):
            mx, my = self.unproject(e.x, e.y, pic['z'])
            self.drag = {'mode': 'pic_move', 'id': pid, 'moved': False,
                         'off': (pic['x'] - mx, pic['y'] - my)}
            return
        # empty space or an unselected picture: rotate the view (Shift:
        # pan); a click without dragging selects the picture
        self.drag = {'mode': 'pan' if e.state & 0x0001 else 'rotate',
                     'last': (e.x, e.y), 'moved': False, 'pick': pid}

    def on_drag(self, e):
        d = self.drag
        if not d:
            return
        self.mouse = (e.x, e.y)
        self.longpress.moved(e)
        far = math.hypot(e.x - self.press[0], e.y - self.press[1]) > 3
        if d['mode'] == 'pan':
            if far:
                d['moved'] = True
            lx, ly = d['last']
            d['last'] = (e.x, e.y)
            return cam_pan(self, e.x - lx, e.y - ly)
        if d['mode'] == 'rotate':
            if far:
                d['moved'] = True
            self.user_view = True
            lx, ly = d['last']
            self.yaw += (e.x - lx) * 0.01
            self.pitch = min(max(self.pitch + (e.y - ly) * 0.01, 0.0),
                             math.radians(85))
            d['last'] = (e.x, e.y)
        elif d['mode'] == 'link':
            d['to'] = (e.x, e.y)
            self.hover = self.node_at(e.x, e.y)
        elif d['mode'] == 'bend':
            l = self.links.get(d['lid'])
            if l is None:
                return
            if not d['moved']:
                if not far:
                    return
                d['moved'] = True
            if not d['undone']:
                d['undone'] = True
                self.push_undo()
            bends, curve = cable_route(l)
            if not 0 <= d['i'] < len(bends):
                return
            z = bends[d['i']][2]
            wx, wy = self.unproject(e.x, e.y, z)
            if self.v_snap.get():
                wx, wy = self.snap(wx), self.snap(wy)
            bends[d['i']] = (wx, wy, z)
            set_cable_route(l, bends, curve)
            self.dirty = True
            self.redraw()
            return
        elif d['mode'] == 'range':
            n = self.nodes.get(d['id'])
            if n is None:
                return
            if not d['moved']:
                if not far:
                    return
                d['moved'] = True
                self.push_undo()
            mx, my = self.unproject(e.x, e.y, n['xyz'][2])
            r = math.hypot(mx - n['xyz'][0], my - n['xyz'][1])
            if self.v_snap.get():
                r = self.snap(r)
            n['p']['range'] = round(max(r, 0.5), 1)
            self.dirty = True
            self.update_title()
            self.sync_slider()
            if self.inspector:
                self.inspector.refresh()
        elif d['mode'] == 'wall_draw':
            x, y = self.unproject(e.x, e.y, self.wall_base())
            zr = self.zone_zrange()
            p1, snapped = self.snap_wall_point(self.snap(x), self.snap(y), zr)
            p1, blocked = self.clamp_zone(d['p0'], p1, zr)
            d['p1'], d['blocked'] = p1, blocked
            d['snap'] = p1 if (snapped or blocked) else None
            d['moved'] = d['moved'] or far
        elif d['mode'] == 'walls_move':
            if not d['moved']:
                if not far:
                    return
                d['moved'] = True
                self.push_undo()
            mx, my = self.unproject(e.x, e.y, d['z'])
            dx, dy = mx - d['m0'][0], my - d['m0'][1]
            first = d['orig'][d['ids'][0]]
            if self.v_snap.get():
                dx = self.snap(first[0] + dx) - first[0]
                dy = self.snap(first[1] + dy) - first[1]
            moving = [self.walls[i] for i in d['ids'] if i in self.walls]
            ids = set(d['ids'])
            for w in moving:                     # snap from the start pose
                w['x'], w['y'] = d['orig'][w['id']]
            dx, dy = self.move_snap(moving, dx, dy)
            last = d.get('last', (0.0, 0.0))

            def place(ddx, ddy):
                for w in moving:
                    ox, oy = d['orig'][w['id']]
                    w['x'], w['y'] = round(ox + ddx, 3), round(oy + ddy, 3)
                return not any(self.overlapping_wall(w, ids) for w in moving)
            # full move, else slide along the obstacle, else stay
            for cand in ((dx, dy), (dx, last[1]), (last[0], dy), last):
                if place(*cand):
                    d['last'] = cand
                    break
            self.dirty = True
            self.update_title()
            if self.inspector:
                self.inspector.refresh()
        elif d['mode'].startswith('wall_'):
            if not d['moved']:
                if not far:
                    return
                d['moved'] = True
                self.push_undo()
            w = self.walls.get(d['id'])
            if w is None:
                return
            mx, my = self.unproject(e.x, e.y, w['z'])
            prev = dict(w)
            if True:
                w0 = d['w0']
                a = math.radians(float(w0['rotation']))
                ux, uy = math.cos(a), math.sin(a)          # along the wall
                px, py = -uy, ux                           # across
                if d['mode'] == 'wall_end':
                    sg = d['sign']
                    ox = w0['x'] - sg * ux * w0['length'] / 2   # fixed end
                    oy = w0['y'] - sg * uy * w0['length'] / 2
                    L = max(self.snap((mx - ox) * ux * sg + (my - oy) * uy * sg),
                            0.1)
                    w['length'] = round(L, 2)
                    w['x'] = round(ox + sg * ux * L / 2, 2)
                    w['y'] = round(oy + sg * uy * L / 2, 2)
                elif d['mode'] == 'wall_thick':
                    t = abs((mx - w0['x']) * px + (my - w0['y']) * py) * 2
                    w['thickness'] = round(max(t, 0.02), 2)
                elif d['mode'] == 'wall_rot':
                    ang = float(w0['rotation']) + math.degrees(
                        math.atan2(my - w0['y'], mx - w0['x']) - d['a0'])
                    if e.state & 0x0001:                    # Shift: 15 deg
                        ang = round(ang / 15.0) * 15.0
                    w['rotation'] = round((ang + 180) % 360 - 180, 1)
                elif d['mode'] == 'wall_height':
                    vx, vy = d['zv']
                    dx, dy = e.x - d['start'][0], e.y - d['start'][1]
                    t = (dx * vx + dy * vy) / max(vx * vx + vy * vy, 1e-9)
                    h = max(float(w0['height']) + t, 0.0)
                    w['height'] = round(self.snap(h) if self.v_snap.get()
                                        else h, 2)
                if self.overlapping_wall(w):     # would cross another wall
                    w.update(prev)
            self.dirty = True
            self.update_title()
            if self.inspector:
                self.inspector.refresh()
        elif d['mode'].startswith('pic_'):
            if not d['moved']:
                if not far:
                    return
                d['moved'] = True
                self.push_undo()
            pic = self.pics.get(d['id'])
            if pic is None:
                return
            mx, my = self.unproject(e.x, e.y, pic['z'])
            if d['mode'] == 'pic_move':
                pic['x'] = round(self.snap(mx + d['off'][0]), 2)
                pic['y'] = round(self.snap(my + d['off'][1]), 2)
            elif d['mode'] == 'pic_scale':
                k = math.hypot(mx - pic['x'], my - pic['y']) / d['d0']
                pic['width'] = round(max(d['w0'] * k, 0.5), 2)
            else:                                           # pic_rot
                a = d['r0'] + math.degrees(
                    math.atan2(my - pic['y'], mx - pic['x']) - d['a0'])
                if e.state & 0x0001:                        # Shift: 15 deg
                    a = round(a / 15.0) * 15.0
                pic['rotation'] = round((a + 180) % 360 - 180, 1)
            self.dirty = True
            self.update_title()
            if self.inspector:
                self.inspector.refresh()
        elif d['mode'] in ('node', 'axis'):
            if not d['moved']:
                if not far:
                    return
                d['moved'] = True
                self.push_undo()
            n = self.nodes.get(d['id'])
            if n is None:
                return
            if d['mode'] == 'axis':
                vx, vy = d['v']
                dx, dy = e.x - d['start'][0], e.y - d['start'][1]
                t = (dx * vx + dy * vy) / max(vx * vx + vy * vy, 1e-9)
                xyz = list(d['xyz0'])
                xyz[d['axis']] = self.snap(xyz[d['axis']] + t)
                if d['axis'] == 2:
                    xyz[2] = max(xyz[2], 0.0)
            else:
                x, y, z = d['xyz']
                if e.state & 0x0001:                   # Shift: height
                    z = max(z - (e.y - d['start'][1]) / self.scale, 0.0)
                    d['start'] = (e.x, e.y)
                else:
                    x, y = self.unproject(e.x, e.y, z)
                d['xyz'] = [x, y, z]
                xyz = [self.snap(x), self.snap(y), self.snap(z) if
                       e.state & 0x0001 and self.v_snap.get() else z]
            new = [round(v, 2) for v in xyz]
            if self.point_in_wall(new):              # never inside a wall
                old = list(n['xyz'])
                for cand in ([new[0], old[1], new[2]],
                             [old[0], new[1], new[2]], old):
                    if not self.point_in_wall(cand):
                        new = cand
                        break
                self.msg = '!  Devices cannot be placed inside walls.'
            n['xyz'] = new
            self.dirty = True
            self.update_title()
            if self.inspector:
                self.inspector.refresh()
        self.redraw()

    def follow_cable(self):
        """While a cable waits for its second end, draw it to the pointer.
        Read the pointer itself: after the port dialog (which held the
        mouse) some X11 / XWayland setups send the map no motion events
        until it is clicked, and the cable stayed behind."""
        d = self.drag
        if not (d and d.get('sticky')):
            return
        try:
            px, py = self.canvas.winfo_pointerxy()
            x = px - self.canvas.winfo_rootx()
            y = py - self.canvas.winfo_rooty()
            if (x, y) != tuple(d['to']):
                d['to'] = (x, y)
                self.hover = self.node_at(x, y)
                self.redraw()
        except Exception:
            pass
        self.root.after(33, self.follow_cable)

    def ed_ask_ports(self):
        return bool(getattr(self, 'v_ask_ports', None) and
                    self.v_ask_ports.get())

    def start_cable(self, nid):
        """First end of a cable: pick its port, then the cable follows the
        pointer until the device at the other end is clicked."""
        if nid not in self.nodes:
            return
        n = self.nodes[nid]
        pa = pick_port(self, nid, 'Cable from %s: which port?' % n['name'])
        if pa is None:
            self.msg = 'No cable: no port chosen on %s.' % n['name']
            return self.redraw()
        x, y = self.mouse
        self.drag = {'mode': 'link', 'from': nid, 'to': (x, y),
                     'sticky': True, 'port': pa, 'since': time.monotonic()}
        self.msg = ('%s %s: now click the device at the other end (Esc or '
                    'right-click cancels).' % (n['name'], port_label(
                        n['name'], *pa)))
        self.follow_cable()
        self.redraw()

    def on_release(self, e):
        self.longpress.cancel()
        self.navpad.release()
        d = self.drag
        if d and d.get('mode') == 'link_wait':      # first end: pick a port
            self.drag = None
            self.root.after(1, lambda: self.start_cable(d['from']))
            return
        if d and d.get('mode') == 'link_end':       # other end: finish
            self.drag = None
            self.root.after(1, lambda: self.add_link(d['from'], d['target'],
                                                     d['port']))
            return
        if self.drag and self.drag.get('sticky'):
            return                          # waits for the second click
        d, self.drag = self.drag, None
        if not d:
            return
        if d['mode'] in ('rotate', 'pan') and not d['moved'] and \
                self.tool == 'select':
            self.select(('pic', d['pick']) if d.get('pick') is not None
                        else None)
            return
        if d['mode'] == 'wall_draw':
            self.wall_from_zone(d['p0'], d['p1'])
            return
        if (d['mode'].startswith('wall_') or d['mode'] == 'walls_move') \
                and d['moved']:
            self.changed()
            return
        if d['mode'].startswith('pic_') and d['moved']:
            self.changed()
            return
        if d['mode'] == 'link':
            to = self.node_at(e.x, e.y)
            if to and to != d['from']:
                self.add_link(d['from'], to)
                return
        if d['mode'] in ('node', 'axis', 'range', 'bend') and d['moved']:
            self.changed()
            return
        self.redraw()

    def on_double(self, e):
        nid = self.node_at(e.x, e.y, include_locked=True)
        lid = None if nid else self.link_at(e.x, e.y)
        if nid:
            self.select(('node', nid))
            self.open_inspector()
        elif lid:
            self.select(('link', lid))
            self.open_inspector()
        elif self.tool == 'select' and \
                self.wall_at(e.x, e.y, include_locked=True) is not None:
            # one wall, even if grouped or locked: inspect it
            self.select(('wall', self.wall_at(e.x, e.y, include_locked=True)))
            self.open_inspector()
        elif self.tool == 'select' and self.pic_at(e.x, e.y) is not None:
            self.select(('pic', self.pic_at(e.x, e.y)))
            self.open_inspector()
        elif self.tool == 'select':
            self.user_view = False
            self.fit()

    def on_pan_start(self, e):
        self.pan_last = (e.x, e.y)
        self.pan_from, self.pan_moved = (e.x, e.y), False

    def on_pan(self, e):
        if math.hypot(e.x - self.pan_from[0], e.y - self.pan_from[1]) > 4:
            self.pan_moved = True
        lx, ly = self.pan_last
        self.pan_last = (e.x, e.y)
        cam_pan(self, e.x - lx, e.y - ly)

    def on_pan_end(self, e):
        """Right click (or two-finger tap) without dragging: menu."""
        right = 2 if self.root.tk.call('tk', 'windowingsystem') == 'aqua' \
            else 3                      # macOS numbers the right button 2
        if not getattr(self, 'pan_moved', True) and e.num == right:
            if self.drag and self.drag.get('sticky'):   # cancel the cable
                self.drag = None
                self.msg = 'Cable cancelled.'
                return self.redraw()
            self.context_menu(e.x, e.y, e.x_root, e.y_root)

    def zoom(self, e, direction):
        cam_zoom(self, 1.15 if direction > 0 else 1 / 1.15, e.x, e.y)

    def _nav_hover(self, act):
        if act != self.navpad.hover:
            self.navpad.hover = act
            self.redraw()

    # ---------------------------------------------------- context menu ----
    def context_menu(self, x, y, xr, yr):
        """Right click / two-finger tap / press and hold / Menu key."""
        if self.pick_cb:                         # ends a routine path
            self.pick_cb = None
            return self.say('Path done.')
        m = self._menu(self.root)
        h = self.bend_handle_at(x, y)
        if h and h[0] == 'bend':                 # one bend of a cable
            m.add_command(label='Remove this bend',
                          command=lambda: self.remove_bend(h[1], h[2]))
            return popup_menu(m, int(xr), int(yr))
        nid = self.node_at(x, y, include_locked=True)
        wid = None if nid else self.wall_at(x, y, include_locked=True)
        pid = None if nid or wid is not None else self.pic_at(x, y)
        lid = None if nid or wid is not None or pid is not None else \
            self.link_at(x, y)
        if nid:
            n = self.nodes[nid]
            self.select(('node', nid))
            m.add_command(label='%s  (%s)' % (n['name'], KIND_LABEL[n['kind']]),
                          state='disabled')
            m.add_command(label='Inspector', command=self.open_inspector)
            if n['kind'] != 'ctrl':
                m.add_command(label='Device settings (SSIDs, credentials, '
                              'commands)...',
                              command=lambda: DeviceSettings(self, nid))
            if n['kind'] == 'host':          # attach services in one step
                m.add_cascade(label='Set as', menu=self.set_as_menu(m, n))
            m.add_command(label='Duplicate', command=self.duplicate_selection)
            m.add_command(label='Unlock' if n.get('locked') else 'Lock',
                          command=self.toggle_lock)
            m.add_command(label='Center the view here',
                          command=lambda: self.center_on(nid))
            m.add_command(label='Save config as preset...',
                          command=lambda: self.save_node_preset(n))
            m.add_separator()
            m.add_command(label='Delete', command=self.delete_selection)
        elif wid is not None:
            self.select(('wall', wid))
            w = self.walls[wid]
            m.add_command(label='%s  (%s, %s dB)' % (
                w['name'], w['material'], fmt_num(round(wall_db(w), 1))),
                state='disabled')
            m.add_command(label='Inspector', command=self.open_inspector)
            m.add_command(label='Duplicate', command=self.duplicate_wall)
            m.add_command(label='Unlock' if w.get('locked') else 'Lock',
                          command=self.toggle_lock)
            m.add_separator()
            m.add_command(label='Delete', command=self.delete_selection)
        elif pid is not None:
            self.select(('pic', pid))
            m.add_command(label='Picture', state='disabled')
            m.add_command(label='Inspector (crop, adjust...)',
                          command=self.open_inspector)
            m.add_command(label='Rotate 90', command=self.pic_rotate)
            m.add_command(label='Lock / unlock', command=self.toggle_lock)
            m.add_separator()
            m.add_command(label='Delete', command=self.delete_selection)
        elif lid is not None:
            self.select(('link', lid))
            m.add_command(label='Link inspector', command=self.open_inspector)
            if self.links[lid]['kind'] == 'wired':
                m.add_command(label='Ports...', command=lambda: ask_ports(
                    self, lid))
                bends, curve = cable_route(self.links[lid])
                m.add_separator()
                m.add_command(label='Add a bend here',
                              command=lambda: self.add_bend(lid, x, y))
                m.add_command(
                    label='Straight steps' if curve else 'Smooth curve',
                    command=lambda: self.set_cable_curve(lid, not curve))
                if bends:
                    m.add_command(label='Straighten (remove the bends)',
                                  command=lambda: self.straighten_cable(lid))
            m.add_separator()
            m.add_command(label='Delete link', command=self.delete_selection)
        else:
            add = self._menu(m)
            for kind in KINDS:
                add.add_command(label=KIND_LABEL[kind].capitalize(),
                                command=lambda k=kind: self.add_node(k, x, y))
            m.add_cascade(label='Add here', menu=add)
            m.add_command(label='Draw a wall', command=lambda: self.set_tool(
                'wall'))
            m.add_command(label='Insert picture...',
                          command=self.insert_picture)
            m.add_separator()
            m.add_command(label='Fit everything', command=self.fit)
            m.add_command(label='Top view', command=self.view_top)
            m.add_command(label='3D view', command=self.view_3d)
            m.add_separator()
            m.add_command(label='Check network', command=self.check_network)
            m.add_command(label='Search actions...  (Ctrl+K)',
                          command=self.open_palette)
        popup_menu(m, int(xr), int(yr))

    def menu_for_selection(self):
        cv = self.canvas
        n = self.sel_node()
        if n:
            x, y, _ = self.project(*n['xyz'])
        else:
            w, h = self.size()
            x, y = w / 2, h / 2
        self.context_menu(x, y, cv.winfo_rootx() + int(x),
                          cv.winfo_rooty() + int(y))

    def set_hover(self, node, axis):
        if (node, axis) != (self.hover, self.hover_axis):
            self.hover, self.hover_axis = node, axis
            self.redraw()

    def on_motion(self, e):
        self.mouse = (e.x, e.y)
        if self.drag and self.drag.get('sticky'):   # cable follows the mouse
            self.drag['to'] = (e.x, e.y)
            self.hover = self.node_at(e.x, e.y)
            return self.redraw()
        act = self.navpad.at(e.x, e.y) if self.v_navpad.get() else None
        self._nav_hover(act)
        if act:
            self.canvas.config(cursor='hand2')
            return
        h = self.axis_at(e.x, e.y) if self.tool != 'link' else None
        axis = h[0] if h else None
        node = None if h else self.node_at(e.x, e.y, include_locked=True)
        near_r = self.range_hit and self.tool == 'select' and math.hypot(
            e.x - self.range_hit[0], e.y - self.range_hit[1]) <= 9
        ph = (self.pic_handle_at(e.x, e.y) or self.wall_handle_at(e.x, e.y)) \
            if self.tool == 'select' else None
        if near_r:
            self.canvas.config(cursor='sb_h_double_arrow')
        elif ph:
            self.canvas.config(cursor='exchange' if ph[0] == 'rot'
                               else 'sizing')
        elif axis is not None:
            self.canvas.config(cursor='hand2')
        elif node:
            self.canvas.config(cursor='crosshair' if self.tool == 'link' else
                               ('' if self.nodes[node].get('locked')
                                else 'fleur'))
        else:
            self.canvas.config(cursor='' if self.tool == 'select'
                               else 'crosshair')
        if (node, axis) != (self.hover, self.hover_axis) or node:
            self.hover, self.hover_axis = node, axis
            self.redraw()

    def on_key(self, e):
        cls = e.widget.winfo_class() if hasattr(e.widget, 'winfo_class') \
            else ''
        if cls in ('Entry', 'TEntry', 'TCombobox', 'Text', 'Spinbox'):
            return
        k = e.keysym
        if e.state & 0x0004:                           # Ctrl combos
            if k in ('Left', 'Right', 'Up', 'Down'):
                self.nudge(k, fine=bool(e.state & 0x0001))
            return
        if k in ('Menu', 'App'):
            return self.menu_for_selection()
        if nav_key(self, e):
            return
        if k in ('Delete', 'BackSpace'):
            self.delete_selection()
        elif k == 'Escape':
            self.drag = None
            if self.pick_cb:
                self.pick_cb = None
                self.say('Path done.')
            self.set_tool('select')
        elif k in ('i', 'I'):
            self.open_inspector()
        elif k in ('l', 'L'):
            self.set_tool('link')
        elif k in ('p', 'P'):
            self.insert_picture()
        elif k in ('w', 'W'):
            self.set_tool('wall')
        elif k in ('d', 'D'):
            self.open_tree()
        elif k in ('t', 'T'):
            self.view_top()
        elif k == '3':
            self.view_3d()
        elif k in ('f', 'F'):
            self.fit()

    def nudge(self, key, fine=False):
        """Ctrl+arrows: move the selected device / wall / picture by the
        snap step (Ctrl+Shift: 0.1 m) - no mouse needed."""
        step = 0.1 if fine else max(float(self.SNAP), 0.5)
        dx, dy = {'Left': (-step, 0), 'Right': (step, 0), 'Up': (0, step),
                  'Down': (0, -step)}[key]
        n = self.sel_node()
        if n is not None:
            if n.get('locked'):
                return self.say('!  %s is locked.' % n['name'])
            new = [round(n['xyz'][0] + dx, 2), round(n['xyz'][1] + dy, 2),
                   n['xyz'][2]]
            if self.point_in_wall(new):
                return self.say('!  Devices cannot go inside walls.')
            self.push_undo(key=('nudge', n['id']))
            n['xyz'] = new
            return self.changed()
        w = self.sel_wall()
        if w is not None and not w.get('locked'):
            self.push_undo(key=('nudge', 'w%d' % w['id']))
            w['x'], w['y'] = round(w['x'] + dx, 3), round(w['y'] + dy, 3)
            return self.changed()
        pic = self.sel_pic()
        if pic is not None and not pic.get('locked'):
            self.push_undo(key=('nudge', 'p%d' % pic['id']))
            pic['x'], pic['y'] = round(pic['x'] + dx, 3), round(pic['y'] + dy, 3)
            return self.changed()

    def say(self, text):
        self.msg = text
        self.redraw()

    def persist_camera(self):
        """Called by the camera saver: view.last goes into the topology
        file (only that key), so custom_gui.py opens where you left."""
        cam = camera_state(self)
        self._view_last = cam
        if self.path and os.path.isfile(self.path):
            write_view(self.path, cam, 'editor')

    def open_net_options(self):
        self.select(None)
        self.open_inspector()

    # ------------------------------------------- smart UI (ui_kit.py) ----
    def _guide_tick(self):
        self._guide_job = None
        self.guide.refresh()

    def guide_summary(self):
        count = dict((k, 0) for k in KINDS)
        for n in self.nodes.values():
            count[n['kind']] += 1
        assoc = getattr(self, '_assoc', None) or self.associations()
        served = set(i for lst in assoc.values() for i, _ in lst)
        peers = set()
        for l in self.links.values():
            if l['kind'] in ('adhoc', 'mesh'):
                peers.update((l['a'], l['b']))
        out = [n['id'] for n in self.nodes.values()
               if n['kind'] in ('sta', 'car') and n['id'] not in served and
               n['id'] not in peers]
        backbone = ('ap', 'switch')
        ap_links = sum(1 for l in self.links.values() if l['kind'] == 'wired'
                       and self.nodes[l['a']]['kind'] in backbone and
                       self.nodes[l['b']]['kind'] in backbone)
        security = any(n['p'].get('encrypt') or (n['p'].get('_x') or {}).get(
            'ssids') for n in self.nodes.values() if n['kind'] == 'ap')
        self._out_of_range = out
        return dict(count, out_of_range=len(out), ap_links=ap_links,
                    walls=len(self.walls), security=security,
                    dirty=self.dirty and bool(self.nodes))

    def guide_steps(self):
        return editor_steps(self.guide_summary())

    def guide_action(self, act):
        if act.startswith('tool:'):
            self.set_tool(act[5:])
            k = act[5:]
            self.toasts.show('Click the floor to place %s.' % (
                'a wall: drag a zone' if k == 'wall' else
                'the ' + KIND_LABEL.get(k, k)))
        elif act == 'select:out_of_range':
            ids = getattr(self, '_out_of_range', [])
            if ids:
                self.select(('node', ids[0]))
                self.center_on(ids[0])
        else:
            fn = {'autoconf': self.auto_configure_dialog,
                  'check': self.check_network, 'save': self.save,
                  'export': self.export_py,
                  'netsettings': self.open_net_settings}.get(act)
            if fn:
                fn()

    def _free_spot(self, near, spacing=4.0):
        """A point near `near` that is not in a wall nor on a device."""
        taken = [n['xyz'][:2] for n in self.nodes.values()]
        for ring in range(0, 40):
            for k in range(max(1, ring * 6)):
                a = 2 * math.pi * k / max(1, ring * 6)
                p = (near[0] + ring * spacing * math.cos(a),
                     near[1] + ring * spacing * math.sin(a))
                if self.point_in_wall((p[0], p[1], 0.0)) is None and all(
                        math.dist(p, q) >= spacing * 0.75 for q in taken):
                    return round(p[0], 2), round(p[1], 2)
        return round(near[0], 2), round(near[1], 2)

    def add_node_at(self, kind, x, y, undo=True):
        if undo:
            self.push_undo()
        name = self.unique_name(kind)
        nid = self.next_id
        self.next_id += 1
        ip = self.next_ip() if kind in ('sta', 'car', 'host') else ''
        self.nodes[nid] = {'id': nid, 'kind': kind, 'name': name,
                           'xyz': [x, y, 0.0],
                           'p': default_params(kind, name, ip)}
        return nid

    def _by_name(self, name):
        for n in self.nodes.values():
            if n['name'] == name:
                return n
        return None

    def intents(self, text):
        names = [n['name'] for n in self.nodes.values()]
        return [(label, lambda s=spec: self.run_intent(s))
                for label, spec in parse_intent(text, names)]

    def run_intent(self, spec):
        op = spec[0]
        if op == 'add':
            _, kind, count = spec
            self.push_undo()
            near = self.target[:2]
            added = []
            for _ in range(count):
                x, y = self._free_spot(near)
                added.append(self.add_node_at(kind, x, y, undo=False))
            self.select(('node', added[-1]), quiet=True)
            self.msg = 'Added %d %s.' % (count, KIND_LABEL[kind] +
                                         ('s' if count > 1 else ''))
            self.changed()
            self.toasts.show(self.msg, 'ok')
            if count > 1:
                self.fit()
        elif op == 'link':
            a, b = self._by_name(spec[1]), self._by_name(spec[2])
            wifi = {a['kind'], b['kind']} & {'sta', 'car'} and 'ap' in (
                a['kind'], b['kind'])
            old = self.link_kind.get()
            self.link_kind.set('wifi' if wifi else 'wired')
            self.add_link(a['id'], b['id'])
            self.link_kind.set(old)
            self.toasts.show(self.msg)
        elif op == 'move':
            n = self._by_name(spec[1])
            if self.point_in_wall((spec[2], spec[3], n['xyz'][2])):
                return self.toasts.show('That point is inside a wall.', 'warn')
            self.push_undo()
            n['xyz'][0], n['xyz'][1] = spec[2], spec[3]
            self.select(('node', n['id']), quiet=True)
            self.changed()
        elif op == 'select':
            n = self._by_name(spec[1])
            self.select(('node', n['id']))
            self.center_on(n['id'])
        elif op == 'delete':
            n = self._by_name(spec[1])
            self.select(('node', n['id']), quiet=True)
            self.delete_selection()
        elif op == 'tool':
            self.guide_action('tool:' + spec[1])
        elif op == 'theme':
            if self.v_dark.get() != (spec[1] == 'dark'):
                self.v_dark.set(spec[1] == 'dark')
                self.toggle_theme()
        elif op == 'animations':
            self.v_motion.set(spec[1])
        elif op == 'do':
            fn = {'save': self.save, 'open': self.open, 'new': self.new,
                  'fit': self.fit, 'top': self.view_top, '3d': self.view_3d,
                  'check': self.check_network,
                  'autoconf': self.auto_configure_dialog,
                  'export': self.export_py, 'undo': self.undo,
                  'redo': self.redo, 'help': self.show_controls,
                  'run': lambda: self.toasts.show(
                      'Save, then in the launcher: Topology > Change... and '
                      'Simulate.')}.get(spec[1])
            if fn:
                fn()

    def apply_renderer(self):
        """GPU (OpenGL) 3D preview next to the editing canvas."""
        if self.v_renderer.get() != 'gpu':
            if self.gl is not None:
                self.gl.close()
                self.gl = None
            return
        try:
            self.gl = open_preview(self.root, self, 'editor')
        except Exception as e:
            self.gl = None
            self.v_renderer.set('canvas')
            self.toasts.show('GPU view not available: %s' % e, 'warn',
                             6000)

    def open_net_settings(self, tab=None):
        NetworkSettings(self, tab)

    def open_device_settings(self):
        if self.sel and self.sel[0] == 'node' and self.sel[1] in self.nodes                 and self.nodes[self.sel[1]]['kind'] != 'ctrl':
            nid = self.sel[1]
            open_ = getattr(self, 'device_settings', {})
            old = open_.get(nid)
            if old is not None and old.top.winfo_exists():
                raise_window(old.top)     # already open: bring it forward
                return old
            ds = open_[nid] = DeviceSettings(self, nid)
            self.device_settings = open_
            return ds
        self.say('!  Select an AP, station, car, host or switch first.')

    def show_controls(self):
        show_help(self.root, 'Controls & shortcuts', NAV_HELP + EDITOR_HELP)

    # --------------------------------------------------------- drawing ----
    def circle_pts(self, x, y, z, r, n=None):
        n = n or self.perf.q('circle')
        pts = []
        for i in range(n):
            a = 2 * math.pi * i / n
            sx, sy, _ = self.project(x + r * math.cos(a), y + r * math.sin(a), z)
            pts += [sx, sy]
        return pts

    def sphere(self, p, r, color, width=1.5, dash=None, fill=None,
               rings=None, meridians=3, soft=0.55):
        """Wireframe sphere of radius r (world units) centred on p.
        Detail follows the quality level (Settings > Performance)."""
        cv = self.canvas
        x, y, z = p
        cx, cy, _ = self.project(x, y, z)
        R = r * self.scale
        if rings is None:
            rings = self.perf.q('rings')
        meridians = min(meridians, self.perf.q('meridians'))
        seg = self.perf.q('ring_seg')
        if fill and self.perf.q('stipple'):
            cv.create_oval(cx - R, cy - R, cx + R, cy + R,
                           fill=fill, stipple='gray12', outline='')
        inner = _mix(color, C['bg'], soft)
        for lat in rings:
            a = math.radians(lat)
            pts = self.circle_pts(x, y, z + r * math.sin(a),
                                  r * math.cos(a), seg)
            cv.create_polygon(pts, fill='', outline=inner,
                              width=1.5 if lat == 0 else 1, dash=dash)
        for k in range(meridians):
            az = math.pi * k / meridians
            pts = []
            for i in range(seg + 1):
                t = 2 * math.pi * i / seg
                sx, sy, _ = self.project(x + r * math.cos(t) * math.cos(az),
                                         y + r * math.cos(t) * math.sin(az),
                                         z + r * math.sin(t))
                pts += [sx, sy]
            cv.create_line(*pts, fill=inner, dash=dash)
        cv.create_oval(cx - R, cy - R, cx + R, cy + R,
                       outline=color, width=width, dash=dash)

    def redraw(self):
        """Ask for a redraw. Many requests in a row (mouse moves, drags,
        touchpad scrolls) become one frame, drawn when Tk is idle."""
        if self._rd_pending or not hasattr(self, 'root'):
            return
        self._rd_pending = True
        try:
            self.root.after_idle(self._redraw_flush)
        except Exception:
            self._rd_pending = False

    def _redraw_flush(self):
        self._rd_pending = False
        if not hasattr(self, 'canvas'):
            return
        t0 = time.perf_counter()
        try:
            self.redraw_now()
            w, h = self.size()
            if self.v_navpad.get():
                self.navpad.draw(self.canvas, w, h)
            else:
                self.navpad.hits = []
            if self.v_fps.get():
                self.canvas.create_text(w - 12, 34, anchor='ne',
                                        text=self.perf.text(),
                                        fill=C['muted'],
                                        font=('TkFixedFont', 8))
        finally:
            self.perf.record(time.perf_counter() - t0)
        self.cam_saver.check()

    def light_nd(self):
        """The parts of the topology that say what each host is used for
        (sections and host extras), without a full export."""
        nd = dict(self.meta.get('top') or {})
        nd['hosts'] = [{'name': n['name'], 'params': {'ip': n['p'].get('ip')},
                        'x': n['p'].get('_x') or {}}
                       for n in self.nodes.values() if n['kind'] == 'host']
        nd['links'] = []                    # cables: the router's WAN port
        for l in self.links.values():
            a, b = self.nodes.get(l['a']), self.nodes.get(l['b'])
            if l['kind'] == 'wired' and a and b:
                p = dict(l['p'].get('extra') or {}, **{
                    k: v for k, v in l['p'].items() if k != 'extra'})
                nd['links'].append({'type': 'wired', 'node1': a['name'],
                                    'node2': b['name'], 'params': p})
        return nd

    def redraw_now(self):
        if not hasattr(self, 'canvas'):
            return
        cv = self.canvas
        cv.delete('all')
        try:                                # service icons of the hosts
            self._svc_icons = service_icons(self.light_nd())
        except Exception:
            self._svc_icons = {}
        pos = self.positions()
        sel_node = self.sel[1] if self.sel and self.sel[0] == 'node' else None
        sel_link = self.sel[1] if self.sel and self.sel[0] == 'link' else None
        sel_pic = self.sel[1] if self.sel and self.sel[0] == 'pic' else None
        sel_wall = self.sel[1] if self.sel and self.sel[0] == 'wall' else None
        sel_walls = set(self.sel_wall_ids())
        W, H = self.size()
        self.decl = Declutter()
        nvis = sum(1 for p in pos.values()
                   if on_screen(*[[v] for v in self.project(*p)[:2]], W, H, 0))
        self.lod = detail_level(
            getattr(self, 'label_mode', None) and self.label_mode.get()
            if self.v_labels.get() else 'off', self.scale, nvis)
        self._assoc = assoc = self.associations()

        for pid in sorted(self.pics):                  # pictures under all
            self.draw_picture(self.pics[pid], pid == sel_pic)
        self.draw_grid()

        # ranges (outline only = just the boundaries, see what is under)
        if self.v_ranges.get():
            sphere = self.v_sphere.get()
            outline = self.v_outline.get()
            order = sorted(self.nodes.values(), key=lambda n: n['kind'] != 'ap')
            for n in order:
                r = self.rng(n)
                if r <= 0:
                    continue
                p = pos[n['id']]
                cx, cy, _ = self.project(*p)
                rr = r * self.scale
                if not on_screen((cx - rr, cx + rr), (cy - rr, cy + rr), W,
                                 H, 0):
                    continue                     # culled: off screen
                is_ap = n['kind'] == 'ap'
                col = C['ap'] if is_ap else C[n['kind']]
                wd = 2.8 if n['id'] == sel_node else (1.5 if is_ap else 1.2)
                if sphere:
                    if is_ap and outline:
                        self.sphere(p, r, col, width=wd, rings=(0,),
                                    meridians=0)
                    elif is_ap:
                        self.sphere(p, r, col, width=wd, fill=C['ap_fill'])
                    else:
                        self.sphere(p, r, col, width=wd, dash=(4, 4),
                                    rings=(0,), meridians=1)
                else:
                    pts = self.circle_pts(*p, r)
                    if is_ap:
                        if not outline:
                            cv.create_polygon(pts, fill=C['ap_fill'],
                                              outline='')
                        cv.create_polygon(pts, fill='', outline=col, width=wd)
                    else:
                        cv.create_polygon(pts, fill='', outline=col, width=wd,
                                          dash=(4, 4))

        # walls: flat ones are drawn now, 3D faces are depth-sorted below
        wall_items = self.wall_items(pos, sel_walls)

        # height stems + ground shadows
        for nid, p in pos.items():
            if abs(p[2]) > 1e-6:
                gx, gy, _ = self.project(p[0], p[1], 0)
                sx, sy, _ = self.project(*p)
                cv.create_oval(gx - 7, gy - 3, gx + 7, gy + 3,
                               fill=C['shadow'], outline='')
                cv.create_line(gx, gy, sx, sy, fill=C['axis'], dash=(2, 3))

        # control links (automatic)
        labels = self.v_labels.get()
        show_links = self.v_links.get()
        ctrls = [n for n in self.nodes.values() if n['kind'] == 'ctrl'] \
            if show_links else []
        for n in self.nodes.values():
            if n['kind'] in ('ap', 'switch') and \
                    n['p'].get('failMode') != 'standalone':
                for c in ctrls:
                    x1, y1, _ = self.project(*pos[c['id']])
                    x2, y2, _ = self.project(*pos[n['id']])
                    cv.create_line(x1, y1, x2, y2, fill=C['control'], width=2,
                                   dash=(8, 5))
                    if self.lod >= 3:
                        self.decl.add(6, (x1 + x2) / 2, (y1 + y2) / 2 - 8,
                                      'OpenFlow', 8, fill=C['control'])

        # user links
        self.link_hits = []
        for lid, l in (self.links.items() if show_links else ()):
            if l['a'] not in pos or l['b'] not in pos:
                continue
            x1, y1, _ = self.project(*pos[l['a']])
            x2, y2, _ = self.project(*pos[l['b']])
            sp = [(x1, y1), (x2, y2)]
            if l['kind'] == 'wired' and l.get('route'):
                bends, curve = cable_route(l)
                sp = [self.project(*p)[:2] for p in cable_path(
                    pos[l['a']], pos[l['b']], bends, curve)]
            flat = [v for q in sp for v in q]
            if not on_screen(tuple(q[0] for q in sp), tuple(q[1] for q in sp),
                             W, H, 10):
                continue                         # culled: off screen
            if lid == sel_link:
                cv.create_line(*flat, fill=C['halo'], width=10,
                               capstyle='round', joinstyle='round')
            if l['kind'] == 'wifi':
                ap = self.nodes[l['b']]
                rssi, wl, whit = self.est_rssi(self.nodes[l['a']], ap)
                ok = rssi >= self.noise_th()
                col = C['rf'] if ok else C['rf_bad']
                cv.create_line(x1, y1, x2, y2, fill=C['rf_glow'] if ok
                               else '#f3d0cc', width=7, capstyle='round')
                cv.create_line(x1, y1, x2, y2, fill=col, width=2.5)
                # little Wi-Fi symbol in the middle
                mx, my = (x1 + x2) / 2, (y1 + y2) / 2
                for r in (4, 8):
                    cv.create_arc(mx - r, my - r + 3, mx + r, my + r + 3,
                                  start=45, extent=90, style='arc',
                                  outline=col, width=2)
                cv.create_oval(mx - 1.5, my + 1.5, mx + 1.5, my + 4.5,
                               fill=col, outline='')
                txt = 'Wi-Fi  est. %d dBm%s%s' % (
                    round(rssi), ('  (-%s dB walls)' % fmt_num(wl)) if whit
                    else '', '' if ok else '  NO SIGNAL')
                if self.lod >= 2 or lid == sel_link:
                    self.decl.add(0 if lid == sel_link else 3, mx, my - 14,
                                  txt, 8, fill=col,
                                  font=(FONT[0], 8, 'bold'))
                self.link_hits.append((lid, x1, y1, x2, y2))
                continue
            if l['kind'] == 'wired':
                cv.create_line(*flat, fill=C['wired'], width=3,
                               joinstyle='round', capstyle='round')
                if self.v_port_labels.get():
                    p1, n1, p2, n2 = link_ports(l)
                    na_, nb_ = self.nodes[l['a']], self.nodes[l['b']]
                    for (sx, sy), (ox, oy), txt in (
                            ((x1, y1), sp[1],
                             port_label(na_['name'], p1, n1)),
                            ((x2, y2), sp[-2],
                             port_label(nb_['name'], p2, n2))):
                        dist = math.hypot(ox - sx, oy - sy) or 1
                        f = min(0.4, 30 / dist)
                        self._wall_late.append(
                            lambda px=sx + (ox - sx) * f,
                            py=sy + (oy - sy) * f, txt=txt:
                            draw_port_label(cv, px, py, txt))
                port = link_vlan(l)
                # like the other labels: shown up close or when selected
                if port and self.v_vlan_tags.get() and (
                        getattr(self, 'lod', 3) >= 2 or lid == sel_link):
                    tag = vlan_tag(port, (self.meta.get('top') or {}).get(
                        'vlans'))
                    if tag:
                        deg = {}
                        for lk in self.links.values():
                            if lk['kind'] == 'wired':
                                for nid in (lk['a'], lk['b']):
                                    deg[nid] = deg.get(nid, 0) + 1
                        if len(sp) > 2:
                            mx, my = polyline_middle(sp)
                        else:
                            mx, my = tag_point((x1, y1), (x2, y2),
                                               deg.get(l['a'], 0),
                                               deg.get(l['b'], 0))
                        self._wall_late.append(
                            lambda mx=mx, my=my, tag=tag, port=port:
                            draw_vlan_tag(cv, mx, my, tag,
                                          port.get('mode') == 'trunk'))
                txt = ' '.join(s for s in (
                    ('%s Mb/s' % fmt_num(l['p'].get('bw')))
                    if l['p'].get('bw') is not None else '',
                    l['p'].get('delay') or '') if s)
            else:
                cv.create_line(x1, y1, x2, y2, fill=C['rf'], width=2.5,
                               dash=(6, 4))
                txt = '%s  %s  ch %s' % (l['kind'], l['p'].get('ssid') or '',
                                         l['p'].get('channel') or '-')
            if txt and (self.lod >= 2 or lid == sel_link):
                mx, my = polyline_middle(sp)
                self.decl.add(0 if lid == sel_link else 4, mx, my - 10, txt,
                              8, fill=C['wired'] if l['kind'] == 'wired'
                              else C['rf'], font=(FONT[0], 8, 'bold'))
            for (ax, ay), (bx, by) in zip(sp, sp[1:]):
                self.link_hits.append((lid, ax, ay, bx, by))
        self.draw_bend_handles(sel_link, pos)

        # automatic associations (no explicit link, inside an AP range)
        if self.v_clients.get() and show_links:
            for aid, lst in assoc.items():
                for i, how in lst:
                    if how == 'auto':
                        x1, y1, _ = self.project(*pos[i])
                        x2, y2, _ = self.project(*pos[aid])
                        cv.create_line(x1, y1, x2, y2, fill=C['rf'], width=1.5,
                                       dash=(2, 4))

        # rubber band while drawing a link
        d = self.drag
        if d and d.get('mode') == 'link' and d['from'] in pos:
            x1, y1, _ = self.project(*pos[d['from']])
            col = C['wired'] if self.link_kind.get() == 'wired' else C['rf']
            cv.create_line(x1, y1, d['to'][0], d['to'][1], fill=col, width=2,
                           dash=(4, 3))

        # nodes and 3D wall faces together, far ones first (painter)
        self.hits = []
        items = list(wall_items)
        for nid, p in pos.items():
            sx, sy, dd = self.project(*p)
            items.append((dd, 'node', nid, sx, sy))
        items.sort(key=lambda it: -it[0])
        for it in items:
            if it[1] == 'node':
                self.draw_node(self.nodes[it[2]], it[3], it[4],
                               it[2] == sel_node)
            else:
                it[2]()
                self.wall_hits.append((it[3], it[4]))
        for fn in self._wall_late:                  # labels, ghost tops
            fn()

        # wall being drawn
        d = self.drag
        if d and d.get('mode') == 'wall_draw':
            (x0, y0), (x1, y1) = d['p0'], d['p1']
            zb = self.wall_base()
            corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
            pts = [self.project(x, y, zb)[:2] for x, y in corners]
            if zb > 0:                       # guides down to the floor
                for (x, y), (sx, sy) in zip(corners, pts):
                    gx, gy, _ = self.project(x, y, 0)
                    cv.create_line(gx, gy, sx, sy, fill=C['muted'],
                                   dash=(2, 3))
            col = self.last_wall.get('color') or C['wired']
            cv.create_polygon([v for q in pts for v in q], fill=col,
                              stipple='gray50', outline=C['select'],
                              dash=(4, 3), width=1.5)
            cx = sum(q[0] for q in pts) / 4
            cy = sum(q[1] for q in pts) / 4
            cv.create_text(cx, cy, text='%s x %s m%s%s' % (
                fmt_num(round(abs(x1 - x0), 2)),
                fmt_num(round(abs(y1 - y0), 2)),
                '  at z = %s m' % fmt_num(zb) if zb > 0 else '',
                '  (stopped at a wall)' if d.get('blocked') else ''),
                fill=C['warn'] if d.get('blocked') else C['text'],
                font=('TkDefaultFont', 9, 'bold'))
            for q in (d['p0'] if d.get('snap0') else None, d.get('snap')):
                if q:
                    sx, sy, _ = self.project(q[0], q[1], zb)
                    cv.create_oval(sx - 6, sy - 6, sx + 6, sy + 6,
                                   outline=C['ap'], width=2)
        self.wall_handles = []
        if sel_wall in self.walls and self.tool == 'select' and \
                not self.walls[sel_wall].get('locked'):
            self.draw_wall_handles(self.walls[sel_wall])

        # local axes of the selected device
        self.axis_hits = []
        self.range_hit = None
        if sel_node in self.nodes:
            draw_routine(self, sel_node)   # the path it would take
        if sel_node in self.nodes and not self.nodes[sel_node].get('locked'):
            self.draw_axes(self.nodes[sel_node])
            if self.tool == 'select':
                self.draw_range_handle(self.nodes[sel_node])
        self.pic_hits = []
        if sel_pic in self.pics:
            self.draw_pic_handles(self.pics[sel_pic])

        hidden = self.decl.flush(cv, W, H)
        if hidden:
            cv.create_text(10, H - 8, anchor='sw', fill=C['muted'],
                           font=FONT_SMALL,
                           text='%d labels hidden to keep the view readable: '
                           'zoom in, or View > Labels: all' % hidden)
        self.draw_overlay()
        self.update_status()

    def view_grad(self):
        """World vector pointing away from the camera (depth gradient)."""
        sy, cy = math.sin(self.yaw), math.cos(self.yaw)
        sp, cp = math.sin(self.pitch), math.cos(self.pitch)
        return (sy * sp, cy * sp, -cp)

    @staticmethod
    def box_faces(cs, z0, z1, rot):
        a = math.radians(rot)
        ux, uy = math.cos(a), math.sin(a)
        px, py = -uy, ux
        c0, c1, c2, c3 = cs
        return [
            ([c + (z1,) for c in cs], (0, 0, 1), 'top'),
            ([c + (z0,) for c in reversed(cs)], (0, 0, -1), 'bottom'),
            ([c0 + (z0,), c1 + (z0,), c1 + (z1,), c0 + (z1,)], (-px, -py, 0),
             'side'),
            ([c1 + (z0,), c2 + (z0,), c2 + (z1,), c1 + (z1,)], (ux, uy, 0),
             'side'),
            ([c2 + (z0,), c3 + (z0,), c3 + (z1,), c2 + (z1,)], (px, py, 0),
             'side'),
            ([c3 + (z0,), c0 + (z0,), c0 + (z1,), c3 + (z1,)], (-ux, -uy, 0),
             'side'),
        ]

    def wall_items(self, pos, sel_wall):
        """Draws flat (2D) walls now; returns depth-sorted items for the
        faces of 3D walls. Camera modes: solid, fade (walls in front of the
        camera become see-through), cutaway (lowered to a stub, like in
        building games), outline."""
        cv = self.canvas
        self.wall_hits, self._wall_late = [], []
        items = []
        if not self.v_walls.get() or not self.walls:
            return items
        mode = self.wall_mode()
        g = self.view_grad()
        tdepth = self.project(*self.target)[2]
        light = (-0.40, -0.55, 0.73)
        labels = self.v_labels.get()
        node_scr = [self.project(*p) for p in pos.values()]
        tilted = self.pitch > math.radians(8)
        W, H = self.size()
        for wid, w in sorted(self.walls.items()):
            wx, wy, _ = self.project(w['x'], w['y'], float(w.get('z') or 0))
            rr = (float(w['length']) / 2 + float(w.get('height') or 0)) * \
                self.scale + 20
            if wid not in sel_wall and not on_screen(
                    (wx - rr, wx + rr), (wy - rr, wy + rr), W, H, 0):
                continue                         # culled: off screen
            col = w.get('color') or '#999999'
            dark = _mix(col, '#000000', 0.4)
            glass = w.get('material') == 'glass'
            sel = wid in sel_wall
            h, z0 = float(w['height']), float(w['z'])
            cs = wall_corners(w)
            if h <= 0:                                   # flat 2D wall
                pts = [self.project(x, y, z0)[:2] for x, y in cs]
                cv.create_polygon([v for q in pts for v in q],
                                  fill='' if mode == 'outline' else col,
                                  stipple='gray50',
                                  outline=C['ap'] if sel else dark,
                                  width=2.2 if sel else 1.2)
                self.wall_hits.append((wid, pts))
                if labels:
                    cx = sum(q[0] for q in pts) / 4
                    cy = sum(q[1] for q in pts) / 4
                    self._wall_late.append(lambda cx=cx, cy=cy, w=w, d=dark:
                                           self.wall_label(w, cx, cy, d))
                continue
            faces = [f for f in self.box_faces(cs, z0, z0 + h, w['rotation'])
                     if f[1][0] * g[0] + f[1][1] * g[1] + f[1][2] * g[2]
                     < -1e-6]
            scr = [[self.project(*c) for c in f[0]] for f in faces]
            front = False
            if mode in ('fade', 'cutaway') and tilted:
                cdepth = self.project(w['x'], w['y'], z0 + h / 2)[2]
                if cdepth < tdepth - 0.5:
                    front = True
                else:
                    polys = [[q[:2] for q in sp] for sp in scr]
                    for sx, sy, dd in node_scr:
                        if dd > cdepth and any(_in_poly(sx, sy, pp)
                                               for pp in polys):
                            front = True
                            break
            top_h = h
            if front and mode == 'cutaway':
                top_h = min(h, 0.35)
                faces = [f for f in self.box_faces(cs, z0, z0 + top_h,
                                                   w['rotation'])
                         if f[1][0] * g[0] + f[1][1] * g[1] +
                         f[1][2] * g[2] < -1e-6]
                scr = [[self.project(*c) for c in f[0]] for f in faces]
                ghost = [self.project(x, y, z0 + h)[:2] for x, y in cs]
                self._wall_late.append(
                    lambda gp=ghost, d=dark: self.canvas.create_polygon(
                        [v for q in gp for v in q], fill='', outline=d,
                        dash=(2, 4)))
            for f, sp in zip(faces, scr):
                n = f[1]
                if f[2] == 'top':
                    fill = _mix(col, '#ffffff', 0.2)
                else:
                    k = 0.62 + 0.38 * max(0.0, n[0] * light[0] +
                                          n[1] * light[1] + n[2] * light[2])
                    fill = _mix('#000000', col, k)
                stipple, dash = '', None
                if mode == 'outline':
                    fill = ''
                elif front and mode == 'fade':
                    stipple, dash = 'gray12', (3, 3)
                elif glass:
                    stipple = 'gray50'
                pts = [q[:2] for q in sp]
                depth = sum(q[2] for q in sp) / len(sp)
                flat = [v for q in pts for v in q]

                def draw(flat=flat, fill=fill, stipple=stipple, dash=dash,
                         sel=sel, dark=dark):
                    kw = {'stipple': stipple} if stipple and fill else {}
                    self.canvas.create_polygon(
                        flat, fill=fill, outline=C['ap'] if sel else dark,
                        width=2.2 if sel else 1, dash=dash, **kw)
                items.append((depth, 'face', draw, wid, pts))
            if labels:
                lx, ly, _ = self.project(w['x'], w['y'], z0 + top_h)
                self._wall_late.append(lambda lx=lx, ly=ly, w=w, d=dark:
                                       self.wall_label(w, lx, ly - 9, d))
        return items

    def wall_label(self, w, x, y, col):
        sel = w.get('id') in set(self.sel_wall_ids())
        if (getattr(self, 'lod', 3) < 3 or not self.v_wall_names.get()) \
                and not sel:
            return
        self.decl.add(
            0 if sel else 5, x, y, '%s · %s %s dB%s%s' % (
                w['name'], w['material'], fmt_num(round(wall_db(w), 1)),
                '  [%s]' % w['group'] if w.get('group') else '',
                '  (locked)' if w.get('locked') else ''),
            8, fill=col, font=(FONT[0], 8, 'bold'))

    def draw_wall_handles(self, w):
        """Ends: length. Side: thickness. Round: rotate. Top: height."""
        cv = self.canvas
        a = math.radians(float(w['rotation']))
        ux, uy = math.cos(a), math.sin(a)
        px, py = -uy, ux
        h, z0 = float(w['height']), float(w['z'])
        zm = z0 + h / 2
        L, T = float(w['length']) / 2, float(w['thickness']) / 2
        c = self.project(w['x'], w['y'], zm)
        for sg in (1, -1):
            x, y, _ = self.project(w['x'] + sg * ux * L, w['y'] + sg * uy * L,
                                   zm)
            cv.create_rectangle(x - 5, y - 5, x + 5, y + 5, fill='white',
                                outline=C['ap'], width=2)
            self.wall_handles.append(('end', x, y, sg))
        x, y, _ = self.project(w['x'] + px * T, w['y'] + py * T, zm)
        cv.create_oval(x - 4, y - 4, x + 4, y + 4, fill='white',
                       outline=C['ap'], width=2)
        self.wall_handles.append(('thick', x, y, 0))
        dx, dy = x - c[0], y - c[1]
        Ls = math.hypot(dx, dy) or 1
        if Ls < 2:
            dx, dy, Ls = 0, -1, 1
        rx, ry = x + dx / Ls * 26, y + dy / Ls * 26
        cv.create_line(x, y, rx, ry, fill=C['ap'], width=2)
        cv.create_oval(rx - 6, ry - 6, rx + 6, ry + 6, fill=C['ap'],
                       outline='white', width=2)
        self.wall_handles.append(('rot', rx, ry, 0))
        if self.pitch > math.radians(8):                 # height handle
            tx, ty, _ = self.project(w['x'], w['y'], z0 + h)
            cv.create_polygon(tx, ty - 8, tx + 6, ty, tx, ty + 8, tx - 6, ty,
                              fill=C['z'], outline='white', width=1.5)
            self.wall_handles.append(('height', tx, ty, 0))

    def draw_picture(self, pic, selected):
        """Draw a picture lying on the plane z = pic['z'].
        The view is an orthographic projection, so the image is mapped with
        one affine transform (Pillow) and cached until something changes."""
        cv = self.canvas
        corners = [self.project(*c)[:2] for c in self.pic_corners(pic)]
        flat = [v for pt in corners for v in pt]
        if not pic.get('visible', True):
            if selected:
                cv.create_polygon(flat, fill='', outline=C['muted'],
                                  dash=(3, 3))
            return
        lib = self.pil()
        src = self.pic_source(pic)
        if src is None:                                 # placeholder
            cv.create_polygon(flat, fill=C['grid'], outline=C['axis'],
                              dash=(4, 3))
            cx = sum(p[0] for p in corners) / 4
            cy = sum(p[1] for p in corners) / 4
            cv.create_text(cx, cy, fill=C['warn'], justify='center',
                           font=('TkDefaultFont', 9, 'bold'),
                           text='Pillow not installed' if lib is None else
                           'picture not found:\n%s' % os.path.basename(
                               pic.get('path') or '?'))
            return
        (p0x, p0y), (p1x, p1y), _, (p3x, p3y) = corners
        # pick a reduced copy when the image is shrunk a lot (less aliasing)
        px_per_screen = src.size[0] / max(math.hypot(p1x - p0x, p1y - p0y), 1)
        k = 1
        while k < 8 and px_per_screen / (k * 2) >= 1.5:
            k *= 2
        if k > 1:
            src = self.pic_source(pic, k) or src
        iw, ih = src.size
        ax, ay = (p1x - p0x) / iw, (p1y - p0y) / iw
        bx, by = (p3x - p0x) / ih, (p3y - p0y) / ih
        det = ax * by - bx * ay
        if abs(det) < 1e-9:                             # seen edge-on
            cv.create_line(flat[:4], fill=C['axis'])
            return
        W, H = self.size()
        xs, ys = [p[0] for p in corners], [p[1] for p in corners]
        x0, y0 = max(int(math.floor(min(xs))), 0), max(int(math.floor(min(ys))), 0)
        x1, y1 = min(int(math.ceil(max(xs))), W), min(int(math.ceil(max(ys))), H)
        if x1 - x0 < 1 or y1 - y0 < 1:
            return
        dx, dy = x0 - p0x, y0 - p0y
        coef = (by / det, -bx / det, (by * dx - bx * dy) / det,
                -ay / det, ax / det, (-ay * dx + ax * dy) / det)
        op = max(0, min(100, int(round(float(pic.get('opacity', 100))))))
        key = (pic.get('path'), pic_edits_key(pic), k, x1 - x0, y1 - y0, op,
               tuple(round(c, 6) for c in coef))
        cached = self._pic_tk.get(pic['id'])
        if cached and cached[0] == key:
            img = cached[1]
        else:
            Image, ImageTk = lib
            out = src.transform((x1 - x0, y1 - y0), Image.AFFINE, coef,
                                resample=Image.BILINEAR)
            if op < 100:
                out.putalpha(out.getchannel('A').point(
                    lambda a: a * op // 100))
            if ImageTk is not None:
                img = ImageTk.PhotoImage(out, master=self.root)
            else:                         # no ImageTk: go through PNG data
                import base64
                import io
                buf = io.BytesIO()
                out.save(buf, 'PNG', compress_level=1)
                img = self.tk.PhotoImage(
                    master=self.root,
                    data=base64.b64encode(buf.getvalue()).decode('ascii'))
            self._pic_tk[pic['id']] = (key, img)
        cv.create_image(x0, y0, image=img, anchor='nw')
        if selected:
            cv.create_polygon(flat, fill='', outline=C['ap'], width=2,
                              dash=(6, 3))

    def draw_pic_handles(self, pic):
        """Corner squares (scale) and a round handle (rotate)."""
        if pic.get('locked') or self.tool != 'select':
            return
        cv = self.canvas
        corners = [self.project(*c)[:2] for c in self.pic_corners(pic)]
        for x, y in corners:
            cv.create_rectangle(x - 5, y - 5, x + 5, y + 5, fill='white',
                                outline=C['ap'], width=2)
            self.pic_hits.append(('scale', x, y))
        # rotation handle: beyond the middle of the top edge
        cx = sum(p[0] for p in corners) / 4
        cy = sum(p[1] for p in corners) / 4
        tx = (corners[0][0] + corners[1][0]) / 2
        ty = (corners[0][1] + corners[1][1]) / 2
        L = math.hypot(tx - cx, ty - cy) or 1
        hx, hy = tx + (tx - cx) / L * 28, ty + (ty - cy) / L * 28
        cv.create_line(tx, ty, hx, hy, fill=C['ap'], width=2)
        cv.create_oval(hx - 6, hy - 6, hx + 6, hy + 6, fill=C['ap'],
                       outline='white', width=2)
        self.pic_hits.append(('rot', hx, hy))

    def draw_grid(self):
        cv = self.canvas
        lo_x, lo_y, hi_x, hi_y = self.world_box()
        step = _nice_step(max(hi_x - lo_x, hi_y - lo_y))
        gx0 = math.floor(lo_x / step) * step - step
        gy0 = math.floor(lo_y / step) * step - step
        gx1 = math.ceil(hi_x / step) * step + step
        gy1 = math.ceil(hi_y / step) * step + step
        v = gx0
        while v <= gx1 + 1e-9:
            a = self.project(v, gy0, 0); b = self.project(v, gy1, 0)
            major = abs(v) < 1e-9
            cv.create_line(a[0], a[1], b[0], b[1],
                           fill=C['grid_major'] if major else C['grid'])
            cv.create_text(a[0], a[1] + 12, text='%g' % v, fill=C['axis'],
                           font=('TkDefaultFont', 8))
            v += step
        v = gy0
        while v <= gy1 + 1e-9:
            a = self.project(gx0, v, 0); b = self.project(gx1, v, 0)
            major = abs(v) < 1e-9
            cv.create_line(a[0], a[1], b[0], b[1],
                           fill=C['grid_major'] if major else C['grid'])
            cv.create_text(a[0] - 14, a[1], text='%g' % v, fill=C['axis'],
                           font=('TkDefaultFont', 8))
            v += step
        o = self.project(gx0, gy0, 0)
        ex = self.project(gx0 + step, gy0, 0)
        ey = self.project(gx0, gy0 + step, 0)
        ez = self.project(gx0, gy0, step)
        for end, label, col in ((ex, 'x', C['x']), (ey, 'y', C['y']),
                                (ez, 'z', C['z'])):
            cv.create_line(o[0], o[1], end[0], end[1], fill=col, width=2,
                           arrow='last')
            cv.create_text(end[0] + 8, end[1] - 6, text=label, fill=col,
                           font=('TkDefaultFont', 9, 'bold'))

    def sub_label(self, n):
        txt = self._sub_label(n)
        return (txt + '  · locked') if n.get('locked') else txt

    def _sub_label(self, n):
        p, kind = n['p'], n['kind']
        ip = str(p.get('ip') or '').split('/')[0]
        r = self.rng(n)
        if kind == 'ap':
            return 'ch %s · %s GHz · %s m' % (p.get('channel') or '-',
                                              p.get('band') or '2.4',
                                              fmt_num(r))
        if kind in ('sta', 'car'):
            return ' · '.join(s for s in (ip, '%s m' % fmt_num(r)) if s)
        if kind == 'host':
            return ip
        if kind == 'switch':
            return p.get('failMode') or ''
        return '%s:%s' % (p.get('ip') or '', p.get('port') or '')

    def draw_node(self, n, x, y, selected):
        cv = self.canvas
        nid = n['id']
        W, H = self.size()
        if not selected and not on_screen((x,), (y,), W, H, 30):
            return                               # culled: off screen
        hl = selected or self.hover == nid or \
            (self.drag and self.drag.get('id') == nid)
        if selected:
            cv.create_oval(x - 19, y - 19, x + 19, y + 19, fill='',
                           outline=C['select'], dash=(2, 3))
        draw_icon(cv, getattr(self, '_svc_icons', {}).get(n['name'])
                  or node_icon(n), x, y,
                  ow=C['select'] if hl else C['outline'])
        if n['kind'] == 'ap' and self.v_clients.get():
            cnt = len(getattr(self, '_assoc', {}).get(nid, []))
            bx, by = x + 15, y - 13
            cv.create_oval(bx - 8, by - 8, bx + 8, by + 8,
                           fill=C['rf'] if cnt else C['axis'], outline='white',
                           width=1.5)
            cv.create_text(bx, by, text=str(cnt), fill='white',
                           font=('TkDefaultFont', 8, 'bold'))
        lod = getattr(self, 'lod', 3)
        must = selected or self.hover == nid
        if lod >= 1 or must:
            prio = 0 if must else (1 if n['kind'] == 'ap' else 2)
            self.decl.add(prio, x, y + 20, n['name'], 10, fill=C['text'],
                          font=(FONT[0], 10, 'bold'))
            sub = self.sub_label(n) if (lod >= 2 or must) else ''
            if sub:
                self.decl.add(prio + 1 if prio else 0, x, y + 33, sub, 8,
                              fill=C['muted'])
        self.hits.append((nid, x, y))

    def draw_range_handle(self, n):
        """Grab point on the range circle: drag it to change the range."""
        r = self.rng(n)
        if n['kind'] not in WIRELESS_KINDS:
            return
        x, y, z = n['xyz']
        ux, uy = math.cos(self.yaw), -math.sin(self.yaw)   # screen right
        hx, hy, _ = self.project(x + ux * r, y + uy * r, z)
        cx, cy, _ = self.project(x, y, z)
        cv = self.canvas
        cv.create_line(cx, cy, hx, hy, fill=C['ap'], dash=(2, 4))
        cv.create_polygon(hx, hy - 8, hx + 8, hy, hx, hy + 8, hx - 8, hy,
                          fill=C['btn'], outline=C['ap'], width=2)
        cv.create_text(hx + 12, hy - 10, anchor='w',
                       text='r = %s m' % fmt_num(round(r, 1)),
                       fill=C['ap'], font=('TkDefaultFont', 9, 'bold'))
        self.range_hit = (hx, hy)

    def draw_axes(self, n):
        """Local X / Y / Z arrows on the selected device (draggable)."""
        cv = self.canvas
        p = n['xyz']
        L = 62.0 / self.scale                      # constant screen length
        o = self.project(*p)
        for axis, col, lab in ((0, C['x'], 'X'), (1, C['y'], 'Y'),
                               (2, C['z'], 'Z')):
            q = list(p)
            q[axis] += L
            e = self.project(*q)
            dx, dy = e[0] - o[0], e[1] - o[1]
            ln = math.hypot(dx, dy)
            if ln < 14:                            # axis points at us
                continue
            ux, uy = dx / ln, dy / ln
            sx, sy = o[0] + ux * 13, o[1] + uy * 13
            hot = self.hover_axis == axis or (
                self.drag and self.drag.get('mode') == 'axis'
                and self.drag.get('axis') == axis)
            cv.create_line(sx, sy, e[0], e[1], fill=col, width=4 if hot else 2.5,
                           arrow='last', arrowshape=(11, 13, 5))
            cv.create_text(e[0] + ux * 11, e[1] + uy * 11, text=lab, fill=col,
                           font=('TkDefaultFont', 9, 'bold'))
            self.axis_hits.append((axis, sx, sy, e[0], e[1], L))
        if self.drag and self.drag.get('mode') in ('axis', 'node') and \
                self.drag.get('moved'):
            cv.create_text(o[0] + 22, o[1] - 24, anchor='w',
                           text='x %s   y %s   z %s' % tuple(
                               fmt_num(float(v)) for v in p),
                           fill=C['text'], font=('TkDefaultFont', 9, 'bold'))

    def draw_overlay(self):
        cv = self.canvas
        w, h = self.size()
        x, y = 12, 16
        for kind, text in (('ap', 'Access point'), ('sta', 'Station'),
                           ('car', 'Car'), ('host', 'Host'),
                           ('switch', 'Switch'), ('ctrl', 'Controller')):
            draw_icon(cv, kind, x + 7, y + (3 if kind == 'ap' else 0), s=0.55)
            cv.create_text(x + 18, y, text=text, anchor='w', fill=C['text'],
                           font=('TkDefaultFont', 9))
            x += 26 + 7 * len(text)
        for text, dash, col, wd in (('Cable', None, C['wired'], 3),
                                    ('Wi-Fi', None, C['rf'], 2.5),
                                    ('Auto Wi-Fi', (2, 4), C['rf'], 1.5),
                                    ('Ad-hoc / mesh', (6, 4), C['rf'], 2),
                                    ('Control', (6, 4), C['control'], 2),
                                    ('Wall', None, WALL_MATERIALS['brick'][1],
                                     6)):
            cv.create_line(x, y, x + 24, y, fill=col, width=wd, dash=dash)
            cv.create_text(x + 30, y, text=text, anchor='w', fill=C['text'],
                           font=('TkDefaultFont', 9))
            x += 40 + 7 * len(text)
        if self.nav_mode.get() == 'touchpad':
            hint = ('drag: rotate   two-finger scroll: pan   Ctrl+scroll: '
                    'zoom   Shift+scroll: rotate   press and hold: menu   '
                    'drag device: move   F1: all controls   Ctrl+K: search')
        else:
            hint = ('drag: rotate   right-drag or Shift+drag: pan   wheel: '
                    'zoom   right-click: menu   drag device: move   '
                    'double-click: inspector   F1: all controls   Ctrl+K: '
                    'search')
        cv.create_text(12, h - 12, anchor='sw', fill=C['muted'],
                       font=('TkDefaultFont', 8), text=hint)
        if self.hover and not self.drag and self.hover in self.nodes:
            self.draw_tip()

    def draw_tip(self):
        cv = self.canvas
        n = self.nodes[self.hover]
        p = n['p']
        lines = ['%s  (%s)' % (n['name'], KIND_LABEL[n['kind']]),
                 'position: %s, %s, %s' % tuple(fmt_num(float(v))
                                                for v in n['xyz'])]
        if n['kind'] in WIRELESS_KINDS:
            lines.append('range: %s m' % fmt_num(self.rng(n)))
        assoc = getattr(self, '_assoc', None) or self.associations()
        if n['kind'] == 'ap':
            lines.append('ssid: %s' % (p.get('ssid') or '-'))
            lines.append('%s GHz  ·  channel %s  ·  mode %s' % (
                p.get('band') or '2.4', p.get('channel'), p.get('mode')))
            lst = assoc.get(n['id'], [])
            lines.append('connected devices: %d%s' % (len(lst), (
                '  (' + ', '.join(self.nodes[i]['name'] +
                                  ('' if how == 'link' else ' auto')
                                  for i, how in lst) + ')') if lst else ''))
        if n['kind'] in ('sta', 'car'):
            cov = self.coverage(n)
            lines.append('inside: ' + (', '.join(cov) if cov else 'no AP range'))
            conn = self.client_of(n['id'], assoc)
            lines.append('connected to: ' + (', '.join(
                self.nodes[a]['name'] + (' (Wi-Fi link)' if how == 'link'
                                         else ' (auto)')
                for a, how in conn) if conn else 'nothing'))
            for a, how in conn:
                rssi, wl, hit = self.est_rssi(n, self.nodes[a])
                lines.append('est. RSSI from %s: %d dBm%s' % (
                    self.nodes[a]['name'], round(rssi),
                    ('  (%d wall%s, -%s dB)' % (len(hit), '' if len(hit) == 1
                                                else 's', fmt_num(wl)))
                    if hit else ''))
        if p.get('ip'):
            lines.append('ip: %s' % p['ip'])
        mx, my = self.mouse
        tid = cv.create_text(mx + 16, my - 12, text='\n'.join(lines),
                             anchor='sw', fill=C['tip_fg'],
                             font=('TkDefaultFont', 9))
        b = cv.bbox(tid)
        bg = cv.create_rectangle(b[0] - 7, b[1] - 5, b[2] + 7, b[3] + 5,
                                 fill=C['tip_bg'], outline='')
        cv.tag_raise(tid, bg)

    def coverage(self, n):
        """APs whose range contains this node (pure geometry)."""
        out = []
        for a in self.nodes.values():
            if a['kind'] != 'ap':
                continue
            d = math.dist(n['xyz'], a['xyz'])
            if d <= self.rng(a):
                out.append('%s (%s m)' % (a['name'], fmt_num(round(d, 1))))
        return out

    def update_status(self):
        lines, warn = [], False
        if self.msg:
            lines.append(self.msg)
            warn = self.msg.startswith('!')
        hint = TOOL_HINT[self.tool]
        lines.append(hint % self.link_kind.get() if '%s' in hint else hint)
        n = self.sel_node()
        if n:
            s = '%s (%s)  at %s' % (n['name'], KIND_LABEL[n['kind']],
                                    fmt_pos(n['xyz']))
            if n['kind'] in WIRELESS_KINDS:
                s += '   range %s m' % fmt_num(self.rng(n))
            if n['kind'] in ('sta', 'car'):
                cov = self.coverage(n)
                s += ('   inside: ' + ', '.join(cov)) if cov else \
                     '   outside every AP range'
            if n['kind'] == 'ap':
                c = len(self.associations().get(n['id'], []))
                s += '   %d connected device%s' % (c, '' if c == 1 else 's')
            lines.append(s)
        elif self.sel and self.sel[0] == 'walls':
            ws = [self.walls[i] for i in self.sel_wall_ids()]
            groups = sorted(set(w['group'] for w in ws if w.get('group')))
            lines.append('%d walls selected%s: %s   (drag to move them '
                         'together; Ctrl+G group, Ctrl+Shift+G ungroup)' % (
                             len(ws), ' (%s)' % ', '.join(groups)
                             if groups else '',
                             ', '.join(w['name'] for w in ws)))
        elif self.sel_wall():
            w = self.sel_wall()
            lines.append('%s%s   %s, -%s dB   %s x %s m%s   at %s, %s   '
                         'rotation %s deg   crossed by %d connection(s)' % (
                             w['name'], '  (locked)' if w.get('locked')
                             else '', w['material'],
                             fmt_num(round(wall_db(w), 2)),
                             fmt_num(w['length']), fmt_num(w['thickness']),
                             (' x %s m high' % fmt_num(w['height']))
                             if float(w['height']) > 0 else ' (flat 2D)',
                             fmt_num(w['x']), fmt_num(w['y']),
                             fmt_num(w['rotation']),
                             len(self.walls_crossing(w))))
        elif self.sel_pic():
            pc = self.sel_pic()
            lines.append('picture %s   center %s, %s   floor z %s   width %s m'
                         '   rotation %s deg   opacity %s%%%s' % (
                             os.path.basename(pc['path']), fmt_num(pc['x']),
                             fmt_num(pc['y']), fmt_num(pc['z']),
                             fmt_num(pc['width']), fmt_num(pc['rotation']),
                             fmt_num(pc['opacity']),
                             '   (locked)' if pc.get('locked') else ''))
        elif self.sel and self.sel[0] == 'link' and self.sel[1] in self.links:
            l = self.links[self.sel[1]]
            lines.append('%s link  %s - %s' % (
                l['kind'], self.nodes[l['a']]['name'],
                self.nodes[l['b']]['name']))
        counts = {}
        for m in self.nodes.values():
            counts[m['kind']] = counts.get(m['kind'], 0) + 1
        summary = '   '.join('%d %s%s' % (counts[k], KIND_LABEL[k],
                                           '' if counts[k] == 1 else 's')
                             for k in KINDS if counts.get(k))
        lines.append((summary or 'Empty network: pick a device in the '
                      'toolbar and click on the grid.') +
                     ('   %d link%s' % (len(self.links),
                                        '' if len(self.links) == 1 else 's')
                      if self.links else ''))
        if self.walls and self.netp.get('wmediumd') and \
                self.netp.get('interference'):
            lines.append('Walls: Mininet-WiFi ignores them in wmediumd '
                         'interference mode. Untick "Interference mode" in '
                         'Network settings to simulate them.')
        if not counts.get('ctrl') and (counts.get('ap') or
                                       counts.get('switch')):
            lines.append('No controller: APs / switches will be saved as '
                         'failMode=standalone.')
        text = '\n'.join(lines[:5])
        if text != self.status.cget('text'):
            self.status.config(text=text, fg=C['warn'] if warn else C['text'])

    # ------------------------------------------------------- inspector ----
    def open_inspector(self):
        if self.inspector:
            self.inspector.top.deiconify()
            self.inspector.top.lift()
            self.inspector.refresh()
        else:
            self.inspector = Inspector(self)

    # ------------------------------------------------- network tools ----
    CH_PLAN = {'2.4': ['1', '6', '11'],
               '5': ['36', '40', '44', '48', '149', '153', '157', '161'],
               '6': ['1', '5', '9', '13', '17', '21']}
    AUTOCONF = (('ips', 'Unique IP for every host, station and car', True),
                ('channels', 'Non-overlapping channels for neighbouring APs '
                 '(1 / 6 / 11; 5 GHz: 36 / 40 / 44 / 48...)', True),
                ('ssid', 'Same SSID on every AP (stations can roam)', True),
                ('backbone', 'Connect the APs and switches with cables when '
                 'they are not connected (shortest tree, no loops)', True),
                ('hosts', 'Wire hosts that have no cable to the nearest AP '
                 '/ switch', True),
                ('coverage', 'Grow AP ranges so every station is inside one',
                 False))
    CTRL_CHOICES = (('standalone', 'No controller: make APs / switches '
                     'standalone (works without any controller program)'),
                    ('add', 'Add a controller c0 if there is none'),
                    ('keep', 'Leave controllers and fail modes as they are'))

    def infra(self):
        return [n for n in self.nodes.values() if n['kind'] in ('ap', 'switch')]

    def wired_components(self, members):
        """Groups of node ids joined by cables (only through members)."""
        ids = set(n['id'] for n in members)
        parent = dict((i, i) for i in ids)

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for l in self.links.values():
            if l['kind'] == 'wired' and l['a'] in ids and l['b'] in ids:
                parent[find(l['a'])] = find(l['b'])
        comps = {}
        for i in ids:
            comps.setdefault(find(i), set()).add(i)
        return list(comps.values()), find

    def _new_link(self, a, b, kind='wired'):
        lid = self.next_id
        self.next_id += 1
        self.links[lid] = {'id': lid, 'kind': kind, 'a': a, 'b': b,
                           'p': default_link_params(kind)}
        return lid

    def auto_configure(self, opts, ctrl='standalone'):
        """Fix the usual problems. Returns the list of changes (text)."""
        done = []
        nodes = sorted(self.nodes.values(), key=lambda n: n['id'])
        aps = [n for n in nodes if n['kind'] == 'ap']
        if opts.get('ips'):
            seen = set()
            for n in nodes:
                if n['kind'] not in ('sta', 'car', 'host'):
                    continue
                ip = str(n['p'].get('ip') or '').strip()
                try:
                    addr = str(ipaddress.ip_interface(ip).ip) if ip else ''
                except ValueError:
                    addr = ''
                if addr and addr not in seen:
                    seen.add(addr)
                    continue
                n['p']['ip'] = ''
                new = self.next_ip()
                n['p']['ip'] = new
                seen.add(new.split('/')[0])
                done.append('%s: IP %s -> %s' % (n['name'], ip or '(none)',
                                                  new))
        if opts.get('channels') and aps:
            by_band = {}
            for a in aps:
                by_band.setdefault(a['p'].get('band') or '2.4', []).append(a)
            for band, lst in by_band.items():
                plan = self.CH_PLAN.get(band, self.CH_PLAN['2.4'])

                def near(a, b):
                    return math.dist(a['xyz'], b['xyz']) < \
                        self.rng(a) + self.rng(b)
                order = sorted(lst, key=lambda a: -sum(near(a, b) for b in lst
                                                       if b is not a))
                got = {}
                for a in order:
                    used = [got[b['id']] for b in lst
                            if b['id'] in got and b is not a and near(a, b)]
                    free = [c for c in plan if c not in used]
                    cur = str(a['p'].get('channel'))
                    ch = cur if cur in free else (free[0] if free else min(
                        plan, key=used.count))
                    got[a['id']] = ch
                    if ch != cur:
                        a['p']['channel'] = ch
                        done.append('%s: channel %s -> %s' % (a['name'], cur,
                                                             ch))
        if opts.get('ssid') and len(aps) > 1:
            names = [a['p'].get('ssid') or '' for a in aps]
            common = max(set(names), key=names.count) if names else 'lab'
            if names.count(common) == 1:
                common = 'mininet-wifi'
            for a in aps:
                if a['p'].get('ssid') != common:
                    done.append('%s: SSID %s -> %s' % (
                        a['name'], a['p'].get('ssid'), common))
                    a['p']['ssid'] = common
        ctrls = [n for n in nodes if n['kind'] == 'ctrl']
        infra = self.infra()
        if ctrl == 'add' and infra and not ctrls:
            lo_x, lo_y, hi_x, hi_y = self.world_box()
            nid = self.next_id
            self.next_id += 1
            name = self.unique_name('ctrl')
            spot = [round((lo_x + hi_x) / 2, 2), round(hi_y + 10, 2), 0.0]
            self.nodes[nid] = {'id': nid, 'kind': 'ctrl', 'name': name,
                               'xyz': spot,
                               'p': default_params('ctrl', name, '')}
            done.append('added controller %s' % name)
            for n in infra:
                if n['p'].get('failMode') == 'standalone':
                    n['p']['failMode'] = ''
                    done.append('%s: fail mode -> secure (uses %s)' % (
                        n['name'], name))
        elif ctrl == 'standalone' and not ctrls:
            for n in infra:
                if n['p'].get('failMode') != 'standalone':
                    n['p']['failMode'] = 'standalone'
                    done.append('%s: fail mode -> standalone' % n['name'])
        if opts.get('backbone') and len(infra) > 1:
            comps, find = self.wired_components(infra)
            if len(comps) > 1:
                pairs = sorted((math.dist(a['xyz'], b['xyz']), a['id'], b['id'])
                               for i, a in enumerate(infra)
                               for b in infra[i + 1:])
                parent = {}

                def root(c):
                    c = find(c)
                    while parent.get(c, c) != c:
                        c = parent[c]
                    return c
                for d, a, b in pairs:
                    ra, rb = root(a), root(b)
                    if ra != rb:
                        parent[ra] = rb
                        self._new_link(a, b)
                        done.append('cable %s - %s (%.0f m)' % (
                            self.nodes[a]['name'], self.nodes[b]['name'], d))
        if opts.get('hosts'):
            infra = self.infra()
            for h in [n for n in nodes if n['kind'] == 'host']:
                wired = any(l['kind'] == 'wired' and h['id'] in (l['a'], l['b'])
                            for l in self.links.values())
                if wired or not infra:
                    continue
                t = min(infra, key=lambda n: math.dist(n['xyz'], h['xyz']))
                self._new_link(h['id'], t['id'])
                done.append('cable %s - %s' % (h['name'], t['name']))
        if opts.get('coverage') and aps:
            for n in nodes:
                if n['kind'] not in ('sta', 'car'):
                    continue
                if any(math.dist(n['xyz'], a['xyz']) <= self.rng(a)
                       for a in aps):
                    continue
                a = min(aps, key=lambda a: math.dist(n['xyz'], a['xyz']))
                need = round(math.dist(n['xyz'], a['xyz']) * 1.1 + 1, 1)
                if need <= 150:
                    done.append('%s: range %s -> %s m (covers %s)' % (
                        a['name'], fmt_num(self.rng(a)), fmt_num(need),
                        n['name']))
                    a['p']['range'] = need
        return done

    def auto_configure_dialog(self):
        tk = self.tk
        top = tk.Toplevel(self.root)
        top.title('Auto-configure')
        top.configure(bg=C['bg'])
        top.transient(self.root)
        top.resizable(False, False)
        tk.Label(top, text='Auto-configure the network', bg=C['bg'],
                 fg=C['text'], font=('TkDefaultFont', 13, 'bold')).pack(
            anchor='w', padx=16, pady=(14, 2))
        tk.Label(top, text='Everything can be undone with Ctrl+Z.',
                 bg=C['bg'], fg=C['muted']).pack(anchor='w', padx=16)
        vs = {}
        box = tk.Frame(top, bg=C['bg'])
        box.pack(fill='x', padx=12, pady=8)
        for key, text, dflt in self.AUTOCONF:
            v = vs[key] = tk.BooleanVar(
                value=self.props.get('autoconf', key, dflt))
            tk.Checkbutton(box, text=text, variable=v, bg=C['bg'],
                           fg=C['text'], selectcolor=C['btn'],
                           activebackground=C['bg'], anchor='w',
                           activeforeground=C['text'], highlightthickness=0,
                           wraplength=520, justify='left').pack(fill='x',
                                                                pady=1)
        tk.Label(top, text='Controller', bg=C['bg'], fg=C['text'],
                 font=('TkDefaultFont', 10, 'bold')).pack(anchor='w', padx=16)
        cv = tk.StringVar(value=self.props.get('autoconf', 'controller',
                                               'standalone'))
        for key, text in self.CTRL_CHOICES:
            tk.Radiobutton(top, text=text, value=key, variable=cv,
                           bg=C['bg'], fg=C['text'], selectcolor=C['btn'],
                           activebackground=C['bg'], anchor='w',
                           activeforeground=C['text'], highlightthickness=0,
                           wraplength=520, justify='left').pack(
                fill='x', padx=12)

        def ok(e=None):
            opts = dict((k, v.get()) for k, v in vs.items())
            for k, v in opts.items():
                self.props.set('autoconf', k, v)
            self.props.set('autoconf', 'controller', cv.get())
            self.props.save()
            top.destroy()
            self.run_auto_configure(opts, cv.get())
        bar = tk.Frame(top, bg=C['bg'])
        bar.pack(fill='x', padx=12, pady=12)
        tk.Button(bar, text='Apply', command=ok, relief='flat', bg=C['ap'],
                  fg='white', padx=16, activebackground=C['ap_ring']).pack(
            side='right')
        tk.Button(bar, text='Cancel', command=top.destroy, relief='flat',
                  bg=C['btn'], fg=C['text'], padx=10).pack(side='right',
                                                          padx=6)
        top.bind('<Return>', ok)
        top.bind('<Escape>', lambda e: top.destroy())

    def run_auto_configure(self, opts, ctrl='standalone', quiet=False):
        if not self.nodes:
            return self.say('!  Nothing to configure: add devices first '
                            '(or Network > Random topology).')
        self.push_undo()
        done = self.auto_configure(opts, ctrl)
        if not done:
            self.undo_stack.pop()
            return self.say('Auto-configure: everything was already fine.')
        self.changed()
        self.say('Auto-configure: %d change%s (Ctrl+Z to undo).' % (
            len(done), '' if len(done) == 1 else 's'))
        if not quiet:
            self.report('Auto-configure: %d change%s' % (
                len(done), '' if len(done) == 1 else 's'),
                [('ok', t, None) for t in done])

    # ---------------------------------------------------------- check ----
    def check_network(self):
        """Things that would stop the simulation from working."""
        issues = []                      # (level, text, node id or None)
        nodes = sorted(self.nodes.values(), key=lambda n: n['id'])
        aps = [n for n in nodes if n['kind'] == 'ap']
        ctrls = [n for n in nodes if n['kind'] == 'ctrl']
        if not nodes:
            return self.report('Check network', [
                ('info', 'The network is empty. Insert devices, or use '
                 'Network > Random topology.', None)])
        assoc = self.associations()
        served = set()
        for lst in assoc.values():
            served.update(i for i, _ in lst)
        peers = set()
        for l in self.links.values():
            if l['kind'] in ('adhoc', 'mesh'):
                peers.update((l['a'], l['b']))
        for n in nodes:
            if n['kind'] in ('sta', 'car') and n['id'] not in served and \
                    n['id'] not in peers:
                why = 'no AP in range' if not aps else (
                    'outside every AP range (or walls make the signal too '
                    'weak)')
                issues.append(('bad', '%s will not connect: %s.' % (
                    n['name'], why), n['id']))
        for l in self.links.values():
            if l['kind'] == 'wifi':
                s, a = self.nodes[l['a']], self.nodes[l['b']]
                if math.dist(s['xyz'], a['xyz']) > self.rng(a):
                    issues.append(('warn', '%s has a Wi-Fi link to %s but is '
                                   'out of its range (%.0f m > %s m).' % (
                                       s['name'], a['name'],
                                       math.dist(s['xyz'], a['xyz']),
                                       fmt_num(self.rng(a))), s['id']))
        infra = self.infra()
        for n in infra:
            fm = n['p'].get('failMode') or ''
            if not ctrls and fm == 'secure':
                issues.append(('bad', '%s: fail mode "secure" and no '
                               'controller: it will drop every packet.'
                               % n['name'], n['id']))
        if ctrls:
            for c in ctrls:
                if (c['p'].get('cls') or 'Controller') == 'Controller':
                    issues.append(('info', '%s uses the reference controller '
                                   '(program "controller"). If it is not '
                                   'installed, choose OVSController or make '
                                   'the APs standalone.' % c['name'], c['id']))
        if len(infra) > 1:
            comps, _ = self.wired_components(infra)
            if len(comps) > 1:
                names = [', '.join(sorted(self.nodes[i]['name'] for i in c))
                         for c in comps]
                issues.append(('bad', 'APs / switches are not connected to '
                               'each other: %s. Devices on different groups '
                               'cannot reach each other (add cables, or '
                               'Auto-configure).' % ' | '.join(
                                   '[%s]' % n for n in names), None))
            edges = sum(1 for l in self.links.values() if l['kind'] == 'wired'
                        and l['a'] in self.nodes and l['b'] in self.nodes and
                        self.nodes[l['a']]['kind'] in ('ap', 'switch') and
                        self.nodes[l['b']]['kind'] in ('ap', 'switch'))
            if edges >= len(infra) - len(comps) + 1:
                issues.append(('warn', 'The cables between APs / switches '
                               'form a loop: without STP broadcasts circle '
                               'forever. Remove a cable or add stp=True '
                               '(Inspector > extra).', None))
        if len(aps) > 1:
            ssids = set(a['p'].get('ssid') or '' for a in aps)
            if len(ssids) > 1:
                issues.append(('info', 'The APs have different SSIDs: '
                               'stations will not roam between them '
                               '(Auto-configure can give them one SSID).',
                               None))
        for i, a in enumerate(aps):
            for b in aps[i + 1:]:
                if (a['p'].get('band') or '2.4') != (b['p'].get('band') or
                                                     '2.4'):
                    continue
                if math.dist(a['xyz'], b['xyz']) >= self.rng(a) + self.rng(b):
                    continue
                try:
                    ca, cb = int(a['p'].get('channel')), int(
                        b['p'].get('channel'))
                except (TypeError, ValueError):
                    continue
                band = a['p'].get('band') or '2.4'
                gap = 5 if band == '2.4' else 1
                if abs(ca - cb) < gap:
                    crowd = sum(1 for o in aps if o is not a and (
                        o['p'].get('band') or '2.4') == band and math.dist(
                        a['xyz'], o['xyz']) < self.rng(a) + self.rng(o))
                    if crowd >= len(self.CH_PLAN.get(band, '123')):
                        issues.append(('info', '%s and %s share channel %d: '
                                       'too many APs overlap for the %d '
                                       'free channels (smaller ranges or '
                                       '5 GHz would avoid it).' % (
                                           a['name'], b['name'], ca,
                                           len(self.CH_PLAN.get(band, '123'))),
                                       a['id']))
                    else:
                        issues.append(('warn', '%s (ch %d) and %s (ch %d) '
                                       'overlap and interfere.' % (
                                           a['name'], ca, b['name'], cb),
                                       a['id']))
        try:
            nd = doc_to_normalized(self.to_doc())
        except Exception as e:           # a broken record: say which
            nd = None
            issues.append(('bad', 'Network settings cannot be read: %s' % e,
                           None))
        dhcp_names = dhcp_station_names(nd) if nd else set()
        seen = {}
        for n in nodes:
            ip = str(n['p'].get('ip') or '').strip()
            if n['kind'] not in ('sta', 'car', 'host'):
                continue
            if not ip and n['name'] in dhcp_names:
                continue                 # gets its address from DHCP
            if not ip:
                issues.append(('warn', '%s has no IP address.' % n['name'],
                               n['id']))
                continue
            try:
                addr = str(ipaddress.ip_interface(ip).ip)
            except ValueError:
                issues.append(('bad', '%s: "%s" is not a valid IP.' % (
                    n['name'], ip), n['id']))
                continue
            if addr in seen:
                issues.append(('bad', '%s and %s have the same IP %s.' % (
                    seen[addr], n['name'], addr), n['id']))
            seen.setdefault(addr, n['name'])
        for h in nodes:
            if h['kind'] == 'host' and not any(
                    l['kind'] == 'wired' and h['id'] in (l['a'], l['b'])
                    for l in self.links.values()):
                issues.append(('warn', '%s has no cable: it cannot reach '
                               'anything.' % h['name'], h['id']))
        if nd is not None:               # settings, SSIDs, credentials
            ids = dict((n['name'], n['id']) for n in nodes)
            for text in schema_problems(nd):
                issues.append(('bad', text, None))
            for level, text, name in ap_problems(nd) + port_problems(nd) + \
                    station_problems(nd):
                issues.append((level, text, ids.get(name)))
        if not issues:
            issues.append(('ok', 'No problems found. The network should '
                           'work as drawn.', None))
        bad = sum(1 for i in issues if i[0] == 'bad')
        self.report('Check network: %d problem%s, %d warning%s' % (
            bad, '' if bad == 1 else 's',
            sum(1 for i in issues if i[0] == 'warn'),
            '' if sum(1 for i in issues if i[0] == 'warn') == 1 else 's'),
            issues, fix=bad > 0 or any(i[0] == 'warn' for i in issues))
        return issues

    def report(self, title, items, fix=False):
        """Results window: one line per item, 'show' selects the device."""
        tk = self.tk
        top = tk.Toplevel(self.root)
        top.title(title)
        top.configure(bg=C['bg'])
        top.transient(self.root)
        top.geometry('640x420')
        tk.Label(top, text=title, bg=C['bg'], fg=C['text'],
                 font=('TkDefaultFont', 12, 'bold')).pack(anchor='w', padx=14,
                                                         pady=(12, 4))
        bar = tk.Frame(top, bg=C['bg'])
        bar.pack(side='bottom', fill='x', padx=10, pady=10)
        tk.Button(bar, text='Close', command=top.destroy, relief='flat',
                  bg=C['btn'], fg=C['text'], padx=12).pack(side='right')
        if fix:
            tk.Button(bar, text='Auto-configure...', relief='flat',
                      bg=C['ap'], fg='white', padx=12,
                      command=lambda: (top.destroy(),
                                       self.auto_configure_dialog())).pack(
                side='right', padx=6)
            tk.Button(bar, text='Check again', relief='flat', bg=C['btn'],
                      fg=C['text'], padx=10,
                      command=lambda: (top.destroy(), self.check_network())
                      ).pack(side='left')
        txt = tk.Text(top, bg=C['bg'], fg=C['text'], relief='flat',
                      wrap='word', padx=12, highlightthickness=0,
                      font=('TkDefaultFont', 10), spacing1=3, spacing3=3,
                      cursor='arrow')
        txt.pack(fill='both', expand=True)
        cols = {'bad': C['warn'], 'warn': '#d08a17', 'info': C['ap'],
                'ok': C['rf']}
        marks = {'bad': 'PROBLEM', 'warn': 'WARNING', 'info': 'NOTE',
                 'ok': 'OK'}
        for lvl, col in cols.items():
            txt.tag_configure(lvl, foreground=col,
                              font=('TkDefaultFont', 9, 'bold'))
        txt.tag_configure('body', lmargin1=4, lmargin2=80)
        txt.tag_configure('link', foreground=C['ap'], underline=True)
        for i, (lvl, text, nid) in enumerate(items):
            txt.insert('end', '%-9s' % marks[lvl], lvl)
            txt.insert('end', text, 'body')
            if nid is not None and nid in self.nodes:
                tag = 'go%d' % i
                txt.insert('end', '   show', ('link', tag))
                txt.tag_bind(tag, '<Button-1>', lambda e, n=nid: (
                    self.select(('node', n)), self.center_on(n)))
                txt.tag_bind(tag, '<Enter>', lambda e: txt.config(
                    cursor='hand2'))
                txt.tag_bind(tag, '<Leave>', lambda e: txt.config(
                    cursor='arrow'))
            txt.insert('end', '\n')
        txt.config(state='disabled')
        top.bind('<Escape>', lambda e: top.destroy())
        return top

    # --------------------------------------------------------- random ----
    RANDOM_FIELDS = (('aps', 'Access points', 3, 1, 30),
                     ('stas', 'Stations', 8, 0, 80),
                     ('cars', 'Cars', 0, 0, 30),
                     ('hosts', 'Hosts (wired)', 1, 0, 20),
                     ('width', 'Area width (m)', 0, 0, 2000),
                     ('depth', 'Area depth (m)', 0, 0, 2000))

    def random_dialog(self):
        tk = self.tk
        top = tk.Toplevel(self.root)
        top.title('Random topology')
        top.configure(bg=C['bg'])
        top.transient(self.root)
        top.resizable(False, False)
        tk.Label(top, text='Generate a random topology', bg=C['bg'],
                 fg=C['text'], font=('TkDefaultFont', 13, 'bold')).grid(
            row=0, column=0, columnspan=2, sticky='w', padx=16, pady=(14, 8))
        vs = {}
        r = 1
        for key, label, dflt, lo, hi in self.RANDOM_FIELDS:
            tk.Label(top, text=label, bg=C['bg'], fg=C['text']).grid(
                row=r, column=0, sticky='w', padx=16, pady=2)
            v = vs[key] = tk.StringVar(value=str(self.props.get(
                'random', key, dflt)))
            sp = tk.Spinbox(top, from_=lo, to=hi, textvariable=v, width=7,
                            relief='flat', bg=C['btn'], fg=C['text'],
                            buttonbackground=C['btn'],
                            insertbackground=C['text'])
            sp.grid(row=r, column=1, sticky='w', padx=8)
            r += 1
        tk.Label(top, text='(area 0 = sized from the number of APs)',
                 bg=C['bg'], fg=C['muted'], font=('TkDefaultFont', 8)).grid(
            row=r, column=0, columnspan=2, sticky='w', padx=16)
        r += 1
        v_walls = tk.BooleanVar(value=self.props.get('random', 'walls', True))
        v_auto = tk.BooleanVar(value=self.props.get('random', 'autoconf',
                                                    True))
        for var, text in ((v_walls, 'Building with rooms (walls of several '
                           'materials)'),
                          (v_auto, 'Auto-configure afterwards (channels, '
                           'cables, IPs, controller)')):
            tk.Checkbutton(top, text=text, variable=var, bg=C['bg'],
                           fg=C['text'], selectcolor=C['btn'],
                           activebackground=C['bg'],
                           activeforeground=C['text'],
                           highlightthickness=0).grid(
                row=r, column=0, columnspan=2, sticky='w', padx=12)
            r += 1
        tk.Label(top, text='Seed (blank = new every time)', bg=C['bg'],
                 fg=C['text']).grid(row=r, column=0, sticky='w', padx=16,
                                    pady=(6, 0))
        v_seed = tk.StringVar(value='')
        tk.Entry(top, textvariable=v_seed, width=9, relief='flat',
                 bg=C['btn'], fg=C['text'], insertbackground=C['text']).grid(
            row=r, column=1, sticky='w', padx=8, pady=(6, 0))
        r += 1

        def ok(e=None):
            try:
                vals = dict((k, max(lo, min(hi, int(float(vs[k].get() or 0)))))
                            for k, _, _, lo, hi in self.RANDOM_FIELDS)
            except ValueError:
                return self.mb.showerror('Random topology',
                                         'Numbers only, please.', parent=top)
            for k, v in vals.items():
                self.props.set('random', k, v)
            self.props.set('random', 'walls', v_walls.get())
            self.props.set('random', 'autoconf', v_auto.get())
            self.props.save()
            top.destroy()
            self.generate_random(vals, walls=v_walls.get(),
                                 autoconf=v_auto.get(),
                                 seed=v_seed.get().strip() or None)
        bar = tk.Frame(top, bg=C['bg'])
        bar.grid(row=r, column=0, columnspan=2, sticky='ew', padx=12,
                 pady=12)
        tk.Button(bar, text='Generate', command=ok, relief='flat',
                  bg=C['ap'], fg='white', padx=16,
                  activebackground=C['ap_ring']).pack(side='right')
        tk.Button(bar, text='Cancel', command=top.destroy, relief='flat',
                  bg=C['btn'], fg=C['text'], padx=10).pack(side='right',
                                                          padx=6)
        top.bind('<Return>', ok)
        top.bind('<Escape>', lambda e: top.destroy())

    def generate_random(self, vals, walls=True, autoconf=True, seed=None,
                        ask=True):
        """A new random network. vals: aps, stas, cars, hosts, width,
        depth (0 = automatic)."""
        import random
        if ask and not self.confirm_discard():
            return
        self.cam_saver.flush()
        rnd = random.Random(seed)
        n_ap = max(1, int(vals.get('aps', 3)))
        cols = max(1, int(round(math.sqrt(n_ap * 1.5))))
        rows = int(math.ceil(n_ap / float(cols)))
        W = float(vals.get('width') or 0) or cols * 45.0
        D = float(vals.get('depth') or 0) or rows * 40.0
        self.from_doc({'net': default_net(), 'nodes': [], 'links': []})
        self.path, self.fmt = None, 'normalized'
        t = 0.25
        if walls:
            def wall(x, y, length, rot, material, thick):
                w = default_wall(material)
                wid = self.next_id
                self.next_id += 1
                w.update(id=wid, name=self.unique_wall_name(), x=round(x, 2),
                         y=round(y, 2), length=round(length, 2),
                         thickness=thick, rotation=rot, height=3.0, z=0.0)
                self.walls[wid] = w
            wall(W / 2, 0, W + t, 0, 'concrete', t)
            wall(W / 2, D, W + t, 0, 'concrete', t)
            wall(0, D / 2, D - t - 0.02, 90, 'concrete', t)
            wall(W, D / 2, D - t - 0.02, 90, 'concrete', t)
            inner = ('brick', 'drywall', 'wood', 'glass')
            for c in range(1, cols):
                x = W * c / cols + rnd.uniform(-0.08, 0.08) * W / cols
                door = rnd.uniform(D * 0.2, D * 0.8)
                lo, hi = t / 2 + 0.03, D - t / 2 - 0.03
                mat = rnd.choice(inner)
                for a, b in ((lo, door - 1.0), (door + 1.0, hi)):
                    if b - a > 0.5:
                        wall(x, (a + b) / 2, b - a, 90, mat, 0.12)
        def free_spot(x0, x1, y0, y1):
            for _ in range(60):
                p = [round(rnd.uniform(x0, x1), 2),
                     round(rnd.uniform(y0, y1), 2), 0.0]
                if not self.point_in_wall(p) and all(
                        math.dist(p, n['xyz']) > 2.0
                        for n in self.nodes.values()):
                    return p
            return [round(rnd.uniform(x0, x1), 2),
                    round(rnd.uniform(y0, y1), 2), 0.0]

        def add(kind, xyz, **params):
            name = self.unique_name(kind)
            nid = self.next_id
            self.next_id += 1
            ip = self.next_ip() if kind in ('sta', 'car', 'host') else ''
            p = default_params(kind, name, ip)
            p.update(params)
            self.nodes[nid] = {'id': nid, 'kind': kind, 'name': name,
                               'xyz': xyz, 'p': p}
            return nid
        cw, ch = W / cols, D / rows
        ap_ids = []
        for i in range(n_ap):
            cx = (i % cols + 0.5) * cw + rnd.uniform(-0.15, 0.15) * cw
            cy = (i // cols + 0.5) * ch + rnd.uniform(-0.15, 0.15) * ch
            p = free_spot(cx - 1, cx + 1, cy - 1, cy + 1)
            rng_ = round(max(math.hypot(cw, ch) * 0.62, 20.0), 1)
            ap_ids.append(add('ap', p, range=rng_))
        m = 2.0
        for _ in range(int(vals.get('stas', 0))):
            add('sta', free_spot(m, W - m, m, D - m))
        for _ in range(int(vals.get('cars', 0))):
            add('car', free_spot(m, W - m, m, D - m))
        for _ in range(int(vals.get('hosts', 0))):
            a = self.nodes[rnd.choice(ap_ids)]
            hid = add('host', free_spot(a['xyz'][0] - 6, a['xyz'][0] + 6,
                                        a['xyz'][1] - 6, a['xyz'][1] + 6))
            self._new_link(hid, a['id'])
        self.dirty = True
        self.msg = 'Random topology: %d APs, %d stations, %d cars, %d hosts%s.' \
            % (n_ap, vals.get('stas', 0), vals.get('cars', 0),
               vals.get('hosts', 0), ', %d walls' % len(self.walls)
               if self.walls else '')
        if autoconf:
            opts = dict((k, self.props.get('autoconf', k, d))
                        for k, _, d in self.AUTOCONF)
            done = self.auto_configure(opts, self.props.get(
                'autoconf', 'controller', 'standalone'))
            self.msg += '  Auto-configured (%d changes).' % len(done)
        self.user_view = False
        self.changed()
        self.update_title()
        self.root.update_idletasks()
        self.fit()
        self.cam_saver.arm()

    # ----------------------------------------------------------- files ----
    def update_title(self):
        name = os.path.basename(self.path) if self.path else 'untitled'
        fmt = ' [%s]' % self.fmt if self.path else ''
        title = 'MiniEdit-WiFi  -  %s%s%s' % (name, fmt,
                                              '  *' if self.dirty else '')
        self.root.title(title)
        if getattr(self, 'titlebar', None):
            self.titlebar.set_title(title)

    def to_doc(self):
        nodes = [{'kind': n['kind'], 'name': n['name'],
                  'xyz': list(n['xyz']), 'p': copy.deepcopy(n['p']),
                  'locked': bool(n.get('locked'))}
                 for _, n in sorted(self.nodes.items())]
        links = [dict({'kind': l['kind'], 'a': self.nodes[l['a']]['name'],
                       'b': self.nodes[l['b']]['name'],
                       'p': copy.deepcopy(l['p'])},
                      **({'route': copy.deepcopy(l['route'])}
                         if l.get('route') else {}))
                 for _, l in sorted(self.links.items())]
        pics = [dict((k, pc[k]) for k in PIC_KEYS)
                for _, pc in sorted(self.pics.items())]
        walls = [dict((k, w[k]) for k in WALL_KEYS)
                 for _, w in sorted(self.walls.items())]
        view = {'last': dict(camera_state(self), by='editor',
                             time=datetime.datetime.now().isoformat(
                                 timespec='seconds'))}
        if self.view_saved:
            view['saved'] = self.view_saved
        return {'net': copy.deepcopy(self.netp), 'nodes': nodes,
                'meta': copy.deepcopy(self.meta),
                'links': links, 'pictures': pics, 'walls': walls,
                'view': view}

    def from_doc(self, doc):
        self.meta = copy.deepcopy(doc.get('meta') or {})
        self.nodes, self.links, self.next_id = {}, {}, 1
        self.netp = default_net()
        self.netp.update(doc.get('net') or {})
        ids = {}
        for n in doc['nodes']:
            nid = self.next_id
            self.next_id += 1
            p = default_params(n['kind'], n['name'], '')
            p.update(n['p'])
            self.nodes[nid] = {'id': nid, 'kind': n['kind'],
                               'name': n['name'], 'xyz': list(n['xyz']),
                               'p': p, 'locked': bool(n.get('locked'))}
            ids[n['name']] = nid
        for l in doc['links']:
            if l['a'] in ids and l['b'] in ids:
                lid = self.next_id
                self.next_id += 1
                p = default_link_params(l['kind'])
                p.update(l['p'])
                self.links[lid] = {'id': lid, 'kind': l['kind'],
                                   'a': ids[l['a']], 'b': ids[l['b']], 'p': p}
                if l.get('route') and l['kind'] == 'wired':
                    set_cable_route(self.links[lid], *cable_route(l))
        self.pics, self._pic_tk = {}, {}
        for pc in doc.get('pictures') or []:
            pid = self.next_id
            self.next_id += 1
            pic = default_pic()
            pic.update(pc)
            pic['id'] = pid
            self.pics[pid] = pic
        self.walls = {}
        for w in doc.get('walls') or []:
            wid = self.next_id
            self.next_id += 1
            ww = default_wall()
            ww.update(w)
            ww['id'] = wid
            self.walls[wid] = ww
        self.sel = None
        self.undo_stack, self.redo_stack, self._undo_key = [], [], None
        view = doc.get('view') or {}
        self.view_saved = view.get('saved')
        self._view_last = view.get('last')

    def confirm_discard(self):
        """True when it's OK to throw away the current network."""
        if not self.dirty:
            return True
        ans = self.mb.askyesnocancel('Unsaved changes',
                                     'Save the current network first?',
                                     parent=self.root)
        if ans is None:
            return False
        return self.save() if ans else True

    def new(self):
        if not self.confirm_discard():
            return
        self.cam_saver.flush()
        self.from_doc({'net': default_net(), 'nodes': [], 'links': []})
        self.path, self.fmt, self.dirty = None, 'normalized', False
        self.msg = 'New network.'
        self.user_view = False
        self.changed()
        self.dirty = False
        self.update_title()
        self.fit()
        self.cam_saver.arm()

    def new_from_template(self, key=None):
        """Start from a ready network (TEMPLATES): office,
        office with VLANs and enterprise Wi-Fi, two floors..."""
        if key is None:
            key = self.ask_template()
            if key is None:
                return
        if not self.confirm_discard():
            return
        nd = template(key)
        if nd is None:
            self.dirty = False
            return self.new()
        doc = normalized_to_doc(nd)
        for pc in doc.get('pictures') or []:     # template images: resources
            if pc.get('path') and not os.path.isabs(pc['path']):
                pc['path'] = os.path.normpath(os.path.join(_RES,
                                                           pc['path']))
        self.cam_saver.flush()
        self.from_doc(doc)
        self.path, self.fmt = None, 'normalized'
        self.user_view = False
        self.changed()
        self.update_title()
        self.fit()
        label = dict((k, l) for k, l, _ in TEMPLATES)[key]
        self.toasts.show('New from template: %s. Save it to keep it.'
                         % label, 'ok', 4000)

    def ask_template(self):
        tk = self.tk
        top = tk.Toplevel(self.root)
        top.title('New from template')
        top.configure(bg=C['surface'])
        top.transient(self.root)
        tk.Label(top, text='Start from a ready network, then change '
                 'anything:', bg=C['surface'], fg=C['text'],
                 font=FONT_BOLD).pack(anchor='w', padx=14,
                                             pady=(12, 6))
        choice = tk.StringVar(value='office')
        for k, label, _ in TEMPLATES:
            tk.Radiobutton(top, text=label, value=k, variable=choice,
                           bg=C['surface'], fg=C['text'],
                           selectcolor=C['surface2'], anchor='w',
                           activebackground=C['surface'],
                           font=FONT).pack(fill='x', padx=14)
        res = []
        bar = tk.Frame(top, bg=C['surface'])
        bar.pack(fill='x', padx=14, pady=12)
        flat_button(tk, bar, 'Create', lambda: (
            res.append(choice.get()), top.destroy()), accent=True).pack(
            side='right')
        flat_button(tk, bar, 'Cancel', top.destroy).pack(
            side='right', padx=6)
        fade_in(top)
        top.grab_set()
        top.wait_window()
        return res[0] if res else None

    def open(self):
        if not self.confirm_discard():
            return
        path = self.fd.askopenfilename(
            parent=self.root, title='Open topology',
            initialdir=default_save_dir(self.path),
            filetypes=[('Topology JSON', '*.json'), ('All files', '*')])
        if path:
            self.open_path(path)

    def open_path(self, path):
        notes, bar = [], None
        try:
            with open(path) as fh:
                old = needs_migration(json.load(fh))
        except Exception:
            old = False
        if old:                          # older file: show the fix-up
            bar = FixupProgress(self.root)
        try:
            doc, fmt = read_doc(path, bar.step if bar else None, notes)
        except CorruptFile as e:
            if bar:
                bar.close()
            self.mb.showerror('Open', '%s is corrupted and cannot be fixed '
                              'automatically:\n\n%s' % (path, e),
                              parent=self.root)
            return
        except Exception as e:
            if bar:
                bar.close()
            self.mb.showerror('Open', 'Could not read %s\n\n%s' % (path, e),
                              parent=self.root)
            return
        if bar:
            bar.close()
        self.cam_saver.flush()                  # old file keeps its camera
        self.from_doc(doc)
        self.path, self.fmt = path, fmt
        self.add_recent(path)
        self.msg = 'Opened %s (%s).' % (os.path.basename(path), fmt)
        self.user_view = False
        self.changed()
        self.dirty = bool(notes)            # fixed up: save to keep it
        if notes:
            self.msg = ('Updated from an older version (%s). Save to keep '
                        'the update.' % '; '.join(notes))
        self.update_title()
        self.root.update_idletasks()
        cam = self._view_last or self.view_saved
        if cam and apply_camera(self, cam):
            self.msg += '  Camera restored where you left it.'
            self.redraw()
        else:
            self.fit()
        self.cam_saver.arm()

    def save(self):
        if not self.path:
            return self.save_as()
        return self.write(self.path, self.fmt)

    def save_as(self):
        fmt = self.ask_format()
        if not fmt:
            return False
        base = os.path.splitext(os.path.basename(self.path or 'topology'))[0]
        path = self.fd.asksaveasfilename(
            parent=self.root, title='Save topology (%s)' % fmt,
            initialdir=default_save_dir(self.path),
            defaultextension='.json', initialfile=base + '.json',
            filetypes=[('Topology JSON', '*.json'), ('All files', '*')])
        if not path:
            return False
        if self.write(path, fmt):
            self.path, self.fmt = path, fmt
            self.update_title()
            return True
        return False

    def export_py(self):
        base = os.path.splitext(os.path.basename(self.path or 'topology'))[0]
        path = self.fd.asksaveasfilename(
            parent=self.root, title='Export Mininet-WiFi script',
            initialdir=default_save_dir(self.path),
            defaultextension='.py', initialfile=base + '.py',
            filetypes=[('Python script', '*.py'), ('All files', '*')])
        if path:
            try:
                write_doc(self.to_doc(), path, 'script')
            except Exception as e:
                self.mb.showerror('Export', str(e), parent=self.root)
                return
            self.msg = ('Exported %s  -  run it with: sudo -E python3 %s'
                        % (path, os.path.basename(path)))
            self.redraw()

    def write(self, path, fmt):
        try:
            write_doc(self.to_doc(), path, fmt)
        except Exception as e:
            self.mb.showerror('Save', 'Could not save %s\n\n%s' % (path, e),
                              parent=self.root)
            return False
        self.dirty = False
        self.msg = 'Saved %s (%s).' % (path, fmt)
        self.add_recent(path)
        self.update_title()
        self.redraw()
        self.toasts.show('Saved %s' % os.path.basename(path), 'ok')
        self.guide.refresh()
        return True

    # ------------------------------------------- recent files / start ----
    def recent_files(self):
        """Recent files that still exist: a deleted or moved file is
        dropped from the list (Start page, File > Recent) at once."""
        out, gone = [], False
        for k, v in sorted(self.props.items('recent'),
                           key=lambda kv: int(kv[0][4:] or 0)
                           if kv[0].startswith('file') else 99):
            if not v or v in out:
                continue
            if not os.path.isfile(v):
                gone = True
                continue
            out.append(v)
        if gone:
            self.props.clear('recent')
            for i, f in enumerate(out):
                self.props.set('recent', 'file%d' % i, f)
            try:
                self.props.save()
            except Exception:
                pass
        return out

    def add_recent(self, path):
        path = os.path.abspath(path)
        if path.startswith(os.path.join(APP_DIR, 'profile')):
            return                               # not the recovery copy
        files = [path] + [f for f in self.recent_files() if f != path]
        self.props.clear('recent')
        for i, f in enumerate(files[:15]):
            self.props.set('recent', 'file%d' % i, f)
        self.props.save()

    def forget_recent(self, path):
        files = [f for f in self.recent_files() if f != path]
        self.props.clear('recent')
        for i, f in enumerate(files):
            self.props.set('recent', 'file%d' % i, f)
        self.props.save()

    def recovery_path(self):
        return os.path.join(APP_DIR, 'profile', 'autosave', 'untitled.json')

    def show_start(self):
        StartPage(self)

    def open_recent(self, path):
        if not os.path.isfile(path):
            self.mb.showerror('Open', '%s no longer exists.' % path,
                              parent=self.root)
            self.forget_recent(path)
            return False
        if not self.confirm_discard():
            return False
        self.open_path(path)
        return True

    def autosave_tick(self):
        try:
            if self.v_autosave.get() and self.dirty:
                if self.path and self.fmt in ('normalized', 'custom'):
                    if self.write(self.path, self.fmt):
                        self.msg = 'Auto-saved %s at %s.' % (
                            os.path.basename(self.path),
                            time.strftime('%H:%M'))
                else:                            # never saved: recovery copy
                    rp = self.recovery_path()
                    makedirs_owned(os.path.dirname(rp))
                    write_doc(self.to_doc(), rp, 'normalized')
                    self.msg = ('Auto-saved a recovery copy at %s (File > '
                                'Start page to reopen it).' %
                                time.strftime('%H:%M'))
                self.redraw()
        except Exception as e:
            self.msg = '!  Auto-save failed: %s' % e
        self.root.after(int(self.autosave_min * 60000), self.autosave_tick)

    # ----------------------------------------------------- camera view ----
    def ask_format(self):
        tk = self.tk
        top = tk.Toplevel(self.root)
        top.title('Save format')
        top.configure(bg=C['bg'])
        top.transient(self.root)
        top.resizable(False, False)
        var = tk.StringVar(value=self.fmt if self.fmt in ('normalized',
                                                          'custom')
                           else 'normalized')
        res = {'v': None}
        tk.Label(top, text='Which file format?', bg=C['bg'], fg=C['text'],
                 font=('TkDefaultFont', 12, 'bold')).pack(anchor='w',
                                                         padx=16, pady=(14, 4))
        for val, title, desc in (
                ('normalized', 'Normalized',
                 'Parameters are exactly the Mininet-WiFi keyword arguments\n'
                 '(net.addStation(name, **params) ...). Ready to run\n'
                 'from the launcher (Topology > Change..., Simulate).'),
                ('custom', 'Custom',
                 'Grouped by topic (radio, addressing, security, openflow...),\n'
                 'typed values, every field present (null when unset).\n'
                 'For your own interpreter. The launcher runs it too.')):
            f = tk.Frame(top, bg=C['bg'])
            f.pack(fill='x', padx=16, pady=4)
            tk.Radiobutton(f, text=title, variable=var, value=val, bg=C['bg'],
                           activebackground=C['bg'], highlightthickness=0,
                           font=('TkDefaultFont', 10, 'bold')).pack(anchor='w')
            tk.Label(f, text=desc, bg=C['bg'], fg=C['muted'], justify='left',
                     font=('TkDefaultFont', 9)).pack(anchor='w', padx=(24, 0))
        bf = tk.Frame(top, bg=C['bar'], padx=8, pady=8)
        bf.pack(fill='x', pady=(10, 0))

        def ok(*a):
            res['v'] = var.get()
            top.destroy()
        tk.Button(bf, text='Save', command=ok, relief='flat', bg=C['ap'],
                  fg='white', padx=14).pack(side='right', padx=4)
        tk.Button(bf, text='Cancel', command=top.destroy, relief='flat',
                  bg=C['btn'], padx=10).pack(side='right', padx=4)
        top.bind('<Return>', ok)
        top.bind('<Escape>', lambda e: top.destroy())
        try:
            top.wait_visibility()
            top.grab_set()
        except Exception:
            pass
        self.root.wait_window(top)
        return res['v']

    def save_window_props(self):
        try:
            geo = saved_geometry(self.root)
            if geo:
                self.props.set('window', 'geometry', geo)
            self.props.set('window', 'ribbon_tab', self.ribbon.current)
            self.props.set('window', 'ribbon_collapsed',
                           self.ribbon.collapsed)
            self.props.set('ui', 'wall_ask', self.wall_ask)
            self.props.save()
        except Exception:
            pass

    def on_close(self):
        self.cam_saver.flush()
        self.save_window_props()
        if not self.dirty and self.path:
            self.root.destroy()
            return
        if not self.nodes and not self.path:
            self.root.destroy()
            return
        if self.confirm_discard():
            self.root.destroy()

    def run(self):
        self.root.mainloop()


class SpawnDialog(object):
    """Choose the configuration of a new device: default or a preset."""

    def __init__(self, ed, kind, names):
        tk = ed.tk
        self.result, self.remember = None, False
        top = self.top = tk.Toplevel(ed.root)
        top.title('New %s' % KIND_LABEL[kind])
        top.configure(bg=C['bg'])
        top.transient(ed.root)
        top.resizable(False, False)
        head = tk.Frame(top, bg=C['bar'], padx=12, pady=8)
        head.pack(fill='x')
        ic = tk.Canvas(head, width=34, height=30, bg=C['bar'],
                       highlightthickness=0)
        draw_icon(ic, kind, *icon_center(kind, 34, 30), ow=C['outline'])
        ic.pack(side='left')
        tk.Label(head, text='Configuration of the new %s' % KIND_LABEL[kind],
                 bg=C['bar'], fg=C['text'], font=('TkDefaultFont', 11, 'bold')
                 ).pack(side='left', padx=8)
        body = tk.Frame(top, bg=C['bg'], padx=14, pady=10)
        body.pack(fill='both')
        self.lb = tk.Listbox(body, height=min(10, len(names) + 1), width=52,
                             bg=C['btn'], fg=C['text'], relief='flat',
                             selectbackground=C['ap'],
                             selectforeground='white', highlightthickness=1,
                             highlightbackground=C['grid_major'],
                             activestyle='none', exportselection=False)
        self.items = [''] + names
        self.lb.insert('end', 'Default configuration')
        for nm in names:
            try:
                p = load_preset(kind, nm)
                bits = ['%s=%s' % (k, fmt_num(p[k]) if isinstance(
                    p[k], (int, float)) else p[k]) for k in
                    ('ssid', 'mode', 'channel', 'range', 'txpower')
                    if p.get(k) not in (None, '')]
            except Exception:
                bits = ['unreadable']
            self.lb.insert('end', '%s    (%s)' % (nm, ', '.join(bits)))
        self.lb.selection_set(0)
        self.lb.pack(fill='both')
        self.lb.bind('<Double-Button-1>', lambda e: self.ok())
        self.v_rem = tk.BooleanVar(value=False)
        tk.Checkbutton(body, text='Use this choice for the next %ss '
                       '(until restart)' % KIND_LABEL[kind],
                       variable=self.v_rem, bg=C['bg'], fg=C['text'],
                       selectcolor=C['btn'], activebackground=C['bg'],
                       highlightthickness=0).pack(anchor='w', pady=(8, 0))
        tk.Label(body, text='Untick Insert > Ask on spawn to stop this '
                 'window.', bg=C['bg'], fg=C['muted'],
                 font=('TkDefaultFont', 8)).pack(anchor='w')
        bf = tk.Frame(top, bg=C['bar'], padx=8, pady=8)
        bf.pack(fill='x')
        tk.Button(bf, text='Place', relief='flat', bg=C['ap'], fg='white',
                  padx=14, command=self.ok).pack(side='right', padx=4)
        tk.Button(bf, text='Cancel', relief='flat', bg=C['btn'],
                  fg=C['text'], padx=10, command=top.destroy).pack(
            side='right', padx=4)
        top.bind('<Return>', lambda e: self.ok())
        top.bind('<Escape>', lambda e: top.destroy())
        try:
            top.wait_visibility()
            top.grab_set()
        except Exception:
            pass
        self.lb.focus_set()
        ed.root.wait_window(top)

    def ok(self):
        sel = self.lb.curselection()
        self.result = self.items[sel[0] if sel else 0]
        self.remember = self.v_rem.get()
        self.top.destroy()


class PresetManager(object):
    """List / delete / apply the saved device configurations."""

    def __init__(self, ed):
        tk = ed.tk
        self.ed = ed
        top = self.top = tk.Toplevel(ed.root)
        top.title('Device presets')
        top.configure(bg=C['bg'])
        top.geometry('560x420')
        tk.Label(top, text='Saved configurations  (%s)' % os.path.join(
            APP_DIR, 'data', 'presets'), bg=C['bar'], fg=C['text'],
            anchor='w', padx=10, pady=6).pack(fill='x')
        self.lb = tk.Listbox(top, bg=C['btn'], fg=C['text'], relief='flat',
                             selectbackground=C['ap'], selectforeground='white',
                             highlightthickness=0, activestyle='none',
                             font=('TkFixedFont', 9))
        self.lb.pack(fill='both', expand=True, padx=10, pady=6)
        bf = tk.Frame(top, bg=C['bar'], padx=6, pady=6)
        bf.pack(fill='x')
        for text, cmd in (('Apply to selected device', self.apply_sel),
                          ('Apply to all of its type', self.apply_all),
                          ('Delete', self.delete)):
            tk.Button(bf, text=text, relief='flat', bg=C['btn'],
                      fg=C['text'], padx=8, command=cmd).pack(side='left',
                                                              padx=3)
        tk.Button(bf, text='Close', relief='flat', bg=C['ap'], fg='white',
                  padx=10, command=top.destroy).pack(side='right', padx=3)
        self.fill()

    def fill(self):
        self.items = []
        self.lb.delete(0, 'end')
        for kind in KINDS:
            for nm in list_presets(kind):
                self.items.append((kind, nm))
                self.lb.insert('end', '%-13s %s' % (KIND_LABEL[kind], nm))
        if not self.items:
            self.lb.insert('end', 'No presets yet. Select a device, then '
                           'Inspector > Save config as preset.')

    def current(self):
        sel = self.lb.curselection()
        if not sel or sel[0] >= len(self.items):
            return None
        return self.items[sel[0]]

    def apply_sel(self):
        it, n = self.current(), self.ed.sel_node()
        if it and n is not None and n['kind'] == it[0]:
            self.ed.apply_preset(it[0], it[1], [n])
        elif it:
            self.ed.mb.showinfo('Presets', 'Select a %s on the canvas first.'
                                % KIND_LABEL[it[0]], parent=self.top)

    def apply_all(self):
        it = self.current()
        if it:
            self.ed.apply_preset(it[0], it[1], [
                n for n in self.ed.nodes.values() if n['kind'] == it[0]])

    def delete(self):
        it = self.current()
        if it and self.ed.mb.askyesno('Presets', 'Delete preset %s?' % it[1],
                                      parent=self.top):
            delete_preset(*it)
            self.fill()


class StartPage(object):
    """Word-like start screen: blank network, open, recent files and the
    auto-saved recovery copy."""

    def __init__(self, ed):
        tk = ed.tk
        self.ed = ed
        top = self.top = tk.Toplevel(ed.root)
        top.title('Start - MiniEdit-WiFi')
        top.configure(bg=C['bg'])
        top.transient(ed.root)
        ed.root.update_idletasks()
        x = ed.root.winfo_rootx() + max((ed.root.winfo_width() - 780) // 2, 0)
        y = ed.root.winfo_rooty() + 60
        top.geometry('780x520+%d+%d' % (x, y))
        top.bind('<Escape>', lambda e: top.destroy())
        left = tk.Frame(top, bg=C['bar'], padx=18, pady=18, width=220)
        left.pack(side='left', fill='y')
        left.pack_propagate(False)
        logo = tk.Canvas(left, width=60, height=48, bg=C['bar'],
                         highlightthickness=0)
        logo.pack(anchor='w')
        draw_icon(logo, 'ap', 22, 30, ow=C['outline'], s=1.4)
        draw_icon(logo, 'sta', 48, 34, ow=C['outline'], s=0.9)
        tk.Label(left, text='MiniEdit-WiFi', bg=C['bar'], fg=C['text'],
                 font=('TkDefaultFont', 14, 'bold')).pack(anchor='w',
                                                         pady=(6, 0))
        tk.Label(left, text='topology editor', bg=C['bar'], fg=C['muted']
                 ).pack(anchor='w')
        tk.Label(left, text='version %s' % APP_VERSION, bg=C['bar'],
                 fg=C['muted'], font=('TkDefaultFont', 7)).pack(
            anchor='w', pady=(0, 18))
        def template(key):
            top.destroy()
            ed.dirty = False                     # nothing to lose yet
            ed.new_from_template(key)
        for text, cmd, acc in (('Blank network', top.destroy, True),
                               ('Open...', self.open_other, False)):
            flat_button(tk, left, text, cmd, accent=acc).pack(
                fill='x', pady=3)
        tk.Label(left, text='OR START FROM A TEMPLATE', bg=C['bar'],
                 fg=C['muted'], font=(FONT[0], 7, 'bold')).pack(
            anchor='w', pady=(12, 2))
        for key, label, fn in TEMPLATES:
            if fn is None:
                continue
            b = flat_button(tk, left, label.split(':')[0].split(
                ' with ')[0] + ('  (VLANs, WPA3-Ent.)' if key == 'enterprise'
                                else ''), lambda k=key: template(k))
            b.configure(anchor='w')
            b.pack(fill='x', pady=2)
            _Hint(b, label)
        rp = ed.recovery_path()
        if os.path.isfile(rp):
            tk.Button(left, text='Recover unsaved network', relief='flat',
                      anchor='w', bg=C['btn'], fg=C['warn'], padx=10, pady=4,
                      command=self.open_recovery).pack(fill='x', pady=3)
            tk.Label(left, text='auto-saved %s' % time.strftime(
                '%d %b %H:%M', time.localtime(os.path.getmtime(rp))),
                bg=C['bar'], fg=C['muted'], font=('TkDefaultFont', 8)
            ).pack(anchor='w')
        tk.Label(left, text='Tip: File > Start page shows this again at '
                 'any time.', justify='left', bg=C['bar'], fg=C['muted'],
                 wraplength=170, font=('TkDefaultFont', 8)).pack(
            side='bottom', anchor='w')
        right = tk.Frame(top, bg=C['bg'], padx=16, pady=14)
        right.pack(side='left', fill='both', expand=True)
        tk.Label(right, text='Recent', bg=C['bg'], fg=C['text'],
                 font=('TkDefaultFont', 12, 'bold')).pack(anchor='w')
        tk.Label(right, text='click: open    right-click: remove from the '
                 'list', bg=C['bg'], fg=C['muted'],
                 font=('TkDefaultFont', 8)).pack(anchor='w', pady=(0, 6))
        wrap = tk.Frame(right, bg=C['bg'])
        wrap.pack(fill='both', expand=True)
        self.cv = tk.Canvas(wrap, bg=C['bg'], highlightthickness=0)
        sb = tk.Scrollbar(wrap, orient='vertical', command=self.cv.yview)
        self.cv.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.cv.pack(side='left', fill='both', expand=True)
        self.cv.bind('<Button-1>', self.on_click)
        self.cv.bind('<Button-3>', self.on_menu)
        self.cv.bind('<Motion>', self.on_motion)
        self.hover = None
        self.draw()

    @staticmethod
    def describe(path):
        """(exists, modified text, contents text)"""
        if not os.path.isfile(path):
            return False, '', 'file not found'
        mt = time.strftime('%d %b %Y  %H:%M',
                           time.localtime(os.path.getmtime(path)))
        try:
            with open(path) as fh:
                d = json.load(fh)
            if d.get('schema') == 'custom':
                counts = {}
                for dev in d.get('devices') or []:
                    counts[dev.get('kind')] = counts.get(dev.get('kind'), 0) + 1
                parts = ['%d %s' % (v, k) for k, v in sorted(counts.items())]
            else:
                parts = ['%d %s' % (len(d.get(k) or []), k) for k in
                         ('accessPoints', 'stations', 'cars', 'hosts',
                          'switches', 'controllers') if d.get(k)]
            if d.get('walls'):
                parts.append('%d walls' % len(d['walls']))
            return True, mt, ', '.join(parts) or 'empty network'
        except Exception:
            return True, mt, 'not a topology file?'

    def draw(self):
        cv = self.cv
        cv.delete('all')
        self.rows = self.ed.recent_files()
        if not self.rows:
            cv.create_text(10, 20, anchor='w', fill=C['muted'],
                           text='No recent files yet. Files you open or save '
                                'appear here.')
        for i, f in enumerate(self.rows):
            y = i * 54
            ok, mt, what = self.describe(f)
            if i == self.hover:
                cv.create_rectangle(0, y + 2, 2000, y + 52, fill=C['halo'],
                                    outline='')
            cv.create_rectangle(8, y + 10, 30, y + 40, fill=C['btn'],
                                outline=C['ap'] if ok else C['axis'])
            cv.create_line(12, y + 20, 26, y + 20, fill=C['axis'])
            cv.create_line(12, y + 26, 26, y + 26, fill=C['axis'])
            cv.create_line(12, y + 32, 22, y + 32, fill=C['axis'])
            cv.create_text(42, y + 14, anchor='w', text=os.path.basename(f),
                           fill=C['text'] if ok else C['muted'],
                           font=('TkDefaultFont', 10, 'bold'))
            cv.create_text(42, y + 30, anchor='w', text=os.path.dirname(f),
                           fill=C['muted'], font=('TkDefaultFont', 8))
            cv.create_text(42, y + 44, anchor='w', text=what,
                           fill=C['muted'] if ok else C['warn'],
                           font=('TkDefaultFont', 8))
            cv.create_text(max(cv.winfo_width(), 480) - 8, y + 14,
                           anchor='e', text=mt, fill=C['muted'],
                           font=('TkDefaultFont', 8))
        cv.configure(scrollregion=(0, 0, 520, max(len(self.rows) * 54, 10)))

    def row_at(self, y):
        i = int(self.cv.canvasy(y) // 54)
        return i if 0 <= i < len(self.rows) else None

    def on_motion(self, e):
        i = self.row_at(e.y)
        if i != self.hover:
            self.hover = i
            self.draw()

    def on_click(self, e):
        i = self.row_at(e.y)
        if i is not None and self.ed.open_recent(self.rows[i]):
            self.top.destroy()
        elif i is not None:
            self.draw()

    def on_menu(self, e):
        i = self.row_at(e.y)
        if i is None:
            return
        m = self.ed._menu(self.top)
        f = self.rows[i]
        m.add_command(label='Open', command=lambda: (
            self.ed.open_recent(f) and self.top.destroy()))
        m.add_command(label='Remove from the list', command=lambda: (
            self.ed.forget_recent(f), self.draw()))
        popup_menu(m, e.x_root, e.y_root)

    def open_other(self):
        before = self.ed.path
        self.ed.open()
        if self.ed.path and self.ed.path != before:
            self.top.destroy()

    def open_recovery(self):
        if not self.ed.confirm_discard():
            return
        self.ed.open_path(self.ed.recovery_path())
        self.ed.path = None                      # save asks where to put it
        self.ed.dirty = True
        self.ed.msg = 'Recovered the auto-saved network: save it with Save as.'
        self.ed.update_title()
        self.ed.redraw()
        self.top.destroy()


class WallDialog(object):
    """Modal dialog shown after drawing a wall zone. .result is the wall
    dict, or None when cancelled."""

    def __init__(self, ed, wall):
        tk, ttk = ed.tk, ed.ttk
        self.ed, self.result = ed, None
        w = self.w = dict(wall)
        top = self.top = tk.Toplevel(ed.root)
        top.title('New wall')
        top.configure(bg=C['bg'])
        top.transient(ed.root)
        top.resizable(False, False)
        head = tk.Frame(top, bg=C['bar'], padx=12, pady=8)
        head.pack(fill='x')
        ic = tk.Canvas(head, width=30, height=24, bg=C['bar'],
                       highlightthickness=0)
        ed._icon(ic, 'wall')
        ic.pack(side='left')
        tk.Label(head, text='Wall properties', bg=C['bar'], fg=C['text'],
                 font=('TkDefaultFont', 12, 'bold')).pack(side='left', padx=8)
        tk.Label(head, text='%s x %s m zone' % (fmt_num(w['length']),
                                               fmt_num(w['thickness'])),
                 bg=C['bar'], fg=C['muted']).pack(side='right')
        body = tk.Frame(top, bg=C['bg'], padx=14, pady=8)
        body.pack(fill='both')
        body.columnconfigure(1, weight=1)
        self.v = {}
        r = [0]

        def row(label, widget, hint=''):
            tk.Label(body, text=label, bg=C['bg'], fg=C['text'],
                     anchor='w').grid(row=r[0], column=0, sticky='w',
                                      pady=3, padx=(0, 10))
            widget.grid(row=r[0], column=1, sticky='ew', pady=3)
            r[0] += 1
            if hint:
                tk.Label(body, text=hint, bg=C['bg'], fg=C['muted'],
                         font=('TkDefaultFont', 8), anchor='w').grid(
                    row=r[0], column=1, sticky='w')
                r[0] += 1

        def entry(key, width=10):
            var = tk.StringVar(value=fmt_num(w[key]) if not isinstance(
                w[key], str) else w[key])
            self.v[key] = var
            return tk.Entry(body, textvariable=var, width=width, relief='flat',
                            bg=C['btn'], highlightthickness=1,
                            highlightbackground=C['grid_major'],
                            highlightcolor=C['ap'])

        row('Name', entry('name', 18))
        self.v['material'] = tk.StringVar(value=w['material'])
        mat = ttk.Combobox(body, textvariable=self.v['material'],
                           values=MATERIAL_ORDER, state='readonly', width=16)
        mat.bind('<<ComboboxSelected>>', lambda e: self.on_material())
        row('Material', mat, 'concrete 12, brick 8, wood 4, drywall 3, '
            'glass 3, metal 20 dB')
        self.e_loss = entry('loss')
        row('Attenuation (dB)', self.e_loss,
            'subtracted from the RSSI of every path crossing it')
        self.e_mult = entry('thick_mult')
        row('Thickness multiplier', self.e_mult,
            'presets: 0 = thickness ignored, 1 = loss proportional to it')
        self.eff = tk.Label(body, text='', bg=C['bg'], fg=C['ap'],
                            font=('TkDefaultFont', 9, 'bold'), anchor='w')
        self.eff.grid(row=r[0], column=1, sticky='w')
        r[0] += 1
        cf = tk.Frame(body, bg=C['bg'])
        self.swatch = tk.Label(cf, width=4, bg=w['color'], relief='solid',
                               bd=1)
        self.swatch.pack(side='left')
        self.b_color = tk.Button(cf, text='Pick color...', relief='flat',
                                 bg=C['btn'], command=self.pick_color)
        self.b_color.pack(side='left', padx=6)
        row('Color', cf, 'editable when the material is custom')
        hf = tk.Frame(body, bg=C['bg'])
        self.v['height'] = tk.StringVar(value=fmt_num(w['height']))
        tk.Scale(hf, from_=0, to=max(20, float(w['height']) * 1.5),
                 resolution=0.1, orient='horizontal',
                 showvalue=0, length=150, bg=C['ap_ring'], bd=1,
                 highlightthickness=0, troughcolor=C['btn'],
                 sliderrelief='flat', sliderlength=14, width=11,
                 variable=tk.DoubleVar(value=float(w['height'])),
                 command=lambda v: self.v['height'].set(fmt_num(float(v)))
                 ).pack(side='left')
        tk.Entry(hf, textvariable=self.v['height'], width=6, relief='flat',
                 bg=C['btn'], highlightthickness=1,
                 highlightbackground=C['grid_major']).pack(side='left',
                                                           padx=(6, 0))
        row('Height (m)', hf, '0 = flat 2D wall (blocks every crossing path);'
            ' > 0 = 3D wall')
        row('Base height Z (m)', entry('z'), 'e.g. 3 for a wall on floor 2')
        row('Thickness (m)', entry('thickness'))
        for k in ('loss', 'thick_mult', 'thickness'):
            self.v[k].trace_add('write', lambda *a: self.preview())
        self.v_ask = tk.BooleanVar(value=ed.wall_ask)
        tk.Checkbutton(body, text='Ask for properties every time I draw a '
                       'wall', variable=self.v_ask, bg=C['bg'],
                       activebackground=C['bg'], highlightthickness=0).grid(
            row=r[0], column=0, columnspan=2, sticky='w', pady=(8, 0))
        self.err = tk.Label(body, text='', bg=C['bg'], fg=C['warn'])
        self.err.grid(row=r[0] + 1, column=0, columnspan=2, sticky='w')
        bf = tk.Frame(top, bg=C['bar'], padx=8, pady=8)
        bf.pack(fill='x')
        tk.Button(bf, text='Create wall', relief='flat', bg=C['ap'],
                  fg='white', padx=12, command=self.ok).pack(side='right',
                                                             padx=4)
        tk.Button(bf, text='Cancel', relief='flat', bg=C['btn'], padx=10,
                  command=top.destroy).pack(side='right', padx=4)
        top.bind('<Return>', lambda e: self.ok())
        top.bind('<Escape>', lambda e: top.destroy())
        self.on_material(init=True)
        try:
            top.wait_visibility()
            top.grab_set()
        except Exception:
            pass
        ed.root.wait_window(top)

    def on_material(self, init=False):
        m = self.v['material'].get()
        custom = m == 'custom'
        set_material(self.w, m)
        if not custom:
            self.v['loss'].set(fmt_num(self.w['loss']))
            self.swatch.config(bg=self.w['color'])
        self.e_loss.config(state='normal' if custom else 'disabled')
        self.e_mult.config(state='disabled' if custom else 'normal')
        self.b_color.config(state='normal' if custom else 'disabled')
        self.preview()

    def preview(self):
        try:
            t = dict(self.w, loss=float(self.v['loss'].get()),
                     thick_mult=float(self.v['thick_mult'].get() or 0),
                     thickness=float(self.v['thickness'].get()),
                     material=self.v['material'].get())
            self.eff.config(text='effective loss: %s dB' % fmt_num(
                round(wall_db(t), 2)))
        except (ValueError, AttributeError, KeyError):
            pass

    def pick_color(self):
        from tkinter import colorchooser
        c = colorchooser.askcolor(color=self.w['color'], parent=self.top)
        if c and c[1]:
            self.w['color'] = c[1]
            self.swatch.config(bg=c[1])

    def ok(self):
        w = self.w
        try:
            name = self.v['name'].get().strip()
            if not name:
                raise ValueError('name is empty')
            if any(o['name'] == name for o in self.ed.walls.values()):
                raise ValueError('name %s is already used' % name)
            w['name'] = name
            w['material'] = self.v['material'].get()
            for k, lo in (('loss', 0.0), ('height', 0.0),
                          ('thickness', 0.001), ('thick_mult', -100.0)):
                v = float(self.v[k].get())
                if v < lo:
                    raise ValueError('%s must be >= %g' % (k, lo))
                w[k] = round(v, 2)
            w['z'] = round(float(self.v['z'].get()), 2)
            problem = self.ed.check_wall(w)
            if problem:
                raise ValueError(problem)
        except ValueError as e:
            self.err.config(text='!  %s' % e)
            return
        self.ed.wall_ask = self.v_ask.get()
        self.ed.props.set('ui', 'wall_ask', self.ed.wall_ask)
        self.ed.props.save()
        self.result = w
        self.top.destroy()


class Inspector(object):
    """Pop-up window that edits everything about the selection
    (or the network settings when nothing is selected). Live: every valid
    edit is applied at once; invalid entries turn red."""

    def __init__(self, ed):
        tk = self.tk = ed.tk
        self.ed = ed
        top = self.top = tk.Toplevel(ed.root)
        top.title('Inspector')
        top.configure(bg=C['bg'])
        ed.root.update_idletasks()
        x = ed.root.winfo_rootx() + ed.root.winfo_width() + 8
        sw = ed.root.winfo_screenwidth()
        if x + 400 > sw:
            x = max(sw - 410, 0)
        top.geometry('400x720+%d+%d' % (x, max(ed.root.winfo_rooty() - 30, 0)))
        top.protocol('WM_DELETE_WINDOW', self.close)
        top.bind('<Escape>', lambda e: self.close())

        head = tk.Frame(top, bg=C['bar'], padx=10, pady=8)
        head.pack(fill='x')
        self.icon = tk.Canvas(head, width=42, height=38, bg=C['bar'],
                              highlightthickness=0)
        self.icon.pack(side='left')
        tf = tk.Frame(head, bg=C['bar'])
        tf.pack(side='left', padx=8)
        self.title = tk.Label(tf, bg=C['bar'], fg=C['text'], anchor='w',
                              font=('TkDefaultFont', 13, 'bold'))
        self.title.pack(anchor='w')
        self.sub = tk.Label(tf, bg=C['bar'], fg=C['muted'], anchor='w')
        self.sub.pack(anchor='w')

        foot = tk.Frame(top, bg=C['bar'], padx=6, pady=6)
        foot.pack(side='bottom', fill='x')
        self.b_net = tk.Button(foot, text='Network settings', relief='flat',
                               bg=C['btn'], padx=8,
                               command=lambda: ed.select(None))
        self.b_net.pack(side='left', padx=3)
        self.b_del = tk.Button(foot, text='Delete', relief='flat', bg=C['btn'],
                               fg=C['warn'], padx=8,
                               command=ed.delete_selection)
        self.b_del.pack(side='left', padx=3)
        tk.Button(foot, text='Close', relief='flat', bg=C['ap'], fg='white',
                  padx=12, command=self.close).pack(side='right', padx=3)
        self.foot2 = tk.Frame(top, bg=C['bar'], padx=6, pady=0)
        self.b_preset = tk.Button(self.foot2, text='Save config as preset',
                                  relief='flat', bg=C['btn'], fg=C['text'],
                                  padx=8, command=lambda: ed.save_node_preset())
        self.b_preset.pack(side='left', padx=3, pady=(0, 4))
        self.b_apply = tk.Button(self.foot2, text='Apply preset...',
                                 relief='flat', bg=C['btn'], fg=C['text'],
                                 padx=8, command=self.preset_menu)
        self.b_apply.pack(side='left', padx=3, pady=(0, 4))
        self._changed = False

        wrap = tk.Frame(top, bg=C['bg'])
        wrap.pack(fill='both', expand=True)
        self.cv = tk.Canvas(wrap, bg=C['bg'], highlightthickness=0)
        sb = tk.Scrollbar(wrap, orient='vertical', command=self.cv.yview)
        self.cv.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.cv.pack(side='left', fill='both', expand=True)
        self.body = tk.Frame(self.cv, bg=C['bg'], padx=14, pady=4)
        self.win = self.cv.create_window(0, 0, window=self.body, anchor='nw')
        self.body.bind('<Configure>', lambda e: self.cv.configure(
            scrollregion=self.cv.bbox('all')))
        self.cv.bind('<Configure>', lambda e: self.cv.itemconfigure(
            self.win, width=e.width))
        top.bind('<MouseWheel>', lambda e: self.scroll(-1 if e.delta > 0
                                                       else 1))
        top.bind('<Button-4>', lambda e: self.scroll(-1))
        top.bind('<Button-5>', lambda e: self.scroll(1))

        self.target = None
        self.fields = {}
        self._prog = {}              # values put in sliders by the program
        self.loading = False
        self.build()

    def scroll(self, d):
        if self.body.winfo_height() > self.cv.winfo_height():
            self.cv.yview_scroll(d * 2, 'units')

    def close(self):
        self.top.destroy()
        self.ed.inspector = None

    # ------------------------------------------------------- structure ----
    def current(self):
        ed = self.ed
        if ed.sel and ed.sel[0] == 'node' and ed.sel[1] in ed.nodes:
            return ed.sel
        if ed.sel and ed.sel[0] == 'link' and ed.sel[1] in ed.links:
            return ed.sel
        if ed.sel and ed.sel[0] == 'pic' and ed.sel[1] in ed.pics:
            return ed.sel
        if ed.sel and ed.sel[0] == 'wall' and ed.sel[1] in ed.walls:
            return ed.sel
        if ed.sel and ed.sel[0] == 'walls' and len(ed.sel_wall_ids()) > 1:
            return ed.sel
        return ('net', None)

    def refresh(self):
        if not self.top.winfo_exists():
            return
        if self.current() != self.target:
            self.build()
        else:
            self.load_values()

    def obj(self):
        kind, oid = self.target
        if kind == 'node':
            return self.ed.nodes.get(oid)
        if kind == 'link':
            return self.ed.links.get(oid)
        if kind == 'pic':
            return self.ed.pics.get(oid)
        if kind == 'wall':
            return self.ed.walls.get(oid)
        return None

    def config_changed(self, on=True):
        """Highlight 'Save config as preset' after the device was edited."""
        self._changed = on
        try:
            self.b_preset.config(
                text='Save config as preset  *' if on else
                'Save config as preset', bg=C['ap'] if on else C['btn'],
                fg='white' if on else C['text'])
        except Exception:
            pass

    def preset_menu(self):
        n = self.obj() if self.target[0] == 'node' else None
        if n is None:
            return
        ed = self.ed
        m = ed._menu(self.top)
        names = list_presets(n['kind'])
        if not names:
            m.add_command(label='No %s presets yet: use "Save config as '
                          'preset"' % KIND_LABEL[n['kind']], state='disabled')
        same = [o for o in ed.nodes.values() if o['kind'] == n['kind']]
        for name in names:
            sub = ed._menu(m)
            sub.add_command(label='Apply to %s' % n['name'],
                            command=lambda nm=name: ed.apply_preset(
                                n['kind'], nm, [n]))
            sub.add_command(label='Apply to all %ss (%d)' % (
                KIND_LABEL[n['kind']], len(same)),
                command=lambda nm=name: ed.apply_preset(n['kind'], nm, same))
            m.add_cascade(label=name, menu=sub)
        m.add_separator()
        m.add_command(label='Manage presets...', command=ed.manage_presets)
        x = self.b_apply.winfo_rootx()
        y = self.b_apply.winfo_rooty() - 10
        popup_menu(m, x, y)

    def dyn_row(self, fn):
        """A read-only text block refreshed with every change."""
        lb = self.tk.Label(self.body, bg=C['bg'], fg=C['text'], anchor='w',
                           justify='left', font=('TkDefaultFont', 9))
        lb.grid(row=self.row, column=0, columnspan=2, sticky='w', pady=2)
        self.row += 1
        self.dyn.append((lb, fn))

    def build(self):
        tk = self.tk
        for w in self.body.winfo_children():
            w.destroy()
        self.fields, self.row, self.dyn = {}, 0, []
        self.body.columnconfigure(1, weight=1)
        self.target = self.current()
        kind, oid = self.target
        self.config_changed(False)
        if kind == 'node':
            self.foot2.pack(side='bottom', fill='x', before=self.cv.master)
        else:
            self.foot2.pack_forget()
        if kind == 'walls':
            self.section('general')
            self.dyn_row(lambda: self.walls_info())
            bf = tk.Frame(self.body, bg=C['bg'])
            bf.grid(row=self.row, column=0, columnspan=2, sticky='w', pady=6)
            self.row += 1
            for text, cmd in (('Group', self.ed.group_walls),
                              ('Ungroup', self.ed.ungroup_walls),
                              ('Lock / unlock all', self.ed.toggle_lock)):
                tk.Button(bf, text=text, relief='flat', bg=C['btn'], padx=8,
                          command=cmd).pack(side='left', padx=(0, 6))
            self.note('Grouping only affects selection and moving: each wall '
                      'keeps its own material, loss and geometry. '
                      'Double-click one wall to edit it on its own.')
            self.b_del.config(state='normal')
            self.b_net.pack(side='left', padx=3, before=self.b_del)
        elif kind == 'wall':
            self.section('general')
            self.add_field(WALL_SCHEMA[0])
            fm = field_map(WALL_SCHEMA)
            self.add_field(fm['locked'])
            self.add_groups(WALL_SCHEMA[1:], skip=('general',))
            self.section('clients')
            self.dyn_row(lambda: self.wall_info())
            self.note('On the canvas: drag the wall to move it. Handles: '
                      'end squares = length, side dot = thickness, round = '
                      'rotate (Shift = 15 degrees), blue diamond = height. '
                      'Ctrl+D duplicates the wall.')
            self.b_del.config(state='normal')
            self.b_net.pack(side='left', padx=3, before=self.b_del)
        elif kind == 'pic':
            self.add_groups(PIC_SCHEMA)
            self.dyn_row(lambda: self.pic_info())
            self.note('On the canvas: drag the picture to move it, drag a '
                      'corner square to scale, the round handle to rotate '
                      '(Shift = 15 degree steps). Raise "Floor height Z" to '
                      'put a floor plan under devices on an upper floor.')
            self.b_del.config(state='normal')
            self.b_net.pack(side='left', padx=3, before=self.b_del)
        elif kind == 'node':
            n = self.ed.nodes[oid]
            schema = SCHEMA[n['kind']]
            self.section('general')
            self.add_field(F('__name', 'Name', 'name', 'general'))
            self.add_field(F('__locked', 'Locked', 'bool', 'general',
                             hint='cannot be clicked or moved on the canvas '
                                  '(double-click to inspect)'))
            for f in schema:
                if f['group'] == 'general':
                    self.add_field(f)
            self.section('position')
            for i, a in enumerate('xyz'):
                self.add_field(F('__' + a, '%s (m)' % a.upper(), 'pos',
                                 'position'))
            self.note('Or drag the device: arrows = one axis, '
                      'Shift+drag = height.')
            if n['kind'] == 'ap':
                self.section('clients')
                self.dyn_row(lambda: self.ed.clients_text(oid))
                self.note('Wi-Fi links + stations auto-associating by range. '
                          'Toggle the badges with SHOW > AP clients.')
            elif n['kind'] in ('sta', 'car'):
                self.section('clients')
                self.dyn_row(lambda: self.station_info(oid))
            self.add_groups(schema, skip=('general',))
            self.b_del.config(state='normal')
            self.b_net.pack(side='left', padx=3, before=self.b_del)
        elif kind == 'link':
            l = self.ed.links[oid]
            self.section('general')
            self.info_row('Type', l['kind'])
            self.info_row('Between', '%s  and  %s' % (
                self.ed.nodes[l['a']]['name'], self.ed.nodes[l['b']]['name']))
            self.add_groups(LINK_SCHEMA[l['kind']])
            self.b_del.config(state='normal')
            self.b_net.pack(side='left', padx=3, before=self.b_del)
        else:
            self.add_groups(NET_SCHEMA)
            self.note('Select a device or a link on the canvas to edit it.')
            self.b_del.config(state='disabled')
            self.b_net.pack_forget()
        self.update_header()
        self.load_values()
        self.cv.yview_moveto(0)

    def station_info(self, oid):
        conn = self.ed.client_of(oid)
        if not conn:
            return ('Not connected. Use a Wi-Fi link, or move it inside an '
                    'AP range (auto association).')
        return 'Connected to ' + ', '.join(
            self.ed.nodes[a]['name'] + (' (Wi-Fi link)' if how == 'link'
                                        else ' (auto, in range)')
            for a, how in conn)

    def wall_info(self):
        w = self.obj()
        if w is None:
            return ''
        cr = self.ed.walls_crossing(w)
        kind = ('3D wall, %s m high' % fmt_num(w['height'])
                if float(w['height']) > 0 else 'flat 2D wall (any height)')
        if w.get('material') == 'custom':
            eff = 'Effective loss: %s dB (custom, thickness ignored)' % \
                fmt_num(round(wall_db(w), 2))
        else:
            eff = ('Effective loss: %s dB  = %s dB x (1 + %s x (%s / %s m '
                   '- 1))' % (fmt_num(round(wall_db(w), 2)),
                              fmt_num(w['loss']),
                              fmt_num(w.get('thick_mult') or 0),
                              fmt_num(w['thickness']),
                              fmt_num(w.get('ref_thickness') or 0.2)))
        grp = ''
        if w.get('group'):
            n = len(self.ed.group_members(w['id']))
            grp = '\nGroup: %s (%d walls)' % (w['group'], n)
        return '%s\n%s%s\nCrossed by %d connection%s%s' % (
            eff, kind, grp, len(cr), '' if len(cr) == 1 else 's',
            (':\n  ' + '\n  '.join(cr)) if cr else '')

    def walls_info(self):
        ws = [self.ed.walls[i] for i in self.ed.sel_wall_ids()]
        groups = sorted(set(w['group'] for w in ws if w.get('group')))
        return '%d walls selected%s\n%s' % (
            len(ws), ('  -  group: ' + ', '.join(groups)) if groups else
            '  -  not grouped',
            '\n'.join('  %s  (%s, %s dB%s)' % (
                w['name'], w['material'], fmt_num(round(wall_db(w), 2)),
                ', locked' if w.get('locked') else '') for w in ws))

    def pic_info(self):
        pic = self.obj()
        if pic is None:
            return ''
        src = self.ed.pic_source(pic)
        if src is None:
            return 'Image could not be loaded.'
        h = pic['width'] * src.size[1] / float(src.size[0])
        return 'Covers %s x %s m   (image %d x %d px, %s m / px)' % (
            fmt_num(pic['width']), fmt_num(round(h, 2)), src.size[0],
            src.size[1], fmt_num(round(pic['width'] / src.size[0], 4)))

    def add_groups(self, schema, skip=()):
        groups = []
        for f in schema:
            if f['group'] not in groups and f['group'] not in skip:
                groups.append(f['group'])
        for g in groups:
            self.section(g)
            for f in schema:
                if f['group'] == g:
                    self.add_field(f)

    def update_header(self):
        cv = self.icon
        cv.delete('all')
        kind, oid = self.target
        if kind == 'node':
            n = self.ed.nodes[oid]
            icon = getattr(self.ed, '_svc_icons', {}).get(n['name']) or \
                node_icon(n)
            draw_icon(cv, icon, *icon_center(n['kind'], 42, 38))
            self.title.config(text=n['name'])
            self.sub.config(text=KIND_LABEL[n['kind']])
        elif kind == 'link':
            l = self.ed.links[oid]
            wired = l['kind'] == 'wired'
            cv.create_line(8, 30, 34, 8, fill=C['wired'] if wired else C['rf'],
                           width=3, dash=None if l['kind'] in ('wired', 'wifi')
                           else (5, 3))
            for x, y in ((8, 30), (34, 8)):
                cv.create_oval(x - 5, y - 5, x + 5, y + 5, fill=C['ap'],
                               outline='white')
            self.title.config(text='%s - %s' % (self.ed.nodes[l['a']]['name'],
                                                self.ed.nodes[l['b']]['name']))
            self.sub.config(text=LINK_LABEL[l['kind']] + ' link')
        elif kind == 'wall':
            self.ed._icon(cv, 'wall')
            cv.move('all', 6, 7)
            w = self.ed.walls[oid]
            self.title.config(text=w['name'] + ('  (locked)' if w.get('locked')
                                                else ''))
            self.sub.config(text='wall  ·  %s  ·  %s dB%s' % (
                w['material'], fmt_num(round(wall_db(w), 2)),
                ('  ·  ' + w['group']) if w.get('group') else ''))
        elif kind == 'walls':
            self.ed._icon(cv, 'wall')
            cv.move('all', 6, 7)
            ids = self.ed.sel_wall_ids()
            groups = sorted(set(self.ed.walls[i]['group'] for i in ids
                                if self.ed.walls[i].get('group')))
            self.title.config(text='%d walls' % len(ids))
            self.sub.config(text=', '.join(groups) if groups
                            else 'multi-selection (not grouped)')
        elif kind == 'pic':
            self.ed._icon(cv, 'picture')
            cv.move('all', 6, 7)
            pic = self.ed.pics[oid]
            self.title.config(text=os.path.basename(pic['path']) or 'picture')
            self.sub.config(text='picture' + ('  ·  locked' if pic.get('locked')
                                              else ''))
        else:
            cv.create_oval(6, 4, 36, 34, outline=C['ap'], width=2)
            cv.create_oval(14, 4, 28, 34, outline=C['ap'])
            cv.create_line(6, 19, 36, 19, fill=C['ap'])
            self.title.config(text='Network')
            n = len(self.ed.nodes)
            self.sub.config(text='global settings  ·  %d device%s, %d link%s'
                            % (n, '' if n == 1 else 's', len(self.ed.links),
                               '' if len(self.ed.links) == 1 else 's'))

    def section(self, group):
        tk = self.tk
        tk.Label(self.body, text=GROUP_TITLE.get(group, group).upper(),
                 bg=C['bg'], fg=C['muted'], font=('TkDefaultFont', 9, 'bold')
                 ).grid(row=self.row, column=0, columnspan=2, sticky='w',
                        pady=(12, 1))
        self.row += 1
        tk.Frame(self.body, height=1, bg=C['grid_major']).grid(
            row=self.row, column=0, columnspan=2, sticky='ew', pady=(0, 4))
        self.row += 1

    def note(self, text):
        self.tk.Label(self.body, text=text, bg=C['bg'], fg=C['muted'],
                      font=('TkDefaultFont', 8), justify='left',
                      wraplength=340).grid(row=self.row, column=0,
                                           columnspan=2, sticky='w')
        self.row += 1

    def info_row(self, label, value):
        tk = self.tk
        tk.Label(self.body, text=label, bg=C['bg'], fg=C['text'],
                 anchor='w').grid(row=self.row, column=0, sticky='w', pady=2)
        tk.Label(self.body, text=value, bg=C['bg'], fg=C['text'], anchor='w',
                 font=('TkDefaultFont', 10, 'bold')).grid(
            row=self.row, column=1, sticky='w', pady=2)
        self.row += 1

    def _entry(self, parent, var, width=None):
        e = self.tk.Entry(parent, textvariable=var, relief='flat', bg=C['btn'],
                          fg=C['text'], highlightthickness=1,
                          highlightbackground=C['grid_major'],
                          highlightcolor=C['ap'], insertbackground=C['text'])
        if width:
            e.config(width=width)
        return e

    def add_field(self, f):
        tk, ttk = self.tk, self.ed.ttk
        key, t = f['key'], f['type']
        tk.Label(self.body, text=f['label'], bg=C['bg'], fg=C['text'],
                 anchor='w').grid(row=self.row, column=0, sticky='nw',
                                  pady=3, padx=(0, 10))
        rec = {'f': f, 'scale': None, 'entry': None}
        if t == 'bool':
            var = tk.BooleanVar()
            w = tk.Checkbutton(self.body, variable=var, bg=C['bg'],
                               activebackground=C['bg'], highlightthickness=0,
                               command=lambda k=key: self.on_edit(k))
            w.grid(row=self.row, column=1, sticky='w')
        elif t in ('choice', 'mode', 'channel'):
            var = tk.StringVar()
            w = ttk.Combobox(self.body, textvariable=var, state='readonly',
                             values=f['opts'] or [])
            w.grid(row=self.row, column=1, sticky='ew', pady=2)
            var.trace_add('write', lambda *a, k=key: self.on_edit(k))
        elif t == 'file':
            var = tk.StringVar()
            w = tk.Frame(self.body, bg=C['bg'])
            w.grid(row=self.row, column=1, sticky='ew', pady=2)
            e = self._entry(w, var)
            e.pack(side='left', fill='x', expand=True)
            tk.Button(w, text='Browse...', relief='flat', bg=C['btn'], padx=6,
                      command=lambda k=key: self.browse(k)).pack(
                side='left', padx=(4, 0))
            rec['entry'] = e
            var.trace_add('write', lambda *a, k=key: self.on_edit(k))
        elif t == 'color':
            var = tk.StringVar()
            w = tk.Frame(self.body, bg=C['bg'])
            w.grid(row=self.row, column=1, sticky='ew', pady=2)
            sw = tk.Label(w, width=3, relief='solid', bd=1, bg='#999999')
            sw.pack(side='left')
            e = self._entry(w, var, width=9)
            e.pack(side='left', padx=4)
            b = tk.Button(w, text='Pick...', relief='flat', bg=C['btn'],
                          padx=6, command=lambda k=key: self.pick_color(k))
            b.pack(side='left')
            rec['entry'], rec['swatch'], rec['button'] = e, sw, b
            var.trace_add('write', lambda *a, k=key: self.on_edit(k))
        elif t in ('range', 'slider'):
            lo, hi, res = f['opts'] if t == 'slider' else (0, 300, 0.5)
            var = tk.StringVar()
            w = tk.Frame(self.body, bg=C['bg'])
            w.grid(row=self.row, column=1, sticky='ew')
            sc = tk.Scale(w, from_=lo, to=hi, orient='horizontal',
                          resolution=res, showvalue=0, bg=C['ap_ring'], bd=1,
                          highlightthickness=0, troughcolor=C['btn'],
                          sliderrelief='flat', activebackground=C['ap'],
                          sliderlength=14, width=12,
                          command=lambda v, k=key: self.on_scale(k, v))
            sc.pack(side='left', fill='x', expand=True)
            e = self._entry(w, var, width=7)
            e.pack(side='left', padx=(6, 0))
            rec['scale'], rec['entry'] = sc, e
            var.trace_add('write', lambda *a, k=key: self.on_edit(k))
        elif t == 'text':
            var = None
            w = tk.Text(self.body, height=4, width=26, relief='flat',
                        bg=C['btn'], fg=C['text'], highlightthickness=1,
                        highlightbackground=C['grid_major'],
                        highlightcolor=C['ap'], font=('TkFixedFont', 9),
                        insertbackground=C['text'])
            w.grid(row=self.row, column=1, sticky='ew', pady=2)
            w.bind('<KeyRelease>', lambda e, k=key: self.on_edit(k))
            rec['entry'] = w
        else:                                   # str int float name pos
            var = tk.StringVar()
            w = self._entry(self.body, var)
            w.grid(row=self.row, column=1, sticky='ew', pady=2)
            rec['entry'] = w
            var.trace_add('write', lambda *a, k=key: self.on_edit(k))
        rec['var'], rec['w'] = var, w
        self.fields[key] = rec
        self.row += 1
        if f.get('hint'):
            tk.Label(self.body, text=f['hint'], bg=C['bg'], fg=C['muted'],
                     font=('TkDefaultFont', 8), anchor='w').grid(
                row=self.row, column=1, sticky='w')
            self.row += 1

    def pick_color(self, key):
        from tkinter import colorchooser
        c = colorchooser.askcolor(color=self.get_model(key) or '#999999',
                                  parent=self.top)
        if c and c[1]:
            self.fields[key]['var'].set(c[1])

    def browse(self, key):
        path = self.ed.fd.askopenfilename(
            parent=self.top, title='Choose image',
            filetypes=[('Images', '*.png *.jpg *.jpeg *.gif *.bmp *.tif '
                        '*.tiff *.webp'), ('All files', '*')])
        if path:
            self.fields[key]['var'].set(path)

    @staticmethod
    def scale_to(f, v):
        v = float(v or 0)
        if f['type'] == 'range':
            return max(300, math.ceil(v * 1.5 / 50) * 50)
        hi = f['opts'][1]
        if f['key'] in ('width', 'length', 'thickness', 'height'):
            return max(hi, v * 1.5)          # never clamp what you typed
        return hi

    # ----------------------------------------------------------- values ----
    def get_model(self, key):
        kind, oid = self.target
        o = self.obj()
        if kind in ('pic', 'wall'):
            return o.get(key)
        if kind == 'node':
            if key == '__name':
                return o['name']
            if key in ('__x', '__y', '__z'):
                return o['xyz']['xyz'.index(key[2])]
            if key == '__locked':
                return bool(o.get('locked'))
            return o['p'].get(key)
        if kind == 'link':
            return o['p'].get(key)
        return self.ed.netp.get(key)

    def set_model(self, key, val):
        kind, oid = self.target
        o = self.obj()
        if kind == 'pic':
            if key == 'path':
                self.ed._pic_tk.pop(oid, None)
            o[key] = val
            return
        if kind == 'wall':
            if key == 'material':
                set_material(o, val)
            else:
                o[key] = val
            return
        if kind == 'node':
            if key == '__name':
                if o['p'].get('ssid') == o['name'] + '-ssid':
                    o['p']['ssid'] = val + '-ssid'      # keep default ssid
                o['name'] = val
            elif key in ('__x', '__y', '__z'):
                o['xyz']['xyz'.index(key[2])] = val
            elif key == '__locked':
                o['locked'] = bool(val)
            else:
                o['p'][key] = val
        elif kind == 'link':
            o['p'][key] = val
        else:
            self.ed.netp[key] = val

    def band_lists(self):
        """Mode / channel choices that fit the AP's band."""
        if 'band' not in self.fields:
            return
        band = self.get_model('band') or '2.4'
        if 'mode' in self.fields:
            self.fields['mode']['w'].config(values=MODES.get(band, ALL_MODES))
        if 'channel' in self.fields:
            self.fields['channel']['w'].config(values=CHANNELS.get(band, []))

    def load_values(self):
        if self.obj() is None and self.target[0] not in ('net', 'walls'):
            return self.build()
        self.loading = True
        try:
            self.band_lists()
            for key, rec in self.fields.items():
                v = self.get_model(key)
                t = rec['f']['type']
                if t == 'bool':
                    rec['var'].set(bool(v))
                elif t == 'text':
                    w = rec['w']
                    txt = '\n'.join('%s = %r' % kv for kv in (v or {}).items())
                    if w.get('1.0', 'end-1c') != txt:
                        w.delete('1.0', 'end')
                        w.insert('1.0', txt)
                    w.config(bg=C['btn'])
                else:
                    s = fmt_num(v) if isinstance(v, (int, float)) and \
                        not isinstance(v, bool) else ('' if v is None
                                                      else str(v))
                    if rec['var'].get() != s:
                        rec['var'].set(s)
                    if rec['entry'] is not None:
                        rec['entry'].config(bg=C['btn'])
                    if rec['scale'] is not None:
                        rec['scale'].config(to=self.scale_to(rec['f'], v))
                        rec['scale'].set(float(v or 0))
                        self._prog[key] = float(rec['scale'].get())
            if self.target[0] == 'node':
                locked = bool(self.get_model('__locked'))
                for key, rec in self.fields.items():
                    if key == '__locked':
                        continue
                    st = 'disabled' if locked else 'normal'
                    for part in ('entry', 'scale', 'button'):
                        if rec.get(part) is not None:
                            rec[part].config(state=st)
                    if rec['f']['type'] in ('choice', 'mode', 'channel'):
                        rec['w'].config(state='disabled' if locked
                                        else 'readonly')
                    elif rec['f']['type'] == 'bool':
                        rec['w'].config(state=st)
            if self.target[0] == 'wall':
                custom = self.get_model('material') == 'custom'
                locked = bool(self.get_model('locked'))
                for key, rec in self.fields.items():
                    if key == 'locked':
                        continue
                    on = not locked and not (
                        (key in ('loss', 'color') and not custom) or
                        (key == 'thick_mult' and custom))
                    st = 'normal' if on else 'disabled'
                    for part in ('entry', 'scale', 'button'):
                        if rec.get(part) is not None:
                            rec[part].config(state=st)
                    if rec['f']['type'] in ('choice', 'mode', 'channel'):
                        rec['w'].config(state='readonly' if on
                                        else 'disabled')
                rec = self.fields.get('color')
                if rec:
                    try:
                        rec['swatch'].config(bg=self.get_model('color'))
                    except Exception:
                        pass
            for lb, fn in self.dyn:
                txt = fn()
                if lb.cget('text') != txt:
                    lb.config(text=txt)
            self.update_header()
        finally:
            self.loading = False

    def parse(self, f, raw):
        """-> (ok, value)"""
        t = f['type']
        if t == 'bool':
            return True, bool(raw)
        if t == 'text':
            out = {}
            for line in raw.splitlines():
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                if '=' not in line:
                    return False, None
                k, v = line.split('=', 1)
                k, v = k.strip(), v.strip()
                if not k:
                    return False, None
                try:
                    out[k] = ast.literal_eval(v)
                except (ValueError, SyntaxError):
                    out[k] = v
            return True, out
        raw = raw.strip()
        if t == 'name':
            if not NAME_RE.match(raw) or raw in RESERVED or \
                    keyword.iskeyword(raw):
                return False, None
            other = self.ed.node_by_name(raw)
            if other is not None and other['id'] != self.target[1]:
                return False, None
            return True, raw
        if t == 'pos':
            try:
                return True, round(float(raw), 2)
            except ValueError:
                return False, None
        if t == 'slider':
            try:
                v = float(raw)
            except ValueError:
                return False, None
            if f['key'] == 'rotation':
                v = (v + 180) % 360 - 180
            elif f['key'] == 'opacity':
                v = max(0.0, min(100.0, v))
            elif f['key'] == 'height':
                if v < 0:
                    return False, None
            elif f['key'] in PIC_EDIT_KEYS:
                v = max(f['opts'][0], min(f['opts'][1], v))
            elif v <= 0:
                return False, None
            return True, round(v, 2)
        if t == 'wallname':
            if not raw or any(w['name'] == raw and w['id'] != self.target[1]
                              for w in self.ed.walls.values()):
                return False, None
            return True, raw
        if t == 'color':
            try:
                self.top.winfo_rgb(raw)
            except Exception:
                return False, None
            return True, raw
        if t == 'file':
            if not os.path.isfile(raw):
                return False, None
            if self.ed.pic_source({'path': raw}) is None:
                self.ed._pic_src.pop((raw, 1), None)
                return False, None
            return True, raw
        if t in ('float', 'range', 'int'):
            if raw == '':
                return (False, None) if t == 'range' else (True, None)
            try:
                v = int(raw) if t == 'int' else float(raw)
            except ValueError:
                return False, None
            if t == 'range' and v < 0:
                return False, None
            return True, v
        if f['key'] == 'ip' and raw and self.target[0] == 'node':
            try:
                ipaddress.ip_interface(raw)
            except ValueError:
                return False, None
        if f['key'] == 'ipBase' and raw:
            try:
                ipaddress.ip_network(raw, strict=False)
            except ValueError:
                return False, None
        return True, raw

    def on_scale(self, key, v):
        # Tk runs a Scale's command later, also after a programmatic set():
        # ignore those echoes so a value never snaps to the slider's limits
        if self.loading or abs(float(v) - self._prog.get(key, -1e18)) < 1e-9:
            return
        self.fields[key]['var'].set(fmt_num(float(v)))   # -> on_edit

    def on_edit(self, key):
        if self.loading or self.obj() is None and \
                self.target[0] not in ('net', 'walls'):
            return
        rec = self.fields[key]
        f = rec['f']
        if f['type'] == 'text':
            raw = rec['w'].get('1.0', 'end-1c')
        else:
            raw = rec['var'].get()
        ok, val = self.parse(f, raw)
        if rec['entry'] is not None:
            rec['entry'].config(bg=C['btn'] if ok else C['bad_entry'])
        if not ok and f['type'] == 'name':      # say why, not just red
            self.ed.msg = '!  Name: %s, and not used by another device.' \
                % NAME_RULE
            self.ed.redraw()
        if not ok or val == self.get_model(key):
            return
        if self.target[0] == 'node' and key in ('__x', '__y', '__z'):
            test = list(self.obj()['xyz'])
            test['xyz'.index(key[2])] = val
            w = self.ed.point_in_wall(test)
            if w is not None:
                if rec['entry'] is not None:
                    rec['entry'].config(bg=C['bad_entry'])
                self.ed.msg = '!  That is inside %s.' % w['name']
                self.ed.redraw()
                return
        if self.target[0] == 'wall' and key in ('x', 'y', 'z', 'length',
                                                 'thickness', 'rotation',
                                                 'height'):
            test = dict(self.obj())
            test[key] = val
            o = self.ed.overlapping_wall(test)
            if o is not None:
                if rec['entry'] is not None:
                    rec['entry'].config(bg=C['bad_entry'])
                self.ed.msg = '!  That would overlap %s.' % o['name']
                self.ed.redraw()
                return
        self.ed.push_undo((self.target, key))
        if self.target[0] == 'node' and key not in ('__x', '__y', '__z',
                                                     '__name', '__locked'):
            self.config_changed(True)
        self.set_model(key, val)
        if rec['scale'] is not None:
            self.loading = True
            try:
                rec['scale'].config(to=self.scale_to(f, val))
                rec['scale'].set(val)
                self._prog[key] = float(rec['scale'].get())
            finally:
                self.loading = False
        if key == 'band':
            self.band_lists()
            band = val or '2.4'
            for k, opts in (('mode', MODES.get(band)),
                            ('channel', CHANNELS.get(band))):
                if k in self.fields and opts and \
                        self.get_model(k) not in opts:
                    self.fields[k]['var'].set(opts[0])     # -> on_edit
        self.ed.changed('inspector')
        if key in ('__name', 'material', 'locked', '__locked'):
            self.load_values()   # ssid followed / presets / lock state
        self.update_header()


# ==========================================================================
# Command line
# ==========================================================================

def main(argv):
    if '--export' in argv:
        files = [a for a in argv if not a.startswith('--')]
        if len(files) != 2:
            sys.exit('usage: python3 custom_edit.py --export topo.json out.py')
        doc, _ = read_doc(files[0])
        write_doc(doc, files[1], 'script')
        print('wrote %s' % files[1])
        return
    files = [a for a in argv if not a.startswith('--')]
    try:
        ed = Editor(files[0] if files else None)
    except Exception as e:
        sys.exit('*** custom_edit: could not open the window (%s)\n'
                 '*** Install Tkinter: sudo apt install python3-tk (Ubuntu) '
                 'or sudo pacman -S tk (Arch)' % e)
    ed.run()


# tc:end


# ==========================================================================
# editor windows: network settings, devices, templates 
# ==========================================================================
# Editor windows for the new topology sections (contracts/schema.py):
# VLANs, SSIDs, security, accounts, firewalls, DHCP, commands, routines and
# day/night. Used by custom_edit.py's Editor.
#
# Top-level sections live in editor.meta['top'] (kept on save in both
# formats); per-node settings in node['p']['_x'] (written as the entry's "x"
# key); per-port VLANs in link['p']['extra']['x']['vlan'] (params["x"]).
#
# The top half is pure Python (field specs, text parsing, validation, the
# auth-DB fallback) and is tested without a display. Tk is imported only by
# the windows.


# ============================================================ fields ====
def UF(key, label, typ='str', default='', opts=None, sub=None, hint=''):
    """typ: str int float bool choice list (comma separated) map (key=value
    lines) lines (one item per line) table (nested records, `sub` fields)."""
    return {'key': key, 'label': label, 'type': typ, 'default': default,
            'opts': opts, 'sub': sub, 'hint': hint}


SECURITIES = ('open', 'wpa2-psk', 'wpa3-sae', 'wpa2-wpa3',
              'wpa2-enterprise', 'wpa3-enterprise')
PLAYS = ('start', 'after', 'loop', 'clock', 'manual')

VLAN_FIELDS = [
    UF('id', 'VLAN id (1-4094)', 'int', 10),
    UF('name', 'Name', 'str', 'staff'),
    UF('subnet', 'Subnet', 'str', '192.168.10.0/24'),
    UF('gateway', 'Gateway', 'str', '', hint='blank = first address'),
    UF('router', 'Router (host name)', 'str', ''),
    UF('dhcp', 'DHCP server (name)', 'str', '', hint='blank = static'),
    UF('ssids', 'SSIDs', 'list', []),
    UF('isolated', 'Isolate clients', 'bool', False),
    UF('dmz', 'DMZ (public servers)', 'bool', False,
       hint='servers here may not open connections to the other VLANs; the '
            'Internet reaches them only through NAT port forwards'),
]
DHCP_FIELDS = [
    UF('name', 'Name', 'str', 'dhcp1'),
    UF('software', 'Software', 'choice', 'dnsmasq', DHCP_SERVERS),
    UF('node', 'Runs on (host)', 'str', ''),
    UF('vlan', 'VLAN (name)', 'str', '', hint='blank = untagged network'),
    UF('range', 'Range (first, last)', 'list', [],
       hint='blank = from the VLAN subnet, or without VLAN from the '
            'host\'s own network (from .100 up)'),
    UF('lease_s', 'Lease (s)', 'int', 3600),
    UF('gateway', 'Gateway', 'str', ''),
    UF('dns', 'DNS servers', 'list', []),
    UF('static', 'Static leases (MAC = IP)', 'map', {}),
]
FW_RULE_FIELDS = [
    UF('action', 'Action', 'choice', 'accept', ('accept', 'drop', 'reject')),
    UF('src', 'Source', 'str', 'any', hint='CIDR, node, vlan:<name>, any'),
    UF('dst', 'Destination', 'str', 'any'),
    UF('proto', 'Protocol', 'choice', 'any', ('any', 'tcp', 'udp', 'icmp')),
    UF('port', 'Port(s)', 'str', '', hint='53, 1000-2000, blank = any'),
    UF('comment', 'Comment', 'str', ''),
]
FIREWALL_FIELDS = [
    UF('node', 'Device', 'str', ''),
    UF('default', 'Default policy', 'choice', 'accept', ('accept', 'drop')),
    UF('rules', 'Rules (first match wins)', 'table', [], sub=FW_RULE_FIELDS),
    UF('banned', 'Banned IPs / CIDRs', 'list', []),
    UF('allowed', 'Allowed only (whitelist)', 'list', [],
      hint='non-empty = everything else dropped'),
]
AUTH_FIELDS = [
    UF('name', 'Name', 'str', 'corp-auth'),
    UF('kind', 'Service', 'choice', 'internal', ('internal', 'freeradius'),
      hint='internal = hostapd EAP server'),
    UF('node', 'RADIUS host', 'str', '', hint='freeradius only'),
    UF('database', 'Account database', 'str', 'auth/auth.json'),
    UF('secret_env', 'Secret env variable', 'str', 'RADIUS_SECRET',
      hint='the secret itself is never saved'),
]
SSID_FIELDS = [
    UF('ssid', 'SSID', 'str', 'Corp', hint='1-32 characters'),
    UF('bssid', 'BSSID', 'str', '',
       hint='radio MAC, e.g. 02:00:00:00:02:00; blank = automatic'),
    UF('vlan', 'VLAN (name)', 'str', ''),
    UF('security', 'Security', 'choice', 'wpa2-psk', SECURITIES),
    UF('passphrase', 'Passphrase', 'str', '',
       hint='WPA2 / WPA3 personal: 8-63 characters (saved in plain text)'),
    UF('auth', 'Auth service', 'str', '',
       hint='enterprise only: a name from Network settings > Auth services'),
    UF('eap', 'EAP method', 'choice', 'peap', ('peap', 'ttls', 'tls')),
    UF('hidden', 'Hidden', 'bool', False),
]
CRED_FIELDS = [
    UF('identity', 'Identity', 'str', '', hint='enterprise SSIDs only'),
    UF('password', 'Password', 'str', '',
       hint='WPA2 / WPA3 personal: the SSID passphrase (8-63 characters); '
            'enterprise: the account password. Saved in plain text'),
    UF('ssid', 'Preferred SSID', 'str', '',
       hint='set: only this SSID. Blank: the linked AP, then (auto-connect) '
            'any SSID in range it can join'),
    UF('auto', 'Auto-connect to what is in range', 'bool', True,
       hint='when not connected: the strongest SSID in range whose '
            'security the credentials fit, or an open one'),
    UF('manual', 'Connect only when told', 'bool', False,
       hint='on: the station never joins, roams or reconnects by itself; '
            'it joins when you use Connect / Associate with in the 3D '
            'viewer or force_connect() in the simulator API'),
]
CMD_FIELDS = [
    UF('when', 'When', 'choice', 'start', ('start', 'after_build')),
    UF('delay_s', 'Delay (s)', 'float', 0.0),
    UF('commands', 'Commands (one per line)', 'lines', []),
]
WAYPOINT_FIELDS = [
    UF('x', 'X (m)', 'float', 0.0), UF('y', 'Y (m)', 'float', 0.0),
    UF('z', 'Z (m)', 'float', 0.0),
    UF('pause_s', 'Pause (s)', 'float', 0.0),
    UF('at', 'Leave at (HH:MM)', 'str', '', hint='day/night only'),
]
ROUTINE_FIELDS = [
    UF('name', 'Name', 'str', 'r1'),
    UF('station', 'Station', 'str', ''),
    UF('speed_mps', 'Speed (m/s)', 'float', 1.2),
    UF('play', 'Play', 'choice', 'start', PLAYS),
    UF('after_s', 'After (s)', 'float', 0.0, hint='play = after'),
    UF('start_at', 'Start at (HH:MM)', 'str', '', hint='play = clock'),
    UF('repeat_days', 'Every simulated day', 'bool', False),
    UF('smooth', 'Smooth turns', 'bool', True,
       hint='curves instead of sharp corners'),
    UF('generated', 'Made by', 'choice', 'manual', ('manual', 'random')),
    UF('waypoints', 'Waypoints', 'table', [], sub=WAYPOINT_FIELDS),
]
DAYNIGHT_FIELDS = [
    UF('enabled', 'Day / night clock', 'bool', False),
    UF('start', 'Clock at start (HH:MM)', 'str', '08:00'),
    UF('speed', 'Sim seconds per real second', 'float', 60.0),
    UF('day_from', 'Day from', 'str', '07:00'),
    UF('night_from', 'Night from', 'str', '20:00'),
]
# top-level "connectivity": the startup validator (custom_gui.parse_options)
CONNECTIVITY_FIELDS = [
    UF('enabled', 'Check the network at startup', 'bool', True),
    UF('timeout', 'Time budget for the checks (s, max 120)', 'float', 20.0,
       hint='after the wait for Wi-Fi and DHCP; more devices need more'),
    UF('command_timeout', 'Per command (s)', 'float', 2.0),
    UF('max_pairs', 'Ping pairs at most', 'int', 64,
       hint='n endpoints make n x (n-1) pairs; e.g. 15 -> 210'),
]
ACCOUNT_FIELDS = [
    UF('identity', 'Identity', 'str', 'user@example.test',
       hint='e.g. alice@corp.test; one account per identity'),
    UF('password', 'Password', 'str', '',
       hint='saved in plain text in src/top/data/auth (local)'),
    UF('attributes', 'Attributes', 'map', {},
       hint='one per line: name = value\n(e.g. rank = 3, dept = sales)'),
]
RULE_FIELDS = [
    UF('name', 'Name', 'str', 'rule'),
    UF('when', 'All of (attr op value)', 'lines', [],
      hint='one per line, e.g. level >= 3'),
    UF('any', 'Any of (attr op value)', 'lines', []),
    UF('ssids', 'SSIDs', 'list', []),
    UF('vlan', 'VLAN (name)', 'str', ''),
    UF('allow', 'Allow', 'bool', True),
]

NAT_FORWARD_FIELDS = [
    UF('proto', 'Protocol', 'choice', 'tcp', ('tcp', 'udp')),
    UF('port', 'Public port(s)', 'str', '80', hint='80, or 8000-8010'),
    UF('to', 'Inside server (node or IP)', 'str', '',
       hint='usually a server in a DMZ VLAN'),
    UF('to_port', 'Inside port', 'str', '', hint='blank = the same port'),
    UF('comment', 'Comment', 'str', ''),
]
NAT_FIELDS = [
    UF('name', 'Name', 'str', 'nat1'),
    UF('router', 'Router (host)', 'str', '',
       hint='the host with the link to the Internet (cloud)'),
    UF('mode', 'Mode', 'choice', 'pat', ('pat', 'static', 'dynamic'),
       hint='pat: everyone shares one public address (overload); static: '
            '1 inside = 1 public; dynamic: inside takes a free address '
            'from the pool'),
    UF('inside', 'Inside networks', 'list', [],
       hint='CIDRs, vlan:<name> or node names; blank = every VLAN the '
            'router routes'),
    UF('outside', 'Outside interface', 'str', '',
       hint='blank = the router link to the Internet (cloud) host'),
    UF('public_ip', 'Public address (pat)', 'str', '',
       hint='blank = the outside interface address'),
    UF('pool', 'Public pool (dynamic)', 'list', [],
       hint='addresses or ranges: 198.51.100.10-198.51.100.20'),
    UF('static', 'Static map (inside = public)', 'map', {}),
    UF('forwards', 'Port forwards (PAT / DMZ)', 'table', [],
       sub=NAT_FORWARD_FIELDS),
]
# the icon a host gets for each item of a Network settings list
SECTION_ICONS = {
    'vlans': lambda r: 'svc_dmz' if r.get('dmz') else 'svc_router',
    'dhcp': lambda r: 'svc_dhcp',
    'firewalls': lambda r: 'svc_firewall',
    'auth': lambda r: 'svc_radius' if r.get('kind') == 'freeradius'
    else 'ap',
    'nat': lambda r: 'svc_nat',
}
SECTION_FIELDS = {'vlans': VLAN_FIELDS, 'dhcp': DHCP_FIELDS, 'nat': NAT_FIELDS,
                  'firewalls': FIREWALL_FIELDS, 'auth': AUTH_FIELDS,
                  'routines': ROUTINE_FIELDS}


def _scalar(text):
    """'3' -> 3, '2.5' -> 2.5, 'true' -> True, else the text."""
    t = text.strip()
    low = t.lower()
    if low in ('true', 'false'):
        return low == 'true'
    for cast in (int, float):
        try:
            return cast(t)
        except ValueError:
            pass
    return t


def to_text(f, v):
    t = f['type']
    if v is None:
        v = f['default']
    if t == 'bool':
        return bool(v)
    if t == 'list':
        return ', '.join(str(x) for x in v or [])
    if t == 'map':
        return '\n'.join('%s = %s' % (k, json.dumps(x) if not isinstance(
            x, str) else x) for k, x in (v or {}).items())
    if t == 'lines':
        return '\n'.join(' '.join(str(p) for p in x) if isinstance(
            x, (list, tuple)) else str(x) for x in v or [])
    if t == 'table':
        return '%d item%s' % (len(v or []), '' if len(v or []) == 1 else 's')
    return '' if v is None else str(v)


def from_text(f, text, key=None):
    """Widget value -> record value; raises ValueError with a message."""
    t = f['type']
    if t == 'bool':
        return bool(text)
    if t == 'table':
        return text                     # edited as a list already
    text = text if isinstance(text, str) else str(text)
    if t == 'int':
        return int(text.strip()) if text.strip() else None
    if t == 'float':
        return float(text.strip()) if text.strip() else None
    if t == 'list':
        return [s.strip() for s in text.split(',') if s.strip()]
    if t == 'map':
        out = {}
        for line in text.splitlines():
            if not line.strip():
                continue
            if '=' not in line:
                raise ValueError('%s: "%s" needs name = value'
                                 % (f['label'], line.strip()))
            k, v = line.split('=', 1)
            out[k.strip()] = _scalar(v) if f['key'] == 'attributes' \
                else v.strip()
        return out
    if t == 'lines':
        lines = [s.strip() for s in text.splitlines() if s.strip()]
        if f['key'] in ('when', 'any'):
            return [parse_condition(s) for s in lines]
        return lines
    return text.strip()


def parse_condition(text):
    """'level >= 3' -> ['level', '>=', 3]; 'dept in sales,hr' -> list."""
    parts = text.split(None, 2)
    if len(parts) != 3 or parts[1] not in AUTH_OPERATORS:
        raise ValueError('condition "%s": use <attribute> <op> <value>, op '
                         'one of %s' % (text, ' '.join(AUTH_OPERATORS)))
    a, op, v = parts
    if op in ('in', 'not_in'):
        return [a, op, [_scalar(x) for x in v.split(',') if x.strip()]]
    return [a, op, v if op == 'matches' else _scalar(v)]


def new_record(fields):
    return dict((f['key'], copy.deepcopy(f['default'])) for f in fields)


def compact(rec, fields):
    """Drop blank optional values so the JSON stays small."""
    out = {}
    keys = [f['key'] for f in fields]
    for k, v in rec.items():
        if v is None or v == '' or v == [] or v == {}:
            if k not in ('name', 'ssid', 'identity', 'commands', 'waypoints',
                         'rules'):
                continue
        out[k] = v
    return dict(sorted(out.items(), key=lambda kv: keys.index(kv[0])
                       if kv[0] in keys else len(keys)))


# ===================================================== editor model ====
def section(ed, key, default=None):
    """A top-level section kept in editor.meta['top'] (created on demand)."""
    top = ed.meta.setdefault('top', {})
    if key not in top:
        top[key] = copy.deepcopy([] if default is None else default)
    return top[key]


def set_section(ed, key, value):
    top = ed.meta.setdefault('top', {})
    if value in ([], {}, None):
        top.pop(key, None)
    else:
        top[key] = value


def node_x(n):
    return n['p'].get('_x') or {}


def set_node_x(n, key, value):
    x = n['p'].setdefault('_x', {})
    if value in ([], {}, None, ''):
        x.pop(key, None)
    else:
        x[key] = value
    if not x:
        n['p'].pop('_x', None)


def link_vlan(l):
    return ((l['p'].get('extra') or {}).get('x') or {}).get('vlan')


def set_link_vlan(l, port):
    ex = l['p'].setdefault('extra', {})
    x = ex.setdefault('x', {})
    if port:
        x['vlan'] = port
    else:
        x.pop('vlan', None)
    if not x:
        ex.pop('x', None)


def needs_port_vlan(kind_a, kind_b):
    """Wired link switch <-> host / AP / switch: ask which VLAN(s)."""
    ks = sorted((kind_a, kind_b))
    return 'switch' in ks and all(k in ('switch', 'host', 'ap') for k in ks)


def next_subnet(vlans):
    used = set(v.get('subnet') for v in vlans)
    for i in range(10, 250, 10):
        s = '192.168.%d.0/24' % i
        if s not in used:
            return s
    return '10.%d.0.0/24' % len(vlans)


def new_vlan(vlans, name=''):
    ids = set(v.get('id') for v in vlans)
    vid = next(i for i in range(10, 4095, 10) if i not in ids)
    subnet = next_subnet(vlans)
    net = ipaddress.ip_network(subnet)
    return {'id': vid, 'name': name or 'vlan%d' % vid, 'subnet': subnet,
            'gateway': str(net.network_address + 1)}


def ap_ssids(n):
    """The AP's SSIDs; the Inspector's single SSID when none is set yet."""
    lst = node_x(n).get('ssids')
    if lst:
        return lst
    sec = {'wpa2': 'wpa2-psk', 'wpa3': 'wpa3-sae', 'wpa': 'wpa2-psk'}.get(
        n['p'].get('encrypt') or '', 'open')
    out = {'ssid': n['p'].get('ssid') or n['name'] + '-ssid',
           'security': sec}
    if n['p'].get('passwd'):
        out['passphrase'] = n['p']['passwd']
    return [out]


# ======================================================== validation ====
def _check(v, typ, where, out):
    origin = typing.get_origin(typ)
    args = typing.get_args(typ)
    if origin is typing.Literal:
        if v not in args:
            out.append('%s: %r is not one of %s' % (where, v, ', '.join(
                map(str, args))))
    elif origin is typing.Union:
        errs = []
        for a in args:
            e = []
            _check(v, a, where, e)
            if not e:
                return
            errs = e
        out.extend(errs)
    elif origin in (list, typing.List):
        if not isinstance(v, list):
            out.append('%s: should be a list' % where)
        else:
            for i, x in enumerate(v):
                _check(x, args[0], '%s[%d]' % (where, i), out)
    elif origin in (dict, typing.Dict):
        if not isinstance(v, dict):
            out.append('%s: should be an object' % where)
        else:
            for k, x in v.items():
                _check(x, args[1], '%s.%s' % (where, k), out)
    elif isinstance(typ, type) and hasattr(typ, '__annotations__') and \
            hasattr(typ, '__total__'):      # TypedDict
        if not isinstance(v, dict):
            out.append('%s: should be an object' % where)
            return
        ann = typing.get_type_hints(typ)
        for k, x in v.items():
            if k in ann:
                _check(x, ann[k], '%s.%s' % (where, k), out)
            # unknown keys are allowed: the other side may add keys
    elif typ is float:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            out.append('%s: should be a number' % where)
    elif typ is int:
        if isinstance(v, bool) or not isinstance(v, int):
            out.append('%s: should be an integer' % where)
    elif typ in (str, bool):
        if not isinstance(v, typ):
            out.append('%s: should be %s' % (where, typ.__name__))


NODE_X_TYPES = {'ssids': typing.List[Ssid],
                'credentials': StationCredentials,
                'commands': DeviceCommands,
                'firewall': Firewall,
                'role': typing.Literal['cloud'],
                'uplink': bool,             # real Internet via the computer
                'uplink_dns': typing.List[str],   # its resolver's upstreams
                'ports': typing.List[DevicePort]}


def _all_nodes(nd):
    for key in ('accessPoints', 'stations', 'cars', 'hosts', 'switches',
                'controllers'):
        for e in nd.get(key) or []:
            yield key, e


def schema_problems(nd):
    """Problems in a normalized topology's new sections: types against
    contracts/schema.py, then the references between them."""
    out = []
    ann = typing.get_type_hints(TopologyExtras)
    for k in TOP_LEVEL_KEYS:
        if k in nd:
            _check(nd[k], ann[k], k, out)
    names = set()
    for key, e in _all_nodes(nd):
        names.add(e.get('name'))
        if 'x' in (e.get('params') or {}):
            out.append('%s: "x" belongs on the entry, not in params'
                       % e.get('name'))
        for k, v in (e.get('x') or {}).items():
            if k in NODE_X_TYPES:
                _check(v, NODE_X_TYPES[k], '%s.x.%s' % (e['name'], k), out)
    for i, l in enumerate(nd.get('links') or []):
        port = ((l.get('params') or {}).get('x') or {}).get('vlan')
        if port is not None:
            _check(port, PortVlan, 'links[%d].x.vlan' % i, out)
    if out:
        return out
    return out + name_problems(nd) + _reference_problems(nd, names) + \
        dhcp_device_conflicts(nd)


def station_problems(nd):
    """[(level, text, device name)]: stations that will not join or get an
    address, and VLAN traffic that will not reach its host."""
    out = []
    names = set(s['ssid'] for s, _ in ssid_records(nd))
    links = nd.get('links') or []
    for e in (nd.get('stations') or []) + (nd.get('cars') or []):
        nm = e['name']
        cred = (e.get('x') or {}).get('credentials') or {}
        linked = any(l.get('type') == 'wifi' and l.get('node1') == nm
                     for l in links)
        if cred.get('ssid') and cred['ssid'] not in names:
            out.append(('bad', '%s: preferred SSID "%s" is on no AP.'
                        % (nm, cred['ssid']), nm))
            continue
        rec, ap = station_ssid(nd, e)
        if rec is None:
            if not linked and (cred.get('password') or cred.get('identity')):
                out.append(('bad', '%s: its credentials fit no SSID (no '
                            'passphrase matches and no open SSID).' % nm, nm))
            continue
        sec = rec.get('security') or 'open'
        pw = cred.get('password')
        if sec in PERSONAL and pw and pw != rec.get('passphrase'):
            out.append(('bad', '%s: password differs from the passphrase of '
                        '"%s" on %s: it will not connect.'
                        % (nm, rec['ssid'], ap), nm))
        if sec.endswith('enterprise') and not cred.get('identity'):
            out.append(('bad', '%s: "%s" is enterprise: set an identity and '
                        'password (Device settings > Credentials).'
                        % (nm, rec['ssid']), nm))
        if (e.get('params') or {}).get('ip') and rec.get('vlan') in \
                dhcp_vlan_names(nd):
            out.append(('info', '%s has a static IP: it will not ask DHCP '
                        'on VLAN %s.' % (nm, rec['vlan']), nm))
    for v in nd.get('vlans') or []:
        for s in v.get('ssids') or []:
            if s not in names:
                out.append(('warn', 'VLAN %s lists SSID "%s", which is on no '
                            'AP.' % (v.get('name'), s), None))
    # tagged Wi-Fi traffic reaches a host only through an access port
    used = set(s.get('vlan') for s, _ in ssid_records(nd) if s.get('vlan'))
    servers = dict((d.get('name'), d.get('node')) for d in nd.get('dhcp') or [])
    hosts = set(h['name'] for h in nd.get('hosts') or [])
    for v in nd.get('vlans') or []:
        if v.get('name') not in used:
            continue
        for host in set([v.get('router'), servers.get(v.get('dhcp'))]) & hosts:
            cables = [l for l in links if l.get('type') == 'wired' and
                      host in (l.get('node1'), l.get('node2'))]
            if cables and not any(((l.get('params') or {}).get('x') or {})
                                  .get('vlan') for l in cables):
                out.append(('warn', '%s serves VLAN %s but its cable is '
                            'untagged: Wi-Fi traffic of that VLAN arrives '
                            'tagged and is dropped. Redraw the cable and '
                            'choose access, VLAN %s.' % (host, v['name'],
                                                         v['name']), host))
    return out


def name_problems(nd):
    """Device names Mininet cannot turn into interface names."""
    out = []
    for _, e in _all_nodes(nd):
        nm = str(e.get('name') or '')
        if not NAME_RE.match(nm):
            out.append('%s: bad name: %s' % (nm or '?', NAME_RULE))
    return out


def _reference_problems(nd, names):
    out = []
    vlans = nd.get('vlans') or []
    vnames = set()
    ids = set()
    for v in vlans:
        nm = v.get('name', '?')
        if nm in vnames:
            out.append('VLAN name %s is used twice' % nm)
        vnames.add(nm)
        if not 1 <= int(v.get('id', 0)) <= 4094:
            out.append('VLAN %s: id must be 1-4094' % nm)
        if v.get('id') in ids:
            out.append('VLAN id %s is used twice' % v.get('id'))
        ids.add(v.get('id'))
        try:
            net = ipaddress.ip_network(v['subnet'], strict=False) \
                if v.get('subnet') else None
        except ValueError:
            out.append('VLAN %s: bad subnet %s' % (nm, v['subnet']))
            net = None
        if net and v.get('gateway'):
            try:
                if ipaddress.ip_address(v['gateway']) not in net:
                    out.append('VLAN %s: gateway %s is outside %s'
                               % (nm, v['gateway'], net))
            except ValueError:
                out.append('VLAN %s: bad gateway %s' % (nm, v['gateway']))
        if v.get('router') and v['router'] not in names:
            out.append('VLAN %s: router %s does not exist' % (nm, v['router']))
    dnames = set(d.get('name') for d in nd.get('dhcp') or [])
    for v in vlans:
        if v.get('dhcp') and v['dhcp'] not in dnames:
            out.append('VLAN %s: DHCP server %s does not exist'
                       % (v.get('name'), v['dhcp']))
    by_vlan = dict((v.get('name'), v) for v in vlans)
    for d in nd.get('dhcp') or []:
        nm = d.get('name', '?')
        if d.get('node') and d['node'] not in names:
            out.append('DHCP %s: host %s does not exist' % (nm, d['node']))
        if d.get('vlan') and d['vlan'] not in vnames:
            out.append('DHCP %s: VLAN %s does not exist' % (nm, d['vlan']))
        rng = d.get('range') or []
        if rng and len(rng) != 2:
            out.append('DHCP %s: range needs first and last address' % nm)
        sub = (by_vlan.get(d.get('vlan')) or {}).get('subnet')
        for ip in rng:
            try:
                if sub and ipaddress.ip_address(ip) not in \
                        ipaddress.ip_network(sub, strict=False):
                    out.append('DHCP %s: %s is outside %s' % (nm, ip, sub))
            except ValueError:
                out.append('DHCP %s: bad address %s' % (nm, ip))
    anames = set(a.get('name') for a in nd.get('auth') or [])
    for a in nd.get('auth') or []:
        if a.get('kind') == 'freeradius' and a.get('node') not in names:
            out.append('auth %s: FreeRADIUS needs an existing host'
                       % a.get('name'))
    for _, e in _all_nodes(nd):
        for s in (e.get('x') or {}).get('ssids') or []:
            where = '%s / %s' % (e['name'], s.get('ssid'))
            sec = s.get('security', 'open')
            if s.get('vlan') and s['vlan'] not in vnames:
                out.append('%s: VLAN %s does not exist' % (where, s['vlan']))
            if sec.endswith('enterprise') and s.get('auth') not in anames:
                out.append('%s: enterprise security needs an auth service'
                           % where)
            if sec in ('wpa2-psk', 'wpa3-sae', 'wpa2-wpa3') and \
                    not 8 <= len(s.get('passphrase') or '') <= 63:
                out.append('%s: the passphrase needs 8 characters or more (63 at most)'
                           % where)
    for f in nd.get('firewalls') or []:
        if f.get('node') not in names:
            out.append('firewall: device %s does not exist' % f.get('node'))
    for r in nd.get('routines') or []:
        if r.get('station') not in names:
            out.append('routine %s: station %s does not exist'
                       % (r.get('name'), r.get('station')))
        if r.get('play') == 'clock' and not r.get('start_at'):
            out.append('routine %s: play at clock time needs "start at"'
                       % r.get('name'))
    return out


# ============================================== auth database (stub) ====
AUTH_OPERATORS = ('==', '!=', '>', '>=', '<', '<=', 'in', 'not_in',
                  'contains', 'matches')


class JsonAuthDB(object):
    """Fallback for contracts/authdb.py until D1's authdb.py lands: the
    editing half only (the simulator decides logins)."""

    def __init__(self, path):
        self.path = path
        self.data = {'version': 1, 'accounts': [], 'rules': [],
                     'default': {'allow': False}}
        self.load()

    def load(self):
        try:
            with open(self.path) as fh:
                self.data.update(json.load(fh))
        except (OSError, ValueError):
            pass

    def save(self):
        makedirs_owned(os.path.dirname(self.path))
        atomic_write(self.path, json.dumps(self.data, indent=2) + '\n')

    def accounts(self):
        return self.data['accounts']

    def add_account(self, identity, password, attributes=None):
        self.remove_account(identity)
        self.data['accounts'].append({'identity': identity,
                                      'password': password,
                                      'attributes': dict(attributes or {})})

    def update_account(self, identity, **changes):
        for a in self.data['accounts']:
            if a['identity'] == identity:
                a.update(changes)

    def remove_account(self, identity):
        self.data['accounts'] = [a for a in self.data['accounts']
                                 if a['identity'] != identity]

    def rules(self):
        return self.data['rules']

    def set_rules(self, rules):
        self.data['rules'] = list(rules)


def open_auth_db(data_dir, rel='auth/auth.json'):
    path = rel if os.path.isabs(rel) else os.path.join(data_dir, rel)
    try:
        return open_db(path)
    except (ImportError, NotImplementedError):
        return JsonAuthDB(path)


# ========================================================= routines ====
def walls_of(ed):
    return list(ed.walls.values())


def bounds_of(ed, margin=3.0):
    xs, ys = [0.0], [0.0]
    for n in ed.nodes.values():
        xs.append(n['xyz'][0])
        ys.append(n['xyz'][1])
    for w in ed.walls.values():
        r = (float(w['length']) + float(w['thickness'])) / 2
        xs += [w['x'] - r, w['x'] + r]
        ys += [w['y'] - r, w['y'] + r]
    return (min(xs) - margin, min(ys) - margin, max(xs) + margin,
            max(ys) + margin)


def plan_waypoints(points, walls, bounds):
    """Manual clicks -> wall-free waypoints (each leg through plan_path).
    Pauses and clock times stay on the clicked points."""
    out = []
    for i, wp in enumerate(points):
        p = (wp['x'], wp['y'], wp.get('z', 0.0))
        if out:
            prev = out[-1]
            leg = plan_path((prev['x'], prev['y'], prev.get('z', 0.0)),
                                   p, walls, bounds)
            if not leg:
                raise ValueError('no wall-free path to point %d' % (i + 1))
            for q in leg[1:-1]:
                out.append({'x': round(q[0], 3), 'y': round(q[1], 3),
                            'z': round(q[2], 3)})
        out.append(dict(wp))
    return out


def random_waypoints(start, walls, bounds, legs=4, seed=None):
    pts = random_routine(start, walls, legs, bounds, seed=seed)
    return [{'x': round(p[0], 3), 'y': round(p[1], 3), 'z': round(p[2], 3)}
            for p in pts]


def routine_of(ed, name):
    for r in section(ed, 'routines'):
        if r.get('station') == name:
            return r
    return None


def routine_path(r, start=None, walls=()):
    """Points the station walks through (start -> waypoints), sampled;
    with rounded turns unless the routine turns smoothing off (the same
    curves as the simulation, custom_gui.smooth_corners)."""
    wps = r.get('waypoints') or []
    pts = [(w['x'], w['y'], w.get('z', 0.0)) for w in wps]
    off = 0
    if start is not None:
        pts.insert(0, tuple(start))
        off = 1
    if len(pts) < 2:
        return pts
    if r.get('smooth', True) is not False:
        keep = set(i + off for i, w in enumerate(wps)
                   if w.get('pause_s') or w.get('at'))
        pts, _ = smooth_corners(pts, keep, walls)
    step = max(0.25, path_length(pts) / 200)
    return sample(pts, step, 1.0)


def draw_routine(ed, nid):
    """Draws the path the selected station would take (its routine)."""
    n = ed.nodes.get(nid)
    if not n or n['kind'] not in ('sta', 'car'):
        return
    r = routine_of(ed, n['name'])
    if not r:
        return
    pts = routine_path(r, n['xyz'], walls_of(ed))
    if len(pts) < 2:
        return
    cv = ed.canvas
    xy = []
    for p in pts:
        sx, sy, _ = ed.project(*p)
        xy += [sx, sy]
    import sys
    col = getattr(sys.modules[type(ed).__module__], 'C', {}).get(
        'sta', '#e8a33d')
    cv.create_line(*xy, fill=col, width=2, dash=(6, 3), arrow='last')
    for w in r.get('waypoints') or []:
        sx, sy, _ = ed.project(w['x'], w['y'], w.get('z', 0.0))
        cv.create_oval(sx - 3, sy - 3, sx + 3, sy + 3, outline=col)


# ================================================================ Tk ====
def _tk():
    import tkinter as tk
    from tkinter import ttk, messagebox, simpledialog
    return tk, ttk, messagebox, simpledialog


PERSONAL = ('wpa2-psk', 'wpa3-sae', 'wpa2-wpa3')
SECRET_KEYS = ('password', 'passphrase')     # masked in forms
MAC_RE = re.compile(r'^([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$')


def _ssid_record_problems(r):
    out = []
    ssid = r.get('ssid') or ''
    if not 1 <= len(ssid.encode('utf-8')) <= 32:
        out.append('SSID: 1-32 characters (now %d).' % len(ssid))
    sec = r.get('security') or 'open'
    pw = r.get('passphrase') or ''
    if sec in PERSONAL and not 8 <= len(pw) <= 63:
        out.append('Passphrase: %s needs 8-63 characters (now %d).'
                   % (sec, len(pw)))
    if sec.endswith('enterprise') and not r.get('auth'):
        out.append('Auth service: %s needs one (Network settings > Auth '
                   'services).' % sec)
    if r.get('bssid') and not MAC_RE.match(r['bssid']):
        out.append('BSSID: a MAC address like 02:00:00:00:02:00, or blank.')
    return out


def _vlan_record_problems(r):
    out = []
    try:
        if not 1 <= int(r.get('id') or 0) <= 4094:
            out.append('VLAN id: 1-4094.')
    except (TypeError, ValueError):
        out.append('VLAN id: a number 1-4094.')
    if not r.get('name'):
        out.append('Name: required (SSIDs and DHCP refer to it).')
    net = None
    if r.get('subnet'):
        try:
            net = ipaddress.ip_network(r['subnet'], strict=False)
        except ValueError:
            out.append('Subnet: like 192.168.10.0/24.')
    if net and r.get('gateway'):
        try:
            if ipaddress.ip_address(r['gateway']) not in net:
                out.append('Gateway: must be inside %s.' % net)
        except ValueError:
            out.append('Gateway: an IP address, or blank.')
    return out


def _dhcp_record_problems(r):
    out = []
    if not r.get('name'):
        out.append('Name: required (VLANs refer to it).')
    if not r.get('node'):
        out.append('Runs on: the host that runs the server.')
    rng = r.get('range') or []
    if rng and len(rng) != 2:
        out.append('Range: first and last address, e.g. '
                   '192.168.1.10, 192.168.1.99.')
    for ip in rng:
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            out.append('Range: %s is not an IP address.' % ip)
    return out


def _nat_record_problems(r):
    out = []
    if not r.get('router'):
        out.append('Router: the host with the link to the Internet.')
    mode = r.get('mode') or 'pat'
    if mode == 'dynamic' and not r.get('pool'):
        out.append('Public pool: needed in dynamic mode.')
    if mode == 'static' and not r.get('static'):
        out.append('Static map: needed in static mode (inside = public).')
    for ip in [r.get('public_ip')] + list((r.get('static') or {}).values()):
        if ip:
            try:
                ipaddress.ip_address(ip)
            except ValueError:
                out.append('%s is not an IP address.' % ip)
    for f in r.get('forwards') or []:
        if not f.get('to'):
            out.append('Port forward %s/%s: set the inside server.'
                       % (f.get('proto', 'tcp'), f.get('port', '')))
        for p in (f.get('port'), f.get('to_port')):
            if p and not re.fullmatch(r'\d{1,5}(-\d{1,5})?', str(p)):
                out.append('Port %s: a number or a range (8000-8010).' % p)
    return out


def _account_record_problems(r):
    out = []
    if not (r.get('identity') or '').strip():
        out.append('Identity: required (the login name, e.g. '
                   'alice@corp.test).')
    if not r.get('password'):
        out.append('Password: required (what the station sends to log in).')
    return out


def _cred_record_problems(r):
    pw = r.get('password') or ''
    if pw and not r.get('identity') and not 8 <= len(pw) <= 63:
        return ['Password: a WPA2 / WPA3 passphrase needs 8-63 characters '
                '(now %d). For an enterprise account, fill in the identity '
                'too.' % len(pw)]
    return []


def record_problems(fields, rec):
    """Problems of one record, by the field list it was edited with."""
    for fl, fn in ((SSID_FIELDS, _ssid_record_problems),
                   (VLAN_FIELDS, _vlan_record_problems),
                   (DHCP_FIELDS, _dhcp_record_problems),
                   (NAT_FIELDS, _nat_record_problems),
                   (CRED_FIELDS, _cred_record_problems),
                   (ACCOUNT_FIELDS, _account_record_problems)):
        if fields is fl:
            return fn(rec)
    return []


class RecordForm(object):
    """Modal form for one record. result = the new record or None."""

    def __init__(self, parent, title, fields, rec):
        tk, ttk, self.mb, _ = _tk()
        self.fields, self.rec = fields, copy.deepcopy(rec)
        self.result = None
        top = self.top = tk.Toplevel(parent)
        top.title(title)
        top.transient(parent)
        body = ttk.Frame(top, padding=10)
        body.pack(fill='both', expand=True)
        self.vars = {}
        for i, f in enumerate(fields):
            ttk.Label(body, text=f['label']).grid(row=i, column=0,
                                                  sticky='nw', pady=2)
            v = self.rec.get(f['key'])
            t = f['type']
            if t == 'bool':
                var = tk.BooleanVar(value=to_text(f, v))
                w = ttk.Checkbutton(body, variable=var)
            elif t == 'choice':
                var = tk.StringVar(value=to_text(f, v))
                w = ttk.Combobox(body, textvariable=var, width=28,
                                 values=list(f['opts']), state='readonly')
            elif t in ('map', 'lines'):
                # styled like the one-line fields (ttk.Entry)
                w = tk.Text(body, width=34, height=4, font=FONT,
                            bg=C['surface2'], fg=C['text'],
                            insertbackground=C['text'],
                            selectbackground=C['accent'],
                            selectforeground=C['on_accent'], relief='flat',
                            borderwidth=0, highlightthickness=1,
                            highlightbackground=C['border'],
                            highlightcolor=C['focus'], padx=4, pady=3,
                            wrap='none', undo=True)
                w.insert('1.0', to_text(f, v))
                # Tab moves to the next field, as in the others
                w.bind('<Tab>', lambda e: (e.widget.tk_focusNext().focus(),
                                           'break')[1])
                w.bind('<Shift-Tab>', lambda e: (
                    e.widget.tk_focusPrev().focus(), 'break')[1])
                var = w
            elif t == 'table':
                var = [copy.deepcopy(v or [])]
                w = ttk.Button(body, text='Edit %s (%s)...' % (
                    f['label'].lower(), to_text(f, var[0])))
                w.config(command=lambda f=f, var=var, w=w: self._table(
                    f, var, w))
            else:
                var = tk.StringVar(value=to_text(f, v))
                if f['key'] in SECRET_KEYS:      # typed, not shown
                    w = ttk.Frame(body)
                    e = ttk.Entry(w, textvariable=var, width=24, show='•')
                    e.pack(side='left', fill='x', expand=True)
                    shown = tk.BooleanVar(value=False)
                    ttk.Checkbutton(w, text='show', variable=shown,
                                    command=lambda e=e, s=shown: e.configure(
                                        show='' if s.get() else '•')).pack(
                        side='left', padx=(6, 0))
                else:
                    w = ttk.Entry(body, textvariable=var, width=30)
            w.grid(row=i, column=1, sticky='we', pady=2)
            if f['hint']:
                ttk.Label(body, text=f['hint'], foreground='gray').grid(
                    row=i, column=2, sticky='w', padx=6)
            self.vars[f['key']] = var
        bar = ttk.Frame(top, padding=(10, 0, 10, 10))
        bar.pack(fill='x')
        ttk.Button(bar, text='OK', command=self.ok).pack(side='right')
        ttk.Button(bar, text='Cancel', command=top.destroy).pack(
            side='right', padx=6)
        top.bind('<Escape>', lambda e: top.destroy())
        top.grab_set()
        top.wait_window()

    def _table(self, f, var, button):
        dlg = TableDialog(self.top, f['label'], f['sub'], var[0])
        if dlg.result is not None:
            var[0] = dlg.result
            button.config(text='Edit %s (%s)...' % (f['label'].lower(),
                                                    to_text(f, var[0])))

    def ok(self):
        rec = dict(self.rec)
        try:
            for f in self.fields:
                var = self.vars[f['key']]
                if f['type'] in ('map', 'lines'):
                    raw = var.get('1.0', 'end')
                elif f['type'] == 'table':
                    raw = var[0]
                else:
                    raw = var.get()
                rec[f['key']] = from_text(f, raw)
        except ValueError as e:
            self.mb.showerror('Check the values', str(e), parent=self.top)
            return
        probs = record_problems(self.fields, rec)
        if probs:                       # anything that will not work: say so
            self.mb.showerror('This will not work', '\n'.join(probs),
                              parent=self.top)
            return
        self.result = compact(rec, self.fields)
        self.top.destroy()


class Table(object):
    """List of records in a Treeview with Add / Edit / Delete / Up / Down."""

    def __init__(self, parent, fields, rows, on_change=None, columns=None,
                 new=None, extra_buttons=(), icon_for=None):
        tk, ttk, _, _ = _tk()
        self.fields, self.rows = fields, rows
        self.on_change, self.new = on_change, new
        self.icon_for = icon_for          # row -> icon kind (draw_icon)
        self.frame = ttk.Frame(parent)
        cols = columns or [f['key'] for f in fields[:4]]
        self.cols = cols
        self.icons = None
        if icon_for:                      # the icon each item gives a host
            self.icons = tk.Canvas(self.frame, width=42, bg=C['bg'],
                                   highlightthickness=0)
            self.icons.pack(side='left', fill='y')
            ttk.Style().configure('Icons.Treeview', rowheight=26)
        self.tv = ttk.Treeview(self.frame, columns=cols, show='headings',
                               height=8, selectmode='browse',
                               style='Icons.Treeview' if icon_for
                               else 'Treeview')
        if icon_for:
            def scrolled(*a):
                self.frame.after_idle(self.draw_icons)
            self.tv.configure(yscrollcommand=scrolled)
            self.tv.bind('<Configure>', lambda e: self.frame.after_idle(
                self.draw_icons))
        fm = dict((f['key'], f) for f in fields)
        for c in cols:
            self.tv.heading(c, text=fm[c]['label'])
            self.tv.column(c, width=120, stretch=True)
        self.tv.pack(side='left', fill='both', expand=True)
        self.tv.bind('<Double-1>', lambda e: self.edit())
        bar = ttk.Frame(self.frame)
        bar.pack(side='left', fill='y', padx=6)
        for text, fn in (('Add', self.add), ('Edit', self.edit),
                         ('Delete', self.delete), ('Up', lambda: self.move(-1)),
                         ('Down', lambda: self.move(1))) + tuple(extra_buttons):
            ttk.Button(bar, text=text, command=fn, width=14).pack(
                fill='x', pady=1)
        self.refresh()

    def refresh(self):
        fm = dict((f['key'], f) for f in self.fields)
        self.tv.delete(*self.tv.get_children())
        for i, r in enumerate(self.rows):
            self.tv.insert('', 'end', iid=str(i), values=[
                str(to_text(fm[c], r.get(c))).replace('\n', '; ')
                for c in self.cols])
        if self.icons is not None:
            self.frame.after_idle(self.draw_icons)

    def draw_icons(self):
        """Next to each row, the icon its host gets on the map."""
        cv = self.icons
        if cv is None or not cv.winfo_exists():
            return
        cv.delete('all')
        dy = self.tv.winfo_y() - cv.winfo_y()
        for i, r in enumerate(self.rows):
            box = self.tv.bbox(str(i))
            if not box:
                continue                   # scrolled out of view
            try:
                kind = self.icon_for(r)
            except Exception:
                kind = None
            if kind:
                draw_icon(cv, kind, 21, dy + box[1] + box[3] / 2 + 1,
                          ow=C['outline'], s=0.75)

    def index(self):
        s = self.tv.selection()
        return int(s[0]) if s else None

    def changed(self):
        self.refresh()
        if self.on_change:
            self.on_change(self.rows)

    def add(self):
        rec = self.new() if self.new else new_record(self.fields)
        dlg = RecordForm(self.frame, 'Add', self.fields, rec)
        if dlg.result is not None:
            self.rows.append(dlg.result)
            self.changed()
            self.tv.selection_set(str(len(self.rows) - 1))

    def edit(self):
        i = self.index()
        if i is None:
            return
        dlg = RecordForm(self.frame, 'Edit', self.fields,
                         dict(new_record(self.fields), **self.rows[i]))
        if dlg.result is not None:
            self.rows[i] = dlg.result
            self.changed()
            self.tv.selection_set(str(i))

    def delete(self):
        i = self.index()
        if i is not None:
            del self.rows[i]
            self.changed()

    def move(self, d):
        i = self.index()
        if i is None or not 0 <= i + d < len(self.rows):
            return
        self.rows[i], self.rows[i + d] = self.rows[i + d], self.rows[i]
        self.changed()
        self.tv.selection_set(str(i + d))


class TableDialog(object):
    """Modal list editor (nested tables: firewall rules, waypoints)."""

    def __init__(self, parent, title, fields, rows):
        tk, ttk, _, _ = _tk()
        self.result = None
        rows = copy.deepcopy(rows)
        top = tk.Toplevel(parent)
        top.title(title)
        top.transient(parent)
        Table(top, fields, rows).frame.pack(fill='both', expand=True,
                                            padx=10, pady=10)
        bar = ttk.Frame(top, padding=(10, 0, 10, 10))
        bar.pack(fill='x')

        def ok():
            self.result = rows
            top.destroy()
        ttk.Button(bar, text='OK', command=ok).pack(side='right')
        ttk.Button(bar, text='Cancel', command=top.destroy).pack(
            side='right', padx=6)
        top.grab_set()
        top.wait_window()


class NetworkSettings(object):
    """Network > Network settings: every top-level section in tabs."""

    def __init__(self, ed, tab=None):
        tk, ttk, self.mb, self.sd = _tk()
        self.ed = ed
        top = self.top = tk.Toplevel(ed.root)
        top.title('Network settings')
        top.transient(ed.root)            # never behind the editor
        nb = self.nb = ttk.Notebook(top)
        nb.pack(fill='both', expand=True, padx=8, pady=8)
        self.pages = {}

        def page(title, key, fields, columns, **kw):
            fr = ttk.Frame(nb, padding=8)
            nb.add(fr, text=title)
            rows = section(ed, key)
            t = Table(fr, fields, rows, columns=columns,
                      on_change=lambda r, k=key: self.changed(k, r),
                      icon_for=SECTION_ICONS.get(key), **kw)
            t.frame.pack(fill='both', expand=True)
            self.pages[key] = (fr, t)
            return t

        page('VLANs', 'vlans', VLAN_FIELDS,
             ['id', 'name', 'subnet', 'gateway', 'dhcp'],
             new=lambda: dict(new_record(VLAN_FIELDS),
                              **new_vlan(section(ed, 'vlans'))))
        page('DHCP', 'dhcp', DHCP_FIELDS,
             ['name', 'software', 'node', 'vlan', 'range'])
        page('Firewalls', 'firewalls', FIREWALL_FIELDS,
             ['node', 'default', 'rules', 'banned'])
        page('Auth services', 'auth', AUTH_FIELDS,
             ['name', 'kind', 'node', 'database'])
        page('NAT / PAT', 'nat', NAT_FIELDS,
             ['name', 'router', 'mode', 'inside', 'forwards'])
        self.routines = page(
            'Routines', 'routines', ROUTINE_FIELDS,
            ['name', 'station', 'play', 'waypoints'],
            extra_buttons=(('Random walk...', self.gen_random),
                           ('Pick on map...', self.pick_on_map),
                           ('Plan around walls', self.replan)))
        ttk.Label(self.pages['routines'][0], foreground='gray', text=(
            'No numbers needed: with no routine selected, Pick on map... '
            'asks for the station, then click rooms on the map (walls are '
            'avoided); Esc or right-click ends. Play = loop repeats it. '
            'Random walk... makes a path inside the building.')
            , wraplength=560, justify='left').pack(anchor='w', pady=(6, 0))
        self._daynight(nb)
        self._validation(nb)
        self._accounts(nb)
        bar = ttk.Frame(top, padding=(8, 0, 8, 8))
        bar.pack(fill='x')
        ttk.Button(bar, text='Check', command=self.check).pack(side='left')
        ttk.Button(bar, text='Close', command=self.close).pack(side='right')
        top.protocol('WM_DELETE_WINDOW', self.close)
        if tab in self.pages:
            nb.select(self.pages[tab][0])

    def changed(self, key, rows):
        self.ed.meta.setdefault('top', {})[key] = rows   # the live list
        self.ed.changed()

    def close(self):
        for key in SECTION_FIELDS:         # drop empty sections
            if not (self.ed.meta.get('top') or {}).get(key):
                (self.ed.meta.get('top') or {}).pop(key, None)
        self.ed.pick_cb = None
        self.top.destroy()

    def check(self):
        probs = schema_problems(self.ed_normalized())
        if probs:
            self.mb.showwarning('Network settings', '\n'.join(probs[:30]),
                                parent=self.top)
        else:
            self.mb.showinfo('Network settings', 'No problem found.',
                             parent=self.top)

    def ed_normalized(self):
        import sys
        mod = sys.modules[type(self.ed).__module__]
        return mod.doc_to_normalized(self.ed.to_doc())

    # -- day / night: one record
    def _daynight(self, nb):
        tk, ttk, _, _ = _tk()
        fr = ttk.Frame(nb, padding=8)
        nb.add(fr, text='Day / night')
        dn = (self.ed.meta.get('top') or {}).get('daynight') or {}
        self.dn_label = ttk.Label(fr, text=self._dn_text(dn), justify='left')
        self.dn_label.pack(anchor='w')

        def edit():
            cur = dict(new_record(DAYNIGHT_FIELDS),
                       **((self.ed.meta.get('top') or {}).get('daynight')
                          or {}))
            dlg = RecordForm(self.top, 'Day / night', DAYNIGHT_FIELDS, cur)
            if dlg.result is not None:
                set_section(self.ed, 'daynight', dlg.result)
                self.dn_label.config(text=self._dn_text(dlg.result))
                self.ed.changed()
        ttk.Button(fr, text='Edit...', command=edit).pack(anchor='w', pady=6)

    def _validation(self, nb):
        """Startup validation options (top-level "connectivity")."""
        tk, ttk, _, _ = _tk()
        fr = ttk.Frame(nb, padding=8)
        nb.add(fr, text='Validation')
        cur = (self.ed.meta.get('top') or {}).get('connectivity') or {}
        self.cv_label = ttk.Label(fr, text=self._cv_text(cur),
                                  justify='left')
        self.cv_label.pack(anchor='w')

        def edit():
            old = (self.ed.meta.get('top') or {}).get('connectivity') or {}
            rec = dict(new_record(CONNECTIVITY_FIELDS), **old)
            dlg = RecordForm(self.top, 'Startup validation',
                             CONNECTIVITY_FIELDS, rec)
            if dlg.result is None:
                return
            new = dict(old, **dlg.result)
            try:                            # the same check the simulator runs
                parse_options({'connectivity': new})
            except ValueError as e:
                self.mb.showerror('Startup validation', str(e))
                return
            set_section(self.ed, 'connectivity', new)
            self.cv_label.config(text=self._cv_text(new))
            self.ed.changed()
        ttk.Button(fr, text='Edit...', command=edit).pack(anchor='w', pady=6)

    @staticmethod
    def _cv_text(cv):
        if cv.get('enabled') is False:
            return 'Startup validation: off'
        return ('Startup validation: on. Budget %g s, %g s per command, '
                'at most %d ping pairs.' % (
                    cv.get('timeout', 20), cv.get('command_timeout', 2),
                    cv.get('max_pairs', 64)))

    @staticmethod
    def _dn_text(dn):
        if not dn.get('enabled'):
            return 'Day / night clock: off'
        return ('Clock starts at %s, %g sim s per real s.\nDay from %s, '
                'night from %s.' % (dn.get('start', '08:00'),
                                    dn.get('speed', 60),
                                    dn.get('day_from', '07:00'),
                                    dn.get('night_from', '20:00')))

    # -- account database (authdb.py)
    def _accounts(self, nb):
        tk, ttk, _, _ = _tk()
        import sys
        data_dir = getattr(sys.modules[type(self.ed).__module__],
                           'DATA_DIR', '.')
        fr = ttk.Frame(nb, padding=8)
        nb.add(fr, text='Accounts')
        # the database the network's auth service uses (Auth services tab),
        # not always the default auth/auth.json
        rel = next((a.get('database') for a in section(self.ed, 'auth')
                    if a.get('database')), 'auth/auth.json')
        try:
            self.db = db = open_auth_db(data_dir, rel)
        except OSError as e:             # e.g. left root-owned by a run
            self.db = None
            ttk.Label(fr, text='The accounts file cannot be read:\n%s\n\n'
                      'A simulation (run as root) may have created it. Fix:'
                      '\n    sudo chown -R $USER %s' % (
                          e, os.path.join(data_dir, 'auth')),
                      justify='left').pack(anchor='w', pady=12)
            return
        ttk.Label(fr, text='Database: %s (local, not in Git)' % db.path,
                  foreground='gray').pack(anchor='w')
        accts = [dict(a) for a in db.accounts()]
        rules = [dict(r, when=r.get('when') or [], any=r.get('any') or [])
                 for r in db.rules()]

        def save_accounts(rows):
            for a in list(db.accounts()):
                db.remove_account(a['identity'])
            for a in rows:
                db.add_account(a['identity'], a.get('password', ''),
                               a.get('attributes') or {})
            db.save()

        def save_rules(rows):
            db.set_rules([compact(r, RULE_FIELDS) for r in rows])
            db.save()
        ttk.Label(fr, text='Accounts').pack(anchor='w', pady=(6, 0))
        Table(fr, ACCOUNT_FIELDS, accts, on_change=save_accounts,
              columns=['identity', 'attributes']).frame.pack(
            fill='both', expand=True)
        ttk.Label(fr, text='Access rules (first match decides)').pack(
            anchor='w', pady=(6, 0))
        Table(fr, RULE_FIELDS, rules, on_change=save_rules,
              columns=['name', 'when', 'ssids', 'vlan', 'allow']).frame.pack(
            fill='both', expand=True)

    # -- routine generator
    def _routine(self):
        i = self.routines.index()
        if i is None:
            self.mb.showinfo('Routines', 'Select a routine first.',
                             parent=self.top)
            return None, None
        return i, self.routines.rows[i]

    def _station(self, r):
        for n in self.ed.nodes.values():
            if n['name'] == r.get('station') and n['kind'] in ('sta', 'car'):
                return n
        self.mb.showerror('Routines', 'Set the routine\'s station to an '
                          'existing station or car.', parent=self.top)
        return None

    def gen_random(self):
        i, r = self._routine()
        n = r and self._station(r)
        if not n:
            return
        legs = self.sd.askinteger('Random walk', 'Number of legs:',
                                  initialvalue=4, minvalue=1, maxvalue=50,
                                  parent=self.top)
        if not legs:
            return
        wps = random_waypoints(tuple(n['xyz']), walls_of(self.ed),
                               bounds_of(self.ed), legs)
        r = dict(r, waypoints=wps[1:], generated='random')
        self.routines.rows[i] = r
        self.routines.changed()

    def replan(self):
        i, r = self._routine()
        n = r and self._station(r)
        if not n:
            return
        start = {'x': n['xyz'][0], 'y': n['xyz'][1], 'z': n['xyz'][2]}
        try:
            wps = plan_waypoints([start] + list(r.get('waypoints') or []),
                                 walls_of(self.ed), bounds_of(self.ed))
        except ValueError as e:
            self.mb.showerror('Routines', str(e), parent=self.top)
            return
        self.routines.rows[i] = dict(r, waypoints=wps[1:])
        self.routines.changed()

    def _new_routine(self):
        """Pick on map with no routine selected: make one for a station
        (no numbers to type: the points come from clicks on the map)."""
        names = [n['name'] for n in self.ed.nodes.values()
                 if n['kind'] in ('sta', 'car')]
        if not names:
            self.mb.showinfo('Routines', 'Add a station first.',
                             parent=self.top)
            return None, None
        have = set(r.get('station') for r in self.routines.rows)
        free = [x for x in names if x not in have] or names
        name = self.sd.askstring(
            'Pick on map', 'Station that walks (%s):' % ', '.join(names),
            initialvalue=free[0], parent=self.top)
        if not name:
            return None, None
        name = name.strip()
        if name not in names:
            self.mb.showerror('Routines', 'No station named %r.' % name,
                              parent=self.top)
            return None, None
        r = dict(new_record(ROUTINE_FIELDS), name='walk_%s' % name,
                 station=name, speed_mps=1.0, play='loop', waypoints=[])
        self.routines.rows.append(r)
        self.routines.changed()
        i = len(self.routines.rows) - 1
        self.routines.tv.selection_set(str(i))
        return i, r

    def pick_on_map(self):
        if self.routines.index() is None:
            i, r = self._new_routine()
        else:
            i, r = self._routine()
        n = r and self._station(r)
        if not n:
            return
        z = n['xyz'][2]
        start = {'x': n['xyz'][0], 'y': n['xyz'][1], 'z': z}
        clicked = []
        ed = self.ed

        def on_pick(x, y):
            clicked.append({'x': round(x, 2), 'y': round(y, 2), 'z': z})
            try:
                wps = plan_waypoints([start] + clicked, walls_of(ed),
                                     bounds_of(ed))
            except ValueError as e:
                clicked.pop()
                ed.say('!  %s' % e)
                return
            self.routines.rows[i] = dict(r, waypoints=wps[1:],
                                         generated='manual')
            self.routines.changed()
            ed.say('Point %d added. Keep clicking; Esc or right-click ends.'
                   % len(clicked))
        ed.pick_cb, ed.pick_z = on_pick, z
        ed.select(('node', n['id']), quiet=True)
        ed.say('Click the ground to add points to %s\'s path (walls are '
               'avoided). Esc or right-click ends.' % n['name'])
        self.top.lower()


class FixupProgress(object):
    """Loading bar shown while an older project file is fixed up."""

    def __init__(self, parent):
        tk, ttk, _, _ = _tk()
        top = self.top = tk.Toplevel(parent)
        top.title('Opening an older project')
        top.transient(parent)
        top.resizable(False, False)
        fr = ttk.Frame(top, padding=16)
        fr.pack(fill='both', expand=True)
        ttk.Label(fr, text='Fixing up old markups and data in the project '
                  'file...', font=FONT_BOLD).pack(anchor='w')
        self.bar = ttk.Progressbar(fr, length=360, mode='determinate',
                                   maximum=100)
        self.bar.pack(fill='x', pady=8)
        self.text = ttk.Label(fr, text='', foreground='gray')
        self.text.pack(anchor='w')
        top.update()

    def step(self, fraction, text):
        try:
            self.bar['value'] = 100 * fraction
            self.text.config(text=text)
            self.top.update()
            time.sleep(0.12)                 # readable, not a flash
        except Exception:
            pass

    def close(self):
        try:
            self.top.destroy()
        except Exception:
            pass


def raise_window(top):
    """Show a dialog in front, focused (also when it was minimized)."""
    try:
        top.deiconify()
        top.lift()
        top.focus_force()
    except Exception:                     # closed meanwhile
        pass


class DeviceSettings(object):
    """Device settings: SSIDs (AP), credentials (station / car), preplanned
    commands (every configurable device)."""

    def __init__(self, ed, nid):
        tk, ttk, self.mb, _ = _tk()
        self.ed, n = ed, ed.nodes[nid]
        self.n = n
        top = self.top = tk.Toplevel(ed.root)
        top.title('%s settings' % n['name'])
        # above the editor: without this the window manager may open it
        # behind a maximized editor, and the click seems to do nothing
        top.transient(ed.root)
        nb = ttk.Notebook(top)
        nb.pack(fill='both', expand=True, padx=8, pady=8)
        if n['kind'] == 'ap':
            fr = ttk.Frame(nb, padding=8)
            nb.add(fr, text='SSIDs')
            ssids = copy.deepcopy(ap_ssids(n))
            Table(fr, SSID_FIELDS, ssids,
                  columns=['ssid', 'bssid', 'vlan', 'security'],
                  on_change=self.set_ssids).frame.pack(fill='both',
                                                       expand=True)
            ttk.Label(fr, text='The first SSID is also the AP\'s main '
                      'SSID (Inspector).', foreground='gray').pack(
                anchor='w')
        if n['kind'] in ('sta', 'car'):
            fr = ttk.Frame(nb, padding=8)
            nb.add(fr, text='Credentials')
            self.cred_label = ttk.Label(fr, text=self._cred_text())
            self.cred_label.pack(anchor='w')
            ttk.Button(fr, text='Edit...', command=self.edit_creds).pack(
                anchor='w', pady=6)
            ttk.Button(fr, text='Routine...', command=lambda: (
                NetworkSettings(ed, 'routines'))).pack(anchor='w')
        if n['kind'] != 'ctrl':           # Ethernet ports (cables only)
            fr = ttk.Frame(nb, padding=8)
            nb.add(fr, text='Ports')
            self.ports = ports_of(ed, nid)
            Table(fr, PORT_FIELDS, self.ports,
                  columns=['label', 'speed', 'enabled'],
                  on_change=self.set_ports,
                  new=lambda: {'label': '', 'speed': '1000',
                               'enabled': True}).frame.pack(
                fill='both', expand=True)
            self.ports_note = ttk.Label(
                fr, foreground='gray', text='Ports eth%d and up, in this '
                'order. Wi-Fi uses the radio, never a port. A cable runs at '
                'the slower of its two ports.' % port_base(n))
            self.ports_note.pack(anchor='w')
            fr = ttk.Frame(nb, padding=8)
            nb.add(fr, text='Commands')
            cmds = node_x(n).get('commands')
            rows = [cmds] if isinstance(cmds, dict) else []
            Table(fr, CMD_FIELDS, rows, columns=['when', 'delay_s',
                                                 'commands'],
                  on_change=self.set_cmds).frame.pack(fill='both',
                                                      expand=True)
            ttk.Label(fr, text='One block per device (schema '
                      'DeviceCommands): the first row is saved.',
                      foreground='gray').pack(anchor='w')
        ttk.Button(top, text='Close', command=top.destroy).pack(
            side='right', padx=8, pady=(0, 8))
        raise_window(top)

    def _edit(self):
        self.ed.push_undo()

    def set_ssids(self, rows):
        self._edit()
        set_node_x(self.n, 'ssids', copy.deepcopy(rows))
        if rows:                            # keep the Inspector's SSID in step
            self.n['p']['ssid'] = rows[0].get('ssid', self.n['p'].get('ssid'))
        self.ed.changed()

    def set_ports(self, rows):
        """Ports changed. A port with a cable cannot disappear: unplug the
        cable first, as on real hardware."""
        n = self.n
        top = max(used_ports(self.ed, n['id']) or [-1]) - port_base(n) + 1
        if len(rows) < top:
            self.mb.showwarning('Ports', 'Port eth%d still has a cable: '
                                'remove or move the cable first.'
                                % (port_base(n) + top - 1), parent=self.top)
            rows.extend({'label': '', 'speed': '1000', 'enabled': True}
                        for _ in range(top - len(rows)))
        self._edit()
        set_node_x(n, 'ports', copy.deepcopy(rows))
        self.ed.changed()
        self.ed.redraw()

    def set_cmds(self, rows):
        self._edit()
        set_node_x(self.n, 'commands', copy.deepcopy(rows[0]) if rows
                   else None)
        self.ed.changed()

    def _cred_text(self):
        c = node_x(self.n).get('credentials') or {}
        if not c:
            return ('No credentials: auto-connects to open SSIDs in range.')
        return 'Identity %s, preferred SSID %s, auto-connect %s' % (
            c.get('identity') or '-', c.get('ssid') or 'none',
            'off' if c.get('auto', True) is False else 'on')

    def edit_creds(self):
        cur = dict(new_record(CRED_FIELDS),
                   **(node_x(self.n).get('credentials') or {}))
        dlg = RecordForm(self.top, 'Credentials', CRED_FIELDS, cur)
        if dlg.result is not None:
            self._edit()
            set_node_x(self.n, 'credentials', dlg.result)
            self.cred_label.config(text=self._cred_text())
            self.ed.changed()


# ------------------------------------------------- ports of a cable ----
# Only cables use ports: Wi-Fi, ad-hoc and mesh links never do. A device
# has DEFAULT_PORTS identical Ethernet ports unless its settings list
# more (x.ports: speed, enabled, label), like a real switch or NIC.
DEFAULT_PORTS = 5
PORT_SPEEDS = (10, 100, 1000, 2500, 10000)      # Mb/s, real Ethernet rates
PORT_FIELDS = [
    {'key': 'label', 'label': 'Label', 'type': 'str', 'default': '',
     'opts': None, 'sub': None,
     'hint': 'what it is for (uplink, wan...); blank = eth<n>'},
    {'key': 'speed', 'label': 'Speed (Mb/s)', 'type': 'choice',
     'default': '1000', 'opts': tuple(str(v) for v in PORT_SPEEDS),
     'sub': None, 'hint': 'a cable runs at the slower of its two ports'},
    {'key': 'enabled', 'label': 'Enabled', 'type': 'bool', 'default': True,
     'opts': None, 'sub': None,
     'hint': 'off = shut down: the cable stays, the link is down'},
]


def port_base(n):
    """First Ethernet port number of a device, as Mininet / Mininet-WiFi
    number them: hosts from 0, switches from 1, and the radios of APs and
    stations come first (ap1-wlan1 is port 1, so its cables start at 2)."""
    kind = n['kind']
    wl = int(n['p'].get('wlans') or 1) if kind in ('ap', 'sta', 'car') \
        else 0
    return {'switch': 1, 'ap': 1 + wl, 'sta': wl, 'car': wl}.get(kind, 0)


def device_ports(n):
    """The device's ports: [{'label', 'speed', 'enabled'}], DEFAULT_PORTS
    identical ones unless its settings say otherwise."""
    ports = (n['p'].get('_x') or {}).get('ports')
    if ports:
        return ports
    return [{'label': '', 'speed': '1000', 'enabled': True}
            for _ in range(DEFAULT_PORTS)]


def ports_of(ed, nid):
    """The device's ports, extended with default ones up to the highest
    port a cable uses: files from before ports (0.7.2) can have more
    cables on a switch than the 5 default ports."""
    n = ed.nodes[nid]
    ports = [dict(p) for p in device_ports(n)]
    users = port_users(ed, nid)
    top = max(users) - port_base(n) + 1 if users else 0
    while len(ports) < top:
        ports.append({'label': '', 'speed': '1000', 'enabled': True})
    return ports


def link_ports(l):
    """(port on a, name on a, port on b, name on b); None = automatic."""
    ex = l['p'].get('extra') or {}
    return (ex.get('port1'), ex.get('intfName1'), ex.get('port2'),
            ex.get('intfName2'))


# ------------------------------------------------ cable shapes ----
# A cable (wired link) may have bend points: it then runs in steps from one
# device through each bend to the other, or, when "curve" is on, along a
# smooth curve through them. Saved as the link's "route" (editor only: the
# simulation ignores it).
def set_cable_route(l, bends, curve):
    if bends or curve:
        l['route'] = {'bends': [[round(float(c), 3) for c in b]
                                for b in bends], 'curve': bool(curve)}
    else:
        l.pop('route', None)


def set_link_ports(l, p1, n1, p2, n2):
    ex = l['p'].setdefault('extra', {})
    for k, v in (('port1', p1), ('intfName1', n1), ('port2', p2),
                 ('intfName2', n2)):
        if v is None or v == '':
            ex.pop(k, None)
        else:
            ex[k] = v


def port_users(ed, nid, skip=None):
    """{port number: (link id, the device at the other end)}."""
    out = {}
    for l in ed.links.values():
        if l['kind'] != 'wired' or l['id'] == skip:
            continue
        p1, _, p2, _ = link_ports(l)
        if l['a'] == nid and p1 is not None:
            out[int(p1)] = (l['id'], ed.nodes[l['b']]['name'])
        if l['b'] == nid and p2 is not None:
            out[int(p2)] = (l['id'], ed.nodes[l['a']]['name'])
    return out


def used_ports(ed, nid, skip=None):
    return set(port_users(ed, nid, skip))


def free_port(ed, nid, skip=None):
    """The first free enabled port, else the first free one, else None."""
    n = ed.nodes[nid]
    used = used_ports(ed, nid, skip)
    b = port_base(n)
    ports = ports_of(ed, nid)
    for want_enabled in (True, False):
        for i, pc in enumerate(ports):
            if b + i not in used and (bool(pc.get('enabled', True)) or
                                      not want_enabled):
                return b + i
    return None


def port_label(node_name, port, name):
    """How a cable end is shown: its name ("wan") or eth<port>."""
    if name:
        n = str(name)
        return n[len(node_name) + 1:] if n.startswith(node_name + '-') else n
    return 'auto' if port is None else 'eth%d' % int(port)


def fix_ports(ed, nid):
    """Give the automatic cable ends of a device the numbers Mininet would
    (in cable order), so chosen and automatic ports never collide."""
    for l in sorted(ed.links.values(), key=lambda l: l['id']):
        if l['kind'] != 'wired':
            continue
        p1, n1, p2, n2 = link_ports(l)
        if l['a'] == nid and p1 is None:
            set_link_ports(l, free_port(ed, nid) or port_base(ed.nodes[nid]),
                           n1, p2, n2)
        elif l['b'] == nid and p2 is None:
            set_link_ports(l, p1, n1, free_port(ed, nid) or
                           port_base(ed.nodes[nid]), n2)


def draw_port_glyph(cv, x, y, state):
    """RJ45 socket: free (green), used (grey), shut down (red),
    radio (no cable: an antenna)."""
    if state == 'radio':
        cv.create_line(x, y + 7, x, y - 4, fill=C['muted'], width=2)
        for r in (4, 7):
            cv.create_arc(x - r, y - 4 - r, x + r, y - 4 + r, start=45,
                          extent=90, style='arc', outline=C['muted'])
        return
    col = {'free': '#16a34a', 'used': '#64748b', 'down': '#dc2626'}[state]
    cv.create_rectangle(x - 9, y - 7, x + 9, y + 7, fill=col,
                        outline=C['outline'])
    cv.create_rectangle(x - 6, y - 4, x + 6, y + 3, fill='#111418',
                        outline='')
    cv.create_rectangle(x - 3, y + 3, x + 3, y + 5, fill='#111418',
                        outline='')
    for i in range(4):                           # contacts
        cv.create_line(x - 4.5 + i * 3, y - 4, x - 4.5 + i * 3, y - 1,
                       fill='#facc15')
    if state == 'down':
        cv.create_line(x - 9, y + 7, x + 9, y - 7, fill='#ffffff', width=2)


def pick_port(ed, nid, title, skip=None, current=None):
    """Ask which port of a device a cable plugs into. Lists every port
    with its icon, speed and what is connected; used ports cannot be
    chosen (one cable per port), radios are shown but take no cable.
    Returns (port number, interface name or None) or None (cancelled)."""
    tk, ttk, mb, _ = _tk()
    n = ed.nodes[nid]
    fix_ports(ed, nid)
    users = port_users(ed, nid, skip)
    b = port_base(n)
    rows = []
    if n['kind'] in ('ap', 'sta', 'car'):
        for w in range(int(n['p'].get('wlans') or 1)):
            nm = '%s-wlan%d' % (n['name'], w + (1 if n['kind'] == 'ap'
                                                else 0))
            rows.append(('radio', None, nm, 'Wi-Fi radio: no cable'))
    ports = ports_of(ed, nid)
    for i, pc in enumerate(ports):
        num = b + i
        lab = pc.get('label') or ''
        speed = '%s Mb/s' % pc.get('speed', '1000')
        if num in users:
            st, note = 'used', '%s, to %s' % (speed, users[num][1])
        elif not pc.get('enabled', True):
            st, note = 'down', '%s, shut down' % speed
        else:
            st, note = 'free', speed
        rows.append((st, num, 'eth%d%s' % (num, '  (%s)' % lab if lab
                                           else ''), note))
    top = tk.Toplevel(ed.root)
    top.title(title)
    top.transient(ed.root)
    fr = ttk.Frame(top, padding=10)
    fr.pack(fill='both', expand=True)
    ttk.Label(fr, text=title, font=FONT_BOLD).pack(anchor='w')
    ttk.Label(fr, text='Click a free port. Device settings > Ports adds '
              'ports or changes their speed.', foreground='gray').pack(
                  anchor='w', pady=(0, 6))
    RH = 30
    cv = tk.Canvas(fr, width=380, height=RH * len(rows) + 4, bg=C['bg'],
                   highlightthickness=0)
    cv.pack(fill='both', expand=True)
    box = {'sel': None, 'res': None}
    default = current if current is not None else free_port(ed, nid, skip)

    def draw():
        cv.delete('all')
        for i, (st, num, name, note) in enumerate(rows):
            y = 2 + i * RH + RH / 2
            if num is not None and num == box['sel']:
                cv.create_rectangle(0, y - RH / 2 + 1, 380, y + RH / 2 - 1,
                                    fill=C['halo'], outline=C['ap'])
            draw_port_glyph(cv, 18, y, st)
            muted = st in ('used', 'radio')
            cv.create_text(40, y, text=name, anchor='w',
                           fill=C['muted'] if muted else C['text'],
                           font=(FONT[0], 10, 'bold'))
            cv.create_text(370, y, text=note, anchor='e',
                           fill=C['muted'] if muted else C['text'],
                           font=(FONT[0], 9))

    def at(e):
        i = int((e.y - 2) // RH)
        return rows[i] if 0 <= i < len(rows) else None

    def click(e):
        r = at(e)
        if r and r[0] in ('free', 'down'):
            box['sel'] = r[1]
            draw()

    def ok(e=None):
        if box['sel'] is None:
            return
        pc = ports[box['sel'] - b]
        lab = (pc.get('label') or '').strip()
        name = None
        if lab and re.fullmatch(r'[A-Za-z0-9_.]+', lab):
            name = ('%s-%s' % (n['name'], lab))[:15]   # e.g. r1-wan
        box['res'] = (box['sel'], name)
        top.destroy()
    box['sel'] = default
    draw()
    cv.bind('<Button-1>', click)
    cv.bind('<Double-Button-1>', lambda e: (click(e), ok()))
    bar = ttk.Frame(fr)
    bar.pack(fill='x', pady=(8, 0))
    ttk.Button(bar, text='Use this port', command=ok).pack(side='right')
    ttk.Button(bar, text='Cancel', command=top.destroy).pack(
        side='right', padx=6)
    if default is None:
        ttk.Label(bar, text='No free port: add one in Device settings.',
                  foreground='#dc2626').pack(side='left')
    top.bind('<Return>', ok)
    top.bind('<Escape>', lambda e: top.destroy())
    top.grab_set()
    top.wait_window()
    return box['res']


def ask_ports(ed, lid):
    """Change the ports of an existing cable: one picker per end."""
    l = ed.links[lid]
    p1, n1, p2, n2 = link_ports(l)
    a = pick_port(ed, l['a'], 'Port on %s' % ed.nodes[l['a']]['name'],
                  skip=lid, current=p1)
    if a is None:
        return
    b = pick_port(ed, l['b'], 'Port on %s' % ed.nodes[l['b']]['name'],
                  skip=lid, current=p2)
    if b is None:
        return
    ed.push_undo()
    set_link_ports(l, a[0], a[1] or n1 if a[0] == p1 else a[1],
                   b[0], b[1] or n2 if b[0] == p2 else b[1])
    ed.msg = 'Cable %s %s - %s %s.' % (
        ed.nodes[l['a']]['name'], port_label(ed.nodes[l['a']]['name'],
                                             *link_ports(l)[:2]),
        ed.nodes[l['b']]['name'], port_label(ed.nodes[l['b']]['name'],
                                             *link_ports(l)[2:]))
    ed.changed()
    ed.redraw()


def port_problems(nd):
    """[(level, text, device)]: two cables on the same port of a device."""
    out, seen = [], {}
    for l in nd.get('links') or []:
        if l.get('type') != 'wired':
            continue
        p = l.get('params') or {}
        for node, port, name in ((l.get('node1'), p.get('port1'),
                                  p.get('intfName1')),
                                 (l.get('node2'), p.get('port2'),
                                  p.get('intfName2'))):
            for key in (('#', port) if port is not None else None,
                        ('@', name) if name else None):
                if key is None:
                    continue
                other = seen.setdefault((node, key), l)
                if other is not l:
                    out.append(('bad', '%s: two cables on port %s.' % (
                        node, name or 'eth%s' % port), node))
    return out


def ask_port_vlan(ed, lid):
    """After a wired link switch <-> host / AP / switch: pick or create a
    VLAN (access) or trunk VLANs. Cancel = untagged."""
    tk, ttk, mb, _ = _tk()
    l = ed.links[lid]
    na, nb_ = ed.nodes[l['a']], ed.nodes[l['b']]
    if not needs_port_vlan(na['kind'], nb_['kind']):
        return
    vlans = section(ed, 'vlans')
    trunk = na['kind'] == nb_['kind'] == 'switch' or 'ap' in (
        na['kind'], nb_['kind'])
    top = tk.Toplevel(ed.root)
    top.title('VLAN for %s - %s' % (na['name'], nb_['name']))
    top.transient(ed.root)
    fr = ttk.Frame(top, padding=10)
    fr.pack(fill='both', expand=True)
    mode = tk.StringVar(value='trunk' if trunk else 'access')
    ttk.Label(fr, text='Port mode').grid(row=0, column=0, sticky='w')
    ttk.Combobox(fr, textvariable=mode, values=['access', 'trunk'],
                 state='readonly', width=10).grid(row=0, column=1,
                                                  sticky='w')
    ttk.Label(fr, text='VLAN(s)').grid(row=1, column=0, sticky='nw')
    lb = tk.Listbox(fr, selectmode='extended', height=6, exportselection=0)
    lb.grid(row=1, column=1, sticky='we')

    def fill():
        lb.delete(0, 'end')
        for v in vlans:
            lb.insert('end', '%s  (id %s, %s)' % (v.get('name'), v.get('id'),
                                                 v.get('subnet', '')))
    fill()

    def create():
        dlg = RecordForm(top, 'New VLAN', VLAN_FIELDS,
                         dict(new_record(VLAN_FIELDS), **new_vlan(vlans)))
        if dlg.result is not None:
            vlans.append(dlg.result)
            fill()
            lb.selection_set('end')
    ttk.Button(fr, text='New VLAN / subnet...', command=create).grid(
        row=2, column=1, sticky='w', pady=4)

    def ok():
        sel = [vlans[i] for i in lb.curselection()]
        if sel:
            ed.push_undo()
            if mode.get() == 'access':
                set_link_vlan(l, {'mode': 'access', 'vlan': int(sel[0]['id'])})
            else:
                set_link_vlan(l, {'mode': 'trunk', 'trunks': sorted(
                    int(v['id']) for v in sel)})
            ed.msg = 'Port %s - %s: %s %s.' % (
                na['name'], nb_['name'], mode.get(),
                ', '.join(v['name'] for v in sel))
        if not vlans:
            (ed.meta.get('top') or {}).pop('vlans', None)
        top.destroy()
        ed.changed()

    def untagged():
        if not vlans:
            (ed.meta.get('top') or {}).pop('vlans', None)
        top.destroy()
    bar = ttk.Frame(top, padding=(10, 0, 10, 10))
    bar.pack(fill='x')
    ttk.Button(bar, text='OK', command=ok).pack(side='right')
    ttk.Button(bar, text='Untagged', command=untagged).pack(side='right',
                                                           padx=6)
    top.protocol('WM_DELETE_WINDOW', untagged)
    top.grab_set()
    top.wait_window()


def link_vlan_text(l):
    p = link_vlan(l)
    if not p:
        return 'untagged'
    if p.get('mode') == 'access':
        return 'access VLAN %s' % p.get('vlan')
    return 'trunk %s' % ','.join(str(v) for v in p.get('trunks') or [])


# ============================================================ templates ===
_RES = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(
    __file__)), '..', 'resources'))


def _office():
    with open(os.path.join(_RES, 'office_baseline.json')) as fh:
        return json.load(fh)


def _enterprise_office():
    """Office + staff / guest VLANs, WPA3-Enterprise for staff (hostapd
    EAP, accounts in the auth DB), WPA3-SAE for guests, DHCP on the router,
    a firewall that keeps guests away from staff. A fresh guest passphrase
    each time (no secret in any tracked file)."""
    import secrets
    nd = _office()
    nd['vlans'] = [
        {'id': 10, 'name': 'staff', 'subnet': '192.168.10.0/24',
         'gateway': '192.168.10.1', 'router': 'h1', 'dhcp': 'dhcp-staff',
         'ssids': ['Corp-Staff']},
        {'id': 20, 'name': 'guest', 'subnet': '192.168.20.0/24',
         'gateway': '192.168.20.1', 'router': 'h1', 'dhcp': 'dhcp-guest',
         'ssids': ['Corp-Guest'], 'isolated': True}]
    nd['dhcp'] = [
        {'name': 'dhcp-staff', 'software': 'dnsmasq', 'node': 'h1',
         'vlan': 'staff', 'range': ['192.168.10.100', '192.168.10.199'],
         'lease_s': 3600},
        {'name': 'dhcp-guest', 'software': 'dnsmasq', 'node': 'h1',
         'vlan': 'guest', 'range': ['192.168.20.100', '192.168.20.199'],
         'lease_s': 1800}]
    nd['firewalls'] = [{'node': 'h1', 'default': 'accept', 'rules': [
        {'action': 'drop', 'src': 'vlan:guest', 'dst': 'vlan:staff',
         'proto': 'any', 'comment': 'guests never reach staff'}]}]
    nd['auth'] = [{'name': 'corp', 'kind': 'internal',
                   'database': 'auth/auth.json'}]
    guest_pw = 'guest-' + secrets.token_urlsafe(6)
    for e in nd['accessPoints']:
        e.setdefault('x', {})['ssids'] = [
            {'ssid': 'Corp-Staff', 'vlan': 'staff',
             'security': 'wpa3-enterprise', 'auth': 'corp', 'eap': 'peap'},
            {'ssid': 'Corp-Guest', 'vlan': 'guest', 'security': 'wpa3-sae',
             'passphrase': guest_pw}]
        e['params']['ssid'] = 'Corp-Staff'
    for i, e in enumerate(nd['stations']):
        e.setdefault('x', {})['credentials'] = (
            {'ssid': 'Corp-Guest', 'password': guest_pw} if i % 3 == 2 else
            {'ssid': 'Corp-Staff', 'identity': 'user%d@corp.test' % (i + 1),
             'password': ''})
    for l in nd['links']:
        if l.get('type') == 'wired':
            l.setdefault('params', {})['x'] = {'vlan': {
                'mode': 'trunk', 'trunks': [10, 20]}}
    return nd


def _wall(name, x, y, length, rot, z, height, group, loss=10.0,
          thickness=0.2):
    return {'name': name, 'material': 'concrete', 'loss': loss,
            'thick_mult': 0.0, 'color': '#9c9a94', 'height': height,
            'z': z, 'length': length, 'thickness': thickness,
            'rotation': rot, 'x': x, 'y': y, 'locked': False,
            'group': group, 'ref_thickness': 0.2}


def _two_floors():
    """Two floors: walls of the upper floor start at z = 3 m."""
    nd = {'format': 'mininet-wifi-topology', 'schema': 'normalized',
          'network': {'mininet_wifi': {'ipBase': '10.0.0.0/8',
                                       'noise_th': -91},
                      'wmediumd': False, 'interference': False,
                      'propagation': {'model': 'logDistance', 'exp': 3}},
          'accessPoints': [], 'stations': [], 'hosts': [], 'switches': [],
          'controllers': [], 'cars': [], 'links': [], 'start': {},
          'walls': []}
    for f, z in enumerate((0.0, 3.0)):
        ap = 'ap%d' % (f + 1)
        nd['accessPoints'].append({'name': ap, 'band': '2.4', 'params': {
            'ssid': 'Building', 'mode': 'g', 'channel': '1' if f else '6',
            'range': 30, 'failMode': 'standalone',
            'position': '15,10,%g' % (z + 2.5)}})
        nd['start'][ap] = []
        for i, x in enumerate((5, 25)):
            n = 2 * f + i + 1
            nd['stations'].append({'name': 'sta%d' % n, 'params': {
                'ip': '10.0.0.%d/8' % n,
                'position': '%d,15,%g' % (x, z + 1)}})
        for name, x, y, length, rot, h in (('outer_n', 15, 20, 30, 0, 3.0),
                                           ('outer_s', 15, 0, 30, 0, 3.0),
                                           ('room', 15, 10, 20, 90, 2.6)):
            nd['walls'].append(_wall('f%d_%s' % (f, name), x, y, length,
                                     rot, z, h, 'floor %d' % f))
    nd['walls'].append(_wall('slab', 15, 10, 30, 0, 2.9, 0.25, 'floor 1',
                             loss=15.0, thickness=20))
    nd['links'] = [{'type': 'wired', 'node1': 'ap1', 'node2': 'ap2',
                    'params': {}}]
    return nd


TEMPLATES = [
    ('blank', 'Blank network', None),
    ('office', 'Office: 4 APs, roaming, walls on a floor plan', _office),
    ('enterprise', 'Office with VLANs, WPA3-Enterprise staff and WPA3 '
     'guest Wi-Fi, DHCP, firewall', _enterprise_office),
    ('floors', 'Two floors: walls extruded from z = 0 and z = 3 m',
     _two_floors),
]


def template(key):
    """Normalized topology of a template (None for blank)."""
    for k, _, fn in TEMPLATES:
        if k == key:
            return fn() if fn else None
    raise KeyError(key)


if __name__ == '__main__':
    main(sys.argv[1:])
