"""Schémas d'architecture (réseau, logiciel, pipeline IA, démarrage)."""
import os
import sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = sys.argv[1]
INK, INK2 = '#191919', '#555555'
C = {'net': '#dbeafe', 'sec': '#fde2d4', 'wifi': '#d1f5ec', 'srv': '#fdf0c9', 'ai': '#e8e2fb', 'ui': '#eeeeee'}
E = {'net': '#257de0', 'sec': '#f47230', 'wifi': '#00a888', 'srv': '#d28e05', 'ai': '#6a4ce2', 'ui': '#888888'}


def box(ax, x, y, w, h, text, kind='net', fs=8, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.02,rounding_size=0.12',
                                fc=C[kind], ec=E[kind], lw=1.3))
    ax.text(x + w / 2, y + h / 2, text, ha='center', va='center', fontsize=fs, color=INK,
            fontweight='bold' if bold else 'normal', linespacing=1.25)


def arrow(ax, a, b, text='', color=INK2, style='-|>', ls='-', fs=7, off=(0, 0)):
    ax.annotate('', xy=b, xytext=a, arrowprops=dict(arrowstyle=style, color=color, lw=1.2, ls=ls,
                                                    shrinkA=2, shrinkB=2))
    if text:
        ax.text((a[0] + b[0]) / 2 + off[0], (a[1] + b[1]) / 2 + off[1], text, fontsize=fs, color=INK2,
                ha='center', va='center', bbox=dict(fc='white', ec='none', pad=0.6))


def legend(ax, items, x, y):
    for i, (k, t) in enumerate(items):
        ax.add_patch(FancyBboxPatch((x, y - i * 0.45), 0.35, 0.28, boxstyle='round,pad=0.01', fc=C[k], ec=E[k]))
        ax.text(x + 0.5, y - i * 0.45 + 0.14, t, fontsize=7, va='center', color=INK)


def canvas(w, h):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, w * 1.6)
    ax.set_ylim(0, h * 1.6)
    ax.axis('off')
    return fig, ax


def network():
    fig, ax = canvas(10, 6.6)
    W = 16
    box(ax, 6.3, 9.4, 3.4, 0.8, 'Internet (hôte hwan)\nadresse publique 192.0.2.1', 'ui')
    box(ax, 5.6, 7.6, 4.8, 1.1, 'Routeur Linux r1\nPAT/NAT · ACL (WIM-FW) · DMZ (WIM-DMZ)\npasserelles de tous les VLAN', 'sec', bold=False)
    arrow(ax, (8, 9.4), (8, 8.7), 'r1-wan', style='<|-|>')
    box(ax, 5.6, 5.6, 4.8, 1.0, 'Commutateur Open vSwitch s1\n(fail-mode standalone, 802.1Q)', 'net')
    arrow(ax, (8, 7.6), (8, 6.6), 'trunk VLAN 10/20/30/40/60', style='<|-|>', off=(0.0, 0))
    # servers
    box(ax, 0.3, 7.7, 3.6, 0.9, 'h_radius — FreeRADIUS\n802.1X / EAP-PEAP', 'srv')
    box(ax, 0.3, 6.4, 3.6, 0.9, 'h1 — serveur interne\nVLAN serveurs', 'srv')
    box(ax, 0.3, 5.1, 3.6, 0.9, 'dnsmasq — DHCP\npar VLAN', 'srv')
    box(ax, 12.1, 6.4, 3.6, 0.9, 'web1 — serveur DMZ\nVLAN 60 · 192.168.60.10', 'sec')
    for y in (8.15, 6.85, 5.55):
        arrow(ax, (3.9, y), (5.6, 6.1), '', style='-')
    arrow(ax, (12.1, 6.85), (10.4, 6.1), 'access 60', style='-')
    # APs
    xs = [0.4 + i * 2.2 for i in range(7)]
    for i, x in enumerate(xs):
        box(ax, x, 2.9, 1.9, 1.15, 'ap%d\nch %s\n3 SSID' % (i + 1, ('1', '6', '11')[i % 3]), 'wifi', fs=7.5)
        arrow(ax, (x + 0.95, 4.05), (8, 5.6), '', style='-', color='#9ab')
    ax.text(8, 4.5, 'trunks AP ↔ s1 (une interface virtuelle par SSID, VLAN tagué)', fontsize=7, color=INK2, ha='center',
            bbox=dict(fc='white', ec='none'))
    # SSIDs
    box(ax, 0.4, 0.9, 4.6, 1.2, 'SSID Staff — WPA3-Enterprise\nRADIUS + règles (rang, service)\n→ VLAN 10 staff', 'wifi', fs=7.5)
    box(ax, 5.7, 0.9, 4.6, 1.2, 'SSID Guest — WPA2-PSK\nisolation des clients, Internet seul\n→ VLAN 20 guest', 'wifi', fs=7.5)
    box(ax, 11.0, 0.9, 4.6, 1.2, 'SSID Admin — WPA3-Enterprise\naccès complet (ACL)\n→ VLAN 40 admin', 'wifi', fs=7.5)
    for x in (2.7, 8.0, 13.3):
        arrow(ax, (x, 2.1), (x, 2.9), '', style='<|-|>', color='#9ab')
    ax.text(8, 0.35, '10 stations (sta1…sta10) — association par identifiants, DHCP, itinérance entre AP', fontsize=7.5,
            color=INK2, ha='center')
    legend(ax, [('wifi', 'Accès sans fil'), ('net', 'Commutation'), ('sec', 'Sécurité / bordure'), ('srv', 'Services')], 12.4, 10.0)
    fig.savefig(os.path.join(OUT, 'arch_reseau.png'), dpi=180, bbox_inches='tight')
    plt.close(fig)


