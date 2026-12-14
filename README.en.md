# Projet Wi-Fi intelligent

[Français](README.md) | English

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

Project for the *Réseaux Locaux des Entreprises* course. We built the Wi-Fi network of a startup office in Mininet-WiFi: several SSIDs, VLANs, DHCP, 802.1X authentication through RADIUS, a firewall, NAT and 802.11r roaming. On top of it, an AI measures the network and decides where the access points should go and which AP each station should use during its routine.

The full report (French) is [Rapport de projet 5 - Wifi Intelligent.pdf](Rapport%20de%20projet%205%20-%20Wifi%20Intelligent.pdf), the slides are [Presentation de projet 5 - Wifi Intelligent.pptx](Presentation%20de%20projet%205%20-%20Wifi%20Intelligent.pptx).

## Contents

1. [Network architecture](#1-network-architecture)
2. [The services in Mininet-WiFi](#2-the-services-in-mininet-wifi)
3. [Grouping everything in one JSON file](#3-grouping-everything-in-one-json-file)
4. [Intelligent Wi-Fi and AI](#4-intelligent-wi-fi-and-ai)
5. [Install and run](#5-install-and-run)
6. [Checking it works](#6-checking-it-works)
7. [Repository layout](#7-repository-layout)

## 1. Network architecture

Reference topology: `src/top/resources/connectivity-office-dmz.json`.

```text
 stations ))) ap1 … ap7 ──trunk 10,20,40,50── s1 ──trunk── r1 (router, DHCP, firewall, NAT) ── hwan (Internet)
                                              │
                                              ├── access 30 ── h1, h_radius (FreeRADIUS)
                                              └── access 60 ── web1 (DMZ)
```

| VLAN | Name | Subnet | SSID | Security |
|---|---|---|---|---|
| 10 | staff | 192.168.10.0/24 | Corp-Staff | WPA2-Enterprise (RADIUS) |
| 20 | guest | 192.168.20.0/24 | Corp-Guest | WPA2-PSK |
| 30 | servers | 192.168.30.0/24 | – | wired |
| 40 | admin | 192.168.40.0/24 | Corp-Admin | WPA2-Enterprise (RADIUS) |
| 50 | management | 192.168.50.0/24 | – | wired |
| 60 | dmz | 192.168.60.0/24 | – | wired |

The 7 APs broadcast all three SSIDs on non-overlapping channels (1, 6, 11 on 2.4 GHz; 36, 44 on 5 GHz). Router `r1` serves DHCP for VLANs 10, 20 and 40, filters traffic between VLANs and does PAT towards `hwan`. `web1` in the DMZ is reachable from outside on ports 80 and 443.

## 2. The services in Mininet-WiFi

Each service uses the standard Linux tools, run inside the namespace of the device concerned.

### Access points: hostapd

One `hostapd` per AP. The first SSID is the radio's main BSS, the others are added with `bss=`. The security lines depend on the mode:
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

### Stations: wpa_supplicant and udhcpc

Each station gets one `network` block per SSID it can join:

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

Then it asks DHCP for an address:

```sh
busybox udhcpc -f -i sta1-wlan0 -s udhcpc.script
```

### VLANs: Open vSwitch

The APs and `s1` are Open vSwitch bridges. Each port is set to *access* or *trunk*:

```sh
ovs-vsctl set Port s1-eth2 vlan_mode=trunk trunks=10,20,40,50   # to an AP
ovs-vsctl set Port s1-eth5 vlan_mode=access tag=30               # to h_radius
```

### Inter-VLAN routing

`r1` gets one subinterface per VLAN on its trunk port:

```sh
sysctl -w net.ipv4.ip_forward=1
ip link add link r1-eth0 name r1-eth0.10 type vlan id 10
ip addr replace 192.168.10.1/24 dev r1-eth0.10
ip link set r1-eth0.10 up
```

### DHCP: dnsmasq

One server per VLAN, bound to the router's subinterface:

```sh
dnsmasq --conf-file=/dev/null --keep-in-foreground --port=0 \
  --bind-interfaces --interface=r1-eth0.10 --dhcp-authoritative \
  --dhcp-range=192.168.10.100,192.168.10.199,255.255.255.0,3600s \
  --dhcp-option=option:router,192.168.10.1 \
  --dhcp-option=option:dns-server,192.168.10.1
```

`udhcpd`, Kea and ISC dhcpd are supported too.

### 802.1X authentication: FreeRADIUS

FreeRADIUS runs on `h_radius`. The APs reach it through a veth pair (`10.254.254.1` on the AP side, `10.254.254.2` on the RADIUS side, port 1812). Every login goes through a script called by `rlm_exec`, which reads the accounts and rules in `src/top/resources/auth/connectivity-office-auth.json`:

| Rule | Condition | SSID | VLAN |
|---|---|---|---|
| staff | `wifi_role == staff` | Corp-Staff | staff |
| admin | `wifi_role == admin` | Corp-Admin | admin |
| *(none)* | | | refused |

The first matching rule decides; with no match the login is refused. Without RADIUS, `hostapd` can act as the EAP server itself (`eap_server=1`, PEAP / TTLS).

### Firewall: iptables

A `WIM-FW` chain on `r1`, `DROP` by default:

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

### Fast roaming: 802.11r

The APs share a mobility domain and exchange FT keys over a dedicated bridge:

```ini
wpa_key_mgmt=FT-PSK WPA-PSK
mobility_domain=<md>
r0kh=ff:ff:ff:ff:ff:ff * <key>
r1kh=00:00:00:00:00:00 00:00:00:00:00:00 <key>
ft_over_ds=0
```

### SDN controller: Ryu

`src/wifi/sdn_controller.py` is an OpenFlow 1.3 learning switch. When a station moves to another AP its MAC address shows up on a different port: the old flows are deleted at once, and idle flows expire.

```sh
ryu-manager src/wifi/sdn_controller.py
```

## 3. Grouping everything in one JSON file

Writing these commands by hand for 7 APs, 10 stations and 6 VLANs would be slow and error-prone. With our editor we draw the topology once and everything is saved in a single JSON file. The simulator reads that file and generates the commands from section 2.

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

| Key | What it produces |
|---|---|
| `accessPoints[].x.ssids` | `hostapd` configuration |
| `stations[].x.credentials` | `wpa_supplicant` blocks |
| `links[].params.x.vlan` | `ovs-vsctl set Port ...` |
| `vlans` | subinterfaces and routing on `r1` |
| `dhcp` | `dnsmasq` servers |
| `auth` | FreeRADIUS on `h_radius` |
| `firewalls`, `nat` | `iptables` rules |
| `roaming.ft` | 802.11r lines in `hostapd` |
| `routines` | station paths for the measurements |

## 4. Intelligent Wi-Fi and AI

What the measurements showed: the emulation caps throughput near 20 Mbit/s whatever the signal, so what hurts a station is packet loss, not throughput. Loss stays around 3 % down to -75 dBm, then jumps to about 25 % below it. The whole AI is built around that threshold.

| File | Role |
|---|---|
| `src/ai/loss_model.py` | fits a logistic curve P(loss \| signal) and the cost of an AP change, from measured walks |
| `src/ai/coverage.py` | fits a propagation model (log-distance + walls) on a calibration walk, maps loss zones and proposes AP positions |
| `src/ai/forest.py` | pure-Python random forest (classification and regression), saved as JSON |
| `src/ai/planner.py` | signal dataset, heatmaps, AP placement, channel and band plan |
| `src/ai/main.py` | trains the poor-service classifier on the measurement CSVs (scikit-learn) |
| `src/wifi/intelligent_wifi.py` | the auto-pilot: connects to a running simulation and moves stations between APs |

For each station the auto-pilot picks the AP with the lowest expected loss, now and a few seconds ahead on its routine. It hands over before the signal drops below the threshold, with hysteresis to avoid ping-ponging. It also balances load, reconnects lost stations and fixes overlapping channels.

```sh
python3 src/ai/planner.py report src/top/resources/connectivity-office-dmz.json
python3 src/ai/loss_model.py show
python3 src/wifi/intelligent_wifi.py <id> <key>
```

## 5. Install and run

Ubuntu (LTS preferred) or Arch Linux, Python 3.10, 3.12, 3.13 or 3.14 (the simulator is compiled for these versions), `sudo` and the `mac80211_hwsim` kernel module.

```sh
git clone https://github.com/flimple/wifi-intelligent-mininet
cd wifi-intelligent-mininet
./install_deps.sh            # Mininet-WiFi, Open vSwitch, hostapd, FreeRADIUS, dnsmasq...
sudo src/top/mininet-launcher
```

`install_deps.sh` detects the distribution (`apt` or `pacman`) and is safe to run again.

## 6. Checking it works

On start, every simulation tests itself and writes the result to `src/top/data/logs/simulation.log`: interfaces, addresses, cables, Wi-Fi associations, pings between every pair, controllers and flow tables, as `[PASS]` / `[FAIL]` lines.

At the `mininet-wifi>` prompt:

```sh
sta1 iw dev sta1-wlan0 link      # AP, SSID and signal
sta1 ip -br -4 addr              # address from DHCP
sta1 ping -c 3 192.168.10.1      # gateway
ap1 iw dev                       # one interface per SSID
```

## 7. Repository layout

| Path | Contents |
|---|---|
| `src/ai/` | loss and coverage models, random forest, planner |
| `src/wifi/` | intelligent Wi-Fi auto-pilot and Ryu controller |
| `src/top/resources/` | reference JSON topologies and demo RADIUS accounts |
| `src/top/` | launcher and simulator (third-party libraries) |
| `install_deps.sh` | dependency install for Ubuntu and Arch |
