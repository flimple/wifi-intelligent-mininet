"""Editor windows for the new topology sections (contracts/schema.py):
VLANs, SSIDs, security, accounts, firewalls, DHCP, commands, routines and
day/night. Used by custom_edit.py's Editor.

Top-level sections live in editor.meta['top'] (kept on save in both
formats); per-node settings in node['p']['_x'] (written as the entry's "x"
key); per-port VLANs in link['p']['extra']['x']['vlan'] (params["x"]).

The top half is pure Python (field specs, text parsing, validation, the
auth-DB fallback) and is tested without a display. Tk is imported only by
the windows.
"""
import copy
import ipaddress
import json
import math
import os
import typing

try:                                    # imported as a package (libs.*)
    from .contracts import schema
    from . import routes
    from .fsutil import atomic_write, makedirs_owned
except ImportError:                     # run as a script / loaded by path
    from contracts import schema
    import routes
    from fsutil import atomic_write, makedirs_owned


# ============================================================ fields ====
def F(key, label, typ='str', default='', opts=None, sub=None, hint=''):
    """typ: str int float bool choice list (comma separated) map (key=value
    lines) lines (one item per line) table (nested records, `sub` fields)."""
    return {'key': key, 'label': label, 'type': typ, 'default': default,
            'opts': opts, 'sub': sub, 'hint': hint}


SECURITIES = ('open', 'wpa2-psk', 'wpa3-sae', 'wpa2-wpa3',
              'wpa2-enterprise', 'wpa3-enterprise')
PLAYS = ('start', 'after', 'loop', 'clock', 'manual')

VLAN_FIELDS = [
    F('id', 'VLAN id (1-4094)', 'int', 10),
    F('name', 'Name', 'str', 'staff'),
    F('subnet', 'Subnet', 'str', '192.168.10.0/24'),
    F('gateway', 'Gateway', 'str', '', hint='blank = first address'),
    F('router', 'Router (host name)', 'str', ''),
    F('dhcp', 'DHCP server (name)', 'str', '', hint='blank = static'),
    F('ssids', 'SSIDs', 'list', []),
    F('isolated', 'Isolate clients', 'bool', False),
]
DHCP_FIELDS = [
    F('name', 'Name', 'str', 'dhcp1'),
    F('software', 'Software', 'choice', 'dnsmasq', schema.DHCP_SERVERS),
    F('node', 'Runs on (host)', 'str', ''),
    F('vlan', 'VLAN (name)', 'str', '', hint='blank = untagged network'),
    F('range', 'Range (first, last)', 'list', []),
    F('lease_s', 'Lease (s)', 'int', 3600),
    F('gateway', 'Gateway', 'str', ''),
    F('dns', 'DNS servers', 'list', []),
    F('static', 'Static leases (MAC = IP)', 'map', {}),
]
FW_RULE_FIELDS = [
    F('action', 'Action', 'choice', 'accept', ('accept', 'drop', 'reject')),
    F('src', 'Source', 'str', 'any', hint='CIDR, node, vlan:<name>, any'),
    F('dst', 'Destination', 'str', 'any'),
    F('proto', 'Protocol', 'choice', 'any', ('any', 'tcp', 'udp', 'icmp')),
    F('port', 'Port(s)', 'str', '', hint='53, 1000-2000, blank = any'),
    F('comment', 'Comment', 'str', ''),
]
FIREWALL_FIELDS = [
    F('node', 'Device', 'str', ''),
    F('default', 'Default policy', 'choice', 'accept', ('accept', 'drop')),
    F('rules', 'Rules (first match wins)', 'table', [], sub=FW_RULE_FIELDS),
    F('banned', 'Banned IPs / CIDRs', 'list', []),
    F('allowed', 'Allowed only (whitelist)', 'list', [],
      hint='non-empty = everything else dropped'),
]
AUTH_FIELDS = [
    F('name', 'Name', 'str', 'corp-auth'),
    F('kind', 'Service', 'choice', 'internal', ('internal', 'freeradius'),
      hint='internal = hostapd EAP server'),
    F('node', 'RADIUS host', 'str', '', hint='freeradius only'),
    F('database', 'Account database', 'str', 'auth/auth.json'),
    F('secret_env', 'Secret env variable', 'str', 'RADIUS_SECRET',
      hint='the secret itself is never saved'),
]
SSID_FIELDS = [
    F('ssid', 'SSID', 'str', 'Corp'),
    F('bssid', 'BSSID', 'str', '', hint='blank = automatic'),
    F('vlan', 'VLAN (name)', 'str', ''),
    F('security', 'Security', 'choice', 'wpa2-psk', SECURITIES),
    F('passphrase', 'Passphrase', 'str', '', hint='PSK / SAE only, demo'),
    F('auth', 'Auth service', 'str', '', hint='enterprise only'),
    F('eap', 'EAP method', 'choice', 'peap', ('peap', 'ttls', 'tls')),
    F('hidden', 'Hidden', 'bool', False),
]
CRED_FIELDS = [
    F('identity', 'Identity', 'str', ''),
    F('password', 'Password', 'str', '', hint='demo only'),
    F('ssid', 'Preferred SSID', 'str', ''),
]
CMD_FIELDS = [
    F('when', 'When', 'choice', 'start', ('start', 'after_build')),
    F('delay_s', 'Delay (s)', 'float', 0.0),
    F('commands', 'Commands (one per line)', 'lines', []),
]
WAYPOINT_FIELDS = [
    F('x', 'X (m)', 'float', 0.0), F('y', 'Y (m)', 'float', 0.0),
    F('z', 'Z (m)', 'float', 0.0),
    F('pause_s', 'Pause (s)', 'float', 0.0),
    F('at', 'Leave at (HH:MM)', 'str', '', hint='day/night only'),
]
ROUTINE_FIELDS = [
    F('name', 'Name', 'str', 'r1'),
    F('station', 'Station', 'str', ''),
    F('speed_mps', 'Speed (m/s)', 'float', 1.2),
    F('play', 'Play', 'choice', 'start', PLAYS),
    F('after_s', 'After (s)', 'float', 0.0, hint='play = after'),
    F('start_at', 'Start at (HH:MM)', 'str', '', hint='play = clock'),
    F('repeat_days', 'Every simulated day', 'bool', False),
    F('generated', 'Made by', 'choice', 'manual', ('manual', 'random')),
    F('waypoints', 'Waypoints', 'table', [], sub=WAYPOINT_FIELDS),
]
DAYNIGHT_FIELDS = [
    F('enabled', 'Day / night clock', 'bool', False),
    F('start', 'Clock at start (HH:MM)', 'str', '08:00'),
    F('speed', 'Sim seconds per real second', 'float', 60.0),
    F('day_from', 'Day from', 'str', '07:00'),
    F('night_from', 'Night from', 'str', '20:00'),
]
ACCOUNT_FIELDS = [
    F('identity', 'Identity', 'str', 'user@example.test'),
    F('password', 'Password', 'str', '', hint='demo only'),
    F('attributes', 'Attributes (name = value)', 'map', {}),
]
RULE_FIELDS = [
    F('name', 'Name', 'str', 'rule'),
    F('when', 'All of (attr op value)', 'lines', [],
      hint='one per line, e.g. level >= 3'),
    F('any', 'Any of (attr op value)', 'lines', []),
    F('ssids', 'SSIDs', 'list', []),
    F('vlan', 'VLAN (name)', 'str', ''),
    F('allow', 'Allow', 'bool', True),
]

