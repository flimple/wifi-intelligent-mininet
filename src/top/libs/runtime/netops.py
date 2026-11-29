"""Network operations of the simulator API (D1 task 3).

refresh_network, force_connect / force_disconnect, ban / allow IP lists,
run_commands, set_channel / set_band. Every change ends with a refresh, as
the user asked.

Nothing here types into a node's shell except force_connect and the
re-association after a band change (Mininet-WiFi's setAssociation): every
other command runs through node.pexec() (mnexec into the node's namespace,
its own process) or ovs-ofctl in the root namespace, so a busy Mininet CLI
never mixes output with an API call.

IP lists:
- OVS APs and switches (root namespace): OpenFlow rules tagged with
  COOKIE, above any controller rule. Banned = drop, both directions. A
  non-empty whitelist lets IP traffic from / to its entries through
  (NORMAL forwarding), DHCP too, and drops other IP; ARP is never touched.
- Routers, hosts, stations (own namespace): the iptables chain CHAIN,
  jumped to first from INPUT, OUTPUT and FORWARD, with the same meaning.
"""
import ipaddress
import os
import signal
import subprocess
import time

try:
    from ..walls import wall_contains_point
    from ..simapi.errors import ApiError, E_FAILED, NoDevice, NotSupported
except ImportError:                     # libs/ on sys.path
    from walls import wall_contains_point
    from simapi.errors import ApiError, E_FAILED, NoDevice, NotSupported

COOKIE = '0x57494d'                     # "WIM": our OpenFlow rules
CHAIN = 'WIM-LISTS'
PRIO_BAN, PRIO_DHCP, PRIO_ALLOW, PRIO_DENY = 65000, 64900, 64800, 64700
TRAFFIC_PROGRAMS = ('ping', 'ping6', 'iperf', 'iperf3', 'hping3', 'fping',
                    'arping', 'nping', 'curl', 'wget', 'tcpreplay')
SERVER_FLAGS = ('-s', '--server', '-D', '--daemon')
CHANNELS = {'2.4': (1, 6, 11),                 # set_band picks from these
            '5': (36, 40, 44, 48)}
VALID_CHANNELS = {'2.4': tuple(range(1, 14)),
                  '5': tuple(range(36, 65, 4)) + tuple(range(100, 145, 4)) +
                  tuple(range(149, 166, 4))}
OF_ALL = 'OpenFlow10,OpenFlow11,OpenFlow12,OpenFlow13,OpenFlow14,OpenFlow15'
CONNECT_WAIT_S = 8.0
LIST_KINDS = ('banned', 'allowed')


def band_of_mode(mode):
    """Band Mininet-WiFi derives from an interface mode (frequency.py):
    a, n, ac, ax5 -> 5 GHz; ax, be -> 6 GHz; anything else (g, b, n2...) 2.4."""
    mode = str(mode or 'g')
    if mode in ('a', 'n', 'ac', 'ax5'):
        return '5'
    if mode in ('ax', 'be'):
        return '6'
    return '2.4'


def band_of_channel(channel):
    c = int(channel)
    if 1 <= c <= 14:
        return '2.4'
    if 36 <= c <= 185:
        return '5'
    return None


def freq_ghz(channel):
    c = int(channel)
    if c == 14:
        return 2.484
    if 1 <= c <= 13:
        return round(2.407 + 0.005 * c, 3)
    return round(5.0 + 0.005 * c, 3)


def mode_for_band(mode, band):
    """The mode to give an AP moved to another band."""
    n = 'n' in str(mode or '')
    if band == '5':
        return 'n' if n else 'a'
    return 'n2' if n else 'g'


def norm_ip(ip):
    """'10.0.0.1' or '10.0.0.0/24' as a canonical string (ValueError if not)."""
    net = ipaddress.ip_network(str(ip).strip(), strict=False)
    if net.prefixlen == net.max_prefixlen:
        return str(net.network_address)
    return str(net)


def _proc_table():
    """{pid: (ppid, argv)} of every process (Linux /proc)."""
    table = {}
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        try:
            with open('/proc/%s/stat' % name) as fh:
                stat = fh.read()
            with open('/proc/%s/cmdline' % name, 'rb') as fh:
                argv = [a.decode(errors='replace')
                        for a in fh.read().split(b'\0') if a]
        except OSError:
            continue
        ppid = int(stat.rsplit(')', 1)[1].split()[1])
        table[int(name)] = (ppid, argv)
    return table


