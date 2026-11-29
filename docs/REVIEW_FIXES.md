# Code review fixes on `local-work` (2026-11-28)

This document lists everything changed on the local branch `local-work`
after a full review of the code. `local-work` starts from `connectivity`,
which already contains all of `manual-test`. Nothing is committed yet, and
the `connectivity`, `manual-test` and `main` branches are unchanged.

## Summary

| Area | Result |
| --- | --- |
| Editor features restored | The newer editor (the source of the compiled `miniedit`) is merged back in with the connectivity work: command palette, navigation, auto-configure, random topology, network check, performance levels |
| Live tests | Run on this machine with Mininet-WiFi installed: smoke test (both modes), wall check, VLAN pilot, office runner, full enterprise regression, launcher Simulate. All pass (one known topology-data issue, below) |
| Bugs fixed | 14 groups (below), including the editor menu crash, leaked networks, data lost on save and walls that didn't move in the simulation |
| Viewer | Now has the editor's navigation, command palette, help, Settings tab and quality levels |
| Launcher | Source recreated as `src/top/launcher.py`; `miniedit` and `mininet-launcher` rebuilt from source |
| Speed | Viewer: 46% → 30% CPU while animating. Editor redraw: 1.06 s → 0.37 s for 20 redraws |
| Duplicate code | About 550 identical lines in the editor and viewer moved into 3 shared modules |
| Cleanup | 20 MB dead binary, a 5,104-line backup file, 2 empty stray files and 9 root-level CSVs removed or moved |
| Tests | 27 → 50. All pass. 12 new tests fail on the old code, which proves they detect the bugs |

## How the changes were checked

- **Unit tests:** `python3 -m unittest discover -s tests` runs 50 tests and all pass. The 23 new tests are in [tests/test_review_fixes.py](../tests/test_review_fixes.py). They replace Mininet-WiFi and Ryu with small fakes, so they need no root.
- **Old code:** the new tests were also run against the original code. 12 of them fail there, so they detect the bugs. The others check the success path, the new shared modules, or code that didn't exist before (viewer navigation, launcher).
- **Real windows:** a smoke test opened the real editor and viewer under Xvfb (a virtual display) and drove them: menus, the Inspector, adding devices, undo, hovering, the CLI, live config, theme switching, and the restored features. It reported 0 errors.
  - To make this possible, `python3-tk`, `python3-pil.imagetk` and `xvfb` were installed on this machine. `python3-dev` and `patchelf` were added later to build the binaries.
