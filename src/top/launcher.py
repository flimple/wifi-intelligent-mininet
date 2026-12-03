#!/usr/bin/env python3
"""
launcher.py  -  one window, two buttons: Simulate or Open editor.

    sudo python3 launcher.py

Set the two paths below once. Relative paths are taken from the folder of
this file. Both programs are started with no arguments, exactly like
"sudo python3 <file>.py".

Simulate
  - Hidden terminal (default, Options menu): the simulation runs in the
    background. Its output goes to data/logs/simulation.log, and
    Options > Simulation output shows it live and can send commands to the
    Mininet CLI. Close the viewer window (or type exit in its CLI terminal)
    and the simulation stops by itself.
  - Hidden terminal off: it runs in a terminal window that closes when the
    simulation ends. As root, xterm/konsole are used (they need no desktop
    D-Bus); gnome-terminal/ptyxis are started as your own user instead
    (sudo then asks for the password in that window).
Open editor
  - opens directly (the editor does not need root).
Options (dark mode, hidden terminal, NetworkManager pause, clean-up before
each run) are kept in profile/launcher.ini. Options > System check (F1)
tells you whether this computer is ready and fixes the usual problems.
Keys: S = simulate, E = editor, F1 = system check, Esc = close.

This file was recreated on 2026-11-28 from the compiled mininet-launcher
(its source was never committed); behaviour, texts and options follow the
compiled program.
"""
import os
import sys

# ---------------------------------------------------------------- paths ----
SIMULATION_SCRIPT = 'main.py'
EDITOR_SCRIPT = 'libs/miniedit'            # compiled editor, used when ...
EDITOR_SOURCE = 'libs/custom_edit.py'      # ... its source is missing

COMPILED = '__compiled__' in globals() or getattr(sys, 'frozen', False)
HERE = os.path.dirname(os.path.realpath(sys.argv[0] if COMPILED else __file__))
PROFILE = os.path.join(HERE, 'profile')
INI = os.path.join(PROFILE, 'launcher.ini')
LOGS = os.path.join(HERE, 'data', 'logs')      # local, never committed
LOG = os.path.join(LOGS, 'simulation.log')
# written by the simulation (custom_gui.startup_progress / main.py)
STARTUP_FILE = '/tmp/wifi-intelligent-mininet/startup.json'
SIM_PROGRAM = os.path.join(HERE, 'main.py')


def other_simulation_running(exclude=()):
    """True while a simulation of this project runs: a process whose command
    line runs main.py (started from here, another launcher or a terminal).
    exclude: process ids to skip."""
    me = os.getpid()
    try:
        pids = [int(p) for p in os.listdir('/proc') if p.isdigit()]
    except OSError:
        return False
    for pid in pids:
        if pid == me or pid in exclude:
            continue
        try:
            with open('/proc/%d/cmdline' % pid, 'rb') as fh:
                argv = fh.read().split(b'\0')
        except OSError:
            continue
        # the program itself, not sudo / a terminal that started it
        if len(argv) > 1 and b'python' in os.path.basename(argv[0]) and \
                any(os.path.realpath(a.decode(errors='replace')) == SIM_PROGRAM
                    for a in argv[1:3]):
            return True
    return False


def read_startup():
    import json
    try:
        with open(STARTUP_FILE) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None

# ------------------------------------------------- Ubuntu and Arch ----
def distro():
    """'arch' on Arch and its derivatives (CachyOS, Manjaro, EndeavourOS),
    else 'debian' (Ubuntu, Debian, Mint...)."""
    ids = ''
    try:
        with open('/etc/os-release') as fh:
            for line in fh:
                k, _, v = line.strip().partition('=')
                if k in ('ID', 'ID_LIKE'):
                    ids += ' ' + v.strip('"').lower()
    except OSError:
        pass
    return 'arch' if 'arch' in ids.split() else 'debian'


# what to install, per family: (apt packages, pacman packages)
PACKAGES = {
    'xterm': ('xterm', 'xterm'),
    'pillow': ('python3-pil python3-pil.imagetk', 'python-pillow tk'),
    'tk': ('python3-tk', 'tk'),
    'ovs': ('openvswitch-switch', 'openvswitch'),
    'hostapd': ('hostapd', 'hostapd'),
    'iw': ('iw', 'iw'),
    'iperf3': ('iperf3', 'iperf3'),
    'controller': ('openvswitch-testcontroller', 'openvswitch'),
    'busybox': ('busybox-static', 'busybox'),
    'freeradius': ('freeradius', 'freeradius'),
}
OVS_SERVICE = {'debian': 'openvswitch-switch', 'arch': 'ovs-vswitchd'}


def install_hint(key):
    apt, pacman = PACKAGES[key]
    if distro() == 'arch':
        return 'sudo pacman -S --needed %s' % pacman
    return 'sudo apt install %s' % apt


PREFERRED_TERMINAL = ('xterm', 'uxterm', 'konsole', 'xfce4-terminal', 'ptyxis',
                      'gnome-terminal', 'x-terminal-emulator', 'kgx',
                      'mate-terminal', 'lxterminal', 'tilix', 'terminator')
ROOT_SAFE = ('xterm', 'uxterm', 'konsole')   # work as root without D-Bus

NM_CONF = '/etc/NetworkManager/conf.d/99-mininet-wifi.conf'
NM_TEXT = ('[keyfile]\nunmanaged-devices=driver:mac80211_hwsim;'
           'interface-name:*-eth*;interface-name:hwsim*\n')

sys.path.insert(0, os.path.join(HERE, 'libs'))
try:                                     # one palette for every app
    import custom_gui as ui_kit
except ImportError:                      # libs/ missing: plain Tk look
    ui_kit = None


def _palette(name):
    if ui_kit is None:
        T = {'bg': '#f3f4f6', 'bar': '#ffffff', 'surface': '#ffffff',
             'accent_soft': '#dbe6fd', 'text': '#1a1d23', 'muted': '#5c6370',
             'accent': '#2563eb', 'sta': '#e8710a', 'rf': '#16a34a',
             'border': '#d3d7de', 'warn': '#c2261e', 'btn': '#eef0f3'}
    else:
        T = ui_kit.THEMES[name]
    return {'bg': T['bg'], 'bar': T['bar'], 'tile': T['surface'],
            'hover': T['accent_soft'], 'text': T['text'],
            'muted': T['muted'], 'ap': T['accent'], 'sta': T['sta'],
            'rf': T['rf'], 'line': T['border'], 'warn': T['warn'],
            'btn': T['btn'], 'term': '#0f1114', 'term_fg': '#d7dbe1'}


LIGHT, DARK = _palette('light'), _palette('dark')


def python_exe():
    """The Python that runs main.py (a compiled launcher has no Python of
    its own to offer)."""
    if COMPILED:
        import shutil
        return shutil.which('python3') or '/usr/bin/python3'
    return sys.executable


