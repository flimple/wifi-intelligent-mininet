"""Contract: the simulator as a library (external control API).

Implemented by D1 in src/top/libs/simapi/ (server inside the simulation
process, client for outside modules). Used by D2 (AI, checks) and by any
outside program, also when the simulator runs as a compiled binary: the
client talks to the running simulation over a local socket, so it never needs
the simulator's code.

Discovery and access:
- Each running simulation has an id (8 hex chars) and an access key (24 url-safe
  chars). Both are shown in the viewer's status panel and printed at startup.
- list_simulations() needs no key; every other call needs the matching key.
- Registry: one JSON file per running simulation in REGISTRY_DIR, holding
  id, name, pid, host, port, started, topology, and a SHA-256 of the key
  (never the key itself). Removed when the simulation stops.
- Transport: newline-delimited JSON-RPC 2.0 over TCP on 127.0.0.1.
  Request {"jsonrpc":"2.0","id":n,"method":m,"params":{...},"key":k}.
  Errors use the codes below.

Every call that changes the network (force_connect, force_disconnect,
ban/allow, set_channel, set_band, apply_vlan...) triggers refresh_network()
before returning, as the user asked.

Measurement dictionaries are documented on get_measures(); they always carry
"device", "kind", "time" (sim clock), "wall_time" (epoch) and "values".
"""
from typing import Any, Dict, List, Optional, Protocol, Sequence, TypedDict

REGISTRY_DIR = '/tmp/wifi-intelligent-mininet/simulations'   # world-readable dir, files 0644
DEFAULT_PORT_RANGE = (47800, 47899)

# JSON-RPC error codes
E_BAD_KEY = -32001
E_NO_DEVICE = -32002
E_NOT_SUPPORTED = -32003
E_BUSY = -32004          # the node's shell is running a command; retry


class SimulationInfo(TypedDict):
    id: str
    name: str
    pid: int
    port: int
    started: float                  # epoch seconds
    topology: str                   # path of the topology file
    clock: Optional[str]            # "HH:MM:SS" when day/night is on


class Position(TypedDict):
    x: float
    y: float
    z: float


# ---------------------------------------------------------- measures ----
MEASURE_KINDS = {
    # device kind -> measurement kinds get_measures() accepts for it
    'station': ('rssi', 'association', 'bitrate', 'ping', 'packet_loss',
                'throughput', 'jitter', 'retries', 'position', 'ip',
                'interfaces', 'traffic'),
    'ap': ('clients', 'channel', 'txpower', 'noise', 'airtime', 'traffic',
           'retries', 'controller', 'flows', 'interfaces', 'position'),
    'switch': ('ports', 'flows', 'controller', 'traffic', 'interfaces'),
    'host': ('ping', 'packet_loss', 'throughput', 'jitter', 'ip',
             'interfaces', 'traffic', 'services'),
    'router': ('routes', 'interfaces', 'traffic', 'firewall', 'dhcp_leases',
               'ping'),
    'controller': ('connections', 'flows'),
}
# values per kind (all numbers are floats unless said otherwise):
#   rssi:         {"dbm": -54.0, "ap": "ap1", "bssid": "02:..", "freq_mhz": 2412}
#   association:  {"ap": "ap1" | None, "ssid": str, "bssid": str, "since": float}
#   bitrate:      {"tx_mbps": 54.0, "rx_mbps": 54.0}
#   ping:         {"target": ip, "sent": int, "received": int, "avg_ms": float, "min_ms": float, "max_ms": float}
#   packet_loss:  {"target": ip, "pct": 0.0}
#   throughput:   {"target": ip, "tcp_mbps": float, "duration_s": float}
#   jitter:       {"target": ip, "ms": float}             (UDP iperf3)
#   retries:      {"tx_retries": int, "tx_failed": int}
#   position:     Position
#   ip:           {"<intf>": "a.b.c.d/nn"}
#   interfaces:   {"<intf>": {"up": bool, "mac": str, "rx_bytes": int, "tx_bytes": int}}
#   traffic:      {"rx_bps": float, "tx_bps": float, "rx_pps": float, "tx_pps": float}
#   clients:      {"count": int, "stations": [names]}
#   channel:      {"channel": int, "freq_mhz": int, "band": "2.4" | "5" | "6"}
#   txpower:      {"dbm": float}
#   noise:        {"dbm": float}
#   airtime:      {"busy_pct": float}
#   controller:   {"targets": [str], "connected": bool}
#   flows:        {"count": int, "rules": [str]}
#   ports:        {"<port>": {"vlan": ..., "rx_bytes": int, "tx_bytes": int}}
#   routes:       {"lines": [str]}
#   firewall:     {"default": str, "rules": [...], "banned": [ip], "allowed": [ip]}
#   dhcp_leases:  {"leases": [{"mac": str, "ip": str, "host": str, "expires": float}]}
#   services:     {"listening": [port]}
#   connections:  {"switches": [names]}


