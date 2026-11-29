"""The user guide PDF (docs/USER_GUIDE.pdf), with the app's own icons.

    python build/docs/assets.py ASSETS        # icons, devices, screenshot
    python build/docs/make_guide.py ASSETS docs/USER_GUIDE.pdf

Needs ReportLab (pip install reportlab)."""
import os
import sys

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph,
                                Preformatted, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

ASSETS = os.path.abspath(sys.argv[1])
OUT = os.path.abspath(sys.argv[2])

ACCENT = colors.HexColor('#2563eb')
INK = colors.HexColor('#1a1d23')
MUTED = colors.HexColor('#5b6270')
LINE = colors.HexColor('#d5d9e0')
SOFT = colors.HexColor('#f3f5f8')
CODEBG = colors.HexColor('#eef1f5')

S = {
    'title': ParagraphStyle('title', fontName='Helvetica-Bold', fontSize=26,
                            leading=31, textColor=INK),
    'sub': ParagraphStyle('sub', fontName='Helvetica', fontSize=12.5,
                          leading=17, textColor=MUTED),
    'h1': ParagraphStyle('h1', fontName='Helvetica-Bold', fontSize=17,
                         leading=22, textColor=INK, spaceBefore=4,
                         spaceAfter=6),
    'h2': ParagraphStyle('h2', fontName='Helvetica-Bold', fontSize=11.5,
                         leading=15, textColor=ACCENT, spaceBefore=8,
                         spaceAfter=3),
    'body': ParagraphStyle('body', fontName='Helvetica', fontSize=9.6,
                           leading=13.4, textColor=INK, alignment=TA_LEFT),
    'item': ParagraphStyle('item', fontName='Helvetica', fontSize=9.4,
                           leading=13, textColor=INK),
    'itemt': ParagraphStyle('itemt', fontName='Helvetica-Bold', fontSize=10.2,
                            leading=13.5, textColor=INK, spaceAfter=1),
    'small': ParagraphStyle('small', fontName='Helvetica', fontSize=8.2,
                            leading=11, textColor=MUTED),
    'code': ParagraphStyle('code', fontName='Courier', fontSize=8.4,
                           leading=11, textColor=INK, backColor=CODEBG,
                           borderPadding=(5, 6, 5, 6), leftIndent=6,
                           rightIndent=6, spaceBefore=4, spaceAfter=8),
    'cell': ParagraphStyle('cell', fontName='Helvetica', fontSize=8.8,
                           leading=11.5, textColor=INK),
    'cellb': ParagraphStyle('cellb', fontName='Helvetica-Bold', fontSize=8.8,
                            leading=11.5, textColor=INK),
}
W = A4[0] - 36 * mm                       # text width


def P(text, style='body'):
    return Paragraph(text, S[style] if isinstance(style, str) else style)


def icon(name, size=9 * mm):
    p = os.path.join(ASSETS, name if name.endswith('.png')
                     else 'icon_%s.png' % name)
    return Image(p, size, size)


def k(text):
    """A key or menu path, set in bold."""
    return '<font name="Helvetica-Bold">%s</font>' % text


def howto(rows):
    """Rows of (icon, title, text): one boxed list."""
    data = []
    for ic, title, text in rows:
        data.append([icon(ic), [P(title, 'itemt'), P(text, 'item')]])
    t = Table(data, colWidths=[13 * mm, W - 13 * mm])
    t.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LINEBELOW', (0, 0), (-1, -2), 0.5, LINE),
        ('BOX', (0, 0), (-1, -1), 0.8, LINE),
        ('BACKGROUND', (0, 0), (0, -1), SOFT),
    ]))
    return t


def keys(rows, widths=(52 * mm, None)):
    data = [[P(a, 'cellb'), P(b, 'cell')] for a, b in rows]
    t = Table(data, colWidths=[widths[0], W - widths[0]])
    t.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, SOFT]),
        ('BOX', (0, 0), (-1, -1), 0.8, LINE),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
    ]))
    return t


def bullets(items):
    return [P('<bullet>&bull;</bullet>' + i, ParagraphStyle(
        'b', parent=S['body'], leftIndent=12, bulletIndent=2,
        spaceAfter=2)) for i in items]


