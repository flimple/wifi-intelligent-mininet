# Projet Wi-Fi intelligent

A Mininet-WiFi enterprise office lab for testing coverage, capacity, VLAN
segmentation, and roaming. The office demo includes WPA2-Enterprise with
FreeRADIUS, DHCP, a routed firewall, a simulated WAN, and a floor-plan viewer.

## Current status

- **Enterprise network.** Live runs verified Staff, Guest, and Admin access
  rules, cross-band Staff roaming, and Staff ↔ Guest network switching.
- **Measurements.** The office survey records coverage and capacity. A separate
  collector measures matched AP choices under controlled Staff traffic.
- **ML steering pilot.** A scikit-learn decision tree steers `sta1` between
  `ap1` and `ap6` during movement. On 30 saved holdout pairs, its choices
  produced 3 poor-service outcomes versus 11 for strongest signal and 5 for
  always choosing `ap6`. These are offline results for this AP pair. Live
  model-driven handoff verification and office-wide validation are pending.

Read the [critical project assessment](docs/PROJECT_ASSESSMENT.md) for the
evidence, collection costs, and work needed to validate office-wide steering. See the [technical project reference](docs/PROJECT_TECHNICAL_REFERENCE.md)
for the repository structure, protocol stack, and end-to-end workflows.

## Setup

Run on a Linux host with Mininet-WiFi, Open vSwitch, `mac80211_hwsim`, Python 3,
and administrative access for Mininet. The enterprise demo also uses FreeRADIUS
3.x, hostapd, wpa_supplicant, dnsmasq, and BusyBox with `udhcpc`. TCP collection
requires `iperf3`. Training requires scikit-learn in the training environment.
The live CLI loads exported JSON rules.

Clone the repository and inspect [install_deps.sh](install_deps.sh) for the
base Mininet-WiFi setup. From the repository root, run the unit tests with:

```sh
python3 -m unittest discover -s tests
```

## Office Wi-Fi demo

### Test office coverage and capacity

From the repository root, run the survey on the shared enterprise office with the current AP placement, 2.4 and 5 GHz radios, WPA2-Enterprise, and VLAN firewall. The test requires `iperf3` in addition to the enterprise demo dependencies.

```sh
sudo python3 src/top/check_enterprise.py --office --coverage-capacity office_coverage_capacity.csv
```

In each of three trials in the same simulation, a Staff probe joins the strongest modeled in-range Staff AP at ten fixed points, including the offices, reception, conference room, partition, restrooms, and technical-room entrance. After the probe returns to its starting position, the survey runs 1, 3, 6, and 10 concurrent Staff clients against `h1`, using one TCP stream per client. The office adds enough Staff stations to reach ten active clients. The existing Guest and Admin stations keep their normal roles and access checks. The CSV records the target and observed AP, channel, RSSI, throughput, ping results, and connection status.

The summary uses a provisional target of 10 Mbps per client, adjustable with `--target-mbps`. It reports the lowest measured throughput, clients below target, disconnections, measurement errors, RSSI, and ping replies. A capacity level meets the throughput target when every requested Staff client reaches it in every trial. Use a fresh output filename for each invocation.

### Collect paired AP steering data

Collect measurements on the current enterprise topology with Mininet-WiFi and `iperf3`.

```sh
sudo python3 src/top/check_enterprise.py --office --collect-steering steering_run_01.csv
```

At five points near the overlap, the collector attempts to connect `sta1` to `ap1` (2.4 GHz, channel 1) and `ap6` (5 GHz, channel 36). Each pair uses the same position, background client assignments, and offered traffic. The station reauthenticates on the chosen AP before measurement. The collector tests 1, 3, 6, and 10 active Staff clients and records the other clients' results too. The default is 60 pairs per simulation start. Use `--steering-repeats 1` for a pilot and choose a fresh CSV filename for each invocation.

Use `pair_id` to compare the two assignments and `is_probe=1` to select the steering station. Candidate modeled RSSI, frequency, and planned AP and co-channel loads are candidate inputs. Measured TCP and connection outcomes supply the `poor_service` label at 10 Mbps. Measurement or setup errors have a blank label. Review incomplete pairs and candidate reachability before training. Run the collector across several fresh starts and keep whole `run_id` groups together when splitting training and evaluation data. To test generalization to an unseen position, hold out that position across all starts. The experiment compares two existing AP assignments, including their bands and channels.

Use `--steering-full` to vary background traffic at the same client count. The original AP6-heavy layout, a balanced layout, and an AP1-heavy layout use the same stations and positions. The collector moves only background clients within modeled range of both APs, and keeps their assignments fixed for both trials in a pair. The one-client load runs once per position per repeat. A complete training repeat produces 50 pairs and 580 station rows. Use different files and seeds for independent network starts.

