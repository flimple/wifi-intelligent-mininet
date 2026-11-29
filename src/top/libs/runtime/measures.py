"""Measurements of the simulator API (D1 task 4): get_measures().

Every kind of contracts/simapi.MEASURE_KINDS, with the value formats written
there. Each result is a Measure: {"device", "kind", "time" (sim clock or
None), "wall_time", "values"}; a kind that could not be measured has
"values": None and an "error" text, the others still come back.

All commands run through pexec (own process in the node's namespace) or in
the root namespace for Open vSwitch, never in a node's shell.

RSSI is Mininet-WiFi's modelled value (propagation model, walls included:
what decides the link quality in the simulation); the radio's own signal
(iw) is used only when there is no modelled value.
"""
import json
import os
import random
import re
import time

try:
    from ..contracts.simapi import MEASURE_KINDS
    from ..simapi.errors import ApiError, NotSupported
    from .netops import band_of_channel, freq_ghz, OF_ALL
except ImportError:                     # libs/ on sys.path
    from contracts.simapi import MEASURE_KINDS
    from simapi.errors import ApiError, NotSupported
    from runtime.netops import band_of_channel, freq_ghz, OF_ALL

MAX_COUNT = 30                  # pings / seconds of iperf, at most
IPERF_PORTS = (52000, 52999)
UDP_RATE = '10M'                # jitter probe
TRAFFIC_SAMPLE_S = 1.0


class MeasureError(Exception):
    pass


# ------------------------------------------------------------ parsers ----
def parse_iw_block(text):
    """'key: value' lines of iw output -> dict (first block)."""
    d = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('Connected to ') or line.startswith('Station '):
            if 'bssid' in d:
                break
            d['bssid'] = line.split()[2 if line.startswith('C') else 1].lower()
            continue
        k, sep, v = line.partition(':')
        if sep:
            d.setdefault(k.strip(), v.strip())
    return d


def parse_station_dump(text):
    """iw station dump -> [{"mac", key: value ...}]."""
    out, cur = [], None
    for line in text.splitlines():
        if line.startswith('Station '):
            cur = {'mac': line.split()[1].lower()}
            out.append(cur)
        elif cur is not None:
            k, sep, v = line.strip().partition(':')
            if sep:
                cur[k.strip()] = v.strip()
    return out


def num(text, default=None):
    """First number in a text ('-65 dBm' -> -65.0)."""
    m = re.search(r'-?\d+(?:\.\d+)?', str(text or ''))
    return float(m.group()) if m else default


def parse_ping(text):
    sent = received = 0
    m = re.search(r'(\d+) packets transmitted, (\d+) (?:packets )?received',
                  text)
    if m:
        sent, received = int(m.group(1)), int(m.group(2))
    mn = avg = mx = None
    m = re.search(r'= ([\d.]+)/([\d.]+)/([\d.]+)', text)
    if m:
        mn, avg, mx = (float(x) for x in m.groups())
    return {'sent': sent, 'received': received, 'avg_ms': avg,
            'min_ms': mn, 'max_ms': mx}


def parse_survey(text, freq_mhz):
    """(noise dBm, busy %) of the survey entry for freq_mhz."""
    entries, cur = [], None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('Survey data'):
            cur = {}
            entries.append(cur)
            continue
        if cur is None:
            continue
        k, sep, v = line.partition(':')
        if sep:
            cur[k.strip()] = v.strip()
    for e in entries:
        f = e.get('frequency', '')
        if num(f) == float(freq_mhz) or '[in use]' in f:
            noise = num(e.get('noise'))
            active = num(e.get('channel active time'))
            busy = num(e.get('channel busy time'))
            pct = round(100.0 * busy / active, 2) if active and busy is \
                not None else None
            return noise, pct
    return None, None


