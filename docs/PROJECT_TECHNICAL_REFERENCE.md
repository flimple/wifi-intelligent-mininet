# Intelligent Wi-Fi project technical reference

Repository snapshot: `d9c4afe`. This document describes the code and experiments in the repository. The [critical assessment](PROJECT_ASSESSMENT.md) evaluates the evidence and the remaining work. The [office blueprint](office_wi_fi_mininet_wifi_topology_blueprint.md) describes design intentions, including WPA3 and SDN integration. The enterprise demo described here currently implements WPA2-Enterprise and uses Linux routing and firewall rules for the office access policy.

## 1. What the project does

The project emulates a segmented office Wi-Fi network on one Linux machine. Mininet-WiFi creates the stations, APs, Ethernet links, switches, and network namespaces. Python code provisions the office, starts its network services, measures traffic, and presents a floor-plan viewer. A separate offline ML workflow trains a decision tree from measured AP choices. The office CLI can apply the exported tree to a moving Staff station in the pilot overlap.

There are three paths through the repository:

| Path | Entry point | Purpose |
| --- | --- | --- |
| Generic simulation | [src/top/main.py](../src/top/main.py) | Load a topology JSON through the shared builder, open the viewer, and launch the Mininet CLI. Falls back to a small hardcoded lab if the chosen JSON is absent. |
| Enterprise office | [src/top/check_enterprise.py](../src/top/check_enterprise.py) | Build the office scenario, configure security, test access, run surveys and paired experiments, and apply movement and roaming commands. This is the entry point used for the current experiment. |
| Offline steering training | [src/ai/train_steering.py](../src/ai/train_steering.py) | Read the paired training and holdout CSVs, fit a scikit-learn tree, compare AP selections, and export the runtime rules. |

## 2. Repository map

| Path | Responsibility |
| --- | --- |
| [src/top/resources/](../src/top/resources) | Generic topology JSON, office baseline JSON, and floor-plan image and icon assets. The office baseline supplies the starting layout. The enterprise script overlays its role, radio, and service configuration. |
| [src/top/libs/custom_edit.py](../src/top/libs/custom_edit.py) | Topology editor and shared builder. Reads and normalizes topology documents, creates nodes and links, configures wireless associations, and invokes startup validation. Contains editor features for walls, floor images, and topology configuration. |
| [src/top/libs/custom_gui.py](../src/top/libs/custom_gui.py) | Live viewer, network snapshots, wall geometry and attenuation helpers, traffic meter, and displayed AP association and roaming decisions. |
| [src/top/libs/connectivity.py](../src/top/libs/connectivity.py) | Bounded command execution, BSSID parsing, expected connectivity groups, and validation of interfaces, wired carrier, Wi-Fi association, switch ports, routing, ARP, and ping evidence. |
| [src/top/check_segmentation.py](../src/top/check_segmentation.py) | Standalone VLAN pilot and shared office helpers for topology, OVS VLANs, router interfaces, forwarding rules, and reachability checks. |
| [src/top/check_enterprise.py](../src/top/check_enterprise.py) | Enterprise service lifecycle, temporary accounts, supplicant configuration, DHCP lease validation, movement, Staff/Guest transitions, and experiment dispatch. |
| [src/top/check_wall_effect.py](../src/top/check_wall_effect.py) | Checks signal response to changes in modeled wall attenuation. |
| [src/top/collect_wifi.py](../src/top/collect_wifi.py) | General measurement functions and standalone topology sweeps. Records TCP throughput, ping metrics, association, load, and RF fields. Supplies shared measurement helpers to the enterprise experiments. |
| [src/top/collect_steering.py](../src/top/collect_steering.py) | Arranges matched `ap1` and `ap6` trials, background traffic profiles, and separate training and holdout positions. |
| [src/top/benchmark_roaming.py](../src/top/benchmark_roaming.py) | Runs matched roaming scenarios and records logs and timing measurements for WPA-EAP and FT-EAP comparisons. |
| [src/top/steering_model.py](../src/top/steering_model.py) | Loads and validates JSON decision-tree rules and scores AP candidates using the feature order expected by the trainer. |
| [src/ai/main.py](../src/ai/main.py) | Earlier poor-service classifier with run-grouped evaluation. It predicts poor service from modeled RSSI, requested client count, and TCP stream count. The current steering workflow uses the separate trainer. |
| [src/ai/models/](../src/ai/models) | Fitted scikit-learn artifact `steering.joblib` and portable Mininet inference artifact `steering.json`. |
| [src/wifi/](../src/wifi) | Separate SDN controller code and an empty `main.py`. The enterprise experiment does not route its access policy through this controller. |
| [tests/](../tests) | Unit tests for connectivity, roaming, and GUI snapshots, plus a privileged live connectivity smoke test. |
| [docs/](.) | Design blueprint, historical progress, protocol and CLI guides, connectivity implementation notes, and project assessment. |
| Repository-root CSVs | Recorded coverage, capacity, wall, stress, channel-plan, and steering experiments. They are evidence from particular simulation runs. |

