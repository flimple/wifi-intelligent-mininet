# Wi-Fi Intelligent Mininet: Project Guide

This guide explains what this repository is intended to do, what it can do today, and the concepts needed to work with it. It focuses on the project architecture and Mininet-WiFi topology runner rather than GUI/custom editing code.

## 1. What the project is

Wi-Fi Intelligent Mininet is intended to be a Linux-based Wi-Fi network simulation and experimentation project. Its planned scope combines:

- Mininet-WiFi network emulation
- Simulated stations, access points, hosts, and controllers
- Network topology and propagation experiments
- Data collection and analysis
- Future AI models for predicting poor service and high-traffic periods
- Future application components for device data and inter-process communication

The repository is currently at an early implementation stage. The working code is the topology runner in `src/top/main.py`; `src/ai/main.py` and `src/wifi/main.py` are currently empty placeholders.

Therefore, the database, day/night simulation, inter-process API, and trained AI capabilities described in the original README should be treated as planned features, not available features in this checkout.

## 2. Repository map

```text
.
├── install_deps.sh              # Ubuntu dependency/setup script
├── README.md                    # Short project description
├── PROJECT_GUIDE.md             # This guide
└── src
    ├── ai
    │   ├── main.py              # Placeholder for AI functionality
    │   └── models/              # Placeholder for trained models
    ├── wifi
    │   └── main.py              # Placeholder for Wi-Fi/application logic
    └── top
        ├── main.py              # Mininet-WiFi topology entry point
        ├── mininet-launcher    # Packaged ELF launcher
        ├── libs/
        │   ├── custom_gui.so    # Packaged Python/native GUI extension
        │   └── miniedit         # Packaged topology editor binary
        ├── addons/              # Reserved for topology extensions
        ├── security/            # Reserved for security-related code
        └── resources/           # GUI images/icons
```

The packaged binaries are platform-specific Linux x86-64 artifacts. They are not replacements for installing the Python and Mininet-WiFi dependencies.

## 3. How the implemented topology runner works

The main entry point is:

```bash
python3 src/top/main.py
```

The execution flow is:

1. Create a `Mininet_wifi` network object.
2. Look for `data/topology.json`.
3. If the file exists, construct the network from that JSON file.
4. Otherwise, construct the built-in demonstration topology.
5. Create and start `WifiGUI`.
6. Open the Mininet CLI.
7. When the CLI exits, stop the GUI and stop the network.

### Built-in demonstration topology

The fallback topology contains:

- `ap1` and `ap2`, two access points using SSID `lab`
- `sta1`, `sta2`, and `sta3`, three wireless stations
- `h1`, a wired host
- `c0`, an OpenFlow controller
- A wired link from `ap1` to `ap2`
- A wired link from `ap2` to `h1`
- A log-distance propagation model with exponent `3`

The stations and access points use 3D positions. This lets Mininet-WiFi calculate wireless range and propagation effects rather than treating the network as a purely abstract graph.

### JSON topology mode

When `data/topology.json` is present, `json_topology()` expects these top-level collections:

```json
{
  "stations": [
    {
      "name": "sta1",
      "params": {
        "range": 40,
        "ip": "10.0.0.1/8",
        "position": "20,40,0"
      }
    }
  ],
  "accessPoints": [
    {
      "name": "ap1",
      "params": {
        "ssid": "lab",
        "mode": "g",
        "channel": "1",
        "position": "30,50,0",
        "range": 40,
        "failMode": "secure"
      }
    }
  ],
  "controllers": [
    {
      "name": "c0",
      "params": {
        "position": "0,0,0"
      }
    }
  ],
  "start": {
    "ap1": ["c0"]
  }
}
```

The implementation uses the `start` mapping to decide which controllers start each access point.

The JSON path currently does not define station/AP links or arbitrary host objects. Those would need to be added to the code before they can be represented in the file format.

## 4. Capabilities

### Available now

- Start a Mininet-WiFi emulation network.
- Create access points, stations, hosts, and controllers.
- Configure station/AP nodes and build the network.
- Configure a log-distance wireless propagation model in the built-in topology.
- Connect access points and hosts with wired links.
- Use the Mininet CLI to inspect and interact with the running network.
- Load basic node definitions from JSON.
- Start the included GUI integration when its runtime dependencies are available.

### Not implemented in this checkout

