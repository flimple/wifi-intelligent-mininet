"""Refonte du 2026-12-03 (soir) : dossier Architecture (choix de Mininet-WiFi,
application de configuration, topologie, protocoles), dossier IA (plans A et
B de l'itinérance, entraînement des modèles) et dossier QoS mesurée.

Même règle que build_dossiers.py : aucun chiffre inventé. Les valeurs
viennent du code, de docs/rapport/results.json, de
docs/rapport/data/roaming-20261203.json (mesures du 2026-12-03) ou d'un
fichier de docs/rapport/qos_measure.py.
"""
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RAP = os.path.dirname(HERE)
ROOT = os.path.normpath(os.path.join(RAP, '..', '..'))
FIG = os.path.join(RAP, 'figures')
DATA = os.path.join(RAP, 'data')
sys.path.insert(0, HERE)
sys.path.insert(0, RAP)
from docgen import Doc  # noqa: E402

BLUE, ORANGE, AQUA, YELLOW, VIOLET = '#257de0', '#f47230', '#00b894', '#f2a600', '#6a4ce2'
INK, INK2, GRID = '#191919', '#666666', '#e6e6e6'


def f(p):
    return os.path.join(FIG, p)


def roaming():
    with open(os.path.join(DATA, 'roaming-20261203.json')) as fh:
        return json.load(fh)


def lines(rel):
    with open(os.path.join(ROOT, rel)) as fh:
        return sum(1 for _ in fh)


# ================================================================ figures ====
def _plt():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.size': 9, 'axes.edgecolor': '#999999', 'axes.labelcolor': INK,
                         'xtick.color': INK2, 'ytick.color': INK2, 'axes.spines.top': False,
                         'axes.spines.right': False, 'axes.grid': True, 'grid.color': GRID,
                         'grid.linewidth': 0.8, 'axes.axisbelow': True})
    return plt


def _save(fig, name):
    fig.savefig(f(name), dpi=180, bbox_inches='tight', facecolor='white')
    import matplotlib.pyplot as plt
    plt.close(fig)


def _diagram_kit(plt):
    from matplotlib.patches import FancyBboxPatch
    C = {'net': '#dbeafe', 'sec': '#fde2d4', 'wifi': '#d1f5ec', 'srv': '#fdf0c9', 'ai': '#e8e2fb', 'ui': '#eeeeee'}
    E = {'net': BLUE, 'sec': ORANGE, 'wifi': '#00a888', 'srv': '#d28e05', 'ai': VIOLET, 'ui': '#888888'}

    def box(ax, x, y, w, h, text, kind='net', fs=8, bold=False):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.02,rounding_size=0.12',
                                    fc=C[kind], ec=E[kind], lw=1.3))
        ax.text(x + w / 2, y + h / 2, text, ha='center', va='center', fontsize=fs, color=INK,
                fontweight='bold' if bold else 'normal', linespacing=1.25)

    def arrow(ax, a, b, text='', style='-|>', ls='-', fs=7, off=(0, 0), color=INK2):
        ax.annotate('', xy=b, xytext=a, arrowprops=dict(arrowstyle=style, color=color, lw=1.2, ls=ls,
                                                        shrinkA=2, shrinkB=2))
        if text:
            ax.text((a[0] + b[0]) / 2 + off[0], (a[1] + b[1]) / 2 + off[1], text, fontsize=fs, color=INK2,
                    ha='center', va='center', bbox=dict(fc='white', ec='none', pad=0.6))

    def canvas(w, h):
        fig, ax = plt.subplots(figsize=(w, h))
        ax.set_xlim(0, w * 1.6)
        ax.set_ylim(0, h * 1.6)
        ax.axis('off')
        ax.grid(False)
        return fig, ax
    return box, arrow, canvas


