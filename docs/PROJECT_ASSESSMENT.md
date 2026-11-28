# Critical assessment of the intelligent Wi-Fi project

This assessment covers the enterprise office demo and the cross-band steering pilot at commit `0ade068`. The network demo provides a working environment for testing authentication, segmentation, and roaming. The ML result is promising within one overlap. The remaining project goal is to demonstrate that model-driven steering improves service for moving Staff stations across the simulated office.

## What the project currently demonstrates

| Capability | Evidence | Limit of the evidence |
| --- | --- | --- |
| Enterprise access and segmentation | Live runs exercised WPA2-Enterprise with FreeRADIUS, DHCP, and routing through `r1`. Guest reached the simulated WAN and was blocked from internal and management destinations. Admin reached management. Invalid credentials were rejected in the full collection run. | The checks cover specific lab paths and roles. The WAN endpoint is simulated, and application permissions by department are outside these checks. |
| Roaming and network switching | Cross-band Staff roaming retained the DHCP address. The assisted demo exercised 802.11k/v/r. An explicit Staff → Guest → Staff switch replaced the IP and gateway and enforced the new VLAN policy in both directions. | The protocol demo and the model-triggered roaming demo are separate pieces of evidence. The latter still needs a live run. |
| Coverage and capacity | The office survey contains 30 fixed-point coverage rows and 60 capacity rows. The capacity scenarios use concurrent TCP traffic to `h1`. | The measurements describe the simulated layout and offered traffic. They do not establish real-office RF coverage or sustained capacity under arbitrary workloads. |
| Movement-driven ML steering | At waypoints in the `ap1`/`ap6` overlap, the CLI can score both candidates for `sta1` and call the existing handoff path. A unit test exercises switching, staying, and fallback outside the overlap. | Live model-driven handoffs are unverified. The model receives offered load from the declared peer list and reads their live AP associations. It does not measure airtime usage or start traffic. |

See the [office demo](../README.md), [earlier benchmark results](PROJECT_PROGRESS.md), and [coverage and capacity measurements](../office_coverage_capacity.csv).

## Coverage and capacity

The survey measured ten locations with one probe station. It establishes service at those points under the tested setup. The wall and stress sweeps show how the simulator responds to its configured attenuation. A modeled RSSI or a single probe result gives limited evidence about performance under contention.

| Active Staff clients | Client measurements below 10 Mbit/s | Total client measurements |
| ---: | ---: | ---: |
| 1 | 0 | 3 |
| 3 | 0 | 9 |
| 6 | 5 | 18 |
| 10 | 14 | 30 |

Three active clients was the highest tested level at which every measured client met 10 Mbit/s in every repetition. The counts are measurements across repetitions. For example, the 14 shortfalls at the ten-client level can include the same client more than once. This is a result for this workload and placement. Capacity at four and five active clients remains unmeasured.

## What the steering model learned

The scikit-learn decision tree estimates the risk of a disconnect or TCP throughput below **10 Mbit/s** for a candidate AP. Inputs are the modeled RSSI, candidate frequency, total offered client count, and offered AP and co-channel loads. Measured throughput and ping outcomes are excluded from the inputs. One training start supplied **50 usable pairs** at five positions. One separate holdout start supplied **30 usable pairs** at three different positions.

| Policy on the holdout | Poor-service outcomes | Mean probe throughput |
| --- | ---: | ---: |
| Decision tree | 3/30 | 36.02 Mbit/s |
| Strongest modeled signal | 11/30 | 26.15 Mbit/s |
| Always choose `ap6` | 5/30 | 35.87 Mbit/s |
| Least offered AP load | 6/30 | 34.08 Mbit/s |

The tree selected `ap1` ten times. Its eight fewer poor-service outcomes than strongest signal are encouraging. Against always choosing `ap6`, the difference was two outcomes and 0.15 Mbit/s in mean throughput. With only three holdout locations and one holdout start, that margin is uncertain. Repeated conditions at the same location share the same radio environment, so 30 pairs should not be interpreted as 30 independent office environments.