def match_owner(path):
    """Files written as root go back to the user who ran sudo."""
    try:
        sys.path.insert(0, os.path.join(HERE, 'libs'))
        from custom_gui import match_owner as mo
        mo(path, like=HERE)              # the owner of the project folder
    except Exception:
        pass


def clean_command():
    """Mininet's own clean-up (mn -c) only removes switches, links and
    namespaces; Mininet-WiFi's also stops hostapd / wmediumd and unloads
    the simulated radios."""
    return ('mn -c ; "%s" -c "from mn_wifi.clean import Cleanup; '
            'Cleanup.cleanup_wifi()"' % python_exe())


def is_root():
    return hasattr(os, 'geteuid') and os.geteuid() == 0


# --------------------------------------------------------------- settings ----
class Settings(object):
    """profile/launcher.ini. The theme follows the editor until you pick
    one here."""

    def __init__(self):
        import configparser
        self.cp = configparser.ConfigParser(interpolation=None)
        self.cp.read(INI)
        if not self.cp.has_section('launcher'):
            self.cp.add_section('launcher')

    def theme(self):
        t = self.cp.get('launcher', 'theme', fallback='')
        if t in ('light', 'dark'):
            return t
        import configparser
        for path in (os.path.join(PROFILE, 'editor.ini'),
                     os.path.join(HERE, 'libs', 'profile', 'editor.ini')):
            cp = configparser.ConfigParser(interpolation=None)
            try:
                cp.read(path)
                t = cp.get('ui', 'theme', fallback='')
            except Exception:
                t = ''
            if t in ('light', 'dark'):
                return t
        return 'light'

    def hide_terminal(self):
        return self.flag('hide_terminal', True)

    def flag(self, key, default=False):
        try:
            return self.cp.getboolean('launcher', key, fallback=default)
        except ValueError:
            return default

    def topology(self):
        """The topology main.py runs ([run] topology, read by main.py)."""
        return self.cp.get('run', 'topology', fallback='')

    def set_topology(self, path):
        self.set('topology', path, section='run')

    def set(self, key, value, section='launcher'):
        if not self.cp.has_section(section):
            self.cp.add_section(section)
        self.cp.set(section, key, str(value))
        try:
            os.makedirs(PROFILE, exist_ok=True)
            with open(INI, 'w') as fh:
                self.cp.write(fh)
            match_owner(INI)
        except OSError:
            pass


# ------------------------------------------------------- how to start it ----
def command(path, sudo=False):
    """python <file>, prefixed with sudo when asked."""
    if path.endswith('.py'):
        cmd = [python_exe(), path]
    else:
        cmd = [path]
    if sudo and not is_root():
        cmd = ['sudo', '-E'] + cmd
    return cmd


def terminal_argv(name, exe, cmd, title):
    """Argument list that opens terminal <name> running cmd. The window
    closes when cmd ends."""
    import shlex
    line = shlex.join(cmd)
    if name in ('xterm', 'uxterm'):
        return [exe, '-T', title, '-fa', 'Monospace', '-fs', '11',
                '-geometry', '120x34', '-e'] + cmd
    if name == 'xfce4-terminal':
        return [exe, '--disable-server', '-T', title, '-x'] + cmd
    if name in ('gnome-terminal', 'mate-terminal'):
        return [exe, '--title', title, '--'] + cmd
    if name in ('ptyxis', 'kgx'):
        return [exe, '--'] + cmd
    if name in ('konsole', 'x-terminal-emulator'):
        return [exe, '-e'] + cmd
    if name in ('tilix', 'lxterminal'):
        return [exe, '-t', title, '-e', line]
    if name == 'terminator':
        return [exe, '-T', title, '-x'] + cmd
    return [exe, '-e', line]


def find_terminal(names=PREFERRED_TERMINAL):
    import shutil
    return next(((n, shutil.which(n)) for n in names if shutil.which(n)),
                (None, None))


def user_session():
    """(user, env) of the desktop user who ran sudo, or None.
    Under sudo, root has no D-Bus session, so gnome-terminal / ptyxis fail
    with "Failed to connect to user scope bus". Starting them as the real
    user with that user's session variables fixes it."""
    user, uid = os.environ.get('SUDO_USER'), os.environ.get('SUDO_UID')
    if not user or not uid or user == 'root':
        return None
    run = '/run/user/%s' % uid
    env = {'XDG_RUNTIME_DIR': run,
           'DBUS_SESSION_BUS_ADDRESS': 'unix:path=%s/bus' % run}
    for key in ('DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY'):
        if os.environ.get(key):
            env[key] = os.environ[key]
    if 'DISPLAY' not in env and 'WAYLAND_DISPLAY' not in env:
        env['WAYLAND_DISPLAY'] = 'wayland-0'
    try:
        import pwd
        env['HOME'] = pwd.getpwnam(user).pw_dir
    except (ImportError, KeyError):
        pass
    return user, env


def plan(path, title, need_root, hidden):
    """Decide how to start <path>. Returns (argv, how) or (None, why).
    how: 'direct' | 'hidden' | 'root-term' | 'user-term' | 'term' | 'here'"""
    if not need_root:
        return command(path), 'direct'
    if is_root():
        if hidden:
            return command(path), 'hidden'
        name, exe = find_terminal(ROOT_SAFE)
        if exe:
            return terminal_argv(name, exe, command(path), title), 'root-term'
        session = user_session()
        name, exe = find_terminal()
        if exe and session:
            user, env = session
            inner = ['sudo', '-E', python_exe(), path] if path.endswith('.py') \
                else ['sudo', '-E', path]
            pre = ['sudo', '-u', user, 'env'] + \
                ['%s=%s' % kv for kv in sorted(env.items())]
            return pre + terminal_argv(name, exe, inner, title), 'user-term'
        return command(path), 'here'
    name, exe = find_terminal()
    if exe:
        return terminal_argv(name, exe, command(path, sudo=True), title), 'term'
    if sys.stdin is not None and sys.stdin.isatty():
        return command(path, sudo=True), 'here'
    return None, 'No terminal program found (%s).' % install_hint('xterm')


def last_lines(path, n=3):
    try:
        with open(path, errors='replace') as fh:
            lines = [l.strip() for l in fh.read().splitlines() if l.strip()]
    except OSError:
        lines = []
    return ' | '.join(lines[-n:]) or '(no output)'


def sh(cmd, timeout=20):
    """(exit code, output) of a shell command."""
    import subprocess
    try:
        r = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                           timeout=timeout)
        return r.returncode, r.stdout.decode('utf-8', 'replace').strip()
    except Exception as e:
        return 1, str(e)


