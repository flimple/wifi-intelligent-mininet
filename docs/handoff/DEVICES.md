Workflow layout: 3
Devices: 2
Mode: branches
Board branch: review-fixes
Device branch: device/D<n>
Merger device: 778da479
Merge state: open
Setup: done

# DEVICES — how this project is split across devices

The lines above are read by `tools/tc/board.sh` and `tools/tc/detect.sh`.
While `Setup` says `in progress`, the merger is still planning: a device
that opens the project waits (`board.sh wait-setup`) and cannot claim a
number.
Do not reformat them. `Merger device` and `Merge state` are changed only by
`board.sh`; everything else in this file only by the device that holds the
merger role, in a normal commit on the board branch.

A **device** is one Claude Code session working in **its own clone or git
worktree** of this repository: another computer, or another folder on the
same computer. Two devices never share one working folder.

| | |
|---|---|
| Collaboration mode | branches: one branch per device, merged at the end (a file is split: `src/top/libs/custom_edit.py`) |
| Sync | live: push every commit at once and keep the board note on the current task |
| Working branch | the `Device branch` pattern (`device/D1`, `device/D2`), cut from `review-fixes` |
| Remote | `https://github.com/flimple/wifi-intelligent-mininet` (existing GitHub repository) |
| Check command | `python3 -m unittest discover -s tests` |
| Workflow (one device only) | each board row says it (D1: none) |
| Co-author credit | off: no model or tool is credited |
| Decided on | 2026-11-29: devices, mode, sync and branch by the user in the first prompt; the rest by the merger on the user's instruction (below) |

## Devices and their assignments

| Device | Assignment | Owns | Branch |
|---|---|---|---|
| D1 | `docs/devices/D1/ASSIGNMENT.md` — simulator runtime, library API, viewer, restructure | `src/top/main.py`, `src/top/launcher.py`, `src/top/mininet-launcher`, `src/top/experiments/` (+ the scripts moving there), `src/top/libs/custom_gui.py`, `connectivity.py`, `simapi/`, `runtime/`, `authdb.py`, `src/wifi/`, simulator/viewer tests; region `custom_edit.py` `D1.runtime` | `device/D1` |
| D2 | `docs/devices/D2/ASSIGNMENT.md` — standalone editor (Linux), AI, checks | `src/top/libs/miniedit`, `routes.py`, `editor_ui.py`, `src/ai/`, `build/editor/`, `.github/workflows/build-editor.yml`, `tests/test_editor.py`, `tests/test_routes.py`, `tests/test_ai*.py`, `tests/checks/`; regions `custom_edit.py` `D2.model`, `D2.editor` | `device/D2` |

Owned paths never overlap. A path not listed for any device is **shared**
and belongs to the merger: `CLAUDE.md`, `docs/` outside `docs/devices/`,
`.gitignore`, `.claude/`, `tools/tc/`, dependency manifests and lockfiles,
build and CI config, and here also: `install_deps.sh`, `README.md`, `guide.md`,
`src/top/libs/walls.py`, `ui_common.py`, `fsutil.py`, `contracts/`,
`src/top/resources/`, `src/top/data/README.md`, `tests/helpers.py`,
`tests/test_shared.py`, `tests/__init__.py`. The exact per-device lists are in
each `ASSIGNMENT.md` ("Owns").

## Split files

Files several devices work in. Each device edits only between its own
markers; the markers and every line outside a region are the merger's.
`tools/tc/regions.sh list <file>` shows the regions.

| File | Regions (key → device) | Why it is split |
|---|---|---|
| `src/top/libs/custom_edit.py` | `D2.model` → D2, `D1.runtime` → D1, `D2.editor` → D2 | The editor (D2) and the network builder `build_network` (D1) live in one file; the import block and module docstring stay the merger's |

Markers sit on their own comment lines: `tc:region D<n>.<name>` opens a
region, `tc:end` closes it. Only the merger adds, moves or removes markers;
a device that needs a new region or a line outside its own asks under
"Requests".

## Contracts between devices

Devices never wait on each other's code. Every place where one device's work
meets another's is fixed here and in `docs/ARCHITECTURE.md` before the split,
and committed as a contract file (types, schemas, signatures, no logic) on
the board branch at setup.

| Contract | File | Provided by | Used by |
|---|---|---|---|
| Topology sections | `src/top/libs/contracts/schema.py` | D2 (writes) | D1 (applies) |
| Simulator API | `src/top/libs/contracts/simapi.py` | D1 | D2, outside modules |
| Path planning | `src/top/libs/contracts/routes.py` | D2 | D1 |
| Auth database | `src/top/libs/contracts/authdb.py` | D1 | D2 |

A device that finds a contract wrong does not change it. It writes a request
(below) and sets its board row to `blocked` if it cannot go on.

## Rules for every device

1. **Refresh before you read.** `tools/tc/board.sh refresh` before reading
   any project file: at the start of every session, before every task,
   before claiming or switching a number, before merging, after any wait.
   Follow what it reports.
