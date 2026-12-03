"""Guide du code et de l'architecture (python-docx)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from docgen import Doc  # noqa: E402

RAP = os.path.dirname(HERE)
FIG = os.path.join(RAP, 'figures')


def f(p):
    return os.path.join(FIG, p)


def build():
    d = Doc('Guide du code et de l\'architecture', 'Réseau Wi-Fi intelligent — Guide du code et de l\'architecture')
    d.cover('Document technique · Guide développeur', 'Guide du code et de l\'architecture',
            'Comprendre, exécuter et étendre wifi-intelligent-mininet',
            [('Projet', 'Réseau Wi-Fi intelligent : optimisation de la couverture et des performances'),
             ('Encadrante', 'Prof. Dr Maria ZEMZAMI — ENSAM 2026/2027'),
             ('Réalisé par', '[Nom Prénom 1], [Nom Prénom 2]'),
             ('Version du code', 'branche fix/wifi-ssids-dmz-uplink (commit 32b0626)')], 'Décembre 2026')
    d.toc(levels='1-2')

    # -------------------------------------------------------------- 1 ----
    d.h1('Lire ce guide', new_page=False)
    d.p('Ce document explique le logiciel du projet pour qu\'un lecteur qui ne l\'a jamais vu puisse le '
        'comprendre en entier : rôle de chaque fichier, chemin d\'exécution d\'une simulation, format des '
        'données, API, modules Wi-Fi intelligent et IA, sécurité, et manière de l\'étendre. Le rapport '
        'technique justifie les choix ; ce guide décrit **comment** ils sont réalisés.')
    d.table(['Si vous voulez…', 'Lisez'], [
        ['Une vue d\'ensemble en 5 minutes', 'Chapitres 2 et 3'],
        ['Comprendre ce qui se passe quand on clique « Simulate »', 'Chapitre 4'],
        ['Modifier une topologie à la main ou par script', 'Chapitre 5'],
        ['Comprendre l\'éditeur ou le visualiseur', 'Chapitres 6 et 7'],
        ['Piloter une simulation depuis un programme', 'Chapitre 8'],
        ['Comprendre les algorithmes intelligents et l\'IA', 'Chapitres 9 et 10'],
        ['Ajouter une fonctionnalité', 'Chapitre 12'],
        ['Résoudre un problème', 'Chapitre 13'],
    ], 'Parcours de lecture', [9.0, 7.6])
    d.callout('Conventions', ['`police à chasse fixe` : noms de fichiers, fonctions, commandes.',
                              'Les numéros de ligne indiqués (par ex. `custom_gui.py:5391`) correspondent au '
                              'commit 32b0626 ; ils peuvent varier légèrement ensuite.'])

    # -------------------------------------------------------------- 2 ----
    d.h1('Vue d\'ensemble')
    d.h2('Ce que fait le logiciel')
    d.p('On **dessine** un réseau Wi-Fi dans un éditeur, on l\'**exécute** comme un vrai réseau Linux émulé '
        '(hostapd, wpa_supplicant, DHCP, RADIUS réels), on le **regarde** vivre dans un visualiseur 3D et on le '
        '**mesure**. Des programmes extérieurs (add-ons, IA) se connectent à la simulation par une API pour '
        'lire des mesures et agir (déplacer une station, changer de canal, associer une station à un AP).')
    d.h2('Arborescence du dépôt')
    d.table(['Chemin', 'Lignes', 'Rôle'], [
        ['`README.md`', '424', 'Manuel utilisateur complet'],
        ['`install_deps.sh`', '193', 'Installation des dépendances (Ubuntu et Arch), ré-exécutable'],
        ['`docs/wifi-ssids-dmz-uplink.md`', '235', 'Journal d\'investigation : SSID, validation, DMZ/PAT/ACL, '
         'uplink'],
        ['`src/top/launcher.py`', '1 378', 'Fenêtre de lancement : Simuler, Éditeur, contrôle système'],
        ['`src/top/main.py`', '49', 'Point d\'entrée de la simulation (root)'],
        ['`src/top/libs/custom_edit.py`', '10 863', 'Éditeur, chargement / normalisation des topologies, '
         '`build_network`, vérifications'],
        ['`src/top/libs/custom_gui.py`', '16 418', 'Bibliothèque du simulateur : murs, schéma, authentification, '
         'validation, opérations, mesures, configuration réseau, API, visualiseur'],
        ['`src/top/resources/`', '—', 'Topologies d\'exemple et images'],
        ['`src/wifi/intelligent_wifi.py`', '336', 'Add-on « Intelligent Wi-Fi »'],
        ['`src/wifi/sdn_controller.py`', '92', 'Contrôleur Ryu OpenFlow 1.3 optionnel'],
        ['`src/ai/planner.py`', '706', 'Planificateur IA : dataset, modèle, heatmaps, placement, canaux, zones'],
        ['`src/ai/forest.py`', '161', 'Forêt aléatoire en Python pur, modèles en JSON'],
        ['`src/ai/main.py`', '98', 'Classifieur sur mesures réelles (scikit-learn)'],
        ['`src/top/mininet-launcher`, `libs/miniedit`', '—', 'Versions compilées (peuvent être en retard sur '
         'les sources)'],
        ['`docs/rapport/`', '—', 'Rapport, partie IA, ce guide, expériences reproductibles'],
    ], 'Fichiers suivis par Git', [6.2, 1.6, 8.8], size=9, align='lrl')
    d.p('Fichiers locaux (ignorés par Git) : `src/top/data/` (topologies, comptes, résultats, journaux), '
        '`src/top/addons/` (scripts utilisateur), `src/top/libs/profile/` (préférences d\'interface).')
    d.h2('Dépendances')
    d.table(['Catégorie', 'Composants'], [
        ['Système', 'Linux (Ubuntu LTS ou Arch), module noyau `mac80211_hwsim`, droits root'],
        ['Émulation', 'Mininet, Mininet-WiFi, wmediumd, Open vSwitch'],
        ['Services réseau', 'hostapd, wpa_supplicant, FreeRADIUS, dnsmasq (ou udhcpd, Kea, ISC dhcpd), iptables, '
         'iperf3'],
        ['Python', 'Python ≥ 3.8, Tkinter, Pillow ; optionnel : PyOpenGL / pyopengltk (vue GPU), scikit-learn, '
         'numpy, joblib (IA), Ryu (SDN)'],
    ], 'Dépendances', [3.4, 13.2])

    # -------------------------------------------------------------- 3 ----
    d.h1('Architecture logicielle')
    d.figure(f('arch_logicielle.png'), 'Architecture logicielle : modules et flux.', 16.5)
    d.h2('Couches')
    d.table(['Couche', 'Modules', 'Responsabilité', 'Droits'], [
        ['Interface', '`launcher.py`, `custom_edit.py`, `WifiGUI`', 'Saisie, affichage, aide', 'Utilisateur '
         '(simulation : root)'],
        ['Données', 'Topologie JSON, `auth.json`, CSV', 'État persistant, échangé entre éditeur et simulateur',
         '—'],
        ['Émulation', 'Mininet-WiFi via `build_network`', 'Nœuds, radios, liens, médium', 'root'],
        ['Moteur', '`NetConfig`, `Validator`, `Runtime`', 'Configurer, vérifier, opérer, mesurer', 'root'],
        ['API', '`SimServer`, `SimulationClient`, `Addon`', 'Accès programmatique local avec clé', 'Utilisateur'],
        ['Intelligence', '`intelligent_wifi.py`, `src/ai/*`', 'Décider et agir via l\'API', 'Utilisateur'],
    ], 'Couches et responsabilités', [2.4, 5.0, 6.0, 3.2], size=9)
    d.h2('Principes de conception')
    d.bullets([
        ('Un seul format de données :', 'l\'éditeur et le simulateur partagent la topologie « normalized » ; '
         '`load_normalized` convertit et migre les anciens formats.'),
        ('Bibliothèque importable sans root :', '`custom_gui.py` n\'importe ni Mininet ni Tkinter au chargement '
         'du module ; l\'IA et les add-ons l\'importent pour `wall_loss`, `connect`, `Addon`.'),
        ('Échec local, pas global :', 'chaque étape de configuration est isolée ; une section invalide produit une '
         'ligne `PROBLEM:` et la simulation continue.'),
        ('Tout ce qui est créé est défait :', '`NetConfig` enregistre processus et fonctions de nettoyage, '
         'exécutés à l\'arrêt ; un nettoyage préalable supprime les restes d\'une exécution interrompue.'),
        ('API = contrat :', 'les add-ons n\'accèdent jamais directement aux objets Mininet ; ils passent par '
         '`Simulation` (protocole typé) et JSON-RPC.'),
    ])

    # -------------------------------------------------------------- 4 ----
    d.h1('Cycle de vie d\'une simulation')
    d.figure(f('demarrage.png'), 'Étapes de démarrage.', 16.5)
    d.h2('Du lanceur à main.py')
    d.p('`launcher.py` lit ses options dans `profile/launcher.ini` (mode sombre, terminal caché, pause de '
        'NetworkManager, nettoyage préalable). « Simulate » exécute `main.py` en root, soit en arrière-plan '
        '(sortie dans `data/logs/simulation.log`, fenêtre « Simulation output » qui peut envoyer des commandes '
        'au CLI), soit dans un terminal. La progression du démarrage est publiée dans '
        '`/tmp/wifi-intelligent-mininet/startup.json` pour la barre de progression.')
    d.h2('main.py pas à pas')
    d.code('def topology():\n'
           '    path = topology_file()            # launcher.ini › data/topology.json › resources/topology.json\n'
           '    data = load_normalized(path)      # lit, migre, normalise\n'
           '    net  = build_network(data)        # Mininet-WiFi construit + NetConfig + Validator\n'
           '    gui  = WifiGUI(net)               # visualiseur 3D\n'
           '    gui.load_json(path, apply_walls=False)\n'
           '    server = serve(net, gui=gui, data=data, topology=path)   # API JSON-RPC\n'
           '    gui.start(); CLI(net)             # invite mininet-wifi>\n'
           '    # finally : server.stop(), gui.stop(), net.stop()')
    d.h2('build_network (custom_edit.py:1714)')
    d.numbered([
        '`parse_options` rejette les réglages invalides **avant** de créer la moindre ressource.',
        'Résolution des classes (`OVSKernelAP`, `OVSKernelSwitch`, contrôleurs…) et des paramètres ; les stations '
        'DHCP démarrent sans adresse.',
        '`name_problems` : noms de 9 caractères maximum (Linux limite les interfaces à 15).',
        'Vérification que chaque lien référence des nœuds existants.',
        'Création du réseau Mininet-WiFi : nœuds, modèle de propagation, liens filaires (`TCLink`), Wi-Fi, '
        'ad-hoc / mesh, murs appliqués.',
        'Démarrage, puis `NetConfig(net, data).apply()` et la validation de démarrage.',
    ])
    d.h2('NetConfig.apply : les 10 étapes de configuration')
    d.table(['#', 'Étape', 'Ce qu\'elle fait'], [
        ['0', 'Règle udev NetworkManager', '`NM_UNMANAGED=1` pour les radios simulées (si des SSID existent)'],
        ['1', '`apply_security`', 'Fichiers hostapd (SSID multiples, WPA2/3, 802.1X), certificats, attente que '
         'chaque SSID soit en mode AP'],
        ['2', '`apply_ports`', 'Ports OVS access / trunk et VLAN'],
        ['3', '`apply_routers`', 'Interfaces VLAN des routeurs, routage IP'],
        ['4', '`apply_dhcp`', 'Serveurs DHCP par VLAN (dnsmasq, udhcpd, Kea, ISC)'],
        ['5', '`apply_firewalls`', 'Chaîne `WIM-FW` : règles dans l\'ordre, politique par défaut'],
        ['6', '`apply_dmz`', 'Chaîne `WIM-DMZ` : la DMZ ne peut ouvrir de connexions vers l\'intérieur'],
        ['7', '`apply_nat`', 'PAT / NAT statique / dynamique, redirections de ports (`WIM-NAT-*`)'],
        ['8', '`apply_uplink`', 'Accès Internet réel optionnel (veth, masquerade, DNS) — sur accord'],
        ['9', '`apply_stations`', 'wpa_supplicant par station selon ses identifiants, client DHCP'],
        ['10', '`apply_commands`', 'Commandes préprogrammées de chaque nœud'],
    ], 'Étapes de configuration (custom_gui.py:5478)', [0.8, 3.8, 12.0], size=9)
    d.p('`NetConfig.stop()` termine les processus dans l\'ordre inverse (SIGTERM puis SIGKILL après 3 s), '
        'exécute les fonctions de nettoyage et supprime le dossier de travail `/tmp/wim-config-*` (droits 0700 '
        'car il contient les secrets).')
    d.h2('Validator : vérification de démarrage')
    d.p('`Validator.settle` attend que chaque station Wi-Fi soit associée et, sans IP fixe, ait une adresse '
        '(20 s, 60 s avec WPA-Enterprise). Puis il rapporte, couche par couche, des lignes `[PASS]`, `[FAIL]`, '
        '`[SKIP]`, `[UNKNOWN]` : préparation des AP par SSID, association, IPv4, passerelle (avec état ARP), '
        'pings entre paires (16 en parallèle), contrôleurs et tables de flux. Le budget de temps est configurable '
        'dans l\'onglet Validation de l\'éditeur (section `connectivity`).')

    # -------------------------------------------------------------- 5 ----
    d.h1('Format des topologies')
    d.p('Un fichier de topologie est un JSON `"schema": "normalized"`. Toutes les sections sont optionnelles '
        'sauf les listes de nœuds utilisées.')
    d.table(['Section', 'Contenu'], [
        ['`network`', 'Paramètres Mininet-WiFi (`ipBase`, `noise_th`), `wmediumd`, `interference`, propagation '
         '(`logDistance`, `exp`)'],
        ['`accessPoints`', 'Nom, `params` (SSID, mode, canal, txpower, gain, classe, fail-mode, position), bande, '
         '`x.ssids` (SSID multiples)'],
        ['`stations`, `cars`', 'Clients Wi-Fi : position, IP éventuelle, `x.credentials`'],
        ['`hosts`, `switches`, `controllers`', 'Équipements filaires ; `x.role` (router, internet…)'],
        ['`links`', '`wired` / `wifi` / `adhoc` / `mesh`, paramètres TC, ports et VLAN'],
        ['`walls`', 'Position, longueur, épaisseur, rotation, matériau, perte (dB), hauteur'],
        ['`vlans`, `dhcp`, `firewalls`, `nat`, `auth`', 'Services réseau (types `Vlan`, `DhcpServer`, `Firewall`, '
         '`Nat`, `AuthService`)'],
        ['`routines`, `day_night`', 'Déplacements programmés des stations, horloge jour / nuit'],
        ['`connectivity`', 'Options de validation de démarrage'],
        ['`editor`, `view`', 'État de l\'éditeur, caméra'],
    ], 'Sections d\'une topologie', [5.0, 11.6], size=9)
    d.code('{ "format": "mininet-wifi-topology", "schema": "normalized", "version": 1,\n'
           '  "network": { "mininet_wifi": {"ipBase": "192.168.30.0/24", "noise_th": -91},\n'
           '               "propagation": {"model": "logDistance", "exp": 3.2} },\n'
           '  "accessPoints": [ { "name": "ap1", "band": "2.4",\n'
           '      "params": {"ssid": "Office-Baseline-1", "mode": "g", "channel": "1", "txpower": 15,\n'
           '                 "cls": "OVSKernelAP", "failMode": "standalone", "position": "8,19,0"} } ],\n'
           '  "stations": [ {"name": "sta1", "params": {"ip": "192.168.30.11/24", "position": "10,17,0"}} ],\n'
           '  "links": [ {"type": "wired", "node1": "ap1", "node2": "s1", "cls": "TCLink",\n'
           '              "params": {"bw": 1000, "delay": "1ms"}} ],\n'
           '  "walls": [ {"name": "wall_bureaux_east", "material": "concrete", "loss": 8.0,\n'
           '              "x": 21.7, "y": 17.7, "length": 11.5, "thickness": 0.2, "rotation": 90} ] }')
    d.p('Les types de chaque section sont déclarés comme `TypedDict` dans `custom_gui.py` (lignes 549 à 745) '
        '— c\'est la référence du schéma. `migrate_normalized` met à jour les fichiers d\'anciennes versions et '
        '`doc_to_custom` / `custom_to_doc` gèrent le format « custom ».')

    # -------------------------------------------------------------- 6 ----
    d.h1('L\'éditeur (custom_edit.py)')
    d.table(['Classe / fonction', 'Rôle'], [
        ['`Editor`', 'Fenêtre principale : ruban, canevas 2D / 3D, outils, palette de commandes (Ctrl+K), barre '
         '« étape suivante » avec bouton « Do it »'],
        ['`StartPage`', 'Accueil : nouveau, ouvrir, fichiers récents, copie de récupération'],
        ['`Inspector`', 'Panneau de propriétés du nœud, du mur ou de l\'image sélectionné'],
        ['`DeviceSettings`', 'SSID d\'un AP, identifiants d\'une station, commandes préprogrammées'],
        ['`NetworkSettings`', 'Onglets VLAN, DHCP, pare-feu, services d\'authentification, comptes, NAT, '
         'routines, validation'],
        ['`RecordForm`, `Table`, `TableDialog`', 'Formulaires génériques avec validation (« This will not work »)'],
        ['`JsonAuthDB`', 'Comptes et règles d\'accès (`auth.json`)'],
        ['`WallDialog`, `PresetManager`, `SpawnDialog`', 'Murs, préréglages d\'équipements, ajout multiple'],
        ['`schema_problems`, `station_problems`, `port_problems`, `record_problems`', 'Règles de **Check network**'],
        ['`template`, `_office`, `_enterprise_office`, `_two_floors`', 'Modèles de réseaux prêts à l\'emploi'],
        ['`load_normalized`, `migrate_normalized`, `read_doc`, `write_doc`', 'Entrées / sorties de fichiers'],
        ['`build_network`', 'Construction Mininet-WiFi (chapitre 4)'],
    ], 'Composants de l\'éditeur', [6.4, 10.2], size=9)
    d.h2('Check network')
    d.p('Avant toute simulation, Check network liste ce qui ne fonctionnera pas, avec un lien « show » vers '
        'l\'équipement : stations hors de portée, câbles manquants, boucles, canaux qui se recouvrent, IP en '
        'double ou hors sous-réseau, mot de passe d\'une station différent de la phrase de passe du SSID, '
        'entreprise sans identité, hôte servant un VLAN Wi-Fi par un câble non tagué, noms trop longs. Les '
        'formulaires appliquent les mêmes règles à la saisie (SSID 1–32 caractères, phrase de passe 8–63, VLAN '
        '1–4094, passerelle dans le sous-réseau…).')
    d.h2('Estimation du signal dans l\'éditeur')
    d.p('Le RSSI affiché par l\'éditeur est une estimation (log-distance + murs) ; le RSSI réel est celui que '
        'Mininet-WiFi simule et que le visualiseur affiche. La même fonction `wall_loss` est utilisée partout '
        '(éditeur, visualiseur, IA) : un mur traversé compte une fois, les murs qui se chevauchent ne doublent pas '
        'la perte.')

    # -------------------------------------------------------------- 7 ----
    d.h1('La bibliothèque du simulateur (custom_gui.py)')
    d.p('Le module est organisé en sections successives ; le tableau suit l\'ordre du fichier.')
    d.table(['Lignes ≈', 'Section', 'Contenu principal'], [
        ['81', 'files', '`atomic_write`, `match_owner` (fichiers rendus à l\'utilisateur sudo)'],
        ['140', 'walls', '`wall_crossed`, `wall_loss`, `wall_contains_point`, murs actifs'],
        ['345', 'routes', '`plan_path` (chemins contournant les murs), `sample`'],
        ['526', 'schéma', '`TypedDict` de toutes les sections (Vlan, Ssid, Firewall, Nat, Routine…)'],
        ['747', 'API : formats', '`MEASURE_KINDS`, registre, codes d\'erreur, protocoles `Simulation` et `Client`'],
        ['1001', 'authentification', '`hash_password`, `condition_holds`, `rule_matches`, `JsonAuthDB.decide`, '
         'programme RADIUS'],
        ['1281', 'contrôles de démarrage', '`Validator`, `run_command`, `connected_bssid`'],
        ['1802', 'API : erreurs / registre', '`ApiError`, `BadKey`, `NoDevice`, `Busy`, `NotSupported`'],
        ['1974', 'NetOps', 'Associer / dissocier, listes d\'IP bannies / autorisées, canal, bande, commandes'],
        ['2858', 'Measures', '`get_measures` : RSSI, débit iperf, ping, gigue, occupation, clients…'],
        ['3552', 'Heatmaps', 'Couches de valeurs affichées dans le visualiseur'],
        ['3885', 'Routines', 'Trajets programmés, horloge, jour / nuit'],
        ['4477', 'NetConfig', 'VLAN, sécurité, DHCP, pare-feu, NAT, DMZ, uplink, stations'],
        ['6381', 'Runtime', 'Agrège NetOps, Measures, Routines, Heatmaps, ConfigAPI, Addons'],
        ['6892', 'SimServer', 'Serveur JSON-RPC'],
        ['7198', 'Client', '`list_simulations`, `connect`, `SimulationClient`, `Addon`'],
        ['7485…', 'Interface', 'Système de design, barre de titre, guide, ruban, `WifiGUI`, fenêtres d\'outils'],
    ], 'Plan de custom_gui.py', [1.8, 3.6, 11.2], size=9, align='rll')
    d.h2('Runtime : la vue vivante du réseau')
    d.p('`Runtime(Heatmaps, ConfigAPI, Routines, Measures, NetOps, Addons)` est la classe qui connaît le '
        'réseau Mininet en cours. Chaque mixin déclare les méthodes qu\'il publie (`*_API`) et celles qui sont '
        '« directes » (`*_DIRECT`, lecture d\'état Python uniquement). Les appels non directs passent par une '
        'file et un verrou de nœud, pour ne jamais lancer deux commandes shell en même temps dans un même nœud.')
    d.h2('Mesures')
    d.table(['Type', 'Valeurs', 'Source'], [
        ['rssi', '`dbm`, `ap`, `bssid`, `freq_mhz`', '`iw dev … link`'],
        ['association', '`ap`, `ssid`, `bssid`, `since`', 'BSSID connecté'],
        ['throughput', '`tcp_mbps`, `duration_s`', 'iperf3 TCP vers la passerelle ou h1'],
        ['ping / packet_loss / jitter', '`avg_ms`, `pct`, `ms`', 'ping, iperf3 UDP'],
        ['clients / channel / noise / airtime', '`count`, `channel`, `dbm`, `busy_pct`', 'AP : `iw station dump`, `iw survey dump`'],
        ['retries / bitrate / traffic', 'Compteurs', '`iw station dump`, interfaces'],
    ], 'Principales mesures (chaque résultat : device, kind, time, wall_time, values)', [4.6, 6.2, 5.8], size=9)
    d.h2('Visualiseur (WifiGUI)')
    d.p('Fenêtre Tkinter (vue OpenGL optionnelle) : glisser une station la déplace réellement (les murs '
        'l\'arrêtent) ; les liens Wi-Fi sont dessinés avec le signal en dBm ; outils Devices, Live config, CLI '
        'terminal, Measure all, Wall cost, Roaming test, Add-ons. La barre d\'état affiche l\'identifiant et la '
        'clé de l\'API.')

    # -------------------------------------------------------------- 8 ----
    d.h1('API du simulateur')
    d.h2('Découverte et transport')
    d.bullets([
        ('Identifiant :', '8 caractères hexadécimaux ; **clé** : 24 caractères url-safe, affichés dans le '
         'visualiseur.'),
        ('Registre :', 'un fichier JSON par simulation dans `/tmp/wifi-intelligent-mininet/simulations/` (id, nom, '
         'pid, port, topologie et **SHA-256 de la clé**, jamais la clé elle-même).'),
        ('Transport :', 'JSON-RPC 2.0 délimité par des retours à la ligne, TCP sur **127.0.0.1**, ports 47800 à '
         '47899.'),
        ('Requête :', '`{"jsonrpc": "2.0", "id": n, "method": m, "params": {...}, "key": k}` ; une clé fausse '
         'renvoie `E_BAD_KEY` (−32001).'),
        ('Effet de bord :', 'tout appel qui modifie le réseau déclenche `refresh_network()` avant de répondre.'),
    ])
    d.h2('Méthodes')
    d.table(['Groupe', 'Méthodes'], [
        ['Inventaire', '`devices`, `get_stats`, `get_position`, `set_position`'],
        ['Opérations', '`refresh_network`, `force_connect`, `force_disconnect`, `set_autoconnect`, '
         '`get_autoconnect`, `set_channel`, `set_band`, `run_commands`'],
        ['Filtrage', '`ban_ip`, `unban_ip`, `allow_ip`, `disallow_ip`, `get_ip_list`'],
        ['Mesures', '`get_measures`'],
        ['Mobilité', '`take_control`, `release_control`, `create_routine`, `start_routine`, `stop_routine`, '
         '`get_routine`, `get_clock`, `set_clock`'],
        ['Heatmaps', '`heatmap_load`, `heatmap_enable`, `heatmap_list`, `heatmap_clear`'],
        ['Configuration', '`auth_reload`'],
        ['Add-ons', '`addon_register`, `addon_wait`, `addon_result`, `addon_log`, `addon_close`, `addon_list`'],
        ['Intégrées', '`ping`, `info`, `methods`'],
    ], 'Méthodes publiées (Runtime.API)', [3.0, 13.6], size=9)
    d.code('import sys; sys.path.insert(0, "src/top/libs")\n'
           'from custom_gui import connect, list_simulations\n'
           'print(list_simulations())                       # sans clé\n'
           'sim = connect("<id>", "<cle>")\n'
           'sim.set_position(station="sta1", x=20, y=15)\n'
           'm = sim.get_measures("sta1", ["rssi", "throughput"], count=3)\n'
           'sim.set_channel(ap="ap2", channel=6)')
    d.h2('Add-ons connectés')
    d.p('La classe `Addon` enregistre un programme externe auprès de la simulation. Le visualiseur demande à '
        'l\'utilisateur d\'**autoriser ou refuser** ; une fois autorisé, un panneau affiche un bouton par fonction '
        'déclarée, un journal et « Disconnect ».')
    d.code('addon = Addon(sim_id, key, "Mon add-on", "Ce qu\'il fait", icon="wifi")\n\n'
           '@addon.function("Faire", color="#16a34a", icon="bolt")\n'
           'def faire(sim, addon):\n'
           '    addon.log("travail…")\n'
           '    return "terminé"            # affiché dans le panneau\n\n'
           'addon.run()')

    # -------------------------------------------------------------- 9 ----
    d.h1('Module Wi-Fi intelligent (src/wifi)')
    d.h2('intelligent_wifi.py')
    d.table(['Fonction', 'Rôle'], [
        ['`snapshot(sim)`', 'Lit chaque AP (position, portée, puissance, canal, SSID, clients) et chaque station '
         '(position, AP, RSSI, SSID préféré, auto-connexion, déconnexion forcée)'],
        ['`estimate(ap, pos)`', 'RSSI log-distance : Pt + 5 − (40,05 + 30·log10 d)'],
        ['`candidates(aps, sta, ssids)`', 'AP à portée qui servent un SSID utilisable par la station'],
        ['`plan(aps, stas, load_db)`', 'Affectation gloutonne : moins bien servie d\'abord, score = signal '
         'calibré − pénalité de charge, hystérésis 6 dB'],
        ['`apply_moves(sim, addon, moves)`', '`force_connect` pour chaque déplacement, avec journal'],
        ['`make_addon`', 'Déclare les 6 boutons du panneau'],
    ], 'Fonctions de l\'add-on', [5.0, 11.6], size=9)
    d.table(['Bouton', 'Effet'], [
        ['Optimize connections', 'Plan avec 3 dB par client au-delà de 3 clients'],
        ['Balance load', 'Plan avec 8 dB par client : répartit davantage'],
        ['Reconnect lost stations', 'Associe les stations sans AP au meilleur AP à portée'],
        ['Fix channels', 'AP dont les portées se recouvrent → canaux différents (1/6/11, ou 5 GHz)'],
        ['Auto-pilot on / off', 'Optimise toutes les 15 s dans un fil séparé avec sa propre connexion'],
        ['Network report', 'Pour chaque station : AP, signal, verdict (ok / move to …)'],
    ], 'Boutons du panneau', [4.6, 12.0], size=9)
    d.p('Constantes réglables en tête de fichier : `AUTO_S`, `HYSTERESIS_DB`, `LOAD_DB`, `BALANCE_LOAD_DB`, '
        '`CAPACITY`, `PATH_LOSS_EXP`. Les stations en mode manuel ou déconnectées volontairement ne sont '
        'jamais déplacées.')
    d.h2('sdn_controller.py')
    d.p('Application Ryu, OpenFlow 1.3 : commutateur à apprentissage. Règle « table-miss » vers le contrôleur, '
        'flux appris avec `idle_timeout` 30 s et `hard_timeout` 300 s ; quand une adresse MAC réapparaît sur un '
        'autre port (station qui change d\'AP), les flux vers l\'ancien port sont supprimés immédiatement. Il '
        'n\'est pas utilisé dans le laboratoire (AP et commutateurs en mode standalone) et ne doit pas être '
        'employé sur une topologie avec boucles.')

    # ------------------------------------------------------------- 10 ----
    d.h1('Module IA (src/ai)')
    d.figure(f('pipeline_ia.png'), 'Chaîne de traitement du planificateur.', 15.5)
    d.h2('planner.py — fonctions')
    d.table(['Groupe', 'Fonctions', 'Rôle'], [
        ['Topologie', '`load_topology`, `aps_of`, `radio_env`, `bounds_of`', 'Extraire AP, bruit, exposant, murs, '
         'emprise'],
        ['Modèle radio', '`modeled_rssi`, `features_at`, `throughput`, `truth_at`', 'RSSI, 7 variables, débit '
         'selon SINR, vérité avec shadowing'],
        ['Données', '`grid`, `random_points`, `free_points`, `dataset_offline`, `dataset_live`, `write_csv`', 'Jeu '
         'de données hors ligne ou mesuré'],
        ['Modèle', '`train`, `evaluate_model`', 'Forêt (scikit-learn si présent), comparaison au seuil RSSI'],
        ['Heatmap', '`heatmap`, `write_heatmap`, `push_heatmap`', 'RSSI ou P(mauvais) sur une grille, affichage '
         'live'],
        ['Placement', '`layout_metrics`, `optimise_layout`, `compare_layouts`', 'Recherche locale et évaluation '
         'avant / après'],
        ['Canaux', '`conflicts`, `cochannel_pairs`, `plan_channels`, `decide_switch`, `auto_switch`', 'Graphe de '
         'conflits, coloration, commutation live'],
        ['Zones', '`occupancy`, `predict_zones`', 'Clients attendus par cellule et par AP (routines)'],
        ['Rapport', '`run_report`, `report_markdown`, `main`', 'Tout en une commande'],
    ], 'Organisation de planner.py', [2.4, 7.4, 6.8], size=9)
    d.h2('forest.py')
    d.p('`_grow` construit récursivement un arbre CART : à chaque nœud, √p variables tirées au hasard, 16 '
        'seuils candidats au plus (milieux entre valeurs), gain de Gini ; arrêt à la profondeur maximale, sous '
        '`2·min_leaf` exemples ou nœud pur. Une feuille stocke la proportion de la classe positive ; '
        '`predict_proba` fait la moyenne des arbres. `fit_sklearn` entraîne avec scikit-learn puis recopie les '
        'arbres dans ce même format JSON. `scores` calcule exactitude, précision, rappel et F1 de la classe '
        '« mauvais service ».')
    d.h2('main.py')
    d.p('Lit un CSV « Measure all » (colonnes `modeled_rssi_dbm`, `requested_clients`, `tcp_streams_per_client`, '
        '`run_id`, `status`, `tcp_mbps`), étiquette « mauvais » si déconnecté ou débit < seuil, évalue un arbre '
        'de profondeur 3 par **Leave-One-Group-Out** sur `run_id`, compare au seuil RSSI, affiche l\'arbre final '
        'et peut l\'exporter (`joblib`, ouverture en mode `xb` pour ne jamais écraser un fichier).')
    d.h2('Expériences du rapport')
    d.p('`docs/rapport/experiments.py` reproduit tous les chiffres du rapport à partir des seules fonctions '
        'ci-dessus : deux scénarios, 7 modèles × 5 graines, importance des variables, sensibilité au bruit, '
        'placement, canaux, ablation et répartition des stations. Sortie : `results.json` et `figures/`.')

    # ------------------------------------------------------------- 11 ----
    d.h1('Sécurité, données et fichiers')
    d.table(['Sujet', 'Mesure prise dans le code'], [
        ['Secrets RADIUS', 'Jamais enregistrés dans la topologie : seulement le nom de la variable '
         'd\'environnement ; secret aléatoire sinon'],
        ['Mots de passe', 'PBKDF2-SHA256 100 000 itérations quand c\'est possible ; PEAP-MSCHAPv2 exige le clair '
         '(comptes EAP)'],
        ['Clé de l\'API', 'Seul son SHA-256 est écrit dans le registre ; comparaison en temps constant (`hmac`)'],
        ['Écoute réseau', 'API seulement sur 127.0.0.1'],
        ['Modèles IA', 'JSON, jamais `pickle` : charger un modèle ne peut exécuter de code'],
        ['Dossier de travail', '`/tmp/wim-config-*` en 0700, supprimé à l\'arrêt'],
        ['Fichiers root', '`match_owner` rend les fichiers écrits sous sudo à l\'utilisateur'],
        ['Système hôte', 'Règle udev et uplink limités aux interfaces simulées, retirés à l\'arrêt ; uplink '
         'uniquement sur demande'],
        ['Git', '`src/top/data/` ignoré (topologies avec phrases de passe, comptes, journaux)'],
    ], 'Sécurité dans le code', [3.6, 13.0], size=9)
    d.table(['Chemin', 'Contenu'], [
        ['`src/top/data/topology.json`', 'Sauvegarde par défaut de l\'éditeur'],
        ['`src/top/data/topologies/`', 'Autres topologies'],
        ['`src/top/data/auth/auth.json`', 'Comptes et règles'],
        ['`src/top/data/results/`', 'CSV de mesures'],
        ['`src/top/data/ai/`', 'Dataset, modèle, heatmaps, rapport IA'],
        ['`src/top/data/logs/simulation.log`', 'Journal de simulation'],
        ['`/tmp/wifi-intelligent-mininet/`', 'Registre des simulations, progression du démarrage'],
    ], 'Emplacement des fichiers', [6.4, 10.2], size=9)

    # ------------------------------------------------------------- 12 ----
    d.h1('Étendre le projet')
    d.h2('Ajouter un add-on')
    d.p('Dans le visualiseur : Tools › Add-ons › New… écrit un modèle dans `src/top/addons/` ; la fonction '
        '`run(sim, log)` reçoit l\'API ; `EVERY_S > 0` la rejoue périodiquement (agent). Pour un panneau à '
        'boutons, utiliser `Addon` comme `intelligent_wifi.py`.')
    d.h2('Ajouter un type de mesure')
    d.numbered(['Ajouter le nom dans `MEASURE_KINDS` pour le type d\'appareil concerné et documenter ses '
                'valeurs.', 'Implémenter la collecte dans la classe `Measures`.', 'L\'exposer dans la fenêtre '
                '« Measure all » si utile (`COLUMNS`).'])
    d.h2('Ajouter une variable ou un modèle IA')
    d.numbered(['Ajouter le nom dans `FEATURES` et sa valeur dans `features_at`.', 'Régénérer le dataset et '
                'ré-entraîner (`planner.py report`).', 'Pour un autre modèle, l\'ajouter à `models()` de '
                '`experiments.py` et comparer aux mêmes points de test ; garder un format de sauvegarde '
                'sans exécution de code.'])
    d.h2('Vérifications avant de livrer')
    d.code("git ls-files -z -- '*.py' | xargs -0 python3 -X pycache_prefix=\"$(mktemp -d)\" -m py_compile\n"
           'bash -n install_deps.sh\n'
           'sudo python3 src/top/launcher.py      # Check network, puis Simulate')

    # ------------------------------------------------------------- 13 ----
    d.h1('Dépannage')
    d.table(['Symptôme', 'Cause probable et correction'], [
        ['Seul le 1ᵉʳ SSID de chaque AP est entendu', 'NetworkManager gère les interfaces `apN-wlan1-1/-2` : '
         'vérifier `nmcli device status | grep ap` et `iw dev <bss> info | grep type` ; la règle udev doit être '
         'présente'],
        ['Stations associées mais sans adresse', 'Câble vers le serveur DHCP non tagué alors que le SSID a un '
         'VLAN : le redessiner en access sur ce VLAN'],
        ['Jamais connecté à un SSID entreprise', 'Aucune règle n\'autorise le compte (refus par défaut), mauvais '
         'identifiants, pas de service d\'authentification'],
        ['`Error creating interface pair … File exists`', 'Restes d\'une exécution : relancer (nettoyage '
         'automatique) ou `sudo mn -c`'],
        ['Plantage dans `configWmediumd`', 'Nom d\'équipement de plus de 9 caractères'],
        ['Le visualiseur montre l\'ancienne interface', 'Binaires compilés en retard : lancer '
         '`sudo python3 src/top/launcher.py`'],
        ['Ping bloqué signalé `[FAIL]`', 'Peut être voulu par l\'ACL : vérifier la politique du pare-feu'],
        ['Quelque chose manque sur le système', 'Lanceur › F1 (System check) donne la commande d\'installation'],
    ], 'Problèmes fréquents', [5.4, 11.2], size=9)
    d.h1('Glossaire', new_page=True)
    d.table(['Terme', 'Définition'], [
        ['hostapd / wpa_supplicant', 'Démons Linux côté point d\'accès / côté client Wi-Fi'],
        ['mac80211_hwsim', 'Module noyau qui crée des radios Wi-Fi simulées'],
        ['wmediumd', 'Simulateur du médium sans fil (pertes, interférences) entre radios hwsim'],
        ['Espace de noms réseau', 'Pile réseau isolée du noyau Linux : chaque nœud Mininet en a une'],
        ['Fail-mode standalone', 'OVS se comporte en commutateur à apprentissage sans contrôleur'],
        ['Trunk / access', 'Port 802.1Q transportant plusieurs VLAN tagués / un seul VLAN non tagué'],
        ['JSON-RPC', 'Protocole d\'appel de procédure distante en JSON'],
        ['Hystérésis', 'Seuil de gain minimal pour changer de décision, évite les oscillations'],
        ['Shadowing', 'Variation aléatoire du signal autour du modèle moyen (log-normale)'],
    ], None, [4.6, 12.0], size=9)
    return d.save(os.path.join(RAP, 'Guide_Code_Architecture.docx'))


if __name__ == '__main__':
    print(build())