def figures():
    plt = _plt()
    box, arrow, canvas = _diagram_kit(plt)
    R = roaming()

    # -- chaîne de l'application : de l'éditeur au réseau émulé
    fig, ax = canvas(10, 6.2)
    box(ax, 0.2, 7.6, 3.6, 1.9, 'Éditeur (Tkinter)\ncustom_edit.py\nplan, murs, AP, SSID,\nVLAN, pare-feu, trajets', 'ui', fs=7.5)
    box(ax, 4.6, 7.6, 3.4, 1.9, 'Topologie JSON\nnormalisée\n(format v2,\nmigration des anciens)', 'srv', fs=7.5)
    box(ax, 8.8, 7.6, 3.2, 1.9, 'Script .py\nautonome\nscript_from_normalized', 'srv', fs=7.5)
    box(ax, 12.6, 7.6, 3.2, 1.9, 'Lanceur\nlauncher.py\n→ main.py', 'ui', fs=7.5)
    arrow(ax, (3.8, 8.55), (4.6, 8.55), 'enregistre')
    arrow(ax, (8.0, 8.55), (8.8, 8.55), 'Export .py')
    box(ax, 0.2, 4.4, 5.2, 2.4, 'build_network (API Python)\nMininet_wifi(…) · addAccessPoint\naddStation · addHost · addSwitch\n'
        'setPropagationModel · addLink\nconfigureNodes · build · start', 'net', fs=7.3)
    arrow(ax, (6.3, 7.6), (3.0, 6.8), 'main.py : load_normalized', fs=6.5)
    arrow(ax, (14.2, 7.6), (13.0, 6.8), 'démarre', fs=6.5)
    box(ax, 6.0, 4.4, 4.6, 2.4, 'Mininet-WiFi (noyau Linux)\nespaces de noms · veth\nmac80211_hwsim · wmediumd\nOpen vSwitch', 'ui', fs=7.3)
    arrow(ax, (5.4, 5.6), (6.0, 5.6))
    box(ax, 11.2, 4.4, 4.6, 2.4, 'NetConfig (custom_gui)\nhostapd · wpa_supplicant\nFreeRADIUS · dnsmasq\niptables · flux OVS · udev', 'sec', fs=7.3)
    arrow(ax, (10.6, 5.6), (11.2, 5.6), 'configure', off=(0, 0.45))
    box(ax, 0.2, 0.8, 4.6, 2.6, 'Validator\nAP prêts · association\nIPv4 · passerelle · pings\nverdicts du pare-feu', 'sec', fs=7.3)
    box(ax, 5.6, 0.8, 4.8, 2.6, 'Viewer 3D (PyOpenGL)\nmesures · cartes · routines\nsimulateur en direct', 'ui', fs=7.3)
    box(ax, 11.2, 0.8, 4.6, 2.6, 'API JSON-RPC locale\n(clé par exécution)\n+ modules (importlib) :\nIntelligent Wi-Fi', 'ai', fs=7.3)
    for x in (2.5, 8.0, 13.5):
        arrow(ax, (x, 4.4), (x, 3.4))
    save = _save
    save(fig, 'rm_chaine_app.png')

    # -- pile protocolaire
    fig, ax = canvas(10, 5.4)
    rows = [('Application / services', 'HTTP (web1, DMZ) · API JSON-RPC sur TCP local · iperf3 · ICMP (validation)', 'srv'),
            ('Transport', 'TCP · UDP (DHCP 67/68, RADIUS 1812, DNS 53)', 'srv'),
            ('Réseau', 'IPv4 · routage inter-VLAN (r1) · NAT/PAT · iptables + conntrack · DMZ', 'sec'),
            ('Liaison filaire', 'Ethernet · 802.1Q (VLAN 10/20/30/40/50/60) · OVS NORMAL + règles OpenFlow', 'net'),
            ('Sécurité d\'accès', 'WPA2-PSK · 802.1X / EAP / RADIUS · 4-way handshake · 802.11r (FT)', 'sec'),
            ('Liaison sans fil', '802.11 a/g/n · BSS multiples par AP (3 SSID) · trames RRB 802.11r', 'wifi'),
            ('Physique (émulée)', 'mac80211_hwsim · wmediumd (interférences, PER) · log-distance + murs', 'wifi')]
    y = 7.6
    for name, protos, k in rows:
        box(ax, 0.3, y, 3.6, 0.95, name, k, fs=8, bold=True)
        box(ax, 4.2, y, 11.5, 0.95, protos, k, fs=7.6)
        y -= 1.12
    _save(fig, 'rm_pile.png')

    # -- plans A et B
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax in axs:
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 8)
        ax.axis('off')
        ax.grid(False)
    a, b = axs
    a.set_title('Plan A — distribué (retenu)', fontsize=10, color=INK)
    for i, x in enumerate((0.4, 3.6, 6.8)):
        box(a, x, 4.6, 2.8, 1.5, 'ap%d\nhostapd propre\nR0KH / R1KH' % (i + 1), 'wifi', fs=7.5)
        arrow(a, (x + 1.4, 4.6), (x + 1.4, 3.3), '', style='<|-|>')
    box(a, 0.4, 2.3, 9.2, 1.0, 'wimft0 : pont Linux + veth apN-ft (trames RRB 802.11r)', 'net', fs=7.5)
    box(a, 2.6, 0.2, 4.8, 1.3, 'FreeRADIUS : 1re connexion\nseulement (802.1X)', 'srv', fs=7.5)
    arrow(a, (5.0, 1.5), (5.0, 2.3), '', style='<|-|>')
    box(a, 3.4, 6.7, 3.2, 1.0, 'station (FT-EAP / FT-PSK)', 'ui', fs=7.5)
    arrow(a, (4.2, 6.7), (2.0, 6.1), '', style='-|>')
    arrow(a, (5.8, 6.7), (5.0, 6.1), 'itinérance', style='-|>', ls='--', off=(0.9, 0.1))
    b.set_title('Plan B — centralisé (étudié, non construit)', fontsize=10, color=INK)
    box(b, 1.5, 4.9, 7.0, 1.6, 'un seul processus hostapd\n« contrôleur » : 21 BSS, toutes les clés\n(PMKSA, OKC, FT internes)',
        'ai', fs=7.5)
    for i, x in enumerate((0.4, 3.6, 6.8)):
        box(b, x, 2.4, 2.8, 1.3, 'ap%d\nradios seulement' % (i + 1), 'wifi', fs=7.5)
        arrow(b, (5.0, 4.9), (x + 1.4, 3.7), '', style='-')
    box(b, 2.6, 0.2, 4.8, 1.3, 'FreeRADIUS : 1re connexion\nseulement (802.1X)', 'srv', fs=7.5)
    arrow(b, (5.0, 1.5), (5.0, 2.4), '', style='<|-|>')
    b.text(5.0, 7.3, 'une panne arrête tous les AP ; changement de canal = redémarrage commun',
           ha='center', fontsize=7.2, color=INK2)
    fig.tight_layout()
    _save(fig, 'rm_plans_ab.png')

    # -- séquence 802.11r (FT over-the-air)
    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 11)
    ax.axis('off')
    ax.grid(False)
    cols = [('Station', 1.0, 'wifi'), ('Nouvel AP (R1KH)', 4.2, 'wifi'), ('AP d\'origine (R0KH)', 7.4, 'wifi')]
    from matplotlib.patches import FancyBboxPatch
    for t, x, k in cols:
        ax.add_patch(FancyBboxPatch((x - 1.1, 9.8), 2.2, 0.9, boxstyle='round,pad=0.02', fc='#d1f5ec', ec='#00a888'))
        ax.text(x, 10.25, t, ha='center', va='center', fontsize=8)
        ax.plot([x, x], [0.3, 9.8], color='#bbb', lw=1, ls='--')
    steps = [(1.0, 4.2, 'Authentication (FT) : FTIE, MDIE, PMKR0Name'),
             (4.2, 7.4, 'RRB sur wimft0 : demande de PMK-R1'),
             (7.4, 4.2, 'RRB : PMK-R1 dérivée de la PMK-R0'),
             (4.2, 1.0, 'Authentication (FT) : ANonce, clés PTK prêtes'),
             (1.0, 4.2, 'Reassociation Request (MIC)'),
             (4.2, 1.0, 'Reassociation Response (GTK) : trafic repris')]
    y = 9.0
    for a_, b_, t in steps:
        ax.annotate('', xy=(b_, y), xytext=(a_, y), arrowprops=dict(arrowstyle='-|>', color=INK2, lw=1.1))
        ax.text((a_ + b_) / 2, y + 0.3, t, ha='center', fontsize=7.4, color=INK)
        y -= 1.4
    ax.text(5.0, 0.35, 'ni EAP ni RADIUS ni poignée de main en 4 temps : 0,6 à 0,8 s mesurés au lieu de 12,9 s',
            ha='center', fontsize=8, color=INK2)
    _save(fig, 'rm_ft_sequence.png')

    # -- entraînement des modèles
    fig, ax = canvas(10, 3.2)
    steps = [('Topologie\n(AP, murs,\npropagation)', 'srv'), ('Grille 2 m\nhors murs', 'net'),
             ('Pour chaque point\net chaque AP entendu :\n7 variables', 'net'),
             ('Étiquette :\nSINR → débit PHY × 0,6\n+ ombrage σ = 3 dB', 'sec'),
             ('2 forêts de 25 arbres\nrisque (Gini)\ndébit (variance)', 'ai'), ('JSON\nmodel_handoff\nmodel_throughput', 'srv')]
    x = 0.2
    for i, (t, k) in enumerate(steps):
        box(ax, x, 1.4, 2.42, 2.3, t, k, fs=7.2)
        if i:
            arrow(ax, (x - 0.25, 2.55), (x, 2.55))
        x += 2.67
    ax.text(8, 0.6, 'au premier lancement du module, en arrière-plan ; la règle simple décide en attendant',
            ha='center', fontsize=7.5, color=INK2)
    _save(fig, 'rm_entrainement.png')

    # -- avant / après (mesures)
    base, run = R['baseline_before_fixes'], R['run_06d022b0']
    ft = [j[2] for j in run['api_joins'] if j[3] == 'ft']
    panels = [('Temps de handoff (s)', base['handoff_s'], statistics.median(ft), '%.1f'),
              ('Pertes à l\'arrêt, pire station (%)', base['parked_loss_sta10_pct'], run['parked_loss_pct'], '%.0f'),
              ('Tests de validation en échec', base['validation']['fail'], run['validation']['fail'], '%d'),
              ('Attente au démarrage (s)', base['startup_wait_s'], run['startup_wait_s'], '%d')]
    fig, axs = plt.subplots(1, 4, figsize=(11, 2.9))
    for ax, (t, v0, v1, fm) in zip(axs, panels):
        bars = ax.bar(['avant', 'après'], [v0, v1], color=[ORANGE, BLUE], width=0.55, edgecolor='white', linewidth=2)
        for bb, v in zip(bars, (v0, v1)):
            ax.text(bb.get_x() + bb.get_width() / 2, v + max(v0, v1) * 0.03, fm % v, ha='center', fontsize=8.5, color=INK)
        ax.set_title(t, fontsize=8.5, color=INK)
        ax.set_ylim(0, max(v0, v1) * 1.2)
        ax.grid(axis='x', visible=False)
    fig.tight_layout()
    _save(fig, 'rm_avant_apres.png')

    # -- temps des 18 handoffs demandés par l'API
    fig, ax = plt.subplots(figsize=(9.5, 3.2))
    js = run['api_joins']
    col = {'ft': BLUE, 'from_disconnected': YELLOW, 'failed': ORANGE}
    lab = {'ft': '802.11r depuis connecté', 'from_disconnected': 'depuis déconnecté', 'failed': 'échec (fin d\'attente)'}
    seen = set()
    for i, (sta, ap, t, k) in enumerate(js, 1):
        ax.bar(i, t, color=col[k], width=0.7, edgecolor='white', linewidth=1.5,
               label=lab[k] if k not in seen else None)
        seen.add(k)
        ax.text(i, t + 0.4, ('%.1f' % t), ha='center', fontsize=6.8, color=INK)
    ax.axhline(base['handoff_s'], color=INK2, lw=1, ls='--')
    ax.text(len(js) + 0.6, base['handoff_s'] + 0.5, 'avant : %.1f s' % base['handoff_s'], fontsize=7.5, color=INK2, ha='right')
    ax.set_xticks(range(1, len(js) + 1))
    ax.set_xticklabels(['%s\n→%s' % (j[0], j[1]) for j in js], fontsize=6)
    ax.set_ylabel('secondes')
    ax.legend(fontsize=7.5, frameon=False, loc='upper left')
    ax.grid(axis='x', visible=False)
    _save(fig, 'rm_handoffs.png')

    # -- couverture selon la portée
    cv = R['coverage_vs_range']['rows']
    fig, ax = plt.subplots(figsize=(6.5, 3.0))
    xs = [r[0] for r in cv]
    ax.plot(xs, [r[1] for r in cv], color=BLUE, lw=2, marker='o', ms=6, label='points couverts')
    ax.plot(xs, [r[2] for r in cv], color=ORANGE, lw=2, marker='o', ms=6, label='points entendant ≥ 2 AP')
    for r in cv:
        ax.text(r[0], r[2] - 7, '%.1f' % r[2], ha='center', fontsize=7.5, color=INK)
    ax.axvline(15, color=INK2, lw=1, ls=':')
    ax.text(15.1, 20, 'retenu : 15 m', fontsize=7.5, color=INK2)
    ax.set_xlabel('portée des AP (m)')
    ax.set_ylabel('% des 624 points')
    ax.set_ylim(0, 108)
    ax.set_xticks(xs)
    ax.legend(fontsize=7.5, frameon=False, loc='lower right')
    _save(fig, 'rm_couverture.png')

    # -- stations en mouvement
    mv = run['moving_ping_120s']['rows']
    fig, ax = plt.subplots(figsize=(6.0, 2.6))
    bars = ax.barh([r[0] for r in mv][::-1], [r[1] for r in mv][::-1], color=BLUE, height=0.5)
    for bb, r in zip(bars, mv[::-1]):
        ax.text(bb.get_width() + 0.3, bb.get_y() + bb.get_height() / 2,
                '%.1f %% · %d trous · max %.1f s · %d déconnexion' % (r[1], r[2], r[3], r[4]),
                va='center', fontsize=7.5, color=INK)
    ax.set_xlim(0, 40)
    ax.set_xlabel('pertes de ping (%), 600 pings sur 120 s')
    ax.grid(axis='y', visible=False)
    _save(fig, 'rm_mobiles.png')

    # -- raisons des décisions de l'auto-pilote
    ap_ = run['autopilot']['by_reason']
    fig, ax = plt.subplots(figsize=(6.0, 2.2))
    ks = list(ap_)[::-1]
    bars = ax.barh(ks, [ap_[k] for k in ks], color=VIOLET, height=0.5)
    for bb, k in zip(bars, ks):
        ax.text(bb.get_width() + 0.2, bb.get_y() + bb.get_height() / 2, str(ap_[k]), va='center', fontsize=8, color=INK)
    ax.set_xlabel('décisions (19:57:51 → 20:03:10)')
    ax.grid(axis='y', visible=False)
    _save(fig, 'rm_autopilote.png')


def qos_figures(doc):
    import qos_measure as Q
    plt = _plt()
    stas = sorted(doc['ssid'], key=lambda n: (len(n), n))

    def med(s, k, fld):
        v = Q._vals(doc, s, k, fld)
        return (statistics.median(v), min(v), max(v)) if v else None
    out = {}
    # débit TCP par station (médiane, min-max)
    rows = [(s, med(s, 'throughput', 'tcp_mbps')) for s in stas]
    rows = [(s, m) for s, m in rows if m]
    if rows:
        fig, ax = plt.subplots(figsize=(8.5, 3.0))
        xs = range(len(rows))
        meds = [m[0] for _, m in rows]
        ax.bar(xs, meds, color=BLUE, width=0.6, edgecolor='white', linewidth=2)
        ax.errorbar(xs, meds, yerr=[[m[0] - m[1] for _, m in rows], [m[2] - m[0] for _, m in rows]],
                    fmt='none', ecolor=INK2, elinewidth=1, capsize=3)
        for x, (_, m) in zip(xs, rows):
            ax.text(x, m[2] + max(meds) * 0.03, '%.1f' % m[0], ha='center', fontsize=7.5, color=INK)
        ax.set_xticks(list(xs))
        ax.set_xticklabels(['%s\n%s' % (s, (doc['ssid'].get(s) or '').replace('Corp-', '')) for s, _ in rows], fontsize=7.5)
        ax.set_ylabel('TCP Mbit/s (médiane, min–max)')
        ax.grid(axis='x', visible=False)
        _save(fig, 'qos_tcp.png')
        out['tcp'] = 'qos_tcp.png'
    # RSSI vs débit : chaque mesure
    pts = []
    for m in doc['measures']:
        pass
    by_round = {}
    for m in doc['measures']:
        if isinstance(m.get('values'), dict) and m.get('kind') in ('rssi', 'throughput'):
            key = (m['device'], m.get('round'))
            fld = 'dbm' if m['kind'] == 'rssi' else 'tcp_mbps'
            v = m['values'].get(fld)
            if isinstance(v, (int, float)):
                by_round.setdefault(key, {})[m['kind']] = v
    pts = [(d['rssi'], d['throughput']) for d in by_round.values() if 'rssi' in d and 'throughput' in d]
    if len(pts) >= 3:
        fig, ax = plt.subplots(figsize=(6.0, 3.2))
        ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=34, color=BLUE, edgecolor='white', linewidth=1.5)
        ax.set_xlabel('RSSI mesuré (dBm)')
        ax.set_ylabel('TCP Mbit/s')
        _save(fig, 'qos_rssi_tcp.png')
        out['scatter'] = 'qos_rssi_tcp.png'
        out['n_scatter'] = len(pts)
    # RTT par station
    rows = [(s, med(s, 'ping', 'avg_ms')) for s in stas]
    rows = [(s, m) for s, m in rows if m]
    if rows:
        fig, ax = plt.subplots(figsize=(8.5, 2.8))
        xs = range(len(rows))
        meds = [m[0] for _, m in rows]
        ax.bar(xs, meds, color=AQUA, width=0.6, edgecolor='white', linewidth=2)
        ax.errorbar(xs, meds, yerr=[[m[0] - m[1] for _, m in rows], [m[2] - m[0] for _, m in rows]],
                    fmt='none', ecolor=INK2, elinewidth=1, capsize=3)
        top = max(meds) * 3
        ax.set_ylim(0, top)
        for x, (_, m) in zip(xs, rows):
            ax.text(x + 0.18, m[0] + top * 0.02, '%.1f' % m[0], ha='left', fontsize=7.5, color=INK)
            if m[2] > top:
                ax.text(x, top * 0.97, 'max %.0f ↑' % m[2], ha='center', va='top', fontsize=7, color=INK2)
        ax.set_xticks(list(xs))
        ax.set_xticklabels([s for s, _ in rows], fontsize=8)
        ax.set_ylabel('RTT moyen (ms)')
        ax.grid(axis='x', visible=False)
        _save(fig, 'qos_rtt.png')
        out['rtt'] = 'qos_rtt.png'
    return out


