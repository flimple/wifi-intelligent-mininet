#!/usr/bin/env python3
"""The authentication database (contract: contracts/authdb.py).

Accounts with attributes and ordered access rules, in one JSON file read at
run time: decide() re-reads the file when it changed, so an edit applies at
the next login without restarting anything. Pure Python (no Tk, no
Mininet).

FreeRADIUS calls this file at every login (rlm_exec, see
runtime/security.py):

    authdb.py radius-authorize DB VLANS_JSON    (env USER_NAME, CALLED_STATION_ID)
        prints  Cleartext-Password := "..."      exit 0, or exit 1 (refused)
    authdb.py radius-post-auth DB VLANS_JSON
        prints  the Tunnel-* attributes of the decided VLAN
"""
import hashlib
import hmac
import json
import os
import re
import sys

OPERATORS = ('==', '!=', '>', '>=', '<', '<=', 'in', 'not_in', 'contains',
             'matches')
DEFAULT_PATH = 'auth/auth.json'          # relative to src/top/data/
DATA_DIR = os.path.normpath(os.path.join(os.path.dirname(
    os.path.abspath(__file__)), '..', 'data'))


def _empty():
    return {'version': 1, 'accounts': [], 'rules': [],
            'default': {'allow': False}}


def hash_password(password, salt=None, rounds=100000):
    """pbkdf2_sha256$rounds$salt$hex. Only for PSK-free logins: MSCHAPv2
    (PEAP) needs the clear password, so EAP accounts keep it in clear."""
    salt = salt or os.urandom(8).hex()
    dk = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(),
                             rounds)
    return 'pbkdf2_sha256$%d$%s$%s' % (rounds, salt, dk.hex())


def _check(stored, given):
    if stored is None or given is None:
        return False
    if stored.startswith('pbkdf2_sha256$'):
        try:
            _, rounds, salt, want = stored.split('$')
            dk = hashlib.pbkdf2_hmac('sha256', given.encode(), salt.encode(),
                                     int(rounds)).hex()
        except ValueError:
            return False
        return hmac.compare_digest(dk, want)
    return hmac.compare_digest(str(stored), str(given))


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def condition_holds(cond, attrs):
    """[attribute, op, value]; a missing attribute is false."""
    try:
        attr, op, value = cond
    except (TypeError, ValueError):
        return False
    if attr not in attrs or op not in OPERATORS:
        return False
    a = attrs[attr]
    if op in ('==', '!='):
        same = a == value or (_num(a) is not None and _num(a) == _num(value))
        return same if op == '==' else not same
    if op in ('>', '>=', '<', '<='):
        x, y = _num(a), _num(value)
        if x is None or y is None:
            return False
        return {'>': x > y, '>=': x >= y, '<': x < y, '<=': x <= y}[op]
    if op in ('in', 'not_in'):
        vals = value if isinstance(value, (list, tuple)) else [value]
        found = a in vals or str(a) in [str(v) for v in vals]
        return found if op == 'in' else not found
    if op == 'contains':
        return str(value) in a if isinstance(a, str) else \
            (value in a if isinstance(a, (list, tuple)) else False)
    try:                                         # matches
        return re.search(str(value), str(a)) is not None
    except re.error:
        return False


def rule_matches(rule, attrs, ssid):
    ssids = rule.get('ssids') or []
    if ssids and ssid not in ssids:
        return False
    if not all(condition_holds(c, attrs) for c in rule.get('when') or []):
        return False
    group = rule.get('any') or []
    return not group or any(condition_holds(c, attrs) for c in group)


