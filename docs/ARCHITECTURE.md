# Architecture

Project-wide design for the work split across devices D1 and D2
(task-coordinator v3, `docs/handoff/DEVICES.md`). Contracts are in
`src/top/libs/contracts/`; this file explains how the parts fit.

## Repository layout (the clean structure, from `manual-test`)

```text
src/top/
├── main.py              # simulator entry point (D1)
├── launcher.py          # launcher window (D1); mininet-launcher = compiled
├── data/                # LOCAL ONLY (Git ignores all but README.md):
│                        #   topology.json, topologies/, results/, ai/, auth/, logs/
├── resources/           # tracked examples and images
├── experiments/         # collect / check / benchmark scripts (D1, moved here)
└── libs/
    ├── custom_edit.py   # editor + file formats (D2) and build_network (D1 region)
    ├── miniedit          # editor compiled (D2)
    ├── custom_gui.py    # viewer (D1)
    ├── connectivity.py  # startup diagnostics (D1)
    ├── simapi/          # external control API: server, client, registry (D1)
    ├── runtime/         # applies the new topology sections at run time (D1)
    ├── authdb.py        # auth database (D1)
    ├── routes.py        # walls-aware path planning (D2)
    ├── editor_ui.py     # editor-only UI helpers (D2)
    ├── contracts/       # contracts between devices (merger)
    ├── walls.py, ui_common.py, fsutil.py   # shared (merger)
src/ai/                  # dataset, models, optimiser (D2)
src/wifi/                # SDN controller (D1)
tests/                   # unit tests by owner; tests/checks/ = live checks (D2)
build/editor/            # editor builds, Linux and Windows (D2)
```

**Rule:** personal and generated data never enters Git. Topologies you make,
results, AI datasets and models, the auth database and logs live in
`src/top/data/` only. Shared examples go to `src/top/resources/`.

## Components

| Component | Device | What it does | Talks to |
|---|---|---|---|
| Editor (`custom_edit.py` D2 regions, `editor_ui.py`, `routes.py`) | D2 | Draws the network and every new setting (VLANs, firewall, DHCP, security, accounts, commands, routines, day/night, roaming); saves JSON into `src/top/data/`; compiled for Linux and Windows | writes `schema.py` sections; reads/writes the auth DB through `authdb.py` |
| Builder (`custom_edit.py` region `D1.runtime`) | D1 | Topology → running network | calls `runtime/` |
| Runtime (`libs/runtime/`) | D1 | Applies VLANs, firewalls, DHCP servers, WPA2/WPA3 (PSK, SAE, Enterprise via hostapd's internal EAP server or FreeRADIUS), auth DB decisions, 802.11k/v/r, preplanned commands, routines, day/night clock, heatmap model | Mininet-WiFi nodes |
| Library API (`libs/simapi/`) | D1 | Simulation id + key, registry, JSON-RPC server in the simulation, client for outsiders | `contracts/simapi.py` |
| Viewer (`custom_gui.py`) | D1 | Shows id + key, clock, routines (click a station: its path), heatmaps (2D/3D, toggle) | runtime state |
| AI (`src/ai/`) | D2 | Dataset over positions → CSV, random forest, heatmap export, layout optimiser, channel/band switching, traffic-zone prediction, evaluation | `simapi` client (measures, heatmap_load, set_channel, set_band) |
| Checks (`tests/checks/`) | D2 | Packet loss, WPA3 / RADIUS, purpose, integrity, end to end | `simapi` client, `main.py` |

## Contracts

| Contract | File | Provided by | Used by |
|---|---|---|---|
| Topology sections | `src/top/libs/contracts/schema.py` | D2 writes, D1 applies | D1, D2 |
| Simulator API | `src/top/libs/contracts/simapi.py` | D1 | D2, outsiders |
| Path planning | `src/top/libs/contracts/routes.py` | D2 | D1 |
| Auth database | `src/top/libs/contracts/authdb.py` | D1 | D2 |

Until the provider's code lands (at the merge), a user codes and tests
against the contract with a stub or fake of its own.

## Pitfalls and rules

| Pitfall | Rule |
|---|---|
| `iw connect` without scan fails in interference mode | Joins go through `_reliable_iw_connect` (`install_wifi_fixes`) |
| Mininet `node.cmd` is not thread-safe | API calls run node commands on one worker thread per simulation, and check `node.waiting` like the viewer does |
| The API server runs as root inside `sudo` | Listen on 127.0.0.1 only; every call except `list_simulations` needs the key; registry stores only a hash of the key |
| A clock jump mid-traffic leaves stale flows | `set_clock` stops traffic and routines, then restarts clock-bound routines |
| VLAN tags on wireless need per-SSID bridges | Each SSID is its own radio interface on the AP bridge, tagged at the port (the enterprise demo's pattern) |
| DHCP servers fight over port 67 on the host | Servers run inside the router/host namespace, never on the host; install_deps disables their services |
| 802.11r breaks if the mobility domain or keys differ | One mobility domain per SSID, shared R0/R1 keys generated per run (check_enterprise pattern) |
| Compiled programs cannot read their own source | Anything copied into exported scripts has a string fallback (`WALL_FUNCS_SRC`) |
| Windows has no Mininet | The editor never imports Mininet at module level; `build_network` imports lazily |

## Risks

| Risk | Mitigation |
|---|---|
| hostapd's internal EAP server lacks a feature FreeRADIUS has | Both are offered (`AuthService.kind`); FreeRADIUS uses `rlm_exec` to ask `authdb.decide` at run time |
| Windows build of the editor not testable on this machine | D2 task 1 is a spike; GitHub Actions or a Windows PC builds it |
| Heatmap drawing slows the viewer | Heatmaps are a static layer drawn once per change, hidden ones are not drawn |
| Many devices in one big editor file | Regions in `custom_edit.py`; editor-only helpers go to `editor_ui.py` |
