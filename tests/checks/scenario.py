"""The check scenario: the office sample with one VLAN, a firewall ban and
three secured SSIDs (WPA3-SAE, WPA2-Enterprise through hostapd's internal
EAP, WPA3-Enterprise through FreeRADIUS). Secrets and demo accounts are
made at run time and never written to tracked files.

Pure Python: also imported by tests/test_editor.py (schema check, no root).
"""
import copy
import json
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OFFICE = ROOT / 'src' / 'top' / 'resources' / 'office_baseline.json'
BANNED = '192.168.30.250'           # unused address, must show up in h1's rules

# station -> (AP, SSID, security, auth service)
PLAN = {'sta1': ('ap1', 'Check-SAE', 'wpa3-sae', ''),
        'sta2': ('ap3', 'Check-EAP', 'wpa2-enterprise', 'internal-eap'),
        'sta3': ('ap4', 'Check-RAD', 'wpa3-enterprise', 'radius')}


def make(auth_path, seed_secrets=None):
    """(topology dict, secrets dict). auth_path: absolute path of the
    account database the simulator reads (written by write_auth_db)."""
    s = dict(seed_secrets or {})
    s.setdefault('sae', 'sae-' + secrets.token_urlsafe(9))
    s.setdefault('alice', secrets.token_urlsafe(9))      # allowed
    s.setdefault('bob', secrets.token_urlsafe(9))        # allowed
    s.setdefault('carol', secrets.token_urlsafe(9))      # refused by rule
    nd = json.loads(OFFICE.read_text())
    nd['vlans'] = [{'id': 10, 'name': 'staff', 'subnet': '192.168.30.0/24',
                    'gateway': '192.168.30.10', 'router': 'h1',
                    'ssids': [v[1] for v in PLAN.values()]}]
    nd['firewalls'] = [{'node': 'h1', 'default': 'accept', 'rules': [],
                        'banned': [BANNED], 'allowed': []}]
    nd['auth'] = [{'name': 'internal-eap', 'kind': 'internal',
                   'database': str(auth_path)},
                  {'name': 'radius', 'kind': 'freeradius', 'node': 'h1',
                   'database': str(auth_path),
                   'secret_env': 'CHECK_RADIUS_SECRET'}]
    aps = dict((e['name'], e) for e in nd['accessPoints'])
    stas = dict((e['name'], e) for e in nd['stations'])
    for sta, (ap, ssid, sec, auth) in PLAN.items():
        rec = {'ssid': ssid, 'vlan': 'staff', 'security': sec}
        if sec == 'wpa3-sae':
            rec['passphrase'] = s['sae']
        else:
            rec.update(auth=auth, eap='peap')
        aps[ap].setdefault('x', {})['ssids'] = [rec]
        aps[ap]['params']['ssid'] = ssid
        ident = {'sta2': 'alice', 'sta3': 'bob'}.get(sta)
        cred = {'ssid': ssid}
        if ident:
            cred.update(identity='%s@check.test' % ident,
                        password=s[ident])
        else:
            cred['password'] = s['sae']
        stas[sta].setdefault('x', {})['credentials'] = cred
    for l in nd['links']:
        if l.get('type') == 'wired':
            ends = (l['node1'], l['node2'])
            port = {'mode': 'access', 'vlan': 10} if 'h1' in ends else \
                {'mode': 'trunk', 'trunks': [10]}
            l.setdefault('params', {})['x'] = {'vlan': port}
    return nd, s


def auth_db(s):
    """contracts/authdb.py file content for the scenario's accounts."""
    return {'version': 1,
            'accounts': [
                {'identity': 'alice@check.test', 'password': s['alice'],
                 'attributes': {'level': 3, 'department': 'it'}},
                {'identity': 'bob@check.test', 'password': s['bob'],
                 'attributes': {'level': 2, 'department': 'sales'}},
                {'identity': 'carol@check.test', 'password': s['carol'],
                 'attributes': {'level': 1, 'department': 'visitor'}}],
            'rules': [
                {'name': 'staff', 'when': [['level', '>=', 2]],
                 'vlan': 'staff', 'allow': True},
                {'name': 'visitors-out', 'when': [], 'allow': False}],
            'default': {'allow': False}}


def write_auth_db(path, s):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as fh:
        json.dump(auth_db(s), fh, indent=2)
    os.chmod(path, 0o600)


def copy_without_secrets(nd):
    """For logs: the topology with every password replaced."""
    nd = copy.deepcopy(nd)
    for key in ('accessPoints', 'stations'):
        for e in nd.get(key) or []:
            x = e.get('x') or {}
            for r in x.get('ssids') or []:
                if 'passphrase' in r:
                    r['passphrase'] = '***'
            if 'password' in (x.get('credentials') or {}):
                x['credentials']['password'] = '***'
    return nd
