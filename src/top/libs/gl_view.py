"""GPU (OpenGL) 3D view for the editor and the simulator viewer.

Optional: needs PyOpenGL and pyopengltk (install_deps.sh installs them; on
Linux the GPU is reached through GLX, Mesa or the vendor driver, also under
XWayland). Without them, or without a working GL context, the apps keep the
Tk canvas and say why.

The GPU view is a window that shows the same scene as the main view, from
the same camera: devices, links, walls (3D boxes), radio ranges and
heatmaps. The camera math is the canvas projection (project()) written as
one 4x4 matrix, so both views always match; dragging in the GPU view moves
the shared camera. While it is open the simulator can pause its own canvas
drawing (Settings > Window & GPU) to save CPU.
"""
import math
import time

try:
    from .ui_common import C, cam_rotate, cam_pan, cam_zoom
except ImportError:
    from ui_common import C, cam_rotate, cam_pan, cam_zoom

FPS = 30


# ============================================================ pure math ===
def view_matrix(cam, w, h):
    """Row-major 4x4 matrix M with M * (x, y, z, 1) = (sx, sy, -depth*scale,
    1): the same mapping as Editor.project() / _Window.project() for a
    w x h view. cam: yaw, pitch, scale, pan, target."""
    cy, sy = math.cos(cam['yaw']), math.sin(cam['yaw'])
    cp, sp = math.cos(cam['pitch']), math.sin(cam['pitch'])
    s = cam['scale']
    tx, ty, tz = cam['target']
    ox, oy = w / 2 + cam['pan'][0], h / 2 + cam['pan'][1]
    # x1 = cy dx - sy dy ; y1 = sy dx + cy dy
    # sx = ox + s x1 ; sy = oy - s (cp y1 + sp dz) ; z = -s (sp y1 - cp dz)
    r0 = [s * cy, -s * sy, 0.0]
    r1 = [-s * cp * sy, -s * cp * cy, -s * sp]
    r2 = [-s * sp * sy, -s * sp * cy, s * cp]
    rows = []
    for r, off in ((r0, ox), (r1, oy), (r2, 0.0)):
        rows.append(r + [off - (r[0] * tx + r[1] * ty + r[2] * tz)])
    rows.append([0.0, 0.0, 0.0, 1.0])
    return rows


def apply(m, p):
    return tuple(sum(m[i][j] * v for j, v in enumerate((p[0], p[1], p[2],
                                                        1.0)))
                 for i in range(3))


def column_major(m):
    return [m[r][c] for c in range(4) for r in range(4)]


def rgb(c, a=1.0):
    return (int(c[1:3], 16) / 255.0, int(c[3:5], 16) / 255.0,
            int(c[5:7], 16) / 255.0, a)


def circle(x, y, z, r, n=64):
    return [(x + r * math.cos(2 * math.pi * i / n),
             y + r * math.sin(2 * math.pi * i / n), z) for i in range(n)]


# ======================================================== scene builders ===
def editor_scene(ed):
    """Scene of the editor (custom_edit.Editor)."""
    try:
        from .walls import wall_corners
    except ImportError:
        from walls import wall_corners
    nodes, ranges, links, walls = [], [], [], []
    for n in ed.nodes.values():
        p = tuple(n['xyz'])
        nodes.append((p, C.get(n['kind'], C['ap']), n['kind']))
        r = ed.rng(n)
        if r > 0 and ed.v_ranges.get():
            ranges.append((p, r, C['ap'] if n['kind'] == 'ap'
                           else C.get(n['kind'], C['sta'])))
    for l in ed.links.values():
        a, b = ed.nodes.get(l['a']), ed.nodes.get(l['b'])
        if a and b:
            links.append((tuple(a['xyz']), tuple(b['xyz']),
                          C['rf'] if l['kind'] == 'wifi' else C['wired']))
    for w in ed.walls.values():
        walls.append((wall_corners(w), float(w.get('z') or 0),
                      float(w.get('height') or 0), w.get('color') or
                      C['wall']))
    return {'nodes': nodes, 'ranges': ranges, 'links': links,
            'walls': walls, 'heat': []}


