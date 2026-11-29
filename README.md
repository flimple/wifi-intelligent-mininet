# Projet wifi intelligent 

An intelligent Wi-Fi project in a startup model environment that will use multiple protocols and measurement emulation to calculate and determine the optimized locations for each device during their routine.

## Features :

* One app: a launcher, a topology editor and a live 3D simulator viewer for Mininet-WiFi, with one look (light / dark), a VS Code style title bar, smooth or instant transitions, and a GPU (OpenGL) view
* Any Wi-Fi network: APs with several SSIDs, open / WPA2 / WPA3 / Enterprise (internal EAP or FreeRADIUS) security, named VLANs and subnets, DHCP servers, firewalls, station credentials, routines, day/night, walls on any floor (base Z) over a floor plan
* Templates to start from: office, office with VLANs and enterprise Wi-Fi, two floors
* A next-step guide and a command palette that understands plain requests ("add 3 stations", "connect sta1 to ap2")
* In-simulation tools: measure every station (CSV), what the walls cost, roaming benchmark
* Your own scripts as add-ons (intelligent Wi-Fi, AI agents) through the simulator API
* AI: random-forest signal model, heatmaps, AP layout optimiser, channel / band policy (`src/ai/`)

See [guide.md](guide.md) for how the parts fit together.

## Requirements :

* Ubuntu (Preferably LTS) with a valid `mac80211_hwsim ` module.
* Python 3.8+

## Installation :

1. Open your terminal and type ; `git clone https://github.com/flimple/wifi-intelligent-mininet`
2. Then run `./install_deps.sh` inside the cloned folder. It installs the system packages and Mininet-WiFi, and can be run again safely. Set `MININET_WIFI_REF=<commit>` to install a fixed Mininet-WiFi version.

Works on **Ubuntu** (preferably LTS) and **Arch Linux** and its derivatives (CachyOS, Manjaro, EndeavourOS). The script detects which one it runs on: on Ubuntu it uses apt and Mininet-WiFi's own installer; on Arch it uses pacman and builds Mininet, Mininet-WiFi, wmediumd and hwsim_mgmt from source in `src/top/libs/` (ignored by Git). The simulator itself adapts to the differences (FreeRADIUS in `/etc/freeradius/3.0` or `/etc/raddb`, `freeradius` or `radiusd`), and the launcher's System check (F1) gives the install command for your system.

## Use it

1. Start the launcher: `sudo src/top/mininet-launcher` (or `sudo python3 src/top/launcher.py`). Its System check (F1) says what this computer is missing.
2. **Open editor**: start blank, from a template, or open a file. The strip under the ribbon always says the next step and has a **Do it** button. Ctrl+K takes plain requests. Network > Network settings holds VLANs, DHCP, firewalls, authentication, accounts, routines and day/night; right-click a device for its SSIDs, credentials and commands. Save: it goes to `src/top/data/` (local, not in Git).
3. In the launcher, **Topology > Change...** picks which file to simulate (default: `data/topology.json`), then **Simulate**.
4. In the simulator viewer: **Tools > Measure all** writes a CSV to `data/results/`, **Wall cost** and **Roaming test** measure the network, **Add-ons > New...** writes a script template in `src/top/addons/`; edit it and **Run** it. An add-on gets the simulator API (`src/top/libs/custom_gui.py`): move stations, read every measure, change channels and bands, ban IPs, load heatmaps. With `EVERY_S` it keeps running as an agent. See [docs/ADDONS.md](docs/ADDONS.md).
5. AI: `python3 src/ai/planner.py report <topology.json>` (signal model, heatmaps, better AP layout, channel plan); `python3 src/ai/main.py data/results/<measurements>.csv` trains the poor-service classifier on measured data.

### Inspect a link and test connectivity

Enter these commands at `mininet-wifi>` (or in the viewer's CLI terminal, Tools > CLI terminal).

| Command | What it checks |
| --- | --- |
| `sta1 iw dev sta1-wlan0 link` | Shows the connected BSSID, SSID, and signal for `sta1`. |
| `ap1 iw dev` | Shows the AP interfaces (one per SSID). |
| `sta1 ip -br -4 addr` | Shows the station's address (from DHCP when its VLAN has a server). |
| `sta1 ping -c 5 -W 1 <gateway>` | Checks reachability to the VLAN gateway. |
| `pingall` or `pingall 1` | Tests every ordered host and station pair with a one-second reply timeout per probe. |
| `exit` | Leaves the Mininet prompt and stops the simulation. |

## Live network smoke test

From the repository root on an idle Mininet-WiFi host with Open vSwitch running, run:

```sh
sudo python3 tests/live_network_smoke.py
sudo python3 tests/live_network_smoke.py --interference
sudo python3 tests/checks/run_all.py
```

The smoke test builds a small topology through the application's shared builder and checks interfaces, carrier, addresses, association, OVS ports, routes, ARP and pings in both directions, then the startup validator's results. The second command uses wmediumd interference mode. `tests/checks/run_all.py` checks zero packet loss on allowed paths, WPA3-SAE and WPA2/WPA3-Enterprise (internal EAP and RADIUS) accept / refuse, and the whole system. A failed check exits with a nonzero status.

## Built with :

![Python](https://img.shields.io/badge/Python-3.8%2B-blue)
![Mininet](https://img.shields.io/badge/Mininet-Emulator-orange?style=flat)
![Open vSwitch](https://img.shields.io/badge/Open%20vSwitch-OpenFlow-blue?style=flat)
![scikit-learn](https://img.shields.io/badge/scikit--learn-Classifier-orange?style=flat)
![License](https://img.shields.io/badge/License-MIT-green)