# ======================================================= 2. architecture ====
def architecture(commit, cover, matrix, endpoints):
    R = roaming()
    d = Doc('Architecture, outils et protocoles', 'Réseau Wi-Fi intelligent — Architecture et protocoles')
    d.cover('Dossier · Architecture', 'Architecture, outils et protocoles',
            'Pourquoi Mininet-WiFi, comment l\'application le pilote, et la topologie de bureau avec DMZ',
            cover + [('Topologie', 'connectivity-office-dmz (locale, hors Git)'),
                     ('Version du code', 'commit %s + corrections du 2026-12-03' % commit)], 'Décembre 2026')
    d.toc(levels='1-2')

    # ------------------------------------------------------------ Mininet
    d.h1('Pourquoi Mininet-WiFi', new_page=False)
    d.p('Le projet devait concevoir un réseau Wi-Fi d\'entreprise, le faire fonctionner, mesurer sa qualité de service '
        'et laisser une IA agir dessus pendant qu\'il tourne. Il fallait donc un réseau qui exécute les vrais logiciels '
        '(authentification, DHCP, pare-feu), qui se reconstruise à l\'identique à chaque essai, et qui se pilote par '
        'programme. Mininet-WiFi remplit ces trois conditions sur un seul ordinateur.', align='justify')
    d.table(['Critère', 'Mininet-WiFi', 'Simulateur à événements (ns-3, OMNeT++)', 'Émulateur filaire (GNS3, EVE-NG)',
             'Outil pédagogique (Packet Tracer)', 'Banc physique'], [
        ['Pile réseau', 'noyau Linux réel', 'modèles du simulateur', 'images réelles', 'modèle propriétaire', 'réelle'],
        ['Wi-Fi 802.11', 'mac80211_hwsim + wmediumd', 'modèles détaillés', 'peu ou pas', 'simplifié', 'réel'],
        ['hostapd, wpa_supplicant, FreeRADIUS, dnsmasq, iptables', 'tels quels', 'non', 'dans des VM', 'non', 'oui'],
        ['Pilotage par programme', 'API Python native', 'C++ / scripts', 'API REST', 'limité', 'scripts SSH'],
        ['Mobilité, propagation, murs', 'intégrées', 'intégrées', 'non', 'limitées', 'à mesurer sur place'],
        ['Reproductible, coût', 'oui, gratuit', 'oui, gratuit', 'oui, gratuit', 'oui, gratuit', 'non, matériel'],
    ], 'Comparaison des approches (critères qui ont guidé le choix)', [3.4, 2.6, 2.8, 2.6, 2.6, 2.6], size=7.5)
    d.bullets([('Les vrais logiciels :', 'chaque station lance wpa_supplicant, chaque AP hostapd, le RADIUS est '
                'FreeRADIUS et le routeur un noyau Linux avec iptables. Les erreurs rencontrées (NetworkManager qui '
                'reprend des interfaces, perte de trames dans wmediumd, échec de clés 802.11r) sont celles d\'un vrai '
                'réseau ; les corriger a produit des solutions transposables.'),
               ('Reproductible :', 'une topologie JSON redonne exactement le même réseau ; avant et après chaque '
                'correction, les mêmes tests de validation ont été rejoués (161 puis 180 réussis).'),
               ('Programmable :', 'Mininet-WiFi est une bibliothèque Python. Le réseau entier est un objet que '
                'l\'application construit, modifie et mesure, et que l\'IA commande à travers une API.'),
               ('Limites assumées :', 'les temps radio ne sont pas ceux d\'un matériel réel, la propagation est un '
                'modèle ; les comparaisons portent donc sur des écarts mesurés dans le même environnement.')])

    d.h1('Mininet-WiFi comme bibliothèque : l\'application de configuration')
    d.p('Avec Mininet-WiFi, une topologie est un programme Python : on crée un objet Mininet_wifi, on y ajoute AP, '
        'stations, hôtes et liens, puis on le démarre. Plutôt que d\'écrire un script par réseau, nous avons construit '
        'une application qui produit et exécute ces appels à partir d\'un modèle de données. Le même modèle sert à '
        'dessiner, à vérifier, à exporter un script et à piloter le réseau en marche.', align='justify')
    d.figure(f('rm_chaine_app.png'), 'De l\'éditeur au réseau émulé : la chaîne de l\'application', 16.5)
    d.h2('Lire et écrire du Python')
    d.bullets([('Construire directement :', '`build_network` (custom_edit.py) appelle l\'API Python de Mininet-WiFi '
                '(Mininet_wifi, addAccessPoint, addStation, addHost, addSwitch, setPropagationModel, addLink, build, '
                'start) à partir du JSON normalisé ; les paramètres sont vérifiés avant de créer quoi que ce soit.'),
               ('Exporter un script :', '`script_from_normalized` écrit un fichier .py autonome équivalent ; les fonctions '
                'd\'atténuation des murs y sont recopiées depuis leur source avec `inspect.getsource`. Le réseau peut '
                'ainsi être rejoué sans l\'application.'),
               ('Charger des modules :', 'le simulateur charge des modules Python (`importlib`), comme le module '
                'Intelligent Wi-Fi, qui ajoutent un panneau au viewer et parlent au réseau par l\'API.'),
               ('Exposer des fonctions :', 'l\'API JSON-RPC appelle des méthodes Python ; `inspect.signature` vérifie '
                'les paramètres de chaque requête avant l\'appel.'),
               ('Lire les saisies :', 'les champs « clé = valeur » de l\'éditeur sont lus avec `ast.literal_eval` : '
                'des valeurs Python, jamais du code exécuté.')])
    d.h2('Bibliothèques et outils')
    d.table(['Bibliothèque / outil', 'Rôle dans l\'application'], [
        ['mn_wifi, mininet', 'construction du réseau, nœuds, liens, propagation, mobilité, CLI'],
        ['tkinter (ttk)', 'interface : lanceur, éditeur, fenêtres de réglage, panneaux des modules'],
        ['PyOpenGL + pyopengltk', 'viewer 3D en direct (AP, stations, portées, trajets, liens)'],
        ['Pillow (PIL)', 'plans d\'étage importés, captures, icônes'],
        ['numpy', 'calculs des cartes (heatmaps) et de géométrie'],
        ['socket, threading, concurrent.futures', 'serveur API local, mesures en parallèle sans bloquer l\'interface'],
        ['ipaddress, secrets, hashlib', 'plans d\'adressage, clés par exécution (API, 802.11r), domaine de mobilité'],
        ['hostapd, wpa_supplicant, FreeRADIUS, dnsmasq', 'Wi-Fi sécurisé, 802.1X, DHCP (lancés et configurés par NetConfig)'],
        ['Open vSwitch, iproute2, iptables, iw', 'commutation 802.1Q, interfaces, pare-feu / NAT, état radio'],
        ['wmediumd (corrigé)', 'médium sans fil : interférences et pertes selon la position'],
        ['scikit-learn (facultatif)', 'entraînement plus rapide des forêts ; sinon Python pur (src/ai/forest.py)']],
        'Bibliothèques Python et logiciels pilotés', [5.2, 11.4], size=8.5)
    d.table(['Fichier', 'Lignes', 'Rôle'], [
        ['src/top/launcher.py', str(lines('src/top/launcher.py')), 'choix de la topologie, éditeur, démarrage'],
        ['src/top/libs/custom_edit.py', str(lines('src/top/libs/custom_edit.py')), 'modèle de données, éditeur, build_network'],
        ['src/top/libs/custom_gui.py', str(lines('src/top/libs/custom_gui.py')), 'NetConfig, Validator, viewer, API, mesures'],
        ['src/top/main.py', str(lines('src/top/main.py')), 'chargement, construction, viewer + API'],
        ['src/wifi/intelligent_wifi.py', str(lines('src/wifi/intelligent_wifi.py')), 'module Intelligent Wi-Fi (auto-pilote)'],
        ['src/ai/planner.py, forest.py', '%d + %d' % (lines('src/ai/planner.py'), lines('src/ai/forest.py')),
         'jeux de données, forêts, cartes, placement, canaux']],
        'Taille des principaux fichiers (comptée sur le code actuel)', [5.4, 1.6, 9.6], size=8.5)

    # ------------------------------------------------------------ topologie
    d.h1('La topologie de bureau et ses choix')
    d.p('La topologie reproduit un bureau : 7 points d\'accès diffusant chacun trois SSID, 10 stations dont trois '
        'suivent un trajet, un commutateur s1, un routeur-pare-feu r1, un serveur interne h1, un serveur RADIUS, un '
        'serveur web en DMZ et un hôte qui joue Internet.', align='justify')
    d.figure(f('dz_topologie.png'), 'Topologie de bureau avec DMZ', 16.5)
    d.table(['Choix', 'Pourquoi', 'Ce qui le rend possible'], [
        ['3 SSID sur chaque AP', 'séparer employés, invités et administrateurs sans multiplier les AP',
         'BSS multiples de hostapd ; un BSSID par SSID'],
        ['Un VLAN par SSID', 'isoler les populations et filtrer entre elles sur r1', '802.1Q, ports access des ponts OVS'],
        ['WPA2-Enterprise (Staff, Admin)', 'un compte par personne, révocable, clés propres à chaque session',
         '802.1X, EAP (PEAP/TTLS), RADIUS'],
        ['WPA2-PSK (Guest)', 'accès simple pour les visiteurs', 'PSK + poignée de main en 4 temps'],
        ['Isolation des invités', 'un invité ne voit pas les autres', 'ap_isolate + règles OpenFlow sur OVS'],
        ['VLAN de gestion 50', 'administrer AP et commutateur hors des VLAN clients', 'ports internes OVS, arp_ignore'],
        ['DMZ (VLAN 60)', 'exposer web1 sans ouvrir le réseau interne', 'iptables : WIM-DMZ, DNAT 80/443'],
        ['PAT vers Internet', 'une seule adresse publique pour tout le site', 'NAT MASQUERADE / SNAT sur r1-wan'],
        ['Pare-feu par défaut « drop »', 'tout ce qui n\'est pas autorisé est bloqué', 'iptables + suivi de connexions'],
        ['802.11r sur tous les SSID', 'changer d\'AP sans couper les flux', 'FT-EAP / FT-PSK, trames RRB sur wimft0'],
        ['Portée 15 m, ap6 en canal 44', 'couvrir 100 % des trajets avec recouvrement pour l\'itinérance',
         'mesure de couverture (figure suivante)']],
        'Choix de conception, raison et mécanisme', [3.6, 6.4, 6.6], size=8)
    cv = R['coverage_vs_range']['rows']
    d.figure(f('rm_couverture.png'), 'Couverture et recouvrement selon la portée, calculés sur les %s points des '
             'trajets' % '624', 12)
    d.table(['Portée', 'Points couverts', 'Points entendant au moins 2 AP'],
            [['%d m' % r[0], '%.1f %%' % r[1], '%.1f %%' % r[2]] for r in cv],
            'Couverture selon la portée des AP', [3.0, 5.0, 8.6], size=9)
    d.p('À 10 m, 14,3 % des points seulement entendent deux AP : une station en mouvement perd son AP avant d\'en '
        'entendre un autre. À 15 m, tous les points sont couverts et 80,6 % ont un second AP. Au-delà, le gain est '
        'faible et les AP d\'un même canal se gênent davantage : ap1 et ap6 étaient tous deux en canal 36 à 11,8 m '
        'l\'un de l\'autre, d\'où le passage d\'ap6 en canal 44.', align='justify')

    d.h1('Plan d\'adressage')
    d.table(['VLAN', 'Usage', 'Sous-réseau', 'Passerelle (r1)', 'Membres', 'Adressage'], [
        ['10', 'staff', '192.168.10.0/24', '192.168.10.1', 'Corp-Staff : sta1, 3, 6–10', 'DHCP (r1-lan.10)'],
        ['20', 'guest', '192.168.20.0/24', '192.168.20.1', 'Corp-Guest : sta2, sta4', 'DHCP (r1-lan.20)'],
        ['30', 'serveurs', '192.168.30.0/24', '192.168.30.1', 'h1 .10, h_radius .20', 'statique'],
        ['40', 'admin', '192.168.40.0/24', '192.168.40.1', 'Corp-Admin : sta5', 'DHCP (r1-lan.40)'],
        ['50', 'gestion', '192.168.50.0/24', '192.168.50.1', 'ap1–ap7 .101–.107, s1 .110', 'statique'],
        ['60', 'DMZ', '192.168.60.0/24', '192.168.60.1', 'web1 .10', 'statique'],
        ['—', 'WAN', '192.0.2.0/24', '—', 'r1-wan .1, hwan .2', 'statique (TEST-NET-1)'],
        ['—', 'RADIUS', '10.254.254.1 ↔ .2', '—', 'hostapd ↔ FreeRADIUS', 'veth'],
        ['—', '802.11r', 'pont wimft0 (sans IP)', '—', 'apN-ft (veth) de chaque AP', 'couche 2']],
        'Plan d\'adressage', [1.1, 1.8, 3.0, 2.6, 4.4, 3.7], size=8)

    # ------------------------------------------------------------ protocoles
    d.h1('Les protocoles et leur fonctionnement')
    d.figure(f('rm_pile.png'), 'Protocoles utilisés, couche par couche', 16)
    d.table(['Protocole', 'Où', 'À quoi il sert ici'], [
        ['802.11 a/g/n', 'radios hwsim des AP et stations', 'association, trames de données, 3 BSS par AP'],
        ['802.11r (FT)', 'hostapd, wpa_supplicant, wimft0', 'itinérance en ~0,7 s sans refaire l\'authentification'],
        ['802.1X / EAP', 'station ↔ AP', 'authentification par compte (Staff, Admin)'],
        ['RADIUS (UDP 1812)', 'AP ↔ FreeRADIUS (veth)', 'vérifier le compte, fournir la clé maîtresse'],
        ['4-way handshake (WPA2)', 'station ↔ AP', 'clés de session PTK et de groupe GTK'],
        ['802.1Q', 'trunks AP–s1–r1', 'transporter les 6 VLAN sur un même câble'],
        ['OpenFlow (OVS)', 'ponts des AP, s1', 'isolation des invités (règles de priorité 64500/64600)'],
        ['DHCP', 'dnsmasq sur r1', 'adresses des stations Wi-Fi, par VLAN'],
        ['ARP, IPv4, ICMP', 'partout', 'résolution, routage, tests de validation'],
        ['NAT / PAT', 'r1-wan', 'sortie vers Internet avec 192.0.2.1 ; redirections 80/443 vers web1'],
        ['iptables + conntrack', 'r1', 'pare-feu à états, DMZ, listes de bannissement'],
        ['HTTP', 'web1', 'service exposé en DMZ'],
        ['Netlink (genl hwsim)', 'noyau ↔ wmediumd', 'transport des trames radio émulées'],
        ['JSON-RPC sur TCP local', 'simulateur ↔ modules', 'mesures et commandes (IA, scripts de mesure)']],
        'Protocoles, emplacement et rôle', [3.6, 4.6, 8.4], size=8)
    d.h2('Connexion d\'une station : 802.11, 802.1X, RADIUS, clés, DHCP')
    d.figure(f('dz_sequence.png'), 'Connexion d\'une station Corp-Staff', 15.5)
    d.p('L\'AP (hostapd) joue l\'authentificateur : il relaie EAP entre la station et FreeRADIUS. FreeRADIUS valide le '
        'compte et renvoie la clé maîtresse (PMK) ; la poignée de main en 4 temps dérive alors les clés de session. Pour '
        'Corp-Guest, la PMK vient de la phrase de passe et seule la poignée de main a lieu. La station demande ensuite '
        'son adresse en DHCP ; l\'AP place ses trames dans le VLAN du SSID, r1 répond sur la sous-interface de ce VLAN.',
        align='justify')
    d.h2('Itinérance rapide : 802.11r')
    d.figure(f('rm_ft_sequence.png'), 'Itinérance 802.11r sur le réseau : clés transmises entre AP par wimft0', 15.5)
    d.bullets([('Hiérarchie de clés :', 'à la première connexion, l\'AP d\'origine (R0KH) garde une PMK-R0 ; chaque AP '
                'du même domaine de mobilité (R1KH) peut en recevoir une PMK-R1.'),
               ('Domaine de mobilité :', 'un par SSID, identique sur les 7 AP (calculé à partir du nom du SSID).'),
               ('Transport entre AP :', 'les trames RRB passent sur un pont Linux dédié, wimft0, relié à chaque AP par une '
                'veth apN-ft. Les trunks OVS ne transportent que des trames étiquetées et ne pouvaient pas servir.'),
               ('Compatibilité :', '`WPA-EAP FT-EAP` et `WPA-PSK FT-PSK` : une station sans 802.11r se connecte comme '
                'avant. Pour Guest, `ft_psk_generate_local` calcule les clés sur place.'),
               ('Résultat mesuré :', '15 itinérances 802.11r entre 0,6 et 0,8 s le 2026-12-03, contre 12,9 s avant.')])
    d.h2('Routage, NAT et filtrage sur r1')
    d.bullets([('Routeur sur un bras :', 'une sous-interface par VLAN sur le trunk ; r1 route entre elles et vers r1-wan.'),
               ('PAT :', 'les réseaux internes sortent avec l\'adresse 192.0.2.1.'),
               ('Redirections :', 'TCP 80 et 443 arrivant sur r1-wan → web1.'),
               ('Ordre des chaînes :', 'listes de bannissement, NAT, DMZ, puis règles du pare-feu (défaut drop).')])
    d.figure(f('dz_filtrage.png'), 'Ordre des chaînes traversées sur r1', 15)
    rows, _ = matrix(True)
    names = [e[0].split(' ')[0] + '\n' + e[0].split(' ', 1)[1] if ' ' in e[0] else e[0] for e in endpoints]
    d.table(['De \\ vers'] + names, rows, 'Ping (ICMP) autorisé par la politique de r1, calculé par policy_verdict',
            [2.6] + [1.75] * len(endpoints), size=7.5)
    v = R['run_06d022b0']['validation']
    d.p('✓ : passe ; ✗ : bloqué. Ce tableau est calculé par le code du simulateur. La validation de l\'exécution du '
        '2026-12-03 (19:55) a donné %d tests réussis, %d bloqués comme la politique le veut, %d sans objet et %d échec.'
        % (v['pass'], v['blocked'], v['skip'], v['fail']), align='justify')

    d.h1('Limites de l\'architecture')
    d.bullets([('Point unique de défaillance :', 'un seul routeur, un seul commutateur, un seul pare-feu.'),
               ('Pas d\'IPv6, pas de marquage QoS', '(WMM / DSCP) : toutes les classes de trafic sont traitées pareil.'),
               ('WPA2 et PSK partagée', 'pour les invités ; WPA3 (SAE) est prévu dans le code (FT-SAE) mais non activé.'),
               ('Temps radio émulés :', 'les durées mesurées comparent des versions entre elles, pas un matériel réel.')])
    return d.save(os.path.join(RAP, 'Architecture_Topologie_Protocoles.docx'))


