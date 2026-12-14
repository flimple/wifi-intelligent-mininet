# Projet Wi-Fi intelligent

Français | [English](README.en.md)

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.8+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Bash-4EAA25?style=flat-square&logo=gnubash&logoColor=white" alt="Bash">
  <img src="https://img.shields.io/badge/Ubuntu-E95420?style=flat-square&logo=ubuntu&logoColor=white" alt="Ubuntu">
  <img src="https://img.shields.io/badge/Arch_Linux-1793D1?style=flat-square&logo=archlinux&logoColor=white" alt="Arch Linux">
  <br>
  <img src="https://img.shields.io/badge/Mininet--WiFi-emulator-orange?style=flat-square" alt="Mininet-WiFi">
  <img src="https://img.shields.io/badge/Open_vSwitch-VLAN-0B5394?style=flat-square" alt="Open vSwitch">
  <img src="https://img.shields.io/badge/Ryu-OpenFlow_1.3-CC0000?style=flat-square" alt="Ryu">
  <img src="https://img.shields.io/badge/hostapd-AP-555555?style=flat-square" alt="hostapd">
  <img src="https://img.shields.io/badge/wpa__supplicant-client-555555?style=flat-square" alt="wpa_supplicant">
  <br>
  <img src="https://img.shields.io/badge/FreeRADIUS-802.1X-2E4C6D?style=flat-square" alt="FreeRADIUS">
  <img src="https://img.shields.io/badge/dnsmasq-DHCP-6A5ACD?style=flat-square" alt="dnsmasq">
  <img src="https://img.shields.io/badge/iptables-NAT_%2F_firewall-8B0000?style=flat-square" alt="iptables">
  <img src="https://img.shields.io/badge/NumPy-013243?style=flat-square&logo=numpy&logoColor=white" alt="NumPy">
  <img src="https://img.shields.io/badge/scikit--learn-F7931E?style=flat-square&logo=scikitlearn&logoColor=white" alt="scikit-learn">
</p>

Projet du cours *Réseaux Locaux des Entreprises*. Nous avons monté le réseau Wi-Fi d'un bureau de startup dans Mininet-WiFi : plusieurs SSID, des VLAN, du DHCP, une authentification 802.1X par RADIUS, un pare-feu, du NAT et l'itinérance 802.11r. Par-dessus, une IA mesure le réseau et décide où placer les points d'accès et à quel AP chaque station doit se connecter pendant sa routine.

Le rapport complet est dans [Rapport de projet 5 - Wifi Intelligent.pdf](Rapport%20de%20projet%205%20-%20Wifi%20Intelligent.pdf), la présentation dans [Presentation de projet 5 - Wifi Intelligent.pptx](Presentation%20de%20projet%205%20-%20Wifi%20Intelligent.pptx).

## Sommaire

