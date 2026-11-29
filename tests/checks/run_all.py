#!/usr/bin/env python3
"""Live checks on a Mininet-WiFi machine (root):

    sudo python3 tests/checks/run_all.py [--only NAME ...] [--list]

Builds the check scenario (tests/checks/scenario.py) with build_network,
then:
  integrity     the saved sections validate against contracts/schema.py;
                every AP / station / host is up, stations sit on the AP and
                SSID of the plan, addresses are inside the VLAN subnet, the
                firewall ban is installed on h1
  zero_loss     0 % packet loss on every allowed path (station -> gateway,
                station <-> station in the VLAN, 50 pings each)
  wpa3_sae      right passphrase accepted, wrong passphrase refused
  eap_internal  WPA2-Enterprise via hostapd's EAP server: good account
                accepted, wrong password and rule-refused account refused
  eap_radius    WPA3-Enterprise via FreeRADIUS: the same three cases
  purpose       every station the AI model says should get service gets it
Every check prints PASS / FAIL with the reason; exit status 1 if any fails.
The network is always stopped and Mininet / Mininet-WiFi cleaned up.
Not part of `python3 -m unittest discover -s tests` (no __init__.py here).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
sys.path[:0] = [HERE, ROOT, os.path.join(ROOT, 'src', 'top', 'libs'),
                os.path.join(ROOT, 'src', 'ai')]

import scenario  # noqa: E402

CHECKS = ('integrity', 'zero_loss', 'wpa3_sae', 'eap_internal',
          'eap_radius', 'purpose')
CTRL = '/var/run/wpa_supplicant_check'
CONF_DIR = tempfile.gettempdir()        # a 0700 dir once main() runs
RESULTS = os.path.join(ROOT, 'src', 'top', 'data', 'results', 'checks.json')


class Failed(Exception):
    pass


def need(cond, msg):
    if not cond:
        raise Failed(msg)


# ------------------------------------------------------------ helpers ----
def radio(sta):
    return next(iter(sta.wintfs.values())).name


def ping_loss(node, ip, count=50):
    out = node.cmd('ping -c %d -i 0.2 -W 1 %s' % (count, ip))
    m = re.search(r'([\d.]+)% packet loss', out)
    return float(m.group(1)) if m else 100.0


def link_info(sta):
    out = sta.cmd('iw dev %s link' % radio(sta))
    ssid = re.search(r'SSID:\s*(.+)', out)
    return ('Connected to' in out), (ssid.group(1).strip() if ssid else '')


def supplicant(sta, network, timeout=20.0):
    """Run our own wpa_supplicant with one network block; True when the
    authentication completes (wpa_state=COMPLETED)."""
    intf = radio(sta)
    sta.cmd('pkill -f "wpa_supplicant.*%s" ; sleep 0.5' % intf)
    conf = os.path.join(CONF_DIR, 'check-%s.conf' % intf)
    fd = os.open(conf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as fh:      # namespaces share the filesystem
        fh.write('ctrl_interface=%s\nnetwork={\n%s\n}\n' % (CTRL, '\n'.join(
            ' %s=%s' % kv for kv in network.items())))
    sta.cmd('wpa_supplicant -B -i %s -c %s -D nl80211 >/dev/null 2>&1'
            % (intf, conf))
    state = ''
    end = time.time() + timeout
    while time.time() < end:
        state = sta.cmd('wpa_cli -p %s -i %s status' % (CTRL, intf))
        if 'wpa_state=COMPLETED' in state:
            break
        time.sleep(1.0)
    os.remove(conf)
    return 'wpa_state=COMPLETED' in state


def sae_net(ssid, pw):
    return {'ssid': '"%s"' % ssid, 'key_mgmt': 'SAE',
            'sae_password': '"%s"' % pw, 'ieee80211w': '2'}


def eap_net(ssid, ident, pw, wpa3=False):
    n = {'ssid': '"%s"' % ssid,
         'key_mgmt': 'WPA-EAP-SHA256' if wpa3 else 'WPA-EAP',
         'eap': 'PEAP', 'identity': '"%s"' % ident,
         'password': '"%s"' % pw, 'phase2': '"auth=MSCHAPV2"'}
    if wpa3:
        n['ieee80211w'] = '2'
    return n


# ------------------------------------------------------------- checks ----
def check_integrity(ctx):
    from custom_edit import schema_problems
    probs = schema_problems(ctx['nd'])
    need(not probs, 'schema: ' + '; '.join(probs[:5]))
    net = ctx['net']
    for ap in net.aps:
        for intf in ap.wintfs.values():
            out = ap.cmd('ip link show %s' % intf.name)
            need('state UP' in out or 'UP' in out.split('>')[0],
                 '%s: %s is down' % (ap.name, intf.name))
    for sta_name, (ap, ssid, _, _) in scenario.PLAN.items():
        ok, got = link_info(net.get(sta_name))
        need(ok, '%s is not associated' % sta_name)
        need(got == ssid, '%s is on SSID %r, plan says %r'
             % (sta_name, got, ssid))
    import ipaddress
    subnet = ipaddress.ip_network(ctx['nd']['vlans'][0]['subnet'])
    for st in net.stations:
        need(st.IP() and ipaddress.ip_address(st.IP()) in subnet,
             '%s address %s is outside %s' % (st.name, st.IP(), subnet))
    rules = net.get('h1').cmd('iptables -S; nft list ruleset 2>/dev/null')
    need(scenario.BANNED in rules, 'h1 has no rule for the banned %s'
         % scenario.BANNED)
    return 'schema ok, %d APs up, %d stations on plan' % (
        len(net.aps), len(scenario.PLAN))


def check_zero_loss(ctx):
    net = ctx['net']
    gw = ctx['nd']['vlans'][0]['gateway']
    stas = [net.get(n) for n in scenario.PLAN]
    paths = [(s, gw) for s in stas] + [
        (a, b.IP()) for i, a in enumerate(stas) for b in stas[i + 1:]]
    bad = []
    for node, ip in paths:
        loss = ping_loss(node, ip)
        if loss > 0:
            bad.append('%s -> %s %.0f %%' % (node.name, ip, loss))
    need(not bad, 'loss on ' + ', '.join(bad))
    return '%d paths, 50 pings each, 0 %% loss' % len(paths)


def _restore(ctx, sta_name):
    """Back on the plan's network with the right credentials."""
    ap, ssid, sec, _ = scenario.PLAN[sta_name]
    s = ctx['secrets']
    sta = ctx['net'].get(sta_name)
    if sec == 'wpa3-sae':
        return supplicant(sta, sae_net(ssid, s['sae']))
    ident = {'sta2': 'alice', 'sta3': 'bob'}[sta_name]
    return supplicant(sta, eap_net(ssid, '%s@check.test' % ident, s[ident],
                                   wpa3=sec == 'wpa3-enterprise'))


