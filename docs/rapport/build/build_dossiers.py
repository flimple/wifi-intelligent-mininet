"""Dossiers complémentaires (python-docx) : revue critique, architecture et
protocoles, IA détaillée, qualité de service mesurée.

    python3 docs/rapport/build/build_dossiers.py            # les 3 premiers
    python3 docs/rapport/build/build_dossiers.py --qos FILE # + QoS (mesures)

Règle de ces documents : aucun chiffre inventé. Chaque valeur vient
  - du code (constantes, nombre de lignes, règles calculées par les fonctions
    du simulateur, p. ex. custom_gui.policy_verdict),
  - de docs/rapport/results.json (expériences hors ligne, données modélisées),
  - des journaux de l'exécution du 2026-12-03 (cités tels quels),
  - ou d'un fichier de mesures de docs/rapport/qos_measure.py (QoS réelle).
"""
import glob
import ipaddress
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from docgen import Doc  # noqa: E402

RAP = os.path.dirname(HERE)
ROOT = os.path.normpath(os.path.join(RAP, '..', '..'))
FIG = os.path.join(RAP, 'figures')
sys.path.insert(0, os.path.join(ROOT, 'src', 'top', 'libs'))

COVER = [('Projet', 'Réseau Wi-Fi intelligent : optimisation de la couverture et des performances'),
         ('Encadrante', 'Prof. Dr Maria ZEMZAMI — ENSAM 2026/2027'),
         ('Réalisé par', '[Nom Prénom 1], [Nom Prénom 2]')]


def f(p):
    return os.path.join(FIG, p)


def commit():
    try:
        return subprocess.run(['git', '-C', ROOT, 'rev-parse', '--short', 'HEAD'],
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return '?'


def lines(rel):
    with open(os.path.join(ROOT, rel)) as fh:
        return sum(1 for _ in fh)


# =================================================================== figures
def figures():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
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

    def canvas(w, h):
        fig, ax = plt.subplots(figsize=(w, h))
        ax.set_xlim(0, w * 1.6)
        ax.set_ylim(0, h * 1.6)
        ax.axis('off')
        return fig, ax

    def save(fig, name):
        fig.savefig(f(name), dpi=180, bbox_inches='tight')
        plt.close(fig)

    # -- topologie réelle (journal de démarrage du 2026-12-03)
    fig, ax = canvas(10, 7)
    box(ax, 6.2, 10.0, 3.6, 0.8, 'hwan — « Internet »\n192.0.2.2/24', 'ui')
    box(ax, 4.9, 7.75, 6.2, 1.65, 'r1 — routeur Linux (router-on-a-stick)\nr1-wan 192.0.2.1 · PAT « internet »\n'
        '(8 règles, 2 redirections) · DHCP dnsmasq\nWIM-NAT-FWD → WIM-DMZ → WIM-FW', 'sec', fs=7.2)
    arrow(ax, (8, 10.0), (8, 9.3), 'lien WAN', style='<|-|>')
    box(ax, 5.4, 5.9, 5.2, 1.0, 's1 — Open vSwitch (standalone, 802.1Q)\ngestion VLAN 50 : 192.168.50.110', 'net')
    arrow(ax, (8, 7.9), (8, 6.9), 'trunk (VLAN 10/20/30/40/50/60)', style='<|-|>')
    box(ax, 0.2, 8.05, 4.0, 1.15, 'h_radius — FreeRADIUS\n192.168.30.20\nveth RADIUS 10.254.254.2', 'srv', fs=7.5)
    box(ax, 0.2, 6.9, 4.0, 0.9, 'h1 — serveur interne\n192.168.30.10 (VLAN 30)', 'srv', fs=7.5)
    box(ax, 11.8, 6.9, 4.0, 0.9, 'web1 — serveur DMZ\n192.168.60.10 (VLAN 60)', 'sec', fs=7.5)
    for y in (8.65, 7.35):
        arrow(ax, (4.2, y), (5.4, 6.4), '', style='-')
    arrow(ax, (11.8, 7.35), (10.6, 6.4), 'access 60', style='-')
    xs = [0.3 + i * 2.25 for i in range(7)]
    for i, x in enumerate(xs):
        box(ax, x, 3.3, 2.0, 1.3, 'ap%d\n3 BSS (SSID)\nmgmt .50.%d' % (i + 1, 101 + i), 'wifi', fs=7)
        arrow(ax, (x + 1.0, 4.6), (8, 5.9), '', style='-', color='#9ab')
    ax.text(8, 5.15, 'trunks AP ↔ s1 : chaque BSS est un port access du pont OVS de l\'AP, dans le VLAN de son SSID',
            fontsize=7, color=INK2, ha='center', bbox=dict(fc='white', ec='none'))
    box(ax, 0.3, 1.2, 4.9, 1.3, 'Corp-Staff — WPA2-Enterprise\n802.1X / RADIUS\n→ VLAN 10 · 192.168.10.0/24', 'wifi', fs=7.5)
    box(ax, 5.55, 1.2, 4.9, 1.3, 'Corp-Guest — WPA2-PSK\n→ VLAN 20 · 192.168.20.0/24', 'wifi', fs=7.5)
    box(ax, 10.8, 1.2, 4.9, 1.3, 'Corp-Admin — WPA2-Enterprise\n802.1X / RADIUS\n→ VLAN 40 · 192.168.40.0/24', 'wifi', fs=7.5)
    for x in (2.75, 8.0, 13.25):
        arrow(ax, (x, 2.5), (x, 3.3), '', style='<|-|>', color='#9ab')
    ax.text(8, 0.55, '10 stations : sta1, 3, 6–10 → Corp-Staff · sta2, 4 → Corp-Guest · sta5 → Corp-Admin',
            fontsize=7.5, color=INK2, ha='center')
    save(fig, 'dz_topologie.png')

    # -- séquence de connexion d'une station enterprise
    fig, ax = plt.subplots(figsize=(10, 6.4))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 16)
    ax.axis('off')
    cols = [('Station\n(wpa_supplicant)', 1.0, 'wifi'), ('AP\n(hostapd)', 3.4, 'wifi'),
            ('FreeRADIUS\n(h_radius)', 5.8, 'srv'), ('Routeur r1\n(dnsmasq)', 8.2, 'sec')]
    for t, x, k in cols:
        ax.add_patch(FancyBboxPatch((x - 0.9, 14.6), 1.8, 1.1, boxstyle='round,pad=0.02', fc=C[k], ec=E[k]))
        ax.text(x, 15.15, t, ha='center', va='center', fontsize=8)
        ax.plot([x, x], [0.3, 14.6], color='#bbb', lw=1, ls='--')
    steps = [(1.0, 3.4, '802.11 : sondage, authentification ouverte, association'),
             (3.4, 1.0, 'EAPOL : EAP-Request/Identity'),
             (1.0, 3.4, 'EAP-Response/Identity'),
             (3.4, 5.8, 'RADIUS Access-Request (UDP 1812, veth 10.254.254.1→.2)'),
             (5.8, 1.0, 'tunnel PEAP/TTLS + MSCHAPv2 (relayé par l\'AP)'),
             (5.8, 3.4, 'Access-Accept + clé maîtresse (MPPE) → PMK'),
             (3.4, 1.0, 'EAP-Success'),
             (3.4, 1.0, 'poignée de main en 4 temps (PTK, GTK)'),
             (1.0, 8.2, 'DHCP DISCOVER (diffusion, VLAN tagué par l\'AP)'),
             (8.2, 1.0, 'DHCP OFFER'),
             (1.0, 8.2, 'DHCP REQUEST'),
             (8.2, 1.0, 'DHCP ACK (adresse, passerelle .1)'),
             (1.0, 8.2, 'ARP passerelle, puis trafic IP routé et filtré par r1')]
    y = 13.8
    for a, b, t in steps:
        ax.annotate('', xy=(b, y), xytext=(a, y), arrowprops=dict(arrowstyle='-|>', color=INK2, lw=1.1))
        ax.text((a + b) / 2, y + 0.3, t, ha='center', fontsize=7, color=INK)
        y -= 1.02
    save(fig, 'dz_sequence.png')

    # -- chaîne de filtrage sur r1
    fig, ax = canvas(10, 4)
    box(ax, 0.2, 3.0, 2.6, 1.0, 'paquet entrant\nsur r1', 'ui')
    box(ax, 3.4, 4.2, 3.0, 1.0, 'nat PREROUTING\nWIM-NAT-PRE (DNAT\nredirections 80/443)', 'sec', fs=7.5)
    box(ax, 7.0, 4.2, 2.8, 1.0, 'routage\n(destination ?)', 'net')
    box(ax, 10.4, 5.2, 2.4, 0.9, 'INPUT\nWIM-FW', 'sec', fs=7.5)
    box(ax, 10.4, 2.6, 5.4, 1.9, 'FORWARD, dans l\'ordre (corrigé) :\n1. WIM-LISTS (listes ban/allow)\n2. WIM-NAT-FWD (accepte le DNAT)\n'
        '3. WIM-DMZ (DMZ → interne : DROP si NEW)\n4. WIM-FW (règles, défaut drop)', 'sec', fs=7.3)
    box(ax, 10.4, 0.4, 5.4, 1.2, 'nat POSTROUTING\nWIM-NAT-POST (SNAT/MASQUERADE vers r1-wan)', 'sec', fs=7.5)
    arrow(ax, (2.8, 3.5), (3.4, 4.7))
    arrow(ax, (6.4, 4.7), (7.0, 4.7))
    arrow(ax, (9.8, 4.9), (10.4, 5.6), 'pour r1')
    arrow(ax, (9.8, 4.5), (10.4, 3.6), 'à router')
    arrow(ax, (13.1, 2.6), (13.1, 1.6))
    ax.text(0.2, 1.4, 'WIM-FW commence par : lo ACCEPT,\nESTABLISHED,RELATED ACCEPT,\nINVALID DROP (ajouté), puis les règles.',
            fontsize=7.5, color=INK2)
    save(fig, 'dz_filtrage.png')

    # -- flux de l'IA entre les programmes
    fig, ax = canvas(10, 6)
    box(ax, 0.3, 6.6, 4.6, 2.4, 'Simulateur (src/top/main.py)\ncustom_gui.Runtime :\nNetOps · Measures · Routines\nHeatmaps · Addons\nSimServer JSON-RPC\n127.0.0.1:47800-47899', 'net', fs=7.5)
    box(ax, 0.3, 3.6, 4.6, 1.9, 'Mininet-WiFi\nhostapd · wpa_supplicant\nwmediumd · OVS · iptables', 'ui', fs=7.5)
    arrow(ax, (2.6, 6.6), (2.6, 5.5), '_pexec / wpa_cli / iw', style='<|-|>')
    box(ax, 6.6, 6.9, 4.4, 2.1, 'src/wifi/intelligent_wifi.py\nAddon (panneau du viewer)\nsnapshot → decide → apply_moves\nBrain : 2 forêts', 'ai', fs=7.5)
    arrow(ax, (4.9, 8.0), (6.6, 8.0), 'devices, get_stats,\nget_routine, force_connect', style='<|-|>', fs=6.5)
    box(ax, 6.6, 3.8, 4.4, 2.0, 'src/ai/planner.py\nfeatures_via · modeled_rssi\ndataset_offline · train\ntrain_throughput', 'ai', fs=7.5)
    arrow(ax, (8.8, 6.9), (8.8, 5.8), 'import P')
    box(ax, 12.0, 3.8, 3.6, 2.0, 'src/ai/forest.py\nRandomForest\n(Gini / variance)\nJSON, jamais pickle', 'ai', fs=7.5)
    arrow(ax, (11.0, 4.8), (12.0, 4.8))
    box(ax, 12.0, 6.9, 3.6, 2.1, 'src/top/data/ai/\nmodel_handoff.json\nmodel_throughput.json\n(local, hors Git)', 'srv', fs=7.5)
    arrow(ax, (13.8, 5.8), (13.8, 6.9), 'save / load', style='<|-|>')
    box(ax, 6.6, 0.6, 4.4, 2.2, 'planner.py (CLI)\nreport · heatmap · layout\nchannels · zones\n→ heatmap_load, set_channel', 'ai', fs=7.5)
    arrow(ax, (6.6, 1.7), (4.9, 6.8), 'API', style='-|>', ls='--')
    box(ax, 12.0, 0.6, 3.6, 2.2, 'docs/rapport/\nexperiments.py\n→ results.json\n(hors ligne)', 'srv', fs=7.5)
    arrow(ax, (12.0, 1.7), (11.0, 1.7))
    box(ax, 0.3, 0.6, 4.6, 2.2, 'Topologie JSON\n(normalisée)\nAP, murs, propagation', 'srv', fs=7.5)
    arrow(ax, (4.9, 1.7), (6.6, 4.3), 'load_topology', style='-|>', fs=6.5)
    save(fig, 'dz_flux_ia.png')


