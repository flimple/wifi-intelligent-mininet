"""Shared UI toolkit for the editor (custom_edit.py) and the viewer
(custom_gui.py): themes (light / dark), Word-like collapsible ribbon,
git-graph device tree, picture adjustments, device icons and small drawing
helpers. Tkinter and Pillow are imported only inside the functions that
need them, so importing this module never requires a display.
"""
import json
import math
import os
import time

try:
    from .fsutil import match_owner, makedirs_owned
except ImportError:
    from fsutil import match_owner, makedirs_owned


try:                                    # one palette for every app
    from .ui_kit import (THEMES, Motion, fade_in, slide_open, hoverable,
                         bind_icon, retint, parse_intent, FONT, FONT_BOLD,
                         FONT_SMALL)
except ImportError:
    from ui_kit import (THEMES, Motion, fade_in, slide_open, hoverable,
                        bind_icon, retint, parse_intent, FONT, FONT_BOLD,
                        FONT_SMALL)


C = dict(THEMES['light'])


_BG_KEYS = ('bg', 'bar', 'btn', 'tabs', 'grid', 'grid_major', 'ap', 'ap_ring',
            'halo', 'bad_entry', 'select', 'tip_bg', 'axis', 'surface2',
            'border', 'title_bg', 'title_btn', 'accent_soft')


_FG_KEYS = ('text', 'muted', 'warn', 'ap', 'tip_fg', 'title_fg')


_BG_OPTS = ('background', 'activebackground', 'highlightbackground',
            'troughcolor', 'selectcolor', 'disabledbackground',
            'readonlybackground', 'selectbackground')


_FG_OPTS = ('foreground', 'activeforeground', 'insertbackground',
            'disabledforeground', 'highlightcolor', 'selectforeground')


PREFS_PATH = os.path.expanduser('~/.config/mininet_custom_ui.json')


def load_prefs():
    try:
        with open(PREFS_PATH) as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_prefs(**kw):
    p = load_prefs()
    p.update(kw)
    try:
        makedirs_owned(os.path.dirname(PREFS_PATH))
        with open(PREFS_PATH, 'w') as fh:
            json.dump(p, fh, indent=2)
        match_owner(PREFS_PATH)
    except Exception:
        pass