def check_wpa3_sae(ctx):
    sta = ctx['net'].get('sta1')
    ssid = scenario.PLAN['sta1'][1]
    need(not supplicant(sta, sae_net(ssid, 'wrong-' + ctx['secrets']['sae']),
                        timeout=12), 'wrong SAE passphrase was accepted')
    need(_restore(ctx, 'sta1'), 'right SAE passphrase was refused')
    return 'wrong passphrase refused, right one accepted'


def _eap(ctx, sta_name, wpa3):
    sta = ctx['net'].get(sta_name)
    ssid = scenario.PLAN[sta_name][1]
    s = ctx['secrets']
    need(not supplicant(sta, eap_net(ssid, 'alice@check.test', 'wrong',
                                     wpa3), timeout=12),
         'wrong password was accepted')
    need(not supplicant(sta, eap_net(ssid, 'carol@check.test', s['carol'],
                                     wpa3), timeout=12),
         'carol (rule visitors-out) was accepted')
    need(_restore(ctx, sta_name), 'the allowed account was refused')
    return 'wrong password and refused account rejected, allowed accepted'


def check_eap_internal(ctx):
    return _eap(ctx, 'sta2', wpa3=False)


def check_eap_radius(ctx):
    return _eap(ctx, 'sta3', wpa3=True)


def check_purpose(ctx):
    import planner
    nd = ctx['nd']
    aps, env = planner.aps_of(nd), planner.radio_env(nd)
    gw = nd['vlans'][0]['gateway']
    bad, good = [], 0
    for e in nd['stations']:
        p = planner._pos(e['params'])
        f, _ = planner.features_at(p, aps, env)
        if planner.throughput(f[0], f[5], env['noise']) < \
                planner.TARGET_MBPS:
            continue                      # the model expects poor service
        good += 1
        sta = ctx['net'].get(e['name'])
        ok, _ = link_info(sta)
        if not ok or ping_loss(sta, gw, 20) > 0:
            bad.append(e['name'])
    need(not bad, 'expected service but none: ' + ', '.join(bad))
    return '%d stations predicted good, all served' % good


# --------------------------------------------------------------- main ----
def cleanup():
    import launcher
    subprocess.call(launcher.clean_command(), shell=True,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--only', nargs='+', choices=CHECKS)
    ap.add_argument('--list', action='store_true')
    a = ap.parse_args(argv)
    if a.list:
        print('\n'.join(CHECKS))
        return 0
    if not hasattr(os, 'geteuid') or os.geteuid() != 0:
        sys.exit('run as root: sudo python3 tests/checks/run_all.py')
    sys.path.insert(0, os.path.join(ROOT, 'src', 'top'))
    from custom_edit import build_network
    tmp = tempfile.mkdtemp(prefix='wifi-checks-')
    os.chmod(tmp, 0o700)
    global CONF_DIR
    CONF_DIR = tmp
    auth = os.path.join(tmp, 'auth', 'auth.json')
    nd, secrets_ = scenario.make(auth)
    scenario.write_auth_db(auth, secrets_)
    os.environ['CHECK_RADIUS_SECRET'] = secrets_.get(
        'radius', 'r-' + secrets_['sae'])
    os.makedirs(CTRL, exist_ok=True)
    results, net = [], None
    try:
        cleanup()
        net = build_network(nd, validate=False)
        time.sleep(5)                      # associations and EAP settle
        ctx = {'nd': nd, 'net': net, 'secrets': secrets_}
        for name in a.only or CHECKS:
            t0 = time.time()
            try:
                msg = globals()['check_' + name](ctx)
                results.append((name, True, msg))
            except Failed as e:
                results.append((name, False, str(e)))
            except Exception as e:      # a broken check is a failure
                traceback.print_exc()
                results.append((name, False, '%s: %s' % (type(e).__name__,
                                                         e)))
            print('%-13s %s  %s  (%.1f s)' % (
                name, 'PASS' if results[-1][1] else 'FAIL', results[-1][2],
                time.time() - t0), flush=True)
    finally:
        if net is not None:
            try:
                net.stop()
            except Exception:
                traceback.print_exc()
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)
    failed = [r for r in results if not r[1]]
    print('\n%d / %d PASS' % (len(results) - len(failed), len(results)))
    if not results:
        return 1
    os.makedirs(os.path.dirname(RESULTS), exist_ok=True)
    with open(RESULTS, 'w') as fh:              # local data/, not in Git
        json.dump({'time': time.strftime('%Y-%m-%d %H:%M:%S'),
                   'results': [{'check': n, 'pass': ok, 'detail': m}
                               for n, ok, m in results]}, fh, indent=2)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