def devices_strip():
    names = [('ap', 'Access point'), ('sta', 'Station'), ('car', 'Car'),
             ('host', 'Host'), ('switch', 'Switch'), ('ctrl', 'Controller')]
    cells = [[icon('device_%s.png' % n, 21 * mm) for n, _ in names],
             [P('<para alignment="center">%s</para>' % t, 'small')
              for _, t in names]]
    t = Table(cells, colWidths=[W / 6] * 6)
    t.setStyle(TableStyle([('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                           ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
    return t


def on_page(c, doc):
    c.saveState()
    c.setStrokeColor(ACCENT)
    c.setLineWidth(2)
    c.line(18 * mm, A4[1] - 12 * mm, A4[0] - 18 * mm, A4[1] - 12 * mm)
    c.setFont('Helvetica', 8)
    c.setFillColor(MUTED)
    c.drawString(18 * mm, 10 * mm, 'Wi-Fi Intelligent Mininet - user guide')
    c.drawRightString(A4[0] - 18 * mm, 10 * mm, str(doc.page))
    c.restoreState()


def story():
    s = []
    # ------------------------------------------------------------ cover --
    s += [Spacer(1, 28 * mm), icon('wifi', 22 * mm), Spacer(1, 6 * mm),
          P('Wi-Fi Intelligent Mininet', 'title'), Spacer(1, 3 * mm),
          P('User guide: the launcher, the topology editor and the live '
            'simulator, and how to do each main thing.', 'sub'),
          Spacer(1, 14 * mm), devices_strip(), Spacer(1, 14 * mm)]
    s += [P('What it is', 'h2')]
    s += bullets([
        'One app in three parts: a %s, a %s (build any Wi-Fi network in 3D) '
        'and a live %s on top of Mininet-WiFi.' % (k('launcher'), k('editor'),
                                                   k('simulator viewer')),
        'Any Wi-Fi network: access points with several SSIDs, open / WPA2 / '
        'WPA3 / Enterprise security (internal EAP or FreeRADIUS), VLANs and '
        'subnets, DHCP servers, firewalls, accounts, routines, day / night, '
        'walls on any floor over a floor plan.',
        'In the simulation: move devices live, measure everything, test '
        'roaming and walls, and plug in your own scripts (intelligent Wi-Fi, '
        'AI agents) through the simulator API.',
        'One look for all three: light or dark, a VS Code style title bar, '
        'smooth or instant transitions, an optional GPU (OpenGL) view.',
    ])
    s += [P('Files', 'h2')]
    s += [keys([
        ('src/top/launcher.py', 'the launcher (compiled: mininet-launcher)'),
        ('src/top/main.py', 'runs the chosen topology (started by the '
                            'launcher)'),
        ('src/top/libs/custom_edit.py', 'the editor, standalone (compiled: '
                                        'libs/miniedit)'),
        ('src/top/libs/custom_gui.py', 'the simulator library: network run '
                                       'time, simulator API, viewer, design '
                                       'system'),
        ('src/top/data/', 'your topologies, results, logs (local, not in '
                          'Git)'),
        ('src/top/addons/', 'your add-on scripts (local, not in Git)'),
        ('src/ai/', 'signal model, heatmaps, AP layout, poor-service '
                    'classifier'),
    ])]
    s.append(PageBreak())

    # --------------------------------------------------------- install --
    s += [P('1. Install and start', 'h1')]
    s += [P('Ubuntu (LTS preferred) with the <font name="Courier">'
            'mac80211_hwsim</font> module, Python 3.8 or newer.')]
    s += [Preformatted(
        'git clone -b ui/redesign --single-branch \\\n'
        '    https://github.com/flimple/wifi-intelligent-mininet\n'
        'cd wifi-intelligent-mininet\n'
        './install_deps.sh                  # system packages, Mininet-WiFi, '
        'OpenGL\n'
        'sudo python3 src/top/launcher.py   # or: sudo src/top/'
        'mininet-launcher', S['code'])]
    s += [P('<font name="Courier">install_deps.sh</font> can be run again '
            'safely. The simulation needs root, so start the launcher with '
            '<font name="Courier">sudo</font>; the files it writes go back to '
            'your user.', 'body')]

    # ---------------------------------------------------------- launcher --
    s += [P('2. The launcher', 'h1')]
    s += [howto([
        ('play', 'Simulate',
         'Builds the chosen topology in Mininet-WiFi and opens the simulator '
         'viewer and its command line. %s ends it.' % k('Stop simulation')),
        ('new', 'Open editor',
         'Opens the topology editor (the compiled %s when present).'
         % k('miniedit')),
        ('open', 'Choose what to simulate',
         '%s picks the file Simulate runs. Default: '
         '<font name="Courier">data/topology.json</font> (what the editor '
         'saves), else the example in <font name="Courier">resources/</font>.'
         % k('Topology &gt; Change...')),
        ('check', 'System check (F1)',
         'Says what this computer is missing for Mininet-WiFi, with the fix '
         'for each problem.'),
        ('stop', 'Clean up now',
         'Runs <font name="Courier">mn -c</font> and the Mininet-WiFi '
         'clean-up after a crash; %s restores networking if needed.'
         % k('Start NetworkManager again')),
        ('terminal', 'Simulation output',
         'Shows what the running simulation printed (errors included).'),
    ])]
    s.append(PageBreak())

    # ------------------------------------------------------------ editor --
    s += [P('3. The editor', 'h1')]
    s += [Image(os.path.join(ASSETS, 'shot_editor.png'), W,
                W * 900 / 1518)]
    s += [P('Title bar with the menus and the command centre (search or type '
            'what you want), the ribbon (Home, Insert, Walls, Picture, View, '
            'Network, Settings), the next-step guide strip with its %s '
            'button, the 3D canvas, and the status lines at the bottom.'
            % k('Do it'), 'small')]
    s += [P('Start', 'h2')]
    s += [howto([
        ('new', 'New, template or open',
         '%s for an empty network, %s (Blank, Office, Office with VLANs + '
         'WPA3-Enterprise + guest + DHCP + firewall, Two floors), or %s / '
         '%s. The start page offers the same.'
         % (k('File &gt; New'), k('File &gt; New from template'),
            k('Open'), k('Recent'))),
        ('help', 'Follow the guide strip',
         'The strip under the ribbon always says what to do next ("place an '
         'access point", "2 stations out of range", "APs not cabled"...). '
         '%s does it for you; %s hides it.' % (k('Do it'), k('Hide'))),
        ('search', 'Ask in plain words (Ctrl+K)',
         'Type a request: "add 3 stations", "connect sta1 to ap2", "move '
         'sta1 to 10 5", "delete ap3", "fix everything", "top view", "dark '
         'mode", "save". Requests are listed first as "Do: ...".'),
    ])]
    s += [P('Build the network', 'h2')]
    s += [howto([
        ('ap', 'Place devices',
         '%s: Access point, Station, Car, Host, Switch, Controller, then '
         'click the grid. Esc goes back to Select. %s keeps settings you '
         'reuse.' % (k('Insert &gt; Devices'), k('Device presets'))),
        ('link', 'Connect devices',
         '%s (L), then drag from one device to another: a cable between '
         'wired devices, a Wi-Fi association from a station to an AP. '
         'Stations also join the nearest AP in range automatically.'
         % k('Insert &gt; Link')),
        ('select', 'Select, move, edit',
         'Click a device to select it; drag to move (Shift: height), or drag '
         'an axis arrow to move along X, Y or Z only. Ctrl+arrows move 1 m. '
         'Double-click (or I) opens the %s.' % k('Inspector')),
        ('wifi', 'Set the range',
         'Drag the diamond on a selected device\'s range circle, or type the '
         'range on the %s tab.' % k('Home')),
        ('auto', 'Auto-configure',
         '%s fills in IPs, channels, SSID, controller and cables. %s makes '
         'a test network.' % (k('Network &gt; Auto-configure...'),
                              k('Random topology...'))),
        ('check', 'Check the network',
         '%s lists what would stop the simulation from working, before '
         'you run it.' % k('Network &gt; Check network')),
    ])]
    s += [P('Walls and floor plans', 'h2')]
    s += [howto([
        ('wall', 'Draw walls on any level',
         '%s: set %s (default 0) and %s, then %s (W) and drag a zone on the '
         'ground. Walls snap to corners and edges. Their attenuation (dB) is '
         'taken off every signal that crosses them, in the editor and in the '
         'simulation.' % (k('Walls &gt; New walls'), k('base Z'),
                          k('height'), k('Draw wall'))),
        ('view3d', 'Shape a wall',
         'Selected wall: squares set the length, the side dot the thickness, '
         'the round handle rotates, the blue diamond (3D view) sets the '
         'height. Shift+click several, Ctrl+G groups them.'),
        ('picture', 'Floor plan under the network',
         'P (or the %s tab) inserts a picture. Drag to move, corners to '
         'scale, round handle to rotate; Crop, Flip, Grayscale, Invert and '
         '"White to clear" adjust it.' % k('Picture')),
    ])]
    s += [P('Network settings and security', 'h2')]
    s += [howto([
        ('vlan', 'VLANs, DHCP, firewalls, authentication, routines',
         '%s: named VLANs and subnets, DHCP servers, firewall rules, auth '
         'services (internal EAP or FreeRADIUS) with accounts and access '
         'rules, routines and day / night.' % k('Network &gt; Network '
                                                 'settings...')),
        ('shield', 'Per device: SSIDs, credentials, commands',
         'Right-click a device, or %s: several SSIDs per AP with their '
         'security (open, WPA2, WPA3, Enterprise) and VLAN, station '
         'credentials, commands run at start.'
         % k('Network &gt; Device settings...')),
        ('route', 'Routines (moving stations)',
         'Give a station waypoints and pauses; %s plans paths that never '
         'cross walls.' % k('Plan around walls')),
    ])]
    s += [P('Look around, save, export', 'h2')]
    s += [howto([
        ('top', 'Top view, 3D view, fit',
         'T top view, 3 3D view, F fit. Drag empty space to rotate, '
         'right-drag to pan, wheel to zoom; the on-screen buttons do the '
         'same.'),
        ('eye', 'Less text when zoomed out',
         '%s: auto (by zoom), all, names only, off. Labels never cover '
         'each other; a note says how many were hidden.'
         % k('View &gt; Labels')),
        ('save', 'Save',
         'Ctrl+S. Files go to <font name="Courier">src/top/data/</font> '
         '(local, not in Git). Auto-save is on the Home tab.'),
        ('export', 'Export a Python script',
         'Ctrl+E (%s): a plain Mininet-WiFi script; it needs '
         '<font name="Courier">custom_gui.py</font> next to it for the '
         'viewer.' % k('Export .py')),
        ('gpu', 'GPU preview',
         '%s: GPU preview, an OpenGL window with the same camera.'
         % k('Settings &gt; Window &amp; GPU &gt; 3D view')),
    ])]
    s += [P('Editor keys', 'h2')]
    s += [keys([
        ('Del / Esc', 'delete the selection / back to Select'),
        ('I / D / P', 'Inspector / devices list / insert picture'),
        ('L / W', 'Link tool / Wall tool'),
        ('T / 3 / F', 'top view / 3D view / fit'),
        ('Ctrl+D', 'duplicate (device, wall, picture)'),
        ('Ctrl+G / Ctrl+Shift+G', 'group / ungroup walls'),
        ('Ctrl+L', 'lock / unlock the selection'),
        ('Ctrl+Z / Ctrl+Y', 'undo / redo'),
        ('Ctrl+S / Ctrl+O / Ctrl+N', 'save / open / new'),
        ('Ctrl+E', 'export a Python script'),
        ('Ctrl+K / F1 / Ctrl+F1', 'search and requests / all controls / '
                                  'collapse the ribbon'),
    ])]
    s.append(PageBreak())

    # ----------------------------------------------------------- viewer --
    s += [P('4. The simulator viewer', 'h1')]
    s += [P('Opens with the simulation. It shows the running network in 3D, '
            'live: associations, signal, traffic. Tabs: View, Show, Packets, '
            'Tools, Settings.')]
    s += [P('Watch and move', 'h2')]
    s += [howto([
        ('select', 'Move devices live',
         'Drag a device: Mininet-WiFi moves it too (Shift: height). Drag an '
         'unlocked wall: the simulation uses the new position.'),
        ('tree', 'Details and devices list',
         'Double-click a device for live details; right-click to go to it, '
         'associate it, or open a terminal. D opens the devices list, '
         '%s changes range, power, channel... for testing (not saved).'
         % k('Tools &gt; Live config...')),
        ('terminal', 'Mininet command line',
         'C (or %s) opens the CLI terminal: e.g. '
         '<font name="Courier">sta1 iw dev sta1-wlan0 link</font>, '
         '<font name="Courier">pingall</font>.' % k('Tools &gt; CLI '
                                                    'terminal')),
        ('eye', 'Show or hide',
         '%s: ranges, sphere, labels, links, walls, pictures, animation, '
         'connected-devices badge. Keys: S sphere, A animation, W walls, P '
         'pictures.' % k('Show')),
        ('play', 'Live traffic',
         '%s (K): packets as dots on links, rates on links, speed from real '
         'time down to paused.' % k('Packets &gt; Show packets')),
        ('gpu', 'GPU view',
         '%s: the scene on the GPU; %s stops the CPU drawing meanwhile.'
         % (k('Settings &gt; Window &amp; GPU &gt; GPU view'),
            k('Pause canvas'))),
    ])]
    s += [P('Measure and test', 'h2')]
    s += [howto([
        ('check', 'Measure all',
         'Measures every station (association, signal, ping, TCP throughput) '
         'and writes '
         'a CSV to <font name="Courier">src/top/data/results/</font>, ready '
         'for the AI classifier.'),
        ('wall', 'Wall cost',
         'Signal of every station with the walls, then with every wall at 0 '
         'dB: what the walls cost.'),
        ('route', 'Roaming test',
         'Walks a station towards another AP and back, and times each '
         'hand-off.'),
        ('terminal', 'Output',
         'Results of tools and add-ons appear in %s.' % k('Tools &gt; '
                                                          'Output')),
    ])]
    s += [P('Viewer keys', 'h2')]
    s += [keys([
        ('drag / Shift+drag a device', 'move it / change its height'),
        ('double-click / right-click', 'live details / device menu'),
        ('D / C', 'devices list / CLI terminal'),
        ('S / A / W / P / K', 'sphere / animation / walls / pictures / '
                              'packets on or off'),
        ('arrows, + / -, Home', 'pan, zoom, fit (Shift+arrows: rotate and '
                                'tilt)'),
        ('Ctrl+K / F1', 'search and requests / all controls'),
    ])]
    s.append(PageBreak())

    # ---------------------------------------------------------- add-ons --
    s += [P('5. Your own intelligence: add-ons and the API', 'h1')]
    s += [P('The app builds and runs the network; what it does intelligently '
            'is up to you. An add-on is a Python file in '
            '<font name="Courier">src/top/addons/</font> that the viewer '
            'runs with the simulator API.')]
    s += [howto([
        ('bolt', 'Make an add-on',
         'Start a simulation, then %s, give a name: a template is written. '
         'Edit it, %s, pick it, %s. %s ends an agent.'
         % (k('Tools &gt; Add-ons &gt; New...'), k('Refresh'), k('Run'),
            k('Stop'))),
        ('clock', 'Once or as an agent',
         '<font name="Courier">EVERY_S = 0</font> runs once; '
         '<font name="Courier">EVERY_S = 10</font> runs again every 10 '
         'seconds (load balancing, channel planning...).'),
        ('heat', 'Heatmaps',
         '<font name="Courier">sim.heatmap_load(data)</font> shows a map in '
         'the viewer; <font name="Courier">heatmap_enable</font> / '
         '<font name="Courier">heatmap_clear</font> show, hide or remove '
         'it.'),
        ('lock', 'From another program (id and key)',
         'The viewer shows the simulation id and key. Outside programs '
         'connect with them; inside an add-on no key is needed.'),
    ])]
    s += [Preformatted(
        "NAME = 'Smart channels'\n"
        "EVERY_S = 10                       # 0 = run once\n\n"
        "def run(sim, log):\n"
        "    for ap in sim.devices()['aps']:\n"
        "        m = dict((x['kind'], x['values'])\n"
        "                 for x in sim.get_measures(ap, ['airtime']))\n"
        "        if m['airtime']['busy_pct'] > 70:\n"
        "            sim.set_band(ap, '5')\n"
        "            log('%s moved to 5 GHz' % ap)", S['code'])]
    s += [Preformatted(
        "# from another program\n"
        "from custom_gui import connect, list_simulations\n"
        "print(list_simulations())\n"
        "sim = connect('<id>', '<key>')\n"
        "sim.set_position(station='sta1', x=20, y=15)", S['code'])]
    s += [P('What the API can do', 'h2')]
    s += [keys([
        ('Devices', 'devices(), get_stats(device)'),
        ('Measures', 'get_measures(device, kinds): rssi, association, '
                     'bitrate, ping, packet_loss, throughput, jitter, '
                     'clients, channel, noise, airtime, flows, routes, '
                     'firewall, dhcp_leases...'),
        ('Movement', 'get_position, set_position, take_control, '
                     'release_control, create_routine, start_routine, '
                     'stop_routine'),
        ('Radio', 'set_channel(ap, n), set_band(ap, "2.4" / "5"), '
                  'force_connect(sta, ap), force_disconnect(sta)'),
        ('Security', 'ban_ip, allow_ip, get_ip_list, auth_reload()'),
        ('Display', 'heatmap_load(data), heatmap_enable, heatmap_clear'),
        ('Clock', 'get_clock(), set_clock("08:00")'),
        ('Shell', 'run_commands(device, ["iw dev ..."])'),
    ], widths=(26 * mm, None))]

    # --------------------------------------------------------------- AI --
    s += [P('6. AI tools', 'h1')]
    s += [howto([
        ('heat', 'Plan the Wi-Fi',
         '<font name="Courier">python3 src/ai/planner.py report '
         'topology.json</font>: signal model (walls included), heatmaps, a '
         'better AP layout and a channel plan.'),
        ('random', 'Learn from measures',
         '<font name="Courier">python3 src/ai/main.py data/results/'
         '&lt;measurements&gt;.csv</font> trains the poor-service classifier '
         '(random forest; scikit-learn when installed) on what %s wrote.'
         % k('Measure all')),
    ])]

    # ----------------------------------------------------------- common --
    s += [P('7. Settings shared by the apps', 'h1')]
    s += [howto([
        ('settings', 'Theme and size',
         '%s: dark mode (or type "dark mode" in Ctrl+K). %s for the UI '
         'scale.' % (k('View &gt; Theme'), k('Settings'))),
        ('play', 'Smooth or instant',
         '%s: animations smooth or instant (shared by the editor and the '
         'viewer); %s turns the guide strip on or off.'
         % (k('Settings &gt; Motion'), k('Next-step guide'))),
        ('maximize', 'Title bar',
         '%s: title bar custom (VS Code style, square corners) or system '
         '(after a restart).' % k('Settings &gt; Window &amp; GPU')),
        ('fit', 'Navigation',
         '%s: mouse or touchpad, on-screen buttons; the camera can be '
         'remembered in the topology file.' % k('Settings &gt; Navigation')),
    ])]
    s += [P('8. When something goes wrong', 'h1')]
    s += [keys([
        ('The launcher says something is missing', 'Run System check (F1) '
         'and apply the fix it shows, or run ./install_deps.sh again.'),
        ('A simulation crashed or is stuck', 'Launcher: Clean up now. Then '
         'Start NetworkManager again if the network is gone.'),
        ('A station does not connect', 'Editor: Check network. In the '
         'viewer CLI: sta1 iw dev sta1-wlan0 link, and look at the AP '
         'range and walls in between.'),
        ('GPU view not available', 'Install the OpenGL packages '
         '(install_deps.sh does); glxinfo -B shows the renderer. The canvas '
         'keeps working without it.'),
        ('Custom title bar looks wrong on Linux', 'Settings &gt; Window '
         '&amp; GPU &gt; title bar: System.'),
    ], widths=(58 * mm, None))]
    s += [Spacer(1, 6 * mm),
          P('Live checks: <font name="Courier">sudo python3 '
            'tests/live_network_smoke.py</font> and <font name="Courier">sudo'
            ' python3 tests/checks/run_all.py</font> test interfaces, '
            'association, pings, WPA3-SAE and Enterprise logins on a real '
            'Mininet-WiFi machine.', 'small')]
    return s


def main():
    doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=18 * mm,
                            rightMargin=18 * mm, topMargin=18 * mm,
                            bottomMargin=18 * mm,
                            title='Wi-Fi Intelligent Mininet - user guide',
                            author='Wi-Fi Intelligent Mininet')
    doc.build(story(), onFirstPage=on_page, onLaterPages=on_page)
    print('wrote', OUT)


if __name__ == '__main__':
    main()