# ================================================================ 3. IA ====
def ia(commit, cover):
    R = roaming()
    run, base = R['run_06d022b0'], R['baseline_before_fixes']
    with open(os.path.join(RAP, 'results.json')) as fh:
        res = json.load(fh)
    d = Doc('Le Wi-Fi intelligent : itinérance et IA', 'Réseau Wi-Fi intelligent — Partie IA')
    d.cover('Dossier · Intelligence artificielle', 'Le Wi-Fi intelligent : itinérance et IA',
            'Deux plans d\'architecture, l\'entraînement des modèles, la décision en ligne et les résultats mesurés',
            cover + [('Version du code', 'commit %s + corrections du 2026-12-03' % commit)], 'Décembre 2026')
    d.toc(levels='1-2')

    d.h1('Objectif', new_page=False)
    d.p('Un « Wi-Fi intelligent » doit garder chaque utilisateur sur le point d\'accès qui le sert le mieux, y compris '
        'quand il se déplace, sans coupure perceptible. Cela demande deux choses distinctes :', align='justify')
    d.bullets([('Décider', 'quel AP est le meilleur pour chaque station, maintenant et quelques secondes plus tard : c\'est '
                'le rôle de l\'IA (module Intelligent Wi-Fi).'),
               ('Exécuter', 'le changement d\'AP assez vite pour qu\'il ne coupe pas les flux : c\'est le rôle de '
                'l\'architecture d\'itinérance (802.11r).')])
    d.p('Au début, la décision existait mais l\'exécution était lente : un handoff prenait %.1f s et certains échouaient '
        'après %d s. Deux plans d\'architecture ont été étudiés pour l\'exécution.' % (base['handoff_s'],
                                                                                  base['handoff_failed_after_s']),
        align='justify')

    d.h1('Deux plans pour l\'itinérance rapide')
    d.figure(f('rm_plans_ab.png'), 'Plan A (distribué) et plan B (centralisé)', 16.5)
    d.h2('Plan A : AP autonomes, clés échangées entre AP')
    d.p('Chaque AP garde son propre processus hostapd, comme des AP autonomes (OpenWrt, petits réseaux sans contrôleur). '
        'Avec 802.11r, l\'AP qui reçoit une station demande sa clé à l\'AP où elle s\'est authentifiée, par des trames RRB '
        'sur Ethernet. C\'est le modèle le plus fidèle à « un AP = un équipement ».', align='justify')
    d.h2('Plan B : un « contrôleur » qui garde toutes les clés')
    d.p('Les 7 AP et leurs 21 BSS sont servis par un seul processus hostapd, qui joue le rôle d\'un contrôleur WLAN '
        'd\'entreprise (Cisco WLC, Aruba Mobility Controller) : il connaît toutes les clés, et 802.11r ou OKC '
        'fonctionnent sans échange entre AP.', align='justify')
    d.h2('Comparaison et décision')
    d.table(['Critère', 'Plan A — distribué', 'Plan B — centralisé'], [
        ['Équivalent réel', 'AP autonomes (OpenWrt, UniFi)', 'contrôleur WLAN (Cisco, Aruba)'],
        ['Changement dans le simulateur', 'moyen : options hostapd + réseau wimft0', 'important : un hostapd commun, canaux'],
        ['Risque technique', 'échange RRB sur Open vSwitch non éprouvé', 'faible pour les clés'],
        ['Panne', 'limitée à un AP', 'un plantage arrête tous les AP'],
        ['Changement de canal', 'un AP redémarre seul', 'redémarrage commun à retravailler'],
        ['SSID couverts', 'tous (FT-EAP, FT-PSK)', 'tous (FT, OKC)'],
        ['Décision', 'retenu, construit et mesuré', 'gardé en réserve si A échouait']],
        'Plan A et plan B', [4.0, 6.3, 6.3], size=8.5)
    d.p('Le plan A a été essayé d\'abord parce qu\'il change moins le simulateur et garde les AP indépendants ; le plan B '
        'était la solution de repli. L\'obstacle prévu s\'est confirmé : les trunks Open vSwitch rejettent les trames '
        'non étiquetées, donc les trames RRB. Il a été levé par un réseau dédié (pont Linux wimft0 et une veth par AP), '
        'comme un réseau de gestion d\'AP réel. Le plan B n\'a donc pas été nécessaire.', align='justify')
    d.h2('Ce que le plan A a demandé')
    d.bullets([('APs :', '`WPA-EAP FT-EAP` / `WPA-PSK FT-PSK`, un domaine de mobilité par SSID, une clé partagée générée '
                'à chaque démarrage (fichiers 0600), R0KH/R1KH génériques, `bridge=apN-ft`.'),
               ('Stations :', 'elles demandent 802.11r quand le SSID l\'offre ; un journal wpa_supplicant par station.'),
               ('Handoff :', 'une station connectée fait un simple ROAM (plus de reconnexion ni de balayage d\'abord) ; '
                'chaque handoff écrit sa durée ou la cause de son échec.'),
               ('Corrections révélées par les mesures :', 'wmediumd perdait des trames (tampon netlink de 32 Ko '
                'saturé par les accusés de réception) ; la règle de portée déconnectait les stations, qui restaient '
                '%.1f s sans chercher. Les deux sont corrigés (tampon de 8 Mo sans accusés ; itinérance avant la '
                'rupture du lien).' % base['range_rule_idle_after_disconnect_s'])])
    d.h2('Résultats mesurés')
    d.figure(f('rm_avant_apres.png'), 'Avant et après les corrections du 2026-12-03 (mesures)', 16.5)
    ft = [j[2] for j in run['api_joins'] if j[3] == 'ft']
    d.figure(f('rm_handoffs.png'), 'Les %d handoffs demandés par l\'auto-pilote, exécution 06d022b0' % len(run['api_joins']), 16.5)
    fails = [j for j in run['api_joins'] if j[3] == 'failed']
    d.table(['Mesure', 'Avant', 'Après'], [
        ['Handoff (station connectée)', '%.1f s (coupure %.1f s)' % (base['handoff_s'], base['handoff_outage_s']),
         '%.1f s médiane, %.1f à %.1f s (%d mesures)' % (statistics.median(ft), min(ft), max(ft), len(ft))],
        ['Handoffs en échec', '1 sur 2 (après %d s)' % base['handoff_failed_after_s'],
         '%d sur %d (après ~28 s)' % (len(fails), len(run['api_joins']))],
        ['Pertes à l\'arrêt', '%d à %d %% (sta10 : %d %%)' % (tuple(base['parked_loss_pct_range']) +
                                                         (base['parked_loss_sta10_pct'],)), '0 %'],
        ['Tests de validation en échec', str(base['validation']['fail']), str(run['validation']['fail'])],
        ['Attente au démarrage', '%d s' % base['startup_wait_s'], '%d s' % run['startup_wait_s']],
        ['Itinérances déclenchées par la portée', 'déconnexion puis %.1f s sans recherche'
         % base['range_rule_idle_after_disconnect_s'],
         '%d avant rupture + %d hors portée, sans déconnexion' % (run['range_roams']['make_before_break'],
                                                                   run['range_roams']['already_out_of_range'])]],
        'Mesures avant / après', [5.0, 5.2, 6.4], size=8.5)
    d.p('Les deux échecs restants venaient d\'un conflit : l\'auto-pilote envoyait une station vers un AP où elle était '
        'déjà à plus de 85 % de la portée, et la règle de portée la renvoyait ailleurs pendant l\'opération. Le code a '
        'été corrigé après cette exécution (voir la décision en ligne) ; l\'effet reste à mesurer.', align='justify')

    d.h1('Comment nos modèles ont été entraînés')
    d.figure(f('rm_entrainement.png'), 'Chaîne d\'entraînement des deux modèles', 16.5)
    d.numbered(['**La topologie fournit le terrain** : positions, puissance et canal des AP, murs et leur atténuation, '
                'modèle de propagation.',
                '**On échantillonne la zone** : une grille de points (2 m dans le module, 1 m dans les expériences), '
                'sans les points situés dans les murs.',
                '**On calcule 7 variables par point et par AP entendu** (au-dessus de −92 dBm) : signal de cet AP, '
                'meilleur signal d\'un autre AP, pertes des murs, distance, nombre d\'AP audibles, interférence du même '
                'canal, bande 5 GHz. Une ligne par AP : le modèle apprend aussi ce qu\'un AP plus faible donnerait.',
                '**On étiquette** : le signal reçoit un bruit d\'ombrage gaussien (σ = 3 dB), le SINR est converti en '
                'débit PHY 802.11 (6 à 65 Mbit/s) puis multiplié par 0,6 (efficacité MAC/TCP). Un point est « mauvais » '
                'sous 10 Mbit/s.',
                '**On entraîne deux forêts aléatoires** de 25 arbres : risque de mauvais service (classification, '
                'Gini, profondeur 8) et débit (régression, variance, profondeur 10), feuilles de 3 exemples minimum, '
                '√7 variables par nœud.',
                '**On enregistre en JSON** (model_handoff.json, model_throughput.json) : charger un modèle ne peut pas '
                'exécuter de code, contrairement à pickle.'])
    d.table(['Variable', 'Définition'], [
        ['best_rssi_dbm', 'signal de l\'AP considéré (log-distance + murs)'],
        ['second_rssi_dbm', 'meilleur signal d\'un autre AP'],
        ['best_wall_db', 'pertes des murs entre l\'AP et le point'],
        ['best_distance_m', 'distance à l\'AP'],
        ['audible_aps', 'nombre d\'AP entendus à ≥ −82 dBm'],
        ['cochannel_dbm', 'puissance cumulée des AP du même canal (interférence)'],
        ['best_5ghz', '1 si l\'AP est en 5 GHz']], 'Les 7 variables d\'entrée', [4.0, 12.6], size=8.5)
    d.p('Le module entraîne ces modèles lui-même au premier lancement, en arrière-plan, sur la topologie de la '
        'simulation ; la règle simple (signal estimé avec hystérésis) décide en attendant. scikit-learn est utilisé s\'il '
        'est installé, sinon une implémentation en Python pur (src/ai/forest.py) donne le même format de modèle.',
        align='justify')
    d.h2('Évaluation hors ligne')
    sA = res['scenarios']['A_office_baseline']
    sB = res['scenarios']['B_office_degrade']
    d.table(['Scénario', 'Lignes d\'entraînement', 'Dont mauvaises', 'Lignes de test', 'Dont mauvaises'], [
        ['A — bureau de référence', str(sA['dataset']['train_rows']), str(sA['dataset']['train_poor']),
         str(sA['dataset']['test_rows']), str(sA['dataset']['test_poor'])],
        ['B — bureau dégradé', str(sB['dataset']['train_rows']), str(sB['dataset']['train_poor']),
         str(sB['dataset']['test_rows']), str(sB['dataset']['test_poor'])]],
        'Jeux de données des expériences (results.json, %s)' % res.get('generated', ''), [4.6, 3.2, 2.8, 3.0, 3.0], size=8.5)
    rows = []
    for k, v in sB['models'].items():
        rows.append([k, '%.3f' % v['accuracy'][0], '%.3f' % v['f1'][0], '%.3f' % v['auc'][0]])
    d.table(['Modèle (scénario B)', 'Exactitude', 'F1 (mauvais)', 'AUC'], rows,
            'Détection des zones mauvaises, points tenus à l\'écart, moyenne sur plusieurs graines', [7.0, 3.2, 3.2, 3.2],
            size=8.5)
    d.figure(f('B_office_degrade_models.png'), 'Comparaison des modèles, scénario B', 14)
    d.callout('Limite à garder en tête', 'Variables et étiquettes viennent du même modèle de propagation : la forêt '
              'apprend une formule plus un bruit. Les scores mesurent sa capacité à imiter ce modèle, pas la réalité. '
              'Le débit prédit plafonne à 65 × 0,6 = 39 Mbit/s, d\'où les nombreux « 39 Mbit/s » du journal.')

    d.h1('La décision en ligne')
    d.numbered(['**Photo** du réseau par l\'API : AP (position, portée, canal, SSID, clients), stations (position, AP, '
                'RSSI mesuré, SSID).',
                '**Calibration** : écart entre RSSI mesuré et modélisé sur l\'AP actuel (±10 dB au plus), appliqué aux '
                'autres AP.',
                '**Candidats** : AP qui diffusent un SSID de la station et dont elle est à moins de 80 % de la portée '
                '(TARGET_EDGE ; l\'AP actuel compte jusqu\'à 100 %).',
                '**Prédiction** par candidat, maintenant et 6 s plus tard sur le trajet : débit, risque, signal.',
                '**Partage** : débit × min(1, 3 / clients).',
                '**Décision** : non connectée → meilleur AP ; risque ≥ 0,5 → départ ; sinon gain ≥ 20 % et ≥ 3 Mbit/s.',
                '**Garde-fous** : pas de nouveau déplacement d\'une station dans les 10 s (SETTLE_S) ; 6 s laissées à '
                'wpa_supplicant pour se reconnecter seul (DOWN_GRACE_S) ; pas de retour vers l\'AP quitté avant 60 s '
                '(PINGPONG_S) ; attente croissante après un échec.',
                '**Exécution** : `force_connect` par l\'API, en 802.11r quand la station est connectée.'])
    d.figure(f('rm_autopilote.png'), 'Raisons des %d décisions de l\'auto-pilote (exécution 06d022b0)'
             % run['autopilot']['moves'], 12)
    d.h2('Coopération avec la règle de portée du simulateur')
    d.p('Le simulateur fait aussi partir une station qui dépasse 85 % de la portée de son AP, vers un AP du même SSID '
        'où elle est à moins de 70 % (« make before break », comme le balayage de fond des vrais clients). Les deux '
        'mécanismes se sont contredits pendant l\'exécution mesurée :', align='justify')
    mv = run['moving_ping_120s']['rows']
    d.table(['Station', 'Pertes de ping', 'Trous', 'Plus long trou', 'Déconnexions'],
            [[r[0], '%.1f %%' % r[1], str(r[2]), '%.1f s' % r[3], str(r[4])] for r in mv],
            'Stations en mouvement : 600 pings à 0,2 s sur 120 s', [3.0, 3.4, 2.6, 3.6, 4.0], size=8.5)
    d.figure(f('rm_mobiles.png'), 'Pertes des stations en mouvement', 12)
    d.p('Aucune déconnexion, mais sta1 perdait 17,8 % des pings en petits trous : l\'auto-pilote l\'envoyait vers ap5 où '
        'elle était déjà en bord de portée, et la règle la renvoyait vers ap3 (trois fois entre 19:57 et 20:02). '
        'Correction : l\'IA ne vise plus que des AP à moins de 80 % de leur portée, et la règle de portée laisse '
        'tranquille une station dont un handoff est en cours. À vérifier par une nouvelle mesure.', align='justify')

    d.h1('Critique et suites')
    d.bullets([('Données modélisées :', 'entraîner sur des mesures réelles (dataset_live : station promenée, iperf3) et '
                'comparer.'),
               ('Charge :', 'remplacer « 3 / clients » par le temps d\'antenne et les retransmissions mesurés.'),
               ('Seuils :', 'calibrer 10 Mbit/s, 20 %, 0,5 et les garde-fous sur les mesures.'),
               ('Pilotage standard :', 'suggérer le changement d\'AP par 802.11v (BSS Transition) plutôt que le forcer, '
                'comme les produits du marché.'),
               ('Preuve du gain :', 'mesurer la QoS auto-pilote coupé puis allumé, mêmes trajets (dossier QoS).')])
    return d.save(os.path.join(RAP, 'IA_Fonctionnement_Detaille.docx'))


