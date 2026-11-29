# Office Wi-Fi project progress

Updated 2026-11-27.

The enterprise office now supports dual-band staff access, live 802.11r handoffs, and position-driven roaming in the viewer. The fixed benchmark remains available for matched WPA-EAP and FT-EAP comparisons.

- Staff use VLAN 10, guests use VLAN 20, and the dedicated `Corp-Admin` SSID on `ap5` uses VLAN 40. Interactive runs put `ap1` near the central office area and keep `ap6` in the northwest. The viewer separates co-located radio icons in the fixed benchmark layout.
- The interactive demo animates the moving station and shows candidate signal strengths and the verified association. `random_move` and `move_to` apply the staff roaming policy during a walk. `--roam-only` provisions all clients and defers the full security regression.
- The live directed pilot passed all 20 runs, including FT on both paths. The live across-office position scenario also passed before the AP placement change. Interactive return handoffs and the new AP placement still need live verification.

## Verified milestones

| Milestone | Evidence |
| --- | --- |
| Office baseline | Four APs, three stations, one wired switch, and one test host. The floor image and walls loaded in the viewer. All stations joined their assigned APs, and live `pingall` received 12/12 replies. |
| Startup diagnostics | A live restart with HFSC configured at 1 Gbps and 1 ms produced no HTB or Wi-Fi retry warnings. All three associations and 12 directed startup pings passed. Standalone controller checks reported `SKIP` and all five flow-table checks passed. |
| CSV collector | Records one row per station per test, including position, association, RSSI, load, TCP throughput, ping latency and loss, and disconnected or failed measurements. The first sequential run produced three complete rows. |
| Live wall validation | At a fixed AP-to-station distance, changing modeled wall attenuation from 0 to 8 dB moved reported RSSI from −54 to −62 dBm. Returning to 0 dB restored −54 dBm. All four measurement windows after warm-up had zero ping loss. |
| Wall-aware position sweep | Three network starts produced 36 rows. Modeled and reported RSSI matched in all rows. At the candidate weak spot, `sta1` held about 31 Mbps solo at −62 dBm. |
| Stress sweep | Three network starts produced 84 rows, including 75 completed measurements and nine disconnections. All disconnections were for `sta1` at the synthetic 44 dB wall setting. At 32 dB, its mean solo throughput fell to 9.54 Mbps, compared with 31.13 Mbps at 8 dB. |
| First classifier | A depth-limited decision tree used modeled RSSI and requested traffic load to predict poor service. The evaluation held out one complete network start at a time. |
| Staff and guest segmentation | The four-AP enterprise run passed all 14 live checks. Staff on VLAN 10 reached `h1` on VLAN 30. Guests on VLAN 20 reached the simulated WAN and were blocked from both staff stations and `h1`. |
| WPA2-Enterprise | FreeRADIUS ran as `h_radius` on VLAN 30. Valid staff credentials were accepted and invalid passwords were rejected on both staff APs. Each AP currently broadcasts one SSID. |
| Enterprise viewer | `--office --gui` opens the floor plan and pauses in the Mininet CLI while the staff stations remain authenticated. Automated checks passed. A live preview of this mode is pending. |

## Classifier results

Poor service was defined as a disconnection or measured TCP throughput below **10 Mbps**. That threshold is configurable. The dataset had 48 poor-service rows and 36 healthy rows.

| Method | F1 | Balanced accuracy | Missed poor-service rows | False alarms |
| --- | ---: | ---: | ---: | ---: |
| RSSI below −72 dBm | 0.587 | 0.660 | 26 | 5 |
| Decision tree | 0.634 | 0.660 | 22 | 8 |

The tree caught four additional poor-service cases and raised three additional false alarms. Balanced accuracy was effectively unchanged. All three starts used the same simulated layout and stress conditions. The stress sweep uses synthetic attenuation values and does not estimate the wall losses of a real office.

## Reproduce the current results

From the repository root, with Mininet-WiFi and `iperf3` available, run:

```bash
sudo python3 src/top/experiments/check_wall_effect.py
sudo python3 src/top/experiments/collect_wifi.py --sweep --wall-snr --output src/top/data/results/my_wall_sweep.csv
sudo python3 src/top/experiments/collect_wifi.py --stress --output src/top/data/results/my_stress.csv
python3 src/ai/main.py src/top/data/results/office_stress.csv
sudo python3 src/top/experiments/check_enterprise.py --office
```

