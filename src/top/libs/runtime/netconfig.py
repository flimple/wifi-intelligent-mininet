"""The topology's new sections applied at run time (D1 tasks 6 and 7).

    cfg = apply_sections(net, nd)       # build_network calls it; net.stop() undoes it

Order: SSIDs + security (hostapd, FreeRADIUS) -> switch / AP port VLANs ->
router VLAN interfaces -> DHCP servers -> firewalls + IP lists -> station
credentials and DHCP leases -> preplanned commands.

Everything that writes a config is a pure function (tested without root);
NetConfig only runs them through the Runtime's system seams (_pexec, _run,
_processes, _kill), so tests replace the system the same way as netops.

Security
- open / wpa2-psk / wpa3-sae / wpa2-wpa3 / wpa2-enterprise / wpa3-enterprise
  per SSID; the first SSID of an AP is its radio's main BSS, the others
  extra BSSes (hostapd "bss=") on the same radio, each on its VLAN's port.
- Enterprise, internal: hostapd's own EAP server (PEAP / TTLS, MSCHAPv2).
  Its user file holds only the accounts authdb.decide() allows on that
  SSID; a watcher rewrites it when the auth DB changes and sends hostapd a
  SIGHUP, so decisions follow the database at run time.
- Enterprise, freeradius: FreeRADIUS in the service's host, reached from
  hostapd (root namespace) through a veth pair; every login runs
  authdb.py through rlm_exec, so nothing is baked in.
"""
import ipaddress
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

try:
    from .. import authdb as _authdb
except ImportError:                     # libs/ on sys.path
    import authdb as _authdb

LIBS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FW_CHAIN = 'WIM-FW'
RADIUS_NET = ('10.254.254.1', '10.254.254.2')   # hostapd side, RADIUS side
RADIUS_LINK = ('wim-rad0', 'wim-rad1')
PSK = ('wpa2-psk', 'wpa3-sae', 'wpa2-wpa3')
ENTERPRISE = ('wpa2-enterprise', 'wpa3-enterprise')
WATCH_S = 2.0
SIGHUP = getattr(signal, 'SIGHUP', 1)       # tests also run on Windows


# ====================================================== pure: security ====
def security_lines(rec, auth=None, files=None, radius_secret=''):
    """hostapd lines for one SSID record (schema.Ssid)."""
    sec = rec.get('security') or 'open'
    L = []
    if rec.get('hidden'):
        L.append('ignore_broadcast_ssid=1')
    if sec == 'open':
        return L
    L += ['wpa=2', 'rsn_pairwise=CCMP']
    pw = rec.get('passphrase') or ''
    if sec in PSK and len(pw) < 8:
        raise ValueError('SSID %s: the passphrase needs 8 characters or more'
                         % rec.get('ssid'))
    if sec == 'wpa2-psk':
        L += ['wpa_key_mgmt=WPA-PSK', 'wpa_passphrase=%s' % pw]
    elif sec == 'wpa3-sae':
        L += ['wpa_key_mgmt=SAE', 'sae_password=%s' % pw, 'ieee80211w=2']
    elif sec == 'wpa2-wpa3':
        L += ['wpa_key_mgmt=WPA-PSK SAE', 'wpa_passphrase=%s' % pw,
              'sae_password=%s' % pw, 'ieee80211w=1']
    elif sec in ENTERPRISE:
        if not auth:
            raise ValueError('SSID %s: enterprise security needs an auth '
                             'service' % rec.get('ssid'))
        L += ['ieee8021x=1', 'wpa_key_mgmt=%s' % (
            'WPA-EAP-SHA256' if sec == 'wpa3-enterprise' else 'WPA-EAP')]
        if sec == 'wpa3-enterprise':
            L.append('ieee80211w=2')
        if (auth.get('kind') or 'internal') == 'internal':
            L += ['eap_server=1', 'eap_user_file=%s' % files['eap_user'],
                  'ca_cert=%s' % files['ca'], 'server_cert=%s' % files['cert'],
                  'private_key=%s' % files['key']]
        else:
            L += ['own_ip_addr=%s' % RADIUS_NET[0],
                  'auth_server_addr=%s' % RADIUS_NET[1],
                  'auth_server_port=1812',
                  'auth_server_shared_secret=%s' % radius_secret]
    else:
        raise ValueError('SSID %s: unknown security %r' % (rec.get('ssid'),
                                                           sec))
    return L


def bss_mac(base, i):
    """BSSID of the i-th extra BSS: locally administered, last byte + i."""
    b = [int(x, 16) for x in base.split(':')]
    b[0] |= 0x02
    b[5] = (b[5] + i) % 256
    return ':'.join('%02x' % x for x in b)


