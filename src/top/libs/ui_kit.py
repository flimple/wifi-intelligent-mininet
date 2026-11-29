"""Design system shared by the editor, the simulator viewer and the launcher.

- THEMES: one palette (light / dark) for every app, sharp-edged and flat.
- Motion: eased tweens for panels, colours, toasts and the camera; one
  setting ("animations": smooth | instant, shared by all apps) turns every
  transition into an instant one.
- Icons: crisp anti-aliased glyphs drawn with Pillow (4x supersampled),
  cached; no icon (text only) when Pillow is missing.
- flat_button / hoverable: visual feedback on hover and press.
- toast: short confirmations that slide in and fade out.
- TitleBar: a custom title bar like VS Code (no system decorations, square
  corners, command centre in the middle); falls back to the system one.
- Guide: next-step hints computed from what the user has done so far.
- parse_intent: plain-text commands for the command palette ("add 3
  stations", "connect sta1 to ap2", "dark mode"...).

The top half has no Tk import (tested without a display).
"""
import math
import re
import sys
import time

# ================================================================ palette ===
# Every app uses these keys (ui_common.C). New keys: surface, border,
# accent*, ok, info, title*, focus. Old keys kept for the drawing code.
_LIGHT = {
    # surfaces
    'bg': '#f3f4f6', 'bar': '#ffffff', 'tabs': '#eceef2', 'btn': '#eef0f3',
    'surface': '#ffffff', 'surface2': '#f7f8fa', 'border': '#d3d7de',
    'title_bg': '#e4e7ec', 'title_fg': '#1a1d23', 'title_btn': '#d4d8df',
    'grid': '#e1e4e9', 'grid_major': '#c7ccd4', 'axis': '#8a909a',
    'shadow': '#d7dbe1', 'outline': '#ffffff',
    # text
    'text': '#1a1d23', 'muted': '#5c6370', 'tip_bg': '#1a1d23',
    'tip_fg': '#ffffff',
    # accent and states
    'accent': '#2563eb', 'accent_hover': '#1d4ed8', 'accent_soft': '#dbe6fd',
    'on_accent': '#ffffff',
    'focus': '#2563eb', 'ok': '#15803d', 'warn': '#c2261e', 'info': '#0e7490',
    'halo': '#a8c1f5', 'select': '#0b0d11', 'bad_entry': '#fde4e1',
    # devices and links
    'ap': '#2563eb', 'ap_fill': '#e3ebfd', 'ap_ring': '#7ea2f0',
    'sta': '#e8710a', 'sta_ring': '#f2a463', 'car': '#b7471b',
    'ctrl': '#7c3aed', 'switch': '#475063', 'host': '#64707f',
    'rf': '#16a34a', 'rf_glow': '#cdebd6', 'rf_bad': '#dc2626',
    'wired': '#475063', 'control': '#7c3aed', 'peer': '#0d9488',
    'pkt_wifi': '#16a34a', 'pkt_wired': '#2563eb', 'pkt_peer': '#0d9488',
    'x': '#dc2626', 'y': '#16a34a', 'z': '#2563eb', 'wall': '#b45c3d',
}
_DARK = {
    'bg': '#14161a', 'bar': '#1c1f24', 'tabs': '#16181c', 'btn': '#262a31',
    'surface': '#1c1f24', 'surface2': '#22262c', 'border': '#353b44',
    'title_bg': '#0f1114', 'title_fg': '#d7dbe1', 'title_btn': '#2a2f37',
    'grid': '#252930', 'grid_major': '#343a43', 'axis': '#7d848f',
    'shadow': '#202329', 'outline': '#14161a',
    'text': '#e4e7ec', 'muted': '#9aa2ae', 'tip_bg': '#eceef2',
    'tip_fg': '#14161a',
    'accent': '#4c8dff', 'accent_hover': '#6aa1ff', 'accent_soft': '#1d2c48',
    'on_accent': '#ffffff',
    'focus': '#4c8dff', 'ok': '#34d17a', 'warn': '#ff6259', 'info': '#38bdf8',
    'halo': '#35507f', 'select': '#f4f5f7', 'bad_entry': '#4f2626',
    'ap': '#4c8dff', 'ap_fill': '#1a2540', 'ap_ring': '#34589c',
    'sta': '#ff8a2a', 'sta_ring': '#8c5023', 'car': '#ee6430',
    'ctrl': '#a07af5', 'switch': '#a4adbb', 'host': '#8d97a5',
    'rf': '#34d17a', 'rf_glow': '#173826', 'rf_bad': '#ff6259',
    'wired': '#a4adbb', 'control': '#a07af5', 'peer': '#2dd4bf',
    'pkt_wifi': '#34d17a', 'pkt_wired': '#6aa1ff', 'pkt_peer': '#2dd4bf',
    'x': '#f0625a', 'y': '#34d17a', 'z': '#6aa1ff', 'wall': '#cf6c4e',
}
THEMES = {'light': _LIGHT, 'dark': _DARK}
FONT = ('Segoe UI', 9) if sys.platform.startswith('win') else \
    ('TkDefaultFont', 9)
FONT_BOLD = (FONT[0], FONT[1], 'bold')
FONT_SMALL = (FONT[0], 8)
FONT_TITLE = (FONT[0], 10)


