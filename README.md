# Projet wifi intelligent

An intelligent Wi-Fi project in a startup model environment that uses multiple protocols and measurement emulation to calculate and determine the optimized locations for each device during their routine.

It is built on [Mininet-WiFi](https://github.com/intrig-unicamp/mininet-wifi): you **draw** a Wi-Fi network in an editor, **run** it as a real emulated network (real Linux network stacks, real `hostapd`, `wpa_supplicant`, DHCP and RADIUS), **watch** it live in a 3D viewer, and **measure** it.

This README walks through the whole workflow, from installing to building an enterprise Wi-Fi with RADIUS. For writing scripts against a running simulation, see [Step 7](#11-step-7-measure-automate-analyse).

---

## Contents

1. [Features](#1-features)
2. [Requirements](#2-requirements)
3. [Installation](#3-installation)
4. [The workflow at a glance](#4-the-workflow-at-a-glance)
5. [Step 1: the launcher](#5-step-1-the-launcher)
6. [Step 2: design a network in the editor](#6-step-2-design-a-network-in-the-editor)
7. [Step 3: Wi-Fi, security, VLANs and DHCP](#7-step-3-wi-fi-security-vlans-and-dhcp)
8. [Step 4: check before you run](#8-step-4-check-before-you-run)
9. [Step 5: simulate](#9-step-5-simulate)
10. [Step 6: the live viewer](#10-step-6-the-live-viewer)
11. [Step 7: measure, automate, analyse](#11-step-7-measure-automate-analyse)
12. [Recipes](#12-recipes)
13. [Rules the editor enforces](#13-rules-the-editor-enforces)
14. [Troubleshooting](#14-troubleshooting)
15. [Where files live](#15-where-files-live)
16. [Checking that it works](#16-checking-that-it-works)

---

## 1. Features

* **One app**: a launcher, a topology editor and a live 3D simulator viewer, with one look (light / dark), a VS Code style title bar and an optional GPU (OpenGL) view.
* **Any Wi-Fi network**: access points with several SSIDs; open, WPA2, WPA3, WPA2/WPA3 mixed and Enterprise security (the AP's own EAP server, or FreeRADIUS); named VLANs and subnets; DHCP servers; firewalls; per-station credentials; routines; day/night; walls on any floor over a floor plan.
* **Realistic stations**: stations join by their credentials, auto-connect to what is in range, never connect beyond an AP's range, lose the signal when moved away and search again.
* **Templates**: office, office with VLANs and enterprise Wi-Fi, two floors.
* **Guidance**: a next-step strip with a **Do it** button, a command palette that understands plain requests ("add 3 stations", "connect sta1 to ap2"), and **Check network**, which lists everything that will not work before you run it.
* **In-simulation tools**: measure every station (CSV), wall cost, roaming benchmark, live configuration, a CLI terminal.
* **Your own scripts** as add-ons (intelligent Wi-Fi, AI agents) through the simulator API.
* **AI**: random-forest signal model, heatmaps, AP layout optimiser, channel / band policy, poor-service classifier (`src/ai/`).

## 2. Requirements

| | |
|---|---|
| Operating system | **Ubuntu** (preferably LTS) or **Arch Linux** and its derivatives (CachyOS, Manjaro, EndeavourOS) |
| Kernel | the `mac80211_hwsim` module (simulated radios). Ubuntu: in `linux-modules-extra`; Arch: in the stock kernel |
| Python | 3.8 or newer, with Tkinter |
| Rights | `sudo`: a simulation creates network namespaces, interfaces and radios |

## 3. Installation

```sh
git clone https://github.com/flimple/wifi-intelligent-mininet
cd wifi-intelligent-mininet
./install_deps.sh
```

`install_deps.sh` detects the system and can be run again safely (finished steps are skipped).

* **Ubuntu**: packages with `apt`, then Mininet-WiFi with its own installer.
* **Arch**: packages with `pacman`, then Mininet, Mininet-WiFi, `wmediumd` and `hwsim_mgmt` built from source in `src/top/libs/` (ignored by Git), Open vSwitch enabled, and `ovs-testcontroller` linked as `controller`.

Pin a Mininet-WiFi version with `MININET_WIFI_REF=<commit or tag> ./install_deps.sh`.

The simulator adapts to the differences between the two systems by itself (FreeRADIUS in `/etc/freeradius/3.0` or `/etc/raddb`, run as `freeradius` or `radiusd`; its own DHCP client script; Open vSwitch service names). After installing, open the launcher and press **F1** (System check): it lists anything still missing with the exact command for your system.

## 4. The workflow at a glance

```text
 launcher ──► editor ──────────────► Check network ──► Simulate ──► viewer ──► measure / add-ons / AI
   │          draw devices,            (fix what it         │          drag devices,     CSV, heatmaps,
   │          SSIDs, VLANs, DHCP,       flags)              │          watch links,      layout optimiser
   │          accounts, credentials                         │          CLI terminal
   └── F1 System check                           log: src/top/data/logs/simulation.log
```

1. **Launcher**: check the system, pick a topology, open the editor or simulate.
2. **Editor**: draw the network and set its Wi-Fi, security, VLANs and DHCP. Save.
3. **Check network**: fix every problem it lists.
4. **Simulate**: the network is built, configured and checked.
5. **Viewer**: watch and change the running network.
6. **Measure, automate, analyse**: CSV measurements, add-on scripts, AI tools.

## 5. Step 1: the launcher

```sh
sudo src/top/mininet-launcher
```

> The launcher (`src/top/mininet-launcher`), the editor (`src/top/libs/miniedit`) and the simulator (`src/top/libs/custom_gui.cpython-3XX-x86_64-linux-gnu.so`, one per Python version: 3.10, 3.12, 3.13, 3.14) are compiled builds. `main.py` runs the simulation under the system Python, which loads the simulator build that matches its version.

The launcher window has:

| | |
|---|---|
| **Simulate** (`S`) | runs the chosen topology |
| **Open editor** (`E`) | opens the topology editor |
| **Topology > Change...** | picks the file to simulate (default `src/top/data/topology.json`) |
| **Options** | dark mode, hide the simulation terminal, stop NetworkManager during simulations, clean up before each simulation, simulation output, stop the simulation, System check (`F1`), clean up now |

Run it with `sudo`: the simulation needs root. To start it from the desktop without a terminal, create a `.desktop` file whose `Exec` runs it through `pkexec` (the system's graphical password prompt).

## 6. Step 2: design a network in the editor

Start blank, from a **template**, or open a file. The strip under the ribbon always says the next step; **Do it** does it for you. **Ctrl+K** opens the command palette, which also takes plain requests.

### Devices

| Device | Role |
|---|---|
| Access point (AP) | broadcasts one or more SSIDs; also a switch port for its stations |
| Station | a Wi-Fi client (laptop, phone) |
| Car | a moving station |
| Host | a wired machine: server, router, DHCP or RADIUS host |
| Switch | connects APs and hosts with cables |
| Controller | optional OpenFlow controller. Without one, set APs and switches to fail mode `standalone` (they then work as normal learning switches) |

**Device names**: a letter, then letters, digits or `_`, **9 characters at most**. Linux limits interface names to 15 characters and Mininet adds up to 6 (`Boss_phone-wlan0` would be 16 and is never created).

### Links

* **Cable** (wired): AP ↔ switch, switch ↔ host, switch ↔ switch. When you draw a cable, the editor asks for the port's VLAN (see [VLANs on cables](#vlans-on-cables)).
* **Wi-Fi link** (station → AP): optional. It tells a station which AP to try first. Stations can also join by their credentials with no link at all (see [How a station chooses](#how-a-station-chooses-what-to-join)).
* **Ad-hoc / mesh** links between stations.

### Ranges and positions

Every AP and station has a position (metres) and a **range**, drawn as a circle. A station is only ever connected to an AP when it is **inside that AP's range**. Walls weaken the signal; their material and thickness are set per wall.

Save with **Ctrl+S**: files go to `src/top/data/` (local, never in Git).

## 7. Step 3: Wi-Fi, security, VLANs and DHCP

Two places hold the settings:

* **Right-click a device > Device settings**: an AP's **SSIDs**; a station's **Credentials**; any device's preplanned **Commands**.
* **Network > Network settings**: tabs for **VLANs**, **DHCP**, **Firewalls**, **Auth services**, **Accounts** (users and rules), routines and day/night.

### SSIDs (on an AP)

| Field | Meaning |
|---|---|
| SSID | the network name, 1-32 characters |
| BSSID | the AP radio's MAC address (e.g. `02:00:00:00:02:00`); blank = automatic |
| VLAN | the VLAN this SSID's traffic goes to (optional) |
| Security | `open`, `wpa2-psk`, `wpa3-sae`, `wpa2-wpa3`, `wpa2-enterprise`, `wpa3-enterprise` |
| Passphrase | personal security only, **8-63 characters** |
| Auth service | enterprise only: a service from Network settings > Auth services |
| EAP method | enterprise only: `peap` (default), `ttls`, `tls` |
| Hidden | the name is not broadcast |

The first SSID of an AP is also its main SSID. One AP can serve several SSIDs on different VLANs.

### Station credentials

| Field | Meaning |
|---|---|
| Identity | enterprise SSIDs only (e.g. `alice@corp.test`) |
| Password | personal SSIDs: the passphrase (8-63 characters); enterprise: the account's password |
| Preferred SSID | set: the station only ever uses this SSID |
| Auto-connect to what is in range | on by default (see below) |

Passwords and passphrases are saved **in plain text** in the topology file: use demo values. A RADIUS secret is never saved (only the name of the environment variable that holds it).

#### How a station chooses what to join

| Setting | What the station does |
|---|---|
| **Preferred SSID** set | only that SSID (the linked AP's copy first) |
| No preferred SSID, auto-connect **on** | the linked AP's SSID first, then **any SSID it can join**: one whose passphrase equals its password, an enterprise SSID when it has an identity, any open SSID. Fitting credentials come before open SSIDs, the nearest AP first |
| No preferred SSID, auto-connect **off** | only the linked AP's SSID; nothing without a link |

While running, a station connects only when it is not connected, picks the strongest AP **in range**, and when moved out of range disconnects and searches again. A station with no credentials auto-joins open SSIDs in range.

### VLANs (Network settings > VLANs)

| Field | Meaning |
|---|---|
| VLAN id | 1-4094 |
| Name | referenced by SSIDs, DHCP and rules |
| Subnet / Gateway | e.g. `192.168.10.0/24` / `192.168.10.1` (gateway inside the subnet) |
| Router | the host that routes this VLAN |
| DHCP server | the DHCP server that serves it (blank = static addresses) |
| SSIDs | SSIDs mapped to this VLAN |
| Isolate clients | clients of the VLAN cannot reach each other |

#### VLANs on cables

An SSID with a VLAN **tags** its Wi-Fi traffic. Tagged traffic reaches an ordinary host only through an **access** port that removes the tag:

* **Cable into a host** (DHCP server, router, RADIUS host) that serves the VLAN: **access**, that VLAN. Without it the host silently drops the tagged traffic and stations never get an address.
* **Cable between switches / APs**: **trunk** with the VLANs it carries (or leave it unset: an unset Open vSwitch port carries every VLAN).
* A host that serves **several** VLANs (a router): **trunk**; the simulator gives it one interface per VLAN.

The VLAN dialog appears when a cable is drawn: to change a cable's VLAN, delete it and draw it again.

### DHCP (Network settings > DHCP)

| Field | Meaning |
|---|---|
| Name / Runs on | the server's name and the host that runs it |
| Software | `dnsmasq` (default), BusyBox `udhcpd`, Kea, ISC dhcpd |
| VLAN | the VLAN it serves (or set the VLAN's **DHCP server** field: either direction works) |
| Range | first and last address, inside the subnet (e.g. `192.168.1.10, 192.168.1.99`) |
| Lease, gateway, DNS, static leases | as named |

A station gets its address from DHCP when it joins an SSID whose VLAN has a DHCP server **and its IP field is empty**. Such stations start with no address (no automatic `10.0.0.x`). A station with a fixed IP never asks DHCP.

### Enterprise security: auth services, accounts and rules

* **Auth services**: `internal` (the AP checks logins itself: simplest) or `freeradius` (a FreeRADIUS server on a host you name, linked to the APs automatically).
* **Accounts**: one row per user: identity (e.g. an e-mail), password, optional **attributes** (`rank = 3`, `dept = sales`).
* **Rules**: decide who may join which SSID. The **first matching rule** decides; **with no matching rule, the login is refused**. A rule has conditions (`All of`, `Any of`: `attribute op value`, with `==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not_in`, `contains`, `matches`), the SSIDs it applies to, an optional VLAN to put matching users on, and Allow.

Accounts and rules live in `src/top/data/auth/auth.json` (local, not in Git).

## 8. Step 4: check before you run

**Network > Check network** lists everything that will not work, with a **show** link to the device:

* devices out of every AP's range, Wi-Fi links beyond range, cables missing between switches, loops, overlapping channels, duplicate or invalid IPs, hosts with no cable;
* every Network settings problem: missing hosts, servers, VLANs or auth services, addresses outside their subnet;
* station problems: a password that differs from the SSID's passphrase, a preferred SSID that no AP has, credentials that fit no SSID, enterprise without an identity, a static IP on a DHCP VLAN;
* VLAN problems: a host that serves a Wi-Fi VLAN through an untagged cable, a VLAN listing an SSID no AP has;
* names Mininet cannot use.

Forms also refuse values that cannot work (a 6-character WPA3 passphrase, a gateway outside the subnet...) with a message saying why. See [Rules the editor enforces](#13-rules-the-editor-enforces).

## 9. Step 5: simulate

In the launcher: **Topology > Change...**, then **Simulate**. What happens, in order:

1. **Clean-up**: what earlier simulations left behind (an access point program holding a radio, station clients, DHCP and RADIUS servers, interfaces, work folders) is removed. Nothing is touched while another simulation is running, and never your system's own Wi-Fi.
2. **Build**: devices, radios, cables and the wireless medium (`wmediumd`).
3. **Configure** (`*** config:` lines): VLANs and ports, routers, SSIDs and security (`hostapd`), RADIUS, DHCP servers, firewalls, stations (`wpa_supplicant`, DHCP clients), preplanned commands. A failing step is reported as `PROBLEM:` and the rest goes on.
4. **Wait**: up to 20 s until Wi-Fi stations are connected and DHCP stations have an address (`*** waited N s for Wi-Fi association and DHCP`).
5. **Startup checks**: `[PASS]`, `[FAIL]`, `[SKIP]`, `[UNKNOWN]` lines for interfaces, addresses, cables, associations, connected groups, pings between every pair, controllers and flow tables.
6. **Viewer and CLI**: the 3D viewer opens; the terminal shows `mininet-wifi>`.

Everything is written to `src/top/data/logs/simulation.log`. **Close the viewer window** (or type `exit`) to stop the simulation.

### Useful commands at `mininet-wifi>`

| Command | What it shows |
|---|---|
| `sta1 iw dev sta1-wlan0 link` | the AP (BSSID), SSID and signal sta1 is connected to, or `Not connected.` |
| `ap1 iw dev` | the AP's interfaces (one per SSID) |
| `sta1 ip -br -4 addr` | sta1's address (from DHCP when its VLAN has a server) |
| `sta1 ping -c 3 192.168.1.1` | reachability, e.g. of the gateway |
| `pingall` | pings between every pair, **using the addresses Mininet assigned at start** (not DHCP ones) |
| `exit` | stops the simulation |

To list every live address and ping it from every other device (works with DHCP addresses):

```text
py print('\n'.join('%s -> %s %s %s' % (a.name, b.name, ip, 'OK' if ' 0% packet loss' in a.cmd('ping -c1 -W1', ip) else 'FAIL') for a in set(net.hosts+net.stations) for b in set(net.hosts+net.stations) if a is not b for ip in b.cmd("ip -4 -o addr show scope global | awk '{print $4}' | cut -d/ -f1").split()))
```

## 10. Step 6: the live viewer

* **Drag** a device to move it (**Shift+drag**: height). Stations moved out of range disconnect and search again; moved into range of an AP they can join, they connect.
* **Links**: green wavy line = connected, with the signal in dBm; red = connected beyond range (should not happen any more); the badge on an AP counts its clients.
* **Right-click a station > Connect to** associates it by hand.
* **Double-click** a device: its details. **D**: devices list. **T / 3 / F**: top view, 3D, fit. **F1**: help. **Ctrl+K**: search.
* **Tools**: Devices list, Live config, **CLI terminal** (the Mininet prompt inside the viewer), Measure all, Wall cost, Roaming test, Output, Add-ons.

The status line shows the simulation's **id and key** for the simulator API. **Y** (or F2) copies the key; **I** (or F3) copies the full command that starts the Intelligent Wi-Fi add-on on this simulation (paste it in a terminal, then **Allow**).

## 11. Step 7: measure, automate, analyse

* **Tools > Measure all** writes a CSV of every station (RSSI, throughput, latency, loss) to `src/top/data/results/`.
* **Wall cost** shows what each wall costs in signal; **Roaming test** benchmarks roaming between APs.
* **Add-ons**: **New...** writes a script template in `src/top/addons/`; edit it and **Run**. An add-on uses the simulator API to move stations, read every measure, change channels and bands, ban IPs, load heatmaps; with `EVERY_S` it keeps running as an agent. The template explains itself: `run(sim, log)` is called with the simulator API (the same object as `connect()` below) and a log function.
* **From outside**, with the id and key from the status line:

  ```python
  from src.top.libs.custom_gui import connect, list_simulations
  print(list_simulations())
  sim = connect('<id>', '<key>')
  sim.devices(); sim.set_position(station='sta1', x=20, y=15)
  ```

* **Connected add-ons** (a script with its own panel in the simulation):

  ```bash
  python3 src/wifi/intelligent_wifi.py [<id> <key>]   # asks for them if left out
  ```

  The viewer asks you to **Allow** or **Deny** the add-on. Allowed, it gets a panel with a button per function (its own colours and icons), an activity log and **Disconnect**; closing the panel or Ctrl+C in the script ends it. While connected it may read and change every device. *Intelligent Wi-Fi* hands stations off to the AP where the AI predicts the best throughput per client (now and a few seconds ahead on their routine; signal headroom breaks ties; at once when the current AP is about to give poor service; with hysteresis; if a join fails, the next best AP is tried), balances load, reconnects lost stations, fixes overlapping channels, runs as an auto-pilot and reports the network. The models are `src/top/data/ai/model_handoff.json` (risk) and `model_throughput.json` (Mbit/s); missing ones are trained in the background on the running topology, and the previous signal-and-load rule decides meanwhile (and whenever the AI fails). `--model PATH` uses another model, `--no-ai` keeps the rule only; the **AI model** button shows which one decides and retrains. Write your own with `custom_gui.Addon`:

  ```python
  addon = Addon(sim_id, key, 'My add-on', 'What it does', icon='wifi')

  @addon.function('Do it', color='#16a34a', icon='bolt')   # or {'path': ...} / {'data': base64}
  def do_it(sim, addon):
      addon.log('working...')
      return 'done'                                          # shown on the panel

  addon.run()
  ```

* **AI**:
  * `python3 src/ai/planner.py report <topology.json>`: signal model, heatmaps, a better AP layout, a channel plan.
  * `python3 src/ai/main.py src/top/data/results/<measurements>.csv`: trains the poor-service classifier on measured data.

## 12. Recipes

### A. Open Wi-Fi with DHCP

1. Devices: `ap1`, `s1` (switch), `h1` (host), `sta1`, `sta2`. Cables `ap1`-`s1` and `s1`-`h1`.
2. Network settings > VLANs: `vlan1`, id `1`, subnet `192.168.1.0/24`, gateway `192.168.1.1`, router `h1`, DHCP server `dhcp1`.
3. Network settings > DHCP: `dhcp1`, runs on `h1`, range `192.168.1.10, 192.168.1.99`.
4. `h1`'s IP: `192.168.1.1/24`. Stations: IP field **empty**.
5. ap1 > Device settings > SSIDs: `wifi1`, `open`, VLAN `vlan1`.
6. Cables: `ap1`-`s1` **trunk** VLAN 1; `s1`-`h1` **access** VLAN 1.
7. Check network, Simulate. Expect `sta1 joins wifi1 (open, VLAN vlan1)` and stations on `192.168.1.x`.

### B. WPA3-Personal

1. ap1's SSID: security `wpa3-sae` (or `wpa2-wpa3` for older devices too), passphrase of **8-63 characters**.
2. Each station: Credentials > Password = the same passphrase. Without a Wi-Fi link, a matching password is enough to choose the SSID.
3. Expect `sta1 joins <SSID> (wpa3-sae)`; protected management frames (required by WPA3) are set automatically.

### C. WPA3-Enterprise with several users

1. Network settings > Auth services: `corp-auth`, `internal`.
2. Accounts: one row per user (`alice@corp.test` / `alicepass`, `bob@corp.test` / `bobpass`...).
3. **Rules**: at least one, e.g. name `staff`, SSIDs `Corp`, Allow (no conditions = everyone). Without a rule every login is refused.
4. AP's SSID: `Corp`, `wpa3-enterprise`, auth service `corp-auth`, EAP `peap`. The AP's certificate is generated automatically.
5. Each station: Credentials > Identity and Password of one account.

### D. RADIUS with ranks: two APs, each for a different rank

1. A host for RADIUS (e.g. `hradius`), cabled to the switch of the APs.
2. Auth services: `corp-radius`, `freeradius`, RADIUS host `hradius`, secret variable `RADIUS_SECRET` (a random secret is generated when it is not set).
3. Accounts with an attribute: `boss@corp.test` `rank = 5`, `alice@corp.test` `rank = 3`, `bob@corp.test` `rank = 1`.
4. One SSID per AP, both `wpa3-enterprise`, auth `corp-radius`: `ExecAP` serves `Exec`, `StaffAP` serves `Staff`.
5. Rules (first match wins):

   | Name | All of | SSIDs | Allow |
   |---|---|---|---|
   | `exec-only` | `rank >= 4` | `Exec` | ✔ |
   | `staff` | `rank >= 1` | `Staff` | ✔ |

6. Stations get identities and passwords. Without a preferred SSID they try every enterprise SSID in range, nearest first.

Test the decisions without simulating (from `src/top`):

```sh
python3 -c "
import sys; sys.path.insert(0,'libs'); import custom_gui as g
db = g.open_db()
for who in ('boss@corp.test','alice@corp.test','bob@corp.test'):
    for ssid in ('Exec','Staff'):
        print(who, ssid, db.decide(who, ssid)['reason'])"
```

In the simulation, put Bob next to ExecAP: he stays disconnected (refused on `Exec`); drag him into StaffAP's range: he joins `Staff`. RADIUS logs refusals (`authdb: bob@corp.test refused on Exec: ...`) in the simulation's work folder `/tmp/wim-config-*/` (root only, while it runs).

## 13. Rules the editor enforces

| Where | Rule |
|---|---|
| Device names | a letter, then letters / digits / `_`, at most 9 characters |
| SSID | 1-32 characters |
| Personal passphrase (`wpa2-psk`, `wpa3-sae`, `wpa2-wpa3`) | 8-63 characters |
| Enterprise SSID | needs an auth service |
| BSSID | a MAC address or blank |
| Station password (personal) | 8-63 characters |
| VLAN | id 1-4094, a name, a valid subnet, gateway inside the subnet |
| DHCP | a name, a host, two valid range addresses (or a VLAN with a subnet) |

Forms refuse such values on **OK** with a "This will not work" message; Check network lists any that are already in a file.

## 14. Troubleshooting

Start with the log (`src/top/data/logs/simulation.log`): `PROBLEM:` lines name the failing step.

| Symptom | Cause and fix |
|---|---|
| `the passphrase needs 8 characters or more` | WPA2 / WPA3 personal passphrases are 8-63 characters: change it on the SSID and on the stations |
| `router h1 does not exist`, `DHCP dhcp1: host 'h1' does not exist` | a VLAN or DHCP server refers to a deleted host: add it back or update the setting |
| Stations connected but no DHCP address | the cable into the DHCP host is untagged while the SSID has a VLAN: redraw it as **access** on that VLAN (Check network flags this). Or the station has a fixed IP |
| `DHCP ... run on the same device ...; kea holds UDP port 67` | Kea and ISC dhcpd take DHCP's port for the whole device: give each DHCP server its own host (dnsmasq and udhcpd can share). Check network flags it too |
| `DHCP ... stopped at once with code ...` | the server could not start; the end of its log follows. For Kea / ISC dhcpd on Ubuntu, run `./install_deps.sh` (it lets AppArmor allow the simulation's folders) |
| Station never connects to an enterprise SSID | no rule allows its account (the default is refuse), wrong identity / password, or no auth service on the SSID |
| A station stays disconnected | no AP in range it can join: move it inside an AP's circle, check its credentials, or its auto-connect is off without a link |
| `Error creating interface pair ... File exists` | interfaces left by an earlier run: start the simulation again (leftovers are cleaned up automatically), or `sudo mn -c` |
| `Match already configured` from hostapd | an earlier run's access point still held the radio: cleaned up automatically on the next start |
| Crash in `configWmediumd` (`'NoneType' object is not subscriptable`) | a device name longer than 9 characters: rename it |
| `No such file or directory: '/etc/freeradius/3.0'` | FreeRADIUS missing: install it (`install_deps.sh`); Arch's `/etc/raddb` is found automatically |
| `No module named 'libs.custom_gui'` | no simulator build for this Python version: use Python 3.10, 3.12, 3.13 or 3.14 |
| Signal shows `0.0 dBm` for a moment | filled in within 2 s of connecting |
| Anything missing on the system | launcher > **F1** System check: gives the install command for Ubuntu or Arch |

## 15. Where files live

| Path | What |
|---|---|
| `src/top/data/topology.json` | the editor's default save, simulated by default |
| `src/top/data/topologies/` | your other topologies |
| `src/top/data/auth/auth.json` | accounts and rules |
| `src/top/data/results/` | measurement CSVs |
| `src/top/data/logs/simulation.log` | simulation log |
| `src/top/addons/` | your add-on scripts |
| `src/top/libs/profile/` | window sizes and options |
| `src/top/resources/` | example topologies and images |
| `/tmp/wim-config-*` | a running simulation's work folder (hostapd, wpa_supplicant, DHCP, RADIUS files and logs; root only) |

Everything under `src/top/data/` is local: Git ignores it.

## 16. Checking that it works

Every simulation checks itself when it starts: interfaces, addresses, cables, associations, connected groups, pings between every pair, controllers and flow tables (the `[PASS]` / `[FAIL]` lines in `src/top/data/logs/simulation.log`, see [Step 5](#9-step-5-simulate)). Before running, the editor's **Check network** lists what will not work ([Step 4](#8-step-4-check-before-you-run)).

## Built with

![Python](https://img.shields.io/badge/Python-3.8%2B-blue)
![Mininet](https://img.shields.io/badge/Mininet-Emulator-orange?style=flat)
![Open vSwitch](https://img.shields.io/badge/Open%20vSwitch-OpenFlow-blue?style=flat)
![scikit-learn](https://img.shields.io/badge/scikit--learn-Classifier-orange?style=flat)
![License](https://img.shields.io/badge/License-MIT-green)
