# Projet Wi-Fi intelligent

Français | [English](README.md)

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.8+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Bash-4EAA25?style=flat-square&logo=gnubash&logoColor=white" alt="Bash">
  <img src="https://img.shields.io/badge/Ubuntu-E95420?style=flat-square&logo=ubuntu&logoColor=white" alt="Ubuntu">
  <img src="https://img.shields.io/badge/Arch_Linux-1793D1?style=flat-square&logo=archlinux&logoColor=white" alt="Arch Linux">
  <br>
  <img src="https://img.shields.io/badge/Mininet--WiFi-emulator-orange?style=flat-square" alt="Mininet-WiFi">
  <img src="https://img.shields.io/badge/Open_vSwitch-OpenFlow-0B5394?style=flat-square" alt="Open vSwitch">
  <img src="https://img.shields.io/badge/Ryu-SDN_controller-CC0000?style=flat-square" alt="Ryu">
  <img src="https://img.shields.io/badge/hostapd-wpa__supplicant-555555?style=flat-square" alt="hostapd / wpa_supplicant">
  <img src="https://img.shields.io/badge/FreeRADIUS-802.1X-2E4C6D?style=flat-square" alt="FreeRADIUS">
  <img src="https://img.shields.io/badge/dnsmasq-DHCP-6A5ACD?style=flat-square" alt="dnsmasq">
  <br>
  <img src="https://img.shields.io/badge/Tkinter-GUI-FFD43B?style=flat-square" alt="Tkinter">
  <img src="https://img.shields.io/badge/OpenGL-5586A4?style=flat-square&logo=opengl&logoColor=white" alt="OpenGL">
  <img src="https://img.shields.io/badge/Pillow-imaging-8CAAE6?style=flat-square" alt="Pillow">
  <img src="https://img.shields.io/badge/NumPy-013243?style=flat-square&logo=numpy&logoColor=white" alt="NumPy">
  <img src="https://img.shields.io/badge/scikit--learn-F7931E?style=flat-square&logo=scikitlearn&logoColor=white" alt="scikit-learn">
</p>

Projet réalisé dans le cadre du cours *Réseaux Locaux des Entreprises*. Nous modélisons le Wi-Fi d'un petit bureau de startup et nous nous appuyons sur des mesures dans un réseau émulé pour décider où placer chaque point d'accès et à quel AP chaque appareil doit se connecter au fil de sa journée.