# ==================================================== politique (calculée)
def office_model(proposed):
    """Topologie de bureau reconstruite à partir de la documentation suivie
    (docs/wifi-ssids-dmz-uplink.md §5) : mêmes VLAN, mêmes adresses, même
    jeu de règles (actuel) ou le jeu proposé. Aucun secret : le fichier
    local n'est pas lu."""
    V = lambda n, vid, sub, **k: dict(name=n, id=vid, subnet=sub, gateway=sub.rsplit('.', 1)[0] + '.1',  # noqa: E731
                                      router='r1', **k)
    vl = [V('staff', 10, '192.168.10.0/24'), V('guest', 20, '192.168.20.0/24', isolated=proposed),
          V('servers', 30, '192.168.30.0/24'), V('admin', 40, '192.168.40.0/24'),
          V('mgmt', 50, '192.168.50.0/24'), V('dmz', 60, '192.168.60.0/24', dmz=True)]
    R = lambda a, **k: dict(action=a, **k)  # noqa: E731
    gws = [v['gateway'] + '/32' for v in vl if v['name'] != 'mgmt'] + ['192.0.2.1/32']
    if not proposed:
        rules = [R('accept', dst=g, proto='icmp', comment='ping your gateway') for g in gws]
        rules += [R('accept', proto='udp', port='67', comment='DHCP'),
                  R('accept', src='vlan:staff', dst='h1', comment='staff -> h1'),
                  R('accept', src='vlan:admin', comment='admin -> any'),
                  R('accept', dst='web1', proto='tcp', port='80', comment='site web'),
                  R('accept', dst='web1', proto='tcp', port='443', comment='site web'),
                  R('drop', dst='192.0.2.1/32', comment='adresse publique du routeur'),
                  R('drop', dst='192.168.0.0/16', comment='pas d\'autre inter-VLAN'),
                  R('accept', src='vlan:staff', comment='Internet'),
                  R('accept', src='vlan:guest', comment='Internet'),
                  R('accept', src='vlan:dmz', comment='Internet')]
    else:
        rules = [R('accept', dst=g, proto='icmp', comment='ping de la passerelle') for g in gws]
        rules += [R('accept', proto='udp', port='67', comment='DHCP vers le routeur'),
                  R('accept', src='vlan:staff', dst='h1', comment='staff utilise h1'),
                  R('accept', src='vlan:admin', comment='admin : tout'),
                  R('accept', dst='web1', proto='tcp', port='80', comment='site web'),
                  R('accept', dst='web1', proto='tcp', port='443', comment='site web'),
                  R('drop', dst='192.0.2.1/32', comment='aucun autre service sur l\'adresse publique')]
        rules += [R('drop', dst=n, comment='aucune autre destination privée') for n in
                  ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16')]
        rules += [R('accept', src='vlan:staff', comment='staff : Internet'),
                  R('accept', src='vlan:guest', comment='invités : Internet')]
        rules += [R('accept', src='vlan:dmz', proto=p, port=pt, comment='DMZ : mises à jour, DNS, heure')
                  for p, pt in (('tcp', '80'), ('tcp', '443'), ('udp', '53'), ('tcp', '53'), ('udp', '123'))]
    nd = {'vlans': vl, 'hosts': [{'name': 'h1', 'params': {'ip': '192.168.30.10/24'}},
                                 {'name': 'web1', 'params': {'ip': '192.168.60.10/24'}}],
          'firewalls': [{'node': 'r1', 'default': 'drop', 'rules': rules}]}
    return nd


ENDPOINTS = [('staff (sta1)', '192.168.10.103'), ('staff (sta6)', '192.168.10.108'),
             ('guest (sta2)', '192.168.20.104'), ('guest (sta4)', '192.168.20.106'),
             ('admin (sta5)', '192.168.40.107'), ('h1 (serveurs)', '192.168.30.10'),
             ('web1 (DMZ)', '192.168.60.10'), ('hwan (Internet)', '192.0.2.2')]


def matrix(proposed, proto='icmp', port=None):
    import custom_gui as g
    nd = office_model(proposed)
    ips = {'h1': '192.168.30.10', 'web1': '192.168.60.10'}
    I = ipaddress.ip_interface  # noqa: E741
    routers = {'r1': [I(v['gateway'] + '/24') for v in nd['vlans']] + [I('192.0.2.1/24')]}
    rows = []
    for a, sa in ENDPOINTS:
        row = [a]
        for b, sb in ENDPOINTS:
            if a == b:
                row.append('—')
                continue
            why = g.policy_verdict(nd, ips, sa, sb, routers, proto=proto, port=port)
            row.append('✗' if why else '✓')
        rows.append(row)
    return rows, nd


# ============================================================ 1. revue ====
def revue():
    d = Doc('Revue critique du projet', 'Réseau Wi-Fi intelligent — Revue critique')
    d.cover('Dossier complémentaire · Revue critique', 'Revue critique du projet',
            'Chaque partie examinée : choix, forces, faiblesses, corrections',
            COVER + [('Version du code', 'branche fix/wifi-ssids-dmz-uplink, commit %s + corrections du 2026-12-03' % commit())],
            'Décembre 2026')
    d.toc(levels='1-2')

    d.h1('Objet et méthode', new_page=False)
    d.p('Ce dossier examine le projet partie par partie avec un regard critique : ce qui est solide, ce qui est fragile, '
        'ce qui a été corrigé et ce qui reste à faire. Il complète le Rapport technique (conception), le Guide du code '
        '(fonctionnement) et la Partie IA (expériences hors ligne) sans les répéter.', align='justify')
    d.p('Sources utilisées, et elles seules :', after=2)
    d.bullets([('Le code', 'du dépôt (fonctions, constantes et nombres de lignes cités tels quels) ;'),
               ('L\'exécution du 2026-12-03', '(journal de démarrage, vérification de démarrage, journal du module '
                'Intelligent Wi-Fi et captures d\'écran de la topologie connectivity-office-dmz) ;'),
               ('docs/rapport/results.json', 'pour les résultats hors ligne de l\'IA.')])
    d.callout('Règle de ce dossier', 'Aucun chiffre n\'est estimé ni inventé. Quand une valeur n\'a pas été mesurée, '
              'le texte le dit et indique comment la mesurer (docs/rapport/qos_measure.py).')
    d.p('Échelle de gravité utilisée dans les tableaux : **Bloquant** (une fonction annoncée ne marche pas), '
        '**Majeur** (résultat faux ou trompeur, sécurité), **Mineur** (confort, lisibilité, dette technique).')

    d.h1('Vue d\'ensemble des composants')
    comp = [('src/top/launcher.py', 'Lanceur : choix de la topologie, éditeur ou simulation'),
            ('src/top/main.py', 'Charge la topologie, construit le réseau, démarre le viewer et l\'API'),
            ('src/top/libs/custom_edit.py', 'Éditeur Tkinter, formats de topologie, build_network'),
            ('src/top/libs/custom_gui.py', 'Bibliothèque du simulateur : configuration réseau, vérification, '
             'mesures, routines, API JSON-RPC, viewer 3D'),
            ('src/wifi/intelligent_wifi.py', 'Module Intelligent Wi-Fi (add-on) : handoff par IA'),
            ('src/wifi/sdn_controller.py', 'Contrôleur SDN optionnel (non utilisé par le bureau)'),
            ('src/ai/planner.py', 'IA hors ligne : jeux de données, modèles, cartes, placement, canaux'),
            ('src/ai/forest.py', 'Forêt aléatoire en Python pur (CART, JSON)'),
            ('src/ai/main.py', 'Point d\'entrée de l\'IA')]
    d.table(['Fichier', 'Lignes', 'Rôle'], [[p, str(lines(p)), r] for p, r in comp],
            'Composants et taille (lignes comptées sur la version courante)', [5.6, 1.6, 9.4], size=9)
    d.p('Le déséquilibre saute aux yeux : deux fichiers (custom_gui.py et custom_edit.py) portent presque tout le projet. '
        'C\'est la principale dette technique (voir la partie Simulateur).', align='justify')

    # ------------------------------------------------------------ python
    d.h1('Pourquoi des fonctions Python plutôt que des commandes du terminal Mininet')
    d.p('Dans Mininet-WiFi, presque tout peut se faire à la main dans la console : `mininet-wifi> r1 iptables -A FORWARD ...`, '
        '`sta1 wpa_cli reconnect`, `ovs-vsctl set port ... tag=10`. Le projet fait le choix inverse : chaque action est une '
        'fonction Python qui produit ou exécute ces commandes. Ce chapitre explique ce choix, montre où il apporte quelque '
        'chose de concret, et où il coûte.', align='justify')

    d.h2('Ce que fait la console Mininet et pourquoi elle ne suffit pas')
    d.p('Une commande tapée dans la console passe par `node.cmd()` : elle est écrite dans le shell interactif du nœud, '
        'puis la sortie est lue jusqu\'au retour de l\'invite. Conséquences :', align='justify')
    d.bullets([('Une seule commande à la fois par nœud.', 'Le shell du nœud est occupé ; une deuxième commande attend '
                '(ou se mélange). C\'est pourquoi l\'API refuse une action pendant qu\'un terminal travaille sur le '
                'nœud (erreur Busy, code -32004).'),
               ('Pas de code de retour fiable.', 'La console renvoie du texte ; un échec se lit dans la sortie.'),
               ('Pas de délai maximal.', 'Une commande qui bloque bloque la console.'),
               ('Citations du shell.', 'Une valeur contenant des espaces ou des caractères spéciaux (SSID, commentaire '
                'iptables) doit être protégée à la main.'),
               ('Aucune trace de ce qui a été fait.', 'Rien ne permet de défaire proprement à l\'arrêt.')])

    d.h2('Les principes retenus dans le code')
    d.numbered([
        '**Des listes d\'arguments, pas des chaînes shell.** `_pexec(node, argv)` et `run_command(argv, timeout, node)` '
        'lancent le programme avec `node.popen(argv)` : pas de shell, donc ni problème de citation ni injection, un code de '
        'retour, un délai maximal (TimeoutError), et le shell interactif du nœud reste libre.',
        '**La configuration est calculée par des fonctions pures.** `hostapd_conf`, `router_plan`, `firewall_rules`, '
        '`nat_plan`, `dmz_rules`, `isolation_flows`, `policy_verdict` prennent la topologie et rendent des listes de '
        'commandes ou un verdict. Elles ne touchent pas au système : on peut les vérifier sans root (ce dossier calcule '
        'ses matrices de filtrage avec `policy_verdict`).',
        '**Idempotent et réversible.** Chaînes iptables dédiées (WIM-FW, WIM-DMZ, WIM-NAT-*), test `-C` avant `-A`, '
        'règles OpenFlow marquées par un cookie (0x57494d, 0x57494d49) pour être retirées sans toucher aux autres, règle '
        'udev dans /run supprimée à l\'arrêt, liste `cleanups` rejouée par `NetConfig.stop()`.',
        '**Lire l\'état réel plutôt que croire la comptabilité.** L\'association est vérifiée par le BSSID que rapporte '
        '`iw dev <intf> link`, la disponibilité d\'un SSID par `hostapd_cli status` : la vérification de démarrage a ainsi '
        'détecté les SSID muets causés par NetworkManager.',
        '**Sorties structurées.** `ip -j address`, `ip -j -s link`, `iperf3 -J` sont lus en JSON plutôt que découpés '
        'à la main.',
        '**Parallélisme.** La vérification lance jusqu\'à 16 sondes ping en parallèle (PING_WORKERS), impossible '
        'à travers le shell unique de chaque nœud.',
        '**Agir là où aucune commande n\'existe.** Les SSID supplémentaires d\'un AP émettent depuis leur propre BSSID ; '
        'wmediumd ne relayait que les adresses connues au démarrage. `install_wmediumd_bss` enveloppe l\'appel de '
        'Mininet-WiFi qui démarre wmediumd pour y ajouter ces BSSID : aucune commande du terminal ne peut faire cela.',
        '**Exposer les actions à d\'autres programmes.** Le serveur JSON-RPC (SimServer, 127.0.0.1 uniquement, clé '
        'vérifiée par `hmac.compare_digest`) permet au module IA de piloter la simulation sans console.'])

    d.h2('Correspondance commande du terminal / fonction Python')
    d.table(['Tâche', 'À la main dans la console', 'Dans le code', 'Ce que la fonction ajoute'], [
        ['VLAN sur le routeur', '`ip link add link r1-eth0 name r1-eth0.10 type vlan id 10`', '`router_plan`, `apply_routers`',
         'Toutes les VLAN d\'un coup, déplacement de l\'adresse du trunk (`_move_trunk_ip`)'],
        ['Port de commutateur', '`ovs-vsctl set port X tag=10`', '`ovs_port_cmd`, `apply_ports`', 'Access / trunk lus dans la topologie'],
        ['SSID et sécurité', 'écrire un hostapd.conf', '`hostapd_conf`, `apply_security`', '3 BSS par radio, BSSID dérivés, '
         'secrets en 0600 dans un dossier 0700'],
        ['Pare-feu', '`r1 iptables -A FORWARD ...`', '`firewall_rules`, `apply_firewalls`', 'Chaîne dédiée, INPUT + FORWARD, '
         'retrait propre'],
        ['NAT / redirections', '`iptables -t nat -A POSTROUTING -j MASQUERADE`', '`nat_plan`, `apply_nat`', 'PAT, statique, '
         'dynamique, redirections avec l\'acceptation FORWARD correspondante'],
        ['Isolation des invités', '`ovs-ofctl add-flow s1 ...`', '`isolation_flows`, `apply_isolation`', 'Mêmes règles sur '
         'tous les ponts OVS, cookie propre'],
        ['Forcer une association', '`sta1 wpa_cli reconnect`', '`force_connect`, `_ap_bss`, `wpa_pin_bssid`',
         'Choix du BSS exact (y compris 2e/3e SSID), vérification par BSSID, délai adapté à EAP'],
        ['Tester la connectivité', '`sta1 ping -c 2 h1`', '`Validator`', 'Paires en parallèle, 2e essai, verdict '
         'BLOCKED quand la politique bloque'],
        ['Mesurer le débit', '`iperf3 -s` puis `iperf3 -c`', '`get_measures(kind="throughput")`', 'Serveur lancé et arrêté '
         'automatiquement, résultat JSON'],
        ['NetworkManager', '`nmcli device set X managed no`', '`nm_unmanage_hwsim`', 'Règle udev posée avant la création '
         'des interfaces, retirée à l\'arrêt']],
        'Même tâche à la main et dans le code', [3.0, 4.6, 3.8, 5.2], size=8)

    d.h2('Ce que ce choix coûte')
    d.bullets([('Volume et couplage.', 'Le simulateur tient en un fichier de %d lignes qui mélange fonctions pures, '
                'configuration système, API et interface graphique.' % lines('src/top/libs/custom_gui.py')),
               ('Dépendance aux formats de sortie.', 'Une partie de l\'état est encore lue dans le texte de `wpa_cli`, '
                '`iw` ou `hostapd_cli` ; un changement de version de ces outils peut casser une lecture sans erreur visible.'),
               ('Coût des sous-processus.', 'L\'activité des stations interroge `wpa_cli status` chaque seconde '
                '(STATE_S = 1.0) pour chaque station gérée : avec beaucoup de stations, c\'est beaucoup de processus.'),
               ('Erreurs tolérées, donc parfois silencieuses.', '`NetConfig.apply` continue si une étape échoue '
                '(« one broken section never kills the sim ») : la simulation démarre partiellement configurée et '
                'seul un message *** config le signale.'),
               ('Tests absents du dépôt.', 'Les fonctions pures sont conçues pour être testées sans root, mais aucun '
                'fichier de test n\'est suivi par Git : la promesse n\'est pas tenue.')])
    d.callout('Verdict', 'Le choix est justifié : il rend possibles le parallélisme, la vérification automatique, le '
              'pilotage par l\'IA et un arrêt propre, que la console ne permet pas. Il faut maintenant en payer la dette : '
              'découper custom_gui.py et ajouter les tests unitaires des fonctions pures.')

    # ------------------------------------------------------------ parts
    d.h1('Revue partie par partie')
    parts = [
        ('Lanceur et points d\'entrée',
         ['Un seul point d\'entrée (`src/top/launcher.py`) pour l\'éditeur et la simulation.',
          '`main.py` reste court (%d lignes) : il enchaîne chargement, construction et démarrage.' % lines('src/top/main.py')],
         ['Les exécutables livrés (`mininet-launcher`, `libs/miniedit`) peuvent être en retard sur le code source : '
          'tester avec le lanceur Python, comme le rappelle CLAUDE.md.',
          'Tout tourne en root (`sudo python3 ...`), y compris l\'interface graphique.'],
         ['Séparer la partie privilégiée (construction du réseau) de l\'interface, qui n\'a pas besoin de root.']),
        ('Éditeur (custom_edit.py)',
         ['Deux formats acceptés (normalisé et personnalisé) et les anciens exemples.',
          'Check network avant de lancer une simulation.'],
         ['Fichier de %d lignes.' % lines('src/top/libs/custom_edit.py'),
          'Des liens Wi-Fi enregistrés dans le sens AP → station étaient tracés mais mal comptés (corrigé dans '
          '`normalized_to_doc`).'],
         ['Valider le sens et l\'unicité des liens au chargement et l\'afficher dans Check network.']),
        ('Simulateur et configuration réseau (custom_gui.py, NetConfig)',
         ['11 étapes de configuration ordonnées (SSID, ports, routeurs, DHCP, pare-feu, isolation, DMZ, NAT, uplink, '
          'stations, commandes).',
          'Corrections déjà validées : règle udev contre NetworkManager, BSSID supplémentaires dans wmediumd.'],
         ['Le module mêle tout : un bogue de l\'interface peut toucher la configuration.',
          'Une étape en échec ne bloque pas le démarrage.'],
         ['Découper en modules (config, validation, api, viewer) ; rendre visibles dans la vérification les étapes en échec.']),
        ('Vérification de démarrage (Validator)',
         ['Sépare interfaces, liens, AP, association, IPv4, passerelle, pings, contrôleurs.',
          'Attend jusqu\'à 60 s avec des SSID enterprise (WIFI_SETTLE_ENTERPRISE).'],
         ['Avant le 2026-12-03 : un ping bloqué par le pare-feu était marqué FAIL, une source sans adresse donnait FAIL '
          '« Network is unreachable », et deux paquets à 0,2 s donnaient des résultats qui changeaient d\'une exécution '
          'à l\'autre (ex. sta1 → sta7 FAIL mais sta9 → sta7 PASS, même VLAN).',
          'Seul ICMP est testé : une redirection de port (TCP 80/443 vers web1) n\'est pas vérifiée.'],
         ['Fait : statut BLOCKED calculé par `policy_verdict`, deuxième essai, UNKNOWN sans adresse, ligne de synthèse.',
          'À faire : tests TCP des services et des redirections ; vérifier aussi qu\'un flux attendu ouvert l\'est bien.']),
        ('Sécurité Wi-Fi',
         ['SSID par usage, chacun dans son VLAN ; 802.1X avec FreeRADIUS ; secrets hors Git.'],
         ['Le schéma du rapport technique annonce WPA3-Enterprise pour Staff et Admin ; le journal de l\'exécution indique '
          '`wpa2-enterprise`. Le document et la topologie divergent.',
          'Les invités se joignaient entre eux d\'un AP à l\'autre (sta2 → sta4 PASS) : l\'option « isolated » '
          'ne réglait que `ap_isolate` (même AP).'],
         ['Fait : isolation aussi sur les commutateurs (`isolation_flows`).',
          'Aligner la topologie et le rapport (WPA3 ou WPA2, mais le même partout).']),
        ('Pare-feu, DMZ et NAT',
         ['DMZ classique à un pare-feu (three-legged), chaîne WIM-DMZ, PAT et deux redirections.',
          'Le comportement mesuré correspond à la politique (voir Architecture).'],
         ['Le blocage interne ne couvrait que 192.168.0.0/16 : 10/8, 172.16/12 et 169.254/16 restaient joignables, ce '
          'qui compte avec l\'uplink réel (réseau de l\'ordinateur hôte).',
          'Le serveur DMZ pouvait ouvrir n\'importe quelle connexion vers Internet.',
          'Pas de rejet des paquets INVALID.'],
         ['Fait : INVALID DROP dans la chaîne générée.', 'Proposé (script fourni) : jeu de règles revu, détaillé dans '
          'le dossier Architecture.']),
        ('API et modules (add-ons)',
         ['Écoute sur 127.0.0.1 seulement, ports 47800-47899, clé comparée en temps constant, registre qui ne garde que '
          'le SHA-256 de la clé.'],
         ['La clé est affichée en clair dans le terminal et dans la barre d\'état du viewer, donc dans les captures : '
          'pendant ce travail, une clé s\'est retrouvée dans une capture et un copier-coller.',
          'Une clé passée en argument (`--key=`) reste dans l\'historique du shell.'],
         ['Masquer la clé par défaut (touche Y pour la copier, sans l\'afficher) ; préférer la saisie masquée.']),
        ('Module Intelligent Wi-Fi',
         ['Décision par deux modèles (débit, risque), anticipation sur la routine, repli sur une règle simple.'],
         ['Bloquant le 2026-12-03 : tout déplacement vers un 2e ou 3e SSID échouait (« no SSID called ... », -32002) ; '
          'les autres finissaient souvent par « did not join yet ». Les échecs étaient retentés toutes les 3 s.'],
         ['Fait : `_ap_bss` trouve le BSS de chaque SSID, `wpa_pin_bssid` vise le bon AP, attente de 25 s pour EAP, '
          'pause croissante (15 s → 60 s) après un échec. Détails dans le dossier IA.']),
        ('IA hors ligne (planner.py, forest.py)',
         ['Modèles en JSON (jamais pickle), entraînement sans scikit-learn possible, comparaison à des références.'],
         ['Données entièrement modélisées : le modèle apprend une formule connue (voir dossier IA).'],
         ['Entraîner aussi sur des mesures réelles (`dataset_live`, `qos_measure.py`).']),
        ('Contrôleur SDN',
         ['Présent et court (%d lignes).' % lines('src/wifi/sdn_controller.py')],
         ['Non utilisé par le laboratoire de bureau (OVS en standalone, « standalone bridge has no controller »).'],
         ['Le garder comme option documentée, ou le retirer du parcours principal.'])]
    for title, good, bad, todo in parts:
        d.h2(title)
        d.p('**Points forts**', after=1)
        d.bullets(good)
        d.p('**Faiblesses constatées**', after=1)
        d.bullets(bad)
        d.p('**Recommandations**', after=1)
        d.bullets(todo)

    d.h1('Anomalies du 2026-12-03 et corrections')
    d.p('Toutes les anomalies ci-dessous ont été observées dans l\'exécution du 2026-12-03 (journaux et captures). '
        'Les corrections sont dans le code ; leur effet reste à confirmer par une nouvelle exécution.', align='justify')
    d.table(['Symptôme observé', 'Cause trouvée dans le code', 'Correction', 'Gravité'], [
        ['« no SSID called \'ap3/Corp-Staff\' » à chaque déplacement vers un SSID qui n\'est pas le 1er de l\'AP',
         '`_wintf(ap, ssid)` ne cherchait que dans `wintfs` (1er SSID) ; les BSS supplémentaires n\'y sont pas',
         '`NetOps._ap_bss` : BSSID du SSID via la topologie et `wim_extra_bss`', 'Bloquant'],
        ['« did not join ap4 yet » même quand le SSID est trouvé',
         '`wpa_rejoin` relance la connexion sans viser d\'AP : wpa_supplicant prend le BSS le plus fort ; attente 8 s '
         'trop courte pour EAP', '`wpa_pin_bssid` (ROAM ou bssid épinglé puis libéré), attente MANUAL_GRACE_S = 25 s',
         'Majeur'],
        ['Mêmes échecs retentés toutes les 3 s', 'Aucune mémoire des échecs dans `apply_moves`',
         'Pause de 15 s doublée jusqu\'à 60 s par station', 'Mineur'],
        ['sta3, sta8 associées sans adresse DHCP après 60 s', 'udhcpc par défaut : 3 essais puis 20 s de pause, '
         'perdus pendant l\'ouverture de session EAP', '5 essais espacés de 2 s, pause 3 s (`-t 5 -T 2 -A 3`)',
         'Majeur'],
        ['sta2 (guest, ap3) joint sta4 (guest, ap2)', '`ap_isolate` n\'agit que dans un même AP',
         '`isolation_flows` sur tous les ponts OVS', 'Majeur'],
        ['Pings bloqués par la politique comptés FAIL', 'Le vérificateur ignorait la politique',
         '`policy_verdict` → statut BLOCKED', 'Mineur'],
        ['Résultats de ping qui changent selon le sens', '2 paquets à 0,2 s, dont le premier sert souvent à l\'ARP',
         'Deuxième essai de 3 paquets', 'Mineur'],
        ['« Network is unreachable » compté FAIL pour sta8 sans adresse', 'Source sans IPv4 non détectée',
         'UNKNOWN « source has no IPv4 address »', 'Mineur'],
        ['Rapport IA : sta3 « ok » alors que non connectée', 'Verdict par défaut',
         '« not connected, no AP to try »', 'Mineur'],
        ['(trouvé en relisant le code) Une adresse bannie atteint quand même web1 par la redirection',
         'WIM-DMZ et WIM-NAT-FWD sont insérées en tête de FORWARD après WIM-LISTS : ordre final NAT-FWD, DMZ, '
         'LISTS, FW, et l\'ACCEPT du DNAT passe avant le bannissement', '`_chain` remet WIM-LISTS en tête', 'Majeur']],
        'Anomalies observées et corrections', [4.4, 4.6, 5.0, 1.8], size=8)
    d.p('Deux points observés n\'ont pas de correction dans le code :', after=2)
    d.bullets([('La ligne pointillée violette', 'entre une station et ap1 (capture 4) n\'est pas un lien manquant : '
                'c\'est l\'état « connecting » (ouverture de session en cours), tracé exprès.'),
               ('Une station hors du bâtiment', '(capture 2 et 4) : les objectifs des routines aléatoires sont déjà '
                'filtrés à l\'intérieur des murs ; la cause n\'est pas identifiée sans savoir quelle station c\'est '
                'et si elle a une routine ou une position initiale hors du plan.')])

    d.h2('Deuxième série (soir du 2026-12-03) : itinérance et médium radio')
    d.p('Les corrections ci-dessus ont été confirmées par une nouvelle exécution (161 puis 180 tests réussis). Les '
        'mesures ont ensuite révélé les anomalies suivantes, corrigées et mesurées à leur tour :', align='justify')
    d.table(['Symptôme mesuré', 'Cause', 'Correction', 'Effet mesuré'], [
        ['Handoff de 12,9 s, certains en échec après 26 s', 'reconnexion complète : 802.1X, RADIUS, 4 temps',
         '802.11r (plan A : un hostapd par AP, clés par le pont wimft0)', '0,6 à 0,8 s (15 mesures)'],
        ['7 à 45 % de pertes de ping, stations immobiles', 'wmediumd : tampon netlink de 32 Ko saturé par les accusés '
         'de réception, trames rejetées par hwsim', 'wmediumd recompilé : sans accusés, tampon de 8 Mo', '0 % ; 0 rejet'],
        ['Stations mobiles coupées ~14 s', 'règle de portée : déconnexion, puis wpa_supplicant inactif 13,7 s',
         'itinérance avant rupture (85 % → AP à moins de 70 %)', 'aucune déconnexion en 120 s'],
        ['sta1 renvoyée ap3 ↔ ap5, 17,8 % de pertes', 'IA et règle de portée se contredisent',
         'IA : cibles à moins de 80 % de la portée ; handoff en cours protégé', 'à mesurer'],
        ['Ping-pong de l\'auto-pilote', 'aucune mémoire de l\'AP quitté', 'pas de retour avant 60 s ; attente 10 s',
         '5 blocages journalisés en 5 min']],
        'Anomalies de la deuxième série et corrections', [4.2, 4.6, 4.8, 3.0], size=8)

    d.h1('Axes de polissage')
    d.table(['Priorité', 'Action', 'Pourquoi'], [
        ['1', 'Mesurer l\'effet de la dernière correction (IA / règle de portée) sur sta1 et sta2', 'Rien n\'est '
         'acquis avant une exécution réelle'],
        ['1', 'Mesurer la QoS auto-pilote coupé puis allumé (`qos_measure.py`)', 'Chiffrer l\'apport de l\'IA'],
        ['1', 'Livrer le correctif de wmediumd avec le projet (fichier patch + note)', 'Sans lui, les pertes reviennent '
         'sur une autre machine'],
        ['2', 'Tests unitaires des fonctions pures (hostapd_conf, firewall_rules, nat_plan, policy_verdict, '
         'isolation_flows, _ap_bss)', 'Sécuriser les prochaines modifications'],
        ['2', 'Aligner rapport et topologie (WPA2/WPA3, isolation des invités, plan de canaux)', 'Cohérence du livrable'],
        ['2', 'Appliquer le jeu de règles revu (script fourni, avec sauvegarde)', 'Fermer 10/8, 172.16/12, 169.254/16 ; '
         'limiter la DMZ'],
        ['3', 'Découper custom_gui.py (config / validation / API / viewer)', 'Lisibilité, risques de régression'],
        ['3', 'Masquer la clé de l\'API à l\'écran', 'Éviter les fuites par capture'],
        ['3', 'Vérifier les services TCP et les redirections dans le Validator', 'ICMP ne dit pas si le site web répond'],
        ['3', 'Entraîner l\'IA sur des mesures réelles', 'Sortir de l\'apprentissage d\'une formule']],
        'Axes de polissage par priorité', [1.6, 8.6, 6.4], size=8.5)
    return d.save(os.path.join(RAP, 'Revue_Critique_Projet.docx'))


# ===================================================== 2. architecture ====
def architecture():
    d = Doc('Architecture de la topologie et des protocoles',
            'Réseau Wi-Fi intelligent — Architecture et protocoles')
    d.cover('Dossier complémentaire · Architecture', 'Architecture de la topologie et des protocoles',
            'Topologie de bureau avec DMZ : couches, adressage, sécurité, filtrage',
            COVER + [('Topologie', 'connectivity-office-dmz (locale, hors Git)'),
                     ('Version du code', 'commit %s + corrections du 2026-12-03' % commit())], 'Décembre 2026')
    d.toc(levels='1-2')

    d.h1('Vue d\'ensemble', new_page=False)
    d.p('La topologie reproduit un bureau : 7 points d\'accès (ap1 à ap7) diffusant chacun trois SSID, 10 stations, '
        'un commutateur Open vSwitch s1, un routeur Linux r1 qui sert de passerelle à tous les VLAN et de pare-feu, '
        'un serveur interne h1, un serveur RADIUS h_radius, un serveur web en DMZ web1 et un hôte hwan qui joue Internet. '
        'Les valeurs de ce dossier viennent du journal de démarrage du 2026-12-03 ; le fichier de topologie, qui contient '
        'des secrets, n\'a pas été lu.', align='justify')
    d.figure(f('dz_topologie.png'), 'Topologie de bureau avec DMZ, telle que démarrée le 2026-12-03', 16.5)
    d.callout('Écart avec le rapport technique', 'Le schéma arch_reseau.png du rapport technique indique WPA3-Enterprise '
              'pour Staff et Admin et des canaux 1/6/11 ; le journal de démarrage indique wpa2-enterprise et le canal '
              'n\'y figure pas. Ce dossier suit le journal.')

    d.h1('Plan d\'adressage')
    d.table(['VLAN', 'Usage', 'Sous-réseau', 'Passerelle (r1)', 'Membres observés', 'Adressage'], [
        ['10', 'staff', '192.168.10.0/24', '192.168.10.1', 'Corp-Staff : sta1, 3, 6–10', 'DHCP dhcp-staff (r1-lan.10)'],
        ['20', 'guest', '192.168.20.0/24', '192.168.20.1', 'Corp-Guest : sta2, sta4', 'DHCP dhcp-guest (r1-lan.20)'],
        ['30', 'serveurs', '192.168.30.0/24', '192.168.30.1', 'h1 .10, h_radius .20', 'statique'],
        ['40', 'admin', '192.168.40.0/24', '192.168.40.1', 'Corp-Admin : sta5', 'DHCP dhcp-admin (r1-lan.40)'],
        ['50', 'gestion', '192.168.50.0/24', '192.168.50.1', 'ap1–ap7 .101–.107, s1 .110', 'statique (apN-mgmt)'],
        ['60', 'DMZ', '192.168.60.0/24', '192.168.60.1', 'web1 .10', 'statique'],
        ['—', 'WAN', '192.0.2.0/24', '—', 'r1-wan .1, hwan .2', 'statique (TEST-NET-1)'],
        ['—', 'RADIUS', '10.254.254.1 ↔ .2', '—', 'hostapd (racine) ↔ FreeRADIUS', 'veth'],
        ['—', 'uplink (option)', '10.254.255.0/30', '—', 'wim-up0 ↔ <hôte>-up', 'veth, désactivé par défaut']],
        'Plan d\'adressage', [1.1, 1.8, 3.0, 2.6, 4.2, 3.9], size=8)
    d.p('Les stations DHCP ont reçu des adresses de .103 à .112 dans leur VLAN (journal des pings). Les plages exactes '
        'des serveurs DHCP sont dans le fichier local et ne sont pas reproduites ici.', align='justify')

    d.h1('Couche physique simulée')
    d.bullets([('Radios :', 'mac80211_hwsim crée des radios Wi-Fi virtuelles dans le noyau ; chaque station et chaque AP '
                'en a une.'),
               ('Médium :', 'wmediumd relaie les trames entre radios selon leur position. Il ne connaît que les adresses '
                'déclarées à son démarrage : les BSSID des 2e et 3e SSID y sont ajoutés par `install_wmediumd_bss`, '
                'avec la position et la puissance de l\'AP, et suivent l\'AP s\'il bouge.'),
               ('BSSID :', 'le 1er SSID utilise l\'adresse de la radio ; le i-ème SSID supplémentaire une adresse '
                'administrée localement (`bss_mac` : premier octet | 0x02, dernier octet + i).'),
               ('Propagation :', 'le modèle est réglé dans la topologie (section network) ; l\'éditeur et l\'IA '
                'l\'estiment avec log-distance et les pertes des murs (`wall_loss`).')])

    d.h1('Couche 2 : 802.11, ponts et VLAN 802.1Q')
    d.p('Chaque AP est un pont Open vSwitch. hostapd crée une interface par SSID (apN-wlan1, apN-wlan1-1, apN-wlan1-2), '
        'chacune ajoutée au pont comme port access du VLAN de son SSID. Le lien AP–s1 est un trunk ; s1, en fail-mode '
        'standalone, se comporte en commutateur à apprentissage (action NORMAL) ; le lien s1–r1 est un trunk vers les '
        'sous-interfaces VLAN du routeur.', align='justify')
    d.bullets([('Gestion :', 'chaque AP et s1 reçoivent un port interne apN-mgmt / s1-mgmt dans le VLAN 50, avec '
                '`arp_ignore=1` et `rp_filter=2` (journal) pour que ces adresses ne répondent que sur leur interface. '
                's1 a une route vers le VLAN admin via 192.168.50.1.'),
               ('NetworkManager :', 'une règle udev (`NM_UNMANAGED=1`, /run/udev/rules.d/99-wim-hwsim-nm-unmanaged.rules) '
                'empêche NetworkManager de reprendre les interfaces des SSID supplémentaires.'),
               ('Isolation des clients :', '`ap_isolate=1` bloque les échanges entre clients d\'un même AP ; '
                '`isolation_flows` (ajouté) bloque, sur les ponts OVS, IP et ARP entre deux adresses d\'un VLAN isolé, '
                'sauf vers ou depuis la passerelle.')])
    d.table(['Priorité', 'Règle OpenFlow (VLAN isolé guest)', 'Effet'], [
        ['64600', 'ip, nw_src=192.168.20.0/24, nw_dst=192.168.20.1 → NORMAL', 'vers la passerelle'],
        ['64600', 'ip, nw_src=192.168.20.1 → NORMAL', 'réponses de la passerelle'],
        ['64600', 'arp, arp_tpa=192.168.20.1 / arp_spa=192.168.20.1 → NORMAL', 'ARP avec la passerelle'],
        ['64500', 'ip, nw_src=192.168.20.0/24, nw_dst=192.168.20.0/24 → drop', 'invité → invité'],
        ['64500', 'arp, arp_spa=…/24, arp_tpa=…/24 → drop', 'ARP entre invités']],
        'Règles d\'isolation générées par isolation_flows (cookie 0x57494d49)', [1.8, 9.8, 5.0], size=8.5)
    d.p('Le DHCP (source 0.0.0.0, destination diffusion) ne correspond à aucune règle de blocage et passe.')

    d.h1('Accès et authentification')
    d.figure(f('dz_sequence.png'), 'Connexion d\'une station Corp-Staff : 802.11, 802.1X/EAP, RADIUS, 4 temps, DHCP', 16)
    d.h2('Corp-Guest : WPA2-PSK')
    d.p('La clé PMK dérive directement de la phrase de passe et du SSID ; après l\'association, la poignée de main en '
        '4 temps établit les clés de session. Simple, mais la phrase de passe est partagée par tous les invités.',
        align='justify')
    d.h2('Corp-Staff et Corp-Admin : WPA2-Enterprise (802.1X)')
    d.p('hostapd joue l\'authentificateur : il relaie EAP entre la station et FreeRADIUS (h_radius) par RADIUS sur une '
        'paire veth (10.254.254.1 côté hostapd, dans l\'espace de noms racine, 10.254.254.2 côté FreeRADIUS). Chaque '
        'connexion passe par authdb.py (rlm_exec), donc les décisions suivent la base de comptes en cours d\'exécution. '
        'FreeRADIUS renvoie la clé maîtresse, puis la poignée de main en 4 temps a lieu comme en PSK. L\'ouverture de '
        'session prend plus de temps qu\'en PSK : c\'est la raison de l\'attente de 60 s au démarrage et de 25 s lors '
        'd\'un handoff.', align='justify')

    d.h1('Couche 3 : routage, DHCP, NAT')
    d.bullets([('Routeur sur un bras :', 'r1 a une sous-interface par VLAN sur son trunk ; il route entre elles et vers '
                'r1-wan.'),
               ('DHCP :', 'dnsmasq écoute sur r1-lan.10, .20 et .40 ; les stations utilisent busybox udhcpc '
                '(5 essais à 2 s, pause 3 s depuis la correction).'),
               ('PAT :', 'NAT « internet » sur r1 vers r1-wan (8 règles) ; les réseaux internes sortent avec l\'adresse '
                '192.0.2.1.'),
               ('Redirections :', 'TCP 80 et 443 arrivant sur r1-wan → web1 (DNAT dans WIM-NAT-PRE, acceptation '
                'ctstate DNAT dans WIM-NAT-FWD).')])
    d.figure(f('dz_filtrage.png'), 'Ordre des chaînes traversées sur r1', 15.5)
    d.p('Chaque étape insérait sa chaîne en tête de FORWARD ; les listes de bannissement (WIM-LISTS), posées avec le '
        'pare-feu, se retrouvaient derrière WIM-NAT-FWD et WIM-DMZ. Une adresse bannie pouvait donc encore atteindre '
        'web1 par la redirection de port. `NetConfig._chain` remet désormais WIM-LISTS en tête.', align='justify')

    d.h1('Politique de filtrage')
    d.h2('Jeu de règles actuel')
    d.p('Le jeu de règles de r1 documenté (docs/wifi-ssids-dmz-uplink.md §5), politique par défaut drop : pings vers '
        'chaque passerelle, DHCP, staff → h1, admin → tout, tout → web1 en TCP 80/443, blocage de l\'adresse publique, '
        'blocage de 192.168.0.0/16, puis Internet pour staff, guest et DMZ.', align='justify')
    rows, _ = matrix(False)
    names = [e[0].split(' ')[0] + '\n' + e[0].split(' ', 1)[1] if ' ' in e[0] else e[0] for e in ENDPOINTS]
    d.table(['De \\ vers'] + names, rows, 'Ping (ICMP) autorisé par la politique actuelle, calculé par policy_verdict',
            [2.6] + [1.75] * len(ENDPOINTS), size=7.5)
    d.p('✓ : la politique laisse passer le premier paquet ; ✗ : r1 le rejette. Ce tableau est calculé, pas mesuré. '
        'Comparé aux pings de l\'exécution du 2026-12-03 sur ces 56 paires, il diffère sur deux cases : sta5 → sta1 et '
        'sta4 → hwan ont échoué alors que la politique les autorise. Ce sont des échecs du réseau sans fil ou des sondes '
        '(sta1 a perdu son association pendant l\'exécution), pas du pare-feu ; le deuxième essai ajouté au Validator '
        'vise ce cas.', align='justify')
    d.h2('Critique du jeu actuel')
    d.bullets([('Plages privées incomplètes :', 'seul 192.168.0.0/16 est bloqué ; 10.0.0.0/8, 172.16.0.0/12 et '
                '169.254.0.0/16 restent joignables par les règles « Internet ». Avec l\'uplink réel, cela peut ouvrir '
                'le réseau de l\'ordinateur hôte.'),
               ('DMZ trop libre vers l\'extérieur :', 'web1 peut ouvrir n\'importe quelle connexion vers Internet ; un '
                'serveur compromis devient un relais.'),
               ('Invités entre eux :', 'non isolés d\'un AP à l\'autre (voir couche 2).'),
               ('Paquets INVALID :', 'pas de règle ; ajoutée dans la chaîne générée.'),
               ('Ordre et performance :', 'avec le suivi de connexions, seul le premier paquet d\'un flux parcourt les '
                'règles (ESTABLISHED,RELATED est en tête) ; à cette échelle, réordonner pour la vitesse ne change rien. '
                'L\'ordre compte pour la sécurité (les blocages internes avant les accès Internet).')])
    d.h2('Jeu de règles proposé')
    _, nd = matrix(True)
    rr = []
    for i, r in enumerate(nd['firewalls'][0]['rules'], 1):
        rr.append([str(i), r['action'], r.get('src', 'any'), r.get('dst', 'any'), r.get('proto', 'any'),
                   r.get('port', ''), r.get('comment', '')])
    d.table(['#', 'Action', 'Source', 'Destination', 'Proto', 'Port', 'Rôle'], rr,
            'Règles proposées pour r1 (défaut drop), appliquées par le script firewall_office.py', [0.8, 1.4, 2.2, 3.0, 1.3, 1.1, 6.8],
            size=7.5)
    rows2, _ = matrix(True)
    d.table(['De \\ vers'] + names, rows2, 'Ping (ICMP) avec les règles proposées et l\'isolation des invités',
            [2.6] + [1.75] * len(ENDPOINTS), size=7.5)
    rows3, _ = matrix(True, proto='tcp', port=443)
    d.table(['De \\ vers'] + names, rows3, 'TCP 443 (HTTPS) avec les règles proposées', [2.6] + [1.75] * len(ENDPOINTS),
            size=7.5)
    d.p('Différences voulues : guest → guest bloqué ; web1 → Internet limité à HTTP(S), DNS et NTP (web1 → hwan en ICMP '
        'devient ✗) ; aucune autre destination privée. Les autres cases ne changent pas.', align='justify')
    d.callout('Appliquer le jeu proposé', ['Le fichier de topologie est local et contient des secrets : il est modifié par '
              'un script que l\'opérateur lance (sauvegarde .bak, affiche seulement noms, adresses et règles) :',
              '`python3 firewall_office.py <topologie>.json` (aperçu), puis `--write`. Option `--strict-guest` : invités '
              'limités au web et au DNS.'])

    d.h1('Exemple de bout en bout')
    d.numbered(['sta1 s\'associe à un BSS Corp-Staff, s\'authentifie par 802.1X, obtient 192.168.10.x par DHCP sur '
                'r1-lan.10.',
                'Un paquet vers Internet part sur sa radio, entre dans le pont OVS de l\'AP par le port access du VLAN 10, '
                'sort tagué 10 sur le trunk, traverse s1, arrive sur r1-lan.10.',
                'r1 le route vers r1-wan : FORWARD (WIM-LISTS, WIM-NAT-FWD, WIM-DMZ, WIM-FW : « staff : Internet »), '
                'puis POSTROUTING remplace la source par 192.0.2.1.',
                'La réponse de hwan revient vers 192.0.2.1, le suivi de connexions la rend à sta1 (ESTABLISHED).'])

    d.h1('Limites de l\'architecture')
    d.bullets([('Point unique de défaillance :', 'un seul routeur, un seul commutateur, un seul pare-feu pour la DMZ.'),
               ('Itinérance :', 'pas de 802.11r/k/v ; l\'itinérance repose sur wpa_supplicant et sur le module IA.'),
               ('Pas d\'IPv6, pas de marquage QoS', '(WMM / DSCP) : toutes les classes de trafic sont traitées pareil.'),
               ('Sécurité :', 'WPA2 au lieu de WPA3 dans la topologie exécutée ; PSK partagée pour les invités.')])
    return d.save(os.path.join(RAP, 'Architecture_Topologie_Protocoles.docx'))


# ============================================================ 3. IA ====
def ia():
    with open(os.path.join(RAP, 'results.json')) as fh:
        res = json.load(fh)
    d = Doc('Intelligence artificielle : fonctionnement détaillé', 'Réseau Wi-Fi intelligent — IA détaillée')
    d.cover('Dossier complémentaire · IA', 'Intelligence artificielle : fonctionnement détaillé',
            'Données, modèles, décision en ligne et liens entre les programmes',
            COVER + [('Version du code', 'commit %s + corrections du 2026-12-03' % commit())], 'Décembre 2026')
    d.toc(levels='1-2')

    d.h1('Deux usages de l\'IA', new_page=False)
    d.bullets([('Hors ligne (src/ai/planner.py) :', 'à partir de la topologie, construire un jeu de données, entraîner '
                'une forêt aléatoire, tracer des cartes de risque, proposer un placement d\'AP, un plan de canaux, des '
                'zones de trafic.'),
               ('En ligne (src/wifi/intelligent_wifi.py) :', 'pendant une simulation, décider pour chaque station de l\'AP '
                'qui la servira le mieux et l\'y faire passer (handoff).')])
    d.p('Les deux usages partagent le même calcul des variables (features) et la même forêt (src/ai/forest.py).')

    d.h1('Liens entre les programmes')
    d.figure(f('dz_flux_ia.png'), 'Qui appelle qui : simulateur, API, module IA, planner, forêt, modèles', 16.5)
    d.table(['Appel API', 'Utilisé par', 'Pour'], [
        ['devices', 'snapshot', 'liste des AP et des stations'],
        ['get_stats', 'snapshot', 'position, canal, puissance, portée, SSID, clients, AP associé, RSSI'],
        ['get_autoconnect', 'snapshot', 'ne pas toucher aux stations en connexion manuelle'],
        ['get_routine', 'future_position', 'position dans LOOKAHEAD_S = 6 s sur le trajet'],
        ['force_connect', 'apply_moves', 'faire passer la station sur l\'AP choisi'],
        ['set_channel', 'Fix channels, planner auto_switch', 'changer de canal'],
        ['set_band', 'planner auto_switch', 'passer en 5 GHz'],
        ['get_measures', 'planner dataset_live, auto_switch, qos_measure', 'mesures réelles'],
        ['heatmap_load / heatmap_enable', 'planner push_heatmap', 'afficher une carte dans le viewer'],
        ['take_control / set_position / release_control', 'planner dataset_live', 'promener une station']],
        'Appels de l\'API par la partie IA', [4.6, 4.8, 7.2], size=8.5)
    d.p('Connexion : le module trouve la simulation dans le registre local (id), demande la clé sans l\'afficher, '
        'puis le viewer demande à l\'utilisateur d\'autoriser le module ; un panneau s\'ouvre avec ses boutons. '
        'L\'auto-pilote ouvre sa propre connexion API (`addon.client()`).', align='justify')

    d.h1('Données')
    d.h2('Variables (FEATURES)')
    d.table(['Variable', 'Définition (planner.py)'], [
        ['best_rssi_dbm', 'signal de l\'AP considéré (modèle log-distance + murs)'],
        ['second_rssi_dbm', 'meilleur signal d\'un autre AP'],
        ['best_wall_db', 'pertes des murs entre l\'AP et le point'],
        ['best_distance_m', 'distance à l\'AP'],
        ['audible_aps', 'nombre d\'AP entendus à ≥ −82 dBm (AUDIBLE)'],
        ['cochannel_dbm', 'somme des AP du même canal entendus (interférence)'],
        ['best_5ghz', '1 si l\'AP est en 5 GHz']], 'Les 7 variables', [4.0, 12.6], size=9)
    d.h2('Étiquettes')
    d.p('Le débit TCP « vrai » d\'un point est calculé : signal + bruit d\'ombre gaussien (3 dB), SINR = signal − '
        '(bruit ⊕ co-canal), puis table SINR → débit PHY 802.11 (65 Mb/s à ≥ 25 dB … 6 Mb/s à ≥ 4 dB), multiplié par '
        '0,6 (efficacité MAC/TCP). Un point est « mauvais » sous 10 Mbit/s (TARGET_MBPS).', align='justify')
    d.callout('Conséquence visible dans l\'exécution réelle', 'Le débit prédit ne peut pas dépasser 65 × 0,6 = 39 Mbit/s : '
              'c\'est pourquoi le journal du 2026-12-03 affiche si souvent « 39 Mbit/s predicted ». Ce n\'est pas une '
              'mesure, c\'est le plafond du modèle.')
    d.h2('Jeux de données')
    d.bullets([('dataset_offline :', 'grille de 2 m (TRAIN_STEP_M) sur la zone, hors murs ; avec per_ap=True une ligne par '
                'point et par AP entendu (≥ −92 dBm), pour apprendre aussi ce qu\'un AP plus faible donnerait.'),
               ('dataset_live :', 'une station est promenée dans la simulation ; le RSSI mesuré remplace le RSSI modélisé '
                'et l\'étiquette vient du débit iperf3 mesuré. Ce mode existe mais n\'est pas utilisé par le module en '
                'ligne.')])

    d.h1('Modèles')
    d.table(['', 'Risque (classification)', 'Débit (régression)'], [
        ['Fichier', 'model_handoff.json', 'model_throughput.json'],
        ['Cible', 'poor (débit < 10 Mbit/s)', 'throughput_mbps'],
        ['Arbres', '25', '25'],
        ['Profondeur max', '8', '10'],
        ['Feuille min', '3', '3'],
        ['Variables par nœud', '√7 ≈ 3', '√7 ≈ 3'],
        ['Critère', 'Gini', 'variance (erreur quadratique)'],
        ['Feuille', 'P(mauvais)', 'débit moyen']], 'Les deux forêts du handoff', [4.0, 6.3, 6.3], size=9)
    d.p('Entraînement avec scikit-learn s\'il est installé, sinon en Python pur ; dans les deux cas les arbres sont '
        'enregistrés en JSON (`to_dict`) : charger un modèle ne peut pas exécuter de code, contrairement à pickle. '
        'Si les modèles manquent, le module les entraîne en arrière-plan sur la topologie de la simulation et applique '
        'la règle simple en attendant.', align='justify')

    d.h1('Décision en ligne : ai_plan pas à pas')
    d.numbered([
        '**Photo** (`snapshot`) : pour chaque AP position, portée, puissance, canal, SSID, clients ; pour chaque station '
        'position, AP, RSSI mesuré, SSID de ses identifiants, connexion automatique ou non.',
        '**Calibration** : écart RSSI mesuré − RSSI modélisé sur l\'AP actuel, borné à ±10 dB (CALIBRATION_MAX_DB), '
        'ajouté aux signaux prédits de cette station.',
        '**Candidats** : AP à portée qui diffusent un SSID que la station sait joindre.',
        '**Prédiction** pour chaque candidat : débit, risque, signal, maintenant et à 6 s sur la routine, moyennés à '
        '50/50 (NOW_WEIGHT).',
        '**Partage** : débit × min(1, 3 / clients) (CAPACITY = 3 ; 1 pour « Balance load »).',
        '**Classement** : part de débit (arrondie à 1 Mbit/s), puis marge de signal, puis risque.',
        '**Décision** : pas connectée → meilleur AP ; AP actuel hors de portée → meilleur ; risque actuel ≥ 0,5 et '
        'meilleur de 0,15 → départ immédiat ; sinon gain ≥ 20 % et ≥ 3 Mbit/s, ou débits égaux à 1 Mbit/s près et '
        '+6 dB de signal ; sinon rester.',
        '**Exécution** (`apply_moves`) : l\'AP choisi puis jusqu\'à deux suivants ; une station dont tous les essais '
        'échouent attend 15 s, puis 30 s, puis 60 s (ajouté).'])
    d.code('for station in stations, worst predicted first:\n'
           '    cands = APs in range serving one of its SSIDs\n'
           '    score(ap) = share(ap) = tput(ap) * min(1, capacity / clients(ap))\n'
           '    best = argmax(share, then signal, then -risk)\n'
           '    if not connected or current out of range: move(best)\n'
           '    elif risk(cur) >= 0.5 and risk(cur) - risk(best) >= 0.15: move(best)\n'
           '    elif share(best) >= 1.2*share(cur) and share(best)-share(cur) >= 3: move(best)\n'
           '    elif |share(best)-share(cur)| <= 1 and signal(best)-signal(cur) >= 6: move(best)')
    d.h2('Règle de repli')
    d.p('Sans modèle (ou si l\'IA échoue) : signal estimé en log-distance (exposant 3), corrigé par l\'écart mesuré, '
        'moins 3 dB par client au-delà de 3 (8 dB pour « Balance load »), hystérésis de 6 dB.', align='justify')
    d.h2('Comment le simulateur exécute un handoff')
    d.numbered(['`_ap_bss` trouve l\'interface radio et le BSSID exact du SSID demandé sur cet AP (1er SSID : la radio ; '
                'suivants : `wim_extra_bss`).',
                'Refus si la station est hors de portée.',
                '`wpa_rejoin` retire les BSSID de l\'AP de la liste d\'exclusion et relance wpa_supplicant.',
                '`wpa_pin_bssid` : station connectée → ROAM vers ce BSSID ; sinon le réseau est épinglé sur ce BSSID, '
                'puis libéré (`bssid <id> any`) une fois la tentative finie.',
                'Attente de l\'association au bon BSSID : 25 s avec wpa_supplicant (EAP), 8 s sinon.'])

    d.h1('Ce que montre l\'exécution réelle du 2026-12-03')
    d.h2('Rapport réseau du module (15:14:17)')
    d.table(['Station', 'AP', 'RSSI mesuré', 'Prédiction', 'Verdict'], [
        ['sta1', '—', '—', '—', 'move to ap3'], ['sta2', '—', '—', '—', 'move to ap2'],
        ['sta3', '—', '−76 dBm', '—', 'ok (sic : non connectée)'],
        ['sta4', 'ap2', '−69 dBm', '34 Mbit/s, risque 0,01', 'ok'],
        ['sta5', 'ap5', '−51 dBm', '39 Mbit/s, risque 0,00', 'ok'],
        ['sta6', 'ap6', '−51 dBm', '19 Mbit/s, risque 0,44', 'ok'],
        ['sta7', 'ap2', '−59 dBm', '39 Mbit/s, risque 0,00', 'ok'],
        ['sta8', 'ap3', '−57 dBm', '39 Mbit/s, risque 0,00', 'ok'],
        ['sta9', 'ap3', '−57 dBm', '26 Mbit/s, risque 0,07', 'ok'],
        ['sta10', 'ap4', '−71 dBm', '39 Mbit/s, risque 0,00', 'ok']],
        'Rapport réseau tel que journalisé (RSSI mesurés ; débits et risques prédits)', [2.0, 1.6, 2.4, 5.0, 5.6], size=8.5)
    d.p('Le résultat final « [AI] 10 stations, 2 could do better » est exact pour sta1 et sta2, mais compte sta3 comme '
        'bien servie alors qu\'elle n\'a pas d\'AP : le verdict par défaut a été corrigé.', align='justify')
    d.h2('Pourquoi les déplacements échouaient')
    d.table(['AP', 'Ordre des SSID (journal)', 'Corp-Staff', 'Corp-Guest'], [
        ['ap1', 'Staff, Guest, Admin', '1er → trouvé', '2e → -32002'],
        ['ap2', 'Guest, Staff, Admin', '2e → -32002', '1er → trouvé'],
        ['ap3', 'Guest, Staff, Admin', '2e → -32002', '1er → trouvé'],
        ['ap4', 'Staff, Guest, Admin', '1er → trouvé', '2e'],
        ['ap5', 'Admin, Staff, Guest', '2e → -32002', '3e'],
        ['ap6', 'Staff, Guest, Admin', '1er → trouvé', '2e → -32002'],
        ['ap7', 'Admin, Staff, Guest', '2e → -32002', '3e → -32002']],
        'Erreurs « no SSID called » selon la position du SSID dans l\'AP', [1.4, 5.2, 5.0, 5.0], size=8.5)
    d.p('Chaque erreur -32002 du journal concerne un SSID qui n\'est pas le premier de son AP ; aucune ne concerne un '
        'premier SSID. Les déplacements vers un premier SSID passaient l\'étape de recherche mais finissaient souvent par '
        '« did not join yet » : wpa_supplicant n\'était pas dirigé vers l\'AP voulu et l\'attente de 8 s était courte pour '
        'une session EAP. Les deux causes sont corrigées.', align='justify')

    d.h1('Résultats hors ligne (rappel)')
    d.p('Résultats de docs/rapport/experiments.py (results.json, %s), sur des données modélisées, 4 AP, deux scénarios. '
        'Moyenne sur plusieurs graines.' % res.get('generated', ''), align='justify')
    for sc, label in (('A_office_baseline', 'A — bureau de référence'), ('B_office_degrade', 'B — bureau dégradé')):
        s = res['scenarios'][sc]
        rows = [[k, '%.3f' % v['accuracy'][0], '%.3f' % v['f1'][0], '%.3f' % v['auc'][0]]
                for k, v in s['models'].items()]
        d.table(['Modèle', 'Exactitude', 'F1 (mauvais)', 'AUC'], rows, 'Scénario %s : détection des zones mauvaises' % label,
                [7.0, 3.2, 3.2, 3.2], size=8.5)
    sb = res['scenarios']['B_office_degrade']['ablation']
    d.table(['Configuration', 'Couverture ≥ −67 dBm', 'Zones mauvaises', 'Débit moyen'],
            [[k, '%.1f %%' % v['coverage_pct'], '%.1f %%' % v['poor_rate_pct'], '%.1f Mbit/s' % v['mean_tput']]
             for k, v in sb.items()], 'Scénario B : placement et plan de canaux (points tenus à l\'écart)',
            [6.0, 3.6, 3.4, 3.6], size=8.5)

    d.h1('Critique')
    d.bullets([('Apprentissage circulaire.', 'Les variables et les étiquettes sortent du même modèle de propagation ; la '
                'forêt réapprend une formule connue plus un bruit gaussien. Les bons scores hors ligne mesurent la '
                'capacité à imiter le modèle, pas la réalité. Dans le scénario A, la référence « RSSI < −72 dBm » a une '
                'AUC de 0,96 : le problème est presque linéaire.'),
               ('Variables modélisées même en ligne.', 'Seul le RSSI de l\'AP actuel est mesuré (et sert de calibration) ; '
                'les autres AP sont estimés. Un mur mal décrit fausse toutes les prédictions.'),
               ('La charge est grossière.', 'Le partage « débit × 3/clients » ignore le temps d\'antenne réel, alors que '
                'l\'API mesure `airtime` et `retries`.'),
               ('Seuils arbitraires.', '10 Mbit/s, 20 %, 3 Mbit/s, 0,5 de risque, 6 dB : raisonnables mais non calibrés '
                'sur des mesures.'),
               ('Aucune preuve en ligne pour l\'instant.', 'Le gain de l\'auto-pilote sur la qualité de service n\'a pas été '
                'mesuré dans la simulation : l\'exécution du 2026-12-03 était dominée par les échecs de handoff.')])
    d.h1('Pistes')
    d.numbered(['Mesurer l\'effet de l\'auto-pilote : `qos_measure.py` avec l\'auto-pilote coupé puis allumé, mêmes '
                'positions, mêmes routines.',
                'Ajouter airtime, retries et nombre de clients mesurés aux variables.',
                'Entraîner sur des lignes `dataset_live` (mesures iperf3 réelles) et comparer au modèle actuel.',
                'Calibrer les seuils sur ces mesures (courbes débit / RSSI observées).'])
    return d.save(os.path.join(RAP, 'IA_Fonctionnement_Detaille.docx'))


# =========================================================== 4. QoS ====
def qos_doc(path):
    sys.path.insert(0, RAP)
    import qos_measure as Q
    with open(path) as fh:
        doc = json.load(fh)
    meta = doc['meta']
    d = Doc('Qualité de service mesurée', 'Réseau Wi-Fi intelligent — QoS mesurée')
    d.cover('Dossier complémentaire · Mesures', 'Qualité de service mesurée',
            'Débit, latence, pertes et gigue mesurés dans la simulation',
            COVER + [('Mesures', '%s → %s' % (meta.get('started'), meta.get('finished'))),
                     ('Topologie', str(meta['simulation'].get('topology'))),
                     ('Version du code', 'commit %s' % meta.get('git_commit'))], 'Décembre 2026')
    d.toc(levels='1-2')
    d.h1('Protocole de mesure', new_page=False)
    d.p('Toutes les valeurs de ce dossier ont été mesurées par docs/rapport/qos_measure.py à travers l\'API du '
        'simulateur (get_measures). Aucune valeur n\'est estimée ; une mesure en échec est montrée comme telle.',
        align='justify')
    d.bullets([('Cible :', '%s ; le trafic traverse l\'AP, s1, r1 (pare-feu, NAT).' % meta['target']),
               ('Répétitions :', '%d tours ; valeurs : médiane (min à max).' % meta['rounds']),
               ('Latence et pertes :', '%d pings ICMP à 0,2 s.' % meta['pings']),
               ('Débit :', 'iperf3 TCP, %d s, station → cible ; gigue : iperf3 UDP, %d s.' % (
                   meta['iperf_seconds'], meta['iperf_seconds'])),
               ('Séquentiel :', 'une station mesurée à la fois : le débit est celui d\'une station seule.'),
               ('Note de l\'opérateur :', meta.get('note') or '(aucune)')])
    stas = sorted(doc['ssid'], key=lambda n: (len(n), n))
    rows = []
    for s in stas:
        rows.append([s, doc['ssid'].get(s) or '?', Q._assoc(doc, s), Q._cell(Q._vals(doc, s, 'rssi', 'dbm')),
                     Q._cell(Q._vals(doc, s, 'ping', 'avg_ms'), '%.2f'), Q._cell(Q._vals(doc, s, 'packet_loss', 'pct')),
                     Q._cell(Q._vals(doc, s, 'throughput', 'tcp_mbps')), Q._cell(Q._vals(doc, s, 'jitter', 'ms'), '%.3f')])
    d.h1('Résultats par station')
    d.table(['Station', 'SSID', 'AP', 'RSSI dBm', 'RTT ms', 'Pertes %', 'TCP Mb/s', 'Gigue ms'], rows,
            'QoS mesurée par station', [1.5, 2.3, 1.4, 2.6, 2.2, 1.8, 2.6, 2.2], size=7.5)
    d.h1('Résultats par SSID')
    srows = []
    for ssid in sorted(set(v for v in doc['ssid'].values() if v)):
        g = [s for s in stas if doc['ssid'].get(s) == ssid]

        def pool(k, fld):
            return [v for s in g for v in Q._vals(doc, s, k, fld)]
        srows.append([ssid, str(len(g)), Q._cell(pool('ping', 'avg_ms'), '%.2f'), Q._cell(pool('packet_loss', 'pct')),
                      Q._cell(pool('throughput', 'tcp_mbps')), Q._cell(pool('jitter', 'ms'), '%.3f')])
    d.table(['SSID', 'Stations', 'RTT ms', 'Pertes %', 'TCP Mb/s', 'Gigue ms'], srows, 'QoS mesurée par SSID',
            [3.0, 1.6, 3.0, 2.6, 3.2, 3.2], size=8)
    aps = sorted(set(m['device'] for m in doc['measures'] if m.get('kind') == 'airtime'), key=lambda n: (len(n), n))
    d.h1('Points d\'accès')
    d.table(['AP', 'Canal', 'Clients', 'Temps d\'antenne occupé %', 'Bruit dBm'],
            [[a, Q._cell(Q._vals(doc, a, 'channel', 'channel'), '%.0f'), Q._cell(Q._vals(doc, a, 'clients', 'count'), '%.0f'),
              Q._cell(Q._vals(doc, a, 'airtime', 'busy_pct')), Q._cell(Q._vals(doc, a, 'noise', 'dbm'))] for a in aps],
            'Mesures des AP', [2.0, 2.4, 2.4, 5.0, 4.8], size=8.5)
    errs = [(s, Q._errors(doc, s)) for s in stas + aps]
    errs = [(s, e) for s, e in errs if e]
    if errs:
        d.h1('Mesures en échec')
        d.bullets(['%s — %s' % (s, line) for s, e in errs for line in e])
    d.h1('Lecture et axes de polissage')
    d.p('Ce chapitre est à rédiger à partir des tableaux ci-dessus : comparer les SSID, relier débit et RSSI, repérer '
        'les AP chargés, et confronter les débits mesurés au plafond de 39 Mbit/s du modèle de l\'IA.', italic=True)
    name = os.path.splitext(os.path.basename(path))[0]
    return d.save(os.path.join(RAP, 'QoS_Mesuree_%s.docx' % name.replace('qos-', '')))


def main():
    import remaster as RM
    figures()
    RM.figures()
    out = [revue(), RM.architecture(commit(), COVER, matrix, ENDPOINTS), RM.ia(commit(), COVER)]
    if '--qos' in sys.argv:
        p = sys.argv[sys.argv.index('--qos') + 1]
        if p == 'latest':
            found = sorted(glob.glob(os.path.join(RAP, 'data', 'qos-*.json')))
            p = found[-1] if found else None
        if p:
            out.append(RM.qos_doc(p, COVER))
    if '--ab' in sys.argv:
        out.append(RM.ab_doc(COVER))
    for o in out:
        print(o)


if __name__ == '__main__':
    main()
