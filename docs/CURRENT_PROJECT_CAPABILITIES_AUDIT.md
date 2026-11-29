# Current project capabilities audit

> **Historical snapshot (2026-11-15).** This audit describes the code before
> the connectivity, office and enterprise work. Several findings are out of
> date: `main.py` now uses the shared builder, the viewer ships as source
> (`custom_gui.py`), and `src/ai/main.py` contains a classifier. See
> [guide.md](../guide.md) and [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md) for
> the current state, and [REVIEW_FIXES.md](REVIEW_FIXES.md) for the review of
> 2026-11-28.

Date: 2026-11-15. Scope: quick static inspection of this working tree, including untracked source and the locally present, Git-ignored Mininet-WiFi library. No dependencies installed, simulations launched, or tests run. Completed within the five-minute limit.

**Assessment:** The project implements topology construction/editing and a standalone OpenFlow learning switch. It does not yet implement intelligent routing, a monitoring pipeline, or ML. Network connectivity and packaged GUI behavior are unverified; an existing simulation log records failed connectivity.

## Classification

- **Implemented:** concrete executable source exists; this does not imply runtime validation.
- **Partial:** only part of the capability is integrated, or support is available only through the underlying library.
- **Configured but unverified:** configuration or an opaque packaged component exists, without verified operation.
- **Not implemented:** no implementation found in inspected project source; library examples and documentation do not establish integration.

## Capability matrix

