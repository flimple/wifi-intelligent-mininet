"""Runtime: the backend of the simulator API (contracts/simapi.Simulation).

Each public method in API is callable from outside through simapi. Methods
in DIRECT only read Python attributes (no shell command) and run on the
caller's thread; the others run on the API worker under NODE_LOCK.
"""
import math

try:
    from ..walls import active_walls, wall_contains_point, wall_crossed
    from ..simapi.errors import Busy, NoDevice
    from .netops import NetOps
    from .measures import Measures
    from .routines import Routines
    from .heatmaps import Heatmaps
    from .netconfig import ConfigAPI
except ImportError:                     # libs/ on sys.path
    from walls import active_walls, wall_contains_point, wall_crossed
    from simapi.errors import Busy, NoDevice
    from runtime.netops import NetOps
    from runtime.measures import Measures
    from runtime.routines import Routines
    from runtime.heatmaps import Heatmaps
    from runtime.netconfig import ConfigAPI

KINDS = ('station', 'ap', 'switch', 'host', 'router', 'controller')
GROUPS = {'station': 'stations', 'ap': 'aps', 'switch': 'switches',
          'host': 'hosts', 'router': 'routers', 'controller': 'controllers'}
WALL_MARGIN = 0.05          # metres kept between a stopped station and a wall
TOPOLOGY_SECTIONS = ('stations', 'accessPoints', 'switches', 'hosts',
                     'controllers', 'cars', 'routers')


def _plain(v):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return dict((str(k), _plain(x)) for k, x in v.items())
    try:
        return float(v)
    except (TypeError, ValueError):
        return str(v)


def _xyz(pos):
    """(x, y, z) floats from a Mininet-WiFi position (list or 'x,y,z')."""
    if pos is None:
        return None
    if isinstance(pos, str):
        pos = pos.split(',')
    try:
        p = [float(c) for c in pos]
    except (TypeError, ValueError):
        return None
    if len(p) < 2:
        return None
    return (p[0], p[1], p[2] if len(p) > 2 else 0.0)


def _position(p):
    return None if p is None else {'x': p[0], 'y': p[1], 'z': p[2]}


def _assoc_name(intf):
    a = getattr(intf, 'associatedTo', None)
    if a is None:
        return None
    if isinstance(a, str):
        return a
    node = getattr(a, 'node', None)
    return getattr(node, 'name', None) or getattr(a, 'name', None)


def stop_at_walls(walls, a, b, margin=WALL_MARGIN):
    """The point where a station walking from a to b stops: b itself, or
    just before the first wall in the way (walls it starts inside are
    ignored, so it can walk out of them)."""
    seg = math.dist(a, b)
    if seg <= 1e-9:
        return b
    first = None
    for w in walls or []:
        if wall_contains_point(w, a):
            continue
        iv = wall_crossed(w, a, b)
        if iv and (first is None or iv[0] < first):
            first = iv[0]
    if first is None:
        return b
    t = max(0.0, first - margin / seg)
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