- AI training or inference (`src/ai/main.py` is empty).
- Device sign-in database.
- Day/night or routine simulation.
- Traffic/service prediction.
- A documented multi-program API.
- A complete topology editor workflow.
- Automated measurements, optimization, or AP placement algorithms.

These are good extension points, but they should not be assumed to work until corresponding code, data formats, and tests are added.

## 5. Concepts to learn first

### Mininet and Mininet-WiFi

Mininet creates lightweight virtual network nodes on one Linux machine. Mininet-WiFi extends this model with wireless stations, access points, positions, ranges, channels, and propagation models.

Important object types in this project are:

- **Station:** a simulated wireless client.
- **Access point:** a simulated Wi-Fi AP with an SSID, mode, channel, and radio range.
- **Host:** a non-wireless network endpoint.
- **Controller:** an OpenFlow controller used to control switches/APs.
- **Link:** a connection between nodes.
- **Propagation model:** the rule used to estimate wireless signal behavior.

### Linux networking requirements

The emulator depends on Linux networking features, Open vSwitch, an OpenFlow controller, and Mininet-WiFi. The README also calls out the `mac80211_hwsim` kernel module, which provides simulated 802.11 radios.

This is not a normal cross-platform Python application. Ubuntu LTS is the most appropriate environment, and root privileges are normally required for network namespaces, virtual interfaces, and Open vSwitch operations.

### Network lifecycle

```text
create network
  -> add nodes
  -> configure Wi-Fi nodes
  -> add links
  -> build
  -> start controller/APs
  -> interact through CLI
  -> stop GUI and network
```

Topology objects must exist before `build()`, and controllers/APs must be started before traffic can be exercised.

## 6. Installation and first run

### Prerequisites

- Ubuntu, preferably an LTS release
- Python 3.8 or newer
- `sudo` access
- A working `mac80211_hwsim` module
- Internet access for package and Mininet-WiFi installation

### Install dependencies

From the repository root:

```bash
chmod +x install_deps.sh
./install_deps.sh
```

The script:

1. Updates APT metadata.
2. Installs Python build tools, Git, pip, Open vSwitch, and an OpenFlow controller.
3. Creates `/usr/bin/controller` as a link to `ovs-testcontroller`.
4. Clones Mininet-WiFi into `src/top/libs/mininet-wifi` if it is absent.
5. Runs Mininet-WiFi's installer with wireless, Open vSwitch, and OpenFlow support options.

Review the script before running it: it changes system packages and creates a system-level symlink.

### Run the topology

```bash
sudo python3 src/top/main.py
```

Use Mininet CLI commands to inspect the network:

```text
nodes
net
dump
pingall
sta1 iw dev
```

Exit the CLI with:

```text
exit
```

If a topology file is added, create `data/topology.json` before starting the runner. Otherwise, the built-in demonstration topology is used.

## 7. A practical learning path

1. Learn basic Linux networking: interfaces, bridges, namespaces, routes, and Open vSwitch.
2. Learn the Mininet CLI commands: `nodes`, `net`, `links`, `dump`, `pingall`, and running commands on a node.
3. Learn Mininet-WiFi concepts: stations, APs, channels, ranges, positions, association, and propagation models.
4. Run and modify only the built-in topology first.
5. Add a small JSON topology and verify each node with `nodes`, `net`, and `pingall`.
6. Add measurement collection before attempting AI.
7. Implement AI, database, and API features as separate modules with tests and documented data contracts.

## 8. Current limitations and cautions

- The project has no dependency lockfile or Python package manifest.
- Setup is performed through the shell script and system packages.
- The repository does not currently include `data/topology.json`.
- The GUI import depends on the packaged `custom_gui.so` and its compatible Python/runtime environment.
- The launcher and editor are binary files, so their source-level behavior is not documented by this repository.
- `json_topology()` assumes required JSON keys are present and does not provide user-friendly validation errors.
- The fallback topology and JSON topology do not expose exactly the same features.

## 9. Where to contribute next

The highest-value next steps are:

1. Add a validated topology schema and a sample `data/topology.json`.
2. Add a Python dependency manifest and reproducible setup instructions.
3. Separate topology construction, experiment execution, and cleanup into testable functions.
4. Add measurement/export code for throughput, latency, packet loss, signal strength, and association changes.
5. Define the data model and API before implementing the planned database and AI components.
6. Add smoke tests that validate topology creation without requiring a full interactive GUI session.