```sh
sudo python3 src/top/check_enterprise.py --office --collect-steering steering_train_01.csv --steering-full --steering-repeats 1 --steering-seed 101
sudo python3 src/top/check_enterprise.py --office --collect-steering steering_test_01.csv --steering-full --steering-holdout --steering-repeats 1 --steering-seed 201
```

The holdout command uses three other positions and yields 30 pairs per repeat. Reserve these files for evaluation. Combine training files only when their headers match, and keep each pair together. In the full collector, `background_valid=1` means background stations completed their measurements on the planned APs. Compare pairs where both trials have valid backgrounds and usable probe labels. Use `planned_ap_traffic` and `planned_channel_traffic` for per-station offered load. Keep measured throughput and ping metrics out of the model inputs.

### Run live ML steering

Launch the office CLI with the exported decision tree:

```sh
sudo python3 src/top/check_enterprise.py --office --gui --steering-model src/ai/models/steering.json
```

At the Mininet prompt, set the offered load and move the station:

```text
ml_load sta6 sta11
move_to sta1 14 16
random_walk sta1 6 42
random_move sta1
```

With `--steering-model`, all three movement commands automatically run the
model for `sta1` at waypoints in the `ap1`/`ap6` overlap. The output and
viewer show the risk scores, followed by a stay or roam decision. The
existing position policy handles other Staff stations and waypoints outside
the overlap. A handoff verifies the target BSSID, retained Staff IP, and
reachability of `h1`.

The default offered load is `sta1` alone. Use `ml_load` with 2, 5, or 9
Staff peers to exercise the collected load levels, or run it without peers
to reset. The model reads those peers' live AP associations at each eligible
waypoint, so moving a peer can change the next decision for `sta1`. The
peer list represents offered load and the command does not start traffic.
If a configured peer loses its Staff link, movement uses the position
policy until that peer reconnects or the list is updated. To apply the
model at a fixed point, use `ml_steer sta1 [Staff peers]`.

To recreate the model and rules with scikit-learn, use fresh output filenames:

```sh
python3 src/ai/train_steering.py steering_train_01.csv steering_test_01.csv \
  --model-output src/ai/models/steering_new.joblib \
  --rules-output src/ai/models/steering_new.json
```

### Launch the enterprise demo

Run one of these commands from the repository root. The first opens the across-office roaming demo. The second measures a 2.4 GHz to 5 GHz handoff. Both open the viewer and pause at the `mininet-wifi>` prompt after the startup checks. Remove `--roam-only` to run the full security checks.

```sh
sudo python3 src/top/check_enterprise.py --office --roam-scenario across-office --roam-only --gui
sudo python3 src/top/check_enterprise.py --office --roam-scenario cross-band --roam-only --gui
```

In the shared office, staff and guest stations start on the strongest in-range AP for their SSID according to modeled signal. The `[START]` lines show the selected AP, signal, and frequency. The scripted roaming test starts `sta6` on `ap1`, and the admin station uses `ap5`.

### Try 802.11k/v with 802.11r

Add `--roam-kv` to either roaming command above. This requires `hostapd_cli` and support for neighbor reports and BSS Transition Management in the installed hostapd and wpa_supplicant builds.

```sh
sudo python3 src/top/check_enterprise.py --office --roam-scenario cross-band --roam-seed 42 --roam-only --gui --roam-kv
```

When the signal policy selects another AP, the staff station requests an 802.11k neighbor report and checks that it includes the selected AP. The current AP then recommends that target using 802.11v. The log shows the station response code, where `0` means acceptance. The demo verifies that the station actually followed the recommendation using FT-EAP and kept its DHCP lease. A declined request or missing protocol evidence is reported as a failed handoff. The same mode applies to the interactive staff walks below.

For a baseline comparison, run the same command with the same seed and omit `--roam-kv`. Compare the reassociation time, ping reply gap, and missed replies.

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

To test a subnet change in the shared office, run these commands at `mininet-wifi>`.

```text
switch_network sta1 guest
sta1 ip -br -4 addr
sta1 ip -4 route show default
switch_network sta1 staff
sta1 ip -br -4 addr
sta1 ip -4 route show default
```

The first switch stops the old DHCP client and clears the old IPv4 address and route. The station joins `Corp-Guest`, gets a `192.168.20.x` lease via `192.168.20.1`, and checks that the simulated WAN is reachable and `h1` is blocked. Switching back reauthenticates on `Corp-Staff`, obtains a `192.168.10.x` lease via `192.168.10.1`, and checks that `h1` is reachable. A failed connection attempt leaves the station disconnected so you can retry the command. Within the same SSID and VLAN, staff roaming retains the current lease.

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
![SQL](https://img.shields.io/badge/SQL-Database-blue?style=flat)
![Pandas](https://img.shields.io/badge/Pandas-Data%20Analysis-150458?style=flat)
![AI](https://img.shields.io/badge/AI-Machine%20Learning-orange?style=flat)
![License](https://img.shields.io/badge/License-MIT-green)
