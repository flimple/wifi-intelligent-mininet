"""Design system (src/top/libs/ui_kit.py) and the GPU view math
(src/top/libs/gl_view.py). No display needed."""
import math
import unittest
from types import SimpleNamespace

from src.top.libs import custom_gui as gl_view
from src.top.libs import custom_gui as ui_kit
from src.top.libs.custom_gui import THEMES


class PaletteTests(unittest.TestCase):
    def test_both_themes_have_the_same_keys(self):
        self.assertEqual(set(THEMES['light']), set(THEMES['dark']))
        for key in ('bg', 'bar', 'btn', 'text', 'muted', 'accent', 'border',
                    'title_bg', 'title_fg', 'ok', 'warn', 'on_accent', 'ap',
                    'sta', 'rf', 'wall'):
            self.assertIn(key, THEMES['light'])

    def test_text_is_readable(self):
        for name, t in THEMES.items():
            with self.subTest(theme=name):
                self.assertGreaterEqual(ui_kit.contrast(t['text'], t['bg']),
                                        7.0)
                self.assertGreaterEqual(ui_kit.contrast(t['text'], t['bar']),
                                        7.0)
                self.assertGreaterEqual(ui_kit.contrast(t['muted'], t['bar']),
                                        4.5)
                self.assertGreaterEqual(ui_kit.contrast(t['on_accent'],
                                                        t['accent']), 3.0)
                self.assertGreaterEqual(ui_kit.contrast(t['title_fg'],
                                                        t['title_bg']), 7.0)


class MotionTests(unittest.TestCase):
    def tearDown(self):
        ui_kit.Motion.mode = 'smooth'

    def test_instant_mode_jumps_to_the_end(self):
        ui_kit.Motion.mode = 'instant'
        seen, done = [], []
        ui_kit.Tween(object(), 300, seen.append, lambda: done.append(1))
        self.assertEqual(seen, [1.0])
        self.assertEqual(done, [1])

    def test_smooth_camera_instant_and_blend(self):
        ui_kit.Motion.mode = 'instant'
        win = SimpleNamespace(yaw=0.0, pitch=0.0, scale=1.0, pan=[0, 0],
                              target=(0, 0, 0), root=None,
                              redraw=lambda: None)

        def change():
            win.yaw, win.scale, win.target = 1.0, 4.0, (10, 0, 0)
        ui_kit.smooth_camera(win, change)
        self.assertEqual((win.yaw, win.scale, win.target), (1.0, 4.0,
                                                            (10, 0, 0)))
        a = {'yaw': math.radians(170), 'pitch': 0, 'scale': 1, 'pan': [0, 0],
             'target': (0, 0, 0)}
        b = dict(a, yaw=math.radians(-170), scale=4)
        mid = ui_kit.camera_blend(a, b, 0.5)
        self.assertAlmostEqual(abs(mid['yaw']), math.pi, places=6)  # short way
        self.assertAlmostEqual(mid['scale'], 2.0)            # geometric zoom

    def test_easing_ends(self):
        for f in (ui_kit.ease_out, ui_kit.ease_in_out):
            self.assertEqual((f(0), f(1)), (0, 1))


class GuideTests(unittest.TestCase):
    def test_editor_steps_follow_the_workflow(self):
        first = lambda s: ui_kit.editor_steps(s)[0][1]   # noqa: E731
        self.assertEqual(first({}), 'tool:ap')
        self.assertEqual(first({'ap': 1}), 'tool:sta')
        self.assertEqual(first({'ap': 1, 'sta': 2, 'out_of_range': 1}),
                         'select:out_of_range')
        self.assertEqual(first({'ap': 2, 'sta': 2}), 'autoconf')
        done = ui_kit.editor_steps({'ap': 1, 'sta': 1, 'walls': 3,
                                    'security': True})
        self.assertEqual(done[-1][1], 'export')

    def test_viewer_steps(self):
        self.assertIsNone(ui_kit.viewer_steps({})[0][1])
        self.assertEqual(ui_kit.viewer_steps({'nodes': 3,
                                              'disconnected': 1})[0][1],
                         'select:disconnected')


