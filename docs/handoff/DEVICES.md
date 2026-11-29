Workflow layout: 3
Devices: 2
Mode: branches
Board branch: review-fixes
Device branch: device/D<n>
Merger device: 778da479
Merge state: open
Setup: in progress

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
| Collaboration mode | <single: one device, no device rules / shared: every device commits to one branch / branches: one branch per device, merged at the end (always, when a file is split)> |
| Sync | <commits (default): push at the end of each task; others read commits (`board.sh feed`) / live: push every commit at once and keep the board note on the current task> |
| Working branch | <shared: `<shared branch>` (the board branch unless named otherwise) / branches: the `Device branch` pattern, one per device, cut from the board branch / single: the board branch> |
| Remote | `<origin url>` (<private GitHub repo / local bare repo for devices on one computer>) |
| Check command | `<check command>` |
| Workflow (one device only) | <none (default) / boss-worker>. With several devices each board row says it |
| Co-author credit | <off (default): no model or tool is credited / on: the user asked for it> |
| Decided on | <YYYY-MM-DD>, by the user in the first prompt / when asked |

## Devices and their assignments

| Device | Assignment | Owns | Branch |
|---|---|---|---|
| D1 | `docs/devices/D1/ASSIGNMENT.md` — <one line> | `<paths>` | `<branch>` |
| D2 | `docs/devices/D2/ASSIGNMENT.md` — <one line> | `<paths>` | `<branch>` |

Owned paths never overlap. A path not listed for any device is **shared**
and belongs to the merger: `CLAUDE.md`, `docs/` outside `docs/devices/`,
`.gitignore`, `.claude/`, `tools/tc/`, dependency manifests and lockfiles,
build and CI config, and <project-specific shared paths>.

## Split files

Files several devices work in. Each device edits only between its own
markers; the markers and every line outside a region are the merger's.
`tools/tc/regions.sh list <file>` shows the regions.

| File | Regions (key → device) | Why it is split |
|---|---|---|
| `<path>` | `D1.<name>` → D1, `D2.<name>` → D2 | <one line> |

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
| <name> | `<path>` | D<n> | D<m> |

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

<!-- shared mode only -->
### Shared mode: everyone on `<shared branch>`

Not available when a file is split: one working branch cannot hold two
devices' unmerged edits of one file.

- `git pull --rebase` before starting each task and before every push.
  Push after every commit that passes the check command, so the others see
  it quickly.
- A rebase that conflicts means two devices touched one path: `git rebase
  --abort`, set your row to `blocked` with the paths, and stop. The merger
  decides who owns the path.
- If the check command fails after a pull because of another device's code,
  do not fix it. Note the failing command in your row and tell the user;
  keep working on parts that do not depend on it, but do not push until the
  branch is green again.
- A device using the boss/worker workflow keeps its milestone and task
  branches local and pushes only `<shared branch>`.

<!-- branches mode only -->
### Branches mode: one branch per device

- Work on `device/D<n>` only. Create it from the board branch at the setup
  commit, push it with `-u` on the first push.
- To pick up a change the merger made on the board branch (a contract fix,
  a shared file), `git merge origin/<board branch>` into your branch.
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
| Merge into | `<board branch>` |
| Order | <D1, D2, ...: providers of contracts first, then the rest by least risk> |
| Merge type | branches: `git merge --no-ff origin/<device branch>`, one merge commit per device, in the order above. Shared: `git merge --no-ff <shared branch>` once, after every device is done (if the shared branch is `<board branch>` itself, there is nothing to merge: the holder runs the final checks, tags, and marks every device merged) |
| Before each merge | `git pull --ff-only` on `<board branch>`: board updates from other devices land on it during the merge |
| After each merge | the check command. Passes: push, then `board.sh merged <n>`. A rejected push means a board update landed: `git pull --rebase=merges`, check again, push. Fails: `git reset --hard ORIG_HEAD` (that merge was never pushed), then `board.sh reopen <n> "<failing command and output>"` |
| Split files | before merging D<n>: `regions.sh check <file> <n> origin/device/D<n>` (fails: reopen). After `git merge`, conflict or not: `regions.sh compose <file> <n>`, `git add <file>`. Conflicts in split files are expected and resolved only this way |
| Conflicts | in shared paths: the reservation holder resolves them. In a device's owned paths: abort, `board.sh reopen <n>` with the paths; that device merges `origin/<board branch>` into its branch, resolves, and marks done again |
| When all are merged | the full check command, the product run once end to end, push, tag `<tag>`, `board.sh merge-finish` |
| Device branches afterwards | kept. Deleted only if the user asks |

## Decisions made for the user

Filled only when the user asked the merger to decide (autopilot). One row
per decision, so anyone can see what was chosen and why.

| Decision | Chosen | Why |
|---|---|---|
| <e.g. Mode> | <branches> | <one line> |

## Requests to the merger

Any device may add a row here through a normal commit on the board branch
(pull, add the row, push; retry on rejection). Only the merger changes the
Answer column.

| Date | From | Needs | Answer |
|---|---|---|---|

## Changes

| Date | Change | By |
|---|---|---|
| <YYYY-MM-DD> | Split into <n> devices, mode <mode> | merger (<device id>) |
