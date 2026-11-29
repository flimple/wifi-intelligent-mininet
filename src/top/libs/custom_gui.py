#!/usr/bin/env python3
"""
custom_gui.py  -  interactive 3D viewer for Mininet-WiFi  (version 4)

No matplotlib. Pure Tkinter (comes with Python: sudo apt install python3-tk).
Pictures need Pillow (sudo apt install python3-pil python3-pil.imagetk).

What you get
  - 3D view you can rotate, pan and zoom, plus a flat top view
  - Word-like ribbon (View / Show / Packets / Tools), collapsible
    (button on the right, double-click a tab, or Ctrl+F1), dark mode
  - Drag any device to move it, and Mininet-WiFi moves it too (Shift +
    drag: height). Devices can never be dragged inside a wall
  - Every device of the editor: access points, stations, cars, hosts,
    switches, controllers; AP badges with the number of connected devices
  - Wireless connections as animated radio waves (colour = RSSI simulated
    by Mininet-WiFi), ad-hoc / mesh groups, cables, control links
  - Live packets: dots travel along the links at the rate the interfaces
    really send (read from /proc, no shell commands), with speed
    (real time ... 0.05x, paused) and multiplier settings
  - Walls and pictures from a custom_edit.py file (camera modes, picture
    adjustments). Locked walls / pictures are fixed; unlocked ones can be
    dragged (moving a wall updates the simulated wall losses)
  - Tooltips: basic or advanced (everything the editor shows: radio,
    addressing, walls on the path, traffic...), and wall tooltips with
    the connections that cross each wall
  - Devices list in a git-graph style: go to a device, see its details,
    change the AP of a station, open its terminal (xterm)
  - Live config (Tools tab / devices list): change range, tx power,
    antenna, channel, mode, IP, position and tc (bandwidth, delay, jitter,
    loss) of a running device, for testing - nothing is saved
  - CLI terminal (Tools tab, C): a Mininet CLI inside the viewer; commands
    run in the Mininet process and their output is shown in the window
  - Show / hide the links (Show tab); options are kept in
    profile/gui.ini next to this file; the camera starts where the editor
    left it (topology 'view'), View > Save view writes it back to the file

Bridge with custom_edit.py
  The editor saves a JSON file (normalized or custom format). Devices are
  created in YOUR script (net.addStation(...) etc.); the viewer only takes
  the non-device elements from the file:

      gui = WifiGUI(net)
      gui.load_json('topo.json')      # walls + pictures (+ wall losses)
      ...
      net.build()
      gui.start()

  load_json(path, apply_walls=True, fill_positions=True)
      apply_walls     make Mininet-WiFi subtract the walls' dB loss from
                      its RSSI (works without wmediumd and with wmediumd
                      SNR mode; wmediumd interference mode ignores walls).
                      Call load_json BEFORE net.build() for this to count
                      from the first association.
      fill_positions  devices of the file that have no position in your
                      net (controllers, usually) are drawn where the
                      editor placed them
  It also compares the device names of the file with your net and lists
  the differences in the status bar.
  load_layout(dict) does the same from data already in memory
  ({'walls': [...], 'pictures': [...]}), used by scripts the editor exports.

  WifiGUI(net, theme=None, exit_on_close=True)
      theme          'light' / 'dark' (None = last used)
      exit_on_close  closing the window (or typing exit in its CLI
                     terminal) sends "exit" to the Mininet CLI of your
                     script, so the rest of it (gui.stop(), net.stop())
                     runs and everything closes
  gui.wait()         blocks until the window is closed (for scripts that
                     do not use the Mininet CLI)

Mouse & keys
  drag empty space ......... rotate          right-drag ....... pan
  mouse wheel .............. zoom            double-click ..... fit to screen
  drag a device ............ move it         Shift + drag ..... change height
  drag an unlocked wall / picture .......... move it
  keys: T = top view, 3 = 3D view, F = fit, A = animation on/off,
        S = sphere on/off, W = walls on/off, P = pictures on/off,
        K = packets on/off, D = devices list, C = CLI terminal,
        Ctrl+F1 = ribbon
  Navigation (same as the editor): Shift+drag pans, arrows pan,
  Shift+arrows rotate / tilt, + / - zoom, Home fits, touchpad gestures
  (Settings tab > Navigation: Touchpad), on-screen camera buttons,
  right-click / two-finger tap / Menu key: context menu, Ctrl+K: command
  palette, F1: all controls. Settings tab: quality (auto / high /
  balanced / low), UI size, camera memory

Terminals and "change AP" (devices list) run in your Mininet process:
use them while the CLI is waiting at its prompt.

  Run with:  sudo -E python3 your_script.py     (-E lets root open a window)
  Don't also call net.plotGraph(): use one viewer or the other.
  Keep walls.py, ui_common.py and fsutil.py next to this file: the wall
  math and the UI toolkit are shared with custom_edit.py.
"""

import json
import math
import multiprocessing as mp
import os
import queue
import signal
import stat
import sys
import threading
import time

# Shared code: wall math (walls.py), UI toolkit (ui_common.py) and file
# ownership helpers (fsutil.py) live next to this file.
try:                                    # imported as a package (libs.*)
    from .walls import (
        wall_corners, wall_db, wall_crossed, wall_loss, wall_contains_point,
        wall_zrange, _poly_overlap, walls_overlap, apply_walls,
        update_active_wall)
    from .ui_common import (
        THEMES, C, _BG_KEYS, _FG_KEYS, _BG_OPTS, _FG_OPTS, PREFS_PATH,
        load_prefs, save_prefs, _norm_col, style_ttk, apply_theme, APP_DIR,
        Properties, camera_state, apply_camera, _FlowBar, _Ribbon, LANE_COL,
        KIND_RANK, build_tree, _TreePanel, PIC_EDIT_KEYS, PIC_EDIT_DEFAULTS,
        pic_edits_key, apply_pic_edits, _mix, _nice_step, _in_poly,
        draw_icon, WALL_MODES, QUALITY, QUALITY_ORDER, QUALITY_LABELS,
        UI_SCALES, NAV_MODES, PITCH_MAX, label_of, key_of, Perf,
        apply_ui_scale, write_view, _CamSaver, cam_pan, cam_zoom, cam_rotate,
        NAV_ACTIONS, NAV_TIPS, scroll_event, _wheel_steps, bind_navigation,
        _NoShift, _touchpad, nav_key, typing_in, _NavPad, _LongPress, _Hint,
        _Palette, show_help, NAV_HELP)
    from .fsutil import atomic_write, makedirs_owned, match_owner
except ImportError:                     # run as a script / loaded by path
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from walls import (
        wall_corners, wall_db, wall_crossed, wall_loss, wall_contains_point,
        wall_zrange, _poly_overlap, walls_overlap, apply_walls,
        update_active_wall)
    from ui_common import (
        THEMES, C, _BG_KEYS, _FG_KEYS, _BG_OPTS, _FG_OPTS, PREFS_PATH,
        load_prefs, save_prefs, _norm_col, style_ttk, apply_theme, APP_DIR,
        Properties, camera_state, apply_camera, _FlowBar, _Ribbon, LANE_COL,
        KIND_RANK, build_tree, _TreePanel, PIC_EDIT_KEYS, PIC_EDIT_DEFAULTS,
        pic_edits_key, apply_pic_edits, _mix, _nice_step, _in_poly,
        draw_icon, WALL_MODES, QUALITY, QUALITY_ORDER, QUALITY_LABELS,
        UI_SCALES, NAV_MODES, PITCH_MAX, label_of, key_of, Perf,
        apply_ui_scale, write_view, _CamSaver, cam_pan, cam_zoom, cam_rotate,
        NAV_ACTIONS, NAV_TIPS, scroll_event, _wheel_steps, bind_navigation,
        _NoShift, _touchpad, nav_key, typing_in, _NavPad, _LongPress, _Hint,
        _Palette, show_help, NAV_HELP)
    from fsutil import atomic_write, makedirs_owned, match_owner
try:                                    # shared with the simulator API worker
    from .runtime.locks import NODE_LOCK
except ImportError:
    try:
        from runtime.locks import NODE_LOCK
    except ImportError:                 # loaded alone (tests): own lock
        NODE_LOCK = threading.RLock()


# Part 1 - walls: wall math is imported from walls.py (see the top).


# ==========================================================================
# Part 2 - the bridge: read a custom_edit.py file
# ==========================================================================

_WALL_DEFAULTS = {'name': 'wall', 'material': 'custom', 'loss': 0.0,
                  'thick_mult': 0.0, 'ref_thickness': 0.2,
                  'color': '#9c9a94', 'height': 3.0, 'z': 0.0,
                  'length': 1.0, 'thickness': 0.2, 'rotation': 0.0,
                  'x': 0.0, 'y': 0.0, 'locked': False, 'group': ''}
_PIC_DEFAULTS = {'path': '', 'x': 0.0, 'y': 0.0, 'z': 0.0, 'width': 100.0,
                 'rotation': 0.0, 'opacity': 100.0, 'visible': True,
                 'locked': False, 'crop_l': 0.0, 'crop_t': 0.0,
                 'crop_r': 0.0, 'crop_b': 0.0, 'brightness': 100.0,
                 'contrast': 100.0, 'saturation': 100.0, 'grayscale': False,
                 'invert': False, 'flip_h': False, 'flip_v': False,
                 'rot90': '0', 'key_white': False, 'key_level': 235.0}
_KIND_OF_LIST = {'accessPoints': 'ap', 'stations': 'sta', 'cars': 'car',
                 'hosts': 'host', 'switches': 'switch', 'controllers': 'ctrl'}
_KIND_OF_NAME = {'access_point': 'ap', 'station': 'sta', 'car': 'car',
                 'host': 'host', 'switch': 'switch', 'controller': 'ctrl'}


def _xyz_of(pos):
    if pos is None:
        return None
    if isinstance(pos, dict):
        pos = [pos.get('x', 0), pos.get('y', 0), pos.get('z', 0)]
    if isinstance(pos, str):
        pos = pos.split(',')
    try:
        vals = [float(v) for v in pos]
    except (TypeError, ValueError):
        return None
    while len(vals) < 3:
        vals.append(0.0)
    return tuple(vals[:3])


def _norm_wall(w):
    d = dict(_WALL_DEFAULTS)
    fp = w.get('footprint') if isinstance(w.get('footprint'), dict) else {}
    src = dict(w, **fp)
    if 'loss_db' in src and 'loss' not in src:
        src['loss'] = src['loss_db']
    if 'thickness_multiplier' in src and 'thick_mult' not in src:
        src['thick_mult'] = src['thickness_multiplier']
    for k, v in _WALL_DEFAULTS.items():
        if src.get(k) is None:
            continue
        if isinstance(v, bool):
            d[k] = bool(src[k])
        elif isinstance(v, float):
            d[k] = float(src[k])
        else:
            d[k] = str(src[k])
    return d


def _norm_pic(p, base):
    d = dict(_PIC_DEFAULTS)
    for k, v in _PIC_DEFAULTS.items():
        if p.get(k) is None:
            continue
        d[k] = bool(p[k]) if isinstance(v, bool) else (
            float(p[k]) if isinstance(v, float) else str(p[k]))
    if d['path'] and not os.path.isabs(d['path']):
        d['path'] = os.path.normpath(os.path.join(base, d['path']))
    return d


def read_layout(path):
    """Parse a custom_edit.py file (normalized or custom schema).
    -> {'walls': [...], 'pictures': [...], 'devices': {name: (kind, xyz)},
        'locked_devices': [...], 'source': path}"""
    with open(path) as fh:
        d = json.load(fh)
    base = os.path.dirname(os.path.abspath(path))
    devices, locked = {}, []
    if d.get('schema') == 'custom':
        walls = d.get('walls') or []
        pics = d.get('pictures') or []
        for dev in d.get('devices') or []:
            devices[dev['name']] = (_KIND_OF_NAME.get(dev.get('kind'),
                                                      dev.get('kind')),
                                    _xyz_of(dev.get('position')))
            if dev.get('locked'):
                locked.append(dev['name'])
    else:
        walls = d.get('walls') or []
        pics = (d.get('editor') or {}).get('pictures') or []
        for key, kind in _KIND_OF_LIST.items():
            for e in d.get(key) or []:
                devices[e['name']] = (kind, _xyz_of(
                    (e.get('params') or {}).get('position')))
                if e.get('locked'):
                    locked.append(e['name'])
    return {'walls': [_norm_wall(w) for w in walls],
            'pictures': [_norm_pic(p, base) for p in pics],
            'devices': devices, 'locked_devices': locked,
            'view': d.get('view') or {},
            'source': os.path.abspath(path)}


# ==========================================================================
# Part 3 - reading the network (runs inside your Mininet script)
# ==========================================================================

WIRELESS_LINK_WORDS = ('wifi', 'wireless', 'wmediumd', 'assoc', 'adhoc',
                       'mesh', 'its', 'direct', 'mode')


def _rssi(node):
    """RSSI of the first Wi-Fi interface of a station."""
    try:
        if node.wintfs:
            return float(node.wintfs[0].rssi)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        pass
    return None


def _xyz(node, overrides, fallback=None):
    """(x, y, z) of a node, or None if it has no position."""
    if node.name in overrides:
        return overrides[node.name]
    pos = None
    try:
        pos = node.getxyz()
    except Exception:
        pos = getattr(node, 'position', None) or \
            getattr(node, 'params', {}).get('position')
    xyz = _xyz_of(pos)
    if xyz is None and fallback:
        xyz = fallback.get(node.name)
    return xyz


def _range(node):
    """Biggest wireless range of a node (0 for wired-only nodes)."""
    ranges = []
    for intf in getattr(node, 'wintfs', {}).values():
        try:
            ranges.append(float(intf.range))
        except (AttributeError, TypeError, ValueError):
            pass
    return max(ranges) if ranges else 0.0


def _associated_ap(node):
    """Name of the AP a station is connected to, or None."""
    for intf in getattr(node, 'wintfs', {}).values():
        ap_intf = getattr(intf, 'associatedTo', None)
        # it can also be a word like 'adhoc' or 'mesh': ignore those
        if ap_intf is not None and not isinstance(ap_intf, str):
            ap_node = getattr(ap_intf, 'node', None)
            if ap_node is not None:
                return ap_node.name
    return None


def _peer_mode(intf):
    """'adhoc' / 'mesh' when the interface is in that mode, else None."""
    cls = type(intf).__name__.lower()
    for m in ('adhoc', 'mesh'):
        if m in cls:
            return m
    a = getattr(intf, 'associatedTo', None)
    if isinstance(a, str) and a.lower() in ('adhoc', 'mesh'):
        return a.lower()
    return None


def _prefix_len(node, intf=None):
    """Current prefix length of an interface (kept when an IP is typed
    without '/n'): the interface's own, else the node's configured ip,
    else Mininet's default /8."""
    for cand in (intf, getattr(node, 'defaultIntf', lambda: None)()
                 if getattr(node, 'intfs', None) else None):
        plen = getattr(cand, 'prefixLen', None)
        if plen not in (None, ''):
            try:
                return int(plen)
            except (TypeError, ValueError):
                pass
    _, _, plen = str((getattr(node, 'params', None) or {}).get('ip')
                     or '').partition('/')
    return int(plen) if plen.isdigit() else 8


def _plain(v):
    """Something safe to send to the window process."""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return str(v)


def _info(node, kind):
    """Static details for the advanced tooltip."""
    d = {}
    for k in ('failMode', 'dpid', 'protocols'):
        v = getattr(node, k, None) or getattr(node, 'params', {}).get(k)
        if v:
            d[k] = _plain(v)
    if kind == 'ctrl':
        for k in ('ip', 'port', 'protocol'):
            if getattr(node, k, None) is not None:
                d[k] = _plain(getattr(node, k))
        d['class'] = type(node).__name__
    intfs = []
    for intf in getattr(node, 'wintfs', {}).values():
        e = {'name': getattr(intf, 'name', '?')}
        for k in ('mode', 'ssid', 'channel', 'freq', 'txpower',
                  'antennaGain', 'antennaHeight', 'range', 'ip', 'prefixLen',
                  'mac'):
            v = getattr(intf, k, None)
            if v not in (None, ''):
                e[k] = _plain(v)
        a = getattr(intf, 'associatedTo', None)
        if isinstance(a, str):
            e['assoc'] = a
        elif a is not None and getattr(a, 'node', None) is not None:
            e['assoc'] = a.node.name
        pm = _peer_mode(intf)
        if pm:
            e['peer'] = pm
        intfs.append(e)
    d['wintfs'] = intfs
    wired = []
    try:
        for intf in node.intfList():
            n = str(intf.name)
            if 'wlan' in n or n == 'lo':
                continue
            wired.append({'name': n, 'ip': _plain(getattr(intf, 'ip', None)),
                          'mac': _plain(getattr(intf, 'mac', None))})
    except Exception:
        pass
    d['intfs'] = wired
    # IP() resolves defaultIntf(), which logs a warning before failing on an
    # unlinked host. Snapshots repeat; do not probe an absent interface (or
    # present the configured params['ip'] as an assigned runtime address).
    # Wireless nodes can have interfaces in wintfs rather than intfs.
    if kind in ('host', 'sta', 'car') and (
            getattr(node, 'intfs', None) or getattr(node, 'wintfs', None)):
        try:
            d['ip'] = _plain(node.IP())
        except Exception:
            pass
    d['class'] = d.get('class') or type(node).__name__
    return d


def snapshot(net, overrides=None, fallback=None):
    """Everything the window needs, as plain data (dicts/lists/tuples)."""
    overrides = overrides or {}
    groups = [('ap', 'aps'), ('car', 'cars'), ('sta', 'stations'),
              ('switch', 'switches'), ('host', 'hosts'),
              ('ctrl', 'controllers')]
    nodes, by_name = [], {}
    for kind, attr in groups:
        for node in getattr(net, attr, None) or []:
            if node.name in by_name:
                continue
            client = kind in ('sta', 'car')
            item = {'name': node.name, 'kind': kind,
                    'xyz': _xyz(node, overrides, fallback),
                    'range': _range(node),
                    'ap': _associated_ap(node) if client else None,
                    'rssi': _rssi(node) if client else None,
                    'info': _info(node, kind)}
            by_name[node.name] = node
            nodes.append(item)

    links = []
    # wired links (cables between APs, switches, hosts)
    for link in getattr(net, 'links', None) or []:
        try:
            n1, n2 = link.intf1.node, link.intf2.node
            names = (str(link.intf1.name) + str(link.intf2.name)).lower()
        except AttributeError:
            continue
        cls = type(link).__name__.lower()
        if any(w in cls for w in WIRELESS_LINK_WORDS) or 'wlan' in names:
            continue
        if n1.name in by_name and n2.name in by_name:
            links.append((n1.name, n2.name, 'wired'))

    # ad-hoc / mesh: nodes sharing a mode + ssid talk to each other
    for (mode, ssid), names in _peer_groups(by_name).items():
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                links.append((names[i][0], names[j][0], mode, ssid))

    # control links: controller -> every AP/switch that isn't standalone
    ctrls = [n['name'] for n in nodes if n['kind'] == 'ctrl']
    for n in nodes:
        if n['kind'] in ('ap', 'switch') and ctrls:
            node = by_name[n['name']]
            fail = str(getattr(node, 'failMode', '') or
                       node.params.get('failMode', '')).lower()
            if fail != 'standalone':
                for c in ctrls:
                    links.append((c, n['name'], 'control'))
    return {'nodes': nodes, 'links': links}


