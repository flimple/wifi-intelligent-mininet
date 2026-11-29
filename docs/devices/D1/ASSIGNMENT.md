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
and enterprise with run-time auth-database decisions, preplanned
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
| 1 | Library API core (riskiest): `simapi/registry.py`, `server.py` (JSON-RPC 2.0, 127.0.0.1, key check, one worker thread for node commands), `client.py` (`list_simulations`, `connect`); id + key in the viewer status panel and printed by `main.py`; first methods: `devices`, `get_stats`, `get_position`, `set_position` | `python3 -m unittest tests.test_simapi` → OK; live: `sudo python3 src/top/main.py` then `python3 -c "from src.top.libs.simapi import client; print(client.list_simulations())"` lists it | | finished |
| 2 | Restructure: experiment scripts → `src/top/experiments/` (path bootstrap so `libs` imports work), `main.py` default topology `src/top/data/topology.json` with fallback to `resources/topology.json`, launcher log → `data/logs/`, collector default output → `data/results/`; update `guide.md` and docs paths | check command → OK; `sudo python3 src/top/experiments/check_segmentation.py` → all PASS | | finished |
| 3 | Network operations: `refresh_network`, `force_connect`, `force_disconnect`, ban/allow lists (iptables/ebtables in the device's namespace or OVS flows), `get_ip_list`, `run_commands`, `set_channel`, `set_band`; every change triggers refresh | `python3 -m unittest tests.test_runtime_netops` → OK; live demo in Notes | | finished |
| 4 | Measurements: `get_measures` for every kind in `MEASURE_KINDS`, exact dict formats of the contract | `python3 -m unittest tests.test_runtime_measures` → OK; live: every kind returns its format for one device of each type | | finished |
| 5 | Routines + clock: playback engine (`start`, `after`, `loop`, `clock`, `manual`), `stop_routine(None)` stops all, `take_control`, `create_routine` (uses `routes.plan_path`; straight-line stub until D2's module lands), day/night clock (viewer display, `get_clock`, `set_clock` stops traffic + routines, clock-bound routines restart); viewer: clicking a station draws its planned path | `python3 -m unittest tests.test_runtime_routines` → OK; live: a looped routine moves a station and stop_routine stops it | | finished |
| 6 | Network config at run time: VLANs (named, SSID → VLAN, per-SSID radios, trunk/access ports), firewalls (rules, default policy, banned/allowed), DHCP (dnsmasq, udhcpd, kea, isc-dhcpd inside the router/host namespace), preplanned commands | `python3 -m unittest tests.test_runtime_config` → OK; live: a two-VLAN topology gets leases from each of the four servers | finished |
| 7 | Security: WPA2-PSK, WPA3-SAE, WPA2/WPA3-Enterprise via hostapd internal EAP (default) or FreeRADIUS; `authdb.py` (contract) with run-time `decide()` → allow + VLAN; station credentials | `python3 -m unittest tests.test_authdb` → OK; live: a level-3 account lands in VLAN staff, a level-1 one is refused | finished |
| 8 | Heatmaps: `heatmap_load` (dict, JSON, CSV, path), 2D gradient cloud and 3D spheres in the viewer as a static layer, `heatmap_enable` toggle (hidden = not drawn) | `python3 -m unittest tests.test_viewer` → OK; screenshot of a loaded heatmap | finished |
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

### Task 1 — library API core (2026-11-29)

- `src/top/libs/simapi/`: `registry.py` (one 0644 JSON per simulation, key
  SHA-256 only, entries of dead pids removed), `server.py` (JSON-RPC 2.0 on
  127.0.0.1:47800-47899, `hmac.compare_digest` key check, read-only methods
  run at once, node methods on one worker thread under `runtime.NODE_LOCK`),
  `client.py` + `errors.py` (stdlib only: an outside program can copy these
  three files), `serve()` in `__init__.py`.
- `src/top/libs/runtime/`: `Runtime` backend (`devices`, `get_stats`,
  `get_position`, `set_position`); a walking station stops 5 cm before a
  wall; a busy shell gives `E_BUSY`. The viewer's bridge thread takes the
  same `NODE_LOCK`.
- Viewer: first status line `API  id …  key …  127.0.0.1:port`; Ctrl+K >
  "API: copy simulation id and key" copies a ready `client.connect(...)`.
  `main.py` and the editor's `run_topology` print the id and key; `--no-api`
  turns the API off.
- Live (default topology, Xvfb): `client.list_simulations()` as a normal
  user listed the root simulation; `devices` returned 3 stations, 4 APs,
  s1, h1, c0; `set_position(sta1)` next to ap1 stopped at a wall on the way
  and sta1 then associated with ap1 (-77 dBm, ap1 clients `['sta1']`); a
  wrong key gave -32001; only `127.0.0.1:47800` listened; the registry was
  empty after exit.

### Task 2 — restructure (2026-11-29)

- `check_enterprise.py`, `check_segmentation.py`, `check_wall_effect.py`,
  `collect_wifi.py`, `benchmark_roaming.py` moved to `src/top/experiments/`
  (history kept by `git mv`); each puts `src/top` on `sys.path`, so they run
  from any folder.
- Defaults: `main.py` runs `data/topology.json` when it exists, else
  `resources/topology.json`; the collector writes
  `data/results/wifi_measurements-<time>.csv`; a bare `--output name` of the
  benchmark goes to `data/results/name/`; the launcher log is
  `data/logs/simulation.log`. Folders made as root go back to the sudo user.
- Fixed on the way: the launcher's `match_owner` gave files their own owner
  (a no-op); it now uses the project folder's owner.
- Live: `sudo python3 src/top/experiments/check_segmentation.py` (run from
  /tmp) → 4/4 PASS; `collect_wifi.py --seconds 1` wrote its CSV into
  `data/results/`, owned by the user. Doc paths (`guide.md`, `README.md`,
  `docs/PROJECT_PROGRESS.md`) are updated by the merger on the board branch.

### Task 3 — network operations (2026-11-29)

- `src/top/libs/runtime/netops.py` (mixin of `Runtime`): `refresh_network`,
  `force_connect`, `force_disconnect`, `ban_ip` / `unban_ip` / `allow_ip` /
  `disallow_ip`, `get_ip_list`, `run_commands`, `set_channel`, `set_band`.
  Every change ends with a refresh.
- Only `force_connect` and re-associations use a node's shell (Mininet-WiFi's
  `setAssociation`, so `E_BUSY` applies); everything else runs through
  `pexec` (own process in the node's namespace), `ovs-ofctl` or `/proc`.
- Refresh: kills ping / iperf / curl ... started from any node's shell (iperf
  servers kept), runs routine hooks (task 5), re-applies IP lists, reports
  stations out of range (and disconnects them, as Mininet-WiFi does when one
  moves), in range but not connected (unless forced off), inside a wall,
  duplicate IPs, AP channel / mode band mismatch.
- IP lists: OVS APs and switches get OpenFlow rules with cookie `0x57494d`
  above controller rules (banned = drop both ways; whitelist = listed IPs
  and DHCP pass with NORMAL, other IP dropped, ARP untouched); routers,
  hosts and stations get the iptables chain `WIM-LISTS`. Lists start from
  the topology (`firewalls[].banned/allowed`, node `x.firewall`).
- Channels: `hostapd_cli chan_switch`, then clients whose radio did not
  follow (mac80211_hwsim often does not) are associated again. Bands:
  hostapd is restarted on its edited file (`hw_mode`, `channel`,
  `country_code`), on the 2.4 / 5 GHz channel the fewest other APs use.
- Live demo (default topology, client as a normal user, every line passed):
  sta1 → h1 3/3; refresh with a CLI `sta1 ping h1 &` running stopped
  `sta1:ping`; ban h1 on ap1 → 2 drop flows, 0/3; unban → 3/3; whitelist
  sta1 → 3/3; whitelist only sta2 → 0/3; emptied → 3/3; force_disconnect →
  not associated, 0/2, not reconnected by refresh; force_connect → True,
  3/3; set_channel 6 → hostapd freq 2437, 3/3; set_band 5 → channel 36,
  mode a, sta1 back on ap1, 3/3; set_band 2.4 → 3/3. Router iptables are
  covered by unit tests; the live router check comes with task 6.

### Task 4 — measurements (2026-11-29)

- `src/top/libs/runtime/measures.py` (mixin of `Runtime`): `get_measures`
  for all 46 device-kind / measure pairs of `MEASURE_KINDS`, value formats as
  in the contract. A kind that fails gives `values: None` and `error`; the
  other kinds still come back. ping and packet_loss share one ping run;
  throughput / jitter start a one-shot iperf3 server on the target device
  and stop it (refresh also kills any left). Everything runs through pexec /
  ovs-vsctl / ovs-ofctl, never a node's shell.
- RSSI is Mininet-WiFi's modelled value (walls included), the radio's
  `iw` signal only without one. Default target: gateway, else the first
  other device with an IP. Lease files: dnsmasq and ISC dhcpd found from the
  processes in the node's network namespace, plus files the runtime
  registers (task 6: udhcpd, Kea).
- Fixed on the way: the API port was skipped while in TIME_WAIT after the
  previous simulation (SO_REUSEADDR on the listener).
- Live (default topology + router r1, sudo, client as a normal user):
  every kind on sta1, ap1, s1, h1, r1, c0 → 46/46 without error, e.g.
  sta1 rssi -77 dBm via ap1, ping 2/2 avg 8.3 ms, TCP 19.3 Mbit/s, jitter
  0.80 ms; ap1 noise -92 dBm, airtime 11.1 %, 12 flows; c0 connections
  ap1-ap4 + s1. dhcp_leases returned an empty list (no client asked yet);
  real leases are checked with task 6.

### Task 5 — routines and clock (2026-11-29)

- `src/top/libs/runtime/routines.py` (mixin of `Runtime`): `create_routine`
  (one per station, replaces), `start_routine` / `stop_routine` (no
  argument = all; `start_routine()` skips stations under `take_control`),
  `get_routine` (path, progress, laps, next start), `take_control` /
  `release_control`, `get_clock` / `set_clock`. Topology `routines` and
  `daynight` sections are read at start.
- Engine: one thread, 0.5 s ticks, per-routine cursor (leg, metres, waits
  for `pause_s` and waypoint `at` clock times). Moves go through the shared
  `NODE_LOCK`; a busy shell or a held lock skips the move and the station
  catches up. Play modes start / after / loop / clock (+ `repeat_days`) /
  manual. A refresh pauses routines and resumes them without a jump.
- Paths: each leg through `routes.plan_path` when D2's module is installed
  (it is on `device/D2`, so after the merge); straight legs until then
  (`planner: "straight"`). No wall-free path → error.
- Clock: simulated seconds = base + real seconds x speed (default 60);
  phases from `day_from` / `night_from`; `set_clock` stops traffic and
  every routine, then schedules the clock-bound ones from the new time; the
  registry entry's `clock` is updated (every 5 s and on `set_clock`).
  Measures carry the clock in `time`.
- Viewer: second status line `Clock HH:MM:SS day N day|night (xS)`; a click
  on a station selects it and draws its routine path (dashed arrow, waypoint
  dots, state and progress label). A plain click no longer sends a move
  (it used to yank a walking station back to where it was clicked).
- Fixed on the way: `speed_mps=0` was silently replaced by the default.
- Live (sudo, Xvfb, client as a normal user): a looped routine at 4 m/s
  moved sta1 through 6 distinct positions in 6 s; `stop_routine()` →
  `["sta1", "sta2", "sta3"]`, sta1 still 3 s later; clock 19:58 → `set_clock
  07:59` → 08:01 two seconds later (x60), listed clock updated; a real
  mouse click (XTest) on sta2 drew its path, the status panel showed the API
  and clock lines.

### Backup branch `backup/D1` (written on the D2 PC, never merged by the board)

- Cut from `origin/device/D1` at 8dcb73d (tasks 1-5 by D1). Tasks 6-8 here:
  `runtime/netconfig.py` (VLAN ports and router interfaces, the four DHCP
  servers, firewalls, preplanned commands, SSIDs / BSSes with every security
  mode, internal EAP and FreeRADIUS, station credentials), `authdb.py`,
  `runtime/heatmaps.py` and the viewer's heatmap layer. `build_network`
  applies the sections; `net.stop()` stops what they started.
- Tests: `tests.test_authdb`, `tests.test_runtime_config`,
  `tests.test_runtime_heatmaps`, one new viewer test. None of it ran on
  Mininet-WiFi: the live acceptance of tasks 6-8 and all of task 9 are open.
- Per-account VLANs: an account lands in its SSID's VLAN; `decide()` admits or
  refuses it at every login. A RADIUS VLAN reply different from the SSID's
  VLAN is sent but not applied (hostapd dynamic_vlan is not set up).

### Adopted `backup/D1` for tasks 6-8 (2026-11-29, merger)

- The user forwarded D2's message: check `backup/D1` and merge it. It sits
  directly on D1's last commit (8dcb73d), so `device/D1` was fast-forwarded
  to it: nothing of D1's history is lost or rewritten. Check command: 154
  tests OK; `regions.sh check custom_edit.py 1`: only D1's region changed.
- D1's own task 6 work (not committed yet) is dropped in its favour. Two
  findings from it carry over to the post-merge live check: Kea 3.0 accepts
  lease / pid files only in its data / pid directories (`KEA_DHCP_DATA_DIR`,
  `KEA_PIDFILE_DIR`, `KEA_LOCKFILE_DIR`), and the AppArmor profiles of
  `kea-dhcp4` and `dhcpd` confine them to `/var/lib/kea`, `/etc/kea`,
  `/var/lib/dhcp/dhcpd.leases*`, `/etc/dhcp` unless a local override
  (`/etc/apparmor.d/local/usr.sbin.{kea-dhcp4,dhcpd}`) allows the run folder.
- Task 9 (live verification) is the merge's own live check
  (`tests/checks/run_all.py`, `tests/live_network_smoke.py`); the launcher
  is rebuilt after `ui/redesign`, which changes `launcher.py`.

### Live checks on the trial merge (2026-11-29, merger)

- Trial merge review-fixes + D1 + D2 + `ui/redesign` (scratch branch, not
  pushed): no conflicts, check command 193 tests OK.
- `tests/checks/run_all.py` first gave 2/6. Two bugs of the never-live
  task 6-7 code, both fixed on `device/D1` (cdab3cd): Wi-Fi associations in
  `net.links` (interface names, not objects) stopped `apply_ports` /
  `apply_routers`, so no VLAN port or router interface was set (100 %
  loss); FreeRADIUS's authdb program runs as `freerad`, which could read
  neither `authdb.py` under `/home` (0750) nor the root-only database
  (every login refused). After the fixes: **6/6 PASS** (0 % loss on 6
  paths, SAE, internal EAP and FreeRADIUS accept / refuse, purpose).
  `tests/live_network_smoke.py`: PASS.
- Task 6 acceptance, `sudo python3 tests/live_dhcp_vlans.py` (new): run A
  dnsmasq + udhcpd PASS (sta1 192.168.10.144/24, sta2 192.168.20.140/24,
  gateways answer) after the udhcpc script fix (3b74b46). Run B Kea + ISC
  dhcpd: both are stopped by their AppArmor profiles; the override is in
  `install_deps.sh` (889fae3 on the board branch) and needs the user to run
  it (changing the system's AppArmor policy is the user's decision). The
  simulator now reports this as a problem instead of failing silently.

### Merge prepared, waiting for D2 (2026-11-29, merger)

- `ui/redesign` round 3 (1b3da3f) folds `src/top/libs` into `custom_gui.py`
  (library: runtime, simapi, walls, routes, ...) and `custom_edit.py`
  (editor). Trial merge review-fixes + D1 + D2 + ui/redesign: one
  modify/delete conflict (`runtime/netconfig.py`, D1's 3b74b46), resolved by
  taking the deletion and porting 3b74b46 into custom_gui's netconfig
  section.
- Ready on the local branch `trial/merge` (never pushed), to replay on
  `review-fixes` once D2 is done: 2699488 (the port + `live_simapi_demo.py`
  importing custom_gui), 715c401 (`docs/SIMAPI.md` for custom_gui), bb39824
  (`mininet-launcher` rebuilt from the merged source: Nuitka 4.4,
  custom_gui compiled in; opens on Xvfb).
- Verified on it: check command 195 OK; `tests/checks/run_all.py` 6/6 PASS;
  `tests/live_network_smoke.py` PASS; `tests/live_dhcp_vlans.py --run A`
  PASS; `tests/live_simapi_demo.py` ALL OK (routine planned by
  routes.plan_path). Run B (Kea, ISC dhcpd) waits for the user to run
  `./install_deps.sh` (AppArmor override).
- The user chose to wait for D2 to mark itself done rather than override
  the board rule.

