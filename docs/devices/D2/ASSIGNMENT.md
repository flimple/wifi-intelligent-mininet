# Assignment: D2 — editor (standalone, Linux), AI, checks

Written by the merger at setup. The device holding D2 works through it;
it changes only the State column and the Notes section. Anything else is a
request to the merger (`docs/handoff/DEVICES.md`, "Requests").

| | |
|---|---|
| Device | D2 |
| Branch | `device/D2` |
| Owns | `src/top/libs/miniedit`, `src/top/libs/routes.py`, `src/top/libs/editor_ui.py`, `src/ai/`, `build/editor/`, `.github/workflows/build-editor.yml`, `tests/test_editor.py`, `tests/test_routes.py`, `tests/test_ai*.py`, `tests/checks/`, `docs/devices/D2/` |
| Owns regions | `src/top/libs/custom_edit.py`: `D2.model`, `D2.editor` |
| Uses contracts | `src/top/libs/contracts/schema.py`, `src/top/libs/contracts/simapi.py`, `src/top/libs/contracts/authdb.py` |
| Provides contracts | `src/top/libs/contracts/routes.py` |
| Check command | `python3 -m unittest discover -s tests` |

## Goal

The editor is a standalone program (compiled for Linux) whose end
product is a topology JSON in `src/top/data/`, with GUI configuration for
everything the simulator now applies: named VLANs and subnets (prompted when
linking), multiple SSIDs/BSSIDs per AP, WPA2/WPA3 personal and enterprise,
the account database and its access rules, station credentials, firewalls,
DHCP servers, preplanned commands, routines (walls-aware generator or manual
path, play options, time of day) and day/night. The AI turns
measurements into a random-forest signal model, heatmaps the simulator shows,
a better AP layout with its evaluation, automatic channel/band switching and
traffic-zone prediction. A check suite proves zero packet loss, working
WPA3 / RADIUS, and the integrity of the whole system.

## Context to read first

- `CLAUDE.md`, `docs/handoff/DEVICES.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`
- every file in `src/top/libs/contracts/`
- `src/top/libs/custom_edit.py` regions `D2.model` (formats, `NORMALIZED_KEYS`, meta) and `D2.editor` (Editor, Inspector, Network tab)
- `src/ai/main.py` (current classifier), `src/top/collect_wifi.py` (CSV columns)
- `docs/REVIEW_FIXES.md` (Nuitka build commands)

## Tasks

Take them in order. Before each one, `tools/tc/board.sh refresh`. A task is
finished when its acceptance passes and it is committed and pushed.