1. [Architecture du réseau](#1-architecture-du-réseau)
2. [Les services dans Mininet-WiFi](#2-les-services-dans-mininet-wifi)
3. [Tout regrouper dans un fichier JSON](#3-tout-regrouper-dans-un-fichier-json)
4. [Wi-Fi intelligent et IA](#4-wi-fi-intelligent-et-ia)
5. [Installation et lancement](#5-installation-et-lancement)
6. [Vérification](#6-vérification)
7. [Organisation du dépôt](#7-organisation-du-dépôt)

## 1. Architecture du réseau

Topologie de référence : `src/top/resources/connectivity-office-dmz.json`.

```text
 stations ))) ap1 … ap7 ──trunk 10,20,40,50── s1 ──trunk── r1 (routeur, DHCP, pare-feu, NAT) ── hwan (Internet)
                                              │
                                              ├── access 30 ── h1, h_radius (FreeRADIUS)
                                              └── access 60 ── web1 (DMZ)
```

| VLAN | Nom | Sous-réseau | SSID | Sécurité |
|---|---|---|---|---|
| 10 | staff | 192.168.10.0/24 | Corp-Staff | WPA2-Entreprise (RADIUS) |
| 20 | guest | 192.168.20.0/24 | Corp-Guest | WPA2-PSK |
| 30 | servers | 192.168.30.0/24 | – | filaire |
| 40 | admin | 192.168.40.0/24 | Corp-Admin | WPA2-Entreprise (RADIUS) |
| 50 | management | 192.168.50.0/24 | – | filaire |
| 60 | dmz | 192.168.60.0/24 | – | filaire |

Les 7 AP diffusent les trois SSID sur des canaux qui ne se chevauchent pas (1, 6, 11 en 2,4 GHz ; 36, 44 en 5 GHz). Le routeur `r1` sert le DHCP des VLAN 10, 20 et 40, filtre le trafic entre VLAN et fait du PAT vers `hwan`. `web1`, dans la DMZ, est joignable de l'extérieur sur les ports 80 et 443.

## 2. Les services dans Mininet-WiFi

Chaque service utilise les outils Linux standard, lancés dans l'espace de noms de l'appareil concerné.

### Points d'accès : hostapd

Un `hostapd` par AP. Le premier SSID est le BSS principal de la radio, les suivants sont ajoutés avec `bss=`. Les lignes de sécurité dépendent du mode :

```ini
# WPA2-PSK (Corp-Guest)
wpa=2
rsn_pairwise=CCMP
wpa_key_mgmt=WPA-PSK
wpa_passphrase=...

# WPA3-SAE
wpa_key_mgmt=SAE
sae_password=...
ieee80211w=2

# WPA2-Entreprise via RADIUS (Corp-Staff, Corp-Admin)
ieee8021x=1
wpa_key_mgmt=WPA-EAP
auth_server_addr=10.254.254.2
auth_server_port=1812
auth_server_shared_secret=...
```

```sh
hostapd -B ap1.apconf
```

### Stations : wpa_supplicant et udhcpc

Chaque station reçoit un bloc `network` par SSID qu'elle peut rejoindre :

```ini
network={
    ssid="Corp-Staff"
    scan_ssid=1
    key_mgmt=WPA-EAP
    eap=PEAP
    identity="sta1@example.test"
    password="..."
    phase2="auth=MSCHAPV2"
}
```

Puis l'adresse est demandée au DHCP :

```sh
busybox udhcpc -f -i sta1-wlan0 -s udhcpc.script
```

### VLAN : Open vSwitch

Les AP et `s1` sont des ponts Open vSwitch. Chaque port est en *access* ou en *trunk* :

```sh
ovs-vsctl set Port s1-eth2 vlan_mode=trunk trunks=10,20,40,50   # vers un AP
ovs-vsctl set Port s1-eth5 vlan_mode=access tag=30               # vers h_radius
```

### Routage inter-VLAN

`r1` a une sous-interface par VLAN sur son port trunk :

```sh
sysctl -w net.ipv4.ip_forward=1
ip link add link r1-eth0 name r1-eth0.10 type vlan id 10
ip addr replace 192.168.10.1/24 dev r1-eth0.10
ip link set r1-eth0.10 up
```

### DHCP : dnsmasq

Un serveur par VLAN, attaché à la sous-interface du routeur :

```sh
dnsmasq --conf-file=/dev/null --keep-in-foreground --port=0 \
  --bind-interfaces --interface=r1-eth0.10 --dhcp-authoritative \
  --dhcp-range=192.168.10.100,192.168.10.199,255.255.255.0,3600s \
  --dhcp-option=option:router,192.168.10.1 \
  --dhcp-option=option:dns-server,192.168.10.1
```

`udhcpd`, Kea et ISC dhcpd sont aussi pris en charge.

### Authentification 802.1X : FreeRADIUS

FreeRADIUS tourne sur `h_radius`. Les AP le joignent par une paire veth (`10.254.254.1` côté AP, `10.254.254.2` côté RADIUS, port 1812). Chaque connexion passe par un script appelé via `rlm_exec`, qui lit les comptes et les règles de `src/top/resources/auth/connectivity-office-auth.json` :

| Règle | Condition | SSID | VLAN |
|---|---|---|---|
| staff | `wifi_role == staff` | Corp-Staff | staff |
| admin | `wifi_role == admin` | Corp-Admin | admin |
| *(aucune)* | | | refusé |

La première règle qui correspond décide ; sans règle, la connexion est refusée. Sans RADIUS, `hostapd` peut aussi faire serveur EAP lui-même (`eap_server=1`, PEAP / TTLS).

### Pare-feu : iptables

Une chaîne `WIM-FW` sur `r1`, avec `DROP` par défaut :

```sh
iptables -A WIM-FW -i lo -j ACCEPT
iptables -A WIM-FW -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A WIM-FW -m conntrack --ctstate INVALID -j DROP
iptables -A WIM-FW -d 192.168.10.1/32 -p icmp -m comment --comment "ping your gateway" -j ACCEPT
iptables -A WIM-FW -j DROP
```

### NAT / PAT

```sh
iptables -t nat -A POSTROUTING -s 192.168.10.0/24 -o r1-wan -j MASQUERADE
iptables -t nat -A PREROUTING -i r1-wan -p tcp --dport 80  -j DNAT --to-destination 192.168.60.10
iptables -t nat -A PREROUTING -i r1-wan -p tcp --dport 443 -j DNAT --to-destination 192.168.60.10
```

### Itinérance rapide : 802.11r

Les AP partagent un domaine de mobilité et échangent les clés FT sur un pont dédié :

```ini
wpa_key_mgmt=FT-PSK WPA-PSK
mobility_domain=<md>
r0kh=ff:ff:ff:ff:ff:ff * <clé>
r1kh=00:00:00:00:00:00 00:00:00:00:00:00 <clé>
ft_over_ds=0
```

### Contrôleur SDN : Ryu

`src/wifi/sdn_controller.py` est un switch à apprentissage OpenFlow 1.3. Quand une station change d'AP, son adresse MAC apparaît sur un autre port : les anciens flux sont supprimés aussitôt, et les flux inactifs expirent.

```sh
ryu-manager src/wifi/sdn_controller.py
```

## 3. Tout regrouper dans un fichier JSON

Écrire ces commandes à la main pour 7 AP, 10 stations et 6 VLAN serait long et source d'erreurs. Avec notre éditeur, on dessine la topologie une fois et tout est enregistré dans un seul fichier JSON. Le simulateur lit ce fichier et génère les commandes de la section 2.

```json
{
  "format": "mininet-wifi-topology",
  "network": { "mininet_wifi": { "ipBase": "192.168.30.0/24" },
               "propagation": { "model": "logDistance", "exp": 4 } },
  "accessPoints": [
    { "name": "ap1",
      "params": { "mode": "a", "channel": "36", "range": 15, "position": "20.91,22.53,0" },
      "x": { "ssids": [
        { "ssid": "Corp-Staff", "security": "wpa2-enterprise", "vlan": "staff", "auth": "office-radius" },
        { "ssid": "Corp-Guest", "security": "wpa2-psk", "vlan": "guest", "passphrase": "..." } ] } }
  ],
  "stations": [
    { "name": "sta1", "params": { "position": "19.43,19.78,0" },
      "x": { "credentials": { "ssid": "Corp-Staff", "identity": "sta1@example.test", "password": "..." } } }
  ],
  "links": [
    { "type": "wired", "node1": "ap1", "node2": "s1",
      "params": { "x": { "vlan": { "mode": "trunk", "trunks": [10, 20, 40, 50] } } } }
  ],
  "vlans": [
    { "id": 10, "name": "staff", "subnet": "192.168.10.0/24", "gateway": "192.168.10.1",
      "router": "r1", "ssids": ["Corp-Staff"], "dhcp": "dhcp-staff" }
  ],
  "dhcp": [
    { "name": "dhcp-staff", "software": "dnsmasq", "node": "r1", "vlan": "staff",
      "range": ["192.168.10.100", "192.168.10.199"], "lease_s": 3600 }
  ],
  "auth": [ { "name": "office-radius", "kind": "freeradius", "node": "h_radius" } ],
  "firewalls": [ { "node": "r1", "default": "drop", "rules": [ "..." ] } ],
  "nat": [ { "router": "r1", "mode": "pat", "outside": "r1-wan",
             "forwards": [ { "proto": "tcp", "port": "80", "to": "web1" } ] } ],
  "roaming": { "ft": true },
  "routines": [ { "station": "sta1", "speed_mps": 1.2, "start_at": "08:00", "waypoints": [ "..." ] } ]
}
```

| Clé | Ce qu'elle produit |
|---|---|
| `accessPoints[].x.ssids` | configuration `hostapd` |
| `stations[].x.credentials` | blocs `wpa_supplicant` |
| `links[].params.x.vlan` | `ovs-vsctl set Port ...` |
| `vlans` | sous-interfaces et routage sur `r1` |
| `dhcp` | serveurs `dnsmasq` |
| `auth` | FreeRADIUS sur `h_radius` |
| `firewalls`, `nat` | règles `iptables` |
| `roaming.ft` | lignes 802.11r dans `hostapd` |
| `routines` | trajets des stations pour les mesures |

## 4. Wi-Fi intelligent et IA

Ce que les mesures ont montré : l'émulation plafonne le débit vers 20 Mbit/s quel que soit le signal, donc ce qui gêne une station n'est pas le débit mais la perte de paquets. Elle reste autour de 3 % jusqu'à -75 dBm, puis monte à environ 25 % en dessous. Toute l'IA est construite autour de ce seuil.

| Fichier | Rôle |
|---|---|
| `src/ai/loss_model.py` | ajuste une courbe logistique P(perte \| signal) et le coût d'un changement d'AP, à partir des trajets mesurés |
| `src/ai/coverage.py` | ajuste un modèle de propagation (log-distance + murs) sur une marche de calibration, cartographie les zones de perte et propose des emplacements d'AP |
| `src/ai/forest.py` | forêt aléatoire en Python pur (classification et régression), enregistrée en JSON |
| `src/ai/planner.py` | jeu de données de signal, cartes de chaleur, placement des AP, plan de canaux et de bandes |
| `src/ai/main.py` | entraîne le classifieur « mauvais service » sur les CSV de mesures (scikit-learn) |
| `src/wifi/intelligent_wifi.py` | le pilote automatique : se connecte à une simulation en cours et fait changer d'AP les stations |

Pour chaque station, le pilote choisit l'AP qui donnera la plus faible perte, maintenant et quelques secondes plus loin sur sa routine. Il change d'AP avant que le signal ne passe sous le seuil, avec une hystérésis pour éviter les allers-retours. Il équilibre aussi la charge, reconnecte les stations perdues et corrige les canaux qui se chevauchent.

```sh
python3 src/ai/planner.py report src/top/resources/connectivity-office-dmz.json
python3 src/ai/loss_model.py show
python3 src/wifi/intelligent_wifi.py <id> <clé>
```

## 5. Installation et lancement

Ubuntu (LTS de préférence) ou Arch Linux, Python 3.10, 3.12, 3.13 ou 3.14 (le simulateur est compilé pour ces versions), `sudo` et le module noyau `mac80211_hwsim`.

```sh
git clone https://github.com/flimple/wifi-intelligent-mininet
cd wifi-intelligent-mininet
./install_deps.sh            # Mininet-WiFi, Open vSwitch, hostapd, FreeRADIUS, dnsmasq...
sudo src/top/mininet-launcher
```

`install_deps.sh` détecte la distribution (`apt` ou `pacman`) et peut être relancé sans risque.

## 6. Vérification

Au démarrage, chaque simulation se teste et écrit le résultat dans `src/top/data/logs/simulation.log` : interfaces, adresses, câbles, associations Wi-Fi, pings entre chaque paire, contrôleurs et tables de flux, avec des lignes `[PASS]` / `[FAIL]`.

À l'invite `mininet-wifi>` :

```sh
sta1 iw dev sta1-wlan0 link      # AP, SSID et signal
sta1 ip -br -4 addr              # adresse reçue par DHCP
sta1 ping -c 3 192.168.10.1      # passerelle
ap1 iw dev                       # une interface par SSID
```

## 7. Organisation du dépôt

| Chemin | Contenu |
|---|---|
| `src/ai/` | modèles de perte et de couverture, forêt aléatoire, planificateur |
| `src/wifi/` | pilote Wi-Fi intelligent et contrôleur Ryu |
| `src/top/resources/` | topologies JSON de référence et comptes RADIUS de démonstration |
| `src/top/` | lanceur et simulateur (bibliothèques tierces) |
| `install_deps.sh` | installation des dépendances sur Ubuntu et Arch |