class Measure(TypedDict):
    device: str
    kind: str
    time: Optional[str]             # sim clock, if day/night is on
    wall_time: float
    values: Dict[str, Any]


# --------------------------------------------------------------- API ----
class Simulation(Protocol):
    """What an outside module gets from connect(sim_id, key)."""

    info: SimulationInfo

    # -- network --
    def refresh_network(self) -> Dict[str, Any]:
        """Stop all ongoing traffic (iperf/ping started through the API, routines
        paused), re-check every link and association, and report impossible
        connections: {"stopped": [..], "problems": [{"device", "problem"}]}."""

    def devices(self) -> Dict[str, List[str]]:
        """{"stations": [...], "aps": [...], "switches": [...], "hosts": [...],
        "routers": [...], "controllers": [...]}"""

    def get_stats(self, device: str) -> Dict[str, Any]:
        """Everything the editor's Inspector shows for this device, live:
        kind, position, params, interfaces, association / clients, VLANs,
        security, firewall, routine state."""

    def get_measures(self, device: str, kinds: Sequence[str] = (),
                     target: Optional[str] = None,
                     count: int = 5) -> List[Measure]:
        """Collect measurements. kinds = () means every kind valid for the
        device (MEASURE_KINDS). target: destination for ping / throughput /
        jitter (default: the gateway or h1). count: pings / seconds."""

    def force_connect(self, station: str, ap: str,
                      ssid: Optional[str] = None) -> bool: ...

    def force_disconnect(self, station: str) -> bool: ...

    def ban_ip(self, device: str, ip: str) -> List[str]:
        """Add to the device's ban list; returns the whole ban list."""

    def unban_ip(self, device: str, ip: str) -> List[str]: ...

    def allow_ip(self, device: str, ip: str) -> List[str]:
        """Add to the whitelist (non-empty whitelist = all else dropped)."""

    def disallow_ip(self, device: str, ip: str) -> List[str]: ...

    def get_ip_list(self, device: str, which: str) -> List[str]:
        """which: "banned" | "allowed"."""

    def set_channel(self, ap: str, channel: int) -> bool: ...

    def set_band(self, ap: str, band: str) -> bool:
        """band "2.4" | "5"; picks a free channel in that band."""

    # -- positions and routines --
    def get_position(self, station: str) -> Position: ...

    def set_position(self, station: str, x: float, y: float,
                     z: float = 0.0) -> Position:
        """Move now (walls block: the station stops at the wall)."""

    def take_control(self, station: str) -> bool:
        """Stop the station's routine; from now on only API calls move it."""

    def release_control(self, station: str) -> bool: ...

    def create_routine(self, station: str, waypoints: List[Dict[str, float]],
                       play: str = 'start', speed_mps: float = 1.2,
                       plan: bool = True, **options: Any) -> str:
        """Add a routine (schema.Routine fields). plan=True routes each leg
        around walls with routes.plan_path. Returns the routine name."""

    def start_routine(self, station: Optional[str] = None) -> List[str]: ...

    def stop_routine(self, station: Optional[str] = None) -> List[str]:
        """No argument: stop every routine of every station. Returns the
        stations whose routine stopped."""

    def get_routine(self, station: str) -> Optional[Dict[str, Any]]:
        """The routine with its planned path and progress (for display)."""

    # -- day / night clock --
    def get_clock(self) -> Dict[str, Any]:
        """{"enabled": bool, "time": "HH:MM:SS", "day": int, "phase": "day"|"night",
        "speed": float}"""

    def set_clock(self, time: str, speed: Optional[float] = None) -> Dict[str, Any]:
        """Jump the clock. Stops ongoing traffic and routines (then routines tied
        to the clock restart from the new time). Other simulations are not
        affected."""

    # -- heatmaps --
    def heatmap_load(self, data: Any, fmt: str = 'json',
                     name: Optional[str] = None) -> str:
        """data: a schema.Heatmap dict, a JSON string, CSV text, or a path to
        a .json / .csv file. Returns the heatmap name."""

    def heatmap_enable(self, enabled: bool = True,
                       name: Optional[str] = None) -> bool:
        """Show or hide (visual only; hidden heatmaps are not drawn)."""

    def heatmap_list(self) -> List[str]: ...

    def heatmap_clear(self, name: Optional[str] = None) -> None: ...

    # -- auth / security --
    def auth_reload(self) -> int:
        """Re-read the auth database now (it is also read on every login).
        Returns the number of accounts."""

    def run_commands(self, device: str, commands: List[str]) -> List[str]:
        """Run shell lines in a node (preplanned-command style); outputs."""


class Client(Protocol):
    """Module-level functions of src/top/libs/simapi/client.py."""

    def list_simulations(self) -> List[SimulationInfo]: ...

    def connect(self, sim_id: str, key: str,
                timeout_s: float = 10.0) -> Simulation: ...