def parse_ip_link(text):
    """ip -j -s link -> {ifname: {"up", "mac", "rx_bytes", "tx_bytes",
    "rx_packets", "tx_packets"}}."""
    out = {}
    for e in json.loads(text or '[]'):
        st = e.get('stats64') or e.get('stats') or {}
        out[e['ifname']] = {
            'up': 'UP' in (e.get('flags') or []),
            'mac': e.get('address'),
            'rx_bytes': int((st.get('rx') or {}).get('bytes', 0)),
            'tx_bytes': int((st.get('tx') or {}).get('bytes', 0)),
            'rx_packets': int((st.get('rx') or {}).get('packets', 0)),
            'tx_packets': int((st.get('tx') or {}).get('packets', 0))}
    return out


def parse_ip_addr(text):
    """ip -j addr -> {ifname: "a.b.c.d/nn"} (first IPv4 per interface)."""
    out = {}
    for e in json.loads(text or '[]'):
        for a in e.get('addr_info') or []:
            if a.get('family') == 'inet':
                out.setdefault(e['ifname'], '%s/%s' % (a['local'],
                                                       a['prefixlen']))
    return out


def parse_listening(text):
    ports = set()
    for line in text.splitlines():
        cols = line.split()
        if len(cols) >= 5:
            m = re.search(r':(\d+)$', cols[4])
            if m:
                ports.add(int(m.group(1)))
    return sorted(ports)


def parse_dnsmasq_leases(text):
    out = []
    for line in text.splitlines():
        cols = line.split()
        if len(cols) >= 4:
            out.append({'mac': cols[1].lower(), 'ip': cols[2],
                        'host': '' if cols[3] == '*' else cols[3],
                        'expires': float(cols[0])})
    return out


def parse_isc_leases(text):
    """ISC dhcpd leases file (last entry per IP wins)."""
    by_ip = {}
    for m in re.finditer(r'lease ([\d.]+) \{(.*?)\}', text, re.S):
        body = m.group(2)
        mac = re.search(r'hardware ethernet ([0-9a-fA-F:]+);', body)
        host = re.search(r'client-hostname "([^"]*)";', body)
        ends = re.search(r'ends \d+ (\d+/\d+/\d+ \d+:\d+:\d+);', body)
        expires = None
        if ends:
            expires = float(time.mktime(time.strptime(
                ends.group(1), '%Y/%m/%d %H:%M:%S')) - time.timezone)
        by_ip[m.group(1)] = {'mac': mac.group(1).lower() if mac else '',
                             'ip': m.group(1),
                             'host': host.group(1) if host else '',
                             'expires': expires}
    return list(by_ip.values())


def parse_kea_leases(text):
    """Kea memfile CSV (address,hwaddr,client_id,valid_lifetime,expire,
    subnet_id,fqdn_fwd,fqdn_rev,hostname,state,...)."""
    lines = text.splitlines()
    if not lines:
        return []
    head = lines[0].split(',')
    out = []
    for line in lines[1:]:
        row = dict(zip(head, line.split(',')))
        if not row.get('address'):
            continue
        out.append({'mac': row.get('hwaddr', '').lower(),
                    'ip': row['address'], 'host': row.get('hostname', ''),
                    'expires': float(row['expire']) if row.get('expire')
                    else None})
    return out


LEASE_PARSERS = {'dnsmasq': parse_dnsmasq_leases,
                 'isc-dhcpd': parse_isc_leases, 'kea': parse_kea_leases}


