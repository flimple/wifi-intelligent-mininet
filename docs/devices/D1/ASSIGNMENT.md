# Assignment: D1 — simulator runtime, library API, viewer, restructure

Written by the merger at setup. The device holding D1 works through it;
it changes only the State column and the Notes section. Anything else is a
request to the merger (`docs/handoff/DEVICES.md`, "Requests").

| | |
|---|---|
| Device | D1 |
| Branch | `device/D1` |
| Owns | `src/top/main.py`, `src/top/launcher.py`, `src/top/mininet-launcher`, `src/top/experiments/`, `src/top/check_*.py`, `src/top/collect_wifi.py`, `src/top/benchmark_roaming.py`, `src/top/libs/custom_gui.py`, `src/top/libs/connectivity.py`, `src/top/libs/simapi/`, `src/top/libs/runtime/`, `src/top/libs/authdb.py`, `src/wifi/`, `tests/test_simulator.py`, `tests/test_viewer.py`, `tests/test_connectivity.py`, `tests/test_gui_snapshot.py`, `tests/test_enterprise_roaming.py`, `tests/live_network_smoke.py`, `tests/test_simapi*.py`, `tests/test_runtime*.py`, `tests/test_authdb.py`, `docs/devices/D1/` |
| Owns regions | `src/top/libs/custom_edit.py`: `D1.runtime` |
| Uses contracts | `src/top/libs/contracts/schema.py`, `src/top/libs/contracts/routes.py` |
| Provides contracts | `src/top/libs/contracts/simapi.py`, `src/top/libs/contracts/authdb.py` |
| Check command | `python3 -m unittest discover -s tests` |

## Goal

The simulator becomes a library: a running simulation shows an id and a key,
outside modules list simulations and control them (routines, positions, clock,
refresh, force connect, IP lists, stats, every measurement, heatmaps, channel
and band). Everything the editor (D2) writes in the new topology sections is
applied at run time: VLANs, firewalls, four DHCP servers, WPA2/WPA3 personal
and enterprise with run-time auth-database decisions, 802.11k/v/r, preplanned
commands, routines, the day/night clock. The repository has the clean
`manual-test` structure with data kept local.

## Context to read first

- `CLAUDE.md`, `docs/handoff/DEVICES.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`
- every file in `src/top/libs/contracts/`
- `src/top/libs/custom_edit.py` region `D1.runtime` (build_network)
- `src/top/check_enterprise.py`, `check_segmentation.py` (VLAN, RADIUS, DHCP, FT patterns to reuse)
- `src/top/libs/custom_gui.py` (WifiGUI bridge thread, `_busy`, layers)

## Tasks

Take them in order. Before each one, `tools/tc/board.sh refresh`. A task is
finished when its acceptance passes and it is committed and pushed.

| # | Task | Acceptance (command → must show) | State |
|---|---|---|---|
| 1 | Library API core (riskiest): `simapi/registry.py`, `server.py` (JSON-RPC 2.0, 127.0.0.1, key check, one worker thread for node commands), `client.py` (`list_simulations`, `connect`); id + key in the viewer status panel and printed by `main.py`; first methods: `devices`, `get_stats`, `get_position`, `set_position` | `python3 -m unittest tests.test_simapi` → OK; live: `sudo python3 src/top/main.py` then `python3 -c "from src.top.libs.simapi import client; print(client.list_simulations())"` lists it | todo |
| 2 | Restructure: experiment scripts → `src/top/experiments/` (path bootstrap so `libs` imports work), `main.py` default topology `src/top/data/topology.json` with fallback to `resources/topology.json`, launcher log → `data/logs/`, collector default output → `data/results/`; update `guide.md` and docs paths | check command → OK; `sudo python3 src/top/experiments/check_segmentation.py` → all PASS | todo |
| 3 | Network operations: `refresh_network`, `force_connect`, `force_disconnect`, ban/allow lists (iptables/ebtables in the device's namespace or OVS flows), `get_ip_list`, `run_commands`, `set_channel`, `set_band`; every change triggers refresh | `python3 -m unittest tests.test_runtime_netops` → OK; live demo in Notes | todo |
| 4 | Measurements: `get_measures` for every kind in `MEASURE_KINDS`, exact dict formats of the contract | `python3 -m unittest tests.test_runtime_measures` → OK; live: every kind returns its format for one device of each type | todo |
| 5 | Routines + clock: playback engine (`start`, `after`, `loop`, `clock`, `manual`), `stop_routine(None)` stops all, `take_control`, `create_routine` (uses `routes.plan_path`; straight-line stub until D2's module lands), day/night clock (viewer display, `get_clock`, `set_clock` stops traffic + routines, clock-bound routines restart); viewer: clicking a station draws its planned path | `python3 -m unittest tests.test_runtime_routines` → OK; live: a looped routine moves a station and stop_routine stops it | todo |
| 6 | Network config at run time: VLANs (named, SSID → VLAN, per-SSID radios, trunk/access ports), firewalls (rules, default policy, banned/allowed), DHCP (dnsmasq, udhcpd, kea, isc-dhcpd inside the router/host namespace), preplanned commands | `python3 -m unittest tests.test_runtime_config` → OK; live: a two-VLAN topology gets leases from each of the four servers | todo |
| 7 | Security + roaming: WPA2-PSK, WPA3-SAE, WPA2/WPA3-Enterprise via hostapd internal EAP (default) or FreeRADIUS; `authdb.py` (contract) with run-time `decide()` → allow + VLAN; station credentials; 802.11k/v/r per SSID, DHCP lease kept across roams | `python3 -m unittest tests.test_authdb` → OK; live: a level-3 account lands in VLAN staff, a level-1 one is refused; FT roam keeps the IP | todo |
| 8 | Heatmaps: `heatmap_load` (dict, JSON, CSV, path), 2D gradient cloud and 3D spheres in the viewer as a static layer, `heatmap_enable` toggle (hidden = not drawn) | `python3 -m unittest tests.test_viewer` → OK; screenshot of a loaded heatmap | todo |
| 9 | Live verification of tasks 1-8 on Mininet-WiFi, rebuild `mininet-launcher`, docs for the API (`docs/` request to merger = self) | `sudo python3 tests/live_network_smoke.py` → PASS; API demo script runs end to end | todo |

States: `todo` · `doing` · `finished` · `blocked` (say why under Notes).

## Quality bar

- Every API method of `contracts/simapi.py` exists, is documented and has a unit test with a fake network; the formats match the contract exactly.
- No API call can run a command on a node whose shell is busy (`E_BUSY`), and nothing listens on anything but 127.0.0.1.
- A topology without the new sections behaves exactly as before (existing tests and live checks still pass).
- Nothing personal or generated is committed (`git status` clean of `src/top/data/` content).

## Out of scope

The editor and everything it writes (D2), `routes.py` internals (D2), the AI
and the checks suite (D2). Shared files (`walls.py`, `ui_common.py`,
`fsutil.py`, contracts, docs outside `docs/devices/`) belong to the merger,
which is also D1: change them in separate `docs`/`chore` commits on the
board branch, never mixed into device work.

## Notes
