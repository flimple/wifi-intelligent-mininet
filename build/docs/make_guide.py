"""The user guide PDF (docs/USER_GUIDE.pdf): network recipes with the app's
own icons.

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


def C(text):
    """Inline code."""
    return '<font name="Courier">%s</font>' % text


def steps(items, start=1):
    """Numbered steps."""
    out = []
    for i, t in enumerate(items, start):
        out.append(Paragraph(t, ParagraphStyle(
            'st', parent=S['body'], leftIndent=16, bulletIndent=2,
            spaceAfter=2.5), bulletText='%d.' % i))
    return out


def fields(rows):
    """(field, what to put) table of a settings form."""
    data = [[P('Field', 'cellb'), P('What to put', 'cellb')]] + \
        [[P(a, 'cellb'), P(b, 'cell')] for a, b in rows]
    t = Table(data, colWidths=[44 * mm, W - 44 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e3ebfd')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, SOFT]),
        ('BOX', (0, 0), (-1, -1), 0.8, LINE),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    return t


def recipe(ic, title, intro):
    """Recipe header: the app's icon, the title, one line of why."""
    t = Table([[icon(ic, 11 * mm), [P(title, 'rt'), P(intro, 'small')]]],
              colWidths=[15 * mm, W - 15 * mm])
    t.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BACKGROUND', (0, 0), (-1, -1), SOFT),
        ('LINEBEFORE', (0, 0), (0, -1), 3, ACCENT),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    t.keepWithNext = True                   # never alone at a page end
    return t


def check(lines):
    """'Check it' block: commands at the mininet-wifi> prompt."""
    return [KeepTogether([
        P('Check it in the simulation (viewer: C, or the mininet-wifi> '
          'prompt):', 'small'),
        Preformatted('\n'.join(lines), S['code'])])]


