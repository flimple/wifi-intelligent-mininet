"""Viewer (custom_gui.py). Owner: D1."""
from tests.helpers import *  # noqa: F401,F403  (imports, ROOT, OFFICE, gui, fakes)
from tests.helpers import (FakePropagationModel, fake_mininet, small_topology,
                           _display, ROOT, OFFICE, gui)


class ViewerTests(unittest.TestCase):
    def test_prefix_is_kept_when_ip_typed_without_mask(self):
        intf = SimpleNamespace(name='sta1-wlan0', prefixLen=24)
        node = SimpleNamespace(name='sta1', wintfs={0: intf}, intfs={},
                               params={'ip': '192.168.10.11/24'},
                               waiting=False, setIP=Mock())
        g = gui.WifiGUI.__new__(gui.WifiGUI)
        g.net = SimpleNamespace(nameToNode={'sta1': node}, stations=[node],
                                cars=[], aps=[])
        g._notice = Mock()
        g._live('sta1', {'ip': '192.168.10.50'})
        node.setIP.assert_called_once_with('192.168.10.50', prefixLen=24,
                                           intf='sta1-wlan0')
        self.assertEqual(gui._prefix_len(SimpleNamespace(params={'ip': '1.2.3.4/16'})), 16)
        self.assertEqual(gui._prefix_len(SimpleNamespace(params={})), 8)

    def test_moves_wait_while_a_shell_is_busy(self):
        node = SimpleNamespace(name='sta1', wintfs={0: object()}, waiting=True,
                               setPosition=Mock())
        g = gui.WifiGUI.__new__(gui.WifiGUI)
        g.net = SimpleNamespace(nameToNode={'sta1': node}, stations=[node],
                                cars=[], aps=[])
        g.overrides, g._pending_moves, g._walls_dirty = {}, {}, False
        g._apply_move('sta1', 1.0, 2.0, 0.0)
        node.setPosition.assert_not_called()
        node.waiting = False
        g._retry_pending()
        node.setPosition.assert_called_once_with('1.00,2.00,0.00')
        self.assertEqual(g._pending_moves, {})

    def test_wall_drag_moves_the_applied_wall_and_relinks(self):
        sta = SimpleNamespace(name='sta1', waiting=False, configLinks=Mock())
        g = gui.WifiGUI.__new__(gui.WifiGUI)
        g.net = SimpleNamespace(nameToNode={}, stations=[sta], cars=[], aps=[])
        g.layout = {'walls': [{'name': 'w1', 'x': 0.0, 'y': 0.0}]}
        g._walls_dirty, g.allow_move = False, True
        with patch.object(gui, 'update_active_wall', return_value=True) as upd:
            g._handle(('wall_move', 0, 3.0, 4.0))
        upd.assert_called_once_with('w1', x=3.0, y=4.0)
        sta.configLinks.assert_called_once_with()
        self.assertEqual(g.layout['walls'][0]['x'], 3.0)

    def test_viewer_cli_output_only_captures_its_own_thread(self):
        real, got = io.StringIO(), []
        proxy = gui._ThreadStdout(real, threading.current_thread(), got.append)
        proxy.write('mine')
        t = threading.Thread(target=lambda: proxy.write('other'))
        t.start()
        t.join()
        self.assertEqual(got, ['mine'])
        self.assertEqual(real.getvalue(), 'other')


@unittest.skipUnless(os.environ.get('DISPLAY') and _display(),
                     'needs Tkinter and a display')
class ViewerNavigationTests(unittest.TestCase):
    def test_viewer_has_the_editor_controls(self):
        import queue
        with tempfile.TemporaryDirectory() as home, \
                patch.dict(os.environ, {'HOME': home}):
            inq = queue.Queue()
            inq.put({'nodes': [{'name': 'ap1', 'kind': 'ap', 'xyz': (0, 0, 0),
                                'range': 20.0, 'ap': None, 'rssi': None,
                                'info': {}}], 'links': [], 'traffic': []})
            w = gui._Window(inq, queue.Queue(), {'size': (800, 600),
                                                 'title': 't', 'theme': None,
                                                 'allow_move': True})
            try:
                import time
                end = time.time() + 5            # first tick runs after 50 ms
                while not w.data['nodes'] and time.time() < end:
                    w.root.update()
                    time.sleep(0.02)
                self.assertIn('Settings', w.ribbon.tabs)
                labels = [l for l, _ in w.palette_actions()]
                self.assertIn('Go to: ap1', labels)
                scale = w.scale
                w.navpad.press('zoom_in')
                w.navpad.release()
                self.assertGreater(w.scale, scale)
                w.quality.set('low')
                self.assertEqual(w.perf.level, 'low')
            finally:
                w.root.destroy()

    def test_heatmap_cells_without_pillow_merge_colours(self):
        pts = [{'x': x, 'y': y, 'value': x + y, 'radius': 3}
               for x in range(0, 20, 3) for y in range(0, 20, 3)]
        cells = gui.heat_surface(gui.parse_heatmap({'points': pts}),
                                 bg=(30, 30, 30))
        self.assertGreater(len(cells), 100)
        self.assertGreater(len(set(c[4] for c in cells)), 20)

    def test_heatmap_lies_on_its_floor(self):
        h = {'points': [{'x': 0, 'y': 0, 'z': 3, 'value': 1},
                        {'x': 1, 'y': 0, 'z': 3, 'value': 2}]}
        self.assertEqual(gui.heat_floor(h), 3.0)

    def test_loaded_heatmap_is_drawn_and_hidden_one_is_not(self):
        import queue
        heat = {'name': 'h', 'mode': '2d', 'points': [
            {'x': 0, 'y': 0, 'z': 0, 'value': 1, 'radius': 3,
             'color': '#d73027'},
            {'x': 5, 'y': 0, 'z': 0, 'value': 2, 'radius': 3,
             'color': '#1a9850'}]}
        node = {'name': 'ap1', 'kind': 'ap', 'xyz': (0, 0, 0), 'range': 20.0,
                'ap': None, 'rssi': None, 'info': {}}
        with tempfile.TemporaryDirectory() as home, \
                patch.dict(os.environ, {'HOME': home}):
            w = gui._Window(queue.Queue(), queue.Queue(), {
                'size': (800, 600), 'title': 't', 'theme': None,
                'allow_move': True})
            try:
                def fills():
                    w.redraw()
                    cv = w.canvas
                    return [cv.itemcget(i, 'fill') for i in cv.find_all()
                            if cv.type(i) == 'polygon']
                w.data = {'nodes': [node], 'links': [], 'traffic': []}
                base = len(fills())
                w.data = {'nodes': [node], 'links': [], 'traffic': [],
                          'heatmaps': [heat]}
                drawn = fills()
                images = [i for i in w.canvas.find_all()
                          if w.canvas.type(i) == 'image']
                # a continuous surface: one smooth picture (Pillow), else
                # many cells with merging colours
                if gui.heat_image(gui.parse_heatmap(heat)) is not None:
                    self.assertTrue(images)
                else:
                    self.assertGreater(len(drawn) - base, 100)
                    self.assertGreater(len(set(drawn)), 20)
                self.assertNotIn('gray50', [w.canvas.itemcget(i, 'stipple')
                                            for i in w.canvas.find_all()
                                            if w.canvas.type(i) == 'polygon'])
                w.data = {'nodes': [node], 'links': [], 'traffic': []}
                self.assertEqual(len(fills()), base)     # hidden = not drawn
                self.assertFalse([i for i in w.canvas.find_all()
                                  if w.canvas.type(i) == 'image'])
            finally:
                w.root.destroy()


if __name__ == '__main__':
    unittest.main()