- **Static checks:** two scripted checks over every file, one for undefined global names and one for `self.<attr>` uses that are never defined in their class. Both are clean.
- **Live tests:** Mininet-WiFi was installed on this machine with `./install_deps.sh` (run by the user; it needed the fixes in #11). Everything below ran on real simulated radios, Open vSwitch and the real Mininet-WiFi — see "Live test results".

## Restored editor features (compiled `miniedit` source)

`~/Downloads/custom_edit.py` turned out to be byte-for-byte the editor from
commit `bd73861` ("Compiling", 2026-10-06), with Windows line endings. That
version is what the `libs/miniedit` binary was built from. Here's how it got
lost:

| Commit | What happened to `custom_edit.py` |
| --- | --- |
| `1d293d2` | 6,888-line editor (the common ancestor) |
| `bd73861` | Grew to 8,761 lines with many new features. The binary was built from this |
| `202e353` ("Editor build") | Source deleted, binary kept |
| `9f95a1e` (connectivity) | Re-added from the older `1d293d2` version, so the newer features were silently lost |

How it was put back:
1. A three-way merge: base `1d293d2`, one side the repo editor, the other side the Downloads editor.
   - No function had changed on both sides, so the merge was clean.
2. A second three-way merge applied today's fixes on top. It had 4 conflicts, resolved like this:
   - **Script export:** kept the new `repr()` literal and the editor's fallback for compiled builds.
   - **Shared UI block:** kept in `ui_common.py`. The only change on the Downloads side, `_app_dir()` (per-user `profile/` folder for compiled builds), moved there too.
   - **Canvas size cache:** both sides had added the same cache. Kept the Downloads version.
   - **Association cache:** both sides had added one. Kept the Downloads version, whose key covers more settings, and dropped mine.
3. `WALL_FUNCS_SRC` was regenerated from the new `walls.py`. This is the wall code the compiled editor copies into exported scripts. A test now keeps it in sync.

The restored features:
- A Network tab with auto-configure (unique IPs, non-overlapping channels), a random-topology generator and a network check.
- Mouse, touchpad and keyboard navigation, with an on-screen navigation pad.
- A command palette, context menus and a help window.
- Performance levels (auto, high, low), UI scale and automatic camera saving.

`~/Downloads/custom_edit.py` itself was left untouched.

The Downloads editor says its navigation, palette and performance code is
"same code in custom_edit.py and custom_gui.py", but the viewer source for
that version was never committed. That code now lives in `ui_common.py` and
both programs use it (next section).

## Viewer: navigation, palette and quality levels (ported)

The shared section of the restored editor (about 660 lines) moved into
[ui_common.py](../src/top/libs/ui_common.py). The viewer
([custom_gui.py](../src/top/libs/custom_gui.py)) now uses it the same way the
editor does:

| Feature | In the viewer |
| --- | --- |
| Navigation | Mouse or touchpad mode, wheel / two-finger scroll, Ctrl+scroll or pinch zoom, Shift+drag on empty space pans, arrow keys pan, Shift+arrows rotate and tilt, + / - zoom, Home fits |
| On-screen camera pad | Bottom right; hold a button to repeat |
| Context menu | Right-click, two-finger tap, press and hold (touchpad mode), or the Menu key / Shift+F10. On a device: go to, details, associate, disconnect, live config, terminal. On empty space: views, devices list, CLI |
| Command palette | Ctrl+K: every view, show option, setting, camera action and "Go to" for each device |
| Help | F1: the shared controls list plus the viewer's own keys |
| Settings tab | Navigation mode, on-screen buttons, quality (auto / high / balanced / low), frame time, UI size, camera memory |
| Quality levels | Sphere detail, ring segments, ripple count, packet dots and frame rate (30 / 20 / 12 fps) follow the level; "auto" lowers it when frames get slow |
| Camera memory | Off by default: when on, the camera is saved into the topology file's `view.last` (same owner), so the viewer and the editor reopen where you left |

Settings are kept in `profile/gui.ini` under the same names the editor uses.
The editor itself is unchanged; it now imports this code instead of holding
its own copy.

## Launcher recreated, binaries rebuilt

**Launcher.** The source of `mininet-launcher` (`launcher.py`) was never in
the repository and isn't on this machine. The compiled program still holds
its docstring, menu labels, messages, method names, colours, terminal list,
NetworkManager config and System check texts. From those, the launcher was
recreated as [src/top/launcher.py](../src/top/launcher.py) with the same
behaviour:

- One window with two cards: **Simulate (S)** runs `main.py`, **Open editor (E)** runs `libs/miniedit`, or `libs/custom_edit.py` when the binary is missing.
- Hidden terminal (default): the simulation runs in the background with its CLI on a pipe and its output in `profile/simulation.log`. Options > Simulation output shows the log live and sends CLI commands. Closing the viewer stops the simulation.
- Hidden terminal off: a terminal window. As root it uses xterm or konsole; otherwise gnome-terminal or ptyxis runs as your user and `sudo` asks for the password there.
- Options: dark mode (follows the editor until set), hidden terminal, stop NetworkManager during simulations, `mn -c` before each run, Simulation output, Stop the simulation, Clean up now, Start NetworkManager again. Saved in `profile/launcher.ini`.
- System check (F1): root, Mininet-WiFi, Pillow, Open vSwitch, hostapd, iw, xterm, iperf3, controller, OVS service, a test controller holding port 6653, `mac80211_hwsim`, rfkill, NetworkManager, leftover interfaces. Each problem comes with its fix, plus buttons to fix NetworkManager and clean up.

`launcher.py` was removed from `.gitignore` so it can be committed.

The original's exact terminal arguments and icon drawing coordinates weren't
recoverable from the binary. Those were rewritten to match the screenshots
and each terminal's documented options.

**Binaries.** Both programs were rebuilt with Nuitka 4.4 as one-file
programs. Nuitka ran in a throwaway virtual environment in the scratchpad.

| Binary | Built from | Checked |
| --- | --- | --- |
| `src/top/libs/miniedit` | the merged `custom_edit.py` (with `walls.py`, `ui_common.py`, `fsutil.py`, `connectivity.py`) | `--export` writes the fixed script (`finally`, wall registry); the window opens with the Network and Settings tabs and the camera pad |
| `src/top/mininet-launcher` | the recreated `launcher.py` | the window opens from any folder; Simulate was run live (see "Live test results") |

Both binaries are built for this machine: x86-64 Linux, Python 3.14.

## Bug fixes

### 1. Editor: Devices-list right-click menu crashed

The menu crashed for every device except controllers, because of the typo
`self.self._menu(m)` in three places. As a result, "Connect via Wi-Fi",
"Add wired link", "Remove link", "Copy configuration", "Duplicate", "Lock" and
"Delete" couldn't be reached from the Devices list.

The typo is fixed, and the "Copy configuration to" submenu now uses the
themed menu like the others. Covered by a real-Tk test.

### 2. A failed build left the network running

Before, if `build_network()` failed partway, the radios, OVS bridges and
processes stayed up until someone ran `sudo mn -c`.

Now in [custom_edit.py](../src/top/libs/custom_edit.py):
- Unknown node classes, links to undefined nodes, unknown link types and bad controller start lists are rejected **before** anything is created, with a clear message.
- A failure during the build stops the half-built network, then passes the error on.
- Walls are always re-applied, so an empty list removes walls left over from an earlier network.
- `run_topology()` (`--run`) and exported scripts stop the network in a `finally` block, so a crash in the CLI or viewer no longer leaks it.
- The dead `wifi_gui` import fallbacks are gone.

### 3. The editor lost data when it saved

Before:
- Saving dropped top-level keys it doesn't model, such as the `connectivity` block. It also dropped unknown `network` / `mininet_wifi` settings and other `editor` sections.
- Every save rewrote `created`, so Git showed the file as changed even when nothing else was.
- Autosave rewrites the open file every 2 minutes, so this could happen without you saving.

Now:
- Unmodelled keys are kept in the document (`doc['meta']`) and written back, in both the normalized and custom formats.
- `created` keeps its original value.
- A file with no `wmediumd` / `interference` keys now loads as "off", matching what the builder does. Before, the editor loaded such a file as interference mode, so saving switched it into a mode where walls are ignored.

### 4. Dragging a wall in the viewer didn't change the simulated signal

The viewer's docstring promised that it did.

Now:
- The walls in effect live in one registry: `PropagationModel.project_walls`, in [walls.py](../src/top/libs/walls.py). It's shared by the builder, the viewer and exported scripts.
- A wall drag updates the matching applied wall, then calls `configLinks()` on every station so RSSI is recalculated.
- `apply_walls([])` now really removes the walls.

### 5. Ryu controller dropped traffic to roaming stations

[sdn_controller.py](../src/wifi/sdn_controller.py) used to install flows that never expired. Now:
- Learned flows expire: `idle_timeout` is 30 s and `hard_timeout` is 300 s.
- When a known MAC appears on a new port, the flows still pointing to its old port are deleted immediately.

### 6. Viewer live config changed the subnet

Before, an IP typed without `/n` was applied as `/8`, and the field showed
the IP without its mask. Now the interface's current prefix is kept, and the
field shows `ip/prefix`.

### 7. Export to `.py` corrupted text values

`true`, `false` and `null` were replaced anywhere in the text. A wall named
`untrue`, or a path like `/home/null/plan.png`, came out changed.

Now `WALLS` and `PICTURES` are written with `pprint.pformat()` (Python
literals), and the generated `topology()` stops the network in `finally`.

### 8. Connectivity diagnostics ran out of time

Up to 64 sequential pings of about 1 s each used up the 20 s budget. The
controller and flow-table checks then reported UNKNOWN on exactly the broken
networks.

Now in [connectivity.py](../src/top/libs/connectivity.py):
- Up to 8 probes run in parallel. Each runs in its own process, never through the node's shell.
- Results are still reported in pair order.
- Each node is pinged at its configured IP when present, instead of whichever IPv4 address comes first.

### 9. Viewer threading

- The viewer ran node commands (association, `tc`, moves, wall re-linking) from its background thread. If the CLI was running a command on that node at the same time, the outputs mixed or hung.
  - Now it checks Mininet's `node.waiting` flag first. Busy moves and wall updates are queued and retried; other actions show "try again when the CLI is idle".
  - This prevents the collision but doesn't add real locking to Mininet.
- The viewer's built-in CLI used to redirect `sys.stdout` for the whole process. Now only its own thread's output goes to the window.
- One failing request no longer drops the rest of the queue. The error is shown as a notice.
- The details window's refresh timer is cancelled when the window closes. This removes the "invalid command name" errors on exit.

### 10. Scripts and setup

- **Enterprise demo `pingall`:** no longer crashes on a node without an address. It prints `?` instead.
- **[check_wall_effect.py](../src/top/check_wall_effect.py):** looks up `h1` by name instead of assuming `hosts[0]`.
- **[check_segmentation.py](../src/top/check_segmentation.py):** enterprise mode without a RADIUS host now raises a clear error.
- **[install_deps.sh](../install_deps.sh)** (rewritten):
  - Stops at the first error and works from any folder.
  - Never prompts, and is safe to run again.
  - Removed the non-existent `openflow-controller` package.
  - Installs what the demos actually need: Tkinter, Pillow, xterm, iperf3, tcpdump, hostapd, wpa_supplicant, FreeRADIUS (system service disabled), `dnsmasq-base`, `busybox-static` and scikit-learn.
  - `MININET_WIFI_REF=<commit>` installs a fixed Mininet-WiFi version.
- **Files owned by root:** under `sudo`, saved topologies, views, presets, profile files, preferences, collector CSVs and benchmark output used to become root-owned. They now keep the original owner, or go to the user who ran `sudo`. This is the new [fsutil.py](../src/top/libs/fsutil.py).

### 11. `install_deps.sh` stopped on Ubuntu 26.04

Found while installing Mininet-WiFi on this machine:
- Mininet-WiFi's own installer runs `pip install "numpy<2" ... requests`. Ubuntu 26.04 ships numpy 2 and certifi as apt packages, pip can't remove them ("no RECORD file") and the install stopped. The script now patches that one line after cloning: no numpy pin (Mininet-WiFi uses nothing numpy 2 removed; it runs on numpy 2.5.5 here), pillow and requests come from apt, and `--ignore-installed` makes pip install next to the apt packages instead of removing them.
- `sudo` drops `DEBIAN_FRONTEND`, so apt still asked whether to run an iperf3 daemon. The variable is now passed through `sudo env`, and the iperf3 question is pre-answered "no".

### 12. Controllers looked disconnected at startup

On the default topology the startup diagnostics reported every AP and the
switch as not connected to `c0`. The controller was fine: the APs were started
before it listened, failed their first attempt, and Open vSwitch backed off
(1, 2, 4, 8 s) so they connected only about 15 s later.

`build_network()` (and `main.py`'s built-in topology) now waits until each
started controller accepts connections, up to 5 s, before starting the APs and
switches (`wait_for_controllers`). The diagnostics also give an expected
controller up to 10 s, within their budget, before reporting FAIL. Live result:
all five controller checks pass.

### 13. Clean-up missed Wi-Fi leftovers

`mn -c` is Mininet's clean-up. It leaves hostapd, wmediumd, the simulated
radios and their interfaces behind (15 interfaces after a killed run). The
launcher's "Clean up now" and "Clean up before each simulation" now also run
Mininet-WiFi's clean-up (`Cleanup.cleanup_wifi()`). Live result: 15 leftover
interfaces → 0.

### 14. A station that started out of range never connected, even after moving

Mininet-WiFi's `iw_connect` sends a bare `iw connect` (no scan, no frequency).
In wmediumd interference mode that fails silently, and Mininet-WiFi records
the station as associated anyway, so later moves never retry. In the default
topology, `sta1` (out of range of `ap3` at startup) stayed disconnected
wherever it was moved.

When the network is built, `iw_connect` is now replaced
(`install_wifi_fixes`). The replacement scans the AP's frequency, connects to
its BSSID, retries while the radio is busy, and records the association only
when `iw ... link` confirms it. A failed join is no longer recorded, so the
next move tries again. Live result: after `sta1.setPosition(...)` into range
(or a drag in the viewer), `sta1` joins the first AP in range (`ap1`) and
pings `h1` 3/3. The smoke tests (both modes) and the office topology still
pass all checks.

## Live test results

Run on this machine (Ubuntu 26.04, kernel 7.0, Python 3.14, Mininet-WiFi
2.7 at `90c2d1df`, numpy 2.5.5) after `./install_deps.sh`:

| Test | Result |
| --- | --- |
| `sudo python3 tests/live_network_smoke.py` | PASS: interfaces, carrier, association, OVS ports, routes, ARP, pings both ways, startup diagnostics |
| `... --interference` (wmediumd interference mode) | PASS, same checks |
| `check_wall_effect.py` (new wall registry) | 0 dB: −54 dBm, 8 dB: −62 dBm, 8 dB: −62 dBm, 0 dB: −54 dBm; 0% ping loss. Same as the published results |
| `check_segmentation.py` (VLAN pilot) | PASS: staff reaches the server, guest reaches the WAN, guest blocked from staff and server |
| `main.py --topology resources/office_baseline.json` with the viewer | 3/3 associations, 12/12 parallel startup pings (reported in order), `pingall` 12/12, clean exit, no leftovers |
| `check_enterprise.py --office` (full regression) | PASS: 10 stations, WPA2-Enterprise via FreeRADIUS, DHCP on VLANs 10/20/40, admin to all 6 AP management addresses and the switch, guest isolation, every wrong-password and wrong-SSID rejection |
| Launcher, Simulate hidden (+ clean-up first) | Started `main.py`, CLI commands through the pipe work, Stop the simulation ends it ("main.py finished.") |
| Launcher, Simulate in a terminal | Starts in xterm as root |
| Launcher, Clean up now | 15 leftover interfaces → 0 |
| `main.py` (default `topology.json`) | All controller checks PASS after #12. At startup `sta1` doesn't associate: it sits about 45 m from its declared AP `ap3`, whose range is 40 m (topology data, noted in `WIFI_STARTUP_ASSOCIATION.md`, left as designed). Moving it into range connects it (#14) |

## Optimizations

| Change | Measured effect |
| --- | --- |
| Viewer: only animated layers redraw each frame | **46% → 30% CPU** while animating. Office plus 20 stations with packets, 3 runs each, viewer process CPU time. It was 28% before the navigation port; the high quality level now animates at 30 fps instead of 25 |
| Viewer: radio-wave wall losses computed once per full redraw | Included above |
| Viewer: packet-rate-only updates don't trigger a full redraw | Included above |
| Editor: restored performance work, plus cached canvas size | **1.06 s → 0.37 s** for 20 redraws of a 43-station office (profiled) |
| Diagnostics: parallel pings | A full 64-pair sweep with failures takes about 8 s instead of exhausting the 20 s budget |

How the viewer's layered drawing works: a full redraw draws everything, as
before. It also leaves an invisible anchor item where each animated layer
sits in the stacking order. The animated layers are the ripples, radio waves,
packets and tooltip. Each animation frame deletes and redraws only those
layers, then puts them back at their anchors. A test checks that the layer
order after animation frames matches a full redraw.

The biggest editor cost was `project()` asking Tk for the canvas size: two
round trips for every drawn point, about 200,000 calls per 20 redraws. The
size is now cached and updated on resize. The restored editor had already
added the same fix, plus redraw coalescing and quality levels.

## Duplicate code removed

The editor and the viewer each had their own copy of the following. They now
import it from three shared modules:

- [walls.py](../src/top/libs/walls.py): wall geometry, losses and the wall hook (`apply_walls`, `update_active_wall`).
- [ui_common.py](../src/top/libs/ui_common.py): themes, preferences, `Properties`, the ribbon, the device tree, picture adjustments, icons and drawing helpers. Tkinter and Pillow load only when used.
- [fsutil.py](../src/top/libs/fsutil.py): atomic writes that keep the file owner.

| File | Before | After |
| --- | ---: | ---: |
| `custom_gui.py` | 3,812 lines | 3,502 lines |
| `custom_edit.py` | 7,006 lines | 7,495 lines |

Both files now also share the navigation code (`ui_common.py`, 1,377 lines).
`custom_edit.py` grew only because of the restored features. The two
identical copies of the wall math and UI toolkit could no longer drift apart.
The only behaviour difference: car wheels are now always drawn dark. The
editor used the text colour, which turned them white in dark mode.

Exported scripts that use `--gui` need `custom_gui.py`, `walls.py`,
`ui_common.py` and `fsutil.py` next to them. The generated script says so.

## Cleanup

| Removed or moved | Why |
| --- | --- |
| `src/top/libs/custom_gui.so.disabled` (20 MB) | Dead: the viewer runs from `custom_gui.py`. Still in Git history |
| `src/top/libs/custom_edit.py.before-recovery-437c4bd4655c.bak` (5,104 lines) | An older editor (`wifi_edit.py`) superseded twice |
| `exit`, `xterm` (empty files at the repo root) | Created by mistyped shell commands in `818012f` |
| 9 CSVs at the repo root → [src/top/data/results/](../src/top/data/results/) | Results kept together. The reproduce commands in PROJECT_PROGRESS were updated |
| `.gitignore` | Also ignores `*.tmp`, `*.bak`, default collector output and `roaming-*/` benchmark folders |

Docs updated:
- [guide.md](../guide.md): rewritten for the current code. The old version described a `main.py`, `data/topology.json` and `.so` viewer that no longer exist.
- [README.md](../README.md): features split into implemented and planned. Removed the SQL and Pandas badges, since neither is used.
- [CURRENT_PROJECT_CAPABILITIES_AUDIT.md](CURRENT_PROJECT_CAPABILITIES_AUDIT.md): marked as a historical snapshot.
- [NETWORK_CONNECTIVITY_IMPLEMENTATION.md](NETWORK_CONNECTIVITY_IMPLEMENTATION.md): corrected its association, ping and cleanup statements.
- [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md): new result paths. Benchmark output no longer needs `sudo cat`.

## Kept on purpose

- The editor's autosave still writes to the open file every 2 minutes, as documented. Since fix #3 it no longer loses data or changes the timestamp.
- Mininet-WiFi still installs the latest version by default. Set `MININET_WIFI_REF` to pin one; a known-good commit wasn't chosen without a live test.

## Open items

1. Rebuild `miniedit` and `mininet-launcher` whenever their sources change. Command lines: `python3 -m nuitka --onefile --enable-plugin=tk-inter --nofollow-import-to=mininet,mn_wifi --output-filename=miniedit custom_edit.py` (in `src/top/libs`) and `python3 -m nuitka --onefile --enable-plugin=tk-inter --output-filename=mininet-launcher launcher.py` (in `src/top`).

## Files changed

| Status | Files |
| --- | --- |
| New | `src/top/launcher.py`, `src/top/libs/walls.py`, `src/top/libs/ui_common.py`, `src/top/libs/fsutil.py`, `tests/test_review_fixes.py`, `docs/REVIEW_FIXES.md`, `src/top/data/results/*.csv` (moved) |
| Rebuilt | `src/top/libs/miniedit`, `src/top/mininet-launcher` |
| Changed | `src/top/main.py`, `src/top/libs/custom_edit.py`, `src/top/libs/custom_gui.py`, `src/top/libs/connectivity.py`, `src/wifi/sdn_controller.py`, `src/top/collect_wifi.py`, `src/top/benchmark_roaming.py`, `src/top/check_enterprise.py`, `src/top/check_segmentation.py`, `src/top/check_wall_effect.py`, `install_deps.sh`, `.gitignore`, `README.md`, `guide.md`, `docs/CURRENT_PROJECT_CAPABILITIES_AUDIT.md`, `docs/NETWORK_CONNECTIVITY_IMPLEMENTATION.md`, `docs/PROJECT_PROGRESS.md` |
| Removed | `src/top/libs/custom_gui.so.disabled`, `src/top/libs/custom_edit.py.before-recovery-437c4bd4655c.bak`, `exit`, `xterm`, the 9 root-level CSVs (moved) |

## How to verify

```bash
python3 -m unittest discover -s tests                 # 50 tests, no root
python3 src/top/libs/custom_edit.py src/top/resources/office_baseline.json
sudo python3 tests/live_network_smoke.py              # on the Mininet-WiFi host
sudo -E python3 src/top/main.py --topology src/top/resources/office_baseline.json
```

In the editor, right-click a station in the Devices list (D) to check fix
#1. Try Network > Random topology and Auto-configure for the restored
features. In the running viewer, drag an unlocked wall between a station and
its AP: the station's RSSI label should change. Also try Ctrl+K, F1, the
camera pad and the Settings tab. Start everything from the launcher with
`sudo python3 src/top/launcher.py` (or `sudo src/top/mininet-launcher`).