The repository also contains tracked launcher binaries, a disabled GUI binary, a backup editor file, and empty `exit` and `xterm` files. The commands in this reference use the Python sources directly.

## 3. Enterprise office topology

```text
             Staff, Guest and Admin Wi-Fi stations
                            |
                       802.11 radios
                            |
          ap1 ap2 ap3 ap4 ap6               ap5
            Staff + Guest                  Admin
                    \                        /
                     +------ s1 (OVS) ------+
                         |      |      |
                         h1  h_radius  r1
                                       |
                                 routed WAN link
                                       |
                                     hwan
```

The lines to `h1`, `h_radius`, and `r1` represent separate wired links from `s1`. Application traffic does not pass through the RADIUS host. The office uses the following logical roles:

| Node | Role |
| --- | --- |
| `ap1`, `ap2`, `ap3`, `ap4`, `ap6` | Staff APs in the shared office. Each location also has a co-located Guest radio with its own BSSID and access VLAN. |
| `ap5` | Dedicated Admin AP. |
| `s1` | Central Open vSwitch bridge. Uses trunk and access ports to carry the intended VLANs. Management address `192.168.50.110`. |
| `r1` | Router in a separate namespace. Terminates VLAN interfaces, runs DHCP for client VLANs, forwards eligible IPv4 traffic, and enforces firewall policy. |
| `h1` | Internal server at `192.168.30.10`. Target for internal ping checks and TCP throughput tests. |
| `h_radius` | FreeRADIUS host at `192.168.30.20`. Validates Enterprise identities and role-to-SSID authorization. |
| `hwan` | Simulated external endpoint at `192.0.2.2`, connected to the router WAN interface at `192.0.2.1`. |
| `sta2`, `sta4` | Guest stations in the full office demo. |
| `sta5` | Admin station. |
| `sta1`, `sta3`, `sta6`–`sta10` | Default Staff stations. Collection and the ML demo can add Staff stations for ten-client scenarios. |

The shared office puts `ap1` near `(17,18)` and `ap6` near `(8,19)`. The current office plan puts `ap1`–`ap4` on channel 1 in 2.4 GHz, `ap5` on channel 6, and `ap6` on channel 36 in 5 GHz. Fixed benchmark modes can use a different layout or radio assignment. An AP choice selects the band and channel associated with that radio. The steering model does not reconfigure AP channels.

### IP addressing and access policy

| VLAN or segment | Network and gateway | Use |
| --- | --- | --- |
| 10 | `192.168.10.0/24`, gateway `192.168.10.1` | `Corp-Staff`. Routed access to `h1` and `hwan`. |
| 20 | `192.168.20.0/24`, gateway `192.168.20.1` | `Corp-Guest`. Routed access to `hwan`. |
| 30 | `192.168.30.0/24`, gateway `192.168.30.1` | Internal services, including test server and RADIUS. |
| 40 | `192.168.40.0/24`, gateway `192.168.40.1` | `Corp-Admin`. Routed access to management VLAN. |
| 50 | `192.168.50.0/24`, gateway `192.168.50.1` | AP and switch management. AP management addresses use `.101`–`.106`. |
| WAN | `192.0.2.0/24` | Isolated external test link. The demo has no public internet uplink. |