def software():
    fig, ax = canvas(10, 6.2)
    box(ax, 0.3, 8.4, 4.3, 1.1, 'launcher.py\nSimuler · Éditeur\nContrôle système (F1)', 'ui')
    box(ax, 5.6, 8.4, 4.6, 1.1, 'custom_edit.py — Éditeur Tkinter\ndessin, SSID, VLAN, DHCP, comptes\nCheck network', 'ui')
    arrow(ax, (4.6, 8.95), (5.6, 8.95), 'ouvre')
    box(ax, 0.3, 6.2, 4.3, 1.3, 'main.py (root)\nload_normalized → build_network\n→ WifiGUI + serve → CLI', 'net')
    arrow(ax, (2.45, 8.4), (2.45, 7.5), 'sudo, lance')
    box(ax, 5.6, 6.2, 4.6, 1.3, 'Topologie JSON\n(schéma « normalized »)\nsrc/top/data/*.json', 'srv')
    arrow(ax, (7.9, 8.4), (7.9, 7.5), 'enregistre')
    arrow(ax, (5.6, 6.85), (4.6, 6.85), 'lit')
    box(ax, 11.2, 6.2, 4.5, 1.3, 'Mininet-WiFi\nmac80211_hwsim · wmediumd\nOpen vSwitch · namespaces', 'net')
    legend(ax, [('ui', 'Interface'), ('net', 'Émulation'), ('sec', 'Moteur'), ('srv', 'Données / API'), ('ai', 'Intelligence')], 11.6, 9.5)
    box(ax, 0.3, 3.6, 7.3, 1.9, '', 'sec')
    ax.text(3.95, 5.2, 'custom_gui.py — bibliothèque du simulateur', fontsize=8, ha='center', fontweight='bold')
    for i, t in enumerate(('NetConfig\nhostapd, VLAN,\nDHCP, RADIUS,\nACL, NAT', 'Validator\ncontrôles\nde démarrage', 'Runtime\nmesures, routines,\nheatmaps, NetOps')):
        box(ax, 0.55 + i * 2.37, 3.8, 2.2, 1.2, t, 'ui', fs=7)
    arrow(ax, (2.45, 6.2), (2.45, 5.5))
    arrow(ax, (13.4, 6.2), (7.0, 5.5), 'build_network crée les nœuds ; NetConfig les configure', off=(0.8, 0.12))
    box(ax, 8.6, 3.8, 3.4, 1.5, 'SimServer\nJSON-RPC 2.0\nTCP 127.0.0.1:478xx\nclé d\'accès', 'srv')
    arrow(ax, (7.6, 4.55), (8.6, 4.55), '', style='<|-|>')
    box(ax, 12.6, 3.8, 3.1, 1.5, 'WifiGUI\nvisualiseur 3D\nTkinter / OpenGL', 'ui')
    arrow(ax, (12.0, 4.55), (12.6, 4.55), '', style='<|-|>')
    box(ax, 0.3, 0.6, 4.6, 1.8, 'src/wifi/intelligent_wifi.py\nadd-on connecté : association\noptimale, équilibrage,\ncanaux, auto-pilote', 'ai')
    box(ax, 5.6, 0.6, 4.6, 1.8, 'src/ai/planner.py + forest.py\ndataset, random forest,\nheatmaps, placement AP,\nplan de canaux, zones', 'ai')
    box(ax, 10.9, 0.6, 4.8, 1.8, 'src/ai/main.py\nclassifieur sur mesures réelles\n(CSV « Measure all »)\nvalidation par run', 'ai')
    arrow(ax, (2.6, 2.4), (9.5, 3.8), 'connect(id, clé)', off=(-1.5, 0.2))
    arrow(ax, (7.9, 2.4), (10.0, 3.8), '--live / --push', off=(0.3, -0.1))
    arrow(ax, (13.3, 2.4), (13.3, 3.8), 'CSV', style='<|-')
    fig.savefig(os.path.join(OUT, 'arch_logicielle.png'), dpi=180, bbox_inches='tight')
    plt.close(fig)