def _peer_groups(by_name):
    """(mode, ssid) -> [(node name, interface)] for ad-hoc / mesh."""
    peers = {}
    for name, node in by_name.items():
        for intf in getattr(node, 'wintfs', {}).values():
            mode = _peer_mode(intf)
            if mode:
                key = (mode, str(getattr(intf, 'ssid', None) or ''))
                peers.setdefault(key, []).append((name, intf))
    return peers


def _read_netdev(path):
    """iface -> (rx_bytes, rx_packets, tx_bytes, tx_packets)."""
    out = {}
    try:
        with open(path) as fh:
            for line in fh.readlines()[2:]:
                if ':' not in line:
                    continue
                name, rest = line.split(':', 1)
                f = rest.split()
                out[name.strip()] = (int(f[0]), int(f[1]), int(f[8]),
                                     int(f[9]))
    except (OSError, ValueError, IndexError):
        pass
    return out


# ------------------------------------------------- closing the Mininet CLI
EXIT_WORDS = ('exit', 'quit', 'EOF')


def _main_cli(thread):
    """The Mininet CLI object the given thread is running, or None."""
    f = sys._current_frames().get(thread.ident)
    while f is not None:
        obj = f.f_locals.get('self')
        if obj is not None and hasattr(obj, 'onecmd') and \
                hasattr(obj, 'mn') and f.f_code.co_name in (
                    'cmdloop', 'run', '__init__', 'onecmd'):
            return obj
        f = f.f_back
    return None


def _in_wait(thread):
    f = sys._current_frames().get(thread.ident)
    while f is not None:
        if f.f_code.co_name == 'wait' and \
                isinstance(f.f_locals.get('self'), WifiGUI):
            return True
        f = f.f_back
    return False


def _left(thread, cli, timeout):
    """Wait until the thread is out of that CLI."""
    end = time.time() + timeout
    while time.time() < end:
        if not thread.is_alive() or _main_cli(thread) is not cli:
            return True
        time.sleep(0.1)
    return False


def _type_into_stdin(text):
    """Type text into this process' standard input: a terminal (TIOCSTI,
    allowed for root) or a pipe (used by launcher.py)."""
    try:
        if os.isatty(0):
            import fcntl
            import termios
            for ch in text.encode():
                fcntl.ioctl(0, termios.TIOCSTI, bytes([ch]))
            return True
        if stat.S_ISFIFO(os.fstat(0).st_mode):
            fd = os.open('/proc/self/fd/0', os.O_WRONLY | os.O_NONBLOCK)
            try:
                os.write(fd, text.encode())
            finally:
                os.close(fd)
            return True
    except Exception as e:
        print('*** custom_gui: could not type into the CLI (%s)' % e,
              flush=True)
    return False


class _ThreadStdout(object):
    """sys.stdout stand-in: writes from one thread go to a callback, all
    other threads keep writing to the real stream."""

    def __init__(self, real, thread, send):
        self.real, self.thread, self.send = real, thread, send

    def write(self, text):
        if threading.current_thread() is self.thread:
            self.send(text)
            return len(text)
        return self.real.write(text)

    def flush(self):
        self.real.flush()

    def __getattr__(self, name):
        return getattr(self.real, name)


def _interrupt(thread):
    """Ctrl+C for that thread (interrupts a blocking read too)."""
    try:
        signal.pthread_kill(thread.ident, signal.SIGINT)
    except Exception:
        pass


class TrafficMeter(object):
    """Packet / byte rates on every link, from the interface counters of
    each node's network namespace (/proc/<pid>/net/dev). No shell command
    is sent to the nodes, so it never disturbs the CLI."""

    def __init__(self, net):
        self.net = net
        self.prev = {}
        self.t = None

    def _stats(self, node, cache):
        pid = getattr(node, 'pid', None)
        path = '/proc/%d/net/dev' % pid if pid and \
            getattr(node, 'inNamespace', True) else '/proc/net/dev'
        if path not in cache:
            cache[path] = _read_netdev(path)
        return cache[path]

    def rates(self):
        """[(src, dst, kind, packets/s, bytes/s)] for active links."""
        now = time.time()
        dt = (now - self.t) if self.t else None
        self.t = now
        cache, flows, cur = {}, {}, {}

        def delta(key, node, ifname):
            c = self._stats(node, cache).get(ifname)
            if c is None:
                return None
            cur[key] = c
            p = self.prev.get(key)
            if p is None or not dt or dt <= 0:
                return None
            return tuple(max(c[i] - p[i], 0) / dt for i in range(4))

        def flow(a, b, kind, pk, by):
            if pk > 0:
                f = flows.setdefault((a, b, kind), [0.0, 0.0])
                f[0] += pk
                f[1] += by

        by_name = {}
        for attr in ('aps', 'stations', 'cars', 'hosts', 'switches'):
            for node in getattr(self.net, attr, None) or []:
                by_name[node.name] = node
        aps = set(n.name for n in getattr(self.net, 'aps', None) or [])
        try:
            for node in list(by_name.values()):            # Wi-Fi clients
                if node.name in aps:
                    continue
                for intf in getattr(node, 'wintfs', {}).values():
                    ap = getattr(intf, 'associatedTo', None)
                    apn = None if isinstance(ap, str) else \
                        getattr(ap, 'node', None)
                    if apn is None:
                        continue
                    d = delta((node.name, intf.name), node, intf.name)
                    if d:
                        flow(node.name, apn.name, 'wifi', d[3], d[2])
                        flow(apn.name, node.name, 'wifi', d[1], d[0])
            for link in getattr(self.net, 'links', None) or []:  # cables
                try:
                    i1, i2 = link.intf1, link.intf2
                    n1, n2 = i1.node, i2.node
                except AttributeError:
                    continue
                names = (str(i1.name) + str(i2.name)).lower()
                cls = type(link).__name__.lower()
                if any(w in cls for w in WIRELESS_LINK_WORDS) or \
                        'wlan' in names:
                    continue
                d = delta((n1.name, str(i1.name)), n1, str(i1.name))
                if d:
                    flow(n1.name, n2.name, 'wired', d[3], d[2])
                    flow(n2.name, n1.name, 'wired', d[1], d[0])
            for (mode, ssid), members in _peer_groups(by_name).items():
                for name, intf in members:                 # ad-hoc / mesh
                    others = [o for o, _ in members if o != name]
                    d = delta((name, intf.name), by_name[name], intf.name)
                    if d and others:
                        for o in others:
                            flow(name, o, mode, d[3] / len(others),
                                 d[2] / len(others))
        except Exception:
            pass
        self.prev = cur
        return [(a, b, kind, round(v[0], 2), round(v[1], 1))
                for (a, b, kind), v in sorted(flows.items())]