def hostapd_conf(base_lines, intf, ssids, sec_of, base_mac=None):
    """The AP's hostapd file with its SSIDs. base_lines: Mininet-WiFi's
    file (radio settings kept, SSID and security lines replaced)."""
    drop = ('ssid=', 'wpa', 'rsn_pairwise=', 'ieee8021x=', 'eap_', 'ca_cert=',
            'server_cert=', 'private_key=', 'auth_server', 'own_ip_addr=',
            'sae_', 'ieee80211w=', 'ignore_broadcast_ssid=', 'bss=',
            'bssid=', 'ap_isolate=')
    keep, stop = [], False
    for l in base_lines:
        if l.startswith('bss='):           # earlier extra BSSes: rewritten
            stop = True
        if not stop and not l.startswith(drop):
            keep.append(l)
    out = list(keep)
    for i, rec in enumerate(ssids):
        if i:
            name = '%s-%d' % (intf, i)
            out += ['', 'bss=%s' % name]
            mac = rec.get('bssid') or (bss_mac(base_mac, i) if base_mac
                                       else '')
            if mac:
                out.append('bssid=%s' % mac)
        elif rec.get('bssid'):
            out.append('bssid=%s' % rec['bssid'])
        out.append('ssid=%s' % rec['ssid'])
        if rec.get('_isolated'):
            out.append('ap_isolate=1')
        out += sec_of(rec)
    return out


def bss_names(intf, ssids):
    return [intf if i == 0 else '%s-%d' % (intf, i) for i in range(len(ssids))]


def eap_user_file(db, ssid):
    """hostapd eap_user: phase 1 PEAP / TTLS for anyone, phase 2 only for
    the accounts the rules allow on this SSID (passwords must be clear
    text: MSCHAPv2)."""
    lines = ['* PEAP,TTLS']
    for a in db.accounts():
        ident, pw = a.get('identity'), a.get('password') or ''
        if not ident or pw.startswith('pbkdf2_sha256$'):
            continue
        if db.decide(ident, ssid)['allow']:
            lines.append('"%s" MSCHAPV2,TTLS-MSCHAPV2,TTLS-PAP "%s" [2]' % (
                ident.replace('"', ''), pw.replace('"', '')))
    return '\n'.join(lines) + '\n'


def supplicant_conf(rec, cred, ctrl='/var/run/wpa_supplicant'):
    """wpa_supplicant file for a station joining SSID rec with cred."""
    sec = rec.get('security') or 'open'
    n = ['ssid="%s"' % rec['ssid'], 'scan_ssid=1']
    pw = (cred or {}).get('password') or rec.get('passphrase') or ''
    if sec == 'open':
        n.append('key_mgmt=NONE')
    elif sec == 'wpa2-psk':
        n += ['key_mgmt=WPA-PSK', 'psk="%s"' % pw]
    elif sec in ('wpa3-sae', 'wpa2-wpa3'):
        n += ['key_mgmt=SAE', 'sae_password="%s"' % pw, 'ieee80211w=2']
    else:
        n += ['key_mgmt=%s' % ('WPA-EAP-SHA256' if sec == 'wpa3-enterprise'
                               else 'WPA-EAP'),
              'eap=%s' % (rec.get('eap') or 'peap').upper(),
              'identity="%s"' % (cred or {}).get('identity', ''),
              'password="%s"' % pw, 'phase2="auth=MSCHAPV2"']
        if sec == 'wpa3-enterprise':
            n.append('ieee80211w=2')
    return 'ctrl_interface=%s\nnetwork={\n%s\n}\n' % (
        ctrl, '\n'.join('    ' + l for l in n))


def freeradius_files(conf_dir, db_path, vlans_path, secret, certs,
                     python=None, script=None):
    """{relative path: text} for a minimal FreeRADIUS 3 configuration:
    PEAP / MSCHAPv2, every inner login decided by authdb.py (rlm_exec).
    script / db_path must be readable by the freerad user FreeRADIUS runs
    as: start_radius passes copies inside the simulation's work folder."""
    py = python or sys.executable
    script = script or os.path.join(LIBS, 'authdb.py')

    def ex(name, cmd, out):
        return ('exec %s {\n    wait = yes\n    program = "%s %s %s %s %s"\n'
                '    input_pairs = request\n    output_pairs = %s\n'
                '    shell_escape = yes\n    timeout = 10\n}\n' % (
                    name, py, script, cmd, db_path, vlans_path, out))
    return {
        'clients.conf': 'client hostapd {\n    ipaddr = %s\n    secret = %s\n'
                        '}\n' % (RADIUS_NET[0], secret),
        'mods-enabled/authdb': ex('authdb_authorize', 'radius-authorize',
                                  'control') +
        ex('authdb_vlan', 'radius-post-auth', 'reply'),
        'mods-enabled/always': None,          # symlinks to mods-available
        'mods-enabled/mschap': None,
        'mods-enabled/eap': '''eap {
    default_eap_type = peap
    tls-config wim {
        private_key_file = "%(key)s"
        certificate_file = "%(cert)s"
        ca_file = "%(ca)s"
    }
    peap {
        tls = wim
        default_eap_type = mschapv2
        copy_request_to_tunnel = yes
        use_tunneled_reply = yes
        virtual_server = wim-inner
    }
    mschapv2 {
    }
}
''' % certs,
        'sites-enabled/wim': '''server wim {
    listen {
        type = auth
        ipaddr = %s
        port = 1812
    }
    authorize {
        eap
    }
    authenticate {
        eap
    }
}
server wim-inner {
    authorize {
        authdb_authorize
        mschap
        eap
    }
    authenticate {
        Auth-Type MS-CHAP {
            mschap
        }
        eap
    }
    post-auth {
        authdb_vlan
    }
}
''' % RADIUS_NET[1]}