# =============================================================== 4. QoS ====
NOTE_FR = {'run 06d022b0, 802.11r on, patched wmediumd, routines running (sta1-sta3 walk), auto-pilot on at the '
           'last report': 'exécution 06d022b0 ; 802.11r actif ; wmediumd corrigé ; sta1 à sta3 suivent leur trajet ; '
           'auto-pilote actif au dernier relevé'}


def fr(text):
    """Décimales à la française dans un texte déjà formaté."""
    import re
    return re.sub(r'(?<=\d)\.(?=\d)', ',', text)


def assoc_from_bssid(doc):
    """{station: 'apX/apY'} from the saved BSSIDs. The measure named only the
    AP of a station on its 1st SSID (bug fixed since); the BSSIDs are
    02:00:00:00:NN:kk with NN = 0x0a + AP number - 1. The rule is checked
    against every AP the measure did name; on a mismatch it is not used."""
    seen, ok = {}, True
    for m in doc['measures']:
        v = m.get('values')
        if m.get('kind') != 'association' or not isinstance(v, dict) or not v.get('bssid'):
            continue
        guess = 'ap%d' % (int(v['bssid'].split(':')[4], 16) - 0x0a + 1)
        if v.get('ap') and v['ap'] != guess:
            ok = False
        seen.setdefault(m['device'], [])
        name = v.get('ap') or guess
        if name not in seen[m['device']]:
            seen[m['device']].append(name)
    return dict((k, '/'.join(v)) for k, v in seen.items()) if ok else None