def viewer_scene(win):
    """Scene of the simulator viewer (custom_gui._Window)."""
    try:
        from .walls import wall_corners
    except ImportError:
        from walls import wall_corners
    pos = win.positions()
    nodes, ranges, links, walls, heat = [], [], [], [], []
    for n in win.data.get('nodes') or []:
        p = pos.get(n['name'])
        if p is None:
            continue
        nodes.append((tuple(p), C.get(n['kind'], C['ap']), n['kind']))
        if n.get('range', 0) > 0 and win.v_ranges.get():
            ranges.append((tuple(p), n['range'], C['ap'] if n['kind'] == 'ap'
                           else C.get(n['kind'], C['sta'])))
    for l in win.data.get('links') or []:
        a, b = pos.get(l[0]), pos.get(l[1])
        if a and b:
            kind = l[2] if len(l) > 2 else 'wired'
            links.append((tuple(a), tuple(b),
                          C['rf'] if kind in ('wifi', 'auto') else
                          C['peer'] if kind in ('adhoc', 'mesh') else
                          C['control'] if kind == 'control' else
                          C['wired']))
    if win.v_walls.get():
        for w in win.walls():
            walls.append((wall_corners(w), float(w.get('z') or 0),
                          float(w.get('height') or 0),
                          w.get('color') or C['wall']))
    for h in win.data.get('heatmaps') or []:
        for p in h.get('points') or []:
            heat.append(((p['x'], p['y'], p.get('z', 0.0)),
                         float(p.get('radius') or 3) * 0.6,
                         p.get('color') or '#888888'))
    return {'nodes': nodes, 'ranges': ranges, 'links': links,
            'walls': walls, 'heat': heat}


# ===================================================================== GL ===
def available():
    """(True, '') or (False, why)."""
    try:
        import OpenGL.GL  # noqa: F401
    except Exception as e:
        return False, 'PyOpenGL is not installed (%s)' % e
    try:
        from pyopengltk import OpenGLFrame  # noqa: F401
    except Exception as e:
        return False, 'pyopengltk is not installed (%s)' % e
    return True, ''


def _frame_class():
    from OpenGL import GL
    from pyopengltk import OpenGLFrame

    class SceneFrame(OpenGLFrame):
        def __init__(self, master, win, scene_fn, **kw):
            OpenGLFrame.__init__(self, master, **kw)
            self.win, self.scene_fn = win, scene_fn
            self.frames, self.ms = 0, 0.0

        def initgl(self):
            GL.glClearColor(*rgb(C['bg']))
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDepthFunc(GL.GL_LEQUAL)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glEnable(GL.GL_LINE_SMOOTH)
            GL.glHint(GL.GL_LINE_SMOOTH_HINT, GL.GL_NICEST)

        def redraw(self):
            t0 = time.time()
            w, h = max(self.winfo_width(), 1), max(self.winfo_height(), 1)
            win = self.win
            cam = {'yaw': win.yaw, 'pitch': win.pitch, 'scale': win.scale,
                   'pan': list(win.pan), 'target': tuple(win.target)}
            GL.glViewport(0, 0, w, h)
            GL.glClearColor(*rgb(C['bg']))
            GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
            GL.glMatrixMode(GL.GL_PROJECTION)
            GL.glLoadIdentity()
            depth = 1e6
            GL.glOrtho(0, w, h, 0, -depth, depth)
            GL.glMatrixMode(GL.GL_MODELVIEW)
            GL.glLoadMatrixf(column_major(view_matrix(cam, w, h)))
            sc = self.scene_fn(win)
            px = 1.0 / max(cam['scale'], 1e-6)       # one pixel in metres
            self.grid(sc, px)
            GL.glDepthMask(GL.GL_FALSE)              # translucent layers
            for p, r, col in sc['heat']:
                GL.glColor4f(*rgb(col, 0.45))
                GL.glBegin(GL.GL_TRIANGLE_FAN)
                GL.glVertex3f(*p)
                for q in circle(p[0], p[1], p[2], r, 24) + [
                        (p[0] + r, p[1], p[2])]:
                    GL.glVertex3f(*q)
                GL.glEnd()
            for (corners, z0, hgt, col) in sc['walls']:
                GL.glColor4f(*rgb(col, 0.35 if hgt > 0 else 0.8))
                top = z0 + (hgt if hgt > 0 else 0.02)
                GL.glBegin(GL.GL_QUADS)
                for i in range(4):
                    a, b = corners[i], corners[(i + 1) % 4]
                    for (x, y, z) in ((a[0], a[1], z0), (b[0], b[1], z0),
                                      (b[0], b[1], top), (a[0], a[1], top)):
                        GL.glVertex3f(x, y, z)
                for (x, y) in corners:
                    GL.glVertex3f(x, y, top)
                GL.glEnd()
            GL.glDepthMask(GL.GL_TRUE)
            GL.glLineWidth(1.5)
            for p, r, col in sc['ranges']:
                GL.glColor4f(*rgb(col, 0.9))
                GL.glBegin(GL.GL_LINE_LOOP)
                for q in circle(p[0], p[1], p[2], r):
                    GL.glVertex3f(*q)
                GL.glEnd()
            GL.glLineWidth(2.0)
            GL.glBegin(GL.GL_LINES)
            for a, b, col in sc['links']:
                GL.glColor4f(*rgb(col))
                GL.glVertex3f(*a)
                GL.glVertex3f(*b)
            GL.glEnd()
            GL.glDisable(GL.GL_DEPTH_TEST)           # devices always on top
            for p, col, kind in sc['nodes']:
                s = 9 * px if kind in ('ap', 'switch', 'ctrl') else 7 * px
                GL.glColor4f(*rgb(col))
                self.billboard(p, s, cam)
            GL.glEnable(GL.GL_DEPTH_TEST)
            self.frames += 1
            self.ms = (time.time() - t0) * 1000

        def billboard(self, p, s, cam):
            """A screen-facing square of half-size s (metres) at p."""
            cy, sy = math.cos(cam['yaw']), math.sin(cam['yaw'])
            cp, sp = math.cos(cam['pitch']), math.sin(cam['pitch'])
            right = (cy * s, -sy * s, 0.0)               # screen x
            up = (sy * cp * s, cy * cp * s, sp * s)      # screen up
            GL.glBegin(GL.GL_QUADS)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                GL.glVertex3f(p[0] + a * right[0] + b * up[0],
                              p[1] + a * right[1] + b * up[1],
                              p[2] + a * right[2] + b * up[2])
            GL.glEnd()

        def grid(self, sc, px):
            pts = [n[0] for n in sc['nodes']] or [(0.0, 0.0, 0.0)]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            pad = 20.0
            lo_x, hi_x = min(xs) - pad, max(xs) + pad
            lo_y, hi_y = min(ys) - pad, max(ys) + pad
            step = 5.0 if (hi_x - lo_x) < 200 else 20.0
            GL.glLineWidth(1.0)
            GL.glColor4f(*rgb(C['grid']))
            GL.glBegin(GL.GL_LINES)
            x = math.floor(lo_x / step) * step
            while x <= hi_x:
                GL.glVertex3f(x, lo_y, 0)
                GL.glVertex3f(x, hi_y, 0)
                x += step
            y = math.floor(lo_y / step) * step
            while y <= hi_y:
                GL.glVertex3f(lo_x, y, 0)
                GL.glVertex3f(hi_x, y, 0)
                y += step
            GL.glEnd()
    return SceneFrame