SECTION_FIELDS = {'vlans': VLAN_FIELDS, 'dhcp': DHCP_FIELDS,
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


NODE_X_TYPES = {'ssids': typing.List[schema.Ssid],
                'credentials': schema.StationCredentials,
                'commands': schema.DeviceCommands,
                'firewall': schema.Firewall}


def _all_nodes(nd):
    for key in ('accessPoints', 'stations', 'cars', 'hosts', 'switches',
                'controllers'):
        for e in nd.get(key) or []:
            yield key, e


def schema_problems(nd):
    """Problems in a normalized topology's new sections: types against
    contracts/schema.py, then the references between them."""
    out = []
    ann = typing.get_type_hints(schema.TopologyExtras)
    for k in schema.TOP_LEVEL_KEYS:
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
            _check(port, schema.PortVlan, 'links[%d].x.vlan' % i, out)
    if out:
        return out
    return out + _reference_problems(nd, names)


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
                    len(s.get('passphrase') or '') < 8:
                out.append('%s: the passphrase needs 8 characters or more'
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
        try:
            from .authdb import open_db
        except ImportError:
            from authdb import open_db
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
            leg = routes.plan_path((prev['x'], prev['y'], prev.get('z', 0.0)),
                                   p, walls, bounds)
            if not leg:
                raise ValueError('no wall-free path to point %d' % (i + 1))
            for q in leg[1:-1]:
                out.append({'x': round(q[0], 3), 'y': round(q[1], 3),
                            'z': round(q[2], 3)})
        out.append(dict(wp))
    return out


def random_waypoints(start, walls, bounds, legs=4, seed=None):
    pts = routes.random_routine(start, walls, legs, bounds, seed=seed)
    return [{'x': round(p[0], 3), 'y': round(p[1], 3), 'z': round(p[2], 3)}
            for p in pts]


def routine_of(ed, name):
    for r in section(ed, 'routines'):
        if r.get('station') == name:
            return r
    return None


def routine_path(r, start=None):
    """Points the station walks through (start -> waypoints), sampled."""
    pts = [(w['x'], w['y'], w.get('z', 0.0)) for w in r.get('waypoints') or []]
    if start is not None:
        pts.insert(0, tuple(start))
    if len(pts) < 2:
        return pts
    step = max(0.25, routes.path_length(pts) / 200)
    return routes.sample(pts, step, 1.0)


def draw_routine(ed, nid):
    """Draws the path the selected station would take (its routine)."""
    n = ed.nodes.get(nid)
    if not n or n['kind'] not in ('sta', 'car'):
        return
    r = routine_of(ed, n['name'])
    if not r:
        return
    pts = routine_path(r, n['xyz'])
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
                w = tk.Text(body, width=34, height=4)
                w.insert('1.0', to_text(f, v))
                var = w
            elif t == 'table':
                var = [copy.deepcopy(v or [])]
                w = ttk.Button(body, text='Edit %s (%s)...' % (
                    f['label'].lower(), to_text(f, var[0])))
                w.config(command=lambda f=f, var=var, w=w: self._table(
                    f, var, w))
            else:
                var = tk.StringVar(value=to_text(f, v))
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
        self.result = compact(rec, self.fields)
        self.top.destroy()


class Table(object):
    """List of records in a Treeview with Add / Edit / Delete / Up / Down."""

    def __init__(self, parent, fields, rows, on_change=None, columns=None,
                 new=None, extra_buttons=()):
        tk, ttk, _, _ = _tk()
        self.fields, self.rows = fields, rows
        self.on_change, self.new = on_change, new
        self.frame = ttk.Frame(parent)
        cols = columns or [f['key'] for f in fields[:4]]
        self.cols = cols
        self.tv = ttk.Treeview(self.frame, columns=cols, show='headings',
                               height=8, selectmode='browse')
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
        nb = self.nb = ttk.Notebook(top)
        nb.pack(fill='both', expand=True, padx=8, pady=8)
        self.pages = {}

        def page(title, key, fields, columns, **kw):
            fr = ttk.Frame(nb, padding=8)
            nb.add(fr, text=title)
            rows = section(ed, key)
            t = Table(fr, fields, rows, columns=columns,
                      on_change=lambda r, k=key: self.changed(k, r), **kw)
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
        self.routines = page(
            'Routines', 'routines', ROUTINE_FIELDS,
            ['name', 'station', 'play', 'waypoints'],
            extra_buttons=(('Random walk...', self.gen_random),
                           ('Pick on map...', self.pick_on_map),
                           ('Plan around walls', self.replan)))
        self._daynight(nb)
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
        self.db = db = open_auth_db(data_dir)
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

    def pick_on_map(self):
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


class DeviceSettings(object):
    """Device settings: SSIDs (AP), credentials (station / car), preplanned
    commands (every configurable device)."""

    def __init__(self, ed, nid):
        tk, ttk, self.mb, _ = _tk()
        self.ed, n = ed, ed.nodes[nid]
        self.n = n
        top = self.top = tk.Toplevel(ed.root)
        top.title('%s settings' % n['name'])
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
        if n['kind'] != 'ctrl':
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

    def _edit(self):
        self.ed.push_undo()

    def set_ssids(self, rows):
        self._edit()
        set_node_x(self.n, 'ssids', copy.deepcopy(rows))
        if rows:                            # keep the Inspector's SSID in step
            self.n['p']['ssid'] = rows[0].get('ssid', self.n['p'].get('ssid'))
        self.ed.changed()

    def set_cmds(self, rows):
        self._edit()
        set_node_x(self.n, 'commands', copy.deepcopy(rows[0]) if rows
                   else None)
        self.ed.changed()

    def _cred_text(self):
        c = node_x(self.n).get('credentials') or {}
        if not c:
            return 'No credentials (open / PSK networks only).'
        return 'Identity %s, preferred SSID %s' % (
            c.get('identity', '-'), c.get('ssid') or 'any')

    def edit_creds(self):
        cur = dict(new_record(CRED_FIELDS),
                   **(node_x(self.n).get('credentials') or {}))
        dlg = RecordForm(self.top, 'Credentials', CRED_FIELDS, cur)
        if dlg.result is not None:
            self._edit()
            set_node_x(self.n, 'credentials', dlg.result)
            self.cred_label.config(text=self._cred_text())
            self.ed.changed()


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