class Runtime(Heatmaps, ConfigAPI, Routines, Measures, NetOps):
    """Live view and control of one Mininet-WiFi network."""

    API = ('devices', 'get_stats', 'get_position', 'set_position') + \
        NetOps.NETOPS_API + Measures.MEASURES_API + Routines.ROUTINES_API + \
        Heatmaps.HEATMAP_API + ConfigAPI.CONFIG_API
    DIRECT = ('devices', 'get_position') + NetOps.NETOPS_DIRECT + \
        Routines.ROUTINES_DIRECT + Heatmaps.HEATMAP_DIRECT

    def __init__(self, net, gui=None, data=None, walls=None):
        self.net = net
        self.gui = gui
        self.data = data or {}
        self._walls = walls                 # None: the applied walls
        self.overrides = {}                 # positions of nodes Mininet can't move
        self.server = None
        self._entries = {}
        for section in TOPOLOGY_SECTIONS:
            for entry in self.data.get(section) or []:
                if isinstance(entry, dict) and entry.get('name'):
                    self._entries[entry['name']] = entry
        self._init_netops()
        self._init_measures()
        self._init_routines()
        self._init_heatmaps()

    # ----------------------------------------------------------- nodes ----
    def walls(self):
        return active_walls() if self._walls is None else self._walls

    def _is_router(self, node):
        entry = self._entries.get(node.name) or {}
        x = entry.get('x') or {}
        params = getattr(node, 'params', None) or {}
        return (x.get('role') == 'router' or params.get('role') == 'router'
                or 'router' in type(node).__name__.lower())

    def _groups(self):
        """kind -> [node], each node once, in the network's order."""
        net, seen = self.net, set()
        out = dict((k, []) for k in KINDS)

        def add(kind, nodes):
            for n in nodes or []:
                if n.name not in seen:
                    seen.add(n.name)
                    out[kind].append(n)
        add('ap', getattr(net, 'aps', None))
        add('station', list(getattr(net, 'stations', None) or []) +
            list(getattr(net, 'cars', None) or []))
        add('controller', getattr(net, 'controllers', None))
        add('switch', getattr(net, 'switches', None))
        hosts = list(getattr(net, 'hosts', None) or [])
        add('router', [h for h in hosts if self._is_router(h)])
        add('host', hosts)
        return out

    def node(self, name, kinds=None):
        """(node, kind) for a name, or NoDevice."""
        for kind, nodes in self._groups().items():
            if kinds and kind not in kinds:
                continue
            for n in nodes:
                if n.name == name:
                    return n, kind
        raise NoDevice(name, '/'.join(kinds) if kinds else None)

    @staticmethod
    def check_idle(nodes):
        """Busy(name) when a node's shell is running a command."""
        for n in nodes:
            if n is not None and getattr(n, 'waiting', False):
                raise Busy(n.name)

    def _xyz_of(self, node):
        name = node.name
        if self.gui is not None and name in getattr(self.gui, 'overrides', {}):
            return tuple(self.gui.overrides[name])
        if name in self.overrides:
            return self.overrides[name]
        p = _xyz(getattr(node, 'position', None))
        if p is None:
            p = _xyz((getattr(node, 'params', None) or {}).get('position'))
        if p is None and self.gui is not None:
            fb = getattr(self.gui, 'fallback', {}).get(name)
            p = tuple(fb) if fb else None
        return p

    # ------------------------------------------------------------- API ----
    def devices(self):
        """{"stations": [...], "aps": [...], "switches": [...], "hosts": [...],
        "routers": [...], "controllers": [...]}"""
        return dict((GROUPS[k], [n.name for n in v])
                    for k, v in self._groups().items())

    def get_position(self, station):
        """Position {"x", "y", "z"} of any device (None if it has none)."""
        node, _ = self.node(station)
        return _position(self._xyz_of(node))

    def set_position(self, station, x, y, z=0.0):
        """Move a device now. A wireless node walking into a wall stops just
        before it; returns where it actually is."""
        node, kind = self.node(station)
        goal = (float(x), float(y), float(z))
        wireless = bool(getattr(node, 'wintfs', None))
        if wireless:
            involved = [node]
            if kind == 'ap':
                involved += self._groups()['station']
            self.check_idle(involved)
            start = self._xyz_of(node)
            if start is not None and kind == 'station':
                goal = stop_at_walls(self.walls(), start, goal)
        self._place(node, kind, goal)
        return _position(self._xyz_of(node) or goal)

    def _place(self, node, kind, xyz):
        """Put a node at xyz: Mininet-WiFi moves wireless nodes (links,
        RSSI, association follow); others are only drawn there."""
        if getattr(node, 'wintfs', None) and hasattr(node, 'setPosition'):
            node.setPosition('%.2f,%.2f,%.2f' % tuple(xyz))
            self.overrides.pop(node.name, None)
            if self.gui is not None:
                getattr(self.gui, 'overrides', {}).pop(node.name, None)
                getattr(self.gui, '_pending_moves', {}).pop(node.name, None)
        elif self.gui is not None and hasattr(self.gui, 'overrides'):
            self.gui.overrides[node.name] = tuple(xyz)   # drawn there
        else:
            self.overrides[node.name] = tuple(xyz)

    def get_stats(self, device):
        """What the editor's Inspector shows, live: kind, class, position,
        params, interfaces, wireless settings, association (stations),
        clients and controllers (APs, switches), and the topology's extra
        settings (x: VLANs, SSIDs, security, firewall, commands)."""
        node, kind = self.node(device)
        params = dict((k, _plain(v)) for k, v in
                      (getattr(node, 'params', None) or {}).items()
                      if k not in ('wlans', 'position'))
        stats = {'name': node.name, 'kind': kind,
                 'class': type(node).__name__,
                 'position': _position(self._xyz_of(node)),
                 'params': params, 'interfaces': {}, 'wireless': []}
        for intf in self._intfs(node):
            n = str(getattr(intf, 'name', '?'))
            if n == 'lo':
                continue
            stats['interfaces'][n] = {
                'ip': _plain(getattr(intf, 'ip', None)),
                'prefix': _plain(getattr(intf, 'prefixLen', None)),
                'mac': _plain(getattr(intf, 'mac', None))}
        for intf in (getattr(node, 'wintfs', None) or {}).values():
            w = {'name': str(getattr(intf, 'name', '?'))}
            for k in ('mode', 'ssid', 'channel', 'freq', 'txpower',
                      'antennaGain', 'antennaHeight', 'range', 'encrypt'):
                v = getattr(intf, k, None)
                if v not in (None, ''):
                    w[k] = _plain(v)
            if kind == 'station':
                w['associated'] = _assoc_name(intf)
                rssi = getattr(intf, 'rssi', None)
                w['rssi_dbm'] = _plain(rssi) if rssi not in (None, 0) else None
            stats['wireless'].append(w)
        if kind == 'station':
            aps = [w.get('associated') for w in stats['wireless']]
            stats['association'] = next((a for a in aps if a), None)
        if kind == 'ap':
            stats['clients'] = self._clients_of(node)
        if kind in ('ap', 'switch'):
            stats['controllers'] = [c.name for c in
                                    getattr(self.net, 'controllers', None) or []]
            stats['fail_mode'] = _plain(getattr(node, 'failMode', None) or
                                        params.get('failMode'))
        entry = self._entries.get(node.name) or {}
        stats['x'] = _plain(entry.get('x') or {})
        lists = self.ip_lists.get(node.name) or {}
        stats['ip_lists'] = {'banned': list(lists.get('banned', [])),
                             'allowed': list(lists.get('allowed', []))}
        if kind == 'station':
            stats['forced_off'] = node.name in self.forced_off
        stats['routine'] = None
        if kind == 'station':
            r = self.get_routine(node.name)
            if r is not None:
                stats['routine'] = dict((k, r[k]) for k in (
                    'name', 'play', 'state', 'progress', 'laps', 'planner'))
            stats['controlled'] = node.name in self.controlled
        return stats

    # --------------------------------------------------------- helpers ----
    @staticmethod
    def _intfs(node):
        try:
            return list(node.intfList())
        except Exception:
            return list((getattr(node, 'intfs', None) or {}).values())

    def _clients_of(self, ap):
        names = set()
        for intf in (getattr(ap, 'wintfs', None) or {}).values():
            for sta in getattr(intf, 'associatedStations', None) or []:
                node = getattr(sta, 'node', None)       # station interfaces
                names.add(getattr(node, 'name', None) or
                          getattr(sta, 'name', None))
        for sta in self._groups()['station']:
            for intf in (getattr(sta, 'wintfs', None) or {}).values():
                if _assoc_name(intf) == ap.name:
                    names.add(sta.name)
        return sorted(n for n in names if n)
