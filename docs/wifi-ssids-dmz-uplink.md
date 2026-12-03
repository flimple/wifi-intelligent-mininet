# Wi-Fi SSIDs, startup validation, DMZ / PAT / ACL and the real Internet uplink

Work log of the 2026-12-01 debugging session on the office topology
(7 APs, 10 stations, one standalone OVS switch `s1`, Linux router `r1`,
FreeRADIUS on `h_radius`). It covers what was wrong, how it was found, what
changed in the code, and how to use and test the new options.

All code changes are in `src/top/libs/custom_gui.py` (simulator) and
`src/top/libs/custom_edit.py` (editor).

---

## 1. Symptoms

- Startup validation reported **no association and no IPv4 for all 10
  stations** after its 20 s wait. Later, some stations connected,
  intermittently.
- `ap6`: hostapd failed with `Failed to set beacon parameters` and
  `ap6-wlan1-1: Could not connect to kernel driver`; its interface stayed in
  managed mode.
- `sta7` scanned forever next to `ap2`, which serves Corp-Staff as its
  **second** SSID.
- Wired probes `h1` / `h_radius` / `hwan` -> `r1` failed while `r1` -> them
  passed.

## 2. Root cause: NetworkManager took over the extra SSID interfaces

Each AP serves three SSIDs on one simulated radio. The first SSID uses the
radio's interface (`apN-wlan1`); the 2nd and 3rd are interfaces hostapd
creates itself (`apN-wlan1-1`, `apN-wlan1-2`).

- Mininet-WiFi marks the radios it creates as unmanaged in NetworkManager
  (`nmcli device set <wlan> managed no`), but not interfaces created later.
- Ubuntu ships `unmanaged-devices=none`
  (`/etc/NetworkManager/conf.d/ubuntu-system-adjustments.conf`), so
  NetworkManager managed the new interfaces, attached its own
  `wpa_supplicant` and switched them to station mode.
- Result: `type managed`, `NO-CARRIER`; only **the first SSID of each AP**
  was broadcast, while `hostapd_cli status` still said `ENABLED`.

Evidence from the run:

| Check | Before the fix | After |
|---|---|---|
| `nmcli device status \| grep ap3` | `ap3-wlan1-1 wifi disconnected` (managed), `p2p-dev-ap3-wlan1-1` present | all `ap3-wlan1*` `unmanaged` |
| `iw dev ap3-wlan1-1 info` | `type managed` | `type AP` |
| `ip -br link \| grep ap3-wlan1` | `-1`/`-2`: `DOWN`, `NO-CARRIER` | all `UP`, `LOWER_UP` |
| sta7 scan | ap2 only as Corp-Guest (`02:00:00:00:0b:00`) | Corp-Staff `...:0b:01` heard |
| Startup validation | 0/10 associated | 10/10 associated |

Ruled out along the way: BSSID mismatch between hostapd and wmediumd (the
wmediumd config listed all 14 extra BSSIDs correctly), wmediumd not running,
and RADIUS (the PSK guest stations failed the same way).

Why it worked for a colleague: most likely NetworkManager is not running or
is configured differently on their machine (not verified; check with
`systemctl is-active NetworkManager` and
`NetworkManager --print-config | grep unmanaged`).

### The fix: a runtime udev rule

A NetworkManager drop-in in `/run/NetworkManager/conf.d/` does **not** work:
NetworkManager reads `/usr/lib`, then `/run`, then `/etc`, so the `/etc` file
wins regardless of file names. NetworkManager does honour the udev property
`NM_UNMANAGED=1` whatever its config says (the distribution's own rules in
`/usr/lib/udev/rules.d/` use it).

While a simulation with SSIDs runs, `NetConfig.apply` writes
`/run/udev/rules.d/99-wim-hwsim-nm-unmanaged.rules`:

```
ACTION=="add|change", SUBSYSTEM=="net", KERNEL=="*-wlan*", ENV{NM_UNMANAGED}="1"
ACTION=="add|change", SUBSYSTEM=="net", ENV{ID_NET_DRIVER}=="mac80211_hwsim", ENV{NM_UNMANAGED}="1"
```

and reloads udev. It only matches simulated interfaces (the real Wi-Fi card
keeps working), lives in `/run` (gone at reboot) and is removed at stop
(`nm_unmanage_hwsim`).

## 3. Other simulator fixes (`custom_gui.py`)

