# Commit and branch rules

## Branches

Which branch a device works on is set in `docs/handoff/DEVICES.md`. Call it
the device's **base branch**: the branch setup ran on for one device, the
shared branch in shared mode, `device/D<n>` in branches mode.

- The base branch always passes `python3 -m unittest discover -s tests`.
- Only the merge reservation holder merges into the board branch (the branch
  setup ran on)
  (`docs/handoff/DEVICES.md`, "Merge rules"). On a one-device project the
  device itself does.
- Every commit carries `Device: D<n>` on a multi-device project.

### Inside a device using the boss/worker workflow

- Only that device's boss commits to the base branch: milestone merges and
  docs-only changes.
- One milestone = one milestone branch, `m/M<n>-<slug>` (`d<n>/m/M<n>-<slug>`
  on a multi-device project), created from the base branch by the boss.
- One task = one task branch from the milestone branch:
  `<type>/T-<id>-<short-slug>`, e.g. `feat/T-102-parser`.
- A finished task branch is merged into the milestone branch when its turn
  is closed (`docs/WORKFLOW.md`). Workers never merge into the base branch.
- At an accepted milestone the boss squash-merges the milestone branch into
  the base branch and tags it `M<n>` (`D<n>-M<n>` on a multi-device project).
- In shared mode milestone and task branches stay local; only the shared
  branch is pushed.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org):

```
<type>(<scope>): <summary in imperative mood, lower case, no full stop, max 72 chars>

<body: what changed and why, wrapped at 80. Optional for trivial changes.>

Task: T-<id>                (or the assignment task number)
Device: D<n>                (multi-device projects)
Role: <ROLE>                (boss/worker workflow only)
Initiative: yes            (only on a fix made beyond the brief)
Co-Authored-By: <the session's trailer>   (only while co-author credit is on)
```

| Type | Use for |
|---|---|
| `feat` | new behaviour visible to the user or to another component |
| `fix` | bug fix |
| `refactor` | no behaviour change |
| `perf` | measurable performance change |
| `test` | tests only |
| `design` | visual assets, tokens, styling with no behaviour change |
| `content` | lore, copy, dialogue, other written content |
| `docs` | documentation, plans, briefs, reports |
| `build` | build system, packaging |
| `ci` | CI configuration |
| `spike` | throwaway experiment under `spikes/` |
| `chore` | anything else |

Scopes: `editor`, `viewer`, `simapi`, `runtime`, `builder`, `authdb`, `routes`, `ai`, `checks`, `launcher`, `experiments`, `deps`, `docs`, `tc`.

## Co-author credit: off

Off unless the user asked for it. Recorded in `docs/handoff/DEVICES.md` and
applies to every device.

- **off** (default): commits and pull requests carry no `Co-Authored-By` trailer and
  no generated-with line, for any model or tool, including gateway models.
  The user is the only author. The `Task`, `Role` and `Initiative` trailers
  stay; `Role` names the role, never the model. This overrides any default
  attribution a session would add by itself. Claude is never listed as a
  co-author, collaborator or contributor anywhere in the repository.
- **on** (only if the user asked): every commit ends with the
  `Co-Authored-By` trailer the session supplies, and pull requests keep
  their generated-with line.

An initiative fix is always its own commit, type `fix`, with the
`Initiative: yes` trailer and the test in the same commit, so the boss can
keep or revert it alone.

## Before every commit

1. `python3 -m unittest discover -s tests` passes.
2. The diff contains only files the task owns (or, for an initiative commit,
   files allowed by the standing order in `docs/roles/WORKER.md`).
3. No secrets, no gateway keys, no machine-specific absolute paths, no build
   output.
4. No commented-out code and no leftover debug prints.

## Merging and reverting

- Never force-push main, a base branch or a milestone branch. Never rewrite merged history.
- The boss undoes rejected work on a milestone branch with `git revert`.