| Area / capability | Status | Actual behavior and evidence |
|---|---|---|
| Architecture: network lifecycle | Implemented | `src/top/main.py:61` creates `Mininet_wifi`, chooses JSON or fallback topology, starts `WifiGUI`, enters CLI, then stops GUI/network. Cleanup is sequential, without `try/finally`. |
| Architecture: alternate builder/exporter | Implemented | `src/top/libs/custom_edit.py:1020–1250` loads/normalizes JSON, creates nodes and links, starts controllers/APs/switches, and exports standalone Python. CLI dispatch at `:5079` supports editor, `--run`, and `--export`. |
| Architecture: reproducible setup | Partial | `install_deps.sh` installs OVS/controllers and clones/installs Mininet-WiFi without version pins. Local library is Git-ignored; Ryu is imported by the controller but is not installed by this script. Python/native GUI dependencies are not comprehensively declared. |
| Topology: fallback network | Implemented | `src/top/main.py:11`: 2 APs (`lab`, 802.11g, channels 1/6, range 40), 3 stations, 1 wired host, 1 local controller; AP1–AP2 and AP2–host wired links; no separate switch; static positions and log-distance exponent 3. Wireless association is delegated to Mininet-WiFi. |
| Topology: main JSON loader | Partial | `src/top/main.py:35` creates only stations, APs, controllers and AP controller assignments. Ignores JSON hosts, switches, cars, links, propagation/medium settings, security, OpenFlow versions, controller type/address/port, and most radio parameters. |
| Topology: full editable node/link model | Implemented | `custom_edit.py` defines AP/station/car/host/switch/controller schemas and wired/Wi-Fi/ad-hoc/mesh links (`:113–139`, `:185–280`). `build_network()` actually passes these to Mininet-WiFi (`:1168`); traffic-controlled wired links can use `TCLink`. |
| Topology: supplied scenario | Configured but unverified | `src/top/resources/topology.json`: 4 APs, 3 stations, 1 host, 1 switch, 2 local controllers, 3 Wi-Fi links, one AP3–AP1 wired link, 11 walls, floor-plan image. Host/switch and AP2/AP4 have no wired backbone links. It is not a fully connected wired scenario. |
| GUI: source editor | Implemented | Tkinter `Editor` in `custom_edit.py:1452`: node/link placement, inspector, drag/height movement, projected 3D/top views, pan/zoom, range display, undo/redo, walls, image overlays, JSON save/load, Python export. Optional image processing uses Pillow. Editing geometry does not itself run mobility. |
| GUI: running-network viewer / launchers | Configured but unverified | Main imports `libs.custom_gui.WifiGUI`; only `custom_gui.so` is supplied. `src/top/mininet-launcher` and `libs/miniedit` are Linux x86-64 ELF executables. Their internal behavior was not audited. Alternate builder/export imports `wifi_gui`, whose source is absent; `run_topology()` catches its `ImportError` and continues without a viewer. |
| SDN: OVS/OpenFlow configuration | Implemented | Editor resolves `OVSKernelAP`, `OVSKernelSwitch`, other switch classes, DPIDs, fail modes and OpenFlow10/13 selections into builder parameters (`custom_edit.py:185–241`, `:682`, `:1168`). Main relies on library defaults and does not explicitly select OpenFlow13. Runtime handshake unverified. |
| SDN: controller integration | Partial | Alternate builder supports `Controller`, `RemoteController`, `OVSController` and per-node start lists. `src/wifi/sdn_controller.py` provides a separately launched Ryu OpenFlow 1.3 application; neither main nor alternate builder starts that Ryu application automatically. Supplied JSON selects local `Controller`, not `RemoteController`, and leaves OpenFlow versions unspecified. |
| SDN: topology discovery | Not implemented | Ryu application has no switch/link discovery handlers, topology graph, or LLDP discovery generation; PacketIn explicitly ignores LLDP (`sdn_controller.py:47`). Stored editor links are configuration, not discovered topology. |
| Routing: reactive L2 forwarding | Implemented | `LearningSwitch13` installs a table-miss rule, learns source MAC → ingress port per datapath, floods unknown destinations, installs known-destination flows matching ingress/destination MAC, and emits PacketOut (`sdn_controller.py:14–62`). This is a learning bridge, not an IP route computation engine. |
| Routing: dynamic paths / shortest paths / congestion | Not implemented | No topology-wide path selection, Dijkstra, link weights, statistics polling, queue/load feedback, rerouting, loop prevention, or failure recovery logic in project controller. Learned flows have no configured timeout; mobility-related stale-flow handling is absent. Controller header explicitly warns against uncontrolled L2 loops. Static `defaultRoute` fields and mesh library delegation do not supply a project routing algorithm. |
| Wireless: propagation, radio settings, RSSI | Implemented | Fallback sets log-distance propagation. Alternate builder passes channel/range/power/antenna and medium parameters. Editor `est_rssi()` (`custom_edit.py:2067`) calculates a log-distance estimate minus wall loss; AP badges select the strongest estimated eligible signal (`:2035`). These are estimates, not measured throughput or live RF telemetry. Library `mn_wifi/link.py:225,588` supplies runtime RSSI calculation. |
| Wireless: walls and interference | Partial | `apply_walls()` wraps library propagation to subtract wall attenuation (`custom_edit.py:473`). It silently catches calculation errors. Walls do not affect wmediumd interference-mode signals; supplied JSON enables that mode, so editor wall estimates and emulated RF may differ. The main JSON loader does not apply walls at all. |
| Wireless: mobility / roaming | Partial | Local library implements `setPosition`, `roam`, mobility models and handover (`mn_wifi/node.py:134,217`, `net.py:1525–1541`, `mobility.py`). Project entry points set static positions; no movement schedule, routine/day-night model, roaming policy, or handover validation is configured. Library APIs remain accessible through the Mininet CLI. |
| Wireless: hostapd and security | Partial | Local library generates hostapd configuration and invokes `hostapd -B` (`mn_wifi/link.py:709–974`). Alternate editor/builder passes encryption/password/isolation parameters. No project hostapd supervision or runtime verification; supplied scenario has no encryption settings. |
| Wireless: 802.11r | Partial | Local library contains FT authentication/mobility-domain support (`mn_wifi/link.py:549,773,917`). No explicit project FT scenario, matching credentials/domain setup, dedicated editor fields, or successful roaming evidence. Generic extra parameters are not proof of integration. |
| Wireless: 802.11k / 802.11v | Not implemented | No explicit neighbor-report or BSS-transition integration/configuration found in inspected project source or library `mn_wifi` search. Generic hostapd configuration passthrough and bundled hostap sources do not establish working project support. |
| Monitoring: ad hoc measurements | Partial | CLI exposes library ping/iperf facilities (`mn_wifi/net.py:1162–1272`) and `distance`/`dpctl` (`mn_wifi/cli.py`). Available on demand: reachability/loss, ping timing, throughput, distance, and OVS diagnostic output. No automated measurement cadence or results aggregation. |
| Monitoring: logging / visualization | Partial | Ryu logs switch connections; alternate builder emits lifecycle information. `src/top/profile/simulation.log` contains a historical main-runner invocation and repeated `Destination Host Unreachable`. Editor draws topology, estimated RSSI, ranges and client badges. Packaged GUI display settings exist in `libs/profile/gui.ini`; live metric capabilities cannot be established from those settings. |
| Monitoring: telemetry pipeline | Not implemented | No project collection/storage/dashboard for port utilization, queue depth, congestion, latency trends, packet loss trends, association history or handover interruption. No Ryu statistics request/reply handling. |
| AI / intelligent algorithms | Not implemented | `src/ai/main.py` and `src/wifi/main.py` are empty; `src/ai/models/` has only `.gitkeep`. No training, inference, dataset, model or optimization loop. README AI/database/API/routine claims are aspirations. |
| Non-ML association heuristics | Partial | Editor estimates strongest-signal association. Local library `mn_wifi/associationControl.py` implements strongest-signal-first (`ssf`) and least-loaded-first (`llf`, station counts); editor can pass `ac_method`. Supplied scenario selects neither. These are deterministic heuristics, not learned models or congestion-aware routing. |