| Change | Where | Why |
|---|---|---|
| AP readiness after every hostapd start: each SSID must be listed by hostapd (`bss[i]=` in `hostapd_cli status`) **and** be `type AP` | `NetConfig._wait_bss`, `_bss_states`, helpers `hostapd_bss_states`, `iw_type` | hostapd -B can exit 0 and fail later; extra SSIDs have no control socket of their own; NetworkManager could change the type while hostapd still reported ENABLED |
| A failed AP is reported (`PROBLEM: apN: hostapd is not serving its SSIDs ...`, `-- NOT SERVING`) and not offered first to stations | `apply_security` | before, it was registered before the restart and stayed eligible |
| If none of a station's APs serves, it joins anyway and says so | `apply_stations` | wpa_supplicant matches SSIDs, not APs; a station left unconfigured hid the real fault |
| Runtime hostapd restart (Fix channels / Auto-pilot) waits for the old hostapd and removes leftover `<intf>-N` interfaces; warns about SSIDs that do not come back | `Runtime._restart_hostapd` | same race that caused `Could not connect to kernel driver` at startup |
| Station `wpa_supplicant` processes are stopped at stop | `apply_stations`, `NetConfig._kill_supplicant` | started with `-B`, they were never tracked and outlived the simulation |

## 4. Startup validator changes (`Validator`)

Each stage is reported separately, so the first failing layer is visible:

1. **Wait summary** splits stations into *not associated* and *associated,
   no DHCP address* (labelled `*** startup:`).
2. **`apN AP readiness`**: hostapd state and AP mode per SSID interface.
3. **`staN association`** (unchanged).
4. **`staN IPv4`**: distinguishes no association, no DHCP lease, and a
   missing static IP (no more `check params.ip` for DHCP stations).
5. **`<node> gateway`**: pings the default gateway and shows the ARP state.
   With a resolved ARP entry the hint points at the firewall, not VLANs.
6. Pairwise pings.

Other changes:

- The wait is **60 s** (`WIFI_SETTLE_ENTERPRISE`) when the topology has
  WPA2/3-Enterprise SSIDs (RADIUS login before DHCP), 20 s otherwise; it ends
  as soon as every station is ready.
- Pings send 2 packets and pass on any reply (no `-w`, which fails a
  partial result); 16 parallel probes instead of 8.
- A ping to a router uses its address on the source's subnet (e.g.
  `192.168.20.1` from guest) instead of its WAN address.

## 5. DMZ, PAT and ACL

These were already supported as independent topology sections; nothing in
the simulator had to change. Where they live:

