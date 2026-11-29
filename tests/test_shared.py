"""Shared modules (walls.py, fsutil.py, ui_common.py). Owner: the merger."""
from tests.helpers import *  # noqa: F401,F403  (imports, ROOT, OFFICE, gui, fakes)
from tests.helpers import (FakePropagationModel, fake_mininet, small_topology,
                           _display, ROOT, OFFICE, gui)


class WallRegistryTests(unittest.TestCase):
    def setUp(self):
        self.mods, _ = fake_mininet()
        self.pm = self.mods['mn_wifi.propagationModels'].PropagationModel
        self.patcher = patch.dict(sys.modules, self.mods)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def rssi(self):
        node = lambda x: SimpleNamespace(getxyz=lambda: (x, 0.0, 0.0))
        return self.pm(SimpleNamespace(node=node(0.0)),
                       SimpleNamespace(node=node(10.0))).rssi

    def test_apply_move_and_clear(self):
        wall = {'name': 'w1', 'x': 5.0, 'y': 0.0, 'z': 0.0, 'length': 4.0,
                'thickness': 0.2, 'rotation': 90.0, 'height': 0.0,
                'loss': 8.0, 'material': 'custom'}
        walls.apply_walls([wall])
        self.assertEqual(self.rssi(), -48.0)
        self.assertTrue(walls.update_active_wall('w1', y=50.0))   # moved away
        self.assertEqual(self.rssi(), -40.0)
        self.assertFalse(walls.update_active_wall('nope', y=0.0))
        walls.update_active_wall('w1', y=0.0)
        walls.apply_walls([])                                   # clears
        self.assertEqual(self.rssi(), -40.0)
        walls.apply_walls([wall])                               # hook once
        walls.apply_walls([wall])
        self.assertEqual(self.rssi(), -48.0)


class FsutilTests(unittest.TestCase):
    def test_atomic_write_and_owner_matching(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'a.json')
            fsutil.atomic_write(path, 'one')
            fsutil.atomic_write(path, 'two')
            self.assertEqual(Path(path).read_text(), 'two')
            self.assertFalse(os.path.exists(path + '.tmp'))
            with patch.object(fsutil.os, 'geteuid', return_value=0), \
                    patch.dict(os.environ, {'SUDO_UID': '1234', 'SUDO_GID': '99'}), \
                    patch.object(fsutil.os, 'chown') as chown:
                fsutil.match_owner(os.path.join(tmp, 'new'))
                chown.assert_called_once_with(os.path.join(tmp, 'new'), 1234, 99)
                chown.reset_mock()
                fsutil.match_owner(path + '.x', like=path)
                st = os.stat(path)
                chown.assert_called_once_with(path + '.x', st.st_uid, st.st_gid)


class SharedNavigationTests(unittest.TestCase):
    def win(self):
        w = SimpleNamespace(yaw=0.0, pitch=0.5, scale=10.0, pan=[0.0, 0.0],
                            user_view=False, redraws=0)
        w.size = lambda: (800, 600)
        w.redraw = lambda: setattr(w, 'redraws', w.redraws + 1)
        w.fit = Mock()
        return w

    def test_camera_helpers_and_keys(self):
        w = self.win()
        ui_common.cam_pan(w, 10, -5)
        self.assertEqual(w.pan, [10.0, -5.0])
        ui_common.cam_zoom(w, 2.0, 400, 300)           # zoom at the centre
        self.assertEqual(w.scale, 20.0)
        ui_common.cam_rotate(w, 0.1, 10.0)               # pitch is clamped
        self.assertEqual(w.pitch, ui_common.PITCH_MAX)
        self.assertTrue(w.user_view)
        key = lambda k, state=0: SimpleNamespace(keysym=k, state=state)
        self.assertTrue(ui_common.nav_key(w, key('Home')))
        w.fit.assert_called_once_with()
        self.assertTrue(ui_common.nav_key(w, key('Left', 0x0001)))  # rotate
        self.assertFalse(ui_common.nav_key(w, key('q')))

    def test_quality_levels_adapt(self):
        perf = ui_common.Perf('auto')
        for _ in range(5):
            perf.record(0.2)                             # slow frames
        self.assertNotEqual(perf.level, 'high')
        perf.set_mode('low')
        self.assertEqual(perf.q('rings'), (0,))


if __name__ == '__main__':
    unittest.main()
