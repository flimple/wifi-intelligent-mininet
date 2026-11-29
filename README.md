# Projet wifi intelligent 

An intelligent Wi-Fi project in a startup model environment that will use multiple protocols and measurement emulation to calculate and determine the optimized locations for each device during their routine.

## Features :

* Topology editor and live 3D viewer for Mininet-WiFi networks, with walls and floor plans
* Office scenario with WPA2-Enterprise, staff / guest / admin VLANs, DHCP and 802.11r roaming
* Measurement collector (RSSI, throughput, latency, loss) and a first poor-service classifier
* Startup connectivity diagnostics and roaming benchmarks

Planned: routines with a day/night cycle, a device sign-in database and a multi-program API.

See [guide.md](guide.md) for how the parts fit together.

## Requirements :

* Ubuntu (Preferably LTS) with a valid `mac80211_hwsim ` module.
* Python 3.8+

## Installation :

1. Open your terminal and type ; `git clone https://github.com/flimple/wifi-intelligent-mininet`
2. Then run `./install_deps.sh` inside the cloned folder. It installs the system packages and Mininet-WiFi, and can be run again safely. Set `MININET_WIFI_REF=<commit>` to install a fixed Mininet-WiFi version.

## Office Wi-Fi demo

Run one of these commands from the repository root. The first opens the across-office roaming demo. The second measures a 2.4 GHz to 5 GHz handoff. Both open the viewer and pause at the `mininet-wifi>` prompt after the startup checks. Remove `--roam-only` to run the full security checks.

```sh
sudo python3 src/top/experiments/check_enterprise.py --office --roam-scenario across-office --roam-only --gui
sudo python3 src/top/experiments/check_enterprise.py --office --roam-scenario cross-band --roam-only --gui
```

In the shared office, staff and guest stations start on the strongest in-range AP for their SSID according to modeled signal. The `[START]` lines show the selected AP, signal, and frequency. The scripted roaming test starts `sta6` on `ap1`, and the admin station uses `ap5`.

### Move a station

Enter these commands at `mininet-wifi>`.

| Command | What it does |
| --- | --- |
| `random_move sta1` | Moves `sta1` to a random floor position. |
| `move_to sta1 14 19` | Moves `sta1` toward the `ap1` area at floor coordinates (14, 19). Use any station name, such as `move_to sta6 14 19`. |
| `random_walk sta6 6` | Moves a staff station through six randomly selected legs. The terminal reports AP decisions and confirmed handoffs. |
| `random_walk sta6 6 42` | Replays the same route from the same starting position using seed 42. |

During a staff walk, another in-range AP must be at least 5 dB stronger to trigger a handoff while the current AP is still in range. If the current AP falls outside modeled range, the policy picks the strongest in-range candidate. With no candidate, it issues no handoff. The scripted cross-band test can prefer 5 GHz at −55 dBm or better and within 8 dB of the strongest signal. The demo verifies a staff handoff by checking the target AP, DHCP address retention, and reachability to `h1`.

### Inspect a link and test connectivity

Enter these commands at `mininet-wifi>`.

| Command | What it checks |
| --- | --- |
| `sta1 iw dev sta1-wlan0 link` | Shows the connected BSSID, SSID, and signal for `sta1`. |
| `ap1 iw dev` or `ap6 iw dev` | Shows the AP interfaces. Compare the staff radio's `addr` with the station's `Connected to` address to identify the AP. |
| `sta1 ip -br -4 addr` or `sta6 ip -4 addr` | Shows the station's DHCP address. Staff leases use `192.168.10.x`. |
| `r1 ip -br -4 addr` | Shows the router's VLAN gateway and simulated WAN addresses. |
| `sta1 ping -c 3 -W 1 192.168.10.1` | Checks reachability to the staff VLAN gateway. |
| `sta1 ping -c 5 -W 1 192.168.30.10` | Checks that staff can reach the internal server `h1`. Use `-c 20` to sample more packets. |
| `sta6 ping -c 3 -W 1 192.168.30.10` | Checks reachability to `h1` before and after moving `sta6`. |
| `sta2 ping -c 5 -W 1 192.168.30.10` | Checks guest isolation. Expect zero replies from `h1`. |
| `sta2 ping -c 3 -W 1 192.0.2.2` | Checks guest access to the simulated WAN host `hwan`. Expect replies. |
| `sta5 ping -c 5 -W 1 192.168.50.110` | Checks admin access to the switch management address. Expect replies. |
| `pingall` or `pingall 1` | Tests every ordered host and station pair with a one-second reply timeout per probe. |
| `wifi_xterm sta1` | Opens a station terminal. Inside it, use `status` for Wi-Fi state or `wifi` for the supplicant prompt on enterprise stations. |
| `accounts` | Lists demo identities, departments, job levels, and Wi-Fi roles. |
| `exit` | Leaves the Mininet prompt. In a full run, this starts the remaining credential rejection checks. |

Press **Ctrl+C** in the terminal running `pingall` to interrupt the sweep. The sweep runs sequentially, so timeouts add up. Its drop percentage includes intentional VLAN firewall blocks on `r1`. For example, guests can reach `hwan` and cannot reach `h1`. Test individual allowed paths to measure packet loss. The RADIUS host authenticates enterprise Wi-Fi clients and sits outside the path of ordinary pings. See the [project progress notes](docs/PROJECT_PROGRESS.md) for benchmark commands and results.

## Live network smoke test

From the repository root on an idle Mininet-WiFi host with Open vSwitch running, run:

```sh
sudo python3 tests/live_network_smoke.py
sudo python3 tests/live_network_smoke.py --interference
```

The test builds a small topology through the application's shared builder. A Wi-Fi station connects to a standalone OVS access point, which has a wired link to a host. The test checks interface state, wired carrier, IPv4 addresses, Wi-Fi association, OVS bridge ports, routes, ARP, and pings in both directions. It then verifies the startup validator's core connectivity results against the running topology. The second command uses wmediumd interference mode. A failed check exits with a nonzero status.

## Built with :

![Python](https://img.shields.io/badge/Python-3.8%2B-blue)
![Mininet](https://img.shields.io/badge/Mininet-Emulator-orange?style=flat)
![Open vSwitch](https://img.shields.io/badge/Open%20vSwitch-OpenFlow-blue?style=flat)
![scikit-learn](https://img.shields.io/badge/scikit--learn-Classifier-orange?style=flat)
![License](https://img.shields.io/badge/License-MIT-green)