def pipeline():
    fig, ax = canvas(10, 3.2)
    steps = [('Topologie\nJSON', 'srv'), ('Modèle radio\nlog-distance\n+ murs + shadowing', 'net'),
             ('Dataset\n7 features\n+ étiquette', 'srv'), ('Random forest\n25 arbres', 'ai'),
             ('Évaluation\npoints tenus\nà l\'écart', 'ai')]
    for i, (t, k) in enumerate(steps):
        box(ax, 0.3 + i * 3.2, 3.0, 2.7, 1.5, t, k, fs=7.5)
        if i:
            arrow(ax, (0.3 + i * 3.2 - 0.5, 3.75), (0.3 + i * 3.2, 3.75))
    outs = [('Heatmap\nP(mauvais service)', 'ai'), ('Optimiseur de\nplacement des AP', 'ai'),
            ('Plan de canaux\n(coloration)', 'ai'), ('Zones de trafic\n(routines)', 'ai')]
    for i, (t, k) in enumerate(outs):
        box(ax, 0.9 + i * 3.8, 0.4, 3.0, 1.3, t, k, fs=7.5)
        src = (10.0, 3.0) if i < 2 else (3.65, 3.0)
        arrow(ax, src, (2.4 + i * 3.8, 1.7), '', color='#b0a4e8' if i < 2 else '#9fc3ee')
    ax.text(15.6, 2.25, 'violet : utilise le modèle IA · bleu : utilise le modèle radio', fontsize=7, color=INK2, ha='right')
    ax.text(0.3, 4.75, 'Mode live : la station est déplacée par l\'API, débit mesuré par iperf → étiquette réelle',
            fontsize=7, color=INK2)
    fig.savefig(os.path.join(OUT, 'pipeline_ia.png'), dpi=180, bbox_inches='tight')
    plt.close(fig)


def startup():
    fig, ax = canvas(10, 2.6)
    steps = ['Nettoyage\nrestes d\'exécutions', 'Construction\nnœuds, radios,\ncâbles, wmediumd',
             'Configuration\nNetConfig.apply\n(10 étapes)', 'Attente\nassociation + DHCP\n20 s / 60 s',
             'Validation\n[PASS] [FAIL]\n[SKIP]', 'Visualiseur\n+ API + CLI']
    for i, t in enumerate(steps):
        box(ax, 0.2 + i * 2.65, 1.2, 2.3, 1.6, t, ('ui', 'net', 'sec', 'wifi', 'sec', 'srv')[i], fs=7.2)
        if i:
            arrow(ax, (0.2 + i * 2.65 - 0.35, 2.0), (0.2 + i * 2.65, 2.0))
    ax.text(8, 0.5, 'Journal : src/top/data/logs/simulation.log — lignes « *** config: », « PROBLEM: », « [PASS] / [FAIL] »',
            fontsize=7, color=INK2, ha='center')
    fig.savefig(os.path.join(OUT, 'demarrage.png'), dpi=180, bbox_inches='tight')
    plt.close(fig)


network()
software()
pipeline()
startup()
print('ok')
