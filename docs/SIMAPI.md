# Simulator API

A running simulation can be listed and controlled from any other program on
the same computer: an AI script, an add-on, a test. The program needs
neither root nor Mininet, and it works the same when the simulator is the
compiled launcher.

Everything lives in `src/top/libs/custom_gui.py`, the simulator library.
Its "contracts/simapi" section holds the exact signatures and value
formats; this page shows how to use them.

## Connect

Every simulation shows an **id** (8 hex characters) and a **key**
(24 characters):

- on the first line of the viewer's status panel;
- in the viewer's command palette (Ctrl+K), as "API: copy simulation id
  and key";
- in the terminal at start: `*** Simulator API: id … key …`.

```python
import sys
sys.path.insert(0, 'src/top/libs')          # from the repository root
import custom_gui as client

print(client.list_simulations())            # no key needed
sim = client.connect('1a2b3c4d', 'the-key-from-the-viewer')
print(sim.devices())
sim.set_position(station='sta1', x=20, y=15)
sim.close()
```

Rules:

- Arguments are passed by name (`station='sta1'`), never by position.
- A wrong key raises `client.ApiError` with code `-32001`.
- `list_simulations()` returns one entry per running simulation:
  `{"id", "name", "pid", "port", "started", "topology", "clock"}`.
- `python3 tests/live_simapi_demo.py KEY` calls every group below once on
  a running simulation.

### Using it outside the repository

Copy `src/top/libs/custom_gui.py` next to your program and
`import custom_gui`. It needs only the standard library to import: Tk,
OpenGL, Pillow and Mininet load only when the viewer or a simulation uses
them.

## Methods

Every method of the contract is available on `sim`.

### Devices and state

| Call | Returns |
|---|---|
| `devices()` | `{"stations", "aps", "switches", "hosts", "routers", "controllers"}`, each a list of names |
| `get_stats(device=)` | What the editor's Inspector shows, live: kind, position, interfaces, wireless settings, association or clients, IP lists, routine |
| `get_measures(device=, kinds=(), target=None, count=5)` | A list of `{"device", "kind", "time", "wall_time", "values"}` |
| `get_position(station=)` | `{"x", "y", "z"}`; works for any device |
| `set_position(station=, x=, y=, z=0)` | Where the device ended up: a walking station stops before a wall |

`get_measures` details:

- **kinds** come from `MEASURE_KINDS` in `custom_gui`: for example `rssi`,
  `ping`, `packet_loss`, `throughput`, `jitter` for a station, and
  `clients`, `channel`, `noise`, `airtime` for an AP.
- **Empty kinds** means every kind valid for that device type.
- **A kind that fails** comes back with `"values": None` and an `"error"`
  text; the other kinds are still returned.
- **target** is an IP address or a device name (the default is the
  gateway); **count** is the number of pings, or seconds of iperf.

### Network changes

Each of these ends with a refresh.

| Call | Does |
|---|---|
| `refresh_network()` | Stops ping, iperf and similar traffic running in any device, pauses routines while it checks, and disconnects stations whose AP is out of range. Returns `{"stopped", "problems", "fixed"}` |
| `force_connect(station=, ap=, ssid=None)` | Associates the station with that AP now. Refused if the AP is out of range. `True` when the radio reports the AP |
| `force_disconnect(station=)` | Disconnects the station. It stays off, also with WPA, until `force_connect` |
| `ban_ip(device=, ip=)` / `unban_ip` | Changes the ban list: traffic from or to that IP or network is dropped. Returns the whole list |
| `allow_ip(device=, ip=)` / `disallow_ip` | Changes the whitelist: when it is not empty, all other IP traffic is dropped (ARP and DHCP still pass) |
| `get_ip_list(device=, which='banned' \| 'allowed')` | The list |
| `set_channel(ap=, channel=)` | Switches to another channel of the same band; the AP's stations follow |
| `set_band(ap=, band='2.4' \| '5')` | Moves the AP to the least-used channel of that band; its stations follow |
| `run_commands(device=, commands=[...], timeout_s=30)` | Runs shell lines in the device, one output per line |

How bans and whitelists are applied:

- **APs and switches (Open vSwitch):** as OpenFlow rules.
- **Routers, hosts and stations:** as an iptables chain inside the device.

### Routines and the clock

| Call | Does |
|---|---|
| `create_routine(station=, waypoints=[...], play='start', speed_mps=1.2, plan=True, ...)` | Adds the station's routine, replacing any earlier one |
| `start_routine(station=None)` | Starts now. With no station: every routine except stations under `take_control` |
| `stop_routine(station=None)` | With no station: stops every routine. Returns the stations stopped |
| `get_routine(station=)` | The planned path, state, progress (0–1), laps and next start |
| `take_control(station=)` / `release_control` | While under control, only API calls move the station |
| `get_clock()` | `{"enabled", "time", "day", "phase", "speed"}` |
| `set_clock(time='HH:MM', speed=None)` | Turns the clock on and jumps to that time. Stops traffic and routines; routines tied to the clock are then scheduled again |

`create_routine` details:

- **waypoints**: each is `{"x", "y", "z"?, "pause_s"?, "at"?: "HH:MM"}`, or
  a plain `[x, y]`.
- **play**: `start`, `after` (with `after_s=`), `loop`, `clock` (with
  `start_at='HH:MM'` and optionally `repeat_days=True`), or `manual`.
- **plan=True** routes every leg around walls. If there is no wall-free
  path, the call fails with an error.

In the viewer, clicking a station draws its routine's path.

### Heatmaps and accounts

| Call | Does |
|---|---|
| `heatmap_load(data=, fmt='json', name=None)` | `data`: a heatmap dict (the contract's `Heatmap`), JSON text, CSV text (`x,y[,z],value[,radius]`), or a path to a `.json` / `.csv` file. Returns its name |
| `heatmap_enable(enabled=True, name=None)` | Shows or hides one heatmap, or all of them. Hidden heatmaps are not drawn |
| `heatmap_list()` / `heatmap_clear(name=None)` | Lists or removes heatmaps |
| `auth_reload()` | Re-reads the account database now (it is also read at every login) and returns the number of accounts |

## Errors

Every failure raises `client.ApiError`. Its `.code` tells you which one:

| Code | Meaning |
|---|---|
| `-32001` | Wrong key |
| `-32002` | No device with that name (or not of the kind the method needs) |
| `-32003` | This device has no such measurement or feature |
| `-32004` | The device's shell is running a command (for example in the Mininet CLI); try again |
| `-32000` | The call failed; the message says why |
| `-32601` / `-32602` | No such method / wrong arguments |

## Security

- **Local only:** the API listens on 127.0.0.1, never on the network.
- **The key is full control:** it can run commands as root inside the
  simulated devices (`run_commands`). Treat it like a password.
- **The key is never stored:** each simulation's registry file
  (`/tmp/wifi-intelligent-mininet/simulations/<id>.json`) holds only a
  SHA-256 of the key, and the file is deleted when the simulation stops.