The saved datasets are in `src/top/data/results/` (`office_stress.csv` is the classifier dataset above). The collector refuses to overwrite a file, so use a new filename when repeating an experiment. Run the classifier with scikit-learn installed in the Python environment. Add `--model-output src/ai/models/poor_service.joblib` to save the fitted tree.
The enterprise check requires FreeRADIUS 3.x, `dnsmasq`, and BusyBox with the `udhcpc` applet. Run the expanded office demo through the same entry point.

```bash
sudo python3 src/top/experiments/check_enterprise.py --office --gui --extra-staff 2 --demo-email-account
```

| VLAN | Subnet | Office assignment |
| --- | --- | --- |
| 10 | `192.168.10.0/24` | `Corp-Staff` at the five shared office AP locations, with DHCP |
| 20 | `192.168.20.0/24` | `Corp-Guest` on a separate guest radio at the same five AP locations, with DHCP and simulated WAN access |
| 30 | `192.168.30.0/24` | Wired application and RADIUS servers with fixed addresses |
| 40 | `192.168.40.0/24` | `Corp-Admin` on the dedicated `ap5`, with DHCP and management access |
| 50 | `192.168.50.0/24` | Fixed AP management addresses `.101`–`.106` in the full office and switch management address `.110` |

`r1` supplies addresses `.100`–`.199` on the three client VLANs, each with a `.1` gateway. `sta5` uses the generated `admin@example.test` credentials automatically. With `--demo-email-account`, Alice remains a staff account. At the Mininet prompt, `sta1 ip -4 address` shows a staff lease, `sta5 ping -c 2 192.168.50.110` checks admin access, and `sta2 ping -c 2 192.168.30.10` should show guest isolation. Type `exit` to run the bad-password and cross-role rejection checks.

## Full office layout and accounts

The full office starts ten stations by default. `ap1` covers the area west of the central office partition from (17, 18). `ap6` remains at (8, 19) on 5 GHz. The fixed benchmark and band comparisons retain their original layout and station counts.

`ap1`, `ap2`, `ap3`, `ap4`, and `ap6` serve both `Corp-Staff` and `Corp-Guest`. In the emulator, each office AP uses a staff radio and a co-located guest radio on the same OVS bridge. The radios use separate BSSIDs and bridge access ports on VLANs 10 and 20 respectively. `ap5` serves the dedicated `Corp-Admin` SSID. When FT is enabled, the five staff BSSIDs share the same mobility domain. Full access checks include a guest trying to reach a staff station served at the same AP location.

| Station | Department | Job level | Wi-Fi role |
| --- | --- | --- | --- |
| `sta1` | Sales | Employee | Staff |
| `sta2` | — | — | Guest |
| `sta3` | HR | Employee | Staff |
| `sta4` | — | — | Guest |
| `sta5` | — | — | Network admin |
| `sta6` | Operations | Manager | Staff |
| `sta7` | Sales | Manager | Staff |
| `sta8` | Operations | Employee | Staff |
| `sta9` | HR | Manager | Staff |
| `sta10` | Sales | Employee | Staff |

At the Mininet prompt, `accounts` shows identities, departments, job levels, and Wi-Fi roles. Use `wifi_xterm sta1` to open a station shell where `status` reports its Wi-Fi state and `wifi` opens its supplicant console. Guest shells expose `status` through `iw`. Staff authenticate with unique identities such as `sta1@example.test` and fresh per-run passwords stored in temporary authentication files. FreeRADIUS checks the Wi-Fi role for SSID authorization. Department and job level are directory fields for later application access rules. The full regression tests the wrong SSID in each direction with valid credentials.

## How smart channel selection will work

The enterprise demo can compare two staff clients on channel 1 with a split between channels 1 and 36. The split uses a co-located simulated AP, `ap6`, as the 5 GHz radio at `ap1`. Both serve `Corp-Staff` on VLAN 10. The test checks the actual station frequencies and runs simultaneous TCP and ping traffic to `h1`.

```bash
sudo python3 src/top/experiments/check_enterprise.py --office --band-test 2.4-only
sudo python3 src/top/experiments/check_enterprise.py --office --band-test split
```

These runs require `iperf3` and use the enterprise demo's default wireless model. They test dual-band operation separately from the four-AP `wmediumd` channel experiment.

Run the controlled handoff with `sudo python3 src/top/experiments/check_enterprise.py --office --band-test handoff`. The test holds `sta6` stationary, establishes traffic to `h1`, and uses `wpa_cli` to disconnect and reconnect from `ap1` at 2412 MHz to `ap6` at 5180 MHz. It checks that the same DHCP address is usable afterward and reports the longest reply gap and missed pings at a 100 ms probe interval. The handoff is triggered by the test script.

