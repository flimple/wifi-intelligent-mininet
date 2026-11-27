# Office Wi-Fi project progress

Updated 2026-11-27.

The office topology, measurement pipeline, and first poor-service classifier are working. The classifier predicts service degradation in the simulated office. Channel optimization and enterprise segmentation remain to be implemented and evaluated.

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
```

Use unused CSV filenames when repeating an experiment. Run the classifier with scikit-learn installed in the Python environment. Add `--model-output src/ai/models/poor_service.joblib` to save the fitted tree.

## Remaining project work

1. Test the classifier on new positions and load levels. Use complete runs or scenarios as evaluation groups.
2. Configure staff and guest VLANs and verify allowed and blocked access. Validate WPA3/RADIUS in a one-AP test before extending it to all APs.
3. Compare a channel-selection policy with fixed channel plans in interference mode. Keep positions and traffic constant and measure end-to-end results across repeated runs. Current wall-aware results come from SNR mode.
4. Summarize the coverage, capacity, segmentation, and before/after performance results in the final report.

See the [office blueprint](office_wi_fi_mininet_wifi_topology_blueprint.md) and [Mininet-WiFi command guide](MININET_WIFI_COMMANDS.md).
