"""Contract: the topology file (normalized JSON) — new top-level sections.

The editor (D2) writes these sections; the simulator (D1, build_network and
src/top/libs/runtime/) applies them. Every section is optional: a file
without it behaves as today. Unknown keys are kept by the editor (see
custom_edit.NORMALIZED_KEYS / doc['meta']) so either side may add keys inside
a section, never rename or remove one listed here.

Existing sections (format, network, accessPoints, stations, cars, hosts,
switches, controllers, links, start, walls, editor, view, connectivity) are
unchanged. Node params stay Mininet-WiFi keyword arguments; the new per-node
settings below live under the node entry's "x" key, never inside "params"
(params must stay valid net.addX() kwargs).

Units: positions in metres, times in seconds, sim clock "HH:MM[:SS]",
rates in Mbit/s.
"""
from typing import Dict, List, Literal, Optional, TypedDict, Union

FORMAT_VERSION = 2          # "version" written by an editor that knows these sections


# ------------------------------------------------------------- VLANs ----
class Vlan(TypedDict, total=False):
    id: int                         # 1..4094
    name: str                       # e.g. "staff"
    subnet: str                     # "192.168.10.0/24"
    gateway: str                    # "192.168.10.1"; router interface address
    router: str                     # node name of the router (a host) that routes it
    dhcp: str                       # name of a DhcpServer entry, or "" for static
    ssids: List[str]                # SSIDs mapped to this VLAN on every AP that serves them
    isolated: bool                  # clients of this VLAN cannot reach each other


class PortVlan(TypedDict, total=False):
    """One switch/AP port: from the link entry's params["x"]["vlan"]."""
    mode: Literal['access', 'trunk']
    vlan: int                       # access mode
    trunks: List[int]               # trunk mode


# ------------------------------------------------------------ firewall ----
class FirewallRule(TypedDict, total=False):
    action: Literal['accept', 'drop', 'reject']
    src: str                        # CIDR, node name, "vlan:<name>" or "any"
    dst: str
    proto: Literal['any', 'tcp', 'udp', 'icmp']
    port: str                       # "53", "1000-2000", "" = any
    comment: str


class Firewall(TypedDict, total=False):
    node: str                       # router / host / AP / switch it runs on
    default: Literal['accept', 'drop']
    rules: List[FirewallRule]       # first match wins, applied in order
    banned: List[str]               # IPs / CIDRs always dropped (simapi ban list)
    allowed: List[str]              # whitelist; non-empty => everything else dropped


# ---------------------------------------------------------------- DHCP ----
DHCP_SERVERS = ('dnsmasq', 'udhcpd', 'kea', 'isc-dhcpd')   # dnsmasq = default


class DhcpServer(TypedDict, total=False):
    name: str
    software: Literal['dnsmasq', 'udhcpd', 'kea', 'isc-dhcpd']
    node: str                       # host/router that runs it
    vlan: str                       # Vlan name it serves ("" = untagged network)
    range: List[str]                # ["192.168.10.100", "192.168.10.199"]
    lease_s: int                    # default 3600
    gateway: str
    dns: List[str]
    static: Dict[str, str]          # MAC -> IP reservations


# ------------------------------------------------------------ security ----
class Ssid(TypedDict, total=False):
    """A network an AP broadcasts; listed under the AP entry's x["ssids"]."""
    ssid: str
    bssid: str                      # "" = automatic
    vlan: str                       # Vlan name; "" = untagged
    security: Literal['open', 'wpa2-psk', 'wpa3-sae', 'wpa2-wpa3',
                      'wpa2-enterprise', 'wpa3-enterprise']
    passphrase: str                 # *-psk / sae only; never real secrets in tracked files
    auth: str                       # AuthService name for *-enterprise
    eap: Literal['peap', 'ttls', 'tls']
    roaming: 'Roaming'
    hidden: bool


class Roaming(TypedDict, total=False):
    k: bool                         # 802.11k neighbour reports (rrm_neighbor_report)
    v: bool                         # 802.11v BSS transition (bss_transition)
    r: bool                         # 802.11r fast transition (FT-EAP / FT-PSK / FT-SAE)
    mobility_domain: str            # 4 hex digits, shared by the APs of one domain


class AuthService(TypedDict, total=False):
    name: str
    kind: Literal['internal', 'freeradius']   # internal = hostapd's own EAP server
    node: str                       # freeradius: host that runs it
    database: str                   # auth DB path, relative to src/top/data/ (default "auth/auth.json")
    secret_env: str                 # environment variable holding the RADIUS secret


class StationCredentials(TypedDict, total=False):
    """Under a station entry's x["credentials"]."""
    identity: str                   # e-mail / user name
    password: str                   # demo only; real ones come from the auth DB
    ssid: str                       # preferred SSID


# ------------------------------------------------- preplanned commands ----
class DeviceCommands(TypedDict, total=False):
    """Under any node entry's x["commands"]: run once the network is up."""
    when: Literal['start', 'after_build']          # default "start"
    delay_s: float
    commands: List[str]             # shell lines run in the node (node.cmd)


# ------------------------------------------------------------ routines ----
class Waypoint(TypedDict, total=False):
    x: float
    y: float
    z: float
    pause_s: float                  # wait here before the next leg
    at: str                         # sim clock "HH:MM" (day/night only): leave this point at that time


class Routine(TypedDict, total=False):
    name: str
    station: str
    waypoints: List[Waypoint]       # already wall-free (routes.plan_path output)
    speed_mps: float                # default 1.2
    play: Literal['start', 'after', 'loop', 'clock', 'manual']
    after_s: float                  # play == "after"
    start_at: str                   # play == "clock": "HH:MM"
    repeat_days: bool               # play == "clock": again every simulated day
    generated: Literal['manual', 'random', 'roaming']   # how the editor made it


# ----------------------------------------------------------- day / night ----
class DayNight(TypedDict, total=False):
    enabled: bool
    start: str                      # clock at simulation start, "HH:MM"
    speed: float                    # simulated seconds per real second (default 60)
    day_from: str                   # "07:00"
    night_from: str                 # "20:00"


# ------------------------------------------------------------ heatmaps ----
class HeatPoint(TypedDict, total=False):
    x: float
    y: float
    z: float
    value: float                    # any scale; mapped through vmin..vmax
    radius: float                   # metres of influence (default 3)


class Heatmap(TypedDict, total=False):
    """simapi.heatmap_load() payload, and the JSON/CSV the AI writes.
    CSV columns: x,y[,z],value[,radius] with a header row."""
    name: str
    metric: str                     # e.g. "rssi_dbm", "p_poor_service"
    vmin: float
    vmax: float
    colormap: Literal['rdylgn', 'viridis', 'heat']
    mode: Literal['2d', '3d']
    points: List[HeatPoint]


# ------------------------------------------------------ top-level keys ----
class TopologyExtras(TypedDict, total=False):
    vlans: List[Vlan]
    firewalls: List[Firewall]
    dhcp: List[DhcpServer]
    auth: List[AuthService]
    routines: List[Routine]
    daynight: DayNight
    heatmaps: List[Heatmap]


TOP_LEVEL_KEYS = ('vlans', 'firewalls', 'dhcp', 'auth', 'routines',
                  'daynight', 'heatmaps')
NODE_X_KEYS = ('ssids', 'credentials', 'commands', 'firewall')
LINK_X_KEYS = ('vlan',)