class IntentTests(unittest.TestCase):
    NAMES = ('ap1', 'sta1', 'h1', 'Sta2')

    def spec(self, text):
        res = ui_kit.parse_intent(text, self.NAMES)
        return res[0][1] if res else None

    def test_add(self):
        self.assertEqual(self.spec('add 3 stations'), ('add', 'sta', 3))
        self.assertEqual(self.spec('place an access point'), ('add', 'ap', 1))
        self.assertEqual(self.spec('create two servers'), ('add', 'host', 2))
        self.assertEqual(self.spec('add 999 cars'), ('add', 'car', 50))
        self.assertEqual(ui_kit.parse_intent('add 2 switches')[0][0],
                         'Add 2 switches')

    def test_link_move_select_delete_use_real_names(self):
        self.assertEqual(self.spec('connect sta1 to ap1'),
                         ('link', 'sta1', 'ap1'))
        self.assertIsNone(self.spec('connect sta9 to ap1'))
        self.assertEqual(self.spec('move sta2 to 10 -4.5'),
                         ('move', 'Sta2', 10.0, -4.5))
        self.assertEqual(self.spec('go to h1'), ('select', 'h1'))
        self.assertEqual(self.spec('delete ap1'), ('delete', 'ap1'))

    def test_settings_and_verbs(self):
        self.assertEqual(self.spec('dark mode'), ('theme', 'dark'))
        self.assertEqual(self.spec('disable animations'),
                         ('animations', 'instant'))
        self.assertEqual(self.spec('save'), ('do', 'save'))
        self.assertEqual(self.spec('fix everything'), ('do', 'autoconf'))
        self.assertEqual(self.spec('top view'), ('do', 'top'))
        self.assertEqual(self.spec('station'), ('tool', 'sta'))
        self.assertEqual(ui_kit.parse_intent(''), [])
        self.assertEqual(ui_kit.parse_intent('xyzzy'), [])


def project(cam, w, h, x, y, z):
    """Editor.project(), copied: the reference the GL matrix must match."""
    tx, ty, tz = cam['target']
    dx, dy, dz = x - tx, y - ty, z - tz
    cy, sy = math.cos(cam['yaw']), math.sin(cam['yaw'])
    cp, sp = math.cos(cam['pitch']), math.sin(cam['pitch'])
    x1 = dx * cy - dy * sy
    y1 = dx * sy + dy * cy
    up = y1 * cp + dz * sp
    depth = y1 * sp - dz * cp
    return (w / 2 + cam['pan'][0] + x1 * cam['scale'],
            h / 2 + cam['pan'][1] - up * cam['scale'], depth)


class GLMathTests(unittest.TestCase):
    def test_matrix_matches_the_canvas_projection(self):
        cam = {'yaw': math.radians(-30), 'pitch': math.radians(55),
               'scale': 7.5, 'pan': [12.0, -30.0], 'target': (20, 10, 1.5)}
        m = gl_view.view_matrix(cam, 900, 600)
        for p in ((0, 0, 0), (40, -5, 3), (-12.5, 33, 0.5)):
            sx, sy, z = gl_view.apply(m, p)
            rx, ry, depth = project(cam, 900, 600, *p)
            self.assertAlmostEqual(sx, rx, places=6)
            self.assertAlmostEqual(sy, ry, places=6)
            self.assertAlmostEqual(z, -depth * cam['scale'], places=6)
        cm = gl_view.column_major(m)
        self.assertEqual(cm[12:15], [m[0][3], m[1][3], m[2][3]])

    def test_helpers(self):
        self.assertEqual(gl_view.rgb('#ff0080', 0.5),
                         (1.0, 0.0, 128 / 255.0, 0.5))
        pts = gl_view.circle(1, 2, 0, 3, n=8)
        self.assertEqual(len(pts), 8)
        for x, y, z in pts:
            self.assertAlmostEqual(math.hypot(x - 1, y - 2), 3)


class LabelTests(unittest.TestCase):
    def test_detail_level_by_zoom_and_crowd(self):
        from src.top.libs.custom_gui import detail_level
        self.assertEqual(detail_level('auto', 20, 5), 3)
        self.assertEqual(detail_level('auto', 8, 5), 2)
        self.assertEqual(detail_level('auto', 3, 5), 1)
        self.assertEqual(detail_level('auto', 1, 5), 0)
        self.assertEqual(detail_level('auto', 20, 100), 1)
        self.assertEqual(detail_level('all', 0.1, 500), 3)
        self.assertEqual(detail_level('names', 50, 1), 1)
        self.assertEqual(detail_level('off', 50, 1), 0)

    def test_declutter_keeps_the_important_label(self):
        from src.top.libs.custom_gui import Declutter, on_screen
        drawn = []

        class Cv(object):
            def create_text(self, x, y, text, **kw):
                drawn.append(text)
                return len(drawn)

            def bbox(self, i):
                return None
        d = Declutter()
        d.add(2, 100, 100, 'sta1', 10)
        d.add(1, 102, 101, 'ap1', 10)          # overlaps: AP wins
        d.add(0, 250, 300, 'selected', 10)     # always drawn
        d.add(2, 400, 100, 'far away', 10)
        d.add(2, 5000, 100, 'off screen', 10)
        hidden = d.flush(Cv(), 1000, 800)
        self.assertEqual(drawn, ['selected', 'ap1', 'far away'])
        self.assertEqual(hidden, 1)
        self.assertTrue(on_screen((10,), (10,), 100, 100))
        self.assertFalse(on_screen((-200, -100), (10,), 100, 100))


if __name__ == '__main__':
    unittest.main()
