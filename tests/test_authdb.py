"""Auth database (src/top/libs/authdb.py, contract contracts/authdb.py)."""
import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

from src.top.libs.custom_gui import authdb


def sample(path):
    db = authdb.open_db(path)
    db.add_account('alice@x.test', 'alice-pw',
                   {'level': 3, 'department': 'it', 'tags': ['vpn']})
    db.add_account('carol@x.test', 'carol-pw',
                   {'level': 1, 'department': 'visitor'})
    db.add_account('dave@x.test', authdb.hash_password('dave-pw'),
                   {'level': 2, 'department': 'sales'})
    db.set_rules([
        {'name': 'managers', 'when': [['level', '>=', 3]],
         'ssids': ['Corp-Staff'], 'vlan': 'staff', 'allow': True},
        {'name': 'sales', 'when': [['department', 'in', ['sales', 'hr']]],
         'vlan': 'sales', 'allow': True},
        {'name': 'vpn', 'when': [], 'any': [['tags', 'contains', 'vpn'],
                                             ['department', 'matches', '^ad']],
         'vlan': 'vpn', 'allow': True},
        {'name': 'visitors', 'when': [['level', '<', 2]], 'allow': False}])
    db.save()
    return db


class AuthDBTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'auth', 'auth.json')
        self.db = sample(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_matching_rule_decides(self):
        d = self.db.decide('alice@x.test', 'Corp-Staff')
        self.assertEqual((d['allow'], d['vlan'], d['rule']),
                         (True, 'staff', 'managers'))
        d = self.db.decide('alice@x.test', 'Corp-Guest')   # ssid filter
        self.assertEqual((d['rule'], d['vlan']), ('vpn', 'vpn'))
        d = self.db.decide('carol@x.test', 'Corp-Staff')
        self.assertEqual((d['allow'], d['vlan'], d['rule']),
                         (False, None, 'visitors'))
        d = self.db.decide('dave@x.test', 'Corp-Staff')
        self.assertEqual(d['vlan'], 'sales')
        d = self.db.decide('nobody@x.test', 'Corp-Staff')
        self.assertFalse(d['allow'])
        self.assertIn('unknown', d['reason'])

    def test_passwords_clear_and_hashed(self):
        self.assertTrue(self.db.check_password('alice@x.test', 'alice-pw'))
        self.assertFalse(self.db.check_password('alice@x.test', 'nope'))
        self.assertTrue(self.db.check_password('dave@x.test', 'dave-pw'))
        self.assertFalse(self.db.decide('alice@x.test', 'Corp-Staff',
                                        password='nope')['allow'])
        self.assertTrue(self.db.decide('alice@x.test', 'Corp-Staff',
                                       password='alice-pw')['allow'])

    def test_missing_attribute_is_false_and_default_policy(self):
        db = authdb.open_db(os.path.join(self.tmp.name, 'other.json'))
        db.add_account('eve@x.test', 'pw', {})
        db.set_rules([{'name': 'r', 'when': [['level', '!=', 5]]}])
        self.assertEqual(db.decide('eve@x.test', 'S')['reason'],
                         'default policy')
        db.data['default'] = {'allow': True, 'vlan': 'guest'}
        self.assertEqual(db.decide('eve@x.test', 'S')['vlan'], 'guest')

    def test_decide_rereads_the_file_when_it_changes(self):
        other = authdb.open_db(self.path)            # e.g. the editor
        other.update_account('carol@x.test', attributes={'level': 3})
        time.sleep(0.01)
        other.save()
        d = self.db.decide('carol@x.test', 'Corp-Staff')
        self.assertEqual((d['allow'], d['rule']), (True, 'managers'))
        if os.name == 'posix':
            self.assertEqual(oct(os.stat(self.path).st_mode & 0o777), '0o600')

    def test_accounts_crud_and_relative_path(self):
        self.db.remove_account('carol@x.test')
        self.assertEqual([a['identity'] for a in self.db.accounts()],
                         ['alice@x.test', 'dave@x.test'])
        with self.assertRaises(KeyError):
            self.db.update_account('carol@x.test', password='x')
        self.assertTrue(authdb.resolve('auth/a.json').endswith(
            os.path.join('src', 'top', 'data', 'auth', 'a.json')))

    def test_freeradius_exec_hooks(self):
        vlans = os.path.join(self.tmp.name, 'vlans.json')
        with open(vlans, 'w') as fh:
            json.dump([{'name': 'staff', 'id': 10}], fh)

        def call(cmd, user, ssid='Corp-Staff'):
            env = {'USER_NAME': '"%s"' % user,
                   'CALLED_STATION_ID': '"02-00-00-00-00-01:%s"' % ssid}
            out = io.StringIO()
            with mock.patch.dict(os.environ, env), redirect_stdout(out), \
                    mock.patch('sys.stderr', io.StringIO()):
                code = authdb.radius_main([cmd, self.path, vlans])
            return code, out.getvalue()
        code, out = call('radius-authorize', 'alice@x.test')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), 'Cleartext-Password := "alice-pw"')
        code, out = call('radius-post-auth', 'alice@x.test')
        self.assertIn('Tunnel-Private-Group-Id := "10"', out)
        self.assertEqual(call('radius-authorize', 'carol@x.test')[0], 1)
        self.assertEqual(call('bad', 'x')[0], 2)


if __name__ == '__main__':
    unittest.main()