class Preview(object):
    """The GPU view window."""

    def __init__(self, root, win, app):
        import tkinter as tk
        ok, why = available()
        if not ok:
            raise RuntimeError(why)
        self.win = win
        self.top = tk.Toplevel(root)
        self.top.title('GPU view (OpenGL)')
        self.top.geometry('900x620')
        self.top.configure(bg=C['bar'])
        scene = editor_scene if app == 'editor' else viewer_scene
        self.frame = _frame_class()(self.top, win, scene, width=900,
                                    height=600)
        self.frame.pack(fill='both', expand=True)
        self.info = tk.Label(self.top, bg=C['bar'], fg=C['muted'],
                             anchor='w', padx=8)
        self.info.pack(fill='x', side='bottom')
        f = self.frame
        f.bind('<ButtonPress-1>', self._press)
        f.bind('<B1-Motion>', lambda e: self._drag(e, 'rot'))
        f.bind('<ButtonPress-3>', self._press)
        f.bind('<B3-Motion>', lambda e: self._drag(e, 'pan'))
        f.bind('<MouseWheel>', self._wheel)
        f.bind('<Button-4>', lambda e: self._zoom(1.15))
        f.bind('<Button-5>', lambda e: self._zoom(1 / 1.15))
        self.top.protocol('WM_DELETE_WINDOW', self.close)
        self.alive, self.last = True, None
        self.top.after(200, self.tick)

    def _press(self, e):
        self.prev = (e.x, e.y)

    def _drag(self, e, mode):
        dx, dy = e.x - self.prev[0], e.y - self.prev[1]
        self.prev = (e.x, e.y)
        if mode == 'rot':
            cam_rotate(self.win, -dx * 0.01, dy * 0.01)
        else:
            cam_pan(self.win, dx, dy)
        self.win.user_view = True

    def _wheel(self, e):
        self._zoom(1.15 if e.delta > 0 else 1 / 1.15)

    def _zoom(self, k):
        cam_zoom(self.win, k)

    def tick(self):
        if not self.alive:
            return
        try:
            self.frame.tkExpose(None)            # draws one frame
            self.info.configure(text='GPU view  ·  %.1f ms / frame  ·  drag: '
                                'rotate   right-drag: pan   wheel: zoom'
                                % self.frame.ms)
        except Exception as e:
            self.info.configure(text='GPU view stopped: %s' % e)
            return
        self.top.after(int(1000 / FPS), self.tick)

    def close(self):
        self.alive = False
        try:
            self.top.destroy()
        except Exception:
            pass
        cb = getattr(self.win, 'on_gl_closed', None)
        if cb:
            cb()


def open_preview(root, win, app):
    return Preview(root, win, app)