DHCP_SETTLE_S = 1.0              # a server that cannot start dies by then
UDHCPC_SCRIPT = """#!/bin/sh
# udhcpc hook (runs in the station's namespace; host DNS untouched)
case "$1" in
    deconfig)
        ip -4 addr flush dev "$interface" scope global
        ;;
    bound|renew)
        ip -4 addr flush dev "$interface" scope global
        ip -4 addr add "$ip/${mask:-24}" dev "$interface"
        [ -n "$router" ] && ip -4 route replace default \\
            via "${router%% *}" dev "$interface"
        echo "lease $ip/${mask:-24} router ${router:-none}"
        ;;
esac
exit 0
"""


# ========================================================= pure: VLANs ====
def vlan_by_name(nd):
    return dict((v.get('name'), v) for v in nd.get('vlans') or [])


def ovs_port_cmd(port, pv):
    """ovs-vsctl argv for one port (schema.PortVlan)."""
    if pv.get('mode') == 'trunk':
        trunks = ','.join(str(int(v)) for v in pv.get('trunks') or [])
        return ['ovs-vsctl', '--timeout=5', 'set', 'Port', port,
                'vlan_mode=trunk', 'trunks=%s' % trunks]
    return ['ovs-vsctl', '--timeout=5', 'set', 'Port', port,
            'vlan_mode=access', 'tag=%d' % int(pv['vlan'])]


def router_plan(nd, router, intf, port_mode):
    """[(argv)] that give the router its gateway on every VLAN it routes:
    VLAN subinterfaces on a trunk port, extra addresses on an access one."""
    cmds = [['sysctl', '-w', 'net.ipv4.ip_forward=1']]
    for v in nd.get('vlans') or []:
        if v.get('router') != router or not v.get('subnet'):
            continue
        net = ipaddress.ip_network(v['subnet'], strict=False)
        gw = v.get('gateway') or str(net.network_address + 1)
        addr = '%s/%d' % (gw, net.prefixlen)
        if port_mode == 'trunk':
            sub = vlan_intf(intf, v)
            cmds += [['ip', 'link', 'add', 'link', intf, 'name', sub, 'type',
                      'vlan', 'id', str(int(v['id']))],
                     ['ip', 'addr', 'replace', addr, 'dev', sub],
                     ['ip', 'link', 'set', sub, 'up']]
        else:
            cmds.append(['ip', 'addr', 'replace', addr, 'dev', intf])
    return cmds


def vlan_intf(intf, v):
    """Name of a VLAN subinterface (Linux names stop at 15 characters)."""
    return ('%s.%d' % (intf, int(v['id'])))[-15:]