class NetOps(object):
    """Mixin of runtime.Runtime: needs self.net, self.node(), self._groups(),
    self._xyz_of(), self.check_idle(), self.walls(), self._entries."""

    NETOPS_API = ('refresh_network', 'force_connect', 'force_disconnect',
                  'ban_ip', 'unban_ip', 'allow_ip', 'disallow_ip',
                  'get_ip_list', 'run_commands', 'set_channel', 'set_band')
    NETOPS_DIRECT = ('get_ip_list',)

    def _init_netops(self):
        self.ip_lists = {}              # device -> {'banned': [], 'allowed': []}
        self.forced_off = set()         # stations force_disconnect()ed
        self.refresh_hooks = []         # fn() -> [names stopped] (routines)
        self.refresh_done_hooks = []    # fn() after a refresh (resume)
        self.last_refresh = None
        for fw in self.data.get('firewalls') or []:
            name = fw.get('node') if isinstance(fw, dict) else None
            if name:
                self._lists(name).update(
                    banned=self._norm_all(fw.get('banned')),
                    allowed=self._norm_all(fw.get('allowed')))
        for name, entry in self._entries.items():
            fw = (entry.get('x') or {}).get('firewall') or {}
            if fw.get('banned') or fw.get('allowed'):
                self._lists(name).update(
                    banned=self._norm_all(fw.get('banned')),
                    allowed=self._norm_all(fw.get('allowed')))

    # ------------------------------------------------- system access ----
    # Small seams so the unit tests can replace the system.
    def _pexec(self, node, argv, timeout=30, cwd=None):
        """(out, err, code) of argv run in the node's namespace, without its
        shell. Root-namespace nodes (OVS) run it in the root namespace."""
        popen = node.popen(argv, stdin=subprocess.DEVNULL, cwd=cwd)
        try:
            out, err = popen.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            popen.kill()
            out, err = popen.communicate()
            return (_text(out), _text(err) + '\n[timed out after %ss]' % timeout,
                    -9)
        return _text(out), _text(err), popen.returncode

    def _run(self, argv, timeout=15):
        """(out, err, code) of argv in the root namespace."""
        try:
            p = subprocess.run(argv, capture_output=True, text=True,
                               timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            return '', str(e), -1
        return p.stdout, p.stderr, p.returncode

    def _processes(self):
        return _proc_table()

    def _kill(self, pid, sig=signal.SIGTERM):
        try:
            os.kill(pid, sig)
            return True
        except OSError:
            return False

    @staticmethod
    def _sleep(s):
        time.sleep(s)

    # ---------------------------------------------------------- helpers ----
    def _lists(self, device):
        return self.ip_lists.setdefault(device, {'banned': [], 'allowed': []})

    @staticmethod
    def _norm_all(ips):
        out = []
        for ip in ips or []:
            try:
                n = norm_ip(ip)
            except ValueError:
                continue
            if n not in out:
                out.append(n)
        return out

    @staticmethod
    def _wintf(node, ssid=None):
        wintfs = list((getattr(node, 'wintfs', None) or {}).values())
        if not wintfs:
            return None
        if ssid is None:
            return wintfs[0]
        for w in wintfs:
            if str(getattr(w, 'ssid', '')) == str(ssid):
                return w
        return None

    @staticmethod
    def _assoc_intf(intf):
        a = getattr(intf, 'associatedTo', None)
        return None if isinstance(a, str) else a

    @staticmethod
    def _is_ovs(node):
        return 'ovs' in type(node).__name__.lower() or \
            hasattr(node, 'vsctl')

    def _in_namespace(self, node):
        return bool(getattr(node, 'inNamespace', True)) and \
            not self._is_ovs(node)

    def _distance(self, a, b):
        pa, pb = self._xyz_of(a), self._xyz_of(b)
        if pa is None or pb is None:
            return None
        return sum((pa[i] - pb[i]) ** 2 for i in range(3)) ** 0.5

    def _wpa_socket(self, intf):
        return os.path.exists('/var/run/wpa_supplicant/%s' % intf.name)

    # ---------------------------------------------------------- refresh ----
    def refresh_network(self):
        """Stop ongoing traffic (ping / iperf ... running in any node, iperf
        servers kept; routines paused), re-apply the IP lists, re-check every
        association and fix the impossible ones (a station associated with
        an AP out of its range is disconnected, as Mininet-WiFi does when it
        moves). {"stopped": [...], "problems": [{"device", "problem"}],
        "fixed": [{"device", "action"}]}."""
        return self._refresh(reapply=True)

    def _refresh(self, reapply=True):
        stopped = self._stop_traffic()
        for hook in list(self.refresh_hooks):
            try:
                stopped += ['routine:%s' % n for n in hook() or []]
            except Exception as e:
                stopped.append('routine hook failed: %s' % e)
        problems, fixed = [], []
        for device in sorted(self.ip_lists) if reapply else ():
            try:
                self._apply_lists(device)
            except ApiError as e:
                problems.append({'device': device, 'problem': e.message})
        groups = self._groups()
        aps = groups['ap']
        for sta in groups['station']:
            self._check_station(sta, aps, problems, fixed)
        self._check_ips(groups, problems)
        for ap in aps:
            for w in (getattr(ap, 'wintfs', None) or {}).values():
                ch = getattr(w, 'channel', None)
                try:
                    band = band_of_channel(ch)
                except (TypeError, ValueError):
                    band = None
                mband = band_of_mode(getattr(w, 'mode', 'g'))
                if band is not None and band != mband:
                    problems.append({'device': ap.name, 'problem':
                                     'channel %s (%s GHz) does not match mode '
                                     '%s (%s GHz)' % (ch, band, w.mode, mband)})
        for hook in list(self.refresh_done_hooks):
            try:
                hook()
            except Exception as e:
                problems.append({'device': '-', 'problem':
                                 'resume after refresh failed: %s' % e})
        self.last_refresh = {'stopped': stopped, 'problems': problems,
                             'fixed': fixed, 'time': time.time()}
        return {'stopped': stopped, 'problems': problems, 'fixed': fixed}

    def _stop_traffic(self):
        """Kill traffic programs started from a node's shell (CLI commands,
        xterms, & jobs). Returns "node:program(pid)" for each."""
        stopped = []
        for proc in list(getattr(self, '_spawned', [])):   # API's iperf servers
            try:
                proc.kill()
                stopped.append('api:iperf3(%s)' % getattr(proc, 'pid', '?'))
            except Exception:
                pass
        table = self._processes()
        children = {}
        for pid, (ppid, _) in table.items():
            children.setdefault(ppid, []).append(pid)
        seen = set()
        for nodes in self._groups().values():
            for node in nodes:
                root = getattr(node, 'pid', None)
                if not root or root in seen:
                    continue
                seen.add(root)
                todo = list(children.get(root, []))
                while todo:
                    pid = todo.pop()
                    todo += children.get(pid, [])
                    argv = table.get(pid, (0, []))[1]
                    if not argv:
                        continue
                    prog = os.path.basename(argv[0])
                    if prog not in TRAFFIC_PROGRAMS:
                        continue
                    if prog.startswith('iperf') and \
                            any(a in SERVER_FLAGS for a in argv[1:]):
                        continue
                    if self._kill(pid):
                        stopped.append('%s:%s(%d)' % (node.name, prog, pid))
        return stopped

    def _check_station(self, sta, aps, problems, fixed):
        p = self._xyz_of(sta)
        if p is not None:
            for w in self.walls() or []:
                if wall_contains_point(w, p):
                    problems.append({'device': sta.name, 'problem':
                                     'inside wall %s' % w.get('name')})
        for intf in (getattr(sta, 'wintfs', None) or {}).values():
            ap_intf = self._assoc_intf(intf)
            if ap_intf is not None:
                ap = getattr(ap_intf, 'node', None)
                d = self._distance(sta, ap) if ap is not None else None
                rng = float(getattr(ap_intf, 'range', 0) or 0)
                if d is not None and rng and d > rng:
                    problems.append({'device': sta.name, 'problem':
                                     'associated with %s at %.1f m, beyond '
                                     'its %g m range' % (ap.name, d, rng)})
                    self._disconnect_intf(sta, intf, ap_intf)
                    fixed.append({'device': sta.name,
                                  'action': 'disconnected from %s' % ap.name})
                continue
            if sta.name in self.forced_off:
                continue
            ssid = getattr(intf, 'ssid', None)
            for ap in aps:
                ap_intf = self._wintf(ap)
                if ap_intf is None or (ssid and str(ap_intf.ssid) != str(ssid)):
                    continue
                d = self._distance(sta, ap)
                rng = float(getattr(ap_intf, 'range', 0) or 0)
                if d is not None and rng and d <= rng:
                    problems.append({'device': sta.name, 'problem':
                                     'not connected although %s is in range '
                                     '(%.1f m)' % (ap.name, d)})
                    break

    def _check_ips(self, groups, problems):
        owners = {}
        for kind in ('station', 'host', 'router'):
            for node in groups[kind]:
                for intf in self._intfs(node):
                    ip = getattr(intf, 'ip', None)
                    if ip and str(intf.name) != 'lo':
                        owners.setdefault(str(ip), set()).add(node.name)
        for ip, names in sorted(owners.items()):
            if len(names) > 1:
                for n in sorted(names):
                    problems.append({'device': n, 'problem':
                                     'IP %s is also used by %s' % (
                                         ip, ', '.join(sorted(names - {n})))})

    # --------------------------------------------------- associations ----
    def _disconnect_intf(self, sta, intf, ap_intf, stay=False):
        if stay and self._wpa_socket(intf):  # stop wpa_supplicant retrying
            self._pexec(sta, ['wpa_cli', '-i', intf.name, 'disconnect'])
        self._pexec(sta, ['iw', 'dev', intf.name, 'disconnect'])
        if ap_intf is not None and hasattr(intf, 'setDisconnected'):
            intf.setDisconnected(ap_intf)
        else:
            intf.associatedTo = None
            stations = getattr(ap_intf, 'associatedStations', None)
            if stations is not None and intf in stations:
                stations.remove(intf)

    def _link(self, sta, intf):
        """(bssid, freq MHz) the station's radio is connected to, or
        (None, None)."""
        out, _, _ = self._pexec(sta, ['iw', 'dev', intf.name, 'link'])
        bssid = freq = None
        for line in out.splitlines():
            line = line.strip()
            if line.startswith('Connected to '):
                bssid = line.split()[2].lower()
            elif line.startswith('freq:'):
                try:
                    freq = int(float(line.split()[1]))
                except (IndexError, ValueError):
                    pass
        return bssid, freq

    def _linked_bssid(self, sta, intf):
        return self._link(sta, intf)[0]

    def _reassociate(self, apn, ap_intf, clients, only_stale=False):
        """Associate clients with the AP again after its channel changed.
        only_stale: skip the ones whose radio already followed. Returns the
        names that did not come back."""
        want = int(round(freq_ghz(ap_intf.channel) * 1000))
        mac = str(getattr(ap_intf, 'mac', '') or '').lower()
        lost = []
        for sta in clients:
            if sta.name in self.forced_off:
                continue
            intf = self._wintf(sta)
            if only_stale:
                bssid, freq = self._link(sta, intf)
                if bssid == mac and freq == want:
                    continue
            if getattr(sta, 'waiting', False):
                lost.append(sta.name)
                continue
            self._disconnect_intf(sta, intf, self._assoc_intf(intf))
            try:
                sta.setAssociation(apn, intf=intf.name)
            except Exception as e:
                print('*** simapi: %s did not re-associate (%s)' % (sta.name, e))
            for attempt in range(int(CONNECT_WAIT_S / 0.5) + 1):
                if self._linked_bssid(sta, intf) == mac:
                    break
                self._sleep(0.5)
            else:
                lost.append(sta.name)
        return lost

    def force_connect(self, station, ap, ssid=None):
        """Associate a station with an AP now (and keep Mininet-WiFi's
        bookkeeping in step). Refused when the AP is out of range. True when
        the station's radio reports the AP's BSSID."""
        sta, _ = self.node(station, ('station',))
        apn, _ = self.node(ap, ('ap',))
        ap_intf = self._wintf(apn, ssid)
        if ap_intf is None:
            raise NoDevice('%s/%s' % (ap, ssid), 'SSID')
        intf = self._wintf(sta)
        if intf is None:
            raise NotSupported('%s has no wireless interface' % station)
        d = self._distance(sta, apn)
        rng = float(getattr(ap_intf, 'range', 0) or 0)
        if d is not None and rng and d > rng:
            raise ApiError(E_FAILED, '%s is out of range of %s (%.1f m > '
                           '%g m)' % (station, ap, d, rng),
                           {'distance_m': d, 'range_m': rng})
        self.check_idle([sta, apn])
        self.forced_off.discard(sta.name)
        if self._wpa_socket(intf):
            self._pexec(sta, ['wpa_cli', '-i', intf.name, 'reconnect'])
        if self._assoc_intf(intf) is not ap_intf:
            sta.setAssociation(apn, intf=intf.name)
        mac = str(getattr(ap_intf, 'mac', '') or '').lower()
        ok = False
        for attempt in range(int(CONNECT_WAIT_S / 0.5) + 1):
            bssid = self._linked_bssid(sta, intf)
            if bssid and (not mac or bssid == mac):
                ok = True
                break
            self._sleep(0.5)
        self.refresh_network()
        return ok

    def force_disconnect(self, station):
        """Disconnect a station; it stays off (also with WPA) until
        force_connect() or until Mininet-WiFi re-associates it after a move."""
        sta, _ = self.node(station, ('station',))
        was = False
        for intf in (getattr(sta, 'wintfs', None) or {}).values():
            ap_intf = self._assoc_intf(intf)
            was = was or ap_intf is not None
            self._disconnect_intf(sta, intf, ap_intf, stay=True)
        self.forced_off.add(sta.name)
        self.refresh_network()
        return was

    # --------------------------------------------------------- IP lists ----
    def _list_change(self, device, ip, which, add):
        node, _ = self.node(device)
        try:
            ip = norm_ip(ip)
        except ValueError:
            raise ApiError(-32602, 'not an IP address or network: %r' % ip)
        lst = self._lists(node.name)[which]
        if add and ip not in lst:
            lst.append(ip)
        elif not add and ip in lst:
            lst.remove(ip)
        self._apply_lists(node.name)          # errors reach the caller
        self._refresh(reapply=False)
        return list(lst)

    def ban_ip(self, device, ip):
        """Add to the device's ban list (dropped both ways); the whole list."""
        return self._list_change(device, ip, 'banned', True)

    def unban_ip(self, device, ip):
        return self._list_change(device, ip, 'banned', False)

    def allow_ip(self, device, ip):
        """Add to the whitelist (a non-empty whitelist drops all other IP
        traffic through the device; ARP and DHCP still pass)."""
        return self._list_change(device, ip, 'allowed', True)

    def disallow_ip(self, device, ip):
        return self._list_change(device, ip, 'allowed', False)

    def get_ip_list(self, device, which):
        """which: "banned" | "allowed"."""
        node, _ = self.node(device)
        if which not in LIST_KINDS:
            raise ApiError(-32602, 'which must be "banned" or "allowed"')
        return list(self.ip_lists.get(node.name, {}).get(which, []))

    def _apply_lists(self, device):
        node, kind = self.node(device)
        lists = self._lists(node.name)
        if self._is_ovs(node):
            return self._apply_ovs(node, lists)
        if kind in ('switch', 'ap'):
            raise NotSupported('%s is not an Open vSwitch device: IP lists '
                               'need OVS or a namespace' % device)
        return self._apply_iptables(node, lists)

    def _ofctl(self, node, *args):
        protos = getattr(node, 'protocols', None) or OF_ALL
        out, err, code = self._run(['ovs-ofctl', '-O', str(protos)] +
                                   list(args))
        if code != 0:
            raise ApiError(E_FAILED, 'ovs-ofctl %s on %s failed: %s' % (
                args[0], node.name, (err or out).strip()))
        return out

    def _apply_ovs(self, node, lists):
        br = node.name
        self._ofctl(node, 'del-flows', br, 'cookie=%s/-1' % COOKIE)
        flows = []
        for ip in lists['banned']:
            for field in ('nw_src', 'nw_dst'):
                flows.append('priority=%d,ip,%s=%s,actions=drop'
                             % (PRIO_BAN, field, ip))
        if lists['allowed']:
            for port in (67, 68):
                flows.append('priority=%d,udp,tp_dst=%d,actions=NORMAL'
                             % (PRIO_DHCP, port))
            for ip in lists['allowed']:
                for field in ('nw_src', 'nw_dst'):
                    flows.append('priority=%d,ip,%s=%s,actions=NORMAL'
                                 % (PRIO_ALLOW, field, ip))
            flows.append('priority=%d,ip,actions=drop' % PRIO_DENY)
        for f in flows:
            self._ofctl(node, 'add-flow', br, 'cookie=%s,%s' % (COOKIE, f))
        return len(flows)

    def _ipt(self, node, *args, check=True):
        out, err, code = self._pexec(node, ['iptables', '-w'] + list(args))
        if check and code != 0:
            raise ApiError(E_FAILED, 'iptables %s on %s failed: %s' % (
                ' '.join(args), node.name, (err or out).strip()))
        return code

    def _apply_iptables(self, node, lists):
        self._ipt(node, '-N', CHAIN, check=False)       # exists: fine
        self._ipt(node, '-F', CHAIN)
        for hook in ('INPUT', 'OUTPUT', 'FORWARD'):
            if self._ipt(node, '-C', hook, '-j', CHAIN, check=False) != 0:
                self._ipt(node, '-I', hook, '1', '-j', CHAIN)
        rules = []
        for ip in lists['banned']:
            rules += [['-s', ip, '-j', 'DROP'], ['-d', ip, '-j', 'DROP']]
        if lists['allowed']:
            rules += [['-i', 'lo', '-j', 'RETURN'], ['-o', 'lo', '-j', 'RETURN'],
                      ['-p', 'udp', '--dport', '67:68', '-j', 'RETURN']]
            for ip in lists['allowed']:
                rules += [['-s', ip, '-j', 'RETURN'], ['-d', ip, '-j', 'RETURN']]
            rules.append(['-j', 'DROP'])
        for r in rules:
            self._ipt(node, '-A', CHAIN, *r)
        return len(rules)

    # --------------------------------------------------------- commands ----
    def run_commands(self, device, commands, timeout_s=30):
        """Run shell lines in a device's namespace (each line on its own,
        like a preplanned command; not in the Mininet CLI's shell, so a busy
        CLI does not matter). Returns one output (stdout + stderr) per line.
        A line still running after timeout_s is killed."""
        node, _ = self.node(device)
        if isinstance(commands, str):
            commands = [commands]
        outs = []
        for line in commands:
            out, err, code = self._pexec(node, ['sh', '-c', str(line)],
                                         timeout=float(timeout_s))
            text = out + (err if err else '')
            if code not in (0, None) and not text.strip():
                text = '[exit %s]' % code
            outs.append(text.rstrip('\n'))
        return outs

    # -------------------------------------------------- channel / band ----
    def _hostapd_status(self, ap, intf):
        out, _, code = self._pexec(ap, ['hostapd_cli', '-i', intf.name,
                                        'status'])
        status = {}
        for line in out.splitlines():
            k, _, v = line.partition('=')
            status[k.strip()] = v.strip()
        return status if code == 0 else {}

    def _follow(self, ap_intf):
        """Associated stations take the AP's new channel in Mininet-WiFi's
        bookkeeping (the radios follow the channel switch announcement)."""
        for s in list(getattr(ap_intf, 'associatedStations', None) or []):
            s.channel, s.freq = ap_intf.channel, ap_intf.freq
            if hasattr(s, 'mode'):
                s.mode = ap_intf.mode

    def set_channel(self, ap, channel):
        """Switch an AP to another channel of its band (hostapd channel
        switch announcement; clients follow). Another band: set_band()."""
        apn, _ = self.node(ap, ('ap',))
        intf = self._wintf(apn)
        if intf is None:
            raise NotSupported('%s has no wireless interface' % ap)
        channel = int(channel)
        band = band_of_mode(getattr(intf, 'mode', 'g'))
        if channel not in VALID_CHANNELS.get(band, ()):
            raise ApiError(-32602, 'channel %d is not a %s GHz channel of '
                           'mode %s: use set_band() to change band'
                           % (channel, band, intf.mode))
        if int(getattr(intf, 'channel', 0) or 0) == channel:
            self.refresh_network()
            return True
        old = (intf.channel, intf.freq)
        clients = [s.node for s in list(getattr(intf, 'associatedStations',
                                                None) or [])
                   if getattr(s, 'node', None) is not None]
        apn.setChannel(channel, intf=intf.name)   # hostapd_cli chan_switch
        want = int(round(freq_ghz(channel) * 1000))
        ok = self._wait_freq(apn, intf, want)
        if not ok:                               # no CSA: restart hostapd
            ok = self._restart_hostapd(apn, intf, channel, intf.mode)
        if ok:
            intf.channel, intf.freq = channel, freq_ghz(channel)
            self._follow(intf)
            # mac80211_hwsim stations do not always follow the channel switch
            # announcement: associate the ones left behind again.
            self._reassociate(apn, intf, clients, only_stale=True)
        else:
            intf.channel, intf.freq = old
        self.refresh_network()
        return ok

    def _wait_freq(self, ap, intf, want_mhz, timeout=4.0):
        for attempt in range(int(timeout / 0.4) + 1):
            st = self._hostapd_status(ap, intf)
            if st.get('freq') == str(want_mhz) and st.get('state') in (
                    None, 'ENABLED'):
                return True
            self._sleep(0.4)
        return False

    def set_band(self, ap, band):
        """Move an AP to the 2.4 or 5 GHz band, on the channel of that band
        the fewest other APs use. Its clients re-associate. True when
        hostapd runs on the new channel."""
        band = str(band).replace(' GHz', '').strip()
        band = {'2': '2.4', '2.4g': '2.4', '5g': '5'}.get(band.lower(), band)
        if band not in CHANNELS:
            raise ApiError(-32602, 'band must be "2.4" or "5"')
        apn, _ = self.node(ap, ('ap',))
        intf = self._wintf(apn)
        if intf is None:
            raise NotSupported('%s has no wireless interface' % ap)
        if band_of_mode(intf.mode) == band:
            self.refresh_network()
            return True
        used = {}
        for other in self._groups()['ap']:
            if other is apn:
                continue
            for w in (getattr(other, 'wintfs', None) or {}).values():
                try:
                    used[int(w.channel)] = used.get(int(w.channel), 0) + 1
                except (TypeError, ValueError):
                    pass
        choices = CHANNELS[band]
        channel = min(choices, key=lambda c: (used.get(c, 0),
                                               choices.index(c)))
        clients = [s.node for s in list(getattr(intf, 'associatedStations',
                                                None) or [])
                   if getattr(s, 'node', None) is not None]
        self.check_idle(clients)
        mode = mode_for_band(intf.mode, band)
        old = (intf.channel, intf.freq, intf.mode)
        ok = self._restart_hostapd(apn, intf, channel, mode)
        if not ok:
            intf.channel, intf.freq, intf.mode = old
            self.refresh_network()
            return False
        intf.channel, intf.freq, intf.mode = channel, freq_ghz(channel), mode
        self._reassociate(apn, intf, clients)   # dropped by the restart
        self.refresh_network()
        return ok

    def _apconf(self, ap, intf):
        name = 'mn%d_%s-wlan%d.apconf' % (os.getpid(), ap.name,
                                          int(getattr(intf, 'id', 0)) + 1)
        dirs = []
        try:
            dirs.append(os.readlink('/proc/%d/cwd' % ap.pid))
        except (OSError, TypeError, AttributeError):
            pass
        dirs.append(os.getcwd())
        for d in dirs:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
        raise NotSupported('hostapd configuration of %s not found (%s)'
                           % (ap.name, name))

    def _restart_hostapd(self, ap, intf, channel, mode):
        """Edit the AP's hostapd file (channel, hw_mode, country) and start
        hostapd again on it."""
        conf = self._apconf(ap, intf)
        with open(conf) as fh:
            lines = fh.read().splitlines()
        hw = 'a' if band_of_mode(mode) == '5' else 'g'
        cc = getattr(intf, 'country_code', None) or 'US'
        keep = [l for l in lines if not l.startswith(
            ('channel=', 'hw_mode=', 'country_code='))]
        keep += ['channel=%d' % channel, 'hw_mode=%s' % hw]
        if hw == 'a':
            keep.append('country_code=%s' % cc)
            self._pexec(ap, ['iw', 'reg', 'set', cc])
        with open(conf, 'w') as fh:
            fh.write('\n'.join(keep) + '\n')
        base = os.path.basename(conf)
        for pid, (_, argv) in self._processes().items():
            if argv and os.path.basename(argv[0]) == 'hostapd' and \
                    any(os.path.basename(a) == base for a in argv[1:]):
                self._kill(pid)
        for _ in range(20):                       # its socket goes away
            if not os.path.exists('/var/run/hostapd/%s' % intf.name):
                break
            self._sleep(0.2)
        flags = str((getattr(ap, 'params', None) or {})
                    .get('hostapd_flags', '') or '').split()
        out, err, code = self._pexec(ap, ['hostapd', '-B', conf] + flags,
                                     cwd=os.path.dirname(conf))
        if code != 0:
            print('*** simapi: hostapd restart on %s failed: %s'
                  % (ap.name, (err or out).strip()))
            return False
        return self._wait_freq(ap, intf,
                               int(round(freq_ghz(channel) * 1000)), 8.0)


def _text(b):
    if b is None:
        return ''
    return b.decode(errors='replace') if isinstance(b, bytes) else str(b)
