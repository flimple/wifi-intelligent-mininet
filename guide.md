# Wi-Fi Intelligent Mininet: Project Guide

This guide explains what the repository does today, how its parts fit
together, and the concepts needed to work with it. For the whole workflow,
see [README.md](README.md); for step-by-step network checks, see
[build/docs/MININET_WIFI_MANUAL_TESTING.md](build/docs/MININET_WIFI_MANUAL_TESTING.md).

## 1. What the project is

A Linux Wi-Fi network simulation and experimentation project built on
Mininet-WiFi. It currently provides:

- A topology editor (draw APs, stations, hosts, switches, controllers,
  links, walls and floor plans) that saves JSON files Mininet-WiFi can run.
  It can also generate a random topology, auto-configure addresses and
  channels, check a network for problems before running it, and offers a
  command palette and mouse / touchpad / keyboard navigation.
- A live 3D viewer of a running network (drag devices, watch associations,
  RSSI, packets, walls and live configuration).
- A shared network builder plus startup connectivity diagnostics.
- An office scenario with walls, WPA2-Enterprise (FreeRADIUS), VLAN
  segmentation, DHCP, 802.11r roaming and roaming benchmarks.
- A measurement collector (RSSI, throughput, latency, loss to CSV) and a
  first poor-service classifier (`src/ai/main.py`).

Still planned, not implemented: a device database, day/night routines and
SDN routing beyond a learning switch. The simulator API (in
`src/top/libs/custom_gui.py`): a running simulation prints an id and a key, shows them in
the viewer's status line, and outside Python lists and controls it:

```python
from src.top.libs.custom_gui import connect, list_simulations
print(list_simulations())
sim = connect('<id>', '<key>')
sim.devices(); sim.set_position(station='sta1', x=20, y=15)
```

## 2. Repository map

```text
.
├── install_deps.sh                 # Ubuntu / Arch setup (packages + Mininet-WiFi)
├── README.md, guide.md
├── build/                          # editor build, docs (PDF guide, architecture,
│                                   #   add-ons, runbooks), conventions, reports
└── src
    ├── ai/main.py                  # poor-service classifier (scikit-learn)
    ├── wifi/sdn_controller.py      # Ryu OpenFlow 1.3 learning switch
    └── top
        ├── main.py                 # runner: the launcher's topology (else data/topology.json, resources/) -> network + viewer + CLI + API
        ├── data/                   # YOUR files, local only (Git ignores all but README):
        │                           #   topology.json, topologies/, results/, ai/, auth/, logs/
        ├── addons/                 # YOUR scripts run from the viewer (Tools > Add-ons)
        ├── launcher.py             # launcher window: Simulate / Open editor / System check
        ├── mininet-launcher        # launcher.py compiled (Nuitka)
        ├── resources/              # topology.json, office_baseline.json, images
        └── libs
            ├── custom_gui.py       # the simulator library (compiled as a library):
            │                       #   files, walls, routes, schema, auth database,
            │                       #   connectivity checks, run time (measures, heatmaps,
            │                       #   routines, VLANs / security / DHCP / firewalls),
            │                       #   simulator API (server + client), design system,
            │                       #   GPU view, tools + add-ons, live viewer (WifiGUI)
            ├── custom_edit.py      # the editor (standalone): file formats,
            │                       #   build_network(), editor windows, templates;
            │                       #   imports everything else from custom_gui
            └── miniedit            # custom_edit.py compiled (Nuitka, one file)
```

## 3. How the runner works

The easiest start is the launcher: `sudo python3 src/top/launcher.py` (or
`sudo src/top/mininet-launcher`). It runs the simulation hidden or in a
terminal, opens the editor, and its System check (F1) says what this
computer is missing.


```bash
sudo -E python3 src/top/main.py      # the topology chosen in the launcher
```

`main.py` has no options: the launcher chooses the topology (Topology >
Change..., saved in `profile/launcher.ini`, `[run] topology`), else it runs
`data/topology.json`, else the example in `resources/`.