Staff, Guest, and Admin DHCP pools use `.100`–`.199`. Each client VLAN has its own gateway and broadcast domain. Routed forwarding defaults to drop. Rules allow established and related replies and specific destinations and directions. Management-to-RADIUS traffic is permitted on UDP port 1812. Router input rules on client VLANs allow DHCP and ICMP echo to their gateway, then drop other input on those interfaces. Intra-VLAN Ethernet traffic can be switched without traversing the router's forwarding chain.

## 4. Protocols and where they are used

| Protocol or mechanism | Role in this repository |
| --- | --- |
| IEEE 802.11 | Wireless scanning, association, and data on the emulated 2.4 and 5 GHz radios. An SSID is the network name. A BSSID identifies the particular radio association checked during a roam. |
| IEEE 802.1Q | VLAN tags on wired trunks. Access ports place untagged traffic in one VLAN. Co-located Staff and Guest radios map to different access VLANs. |
| WPA2-Enterprise / RSN | Staff and Admin authentication and link security using `WPA-EAP`, or `FT-EAP` where enabled, with CCMP configured on the AP. |
| IEEE 802.1X and EAP | The station supplicant and AP authenticator exchange EAP over the wireless link. The AP passes the enterprise authentication exchange to RADIUS. |
| PEAP with inner MSCHAPv2 | The configured EAP method. The supplicant is pointed at the run's CA and expects the RADIUS server name `radius.office.test`. The inner method validates the demo account. |
| RADIUS / UDP 1812 | `hostapd` sends authentication requests to FreeRADIUS. The server checks credentials and whether the account's Wi-Fi role permits the requested SSID. Department and job level are account metadata. |
| 802.11k | In assisted mode, supplies a neighbor report used to identify the target BSSID. |
| 802.11v | In assisted mode, sends a BSS Transition Management request. The code checks for an accepted response and a target transition event. |
| 802.11r | FT-EAP reassociation within the shared Staff mobility domain. The code checks for FT evidence when FT is requested. |
| DHCPv4 / UDP 67 and 68 | `dnsmasq` on `r1` offers the lease. BusyBox `udhcpc` runs inside each client namespace and invokes a hook to apply the address and default route. DNS service in this `dnsmasq` instance is disabled. |
| IPv4 and ARP | Stations route off-subnet traffic through the VLAN gateway. ARP resolves the local next hop. The connectivity tools inspect addresses, routes, and neighbor evidence. |
| ICMP | `ping` checks permitted and denied paths. Measurement runs also record response time and loss. Expected firewall drops appear as failures in an undifferentiated `pingall`. |
| TCP | `iperf3` streams to `h1` measure application-level throughput. The result depends on the offered traffic, simulator, and host as well as the AP choice. |

The policy uses Linux `iptables` with connection tracking and OVS for switching. `nl80211`, `iw`, and the hostapd and supplicant control interfaces are Linux tools and interfaces used to drive and inspect the experiment. They are separate from the over-the-air protocols listed above.

### 802.1X access-control architecture

The office uses two complementary architectures. **Wi-Fi infrastructure mode**
describes how stations connect to the network through access points. **IEEE
802.1X** describes how access is requested, verified, and enforced on that
connection. An access point such as `ap1` acts as the authenticator for each
station on the enterprise SSID.

| 802.1X role | Component in the office | Responsibility |
| --- | --- | --- |
| Supplicant | `sta1` running `wpa_supplicant` | Requests access, verifies the authentication server's certificate, and provides proof of its identity. |
| Authenticator | `ap1` running `hostapd` | Relays the authentication exchange and controls whether the station's ordinary traffic can pass. |
| Authentication server | `h_radius` running FreeRADIUS | Verifies the credentials and checks whether the account's role permits access to the requested SSID. |