def system_checks(run=sh, sim_running=False):
    """[(level, what, fix)] - level: ok / warn / bad / info."""
    import shutil
    res = []

    def add(level, what, fix=''):
        res.append((level, what, fix))
    if is_root():
        add('ok', 'Running as root (sudo)')
    else:
        add('warn', 'Not running as root',
            'start it with: sudo python3 launcher.py (the simulation needs root)')
    py = python_exe()
    code, _ = run('"%s" -c "import mn_wifi"' % py)
    if code == 0:
        add('ok', 'Mininet-WiFi is installed for %s' % py)
    else:
        add('bad', 'Mininet-WiFi cannot be imported by %s' % py,
            'run ./install_deps.sh at the repository root, or set the right '
            'python in the launcher')
    code, _ = run('"%s" -c "import PIL.ImageTk"' % py)
    if code == 0:
        add('ok', 'Pillow is installed (pictures)')
    else:
        add('info', 'Pillow is missing: pictures are not shown',
            install_hint('pillow'))
    for prog, level, what, fix in (
            ('ovs-vsctl', 'bad', 'Open vSwitch (access points, switches)',
             install_hint('ovs')),
            ('hostapd', 'bad', 'hostapd (access points)',
             install_hint('hostapd')),
            ('iw', 'bad', 'iw (Wi-Fi configuration)', install_hint('iw')),
            ('hwsim_mgmt', 'bad', 'hwsim_mgmt (creates the simulated radios)',
             'run ./install_deps.sh at the repository root'),
            ('busybox', 'warn', 'busybox (DHCP clients on stations)',
             install_hint('busybox')),
            ('xterm', 'warn', 'xterm (device terminals, terminal windows)',
             install_hint('xterm')),
            ('iperf3', 'info', 'iperf3 (traffic tests)',
             install_hint('iperf3'))):
        if shutil.which(prog):
            add('ok', '%s found' % what)
        else:
            add(level, '%s not found' % what, fix)
    if shutil.which('controller') or shutil.which('ovs-testcontroller'):
        add('ok', 'An OpenFlow controller program is installed')
    else:
        add('info', 'No reference controller program (controller / '
            'ovs-testcontroller)', 'use standalone APs (editor: Network > '
            'Auto-configure) or %s%s' % (install_hint('controller'), (
                ', then sudo ln -s /usr/bin/ovs-testcontroller '
                '/usr/bin/controller') if distro() == 'arch' else ''))
    ovs = OVS_SERVICE[distro()]
    code, out = run('systemctl is-active %s 2>/dev/null' % ovs)
    if out == 'active':
        add('ok', 'Open vSwitch service is running')
    elif shutil.which('systemctl'):
        add('bad', 'Open vSwitch service is not running (%s)'
            % (out or 'unknown'), 'sudo systemctl enable --now %s' % ovs)
    code, out = run('systemctl is-active openvswitch-testcontroller '
                    '2>/dev/null')
    if out == 'active':
        add('warn', 'openvswitch-testcontroller service holds port 6653',
            'sudo systemctl disable --now openvswitch-testcontroller')
    code, _ = run('modinfo mac80211_hwsim')
    if code == 0:
        add('ok', 'Simulated radios available (mac80211_hwsim)')
    else:
        add('bad', 'Kernel module mac80211_hwsim not found',
            'reboot after a kernel update (Arch: the running kernel no '
            'longer matches /usr/lib/modules)' if distro() == 'arch' else
            'sudo apt install linux-modules-extra-$(uname -r)')
    code, out = run('rfkill list 2>/dev/null | grep -c "Soft blocked: yes"')
    if out.isdigit() and int(out):
        add('warn', '%s radio(s) blocked by rfkill' % out,
            'sudo rfkill unblock wifi  (and turn Wi-Fi on in the desktop)')
    else:
        add('ok', 'No radio blocked (rfkill)')
    code, out = run('systemctl is-active NetworkManager 2>/dev/null')
    if out == 'active':
        code, found = run('grep -rl mac80211_hwsim /etc/NetworkManager '
                          '2>/dev/null')
        if os.path.exists(NM_CONF) or found:
            add('ok', 'NetworkManager ignores simulated radios')
        else:
            add('warn', 'NetworkManager (and its wpa_supplicant) may take the '
                'simulated radios: stations then never connect',
                'button "Fix NetworkManager" below, or Options > Stop '
                'NetworkManager during simulations')
    else:
        add('ok', 'NetworkManager is not running')
    if not sim_running:
        code, out = run("ip -o link show 2>/dev/null | grep -cE "
                        "'(ap|sta|car|s|h)[0-9]+-(wlan|eth|mp)[0-9]'")
        if out.isdigit() and int(out):
            add('warn', '%s leftover interface(s) of an old simulation' % out,
                'button "Clean up (mn -c)" below')
    return res