These are offline policy comparisons. Each policy picks the outcome already measured for the chosen candidate under that pair's conditions. The experiment did not measure the effect of the model triggering a live handoff, the interruption during that handoff, or the effect of multiple stations steering in succession. The two APs also differ in position, band, and channel, so the results cannot isolate the effect of frequency alone.

The training and evaluation data are [steering_train_01.csv](../steering_train_01.csv) and [steering_test_01.csv](../steering_test_01.csv). The [trainer](../src/ai/train_steering.py) and [runtime scorer](../src/top/steering_model.py) use the same candidate features.

## Why the collector needs to change

The collector's strongest feature is the **matched comparison**. It tests both APs for one probe at the same position with the same background clients and planned associations. It records the observed AP and flags background failures. Both assignments can therefore be compared on the conditions actually tested.

Its scope and cost make the current design a poor template for scaling:

- **The dataset is narrow.** Only `sta1` is deliberately tested on alternate APs, and the alternatives are always `ap1` and `ap6`. Background rows describe how peers performed during those tests. They do not provide matched steering outcomes for those peers. The 580 training rows contain 100 probe outcomes, or 50 pairs.
- **Collection time is substantial.** The first-to-last CSV timestamp spans were about **35 minutes for 50 training pairs** and **21 minutes for 30 holdout pairs**, or roughly **42 seconds per pair**. These spans exclude time before the first and after the last recorded measurement. The collector reconnects the probe before candidate trials and performs a five-second throughput measurement. The logs do not isolate how much time is spent on reassociation, DHCP, reachability checks, and traffic, so those stages should be timed before choosing an optimization.
- **The workload is controlled and simplified.** The client counts describe offered TCP traffic to one internal endpoint. They do not measure airtime, external interference, application mix, or each client's effect on its neighbors. During movement, `ml_load` is a declaration of which peers are active. It is suitable for a controlled demonstration.
- **A public association trace would answer a different question.** It could support realistic mobility or load scenarios. Training this policy requires outcomes for competing AP choices under comparable conditions. A trace that records only the AP actually used cannot supply the missing alternative outcomes in this office.

## How to finish office-wide steering

1. **Map candidate coverage first.** Identify overlap areas on the existing floor plan where Staff roaming is possible. Select enough representative points to cover each Staff AP and both same-band and cross-band choices where available. Rotate the probe role among Staff stations. For APs with no usable overlap, record why no steering decision is expected.
2. **Benchmark a faster collector before a full run.** In one authenticated Mininet session, reuse the existing Staff handoff and keep background associations fixed across a pair. Measure time spent moving, switching, settling, and sampling traffic. Compare shorter windows with the current five-second window, focusing on whether candidate ordering and labels near 10 Mbit/s remain stable. Verify that traffic is comparable across both AP trials. Use measured time per usable pair to budget the wider collection.
3. **Train and evaluate one candidate-scoring model.** Use the same feature definitions in collection and movement. Keep complete pairs together and reserve whole runs, office locations, and probe stations for validation. Compare against strongest signal, least load, and a policy that stays on the current AP while it remains usable. Show results by overlap and load, including failures and missing measurements. Keep the current two-AP pilot as a reproducible reference.
4. **Verify the policy during real Mininet movement.** Make decisions for any eligible Staff station using its reachable Staff APs. Replay comparable walks and traffic conditions for the model and baselines. Record the selected and joined AP, IP continuity, interruption, throughput, and switch count. Check that the policy avoids repeated switches near equal scores and that clients outside the validated conditions have a working fallback.

**The project is ready to claim office-wide ML steering when the policy has held-out evidence across representative office overlaps and live movement results for multiple stations.** An improvement claim requires the live comparison to show better service than the baselines while accounting for handoff failures and interruptions.