def qos_doc(path, cover):
    import qos_measure as Q
    R = roaming()
    run = R['run_06d022b0']
    with open(path) as fh:
        doc = json.load(fh)
    meta = doc['meta']
    figs = qos_figures(doc)
    d = Doc('Qualité de service mesurée', 'Réseau Wi-Fi intelligent — QoS mesurée')
    d.cover('Dossier · Mesures', 'Qualité de service mesurée',
            'Débit, latence, pertes, gigue et itinérance mesurés dans la simulation',
            cover + [('Mesures', '%s → %s' % (meta.get('started'), meta.get('finished'))),
                     ('Topologie', str(meta['simulation'].get('topology'))),
                     ('Version du code', 'commit %s + corrections du 2026-12-03' % meta.get('git_commit'))], 'Décembre 2026')
    d.toc(levels='1-2')
    d.h1('Protocole de mesure', new_page=False)
    d.p('Toutes les valeurs de ce dossier ont été mesurées dans la simulation en marche, à travers son API. Aucune '
        'valeur n\'est estimée ; une mesure en échec est montrée comme telle.', align='justify')
    d.table(['Élément', 'Valeur'], [
        ['Outil', 'docs/rapport/qos_measure.py (get_measures de l\'API)'],
        ['Cible du trafic', '%s : le trafic traverse AP, s1, r1 (pare-feu, NAT)' % meta['target']],
        ['Tours', '%d ; valeurs : médiane (min à max)' % meta['rounds']],
        ['Latence, pertes', '%d pings ICMP à 0,2 s' % meta['pings']],
        ['Débit', 'iperf3 TCP, %d s, station → cible' % meta['iperf_seconds']],
        ['Gigue', 'iperf3 UDP, %d s' % meta['iperf_seconds']],
        ['Ordre', 'une station à la fois : le débit est celui d\'une station seule'],
        ['Conditions', NOTE_FR.get(meta.get('note'), meta.get('note') or '(aucune)')]], 'Protocole', [4.0, 12.6],
        size=8.5)

    stas = sorted(doc['ssid'], key=lambda n: (len(n), n))
    d.h1('Résultats par station', new_page=False)
    amap = assoc_from_bssid(doc) or {}
    rows = [[s, (doc['ssid'].get(s) or '?').replace('Corp-', ''), amap.get(s) or Q._assoc(doc, s),
             Q._cell(Q._vals(doc, s, 'rssi', 'dbm'), '%.0f'), Q._cell(Q._vals(doc, s, 'ping', 'avg_ms'), '%.1f'),
             Q._cell(Q._vals(doc, s, 'packet_loss', 'pct'), '%.0f'), Q._cell(Q._vals(doc, s, 'throughput', 'tcp_mbps')),
             Q._cell(Q._vals(doc, s, 'jitter', 'ms'), '%.2f')] for s in stas]
    d.table(['Station', 'SSID', 'AP', 'RSSI dBm', 'RTT ms', 'Pertes %', 'TCP Mb/s', 'Gigue ms'], rows,
            'QoS mesurée par station', [1.4, 1.5, 2.0, 2.4, 2.4, 1.8, 2.8, 2.3], size=7)
    if amap:
        d.p('Colonne AP : AP du BSSID enregistré à chaque tour. L\'outil ne nommait que l\'AP d\'une station sur le '
            '1er SSID de cet AP (défaut corrigé depuis) ; pour les autres, l\'AP est déduit du BSSID '
            '(02:00:00:00:NN:kk, NN = 0x0a + numéro − 1), règle vérifiée sur tous les AP que l\'outil a nommés. '
            'Les 10 stations étaient associées à chaque tour.', size=8.5, align='justify')
    if 'tcp' in figs:
        d.figure(f(figs['tcp']), 'Débit TCP par station (médiane des tours, barres min–max)', 16)
    if 'rtt' in figs:
        d.figure(f(figs['rtt']), 'Latence moyenne vers %s par station' % meta['target'], 16)
    if 'scatter' in figs:
        d.figure(f(figs['scatter']), 'Débit TCP et RSSI mesurés dans le même tour (%d couples)' % figs['n_scatter'], 11)

    d.h1('Résultats par SSID', new_page=False)
    srows = []
    for ssid in sorted(set(v for v in doc['ssid'].values() if v)):
        g = [s for s in stas if doc['ssid'].get(s) == ssid]

        def pool(k, fld):
            return [v for s in g for v in Q._vals(doc, s, k, fld)]
        srows.append([ssid, str(len(g)), Q._cell(pool('ping', 'avg_ms'), '%.1f'), Q._cell(pool('packet_loss', 'pct'), '%.0f'),
                      Q._cell(pool('throughput', 'tcp_mbps')), Q._cell(pool('jitter', 'ms'), '%.2f')])
    d.table(['SSID', 'Stations', 'RTT ms', 'Pertes %', 'TCP Mb/s', 'Gigue ms'], srows, 'QoS mesurée par SSID',
            [3.0, 1.6, 3.0, 2.4, 3.4, 3.2], size=8)
    aps = sorted(set(m['device'] for m in doc['measures'] if m.get('kind') == 'airtime'), key=lambda n: (len(n), n))
    d.h1('Points d\'accès', new_page=False)
    d.table(['AP', 'Canal', 'Clients', 'Temps d\'antenne occupé %', 'Bruit dBm'],
            [[a, Q._cell(Q._vals(doc, a, 'channel', 'channel'), '%.0f'), Q._cell(Q._vals(doc, a, 'clients', 'count'), '%.0f'),
              Q._cell(Q._vals(doc, a, 'airtime', 'busy_pct')), Q._cell(Q._vals(doc, a, 'noise', 'dbm'))] for a in aps],
            'Mesures des AP', [2.0, 2.4, 2.4, 5.0, 4.8], size=8.5)

    d.h1('Itinérance et stabilité du lien', new_page=False)
    ft = [j[2] for j in run['api_joins'] if j[3] == 'ft']
    d.table(['Mesure (2026-12-03)', 'Valeur'], [
        ['Handoffs 802.11r (station connectée)', '%d, médiane %.1f s, de %.1f à %.1f s' % (len(ft), statistics.median(ft),
                                                                                         min(ft), max(ft))],
        ['Handoff depuis une station déconnectée', '6,3 s (1 mesure)'],
        ['Handoffs en échec', '2 sur %d (conflit IA / règle de portée, corrigé depuis)' % len(run['api_joins'])],
        ['Pertes des stations à l\'arrêt', '0 % (100 pings par station, après correction de wmediumd)'],
        ['Stations en mouvement (120 s)', ', '.join('%s %.1f %%' % (r[0], r[1]) for r in run['moving_ping_120s']['rows'])],
        ['Tests de validation', '%d réussis, %d échec' % (run['validation']['pass'], run['validation']['fail'])]],
        'Itinérance et pertes mesurées', [6.2, 10.4], size=8.5)
    d.figure(f('rm_handoffs.png'), 'Durée de chaque handoff demandé par l\'auto-pilote', 16)

    errs = [(s, Q._errors(doc, s)) for s in stas + aps]
    errs = [(s, e) for s, e in errs if e]
    if errs:
        d.h1('Mesures en échec', new_page=False)
        d.bullets(['%s — %s' % (s, line) for s, e in errs for line in e])

    d.h1('Lecture', new_page=False)
    tcp = [v for s in stas for v in Q._vals(doc, s, 'throughput', 'tcp_mbps')]
    rtt = [v for s in stas for v in Q._vals(doc, s, 'ping', 'avg_ms')]
    loss = [v for s in stas for v in Q._vals(doc, s, 'packet_loss', 'pct')]
    pts = []
    if tcp:
        pts.append(('Débit :', 'médiane %.1f Mbit/s sur %d mesures, de %.1f à %.1f.' % (
            statistics.median(tcp), len(tcp), min(tcp), max(tcp))))
    if rtt:
        pts.append(('Latence :', 'médiane %.1f ms, de %.1f à %.1f ms.' % (statistics.median(rtt), min(rtt), max(rtt))))
    if loss:
        pts.append(('Pertes :', '%d mesures sur %d sans aucune perte ; maximum %.0f %%.' % (
            sum(1 for v in loss if v == 0), len(loss), max(loss))))
    noise = set(Q._vals(doc, a, 'noise', 'dbm')[0] for a in aps if Q._vals(doc, a, 'noise', 'dbm'))
    busy = [v for a in aps for v in Q._vals(doc, a, 'airtime', 'busy_pct')]
    if len(noise) == 1 and busy:
        pts.append(('Mesures d\'AP peu parlantes :', 'bruit identique sur tous les AP (%.0f dBm) et temps d\'antenne '
                    'occupé entre %.1f et %.1f %% : ce sont des valeurs de la radio émulée, pas une charge mesurée ; '
                    'le nombre de clients ne comptait que le 1er SSID (corrigé depuis).' % (list(noise)[0], min(busy), max(busy))))
    if tcp:
        pts.append(('Débit et modèle :', 'le débit mesuré (au plus %.1f Mbit/s) reste sous le plafond de 39 Mbit/s des '
                    'prédictions de l\'IA ; une seule station mesurait à la fois, donc ce plafond ne vient pas de la concurrence '
                    'entre stations ; la cause probable est l\'émulation (hwsim, wmediumd, processeur), non vérifiée.' % max(tcp)))
    pairs = {}
    for m in doc['measures']:
        v = m.get('values')
        if isinstance(v, dict) and m.get('kind') in ('rssi', 'throughput'):
            x = v.get('dbm' if m['kind'] == 'rssi' else 'tcp_mbps')
            if isinstance(x, (int, float)):
                pairs.setdefault((m['device'], m.get('round')), {})[m['kind']] = x
    xy = [(p_['rssi'], p_['throughput']) for p_ in pairs.values() if len(p_) == 2]
    if len(xy) >= 5:
        r = statistics.correlation([a for a, _ in xy], [b for _, b in xy])
        pts.append(('Signal et débit :', 'corrélation de Pearson r = %.2f sur %d couples : dans cette émulation, le '
                    'débit ne suit presque pas le RSSI entre %.0f et %.0f dBm, alors que le modèle de l\'IA fait dépendre '
                    'le débit du signal. C\'est un argument de plus pour entraîner l\'IA sur des mesures.' % (
                        r, len(xy), min(a for a, _ in xy), max(a for a, _ in xy))))
    pts.append(('Conditions :', 'les stations sta1 à sta3 se déplaçaient et l\'auto-pilote pouvait agir pendant la '
                'mesure : leurs valeurs mêlent plusieurs AP (colonne AP).'))
    pts.append(('À faire :', 'refaire la mesure auto-pilote coupé puis allumé, avec les mêmes trajets, pour chiffrer '
                'l\'apport de l\'IA.'))
    d.bullets([(a, fr(b)) for a, b in pts])
    name = os.path.splitext(os.path.basename(path))[0]
    return d.save(os.path.join(RAP, 'QoS_Mesuree_%s.docx' % name.replace('qos-', '')))