```text
sta1                   ap1                      h_radius
Supplicant             Authenticator            Authentication server
      <-- EAPOL -->          <-- RADIUS/UDP 1812 -->
      <--------------- PEAP/TLS ------------------>
```

EAP provides the request and response format for the authentication conversation.
The station sends EAP messages to the AP in EAPOL frames over the Wi-Fi link.
The AP relays those EAP messages to FreeRADIUS in RADIUS packets. The PEAP TLS
tunnel terminates at the station and FreeRADIUS. Inside it, MSCHAPv2 verifies
that the station knows the account password using a challenge and response.

The AP enforces the decision through a **controlled port**, a logical gate for
the station's ordinary traffic. EAPOL can pass before authorization, so the
station can authenticate before it has an IP address. Once FreeRADIUS accepts
the account and the station and AP establish the WPA2 keys, the gate opens and
DHCP can run. For example, Staff credentials can be valid and still be refused
on `Corp-Admin` because the account lacks the required Admin role.

### OpenFlow prototype

The separate Ryu controller speaks OpenFlow 1.3. It installs a table-miss
rule to send unmatched frames to the controller, learns Ethernet source
addresses per switch, floods unknown destinations, and installs a flow
for known destinations. It ignores LLDP frames. This is a learning-switch
prototype. The enterprise office configures its VLANs through OVS and
enforces routed access through `r1`. The current steering model does not
install OpenFlow rules or control switch paths.

### Initial join and subsequent movement

1. The office entry point builds the topology, starts the services and bridge ports, and selects initial Staff APs from modeled signal where applicable.
2. For an Enterprise station, `wpa_supplicant` joins the expected SSID and BSSID and exchanges EAP. FreeRADIUS accepts or rejects the account. The script checks the actual association.
3. DHCP configures one IPv4 address and the appropriate default route. The script verifies the lease and expected access paths.
4. During a Staff roam, the station reassociates to another Staff BSSID. The handoff code checks the destination BSSID and frequency, completed supplicant state, unchanged Staff IP, and reachability of `h1`. Assisted mode checks additional protocol evidence.
5. An explicit `switch_network sta1 guest` changes the role network. It closes the old client session, removes its address and route, joins the target network, and acquires a new lease. Switching back resumes Enterprise authentication. Moving within Staff ordinarily keeps the same VLAN and lease.

## 5. Radio and movement model

The layout uses position, radio range, and a propagation model. Earlier wall and stress experiments vary configured attenuation and compare modeled or reported RSSI. These results characterize the emulator under its selected parameters.

The ordinary movement policy evaluates candidates at waypoints, using the strongest modeled signal with a margin before leaving a still-usable AP. The interactive commands are `move_to`, `random_move`, and `random_walk`. Seeded walks support repeatability. The CLI obtains association evidence from the station's live wireless interface and shows the decision and AP information in the viewer.

When `--steering-model` is loaded, the current pilot substitutes a model decision only for `sta1` at waypoints where both `ap1` and `ap6` are modeled in range. The other movement decisions retain the ordinary policy. A declared peer that loses its Staff link also causes fallback.

## 6. Measurement and data pipeline

| Experiment | Output and observation unit |
| --- | --- |
| General topology sweeps | [Wall sweep](../office_wall_sweep.csv), [stress sweep](../office_stress.csv), and [channel comparison](../channels-spread.csv). Rows contain station-level observations under the respective layout or load scenario. |
| Office coverage and capacity | [Survey CSV](../office_coverage_capacity.csv). Ten survey positions plus tests at 1, 3, 6, and 10 active Staff clients. There are 90 station rows. At the tested 10-client load, 14 of 30 station measurements were below 10 Mbit/s. |
| Steering pilot | [Pilot CSV](../steering_pilot.csv). Twenty AP pairs and 200 station observations. Used to test the collector and compare the two candidates at shared points. |
| Full steering training | [Training CSV](../steering_train_01.csv). Fifty pairs at five points and 580 station rows, including 100 probe outcomes. |
| Steering holdout | [Holdout CSV](../steering_test_01.csv). Thirty pairs at three distinct positions and 348 station rows, including 60 probe outcomes. |

