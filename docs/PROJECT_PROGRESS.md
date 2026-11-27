# Office Wi-Fi project progress

Updated 2026-11-27.

The office topology, measurement pipeline, and first poor-service classifier are working. The four-AP enterprise run verified staff and guest separation and WPA2-Enterprise authentication. Channel selection and its before-and-after evaluation are the next milestone.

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
sudo python3 src/top/check_wall_effect.py
sudo python3 src/top/collect_wifi.py --sweep --wall-snr --output office_wall_sweep.csv
sudo python3 src/top/collect_wifi.py --stress --output office_stress.csv
python3 src/ai/main.py office_stress.csv
sudo python3 src/top/check_enterprise.py --office
```

Use unused CSV filenames when repeating an experiment. Run the classifier with scikit-learn installed in the Python environment. Add `--model-output src/ai/models/poor_service.joblib` to save the fitted tree.
The enterprise check requires FreeRADIUS 3.x, `dnsmasq`, and BusyBox with the `udhcpc` applet. Run the expanded office demo through the same entry point.

```bash
sudo python3 src/top/check_enterprise.py --office --gui --extra-staff 2 --demo-email-account
```

| VLAN | Subnet | Office assignment |
| --- | --- | --- |
| 10 | `192.168.10.0/24` | `Corp-Staff` on `ap1` and `ap4`, with DHCP |
| 20 | `192.168.20.0/24` | `Corp-Guest` on `ap2` and `ap3`, with DHCP and simulated WAN access |
| 30 | `192.168.30.0/24` | Wired application and RADIUS servers with fixed addresses |
| 40 | `192.168.40.0/24` | `Corp-Admin` on a second BSS on `ap1`, with DHCP and management access |
| 50 | `192.168.50.0/24` | Fixed AP management addresses `.101`–`.104` and switch management address `.110` |

`r1` supplies addresses `.100`–`.199` on the three client VLANs, each with a `.1` gateway. `sta5` uses the generated `admin@example.test` credentials automatically. With `--demo-email-account`, Alice remains a staff account. At the Mininet prompt, `sta1 ip -4 address` shows a staff lease, `sta5 ping -c 2 192.168.50.110` checks admin access, and `sta2 ping -c 2 192.168.30.10` should show guest isolation. Type `exit` to run the bad-password and cross-role rejection checks.

## How smart channel selection will work

1. **Measure service.** Use the collector to record RSSI, AP associations, client load, throughput, and packet loss. The existing decision tree flags links at risk of poor service from modeled RSSI and requested load.
2. **Choose a channel plan.** Use Python to rank a small set of valid channel assignments based on active APs and their load. Apply the selected plan before starting the next simulation run.
3. **Measure the effect.** In `wmediumd` interference mode, first compare all APs on channel 1 with the fixed `1/6/11/1` plan. Keep positions and offered traffic constant. Once the experiment shows a repeatable difference, compare the selection policy with the fixed plan on new load scenarios. Report per-client throughput, packet loss, and the worst-served station.

The wall-aware experiments used `wmediumd` SNR mode. Their measurements validate the wall model and inform poor-service prediction. The interference experiment provides the evidence for channel selection.

## Remaining project work

1. Run the fixed-plan interference comparison and verify that the setup produces a measurable channel effect.
2. Test the classifier on new positions and load levels. Use complete runs or scenarios as evaluation groups.
3. Compare the channel-selection policy with the fixed plan across repeated runs and summarize coverage, capacity, segmentation, and before-and-after performance.
4. The blueprint also calls for dual SSIDs on each AP and WPA3-Enterprise. These remain future extensions to the verified WPA2-Enterprise deployment.

See the [office blueprint](office_wi_fi_mininet_wifi_topology_blueprint.md) and [Mininet-WiFi command guide](MININET_WIFI_COMMANDS.md).