# ==================================================== 5. IA : avant / après ====
CAT7 = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2']


def _latest(pattern):
    import glob
    found = sorted(glob.glob(os.path.join(DATA, pattern)))
    return found[-1] if found else None


def ab_data():
    out = {}
    for c in ('off', 'on'):
        out[c] = {'session': json.load(open(_latest('session-%s-*.json' % c))),
                  'heat': json.load(open(_latest('heatmap-%s-*.json' % c)))}
        q = [p for p in sorted(__import__('glob').glob(os.path.join(DATA, 'qos-*.json')))
             if ('auto-pilot %s,' % c) in json.load(open(p))['meta'].get('note', '')]
        out[c]['qos'] = json.load(open(q[-1]))
        out[c]['qos_path'] = os.path.basename(q[-1])
    mg = _latest('model-grid-*.json')
    out['model'] = json.load(open(mg)) if mg else None
    return out


def ab_figures(A):
    plt = _plt()
    import matplotlib.colors as mcolors
    from matplotlib.patches import Rectangle, Patch
    model = A['model']
    walls = model['walls'] if model else []
    apxy = dict((a[0], (a[1], a[2])) for a in model['aps']) if model else {}

    def frame(ax, title):
        for w in walls:
            ax.plot([w[0], w[2]], [w[1], w[3]], color='#444444', lw=0.8, zorder=3)
        for n, (x, y) in apxy.items():
            ax.plot(x, y, marker='^', ms=7, color=INK, mec='white', mew=1, zorder=5)
            ax.text(x + 0.6, y + 0.6, n, fontsize=6.5, color=INK, zorder=5)
        ax.set_xlim(5, 51)
        ax.set_ylim(-0.5, 25)
        ax.set_aspect('equal')
        ax.grid(False)
        ax.set_title(title, fontsize=9, color=INK)
        ax.tick_params(labelsize=7)

    def cells(ax, pts, val, cmap, norm):
        for p in pts:
            v = val(p)
            if v is None:
                ax.add_patch(Rectangle((p['x'] - 2, p['y'] - 2), 4, 4, fc='white', ec='#dddddd', hatch='///', lw=0.5))
                continue
            ax.add_patch(Rectangle((p['x'] - 2, p['y'] - 2), 4, 4, fc=cmap(norm(v)), ec='white', lw=1.2))

    figs = {}
    seq = plt.get_cmap('Blues')
    # RSSI off / on
    fig, axs = plt.subplots(1, 2, figsize=(11, 3.6))
    norm = mcolors.Normalize(-85, -25)
    for ax, c, t in zip(axs, ('off', 'on'), ('Auto-pilote coupé', 'Auto-pilote actif')):
        cells(ax, A[c]['heat']['points'], lambda p: p.get('rssi') if p.get('ap') else None, seq, norm)
        frame(ax, t)
    cb = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=seq), ax=axs, fraction=0.025, pad=0.02)
    cb.set_label('RSSI mesuré (dBm)', fontsize=8)
    _save(fig, 'ab_rssi.png')
    figs['rssi'] = 'ab_rssi.png'
    # RSSI difference (diverging, grey midpoint)
    fig, ax = plt.subplots(figsize=(6.6, 3.6))
    off = dict(((p['x'], p['y']), p) for p in A['off']['heat']['points'])
    div = mcolors.LinearSegmentedColormap.from_list('d', [ORANGE, '#e9e9e9', BLUE])
    dn = mcolors.TwoSlopeNorm(vmin=-30, vcenter=0, vmax=30)

    def diff(p):
        o = off.get((p['x'], p['y'])) or {}
        if p.get('ap') and o.get('ap') and p.get('rssi') is not None and o.get('rssi') is not None:
            return p['rssi'] - o['rssi']
        return None
    cells(ax, A['on']['heat']['points'], diff, div, dn)
    frame(ax, 'Gain de signal : actif − coupé (dB)')
    cb = fig.colorbar(plt.cm.ScalarMappable(norm=dn, cmap=div), ax=ax, fraction=0.035, pad=0.02)
    cb.set_label('dB (bleu : meilleur avec l\'IA)', fontsize=8)
    _save(fig, 'ab_rssi_diff.png')
    figs['diff'] = 'ab_rssi_diff.png'
    # AP choice off / on
    names = sorted(set(p.get('ap') for c in ('off', 'on') for p in A[c]['heat']['points'] if p.get('ap')),
                   key=lambda n: int(n[2:]))
    col = dict((n, CAT7[(int(n[2:]) - 1) % 7]) for n in names)
    fig, axs = plt.subplots(1, 2, figsize=(11, 3.9))
    for ax, c, t in zip(axs, ('off', 'on'), ('AP choisi — coupé', 'AP choisi — actif')):
        for p in A[c]['heat']['points']:
            a = p.get('ap')
            ax.add_patch(Rectangle((p['x'] - 2, p['y'] - 2), 4, 4, fc=col.get(a, 'white'), ec='white', lw=1.2,
                                   hatch=None if a else '///', alpha=0.85))
        frame(ax, t)
    fig.legend(handles=[Patch(fc=col[n], label=n) for n in names] + [Patch(fc='white', ec='#999', hatch='///', label='non associé')],
               loc='lower center', ncol=len(names) + 1, fontsize=7.5, frameon=False, bbox_to_anchor=(0.5, -0.04))
    _save(fig, 'ab_ap.png')
    figs['ap'] = 'ab_ap.png'
    # throughput off / on / model
    tn = mcolors.Normalize(0, 40)
    panels = [('off', 'Mesuré — coupé'), ('on', 'Mesuré — actif')] + ([('model', 'Prédit par le modèle de l\'IA')] if model else [])
    fig, axs = plt.subplots(1, len(panels), figsize=(5.3 * len(panels), 3.4))
    for ax, (c, t) in zip(axs, panels):
        pts = model['points'] if c == 'model' else A[c]['heat']['points']
        cells(ax, pts, lambda p: p.get('tcp_mbps') if (c == 'model' or p.get('ap')) else None, seq, tn)
        frame(ax, t)
    cb = fig.colorbar(plt.cm.ScalarMappable(norm=tn, cmap=seq), ax=list(axs), fraction=0.02, pad=0.01)
    cb.set_label('TCP Mbit/s', fontsize=8)
    _save(fig, 'ab_tcp.png')
    figs['tcp'] = 'ab_tcp.png'
    # parked stations: RSSI and retries
    import qos_measure as Q
    stas = ['sta%d' % i for i in range(4, 11)]
    fig, axs = plt.subplots(1, 2, figsize=(10, 2.8))
    w = 0.38
    for ax, (k, fld, lab) in zip(axs, (('rssi', 'dbm', 'RSSI médian (dBm)'), ('retries', 'tx_retries', 'retransmissions (médiane)'))):
        for i, (c, colr, nm) in enumerate((('off', ORANGE, 'coupé'), ('on', BLUE, 'actif'))):
            vals = []
            for s in stas:
                v = Q._vals(A[c]['qos'], s, k, fld)
                vals.append(statistics.median(v) if v else 0)
            xs = [j + (i - 0.5) * w for j in range(len(stas))]
            ax.bar(xs, vals, width=w, color=colr, edgecolor='white', linewidth=1.5, label=nm)
        ax.set_xticks(range(len(stas)))
        ax.set_xticklabels(stas, fontsize=7.5)
        ax.set_title(lab, fontsize=8.5, color=INK)
        ax.grid(axis='x', visible=False)
    axs[0].invert_yaxis()
    axs[0].legend(fontsize=7.5, frameon=False, loc='lower right')
    _save(fig, 'ab_fixes.png')
    figs['fixes'] = 'ab_fixes.png'
    return figs