class Measures(object):
    """Mixin of runtime.Runtime (uses NetOps' system seams)."""

    MEASURES_API = ('get_measures',)

    def _init_measures(self):
        self.lease_files = {}           # node -> [(software, path)] (task 6)
        self._spawned = []              # iperf servers we started

    # ------------------------------------------------------- the API ----
    def get_measures(self, device, kinds=(), target=None, count=5):
        """Collect measurements. kinds = () or None: every kind valid for
        the device (contracts/simapi.MEASURE_KINDS); a string is one kind.
        target: destination of ping / packet_loss / throughput / jitter, an
        IP or a device name (default: the gateway, else the first host).
        count: pings, or seconds of iperf (1-30)."""
        node, kind = self.node(device)
        valid = MEASURE_KINDS[kind]
        if isinstance(kinds, str):
            kinds = [kinds]
        kinds = list(kinds or valid)
        bad = [k for k in kinds if k not in valid]
        if bad:
            raise NotSupported('%s (%s) has no measure %s; it has: %s' % (
                device, kind, ', '.join(bad), ', '.join(valid)))
        count = max(1, min(int(count), MAX_COUNT))
        ctx = {'target': target, 'count': count}
        clock = None
        get_clock = getattr(self, 'get_clock', None)
        if get_clock is not None:
            try:
                c = get_clock()
                clock = c.get('time') if c.get('enabled') else None
            except Exception:
                clock = None
        out = []
        for k in kinds:
            m = {'device': node.name, 'kind': k, 'time': clock,
                 'wall_time': time.time(), 'values': None}
            try:
                m['values'] = getattr(self, '_m_' + k)(node, kind, ctx)
            except (MeasureError, ApiError) as e:
                m['error'] = getattr(e, 'message', None) or str(e)
            except Exception as e:      # never lose the other kinds
                m['error'] = '%s: %s' % (type(e).__name__, e)
            out.append(m)
        return out

    # ------------------------------------------------------- helpers ----
    def _cmd(self, node, argv, timeout=15):
        out, err, code = self._pexec(node, argv, timeout=timeout)
        if code != 0:
            raise MeasureError('%s failed: %s' % (' '.join(argv[:3]),
                                                  (err or out).strip()[:200]))
        return out

    def _ovs(self, node, *args):
        out, err, code = self._run(list(args))
        if code != 0:
            raise MeasureError('%s failed: %s' % (' '.join(args[:3]),
                                                  (err or out).strip()[:200]))
        return out

    def _cached(self, ctx, key, fn):
        if key not in ctx:
            ctx[key] = fn()
        return ctx[key]

    def _wlan(self, node):
        w = self._wintf(node)
        if w is None:
            raise MeasureError('%s has no wireless interface' % node.name)
        return w

    def _own_intf_names(self, node):
        return [str(i.name) for i in self._intfs(node) if str(i.name) != 'lo']

    def _links(self, node, ctx, key='links'):
        def get():
            names = None if self._in_namespace(node) else \
                set(self._own_intf_names(node))
            data = parse_ip_link(self._cmd(node, ['ip', '-j', '-s', 'link',
                                                  'show']))
            return dict((n, v) for n, v in data.items()
                        if n != 'lo' and (names is None or n in names))
        return self._cached(ctx, key, get)

    def _mac_owner(self):
        owners = {}
        for kind_nodes in self._groups().values():
            for n in kind_nodes:
                for w in (getattr(n, 'wintfs', None) or {}).values():
                    mac = str(getattr(w, 'mac', '') or '').lower()
                    if mac:
                        owners[mac] = n.name
        return owners

    def _ip_owner(self, ip):
        for kind in ('host', 'router', 'station'):
            for n in self._groups()[kind]:
                for intf in self._intfs(n):
                    if str(getattr(intf, 'ip', '') or '') == ip:
                        return n
        return None

    def _target(self, node, ctx):
        """IP to probe: ctx target (IP or device name), else the default
        gateway, else the first host that is not this node."""
        t = ctx.get('target')
        if t:
            try:
                other, _ = self.node(t)
            except ApiError:
                return str(t)
            ip = next((str(i.ip) for i in self._intfs(other)
                       if getattr(i, 'ip', None)), None)
            if not ip:
                raise MeasureError('%s has no IP address' % t)
            return ip
        out, _, _ = self._pexec(node, ['ip', 'route', 'show', 'default'])
        m = re.search(r'default via ([\d.]+)', out)
        if m:
            return m.group(1)
        g = self._groups()
        for n in g['host'] + g['router'] + g['station']:
            if n is node:
                continue
            ip = next((str(i.ip) for i in self._intfs(n)
                       if getattr(i, 'ip', None)), None)
            if ip:
                return ip
        raise MeasureError('no target: give target= (no gateway, no other '
                           'device with an IP)')

    def _ping(self, node, ctx):
        def run():
            target = self._target(node, ctx)
            n = ctx['count']
            out, err, _ = self._pexec(node, ['ping', '-n', '-c', str(n), '-i',
                                             '0.2', '-W', '1', target],
                                      timeout=n + 5)
            res = parse_ping(out)
            if not res['sent'] and err.strip():
                raise MeasureError('ping failed: %s' % err.strip()[:200])
            res['target'] = target
            return res
        return self._cached(ctx, 'ping', run)

    def _spawn(self, node, argv):
        return node.popen(argv)

    def _iperf(self, node, ctx, udp):
        target = self._target(node, ctx)
        server = self._ip_owner(target)
        if server is None:
            raise MeasureError('no device of the simulation has %s, so no '
                               'iperf3 server can run there' % target)
        port = random.randint(*IPERF_PORTS)
        srv = self._spawn(server, ['iperf3', '-s', '-1', '-p', str(port)])
        self._spawned.append(srv)
        try:
            self._sleep(0.5)
            argv = ['iperf3', '-c', target, '-p', str(port), '-t',
                    str(ctx['count']), '-J']
            if udp:
                argv += ['-u', '-b', UDP_RATE]
            out, err, code = self._pexec(node, argv, timeout=ctx['count'] + 15)
            try:
                res = json.loads(out)
            except ValueError:
                raise MeasureError('iperf3 failed: %s' % (err or out)[:200])
            if res.get('error'):
                raise MeasureError('iperf3: %s' % res['error'])
            return target, res.get('end') or {}
        finally:
            try:
                srv.kill()
                srv.wait()
            except Exception:
                pass
            if srv in self._spawned:
                self._spawned.remove(srv)

    def _sta_link(self, node, ctx):
        w = self._wlan(node)
        return self._cached(ctx, 'iwlink', lambda: parse_iw_block(
            self._cmd(node, ['iw', 'dev', w.name, 'link'])))

    def _sta_dump(self, node, ctx):
        w = self._wlan(node)
        return self._cached(ctx, 'stadump', lambda: parse_station_dump(
            self._cmd(node, ['iw', 'dev', w.name, 'station', 'dump'])))

    def _ap_status(self, node, ctx):
        w = self._wlan(node)
        return self._cached(ctx, 'hapd', lambda: self._hostapd_status(node, w))

    def _ap_freq(self, node, ctx):
        st = self._ap_status(node, ctx)
        if st.get('freq'):
            return int(st['freq'])
        w = self._wlan(node)
        return int(round(float(getattr(w, 'freq', 0) or
                               freq_ghz(w.channel)) * 1000))

    def _bridge_controllers(self, ctx):
        """{bridge: [(target, connected)]} from OVSDB."""
        def get():
            bridges = json.loads(self._ovs(
                None, 'ovs-vsctl', '--format=json', '--columns=name,controller',
                'list', 'bridge'))['data']
            ctrls = json.loads(self._ovs(
                None, 'ovs-vsctl', '--format=json',
                '--columns=_uuid,target,is_connected', 'list',
                'controller'))['data']
            by_uuid = dict((c[0][1], (c[1], c[2] is True)) for c in ctrls)
            out = {}
            for name, ref in bridges:
                uuids = [ref[1]] if ref[0] == 'uuid' else \
                    [u[1] for u in ref[1]]
                out[name] = [by_uuid[u] for u in uuids if u in by_uuid]
            return out
        return self._cached(ctx, 'ovsctl', get)

    def _flows(self, node):
        protos = getattr(node, 'protocols', None) or OF_ALL
        out = self._ovs(node, 'ovs-ofctl', '-O', str(protos), 'dump-flows',
                        node.name)
        return [l.strip() for l in out.splitlines()
                if l.strip() and 'cookie=' in l]

    # ------------------------------------------------- station kinds ----
    def _m_rssi(self, node, kind, ctx):
        w = self._wlan(node)
        link = self._sta_link(node, ctx)
        bssid = link.get('bssid')
        dbm = getattr(w, 'rssi', None)
        if not dbm:                     # Mininet-WiFi has no model value
            dbm = num(link.get('signal'))
        return {'dbm': float(dbm) if dbm is not None and bssid else None,
                'ap': self._mac_owner().get(bssid) if bssid else None,
                'bssid': bssid or '',
                'freq_mhz': int(num(link.get('freq'))) if link.get('freq')
                else None}

    def _m_association(self, node, kind, ctx):
        link = self._sta_link(node, ctx)
        bssid = link.get('bssid')
        if not bssid:
            return {'ap': None, 'ssid': '', 'bssid': '', 'since': None}
        since = None
        for st in self._sta_dump(node, ctx):
            if st['mac'] == bssid and st.get('connected time'):
                since = round(time.time() - num(st['connected time'], 0), 1)
        return {'ap': self._mac_owner().get(bssid), 'ssid': link.get('SSID', ''),
                'bssid': bssid, 'since': since}

    def _m_bitrate(self, node, kind, ctx):
        dump = self._sta_dump(node, ctx)
        st = dump[0] if dump else {}
        return {'tx_mbps': num(st.get('tx bitrate')),
                'rx_mbps': num(st.get('rx bitrate'))}

    def _m_retries(self, node, kind, ctx):
        if kind == 'ap':
            w = self._wlan(node)
            dump = parse_station_dump(self._cmd(
                node, ['iw', 'dev', w.name, 'station', 'dump']))
        else:
            dump = self._sta_dump(node, ctx)
        return {'tx_retries': int(sum(num(s.get('tx retries'), 0) for s in dump)),
                'tx_failed': int(sum(num(s.get('tx failed'), 0) for s in dump))}

    def _m_ping(self, node, kind, ctx):
        r = self._ping(node, ctx)
        return {'target': r['target'], 'sent': r['sent'],
                'received': r['received'], 'avg_ms': r['avg_ms'],
                'min_ms': r['min_ms'], 'max_ms': r['max_ms']}

    def _m_packet_loss(self, node, kind, ctx):
        r = self._ping(node, ctx)
        pct = 100.0 * (r['sent'] - r['received']) / r['sent'] if r['sent'] \
            else 100.0
        return {'target': r['target'], 'pct': round(pct, 2)}

    def _m_throughput(self, node, kind, ctx):
        target, end = self._iperf(node, ctx, udp=False)
        bps = (end.get('sum_received') or {}).get('bits_per_second')
        dur = (end.get('sum_received') or {}).get('seconds')
        return {'target': target,
                'tcp_mbps': round(bps / 1e6, 3) if bps is not None else None,
                'duration_s': float(dur) if dur is not None else
                float(ctx['count'])}

    def _m_jitter(self, node, kind, ctx):
        target, end = self._iperf(node, ctx, udp=True)
        s = next((b for b in (end.get('sum'), end.get('sum_received'))
                  if isinstance(b, dict) and 'jitter_ms' in b), {})
        return {'target': target, 'ms': s.get('jitter_ms')}

    def _m_position(self, node, kind, ctx):
        p = self._xyz_of(node)
        return None if p is None else {'x': p[0], 'y': p[1], 'z': p[2]}

    def _m_ip(self, node, kind, ctx):
        data = parse_ip_addr(self._cmd(node, ['ip', '-j', 'addr', 'show']))
        data.pop('lo', None)
        return data

    def _m_interfaces(self, node, kind, ctx):
        return dict((n, {'up': v['up'], 'mac': v['mac'],
                         'rx_bytes': v['rx_bytes'], 'tx_bytes': v['tx_bytes']})
                    for n, v in self._links(node, ctx).items())

    def _m_traffic(self, node, kind, ctx):
        a = self._links(node, ctx)
        t0 = time.time()
        self._sleep(TRAFFIC_SAMPLE_S)
        b = self._links(node, ctx, key='links2')
        dt = max(time.time() - t0, TRAFFIC_SAMPLE_S)
        tot = dict.fromkeys(('rx_bytes', 'tx_bytes', 'rx_packets',
                             'tx_packets'), 0)
        for n in b:
            if n in a:
                for k in tot:
                    tot[k] += max(0, b[n][k] - a[n][k])
        return {'rx_bps': round(8 * tot['rx_bytes'] / dt, 1),
                'tx_bps': round(8 * tot['tx_bytes'] / dt, 1),
                'rx_pps': round(tot['rx_packets'] / dt, 2),
                'tx_pps': round(tot['tx_packets'] / dt, 2)}

    # ------------------------------------------------------ AP kinds ----
    def _m_clients(self, node, kind, ctx):
        w = self._wlan(node)
        dump = parse_station_dump(self._cmd(
            node, ['iw', 'dev', w.name, 'station', 'dump']))
        owners = self._mac_owner()
        names = sorted(owners.get(s['mac'], s['mac']) for s in dump)
        return {'count': len(names), 'stations': names}

    def _m_channel(self, node, kind, ctx):
        st = self._ap_status(node, ctx)
        w = self._wlan(node)
        ch = int(st.get('channel') or w.channel)
        return {'channel': ch, 'freq_mhz': self._ap_freq(node, ctx),
                'band': band_of_channel(ch)}

    def _m_txpower(self, node, kind, ctx):
        w = self._wlan(node)
        out = self._cmd(node, ['iw', 'dev', w.name, 'info'])
        m = re.search(r'txpower ([-\d.]+) dBm', out)
        return {'dbm': float(m.group(1)) if m else
                num(getattr(w, 'txpower', None))}

    def _survey(self, node, ctx):
        w = self._wlan(node)
        freq = self._ap_freq(node, ctx)
        return self._cached(ctx, 'survey', lambda: parse_survey(self._cmd(
            node, ['iw', 'dev', w.name, 'survey', 'dump']), freq))

    def _m_noise(self, node, kind, ctx):
        return {'dbm': self._survey(node, ctx)[0]}

    def _m_airtime(self, node, kind, ctx):
        return {'busy_pct': self._survey(node, ctx)[1]}

    def _m_controller(self, node, kind, ctx):
        ctrls = self._bridge_controllers(ctx).get(node.name)
        if ctrls is None:
            raise MeasureError('%s is not an Open vSwitch bridge' % node.name)
        return {'targets': [t for t, _ in ctrls],
                'connected': any(c for _, c in ctrls)}

    def _m_flows(self, node, kind, ctx):
        if kind == 'controller':
            rules = []
            for br in self._m_connections(node, kind, ctx)['switches']:
                sw, _ = self.node(br)
                rules += ['%s: %s' % (br, r) for r in self._flows(sw)]
            return {'count': len(rules), 'rules': rules}
        if not self._is_ovs(node):
            raise MeasureError('%s is not an Open vSwitch bridge' % node.name)
        rules = self._flows(node)
        return {'count': len(rules), 'rules': rules}

    # -------------------------------------------------- switch kinds ----
    def _m_ports(self, node, kind, ctx):
        if not self._is_ovs(node):
            raise MeasureError('%s is not an Open vSwitch bridge' % node.name)
        names = [p for p in self._ovs(node, 'ovs-vsctl', 'list-ports',
                                      node.name).split() if p]
        rows = json.loads(self._ovs(node, 'ovs-vsctl', '--format=json',
                                    '--columns=name,tag,trunks', 'list',
                                    'port'))['data']
        vlans = {}
        for name, tag, trunks in rows:
            t = tag if isinstance(tag, int) else None
            tr = trunks[1] if isinstance(trunks, list) and \
                trunks[0] == 'set' else [trunks]
            tr = [x for x in tr if isinstance(x, int)]
            vlans[name] = tr if tr else t
        links = parse_ip_link(self._ovs(node, 'ip', '-j', '-s', 'link', 'show'))
        return dict((p, {'vlan': vlans.get(p),
                         'rx_bytes': links.get(p, {}).get('rx_bytes', 0),
                         'tx_bytes': links.get(p, {}).get('tx_bytes', 0)})
                    for p in names)

    # ---------------------------------------------- router / host kinds ----
    def _m_routes(self, node, kind, ctx):
        return {'lines': [l.strip() for l in self._cmd(
            node, ['ip', 'route', 'show']).splitlines() if l.strip()]}

    def _m_firewall(self, node, kind, ctx):
        out = self._cmd(node, ['iptables', '-w', '-S'])
        default = 'accept'
        rules = []
        for line in out.splitlines():
            if line.startswith('-P FORWARD'):
                default = line.split()[-1].lower()
            elif line.startswith('-A'):
                rules.append(line)
        lists = getattr(self, 'ip_lists', {}).get(node.name) or {}
        return {'default': default, 'rules': rules,
                'banned': list(lists.get('banned', [])),
                'allowed': list(lists.get('allowed', []))}

    def _lease_sources(self, node):
        """[(software, path)]: registered files plus the lease files of DHCP
        servers running in the node's network namespace."""
        found = list(self.lease_files.get(node.name, []))
        try:
            mine = os.readlink('/proc/%d/ns/net' % node.pid)
        except (OSError, TypeError):
            mine = None
        if mine:
            for pid, (_, argv) in self._processes().items():
                if not argv:
                    continue
                prog = os.path.basename(argv[0])
                if prog not in ('dnsmasq', 'dhcpd'):
                    continue
                try:
                    if os.readlink('/proc/%d/ns/net' % pid) != mine:
                        continue
                except OSError:
                    continue
                if prog == 'dnsmasq':
                    path = '/var/lib/misc/dnsmasq.leases'
                    for i, a in enumerate(argv):
                        if a.startswith('--dhcp-leasefile='):
                            path = a.split('=', 1)[1]
                        elif a in ('-l', '--dhcp-leasefile') and \
                                i + 1 < len(argv):
                            path = argv[i + 1]
                    found.append(('dnsmasq', path))
                else:
                    path = '/var/lib/dhcp/dhcpd.leases'
                    if '-lf' in argv and argv.index('-lf') + 1 < len(argv):
                        path = argv[argv.index('-lf') + 1]
                    found.append(('isc-dhcpd', path))
        seen, out = set(), []
        for s in found:
            if s not in seen:
                seen.add(s)
                out.append(s)
        return out

    def _m_dhcp_leases(self, node, kind, ctx):
        leases = []
        for software, path in self._lease_sources(node):
            parser = LEASE_PARSERS.get(software)
            if parser is None:
                continue
            try:
                with open(path) as fh:
                    leases += parser(fh.read())
            except OSError:
                continue
        return {'leases': leases}

    def _m_services(self, node, kind, ctx):
        return {'listening': parse_listening(self._cmd(node, ['ss', '-Hltnu']))}

    # ---------------------------------------------- controller kinds ----
    def _m_connections(self, node, kind, ctx):
        ip = getattr(node, 'ip', None) or '127.0.0.1'
        port = getattr(node, 'port', None)
        single = len(self._groups()['controller']) == 1
        out = []
        for br, ctrls in sorted(self._bridge_controllers(ctx).items()):
            for target, connected in ctrls:
                ok = target.endswith(':%s:%s' % (ip, port)) if port else True
                if connected and (ok or single):        # one controller: all
                    out.append(br)
                    break
        return {'switches': out}