# ========================================================== pure: DHCP ====
def dhcp_setup(d, vlan, intf, work):
    """(argv, {path: text}) to run one DhcpServer on interface intf."""
    net = ipaddress.ip_network(vlan['subnet'], strict=False) if vlan and \
        vlan.get('subnet') else None
    rng = d.get('range') or []
    if len(rng) != 2:
        if net is None:
            raise ValueError('DHCP %s: needs a range or a VLAN subnet'
                             % d.get('name'))
        hosts = list(net.hosts())
        rng = [str(hosts[min(99, len(hosts) // 2)]), str(hosts[-2])]
    if net is None:
        net = ipaddress.ip_network(rng[0] + '/24', strict=False)
    gw = d.get('gateway') or (vlan or {}).get('gateway') or \
        str(net.network_address + 1)
    dns = d.get('dns') or [gw]
    lease = int(d.get('lease_s') or 3600)
    static = d.get('static') or {}
    sw = d.get('software') or 'dnsmasq'
    base = os.path.join(work, 'dhcp-%s' % d.get('name', 'dhcp'))
    files = {}
    if sw == 'dnsmasq':
        argv = ['dnsmasq', '--conf-file=/dev/null', '--keep-in-foreground',
                '--port=0', '--bind-interfaces', '--interface=%s' % intf,
                '--except-interface=lo', '--dhcp-authoritative',
                '--dhcp-leasefile=%s.leases' % base, '--log-facility=-',
                '--dhcp-range=%s,%s,%s,%ds' % (rng[0], rng[1], net.netmask,
                                               lease),
                '--dhcp-option=option:router,%s' % gw,
                '--dhcp-option=option:dns-server,%s' % ','.join(dns)]
        argv += ['--dhcp-host=%s,%s' % (m, ip) for m, ip in static.items()]
        files[base + '.leases'] = ''
    elif sw == 'udhcpd':
        conf = ['start %s' % rng[0], 'end %s' % rng[1], 'interface %s' % intf,
                'lease_file %s.leases' % base, 'opt router %s' % gw,
                'opt subnet %s' % net.netmask, 'opt dns %s' % ' '.join(dns),
                'opt lease %d' % lease]
        conf += ['static_lease %s %s' % kv for kv in static.items()]
        files[base + '.conf'] = '\n'.join(conf) + '\n'
        files[base + '.leases'] = ''
        argv = ['busybox', 'udhcpd', '-f', base + '.conf']
    elif sw == 'kea':
        cfg = {'Dhcp4': {
            'interfaces-config': {'interfaces': [intf]},
            'lease-database': {'type': 'memfile', 'persist': True,
                               'name': base + '.leases'},
            'valid-lifetime': lease,
            'subnet4': [{'id': 1, 'subnet': str(net),
                         'pools': [{'pool': '%s - %s' % tuple(rng)}],
                         'option-data': [
                             {'name': 'routers', 'data': gw},
                             {'name': 'domain-name-servers',
                              'data': ', '.join(dns)}],
                         'reservations': [{'hw-address': m, 'ip-address': ip}
                                          for m, ip in static.items()]}],
            'loggers': [{'name': 'kea-dhcp4', 'severity': 'INFO',
                         'output-options': [{'output': 'stdout'}]}]}}
        files[base + '.json'] = json.dumps(cfg, indent=2)
        # Kea 3 keeps lease, pid and lock files only in these directories;
        # AppArmor allows the work folder through install_deps.sh's override.
        argv = ['env', 'KEA_DHCP_DATA_DIR=%s' % work,
                'KEA_PIDFILE_DIR=%s' % work, 'KEA_LOCKFILE_DIR=%s' % work,
                'kea-dhcp4', '-c', base + '.json']
    elif sw == 'isc-dhcpd':
        conf = ['authoritative;', 'default-lease-time %d;' % lease,
                'max-lease-time %d;' % lease,
                'subnet %s netmask %s {' % (net.network_address, net.netmask),
                '  range %s %s;' % tuple(rng),
                '  option routers %s;' % gw,
                '  option domain-name-servers %s;' % ', '.join(dns), '}']
        for i, (m, ip) in enumerate(static.items()):
            conf.append('host static%d { hardware ethernet %s; '
                        'fixed-address %s; }' % (i, m, ip))
        files[base + '.conf'] = '\n'.join(conf) + '\n'
        files[base + '.leases'] = ''
        argv = ['dhcpd', '-d', '-4', '-cf', base + '.conf', '-lf',
                base + '.leases', '-pf', base + '.pid', intf]
    else:
        raise ValueError('DHCP %s: unknown software %r' % (d.get('name'), sw))
    return argv, files


# ====================================================== pure: firewall ====
def _addr(spec, nd, ips):
    """'any' / CIDR / node name / vlan:<name> -> iptables address or None."""
    if not spec or spec == 'any':
        return None
    if spec.startswith('vlan:'):
        v = vlan_by_name(nd).get(spec[5:])
        if not v or not v.get('subnet'):
            raise ValueError('firewall: unknown VLAN %s' % spec)
        return str(ipaddress.ip_network(v['subnet'], strict=False))
    if spec in ips:
        return ips[spec]
    ipaddress.ip_network(spec, strict=False)      # raises on garbage
    return spec


def firewall_rules(fw, nd, ips):
    """iptables -A argument lists for chain FW_CHAIN (schema.Firewall)."""
    act = {'accept': 'ACCEPT', 'drop': 'DROP', 'reject': 'REJECT'}
    out = [['-i', 'lo', '-j', 'ACCEPT'],
           ['-m', 'conntrack', '--ctstate', 'ESTABLISHED,RELATED', '-j',
            'ACCEPT']]
    for r in fw.get('rules') or []:
        a = []
        src, dst = _addr(r.get('src'), nd, ips), _addr(r.get('dst'), nd, ips)
        if src:
            a += ['-s', src]
        if dst:
            a += ['-d', dst]
        proto = r.get('proto') or 'any'
        if proto != 'any':
            a += ['-p', proto]
            if r.get('port') and proto in ('tcp', 'udp'):
                a += ['--dport', str(r['port']).replace('-', ':')]
        if r.get('comment'):
            a += ['-m', 'comment', '--comment', str(r['comment'])[:200]]
        out.append(a + ['-j', act.get(r.get('action') or 'accept', 'ACCEPT')])
    out.append(['-j', 'DROP' if fw.get('default') == 'drop' else 'ACCEPT'])
    return out


# ================================================================ apply ====
class NetConfig(object):
    """Applies the sections on a built network; stop() undoes what lives
    outside the nodes (processes, root-namespace links, temp files)."""

    def __init__(self, net, nd, rt=None, work=None):
        self.net, self.nd = net, nd
        if rt is None:
            try:
                from .core import Runtime
            except ImportError:
                from runtime.core import Runtime
            rt = Runtime(net, data=nd)
        self.rt = rt
        self.work = work or tempfile.mkdtemp(prefix='wim-config-')
        os.makedirs(self.work, exist_ok=True)
        os.chmod(self.work, 0o700)          # secrets and EAP users live here
        self.procs = []                   # (node, Popen)
        self.cleanups = []                # fn()
        self.problems = []
        self.hostapd = {}                 # ap name -> (conf, ssids, intf)
        self.radius_secret = ''
        self._watch = None
        self._stop = threading.Event()
        self._db_stamp = None

    # -- helpers
    @staticmethod
    def _sleep(s):
        time.sleep(s)

    def say(self, msg):
        print('*** config: %s' % msg, flush=True)

    def problem(self, msg):
        self.problems.append(msg)
        self.say('PROBLEM: ' + msg)

    def write(self, path, text, mode=0o600):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, 'w') as fh:
            fh.write(text)
        return path

    def run(self, node, argv, timeout=20):
        if node is None:
            out, err, code = self.rt._run(argv, timeout)
        else:
            out, err, code = self.rt._pexec(node, argv, timeout=timeout)
        if code not in (0, None):
            self.problem('%s on %s: %s' % (' '.join(argv[:3]), getattr(
                node, 'name', 'root'), (err or out).strip()[:200]))
        return code in (0, None)

    def spawn(self, node, argv, log):
        fh = open(log, 'w')
        try:
            p = node.popen(argv, stdin=subprocess.DEVNULL, stdout=fh,
                           stderr=subprocess.STDOUT)
        finally:
            fh.close()
        self.procs.append((node, p))
        return p

    def node(self, name):
        try:
            return self.rt.node(name)[0]
        except Exception:
            return None

    def entries(self, key):
        return self.nd.get(key) or []

    def ips(self):
        out = {}
        for n in list(getattr(self.net, 'hosts', []) or []) + list(
                getattr(self.net, 'stations', []) or []):
            try:
                if n.IP():
                    out[n.name] = n.IP()
            except Exception:
                pass
        return out

    def auth(self, name):
        for a in self.entries('auth'):
            if a.get('name') == name:
                return a
        return None

    # -- main
    def apply(self):
        steps = (self.apply_security, self.apply_ports, self.apply_routers,
                 self.apply_dhcp, self.apply_firewalls, self.apply_stations,
                 self.apply_commands)
        for step in steps:
            try:
                step()
            except Exception as e:     # one broken section never kills the sim
                self.problem('%s: %s' % (step.__name__, e))
        if self.radius_secret or (self.hostapd and any(
                self._internal_ssids(c[1]) for c in self.hostapd.values())):
            self._watch = threading.Thread(target=self._watch_db,
                                           name='authdb-watch', daemon=True)
            self._watch.start()
        return self

    def stop(self):
        self._stop.set()
        for node, p in reversed(self.procs):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(3)
                except subprocess.TimeoutExpired:
                    p.kill()
        for fn in reversed(self.cleanups):
            try:
                fn()
            except Exception:
                pass
        shutil.rmtree(self.work, ignore_errors=True)

    # -- task 7: SSIDs and security
    def _certs(self):
        c = dict((k, os.path.join(self.work, k + '.pem'))
                 for k in ('ca', 'cert'))
        c['key'] = os.path.join(self.work, 'key.pem')
        if not os.path.exists(c['cert']):
            self.run(None, ['openssl', 'req', '-x509', '-newkey', 'rsa:2048',
                            '-nodes', '-days', '2', '-sha256', '-subj',
                            '/CN=wim-auth.test', '-keyout', c['key'], '-out',
                            c['cert']], timeout=30)
            shutil.copy(c['cert'], c['ca'])
        return c

    def _db(self, auth):
        return _authdb.open_db((auth or {}).get('database'))

    @staticmethod
    def _internal_ssids(ssids):
        return [s for s in ssids if s.get('_auth_kind') == 'internal']

    def _eap_file(self, ap, rec, auth):
        path = os.path.join(self.work, 'eap-%s-%s.users' % (ap, rec['ssid']))
        self.write(path, eap_user_file(self._db(auth), rec['ssid']))
        return path

    def apply_security(self):
        vlans = vlan_by_name(self.nd)
        for e in self.entries('accessPoints'):
            ssids = [dict(s) for s in ((e.get('x') or {}).get('ssids') or [])]
            ap = self.node(e['name'])
            if not ssids or ap is None:
                continue
            intf = self.rt._wintf(ap)
            if intf is None:
                continue
            certs = None
            for s in ssids:
                s['_isolated'] = bool((vlans.get(s.get('vlan')) or {}).get(
                    'isolated'))
                if s.get('security') in ENTERPRISE:
                    a = self.auth(s.get('auth'))
                    if a is None:
                        raise ValueError('SSID %s: auth service %r does not '
                                         'exist' % (s['ssid'], s.get('auth')))
                    s['_auth_kind'] = a.get('kind') or 'internal'
                    if s['_auth_kind'] == 'freeradius':
                        self.start_radius(a)
                    certs = certs or self._certs()

            def sec_of(rec, ap_name=e['name'], certs=certs):
                auth = self.auth(rec.get('auth'))
                files = None
                if rec.get('_auth_kind') == 'internal':
                    files = dict(certs, eap_user=self._eap_file(ap_name, rec,
                                                                auth))
                return security_lines(rec, auth, files, self.radius_secret)
            conf = self.rt._apconf(ap, intf)
            with open(conf) as fh:
                base = fh.read().splitlines()
            mac = getattr(intf, 'mac', None)
            lines = hostapd_conf(base, intf.name, ssids, sec_of, mac)
            self.write(conf, '\n'.join(lines) + '\n')
            self.hostapd[e['name']] = (conf, ssids, intf.name)
            self._restart_hostapd(ap, conf, intf.name)
            intf.ssid = ssids[0]['ssid']
            for name, rec in zip(bss_names(intf.name, ssids), ssids):
                v = vlans.get(rec.get('vlan'))
                if name != intf.name:
                    self.run(None, ['ovs-vsctl', '--timeout=5', '--may-exist',
                                    'add-port', ap.name, name])
                if v:
                    self.run(None, ovs_port_cmd(name, {'mode': 'access',
                                                       'vlan': v['id']}))
            self.say('%s: %s' % (e['name'], ', '.join(
                '%s (%s)' % (s['ssid'], s.get('security', 'open'))
                for s in ssids)))

    def _hostapd_pids(self, conf):
        base = os.path.basename(conf)
        return [pid for pid, (_, argv) in self.rt._processes().items()
                if argv and os.path.basename(argv[0]) == 'hostapd' and
                any(os.path.basename(a) == base for a in argv[1:])]

    def _restart_hostapd(self, ap, conf, intf):
        for pid in self._hostapd_pids(conf):
            self.rt._kill(pid)
        for _ in range(25):
            if not os.path.exists('/var/run/hostapd/%s' % intf):
                break
            self.rt._sleep(0.2)
        self.run(ap, ['hostapd', '-B', conf], timeout=20)

    def start_radius(self, auth):
        if self.radius_secret:
            return                         # one FreeRADIUS per simulation
        host = self.node(auth.get('node'))
        if host is None:
            raise ValueError('auth %s: FreeRADIUS host %r does not exist'
                             % (auth.get('name'), auth.get('node')))
        env = auth.get('secret_env') or 'RADIUS_SECRET'
        self.radius_secret = os.environ.get(env) or os.urandom(12).hex()
        a, b = RADIUS_LINK
        self.run(None, ['ip', 'link', 'add', a, 'type', 'veth', 'peer',
                        'name', b])
        self.cleanups.append(lambda: self.rt._run(['ip', 'link', 'del', a]))
        self.run(None, ['ip', 'link', 'set', b, 'netns', str(host.pid)])
        self.run(None, ['ip', 'addr', 'add', RADIUS_NET[0] + '/30', 'dev', a])
        self.run(None, ['ip', 'link', 'set', a, 'up'])
        self.run(host, ['ip', 'addr', 'add', RADIUS_NET[1] + '/30', 'dev', b])
        self.run(host, ['ip', 'link', 'set', b, 'up'])
        src = os.environ.get('FREERADIUS_CONFIG', '/etc/freeradius/3.0')
        conf = os.path.join(self.work, 'radius')
        shutil.copytree(src, conf, symlinks=True)
        for d in ('mods-enabled', 'sites-enabled'):
            shutil.rmtree(os.path.join(conf, d))
            os.mkdir(os.path.join(conf, d))
        vlans = self.write(os.path.join(self.work, 'vlans.json'),
                           json.dumps(self.entries('vlans')), 0o644)
        # FreeRADIUS runs its exec program as freerad, who cannot read a
        # home folder (0750) or a root-only database: it gets copies in the
        # work folder, and auth_reload() / the watcher keep the DB copy fresh.
        script = os.path.join(self.work, 'authdb.py')
        shutil.copyfile(os.path.join(LIBS, 'authdb.py'), script)
        db = os.path.join(self.work, 'radius-auth.json')
        self._radius_db = (_authdb.resolve(auth.get('database')), db)
        self._sync_radius_db(chown=False)        # the walk below chowns it
        for rel, text in freeradius_files(conf, db, vlans,
                                          self.radius_secret,
                                          self._certs(),
                                          script=script).items():
            p = os.path.join(conf, rel)
            if text is None:
                os.symlink('../mods-available/%s' % os.path.basename(rel), p)
            else:
                self.write(p, text, 0o640)
        try:                               # freeradius drops root
            import pwd
            u = pwd.getpwnam('freerad')
            for root, dirs, files in os.walk(self.work):
                for x in dirs + files:
                    p = os.path.join(root, x)
                    if not os.path.islink(p):
                        os.chown(p, u.pw_uid, u.pw_gid)
            os.chown(self.work, u.pw_uid, u.pw_gid)
            os.chmod(self.work, 0o750)
        except (ImportError, KeyError):
            pass
        self.spawn(host, ['freeradius', '-f', '-l', 'stdout', '-d', conf],
                   os.path.join(self.work, 'radius.log'))
        self.say('FreeRADIUS on %s (%s)' % (host.name, RADIUS_NET[1]))

    def _sync_radius_db(self, chown=True):
        """Copy the auth DB next to FreeRADIUS (readable by freerad)."""
        src, dst = getattr(self, '_radius_db', None) or (None, None)
        if not src:
            return
        tmp = dst + '.tmp'
        try:
            shutil.copyfile(src, tmp)
        except OSError as e:
            self.problem('auth DB %s: %s' % (src, e))
            return
        os.chmod(tmp, 0o640)
        if chown:
            try:
                import pwd
                u = pwd.getpwnam('freerad')
                os.chown(tmp, u.pw_uid, u.pw_gid)
            except (ImportError, KeyError, OSError):
                pass
        os.replace(tmp, dst)

    def auth_reload(self):
        """Rewrite the internal-EAP user files from the auth DB and make
        hostapd read them (SIGHUP); refresh FreeRADIUS's copy of the DB.
        Returns the number of accounts."""
        self._sync_radius_db()
        n = 0
        for ap, (conf, ssids, intf) in self.hostapd.items():
            internal = self._internal_ssids(ssids)
            for rec in internal:
                auth = self.auth(rec.get('auth'))
                self._eap_file(ap, rec, auth)
                n = max(n, len(self._db(auth).accounts()))
            if internal:
                for pid in self._hostapd_pids(conf):
                    self.rt._kill(pid, SIGHUP)
        for a in self.entries('auth'):
            n = max(n, len(self._db(a).accounts()))
        return n

    def _db_paths(self):
        return sorted(set(_authdb.resolve(a.get('database'))
                          for a in self.entries('auth')))

    def _stamp(self):
        out = []
        for p in self._db_paths():
            try:
                st = os.stat(p)
                out.append((p, st.st_mtime_ns, st.st_size))
            except OSError:
                out.append((p, None, None))
        return out

    def _watch_db(self):
        self._db_stamp = self._stamp()
        while not self._stop.wait(WATCH_S):
            now = self._stamp()
            if now != self._db_stamp:
                self._db_stamp = now
                try:
                    self.auth_reload()
                    self.say('auth database changed: EAP users reloaded')
                except Exception as e:
                    self.problem('auth reload: %s' % e)

    # -- task 6: VLANs
    def _links(self):
        """[(link entry, intf on node1, intf on node2)] of wired links."""
        by_pair = {}
        for l in getattr(self.net, 'links', None) or []:
            i1, i2 = getattr(l, 'intf1', None), getattr(l, 'intf2', None)
            # Wi-Fi associations sit in net.links too, with interface names
            # (str) instead of interface objects: only wired links count.
            if getattr(i1, 'node', None) is None or \
                    getattr(i2, 'node', None) is None:
                continue
            key = (i1.node.name, i2.node.name)
            by_pair.setdefault(key, []).append((i1, i2))
            by_pair.setdefault(key[::-1], []).append((i2, i1))
        out = []
        for e in self.entries('links'):
            if e.get('type') != 'wired':
                continue
            pair = by_pair.get((e['node1'], e['node2'])) or []
            if pair:
                out.append((e, pair.pop(0)))
        return out

    def apply_ports(self):
        for e, (i1, i2) in self._links():
            pv = ((e.get('params') or {}).get('x') or {}).get('vlan')
            if not pv:
                continue
            for intf in (i1, i2):
                if self.rt._is_ovs(intf.node):
                    self.run(None, ovs_port_cmd(intf.name, pv))

    def apply_routers(self):
        routers = set(v.get('router') for v in self.entries('vlans')
                      if v.get('router'))
        for name in routers:
            node = self.node(name)
            if node is None:
                self.problem('router %s does not exist' % name)
                continue
            intf, mode = None, 'access'
            for e, (i1, i2) in self._links():
                mine = i1 if i1.node.name == name else (
                    i2 if i2.node.name == name else None)
                if mine is not None:
                    intf = mine.name
                    pv = ((e.get('params') or {}).get('x') or {}).get('vlan')
                    mode = (pv or {}).get('mode', 'access')
                    break
            if intf is None:
                self.problem('router %s has no wired link' % name)
                continue
            if sum(1 for v in self.entries('vlans')
                   if v.get('router') == name) > 1:
                mode = 'trunk'
            for argv in router_plan(self.nd, name, intf, mode):
                self.run(node, argv)
            self.router_intf = getattr(self, 'router_intf', {})
            self.router_intf[name] = (intf, mode)

    def _dhcp_intf(self, node, vlan):
        ri = getattr(self, 'router_intf', {}).get(node.name)
        if ri and vlan:
            return vlan_intf(ri[0], vlan) if ri[1] == 'trunk' else ri[0]
        return node.defaultIntf().name

    def apply_dhcp(self):
        vlans = vlan_by_name(self.nd)
        started = []
        for d in self.entries('dhcp'):
            node = self.node(d.get('node'))
            if node is None:
                self.problem('DHCP %s: host %r does not exist'
                             % (d.get('name'), d.get('node')))
                continue
            vlan = vlans.get(d.get('vlan'))
            intf = self._dhcp_intf(node, vlan)
            argv, files = dhcp_setup(d, vlan, intf, self.work)
            for p, text in files.items():
                self.write(p, text, 0o644)
            log = os.path.join(self.work, 'dhcp-%s.log' % d.get('name'))
            started.append((d, self.spawn(node, argv, log), log))
            prog = next(a for a in argv if '=' not in a and a != 'env')
            self.say('DHCP %s (%s) on %s %s' % (d.get('name'), prog,
                                                node.name, intf))
        if started:
            self._sleep(DHCP_SETTLE_S)
        for d, proc, log in started:       # a server that died says why
            code = proc.poll()
            if code is None:
                continue
            try:
                with open(log, errors='replace') as fh:
                    tail = fh.read().strip().splitlines()[-1:]
            except OSError:
                tail = []
            hint = ''
            if d.get('software') in ('kea', 'isc-dhcpd'):
                hint = (' (AppArmor confines this server to its distribution '
                        'paths: run ./install_deps.sh, which allows the '
                        "simulator's /tmp/wim-config-* folders)")
            self.problem('DHCP %s (%s) stopped at once with code %s: %s%s' % (
                d.get('name'), d.get('software') or 'dnsmasq',
                code, tail[0] if tail else 'no output', hint))

    def apply_firewalls(self):
        ips = self.ips()
        fws = list(self.entries('firewalls'))
        for e in [x for k in ('hosts', 'stations', 'accessPoints', 'switches')
                  for x in self.entries(k)]:
            fw = (e.get('x') or {}).get('firewall')
            if fw:
                fws.append(dict(fw, node=e['name']))
        for fw in fws:
            node = self.node(fw.get('node'))
            if node is None:
                self.problem('firewall: device %r does not exist'
                             % fw.get('node'))
                continue
            if fw.get('rules') or fw.get('default') == 'drop':
                if self.rt._is_ovs(node):
                    self.problem('firewall rules on %s: not supported on '
                                 'Open vSwitch devices (ban / allow lists '
                                 'are)' % node.name)
                else:
                    ipt = ['iptables', '-w']
                    self.rt._pexec(node, ipt + ['-N', FW_CHAIN])
                    self.run(node, ipt + ['-F', FW_CHAIN])
                    for hook in ('INPUT', 'FORWARD'):
                        if self.rt._pexec(node, ipt + ['-C', hook, '-j',
                                                       FW_CHAIN])[2] != 0:
                            self.run(node, ipt + ['-A', hook, '-j', FW_CHAIN])
                    for r in firewall_rules(fw, self.nd, ips):
                        self.run(node, ipt + ['-A', FW_CHAIN] + r)
            if self.rt.ip_lists.get(node.name, {}).get('banned') or \
                    self.rt.ip_lists.get(node.name, {}).get('allowed'):
                self.rt._apply_lists(node.name)   # WIM-LISTS, before WIM-FW

    def _ssid_rec(self, ssid):
        for e in self.entries('accessPoints'):
            for s in (e.get('x') or {}).get('ssids') or []:
                if s.get('ssid') == ssid:
                    return s, e['name']
        return None, None

    def apply_stations(self):
        vlans = vlan_by_name(self.nd)
        dhcp_vlans = set(d.get('vlan') for d in self.entries('dhcp'))
        links = dict((l['node1'], l['node2']) for l in self.entries('links')
                     if l.get('type') == 'wifi')
        for e in self.entries('stations') + self.entries('cars'):
            cred = (e.get('x') or {}).get('credentials') or {}
            ssid = cred.get('ssid')
            if not ssid and links.get(e['name']) in self.hostapd:
                ssid = self.hostapd[links[e['name']]][1][0]['ssid']
            rec, _ = self._ssid_rec(ssid) if ssid else (None, None)
            sta = self.node(e['name'])
            if rec is None or sta is None:
                continue
            intf = self.rt._wintf(sta)
            self.rt._run(['pkill', '-f', 'wpa_supplicant.*%s' % intf.name])
            conf = self.write(os.path.join(self.work, 'sta-%s.conf'
                                           % e['name']),
                              supplicant_conf(rec, cred))
            self.run(sta, ['wpa_supplicant', '-B', '-D', 'nl80211', '-i',
                           intf.name, '-c', conf])
            if rec.get('vlan') in dhcp_vlans and not (
                    e.get('params') or {}).get('ip'):
                self.spawn(sta, ['busybox', 'udhcpc', '-f', '-i', intf.name,
                                 '-s', self._udhcpc_script(),
                                 '-x', 'hostname:%s' % e['name']],
                           os.path.join(self.work, 'udhcpc-%s.log'
                                        % e['name']))
            v = vlans.get(rec.get('vlan'))
            self.say('%s joins %s (%s%s)' % (e['name'], ssid,
                                             rec.get('security', 'open'),
                                             ', VLAN %s' % v['name'] if v
                                             else ''))

    def _udhcpc_script(self):
        """BusyBox udhcpc only configures what its script does, and Ubuntu
        ships none: this one sets the address, prefix and default route."""
        path = os.path.join(self.work, 'udhcpc.sh')
        if not os.path.exists(path):
            self.write(path, UDHCPC_SCRIPT, 0o755)
        return path

    def apply_commands(self):
        for key in ('accessPoints', 'stations', 'cars', 'hosts', 'switches'):
            for e in self.entries(key):
                c = (e.get('x') or {}).get('commands') or {}
                if not c.get('commands'):
                    continue
                delay = float(c.get('delay_s') or 0)
                name, cmds = e['name'], list(c['commands'])

                def go(name=name, cmds=cmds):
                    if self._stop.is_set():
                        return
                    try:
                        for line, out in zip(cmds, self.rt.run_commands(
                                name, cmds)):
                            self.say('%s$ %s\n%s' % (name, line, out))
                    except Exception as ex:
                        self.problem('commands on %s: %s' % (name, ex))
                if c.get('when') == 'after_build' and not delay:
                    go()
                else:
                    t = threading.Timer(delay, go)
                    t.daemon = True
                    t.start()
                    self.cleanups.append(t.cancel)


def has_sections(nd):
    if any(nd.get(k) for k in ('vlans', 'firewalls', 'dhcp', 'auth')):
        return True
    return any((e.get('x') or {}) for k in ('accessPoints', 'stations', 'cars',
                                           'hosts', 'switches')
               for e in nd.get(k) or [])


def apply_sections(net, nd, work=None):
    """Apply everything; net.stop() also stops what was started here.
    A topology without the new sections is left exactly as it was."""
    if not has_sections(nd):
        return None
    cfg = NetConfig(net, nd, work=work).apply()
    net.wim_config = cfg
    stop = net.stop

    def stop_all(*a, **k):
        cfg.stop()
        return stop(*a, **k)
    net.stop = stop_all
    return cfg


class ConfigAPI(object):
    """auth_reload for the simulator API."""
    CONFIG_API = ('auth_reload',)

    def auth_reload(self):
        """Re-read the auth database now (also read at every login).
        Returns the number of accounts."""
        cfg = getattr(self.net, 'wim_config', None)
        if cfg is not None:
            return cfg.auth_reload()
        n = 0
        for a in self.data.get('auth') or []:
            n = max(n, len(_authdb.open_db(a.get('database')).accounts()))
        return n