| Feature | Topology section | Applied by | Editor |
|---|---|---|---|
| DMZ | `vlans[].dmz: true` | `apply_dmz` -> `dmz_rules` (chain `WIM-DMZ`: the DMZ may not open connections to the router's other VLANs) | Network settings > VLANs > *DMZ (public servers)* |
| DMZ server | `nat[].forwards[]` | `apply_nat` -> `nat_plan` (DNAT + `WIM-NAT-FWD`) | right-click host > Set as > *DMZ server (port forward)* |
| PAT / NAT | `nat[]` (`pat`, `static`, `dynamic`) | `apply_nat` -> `nat_plan` | right-click router > Set as > *NAT / PAT router*; Network settings > NAT / PAT |
| ACL | `firewalls[]` (rules in order, first match wins, default policy) | `apply_firewalls` -> `firewall_rules` (chain `WIM-FW` on INPUT and FORWARD) | right-click > Set as > *Firewall*; Network settings > Firewalls |

### Office example (local topology, not in Git)

Topologies with Wi-Fi passphrases stay local: put them in
`src/top/data/topologies/` (ignored by Git; the launcher lists it). The
example built in this session added:

- VLAN 60 `dmz` (`192.168.60.0/24`, gateway `192.168.60.1` on `r1`,
  `dmz: true`); `r1`-`s1` trunk carries 60.
- `web1` at `192.168.60.10` on an `s1` access port (VLAN 60), with a test
  page (`python3 -m http.server 80 --directory /tmp/web1`).
- PAT `internet` on `r1`, outside `r1-wan`, inside staff / guest / admin /
  dmz; forwards tcp 80 and 443 to `web1`.
- r1 ACL (default drop):

| # | Rule | Purpose |
|---|---|---|
| 1-7 | ICMP to each gateway and `192.0.2.1` | ping your gateway |
| 8 | udp 67 | DHCP |
| 9 | staff -> h1 | internal server |
| 10 | admin -> any | admins reach everything |
| 11-12 | any -> web1 tcp 80 / 443 | inside users open the website |
| 13 | drop -> `192.0.2.1` | nothing else to the router's public address |
| 14 | drop -> `192.168.0.0/16` | no other inter-VLAN traffic (guest isolation, DMZ inward) |
| 15-17 | staff / guest / dmz -> any | Internet (rule 14 already removed internal destinations) |

Order of checks on `r1`: port-forward accepts (`WIM-NAT-FWD`) and the DMZ
block (`WIM-DMZ`) come before the ACL (`WIM-FW`).

Test (in `mininet-wifi>`):

```
hwan curl -s -m 3 http://192.0.2.1/          # Internet -> forward -> web1 page
sta2 curl -s -m 3 http://192.168.60.10/      # inside -> web1
web1 ping -c 2 -W 1 192.168.30.10            # must fail: DMZ cannot go inward
r1 iptables -vnL WIM-DMZ                     # DROP counters rise
r1 iptables -t nat -vnL WIM-NAT-PRE          # DNAT counters rise
```

## 6. Real Internet uplink and DNS (opt-in)

Off unless a host has `x.uplink: true`; with it off nothing below happens.

### What it does (`NetConfig.apply_uplink`, `_uplink_dns`)

- veth `wim-up0` (computer, `10.254.255.1/30`) <-> `<host>-up` (uplink
  host, `.2`).
- The uplink host: default route to the computer, IP forwarding, masquerade
  onto the veth. The computer only ever sees `10.254.255.2`, so it needs no
  route into the simulation (whose `192.168.x` subnets can sit next to the
  computer's own LAN).
- The computer: chains `WIM-UPLINK-FWD` (filter FORWARD, inserted first,
  before ufw / Docker) and `WIM-UPLINK-NAT` (nat POSTROUTING) allow and
  masquerade only `10.254.255.0/30` out of the default-route interface;
  `net.ipv4.ip_forward` is turned on if it was off.
- DNS: the uplink host runs dnsmasq as a caching forwarder on its own
  address (default upstreams `1.1.1.1`, `9.9.9.9`, or `x.uplink_dns`).
  Every simulated device gets a private `/etc/resolv.conf` naming it, bind
  mounted in the device's own mount namespace (`mnexec -n`). Devices that
  share the simulator's mount namespace are skipped, and after the first
  mount the computer's `/etc/resolv.conf` is checked to be unchanged.
- At stop: chains removed, veth deleted, `ip_forward` restored. A leftover
  veth or chain hook from a crashed run is cleaned at the next start.

Checks: no NAT section -> warning; computer offline -> no uplink; a VLAN
overlapping `10.254.255.0/30` -> no uplink.

### Editor

- Right-click the Internet host (Set as > *Internet / WAN (cloud)* first) >
  *Real Internet via this computer...* (asks for confirmation).
- *DNS servers for the real Internet...* (shown when the uplink is on).
- Schema: `uplink` (bool), `uplink_dns` (list of IPs).

### Test

```
sta2 ping -c 3 1.1.1.1
sta2 getent hosts example.com
sta2 curl -s -m 5 -o /dev/null -w '%{http_code}\n' http://example.com/
h1 getent hosts example.com                  # fails: servers VLAN has no Internet (ACL)
```

Browsing: `xterm sta2` then `w3m https://example.com` (install `w3m`), or a
separate Firefox instance run as the desktop user with
`--no-remote --new-instance --profile /tmp/sta2-firefox` (a normal launch
opens in the existing browser, outside the simulation).

Limits: one resolver for all devices (the DHCP "DNS servers" field does not
change what stations use); simulation names (e.g. `web1`) do not resolve;
Firefox may use its own DNS over HTTPS. A crash before stop leaves
`ip_forward` on until reboot.

## 7. Editor additions (`custom_edit.py`)

- Network settings > **Validation** tab: startup check on/off, time budget,
  per-command timeout, maximum ping pairs (validated with the simulator's
  `parse_options`). Saved as the top-level `connectivity` section.
- The uplink and DNS menu items above; removing the Internet role also
  removes `uplink` / `uplink_dns`.

## 8. Still open

- The ap6 hostapd failure was not reproduced after the NetworkManager fix;
  if it returns, `ap6 AP readiness` reports it.
- Validator results for traffic blocked on purpose (firewall policy) still
  show as FAIL; an "expected blocked" list in `connectivity` could separate
  them from real faults.
- The host computer's versions (kernel 7.0, hostapd / wpa_supplicant
  v2.12-devel, Mininet-WiFi 2.7 build with PMSR options) were not compared
  with the colleague's setup.