# ----------------------------------------------------------------- window ----
class Launcher(object):

    def __init__(self):
        import tkinter as tk
        self.tk = tk
        self.settings = Settings()
        self.sim = None              # hidden simulation (Popen)
        self.older_sims = []         # earlier ones (several allowed)
        self.progress = None         # (start time, fraction, text) while starting
        self.child = None            # program started in a terminal
        self.out_win = None
        self.closing = False
        self.nm_paused = False
        self.busy = False
        self.sim_name = ''
        root = self.root = tk.Tk(className=getattr(
            ui_kit, 'APP_CLASS', 'Mininet-wifi'))
        root.title('Mininet-WiFi')
        if ui_kit is not None:
            ui_kit.set_app_icon(root)
        root.resizable(False, False)
        self.titlebar = None
        if ui_kit is not None:
            ui_kit.Motion.load()
        self.v_dark = tk.BooleanVar(value=self.settings.theme() == 'dark')
        self.v_hide = tk.BooleanVar(value=self.settings.hide_terminal())
        self.v_pause_nm = tk.BooleanVar(value=self.settings.flag('pause_nm'))
        self.v_clean = tk.BooleanVar(value=self.settings.flag('clean_first'))
        self.v_multi = tk.BooleanVar(
            value=self.settings.flag('allow_multiple'))
        root.protocol('WM_DELETE_WINDOW', self.quit)
        root.bind('<Escape>', lambda e: self.quit())
        root.bind('<Key-s>', lambda e: self.simulate())
        root.bind('<Key-e>', lambda e: self.editor())
        root.bind('<F1>', lambda e: self.system_check())
        self.build()

    @property
    def C(self):
        return DARK if self.v_dark.get() else LIGHT

    def build(self):
        tk, C = self.tk, self.C
        status = getattr(self, 'status', None)
        text = status.cget('text') if status is not None else ''
        for w in self.root.winfo_children():
            if not isinstance(w, tk.Toplevel):
                w.destroy()
        self.root.configure(bg=C['bg'])
        if ui_kit is not None:                 # same chrome as the apps
            try:
                from custom_gui import C as UC
            except ImportError:
                UC = None
            if UC is not None:
                UC.clear()
                UC.update(ui_kit.THEMES['dark' if self.v_dark.get()
                                        else 'light'])
            self.titlebar = ui_kit.TitleBar(tk, self.root, 'Mininet-WiFi',
                                            self.quit, resizable=False)
            if not self.titlebar.active:
                self.titlebar = None
        head = tk.Frame(self.root, bg=C['bar'], padx=20, pady=12)
        head.pack(fill='x')
        left = tk.Frame(head, bg=C['bar'])
        left.pack(side='left')
        tk.Label(left, text='Mininet-WiFi', bg=C['bar'], fg=C['text'],
                 font=('TkDefaultFont', 15, 'bold')).pack(anchor='w')
        tk.Label(left, text='simulate a network, or design one in the editor',
                 bg=C['bar'], fg=C['muted']).pack(anchor='w')
        tk.Label(left, text='version %s' % getattr(ui_kit, 'APP_VERSION', '?'),
                 bg=C['bar'], fg=C['muted'], font=('TkDefaultFont', 7)
                 ).pack(anchor='w')
        mb = tk.Menubutton(head, text='Options', bg=C['btn'], fg=C['text'],
                           activebackground=C['hover'],
                           activeforeground=C['text'], relief='flat',
                           padx=10, pady=4, cursor='hand2')
        mb.pack(side='right', anchor='n')
        m = tk.Menu(mb, tearoff=0, bg=C['tile'], fg=C['text'],
                    activebackground=C['ap'], activeforeground='white',
                    selectcolor=C['ap'], relief='flat')
        m.add_checkbutton(label='Dark mode', variable=self.v_dark,
                          command=self.toggle_dark)
        m.add_checkbutton(label='Hide the simulation terminal',
                          variable=self.v_hide, command=self.toggle_hide)
        m.add_checkbutton(label='Stop NetworkManager during simulations',
                          variable=self.v_pause_nm,
                          command=lambda: self.settings.set(
                              'pause_nm', self.v_pause_nm.get()))
        m.add_checkbutton(label='Clean up before each simulation (mn -c)',
                          variable=self.v_clean,
                          command=lambda: self.settings.set(
                              'clean_first', self.v_clean.get()))
        m.add_checkbutton(label='Allow several simulations at once '
                                '(device names must differ)',
                          variable=self.v_multi,
                          command=lambda: self.settings.set(
                              'allow_multiple', self.v_multi.get()))
        m.add_separator()
        m.add_command(label='Simulation output...', command=self.show_output)
        m.add_command(label='Stop the simulation', command=self.stop_sim)
        m.add_command(label='System check...  (F1)',
                      command=self.system_check)
        m.add_command(label='Clean up now (mn -c)', command=self.clean_now)
        m.add_command(label='Start NetworkManager again',
                      command=lambda: self.restore_nm(force=True))
        mb.config(menu=m)
        body = tk.Frame(self.root, bg=C['bg'], padx=16, pady=16)
        body.pack(fill='both')
        self.tile(body, 'Simulate', self.sim_path(), self.draw_simulate,
                  self.simulate, 'S', art='simulate').pack(side='left',
                                                           padx=10)
        self.tile(body, 'Open editor', self.editor_path(), self.draw_editor,
                  self.editor, 'E', art='editor').pack(side='left',
                                                       padx=10)
        run = tk.Frame(self.root, bg=C['bg'], padx=26)
        run.pack(fill='x', pady=(0, 12))
        tk.Label(run, text='TOPOLOGY', bg=C['bg'], fg=C['muted'],
                 font=('TkDefaultFont', 7, 'bold')).pack(anchor='w')
        row = tk.Frame(run, bg=C['bg'])
        row.pack(fill='x')
        self.topo_label = tk.Label(row, text=self.topology_text(), anchor='w',
                                   bg=C['bg'], fg=C['text'])
        self.topo_label.pack(side='left')
        b = tk.Label(row, text='Change...', bg=C['btn'], fg=C['text'],
                     padx=10, pady=2, cursor='hand2')
        b.pack(side='right')
        b.bind('<Button-1>', lambda e: self.choose_topology())
        self.status = tk.Label(self.root, text=text, anchor='w',
                               justify='left', padx=20, pady=8, wraplength=520,
                               bg=C['bar'], fg=C['text'])
        self.status.pack(fill='x')
        self.bar = tk.Canvas(self.root, height=6, bg=C['bar'],
                             highlightthickness=0)
        if self.progress is not None:
            self.bar.pack(fill='x')
            self.draw_progress()
        self.fit_window(center=status is None)

    def fit_window(self, center=False):
        """Size the window to its content. Removing the system title bar
        maps the window while still empty, and a window that cannot be
        resized then keeps that size (8x36 under KWin / XWayland)."""
        root = self.root
        root.update_idletasks()
        w, h = root.winfo_reqwidth(), root.winfo_reqheight()
        if center:
            x = max(0, (root.winfo_screenwidth() - w) // 2)
            y = max(0, (root.winfo_screenheight() - h) // 2)
            root.geometry('%dx%d+%d+%d' % (w, h, x, y))
        else:
            root.geometry('%dx%d' % (w, h))

    # ------------------------------------------------------- topology ----
    def topologies(self):
        """[(label, path)]: yours in data/, then the examples."""
        import glob
        out = []
        for folder, tag in ((os.path.join(HERE, 'data'), 'yours'),
                            (os.path.join(HERE, 'data', 'topologies'),
                             'yours'),
                            (os.path.join(HERE, 'resources'), 'example')):
            for p in sorted(glob.glob(os.path.join(folder, '*.json'))):
                out.append(('%s  (%s)' % (os.path.relpath(p, HERE), tag), p))
        return out

    def topology_text(self):
        p = self.settings.topology()
        if p and os.path.isfile(p):
            return os.path.relpath(p, HERE)
        for cand in (os.path.join(HERE, 'data', 'topology.json'),
                     os.path.join(HERE, 'resources', 'topology.json')):
            if os.path.isfile(cand):
                return '%s  (default)' % os.path.relpath(cand, HERE)
        return '(none: save one from the editor)'

    def choose_topology(self):
        tk, C = self.tk, self.C
        items = self.topologies()
        top = tk.Toplevel(self.root)
        top.title('Topology to simulate')
        top.configure(bg=C['tile'])
        top.transient(self.root)
        tk.Label(top, text='Which topology should Simulate run?',
                 bg=C['tile'], fg=C['text']).pack(anchor='w', padx=14,
                                                  pady=(12, 6))
        lb = tk.Listbox(top, width=60, height=min(max(len(items), 3), 14),
                        bg=C['bg'], fg=C['text'], relief='flat',
                        selectbackground=C['ap'], selectforeground='white',
                        highlightthickness=1, highlightbackground=C['line'])
        lb.pack(fill='both', expand=True, padx=14)
        for label, _ in items:
            lb.insert('end', '  ' + label)
        cur = self.settings.topology()
        for i, (_, p) in enumerate(items):
            if p == cur:
                lb.selection_set(i)

        def pick(e=None):
            sel = lb.curselection()
            if sel:
                self.settings.set_topology(items[sel[0]][1])
                self.topo_label.config(text=self.topology_text())
                self.say('Simulate will run %s.' % self.topology_text())
            top.destroy()
        lb.bind('<Double-Button-1>', pick)
        lb.bind('<Return>', pick)
        bar = tk.Frame(top, bg=C['tile'])
        bar.pack(fill='x', padx=14, pady=12)
        tk.Button(bar, text='Use it', command=pick, relief='flat',
                  bg=C['ap'], fg='white', padx=12).pack(side='right')
        tk.Button(bar, text='Default', relief='flat', bg=C['btn'],
                  fg=C['text'], padx=12, command=lambda: (
                      self.settings.set_topology(''),
                      self.topo_label.config(text=self.topology_text()),
                      top.destroy())).pack(side='right', padx=6)

    def toggle_dark(self):
        self.settings.set('theme', 'dark' if self.v_dark.get() else 'light')
        self.build()
        if self.out_win is not None and self.out_win.alive():
            self.out_win.theme()

    def toggle_hide(self):
        self.settings.set('hide_terminal', self.v_hide.get())
        self.say('The simulation will run %s.' % (
            'hidden (output: Options > Simulation output)'
            if self.v_hide.get() else 'in a terminal window'))

    @staticmethod
    def sim_path():
        return os.path.join(HERE, SIMULATION_SCRIPT)

    @staticmethod
    def editor_path():
        src = os.path.join(HERE, EDITOR_SOURCE)
        if os.path.isfile(src):
            return src
        return os.path.join(HERE, EDITOR_SCRIPT)

    def banner(self, name, bright=1.0):
        """The tile art (resources/banner_<name>.png) as a PhotoImage, or
        None (no Pillow, no file): the tile then draws its simple picture."""
        try:
            from PIL import Image, ImageEnhance, ImageTk
            img = Image.open(os.path.join(HERE, 'resources',
                                          'banner_%s.png' % name))
            img = img.convert('RGBA').resize((300, 180), Image.LANCZOS)
            if bright != 1.0:
                a = img.getchannel('A')
                img = ImageEnhance.Brightness(img).enhance(bright)
                img.putalpha(a)
            return ImageTk.PhotoImage(img, master=self.root)
        except Exception:
            return None

    def tile(self, parent, title, path, draw, action, key, art=None):
        tk, C = self.tk, self.C
        f = tk.Frame(parent, bg=C['tile'], highlightthickness=1,
                     highlightbackground=C['line'], cursor='hand2', padx=10,
                     pady=10)
        imgs = (self.banner(art), self.banner(art, 1.12)) if art else \
            (None, None)
        if imgs[0] is not None:          # the painted banner
            cv = tk.Label(f, image=imgs[0], bg=C['tile'], bd=0)
            cv._imgs = imgs
            cv.pack()
        else:                            # fallback: the simple drawing
            cv = tk.Canvas(f, width=220, height=140, bg=C['tile'],
                           highlightthickness=0)
            cv.pack()
            draw(cv)
        tk.Label(f, text='%s   (%s)' % (title, key), bg=C['tile'], fg=C['text'],
                 font=('TkDefaultFont', 11, 'bold')).pack(pady=(6, 0))
        ok = os.path.exists(path)
        rel = os.path.relpath(path, HERE)
        tk.Label(f, text=rel if ok else '%s  (not found)' % rel,
                 bg=C['tile'], fg=C['muted'] if ok else C['warn'],
                 font=('TkDefaultFont', 8)).pack(pady=(2, 0))
        parts = [f] + list(f.winfo_children())

        def hl(on):
            if imgs[0] is not None:
                cv.configure(image=imgs[1] if on else imgs[0])
            for w in parts:
                try:
                    if ui_kit is not None:     # smooth (or instant) fade
                        ui_kit.color_to(w, 'bg', C['hover'] if on
                                        else C['tile'])
                    else:
                        w.configure(bg=C['hover'] if on else C['tile'])
                except tk.TclError:
                    pass
        for w in parts:
            w.bind('<Button-1>', lambda e: action())
            w.bind('<Enter>', lambda e: hl(True))
            w.bind('<Leave>', lambda e: hl(False))
        return f

    def draw_simulate(self, cv):
        C = self.C
        cx, cy = 80, 70
        for r in (60, 44):
            cv.create_oval(cx - r, cy - r, cx + r, cy + r, outline=C['line'],
                           width=2, dash=(4, 3))
        cv.create_rectangle(cx - 22, cy - 6, cx + 22, cy + 16, fill=C['ap'],
                            outline='')
        cv.create_line(cx, cy - 6, cx, cy - 26, fill=C['ap'], width=3)
        for r in (8, 14, 20):
            cv.create_arc(cx - r, cy - 32 - r, cx + r, cy - 32 + r, start=45,
                          extent=90, style='arc', outline=C['rf'], width=3)
        for x in (cx - 10, cx - 2):
            cv.create_oval(x - 2, cy + 3, x + 2, cy + 7, fill='#9ff0b8',
                           outline='')
        for sx, sy in ((cx - 70, cy + 32), (cx + 70, cy + 25)):
            cv.create_line(cx, cy + 10, sx, sy, fill=C['rf'], dash=(2, 3))
            cv.create_oval(sx - 9, sy - 9, sx + 9, sy + 9, fill=C['sta'],
                           outline='')
        px, py = cx - 12, cy + 40
        cv.create_oval(px - 18, py - 18, px + 18, py + 18, fill=C['rf'],
                       outline=C['tile'], width=2)
        cv.create_polygon(px - 6, py - 10, px - 6, py + 10, px + 11, py,
                          fill='white')

    def draw_editor(self, cv):
        C = self.C
        for x in range(0, 221, 22):
            cv.create_line(x, 0, x, 140, fill=C['line'])
        for y in range(0, 141, 22):
            cv.create_line(0, y, 220, y, fill=C['line'])
        cv.create_rectangle(44, 55, 92, 78, fill=C['ap'], outline='')
        cv.create_line(80, 55, 80, 38, fill=C['ap'], width=3)
        cv.create_rectangle(108, 10, 116, 120, fill='#b4583d', outline='')
        cv.create_line(92, 70, 138, 102, fill=C['text'], dash=(4, 3))
        cv.create_oval(130, 94, 146, 110, fill=C['sta'], outline='')
        cv.create_polygon(140, 20, 152, 10, 200, 62, 188, 74, fill='#f3b23a',
                          outline='')
        cv.create_polygon(188, 74, 200, 62, 204, 82, fill=C['text'])
        cv.create_polygon(140, 20, 152, 10, 147, 6, 136, 15, fill='#e07a8a')

    def say(self, text, warn=False):
        self.status.config(text=text, fg=self.C['warn'] if warn
                           else self.C['text'])

    def sim_running(self):
        return self.sim is not None and self.sim.poll() is None

    # ------------------------------------------------------- starting ----
    def start(self, path, title, need_root, hidden=False):
        import subprocess
        name = os.path.basename(path)
        if not os.path.exists(path):
            return self.say('%s not found. Edit the paths at the top of '
                            'launcher.py.' % name, warn=True)
        if need_root and self.running_block():
            return
        if need_root and self.sim_running():          # several allowed
            self.older_sims.append(self.sim)
            self.sim = None
        cmd, how = plan(path, title, need_root, hidden)
        if cmd is None:
            return self.say(how, warn=True)
        if how == 'hidden':
            return self.run_hidden(cmd, path, name)
        if how == 'here':
            return self.run_here(cmd, path, name)
        try:
            proc = subprocess.Popen(cmd, cwd=HERE, stdin=subprocess.DEVNULL)
        except OSError as e:
            return self.say('Could not start %s: %s' % (name, e), warn=True)
        if need_root:
            self.child = proc
            self.root.after(1000, self.watch_term)
            self.start_progress()
        note = ''
        if need_root and hidden and not is_root():
            note = '  (in a terminal: start the launcher with sudo to hide it)'
        self.say('Started %s  (pid %d)%s' % (name, proc.pid, note))

    def run_hidden(self, cmd, full, name):
        """No terminal window: the Mininet CLI reads from a pipe we keep,
        its output goes to data/logs/simulation.log."""
        import subprocess
        import time
        for d in (os.path.join(HERE, 'data'), LOGS):
            if not os.path.isdir(d):
                os.makedirs(d, exist_ok=True)
                match_owner(d)
        log = open(LOG, 'a')
        match_owner(LOG)
        log.write('\n*** %s  %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'),
                                      ' '.join(cmd)))
        log.flush()
        env = dict(os.environ, PYTHONUNBUFFERED='1')
        try:
            self.sim = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                        stdout=log, stderr=subprocess.STDOUT,
                                        cwd=HERE, env=env,
                                        start_new_session=True)
        except OSError as e:
            log.close()
            return self.say('Could not start %s: %s' % (name, e), warn=True)
        log.close()
        self.sim_name = name
        self.start_progress()
        self.say('%s is running (hidden terminal). Close the viewer window, '
                 'or type exit in its CLI terminal, to stop it. Output: '
                 'Options > Simulation output.' % name)
        self.root.after(1000, self.watch_sim)

    def watch_sim(self):
        if self.sim is None:
            return
        code = self.sim.poll()
        if code is None:
            self.root.after(1000, self.watch_sim)
            return
        self.sim = None
        if self.progress is not None:          # died while starting
            self.progress = None
            try:
                self.bar.pack_forget()
                self.fit_window()
            except Exception:
                pass
        if code == 0:
            self.say('%s finished.' % self.sim_name)
        else:
            self.say('%s stopped with exit code %d. Last output: %s  '
                     '(Options > Simulation output shows everything)'
                     % (self.sim_name, code, last_lines(LOG)), warn=True)
        self.restore_nm()

    def send_cli(self, line):
        """Type a line into the hidden Mininet CLI."""
        if not self.sim_running():
            return False
        try:
            self.sim.stdin.write((line + '\n').encode())
            self.sim.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def stop_sim(self):
        if not self.sim_running():
            if self.child is not None and self.child.poll() is None:
                return self.say('The simulation runs in a terminal window: '
                                'type exit there.')
            return self.say('No hidden simulation is running. (One started '
                            'in a terminal window: type exit there.)')
        self.send_cli('exit')
        self.say('Sent "exit" to the Mininet CLI, waiting for %s to stop...'
                 % self.sim_name)
        sim = self.sim

        def force():
            if sim.poll() is None:
                self.say('%s did not stop: terminating it (run "sudo mn -c" '
                         'if anything is left over).' % self.sim_name,
                         warn=True)
                sim.terminate()
        self.root.after(15000, force)

    def show_output(self):
        if self.out_win is not None and self.out_win.alive():
            self.out_win.top.deiconify()
            self.out_win.top.lift()
        else:
            self.out_win = OutputWindow(self)

    def quit(self):
        if self.sim_running():
            from tkinter import messagebox
            if not messagebox.askokcancel(
                    'Mininet-WiFi', 'The simulation is still running.\n'
                    'Stop it and close the launcher?', parent=self.root):
                return
            self.closing = True
            for old in self.older_sims:
                try:
                    old.stdin.write(b'exit\n')
                    old.stdin.flush()
                except (OSError, ValueError, AttributeError):
                    pass
            self.send_cli('exit')
            try:
                self.sim.wait(15)
            except Exception:
                self.sim.terminate()
        self.restore_nm()
        self.root.destroy()

    def run_here(self, cmd, full, name):
        """No usable terminal window: run in the terminal that started the
        launcher (the Mininet CLI appears there). The launcher hides until
        the program exits."""
        import subprocess
        import threading
        print('*** launcher: running %s here (no terminal window could be '
              'opened; install xterm for a separate window)' % name,
              flush=True)
        try:
            proc = subprocess.Popen(cmd, cwd=HERE)
        except OSError as e:
            return self.say('Could not start %s: %s' % (name, e), warn=True)
        self.root.withdraw()
        result = {}
        threading.Thread(target=lambda: result.update(code=proc.wait()),
                         daemon=True).start()
        self.wait_child(name, proc, result)

    def wait_child(self, name, proc, result):
        if 'code' not in result:
            self.root.after(500, self.wait_child, name, proc, result)
            return
        self.root.deiconify()
        self.say('%s finished (exit code %d)' % (name, result['code']))
        self.restore_nm()

    def running_block(self):
        """Say why a new simulation may not start; True if it may not."""
        if self.v_multi.get():
            return False
        mine = self.sim_running() or (self.child is not None and
                                      self.child.poll() is None)
        if mine or other_simulation_running():
            self.say('A simulation is already running%s. Stop it first '
                     '(Options > Stop the simulation, or exit in its CLI), '
                     'or turn on Options > Allow several simulations at '
                     'once.' % ('' if mine else ' (started elsewhere)'),
                     warn=True)
            return True
        return False

    # -------------------------------------------------------- progress ----
    def start_progress(self):
        import time
        self.progress = (time.time() - 1, 0.0, 'Starting the simulation...')
        try:
            self.bar.pack(fill='x')
        except Exception:
            pass
        self.draw_progress()
        self.fit_window()
        self.root.after(300, self.poll_progress)

    def draw_progress(self):
        if self.progress is None:
            return
        _, frac, _ = self.progress
        cv = self.bar
        cv.delete('all')
        w = max(cv.winfo_width(), self.root.winfo_width(), 100)
        cv.create_rectangle(0, 0, w, 6, fill=self.C['btn'], width=0)
        cv.create_rectangle(0, 0, int(w * frac), 6, fill=self.C['ap'],
                            width=0)

    def end_progress(self, text, warn=False):
        self.progress = None
        try:
            self.bar.pack_forget()
            self.fit_window()
        except Exception:
            pass
        self.say(text, warn=warn)

    def poll_progress(self):
        import time
        if self.progress is None:
            return
        t0 = self.progress[0]
        info = read_startup()
        if info and info.get('time', 0) >= t0:
            frac = float(info.get('fraction') or 0)
            text = str(info.get('text') or '')
            state = info.get('state')
            if state == 'failed':
                return self.end_progress('The simulation did not start: %s'
                                         % text, warn=True)
            if state == 'ready':
                self.progress = (t0, 1.0, text)
                self.draw_progress()
                self.root.after(1200, lambda: self.end_progress(
                    'The simulation is ready: the 3D viewer is open and the '
                    'Mininet CLI accepts commands.'))
                return
            self.progress = (t0, frac, text)
            self.draw_progress()
            self.say('Starting the simulation (%d%%): %s'
                     % (round(frac * 100), text))
        gone = self.sim is not None and self.sim.poll() is not None
        if gone or time.time() - t0 > 600:
            return self.end_progress('The simulation stopped while starting. '
                                     'Options > Simulation output shows why.'
                                     if gone else 'No news from the '
                                     'simulation for 10 minutes.', warn=True)
        self.root.after(300, self.poll_progress)

    def topology_path(self):
        """The file main.py will run (same order as main.py)."""
        for path in (self.settings.topology(),
                     os.path.join(HERE, 'data', 'topology.json'),
                     os.path.join(HERE, 'resources', 'topology.json')):
            if path and os.path.isfile(path):
                return path
        return None

    def check_topology(self):
        """Fix a topology saved by an older version (before cable ports)
        so the simulation reads it right; keep a backup. False when it is
        corrupted and the simulation must not start."""
        import json
        import shutil
        path = self.topology_path()
        if not path:
            return True
        try:
            import custom_edit as ce
        except Exception:
            return True                  # editor code missing: main.py copes
        try:
            with open(path) as fh:
                d = json.load(fh)
        except (OSError, ValueError) as e:
            self.say('%s is corrupted (%s). Open it in the editor to update '
                     'it.' % (os.path.basename(path), e), warn=True)
            return False
        if not isinstance(d, dict) or not (
                ce.needs_migration(d) or ce._ver(ce.file_version(d)) >
                ce._ver(ce.APP_VERSION)):
            return True
        try:
            custom = d.get('schema') == 'custom'
            if custom:
                tag = d.get('editor_version')
                d = ce.doc_to_normalized(ce.custom_to_doc(d))
                d['editor_version'] = tag
            old = ce.file_version(d)
            fixed, notes = ce.migrate_normalized(d)
        except ce.CorruptFile as e:
            self.say('%s is corrupted and cannot be fixed automatically (%s). '
                     'Open it in the editor to update it.'
                     % (os.path.basename(path), e), warn=True)
            return False
        backup = '%s.%s.bak' % (path, 'v' + old if old != '0' else 'old')
        try:
            shutil.copy2(path, backup)
            match_owner(backup)
            if custom:
                ce.write_doc(ce.normalized_to_doc(fixed), path, 'custom')
            else:
                with open(path, 'w') as fh:
                    json.dump(fixed, fh, indent=2)
                    fh.write('\n')
            match_owner(path)
        except OSError as e:
            self.say('Could not update %s (%s): the simulation uses the '
                     'fixed copy in memory.' % (os.path.basename(path), e),
                     warn=True)
            return True
        self.say('Updated %s from %s to %s (%s). Backup: %s'
                 % (os.path.basename(path), 'version %s' % old if old != '0'
                    else 'a version before 0.7.2', ce.APP_VERSION,
                    '; '.join(notes) or 'version tag added',
                    os.path.basename(backup)))
        return True

    def simulate(self):
        if self.busy:
            return
        if self.running_block():
            return
        if not self.check_topology():
            return
        steps = []
        if is_root() and self.v_pause_nm.get():
            steps.append('systemctl stop NetworkManager wpa_supplicant')
        if is_root() and self.v_clean.get():
            steps.append(clean_command())

        def done(out=''):
            self.busy = False
            if steps and steps[0].startswith('systemctl stop'):
                self.nm_paused = True
            self.start(self.sim_path(), 'Mininet-WiFi simulation',
                       need_root=True, hidden=self.v_hide.get())
        if not steps:
            return done()
        self.busy = True
        self.say('Preparing: %s...' % ', '.join(
            'clean-up (mn -c)' if s == clean_command() else s for s in steps))
        self.run_bg(' ; '.join(s + ' >/dev/null 2>&1' for s in steps), done,
                    timeout=120)

    def run_bg(self, shell_cmd, then, timeout=60):
        """Run a shell command without freezing the window."""
        import threading
        box = {}

        def work():
            box['out'] = sh(shell_cmd, timeout)[1]
        t = threading.Thread(target=work, daemon=True)
        t.start()

        def wait():
            if t.is_alive():
                self.root.after(200, wait)
            else:
                then(box.get('out', ''))
        wait()

    def clean_now(self):
        if not is_root():
            return self.say('Start the launcher with sudo to clean up.',
                            warn=True)
        if self.sim_running():
            return self.say('Stop the simulation first.', warn=True)
        self.say('Cleaning up Mininet (mn -c)...')
        self.run_bg(clean_command(), lambda out: self.say(
            'Mininet cleaned up (leftover interfaces, switches and processes '
            'removed).'), timeout=120)

    def restore_nm(self, force=False):
        if not (self.nm_paused or force):
            return
        if not is_root():
            if force:
                self.say('Start the launcher with sudo for this.', warn=True)
            return
        sh('systemctl start NetworkManager >/dev/null 2>&1')
        self.nm_paused = False
        if not self.closing:
            self.say('NetworkManager started again.')

    def watch_term(self):
        """A root terminal (xterm...) with the simulation: when it closes,
        NetworkManager can come back."""
        if self.child is None:
            return
        if self.child.poll() is None:
            self.root.after(1000, self.watch_term)
            return
        self.child = None
        self.restore_nm()

    def system_check(self):
        SystemCheck(self)

    def editor(self):
        self.start(self.editor_path(), 'Mininet-WiFi editor', need_root=False)

    def run(self):
        self.root.mainloop()