def _norm_col(root, c):
    try:
        r, g, b = root.winfo_rgb(c)
        return '#%02x%02x%02x' % (r // 256, g // 256, b // 256)
    except Exception:
        return str(c).lower()


def style_ttk(root):
    """ttk widgets (comboboxes) follow the palette."""
    from tkinter import ttk
    st = ttk.Style(root)
    try:
        st.theme_use('clam')
    except Exception:
        pass
    st.configure('TCombobox', fieldbackground=C['btn'], background=C['bar'],
                 foreground=C['text'], arrowcolor=C['text'],
                 bordercolor=C['grid_major'], lightcolor=C['bar'],
                 darkcolor=C['bar'], selectbackground=C['ap'],
                 selectforeground='white')
    st.map('TCombobox',
           fieldbackground=[('readonly', C['btn']), ('disabled', C['bar'])],
           foreground=[('readonly', C['text']), ('disabled', C['muted'])],
           background=[('readonly', C['bar'])])
    root.option_add('*TCombobox*Listbox.background', C['btn'])
    root.option_add('*TCombobox*Listbox.foreground', C['text'])
    root.option_add('*TCombobox*Listbox.selectBackground', C['ap'])
    # flat, square, one palette for every ttk widget (dialogs, tables)
    flat = dict(bordercolor=C['border'], lightcolor=C['surface'],
                darkcolor=C['surface'], relief='flat', borderwidth=1)
    st.configure('.', background=C['surface'], foreground=C['text'],
                 font=FONT, focuscolor=C['focus'], troughcolor=C['surface2'],
                 fieldbackground=C['surface2'], **flat)
    st.configure('TFrame', background=C['surface'])
    st.configure('TLabel', background=C['surface'], foreground=C['text'])
    st.configure('TButton', background=C['btn'], padding=(10, 3), **flat)
    st.map('TButton', background=[('pressed', C['accent']),
                                  ('active', C['accent_soft'])],
           foreground=[('pressed', C['on_accent'])],
           bordercolor=[('focus', C['focus'])])
    st.configure('Accent.TButton', background=C['accent'],
                 foreground=C['on_accent'], bordercolor=C['accent'])
    st.map('Accent.TButton', background=[('active', C['accent_hover'])])
    st.configure('TEntry', fieldbackground=C['surface2'],
                 insertcolor=C['text'], padding=3, **flat)
    st.map('TEntry', bordercolor=[('focus', C['focus'])])
    st.configure('TCheckbutton', background=C['surface'],
                 indicatorbackground=C['surface2'],
                 indicatorforeground=C['accent'])
    st.configure('TNotebook', background=C['surface'], tabmargins=0,
                 bordercolor=C['border'])
    st.configure('TNotebook.Tab', background=C['tabs'],
                 foreground=C['muted'], padding=(12, 4), **flat)
    st.map('TNotebook.Tab', background=[('selected', C['surface'])],
           foreground=[('selected', C['accent'])],
           expand=[('selected', (0, 0, 0, 0))])
    st.configure('Treeview', background=C['surface'],
                 fieldbackground=C['surface'], foreground=C['text'],
                 rowheight=24, **flat)
    st.map('Treeview', background=[('selected', C['accent'])],
           foreground=[('selected', C['on_accent'])])
    st.configure('Treeview.Heading', background=C['tabs'],
                 foreground=C['muted'], font=FONT_BOLD, **flat)
    st.configure('Vertical.TScrollbar', background=C['surface2'],
                 arrowcolor=C['muted'], gripcount=0, **flat)
    root.option_add('*Font', FONT)
    return st


def apply_theme(root, name):
    """Switch palette and recolour every Tk widget already on screen."""
    old = dict(C)
    C.clear()
    C.update(THEMES[name])
    bgmap, fgmap = {}, {}
    for keys, m in ((_BG_KEYS, bgmap), (_FG_KEYS, fgmap)):
        for k in keys:
            m[_norm_col(root, old[k])] = C[k]

    def walk(w):
        for opts, m in ((_BG_OPTS, bgmap), (_FG_OPTS, fgmap)):
            for o in opts:
                try:
                    v = w.cget(o)
                except Exception:
                    continue
                if not v:
                    continue
                nv = m.get(_norm_col(root, v))
                if nv:
                    try:
                        w.configure(**{o: nv})
                    except Exception:
                        pass
        for ch in w.winfo_children():
            walk(ch)
    walk(root)
    style_ttk(root)
    retint()                            # icons follow the palette


def _app_dir():
    """Folder for profile/ and data/. Next to this file when it runs as
    a script; for a compiled program (Nuitka / PyInstaller), which may run
    from a temporary or read-only place, a per-user folder."""
    import sys
    compiled = '__compiled__' in globals() or getattr(sys, 'frozen', False)
    if not compiled:
        return os.path.dirname(os.path.abspath(__file__))
    if sys.platform.startswith('win'):
        base = os.environ.get('APPDATA') or os.path.expanduser('~')
        return os.path.join(base, 'MiniEdit-WiFi')
    if sys.platform == 'darwin':
        return os.path.expanduser('~/Library/Application Support/'
                                  'MiniEdit-WiFi')
    base = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser(
        '~/.config')
    return os.path.join(base, 'miniedit-wifi')


APP_DIR = _app_dir()


class Properties(object):
    """profile/<app>.ini next to the program: options that are not part of a
    topology file (theme, toggles, window size, recent files...)."""

    def __init__(self, app):
        import configparser
        self.path = os.path.join(APP_DIR, 'profile', '%s.ini' % app)
        self.cp = configparser.ConfigParser(interpolation=None)
        try:
            self.cp.read(self.path)
        except Exception:
            pass

    def get(self, sec, key, default=None):
        try:
            v = self.cp.get(sec, key)
        except Exception:
            return default
        try:
            if isinstance(default, bool):
                return v.strip().lower() in ('1', 'true', 'yes', 'on')
            if isinstance(default, int):
                return int(float(v))
            if isinstance(default, float):
                return float(v)
        except ValueError:
            return default
        return v

    def set(self, sec, key, value):
        if not self.cp.has_section(sec):
            self.cp.add_section(sec)
        self.cp.set(sec, key, str(value))

    def items(self, sec):
        try:
            return self.cp.items(sec)
        except Exception:
            return []

    def clear(self, sec):
        if self.cp.has_section(sec):
            self.cp.remove_section(sec)

    def save(self):
        try:
            makedirs_owned(os.path.dirname(self.path))
            tmp = self.path + '.tmp'
            with open(tmp, 'w') as fh:
                self.cp.write(fh)
            match_owner(tmp, like=self.path)
            os.replace(tmp, self.path)
        except Exception:
            pass

    def bind(self, sec, pairs):
        """Load tk variables from the file, and save them on every change."""
        for key, var in pairs:
            cur = var.get()
            var.set(self.get(sec, key, cur))

            def store(*a, k=key, v=var):
                try:
                    self.set(sec, k, v.get())
                    self.save()
                except Exception:
                    pass
            var.trace_add('write', store)


def camera_state(win):
    """Camera as plain data, independent of the window size."""
    w, h = win.size()
    s = max(win.scale, 1e-9)
    return {'yaw': round(win.yaw, 5), 'pitch': round(win.pitch, 5),
            'target': [round(float(v), 3) for v in win.target],
            'span': round(min(w, h) / s, 4),
            'pan': [round(win.pan[0] / s, 4), round(win.pan[1] / s, 4)]}


def apply_camera(win, cam):
    try:
        w, h = win.size()
        win.scale = min(w, h) / max(float(cam.get('span') or 100), 1e-6)
        win.yaw = float(cam.get('yaw', win.yaw))
        win.pitch = float(cam.get('pitch', win.pitch))
        t = cam.get('target') or win.target
        win.target = (float(t[0]), float(t[1]), float(t[2]))
        p = cam.get('pan') or [0, 0]
        win.pan = [float(p[0]) * win.scale, float(p[1]) * win.scale]
        win.user_view = True
        return True
    except (TypeError, ValueError, IndexError, AttributeError):
        return False


class _FlowBar(object):
    """A frame whose child groups flow left-to-right and wrap to new rows."""

    def __init__(self, tk, parent, bg, gap=10, vgap=4):
        self.tk, self.bg, self.gap, self.vgap = tk, bg, gap, vgap
        self.frame = tk.Frame(parent, bg=bg, height=40)
        self.groups = []
        self.frame.bind('<Configure>', lambda e: self.layout())
        self.frame.after_idle(self.layout)

    def group(self):
        g = self.tk.Frame(self.frame, bg=self.bg)
        self.groups.append(g)
        return g

    def layout(self):
        W = self.frame.winfo_width()
        if W <= 1:
            W = self.frame.winfo_toplevel().winfo_width()
        x, y, row_h = 6, self.vgap, 0
        for g in self.groups:
            w, h = g.winfo_reqwidth(), g.winfo_reqheight()
            if x > 6 and x + w > W - 6:            # wrap to a new row
                x, y, row_h = 6, y + row_h + self.vgap, 0
            g.place(x=x, y=y)
            x += w + self.gap
            row_h = max(row_h, h)
        total = y + row_h + self.vgap
        if int(self.frame.cget('height')) != total:
            self.frame.config(height=total)


class _Ribbon(object):
    """Word-like ribbon: tabs (categories) with captioned groups.
    Collapse with the button on the right, double-click on a tab, or
    Ctrl+F1; clicking a tab while collapsed opens it again."""

    def __init__(self, tk, parent):
        self.tk = tk
        self.frame = tk.Frame(parent, bg=C['bar'])
        self.head = tk.Frame(self.frame, bg=C['tabs'])
        self.head.pack(fill='x')
        self.body = tk.Frame(self.frame, bg=C['bar'])
        self.body.pack(fill='x')
        self.tabs, self.current, self.collapsed = {}, None, False
        self.btn = tk.Label(self.head, text='Collapse ribbon', bg=C['tabs'],
                            fg=C['muted'], cursor='hand2',
                            font=('TkDefaultFont', 8))
        self.btn.pack(side='right', padx=10)
        self.btn.bind('<Button-1>', lambda e: self.toggle())
        self.extra = tk.Frame(self.head, bg=C['tabs'])  # right side widgets
        self.extra.pack(side='right')

    def tab(self, name):
        tk = self.tk
        box = tk.Frame(self.head, bg=C['tabs'])
        box.pack(side='left')
        lb = tk.Label(box, text=name, padx=14, pady=5, bg=C['tabs'],
                      fg=C['muted'], cursor='hand2', font=FONT_BOLD)
        lb.pack(side='top')
        line = tk.Frame(box, height=2, bg=C['tabs'])    # active underline
        line.pack(side='top', fill='x')
        lb.bind('<Button-1>', lambda e, n=name: self.select(n))
        lb.bind('<Double-Button-1>', lambda e: self.toggle())
        lb.bind('<Enter>', lambda e: self.current != name and lb.config(
            fg=C['text']))
        lb.bind('<Leave>', lambda e: self.current != name and lb.config(
            fg=C['muted']))
        page = _FlowBar(tk, self.body, C['bar'])
        lb.line = line
        self.tabs[name] = (lb, page)
        if self.current is None:
            self.select(name)
        return page

    def group(self, page, caption):
        """Captioned group inside a tab page (caption under it, like Word)."""
        tk = self.tk
        outer = page.group()
        tk.Frame(outer, width=1, bg=C['border']).pack(side='right', fill='y',
                                                      padx=(8, 0), pady=4)
        col = tk.Frame(outer, bg=C['bar'])
        col.pack(side='left', fill='y')
        tk.Label(col, text=caption.upper(), bg=C['bar'], fg=C['muted'],
                 font=(FONT_SMALL[0], 7, 'bold')).pack(side='bottom')
        body = tk.Frame(col, bg=C['bar'])
        body.pack(side='top', expand=True)
        return body

    def select(self, name):
        if self.collapsed:
            self.toggle()
        for n, (lb, page) in self.tabs.items():
            if n == name:
                lb.config(bg=C['bar'], fg=C['accent'])
                lb.master.config(bg=C['bar'])
                lb.line.config(bg=C['accent'])
                page.frame.pack(fill='x')
                page.frame.after_idle(page.layout)
            else:
                lb.config(bg=C['tabs'], fg=C['muted'])
                lb.master.config(bg=C['tabs'])
                lb.line.config(bg=C['tabs'])
                page.frame.pack_forget()
        self.current = name

    def toggle(self):
        self.collapsed = not self.collapsed
        slide_open(self.body, not self.collapsed)       # smooth or instant
        self.btn.config(text='Expand ribbon' if self.collapsed
                        else 'Collapse ribbon')


LANE_COL = {'wifi': 'rf', 'auto': 'rf', 'wired': 'wired',
            'control': 'control', 'adhoc': 'peer', 'mesh': 'peer'}


KIND_RANK = {'ctrl': 0, 'switch': 1, 'ap': 2, 'host': 3, 'sta': 3, 'car': 3}


def build_tree(nodes, edges):
    """Turn devices + links into git-graph rows.
    nodes: [(name, kind)]; edges: [(a, b, link_type, text)].
    Each device appears once; parents are higher in the hierarchy
    (controller > switch > AP > host / station). Extra links of an already
    placed device are listed in its 'also' field."""
    kind = dict(nodes)
    kids, also = {}, {}
    for a, b, lt, txt in edges:
        if a not in kind or b not in kind:
            continue
        ra, rb = KIND_RANK.get(kind[a], 9), KIND_RANK.get(kind[b], 9)
        if (rb, b) < (ra, a):
            a, b = b, a
        kids.setdefault(a, []).append((b, lt, txt))
    order = sorted(kind, key=lambda n: (KIND_RANK.get(kind[n], 9), n))
    rows, placed = [], {}

    def visit(n, depth, parent, lt, txt):
        placed[n] = len(rows)
        rows.append({'name': n, 'kind': kind[n], 'depth': depth,
                     'parent': parent, 'link': lt, 'link_text': txt,
                     'also': []})
        me = placed[n]
        for c, clt, ctxt in sorted(kids.get(n, []),
                                   key=lambda k: (KIND_RANK.get(kind[k[0]], 9),
                                                  k[0])):
            if c in placed:
                rows[placed[c]]['also'].append('%s %s' % (clt, n))
                rows[me]['also'].append('%s %s' % (clt, c))
                continue
            visit(c, depth + 1, me, clt, ctxt)
    for n in order:
        if n not in placed:
            visit(n, 0, None, None, '')
    return rows


class _TreePanel(object):
    """Device / connection list drawn like `git log --graph`.
    provider must offer: tree_rows() -> rows (see build_tree, plus
    optional 'detail'), tree_menu(menu, row), tree_activate(row),
    tree_select(row), draw_kind_icon(canvas, kind, x, y)."""
    ROW = 30

    def __init__(self, tk, root, provider, title='Devices & connections'):
        self.tk, self.p = tk, provider
        top = self.top = tk.Toplevel(root)
        top.title(title)
        top.configure(bg=C['bg'])
        top.geometry('460x620')
        head = tk.Frame(top, bg=C['bar'], padx=8, pady=6)
        head.pack(fill='x')
        tk.Label(head, text=title, bg=C['bar'], fg=C['text'],
                 font=('TkDefaultFont', 11, 'bold')).pack(side='left')
        self.filter = tk.StringVar()
        e = tk.Entry(head, textvariable=self.filter, width=14, relief='flat',
                     bg=C['btn'], fg=C['text'], insertbackground=C['text'],
                     highlightthickness=1, highlightbackground=C['grid_major'])
        e.pack(side='right')
        tk.Label(head, text='filter', bg=C['bar'], fg=C['muted']).pack(
            side='right', padx=4)
        self.filter.trace_add('write', lambda *a: self.refresh())
        tk.Label(top, text='click: select   double-click: go to + inspect   '
                 'right-click: actions', bg=C['bg'], fg=C['muted'],
                 font=('TkDefaultFont', 8)).pack(fill='x')
        wrap = tk.Frame(top, bg=C['bg'])
        wrap.pack(fill='both', expand=True)
        self.cv = tk.Canvas(wrap, bg=C['bg'], highlightthickness=0)
        sb = tk.Scrollbar(wrap, orient='vertical', command=self.cv.yview)
        self.cv.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.cv.pack(side='left', fill='both', expand=True)
        self.cv.bind('<Button-1>', self.on_click)
        self.cv.bind('<Double-Button-1>', self.on_double)
        self.cv.bind('<Button-3>', self.on_menu)
        for ev, d in (('<Button-4>', -1), ('<Button-5>', 1)):
            self.cv.bind(ev, lambda e, d=d: self.cv.yview_scroll(d * 2, 'units'))
        self.cv.bind('<MouseWheel>', lambda e: self.cv.yview_scroll(
            -1 if e.delta > 0 else 1, 'units'))
        top.protocol('WM_DELETE_WINDOW', self.close)
        self.rows, self.sel = [], None
        self.alive = True
        self.refresh()

    def close(self):
        self.alive = False
        self.top.destroy()

    def row_at(self, y):
        i = int(self.cv.canvasy(y) // self.ROW)
        return self.rows[i] if 0 <= i < len(self.rows) else None

    def on_click(self, e):
        r = self.row_at(e.y)
        if r:
            self.sel = r['name']
            self.p.tree_select(r)
            self.refresh()

    def on_double(self, e):
        r = self.row_at(e.y)
        if r:
            self.p.tree_activate(r)

    def on_menu(self, e):
        r = self.row_at(e.y)
        if not r:
            return
        self.sel = r['name']
        self.refresh()
        m = self.tk.Menu(self.top, tearoff=0, bg=C['btn'], fg=C['text'],
                         activebackground=C['ap'], activeforeground='white')
        self.p.tree_menu(m, r)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def refresh(self):
        if not self.alive or not self.top.winfo_exists():
            return
        rows = self.p.tree_rows()
        f = self.filter.get().strip().lower()
        if f:
            keep = set()
            for i, r in enumerate(rows):
                if f in (r['name'] + ' ' + r.get('detail', '')).lower():
                    j = i
                    while j is not None:               # keep the branch
                        keep.add(j)
                        j = rows[j]['parent']
            remap, out = {}, []
            for i, r in enumerate(rows):
                if i in keep:
                    remap[i] = len(out)
                    out.append(dict(r))
            for r in out:
                r['parent'] = remap.get(r['parent'])
            rows = out
        self.rows = rows
        cv, R = self.cv, self.ROW
        cv.delete('all')
        cv.configure(bg=C['bg'])
        maxd = max([r['depth'] for r in rows] or [0])
        tx = 22 + (maxd + 1) * 22
        for i, r in enumerate(rows):
            y = i * R + R / 2
            if r['name'] == self.sel:
                cv.create_rectangle(0, i * R + 1, 2000, (i + 1) * R - 1,
                                    fill=C['halo'], outline='')
        for i, r in enumerate(rows):                       # branches
            if r['parent'] is None:
                continue
            p = r['parent']
            px, py = 18 + rows[p]['depth'] * 22, p * R + R / 2
            cx, cy = 18 + r['depth'] * 22, i * R + R / 2
            col = C.get(LANE_COL.get(r['link'] or '', ''), C['axis'])
            cv.create_line(px, py + 7, px, cy - 12, px, cy - 2, px + 4, cy,
                           cx - 7, cy, fill=col, width=2.5, smooth=True,
                           dash=(4, 3) if r['link'] in ('control', 'auto',
                                                        'adhoc', 'mesh')
                           else None)
        for i, r in enumerate(rows):                       # dots + text
            x, y = 18 + r['depth'] * 22, i * R + R / 2
            self.p.draw_kind_icon(cv, r['kind'], x, y)
            cv.create_text(tx, y - 6, anchor='w', text=r['name'],
                           fill=C['text'], font=('TkDefaultFont', 10, 'bold'))
            sub = r.get('detail', '')
            if r['link']:
                sub = ('%s %s' % (r['link'], r.get('link_text') or '')).strip() \
                    + ('  ·  ' + sub if sub else '')
            if r['also']:
                sub += '  ·  also: ' + ', '.join(r['also'])
            cv.create_text(tx, y + 8, anchor='w', text=sub, fill=C['muted'],
                           font=('TkDefaultFont', 8))
        cv.configure(scrollregion=(0, 0, 600, max(len(rows) * R, 10)))


PIC_EDIT_KEYS = ('crop_l', 'crop_t', 'crop_r', 'crop_b', 'brightness',
                 'contrast', 'saturation', 'grayscale', 'invert', 'flip_h',
                 'flip_v', 'rot90', 'key_white', 'key_level')


PIC_EDIT_DEFAULTS = {'crop_l': 0.0, 'crop_t': 0.0, 'crop_r': 0.0,
                     'crop_b': 0.0, 'brightness': 100.0, 'contrast': 100.0,
                     'saturation': 100.0, 'grayscale': False, 'invert': False,
                     'flip_h': False, 'flip_v': False, 'rot90': '0',
                     'key_white': False, 'key_level': 235.0}


def pic_edits_key(p):
    return tuple(p.get(k, PIC_EDIT_DEFAULTS[k]) for k in PIC_EDIT_KEYS)


def apply_pic_edits(img, p):
    """Non-destructive picture adjustments (RGBA in, RGBA out):
    rotate (clockwise), flips, crop (% of each side), grayscale,
    brightness / contrast / saturation (%), invert, white -> transparent."""
    from PIL import Image, ImageChops, ImageEnhance, ImageOps
    g = lambda k: p.get(k, PIC_EDIT_DEFAULTS[k])
    rot = str(g('rot90'))
    if rot == '90':
        img = img.transpose(Image.ROTATE_270)
    elif rot == '180':
        img = img.transpose(Image.ROTATE_180)
    elif rot == '270':
        img = img.transpose(Image.ROTATE_90)
    if g('flip_h'):
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
    if g('flip_v'):
        img = img.transpose(Image.FLIP_TOP_BOTTOM)
    w, h = img.size  # crop what you see (after rotate / flip)
    l, t = float(g('crop_l')) / 100.0, float(g('crop_t')) / 100.0
    r, b = float(g('crop_r')) / 100.0, float(g('crop_b')) / 100.0
    if (l or t or r or b) and l + r < 0.98 and t + b < 0.98:
        img = img.crop((int(w * l), int(h * t), max(int(w * (1 - r)),
                                                     int(w * l) + 1),
                        max(int(h * (1 - b)), int(h * t) + 1)))
    alpha = img.getchannel('A')
    rgb = img.convert('RGB')
    if g('grayscale'):
        rgb = ImageOps.grayscale(rgb).convert('RGB')
    for key, enh in (('brightness', ImageEnhance.Brightness),
                     ('contrast', ImageEnhance.Contrast),
                     ('saturation', ImageEnhance.Color)):
        v = float(g(key))
        if abs(v - 100.0) > 1e-6:
            rgb = enh(rgb).enhance(max(v, 0.0) / 100.0)
    if g('invert'):
        rgb = ImageOps.invert(rgb)
    if g('key_white'):
        lvl = int(float(g('key_level')))
        mask = rgb.convert('L').point(lambda v: 0 if v >= lvl else 255)
        alpha = ImageChops.multiply(alpha, mask)
    out = rgb.convert('RGBA')
    out.putalpha(alpha)
    return out


def _mix(c1, c2, t):
    """Blend two #rrggbb colours (t=0 -> c1, t=1 -> c2)."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return '#%02x%02x%02x' % tuple(int(a[i] + (b[i] - a[i]) * t)
                                   for i in range(3))


def _nice_step(span, target=8):
    raw = max(span, 1e-9) / target
    p = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * p:
            return m * p
    return 10 * p


def _in_poly(x, y, pts):
    inside, j = False, len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and \
                x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            inside = not inside
        j = i
    return inside


def _shade(col, t):
    """Lighter (t > 0) or darker (t < 0) version of a #rrggbb colour."""
    return _mix(col, '#ffffff', t) if t > 0 else _mix(col, '#000000', -t)


def _gear(cv, x, y, r, col, teeth=8):
    pts = []
    for i in range(teeth * 2):
        a = math.pi * i / teeth
        rr = r if i % 2 == 0 else r * 0.72
        for da in (-0.18, 0.18):
            pts += [x + rr * math.cos(a + da), y + rr * math.sin(a + da)]
    cv.create_polygon(pts, fill=col, outline='')
    cv.create_oval(x - r * 0.35, y - r * 0.35, x + r * 0.35, y + r * 0.35,
                   fill=_shade(col, -0.45), outline='')


def draw_icon(cv, kind, x, y, ow='white', s=1.0):
    """Device icons shared by the editor and the viewer: small drawings of
    the real thing (router with antennas, laptop, car, desktop, rack
    switch, controller server), shaded, with a soft shadow. ow: outline
    colour (selection / hover highlight)."""
    k = s
    lw = max(1.0, 1.2 * k)
    cv.create_oval(x - 12 * k, y + 7 * k, x + 12 * k, y + 11 * k,
                   fill=C['shadow'], outline='')                # shadow
    if kind == 'ap':
        col = C['ap']
        for ax, tilt in ((-7, -3), (7, 3)):                     # antennas
            cv.create_line(x + ax * k, y - 3 * k, x + (ax + tilt) * k,
                           y - 16 * k, fill=_shade(col, -0.35),
                           width=max(1.5, 2.4 * k), capstyle='round')
            cv.create_oval(x + (ax + tilt) * k - 1.8 * k, y - 18 * k,
                           x + (ax + tilt) * k + 1.8 * k, y - 14.4 * k,
                           fill=_shade(col, -0.2), outline='')
        body = [x - 12 * k, y - 1 * k, x - 10 * k, y - 4 * k,
                x + 10 * k, y - 4 * k, x + 12 * k, y - 1 * k,
                x + 12 * k, y + 6 * k, x - 12 * k, y + 6 * k]
        cv.create_polygon(body, fill=col, outline=ow, width=lw)
        cv.create_polygon(x - 10 * k, y - 3 * k, x + 10 * k, y - 3 * k,
                          x + 11 * k, y - 1 * k, x - 11 * k, y - 1 * k,
                          fill=_shade(col, 0.35), outline='')   # top light
        cv.create_line(x - 11 * k, y + 5 * k, x + 11 * k, y + 5 * k,
                       fill=_shade(col, -0.35), width=max(1.0, k))
        for i, led in enumerate(('#4ade80', '#4ade80', '#facc15', '#4ade80')):
            lx = x + (-7.5 + i * 4) * k
            cv.create_rectangle(lx, y + 1 * k, lx + 2 * k, y + 3 * k,
                                fill=led, outline='')
        for r in (3.5 * k, 6.5 * k):                            # waves
            cv.create_arc(x - r, y - 23 * k - r, x + r, y - 23 * k + r,
                          start=55, extent=70, style='arc',
                          outline=_shade(col, 0.15),
                          width=max(1.0, 1.4 * k))
    elif kind == 'sta':
        col = C['sta']
        bez = _shade('#2b2f36', 0.0)
        cv.create_polygon(x - 9 * k, y - 12 * k, x + 9 * k, y - 12 * k,
                          x + 10 * k, y + 1 * k, x - 10 * k, y + 1 * k,
                          fill=bez, outline=ow, width=lw)       # lid
        cv.create_polygon(x - 7.5 * k, y - 10.5 * k, x + 7.5 * k,
                          y - 10.5 * k, x + 8.3 * k, y - 0.5 * k,
                          x - 8.3 * k, y - 0.5 * k,
                          fill='#7dd3fc', outline='')           # display
        cv.create_polygon(x - 7.5 * k, y - 10.5 * k, x + 1 * k,
                          y - 10.5 * k, x - 4 * k, y - 0.5 * k,
                          x - 8.3 * k, y - 0.5 * k,
                          fill='#bae6fd', outline='')           # glare
        cv.create_polygon(x - 10 * k, y + 1 * k, x + 10 * k, y + 1 * k,
                          x + 14 * k, y + 7 * k, x - 14 * k, y + 7 * k,
                          fill=col, outline=ow, width=lw)       # deck
        for i, yy in enumerate((2.6, 4.0)):                     # key rows
            cv.create_line(x - (10.5 + i * 1.2) * k, y + yy * k,
                           x + (10.5 + i * 1.2) * k, y + yy * k,
                           fill=_shade(col, -0.3), width=max(1.0, k),
                           dash=(2, 1))
        cv.create_rectangle(x - 3 * k, y + 5 * k, x + 3 * k, y + 6.4 * k,
                            fill=_shade(col, 0.35), outline='')  # trackpad
    elif kind == 'car':
        col = C['car']
        body = [x - 14 * k, y + 3 * k, x - 13 * k, y - 2 * k,
                x - 8 * k, y - 4 * k, x - 4 * k, y - 10 * k,
                x + 6 * k, y - 10 * k, x + 10 * k, y - 4 * k,
                x + 14 * k, y - 2.5 * k, x + 14.5 * k, y + 3 * k]
        cv.create_polygon(body, fill=col, outline=ow, width=lw,
                          smooth=True)
        cv.create_polygon(x - 3 * k, y - 8.5 * k, x + 0.5 * k, y - 8.5 * k,
                          x + 0.5 * k, y - 4.2 * k, x - 6 * k, y - 4.2 * k,
                          fill='#cbd5e1', outline='')           # windows
        cv.create_polygon(x + 2 * k, y - 8.5 * k, x + 5.5 * k, y - 8.5 * k,
                          x + 8.5 * k, y - 4.2 * k, x + 2 * k, y - 4.2 * k,
                          fill='#e2e8f0', outline='')
        cv.create_line(x - 13 * k, y - 0.5 * k, x + 14 * k, y - 0.5 * k,
                       fill=_shade(col, 0.3), width=max(1.0, k))
        cv.create_oval(x + 12 * k, y - 2 * k, x + 14.5 * k, y,
                       fill='#fde68a', outline='')              # headlight
        for wx in (-8, 8):                                      # wheels
            cv.create_oval(x + (wx - 3.8) * k, y + 0.5 * k,
                           x + (wx + 3.8) * k, y + 8 * k,
                           fill='#1f2329', outline=ow, width=1)
            cv.create_oval(x + (wx - 1.6) * k, y + 2.7 * k,
                           x + (wx + 1.6) * k, y + 5.8 * k,
                           fill='#94a3b8', outline='')
    elif kind == 'ctrl':
        col = C['ctrl']
        for i, yy in enumerate((-9, -2)):                      # server stack
            cv.create_rectangle(x - 11 * k, y + yy * k, x + 11 * k,
                                y + (yy + 6) * k, fill=_shade(col, -0.1 * i),
                                outline=ow, width=lw)
            cv.create_line(x - 9 * k, y + (yy + 3) * k, x - 1 * k,
                           y + (yy + 3) * k, fill=_shade(col, 0.4),
                           width=max(1.0, k))
            cv.create_oval(x - 9.5 * k, y + (yy + 1) * k, x - 8 * k,
                           y + (yy + 2.5) * k, fill='#4ade80', outline='')
        _gear(cv, x + 7 * k, y + 5 * k, 6 * k, _shade(col, 0.55))
    elif kind == 'switch':
        col = C['switch']
        cv.create_polygon(x - 14 * k, y - 5 * k, x - 12 * k, y - 7 * k,
                          x + 12 * k, y - 7 * k, x + 14 * k, y - 5 * k,
                          x + 14 * k, y + 6 * k, x - 14 * k, y + 6 * k,
                          fill=col, outline=ow, width=lw)
        cv.create_line(x - 12 * k, y - 6 * k, x + 12 * k, y - 6 * k,
                       fill=_shade(col, 0.4), width=max(1.0, k))
        for i in range(6):                                      # ports
            px = x + (-11.5 + i * 3.9) * k
            cv.create_rectangle(px, y - 2.5 * k, px + 3 * k, y + 1.5 * k,
                                fill='#111418', outline=_shade(col, 0.3))
            cv.create_rectangle(px + 0.4 * k, y + 2.6 * k, px + 1.4 * k,
                                y + 3.6 * k, fill='#4ade80' if i % 3 != 2
                                else '#facc15', outline='')
    else:                                                       # host
        col = C['host']
        cv.create_rectangle(x - 13 * k, y - 11 * k, x + 3 * k, y + 0 * k,
                            fill='#2b2f36', outline=ow, width=lw)  # monitor
        cv.create_rectangle(x - 11.5 * k, y - 9.5 * k, x + 1.5 * k,
                            y - 1.5 * k, fill='#93c5fd', outline='')
        cv.create_polygon(x - 11.5 * k, y - 9.5 * k, x - 4 * k, y - 9.5 * k,
                          x - 8 * k, y - 1.5 * k, x - 11.5 * k, y - 1.5 * k,
                          fill='#bfdbfe', outline='')
        cv.create_polygon(x - 7 * k, y, x - 3 * k, y, x - 2 * k, y + 5 * k,
                          x - 8 * k, y + 5 * k, fill=col, outline='')  # stand
        cv.create_rectangle(x + 5 * k, y - 11 * k, x + 12 * k, y + 6 * k,
                            fill=col, outline=ow, width=lw)     # tower
        cv.create_line(x + 6.5 * k, y - 8 * k, x + 10.5 * k, y - 8 * k,
                       fill=_shade(col, -0.4), width=max(1.0, k))
        cv.create_oval(x + 7.6 * k, y + 1.5 * k, x + 9.4 * k, y + 3.3 * k,
                       fill='#4ade80', outline='')


# ==========================================================================
# Labels: level of detail by zoom + decluttering; off-screen culling
# ==========================================================================
LABEL_MODES = [('auto', 'Labels: auto (by zoom)'), ('all', 'Labels: all'),
               ('names', 'Labels: names only'), ('off', 'Labels: off')]
# level 1: device names  2: + device details, link labels
#         3: + wall labels, control-link labels


def detail_level(mode, px_per_m, visible):
    """How much text to show. auto: by zoom (pixels per metre) and by
    how many devices are on screen."""
    if mode == 'off':
        return 0
    if mode == 'names':
        return 1
    if mode == 'all':
        return 3
    lvl = 3 if px_per_m >= 14 else 2 if px_per_m >= 6 else \
        1 if px_per_m >= 2.5 else 0
    if visible > 60:
        lvl = min(lvl, 1)
    elif visible > 25:
        lvl = min(lvl, 2)
    return lvl


class Declutter(object):
    """Greedy label placement: a label is drawn only where it does not
    cover one already placed. Callers queue labels with a priority (0 =
    selected / hovered: always drawn) and flush most important first."""
    CELL = 48

    def __init__(self):
        self.cells, self.queue = {}, []

    @staticmethod
    def box(x, y, text, size, anchor='center'):
        lines = str(text).split('\n')
        w = max(len(l) for l in lines) * size * 0.62 + 4
        h = len(lines) * size * 1.55 + 2
        x0 = x - w / 2 if anchor == 'center' else x
        return (x0, y - h / 2, x0 + w, y + h / 2)

    def fits(self, b):
        c = self.CELL
        for i in range(int(b[0] // c), int(b[2] // c) + 1):
            for j in range(int(b[1] // c), int(b[3] // c) + 1):
                for o in self.cells.get((i, j), ()):
                    if b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and \
                            o[1] < b[3]:
                        return False
        return True

    def take(self, b):
        c = self.CELL
        for i in range(int(b[0] // c), int(b[2] // c) + 1):
            for j in range(int(b[1] // c), int(b[3] // c) + 1):
                self.cells.setdefault((i, j), []).append(b)

    def add(self, prio, x, y, text, size=8, **kw):
        if text:
            self.queue.append((prio, len(self.queue), x, y, text, size, kw))

    def flush(self, cv, W=None, H=None):
        """Draw the queued labels that fit; returns how many were hidden."""
        hidden = 0
        for prio, _, x, y, text, size, kw in sorted(self.queue,
                                                    key=lambda q: q[:2]):
            b = self.box(x, y, text, size, kw.get('anchor', 'center'))
            if W is not None and (b[2] < 0 or b[0] > W or b[3] < 0 or
                                  b[1] > H):
                continue                                # off screen
            if prio > 0 and not self.fits(b):
                hidden += 1
                continue
            self.take(b)
            font = kw.pop('font', None) or (FONT[0], size)
            chip = kw.pop('chip', True)
            tid = cv.create_text(x, y, text=text, font=font, **kw)
            if chip:                   # readable on floor plans and ranges
                bb = cv.bbox(tid)
                if bb:
                    r = cv.create_rectangle(bb[0] - 3, bb[1], bb[2] + 3,
                                            bb[3], fill=C['surface'],
                                            outline=C['border'])
                    cv.tag_lower(r, tid)
        self.queue = []
        return hidden


def on_screen(xs, ys, W, H, margin=40):
    """True when the box around the points touches the canvas."""
    return not (max(xs) < -margin or min(xs) > W + margin or
                max(ys) < -margin or min(ys) > H + margin)


WALL_MODES = [('solid', 'Walls always visible'),
              ('fade', 'Front walls transparent'),
              ('cutaway', 'Front walls cut down'),
              ('outline', 'Walls as outlines')]


# ==========================================================================
# Shared: navigation (mouse, touchpad, keyboard, on-screen buttons),
# camera auto-save, performance levels, UI size, hints, command palette,
# help window. Used by custom_edit.py and custom_gui.py.
# ==========================================================================

QUALITY = {
    'high': {'circle': 56, 'rings': (-60, -30, 0, 30, 60), 'ring_seg': 40,
             'meridians': 3, 'stipple': True, 'fps': 30, 'dots': 900,
             'waves': 3},
    'balanced': {'circle': 40, 'rings': (-45, 0, 45), 'ring_seg': 28,
                 'meridians': 2, 'stipple': True, 'fps': 20, 'dots': 400,
                 'waves': 2},
    'low': {'circle': 28, 'rings': (0,), 'ring_seg': 20, 'meridians': 0,
            'stipple': False, 'fps': 12, 'dots': 150, 'waves': 1},
}
QUALITY_ORDER = ('high', 'balanced', 'low')
QUALITY_LABELS = [('auto', 'Auto (adapts)'), ('high', 'High'),
                  ('balanced', 'Balanced'), ('low', 'Low (slow PCs)')]
UI_SCALES = ['100%', '115%', '125%', '150%', '175%', '200%']
NAV_MODES = [('mouse', 'Mouse'), ('touchpad', 'Touchpad')]
PITCH_MAX = math.radians(85)


def label_of(pairs, key):
    return dict(pairs).get(key, pairs[0][1])


def key_of(pairs, label):
    for k, l in pairs:
        if l == label:
            return k
    return pairs[0][0]


class Perf(object):
    """Drawing-time meter and quality level. 'auto' lowers the quality
    when frames get slow and raises it again when there is room."""

    def __init__(self, mode='auto'):
        self.avg, self.fps = 0.0, 0.0
        self._frames, self._t = 0, time.time()
        self.set_mode(mode)

    def set_mode(self, mode):
        self.mode = mode if mode in ('auto',) + QUALITY_ORDER else 'auto'
        self.level = 'high' if self.mode == 'auto' else self.mode

    hold = False                       # True while a camera glide runs

    def record(self, dt):
        if self.hold:
            return
        self.avg = dt if not self.avg else self.avg * 0.85 + dt * 0.15
        self._frames += 1
        now = time.time()
        if now - self._t >= 1.0:
            self.fps = self._frames / (now - self._t)
            self._frames, self._t = 0, now
        if self.mode != 'auto':
            self.level = self.mode
            return
        i = QUALITY_ORDER.index(self.level)
        if self.avg > 0.045 and i < 2:
            self.level = QUALITY_ORDER[i + 1]
            self.avg *= 0.6
        elif self.avg < 0.010 and i > 0:
            self.level = QUALITY_ORDER[i - 1]
            self.avg = 0.02

    def q(self, key):
        return QUALITY[self.level][key]

    def text(self):
        return '%.0f ms / frame   %.0f fps   quality: %s%s' % (
            self.avg * 1000, self.fps, self.level,
            ' (auto)' if self.mode == 'auto' else '')


def apply_ui_scale(root, label):
    """Bigger fonts and widgets (accessibility). Call before building the
    window; a change needs a restart."""
    try:
        f = float(str(label).rstrip('%')) / 100.0
    except ValueError:
        return
    if abs(f - 1.0) < 1e-3 or not 0.5 <= f <= 3.0:
        return
    try:
        import tkinter.font as tkfont
        root.tk.call('tk', 'scaling', float(root.tk.call('tk', 'scaling')) * f)
        for name in tkfont.names(root):
            fnt = tkfont.nametofont(name)
            size = int(fnt.cget('size'))
            fnt.configure(size=int(round(size * f)) if size < 0 else size)
    except Exception:
        pass


def write_view(path, cam, by):
    """Store the camera as view.last in a topology file. Only that key
    changes; owner and permissions of the file are kept."""
    try:
        st = os.stat(path)
        with open(path) as fh:
            d = json.load(fh)
        if not isinstance(d, dict):
            return False
        v = d.get('view') if isinstance(d.get('view'), dict) else {}
        v['last'] = dict(cam, by=by, time=time.strftime('%Y-%m-%dT%H:%M:%S'))
        d['view'] = v
        tmp = path + '.view.tmp'
        with open(tmp, 'w') as fh:
            json.dump(d, fh, indent=2)
        try:
            os.chmod(tmp, st.st_mode & 0o7777)
            os.chown(tmp, st.st_uid, st.st_gid)
        except (OSError, AttributeError):
            pass
        os.replace(tmp, path)
        return True
    except Exception:
        return False


class _CamSaver(object):
    """Saves the camera by itself: shortly after it stops moving, and when
    the program closes (flush). win.persist_camera() does the writing."""

    def __init__(self, win, delay=700):
        self.win, self.delay = win, delay
        self.last, self.job, self.ready = None, None, False

    def key(self):
        w = self.win
        return (round(w.yaw, 4), round(w.pitch, 4), round(w.scale, 5),
                round(w.pan[0], 1), round(w.pan[1], 1),
                tuple(round(float(t), 3) for t in w.target))

    def arm(self):
        """From now on camera changes are saved (call once the initial
        camera of a file was applied)."""
        self.last, self.ready = self.key(), True

    def check(self):
        if not self.ready:
            return
        k = self.key()
        if k == self.last:
            return
        self.last = k
        if self.job is not None:
            self.win.root.after_cancel(self.job)
        self.job = self.win.root.after(self.delay, self.save)

    def save(self):
        self.job = None
        try:
            self.win.persist_camera()
        except Exception:
            pass

    def flush(self):
        """Write now if a save is pending (or the camera moved)."""
        if not self.ready:
            return
        pending = self.job is not None or self.key() != self.last
        if self.job is not None:
            try:
                self.win.root.after_cancel(self.job)
            except Exception:
                pass
            self.job = None
        if pending:
            self.last = self.key()
            self.save()


# ------------------------------------------------------------ navigation ----
def cam_pan(win, dx, dy):
    win.user_view = True
    win.pan[0] += dx
    win.pan[1] += dy
    win.redraw()


def cam_zoom(win, k, x=None, y=None):
    win.user_view = True
    w, h = win.size()
    x = w / 2 if x is None else x
    y = h / 2 if y is None else y
    k = max(min(k, 4.0), 0.25)
    if not 1e-4 < win.scale * k < 1e5:
        return
    mx, my = x - w / 2, y - h / 2
    win.pan[0] = mx - (mx - win.pan[0]) * k        # zoom toward the point
    win.pan[1] = my - (my - win.pan[1]) * k
    win.scale *= k
    win.redraw()


def cam_rotate(win, dyaw=0.0, dpitch=0.0):
    win.user_view = True
    win.yaw += dyaw
    win.pitch = min(max(win.pitch + dpitch, 0.0), PITCH_MAX)
    win.redraw()


NAV_ACTIONS = {
    'pan_left': lambda w: cam_pan(w, 60, 0),
    'pan_right': lambda w: cam_pan(w, -60, 0),
    'pan_up': lambda w: cam_pan(w, 0, 60),
    'pan_down': lambda w: cam_pan(w, 0, -60),
    'zoom_in': lambda w: cam_zoom(w, 1.2),
    'zoom_out': lambda w: cam_zoom(w, 1 / 1.2),
    'rot_l': lambda w: cam_rotate(w, -0.12),
    'rot_r': lambda w: cam_rotate(w, 0.12),
    'tilt_up': lambda w: cam_rotate(w, 0, 0.08),
    'tilt_down': lambda w: cam_rotate(w, 0, -0.08),
    'fit': lambda w: w.fit(),
}
NAV_TIPS = {'pan_left': 'Pan left (Left)', 'pan_right': 'Pan right (Right)',
            'pan_up': 'Pan up (Up)', 'pan_down': 'Pan down (Down)',
            'zoom_in': 'Zoom in (+)', 'zoom_out': 'Zoom out (-)',
            'rot_l': 'Rotate left (Shift+Left)',
            'rot_r': 'Rotate right (Shift+Right)',
            'tilt_up': 'Tilt up (Shift+Up)', 'tilt_down': 'Tilt down (Shift+Down)',
            'fit': 'Fit everything (Home)'}


def scroll_event(win, e, dx, dy):
    """Mouse wheel and touchpad scrolling.
    mouse mode:    wheel zoom, horizontal scroll pan
    touchpad mode: two-finger scroll pans
    both:          Ctrl zoom (pinch on many touchpads), Shift rotate,
                   Alt tilt"""
    st = getattr(e, 'state', 0) or 0
    ctrl, shift = st & 0x0004, st & 0x0001
    alt = st & 0x0008 or st & 0x20000
    touch = win.nav_mode.get() == 'touchpad'
    if ctrl:
        v = dy or dx
        if v:
            cam_zoom(win, 1.12 if v > 0 else 1 / 1.12, e.x, e.y)
    elif shift and dy:
        cam_rotate(win, dy * 0.08)
    elif alt and dy:
        cam_rotate(win, 0, dy * 0.05)
    elif touch:
        cam_pan(win, dx * 35, dy * 35)
    elif dy:
        cam_zoom(win, 1.15 if dy > 0 else 1 / 1.15, e.x, e.y)
    elif dx:
        cam_pan(win, dx * 35, 0)
    return 'break'


def _wheel_steps(delta):
    if not delta:
        return 0
    n = delta / 120.0 if abs(delta) >= 30 else delta / 4.0
    return max(min(n, 3.0), -3.0)


def bind_navigation(win, cv):
    """Wheel / touchpad bindings for a canvas (X11, Windows, macOS, Tk 9
    touchpad events)."""
    cv.bind('<MouseWheel>', lambda e: scroll_event(
        win, e, 0, _wheel_steps(e.delta)))
    cv.bind('<Shift-MouseWheel>', lambda e: scroll_event(   # horizontal
        win, _NoShift(e), _wheel_steps(e.delta), 0))
    for seq, dx, dy in (('<Button-4>', 0, 1), ('<Button-5>', 0, -1),
                        ('<Button-6>', 1, 0), ('<Button-7>', -1, 0)):
        try:
            cv.bind(seq, lambda e, a=dx, b=dy: scroll_event(win, e, a, b))
        except Exception:
            pass
    try:                                       # Tk 9: precise touchpad
        cv.bind('<TouchpadScroll>', lambda e: _touchpad(win, e))
    except Exception:
        pass


class _NoShift(object):
    """Event copy without the Shift bit (Shift+wheel = horizontal scroll
    on Windows and macOS)."""

    def __init__(self, e):
        self.x, self.y = e.x, e.y
        self.state = (getattr(e, 'state', 0) or 0) & ~0x0001


def _touchpad(win, e):
    d = int(e.delta)
    dx, dy = (d >> 16) & 0xFFFF, d & 0xFFFF
    dx = dx - 0x10000 if dx & 0x8000 else dx
    dy = dy - 0x10000 if dy & 0x8000 else dy
    st = getattr(e, 'state', 0) or 0
    if st & 0x0004:
        if dy:
            cam_zoom(win, 1.0 + max(min(dy, 30), -30) * 0.01, e.x, e.y)
    elif st & 0x0001:
        cam_rotate(win, dy * 0.01)
    else:
        cam_pan(win, -dx, -dy)
    return 'break'


def nav_key(win, e):
    """Keyboard camera: arrows pan, Shift+arrows rotate / tilt, + / -
    (or Page Up / Down) zoom, Home fit. True when the key was used."""
    k = e.keysym
    shift = (getattr(e, 'state', 0) or 0) & 0x0001
    if k in ('Left', 'Right', 'Up', 'Down'):
        if shift:
            NAV_ACTIONS[{'Left': 'rot_l', 'Right': 'rot_r', 'Up': 'tilt_up',
                         'Down': 'tilt_down'}[k]](win)
        else:
            NAV_ACTIONS[{'Left': 'pan_left', 'Right': 'pan_right',
                         'Up': 'pan_up', 'Down': 'pan_down'}[k]](win)
    elif k in ('plus', 'equal', 'KP_Add', 'Prior'):
        NAV_ACTIONS['zoom_in'](win)
    elif k in ('minus', 'underscore', 'KP_Subtract', 'Next'):
        NAV_ACTIONS['zoom_out'](win)
    elif k in ('Home', 'KP_Home'):
        NAV_ACTIONS['fit'](win)
    else:
        return False
    return True


def typing_in(widget):
    try:
        return widget.winfo_class() in ('Entry', 'TEntry', 'TCombobox', 'Text',
                                        'Spinbox', 'TSpinbox', 'Listbox')
    except Exception:
        return False


class _NavPad(object):
    """On-screen camera buttons (bottom right of the canvas): pan pad,
    zoom, rotate, tilt, fit. Hold a button to repeat. For touchpads,
    touch screens and anyone without a mouse wheel / right button."""
    R = 13

    def __init__(self, win):
        self.win, self.hits, self.hover, self.job = win, [], None, None

    def layout(self, w, h):
        g = 31
        ox, oy = w - 128, h - 118
        zx = ox + 78
        by = oy + 64
        return [('pan_up', ox, oy - g), ('pan_down', ox, oy + g),
                ('pan_left', ox - g, oy), ('pan_right', ox + g, oy),
                ('fit', ox, oy), ('zoom_in', zx, oy - 16),
                ('zoom_out', zx, oy + 16),
                ('rot_l', ox - 47, by), ('rot_r', ox - 16, by),
                ('tilt_up', ox + 16, by), ('tilt_down', ox + 47, by)]

    def draw(self, cv, w, h):
        self.hits = []
        if w < 420 or h < 300:
            return
        R = self.R
        lay = self.layout(w, h)
        xs = [x for _, x, _ in lay]
        ys = [y for _, _, y in lay]
        cv.create_rectangle(min(xs) - R - 8, min(ys) - R - 8, max(xs) + R + 8,
                            max(ys) + R + 8, fill=C['bar'],
                            outline=C['grid_major'])
        for act, x, y in lay:
            hov = act == self.hover
            cv.create_oval(x - R, y - R, x + R, y + R,
                           fill=C['ap_fill'] if hov else C['bg'],
                           outline=C['ap'] if hov else C['grid_major'])
            col = C['ap'] if hov else C['text']
            self.glyph(cv, act, x, y, col)
            self.hits.append((act, x, y))

    @staticmethod
    def glyph(cv, act, x, y, col):
        a = 5
        if act.startswith('pan_'):
            pts = {'pan_up': (x, y - a, x - a, y + 3, x + a, y + 3),
                   'pan_down': (x, y + a, x - a, y - 3, x + a, y - 3),
                   'pan_left': (x - a, y, x + 3, y - a, x + 3, y + a),
                   'pan_right': (x + a, y, x - 3, y - a, x - 3, y + a)}[act]
            cv.create_polygon(*pts, fill=col, outline='')
        elif act == 'fit':
            for sx in (-1, 1):
                for sy in (-1, 1):
                    cv.create_line(x + sx * 5, y + sy * 2, x + sx * 5,
                                   y + sy * 5, x + sx * 2, y + sy * 5,
                                   fill=col, width=2)
        elif act in ('zoom_in', 'zoom_out'):
            cv.create_line(x - 5, y, x + 6, y, fill=col, width=2)
            if act == 'zoom_in':
                cv.create_line(x, y - 5, x, y + 6, fill=col, width=2)
        elif act in ('rot_l', 'rot_r'):
            s = 1 if act == 'rot_r' else -1
            pts = []
            for i in range(9):
                t = math.radians(200 - i * 25) if s > 0 else \
                    math.radians(-20 + i * 25)
                pts += [x + 6 * math.cos(t), y - 6 * math.sin(t) + 1]
            cv.create_line(*pts, fill=col, width=2, arrow='last',
                           arrowshape=(5, 6, 3), smooth=True)
        else:                                            # tilt
            up = act == 'tilt_up'
            cv.create_line(x - 6, y + 4, x + 6, y + 4, fill=col, width=2)
            yy = y - 6 if up else y + 1
            cv.create_line(x, y + 1 if up else y - 6, x, yy, fill=col,
                           width=2, arrow='last', arrowshape=(5, 6, 3))

    def at(self, x, y):
        for act, hx, hy in self.hits:
            if math.hypot(x - hx, y - hy) <= self.R + 2:
                return act
        return None

    def press(self, act):
        self.release()
        NAV_ACTIONS[act](self.win)
        if act != 'fit':
            self.job = self.win.root.after(380, self.repeat, act)

    def repeat(self, act):
        NAV_ACTIONS[act](self.win)
        self.job = self.win.root.after(70, self.repeat, act)

    def release(self):
        if self.job is not None:
            try:
                self.win.root.after_cancel(self.job)
            except Exception:
                pass
            self.job = None


class _LongPress(object):
    """Press and hold (left button / one-finger touchpad press) opens the
    context menu, like a right click."""

    def __init__(self, win, delay=800):
        self.win, self.delay, self.job, self.start = win, delay, None, None

    def begin(self, e):
        self.cancel()
        if self.win.nav_mode.get() != 'touchpad':
            return                  # mouse users have the right button
        self.start = (e.x, e.y, getattr(e, 'x_root', e.x),
                      getattr(e, 'y_root', e.y))
        self.job = self.win.root.after(self.delay, self.fire)

    def moved(self, e):
        if self.job is not None and self.start and math.hypot(
                e.x - self.start[0], e.y - self.start[1]) > 6:
            self.cancel()

    def cancel(self):
        if self.job is not None:
            try:
                self.win.root.after_cancel(self.job)
            except Exception:
                pass
        self.job = None

    def fire(self):
        self.job = None
        x, y, xr, yr = self.start
        self.win.drag = None
        self.win.context_menu(x, y, xr, yr)


class _Hint(object):
    """Hover help for a widget (shows after a short delay)."""

    def __init__(self, widget, text, delay=550):
        self.w, self.text, self.delay = widget, text, delay
        self.tip, self.job = None, None
        widget.bind('<Enter>', self.enter, add='+')
        widget.bind('<Leave>', self.leave, add='+')
        widget.bind('<ButtonPress>', self.leave, add='+')

    def enter(self, e=None):
        self.leave()
        self.job = self.w.after(self.delay, self.show)

    def leave(self, e=None):
        if self.job is not None:
            try:
                self.w.after_cancel(self.job)
            except Exception:
                pass
            self.job = None
        if self.tip is not None:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None

    def show(self):
        self.job = None
        try:
            import tkinter
            top = self.tip = tkinter.Toplevel(self.w)
            top.wm_overrideredirect(True)
            tkinter.Label(top, text=self.text, bg=C['tip_bg'], fg=C['tip_fg'],
                          padx=10, pady=6, justify='left', wraplength=340,
                          font=FONT).pack()
            x = self.w.winfo_rootx() + 4
            y = self.w.winfo_rooty() + self.w.winfo_height() + 4
            top.wm_geometry('+%d+%d' % (x, y))
            fade_in(top, 120)
        except Exception:
            self.tip = None


class _Palette(object):
    """Command palette (Ctrl+K): type a few letters, Enter runs the action.
    Every ribbon button and option is in it, so the whole program can be
    used from the keyboard."""

    def __init__(self, root, actions, title='Command palette', intents=None):
        """intents(text) -> [(label, fn)]: what the typed words ask for
        ("add 3 stations", "connect sta1 to ap2"), listed first."""
        import tkinter as tk
        self.actions, self.intents = actions, intents
        top = self.top = tk.Toplevel(root)
        top.title(title)
        top.configure(bg=C['surface'], highlightthickness=1,
                      highlightbackground=C['border'])
        top.transient(root)
        w = 600
        x = root.winfo_rootx() + max((root.winfo_width() - w) // 2, 0)
        y = root.winfo_rooty() + 60
        top.geometry('%dx400+%d+%d' % (w, x, y))
        self.v = tk.StringVar()
        ent = self.ent = tk.Entry(top, textvariable=self.v, relief='flat',
                                  bg=C['surface2'], fg=C['text'],
                                  insertbackground=C['text'],
                                  highlightthickness=1,
                                  highlightbackground=C['border'],
                                  highlightcolor=C['focus'],
                                  font=(FONT[0], 12))
        ent.pack(fill='x', padx=10, pady=(10, 4), ipady=5)
        self.hint = tk.Label(top, text='Search a command, or just say what '
                             'you want: "add 3 stations", "connect sta1 to '
                             'ap2", "dark mode"', bg=C['surface'],
                             fg=C['muted'], font=FONT_SMALL, anchor='w')
        self.hint.pack(fill='x', padx=12)
        self.lb = tk.Listbox(top, relief='flat', bg=C['surface'],
                             fg=C['text'], selectbackground=C['accent'],
                             selectforeground='#ffffff', highlightthickness=0,
                             activestyle='none', bd=0, font=(FONT[0], 10))
        self.lb.pack(fill='both', expand=True, padx=10, pady=(4, 0))
        tk.Label(top, text='Type to search    Up / Down: choose    Enter: run'
                 '    Esc: close', bg=C['surface'], fg=C['muted'],
                 font=FONT_SMALL).pack(pady=4)
        fade_in(top, 140)
        self.v.trace_add('write', lambda *a: self.fill())
        for w_ in (ent, self.lb):
            w_.bind('<Return>', self.run)
            w_.bind('<KP_Enter>', self.run)
            w_.bind('<Escape>', lambda e: top.destroy())
        ent.bind('<Down>', lambda e: self.move(1))
        ent.bind('<Up>', lambda e: self.move(-1))
        self.lb.bind('<Double-Button-1>', self.run)
        self.fill()
        ent.focus_set()

    def fill(self):
        words = self.v.get().lower().split()
        res = []
        for label, fn in self.actions:
            low = label.lower()
            if all(wd in low for wd in words):
                name = low.split(': ', 1)[-1]
                res.append((0 if words and name.startswith(words[0]) else 1,
                            label, fn))
        res.sort(key=lambda r: (r[0], r[1].lower()))
        smart = []
        if self.intents and words:
            try:
                smart = list(self.intents(self.v.get()))
            except Exception:
                smart = []
        self.shown = [('Do: ' + l, f) for l, f in smart] + \
            [(l, f) for _, l, f in res]
        self.lb.delete(0, 'end')
        for i, (l, _) in enumerate(self.shown):
            self.lb.insert('end', '  ' + l)
            if i < len(smart):
                self.lb.itemconfig(i, fg=C['accent'])
        if self.shown:
            self.lb.selection_set(0)

    def move(self, d):
        if not self.shown:
            return 'break'
        cur = self.lb.curselection()
        i = (cur[0] if cur else 0) + d
        i = max(0, min(len(self.shown) - 1, i))
        self.lb.selection_clear(0, 'end')
        self.lb.selection_set(i)
        self.lb.see(i)
        return 'break'

    def run(self, e=None):
        cur = self.lb.curselection()
        if not self.shown:
            return
        fn = self.shown[cur[0] if cur else 0][1]
        root = self.top.master
        self.top.destroy()
        root.after(20, fn)


def show_help(root, title, sections):
    """Readable controls / shortcuts window. sections: [(heading,
    [(keys, what)])]."""
    import tkinter as tk
    top = tk.Toplevel(root)
    top.title(title)
    top.configure(bg=C['bar'])
    top.transient(root)
    top.geometry('720x560')
    txt = tk.Text(top, bg=C['bg'], fg=C['text'], relief='flat', wrap='word',
                  padx=18, pady=12, highlightthickness=0,
                  font=('TkDefaultFont', 10), spacing1=2, spacing3=2)
    sb = tk.Scrollbar(top, command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    bar = tk.Frame(top, bg=C['bar'])
    bar.pack(side='bottom', fill='x')
    tk.Button(bar, text='Close', relief='flat', bg=C['ap'], fg='white',
              activebackground=C['ap_ring'], command=top.destroy, padx=14
              ).pack(side='right', padx=10, pady=8)
    sb.pack(side='right', fill='y')
    txt.pack(fill='both', expand=True)
    txt.tag_configure('h', font=('TkDefaultFont', 12, 'bold'),
                      foreground=C['ap'], spacing1=12, spacing3=4)
    txt.tag_configure('k', font=('TkFixedFont', 10, 'bold'), lmargin1=8)
    txt.tag_configure('d', lmargin1=8, lmargin2=230)
    for head, rows in sections:
        txt.insert('end', head + '\n', 'h')
        for keys, what in rows:
            txt.insert('end', '%-30s' % keys, 'k')
            txt.insert('end', what + '\n', 'd')
    txt.config(state='disabled')
    top.bind('<Escape>', lambda e: top.destroy())
    return top


NAV_HELP = [
    ('Mouse', [
        ('drag empty space', 'rotate the view'),
        ('right-drag / middle-drag', 'pan'),
        ('Shift + drag empty space', 'pan (no right button needed)'),
        ('wheel', 'zoom toward the pointer'),
        ('right-click', 'context menu (device or empty space)'),
        ('double-click empty space', 'fit everything')]),
    ('Touchpad  (Settings tab > Navigation: Touchpad)', [
        ('two-finger scroll', 'pan (both directions)'),
        ('Ctrl + scroll / pinch', 'zoom'),
        ('Shift + scroll', 'rotate'),
        ('Alt + scroll', 'tilt'),
        ('one-finger drag', 'rotate'),
        ('two-finger tap', 'context menu'),
        ('hold (touchpad mode)', 'context menu too')]),
    ('Keyboard (camera)', [
        ('arrow keys', 'pan'),
        ('Shift + arrows', 'rotate (left / right), tilt (up / down)'),
        ('+ / -   Page Up / Down', 'zoom'),
        ('Home', 'fit everything'),
        ('T / 3 / F', 'top view / 3D view / fit'),
        ('Menu key / Shift+F10', 'context menu of the selection'),
        ('Ctrl+K', 'command palette: search and run any action'),
        ('F1', 'this help')]),
    ('On-screen buttons (bottom right)', [
        ('arrows / square', 'pan / fit'),
        ('+ / -', 'zoom'),
        ('curved arrows', 'rotate'),
        ('up / down on a line', 'tilt'),
        ('hold a button', 'repeat')]),
]