1. Load the topology file (either JSON format saved by the editor).
2. `build_network()` checks the file, creates every node, link, controller
   and propagation setting, applies walls, starts the network and retries
   Wi-Fi association for declared open links. If anything fails, the
   half-built network is stopped before the error is shown.
3. Startup diagnostics report interfaces, addresses, cables, associations,
   pings, controllers and flow tables as PASS / FAIL / UNKNOWN / SKIP.
4. The viewer opens and the Mininet-WiFi CLI starts.
5. On `exit` (or an error), the viewer and the network are stopped.

Without a topology file, `main.py` builds a small built-in network (2 APs,
3 stations, 1 host, 1 controller).

The editor can also export a stand-alone script (File > Export, or):

```bash
python3 src/top/libs/custom_edit.py --export FILE.json out.py
```

An exported script needs `custom_gui.py` next to it for `--gui`.

## 4. Topology files

The editor saves two JSON schemas; both can be run and reopened.

- **normalized**: `params` are exactly the Mininet-WiFi keyword arguments
  (`net.addStation(name, **params)`), plus `links`, `start` (controllers of
  each AP / switch), `network` (wmediumd, interference, propagation),
  `walls`, `editor` (pictures) and `view` (camera).
- **custom**: the same content grouped by topic with every field present.

Keys the editor does not model (for example the optional `connectivity`
block that tunes the diagnostics) are kept when the editor saves.

Walls subtract their loss from the RSSI Mininet-WiFi computes, in tc mode
and in wmediumd SNR mode. wmediumd interference mode computes signals
itself and ignores walls; the editor warns about this. Dragging an unlocked
wall in the viewer moves it in the running simulation too.

## 5. Concepts to learn first

- **Station / access point / host / switch / controller / link**: the
  Mininet-WiFi object types used in every topology.
- **Association**: a station must join an AP with compatible radio and
  security settings and enough signal. A Wi-Fi link in the file is intent;
  `iw dev staX-wlan0 link` shows what actually happened.
- **Propagation model**: how signal falls with distance (log-distance with
  an exponent here), minus wall losses.
- **OVS bridges and OpenFlow**: APs and switches are Open vSwitch bridges.
  In `secure` fail mode they forward only what a controller installs; in
  `standalone` mode they act as learning switches.
- **Lifecycle**: add nodes, configure Wi-Fi, add links, build, start
  controllers and APs, use the CLI, stop.

Everything needs Linux, root, Open vSwitch and the `mac80211_hwsim` module.

## 6. Installation

```bash
./install_deps.sh                       # latest Mininet-WiFi
MININET_WIFI_REF=<commit> ./install_deps.sh   # a fixed Mininet-WiFi version
```

The script installs Open vSwitch, the test controller, Tkinter and Pillow,
measurement tools, the enterprise demo tools (hostapd, wpa_supplicant,
FreeRADIUS, dnsmasq, BusyBox) and scikit-learn, then clones and installs
Mininet-WiFi into `src/top/libs/mininet-wifi`. It can be run again safely.

## 7. Checking a change

Every simulation checks itself at start (the `[PASS]` / `[FAIL]` lines in
`src/top/data/logs/simulation.log`), and the editor's Network > Check network
lists what will not work. See the README, "Troubleshooting".

## 8. Current limitations

- `mininet-launcher` and `libs/miniedit` are compiled from `launcher.py` and
  `custom_edit.py` for x86-64 Linux with Python 3.14. Rebuild them with
  Nuitka after changing the sources (`build/editor/build_linux.sh` for the
  editor).
  `launcher.py` was recreated from the compiled program, because its
  original source was never committed.
- The Ryu controller is a learning switch (with flow expiry for roaming),
  not a routing or congestion-aware controller, and nothing starts it
  automatically.
- The viewer runs device actions from a background thread. It waits while a
  device's shell is busy, but long CLI commands can delay a drag or a live
  change until they finish.
- The classifier was trained on a small simulated dataset (84 rows, three
  network starts).