class SystemCheck(object):
    """Window: is this computer ready for Mininet-WiFi? With fixes."""

    def __init__(self, app):
        tk, C = app.tk, app.C
        self.app = app
        top = self.top = tk.Toplevel(app.root)
        top.title('System check')
        top.configure(bg=C['bg'])
        top.geometry('700x520')
        tk.Label(top, text='Is this computer ready for Mininet-WiFi?',
                 bg=C['bg'], fg=C['text'], font=('TkDefaultFont', 13, 'bold'),
                 anchor='w').pack(fill='x', padx=16, pady=(12, 4))
        bar = tk.Frame(top, bg=C['bar'])
        bar.pack(side='bottom', fill='x')
        for text, cmd, accent in (('Close', top.destroy, True),
                                  ('Check again', self.fill, False),
                                  ('Fix NetworkManager', self.fix_nm, False),
                                  ('Clean up (mn -c)', self.clean, False)):
            tk.Button(bar, text=text, command=cmd, relief='flat', padx=10,
                      bg=C['ap'] if accent else C['btn'],
                      fg='white' if accent else C['text'], cursor='hand2'
                      ).pack(side='right', padx=6, pady=8)
        self.txt = tk.Text(top, bg=C['tile'], fg=C['text'], relief='flat',
                           wrap='word', padx=12, pady=10, highlightthickness=0,
                           font=('TkDefaultFont', 10), spacing1=3)
        self.txt.pack(fill='both', expand=True, padx=16)
        for lvl, col in (('ok', C['rf']), ('warn', '#d08a17'),
                         ('bad', C['warn']), ('info', C['muted'])):
            self.txt.tag_configure(lvl, foreground=col,
                                   font=('TkDefaultFont', 10, 'bold'))
        self.txt.tag_configure('fix', foreground=C['muted'], lmargin1=78,
                               lmargin2=78)
        top.bind('<Escape>', lambda e: top.destroy())
        top.after(50, self.fill)

    def fill(self):
        t = self.txt
        t.config(state='normal')
        t.delete('1.0', 'end')
        t.insert('end', 'checking...')
        self.top.update_idletasks()
        res = system_checks(sim_running=self.app.sim_running())
        t.delete('1.0', 'end')
        marks = {'ok': '  OK   ', 'warn': ' WARN  ', 'bad': ' FAIL  ',
                 'info': ' NOTE  '}
        for lvl, what, fix in res:
            t.insert('end', marks[lvl], lvl)
            t.insert('end', ' %s\n' % what)
            if fix and lvl != 'ok':
                t.insert('end', 'fix: %s\n' % fix, 'fix')
        bad = sum(1 for r in res if r[0] == 'bad')
        warn = sum(1 for r in res if r[0] == 'warn')
        t.insert('end', '\n' + ('Ready to simulate.' if not bad and not warn
                                else '%d problem%s, %d warning%s.' % (
                                    bad, '' if bad == 1 else 's',
                                    warn, '' if warn == 1 else 's')))
        t.config(state='disabled')

    def fix_nm(self):
        from tkinter import messagebox
        if not is_root():
            text = NM_TEXT.replace('\n', '\\n')
            return messagebox.showinfo(
                'Fix NetworkManager', 'Start the launcher with sudo, or run '
                'in a terminal:\n\nprintf \'%s\' | sudo tee %s\nsudo systemctl '
                'restart NetworkManager' % (text, NM_CONF), parent=self.top)
        if not messagebox.askokcancel(
                'Fix NetworkManager', 'Write %s so NetworkManager never '
                'touches simulated radios, and restart NetworkManager?\n'
                '(Your normal network reconnects in a few seconds.)' % NM_CONF,
                parent=self.top):
            return
        try:
            os.makedirs(os.path.dirname(NM_CONF), exist_ok=True)
            with open(NM_CONF, 'w') as fh:
                fh.write(NM_TEXT)
        except OSError as e:
            return messagebox.showerror('Fix NetworkManager', str(e),
                                        parent=self.top)
        self.app.run_bg('systemctl restart NetworkManager',
                        lambda out: self.fill())

    def clean(self):
        self.app.clean_now()
        self.top.after(3000, self.fill)