Le réseau tourne sur [Mininet-WiFi](https://github.com/intrig-unicamp/mininet-wifi) : tout est du vrai réseau Linux, `hostapd`, `wpa_supplicant`, serveurs DHCP et RADIUS fonctionnent comme sur de vraies machines. On dessine le réseau dans un éditeur, on le lance, on le suit dans une vue 3D et on le mesure.

Le rapport complet est dans [Rapport de projet 5 - Wifi Intelligent.pdf](Rapport%20de%20projet%205%20-%20Wifi%20Intelligent.pdf) et la présentation dans [Presentation de projet 5 - Wifi Intelligent.pptx](Presentation%20de%20projet%205%20-%20Wifi%20Intelligent.pptx).

## Sommaire

1. [Fonctionnalités](#1-fonctionnalités)
2. [Prérequis](#2-prérequis)
3. [Installation](#3-installation)
4. [Déroulement](#4-déroulement)
5. [Étape 1: le lanceur](#5-étape-1-le-lanceur)
6. [Étape 2: concevoir un réseau dans l'éditeur](#6-étape-2-concevoir-un-réseau-dans-léditeur)
7. [Étape 3: Wi-Fi, sécurité, VLAN et DHCP](#7-étape-3-wi-fi-sécurité-vlan-et-dhcp)
8. [Étape 4: vérifier avant de lancer](#8-étape-4-vérifier-avant-de-lancer)
9. [Étape 5: simuler](#9-étape-5-simuler)
10. [Étape 6: la vue en direct](#10-étape-6-la-vue-en-direct)
11. [Étape 7: mesurer, automatiser, analyser](#11-étape-7-mesurer-automatiser-analyser)
12. [Recettes](#12-recettes)
13. [Règles imposées par l'éditeur](#13-règles-imposées-par-léditeur)
14. [Dépannage](#14-dépannage)
15. [Où sont les fichiers](#15-où-sont-les-fichiers)
16. [Vérifier que tout fonctionne](#16-vérifier-que-tout-fonctionne)

## 1. Fonctionnalités

- Un lanceur, un éditeur de topologie et une vue 3D en direct, avec thèmes clair et sombre et une vue OpenGL optionnelle.
- Des points d'accès à plusieurs SSID. Sécurité ouverte, WPA2, WPA3, mixte WPA2/WPA3 ou Entreprise (EAP sur l'AP lui-même, ou FreeRADIUS).
- VLAN et sous-réseaux nommés, serveurs DHCP, pare-feux, identifiants par station, routines quotidiennes, jour/nuit et murs dessinés sur un plan.
- Les stations se comportent comme de vrais clients : elles se connectent avec leurs identifiants, uniquement dans la portée d'un AP, décrochent quand on les éloigne et cherchent à nouveau.
- Des modèles prêts à l'emploi : un bureau simple, un bureau avec VLAN et Wi-Fi d'entreprise, et un bâtiment sur deux étages.
- *Check network* liste tout ce qui échouera avant de lancer la simulation. Une palette de commandes (`Ctrl+K`) accepte des demandes simples comme « add 3 stations ».
- Dans la simulation : mesures par station exportées en CSV, atténuation des murs, banc d'essai d'itinérance, configuration en direct et CLI.
- Des scripts d'extension pilotent une simulation en cours via son API. L'extension *Wi-Fi intelligent* est la principale.
- Outils d'IA dans `src/ai/` : modèle de signal par forêt aléatoire, cartes de chaleur, optimiseur de placement des AP, plan de canaux et de bandes, classifieur de mauvais service.

## 2. Prérequis

| | |
|---|---|
| Système | **Ubuntu** (de préférence LTS) ou **Arch Linux** et ses dérivées (CachyOS, Manjaro, EndeavourOS) |
| Noyau | le module `mac80211_hwsim` (radios simulées). Ubuntu : dans `linux-modules-extra` ; Arch : dans le noyau standard |
| Python | 3.8 ou plus récent, avec Tkinter |
| Droits | `sudo` : une simulation crée des espaces de noms réseau, des interfaces et des radios |

## 3. Installation

```sh
git clone https://github.com/flimple/wifi-intelligent-mininet
cd wifi-intelligent-mininet
./install_deps.sh
```

`install_deps.sh` détecte le système et peut être relancé sans risque (les étapes terminées sont sautées).

* **Ubuntu** : paquets via `apt`, puis Mininet-WiFi avec son propre installateur.
* **Arch** : paquets via `pacman`, puis Mininet, Mininet-WiFi, `wmediumd` et `hwsim_mgmt` compilés depuis les sources dans `src/top/libs/` (ignoré par Git), Open vSwitch activé et `ovs-testcontroller` lié en tant que `controller`.

Pour fixer une version de Mininet-WiFi : `MININET_WIFI_REF=<commit ou tag> ./install_deps.sh`.

Le simulateur s'adapte seul aux différences entre les deux systèmes (FreeRADIUS dans `/etc/freeradius/3.0` ou `/etc/raddb`, lancé en tant que `freeradius` ou `radiusd` ; son propre script client DHCP ; noms des services Open vSwitch). Après l'installation, ouvrez le lanceur et appuyez sur **F1** (System check) : il liste ce qui manque encore, avec la commande exacte pour votre système.

## 4. Déroulement

```text
 lanceur ──► éditeur ─────────────► Check network ──► Simulate ──► vue ──────► mesures / extensions / IA
   │         dessiner appareils,      (corriger ce        │        déplacer appareils, CSV, cartes de chaleur,
   │         SSID, VLAN, DHCP,         qu'il signale)     │        suivre les liens,   optimiseur de placement
   │         comptes, identifiants                        │        terminal CLI
   └── F1 System check                      journal : src/top/data/logs/simulation.log
```

1. **Lanceur** : vérifier le système, choisir une topologie, ouvrir l'éditeur ou simuler.
2. **Éditeur** : dessiner le réseau et régler son Wi-Fi, sa sécurité, ses VLAN et son DHCP. Enregistrer.
3. **Check network** : corriger chaque problème listé.
4. **Simulate** : le réseau est construit, configuré et vérifié.
5. **Vue** : suivre et modifier le réseau en cours.
6. **Mesurer, automatiser, analyser** : mesures CSV, scripts d'extension, outils IA.

## 5. Étape 1: le lanceur

```sh
sudo src/top/mininet-launcher
```

> `src/top/mininet-launcher` et l'éditeur `src/top/libs/miniedit` sont des builds tiers compilés.

La fenêtre du lanceur propose :

| | |
|---|---|
| **Simulate** (`S`) | lance la topologie choisie |
| **Open editor** (`E`) | ouvre l'éditeur de topologie |
| **Topology > Change...** | choisit le fichier à simuler (par défaut `src/top/data/topology.json`) |
| **Options** | mode sombre, masquer le terminal de simulation, arrêter NetworkManager pendant les simulations, nettoyer avant chaque simulation, sortie de la simulation, arrêter la simulation, System check (`F1`), nettoyer maintenant |

Lancez-le avec `sudo` : la simulation a besoin des droits root. Pour le démarrer depuis le bureau sans terminal, créez un fichier `.desktop` dont la ligne `Exec` le lance via `pkexec` (la demande de mot de passe graphique du système).

## 6. Étape 2: concevoir un réseau dans l'éditeur

Partez d'une page vierge, d'un **modèle** ou d'un fichier. La bande sous le ruban indique toujours l'étape suivante ; **Do it** la fait pour vous. **Ctrl+K** ouvre la palette de commandes, qui accepte aussi les demandes simples.

### Appareils

| Appareil | Rôle |
|---|---|
| Point d'accès (AP) | diffuse un ou plusieurs SSID ; sert aussi de port de commutateur pour ses stations |
| Station | un client Wi-Fi (ordinateur portable, téléphone) |
| Voiture | une station mobile |
| Hôte | une machine filaire : serveur, routeur, hôte DHCP ou RADIUS |
| Commutateur | relie AP et hôtes par câble |
| Contrôleur | contrôleur OpenFlow optionnel. Sans lui, mettez les AP et commutateurs en mode d'échec `standalone` (ils fonctionnent alors comme des commutateurs à apprentissage classiques) |

**Noms des appareils** : une lettre, puis des lettres, chiffres ou `_`, **9 caractères au plus**. Linux limite les noms d'interface à 15 caractères et Mininet en ajoute jusqu'à 6 (`Boss_phone-wlan0` en ferait 16 et n'est jamais créé).

### Liens

* **Câble** (filaire) : AP ↔ commutateur, commutateur ↔ hôte, commutateur ↔ commutateur. Quand vous tracez un câble, l'éditeur demande le VLAN du port (voir [VLAN sur les câbles](#vlan-sur-les-câbles)).
* **Lien Wi-Fi** (station → AP) : optionnel. Il indique à la station quel AP essayer en premier. Les stations peuvent aussi se connecter avec leurs identifiants sans aucun lien (voir [Comment une station choisit](#comment-une-station-choisit-où-se-connecter)).
* Liens **ad hoc / mesh** entre stations.

### Portées et positions

Chaque AP et chaque station a une position (en mètres) et une **portée**, dessinée par un cercle. Une station n'est connectée à un AP que lorsqu'elle est **dans la portée de cet AP**. Les murs affaiblissent le signal ; leur matériau et leur épaisseur se règlent mur par mur.

Enregistrez avec **Ctrl+S** : les fichiers vont dans `src/top/data/` (local, jamais dans Git).

## 7. Étape 3: Wi-Fi, sécurité, VLAN et DHCP

Les réglages se trouvent à deux endroits :

* **Clic droit sur un appareil > Device settings** : les **SSIDs** d'un AP ; les **Credentials** d'une station ; les **Commands** prévues de n'importe quel appareil.
* **Network > Network settings** : onglets **VLANs**, **DHCP**, **Firewalls**, **Auth services**, **Accounts** (utilisateurs et règles), routines et jour/nuit.

### SSID (sur un AP)

| Champ | Signification |
|---|---|
| SSID | le nom du réseau, 1 à 32 caractères |
| BSSID | l'adresse MAC de la radio de l'AP (ex. `02:00:00:00:02:00`) ; vide = automatique |
| VLAN | le VLAN où va le trafic de ce SSID (optionnel) |
| Security | `open`, `wpa2-psk`, `wpa3-sae`, `wpa2-wpa3`, `wpa2-enterprise`, `wpa3-enterprise` |
| Passphrase | sécurité personnelle uniquement, **8 à 63 caractères** |
| Auth service | entreprise uniquement : un service de Network settings > Auth services |
| EAP method | entreprise uniquement : `peap` (par défaut), `ttls`, `tls` |
| Hidden | le nom n'est pas diffusé |

Le premier SSID d'un AP est aussi son SSID principal. Un AP peut servir plusieurs SSID sur des VLAN différents.

### Identifiants des stations

| Champ | Signification |
|---|---|
| Identity | SSID d'entreprise uniquement (ex. `alice@corp.test`) |
| Password | SSID personnels : la phrase secrète (8 à 63 caractères) ; entreprise : le mot de passe du compte |
| Preferred SSID | renseigné : la station n'utilise que ce SSID |
| Auto-connect to what is in range | activé par défaut (voir ci-dessous) |

Mots de passe et phrases secrètes sont enregistrés **en clair** dans le fichier de topologie : utilisez des valeurs de démonstration. Un secret RADIUS n'est jamais enregistré (seulement le nom de la variable d'environnement qui le contient).

#### Comment une station choisit où se connecter

| Réglage | Ce que fait la station |
|---|---|
| **Preferred SSID** renseigné | uniquement ce SSID (celui de l'AP lié en premier) |
| Pas de SSID préféré, connexion auto **activée** | d'abord le SSID de l'AP lié, puis **tout SSID qu'elle peut rejoindre** : celui dont la phrase secrète égale son mot de passe, un SSID d'entreprise si elle a une identité, tout SSID ouvert. Les identifiants qui conviennent passent avant les SSID ouverts, l'AP le plus proche d'abord |
| Pas de SSID préféré, connexion auto **désactivée** | uniquement le SSID de l'AP lié ; rien sans lien |

Pendant la simulation, une station ne se connecte que si elle n'est pas déjà connectée, choisit l'AP **à portée** le plus fort et, sortie de portée, se déconnecte et cherche à nouveau. Une station sans identifiants rejoint seule les SSID ouverts à portée.

### VLAN (Network settings > VLANs)

| Champ | Signification |
|---|---|
| VLAN id | 1 à 4094 |
| Name | utilisé par les SSID, le DHCP et les règles |
| Subnet / Gateway | ex. `192.168.10.0/24` / `192.168.10.1` (passerelle dans le sous-réseau) |
| Router | l'hôte qui route ce VLAN |
| DHCP server | le serveur DHCP qui le sert (vide = adresses statiques) |
| SSIDs | les SSID associés à ce VLAN |
| Isolate clients | les clients du VLAN ne peuvent pas se joindre entre eux |

#### VLAN sur les câbles

Un SSID avec un VLAN **étiquette** son trafic Wi-Fi. Le trafic étiqueté n'atteint un hôte ordinaire que par un port **access** qui retire l'étiquette :

* **Câble vers un hôte** (serveur DHCP, routeur, hôte RADIUS) qui sert le VLAN : **access**, ce VLAN. Sans cela, l'hôte jette le trafic étiqueté sans rien dire et les stations n'obtiennent jamais d'adresse.
* **Câble entre commutateurs / AP** : **trunk** avec les VLAN transportés (ou non renseigné : un port Open vSwitch non renseigné transporte tous les VLAN).
* Un hôte qui sert **plusieurs** VLAN (un routeur) : **trunk** ; le simulateur lui donne une interface par VLAN.

La fenêtre VLAN apparaît quand on trace un câble : pour changer le VLAN d'un câble, supprimez-le et tracez-le à nouveau.

### DHCP (Network settings > DHCP)

| Champ | Signification |
|---|---|
| Name / Runs on | le nom du serveur et l'hôte qui le fait tourner |
| Software | `dnsmasq` (par défaut), BusyBox `udhcpd`, Kea, ISC dhcpd |
| VLAN | le VLAN qu'il sert (ou renseignez le champ **DHCP server** du VLAN : les deux sens fonctionnent) |
| Range | première et dernière adresse, dans le sous-réseau (ex. `192.168.1.10, 192.168.1.99`) |
| Bail, passerelle, DNS, baux statiques | comme indiqué |

Une station obtient son adresse par DHCP quand elle rejoint un SSID dont le VLAN a un serveur DHCP **et que son champ IP est vide**. Ces stations démarrent sans adresse (pas de `10.0.0.x` automatique). Une station à IP fixe ne demande jamais le DHCP.

### Sécurité entreprise : services d'authentification, comptes et règles

* **Auth services** : `internal` (l'AP vérifie lui-même les connexions : le plus simple) ou `freeradius` (un serveur FreeRADIUS sur l'hôte de votre choix, relié automatiquement aux AP).
* **Accounts** : une ligne par utilisateur : identité (ex. une adresse e-mail), mot de passe, **attributs** optionnels (`rank = 3`, `dept = sales`).
* **Rules** : décident qui peut rejoindre quel SSID. La **première règle qui correspond** décide ; **sans règle correspondante, la connexion est refusée**. Une règle a des conditions (`All of`, `Any of` : `attribut op valeur`, avec `==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not_in`, `contains`, `matches`), les SSID concernés, un VLAN optionnel où placer les utilisateurs concernés, et Allow.

Comptes et règles sont dans `src/top/data/auth/auth.json` (local, pas dans Git).

## 8. Étape 4: vérifier avant de lancer

**Network > Check network** liste tout ce qui ne fonctionnera pas, avec un lien **show** vers l'appareil :

* appareils hors de portée de tout AP, liens Wi-Fi au-delà de la portée, câbles manquants entre commutateurs, boucles, canaux qui se chevauchent, IP en double ou invalides, hôtes sans câble ;
* tout problème de Network settings : hôtes, serveurs, VLAN ou services d'authentification manquants, adresses hors de leur sous-réseau ;
* problèmes de stations : mot de passe différent de la phrase secrète du SSID, SSID préféré qu'aucun AP ne diffuse, identifiants qui ne conviennent à aucun SSID, entreprise sans identité, IP statique sur un VLAN DHCP ;
* problèmes de VLAN : un hôte qui sert un VLAN Wi-Fi par un câble non étiqueté, un VLAN qui liste un SSID qu'aucun AP ne diffuse ;
* noms que Mininet ne peut pas utiliser.

Les formulaires refusent aussi les valeurs qui ne peuvent pas fonctionner (phrase secrète WPA3 de 6 caractères, passerelle hors du sous-réseau...) avec un message qui explique pourquoi. Voir [Règles imposées par l'éditeur](#13-règles-imposées-par-léditeur).

## 9. Étape 5: simuler

Dans le lanceur : **Topology > Change...**, puis **Simulate**. Ce qui se passe, dans l'ordre :

1. **Nettoyage** : ce que les simulations précédentes ont laissé (un programme de point d'accès qui garde une radio, des clients de station, des serveurs DHCP et RADIUS, des interfaces, des dossiers de travail) est supprimé. Rien n'est touché tant qu'une autre simulation tourne, ni jamais le Wi-Fi de votre propre système.
2. **Construction** : appareils, radios, câbles et le support sans fil (`wmediumd`).
3. **Configuration** (lignes `*** config:`) : VLAN et ports, routeurs, SSID et sécurité (`hostapd`), RADIUS, serveurs DHCP, pare-feux, stations (`wpa_supplicant`, clients DHCP), commandes prévues. Une étape qui échoue est signalée par `PROBLEM:` et la suite continue.
4. **Attente** : jusqu'à 20 s, le temps que les stations Wi-Fi soient connectées et que les stations DHCP aient une adresse (`*** waited N s for Wi-Fi association and DHCP`).
5. **Vérifications au démarrage** : lignes `[PASS]`, `[FAIL]`, `[SKIP]`, `[UNKNOWN]` pour les interfaces, adresses, câbles, associations, groupes connectés, pings entre chaque paire, contrôleurs et tables de flux.
6. **Vue et CLI** : la vue 3D s'ouvre ; le terminal affiche `mininet-wifi>`.

Tout est écrit dans `src/top/data/logs/simulation.log`. **Fermez la fenêtre de la vue** (ou tapez `exit`) pour arrêter la simulation.

### Commandes utiles à l'invite `mininet-wifi>`

| Commande | Ce qu'elle affiche |
|---|---|
| `sta1 iw dev sta1-wlan0 link` | l'AP (BSSID), le SSID et le signal auxquels sta1 est connectée, ou `Not connected.` |
| `ap1 iw dev` | les interfaces de l'AP (une par SSID) |
| `sta1 ip -br -4 addr` | l'adresse de sta1 (par DHCP quand son VLAN a un serveur) |
| `sta1 ping -c 3 192.168.1.1` | l'accessibilité, ex. de la passerelle |
| `pingall` | pings entre chaque paire, **avec les adresses attribuées par Mininet au démarrage** (pas celles du DHCP) |
| `exit` | arrête la simulation |

Pour lister chaque adresse active et la pinguer depuis chaque autre appareil (fonctionne avec les adresses DHCP) :

```text
py print('\n'.join('%s -> %s %s %s' % (a.name, b.name, ip, 'OK' if ' 0% packet loss' in a.cmd('ping -c1 -W1', ip) else 'FAIL') for a in set(net.hosts+net.stations) for b in set(net.hosts+net.stations) if a is not b for ip in b.cmd("ip -4 -o addr show scope global | awk '{print $4}' | cut -d/ -f1").split()))
```

## 10. Étape 6: la vue en direct

* **Faites glisser** un appareil pour le déplacer (**Maj+glisser** : hauteur). Les stations sorties de portée se déconnectent et cherchent à nouveau ; amenées à portée d'un AP qu'elles peuvent rejoindre, elles se connectent.
* **Liens** : ligne ondulée verte = connectée, avec le signal en dBm ; rouge = connectée au-delà de la portée (ne devrait plus arriver) ; le badge d'un AP compte ses clients.
* **Clic droit sur une station > Connect to** l'associe à la main.
* **Double-clic** sur un appareil : ses détails. **D** : liste des appareils. **T / 3 / F** : vue de dessus, 3D, ajuster. **F1** : aide. **Ctrl+K** : recherche.
* **Tools** : liste des appareils, configuration en direct, **terminal CLI** (l'invite Mininet dans la vue), Measure all, Wall cost, Roaming test, Output, Add-ons.

La ligne d'état affiche l'**identifiant et la clé** de la simulation pour l'API du simulateur. **Y** (ou F2) copie la clé ; **I** (ou F3) copie la commande complète qui lance l'extension Wi-Fi intelligent sur cette simulation (collez-la dans un terminal, puis **Allow**).

## 11. Étape 7: mesurer, automatiser, analyser

* **Tools > Measure all** écrit un CSV de chaque station (RSSI, débit, latence, pertes) dans `src/top/data/results/`.
* **Wall cost** montre ce que chaque mur coûte en signal ; **Roaming test** mesure l'itinérance entre AP.
* **Add-ons** : **New...** écrit un modèle de script dans `src/top/addons/` ; modifiez-le et cliquez sur **Run**. Une extension utilise l'API du simulateur pour déplacer des stations, lire chaque mesure, changer canaux et bandes, bannir des IP, charger des cartes de chaleur ; avec `EVERY_S`, elle tourne en continu comme un agent. Le modèle s'explique de lui-même : `run(sim, log)` est appelée avec l'API du simulateur (le même objet que `connect()` ci-dessous) et une fonction de journal.
* **Depuis l'extérieur**, avec l'identifiant et la clé de la ligne d'état :

  ```python
  from src.top.libs.custom_gui import connect, list_simulations
  print(list_simulations())
  sim = connect('<id>', '<key>')
  sim.devices(); sim.set_position(station='sta1', x=20, y=15)
  ```

* **Extensions connectées** (un script avec son propre panneau dans la simulation) :

  ```bash
  python3 src/wifi/intelligent_wifi.py [<id> <key>]   # les demande s'ils sont omis
  ```

  La vue vous demande d'**autoriser** (**Allow**) ou de **refuser** (**Deny**) l'extension. Autorisée, elle obtient un panneau avec un bouton par fonction (ses propres couleurs et icônes), un journal d'activité et **Disconnect** ; fermer le panneau ou Ctrl+C dans le script y met fin. Une fois connectée, elle peut lire et modifier chaque appareil. *Wi-Fi intelligent* transfère les stations vers l'AP où l'IA prévoit le meilleur débit pour chaque client (maintenant et quelques secondes plus loin sur sa routine ; la marge de signal départage ; immédiatement quand l'AP actuel va mal servir ; avec hystérésis ; si une connexion échoue, l'AP suivant est essayé), équilibre la charge, reconnecte les stations perdues, corrige les canaux qui se chevauchent, fonctionne en pilote automatique et fait un rapport sur le réseau. Les modèles sont `src/top/data/ai/model_handoff.json` (risque) et `model_throughput.json` (Mbit/s) ; ceux qui manquent sont entraînés en arrière-plan sur la topologie en cours, et l'ancienne règle signal-et-charge décide en attendant (et chaque fois que l'IA échoue). `--model CHEMIN` utilise un autre modèle, `--no-ai` garde seulement la règle ; le bouton **AI model** montre lequel décide et le réentraîne. Écrivez la vôtre avec `custom_gui.Addon` :

  ```python
  addon = Addon(sim_id, key, 'Mon extension', 'Ce qu\'elle fait', icon='wifi')

  @addon.function('Le faire', color='#16a34a', icon='bolt')   # ou {'path': ...} / {'data': base64}
  def do_it(sim, addon):
      addon.log('en cours...')
      return 'terminé'                                          # affiché sur le panneau

  addon.run()
  ```

* **IA** :
  * `python3 src/ai/planner.py report <topology.json>` : modèle de signal, cartes de chaleur, meilleur placement des AP, plan de canaux.
  * `python3 src/ai/main.py src/top/data/results/<mesures>.csv` : entraîne le classifieur de mauvais service sur des données mesurées.

## 12. Recettes

### A. Wi-Fi ouvert avec DHCP

1. Appareils : `ap1`, `s1` (commutateur), `h1` (hôte), `sta1`, `sta2`. Câbles `ap1`-`s1` et `s1`-`h1`.
2. Network settings > VLANs : `vlan1`, id `1`, sous-réseau `192.168.1.0/24`, passerelle `192.168.1.1`, routeur `h1`, serveur DHCP `dhcp1`.
3. Network settings > DHCP : `dhcp1`, tourne sur `h1`, plage `192.168.1.10, 192.168.1.99`.
4. IP de `h1` : `192.168.1.1/24`. Stations : champ IP **vide**.
5. ap1 > Device settings > SSIDs : `wifi1`, `open`, VLAN `vlan1`.
6. Câbles : `ap1`-`s1` **trunk** VLAN 1 ; `s1`-`h1` **access** VLAN 1.
7. Check network, Simulate. Résultat attendu : `sta1 joins wifi1 (open, VLAN vlan1)` et des stations en `192.168.1.x`.

### B. WPA3 Personnel

1. SSID de ap1 : sécurité `wpa3-sae` (ou `wpa2-wpa3` pour les appareils plus anciens aussi), phrase secrète de **8 à 63 caractères**.
2. Chaque station : Credentials > Password = la même phrase secrète. Sans lien Wi-Fi, un mot de passe correspondant suffit pour choisir le SSID.
3. Résultat attendu : `sta1 joins <SSID> (wpa3-sae)` ; les trames de gestion protégées (exigées par WPA3) sont activées automatiquement.

### C. WPA3 Entreprise avec plusieurs utilisateurs

1. Network settings > Auth services : `corp-auth`, `internal`.
2. Accounts : une ligne par utilisateur (`alice@corp.test` / `alicepass`, `bob@corp.test` / `bobpass`...).
3. **Rules** : au moins une, ex. nom `staff`, SSIDs `Corp`, Allow (sans condition = tout le monde). Sans règle, toute connexion est refusée.
4. SSID de l'AP : `Corp`, `wpa3-enterprise`, service d'authentification `corp-auth`, EAP `peap`. Le certificat de l'AP est généré automatiquement.
5. Chaque station : Credentials > Identity et Password d'un compte.

### D. RADIUS avec des rangs : deux AP, chacun pour un rang différent

1. Un hôte pour RADIUS (ex. `hradius`), câblé au commutateur des AP.
2. Auth services : `corp-radius`, `freeradius`, hôte RADIUS `hradius`, variable du secret `RADIUS_SECRET` (un secret aléatoire est généré si elle n'est pas définie).
3. Comptes avec un attribut : `boss@corp.test` `rank = 5`, `alice@corp.test` `rank = 3`, `bob@corp.test` `rank = 1`.
4. Un SSID par AP, tous deux `wpa3-enterprise`, authentification `corp-radius` : `ExecAP` sert `Exec`, `StaffAP` sert `Staff`.
5. Règles (la première qui correspond l'emporte) :

   | Nom | All of | SSIDs | Allow |
   |---|---|---|---|
   | `exec-only` | `rank >= 4` | `Exec` | ✔ |
   | `staff` | `rank >= 1` | `Staff` | ✔ |

6. Les stations reçoivent identités et mots de passe. Sans SSID préféré, elles essaient chaque SSID d'entreprise à portée, le plus proche d'abord.

Tester les décisions sans simuler (depuis `src/top`) :

```sh
python3 -c "
import sys; sys.path.insert(0,'libs'); import custom_gui as g
db = g.open_db()
for who in ('boss@corp.test','alice@corp.test','bob@corp.test'):
    for ssid in ('Exec','Staff'):
        print(who, ssid, db.decide(who, ssid)['reason'])"
```

Dans la simulation, placez Bob à côté d'ExecAP : il reste déconnecté (refusé sur `Exec`) ; faites-le glisser dans la portée de StaffAP : il rejoint `Staff`. RADIUS journalise les refus (`authdb: bob@corp.test refused on Exec: ...`) dans le dossier de travail de la simulation `/tmp/wim-config-*/` (root uniquement, pendant qu'elle tourne).

## 13. Règles imposées par l'éditeur

| Où | Règle |
|---|---|
| Noms des appareils | une lettre, puis lettres / chiffres / `_`, 9 caractères au plus |
| SSID | 1 à 32 caractères |
| Phrase secrète personnelle (`wpa2-psk`, `wpa3-sae`, `wpa2-wpa3`) | 8 à 63 caractères |
| SSID d'entreprise | nécessite un service d'authentification |
| BSSID | une adresse MAC ou vide |
| Mot de passe de station (personnel) | 8 à 63 caractères |
| VLAN | id 1 à 4094, un nom, un sous-réseau valide, passerelle dans le sous-réseau |
| DHCP | un nom, un hôte, deux adresses de plage valides (ou un VLAN avec un sous-réseau) |

Les formulaires refusent ces valeurs sur **OK** avec un message « This will not work » ; Check network liste celles déjà présentes dans un fichier.

## 14. Dépannage

Commencez par le journal (`src/top/data/logs/simulation.log`) : les lignes `PROBLEM:` nomment l'étape qui échoue.

| Symptôme | Cause et solution |
|---|---|
| `the passphrase needs 8 characters or more` | les phrases secrètes WPA2 / WPA3 personnelles font 8 à 63 caractères : changez-la sur le SSID et sur les stations |
| `router h1 does not exist`, `DHCP dhcp1: host 'h1' does not exist` | un VLAN ou un serveur DHCP désigne un hôte supprimé : rajoutez-le ou mettez à jour le réglage |
| Stations connectées mais sans adresse DHCP | le câble vers l'hôte DHCP n'est pas étiqueté alors que le SSID a un VLAN : retracez-le en **access** sur ce VLAN (Check network le signale). Ou la station a une IP fixe |
| `DHCP ... run on the same device ...; kea holds UDP port 67` | Kea et ISC dhcpd prennent le port DHCP pour tout l'appareil : donnez à chaque serveur DHCP son propre hôte (dnsmasq et udhcpd peuvent partager). Check network le signale aussi |
| `DHCP ... stopped at once with code ...` | le serveur n'a pas pu démarrer ; la fin de son journal suit. Pour Kea / ISC dhcpd sur Ubuntu, lancez `./install_deps.sh` (il autorise les dossiers de la simulation dans AppArmor) |
| Une station ne se connecte jamais à un SSID d'entreprise | aucune règle n'autorise son compte (par défaut : refus), identité / mot de passe erronés, ou pas de service d'authentification sur le SSID |
| Une station reste déconnectée | aucun AP à portée qu'elle puisse rejoindre : placez-la dans le cercle d'un AP, vérifiez ses identifiants, ou sa connexion auto est désactivée sans lien |
| `Error creating interface pair ... File exists` | interfaces laissées par un lancement précédent : relancez la simulation (les restes sont nettoyés automatiquement), ou `sudo mn -c` |
| `Match already configured` de hostapd | le point d'accès d'un lancement précédent gardait la radio : nettoyé automatiquement au démarrage suivant |
| Plantage dans `configWmediumd` (`'NoneType' object is not subscriptable`) | un nom d'appareil de plus de 9 caractères : renommez-le |
| `No such file or directory: '/etc/freeradius/3.0'` | FreeRADIUS manquant : installez-le (`install_deps.sh`) ; le `/etc/raddb` d'Arch est trouvé automatiquement |
| La vue affiche l'ancienne interface | les `mininet-launcher` / `miniedit` compilés ne sont pas à jour : récupérez les derniers builds |
| Le signal affiche `0.0 dBm` un instant | rempli dans les 2 s qui suivent la connexion |
| Il manque quelque chose sur le système | lanceur > **F1** System check : donne la commande d'installation pour Ubuntu ou Arch |

## 15. Où sont les fichiers

| Chemin | Contenu |
|---|---|
| `src/top/data/topology.json` | l'enregistrement par défaut de l'éditeur, simulé par défaut |
| `src/top/data/topologies/` | vos autres topologies |
| `src/top/data/auth/auth.json` | comptes et règles |
| `src/top/data/results/` | CSV de mesures |
| `src/top/data/logs/simulation.log` | journal de la simulation |
| `src/top/addons/` | vos scripts d'extension |
| `src/top/libs/profile/` | tailles de fenêtres et options |
| `src/top/resources/` | topologies d'exemple et images |
| `/tmp/wim-config-*` | le dossier de travail d'une simulation en cours (fichiers et journaux hostapd, wpa_supplicant, DHCP, RADIUS ; root uniquement) |

Tout ce qui est sous `src/top/data/` est local : Git l'ignore.

## 16. Vérifier que tout fonctionne

Chaque simulation se vérifie au démarrage : interfaces, adresses, câbles, associations, groupes connectés, pings entre chaque paire, contrôleurs et tables de flux (les lignes `[PASS]` / `[FAIL]` de `src/top/data/logs/simulation.log`, voir l'[étape 5](#9-étape-5-simuler)). Avant le lancement, **Check network** dans l'éditeur liste ce qui ne fonctionnera pas ([étape 4](#8-étape-4-vérifier-avant-de-lancer)).