A steering row represents **one station in one candidate trial**. The shared `pair_id` links both AP trials for the same position, offered load, and background assignment. A `run_id` identifies the simulation start. `is_probe=1` marks the station whose AP is deliberately changed. At ten active clients, one pair contributes 20 rows, including two probe rows.

| Field group | Examples and interpretation |
| --- | --- |
| Identifiers and design | `run_id`, `pair_id`, `trial`, `repeat`, `seed`, `point_set`, `traffic_profile`, coordinates, and requested clients. |
| Planned candidate | `candidate_ap`, `candidate_channel`, `candidate_freq_mhz`, in-range flag, modeled RSSI, candidate AP and co-channel traffic counts. These fields describe the hypothetical AP for the probe. |
| Per-station planned and observed state | Station name, planned AP, observed AP and BSSID, channel, association RSSI, and planned AP and channel counts. Compare planned and observed association before using a result. |
| Outcomes and validity | TCP Mbit/s, ping latency and loss, status, error, `background_valid`, and `poor_service`. A disconnect or throughput below 10 Mbit/s is degraded service. An invalid measurement can have a blank label. |

The full collector uses `ap6_heavy`, `balanced`, and `ap1_heavy` background layouts at the multi-client loads, and runs the one-client case once per position per repeat. It keeps the same background assignments within each pair and tries both AP candidates. The probe is reconnected for each trial, and concurrent TCP and ping measurements are taken. CSV timestamps show roughly 35 minutes for the training measurements and 21 minutes for holdout, excluding time outside the first and last rows. The experiments estimate offline candidate outcomes under controlled offered load.

## 7. Model training and live inference

The earlier poor-service predictor and the current steering model solve related but different tasks. The earlier predictor estimates service risk from general sweep rows. The steering model estimates risk for each hypothetical AP and can use those scores to choose an AP.

The steering trainer filters for usable probe pairs, checks that training and holdout runs and positions are disjoint, and fits a depth-limited decision tree. Its features are:

1. Candidate modeled RSSI in dBm.
2. Candidate frequency in MHz.
3. Total number of offered clients.
4. Number of offered clients on the candidate AP, including the probe.
5. Number of offered clients on the candidate channel, including the probe.

Measured TCP and ping results are outcomes. They are excluded from the model features so the runtime can construct the same inputs before choosing an AP. The policy prefers lower predicted risk, then stronger signal, with a deterministic final tie-break for the pilot. The trainer writes a fitted `joblib` artifact and can write JSON containing the feature order, split thresholds, and leaf probabilities. The privileged Mininet runtime reads the JSON using the Python standard library.

| Holdout selection policy | Poor-service outcomes | Mean throughput |
| --- | ---: | ---: |
| Decision tree | 3/30 | 36.02 Mbit/s |
| Strongest signal | 11/30 | 26.15 Mbit/s |
| Always `ap6` | 5/30 | 35.87 Mbit/s |
| Least AP load | 6/30 | 34.08 Mbit/s |

These outcomes are selected from recorded candidate measurements. They show how the policies ranked alternatives in a single holdout run with three unseen positions for the same probe and AP pair. They do not measure live handoff delay, office-wide performance, or generalization to other radio layouts. The live `ml_load` command declares the offered clients, and the runtime observes those peers' AP associations. The command does not start traffic or sample airtime. A successful movement regression test verifies code behavior with simulated links. Live model-triggered roaming remains pending.

## 8. Run and verify

Run shell commands from the repository root on a Linux machine with Mininet-WiFi, mac80211_hwsim, Open vSwitch, FreeRADIUS 3.x, hostapd, wpa_supplicant and wpa_cli, dnsmasq, BusyBox with udhcpc, and the iproute2 and iptables tools. The GUI also needs a usable display. Add iperf3 for collection and scikit-learn for training. The base setup script is [install_deps.sh](../install_deps.sh). See the [README](../README.md) for environment details.