def story():
    S['rt'] = ParagraphStyle('rt', fontName='Helvetica-Bold', fontSize=13,
                             leading=16, textColor=INK, spaceAfter=1)
    s = []
    # ------------------------------------------------------------ cover --
    s += [Spacer(1, 24 * mm), icon('wifi', 22 * mm), Spacer(1, 6 * mm),
          P('Wi-Fi Intelligent Mininet', 'title'), Spacer(1, 3 * mm),
          P('Network recipes: VLANs, DHCP, firewalls, WPA3, WPA2 / WPA3-'
            'Enterprise, RADIUS, guest networks, roaming - step by step in '
            'the editor, then checked in the live simulation.', 'sub'),
          Spacer(1, 12 * mm), devices_strip(), Spacer(1, 10 * mm)]
    s += [P('Recipes in this guide', 'h2')]
    s += [keys([
        ('A', 'An access point and its Wi-Fi (open, WPA2, WPA3)'),
        ('B', 'Several SSIDs on one access point'),
        ('C', 'VLANs and subnets'),
        ('D', 'Cables between VLANs: access and trunk ports'),
        ('E', 'A router between VLANs'),
        ('F', 'DHCP servers'),
        ('G', 'Firewalls, banned IPs and whitelists'),
        ('H', 'WPA2 / WPA3-Enterprise (internal EAP)'),
        ('I', 'Enterprise with FreeRADIUS'),
        ('J', 'Accounts and access rules (VLAN by user)'),
        ('K', 'A guest network that cannot reach staff'),
        ('L', 'Moving stations, roaming, day and night'),
    ], widths=(12 * mm, None))]
    s += [Spacer(1, 4 * mm),
          P('Shortcut: %s builds recipes B to K at once (staff + guest '
            'VLANs, WPA3-Enterprise, guest WPA3, two DHCP servers, a router '
            'and a firewall). Open it and read its settings next to this '
            'guide.' % k('File &gt; New from template &gt; Office with '
                         'VLANs'), 'body')]
    s.append(PageBreak())

    # -------------------------------------------------------- workflow --
    s += [P('1. The workflow', 'h1')]
    s += steps([
        'Install once: %s, then start the launcher: %s.'
        % (C('./install_deps.sh'), C('sudo python3 src/top/launcher.py')),
        'Launcher: %s. Start blank or from a template.' % k('Open editor'),
        'Place devices (%s), connect them (%s, key L), then follow the '
        'recipes below. The strip under the ribbon always says the next step '
        'and has a %s button.' % (k('Insert &gt; Devices'),
                                  k('Insert &gt; Link'), k('Do it')),
        '%s (or Do it) fills in what is missing: IPs, channels, controller, '
        'cables. %s lists what would stop the network from working.'
        % (k('Network &gt; Auto-configure...'), k('Network &gt; Check '
                                                   'network')),
        'Save (Ctrl+S): files go to %s, local. Launcher: %s picks the file, '
        'then %s.' % (C('src/top/data/'), k('Topology &gt; Change...'),
                      k('Simulate')),
        'In the viewer, check each recipe with its %s commands (key C opens '
        'the command line).' % k('Check it'),
    ])
    s += [Spacer(1, 3 * mm), Image(os.path.join(ASSETS, 'shot_editor.png'),
                                   W, W * 900 / 1518)]
    s += [P('Where the settings are', 'h2')]
    s += [howto([
        ('vlan', 'Network > Network settings...',
         'Network-wide: tabs %s, %s, %s, %s, %s, %s, %s. Each tab is a table: '
         'Add, Edit, Delete; %s at the bottom checks everything.'
         % (k('VLANs'), k('DHCP'), k('Firewalls'), k('Auth services'),
            k('Routines'), k('Day / night'), k('Accounts'), k('Check'))),
        ('shield', 'Network > Device settings... (or right-click a device)',
         'Per device: tabs %s (access points), %s (stations), %s.'
         % (k('SSIDs'), k('Credentials'), k('Commands'))),
        ('link', 'Drawing a cable',
         'A cable from a switch to a host, AP or switch asks for the port '
         'VLAN (recipe D).'),
    ])]
    s.append(PageBreak())

    # ---------------------------------------------------------- recipes --
    s += [P('2. Recipes', 'h1')]

    s += [recipe('ap', 'A. An access point and its Wi-Fi',
                 'One AP, stations joining it, with open, WPA2 or WPA3 '
                 'security.')]
    s += steps([
        '%s, click the grid. Place stations the same way (%s).'
        % (k('Insert &gt; Access point'), k('Station')),
        'Select the AP; drag the diamond on its range circle until the '
        'stations are inside (or type the range on the %s tab).' % k('Home'),
        'Right-click the AP, %s, tab %s, %s:' % (k('Device settings...'),
                                                 k('SSIDs'), k('Add')),
    ])
    s += [fields([
        ('SSID', 'the network name, e.g. Office'),
        ('Security', '%s, %s (WPA2-Personal), %s (WPA3-Personal), %s '
                     '(both, for old and new devices)'
         % (C('open'), C('wpa2-psk'), C('wpa3-sae'), C('wpa2-wpa3'))),
        ('Passphrase', '8 characters or more (PSK / SAE only). Stored in the '
                       'topology file: demo passwords only.'),
        ('Hidden', 'tick to stop broadcasting the name'),
    ])]
    s += steps([
        'Each station: %s, tab %s: SSID = the same name; for PSK / SAE the '
        'station uses the SSID\'s passphrase.' % (k('Device settings...'),
                                                  k('Credentials')),
    ], start=4)
    s += check(['sta1 iw dev sta1-wlan0 link      # SSID, BSSID, signal',
                'ap1 iw dev                       # one interface per SSID',
                'sta1 ping -c 3 <ap or host IP>'])

    s += [recipe('wifi', 'B. Several SSIDs on one access point',
                 'Staff and guests on the same hardware, each SSID with its '
                 'own security and VLAN.')]
    s += steps([
        'AP %s, tab %s: %s one row per network, e.g. %s (enterprise) and %s '
        '(WPA3-Personal).' % (k('Device settings...'), k('SSIDs'), k('Add'),
                              C('Corp-Staff'), C('Corp-Guest')),
        'Give each SSID its %s (recipe C) so its clients land in their own '
        'subnet. BSSID blank = automatic.' % k('VLAN (name)'),
        'Do the same on every AP that should offer these networks: same '
        'SSID names everywhere lets stations roam between APs.',
    ])

    s += [recipe('vlan', 'C. VLANs and subnets',
                 'Separate networks (staff, guest, servers) on the same '
                 'switches and APs.')]
    s += steps([
        '%s, tab %s, %s, one row per VLAN:' % (k('Network &gt; Network '
                                                 'settings...'),
                                               k('VLANs'), k('Add')),
    ])
    s += [fields([
        ('VLAN id (1-4094)', 'the 802.1Q tag, e.g. 10 for staff, 20 for '
                             'guest'),
        ('Name', 'what other settings refer to: %s, %s'
         % (C('staff'), C('guest'))),
        ('Subnet', 'e.g. %s' % C('192.168.10.0/24')),
        ('Gateway', 'blank = first address (%s)' % C('192.168.10.1')),
        ('Router (host name)', 'the host that routes between VLANs (recipe '
                               'E), e.g. %s' % C('h1')),
        ('DHCP server (name)', 'a server from the DHCP tab (recipe F); '
                               'blank = static addresses'),
        ('SSIDs', 'the SSIDs whose clients go in this VLAN, e.g. %s'
         % C('Corp-Staff')),
        ('Isolate clients', 'tick: clients of this VLAN cannot talk to each '
                            'other (guest Wi-Fi)'),
    ])]
    s += check(['sta1 ip -br -4 addr              # address in the VLAN subnet',
                'sta1 ping -c 3 192.168.10.1      # its gateway'])

    s += [recipe('link', 'D. Cables between VLANs: access and trunk ports',
                 'Which VLANs each switch port carries.')]
    s += steps([
        '%s (L), drag from the switch to a host, AP or switch. A window asks '
        'for the port VLAN:' % k('Insert &gt; Link'),
        '%s: one VLAN, untagged on the device (a host in the staff VLAN). '
        '%s: several tagged VLANs (switch to switch, switch to an AP with '
        'several SSIDs). %s creates one on the spot; Cancel = untagged.'
        % (k('access'), k('trunk'), k('New VLAN / subnet...')),
        'To change it later: delete the cable and draw it again.',
    ])

    s += [recipe('route', 'E. A router between VLANs',
                 'Staff reaches servers in another VLAN; the router is a '
                 'host.')]
    s += steps([
        'Place a %s (e.g. %s) and cable it to the switch as a %s port with '
        'every VLAN it routes.' % (k('Host'), C('h1'), k('trunk')),
        'In each VLAN (recipe C) set %s = %s. The app gives %s one address '
        'per VLAN, the gateway, and turns on forwarding.'
        % (k('Router (host name)'), C('h1'), C('h1')),
        'Stop traffic you do not want with a firewall on the router (recipe '
        'G).',
    ])
    s += check(['h1 ip -br addr                   # one sub-interface per VLAN',
                'sta1 ping -c 3 192.168.20.1      # another VLAN, through h1'])

    s += [recipe('heat', 'F. DHCP servers',
                 'Addresses handed out automatically, per VLAN.')]
    s += steps([
        '%s, tab %s, %s:' % (k('Network settings...'), k('DHCP'), k('Add')),
    ])
    s += [fields([
        ('Name', 'e.g. %s; the VLAN\'s %s field points to it'
         % (C('dhcp-staff'), k('DHCP server'))),
        ('Software', '%s (default), %s, %s, %s'
         % (C('dnsmasq'), C('udhcpd'), C('kea'), C('isc-dhcpd'))),
        ('Runs on (host)', 'the host that serves it, often the router %s'
         % C('h1')),
        ('VLAN (name)', 'the VLAN it serves; blank = the untagged network'),
        ('Range (first, last)', 'e.g. %s, %s' % (C('192.168.10.100'),
                                                 C('192.168.10.199'))),
        ('Lease (s)', 'e.g. 3600 (staff), 1800 (guest)'),
        ('Gateway / DNS servers', 'blank gateway = the VLAN gateway'),
        ('Static leases', 'one per line: %s' % C('MAC = IP')),
    ])]
    s += check(['sta1 ip -br -4 addr              # an address from the range'])

    s += [recipe('shield', 'G. Firewalls, banned IPs and whitelists',
                 'iptables rules on any host (usually the router).')]
    s += steps([
        '%s, tab %s, %s:' % (k('Network settings...'), k('Firewalls'),
                             k('Add')),
    ])
    s += [fields([
        ('Device', 'the host that filters, e.g. %s' % C('h1')),
        ('Default policy', '%s or %s (what happens when no rule matches)'
         % (C('accept'), C('drop'))),
        ('Rules (first match wins)', 'each rule: %s (accept, drop, reject), '
         '%s and %s (CIDR, node name, %s or %s), %s (any, tcp, udp, icmp), '
         '%s (%s, %s, blank = any), comment'
         % (k('Action'), k('Source'), k('Destination'), C('vlan:&lt;name&gt;'),
            C('any'), k('Protocol'), k('Port(s)'), C('53'), C('1000-2000'))),
        ('Banned IPs / CIDRs', 'always dropped'),
        ('Allowed only (whitelist)', 'not empty = everything else is '
                                     'dropped'),
    ])]
    s += [P('Example: %s, source %s, destination %s: guests never reach '
            'staff. Live, %s / %s (viewer add-ons or the API) change the '
            'lists without restarting.' % (C('drop'), C('vlan:guest'),
                                           C('vlan:staff'), C('ban_ip'),
                                           C('allow_ip')), 'body')]
    s += check(['h1 iptables -S WIM-FW             # the rules applied',
                'sta3 ping -c 3 192.168.10.100    # guest to staff: refused'])

    s += [recipe('lock', 'H. WPA2 / WPA3-Enterprise (internal EAP)',
                 'A login per person (802.1X): the AP checks it with its own '
                 'EAP server.')]
    s += steps([
        '%s, tab %s, %s: Name %s, Service %s, Account database %s (local, '
        'not in Git).' % (k('Network settings...'), k('Auth services'),
                          k('Add'), C('corp'), C('internal'),
                          C('auth/auth.json')),
        'Tab %s: add accounts (Identity %s, Password, attributes such as '
        '%s, %s). Add an access rule that allows them (recipe J).'
        % (k('Accounts'), C('alice@corp.test'), C('level = 3'),
           C('department = sales')),
        'Each AP, tab %s: Security %s or %s, Auth service %s, EAP method %s '
        '(or %s, %s).' % (k('SSIDs'), C('wpa2-enterprise'),
                          C('wpa3-enterprise'), C('corp'), C('peap'),
                          C('ttls'), C('tls')),
        'Each station, tab %s: SSID, Identity and Password of its account.'
        % k('Credentials'),
        '%s checks that every enterprise SSID has an auth service.'
        % k('Check'),
    ])
    s += check(['sta1 iw dev sta1-wlan0 link      # connected = login accepted',
                'sta1 ip -br -4 addr'])

    s += [recipe('settings', 'I. Enterprise with FreeRADIUS',
                 'The same logins checked by a RADIUS server on a host, as '
                 'in a real company.')]
    s += steps([
        'Install FreeRADIUS on the machine (%s does).' % C('install_deps.sh'),
        'Tab %s: Service %s, %s = the host that runs it (e.g. %s), '
        'Account database as in recipe H.' % (k('Auth services'),
                                              C('freeradius'),
                                              k('RADIUS host'), C('h1')),
        '%s: the name of an environment variable (default %s) holding the '
        'shared secret. Set it before Simulate; if it is not set, a random '
        'secret is made for the run. The secret itself is never saved.'
        % (k('Secret env variable'), C('RADIUS_SECRET')),
        'SSIDs and stations exactly as in recipe H. Each login is decided '
        'by the account database at that moment: change an account and %s '
        '(API) applies it without restarting.' % C('auth_reload()'),
    ])
    s += check(['sta1 iw dev sta1-wlan0 link',
                'sudo python3 tests/checks/run_all.py    # EAP + RADIUS '
                'accept / refuse'])

    s += [recipe('tree', 'J. Accounts and access rules (VLAN by user)',
                 'Who may use which SSID, and which VLAN they land in.')]
    s += steps([
        'Tab %s, %s: the first rule that matches decides.'
        % (k('Accounts'), k('Access rules')),
    ])
    s += [fields([
        ('Name', 'e.g. %s' % C('managers')),
        ('All of', 'one condition per line, all must hold: %s'
         % C('level &gt;= 3')),
        ('Any of', 'at least one must hold'),
        ('SSIDs', 'where the rule applies, e.g. %s' % C('Corp-Staff')),
        ('VLAN (name)', 'the VLAN the user is put in, e.g. %s'
         % C('staff')),
        ('Allow', 'untick for a rule that refuses'),
    ])]
    s += [P('Operators: %s. A missing attribute makes the condition false.'
            % C('== != &gt; &gt;= &lt; &lt;= in not_in contains matches'),
            'body')]

    s += [recipe('wall', 'K. A guest network that cannot reach staff',
                 'Recipes B, C, F and G together.')]
    s += steps([
        'VLAN %s (20, %s, DHCP %s, SSIDs %s, %s ticked).'
        % (C('guest'), C('192.168.20.0/24'), C('dhcp-guest'),
           C('Corp-Guest'), k('Isolate clients')),
        'SSID %s on every AP: Security %s, a passphrase, VLAN %s.'
        % (C('Corp-Guest'), C('wpa3-sae'), C('guest')),
        'Firewall on the router: %s from %s to %s.'
        % (C('drop'), C('vlan:guest'), C('vlan:staff')),
    ])

    s += [recipe('clock', 'L. Moving stations, roaming, day and night',
                 'Realistic movement and time of day.')]
    s += steps([
        'Tab %s, %s: Station, Speed (m/s), Play (%s, %s, %s, %s, %s), '
        'waypoints (X, Y, Z, pause, leave at). %s plans paths that never '
        'cross walls.' % (k('Routines'), k('Add'), C('start'), C('after'),
                          C('loop'), C('clock'), C('manual'),
                          k('Plan around walls')),
        'Tab %s: turn the clock on, set the start time and speed; routines '
        'with Play = %s start at their time.' % (k('Day / night'),
                                                C('clock')),
        'Roaming: give the APs the same SSIDs (recipe B) and let a routine '
        'walk a station between them; the viewer\'s %s times each hand-off.'
        % k('Tools &gt; Roaming test'),
    ])
    s += [Spacer(1, 4 * mm)]

    # ------------------------------------------------------ simulation --
    s += [P('3. In the simulation', 'h1')]
    s += [howto([
        ('check', 'Measure all',
         'Every station: association, signal, ping, TCP throughput, into a '
         'CSV in %s (for the AI classifier).' % C('src/top/data/results/')),
        ('wall', 'Wall cost',
         'Signal of every station with the walls, then with every wall at 0 '
         'dB.'),
        ('route', 'Roaming test',
         'Walks a station towards another AP and back; times each '
         'hand-off.'),
        ('select', 'Move devices live',
         'Drag a device: Mininet-WiFi moves it too. Double-click: live '
         'details; right-click: associate, terminal.'),
        ('bolt', 'Your own logic (add-ons)',
         '%s writes a script in %s that gets the simulator API: change '
         'channels and bands, move stations, %s / %s, %s, %s. Run it once or '
         'every %s seconds.' % (k('Tools &gt; Add-ons &gt; New...'),
                                C('src/top/addons/'), C('ban_ip'),
                                C('allow_ip'), C('auth_reload'),
                                C('heatmap_load'), C('EVERY_S'))),
    ])]
    s += [Preformatted(
        "NAME = 'Ban noisy guests'\n"
        "EVERY_S = 10\n\n"
        "def run(sim, log):\n"
        "    for ip in suspicious(sim):          # your detection\n"
        "        sim.ban_ip(device='h1', ip=ip)\n"
        "        log('banned %s' % ip)", S['code'])]
    s.append(PageBreak())
    s += [P('4. Keys', 'h1')]
    s += [keys([
        ('Editor', 'L link, W wall, I inspector, D devices, P picture, Del '
                   'delete, Esc select; T top, 3 3D, F fit; Ctrl+S save, '
                   'Ctrl+Z / Ctrl+Y undo / redo, Ctrl+E export, Ctrl+K '
                   'search and requests ("add 3 stations", "connect sta1 to '
                   'ap2"), F1 all controls'),
        ('Viewer', 'D devices, C command line, S sphere, A animation, W '
                   'walls, P pictures, K packets; arrows / + / - / Home '
                   'navigate; Ctrl+K, F1'),
    ], widths=(20 * mm, None))]
    s += [P('5. When something goes wrong', 'h1')]
    s += [keys([
        ('Station does not connect', 'Check: same SSID and security on AP '
         'and station, passphrase, account and access rule (enterprise), '
         'AP range, walls in between: %s.' % C('sta1 iw dev sta1-wlan0 '
                                               'link')),
        ('No address', 'The VLAN names a DHCP server, the server runs on a '
         'host cabled with that VLAN (trunk), the range is in the subnet.'),
        ('Cannot reach another VLAN', 'Router set in both VLANs, router '
         'cabled as trunk, firewall rules (%s).' % C('h1 iptables -S '
                                                     'WIM-FW')),
        ('Enterprise refuses everyone', 'An access rule must allow the '
         'account on that SSID; first match decides; default refuses.'),
        ('Simulation stuck', 'Launcher: Clean up now; System check (F1).'),
    ], widths=(44 * mm, None))]
    return s


def main():
    doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=18 * mm,
                            rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=15 * mm,
                            title='Wi-Fi Intelligent Mininet - user guide',
                            author='Wi-Fi Intelligent Mininet')
    doc.build(story(), onFirstPage=on_page, onLaterPages=on_page)
    print('wrote', OUT)


if __name__ == '__main__':
    main()