class WifiGUI(object):
    """Interactive window showing the Mininet-WiFi network."""

    def __init__(self, net, refresh=0.3, size=(1100, 780),
                 title='Mininet-WiFi 3D View', allow_move=True, theme=None,
                 exit_on_close=True, hidden_nodes=()):
        self.net = net
        self.hidden_nodes = set(hidden_nodes)
        self.exit_on_close = exit_on_close
        self._exiting = False
        self.closed = threading.Event()      # set when the window is gone
        self.refresh = refresh
        self.allow_move = allow_move
        self.cfg = {'size': size, 'title': title, 'allow_move': allow_move,
                    'theme': theme}
        self.overrides = {}          # positions for nodes without setPosition
        self.fallback = {}           # positions from the editor's file
        self.layout = None           # walls + pictures
        self.roam = None
        self.meter = TrafficMeter(net)
        self._cli, self._cli_thread = None, None
        self._cli_q = queue.Queue()
        self._to_win = None
        self._from_win = None
        self._proc = None
        self._stop = threading.Event()
        self._thread = None
        self._pending_moves = {}     # name -> xyz, while its shell is busy
        self._walls_dirty = False    # a wall moved; stations not re-linked
        self.api = None              # {'id', 'key', 'port', 'name'} (simapi)
        self.runtime = None          # simapi runtime: clock, routine paths

    # ------------------------------------------------------- bridge ----
    def load_json(self, path, apply_walls=True, fill_positions=True):
        """Take walls and pictures from a custom_edit.py file.
        Devices are NOT created: add them to your net as usual."""
        layout = read_layout(path)
        self.load_layout(layout, apply_walls=apply_walls,
                         fill_positions=fill_positions)
        return self.layout

    def load_layout(self, layout, apply_walls=False, fill_positions=True):
        """Same as load_json, from a dict {'walls': [...], 'pictures': [...],
        'devices': {name: (kind, xyz)} (optional)}."""
        base = os.getcwd()
        walls = [_norm_wall(w) for w in layout.get('walls') or []]
        pics = [_norm_pic(p, base) for p in layout.get('pictures') or []]
        devices = layout.get('devices') or {}
        if apply_walls:
            try:
                globals()['apply_walls'](walls)   # [] removes earlier walls
            except ImportError:
                if walls:
                    print('\n*** custom_gui: Mininet-WiFi not found, wall '
                          'losses are only drawn, not simulated')
        warnings = []
        if devices:
            ours = set()
            for attr in ('aps', 'stations', 'cars', 'switches', 'hosts',
                         'controllers'):
                ours.update(n.name for n in getattr(self.net, attr, None)
                            or [])
            missing = sorted(set(devices) - ours)
            extra = sorted(ours - set(devices) - self.hidden_nodes)
            if missing:
                warnings.append('In the file but not in your net: ' +
                                ', '.join(missing))
            if extra:
                warnings.append('In your net but not in the file: ' +
                                ', '.join(extra))
        if fill_positions:
            self.fallback = dict((name, xyz) for name, (kind, xyz)
                                 in devices.items() if xyz is not None)
        for p in pics:
            if p['path'] and not os.path.isfile(p['path']):
                warnings.append('Picture not found: %s' % p['path'])
        self.layout = {'type': 'layout', 'walls': walls, 'pictures': pics,
                       'warnings': warnings,
                       'view': layout.get('view') or {},
                       'locked_devices': list(layout.get('locked_devices')
                                              or []),
                       'source': layout.get('source', '')}
        if self._to_win is not None:
            self._to_win.put(self.layout)
        return self.layout

    # ------------------------------------------------------ process ----
    def start(self):
        ctx = mp.get_context('fork')           # Linux only, like Mininet
        self._to_win, self._from_win = ctx.Queue(), ctx.Queue()
        if self.layout:
            self._to_win.put(self.layout)
        self._to_win.put(self._data())
        self._proc = ctx.Process(target=_window_main,
                                 args=(self._to_win, self._from_win, self.cfg),
                                 daemon=True)
        self._proc.start()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def _data(self):
        data = snapshot(self.net, self.overrides, self.fallback)
        if self.hidden_nodes:
            data['nodes'] = [node for node in data['nodes'] if node['name'] not in self.hidden_nodes]
            data['links'] = [link for link in data['links'] if self.hidden_nodes.isdisjoint(link[:2])]
        if self.roam:
            data['roam'] = self.roam
        if self.api:
            data['api'] = self.api
        if self.runtime is not None:
            try:
                vs = self.runtime.viewer_state()
            except Exception:
                vs = {}
            if vs.get('clock'):
                data['clock'] = vs['clock']
            if vs.get('routes'):
                data['routes'] = vs['routes']
            if vs.get('heatmaps'):
                data['heatmaps'] = vs['heatmaps']
        try:
            data['traffic'] = self.meter.rates()
        except Exception:
            data['traffic'] = []
        return data

    def set_api(self, api):
        """Show the simulator API id and key in the status panel
        (simapi.serve() calls it)."""
        self.api = dict(api) if api else None

    def show_roam(self, station, message, candidates=()):
        self.roam = {'station': station, 'message': message, 'candidates': tuple(candidates)}

    def _notice(self, text):
        print('\n*** custom_gui: %s' % text)
        try:
            self._to_win.put({'type': 'notice', 'text': text})
        except Exception:
            pass

    def _node(self, name):
        return getattr(self.net, 'nameToNode', {}).get(name)

    def _clients(self):
        return list(getattr(self.net, 'stations', None) or []) + \
            list(getattr(self.net, 'cars', None) or [])

    @staticmethod
    def _busy(nodes):
        """Name of the first node whose shell is running a command (the
        Mininet CLI or the viewer's CLI terminal), or None. Mininet's
        node.cmd() is not thread-safe: two commands at once on one shell
        mix their output and can hang the CLI, so this thread waits."""
        for n in nodes:
            if n is not None and getattr(n, 'waiting', False):
                return n.name
        return None

    def _apply_move(self, name, x, y, z):
        node = self._node(name)
        if node is None:
            return
        involved = [node] + (self._clients() if node in (
            getattr(self.net, 'aps', None) or []) else [])
        if getattr(node, 'wintfs', None) and self._busy(involved):
            self._pending_moves[name] = (x, y, z)   # retried by _loop
            return
        self._pending_moves.pop(name, None)
        pos = '%.2f,%.2f,%.2f' % (x, y, z)
        if getattr(node, 'wintfs', None) and hasattr(node, 'setPosition'):
            try:
                node.setPosition(pos)          # Mininet-WiFi moves the node
                self.overrides.pop(name, None)
                return
            except Exception as e:
                print('\n*** custom_gui: could not move %s (%s)' % (name, e))
        self.overrides[name] = (x, y, z)       # controllers, wired hosts...

    def _term(self, name):
        node = self._node(name)
        if node is None:
            return self._notice('no device called %s' % name)
        try:
            from mininet.term import makeTerm
            makeTerm(node, title='%s - custom_gui' % name)
            self._notice('terminal opened for %s' % name)
        except Exception as e:
            self._notice('could not open a terminal for %s (%s) - is xterm '
                         'installed?' % (name, e))

    def _busy_notice(self, nodes):
        busy = self._busy(nodes)
        if busy:
            self._notice('%s is running a command: try again when the CLI '
                         'is idle' % busy)
        return busy

    def _assoc(self, sta, ap):
        node, apn = self._node(sta), self._node(ap)
        if node is None or apn is None:
            return self._notice('unknown device %s / %s' % (sta, ap))
        if self._busy_notice([node, apn]):
            return
        try:
            intf = list(node.wintfs.values())[0]
        except Exception:
            return self._notice('%s has no wireless interface' % sta)
        try:
            node.setAssociation(apn, intf=intf.name)
            self._notice('%s associated with %s' % (sta, ap))
        except Exception as e:
            try:
                ssid = list(apn.wintfs.values())[0].ssid
                node.cmd('iw dev %s connect %s' % (intf.name, ssid))
                self._notice('%s: iw connect %s sent' % (sta, ssid))
            except Exception as e2:
                self._notice('could not associate %s with %s (%s / %s)'
                             % (sta, ap, e, e2))

    def _disassoc(self, sta):
        node = self._node(sta)
        if node is None:
            return self._notice('no device called %s' % sta)
        if self._busy_notice([node]):
            return
        try:
            intf = list(node.wintfs.values())[0]
            node.cmd('iw dev %s disconnect' % intf.name)
            self._notice('%s disconnected' % sta)
        except Exception as e:
            self._notice('could not disconnect %s (%s)' % (sta, e))

    # ----------------------------------------------- live configuration ----
    def _live(self, name, changes):
        """Change a running device (not saved anywhere)."""
        node = self._node(name)
        if node is None:
            return self._notice('no device called %s' % name)
        if self._busy_notice([node] + self._clients()):
            return
        try:
            wintf = list(node.wintfs.values())[0]
        except Exception:
            wintf = None
        wname = wintf.name if wintf is not None else None
        done, failed = [], []
        for k, v in changes.items():
            try:
                if k == 'position':
                    self._apply_move(name, *[float(c) for c in v])
                elif k == 'ip':
                    ip, _, plen = str(v).partition('/')
                    plen = int(plen or _prefix_len(node, wintf))
                    if wname:
                        node.setIP(ip, prefixLen=plen, intf=wname)
                    else:
                        node.setIP(ip, prefixLen=plen)
                elif k in ('range', 'txpower', 'antennaGain',
                           'antennaHeight', 'channel', 'mode'):
                    fn = {'range': 'setRange', 'txpower': 'setTxPower',
                          'antennaGain': 'setAntennaGain',
                          'antennaHeight': 'setAntennaHeight',
                          'channel': 'setChannel', 'mode': 'setMode'}[k]
                    val = v if k == 'mode' else (
                        int(float(v)) if k == 'channel' else float(v))
                    getattr(node, fn)(val, intf=wname)
                else:
                    raise ValueError('unknown setting')
                done.append('%s=%s' % (k, v))
            except Exception as e:
                failed.append('%s (%s)' % (k, e))
        self._notice('%s live: %s%s' % (
            name, ', '.join(done) or 'nothing changed',
            ('   FAILED: ' + '; '.join(failed)) if failed else ''))

    def _relink(self):
        """Re-evaluate every station's link (RSSI, association) after a
        wall moved. Waits while a station's shell is busy."""
        clients = self._clients()
        if not self._walls_dirty or self._busy(clients):
            return
        self._walls_dirty = False
        for sta in clients:
            try:
                sta.configLinks()
            except Exception as e:
                print('\n*** custom_gui: could not update %s (%s)'
                      % (sta.name, e))

    def _retry_pending(self):
        for name, xyz in list(self._pending_moves.items()):
            self._apply_move(name, *xyz)
        self._relink()

    def _live_tc(self, name, ifname, params):
        """bw (Mbit/s), delay, jitter, loss (%) on one interface."""
        node = self._node(name)
        if node is None:
            return
        if self._busy_notice([node]):
            return
        intf = getattr(node, 'nameToIntf', {}).get(ifname)
        p = dict((k, v) for k, v in params.items() if v not in (None, ''))
        for k in ('bw', 'loss'):                 # numbers for TCIntf
            if k in p:
                try:
                    p[k] = float(p[k])
                except ValueError:
                    return self._notice('%s must be a number' % k)
        try:
            intf.config(**p)                     # TCIntf (wired links)
            return self._notice('%s %s: %s' % (name, ifname, p))
        except Exception:
            pass
        try:
            netem = []
            if p.get('delay'):
                netem += ['delay', str(p['delay'])]
                if p.get('jitter'):
                    netem.append(str(p['jitter']))
            if p.get('loss') is not None:
                netem += ['loss', '%s%%' % p['loss']]
            if p.get('bw'):
                netem += ['rate', '%smbit' % p['bw']]
            out = node.cmd('tc qdisc replace dev %s root netem %s' % (
                ifname, ' '.join(netem) or 'delay 0ms'))
            self._notice('%s %s (netem): %s %s' % (name, ifname,
                                                   ' '.join(netem), out.strip()))
        except Exception as e:
            self._notice('traffic control on %s failed (%s)' % (ifname, e))

    def _save_view(self, cam):
        path = (self.layout or {}).get('source')
        if not path:
            return self._notice('no topology file loaded: the view can only '
                                'be saved with load_json(...)')
        try:
            with open(path) as fh:
                d = json.load(fh)
            d.setdefault('view', {})['saved'] = dict(
                cam, by='custom_gui', time=time.strftime('%Y-%m-%dT%H:%M:%S'))
            atomic_write(path, json.dumps(d, indent=2) + '\n')  # same owner
            self.layout.setdefault('view', {})['saved'] = d['view']['saved']
            self._notice('view saved in %s (the editor can restore it)' %
                         os.path.basename(path))
        except Exception as e:
            self._notice('could not save the view (%s)' % e)

    # ------------------------------------------------- CLI terminal ----
    def _cli_worker(self):
        while True:
            line = self._cli_q.get()
            if line is None:
                return
            self._cli_exec(line)

    def _cli_exec(self, line):
        """Run one Mininet CLI command and stream its output back."""
        import logging
        import tempfile
        out = self._to_win

        def send(text):
            if text:
                text = text.replace('\r\n', '\n').replace('\r', '')
                out.put({'type': 'cli_out', 'text': text})

        class Handler(logging.Handler):
            def emit(self, record):
                try:
                    send(record.getMessage())
                except Exception:
                    pass

        cmd = line.strip()
        if cmd in EXIT_WORDS:
            send('closing the simulation...\n')
            out.put({'type': 'cli_done'})
            out.put(None)
            self.exit_cli('exit typed in the viewer CLI')
            return
        if cmd == 'sh' or cmd.startswith('sh '):
            # Mininet's "sh" writes straight to the terminal, where this
            # window can't see it: run it here and stream the output
            try:
                self._cli_shell(cmd[2:].strip(), send)
            finally:
                out.put({'type': 'cli_done'})
            return
        lg = None
        h = Handler()
        try:
            from mininet.log import lg
            if self._cli is None:
                try:
                    from mn_wifi.cli import CLI
                except ImportError:
                    from mininet.cli import CLI
                fd, empty = tempfile.mkstemp(suffix='.cli')
                os.close(fd)
                try:
                    self._cli = CLI(self.net, script=empty)   # batch: returns
                finally:
                    os.remove(empty)
            lg.addHandler(h)
            # Only this thread's prints go to the window: the main CLI and
            # every other thread keep writing to the real terminal.
            real = sys.stdout
            sys.stdout = _ThreadStdout(real, threading.current_thread(), send)
            try:
                self._cli.onecmd(cmd)
            finally:
                sys.stdout = real
        except Exception as e:
            send('error: %s\n' % e)
        finally:
            if lg is not None:
                lg.removeHandler(h)
            out.put({'type': 'cli_done'})

    @staticmethod
    def _cli_shell(command, send, timeout=120):
        """'sh <command>' in the main namespace, output shown in the GUI."""
        import subprocess
        if not command:
            return send('usage: sh <shell command>\n')
        try:
            p = subprocess.Popen(command, shell=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
        except OSError as e:
            return send('error: %s\n' % e)
        timer = threading.Timer(timeout, p.kill)
        timer.start()
        try:
            for raw in iter(p.stdout.readline, b''):
                send(raw.decode('utf-8', 'replace'))
            code = p.wait()
        finally:
            timer.cancel()
        if code < 0:
            send('(stopped after %d s)\n' % timeout)
        elif code:
            send('(exit code %d)\n' % code)

    def _tools(self):
        """The tool / add-on runner (libs/tools.py), on the simulator API
        (simapi runtime when it runs, else a local one), each call under
        NODE_LOCK like the API's own worker."""
        if getattr(self, '_runner', None) is None:
            try:
                from . import tools
                from .runtime import Runtime
            except ImportError:
                import tools
                from runtime import Runtime
            rt = self.runtime or Runtime(self.net, gui=self)

            class Locked(object):          # one node command at a time
                def __getattr__(_, name):
                    fn = getattr(rt, name)
                    if not callable(fn):
                        return fn

                    def call(*a, **k):
                        with NODE_LOCK:
                            return fn(*a, **k)
                    return call
            self._tools_mod = tools
            self._runner = tools.Runner(Locked(), lambda key, text:
                                        self._to_win.put({'type': 'tool_out',
                                                          'key': key,
                                                          'text': text}))
        return self._runner

    def _tool(self, op, arg=None, args=None):
        run = self._tools()
        tools = self._tools_mod
        if op == 'list':
            self._to_win.put({'type': 'tools', 'items': tools.list_tools()})
        elif op == 'run':
            run.run(arg, **(args or {}))
        elif op == 'stop':
            run.stop(arg)
        elif op == 'new':
            path = tools.new_addon(arg or 'My add-on')
            self._to_win.put({'type': 'tool_out', 'key': 'new',
                              'text': 'Created %s: edit it, then Refresh.'
                                      % path})
            self._to_win.put({'type': 'tools', 'items': tools.list_tools()})

    def _handle(self, msg):
        kind = msg[0]
        if kind == 'tool':                # runs in its own thread
            return self._tool(*msg[1:])
        if kind == 'live':
            return self._live(msg[1], msg[2])
        if kind == 'live_tc':
            return self._live_tc(msg[1], msg[2], msg[3])
        if kind == 'save_view':
            return self._save_view(msg[1])
        if kind == 'cli':
            if msg[1].strip() in EXIT_WORDS:     # even while a command runs
                self._to_win.put(None)
                return self.exit_cli('exit typed in the viewer CLI')
            if self._cli_thread is None:
                self._cli_thread = threading.Thread(target=self._cli_worker,
                                                    daemon=True)
                self._cli_thread.start()
            return self._cli_q.put(msg[1])
        if kind == 'move' and self.allow_move:
            self._apply_move(*msg[1:])
        elif kind == 'wall_move' and self.layout:
            i, x, y = msg[1:]
            if 0 <= i < len(self.layout['walls']):
                w = self.layout['walls'][i]
                w.update(x=x, y=y)
                # Move the wall Mininet-WiFi applies too, then let every
                # station recompute its RSSI against the new wall position.
                if update_active_wall(w['name'], x=x, y=y):
                    self._walls_dirty = True
                    self._relink()
        elif kind == 'pic_move' and self.layout:
            i, x, y = msg[1:]
            if 0 <= i < len(self.layout['pictures']):
                self.layout['pictures'][i].update(x=x, y=y)
        elif kind == 'term':
            self._term(msg[1])
        elif kind == 'assoc':
            self._assoc(msg[1], msg[2])
        elif kind == 'disassoc':
            self._disassoc(msg[1])

    def _loop(self):
        last = None
        while not self._stop.is_set():
            # 1) requests from the window
            while True:
                try:
                    msg = self._from_win.get_nowait()
                except queue.Empty:
                    break
                except (EOFError, OSError):
                    break
                try:
                    with NODE_LOCK:            # never beside an API call
                        self._handle(msg)
                except Exception as e:         # keep serving the window
                    self._notice('request %s failed (%s)' % (msg[0], e))
            with NODE_LOCK:
                self._retry_pending()
            # 2) send fresh data if something changed
            if not self._proc.is_alive():      # window was closed
                self.closed.set()
                if self.exit_on_close and not self._stop.is_set():
                    self.exit_cli('the viewer window was closed')
                return
            try:
                data = self._data()
                if data != last:
                    self._to_win.put(data)
                    last = data
            except Exception:
                pass
            self._stop.wait(self.refresh)

    # ------------------------------------------------------ shutdown ----
    def wait(self, timeout=None):
        """Block until the window is closed (returns True when it is)."""
        return self.closed.wait(timeout)

    def exit_cli(self, reason='closing'):
        """Make the Mininet CLI running in the main thread exit, as if
        "exit" had been typed in it: your script then goes on with
        gui.stop() / net.stop() and everything closes."""
        if self._exiting:
            return
        self._exiting = True
        threading.Thread(target=self._exit_worker, args=(reason,),
                         daemon=True).start()

    def _exit_worker(self, reason):
        main = threading.main_thread()
        if not main.is_alive():
            return
        cli = _main_cli(main)
        for _ in range(10):                    # the CLI may be starting
            if cli is not None or _in_wait(main):
                break
            time.sleep(0.2)
            cli = _main_cli(main)
        if cli is None:
            if _in_wait(main):
                return                         # gui.wait() returns by itself
            print('\n*** custom_gui: %s - no Mininet CLI running, sending '
                  'Ctrl+C to your script' % reason, flush=True)
            return _interrupt(main)
        print('\n*** custom_gui: %s - sending "exit" to the Mininet CLI'
              % reason, flush=True)
        if _type_into_stdin('exit\n') and _left(main, cli, 3.0):
            return
        try:                                   # plan B: Ctrl+C + no new loop
            cli.cmdloop = lambda *a, **k: None
        except Exception:
            pass
        _interrupt(main)
        if not _left(main, cli, 3.0):
            print('*** custom_gui: the CLI did not exit, type "exit" in it',
                  flush=True)

    def stop(self):
        self._stop.set()
        if self._proc is not None and self._proc.is_alive():
            self._to_win.put(None)
            self._proc.join(2)
            if self._proc.is_alive():
                self._proc.terminate()


# ==========================================================================
# Part 4 - the window (separate process, Tkinter only)
# ==========================================================================

# The shared UI toolkit (themes, ribbon, device tree, picture adjustments,
# icons) is imported from ui_common.py at the top of this file.


KIND_LABEL = {'ap': 'access point', 'sta': 'station', 'car': 'car',
              'ctrl': 'controller', 'switch': 'switch', 'host': 'host'}
CLIENT_KINDS = ('sta', 'car')
VIEW_ICONS = {'Controls (F1)': 'help', 'Search (Ctrl+K)': 'search',
              'GPU view': 'gpu'}
PKT_SPEEDS = [('Real time (1x)', 1.0), ('Slowed 0.5x', 0.5),
              ('Slowed 0.25x', 0.25), ('Slowed 0.1x', 0.1),
              ('Slowed 0.05x', 0.05), ('Paused', 0.0)]
PKT_MULTS = [('x0.01', 0.01), ('x0.1', 0.1), ('x0.25', 0.25), ('x0.5', 0.5),
             ('x1', 1.0), ('x2', 2.0), ('x5', 5.0), ('x10', 10.0)]
PKT_TRAVEL = 0.45          # seconds of "real time" a dot takes on a link
PKT_MAX_RATE = 40.0        # dots per second per link, at most


def _safe_color(c, default='#999999'):
    c = str(c or '')
    if len(c) == 7 and c[0] == '#':
        try:
            int(c[1:], 16)
            return c
        except ValueError:
            pass
    return default


def _g(v):
    try:
        return '%g' % round(float(v), 2)
    except (TypeError, ValueError):
        return str(v)


def _rate(pps, bps):
    if bps >= 1e6:
        b = '%.1f MB/s' % (bps / 1e6)
    elif bps >= 1e3:
        b = '%.1f kB/s' % (bps / 1e3)
    else:
        b = '%d B/s' % bps
    return '%s pkt/s, %s' % (_g(pps), b)


try:                                    # design system (ui_kit.py)
    from . import ui_kit
    from .ui_common import Declutter, detail_level, on_screen, LABEL_MODES
except ImportError:
    import ui_kit
    from ui_common import Declutter, detail_level, on_screen, LABEL_MODES

MOTION_MODES = [('smooth', 'Smooth'), ('instant', 'Instant (no animations)')]
TITLEBAR_MODES = [('custom', 'Custom (compact)'), ('system', 'System')]
IDLE_MS, BACKGROUND_MS = 250, 600       # tick when nothing moves / unfocused


class _Window(object):
    HIT = 16           # px radius for clicking a node

    def __init__(self, inq, outq, cfg):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.inq, self.outq, self.cfg = inq, outq, cfg
        self.props = Properties('gui')
        theme = cfg.get('theme') or self.props.get('ui', 'theme', 'light')
        if theme not in THEMES:
            theme = 'light'
        C.clear()
        C.update(THEMES[theme])
        self.data = {'nodes': [], 'links': [], 'traffic': []}
        self.layout = {'walls': [], 'pictures': [], 'warnings': [],
                       'locked_devices': []}
        self.local = {}            # name -> (xyz, until_time) while dragging
        self.auto_pos = {}         # auto-placed controllers
        self.hits, self.wall_hits = [], []
        self.hover = self.hover_wall = None
        self.mouse = (0, 0)
        self.drag = None
        self.t0 = time.time()
        self.fitted = False
        self.user_view = False     # becomes True once you rotate/pan/zoom
        self.pic_src, self.pic_tk, self.pic_raw = {}, {}, {}
        self.selected = None       # device chosen in the devices list
        self.sel_item = None       # ('wall' | 'pic', index)
        self.dots, self.acc = [], {}
        self.sim_t, self.last_frame = 0.0, time.time()
        self.notice = ('', 0)
        self.tree, self.details = None, {}
        self._tree_t = 0
        self._anim_fns, self._pkt_drawn, self._status_t = [], False, 0.0

        # camera
        self.yaw, self.pitch = math.radians(-30), math.radians(55)
        self.scale, self.pan = 1.0, [0.0, 0.0]
        self.target = (0.0, 0.0, 0.0)

        root = self.root = tk.Tk()
        apply_ui_scale(root, self.props.get('ui', 'scale', '100%'))
        root.title(cfg['title'])
        root.configure(bg=C['bar'])
        style_ttk(root)
        ui_kit.Motion.load()
        self.v_motion = tk.StringVar(value=ui_kit.Motion.mode)
        self.v_motion.trace_add('write', lambda *a: (
            ui_kit.Motion.set(self.v_motion.get()),
            self.toasts.show('Animations: %s.' % self.v_motion.get())))
        self.v_titlebar = tk.StringVar(
            value=self.props.get('ui', 'titlebar', 'custom'))
        self.v_gpu_pause = tk.BooleanVar(
            value=self.props.get('ui', 'gpu_pauses_canvas', True))
        self.v_guide = tk.BooleanVar(value=self.props.get('ui', 'guide',
                                                          True))
        self.props.bind('ui', [('titlebar', self.v_titlebar),
                               ('gpu_pauses_canvas', self.v_gpu_pause),
                               ('guide', self.v_guide)])
        self.titlebar = None
        if self.v_titlebar.get() == 'custom':
            self.titlebar = ui_kit.TitleBar(tk, root, cfg['title'],
                                            self.on_close,
                                            on_search=self.open_palette)
            if not self.titlebar.active:
                self.titlebar = None
        self.toasts = ui_kit.Toasts(root)
        self.gl = None
        self.decl, self.lod = Declutter(), 3     # labels (see redraw)
        self.label_mode = tk.StringVar(
            value=self.props.get('ui', 'label_mode', 'auto'))
        self.props.bind('ui', [('label_mode', self.label_mode)])
        self._focused = True
        root.bind('<FocusIn>', lambda e: setattr(self, '_focused', True))
        root.bind('<FocusOut>', lambda e: setattr(self, '_focused', False))
        w, h = cfg['size']
        V = tk.BooleanVar
        self.v_ranges, self.v_outline = V(value=True), V(value=False)
        self.v_sphere, self.v_anim = V(value=True), V(value=True)
        self.v_labels, self.v_walls = V(value=True), V(value=True)
        self.v_pics, self.v_badges = V(value=True), V(value=True)
        self.v_pkts, self.v_rates = V(value=True), V(value=False)
        self.v_locks = V(value=False)
        self.v_links = V(value=True)
        self.cli_win, self.live_wins = None, {}
        self.view_applied = False
        self.v_dark = V(value=theme == 'dark')
        self.wall_mode_label = tk.StringVar(value=WALL_MODES[1][1])
        self.pkt_speed = tk.StringVar(value=PKT_SPEEDS[0][0])
        self.pkt_mult = tk.StringVar(value='x1')
        self.tip_mode = tk.StringVar(value='basic')
        self.props.bind('ui', [
            ('ranges', self.v_ranges), ('outline', self.v_outline),
            ('sphere', self.v_sphere), ('animation', self.v_anim),
            ('labels', self.v_labels), ('walls', self.v_walls),
            ('pictures', self.v_pics), ('badges', self.v_badges),
            ('links', self.v_links), ('packets', self.v_pkts),
            ('rates', self.v_rates), ('respect_locks', self.v_locks),
            ('wall_mode', self.wall_mode_label),
            ('packet_speed', self.pkt_speed), ('packet_mult', self.pkt_mult),
            ('tooltips', self.tip_mode)])
        # navigation, accessibility, performance: same code and settings
        # names as the editor (ui_common.py), kept in profile/gui.ini
        self.nav_mode = tk.StringVar(value='mouse')
        self.v_navpad, self.v_fps = V(value=True), V(value=False)
        self.ui_scale = tk.StringVar(value='100%')
        self.quality = tk.StringVar(value='auto')
        self.v_camsave = V(value=False)
        self.props.bind('input', [('mode', self.nav_mode),
                                  ('nav_buttons', self.v_navpad)])
        self.props.bind('ui', [('scale', self.ui_scale)])
        self.props.bind('performance', [('quality', self.quality),
                                        ('show_fps', self.v_fps)])
        self.props.bind('camera', [('remember', self.v_camsave)])
        self.perf = Perf(self.quality.get())
        self.quality.trace_add('write', lambda *a: (
            self.perf.set_mode(self.quality.get()), self.redraw()))
        self.navpad = _NavPad(self)
        self.longpress = _LongPress(self)
        self.cam_saver = _CamSaver(self)
        geo = self.props.get('window', 'geometry', '')
        if geo:
            root.geometry(geo)
        root.protocol('WM_DELETE_WINDOW', self.on_close)
        self.build_ribbon()
        tab = self.props.get('window', 'ribbon_tab', 'View')
        if tab in self.ribbon.tabs:
            self.ribbon.select(tab)
        if self.props.get('window', 'ribbon_collapsed', False):
            self.ribbon.toggle()
        self.guide = ui_kit.Guide(tk, root, self.guide_steps,
                                  self.guide_action)
        if self.v_guide.get():
            self.guide.frame.pack(side='top', fill='x')
        else:
            self.guide.visible = False

        self.status = tk.Label(root, anchor='nw', justify='left', padx=10,
                               pady=4, bg=C['bar'], fg=C['text'], height=6,
                               font=ui_kit.FONT)
        self.status.pack(side='bottom', fill='x')
        self.canvas = tk.Canvas(root, width=w, height=h, bg=C['bg'],
                                highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)

        cv = self.canvas
        cv.bind('<Configure>', self.on_resize)
        cv.bind('<ButtonPress-1>', self.on_press)
        cv.bind('<B1-Motion>', self.on_drag)
        cv.bind('<ButtonRelease-1>', self.on_release)
        for b in ('2', '3'):            # right / middle drag: pan; click: menu
            cv.bind('<ButtonPress-%s>' % b, self.on_pan_start)
            cv.bind('<B%s-Motion>' % b, self.on_pan)
            cv.bind('<ButtonRelease-%s>' % b, self.on_pan_end)
        cv.bind('<Motion>', self.on_motion)
        cv.bind('<Leave>', lambda e: (self.set_hover(None, None),
                                      self._nav_hover(None)))
        cv.bind('<Double-Button-1>', self.on_double)
        bind_navigation(self, cv)       # wheel, touchpad (ui_common.py)
        for key, fn in (('t', self.view_top), ('3', self.view_3d),
                        ('f', self.fit), ('d', self.open_tree),
                        ('c', self.open_cli)):
            root.bind('<Key-%s>' % key, lambda e, f=fn: f())
        for key, var in (('s', self.v_sphere), ('a', self.v_anim),
                         ('w', self.v_walls), ('p', self.v_pics),
                         ('k', self.v_pkts)):
            root.bind('<Key-%s>' % key, lambda e, v=var: (v.set(not v.get()),
                                                          self.on_toggle()))
        root.bind('<Control-F1>', lambda e: self.ribbon.toggle())
        root.bind('<Key>', self.on_key)  # camera keys (arrows, + / -, Home)
        for seq in ('<Control-k>', '<Control-K>', '<Control-space>'):
            root.bind(seq, lambda e: (self.open_palette(), 'break')[1])
        root.bind('<F1>', lambda e: self.show_controls())
        root.bind('<Shift-F10>', lambda e: self.menu_for_selection())
        self.on_toggle()
        root.after(50, self.tick)
        root.after(400, lambda: self.send(('tool', 'list')))

    # ---------------------------------------------------------- ribbon ----
    def _btn(self, parent, text, cmd, width=None, side='left', accent=False):
        b = ui_kit.flat_button(self.tk, parent, text, cmd, accent=accent,
                               icon_name=VIEW_ICONS.get(text), width=width,
                               compact=True)
        b.pack(side=side, padx=2, pady=1)
        return b

    def _check(self, parent, text, var, cmd=None, side='left'):
        c = self.tk.Checkbutton(parent, text=text, variable=var, bg=C['bar'],
                                fg=C['text'], selectcolor=C['btn'],
                                activebackground=C['bar'],
                                activeforeground=C['text'],
                                highlightthickness=0,
                                font=('TkDefaultFont', 9),
                                command=cmd or self.on_toggle)
        c.pack(side=side, padx=2, anchor='w')
        return c

    def build_ribbon(self):
        tk, ttk = self.tk, self.ttk
        rb = self.ribbon = _Ribbon(tk, self.root)
        rb.frame.pack(fill='x')

        def rows(g):
            r1, r2 = tk.Frame(g, bg=C['bar']), tk.Frame(g, bg=C['bar'])
            r1.pack(anchor='w')
            r2.pack(anchor='w')
            return r1, r2

        def combo(parent, var, values, width):
            cb = ttk.Combobox(parent, textvariable=var, values=values,
                              state='readonly', width=width)
            cb.pack(side='left', padx=2)
            cb.bind('<<ComboboxSelected>>', lambda e: (
                self.on_toggle(), self.canvas.focus_set()))
            return cb

        vt = rb.tab('View')
        g = rb.group(vt, 'CAMERA')
        r1, r2 = rows(g)
        self._btn(r1, '3D view', self.view_3d, width=8)
        self._btn(r1, 'Top view', self.view_top, width=8)
        self._btn(r2, 'Fit', self.fit, width=8)
        self._btn(r2, 'Saved view', self.restore_view, width=8)
        self._btn(r1, 'Save view', self.save_view, width=8)
        g = rb.group(vt, 'WALLS IN FRONT OF THE CAMERA')
        self.cb_mode = combo(g, self.wall_mode_label,
                             [l for _, l in WALL_MODES], 24)
        g = rb.group(vt, 'THEME')
        self._check(g, 'Dark mode', self.v_dark, self.toggle_theme)

        st = rb.tab('Show')
        g = rb.group(st, 'RANGES')
        r1, r2 = rows(g)
        self.cb_ranges = self._check(r1, 'Ranges', self.v_ranges)
        self.cb_outline = self._check(r1, 'outline only', self.v_outline)
        self._check(r2, 'Sphere', self.v_sphere)
        g = rb.group(st, 'SCENE')
        r1, r2 = rows(g)
        self._check(r1, 'Labels', self.v_labels)
        labels_row = r1                  # label-mode box added below
        self._check(r1, 'Links', self.v_links)
        self._check(r1, 'Walls', self.v_walls)
        self._check(r2, 'Pictures', self.v_pics)
        self._check(r2, 'Animation', self.v_anim)
        g = rb.group(st, 'ACCESS POINTS')
        self._check(g, 'Connected devices badge', self.v_badges)

        pt = rb.tab('Packets')
        g = rb.group(pt, 'LIVE TRAFFIC  (K)')
        r1, r2 = rows(g)
        self._check(r1, 'Show packets', self.v_pkts)
        self._check(r2, 'Rates on links', self.v_rates)
        g = rb.group(pt, 'SPEED')
        combo(g, self.pkt_speed, [l for l, _ in PKT_SPEEDS], 14)
        g = rb.group(pt, 'MULTIPLIER  (dots per packet)')
        combo(g, self.pkt_mult, [l for l, _ in PKT_MULTS], 7)
        g = rb.group(pt, 'NOW')
        self.lbl_rate = tk.Label(g, text='no traffic', bg=C['bar'],
                                 fg=C['muted'], width=30, anchor='w',
                                 font=('TkDefaultFont', 9))
        self.lbl_rate.pack()

        tt = rb.tab('Tools')
        g = rb.group(tt, 'DEVICES  (D)')
        r1, r2 = rows(g)
        self._btn(r1, 'Devices list', self.open_tree, width=12, accent=True)
        self._btn(r2, 'Live config...', self.live_for_selected, width=12)
        g = rb.group(tt, 'MININET')
        self._btn(g, 'CLI terminal', self.open_cli, width=12, accent=True)
        g = rb.group(tt, 'TOOLTIPS')
        for val, text in (('basic', 'Basic'), ('advanced', 'Advanced')):
            tk.Radiobutton(g, text=text, value=val, variable=self.tip_mode,
                           bg=C['bar'], fg=C['text'], selectcolor=C['btn'],
                           activebackground=C['bar'],
                           activeforeground=C['text'], highlightthickness=0,
                           command=self.redraw).pack(side='left', padx=2)
        g = rb.group(tt, 'LOCKS')
        self._check(g, 'Respect device locks of the file', self.v_locks)
        g = rb.group(tt, 'MEASURE & TEST')
        r1, r2 = rows(g)
        self._btn(r1, 'Measure all', lambda: self.run_tool('measure'),
                  width=11, accent=True)
        self._btn(r1, 'Wall cost', lambda: self.run_tool('walls'), width=10)
        self._btn(r2, 'Roaming test', lambda: self.run_tool(
            'roaming', {'station': self.selected} if self.selected and
            self.node(self.selected) and self.node(self.selected)['kind']
            in CLIENT_KINDS else None), width=11)
        self._btn(r2, 'Output', self.show_tool_output, width=10)
        g = rb.group(tt, 'ADD-ONS  (your scripts in src/top/addons)')
        r1, r2 = rows(g)
        self.addon_var = tk.StringVar()
        self.addon_box = ttk.Combobox(r1, textvariable=self.addon_var,
                                      state='readonly', width=26)
        self.addon_box.pack(side='left', padx=2)
        self._btn(r1, 'Run', self.run_addon, width=6, accent=True)
        self._btn(r2, 'Stop', lambda: self.send(
            ('tool', 'stop', self.addon_key())), width=6)
        self._btn(r2, 'New...', self.new_addon, width=6)
        self._btn(r2, 'Refresh', lambda: self.send(('tool', 'list')),
                  width=7)
        self.tool_items, self.tool_win = [], None

        def pair_combo(parent, var, pairs, width, after=None):
            shown = tk.StringVar(value=label_of(pairs, var.get()))
            cb = ttk.Combobox(parent, textvariable=shown, state='readonly',
                              values=[l for _, l in pairs], width=width)
            cb.pack(side='left', padx=2)

            def picked(e=None):
                var.set(key_of(pairs, shown.get()))
                if after:
                    after()
                self.canvas.focus_set()
            cb.bind('<<ComboboxSelected>>', picked)
            var.trace_add('write', lambda *a: shown.set(
                label_of(pairs, var.get())))
            return cb

        pair_combo(labels_row, self.label_mode, LABEL_MODES, 20,
                   after=self.redraw)
        stt = rb.tab('Settings')
        g = rb.group(stt, 'NAVIGATION')
        r1, r2 = rows(g)
        pair_combo(r1, self.nav_mode, NAV_MODES, 10)
        self._check(r2, 'On-screen buttons', self.v_navpad)
        g = rb.group(stt, 'PERFORMANCE')
        r1, r2 = rows(g)
        tk.Label(r1, text='quality:', bg=C['bar'], fg=C['muted'],
                 font=('TkDefaultFont', 8)).pack(side='left')
        pair_combo(r1, self.quality, QUALITY_LABELS, 15)
        self._check(r2, 'Show frame time', self.v_fps)
        g = rb.group(stt, 'UI SIZE  (after a restart)')
        pair_combo(g, self.ui_scale, [(v, v) for v in UI_SCALES], 6,
                   after=lambda: setattr(self, 'notice', (
                       'UI size %s: restart the viewer to apply it'
                       % self.ui_scale.get(), time.time() + 6)))
        g = rb.group(stt, 'CAMERA')
        self._check(g, 'Remember in the topology file', self.v_camsave)
        g = rb.group(stt, 'MOTION')
        r1, r2 = rows(g)
        pair_combo(r1, self.v_motion, MOTION_MODES, 16)
        self._check(r2, 'Next-step guide', self.v_guide,
                    cmd=lambda: self.guide.set_visible(self.v_guide.get()))
        g = rb.group(stt, 'WINDOW & GPU')
        r1, r2 = rows(g)
        pair_combo(r1, self.v_titlebar, TITLEBAR_MODES, 16,
                   after=lambda: self.toasts.show(
                       'Title bar: restart the viewer to apply.'))
        self._btn(r2, 'GPU view', self.toggle_gpu, width=10)
        self._check(r2, 'Pause canvas', self.v_gpu_pause, cmd=lambda: None)
        g = rb.group(stt, 'HELP')
        r1, r2 = rows(g)
        self._btn(r1, 'Controls (F1)', self.show_controls, width=13)
        self._btn(r2, 'Search (Ctrl+K)', self.open_palette, width=13)

    def on_toggle(self):
        if self.v_ranges.get():
            self.cb_outline.pack(side='left', after=self.cb_ranges)
        else:
            self.cb_outline.pack_forget()
        self.cb_mode.config(state='readonly' if self.v_walls.get()
                            else 'disabled')
        if not self.v_pkts.get():
            self.dots = []
        self.redraw()

    def toggle_theme(self):
        name = 'dark' if self.v_dark.get() else 'light'
        self.toasts.show('%s mode.' % name.capitalize())
        apply_theme(self.root, name)
        self.props.set('ui', 'theme', name)
        self.props.save()
        if self.tree and self.tree.alive:
            self.tree.refresh()
        self.redraw()

    def wall_mode(self):
        lab = self.wall_mode_label.get()
        for k, l in WALL_MODES:
            if l == lab:
                return k
        return 'solid'

    def on_resize(self, e):
        self._wh = (max(e.width, 200), max(e.height, 200))
        if self.user_view or not self.placed():
            self.redraw()
        else:
            self.fit(False)            # keep the network centred until you move the view

    # ------------------------------------------------------------ data ----
    def tick(self):
        changed = False
        try:
            while True:
                item = self.inq.get_nowait()
                if item is None:
                    self.on_close()            # keeps the window settings
                    return
                if isinstance(item, dict) and item.get('type') == 'layout':
                    self.layout = item
                    self.pic_src, self.pic_tk = {}, {}
                    visibility = (item.get('view') or {}).get('visibility') or {}
                    for key, toggle in (('pictures', self.v_pics), ('walls', self.v_walls)):
                        if isinstance(visibility.get(key), bool):
                            toggle.set(visibility[key])
                    if not self.user_view:
                        self.fitted = False
                elif isinstance(item, dict) and item.get('type') == 'cli_out':
                    if self.cli_win:
                        self.cli_win.append(item.get('text', ''))
                    continue
                elif isinstance(item, dict) and item.get('type') == 'cli_done':
                    if self.cli_win:
                        self.cli_win.done()
                    continue
                elif isinstance(item, dict) and item.get('type') == 'tools':
                    self.set_tools(item.get('items') or [])
                    continue
                elif isinstance(item, dict) and item.get('type') == 'tool_out':
                    self.tool_out(item.get('key', ''), item.get('text', ''))
                    continue
                elif isinstance(item, dict) and item.get('type') == 'notice':
                    self.notice = (item.get('text', ''), time.time() + 8)
                else:
                    old = self.data
                    self.data = item
                    self.data.setdefault('traffic', [])
                    self.update_rate_label()
                    if not self.v_rates.get() and _without_traffic(item) == \
                            _without_traffic(old):
                        continue    # only rates changed: the packet layer shows it
                changed = True
        except queue.Empty:
            pass
        except (EOFError, OSError):
            pass
        now = time.time()
        dt, self.last_frame = min(now - self.last_frame, 0.5), now
        self.update_packets(dt)
        if changed and not self.fitted and self.placed():
            cam = (self.layout.get('view') or {}).get('last')
            if not self.view_applied and cam and apply_camera(self, cam):
                self.view_applied = True        # where the editor left it
                self.redraw()
            else:
                self.fit()
            self.fitted = True
            self.root.after(700, self.cam_saver.arm)   # initial camera set
        gpu_only = self.gl is not None and self.v_gpu_pause.get()
        if gpu_only:
            pass                                # the GPU view draws
        elif changed or self.drag:
            self.redraw()
            self._pkt_drawn = bool(self.dots)
        elif self.v_anim.get():
            self.animate()
            self._pkt_drawn = bool(self.dots)
        elif self.dots or self._pkt_drawn:     # last frame clears the dots
            self.animate(('pkt',))
            self._pkt_drawn = bool(self.dots)
        if now - self._status_t > 0.5:          # notices expire on time
            self._status_t = now
            self.update_status(self.positions(),
                               dict((n['name'], n) for n in self.data['nodes']))
            self.guide.refresh()
        if changed and self.tree and self.tree.alive and \
                now - self._tree_t > 1.0:
            self._tree_t = now
            self.tree.refresh()
        # frame rate follows the quality level (30 / 20 / 12 fps); with
        # nothing moving, or the window in the background, tick slower
        delay = max(20, int(1000 / self.perf.q('fps')))
        busy = changed or self.drag or self.dots or (
            self.v_anim.get() and not gpu_only)
        if not busy:
            delay = max(delay, IDLE_MS)
        if not self._focused and not changed and not self.drag:
            delay = max(delay, BACKGROUND_MS)
        self.root.after(delay, self.tick)

    def node(self, name):
        for n in self.data['nodes']:
            if n['name'] == name:
                return n
        return None

    def positions(self):
        """name -> xyz for every drawable node (incl. auto/local ones)."""
        now = time.time()
        pos = {}
        for n in self.data['nodes']:
            loc = self.local.get(n['name'])
            if loc and (loc[1] > now or (self.drag and self.drag.get('name') == n['name'])):
                pos[n['name']] = loc[0]
            elif n['xyz'] is not None:
                pos[n['name']] = n['xyz']
        # place controllers that have no position: behind the network
        placed = [p for name, p in pos.items()]
        if placed:
            xs = [p[0] for p in placed]; ys = [p[1] for p in placed]
            span = max(max(xs) - min(xs), max(ys) - min(ys), 50)
            cx, top = (min(xs) + max(xs)) / 2, max(ys)
        else:
            span, cx, top = 100, 50, 50
        ctrls = [n for n in self.data['nodes']
                 if n['kind'] == 'ctrl' and n['name'] not in pos]
        for i, n in enumerate(ctrls):
            off = (i - (len(ctrls) - 1) / 2) * span * 0.35
            pos[n['name']] = (cx + off, top + span * 0.45, 0.0)
            self.auto_pos[n['name']] = True
        return pos

    def placed(self):
        return any(n['xyz'] is not None for n in self.data['nodes']) or \
            bool(self.layout.get('walls') or self.layout.get('pictures'))

    def walls(self):
        return self.layout.get('walls') or []

    def in_wall(self, p):
        for w in self.walls():
            if wall_contains_point(w, p):
                return w
        return None

    def clients_of(self, ap):
        return [n for n in self.data['nodes']
                if n['kind'] in CLIENT_KINDS and n.get('ap') == ap]

    # ---------------------------------------------------------- camera ----
    def project(self, x, y, z):
        """world -> (screen x, screen y, depth). Bigger depth = farther."""
        tx, ty, tz = self.target
        dx, dy, dz = x - tx, y - ty, z - tz
        cy, sy = math.cos(self.yaw), math.sin(self.yaw)
        x1 = dx * cy - dy * sy
        y1 = dx * sy + dy * cy
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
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
        """Canvas size. Cached from <Configure> events: project() runs for
        every drawn point, and asking Tk each time cost two round trips
        per point (most of the redraw time)."""
        wh = getattr(self, '_wh', None)
        if wh is None:
            wh = (max(self.canvas.winfo_width(), 200),
                  max(self.canvas.winfo_height(), 200))
            if self.canvas.winfo_width() > 1:    # mapped: size is real
                self._wh = wh
        return wh

    def world_box(self):
        pos = self.positions()
        ranges = {n['name']: n['range'] for n in self.data['nodes']}
        xs_lo = [p[0] - ranges.get(k, 0) for k, p in pos.items()]
        xs_hi = [p[0] + ranges.get(k, 0) for k, p in pos.items()]
        ys_lo = [p[1] - ranges.get(k, 0) for k, p in pos.items()]
        ys_hi = [p[1] + ranges.get(k, 0) for k, p in pos.items()]
        for w in self.walls():
            for x, y in wall_corners(w):
                xs_lo.append(x); xs_hi.append(x)
                ys_lo.append(y); ys_hi.append(y)
        for p in self.layout.get('pictures') or []:
            if p.get('visible', True):
                for x, y, _ in self.pic_corners(p):
                    xs_lo.append(x); xs_hi.append(x)
                    ys_lo.append(y); ys_hi.append(y)
        if not xs_lo:
            return 0, 0, 100, 100
        return min(xs_lo), min(ys_lo), max(xs_hi), max(ys_hi)

    def fit(self, smooth=True):
        if smooth:
            return ui_kit.smooth_camera(self, lambda: self.fit(False))
        lo_x, lo_y, hi_x, hi_y = self.world_box()
        zs = [p[2] for p in self.positions().values()] or [0]
        self.target = ((lo_x + hi_x) / 2, (lo_y + hi_y) / 2, (min(zs) + max(zs)) / 2)
        w, h = self.size()
        span = max(hi_x - lo_x, hi_y - lo_y, 1)
        self.scale = 0.8 * min(w, h) / span
        self.pan = [0.0, 0.0]
        self.redraw()

    def view_top(self):
        def go():
            self.yaw, self.pitch = 0.0, 0.0
            self.fit(False)
        ui_kit.smooth_camera(self, go)

    def view_3d(self):
        def go():
            self.yaw, self.pitch = math.radians(-30), math.radians(55)
            self.fit(False)
        ui_kit.smooth_camera(self, go)

    def go_to(self, name):
        p = self.positions().get(name)
        if p is None:
            return

        def go():
            self.target = tuple(p)
            self.pan = [0.0, 0.0]
        self.user_view = True
        self.selected = name
        ui_kit.smooth_camera(self, go)
        self.redraw()

    # ----------------------------------------------------------- mouse ----
    def node_at(self, x, y):
        best, bd = None, self.HIT
        for name, sx, sy in self.hits:
            d = math.hypot(sx - x, sy - y)
            if d <= bd:
                best, bd = name, d
        return best

    def wall_at(self, x, y, unlocked=False):
        for i, pts in reversed(self.wall_hits):
            if _in_poly(x, y, pts) and not (
                    unlocked and self.walls()[i].get('locked')):
                return i
        return None

    def pic_at(self, x, y, unlocked=True):
        if not self.v_pics.get():
            return None
        pics = self.layout.get('pictures') or []
        for i in range(len(pics) - 1, -1, -1):
            p = pics[i]
            if not p.get('visible', True) or (unlocked and p.get('locked')):
                continue
            if _in_poly(x, y, [self.project(*c)[:2]
                               for c in self.pic_corners(p)]):
                return i
        return None

    def movable(self, name):
        return self.cfg.get('allow_move', True) and not (
            self.v_locks.get() and
            name in (self.layout.get('locked_devices') or []))

    def on_press(self, e):
        self.press = (e.x, e.y)
        act = self.navpad.at(e.x, e.y) if self.v_navpad.get() else None
        if act:                                  # on-screen camera button
            self.drag = None
            self.navpad.press(act)
            return
        self.longpress.begin(e)
        name = self.node_at(e.x, e.y)
        if name:
            self.selected = name          # a station shows its routine path
        if name and self.movable(name):
            xyz = self.positions()[name]
            self.drag = {'mode': 'node', 'name': name, 'xyz': xyz,
                         'orig': tuple(xyz), 'start': (e.x, e.y), 'sent': 0}
            return
        if name:
            self.notice = ('%s is locked in the file (Tools tab: '
                           '"Respect device locks")' % name, time.time() + 4)
        i = self.wall_at(e.x, e.y, unlocked=True) if self.v_walls.get() \
            else None
        if i is not None:
            w = self.walls()[i]
            mx, my = self.unproject(e.x, e.y, w['z'])
            self.sel_item = ('wall', i)
            self.drag = {'mode': 'wall', 'i': i, 'moved': False,
                         'off': (w['x'] - mx, w['y'] - my)}
            return
        i = self.pic_at(e.x, e.y)
        if i is not None:
            p = self.layout['pictures'][i]
            mx, my = self.unproject(e.x, e.y, p['z'])
            self.sel_item = ('pic', i)
            self.drag = {'mode': 'pic', 'i': i, 'moved': False,
                         'off': (p['x'] - mx, p['y'] - my)}
            return
        if e.state & 0x0001:            # Shift + drag empty space: pan
            self.drag = {'mode': 'pan', 'last': (e.x, e.y), 'moved': False}
            return
        self.drag = {'mode': 'rotate', 'last': (e.x, e.y), 'moved': False}

    def on_drag(self, e):
        self.longpress.moved(e)
        d = self.drag
        if not d:
            return
        self.mouse = (e.x, e.y)
        if d['mode'] == 'pan':
            d['moved'] = d['moved'] or math.hypot(
                e.x - self.press[0], e.y - self.press[1]) > 3
            lx, ly = d['last']
            d['last'] = (e.x, e.y)
            return cam_pan(self, e.x - lx, e.y - ly)
        if d['mode'] == 'rotate':
            d['moved'] = d['moved'] or math.hypot(
                e.x - self.press[0], e.y - self.press[1]) > 3
            self.user_view = True
            lx, ly = d['last']
            self.yaw += (e.x - lx) * 0.01
            self.pitch = min(max(self.pitch + (e.y - ly) * 0.01, 0.0),
                             PITCH_MAX)
            d['last'] = (e.x, e.y)
        elif d['mode'] in ('wall', 'pic'):
            d['moved'] = True
            obj = (self.walls() if d['mode'] == 'wall'
                   else self.layout['pictures'])[d['i']]
            mx, my = self.unproject(e.x, e.y, obj['z'])
            nx, ny = mx + d['off'][0], my + d['off'][1]
            if d['mode'] == 'wall':
                test = dict(obj, x=nx, y=ny)
                pos = self.positions()
                bad = any(walls_overlap(test, o) for j, o in
                          enumerate(self.walls()) if j != d['i']) or \
                    any(wall_contains_point(test, p) for p in pos.values())
                if bad:
                    self.notice = ('walls cannot overlap other walls or '
                                   'devices', time.time() + 2)
                    self.redraw()
                    return
            obj['x'], obj['y'] = round(nx, 3), round(ny, 3)
        else:
            x, y, z = d['xyz']
            if e.state & 0x0001:                       # Shift: change height
                z = z - (e.y - d['start'][1]) / self.scale
                z = max(z, 0.0)
                d['start'] = (e.x, e.y)
            else:
                x, y = self.unproject(e.x, e.y, z)
            new = (x, y, z)
            if self.in_wall(new):                      # never inside a wall
                ox, oy, oz = d['xyz']
                for cand in ((x, oy, z), (ox, y, z), d['xyz']):
                    if not self.in_wall(cand):
                        new = cand
                        break
                self.notice = ('devices cannot go inside walls',
                               time.time() + 2)
            d['xyz'] = new
            self.local[d['name']] = (new, time.time() + 2.0)
            if time.time() - d['sent'] > 0.15:         # don't flood Mininet
                self.send_move(d['name'], new)
                d['sent'] = time.time()
        self.redraw()

    def on_release(self, e):
        self.longpress.cancel()
        self.navpad.release()
        d, self.drag = self.drag, None
        if d and d['mode'] == 'node':
            if tuple(d['xyz']) != d.get('orig'):    # a click is not a move
                self.send_move(d['name'], d['xyz'])
                self.local[d['name']] = (d['xyz'], time.time() + 2.0)
        elif d and d['mode'] in ('wall', 'pic') and d['moved']:
            obj = (self.walls() if d['mode'] == 'wall'
                   else self.layout['pictures'])[d['i']]
            self.send(('%s_move' % d['mode'], d['i'], obj['x'], obj['y']))
        elif d and d['mode'] in ('rotate', 'pan') and not d['moved']:
            self.sel_item = None
            self.selected = None
        self.redraw()

    def on_double(self, e):
        name = self.node_at(e.x, e.y)
        if name:
            self.open_details(name)
        else:
            self.fit()

    def send(self, msg):
        try:
            self.outq.put(msg)
        except Exception:
            pass

    def send_move(self, name, xyz):
        self.send(('move', name) + tuple(round(v, 2) for v in xyz))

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
            self.context_menu(e.x, e.y, e.x_root, e.y_root)

    def zoom(self, e, direction):
        cam_zoom(self, 1.15 if direction > 0 else 1 / 1.15, e.x, e.y)

    def _nav_hover(self, act):
        if act != self.navpad.hover:
            self.navpad.hover = act
            self.redraw()

    def on_key(self, e):
        """Camera keys (arrows pan, Shift+arrows rotate / tilt, + / -
        zoom, Home fit) and the Menu key."""
        if typing_in(e.widget):
            return
        if e.keysym in ('Menu', 'App'):
            return self.menu_for_selection()
        if (getattr(e, 'state', 0) or 0) & 0x0004:     # Ctrl combos
            return
        nav_key(self, e)

    def _menu(self, parent=None):
        return self.tk.Menu(parent or self.root, tearoff=0, bg=C['btn'],
                            fg=C['text'], activebackground=C['ap'],
                            activeforeground='white')

    def context_menu(self, x, y, xr, yr):
        """Right click / two-finger tap / press and hold / Menu key."""
        m = self._menu()
        name = self.node_at(x, y)
        if name:
            self.selected = name
            self.tree_menu(m, {'name': name})
        else:
            wl = self.wall_at(x, y) if self.v_walls.get() else None
            if wl is not None:
                m.add_command(label='Wall %s' % self.walls()[wl]['name'],
                              state='disabled')
                m.add_separator()
            for label, fn in (('3D view   (3)', self.view_3d),
                              ('Top view   (T)', self.view_top),
                              ('Fit   (F)', self.fit),
                              ('Save view', self.save_view)):
                m.add_command(label=label, command=fn)
            m.add_separator()
            m.add_command(label='Devices list   (D)', command=self.open_tree)
            m.add_command(label='CLI terminal   (C)', command=self.open_cli)
        m.add_separator()
        m.add_command(label='Command palette   (Ctrl+K)',
                      command=self.open_palette)
        m.add_command(label='Controls & shortcuts   (F1)',
                      command=self.show_controls)
        try:
            m.tk_popup(xr, yr)
        finally:
            m.grab_release()

    def menu_for_selection(self):
        """Menu key / Shift+F10: the context menu of the selected (or
        hovered) device, or of the view."""
        name = self.selected or self.hover
        p = self.positions().get(name) if name else None
        if p is not None:
            x, y, _ = self.project(*p)
        else:
            w, h = self.size()
            x, y = w / 2, h / 2
        cv = self.canvas
        self.context_menu(x, y, cv.winfo_rootx() + int(x),
                          cv.winfo_rooty() + int(y))

    def palette_actions(self):
        acts = [('View: 3D view (3)', self.view_3d),
                ('View: top view (T)', self.view_top),
                ('View: fit (F)', self.fit),
                ('View: save view', self.save_view),
                ('View: restore saved view', self.restore_view),
                ('View: dark mode on / off', lambda: (
                    self.v_dark.set(not self.v_dark.get()),
                    self.toggle_theme())),
                ('Tools: devices list (D)', self.open_tree),
                ('Tools: CLI terminal (C)', self.open_cli),
                ('Tools: live config of the selected device',
                 self.live_for_selected),
                ('Help: controls & shortcuts (F1)', self.show_controls)]
        for label, var in (
                ('ranges', self.v_ranges), ('sphere', self.v_sphere),
                ('labels', self.v_labels), ('links', self.v_links),
                ('walls', self.v_walls), ('pictures', self.v_pics),
                ('animation', self.v_anim), ('packets', self.v_pkts),
                ('rates on links', self.v_rates),
                ('connected devices badge', self.v_badges),
                ('on-screen camera buttons', self.v_navpad),
                ('frame time', self.v_fps)):
            acts.append(('Show: %s on / off' % label, lambda v=var: (
                v.set(not v.get()), self.on_toggle())))
        for k, l in NAV_MODES:
            acts.append(('Settings: navigation %s' % l,
                         lambda k=k: self.nav_mode.set(k)))
        for k, l in QUALITY_LABELS:
            acts.append(('Settings: quality %s' % l,
                         lambda k=k: self.quality.set(k)))
        for act, fn in NAV_ACTIONS.items():
            acts.append(('Camera: %s' % NAV_TIPS.get(act, act),
                         lambda f=fn: f(self)))
        if self.data.get('api'):
            acts.append(('API: copy simulation id and key',
                         self.copy_api))
        for n in self.data['nodes']:
            acts.append(('Go to: %s' % n['name'], lambda nm=n['name']: (
                self.go_to(nm), self.open_details(nm))))
        return acts

    def open_palette(self):
        _Palette(self.root, self.palette_actions(), intents=self.intents)

    # ---------------------------------------------- tools and add-ons ----
    def run_tool(self, key, args=None):
        self.send(('tool', 'run', key, args or {}))
        self.show_tool_output()
        self.toasts.show('Running: %s' % dict(
            (k, l) for k, l, _ in self.tool_items).get(key, key))

    def addon_key(self):
        label = self.addon_var.get()
        for k, l, _ in self.tool_items:
            if l == label and k.startswith('addon:'):
                return k
        return None

    def run_addon(self):
        key = self.addon_key()
        if not key:
            return self.toasts.show('No add-on chosen: New... writes one in '
                                    'src/top/addons.', 'warn')
        self.run_tool(key)

    def new_addon(self):
        from tkinter import simpledialog
        name = simpledialog.askstring('New add-on', 'Name of the add-on '
                                      '(e.g. Smart channels):',
                                      parent=self.root)
        if name:
            self.send(('tool', 'new', name))
            self.show_tool_output()

    def set_tools(self, items):
        self.tool_items = [tuple(i) for i in items]
        addons = [l for k, l, _ in self.tool_items if k.startswith('addon:')]
        self.addon_box.configure(values=addons)
        if addons and self.addon_var.get() not in addons:
            self.addon_var.set(addons[0])

    def show_tool_output(self):
        if self.tool_win is not None and self.tool_win.winfo_exists():
            self.tool_win.deiconify()
            self.tool_win.lift()
            return
        tk = self.tk
        top = self.tool_win = tk.Toplevel(self.root)
        top.title('Tools output')
        top.configure(bg=C['surface'])
        top.geometry('720x360')
        self.tool_text = tk.Text(top, bg=C['surface2'], fg=C['text'],
                                 relief='flat', font=('TkFixedFont', 9),
                                 insertbackground=C['text'], wrap='none')
        self.tool_text.pack(fill='both', expand=True, padx=8, pady=8)
        ui_kit.fade_in(top)

    def tool_out(self, key, text):
        self.show_tool_output()
        self.tool_text.insert('end', '[%s] %s\n' % (key, text))
        self.tool_text.see('end')

    # ------------------------------------------- smart UI (ui_kit.py) ----
    def guide_summary(self):
        nodes = self.data.get('nodes') or []
        stas = [n for n in nodes if n.get('kind') in ('sta', 'car')]
        vs = {}
        rt = getattr(self, 'runtime', None)
        if rt is not None:
            try:
                rs = rt.viewer_state().get('routes') or {}
            except Exception:
                rs = {}
            vs = {'routines': len(rs), 'routines_running': sum(
                1 for r in rs.values() if r.get('state') == 'running')}
        self._disconnected = [n['name'] for n in stas if not n.get('ap')]
        return dict(vs, nodes=len(nodes),
                    disconnected=len(self._disconnected),
                    api=bool(self.data.get('api')),
                    heatmaps=bool(self.data.get('heatmaps')))

    def guide_steps(self):
        return ui_kit.viewer_steps(self.guide_summary())

    def guide_action(self, act):
        if act == 'select:disconnected' and getattr(self, '_disconnected',
                                                    None):
            name = self._disconnected[0]
            self.go_to(name)
            self.open_details(name)
        elif act == 'api':
            self.copy_api()
            self.toasts.show('API connection code copied to the clipboard.',
                             'ok')
        elif act == 'routines':
            self.toasts.show('Start routines from Python: sim.start_routine()'
                             ' (simapi).')

    def intents(self, text):
        names = [n['name'] for n in self.data.get('nodes') or []]
        out = []
        for label, spec in ui_kit.parse_intent(text, names):
            fn = None
            if spec[0] == 'select':
                fn = lambda n=spec[1]: (self.go_to(n), self.open_details(n))
            elif spec[0] == 'theme':
                fn = lambda d=spec[1] == 'dark': (
                    self.v_dark.set(d), self.toggle_theme())
            elif spec[0] == 'animations':
                fn = lambda m=spec[1]: self.v_motion.set(m)
            elif spec[0] == 'do':
                fn = {'fit': self.fit, 'top': self.view_top,
                      '3d': self.view_3d, 'help': self.show_controls}.get(
                          spec[1])
            if fn is not None:
                out.append((label, fn))
        return out

    def toggle_gpu(self):
        if self.gl is not None:
            self.gl.close()
            return
        try:
            try:
                from . import gl_view
            except ImportError:
                import gl_view
            self.gl = gl_view.open_preview(self.root, self, 'viewer')
            self.toasts.show('GPU view open%s.' % (
                ': canvas drawing paused' if self.v_gpu_pause.get() else ''),
                'ok')
        except Exception as e:
            self.gl = None
            self.toasts.show('GPU view not available: %s' % e, 'warn', 6000)

    def on_gl_closed(self):
        self.gl = None
        self.redraw()

    def copy_api(self):
        api = self.data.get('api') or {}
        text = ('from src.top.libs.simapi import client\n'
                'sim = client.connect(%r, %r)\n' % (api.get('id'),
                                                    api.get('key')))
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.notice = ('API id and key copied (as Python)', time.time() + 4)

    def show_controls(self):
        show_help(self.root, 'Controls & shortcuts', NAV_HELP + VIEWER_HELP)

    def persist_camera(self):
        """Called by the camera saver: with Settings > Camera > Remember,
        view.last goes into the topology file (only that key, same owner),
        so the viewer and the editor open where you left."""
        path = (self.layout or {}).get('source')
        if self.v_camsave.get() and path and os.path.isfile(path):
            write_view(path, camera_state(self), 'custom_gui')

    def set_hover(self, node, wall):
        if (node, wall) != (self.hover, self.hover_wall):
            self.hover, self.hover_wall = node, wall
            self.redraw()                      # highlight + tooltip

    def on_motion(self, e):
        self.mouse = (e.x, e.y)
        act = self.navpad.at(e.x, e.y) if self.v_navpad.get() else None
        self._nav_hover(act)
        if act:
            self.canvas.config(cursor='hand2')
            return
        h = self.node_at(e.x, e.y)
        wl = None
        if h is None and self.v_walls.get():
            wl = self.wall_at(e.x, e.y)
        movable_item = (wl is not None and not self.walls()[wl].get('locked')) \
            or (h is None and wl is None and self.pic_at(e.x, e.y) is not None)
        self.canvas.config(cursor='fleur' if (h and self.movable(h)) or
                           movable_item else '')
        if (h, wl) != (self.hover, self.hover_wall):
            self.hover, self.hover_wall = h, wl
            self.redraw()                      # highlight changes
        elif h or wl is not None:
            self.animate(('tip',))             # the tooltip follows the mouse

    # --------------------------------------------------------- packets ----
    def speed(self):
        return dict(PKT_SPEEDS).get(self.pkt_speed.get(), 1.0)

    def mult(self):
        return dict(PKT_MULTS).get(self.pkt_mult.get(), 1.0)

    def update_rate_label(self):
        tr = self.data.get('traffic') or []
        if not tr:
            self.lbl_rate.config(text='no traffic')
            return
        pps = sum(t[3] for t in tr)
        bps = sum(t[4] for t in tr)
        self.lbl_rate.config(text='%d active link directions, %s' % (
            len(tr), _rate(pps, bps)))

    def update_packets(self, dt):
        """Spawn and move the packet dots (simulation clock = real time x
        speed, so 'slowed' also slows the rate at which dots appear)."""
        sp = self.speed()
        self.sim_t += dt * sp
        if not self.v_pkts.get():
            return
        if sp > 0:
            m = self.mult()
            for a, b, kind, pps, bps in self.data.get('traffic') or []:
                key = (a, b, kind)
                rate = min(pps * m * sp, PKT_MAX_RATE)
                acc = self.acc.get(key, 0.0) + rate * dt
                n = int(acc)
                self.acc[key] = acc - n
                size = bps / pps if pps else 100.0
                for i in range(n):
                    if len(self.dots) >= self.perf.q('dots'):
                        break
                    self.dots.append((a, b, kind,
                                      self.sim_t - dt * sp * i / max(n, 1),
                                      size))
        self.dots = [d for d in self.dots
                     if self.sim_t - d[3] <= PKT_TRAVEL]

    def draw_packets(self, pos):
        cv = self.canvas
        col = {'wifi': C['pkt_wifi'], 'wired': C['pkt_wired'],
               'adhoc': C['pkt_peer'], 'mesh': C['pkt_peer']}
        for a, b, kind, t0, size in self.dots:
            if a not in pos or b not in pos:
                continue
            f = max(0.0, min(1.0, (self.sim_t - t0) / PKT_TRAVEL))
            x1, y1, _ = self.project(*pos[a])
            x2, y2, _ = self.project(*pos[b])
            # lanes: each direction slightly offset so both are visible
            L = math.hypot(x2 - x1, y2 - y1) or 1
            ox, oy = -(y2 - y1) / L * 3, (x2 - x1) / L * 3
            x, y = x1 + (x2 - x1) * f + ox, y1 + (y2 - y1) * f + oy
            r = 2.5 if size < 200 else (3.5 if size < 1000 else 4.5)
            cv.create_oval(x - r, y - r, x + r, y + r,
                           fill=col.get(kind, C['pkt_wired']),
                           outline=C['bg'])

    def draw_rates(self, pos):
        pairs = {}
        for a, b, kind, pps, bps in self.data.get('traffic') or []:
            if a in pos and b in pos:
                k = tuple(sorted((a, b)))
                v = pairs.setdefault(k, [0.0, 0.0])
                v[0] += pps
                v[1] += bps
        for (a, b), (pps, bps) in pairs.items():
            x1, y1, _ = self.project(*pos[a])
            x2, y2, _ = self.project(*pos[b])
            self.canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2 + 13,
                                    text=_rate(pps, bps), fill=C['ap'],
                                    font=('TkDefaultFont', 8, 'bold'))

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
        if fill and self.perf.q('stipple'):        # translucent body
            cv.create_oval(cx - R, cy - R, cx + R, cy + R,
                           fill=fill, stipple='gray12', outline='')
        inner = _mix(color, C['bg'], soft)         # lighter inner lines
        for lat in rings:                          # horizontal rings
            a = math.radians(lat)
            pts = self.circle_pts(x, y, z + r * math.sin(a),
                                  r * math.cos(a), seg)
            cv.create_polygon(pts, fill='', outline=inner,
                              width=1.5 if lat == 0 else 1, dash=dash)
        for k in range(meridians):                 # vertical great circles
            az = math.pi * k / meridians
            pts = []
            for i in range(seg + 1):
                t = 2 * math.pi * i / seg
                sx, sy, _ = self.project(x + r * math.cos(t) * math.cos(az),
                                         y + r * math.cos(t) * math.sin(az),
                                         z + r * math.sin(t))
                pts += [sx, sy]
            cv.create_line(*pts, fill=inner, dash=dash)
        cv.create_oval(cx - R, cy - R, cx + R, cy + R,     # silhouette
                       outline=color, width=width, dash=dash)

    # Animated layers: ripples, radio waves, packets and the tooltip change
    # every frame; everything else only when the data or the view changes.
    # redraw() draws all of it and leaves an invisible anchor item where each
    # animated layer sits in the stacking order; animate() redraws just the
    # animated layers and puts them back on their anchor.
    def _anim_layer(self, name, fn):
        self.canvas.create_line(0, 0, 0, 0, state='hidden',
                                tags=('anchor_' + name,))
        self._anim_fns.append((name, fn))
        self._draw_tagged(name, fn)

    def _draw_tagged(self, name, fn):
        real = self.canvas
        self.canvas = _Tagger(real, ('anim', 'anim_' + name))
        try:
            fn()
        finally:
            self.canvas = real

    def animate(self, names=None):
        if not hasattr(self, 'canvas'):
            return
        cv = self.canvas
        t0 = time.perf_counter()
        for name, fn in self._anim_fns:
            if names and name not in names:
                continue
            cv.delete('anim_' + name)
            self._draw_tagged(name, fn)
            cv.tag_raise('anim_' + name, 'anchor_' + name)
        if not names:                           # a full animation frame
            self.perf.record(time.perf_counter() - t0)

    def draw_ripples(self, pos, nodes):
        if not (self.v_ranges.get() and self.v_anim.get()):
            return
        cv = self.canvas
        t = time.time() - self.t0
        sphere = self.v_sphere.get()
        for name, p in pos.items():
            n = nodes[name]
            if n['range'] <= 0:
                continue
            is_ap = n['kind'] == 'ap'
            period = 2.4 if is_ap else 3.2
            count = min(3 if is_ap else 1, self.perf.q('waves'))
            base = C['ap_ring'] if is_ap else C['sta_ring']
            end = C['ap_fill'] if is_ap else C['bg']
            cx, cy, _ = self.project(*p)
            for k in range(count):
                f = ((t / period) + k / count) % 1.0
                r = n['range'] * f
                col = _mix(base, end, f)
                w = 2 if is_ap else 1
                if sphere:
                    R = r * self.scale
                    cv.create_oval(cx - R, cy - R, cx + R, cy + R,
                                   outline=col, width=w)
                cv.create_polygon(self.circle_pts(*p, r,
                                                  self.perf.q('ring_seg')),
                                  fill='', outline=col, width=w)

    def draw_rf_links(self, rf):
        t = (time.time() - self.t0) if self.v_anim.get() else 0
        for a, b, ok, rssi, nwalls, wl, screen in rf:
            self.draw_rf(a, b, t, ok, rssi, nwalls, wl, screen_points=screen)

    def redraw(self):
        if not hasattr(self, 'canvas'):
            return
        t0 = time.perf_counter()
        cv = self.canvas
        cv.delete('all')
        cv.configure(bg=C['bg'])
        self._anim_fns = []
        pos = self.positions()
        nodes = {n['name']: n for n in self.data['nodes']}
        projected = {name: self.project(*p) for name, p in pos.items()}
        W, H = self.size()
        self.decl = Declutter()
        nvis = sum(1 for q in projected.values()
                   if on_screen((q[0],), (q[1],), W, H, 0))
        self.lod = detail_level(self.label_mode.get() if self.v_labels.get()
                                else 'off', self.scale, nvis)
        colocated = {}
        for name, p in pos.items():
            if nodes[name]['kind'] == 'ap':
                colocated.setdefault(tuple(p), []).append(name)
        # Separate co-located radio icons in screen space only.
        for names in colocated.values():
            for index, name in enumerate(sorted(names)):
                x, y, depth = projected[name]
                projected[name] = (x + 60 * (index - (len(names) - 1) / 2), y, depth)

        self.pic_hits = []
        if self.v_pics.get():                      # pictures under all
            for i, pic in enumerate(self.layout.get('pictures') or []):
                self.draw_picture(i, pic)
        self.draw_grid()
        self.draw_heatmaps()                       # static layer (simapi)

        # ranges: spheres or flat circles, depending on the toggle
        if self.v_ranges.get():
            sphere = self.v_sphere.get()
            outline = self.v_outline.get()
            for name, p in pos.items():
                n = nodes[name]
                if n['range'] <= 0:
                    continue
                cx, cy = projected[name][:2]
                rr = n['range'] * self.scale
                if not on_screen((cx - rr, cx + rr), (cy - rr, cy + rr), W,
                                 H, 0):
                    continue                     # culled: off screen
                is_ap = n['kind'] == 'ap'
                col = C['ap'] if is_ap else C.get(n['kind'], C['sta'])
                if sphere:
                    if is_ap and outline:
                        self.sphere(p, n['range'], col, rings=(0,),
                                    meridians=0)
                    elif is_ap:
                        self.sphere(p, n['range'], col, fill=C['ap_fill'])
                    else:
                        self.sphere(p, n['range'], col, width=1.2,
                                    dash=(4, 4), rings=(0,), meridians=1)
                else:
                    pts = self.circle_pts(*p, n['range'])
                    if is_ap:
                        if not outline:
                            cv.create_polygon(pts, fill=C['ap_fill'],
                                              outline='')
                        cv.create_polygon(pts, fill='', outline=col, width=1.5)
                    else:
                        cv.create_polygon(pts, fill='', outline=col,
                                          dash=(4, 4))
        # expanding ripples (animated layer, redrawn every frame)
        self._anim_layer('ripple', lambda: self.draw_ripples(pos, nodes))

        # walls: flat ones drawn now, 3D faces depth-sorted with the nodes
        wall_items = self.wall_items(pos)

        # height stems + ground shadows (helps reading 3D)
        for name, p in pos.items():
            if abs(p[2]) > 1e-6:
                gx, gy, _ = self.project(p[0], p[1], 0)
                sx, sy, _ = self.project(*p)
                cv.create_oval(gx - 7, gy - 3, gx + 7, gy + 3,
                               fill=C['shadow'], outline='')
                cv.create_line(gx, gy, sx, sy, fill=C['axis'], dash=(2, 3))

        # links
        labels = self.v_labels.get()
        show_links = self.v_links.get()
        roam = self.data.get('roam')
        if show_links and roam and roam['station'] in pos:
            station = roam['station']
            x1, y1, _ = projected[station]
            for ap, signal in roam['candidates']:
                if ap not in pos or ap == nodes[station]['ap']:
                    continue
                x2, y2, _ = projected[ap]
                cv.create_line(x1, y1, x2, y2, fill=C['peer'], dash=(3, 5))
                if self.lod >= 2:
                    self.decl.add(4, (x1 + x2) / 2, (y1 + y2) / 2 - 10,
                                  f'{ap} {signal:.0f} dBm', 8, fill=C['peer'])
        for link in (self.data['links'] if show_links else ()):
            a, b, kind = link[0], link[1], link[2]
            if a in pos and b in pos:
                x1, y1, _ = projected[a]
                x2, y2, _ = projected[b]
                if not on_screen((x1, x2), (y1, y2), W, H, 10):
                    continue                     # culled: off screen
                if kind == 'wired':
                    cv.create_line(x1, y1, x2, y2, fill=C['wired'], width=3)
                elif kind in ('adhoc', 'mesh'):
                    cv.create_line(x1, y1, x2, y2, fill=C['peer'], width=2.5,
                                   dash=(6, 4))
                    if self.lod >= 2:
                        self.decl.add(4, (x1 + x2) / 2, (y1 + y2) / 2 - 9,
                                      '%s %s' % (kind, link[3] if
                                                 len(link) > 3 else ''), 8,
                                      fill=C['peer'],
                                      font=(ui_kit.FONT[0], 8, 'bold'))
                else:
                    cv.create_line(x1, y1, x2, y2, fill=C['control'], width=2,
                                   dash=(8, 5))
                    if self.lod >= 3:
                        self.decl.add(6, (x1 + x2) / 2, (y1 + y2) / 2 - 8,
                                      'OpenFlow', 8, fill=C['control'])
        rf = []                  # wall losses computed once, not every frame
        for name, n in nodes.items():
            if n['kind'] in CLIENT_KINDS and n['ap'] in pos and name in pos \
                    and show_links:
                d = math.dist(pos[name][:3], pos[n['ap']][:3])
                ok = d <= max(nodes[n['ap']]['range'], 1e-9)
                wl, hit = wall_loss(self.walls(), pos[name], pos[n['ap']])
                rf.append((pos[name], pos[n['ap']], ok, n.get('rssi'),
                           len(hit), wl, (projected[name], projected[n['ap']])))
        self._anim_layer('rf', lambda: self.draw_rf_links(rf))
        self._anim_layer('pkt', lambda: self.draw_packets(pos)
                         if self.v_pkts.get() else None)
        if self.v_rates.get():
            self.draw_rates(pos)
        self.draw_route()

        # nodes and 3D wall faces, far ones first (painter's algorithm)
        self.hits = []
        items = list(wall_items)
        for name, (sx, sy, dd) in projected.items():
            items.append((dd, 'node', name, sx, sy))
        items.sort(key=lambda it: -it[0])
        for it in items:
            if it[1] == 'node':
                self.draw_node(nodes[it[2]], it[3], it[4])
            else:
                it[2]()
                self.wall_hits.append((it[3], it[4]))
        for fn in self._wall_late:                  # labels, ghost tops
            fn()
        self.draw_selection()
        hidden = self.decl.flush(cv, W, H)
        if hidden:
            cv.create_text(12, H - 30, anchor='sw', fill=C['muted'],
                           font=ui_kit.FONT_SMALL,
                           text='%d labels hidden: zoom in, or Show > '
                           'Labels: all' % hidden)

        self.draw_overlay()
        self.update_status(pos, nodes)
        w, h = self.size()
        if self.v_navpad.get():                     # on-screen camera pad
            self.navpad.draw(cv, w, h)
        else:
            self.navpad.hits = []
        if self.v_fps.get():
            cv.create_text(w - 12, 34, anchor='ne', text=self.perf.text(),
                           fill=C['muted'], font=('TkFixedFont', 8))
        self.perf.record(time.perf_counter() - t0)
        self.cam_saver.check()

    def draw_heatmaps(self):
        """Heatmaps loaded through simapi (heatmap_load): 2D = stippled
        discs on the ground (a gradient cloud), 3D = spheres at the points'
        height. Hidden heatmaps are not in the data, so not drawn."""
        cv = self.canvas
        for h in self.data.get('heatmaps') or []:
            for p in h.get('points') or []:
                col = p.get('color') or '#888888'
                r = float(p.get('radius') or 3.0)
                if h.get('mode') == '3d':
                    self.sphere((p['x'], p['y'], p.get('z', 0.0)), r * 0.5,
                                col, width=1, rings=(0,), meridians=0)
                else:
                    cv.create_polygon(self.circle_pts(p['x'], p['y'], 0.0,
                                                      r * 0.6),
                                      fill=col, outline='', stipple='gray50')

    def draw_route(self):
        """The path the selected station's routine takes (simapi)."""
        r = (self.data.get('routes') or {}).get(self.selected)
        if not r or len(r.get('path') or ()) < 2:
            return
        cv = self.canvas
        pts = [self.project(*p)[:2] for p in r['path']]
        col = C.get('sta', '#e0761a')
        cv.create_line([v for q in pts for v in q], fill=col, width=2,
                       dash=(6, 4), arrow='last', arrowshape=(10, 12, 4))
        for x, y in pts[1:-1]:
            cv.create_oval(x - 3, y - 3, x + 3, y + 3, outline=col)
        x, y = pts[-1]
        cv.create_text(x + 8, y - 10, anchor='w', fill=col,
                       font=('TkDefaultFont', 8, 'bold'),
                       text='%s routine: %s, %d%% (%s)' % (
                           self.selected, r.get('state'),
                           round(100 * (r.get('progress') or 0)),
                           r.get('play')))

    def draw_selection(self):
        if not self.sel_item:
            return
        kind, i = self.sel_item
        cv = self.canvas
        try:
            if kind == 'wall':
                w = self.walls()[i]
                pts = [self.project(x, y, w['z'] + max(float(w['height']), 0))
                       [:2] for x, y in wall_corners(w)]
            else:
                pts = [self.project(*c)[:2] for c in
                       self.pic_corners(self.layout['pictures'][i])]
        except (IndexError, KeyError):
            self.sel_item = None
            return
        cv.create_polygon([v for q in pts for v in q], fill='',
                          outline=C['ap'], width=2, dash=(6, 3))

    # ------------------------------------------------------------ walls ----
    def view_grad(self):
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

    def wall_items(self, pos):
        """Draws flat walls now; returns depth-sorted items for 3D faces.
        Camera modes: solid, fade (walls in front of the camera become
        see-through), cutaway (lowered to a stub), outline."""
        cv = self.canvas
        self._wall_late, self.wall_hits = [], []
        items = []
        walls = self.walls()
        if not self.v_walls.get() or not walls:
            return items
        mode = self.wall_mode()
        g = self.view_grad()
        tdepth = self.project(*self.target)[2]
        light = (-0.40, -0.55, 0.73)
        labels = self.v_labels.get()
        node_scr = [self.project(*p) for p in pos.values()]
        tilted = self.pitch > math.radians(8)
        for wi, w in enumerate(walls):
            col = _safe_color(w.get('color'))
            dark = _mix(col, '#000000', 0.4)
            glass = w.get('material') == 'glass'
            h, z0 = float(w['height']), float(w['z'])
            cs = wall_corners(w)
            if h <= 0:                                   # flat 2D wall
                pts = [self.project(x, y, z0)[:2] for x, y in cs]
                cv.create_polygon([v for q in pts for v in q],
                                  fill='' if mode == 'outline' else col,
                                  stipple='gray50', outline=dark, width=1.2)
                self.wall_hits.append((wi, pts))
                if labels:
                    cx = sum(q[0] for q in pts) / 4
                    cy = sum(q[1] for q in pts) / 4
                    self._wall_late.append(lambda cx=cx, cy=cy, w=w, d=dark:
                                           self.wall_label(w, cx, cy, d))
                continue

            def visible(f):
                n = f[1]
                return n[0] * g[0] + n[1] * g[1] + n[2] * g[2] < -1e-6
            faces = [f for f in self.box_faces(cs, z0, z0 + h, w['rotation'])
                     if visible(f)]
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
                                                   w['rotation']) if visible(f)]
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
                flat = [v for q in pts for v in q]
                depth = sum(q[2] for q in sp) / len(sp)

                def draw(flat=flat, fill=fill, stipple=stipple, dash=dash,
                         dark=dark):
                    kw = {'stipple': stipple} if stipple and fill else {}
                    self.canvas.create_polygon(flat, fill=fill, outline=dark,
                                               width=1, dash=dash, **kw)
                items.append((depth, 'face', draw, wi, pts))
            if labels:
                lx, ly, _ = self.project(w['x'], w['y'], z0 + top_h)
                self._wall_late.append(lambda lx=lx, ly=ly, w=w, d=dark:
                                       self.wall_label(w, lx, ly - 9, d))
        return items

    def wall_label(self, w, x, y, col):
        if self.lod < 3:
            return
        self.decl.add(
            5, x, y, '%s · %s %s dB%s' % (
                w['name'], w['material'], _g(wall_db(w)),
                '' if w.get('locked') else '  (movable)'), 8,
            fill=col if not self.v_dark.get() else _mix(col, '#ffffff', 0.5),
            font=(ui_kit.FONT[0], 8, 'bold'))

    def wall_connections(self, w):
        """Connections (Wi-Fi associations, ad-hoc / mesh) crossing w."""
        pos = self.positions()
        out = []
        for n in self.data['nodes']:
            if n['kind'] in CLIENT_KINDS and n.get('ap') in pos and \
                    n['name'] in pos:
                if wall_crossed(w, pos[n['name']], pos[n['ap']]):
                    out.append('%s -> %s%s' % (
                        n['name'], n['ap'],
                        ('  (RSSI %.1f dBm)' % n['rssi'])
                        if n.get('rssi') is not None else ''))
        for link in self.data['links']:
            if link[2] in ('adhoc', 'mesh') and link[0] in pos and \
                    link[1] in pos and wall_crossed(w, pos[link[0]],
                                                    pos[link[1]]):
                out.append('%s <-> %s  (%s)' % (link[0], link[1], link[2]))
        return out

    # --------------------------------------------------------- pictures ----
    def pic_source(self, pic, reduce=1):
        key = (pic.get('path'), reduce, pic_edits_key(pic))
        if key in self.pic_src:
            return self.pic_src[key]
        img = None
        try:
            from PIL import Image
            if reduce == 1:
                raw = self.pic_raw.get(pic['path'])
                if raw is None:
                    im = Image.open(pic['path'])
                    im.load()
                    im = im.convert('RGBA')
                    m = max(im.size)
                    if m > 2048:
                        k = 2048.0 / m
                        im = im.resize((max(1, int(im.size[0] * k)),
                                        max(1, int(im.size[1] * k))),
                                       Image.LANCZOS)
                    raw = self.pic_raw[pic['path']] = im
                img = apply_pic_edits(raw, pic)
            else:
                base = self.pic_source(pic, 1)
                img = base.reduce(reduce) if base is not None else None
        except Exception:
            img = None
        self.pic_src[key] = img
        return img

    def pic_corners(self, pic):
        src = self.pic_source(pic)
        aspect = src.size[1] / float(src.size[0]) if src is not None else 0.75
        W = float(pic['width'])
        H = W * aspect
        a = math.radians(float(pic['rotation']))
        ca, sa = math.cos(a), math.sin(a)
        return [(pic['x'] + lx * ca - ly * sa, pic['y'] + lx * sa + ly * ca,
                 pic['z'])
                for lx, ly in ((-W / 2, H / 2), (W / 2, H / 2),
                               (W / 2, -H / 2), (-W / 2, -H / 2))]

    def draw_picture(self, idx, pic):
        """Picture lying on the plane z = pic['z'], mapped with one affine
        transform (orthographic view) and cached until the view changes."""
        if not pic.get('visible', True):
            return
        cv = self.canvas
        corners = [self.project(*c)[:2] for c in self.pic_corners(pic)]
        src = self.pic_source(pic)
        if src is None:
            cv.create_polygon([v for q in corners for v in q], fill='',
                              outline=C['axis'], dash=(4, 3))
            return
        try:
            from PIL import Image
        except ImportError:
            return
        (p0x, p0y), (p1x, p1y), _, (p3x, p3y) = corners
        ratio = src.size[0] / max(math.hypot(p1x - p0x, p1y - p0y), 1)
        k = 1
        while k < 8 and ratio / (k * 2) >= 1.5:
            k *= 2
        if k > 1:
            src = self.pic_source(pic, k) or src
        iw, ih = src.size
        ax, ay = (p1x - p0x) / iw, (p1y - p0y) / iw
        bx, by = (p3x - p0x) / ih, (p3y - p0y) / ih
        det = ax * by - bx * ay
        if abs(det) < 1e-9:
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
        key = (pic_edits_key(pic), k, x1 - x0, y1 - y0, op,
               tuple(round(c, 6) for c in coef))
        cached = self.pic_tk.get(idx)
        if cached and cached[0] == key:
            img = cached[1]
        else:
            out = src.transform((x1 - x0, y1 - y0), Image.AFFINE, coef,
                                resample=Image.BILINEAR)
            if op < 100:
                out.putalpha(out.getchannel('A').point(
                    lambda a: a * op // 100))
            try:
                from PIL import ImageTk
                img = ImageTk.PhotoImage(out, master=self.root)
            except ImportError:
                import base64
                import io
                buf = io.BytesIO()
                out.save(buf, 'PNG', compress_level=1)
                img = self.tk.PhotoImage(
                    master=self.root,
                    data=base64.b64encode(buf.getvalue()).decode('ascii'))
            self.pic_tk[idx] = (key, img)
        cv.create_image(x0, y0, image=img, anchor='nw')

    def draw_grid(self):
        cv = self.canvas
        lo_x, lo_y, hi_x, hi_y = self.world_box()
        step = _nice_step(max(hi_x - lo_x, hi_y - lo_y))
        gx0 = math.floor(lo_x / step) * step
        gy0 = math.floor(lo_y / step) * step
        gx1 = math.ceil(hi_x / step) * step
        gy1 = math.ceil(hi_y / step) * step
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

    def draw_rf(self, a, b, t, ok, rssi=None, nwalls=0, wl=0.0, screen_points=None):
        """A radio link: soft glow + a travelling sine wave."""
        cv = self.canvas
        (x1, y1, _), (x2, y2, _) = screen_points or (self.project(*a), self.project(*b))
        L = math.hypot(x2 - x1, y2 - y1)
        if L < 2:
            return
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        nx, ny = -uy, ux
        dark = self.v_dark.get()

        if not ok:
            color, glow = '#cc3a2f', '#f3d0cc'
        elif rssi is None or rssi >= -50:
            color, glow = '#16a05a', '#cdebd9'          # excellent
        elif rssi >= -65:
            color, glow = '#7cb342', '#dcedc8'          # good
        elif rssi >= -75:
            color, glow = '#f39c12', '#fdebd0'          # fair
        else:
            color, glow = '#cc3a2f', '#f3d0cc'          # poor
        if dark:
            glow = _mix(glow, C['bg'], 0.8)

        cv.create_line(x1, y1, x2, y2, fill=glow,
                       width=8, capstyle='round')
        wl_, amp, speed = 16.0, 4.5, 40.0
        pts = []
        steps = max(int(L / 2.5), 8)
        for i in range(steps + 1):
            d = L * i / steps
            env = min(1.0, d / 12.0, (L - d) / 12.0)      # taper the ends
            off = amp * env * math.sin(2 * math.pi * (d - speed * t) / wl_)
            pts += [x1 + ux * d + nx * off, y1 + uy * d + ny * off]
        cv.create_line(*pts, fill=color, width=3, smooth=True)
        walls_txt = ('  %d wall%s -%s dB' % (nwalls, '' if nwalls == 1 else 's',
                                             _g(wl))) if nwalls else ''
        if rssi is not None and self.lod < 2:
            pass                                   # far away: line only
        elif rssi is not None:
            text = '%.1f dBm%s' % (rssi, walls_txt)
            cv.create_text((x1 + x2) / 2, (y1 + y2) / 2 - 15, text=text,
                           fill=color, font=('TkDefaultFont', 10, 'bold'))
        elif not ok:
            cv.create_text((x1 + x2) / 2, (y1 + y2) / 2 - 12,
                           text='OUT OF RANGE' + walls_txt, fill='#cc3a2f',
                           font=('TkDefaultFont', 8, 'bold'))
        elif walls_txt and self.lod >= 2:
            cv.create_text((x1 + x2) / 2, (y1 + y2) / 2 - 12,
                           text=walls_txt.strip(), fill=color,
                           font=('TkDefaultFont', 8, 'bold'))

    def draw_node(self, n, x, y):
        cv = self.canvas
        kind, name = n['kind'], n['name']
        W, H = self.size()
        if name != self.selected and not on_screen((x,), (y,), W, H, 30):
            return                               # culled: off screen
        hl = (self.hover == name) or (self.drag and self.drag.get('name') == name)
        if name == self.selected:
            cv.create_oval(x - 19, y - 19, x + 19, y + 19, fill='',
                           outline=C['select'], dash=(2, 3))
        draw_icon(cv, kind, x, y, ow=C['select'] if hl else C['outline'])
        if kind == 'ap' and self.v_badges.get():
            cnt = len(self.clients_of(name))
            bx, by = x + 15, y - 13
            cv.create_oval(bx - 8, by - 8, bx + 8, by + 8,
                           fill=C['rf'] if cnt else C['axis'],
                           outline=C['outline'], width=1.5)
            cv.create_text(bx, by, text=str(cnt), fill='white',
                           font=('TkDefaultFont', 8, 'bold'))
        must = name == self.selected or self.hover == name
        if self.lod >= 1 or must:
            label = name + (' (auto)' if kind == 'ctrl' and self.is_auto(name) else '')
            self.decl.add(0 if must else (1 if kind == 'ap' else 2), x, y + 20,
                          label, 10, fill=C['text'],
                          font=(ui_kit.FONT[0], 10, 'bold'))
        self.hits.append((name, x, y))

    def is_auto(self, name):
        for n in self.data['nodes']:
            if n['name'] == name:
                return n['xyz'] is None and name not in self.local
        return False

    def draw_overlay(self):
        cv = self.canvas
        w, h = self.size()
        # legend
        x, y = 12, 16
        for kind, text in (('ap', 'Access point'), ('sta', 'Station'),
                           ('car', 'Car'), ('host', 'Host'),
                           ('switch', 'Switch'), ('ctrl', 'Controller')):
            draw_icon(cv, kind, x + 7, y + (3 if kind == 'ap' else 0),
                      ow=C['outline'], s=0.55)
            cv.create_text(x + 18, y, text=text, anchor='w', fill=C['text'],
                           font=('TkDefaultFont', 9))
            x += 26 + 7 * len(text)
        for kind, text, dash, col, wd in (
                ('rf', 'Wireless', None, C['rf'], 2),
                ('peer', 'Ad-hoc / mesh', (6, 4), C['peer'], 2),
                ('wired', 'Cable', None, C['wired'], 3),
                ('control', 'Control', (6, 4), C['control'], 2),
                ('wall', 'Wall', None, C['wall'], 6),
                ('pkt', 'Packet', None, C['pkt_wifi'], 0)):
            if kind == 'rf':
                pts = []
                for i in range(13):
                    pts += [x + i * 2, y + 3 * math.sin(i * 1.1)]
                cv.create_line(*pts, fill=col, width=wd, smooth=True)
            elif kind == 'pkt':
                for i, c in enumerate((C['pkt_wifi'], C['pkt_wired'],
                                       C['pkt_peer'])):
                    cv.create_oval(x + i * 8, y - 3, x + i * 8 + 6, y + 3,
                                   fill=c, outline='')
            else:
                cv.create_line(x, y, x + 24, y, fill=col, width=wd, dash=dash)
            cv.create_text(x + 30, y, text=text, anchor='w', fill=C['text'],
                           font=('TkDefaultFont', 9))
            x += 40 + 7 * len(text)
        # help
        cv.create_text(12, h - 12, anchor='sw', fill=C['muted'],
                       font=('TkDefaultFont', 8),
                       text='drag: rotate   right-drag: pan   wheel: zoom   '
                            'drag device: move   Shift+drag: height   '
                            'double-click device: details   D: devices list'
                            '   T/3/F: top/3D/fit   F1: help   Ctrl+K: search')
        self._anim_layer('tip', self.draw_hover_tip)

    def draw_hover_tip(self):
        if not (self.drag and self.drag.get('mode') == 'rotate'):
            if self.hover:
                self.draw_tip(self.node_tip(self.hover))
            elif self.hover_wall is not None:
                self.draw_tip(self.wall_tip(self.hover_wall))

    def node_tip(self, name, advanced=None):
        """Tooltip lines. Basic: who / where / connection. Advanced: every
        detail the editor shows, with the values Mininet-WiFi simulates."""
        if advanced is None:
            advanced = self.tip_mode.get() == 'advanced'
        n = self.node(name)
        pos = self.positions()
        p = pos.get(name)
        if not n or not p:
            return []
        info = n.get('info') or {}
        L = ['%s  (%s)' % (n['name'], KIND_LABEL.get(n['kind'], n['kind'])),
             'position: %.1f, %.1f, %.1f' % tuple(p)]
        if n['kind'] in CLIENT_KINDS:
            L.append('connected to: %s' % (n['ap'] or 'nothing'))
            L.append('RSSI (simulated): %.1f dBm' % n['rssi']
                     if n.get('rssi') is not None else 'RSSI: unavailable')
        if n['kind'] == 'ap':
            cl = self.clients_of(name)
            L.append('connected devices: %d%s' % (
                len(cl), ('  (%s)' % ', '.join(c['name'] for c in cl))
                if cl else ''))
        if info.get('ip') and not advanced:
            L.append('ip: %s' % info['ip'])
        if not advanced:
            return L
        L.append('class: %s' % info.get('class', '?'))
        if n['range'] > 0:
            L.append('range: %s m' % _g(n['range']))
        for e in info.get('wintfs') or []:
            bits = [e['name']]
            for k, lab in (('mode', 'mode'), ('ssid', 'ssid'),
                           ('channel', 'ch'), ('freq', 'freq'),
                           ('txpower', 'txpower'), ('antennaGain', 'gain'),
                           ('ip', 'ip'), ('mac', 'mac')):
                if e.get(k) not in (None, ''):
                    bits.append('%s=%s' % (lab, _g(e[k])))
            if e.get('assoc'):
                bits.append('-> %s' % e['assoc'])
            L.append('  ' + '  '.join(bits))
        for e in info.get('intfs') or []:
            L.append('  %s  ip=%s  mac=%s' % (e['name'], e.get('ip') or '-',
                                              e.get('mac') or '-'))
        for k in ('dpid', 'failMode', 'protocols'):
            if info.get(k):
                L.append('%s: %s' % (k, info[k]))
        if n['kind'] == 'ctrl' and info.get('ip'):
            L.append('controller: %s:%s %s' % (info['ip'], _g(info.get(
                'port', '')), info.get('protocol', '')))
        if n['kind'] in CLIENT_KINDS and n.get('ap') in pos:
            ap = self.node(n['ap'])
            d = math.dist(p, pos[n['ap']])
            L.append('distance to %s: %s m  (AP range %s m)' % (
                n['ap'], _g(d), _g(ap['range'] if ap else 0)))
            wl, hit = wall_loss(self.walls(), p, pos[n['ap']])
            L.append('walls on the path: %s' % (
                '%s  (-%s dB)' % (', '.join(w['name'] for w in hit), _g(wl))
                if hit else 'none'))
        if n['kind'] == 'ap':
            for c in self.clients_of(name):
                if c['name'] in pos:
                    wl, hit = wall_loss(self.walls(), pos[c['name']], p)
                    L.append('  %s  %s m  RSSI %s%s' % (
                        c['name'], _g(math.dist(pos[c['name']], p)),
                        ('%.1f dBm' % c['rssi']) if c.get('rssi') is not None
                        else '?', ('  %d wall(s) -%s dB' % (len(hit), _g(wl)))
                        if hit else ''))
        out = [t for t in self.data.get('traffic') or [] if t[0] == name]
        inn = [t for t in self.data.get('traffic') or [] if t[1] == name]
        if out or inn:
            L.append('traffic out: %s' % _rate(sum(t[3] for t in out),
                                               sum(t[4] for t in out)))
            L.append('traffic in:  %s' % _rate(sum(t[3] for t in inn),
                                               sum(t[4] for t in inn)))
        if name in (self.layout.get('locked_devices') or []):
            L.append('locked in the editor file')
        return L

    def wall_tip(self, i):
        try:
            w = self.walls()[i]
        except IndexError:
            return []
        cr = self.wall_connections(w)
        L = ['%s  (wall, %s)' % (w['name'], w['material']),
             'loss: %s dB%s' % (_g(wall_db(w)), (
                 '  (base %s dB, thickness x%s)' % (_g(w['loss']),
                                                    _g(w['thick_mult'])))
                 if w.get('thick_mult') and w['material'] != 'custom' else ''),
             '%s x %s m, %s' % (_g(w['length']), _g(w['thickness']),
                                ('%s m high from z=%s' % (_g(w['height']),
                                                         _g(w['z'])))
                                if float(w['height']) > 0 else 'flat 2D wall'),
             'connections through it: %d' % len(cr)]
        L += ['  ' + c for c in cr[:12]]
        if len(cr) > 12:
            L.append('  ... %d more' % (len(cr) - 12))
        L.append('locked (fixed)' if w.get('locked') else
                 'unlocked: drag to move it')
        if w.get('group'):
            L.append('group: %s' % w['group'])
        return L

    def draw_tip(self, lines):
        if not lines:
            return
        cv = self.canvas
        mx, my = self.mouse
        tid = cv.create_text(mx + 16, my - 12, text='\n'.join(lines),
                             anchor='sw', fill=C['tip_fg'],
                             font=('TkDefaultFont', 9))
        b = cv.bbox(tid)
        W, H = self.size()
        dx = min(0, W - 6 - b[2])                  # keep it on screen
        dy = max(0, 6 - b[1])
        if dx or dy:
            cv.move(tid, dx, dy)
            b = cv.bbox(tid)
        bg = cv.create_rectangle(b[0] - 7, b[1] - 5, b[2] + 7, b[3] + 5,
                                 fill=C['tip_bg'], outline='')
        cv.tag_raise(tid, bg)

    def update_status(self, pos, nodes):
        lines, warn = [], False
        api = self.data.get('api')
        if api:                                  # always the first line
            lines.append('API  id %s   key %s   127.0.0.1:%s   (Ctrl+K > '
                         'copy)' % (api.get('id'), api.get('key'),
                                    api.get('port')))
        clock = self.data.get('clock')
        if clock:
            lines.append('Clock  %s   day %s   %s   (x%g)' % (
                clock.get('time'), clock.get('day'), clock.get('phase'),
                clock.get('speed') or 1))
        roam = self.data.get('roam')
        if roam:
            lines.append(roam['message'])
        txt, until = self.notice
        if txt and until > time.time():
            lines.append('>  ' + txt)
        for wtxt in self.layout.get('warnings') or []:
            warn = True
            lines.append('!  ' + wtxt)
        for n in self.data['nodes']:
            if n['name'] not in pos:
                warn = True
                lines.append('!  %s has no position, so it is not drawn  '
                             '(add position="x,y,z")' % n['name'])
            elif n['kind'] in CLIENT_KINDS:
                ap = n['ap']
                if ap and ap in pos:
                    d = math.dist(pos[n['name']], pos[ap])
                    rng = nodes[ap]['range']
                    state = 'in range' if d <= rng else 'OUT OF RANGE'
                    wl, hit = wall_loss(self.walls(), pos[n['name']], pos[ap])
                    lines.append('%s  ->  %s    %.0f m   (%s, AP range %g m)%s'
                                 % (n['name'], ap, d, state, rng,
                                    ('   through %s (-%s dB)' % (
                                        ', '.join(w['name'] for w in hit),
                                        _g(wl))) if hit else ''))
                else:
                    lines.append('%s  ->  not connected' % n['name'])
        walls, pics = self.walls(), self.layout.get('pictures') or []
        if walls or pics:
            src = os.path.basename(self.layout.get('source') or '') or 'layout'
            lines.append('%s: %d wall%s, %d picture%s' % (
                src, len(walls), '' if len(walls) == 1 else 's', len(pics),
                '' if len(pics) == 1 else 's'))
        if not self.data['nodes']:
            lines.append('Waiting for network data...')
        text = '\n'.join(lines[:6]) or ' '
        if text != self.status.cget('text'):
            self.status.config(text=text, fg=C['warn'] if warn else C['text'])

    # ---------------------------------------------------- devices list ----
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
        nodes = [(n['name'], n['kind']) for n in self.data['nodes']]
        edges = []
        for link in self.data['links']:
            edges.append((link[0], link[1], link[2],
                          link[3] if len(link) > 3 else ''))
        for n in self.data['nodes']:
            if n['kind'] in CLIENT_KINDS and n.get('ap'):
                edges.append((n['ap'], n['name'], 'wifi',
                              ('%.1f dBm' % n['rssi'])
                              if n.get('rssi') is not None else ''))
        rows = build_tree(nodes, edges)
        tr = self.data.get('traffic') or []
        for r in rows:
            n = self.node(r['name'])
            info = n.get('info') or {}
            bits = [KIND_LABEL.get(n['kind'], n['kind'])]
            if info.get('ip'):
                bits.append(str(info['ip']))
            if n['kind'] == 'ap':
                bits.append('%d clients' % len(self.clients_of(n['name'])))
            if n['kind'] in CLIENT_KINDS and not n.get('ap') and \
                    not any(l[2] in ('adhoc', 'mesh') and n['name'] in l[:2]
                            for l in self.data['links']):
                bits.append('not connected')
            pk = sum(t[3] for t in tr if r['name'] in t[:2])
            if pk:
                bits.append('%s pkt/s' % _g(pk))
            r['detail'] = '  '.join(bits)
        return rows

    def tree_select(self, row):
        self.selected = row['name']
        self.redraw()

    def tree_activate(self, row):
        self.go_to(row['name'])
        self.open_details(row['name'])

    def tree_menu(self, m, row):
        name = row['name']
        n = self.node(name)
        m.add_command(label='Go to %s' % name, command=lambda: self.go_to(name))
        m.add_command(label='Details...', command=lambda: self.open_details(
            name))
        if n and n['kind'] in CLIENT_KINDS:
            m.add_separator()
            sub = self.tk.Menu(m, tearoff=0, bg=C['btn'], fg=C['text'],
                               activebackground=C['ap'],
                               activeforeground='white')
            for ap in (x for x in self.data['nodes'] if x['kind'] == 'ap'):
                sub.add_command(label=ap['name'] + (
                    '  (current)' if ap['name'] == n.get('ap') else ''),
                    command=lambda a=ap['name']: self.request(
                        ('assoc', name, a),
                        'asking %s to associate with %s...' % (name, a)))
            m.add_cascade(label='Associate with', menu=sub)
            m.add_command(label='Disconnect', command=lambda: self.request(
                ('disassoc', name), 'disconnecting %s...' % name))
        m.add_separator()
        m.add_command(label='Live config (not saved)...',
                      command=lambda: self.open_live(name))
        m.add_command(label='Open terminal (xterm)', command=lambda: self.request(
            ('term', name), 'opening a terminal for %s...' % name))

    def request(self, msg, text):
        self.notice = (text, time.time() + 6)
        self.send(msg)
        self.redraw()

    def open_details(self, name):
        """Live details window (advanced tooltip) for one device."""
        old = self.details.get(name)
        if old is not None and old.winfo_exists():
            old.lift()
            return
        tk = self.tk
        top = tk.Toplevel(self.root)
        top.title('%s - details' % name)
        top.configure(bg=C['bg'])
        top.geometry('430x420')
        txt = tk.Text(top, bg=C['btn'], fg=C['text'], relief='flat',
                      font=('TkFixedFont', 9), highlightthickness=0,
                      padx=8, pady=6, wrap='none')
        bar = tk.Frame(top, bg=C['bar'], padx=6, pady=6)
        bar.pack(side='bottom', fill='x')
        txt.pack(fill='both', expand=True)
        self._btn(bar, 'Go to', lambda: self.go_to(name))
        self._btn(bar, 'Terminal', lambda: self.request(
            ('term', name), 'opening a terminal for %s...' % name))
        self._btn(bar, 'Live config', lambda: self.open_live(name))
        self._btn(bar, 'Close', top.destroy, side='right')
        self.details[name] = top

        job = [None]

        def refresh():
            if not top.winfo_exists():
                return
            lines = self.node_tip(name, advanced=True) or ['(gone)']
            body = '\n'.join(lines)
            if txt.get('1.0', 'end-1c') != body:
                txt.config(state='normal')
                txt.delete('1.0', 'end')
                txt.insert('1.0', body)
                txt.config(state='disabled')
            job[0] = top.after(500, refresh)

        def cancel(e):
            if e.widget is top and job[0] is not None:
                try:
                    top.after_cancel(job[0])
                except Exception:
                    pass
        top.bind('<Destroy>', cancel, add='+')
        refresh()

    # ------------------------------------------------- camera / props ----
    def save_view(self):
        self.request(('save_view', camera_state(self)),
                     'saving the view in the topology file...')

    def restore_view(self):
        cam = (self.layout.get('view') or {}).get('saved')
        if cam and apply_camera(self, cam):
            self.notice = ('saved view restored', time.time() + 4)
        else:
            self.notice = ('no saved view in the topology file yet',
                           time.time() + 4)
        self.redraw()

    def on_close(self):
        try:
            self.cam_saver.flush()
        except Exception:
            pass
        try:
            self.props.set('window', 'geometry', self.root.geometry())
            self.props.set('window', 'ribbon_tab', self.ribbon.current)
            self.props.set('window', 'ribbon_collapsed', self.ribbon.collapsed)
            self.props.save()
        except Exception:
            pass
        self.root.destroy()

    # --------------------------------------------- live config / CLI ----
    def live_for_selected(self):
        name = self.selected or self.hover
        if not name:
            self.notice = ('pick a device in the Devices list (or click its '
                           'row) first', time.time() + 5)
            return self.open_tree()
        self.open_live(name)

    def open_live(self, name):
        w = self.live_wins.get(name)
        if w is not None and w.top.winfo_exists():
            return w.top.lift()
        self.live_wins[name] = _LiveConfig(self, name)

    def open_cli(self):
        if self.cli_win is not None and self.cli_win.top.winfo_exists():
            return self.cli_win.top.lift()
        self.cli_win = _CliWindow(self)

    def run(self):
        self.root.mainloop()


VIEWER_HELP = [
    ('Viewer', [
        ('drag a device', 'move it (Mininet-WiFi moves it too)'),
        ('Shift + drag a device', 'change its height'),
        ('drag an unlocked wall / picture', 'move it (walls: simulated too)'),
        ('double-click a device', 'live details window'),
        ('right-click a device', 'go to, details, associate, terminal...'),
        ('D / C', 'devices list / CLI terminal'),
        ('S / A / W / P / K', 'sphere / animation / walls / pictures / '
                              'packets on or off'),
        ('Ctrl+F1', 'collapse / expand the ribbon')]),
]


def _without_traffic(data):
    return dict((k, v) for k, v in (data or {}).items() if k != 'traffic')


class _Tagger(object):
    """Canvas stand-in that adds tags to every item it creates."""

    def __init__(self, canvas, tags):
        self._canvas, self._tags = canvas, tags

    def __getattr__(self, name):
        attr = getattr(self._canvas, name)
        if not name.startswith('create_'):
            return attr
        tags = self._tags

        def create(*args, **kw):
            t = kw.get('tags', ())
            kw['tags'] = ((t,) if isinstance(t, str) else tuple(t)) + tags
            return attr(*args, **kw)
        return create


class _LiveConfig(object):
    """Change a running device for testing - nothing is saved."""
    WIRELESS = (('range', 'Range (m)'), ('txpower', 'Tx power (dBm)'),
                ('antennaGain', 'Antenna gain (dBi)'),
                ('antennaHeight', 'Antenna height (m)'),
                ('channel', 'Channel'), ('mode', 'Mode (a b g n ac ax)'))

    def __init__(self, win, name):
        tk = win.tk
        self.win, self.name = win, name
        n = win.node(name) or {'kind': '?', 'info': {}}
        info = n.get('info') or {}
        w0 = (info.get('wintfs') or [{}])[0]
        top = self.top = tk.Toplevel(win.root)
        top.title('%s - live config' % name)
        top.configure(bg=C['bg'])
        head = tk.Frame(top, bg=C['bar'], padx=10, pady=8)
        head.pack(fill='x')
        ic = tk.Canvas(head, width=34, height=30, bg=C['bar'],
                       highlightthickness=0)
        draw_icon(ic, n['kind'], 17, 17 + (3 if n['kind'] == 'ap' else 0),
                  ow=C['outline'])
        ic.pack(side='left')
        tk.Label(head, text='%s  -  live configuration' % name, bg=C['bar'],
                 fg=C['text'], font=('TkDefaultFont', 11, 'bold')).pack(
            side='left', padx=8)
        tk.Label(top, text='Changes go to the running network only, for '
                 'testing. Nothing is saved to any file.', bg=C['bg'],
                 fg=C['warn'], font=('TkDefaultFont', 8)).pack(anchor='w',
                                                              padx=10)
        body = tk.Frame(top, bg=C['bg'], padx=12, pady=6)
        body.pack(fill='both', expand=True)
        self.vars, self.orig, r = {}, {}, 0

        def section(t):
            nonlocal r
            tk.Label(body, text=t, bg=C['bg'], fg=C['muted'],
                     font=('TkDefaultFont', 8, 'bold')).grid(
                row=r, column=0, columnspan=2, sticky='w', pady=(8, 2))
            r += 1

        def field(key, label, value):
            nonlocal r
            tk.Label(body, text=label, bg=C['bg'], fg=C['text']).grid(
                row=r, column=0, sticky='w', pady=2, padx=(0, 10))
            v = tk.StringVar(value='' if value is None else _g(value)
                             if isinstance(value, float) else str(value))
            tk.Entry(body, textvariable=v, width=18, relief='flat',
                     bg=C['btn'], fg=C['text'], insertbackground=C['text'],
                     highlightthickness=1, highlightbackground=C['grid_major']
                     ).grid(row=r, column=1, sticky='w')
            self.vars[key], self.orig[key] = v, v.get()
            r += 1
        pos = win.positions().get(name)
        section('POSITION')
        field('position', 'x, y, z (m)', ', '.join(_g(c) for c in pos)
              if pos else '')
        if n['kind'] in ('ap', 'sta', 'car'):
            section('RADIO  (%s)' % w0.get('name', 'wlan'))
            for key, label in self.WIRELESS:
                field(key, label, n.get('range') if key == 'range'
                      else w0.get(key))
        if n['kind'] in ('sta', 'car', 'host'):
            section('ADDRESSING')
            ip = w0.get('ip') or info.get('ip')
            if ip and '/' not in str(ip) and w0.get('prefixLen') not in (
                    None, ''):
                ip = '%s/%s' % (ip, _g(w0['prefixLen']))
            field('ip', 'IP / mask', ip)
        ifnames = [e['name'] for e in (info.get('intfs') or [])] + \
            [e['name'] for e in (info.get('wintfs') or [])]
        self.v_if = tk.StringVar(value=ifnames[0] if ifnames else '')
        if ifnames:
            section('TRAFFIC CONTROL  (tc / netem)')
            tk.Label(body, text='Interface', bg=C['bg'], fg=C['text']).grid(
                row=r, column=0, sticky='w')
            win.ttk.Combobox(body, textvariable=self.v_if, values=ifnames,
                             state='readonly', width=16).grid(
                row=r, column=1, sticky='w')
            r += 1
            for key, label in (('bw', 'Bandwidth (Mbit/s)'),
                               ('delay', 'Delay (e.g. 20ms)'),
                               ('jitter', 'Jitter (e.g. 5ms)'),
                               ('loss', 'Loss (%)')):
                field('tc_' + key, label, '')
        bar = tk.Frame(top, bg=C['bar'], padx=6, pady=6)
        bar.pack(fill='x', side='bottom')
        win._btn(bar, 'Apply', self.apply, accent=True)
        win._btn(bar, 'Close', top.destroy, side='right')

    def apply(self):
        ch, tc = {}, {}
        for k, v in self.vars.items():
            val = v.get().strip()
            if val == self.orig[k] or val == '':
                continue
            if k == 'position':
                try:
                    ch[k] = [float(c) for c in val.replace(',', ' ').split()]
                    if len(ch[k]) != 3:
                        raise ValueError
                    if self.win.in_wall(ch[k]):
                        self.win.notice = ('that position is inside a wall',
                                           time.time() + 4)
                        ch.pop(k)
                except ValueError:
                    ch.pop(k, None)
            elif k.startswith('tc_'):
                tc[k[3:]] = val
            else:
                ch[k] = val
        if ch:
            self.win.request(('live', self.name, ch), 'applying %s to %s...'
                             % (', '.join(ch), self.name))
            if 'position' in ch:
                self.win.local[self.name] = (tuple(ch['position']),
                                             time.time() + 2.0)
        if tc and self.v_if.get():
            self.win.request(('live_tc', self.name, self.v_if.get(), tc),
                             'traffic control on %s...' % self.v_if.get())
        for k, v in self.vars.items():
            self.orig[k] = v.get().strip()


class _CliWindow(object):
    """A Mininet CLI inside the GUI: commands run in the Mininet process,
    their output is shown here."""

    def __init__(self, win):
        tk = win.tk
        self.win, self.hist, self.hpos, self.busy = win, [], 0, False
        top = self.top = tk.Toplevel(win.root)
        top.title('Mininet-WiFi CLI')
        top.configure(bg='#16171a')
        top.geometry('760x460')
        self.txt = tk.Text(top, bg='#16171a', fg='#d8d8d4', relief='flat',
                           insertbackground='#d8d8d4', highlightthickness=0,
                           font=('TkFixedFont', 10), padx=8, pady=6,
                           wrap='char')
        self.txt.tag_configure('cmd', foreground='#6fa0ff')
        self.txt.tag_configure('info', foreground='#8a8c93')
        bar = tk.Frame(top, bg='#22242a', padx=6, pady=6)
        bar.pack(side='bottom', fill='x')
        self.prompt = tk.Label(bar, text='mininet-wifi>', bg='#22242a',
                               fg='#6fa0ff', font=('TkFixedFont', 10, 'bold'))
        self.prompt.pack(side='left')
        self.v = tk.StringVar()
        self.ent = tk.Entry(bar, textvariable=self.v, bg='#16171a',
                            fg='#d8d8d4', insertbackground='#d8d8d4',
                            relief='flat', font=('TkFixedFont', 10),
                            highlightthickness=0)
        self.ent.pack(side='left', fill='x', expand=True, padx=6)
        tk.Button(bar, text='Clear', relief='flat', bg='#2c2f36',
                  fg='#d8d8d4', command=lambda: self.txt.delete('1.0', 'end')
                  ).pack(side='right')
        sb = tk.Scrollbar(top, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.txt.pack(fill='both', expand=True)
        self.ent.bind('<Return>', self.send)
        self.ent.bind('<KP_Enter>', self.send)
        self.ent.bind('<Up>', lambda e: self.recall(-1))
        self.ent.bind('<Down>', lambda e: self.recall(1))
        self.append('Mininet-WiFi CLI inside the viewer. Commands run in your '
                    'Mininet process\n(same as the CLI: nodes, net, pingall, '
                    'sta1 ping -c 3 sta2, iperf, py ...).\nUse it while the '
                    'real CLI is waiting at its prompt.\n"exit" closes the '
                    'viewer and the simulation.\n\n', 'info')
        self.ent.focus_set()

    def append(self, text, tag=None):
        text = text.replace('\r\n', '\n').replace('\r', '')
        self.txt.insert('end', text, tag)
        self.txt.see('end')

    def send(self, e=None):
        line = self.v.get()
        if not line.strip() or (self.busy and
                                line.strip() not in EXIT_WORDS):
            return
        self.hist.append(line)
        self.hpos = len(self.hist)
        self.v.set('')
        self.append('mininet-wifi> %s\n' % line, 'cmd')
        self.busy = True
        self.prompt.config(text='running...  ')
        self.win.send(('cli', line))

    def done(self):
        self.busy = False
        self.prompt.config(text='mininet-wifi>')

    def recall(self, d):
        if not self.hist:
            return
        self.hpos = max(0, min(len(self.hist), self.hpos + d))
        self.v.set(self.hist[self.hpos] if self.hpos < len(self.hist) else '')
        self.ent.icursor('end')


def _window_main(inq, outq, cfg):
    signal.signal(signal.SIGINT, signal.SIG_IGN)    # Ctrl+C belongs to the CLI
    try:
        win = _Window(inq, outq, cfg)
    except Exception as e:
        print('\n*** custom_gui: could not open the window (%s)\n'
              '*** Try: sudo -E python3 your_script.py\n'
              '*** or run "xhost +local:root" first.\n' % e)
        return
    win.run()