class OutputWindow(object):
    """What the hidden simulation prints (data/logs/simulation.log), live,
    with a line to type Mininet CLI commands."""

    def __init__(self, app):
        tk = app.tk
        self.app, self.pos = app, 0
        top = self.top = tk.Toplevel(app.root)
        top.title('Simulation output')
        top.geometry('820x480')
        self.bar = tk.Frame(top)
        self.bar.pack(side='bottom', fill='x')
        self.prompt = tk.Label(self.bar, text='mininet-wifi>',
                               font=('TkFixedFont', 10, 'bold'))
        self.prompt.pack(side='left', padx=(8, 4), pady=6)
        self.v = tk.StringVar()
        self.ent = tk.Entry(self.bar, textvariable=self.v, relief='flat',
                            font=('TkFixedFont', 10), highlightthickness=0)
        self.ent.pack(side='left', fill='x', expand=True, padx=4)
        self.btns = [tk.Button(self.bar, text='Stop simulation',
                               relief='flat', command=app.stop_sim),
                     tk.Button(self.bar, text='Clear', relief='flat',
                               command=lambda: self.txt.delete('1.0', 'end'))]
        for b in self.btns:
            b.pack(side='right', padx=4)
        self.txt = tk.Text(top, relief='flat', highlightthickness=0,
                           font=('TkFixedFont', 10), padx=8, pady=6,
                           wrap='char')
        self.sb = tk.Scrollbar(top, command=self.txt.yview)
        self.txt.configure(yscrollcommand=self.sb.set)
        self.sb.pack(side='right', fill='y')
        self.txt.pack(fill='both', expand=True)
        self.ent.bind('<Return>', self.send)
        self.ent.bind('<KP_Enter>', self.send)
        self.ent.focus_set()
        self.theme()
        self.poll()

    def alive(self):
        try:
            return bool(self.top.winfo_exists())
        except Exception:
            return False

    def theme(self):
        C = self.app.C
        self.top.configure(bg=C['term'])
        self.bar.configure(bg=C['bar'])
        self.prompt.configure(bg=C['bar'], fg=C['ap'])
        self.ent.configure(bg=C['term'], fg=C['term_fg'],
                           insertbackground=C['term_fg'])
        for b in self.btns:
            b.configure(bg=C['btn'], fg=C['text'], activebackground=C['hover'],
                        activeforeground=C['text'])
        self.txt.configure(bg=C['term'], fg=C['term_fg'])
        self.sb.configure(troughcolor=C['term'], activebackground=C['hover'],
                          highlightthickness=0)

    def send(self, e=None):
        line = self.v.get()
        self.v.set('')
        if not self.app.send_cli(line):
            self.txt.insert('end', 'No hidden simulation is running.\n')
            self.txt.see('end')

    def poll(self):
        if not self.alive():
            return
        try:
            size = os.path.getsize(LOG)
            if size < self.pos:
                self.pos = 0                    # log was replaced
            if size > self.pos:
                with open(LOG, errors='replace') as fh:
                    fh.seek(self.pos)
                    data = fh.read()
                    self.pos = fh.tell()
                at_end = self.txt.yview()[1] >= 0.999
                self.txt.insert('end', data)
                if at_end:
                    self.txt.see('end')
        except OSError:
            pass
        running = self.app.sim_running()
        self.prompt.configure(text='mininet-wifi>' if running
                              else '(not running)')
        self.top.after(300, self.poll)


def main():
    try:
        app = Launcher()
    except Exception as e:
        sys.exit('*** launcher: could not open the window (%s)\n'
                 '*** Install Tkinter: %s' % (e, install_hint('tk')))
    app.run()


if __name__ == '__main__':
    main()