class JsonAuthDB(object):
    def __init__(self, path):
        self.path = path
        self.data = _empty()
        self._mtime = None
        self.load()

    # -- storage
    def load(self):
        try:
            st = os.stat(self.path)
            with open(self.path) as fh:
                d = json.load(fh)
        except FileNotFoundError:
            self.data, self._mtime = _empty(), None
            return
        self.data = dict(_empty(), **d)
        self._mtime = (st.st_mtime_ns, st.st_size)

    def _fresh(self):
        try:
            st = os.stat(self.path)
            now = (st.st_mtime_ns, st.st_size)
        except FileNotFoundError:
            now = None
        if now != self._mtime:
            self.load()

    def save(self):
        d = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(d, exist_ok=True)
        tmp = self.path + '.tmp'
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as fh:
            json.dump(self.data, fh, indent=2)
            fh.write('\n')
        os.replace(tmp, self.path)
        st = os.stat(self.path)
        self._mtime = (st.st_mtime_ns, st.st_size)

    # -- accounts
    def accounts(self):
        return self.data['accounts']

    def _account(self, identity):
        for a in self.data['accounts']:
            if a.get('identity') == identity:
                return a
        return None

    def add_account(self, identity, password, attributes=None):
        if not identity:
            raise ValueError('an account needs an identity')
        self.remove_account(identity)
        self.data['accounts'].append({'identity': identity,
                                      'password': password,
                                      'attributes': dict(attributes or {})})

    def update_account(self, identity, **changes):
        a = self._account(identity)
        if a is None:
            raise KeyError(identity)
        a.update(changes)

    def remove_account(self, identity):
        self.data['accounts'] = [a for a in self.data['accounts']
                                 if a.get('identity') != identity]

    # -- rules
    def rules(self):
        return self.data['rules']

    def set_rules(self, rules):
        self.data['rules'] = [dict(r) for r in rules]

    # -- decisions (read at every login)
    def check_password(self, identity, password):
        self._fresh()
        a = self._account(identity)
        return bool(a) and _check(a.get('password'), password)

    def decide(self, identity, ssid, password=None):
        self._fresh()
        a = self._account(identity)
        if a is None:
            return {'allow': False, 'vlan': None, 'rule': None,
                    'reason': 'unknown identity %s' % identity}
        if password is not None and not _check(a.get('password'), password):
            return {'allow': False, 'vlan': None, 'rule': None,
                    'reason': 'wrong password'}
        attrs = a.get('attributes') or {}
        for r in self.data.get('rules') or []:
            if rule_matches(r, attrs, ssid):
                allow = bool(r.get('allow', True))
                return {'allow': allow,
                        'vlan': r.get('vlan') if allow else None,
                        'rule': r.get('name'),
                        'reason': 'rule %s %s' % (
                            r.get('name'), 'allows' if allow else 'refuses')}
        dflt = self.data.get('default') or {}
        allow = bool(dflt.get('allow', False))
        return {'allow': allow, 'vlan': dflt.get('vlan') if allow else None,
                'rule': None, 'reason': 'default policy'}


def resolve(path=None):
    path = path or DEFAULT_PATH
    return os.path.normpath(path if os.path.isabs(path) else
                            os.path.join(DATA_DIR, path))


def open_db(path=None):
    """Open (or create empty) the database; path relative to src/top/data/
    unless absolute."""
    return JsonAuthDB(resolve(path))


# ------------------------------------------------------ FreeRADIUS exec ----
def _ssid_of(called_station_id):
    """Called-Station-Id is 'aa-bb-cc-dd-ee-ff:SSID'."""
    s = (called_station_id or '').strip('"')
    return s.split(':', 1)[1] if ':' in s else ''


def _radius_quote(s):
    return '"%s"' % str(s).replace('\\', '\\\\').replace('"', '\\"')


def radius_main(argv):
    if len(argv) != 3 or argv[0] not in ('radius-authorize',
                                         'radius-post-auth'):
        sys.stderr.write(__doc__)
        return 2
    cmd, db_path, vlans_path = argv
    ident = os.environ.get('USER_NAME', '').strip('"')
    ssid = _ssid_of(os.environ.get('CALLED_STATION_ID'))
    d = JsonAuthDB(db_path).decide(ident, ssid)
    if not d['allow']:
        sys.stderr.write('authdb: %s refused on %s: %s\n'
                         % (ident, ssid, d['reason']))
        return 1
    if cmd == 'radius-authorize':
        a = JsonAuthDB(db_path)._account(ident)
        print('Cleartext-Password := %s' % _radius_quote(a['password']))
        return 0
    try:
        with open(vlans_path) as fh:
            ids = dict((v['name'], int(v['id'])) for v in json.load(fh))
    except (OSError, ValueError, KeyError):
        ids = {}
    if d['vlan'] in ids:
        print('Tunnel-Type := VLAN, Tunnel-Medium-Type := IEEE-802, '
              'Tunnel-Private-Group-Id := "%d"' % ids[d['vlan']])
    return 0


if __name__ == '__main__':
    sys.exit(radius_main(sys.argv[1:]))