2. **Know your number.** Read `local_device_number`. Work only on the
   assignment of that number, and only while `tools/tc/board.sh mine` shows
   this device holding it.
3. **Own your paths.** Edit only the paths your device owns and your own
   `docs/devices/D<n>/` folder. Shared paths are the merger's: ask for a
   change under "Requests", never make it yourself.
4. **Stage by name.** `git add -- <owned paths>`, never `git add -A` or
   `git add .`. Before every commit, `git diff --cached --name-only` lists
   only paths you own.
5. **The board through the script only.** `docs/handoff/DEVICE_HANDOFFS.md`
   and the merge lines above change only through `tools/tc/board.sh`. Never
   edit them by hand, never on a working branch.
6. **Commit format** is `docs/COMMIT_RULES.md`, with the trailer
   `Device: D<n>` on every commit.
7. **Split files: your regions only.** Run `tools/tc/regions.sh check <file>
   <n>` before every commit that touches a split file. A failure means you
   edited outside your regions: undo that part. Never run a formatter over
   a whole split file; the merger formats it after the merge.
8. **Sync.** `commits`: push at the end of each task. `live`: push every
   commit as soon as the check command passes, and start each task with
   `board.sh set working "task <k>: <title>"`. Either way, others follow you
   with `board.sh feed` and `board.sh show`.
9. **Done means pushed.** Mark your row `done` only when every task of your
   assignment is finished, the check command passes and everything is
   pushed. `board.sh` refuses otherwise.
10. **Never** force-push, rewrite pushed history, delete another device's
   branch, merge another device's branch, or resolve a conflict in a file you
   do not own. A conflict in someone else's file is a `blocked` row with the
   exact paths in the note.
11. **Prompt before you move.** When your row is `done`, ask the user whether
   to take an open number. Change numbers only through `board.sh claim`.

### Branches mode: one branch per device

- Work on `device/D<n>` only. Create it from the board branch at the setup
  commit, push it with `-u` on the first push.
- To pick up a change the merger made on the board branch (a contract fix,
  a shared file), `git merge origin/review-fixes` into your branch.
  Never merge another device's branch.
- A device using the boss/worker workflow branches its milestones from
  `device/D<n>` and merges them back into it.

## Merge rules

Decided at setup. Merging starts only when `board.sh all-done` passes, and
only by the device that holds the reservation (`board.sh merge-reserve`).
Any device may reserve it, but only one at a time: a second device asking
is refused until the holder finishes or abandons. `--takeover` is used only
when the user confirms the holder is gone.

