# Wi-Fi Intelligent Mininet

A Linux Wi-Fi network simulation project built on Mininet-WiFi: a topology editor (`src/top/libs/custom_edit.py`, compiled as `miniedit`), a live 3D viewer (`custom_gui.py`), a launcher, an office scenario with WPA2-Enterprise, VLANs, DHCP and 802.11r roaming, measurement collection and a poor-service classifier (`src/ai/`). See `guide.md`.

**Status:** split across 2 devices (task-coordinator v3); see `docs/handoff/DEVICES.md` and the board.

## Start of every session: find your device

This project uses task-coordinator v3 (`docs/handoff/DEVICES.md`). Whatever
the user asked, even only "work on the project", do this first. The user
does not need to know these steps: you find out what this device is and
tell them.

1. Read the header lines of `docs/handoff/DEVICES.md`.
2. **`Setup: in progress`** and `tools/tc/board.sh mine` does not print
   `merger=yes`: the merger device is still setting the project up. Print
   `▶ tc · DEVICE · waiting for the merger's setup` on its own line, tell the
   user this device will start by itself once the merger's setup is pushed,
   and run `tools/tc/board.sh wait-setup` as a background command. When it
   returns, start again at step 1.
3. **`Devices: 1`**: there is no device layer. Your work is
   `docs/ASSIGNMENT.md`; your workflow folder is `docs/`. Go to step 7.
4. **More than one device**: run `tools/tc/board.sh refresh` before reading
   anything else (and again before every task), then
   `tools/tc/board.sh mine`.
   - It prints `current=<n>` and `holds=D<n>` for that number: you are
     device D<n>. Your workflow folder is `docs/devices/D<n>/`.
   - It prints `current=none`: this device has no number yet. Go to step 5.
   - It prints `lost=D<n>`, or exits with an identity error: stop and tell
     the user what it printed.
   - A row you hold is `reopened`: handle that first; the note says why.
5. **Take a number** (only when you have none). If the user named one,
   `tools/tc/board.sh claim <n>`; a refusal means that number has no tasks
   or is taken: say so and stop. If they did not, `tools/tc/board.sh claim
   next` and tell them which number you got. With no open number, say so
   and stop. Workflow: `none`, unless the user asks for the boss/worker
   workflow; then they run `/task-coordinator-v3` (the skill sets it up).
   Check out the device's branch (`Device branch:` in
   `docs/handoff/DEVICES.md`, e.g. `git switch device/D2`). If the user said
   "work on this branch", that is the branch the project is split on; say
   in one line that this device works on its own branch cut from it, which
   the merger merges back.
6. Follow the rules for every device in `docs/handoff/DEVICES.md`. Before
   work starts, say in a few lines what this device is and what it will do,
   then print `▶ tc · DEVICE D<n> · working` and write the same text with
   `tools/tc/board.sh phase "<text>"`. Do it again whenever that changes
   (each task, done, merging).
7. Your workflow is in your board row (or, for one device, in
   `docs/handoff/DEVICES.md`):
   - **`none`** (default): you do the tasks of your assignment yourself,
     in order, as a normal Claude Code session. No roles, no relay.
   - **`boss-worker`**: read `<workflow folder>/START.md`. It tells you
     which role your model holds in this device's roster.

Hard rules:

- Never edit `docs/handoff/DEVICE_HANDOFFS.md`, or the `Merger device` and
  `Merge state` lines, by hand. `tools/tc/board.sh` does it.
- Edit only what your device owns. Shared paths belong to the merger. In a
  split file, only between your own `tc:region D<n>` markers
  (`tools/tc/regions.sh check <file> <n>` before committing).
- Never merge another device's work unless you hold the merge reservation.
- `local_device_number` is this clone's identity. Never commit it, copy it
  to another clone, or edit it except as `board.sh` tells you.

## Doc map

| File | What it holds |
|---|---|
| `docs/handoff/DEVICES.md` | Devices, mode, sync, owned paths, split files, contracts, device rules, merge rules, requests |
| `docs/handoff/DEVICE_HANDOFFS.md` | The public board: who holds which number, and its state |
| `docs/devices/D<n>/ASSIGNMENT.md` | One device's tasks (`docs/ASSIGNMENT.md` for one device) |
| `docs/devices/D<n>/` | That device's own workflow files (boss/worker only) |
| `docs/ARCHITECTURE.md` | Components, contracts, pitfalls, risks |
| `docs/DECISIONS.md` | Decision log with rejected alternatives |
| `docs/COMMIT_RULES.md` | Commit format and branch rules |

## Architecture in one screen

See `docs/ARCHITECTURE.md` (components, which device builds each, contracts).

## Safety rules (apply to every session)

- Never commit personal or generated data: topologies you made, results, logs and profiles stay local in `data/` (only `data/README.md` and the `data/examples/` samples are tracked). See `docs/ARCHITECTURE.md`, "Repository layout".
- Never touch `main` or any branch other than this device's branch and the board branch (`review-fixes`), and never force-push.
- Live simulations need root: run them with `sudo`, clean up with `sudo mn -c` plus Mininet-WiFi's clean-up (the launcher's "Clean up now"). Never leave a simulation running at the end of a session.
- Do not store credentials (RADIUS secrets, WPA passwords, API keys) in tracked files; demo accounts are generated at run time or kept in local `data/`.

## Working conventions

- One command gates every change: `python3 -m unittest discover -s tests`.
- Library APIs are never written from memory. Read the docs for the pinned
  version first.
- Commits follow `docs/COMMIT_RULES.md`. Co-author credit is **off**: add no `Co-Authored-By` trailer and no generated-with line
  to any commit or pull request, for any model or tool.
