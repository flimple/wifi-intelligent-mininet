"""Bounded, read-only startup diagnostics; construction stays in custom_edit."""
import ipaddress
import itertools
import json
import math
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor


GROUPS = ('stations', 'cars', 'hosts', 'accessPoints', 'switches')
PING_WORKERS = 8   # parallel probes: each waits up to 1 s when it fails
CONTROLLER_SETTLE = 10  # seconds a bridge may take to reach its controller


def connected_bssid(output):
    match = re.match(r'Connected to ((?:[0-9a-f]{2}:){5}[0-9a-f]{2})\b',
                     output.strip(), re.IGNORECASE)
    return match[1].lower() if match else None


def run_command(argv, timeout, node=None):
    # Keep probes off the node's interactive CLI shell.
    launch = node.popen if node is not None else subprocess.Popen
    with launch(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise TimeoutError('command timed out: %s' % ' '.join(argv)) from None
        output = out.decode(errors='replace')
        if proc.returncode:
            detail = err.decode(errors='replace').strip() or output.strip()
            raise RuntimeError(detail or 'command failed: %s' % ' '.join(argv))
        return output


def parse_options(data, enabled=None):
    raw = data.get('connectivity', {})
    if not isinstance(raw, dict):
        raise ValueError('connectivity must be an object')
    result = dict(enabled=True, timeout=20, command_timeout=2, max_pairs=64)
    if set(raw) - set(result):
        raise ValueError('unknown connectivity option')
    result.update(raw)
    if enabled is not None:
        result['enabled'] = enabled
    if not isinstance(result['enabled'], bool):
        raise ValueError('connectivity.enabled must be boolean')
    for key in ('timeout', 'command_timeout'):
        value = result[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= 120:
            raise ValueError('%s must be a finite number in (0, 120]' % key)
    if type(result['max_pairs']) is not int or not 0 < result['max_pairs'] <= 4096:
        raise ValueError('max_pairs must be an integer in [1, 4096]')
    for group in GROUPS:
        for entry in data.get(group, []):
            address = entry.get('params', {}).get('ip')
            if address:
                parsed = ipaddress.ip_interface(address)
                if parsed.version != 4:
                    raise ValueError('startup connectivity supports IPv4 addresses only')
    return result


def components(graph):
    remaining, groups = set(graph), []
    while remaining:
        todo, found = [min(remaining)], set()
        while todo:
            name = todo.pop()
            if name in found:
                continue
            found.add(name)
            todo.extend(graph[name] - found)
        remaining -= found
        groups.append(sorted(found))
    return groups


class Validator:
    def __init__(self, net, data, options, emit=print):
        self.net, self.data, self.options, self.emit = net, data, options, emit
        self.results = []
        self.deadline = time.monotonic() + options['timeout']

    def report(self, status, check, explanation):
        self.results.append((status, check, explanation))
        self.emit('[%s] %s: %s' % (status, check, explanation))

    def command(self, argv, node=None):
        timeout = min(self.options['command_timeout'], self.deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError('startup validation budget exhausted; rerun checks in CLI')
        return run_command(argv, timeout, node)

    def run(self):
        entries = {e['name']: e for g in GROUPS for e in self.data.get(g, [])}
        nodes = {}
        graph = {name: set() for name in entries}
        addresses = {}
        incomplete_graph = False
        for name, entry in entries.items():
            try:
                node = nodes[name] = self.net.get(name)
                live = json.loads(self.command(['ip', '-j', 'address', 'show'], node))
                interfaces = {i['ifname']: i for i in live}
                expected = [i.name for i in node.intfList() if i.name != 'lo']
                expected += [i.name for i in getattr(node, 'wintfs', {}).values()]
                missing = sorted(set(expected) - set(interfaces))
                self.report('FAIL' if missing or not expected else 'PASS', name + ' interfaces',
                            'missing interfaces: %s; check node/link initialization' % (missing or 'all')
                            if missing or not expected else 'declared runtime interfaces exist')
                configured = entry.get('params', {}).get('ip')
                actual = [a for i in live for a in i.get('addr_info', []) if a.get('family') == 'inet' and a.get('scope') != 'host']
                ok = False
                if configured:
                    wanted = ipaddress.ip_interface(configured)
                    ok = any(a['local'] == str(wanted.ip) and a['prefixlen'] == wanted.network.prefixlen for a in actual)
                    self.report('PASS' if ok else 'FAIL', name + ' static IP',
                                str(wanted) if ok else 'expected %s; check params.ip and interface configuration' % wanted)
                if not actual and name in [e['name'] for g in ('hosts', 'stations', 'cars') for e in self.data.get(g, [])]:
                    self.report('FAIL', name + ' IPv4', 'no endpoint IPv4 address; check params.ip')
                if actual:
                    # Probe the configured address when it is present; a node
                    # can also carry VLAN or management addresses.
                    addresses[name] = str(wanted.ip) if configured and ok \
                        else actual[0]['local']
            except Exception as exc:
                incomplete_graph = True
                self.report('UNKNOWN', name + ' interfaces/IP', str(exc))
        runtime_pairs = set()
        for link in self.net.links:
            try:
                pair = frozenset((link.intf1.node.name, link.intf2.node.name))
            except AttributeError:
                # Wireless bookkeeping entries can hold a string instead of an Intf.
                continue
            runtime_pairs.add(pair)
        for link in self.data.get('links', []):
            if link.get('type') != 'wired':
                continue
            a, b = link['node1'], link['node2']
            ok = frozenset((a, b)) in runtime_pairs
            self.report('PASS' if ok else 'FAIL', '%s--%s wired link' % (a, b),
                        'runtime link exists' if ok else 'declared cable missing; check builder errors')
            if ok and a in graph and b in graph:
                graph[a].add(b)
                graph[b].add(a)
        ap_by_bssid = {}
        for ap in self.data.get('accessPoints', []):
            name = ap['name']
            for radio in getattr(nodes.get(name), 'wintfs', {}).values():
                mac = getattr(radio, 'mac', None)
                if isinstance(mac, str):
                    ap_by_bssid[mac.lower()] = name
        disconnected = set()
        links = self.data.get('links', [])
        alternate_paths = set().union(*runtime_pairs)
        alternate_paths.update(name for link in links
                               if link.get('type') not in ('wired', 'wifi')
                               for name in link.get('nodes', []))
        for group in ('stations', 'cars'):
            for entry in self.data.get(group, []):
                name = entry['name']
                try:
                    intfs = list(getattr(nodes[name], 'wintfs', {}).values())
                    outputs = [self.command(['iw', 'dev', intf.name, 'link'], nodes[name])
                               for intf in intfs]
                    bssids = {mac for output in outputs if (mac := connected_bssid(output))}
                    peers = {ap_by_bssid[mac] for mac in bssids if mac in ap_by_bssid}
                    expected = {l['node2'] for l in links if l.get('type') == 'wifi' and l['node1'] == name}
                    if (expected and name not in alternate_paths and outputs
                            and all(output.strip() == 'Not connected.' for output in outputs)):
                        disconnected.add(name)
                    ok = bool(peers) and expected <= peers
                    self.report('PASS' if ok else 'FAIL', name + ' association',
                                'associated with %s' % sorted(peers) if ok else
                                'expected %s, observed %s (BSSIDs %s); check range and SSID/security'
                                % (sorted(expected) or 'an AP', sorted(peers), sorted(bssids)))
                    for ap in peers:
                        graph[name].add(ap)
                        graph[ap].add(name)
                except Exception as exc:
                    incomplete_graph = True
                    self.report('UNKNOWN', name + ' association', str(exc))
        if any(l.get('type') not in ('wired', 'wifi') for l in self.data.get('links', [])):
            incomplete_graph = True
            self.report('UNKNOWN', 'graph coverage', 'mesh/ad-hoc connectivity requires separate radio checks')
        groups = components(graph)
        self.report('UNKNOWN' if incomplete_graph else 'FAIL' if len(groups) > 1 else 'PASS', 'components',
                    '%s; disconnected groups require explicitly defined links or routing' % groups if len(groups) > 1 else str(groups))
        endpoints = [e['name'] for g in ('stations', 'cars', 'hosts') for e in self.data.get(g, [])]
        pairs = []
        for a, b in itertools.permutations(endpoints, 2):
            offline = disconnected.intersection((a, b))
            if offline:
                self.report('UNKNOWN', a + ' -> ' + b, 'ping skipped; no Wi-Fi association for '
                            + ', '.join(sorted(offline)))
            else:
                pairs.append((a, b))
        def probe(pair):
            a, b = pair
            try:
                if a not in nodes or b not in addresses:
                    raise ValueError('missing source node or destination IPv4 address')
                out = self.command(['ping', '-n', '-c', '1', '-W', '1', '-w', '1', addresses[b]], nodes[a])
                return ('PASS' if '1 received' in out or '1 packets received' in out else 'FAIL', a + ' -> ' + b, 'ICMP probe: ' + out.strip())
            except RuntimeError as exc:
                return ('FAIL', a + ' -> ' + b, 'ping failed; check association, IP/subnet, cables and forwarding: ' + str(exc))
            except Exception as exc:
                return ('UNKNOWN', a + ' -> ' + b, str(exc))

        # Probes run in parallel (each in its own process, never through the
        # node's interactive shell), so failing pings no longer use up the
        # time budget the controller and flow-table checks below need.
        # Results are reported in pair order.
        probes = pairs[:self.options['max_pairs']]
        if probes:
            with ThreadPoolExecutor(max_workers=min(PING_WORKERS, len(probes))) as pool:
                for result in pool.map(probe, probes):
                    self.report(*result)
        if len(pairs) > self.options['max_pairs']:
            self.report('UNKNOWN', 'ping coverage', '%d directed pairs omitted by max_pairs' % (len(pairs) - self.options['max_pairs']))
        # Inspect after probes so reactive controllers have had a chance to install flows.
        for group in ('accessPoints', 'switches'):
            for entry in self.data.get(group, []):
                name = entry['name']
                try:
                    refs = self.command(['ovs-vsctl', '--timeout=1', 'get', 'Bridge', name, 'controller'])
                    refs = [r.strip() for r in refs.strip().strip('[]').replace('"', '').split(',') if r.strip()]
                    expected = self.data.get('start', {}).get(name, [])

                    def connection_states():
                        return [self.command(['ovs-vsctl', '--timeout=1', 'get', 'Controller', r, 'is_connected']).strip() for r in refs]
                    states = connection_states()
                    # A controller that came up a moment after the bridge is
                    # retried with backoff: give it a few seconds (within the
                    # budget) before calling it a failure.
                    settle = time.monotonic() + CONTROLLER_SETTLE
                    while expected and states and not all(s == 'true' for s in states) \
                            and time.monotonic() < min(settle, self.deadline - 1):
                        time.sleep(0.5)
                        states = connection_states()
                    if not states and not expected and entry.get('params', {}).get('failMode') == 'standalone':
                        self.report('SKIP', name + ' controller', 'standalone bridge has no controller')
                    else:
                        status = 'PASS' if states and all(s == 'true' for s in states) else 'FAIL' if expected else 'UNKNOWN'
                        self.report(status, name + ' controller',
                                    'connection states %s; expected controllers %s' % (states, expected))
                except Exception as exc:
                    self.report('UNKNOWN', name + ' controller', str(exc))
                try:
                    protocols = entry.get('params', {}).get('protocols')
                    argv = ['ovs-ofctl']
                    if protocols:
                        argv += ['-O', protocols if isinstance(protocols, str) else ','.join(protocols)]
                    out = self.command(argv + ['dump-flows', name])
                    rules = [line for line in out.splitlines() if 'actions=' in line]
                    usable = [r for r in rules if r.split('actions=', 1)[1].strip() not in ('', 'drop')]
                    self.report('PASS' if usable else 'FAIL', name + ' flow table',
                                '%d non-drop rules present; endpoint reachability is reported by ping' % len(usable)
                                if usable else 'no non-drop OpenFlow rules; check controller application and failMode')
                except Exception as exc:
                    self.report('UNKNOWN', name + ' flow table', str(exc))
        if len(endpoints) < 2:
            self.report('UNKNOWN', 'ping coverage', 'fewer than two endpoints')
        return self.results


def validate_network(net, data, enabled=None, emit=print):
    options = parse_options(data, enabled)
    if not options['enabled']:
        emit('[SKIP] connectivity: startup validation disabled')
        return []
    return Validator(net, data, options, emit).run()