1. **Measure service.** Use the collector to record RSSI, AP associations, client load, throughput, and packet loss. The existing decision tree flags links at risk of poor service from modeled RSSI and requested load.
2. **Choose a channel plan.** Use Python to rank a small set of valid channel assignments based on active APs and their load. Apply the selected plan before starting the next simulation run.
3. **Measure the effect.** In `wmediumd` interference mode, first compare all APs on channel 1 with the fixed `1/6/11/1` plan. Keep positions and offered traffic constant. Once the experiment shows a repeatable difference, compare the selection policy with the fixed plan on new load scenarios. Report per-client throughput, packet loss, and the worst-served station.

The saved concurrent channel-plan runs use the four-AP office baseline in `wmediumd` interference mode. The current collector does not expose the fixed-plan overrides used for these runs.

| Channel plan | Complete three-client runs | Mean total TCP per complete run | Missed pings in complete runs |
| --- | ---: | ---: | ---: |
| All channel 1 | 3 of 3 | 26.77 Mbps | 6 of 90 |
| 1/6/11/1 | 3 of 3 | 27.58 Mbps | 14 of 90 |
| 1/1/6/11 | 2 of 3 | 27.19 Mbps | 7 of 60 |

The spread plan gained about 3% in average throughput while missing more probes. These runs support the provisional interactive default and leave the best plan under different traffic conditions open.

The wall-aware experiments used `wmediumd` SNR mode. Their measurements validate the wall model and inform poor-service prediction. The interference experiment provides the evidence for channel selection.

## Full-office dual-band and roaming scenarios

The interactive enterprise office places `ap1` at (17, 18) and `ap6` at (8, 19) on channel 36. The directed and band benchmarks keep the original co-located placement for comparability. Both radios serve `Corp-Staff` on VLAN 10. In a normal office run `sta1` starts on `ap1` and `sta6` starts on `ap6`. The original four office APs use channel 1 in this run because the fixed-plan comparison observed the fewest missed pings with that assignment. The benchmark used `wmediumd` interference mode and the enterprise office uses its existing wireless model. The dedicated `Corp-Admin` radio keeps channel 6.

```bash
sudo python3 src/top/experiments/check_enterprise.py --office --gui
sudo python3 src/top/experiments/check_enterprise.py --office --roam-scenario across-office --roam-policy directed
sudo python3 src/top/experiments/check_enterprise.py --office --roam-scenario cross-band --roam-policy directed
```

Both scenarios start `sta6` on `ap1`, move it to a fixed waypoint, and request reassociation. `across-office` moves it toward `ap4` on 2.4 GHz. `cross-band` moves it near `ap6` on 5 GHz. The script checks the destination BSSID and frequency, confirms that the original DHCP address still reaches `h1`, and reports the longest ping reply gap and the missed reply count.

## 802.11r comparison

Use `--roam-policy directed` for a fixed target. Directed mode uses disconnect/reconnect unless you select another roam method. To isolate the effect of 802.11r, use the same directed `wpa_cli roam` trigger with both authentication modes.

```bash
sudo python3 src/top/experiments/check_enterprise.py --office --roam-scenario across-office --roam-policy directed --roam-method wpa-eap
sudo python3 src/top/experiments/check_enterprise.py --office --roam-scenario across-office --roam-policy directed --roam-method ft
sudo python3 src/top/experiments/check_enterprise.py --office --roam-scenario cross-band --roam-policy directed --roam-method wpa-eap
sudo python3 src/top/experiments/check_enterprise.py --office --roam-scenario cross-band --roam-policy directed --roam-method ft
```

FT mode enables over-the-air FT-EAP on the three staff radios using one mobility domain. The emulated radios share one hostapd process in this mode so it can exchange key-holder messages internally. The station performs its initial enterprise authentication on `ap1`. After the directed roam, an FT pass requires the expected target BSSID and frequency, a completed connection using FT-EAP, and a new FT completion message in the station log. The test also checks that the DHCP address and connectivity to `h1` survive.

Directed runs also report milliseconds from issuing `wpa_cli roam` to the timestamped connection event for the target BSSID. Compare this with the separately reported ping reply gap and missed replies to distinguish reassociation timing from traffic interruption.

The original reconnect baselines reported reply gaps of 1,127 ms across the office and 1,149 ms cross-band. Use the paired `wpa-eap` and `ft` runs to estimate FT's effect because they use the same trigger.

## Position-driven roaming prototype

```bash
sudo python3 src/top/experiments/check_enterprise.py --office --roam-scenario across-office --roam-only --gui
sudo python3 src/top/experiments/check_enterprise.py --office --roam-scenario cross-band --roam-only --gui
```