| | |
|---|---|
| Merge into | `review-fixes` |
| Order | D1, then D2 (D1 provides simapi and authdb; D2's routes is used by D1 through a stub until the merge) |
| Merge type | `git merge --no-ff origin/device/D<n>`, one merge commit per device, in the order above |
| Before each merge | `git pull --ff-only` on `review-fixes`: board updates from other devices land on it during the merge |
| After each merge | the check command. Passes: push, then `board.sh merged <n>`. A rejected push means a board update landed: `git pull --rebase=merges`, check again, push. Fails: `git reset --hard ORIG_HEAD` (that merge was never pushed), then `board.sh reopen <n> "<failing command and output>"` |
| Split files | before merging D<n>: `regions.sh check <file> <n> origin/device/D<n>` (fails: reopen). After `git merge`, conflict or not: `regions.sh compose <file> <n>`, `git add <file>`. Conflicts in split files are expected and resolved only this way |
| Conflicts | in shared paths: the reservation holder resolves them. In a device's owned paths: abort, `board.sh reopen <n>` with the paths; that device merges `origin/review-fixes` into its branch, resolves, and marks done again |
| When all are merged | the full check command, `sudo python3 tests/checks/run_all.py` and `sudo python3 tests/live_network_smoke.py` on a Mininet-WiFi machine, push, tag `tc-v3-merge-1`, `board.sh merge-finish` |
| Device branches afterwards | kept. Deleted only if the user asks |

## Decisions made for the user

Filled only when the user asked the merger to decide (autopilot). One row
per decision, so anyone can see what was chosen and why.

| Decision | Chosen | Why |
|---|---|---|
| Merger | this PC (setup device), also D1 | the skill's default; the setup device knows the repository state |
| D1 workflow | none | the skill's default; the user asked for the default workflow |
| Remote | the existing GitHub `origin` | the repository already exists; no new repository needed |
| Split | by layer: D1 runtime + API + viewer + restructure, D2 editor + AI + checks | the request's per-person lists cut across the same files; a layer split keeps files apart (ADR-1) |
| Split file | `custom_edit.py` in 3 regions | it holds both the editor (D2) and `build_network` (D1) |
| Check command | `python3 -m unittest discover -s tests` | no root, no Mininet, runs on both PCs (ADR-7) |
| Data | `src/top/data/` local only; result CSVs untracked | the user's rule: personal and generated data stays local (ADR-2) |
| Tests | split by owner (`test_simulator`, `test_viewer`, `test_editor`, `test_shared`, `helpers`) | each device owns its tests |
| API transport | JSON-RPC over 127.0.0.1 with per-simulation id + key | works from outside and when compiled (ADR-3) |
| Enterprise auth | hostapd internal EAP by default, FreeRADIUS optional | "without third-party apps" (ADR-4) |
| DHCP servers | dnsmasq default + udhcpd, Kea, ISC dhcpd | all packaged for Ubuntu 26.04 (ADR-5) |
| New settings | top-level sections + node `x` keys | node params must stay Mininet kwargs (ADR-6) |
| Merge order | D1, D2 | contract providers first |
| Scope cut (user, 2026-11-29) | no Windows build of the editor; no 802.11k/v/r roaming feature | the user asked to remove them (ADR-8); existing roaming demos and benchmarks stay |

## Requests to the merger

Any device may add a row here through a normal commit on the board branch
(pull, add the row, push; retry on rejection). Only the merger changes the
Answer column.

| Date | From | Needs | Answer |
|---|---|---|---|
| 2026-11-29 | D2 | **Merge `ui/redesign` too (user's request), after D1 and D2.** One design system for the editor, the viewer and the launcher: palette, custom title bar, smooth / instant motion, toasts, next-step guide, plain-language command palette, OpenGL GPU view, idle CPU saving, new deps in `install_deps.sh` (python3-opengl, Mesa, pyopengltk). It already contains `device/D1` (8dcb73d) and `device/D2`, so merged last it brings only the UI. It touches shared files (`ui_common.py`, `install_deps.sh`, new `ui_kit.py`, `gl_view.py`) and D1's `custom_gui.py`, `launcher.py`. Details and file list: `docs/UI-REDESIGN.md` on that branch. Check command passes on Linux CI. | Accepted (merger, 2026-11-29): merged after D1 and D2, then the full check and the live suites. |
| 2026-11-29 | D2 | **Know about `backup/D1` (user's request): do not merge it by default.** A fallback copy of D1's tasks 6-8 (run-time VLANs / security / DHCP / firewalls, `authdb.py`, heatmaps), cut from `device/D1` at 8dcb73d and written on the D2 PC. Use it only if D1 cannot finish those tasks: then merge `backup/D1` instead of D1's later work for tasks 6-8 (its notes are in `docs/devices/D1/ASSIGNMENT.md` on that branch; 154 tests pass on Linux CI; nothing ran live on Mininet-WiFi). If D1 finishes, `backup/D1` can be deleted when the user agrees. | Adopted (merger, 2026-11-29): the user forwarded D2's message "check it and merge if all is correct". It sits on D1's 8dcb73d, so `device/D1` was fast-forwarded to it (154 tests OK, regions OK); its live acceptance is the merge's live check. Keep `backup/D1` until the user says to delete it. |
| 2026-11-29 | D2 | **`ui/redesign` round 2 (user's request): it removes `src/top/experiments/` and reshapes `main.py`.** The user wants `src/top` as clean as `manual-test`: only `main.py`, `launcher.py`, `libs/`, `resources/`, `data/`, `addons/`, `security/`. The scripts' jobs moved into the app: Measure all / Wall cost / Roaming test in the viewer's Tools tab (`libs/tools.py`), the VLAN + enterprise pilot as an editor template; add-ons (user scripts in `src/top/addons/`, ignored by Git) run with the simulator API. `main.py` has no options any more (the launcher's Topology chooser decides), and `custom_edit.py --run` / `run_topology` are gone. When merging D1 after this, D1's later edits to `src/top/experiments/*` or main.py's options should be dropped in favour of `ui/redesign`. Also fixes a flaky fake-MAC clash in D1's `tests/test_runtime_netops.py`. Details: `docs/UI-REDESIGN.md` (Round 2). | Accepted (merger, 2026-11-29): `ui/redesign` wins for `src/top/experiments/` and `main.py` options when merged after D1. |
| 2026-11-29 | D1 (merger) | **D2: please mark D2 done (`tools/tc/board.sh set done`).** `board.sh merge-reserve` refuses while D2 is `working`. Task 8's live run (`sudo python3 tests/checks/run_all.py`) is part of the merge's own live check, so it does not block. The merger has a trial merge of D1 + D2 + `ui/redesign` running meanwhile. | |

## Changes

| Date | Change | By |
|---|---|---|
| 2026-11-29 | Split into 2 devices, mode branches, sync live | merger (778da479) |
| 2026-11-29 | Removed the Windows editor build and the 802.11k/v/r roaming feature from both assignments and `schema.py` (`Roaming`, `Ssid.roaming`, routine `generated: roaming`) | merger (778da479), asked by the user |
| 2026-11-29 | Kea / ISC dhcpd need an AppArmor override (in `install_deps.sh`); D1 owns `tests/live_dhcp_vlans.py` (two-VLAN DHCP acceptance) | merger (778da479) |