def _rgb(c):
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def luminance(c):
    def ch(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in _rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return '#%02x%02x%02x' % tuple(int(round(a[i] + (b[i] - a[i]) * t))
                                   for i in range(3))


# ================================================================= motion ===
class Motion(object):
    """Global animation setting, shared by every app (ui prefs file)."""
    mode = 'smooth'            # 'smooth' | 'instant'
    speed = 1.0                # > 1 = slower
    fps = 60

    @classmethod
    def load(cls):
        try:
            from ui_common import load_prefs
        except ImportError:
            from .ui_common import load_prefs
        p = load_prefs()
        cls.mode = 'instant' if p.get('animations') == 'instant' else 'smooth'

    @classmethod
    def set(cls, mode):
        cls.mode = 'instant' if mode == 'instant' else 'smooth'
        try:
            from ui_common import save_prefs
        except ImportError:
            from .ui_common import save_prefs
        save_prefs(animations=cls.mode)

    @classmethod
    def on(cls):
        return cls.mode != 'instant'


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


class Tween(object):
    """step(eased t) every frame for dur_ms; instant mode: step(1) now."""

    def __init__(self, widget, dur_ms, step, done=None, ease=ease_out):
        self.w, self.step, self.done, self.ease = widget, step, done, ease
        self.dur = max(1.0, dur_ms * Motion.speed) / 1000.0
        self.job, self.alive = None, True
        if not Motion.on() or widget is None:
            self._finish()
            return
        self.t0 = time.time()
        self._frame()

    def _frame(self):
        if not self.alive:
            return
        t = min(1.0, (time.time() - self.t0) / self.dur)
        t_step = time.time()
        try:
            self.step(self.ease(t))
        except Exception:
            self.alive = False
            return
        if t >= 1.0:
            self.alive = False
            if self.done:
                self.done()
            return
        # never faster than a frame can be drawn: slow scenes skip frames
        # instead of piling up work (CPU stays low)
        cost = (time.time() - t_step) * 1000
        try:
            self.job = self.w.after(max(int(1000 / Motion.fps),
                                        int(cost * 1.3)), self._frame)
        except Exception:
            self.alive = False

    def _finish(self):
        self.alive = False
        self.step(1.0)
        if self.done:
            self.done()

    def cancel(self):
        self.alive = False
        if self.job is not None:
            try:
                self.w.after_cancel(self.job)
            except Exception:
                pass


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_angle(a, b, t):
    d = (b - a + math.pi) % (2 * math.pi) - math.pi
    return a + d * t


def camera_blend(a, b, t):
    """Blend two camera states (yaw, pitch, scale, pan, target)."""
    return {'yaw': lerp_angle(a['yaw'], b['yaw'], t),
            'pitch': lerp(a['pitch'], b['pitch'], t),
            'scale': math.exp(lerp(math.log(max(a['scale'], 1e-9)),
                                   math.log(max(b['scale'], 1e-9)), t)),
            'pan': [lerp(a['pan'][i], b['pan'][i], t) for i in (0, 1)],
            'target': tuple(lerp(a['target'][i], b['target'][i], t)
                            for i in range(3))}


def _cam(win):
    return {'yaw': win.yaw, 'pitch': win.pitch, 'scale': win.scale,
            'pan': list(win.pan), 'target': tuple(win.target)}


def _set_cam(win, c):
    win.yaw, win.pitch, win.scale = c['yaw'], c['pitch'], c['scale']
    win.pan, win.target = list(c['pan']), tuple(c['target'])


def smooth_camera(win, change, dur_ms=320):
    """Run change() (which moves the camera at once), then glide from the
    old view to the new one. Instant mode: just the change."""
    start = _cam(win)
    change()
    goal = _cam(win)
    if not Motion.on() or start == goal:
        return
    prev = getattr(win, '_cam_tween', None)
    if prev is not None:
        prev.cancel()
    _set_cam(win, start)

    perf = getattr(win, 'perf', None)

    def hold(on):                        # glide frames do not judge quality
        if perf is not None:
            perf.hold = on

    def step(t):
        _set_cam(win, camera_blend(start, goal, t))
        (getattr(win, 'redraw_now', None) or win.redraw)()

    def done():
        hold(False)
        win.redraw()
    hold(True)
    win._cam_tween = Tween(win.root, dur_ms, step, done, ease=ease_in_out)


def fade_in(top, dur_ms=160):
    """Fade a new window in (where the window manager supports alpha)."""
    try:
        top.attributes('-alpha', 0.0 if Motion.on() else 1.0)
    except Exception:
        return
    Tween(top, dur_ms, lambda t: top.attributes('-alpha', t))


def color_to(widget, opt, goal, dur_ms=120):
    try:
        start = widget.winfo_rgb(widget.cget(opt))
    except Exception:
        return
    s = '#%02x%02x%02x' % tuple(v // 256 for v in start)
    prev = getattr(widget, '_ct', {}).get(opt)
    if prev is not None:
        prev.cancel()
    t = Tween(widget, dur_ms,
              lambda k: widget.configure(**{opt: mix(s, goal, k)}))
    if not hasattr(widget, '_ct'):
        try:
            widget._ct = {}
        except Exception:
            return
    widget._ct[opt] = t


def slide_open(frame, show, dur_ms=180, pack=None):
    """Grow (show=True) or shrink a packed frame's height smoothly."""
    pack = pack or {'fill': 'x'}
    if not Motion.on():
        if show:
            frame.pack(**pack)
        else:
            frame.pack_forget()
        return
    frame.update_idletasks()
    if show:
        frame.pack(**pack)
        frame.update_idletasks()
    full = max(frame.winfo_reqheight(), 1)
    frame.pack_propagate(False)
    frame.configure(height=1 if show else full)

    def step(t):
        h = full * (t if show else 1 - t)
        frame.configure(height=max(1, int(h)))

    def done():
        frame.pack_propagate(True)
        if not show:
            frame.pack_forget()
    Tween(frame, dur_ms, step, done)


# ================================================================== icons ===
_ICON_CACHE = {}
ICON_NAMES = ('new', 'open', 'save', 'undo', 'redo', 'select', 'link', 'wall',
              'picture', 'delete', 'fit', 'top', 'view3d', 'play', 'stop',
              'check', 'settings', 'search', 'help', 'heat', 'route', 'clock',
              'eye', 'lock', 'wifi', 'export', 'auto', 'random', 'tree',
              'terminal', 'ap', 'sta', 'car', 'host', 'switch', 'ctrl',
              'minimize', 'maximize', 'restore', 'close', 'shield', 'vlan',
              'gpu', 'bolt')


def _drawn(d, name, s, col, w):
    """The more detailed glyphs, in fractions of the box (0..1)."""
    P = lambda fx, fy: (fx * s, fy * s)                     # noqa
    B = lambda x0, y0, x1, y1: [x0 * s, y0 * s, x1 * s, y1 * s]  # noqa
    L = lambda *pts: d.line([P(*q) for q in pts], fill=col, width=w,  # noqa
                            joint='curve')
    clear = (0, 0, 0, 0)
    if name in ('undo', 'redo'):
        f = (lambda x: x) if name == 'undo' else (lambda x: 1 - x)  # mirror
        L((f(.26), .34), (f(.56), .34))
        L((f(.56), .78), (f(.36), .78))
        x0, x1 = sorted((f(.34), f(.78)))
        d.arc(B(x0, .34, x1, .78), -90 if name == 'undo' else 90,
              90 if name == 'undo' else 270, fill=col, width=w)
        L((f(.38), .20), (f(.22), .34), (f(.38), .48))
    elif name == 'link':
        r = .14 * s
        d.rounded_rectangle(B(.10, .36, .58, .64), r, outline=col, width=w)
        d.rounded_rectangle(B(.42, .36, .90, .64), r, outline=col, width=w)
    elif name == 'wall':
        L((.14, .24), (.86, .24), (.86, .76), (.14, .76), (.14, .24))
        L((.14, .413), (.86, .413))
        L((.14, .587), (.86, .587))
        for x, y0, y1 in ((.5, .24, .413), (.32, .413, .587),
                          (.68, .413, .587), (.5, .587, .76)):
            L((x, y0), (x, y1))
    elif name == 'help':
        d.ellipse(B(.14, .14, .86, .86), outline=col, width=w)
        d.arc(B(.39, .27, .61, .49), 180, 400, fill=col, width=w)
        L((.585, .455), (.5, .52), (.5, .60))
        d.ellipse(B(.455, .67, .545, .76), fill=col)
    elif name == 'route':
        L((.24, .76), (.54, .76))
        d.arc(B(.40, .48, .68, .76), -90, 90, fill=col, width=w)
        L((.54, .48), (.40, .48))
        d.arc(B(.26, .26, .54, .48), 90, 270, fill=col, width=w)
        L((.40, .26), (.52, .26))
        d.ellipse(B(.14, .70, .26, .82), fill=col)
        d.ellipse(B(.60, .10, .86, .36), fill=col)          # pin
        d.polygon([P(.62, .28), P(.73, .46), P(.84, .28)], fill=col)
        d.ellipse(B(.69, .19, .77, .27), fill=clear)
    elif name == 'eye':
        n = 16
        top = [P(.12 + .76 * i / n, .5 - .24 * math.sin(math.pi * i / n))
               for i in range(n + 1)]
        bot = [P(.12 + .76 * i / n, .5 + .24 * math.sin(math.pi * i / n))
               for i in range(n, -1, -1)]
        d.line(top + bot, fill=col, width=w, joint='curve')
        d.ellipse(B(.37, .37, .63, .63), outline=col, width=w)
        d.ellipse(B(.45, .45, .55, .55), fill=col)
    elif name == 'settings':
        teeth, pts = 8, []
        for i in range(teeth * 2):
            ang = math.pi * i / teeth
            r = .36 if i % 2 == 0 else .27
            for da in (-.17, .17):
                pts.append(P(.5 + r * math.cos(ang + da),
                             .5 + r * math.sin(ang + da)))
        d.line(pts + pts[:1], fill=col, width=w, joint='curve')
        d.ellipse(B(.39, .39, .61, .61), outline=col, width=w)
    elif name == 'tree':
        L((.22, .16), (.22, .80))
        for y in (.30, .52, .74):
            L((.22, y), (.44, y))
            d.rectangle(B(.48, y - .07, .84, y + .07), outline=col, width=w)
        d.rectangle(B(.14, .10, .30, .22), fill=col)
    elif name == 'ap':
        d.rounded_rectangle(B(.12, .56, .88, .82), .05 * s, outline=col,
                            width=w)
        L((.28, .56), (.22, .20))
        L((.72, .56), (.78, .20))
        for x in (.32, .44, .56):
            d.ellipse(B(x - .035, .655, x + .035, .725), fill=col)
        L((.66, .69), (.76, .69))
        d.arc(B(.38, .18, .62, .42), 220, 320, fill=col, width=w)
        d.arc(B(.30, .10, .70, .50), 225, 315, fill=col, width=w)
    elif name == 'sta':
        d.rounded_rectangle(B(.22, .22, .78, .62), .03 * s, outline=col,
                            width=w)
        L((.22, .62), (.10, .76), (.90, .76), (.78, .62))
        L((.44, .69), (.56, .69))
    elif name == 'car':
        L((.10, .66), (.10, .52), (.24, .48), (.34, .32), (.66, .32),
          (.78, .48), (.90, .52), (.90, .66), (.82, .66))
        L((.42, .66), (.58, .66))
        L((.18, .66), (.10, .66))
        L((.30, .48), (.78, .48))
        L((.50, .32), (.50, .48))
        for x in (.30, .70):
            d.ellipse(B(x - .11, .55, x + .11, .77), outline=col, width=w)
    elif name == 'switch':
        d.rounded_rectangle(B(.08, .32, .92, .68), .04 * s, outline=col,
                            width=w)
        for i in range(5):
            x = .18 + i * .13
            d.rectangle(B(x, .43, x + .08, .53), fill=col)
        L((.18, .60), (.60, .60))
        d.ellipse(B(.76, .44, .84, .52), fill=col)
    elif name == 'gpu':
        L((.10, .18), (.10, .84))
        d.rectangle(B(.10, .26, .90, .68), outline=col, width=w)
        d.ellipse(B(.22, .33, .50, .61), outline=col, width=w)
        d.ellipse(B(.33, .44, .39, .50), fill=col)
        d.rectangle(B(.60, .38, .78, .56), fill=col)
        for x in (.30, .42, .54, .66):
            L((x, .68), (x, .78))
    else:
        return False
    return True


def _glyph(d, name, s, col, bg):
    """Draw icon `name` in a box of size s (ImageDraw d, already 4x)."""
    w = max(2, s // 12)
    m = s * 0.18                              # margin
    a, b = m, s - m
    mid = s / 2
    L = lambda pts: d.line(pts, fill=col, width=w, joint='curve')  # noqa
    R = lambda box, fill=None: d.rectangle(box, outline=col, width=w,  # noqa
                                           fill=fill)
    if _drawn(d, name, s, col, max(2, s // 14)):
        return
    if name == 'new':
        L([(a + s * .1, a), (b - s * .2, a), (b, a + s * .2), (b, b),
           (a + s * .1, b), (a + s * .1, a)])
        L([(mid, mid - s * .14), (mid, mid + s * .14)])
        L([(mid - s * .14, mid), (mid + s * .14, mid)])
    elif name == 'open':
        L([(a, b), (a, a + s * .1), (mid - s * .05, a + s * .1),
           (mid + s * .05, a + s * .22), (b, a + s * .22), (b, b), (a, b)])
        L([(a, mid), (b, mid)])
    elif name == 'save':
        R([a, a, b, b])
        R([a + s * .16, a, b - s * .16, a + s * .22])
        R([a + s * .12, mid + s * .04, b - s * .12, b])
    elif name == 'select':
        d.polygon([(a + s * .1, a), (a + s * .1, b - s * .08),
                   (mid - s * .04, mid + s * .14), (mid + s * .14, b),
                   (mid + s * .26, b - s * .1), (mid + s * .06, mid + s * .06),
                   (b - s * .08, mid + s * .04)], fill=col)
    elif name == 'picture':
        R([a, a + s * .06, b, b - s * .06])
        d.polygon([(a + s * .06, b - s * .12), (mid - s * .08, mid),
                   (mid + s * .1, b - s * .22), (mid + s * .2, mid + s * .06),
                   (b - s * .06, b - s * .12)], fill=col)
        d.ellipse([b - s * .26, a + s * .14, b - s * .12, a + s * .28],
                  fill=col)
    elif name == 'delete':
        L([(a, a + s * .14), (b, a + s * .14)])
        L([(mid - s * .1, a), (mid + s * .1, a)])
        L([(a + s * .1, a + s * .14), (a + s * .16, b), (b - s * .16, b),
           (b - s * .1, a + s * .14)])
    elif name == 'fit':
        for (x, y, dx, dy) in ((a, a, 1, 1), (b, a, -1, 1), (a, b, 1, -1),
                               (b, b, -1, -1)):
            L([(x, y + dy * s * .22), (x, y), (x + dx * s * .22, y)])
        R([mid - s * .12, mid - s * .12, mid + s * .12, mid + s * .12])
    elif name == 'top':
        R([a, a, b, b])
        L([(mid, a), (mid, b)])
        L([(a, mid), (b, mid)])
    elif name == 'view3d':
        d.polygon([(mid, a), (b, a + s * .18), (mid, mid), (a, a + s * .18)],
                  outline=col, width=w)
        L([(a, a + s * .18), (a, b - s * .18), (mid, b), (b, b - s * .18),
           (b, a + s * .18)])
        L([(mid, mid), (mid, b)])
    elif name == 'play':
        d.polygon([(a + s * .1, a), (b, mid), (a + s * .1, b)], fill=col)
    elif name == 'stop':
        d.rectangle([a + s * .06, a + s * .06, b - s * .06, b - s * .06],
                    fill=col)
    elif name == 'check':
        L([(a, mid), (mid - s * .08, b - s * .1), (b, a + s * .06)])
    elif name == 'search':
        d.ellipse([a, a, mid + s * .12, mid + s * .12], outline=col, width=w)
        L([(mid + s * .08, mid + s * .08), (b, b)])
    elif name == 'heat':
        for i, r in enumerate((.36, .24, .12)):
            d.ellipse([mid - s * r, mid - s * r, mid + s * r, mid + s * r],
                      outline=col, width=w)
    elif name == 'clock':
        d.ellipse([a, a, b, b], outline=col, width=w)
        L([(mid, a + s * .16), (mid, mid), (mid + s * .16, mid + s * .1)])
    elif name == 'lock':
        R([a + s * .06, mid - s * .04, b - s * .06, b])
        d.arc([mid - s * .2, a, mid + s * .2, mid + s * .24], 180, 0,
              fill=col, width=w)
    elif name == 'wifi':
        for r in (.4, .27, .14):
            d.arc([mid - s * r, b - s * r - s * .06, mid + s * r,
                   b + s * r - s * .06], 225, 315, fill=col, width=w)
        d.ellipse([mid - s * .06, b - s * .1, mid + s * .06, b + s * .02],
                  fill=col)
    elif name == 'export':
        R([a, mid - s * .04, b, b])
        L([(mid, a), (mid, mid + s * .14)])
        L([(mid - s * .14, a + s * .14), (mid, a), (mid + s * .14, a + s * .14)])
    elif name == 'auto':
        d.polygon([(mid + s * .06, a), (a + s * .1, mid + s * .06),
                   (mid, mid + s * .06), (mid - s * .06, b),
                   (b - s * .1, mid - s * .06), (mid, mid - s * .06)],
                  fill=col)
    elif name == 'bolt':
        d.polygon([(mid + s * .06, a), (a + s * .14, mid + s * .06),
                   (mid, mid + s * .06), (mid - s * .06, b),
                   (b - s * .14, mid - s * .06), (mid, mid - s * .06)],
                  fill=col)
    elif name == 'random':
        R([a, a, b, b])
        for (fx, fy) in ((.3, .3), (.7, .7), (.5, .5), (.3, .7), (.7, .3)):
            x, y = a + (b - a) * fx, a + (b - a) * fy
            d.ellipse([x - w, y - w, x + w, y + w], fill=col)
    elif name == 'terminal':
        R([a, a + s * .06, b, b - s * .06])
        L([(a + s * .14, mid - s * .12), (a + s * .3, mid),
           (a + s * .14, mid + s * .12)])
        L([(mid, mid + s * .14), (b - s * .14, mid + s * .14)])
    elif name == 'host':
        R([a, a, b, mid + s * .14])
        L([(mid, mid + s * .14), (mid, b)])
        L([(a + s * .14, b), (b - s * .14, b)])
    elif name == 'ctrl':
        pts = [(mid + s * .36 * math.cos(math.pi / 6 + i * math.pi / 3),
                mid + s * .36 * math.sin(math.pi / 6 + i * math.pi / 3))
               for i in range(6)]
        d.polygon(pts, outline=col, width=w)
        d.ellipse([mid - s * .1, mid - s * .1, mid + s * .1, mid + s * .1],
                  fill=col)
    elif name == 'minimize':
        L([(a + s * .1, mid), (b - s * .1, mid)])
    elif name == 'maximize':
        R([a + s * .1, a + s * .1, b - s * .1, b - s * .1])
    elif name == 'restore':
        R([a + s * .1, a + s * .26, b - s * .26, b - s * .1])
        L([(a + s * .26, a + s * .26), (a + s * .26, a + s * .1),
           (b - s * .1, a + s * .1), (b - s * .1, b - s * .26),
           (b - s * .26, b - s * .26)])
    elif name == 'close':
        L([(a + s * .1, a + s * .1), (b - s * .1, b - s * .1)])
        L([(b - s * .1, a + s * .1), (a + s * .1, b - s * .1)])
    elif name == 'shield':
        d.polygon([(mid, a), (b, a + s * .14), (b - s * .08, mid + s * .14),
                   (mid, b), (a + s * .08, mid + s * .14), (a, a + s * .14)],
                  outline=col, width=w)
    elif name == 'vlan':
        for y in (a + s * .1, mid, b - s * .1):
            L([(a, y), (b, y)])
        for x in (a + s * .2, b - s * .2):
            L([(x, a), (x, b)])
    else:                                    # unknown: a small square
        R([mid - s * .2, mid - s * .2, mid + s * .2, mid + s * .2])


def icon(name, size=16, color='#1a1d23', bg=None):
    """Tk PhotoImage of an icon (cached), or None without Pillow."""
    key = (name, size, color, bg)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    try:
        from PIL import Image, ImageDraw, ImageTk
    except ImportError:
        _ICON_CACHE[key] = None
        return None
    k = 4
    img = Image.new('RGBA', (size * k, size * k), (0, 0, 0, 0))
    _glyph(ImageDraw.Draw(img), name, size * k, color, bg)
    img = img.resize((size, size), Image.LANCZOS)
    try:
        ph = ImageTk.PhotoImage(img)
    except Exception:                         # no Tk root yet
        return None
    _ICON_CACHE[key] = ph
    return ph


def clear_icon_cache():
    _ICON_CACHE.clear()


_TINTED = []                 # (widget, name, size, colour key)


def bind_icon(w, name, size, key):
    """Give widget w icon `name` in palette colour C[key]; retint() redoes
    it after a theme change."""
    img = icon(name, size, _C()[key])
    if img is None:
        return None
    try:
        w.configure(image=img)
    except Exception:
        return None
    w._img = img
    _TINTED.append((w, name, size, key))
    return img


def retint():
    """Re-colour every bound icon with the current palette."""
    alive = []
    for w, name, size, key in _TINTED:
        try:
            if not w.winfo_exists():
                continue
            img = icon(name, size, _C()[key])
            w.configure(image=img)
            w._img = img
            alive.append((w, name, size, key))
        except Exception:
            continue
    _TINTED[:] = alive


# ================================================================= guide ===
def editor_steps(s):
    """Next steps for the editor. s: counts and flags summarising the
    network. Returns [(text, action)] most urgent first; action is a key
    the editor maps to a method (see Editor.guide_action)."""
    out = []
    aps, stas = s.get('ap', 0), s.get('sta', 0) + s.get('car', 0)
    if not aps:
        out.append(('Start here: place an access point. Press A (or Insert '
                    '> Access point), then click the floor.', 'tool:ap'))
    if aps and not stas:
        out.append(('Add stations: press S, then click where users sit. '
                    'They join the strongest AP in range.', 'tool:sta'))
    if s.get('out_of_range'):
        out.append(('%d station%s out of range of every AP: move them '
                    'closer or raise the AP range.' % (
                        s['out_of_range'], '' if s['out_of_range'] == 1
                        else 's'), 'select:out_of_range'))
    if aps > 1 and not s.get('ap_links'):
        out.append(('Your APs are not cabled together: Auto-configure adds '
                    'the cables, a controller and channels in one go.',
                    'autoconf'))
    if s.get('problems'):
        out.append(('%d problem%s would stop the simulation: open Check '
                    'network to see and fix them.' % (
                        s['problems'], '' if s['problems'] == 1 else 's'),
                    'check'))
    if aps and stas and not s.get('walls'):
        out.append(('Optional: draw walls (W) so the signal model knows '
                    'your floor plan.', 'tool:wall'))
    if aps and stas and not s.get('security'):
        out.append(('Optional: secure the network (Network > Network '
                    'settings: SSIDs, WPA3, accounts, VLANs).', 'netsettings'))
    if s.get('dirty'):
        out.append(('Unsaved changes: press Ctrl+S to save into data/.',
                    'save'))
    if aps and stas and not s.get('problems') and not s.get('dirty'):
        out.append(('Ready: run it from the launcher, or Export .py for a '
                    'stand-alone script.', 'export'))
    return out


def viewer_steps(s):
    out = []
    if not s.get('nodes'):
        out.append(('Waiting for the network: the simulator is still '
                    'starting.', None))
        return out
    if s.get('disconnected'):
        out.append(('%d station%s not connected: drag it next to an AP, or '
                    'right-click > Connect to.' % (
                        s['disconnected'],
                        '' if s['disconnected'] == 1 else 's'),
                    'select:disconnected'))
    if s.get('api') and not s.get('heatmaps'):
        out.append(('Coverage map: run src/ai/planner.py heatmap topo.json '
                    '--push ID KEY to show a heatmap here.', 'api'))
    if s.get('routines') and not s.get('routines_running'):
        out.append(('Routines are paused: press Play in the Routines group '
                    'to walk the stations.', 'routines'))
    if not out:
        out.append(('All stations connected. Click a device to inspect it, '
                    'or press C for the Mininet CLI.', None))
    return out


# ================================================================ intents ===
_KIND_WORDS = {
    'ap': ('ap', 'aps', 'access point', 'access points', 'accesspoint',
           'router', 'routers'),
    'sta': ('station', 'stations', 'sta', 'stas', 'laptop', 'laptops',
            'phone', 'phones', 'client', 'clients', 'user', 'users'),
    'car': ('car', 'cars', 'vehicle', 'vehicles'),
    'host': ('host', 'hosts', 'server', 'servers', 'pc', 'pcs'),
    'switch': ('switch', 'switches'),
    'ctrl': ('controller', 'controllers'),
}
KIND_TEXT = {'ap': 'access point', 'sta': 'station', 'car': 'car',
             'host': 'host', 'switch': 'switch', 'ctrl': 'controller'}
_NUM = {'a': 1, 'an': 1, 'one': 1, 'two': 2, 'three': 3, 'four': 4,
        'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10}


def _kind(word):
    w = word.strip().lower()
    for k, words in _KIND_WORDS.items():
        if w in words:
            return k
    return None


def parse_intent(text, names=()):
    """Plain text -> [(label, spec)] the app can run. spec is a tuple:
    ('add', kind, n) ('link', a, b) ('move', name, x, y) ('select', name)
    ('delete', name) ('tool', kind) ('theme', 'dark'|'light')
    ('animations', 'smooth'|'instant') ('do', what) where what is one of
    save open new fit top 3d check autoconf export undo redo help run."""
    t = ' '.join(text.lower().replace(',', ' ').split())
    if not t:
        return []
    names = list(names)
    lower = dict((n.lower(), n) for n in names)
    out = []
    num = r'(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten)'
    m = re.match(r'^(?:add|place|create|new|insert|put)\s+(?:%s\s+)?(.+?)'
                 r'(?:\s+here)?$' % num, t)
    if m:
        n = m.group(1)
        k = _kind(m.group(2))
        if k:
            count = int(n) if n and n.isdigit() else _NUM.get(n or '', 1)
            count = max(1, min(count, 50))
            word = KIND_TEXT[k]
            out.append(('Add %d %s' % (count, word if count == 1 else
                                       word + ('es' if word.endswith('h')
                                               else 's')),
                        ('add', k, count)))
    m = re.match(r'^(?:connect|link|join|associate|attach)\s+(\S+)\s+'
                 r'(?:to|with|and|on)\s+(\S+)$', t)
    if m and m.group(1) in lower and m.group(2) in lower:
        a, b = lower[m.group(1)], lower[m.group(2)]
        out.append(('Link %s to %s' % (a, b), ('link', a, b)))
    m = re.match(r'^(?:move|put|place|go)\s+(\S+)\s+(?:to\s+)?\(?'
                 r'(-?[\d.]+)\s+(-?[\d.]+)\)?$', t)
    if m and m.group(1) in lower:
        n = lower[m.group(1)]
        x, y = float(m.group(2)), float(m.group(3))
        out.append(('Move %s to (%g, %g)' % (n, x, y), ('move', n, x, y)))
    m = re.match(r'^(?:select|find|show|go to|goto|where is|zoom to)\s+(\S+)$',
                 t)
    if m and m.group(1) in lower:
        out.append(('Select %s' % lower[m.group(1)],
                    ('select', lower[m.group(1)])))
    m = re.match(r'^(?:delete|remove|erase)\s+(\S+)$', t)
    if m and m.group(1) in lower:
        out.append(('Delete %s' % lower[m.group(1)],
                    ('delete', lower[m.group(1)])))
    if re.search(r'\b(dark)\b', t) and re.search(r'mode|theme|dark$', t):
        out.append(('Switch to dark mode', ('theme', 'dark')))
    if re.search(r'\b(light)\b', t) and re.search(r'mode|theme|light$', t):
        out.append(('Switch to light mode', ('theme', 'light')))
    if re.search(r'(no|disable|stop|turn off|without)\s+anim', t) or \
            re.search(r'\binstant\b', t):
        out.append(('Instant transitions (no animations)',
                    ('animations', 'instant')))
    elif re.search(r'(enable|turn on|smooth)\s*anim|smooth', t):
        out.append(('Smooth animations', ('animations', 'smooth')))
    verbs = (('save', r'^save( it| file| topology)?$'),
             ('open', r'^open( a)?( file| topology)?$'),
             ('new', r'^(new|blank)( file| network| topology)?$'),
             ('fit', r'^(fit|fit view|show all|zoom (to )?fit|see everything)$'),
             ('top', r'^(top|top view|from above|2d)$'),
             ('3d', r'^(3d|3d view|perspective)$'),
             ('check', r'^(check|check network|validate|verify|problems?)$'),
             ('autoconf', r'^(auto ?config(ure)?|fix (it|everything|all))$'),
             ('export', r'^export( py| script)?$'),
             ('undo', r'^undo$'), ('redo', r'^redo$'),
             ('help', r'^(help|shortcuts|controls|\?)$'),
             ('run', r'^(run|start|simulate)( it| network| simulation)?$'))
    for what, rx in verbs:
        if re.match(rx, t):
            out.append((what.capitalize() if what != '3d' else '3D view',
                        ('do', what)))
    m = re.match(r'^(?:tool\s+)?(\w[\w ]*?)(?:\s+tool)?$', t)
    if m and not out:
        k = _kind(m.group(1))
        if k:
            out.append(('Place a %s (click the floor)' % KIND_TEXT[k],
                        ('tool', k)))
    return out


# ===================================================================== Tk ===
def _C():
    try:
        from ui_common import C
    except ImportError:
        from .ui_common import C
    return C


def hoverable(w, normal, hover, press=None, opt='bg'):
    """Colour feedback: smooth on hover, instant on press."""
    press = press or hover

    def enter(e=None):
        if str(w.cget('state')) != 'disabled':
            color_to(w, opt, hover)

    def leave(e=None):
        color_to(w, opt, normal)

    def down(e=None):
        try:
            w.configure(**{opt: press})
        except Exception:
            pass
    w.bind('<Enter>', enter, add='+')
    w.bind('<Leave>', leave, add='+')
    w.bind('<ButtonPress-1>', down, add='+')
    w.bind('<ButtonRelease-1>', enter, add='+')
    return w


def flat_button(tk, parent, text, cmd, accent=False, icon_name=None,
                width=None, compact=False):
    """Sharp, flat button with a 1 px border and hover / press feedback."""
    C = _C()
    bg = C['accent'] if accent else C['btn']
    fg = '#ffffff' if accent else C['text']
    hov = C['accent_hover'] if accent else C['accent_soft']
    b = tk.Button(parent, text=text, command=cmd, relief='flat', bd=0,
                  bg=bg, fg=fg, activebackground=hov,
                  activeforeground=fg, highlightthickness=1,
                  highlightbackground=C['accent'] if accent else C['border'],
                  highlightcolor=C['focus'], padx=4 if compact else 8,
                  pady=0 if compact else 2, cursor='hand2', font=FONT,
                  takefocus=1)
    img = bind_icon(b, icon_name, 16,
        'on_accent' if accent else 'text') if icon_name else None
    if img is not None:
        b.configure(compound='left' if text else 'center')
    if width:
        b.configure(width=width if img is None else width * 7)
    hoverable(b, bg, hov)
    return b


class Toasts(object):
    """Short messages at the bottom right: slide up, stay, fade out."""
    COL = {'info': 'accent', 'ok': 'ok', 'warn': 'warn'}

    def __init__(self, root):
        self.root, self.items = root, []

    def show(self, text, kind='info', ms=2600):
        import tkinter as tk
        C = _C()
        f = tk.Frame(self.root, bg=C['surface'], highlightthickness=1,
                     highlightbackground=C['border'])
        tk.Frame(f, width=3, bg=C[self.COL.get(kind, 'accent')]).pack(
            side='left', fill='y')
        lb = tk.Label(f, text=text, bg=C['surface'], fg=C['text'], font=FONT,
                      padx=10, pady=6, justify='left', wraplength=360)
        lb.pack(side='left')
        f.bind('<Button-1>', lambda e: self.hide(f))
        lb.bind('<Button-1>', lambda e: self.hide(f))
        self.items.append(f)
        self.layout(f)
        self.root.after(ms, lambda: self.hide(f))
        return f

    def layout(self, new=None):
        y = 16
        for f in reversed(self.items):
            f.update_idletasks()
            h = f.winfo_reqheight()
            goal = 1.0 - (y + h) / max(self.root.winfo_height(), 1)
            if f is new and Motion.on():
                Tween(f, 180, lambda t, f=f, g=goal: f.place(
                    relx=1.0, rely=g + 0.04 * (1 - t), x=-16, anchor='ne'))
            else:
                f.place(relx=1.0, rely=goal, x=-16, anchor='ne')
            y += h + 8

    def hide(self, f):
        if f not in self.items:
            return
        self.items.remove(f)
        try:
            f.destroy()
        except Exception:
            pass
        self.layout()


class TitleBar(object):
    """Custom title bar (VS Code style): app icon, menus area, a command
    centre, window buttons. The system decorations are removed while the
    window stays a normal managed window (taskbar, Alt+Tab, focus):
    Windows: caption style bits + square corners (DWM), X11 / XWayland:
    _MOTIF_WM_HINTS. Any failure keeps the system title bar."""

    H = 32

    def __init__(self, tk, root, title, on_close, on_search=None,
                 app_icon='wifi', resizable=True):
        self.tk, self.root, self.on_close = tk, root, on_close
        C = _C()
        self.frame = tk.Frame(root, bg=C['title_bg'], height=self.H)
        self.frame.pack(side='top', fill='x')
        self.frame.pack_propagate(False)
        self.logo = tk.Label(self.frame, bg=C['title_bg'], padx=10)
        bind_icon(self.logo, app_icon, 16, 'accent')
        self.logo.pack(side='left')
        self.menus = tk.Frame(self.frame, bg=C['title_bg'])
        self.menus.pack(side='left')
        self.btns = tk.Frame(self.frame, bg=C['title_bg'])
        self.btns.pack(side='right', fill='y')
        for name, fn, danger in (('minimize', self.minimize, False),
                                 ('maximize', self.toggle_max, False),
                                 ('close', on_close, True)):
            b = tk.Label(self.btns, bg=C['title_bg'], width=44,
                         cursor='hand2')
            bind_icon(b, name, 12, 'title_fg')
            b.pack(side='left', fill='y')
            b.bind('<ButtonRelease-1>', lambda e, f=fn: f())
            hoverable(b, C['title_bg'], '#e81123' if danger
                      else C['title_btn'])
            if name == 'maximize':
                self.max_btn = b
        self.center = tk.Label(self.frame, text='', bg=C['title_btn'],
                               fg=C['muted'], font=FONT_SMALL, padx=40,
                               pady=2, cursor='hand2')
        self.title = tk.Label(self.frame, text=title, bg=C['title_bg'],
                              fg=C['title_fg'], font=FONT_TITLE)
        self.searchable = bool(on_search)
        if on_search:                    # command centre shows the title
            self.center.configure(compound='left', padx=16)
            bind_icon(self.center, 'search', 12, 'muted')
            self.center.place(relx=0.5, rely=0.5, anchor='center')
            self.center.bind('<Button-1>', lambda e: on_search())
            hoverable(self.center, C['title_btn'], C['border'])
            self.set_title(title)
        else:
            self.title.place(relx=0.5, rely=0.5, anchor='center')
        for w in (self.frame, self.title, self.logo, self.menus):
            w.bind('<ButtonPress-1>', self.start_move)
            w.bind('<B1-Motion>', self.move)
            w.bind('<Double-Button-1>', lambda e: self.toggle_max())
        self.maxed, self.normal_geo = False, None
        self.active = strip_decorations(root)
        if not self.active:                     # system bar stays: no copy
            self.frame.pack_forget()
        self.grips = ResizeGrips(root) if (self.active and
                                            resizable) else None

    def attach_menu(self, menu):
        """Show a menu bar's cascades in the title bar (File, Edit...).
        Without a custom bar the system menu bar is used."""
        if not self.active:
            self.root.config(menu=menu)
            return
        C = _C()
        for w in self.menus.winfo_children():
            w.destroy()
        end = menu.index('end')
        for i in range(0 if end is None else end + 1):
            if menu.type(i) != 'cascade':
                continue
            sub = self.root.nametowidget(menu.entrycget(i, 'menu'))
            lb = self.tk.Label(self.menus, text=menu.entrycget(i, 'label'),
                               bg=C['title_bg'], fg=C['title_fg'], font=FONT,
                               padx=8, pady=6, cursor='hand2')
            lb.pack(side='left', fill='y')
            hoverable(lb, C['title_bg'], C['title_btn'])
            lb.bind('<Button-1>', lambda e, m=sub, w=lb: m.tk_popup(
                w.winfo_rootx(), w.winfo_rooty() + w.winfo_height()))

    def set_title(self, text):
        self.title.configure(text=text)
        if self.searchable:
            self.center.configure(text='  %s   |   search or type what you '
                                       'want (Ctrl+K)' % text)
        self.root.title(text)

    def start_move(self, e):
        self._off = (e.x_root - self.root.winfo_x(),
                     e.y_root - self.root.winfo_y())

    def move(self, e):
        if self.maxed:
            self.toggle_max()
            self._off = (self.root.winfo_width() // 2, self.H // 2)
        self.root.geometry('+%d+%d' % (e.x_root - self._off[0],
                                       e.y_root - self._off[1]))

    def minimize(self):
        self.root.iconify()

    def toggle_max(self):
        if not self.active:
            return
        r = self.root
        C = _C()
        if self.maxed:
            r.geometry(self.normal_geo)
            self.maxed = False
            bind_icon(self.max_btn, 'maximize', 12, 'title_fg')
        else:
            self.normal_geo = r.geometry()
            r.geometry('%dx%d+0+0' % (r.winfo_screenwidth(),
                                      r.winfo_screenheight() - 40))
            self.maxed = True
            bind_icon(self.max_btn, 'restore', 12, 'title_fg')


def strip_decorations(root):
    """Remove the system title bar and rounded corners; True on success."""
    root.update_idletasks()
    try:
        if sys.platform.startswith('win'):
            import ctypes
            u32 = ctypes.windll.user32
            hwnd = u32.GetParent(root.winfo_id()) or root.winfo_id()
            GWL_STYLE, WS_CAPTION = -16, 0x00C00000
            WS_THICKFRAME = 0x00040000
            st = u32.GetWindowLongW(hwnd, GWL_STYLE)
            # no caption and no system frame: ResizeGrips resize it
            u32.SetWindowLongW(hwnd, GWL_STYLE,
                               st & ~(WS_CAPTION | WS_THICKFRAME))
            u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)  # FRAMECHANGED
            try:                                 # Windows 11: square corners
                pref = ctypes.c_int(1)            # DWMWCP_DONOTROUND
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
            except Exception:
                pass
            return True
        if root.tk.call('tk', 'windowingsystem') == 'x11':
            return _motif_hints(root)
    except Exception:
        return False
    return False


def _motif_hints(root):
    import ctypes
    import ctypes.util
    lib = ctypes.util.find_library('X11')
    if not lib:
        return False
    x = ctypes.cdll.LoadLibrary(lib)
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XInternAtom.restype = ctypes.c_ulong
    x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                                  ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    x.XFlush.argtypes = [ctypes.c_void_p]
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    dpy = x.XOpenDisplay(None)
    if not dpy:
        return False
    try:
        win = int(root.wm_frame(), 16)
        atom = x.XInternAtom(dpy, b'_MOTIF_WM_HINTS', 0)
        hints = (ctypes.c_long * 5)(2, 0, 0, 0, 0)   # decorations = 0
        x.XChangeProperty(dpy, win, atom, atom, 32, 0, hints, 5)
        x.XFlush(dpy)
    finally:
        x.XCloseDisplay(dpy)
    return True


class ResizeGrips(object):
    """Resize from the window edges once the system frame is gone."""
    EDGE = 6

    def __init__(self, root):
        self.root, self.mode = root, None
        root.bind('<Motion>', self.hover, add='+')
        root.bind('<ButtonPress-1>', self.start, add='+')
        root.bind('<B1-Motion>', self.drag, add='+')
        root.bind('<ButtonRelease-1>', lambda e: setattr(self, 'mode', None),
                  add='+')

    def edge(self, e):
        x, y = e.x_root - self.root.winfo_rootx(), \
            e.y_root - self.root.winfo_rooty()
        w, h = self.root.winfo_width(), self.root.winfo_height()
        m = ''
        if y >= h - self.EDGE:
            m += 's'
        if x >= w - self.EDGE:
            m += 'e'
        elif x <= self.EDGE:
            m += 'w'
        return m

    def hover(self, e):
        if self.mode:
            return
        cur = {'s': 'sb_v_double_arrow', 'e': 'sb_h_double_arrow',
               'w': 'sb_h_double_arrow', 'se': 'bottom_right_corner',
               'sw': 'bottom_left_corner'}.get(self.edge(e), '')
        try:
            self.root.configure(cursor=cur)
        except Exception:
            pass

    def start(self, e):
        m = self.edge(e)
        if m:
            r = self.root
            self.mode = (m, e.x_root, e.y_root, r.winfo_x(), r.winfo_y(),
                         r.winfo_width(), r.winfo_height())

    def drag(self, e):
        if not self.mode:
            return
        m, x0, y0, wx, wy, w, h = self.mode
        dx, dy = e.x_root - x0, e.y_root - y0
        if 'e' in m:
            w = max(480, w + dx)
        if 'w' in m:
            w2 = max(480, w - dx)
            wx, w = wx + (w - w2), w2
        if 's' in m:
            h = max(360, h + dy)
        self.root.geometry('%dx%d+%d+%d' % (w, h, wx, wy))


class Guide(object):
    """One-line next-step strip under the ribbon: what to do now, with a
    button that does it. steps_fn() -> [(text, action)]; act(action)."""

    def __init__(self, tk, parent, steps_fn, act):
        C = _C()
        self.tk, self.steps_fn, self.act = tk, steps_fn, act
        self.frame = tk.Frame(parent, bg=C['accent_soft'], height=28)
        self.bar = tk.Frame(self.frame, width=3, bg=C['accent'])
        self.bar.pack(side='left', fill='y')
        self.ic = tk.Label(self.frame, bg=C['accent_soft'])
        self.ic.pack(side='left', padx=(8, 4))
        self.text = tk.Label(self.frame, bg=C['accent_soft'], fg=C['text'],
                             font=FONT, anchor='w')
        self.text.pack(side='left', fill='x', expand=True)
        self.count = tk.Label(self.frame, bg=C['accent_soft'], fg=C['muted'],
                              font=FONT_SMALL)
        self.count.pack(side='right', padx=8)
        self.go = flat_button(tk, self.frame, 'Do it', self.do, accent=True,
                              compact=True)
        self.go.pack(side='right', padx=4, pady=3)
        self.hide_btn = tk.Label(self.frame, text='Hide', bg=C['accent_soft'],
                                 fg=C['muted'], font=FONT_SMALL,
                                 cursor='hand2')
        self.hide_btn.pack(side='right', padx=4)
        self.hide_btn.bind('<Button-1>', lambda e: self.set_visible(False))
        self.current, self.visible, self.last = None, True, None

    def set_visible(self, on):
        self.visible = on
        slide_open(self.frame, on, pack={'fill': 'x', 'side': 'top'})

    def refresh(self):
        if not self.visible:
            return
        steps = self.steps_fn() or []
        cur = steps[0] if steps else ('Nothing to do: everything is set.',
                                      None)
        if cur == self.last:
            return
        self.last = cur
        self.current = cur[1]
        C = _C()
        if Motion.on():
            self.text.configure(fg=C['accent_soft'])
            color_to(self.text, 'fg', C['text'], 220)
        self.text.configure(text=cur[0])
        bind_icon(self.ic, 'bolt' if cur[1] else 'check', 14, 'accent')
        self.count.configure(text='%d more' % (len(steps) - 1)
                             if len(steps) > 1 else '')
        if cur[1]:
            self.go.pack(side='right', padx=4, pady=3)
        else:
            self.go.pack_forget()

    def do(self):
        if self.current:
            self.act(self.current)