Position-driven roaming is the default for `--roam-scenario`. The station moves in small steps along a randomly curved route while the probe runs. The policy evaluates up to six waypoints. Pass the printed seed back as `--roam-seed` to replay a route. Directed benchmark routes remain fixed. At each waypoint the policy ranks the in-range staff radios by modeled RSSI. It keeps the current radio unless another offers at least 5 dB more signal. The cross-band scenario prefers 5 GHz when its modeled signal is at least −55 dBm and within 8 dB of the strongest candidate. These thresholds are prototype defaults. The walk stops at the first handoff decision and reports each evaluated waypoint.

The position policy picks the target. The open-source supplicant executes the handoff using `wpa_cli roam` and FT-EAP by default. The test verifies the resulting BSSID and frequency, IP retention, traffic recovery, and FT evidence. Each AP keeps its configured channel. A roam changes the client channel when the target uses a different one. `--roam-only` brings staff, guest, and admin clients online on their assigned VLANs and defers the full security regression. The existing viewer displays the run. Editing and saving the route in the topology editor is a later step. At the Mininet prompt, use `random_move sta1` (or another station name) to animate that station to a randomly selected floor position. During a staff move, the command recalculates modeled RSSI and applies the same 5 dB hysteresis as the across-office walk. It can perform multiple handoffs along the move and confirms the target channel, retained address, and reachability after each. Staff use FT-EAP when the demo runs in FT mode. To reproduce a return to the ap1 area, start across-office and run `move_to sta6 14 19` at the prompt. The command reports both ends of every handoff. Guest and admin moves do not use the staff roaming policy.

### Watch a random multi-leg walk

At the Mininet prompt, run `random_walk sta6 6`. Each leg walks toward a randomly selected staff coverage area, with consecutive legs targeting different areas where possible. The route chooses destinations and the signal policy chooses whether to stay or roam. The viewer shows the active link and modeled candidate strengths, and the terminal records each confirmed AP transition, channel, reassociation time, and retained IP. Use a seed such as `random_walk sta6 6 42` to replay the destinations and curves from the same starting position. The walk stops if link verification fails.

## Repeatable roaming benchmark

Start with one pair on each path to verify the new timing output, then collect five pairs per path for a pilot comparison. Use a fresh output directory for each run.

```bash
sudo python3 src/top/experiments/benchmark_roaming.py --pairs 1 --output roaming-smoke   # -> src/top/data/results/roaming-smoke/
sudo python3 src/top/experiments/benchmark_roaming.py --pairs 5 --output roaming-pilot   # -> src/top/data/results/roaming-pilot/
```

Each pair runs the WPA-EAP control and FT-EAP sequentially with the same scenario and traffic. The method order alternates across pairs. The runner saves one log per attempt and one row per attempt in `results.csv`, including failures. The output directory and its files belong to the user who ran `sudo`, so `cat roaming-pilot/results.csv` works without `sudo`.

Evaluate pass counts first. Then compare the median paired difference in reassociation time and in ping reply gap, check the worst observed gap, and review missed replies and failures. A negative FT-minus-WPA-EAP difference favors FT on that metric. Five pairs are a pilot. Judge operational feasibility against the interruption and reliability requirements of the intended application, and add runs before making claims about rare failures or tail performance.

### Live pilot results

Each path had five paired runs. All 20 runs passed. The table reports median paired changes, calculated as FT minus WPA-EAP. Negative values indicate shorter times with FT.

| Path | Reassociation time | Ping reply gap | Missed replies |
| --- | ---: | ---: | ---: |
| Across-office | −26.3 ms | −1 ms | +1 |
| Cross-band | +27.9 ms | −916 ms | 0 |

The worst cross-band reply gap was 1,215 ms with FT and 1,214 ms with WPA-EAP. The pilot verifies handoff feasibility in the simulator. Per-probe send and receive timing would help explain the recurring gaps near 1.15 seconds.

## Remaining project work

1. Verify live interactive return handoffs with the new AP placement. Then integrate and verify 802.11k and 802.11v.
2. Test the classifier on new positions and load levels. Use complete runs or scenarios as evaluation groups.
3. Compare the channel-selection policy with the fixed plan across repeated runs and summarize coverage, capacity, segmentation, and before-and-after performance.
4. Verify the shared employee and guest SSIDs, per-station accounts, and cross-role rejections live. Add department-specific application permissions and verify that roaming preserves them. The current demo retains the dedicated admin SSID and the verified WPA2-Enterprise configuration.

See the [office blueprint](office_wi_fi_mininet_wifi_topology_blueprint.md) and [Mininet-WiFi command guide](MININET_WIFI_COMMANDS.md).