### Baseline enterprise and assisted roaming

```bash
sudo python3 src/top/check_enterprise.py --office --gui
sudo python3 src/top/check_enterprise.py --office --gui \
  --roam-scenario cross-band --roam-seed 42 --roam-kv
```

At the Mininet prompt, inspect one path at a time:

```text
sta1 iw dev sta1-wlan0 link
sta1 ip -br -4 addr
sta1 ip -4 route show default
sta1 ping -c 2 192.168.30.10
sta2 ping -c 2 192.0.2.2
sta2 ping -c 2 192.168.30.10
sta5 ping -c 2 192.168.50.110
switch_network sta1 guest
switch_network sta1 staff
exit
```

Under the intended policy, `sta2` reaches `hwan` and gets no responses from `h1`. `sta5` can reach switch management. On a normal full run, `exit` allows the remaining credential and cross-role regression checks to execute. The optional `--roam-only` path defers the full regression and requires a roaming scenario.

### Reproduce the training experiment

Use fresh output names for collection and training. The committed CSVs are already available if the goal is to reproduce the existing model.

```bash
sudo python3 src/top/check_enterprise.py --office \
  --collect-steering steering_train_new.csv --steering-full \
  --steering-repeats 1 --steering-seed 101
sudo python3 src/top/check_enterprise.py --office \
  --collect-steering steering_test_new.csv --steering-full --steering-holdout \
  --steering-repeats 1 --steering-seed 201
python3 src/ai/train_steering.py steering_train_01.csv steering_test_01.csv \
  --model-output src/ai/models/steering_new.joblib \
  --rules-output src/ai/models/steering_new.json
```

### Launch the live steering pilot

```bash
sudo python3 src/top/check_enterprise.py --office --gui \
  --steering-model src/ai/models/steering.json
```

```textmin AP. |
| `s1` | Central Open 
ml_load sta6 sta11
move_to sta1 14 16
random_walk sta1 6 42
sta1 iw dev sta1-wlan0 link
sta1 ip -br -4 addr
sta1 ping -c 2 192.168.30.10
```

Look for the two risk scores, the selected AP, the observed association, and the IP continuity check. `ml_steer` can apply a model decision at a fixed point. Outside the overlap, the ordinary roaming policy determines movement behavior.

### Automated and live checks

```bash
python3 -m unittest discover -s tests
sudo python3 tests/live_network_smoke.py
sudo python3 tests/live_network_smoke.py --interference
```

The unit suite validates logic without a running office. The smoke tests exercise the shared builder and basic connectivity in a smaller topology. The enterprise CLI and collection runs provide separate evidence for the office and security configuration. See [manual Mininet testing](MININET_WIFI_MANUAL_TESTING.md), [the command reference](MININET_WIFI_COMMANDS.md), and [connectivity validation](NETWORK_CONNECTIVITY_IMPLEMENTATION.md) for diagnostics.

## 9. Remaining work for the full project

- **Separate configuration from experiment logic.** Centralize topology, pilot AP names, probe selection, load levels, and the artifact's supported scope. The generic topology launcher is independent from the enterprise and steering experiment paths.
- **Benchmark collection before scaling.** Measure reassociation, settling, and sampling times separately. Test whether reusing a Staff session and shorter traffic windows preserves the ordering of the candidates. Map representative overlap points before selecting trial combinations.
- **Collect evidence for more Staff APs and stations.** Rotate the probe across stations and include same-band and cross-band overlaps across the office. Reserve whole starts, positions, and probes for evaluation.
- **Evaluate a generalized policy and verify it live.** Score each eligible Staff station–AP candidate, compare with strongest signal and least load, and record what happens on comparable movement routes. Include interruption time, IP continuity, performance, handoff failures, and frequency of switches.
- **Keep the evidence scoped.** The survey characterizes the simulated office. The paired ML results characterize the two-AP pilot. Real deployment, production security readiness, and public internet access are separate goals.

See the [critical assessment](PROJECT_ASSESSMENT.md) for the evidence required to claim office-wide ML steering.