def ab_doc(cover):
    import qos_measure as Q
    A = ab_data()
    figs = ab_figures(A)
    d = Doc('Apport de l\'IA : avant / après', 'Réseau Wi-Fi intelligent — IA avant / après')
    d.cover('Dossier · Mesures', 'Apport de l\'IA : avant / après',
            'Même simulation, mêmes trajets : auto-pilote coupé, puis actif',
            cover + [('Simulation', A['off']['session']['simulation'] + ' (2026-12-03, 22:50 → 23:35)'),
                     ('Données', 'docs/rapport/data/ (session-*, qos-*, heatmap-*, model-grid-*)')], 'Décembre 2026')
    d.toc(levels='1-2')
    d.h1('Protocole', new_page=False)
    d.p('Une seule simulation, sans redémarrage ni modification. Les mêmes mesures ont été prises deux fois, dans le même '
        'ordre et avec les mêmes réglages : d\'abord auto-pilote coupé (les modèles étaient chargés mais ne décidaient '
        'rien), puis auto-pilote actif (toutes les 3 s). Dans les deux cas, la règle de portée du simulateur (itinérance '
        'avant rupture) restait active : on compare l\'itinérance ordinaire à l\'itinérance plus l\'IA.', align='justify')
    d.table(['Étape', 'Mesure', 'Durée'], [
        ['1', 'Stations en mouvement sta1–sta3 : 600 pings à 0,2 s vers leur passerelle, événements wpa_supplicant', '2 min'],
        ['2', 'QoS des 10 stations (qos_measure.py) : 3 tours, ping, iperf3 TCP et UDP vers hwan', '8 min'],
        ['3', 'Carte mesurée : sta7 placée sur 66 points (grille de 4 m), 8 s d\'attente, puis AP, RSSI, ping, TCP 2 s', '20 min']],
        'Mesures prises dans chaque condition', [1.2, 12.6, 2.8], size=8.5)
    d.callout('Écarts de protocole signalés', 'Pendant la première minute de l\'étape 1 « actif », un calcul (entraînement '
              'du modèle pour la carte prédite) tournait sur la même machine ; il a été arrêté. Première carte rejetée : '
              'l\'API arrête une station devant un mur (murs de 3 m), la sonde restait bloquée dans une ou deux pièces '
              '(33 points sur 66 au même signal). Les cartes retenues font monter la sonde à 4 m, la déplacent au-dessus '
              'des murs et la redescendent à 0 m sur le point (position vérifiée en chaque point). La carte « actif » a été '
              'mesurée avant la carte « coupé », environ 20 min d\'écart, sans autre changement.')

    d.h1('Résultats en bref', new_page=False)
    hp = {}
    for c in ('off', 'on'):
        pts = A[c]['heat']['points']
        con = [p for p in pts if p.get('ap')]
        hp[c] = (len(con), len(pts), statistics.median([p['rssi'] for p in con if p.get('rssi') is not None]),
                 statistics.median([p['tcp_mbps'] for p in con if p.get('tcp_mbps') is not None]))

    def qmed(c, s, k, fld, fm='%.0f'):
        v = Q._vals(A[c]['qos'], s, k, fld)
        return fm % statistics.median(v) if v else 'n/a'
    rows = [['Points de la carte associés', '%d / %d' % hp['off'][:2], '%d / %d' % hp['on'][:2]],
            ['RSSI médian de la sonde', '%.0f dBm' % hp['off'][2], '%.0f dBm' % hp['on'][2]],
            ['Débit TCP médian de la sonde', fr('%.1f Mbit/s' % hp['off'][3]), fr('%.1f Mbit/s' % hp['on'][3])]]
    for s in ('sta6', 'sta10'):
        rows.append(['%s (immobile) : AP, RSSI, retransmissions' % s,
                     '%s, %s dBm, %s' % (Q._assoc(A['off']['qos'], s), qmed('off', s, 'rssi', 'dbm'), qmed('off', s, 'retries', 'tx_retries')),
                     '%s, %s dBm, %s' % (Q._assoc(A['on']['qos'], s), qmed('on', s, 'rssi', 'dbm'), qmed('on', s, 'retries', 'tx_retries'))])
    for s in ('sta1', 'sta2', 'sta3'):
        a, b = A['off']['session']['moving'][s], A['on']['session']['moving'][s]
        rows.append(['%s (mobile) : pertes, déconnexions, trous (plus long / total)' % s,
                     fr('%.1f %%, %d, %d (%.1f s / %.1f s)' % (a['loss_pct'], a['log_events'].get('CTRL-EVENT-DISCONNECTED', 0), a['gaps'], a['longest_gap_s'], a['gap_total_s'])),
                     fr('%.1f %%, %d, %d (%.1f s / %.1f s)' % (b['loss_pct'], b['log_events'].get('CTRL-EVENT-DISCONNECTED', 0), b['gaps'], b['longest_gap_s'], b['gap_total_s']))])
    d.table(['Mesure', 'Auto-pilote coupé', 'Auto-pilote actif'], rows, 'Avant / après, mêmes mesures', [6.6, 5.0, 5.0], size=8.5)

    d.h1('Cartes mesurées', new_page=False)
    d.figure(f(figs['rssi']), 'Signal reçu par la sonde en chaque point (carrés hachurés : non associée)', 16.5)
    d.figure(f(figs['diff']), 'Différence de signal point par point', 11.5)
    d.figure(f(figs['ap']), 'AP auquel la sonde était associée en chaque point', 16.5)
    gains = [p['rssi'] - o['rssi'] for p in A['on']['heat']['points']
             for o in [next((q for q in A['off']['heat']['points'] if q['x'] == p['x'] and q['y'] == p['y']), {})]
             if p.get('ap') and o.get('ap') and p.get('rssi') is not None and o.get('rssi') is not None]
    better = sum(1 for g in gains if g > 3)
    worse = sum(1 for g in gains if g < -3)
    con = dict((c, [p for p in A[c]['heat']['points'] if p.get('ap')]) for c in ('off', 'on'))
    weak = dict((c, sum(1 for p in con[c] if p.get('rssi') is not None and p['rssi'] < -75)) for c in con)
    d.p(fr('Avec l\'IA, la sonde est associée en %d points sur 66 au lieu de %d, et les points à moins de −75 dBm '
           'passent de %d à %d. Sur les %d points associés dans les deux cas, le signal est meilleur (plus de 3 dB) en %d '
           'points et moins bon en %d ; ailleurs l\'AP et le signal sont les mêmes (gain médian %.0f dB). L\'IA agit donc '
           'aux endroits difficiles — bords de couverture, AP lointain conservé — et laisse le reste tel quel.' % (
               len(con['on']), len(con['off']), weak['off'], weak['on'], len(gains), better, worse,
               statistics.median(gains))), align='justify')
    d.figure(f(figs['tcp']), 'Débit TCP mesuré (coupé, actif) et prédit par le modèle de l\'IA', 16.5)
    mt = sorted(p['tcp_mbps'] for p in A['model']['points']) if A['model'] else [0]
    d.p(fr('Le débit mesuré ne suit pas le signal : médiane %.1f Mbit/s sans IA et %.1f avec (test TCP de 2 s par point, '
           'mesuré à 20 min d\'écart). L\'écart va même dans le mauvais sens, mais reste dans la variation de '
           'l\'émulation, qui plafonne vers 18–23 Mbit/s quel que soit le signal. Le modèle de l\'IA prédit %.0f Mbit/s '
           'en médiane (de %.0f à %.0f) : il surestime le débit d\'environ deux fois, ce qui confirme qu\'il faut '
           'l\'entraîner sur des mesures.' % (hp['off'][3], hp['on'][3], statistics.median(mt), mt[0], mt[-1])),
        align='justify')

    d.h1('Stations immobiles et mobiles', new_page=False)
    d.figure(f(figs['fixes']), 'Stations immobiles : signal et retransmissions, coupé puis actif', 16)
    d.p('Sans IA, sta6 et sta10 restaient sur un AP lointain (−78 et −79 dBm) avec des centaines à des milliers de '
        'retransmissions ; l\'auto-pilote les a ramenées sur l\'AP voisin (−51 et −59 dBm) et les retransmissions sont '
        'tombées à zéro. Pour les stations mobiles, sta1 n\'est plus déconnectée (4 → 0) et son plus long trou passe '
        'de 6 s à 0,4 s ; elle s\'est connectée autant de fois (7 puis 6 connexions), donc l\'IA ne la fait pas changer '
        'd\'AP plus souvent. Ses pertes totales restent proches (8,6 puis 11,4 s) : 57 pings perdus en 40 s pendant que sta1 '
        's\'éloignait d\'ap3 sans en sortir sur le plan (portée dessinée), avec un signal réel déjà faible à cause des '
        'murs ; les pings reçus restaient rapides (médiane 2,1 ms), ce n\'est donc pas une surcharge de la machine. '
        'L\'itinérance vers ap2 a fait cesser les pertes. Correctif prévu : itinérer aussi sur le signal mesuré. Le message « FT: Failed to set PTK » de chaque itinérance est sans effet : le '
        'noyau refuse la clé avant l\'association, wpa_supplicant la pose 18 ms plus tard, itinérance complète en '
        '143 ms.', align='justify')

    d.h1('Pourquoi le débit et les pertes changent peu', new_page=False)
    d.bullets([('Plafond de l\'émulation :', 'les liens filaires sont à 1000 Mbit/s et la topologie ne limite rien, '
                'pourtant le TCP plafonne vers 18–23 Mbit/s quel que soit le signal (r = 0,09). Chaque trame Wi-Fi passe '
                'par wmediumd, un programme ordinaire : la cause probable est le débit de ce relais et du processeur. Non '
                'vérifié ; un iperf3 entre deux hôtes filaires le trancherait.'),
               ('Une station à la fois :', 'en réel, un client à −79 dBm occupe l\'antenne plus longtemps et ralentit les '
                'autres clients de l\'AP ; nos tests n\'émettent qu\'une station à la fois, donc cet effet n\'apparaît pas.'),
               ('Pertes déjà nulles :', 'à l\'arrêt, 0 % dans les deux cas ; il n\'y avait rien à améliorer.'),
               ('À faire ensuite :', 'itinérer aussi sur le signal mesuré (sous −75 dBm, vers un AP entendu 8 dB plus '
                'fort), puis refaire 2 min de mesure des stations mobiles ; mesurer avec plusieurs stations qui émettent '
                'ensemble.')])

    d.h1('Conclusion', new_page=False)
    d.bullets([('Ce que l\'IA apporte, mesuré :', fr('elle corrige les clients collants (signal +20 à +27 dB, plus de '
                'retransmissions), associe la sonde en %d points de plus et réduit les points faibles de %d à %d, et '
                'supprime les déconnexions de la station la plus mobile.' % (
                    len(con['on']) - len(con['off']), weak['off'], weak['on']))),
               ('Ce qu\'elle n\'apporte pas ici :', 'un débit plus élevé : le débit de l\'émulation ne dépend presque pas '
                'du signal, donc un meilleur AP ne se voit pas en Mbit/s tant qu\'une seule station émet.'),
               ('Une limite trouvée et corrigée :', 'sans IA, la règle de portée a déconnecté sta1 alors que le seul AP '
                'dans sa portée dessinée (ap1, 5 GHz) n\'était pas entendu ; tous les AP entendus étant ignorés, la station '
                'est restée 14 s sans rien tenter. Désormais, si aucun AP dans la portée n\'est entendu, la station garde '
                'son lien (custom_gui.enforce_range, à valider par une nouvelle mesure).'),
               ('Suite :', 'refaire la comparaison avec plusieurs stations qui émettent en même temps, où le meilleur '
                'signal se traduira en temps d\'antenne et en débit.')])
    return d.save(os.path.join(RAP, 'IA_Avant_Apres.docx'))