Paths beginning `mn_wifi/` above refer to `src/top/libs/mininet-wifi/mn_wifi/`. Source line ranges are navigation aids, not runtime evidence.

## Current architecture and execution flow

1. **Primary runner:** `src/top/main.py` → `Mininet_wifi()` → JSON loader or built-in topology → compiled `WifiGUI` → Mininet CLI → shutdown. `TOPOLOGY_FILE` is the working-directory-relative `data/topology.json`, not the supplied `src/top/resources/topology.json`. No corresponding data directory was present at inspection, so the source runner would select the fallback from the repository root. The packaged launcher may change this behavior; its implementation is opaque.
2. **Separate source editor/runner:** `src/top/libs/custom_edit.py` → Tkinter document editing or JSON normalization → full `build_network()` → node configuration → links → build → controller/datapath start → optional viewer → CLI. Python export follows essentially the same construction sequence. This path is more complete than the main JSON loader and is not called by it.
3. **Separate SDN process:** `ryu-manager src/wifi/sdn_controller.py` → OpenFlow 1.3 events → per-switch MAC learning and flow installation. Using it requires compatible OVS protocols and remote-controller configuration; the supplied default scenario does not establish that wiring.
4. **Underlying technologies:** Python, Mininet-WiFi/Linux wireless emulation, OVS/OpenFlow, hostapd/wpa_supplicant, optional wmediumd, Tkinter/Pillow, plus native GUI/launcher artifacts. No implemented application database, inter-process API, or pandas/ML pipeline was found.

## Missing features and material uncertainties

- Successful end-to-end connectivity is not established. The historical log records failure, but does not identify the present root cause or prove the current code will fail.
- The two topology loaders disagree on supported schema and path. Supplied JSON is not automatically consumed by the main runner and would lose substantial functionality if loaded through its limited loader.
- No discovery-driven loop-safe SDN routing, shortest paths, congestion feedback, traffic engineering or handover-aware flow cleanup exists in inspected project code.
- Mobility, FT roaming, k/v signaling and telemetry require explicit integration and validation; library availability alone is insufficient.
- Native GUI/launcher internals, installed package versions, kernel modules, privileges, controller listeners, generated hostapd files and actual on-air/emulated behavior were not checked. No binary execution or reverse engineering was performed.
- `custom_edit.py`, `sdn_controller.py`, and the sample JSON were untracked at inspection. The locally available Mininet-WiFi checkout and profile/log artifacts are ignored by Git. A fresh clone may therefore have materially fewer capabilities than this working tree. No exhaustive vendor/example audit was attempted under the time budget.

## Top 5 recommended next steps

1. **Make topology loading consistent:** use one complete builder, an explicit topology-file argument, and a connected minimal scenario; preserve links, hosts/switches, controller settings and propagation options.
2. **Establish a reproducible connectivity baseline:** pin required dependencies (including Ryu if retained), identify native GUI/Python compatibility, explicitly configure remote Ryu/OpenFlow13, then verify association, controller handshake, flow tables and station/host reachability on a loop-free topology.
3. **Add topology discovery and safe forwarding:** maintain a switch/link graph, handle link/node changes and stale MAC/flow state, and introduce loop-safe shortest-path forwarding before adding redundant active links.
4. **Collect trustworthy metrics before congestion control or AI:** timestamp RSSI/association, ping loss/latency, throughput, port counters and queue/load observations; persist results and expose simple plots. Use measured link costs to evaluate congestion-aware routing.
5. **Validate wireless adaptation explicitly:** add a repeatable movement/handover scenario, compare SSF/LLF, then configure/test 802.11r and assess k/v integration. Measure interruption and packet loss; build any ML dataset only after these measurements are reliable.

Only this audit document was added; existing code was not changed.
