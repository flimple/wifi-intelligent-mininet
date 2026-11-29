# Conventions

How work on this repository is done. One branch is the product; there is no
device split any more.

## Branches

- The working branch is the product. Branch from it for larger changes and
  merge back; never force-push it and never rewrite merged history.
- Never commit straight to `main` without the user asking.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org):

```
<type>(<scope>): <summary in imperative mood, lower case, no full stop, max 72 chars>

<body: what changed and why, wrapped at 80. Optional for trivial changes.>
```

| Type | Use for |
|---|---|
| `feat` | new behaviour visible to the user or to another component |
| `fix` | bug fix |
| `refactor` | no behaviour change |
| `perf` | measurable performance change |
| `design` | visual assets, styling with no behaviour change |
| `docs` | documentation |
| `build` | build system, packaging, installer |
| `ci` | CI configuration |
| `chore` | anything else |

Scopes: `editor`, `viewer`, `launcher`, `runtime`, `simapi`, `builder`,
`authdb`, `routes`, `ai`, `checks`, `deps`, `docs`, `ui`.

**Co-author credit is off**: no `Co-Authored-By` trailer and no
generated-with line on any commit or pull request, for any model or tool.
The user is the only author.

## Before every commit

1. The changed Python files parse: `python3 -m py_compile <files>`.
2. What changed was tried: in the editor, or in a live simulation for
   anything that runs at simulation time (see the README, "Troubleshooting").
3. No secrets (RADIUS secrets, real passwords, API keys), no machine-specific
   absolute paths, no build output, no personal data.
4. No commented-out code and no leftover debug prints.

## Safety

- Personal and generated data stays local: topologies, results, logs,
  accounts and profiles live in `src/top/data/` and `src/top/libs/profile/`,
  which Git ignores entirely (the folders are made when first needed).
- Live simulations need root (`sudo`). A new simulation cleans up what
  earlier ones left behind; `sudo mn -c` does it by hand. Never leave a
  simulation running at the end of a session.
- Demo passwords and passphrases are saved in plain text in topology files:
  use demo values only. RADIUS secrets are never saved (only the name of
  the environment variable that holds one).
- Ubuntu and Arch are both supported: a change that touches packages,
  paths or services must work on both (`install_deps.sh`, the launcher's
  System check, `freeradius_layout()`).

## Library APIs

Library APIs (Mininet-WiFi, Open vSwitch, hostapd / wpa_supplicant, Tk,
Pillow, numpy) are never written from memory: read the docs or the installed
source of the version in use first.