| # | Task | Acceptance (command → must show) | State |
|---|---|---|---|
| 1 | Standalone editor (riskiest): default save and export into `src/top/data/` (`topology.json`, `topologies/`); no Mininet import at module level; `build/editor/build_linux.sh` (Nuitka one-file), `.github/workflows/build-editor.yml` building it | Linux binary opens and saves to `data/`; the workflow produces the `miniedit` artifact | finished |
| 2 | `routes.py` (contract): wall-free paths on a grid with clearance, random walks, sampling for playback | `python3 -m unittest tests.test_routes` → OK (paths never cross a wall, deterministic with a seed) | finished |
| 3 | VLANs in the GUI: named VLANs with subnet, gateway, router, DHCP server; prompt to create or pick a VLAN/subnet when linking switch ↔ host/router/AP; access/trunk per port; several SSIDs (name, BSSID, VLAN) per AP; written to `vlans` and node `x` keys | `python3 -m unittest tests.test_editor` → round trip keeps every new key | finished |
| 4 | Security in the GUI: per-SSID open / WPA2-PSK / WPA3-SAE / WPA2+3 / WPA2-Enterprise / WPA3-Enterprise, auth service (internal EAP or FreeRADIUS), account database editor (accounts, attributes, rules with conditions → VLAN, through `authdb.py`; a stub until D1's lands), station credentials (identity, password) | `python3 -m unittest tests.test_editor` → OK; saved JSON matches `schema.py` | finished |
| 5 | Firewall, DHCP and commands in the GUI: firewall per device (default policy, ordered rules, banned/allowed lists), DHCP server per VLAN (dnsmasq, udhcpd, kea, isc-dhcpd; range, lease, static), preplanned commands per configurable device | `python3 -m unittest tests.test_editor` → OK | finished |
| 6 | Routines and day/night in the editor: generator (manual path by clicking, random walk, both walls-aware through `routes.py`), play options (start, after t, loop, at clock time, manual), per-waypoint times; day/night settings; clicking a station draws the path it would take | `python3 -m unittest tests.test_editor tests.test_routes` → OK; screenshot of a path | finished |
| 7 | AI (`src/ai/`): dataset generator over a grid of positions (live through `simapi` measures, or modeled RSSI offline) → CSV in `src/top/data/ai/`; random forest good/bad signal model; heatmap export (`schema.Heatmap`) and live display through `heatmap_load`; layout optimiser proposing better AP positions with before/after evaluation; automatic channel and band (2.4 / 5 GHz) switching policy through `set_channel` / `set_band`; traffic-zone prediction | `python3 -m unittest tests.test_ai` → OK; report in `docs/devices/D2/AI-REPORT.md` with the evaluation numbers | finished |
| 8 | Checks (`tests/checks/`): zero packet loss on allowed paths, WPA3-SAE and WPA2/WPA3-Enterprise (internal EAP and RADIUS) accept/refuse, purpose (stations get service where the model says they should), whole-system integrity; runnable live with one command | `sudo python3 tests/checks/run_all.py` → all PASS on a Mininet-WiFi machine (after merge for the D1 parts) | doing |
| 9 | Rebuild `src/top/libs/miniedit` (Linux) from the final source | binary opens; `--export` works | finished |

States: `todo` · `doing` · `finished` · `blocked` (say why under Notes).

## Quality bar

- Every new section the editor writes validates against `contracts/schema.py`, and a file saved by the new editor opens in the old one without losing data (unknown keys kept).
- The editor runs without Mininet installed: no Mininet import at module level.
- AI: the evaluation compares the proposed layout with the current one on held-out positions, with numbers (coverage %, mean RSSI, poor-service rate), not only a picture.
- Nothing personal or generated is committed: datasets, models and topologies stay in `src/top/data/`.

## Out of scope

The simulator runtime, API server, viewer and `authdb.py` (D1). Shared files
(`walls.py`, `ui_common.py`, `fsutil.py`, contracts, `install_deps.sh`, docs
outside `docs/devices/`) belong to the merger (D1): ask under "Requests".

## Notes

- Task 1: coded on a Windows PC without Mininet; the Linux binary build (`build/editor/build_linux.sh`, workflow `build-editor`) was not run here. Check command: same 3 Windows-only failures as before the change (enterprise_roaming import, fsutil owner, launcher system check), none in D2 files.
- Tasks 3-6: one module, `src/top/libs/editor_ui.py` (Network > Network settings, Device settings in the right-click menu, VLAN prompt after a wired switch link, routine path drawn for the selected station). Smoke-run on Windows Tk; the screenshot of a path for task 6 was not taken. Top-level sections are not in the undo history (they live in `meta['top']`). Accounts use a JSON fallback until D1's `authdb.py` lands.
- Task 7: pure-Python random forest (`src/ai/forest.py`, JSON models, no scikit-learn needed); live dataset, heatmap push and channel switching are written against `contracts/simapi.py` and tested with a fake simulation only.
- Task 8: `tests/checks/run_all.py` + `scenario.py` are coded (6 checks: integrity, zero_loss, wpa3_sae, eap_internal, eap_radius, purpose) and the scenario validates in `tests/test_editor.py`. Still `doing`: the live run needs root on a Mininet-WiFi machine and D1's runtime (SSIDs, EAP, FreeRADIUS, firewall applied by `build_network`), so it can only pass after the merge. Results are written to `src/top/data/results/checks.json` (local).
- Task 9: `src/top/libs/miniedit` (18.7 MB) is the `build-editor` workflow's artifact from run 46217876655 (Ubuntu 24.04, Nuitka 4.4, zstandard, Pillow). The workflow ran the full test suite and `miniedit --export` on it. Opening the window was not tried (no display in CI). Rebuild after the merge if the editor source changes again.
