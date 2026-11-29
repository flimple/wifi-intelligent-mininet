# Wi-Fi Intelligent Mininet

A Linux Wi-Fi network simulation project built on Mininet-WiFi: a topology editor (`src/top/libs/custom_edit.py`, compiled as `miniedit`), a live 3D viewer and the simulator runtime (`src/top/libs/custom_gui.py`), a launcher (`src/top/launcher.py`), enterprise Wi-Fi (WPA2 / WPA3, internal EAP or FreeRADIUS), VLANs, DHCP, roaming, measurements and AI tools (`src/ai/`).

One branch is the product; there is no device split.

## Doc map

| File | What it holds |
|---|---|
| `README.md` | The whole workflow: install, editor, simulate, viewer, recipes, troubleshooting |
| `guide.md` | How the parts fit together, repository map |
| `build/CONVENTIONS.md` | Commit format, safety rules, Ubuntu / Arch support |
| `build/docs/ARCHITECTURE.md` | Components, contracts, pitfalls |
| `build/docs/DECISIONS.md` | Decision log with rejected alternatives |
| `build/docs/ADDONS.md` | Writing add-ons against the simulator API |
| `build/docs/USER_GUIDE.pdf` | PDF user guide (made by `build/docs/make_guide.py`) |
| `build/docs/MININET_WIFI_*.md` | Mininet-WiFi command reference and manual network tests |
| `build/reports/AI-REPORT.md` | Latest AI planner report (office baseline) |

## Rules

- Follow `build/CONVENTIONS.md` for commits. Co-author credit is **off**: add no `Co-Authored-By` trailer and no generated-with line to any commit or pull request.
- Never commit personal or generated data (`src/top/data/`, `src/top/libs/profile/`).
- Live simulations need root; never leave one running at the end of a session.
- Changes must work on both Ubuntu and Arch.
