# Intelligent Enterprise Wi-Fi Topology Specification (Mininet-WiFi & OSKen)

## 1. Project Overview & Architectural Summary
* **Objective:** Simulate an enterprise office Wi-Fi network in **Mininet-WiFi** to collect wireless/wired telemetry (RSSI, throughput, client count, link quality), enforce user segmentation and **WPA3-Enterprise** security, identify weak-coverage dead zones, and apply AI-driven channel/load-balancing optimization via an **OSKen** SDN controller.
* **Floor Plan Dimensions:** `50m × 25m` (`X: 0 to 50`, `Y: 0 to 25`, origin `(0, 0)` at bottom-left).
* **Wired Backbone Architecture:** Single-switch star topology centered at `s1` (`OVSKernelSwitch`) inside the *Archives / Local Technique* room. Every Access Point (`ap1`–`ap4`), router (`r1`), application server (`h1`), and RADIUS server (`h_radius`) connects directly to `s1`—eliminating Layer 2 loops and providing a unified OpenFlow choke point for OSKen.
* **Control Plane:** External **OSKen** `RemoteController` (`c0` at `127.0.0.1:6653`, OpenFlow 1.3) managing `s1` and all four `OVSKernelAP` datapaths (`5` OpenFlow switches total).

---

## 2. Floor Plan Rooms & Physical Obstacles (Walls)

To ensure realistic signal attenuation in Mininet-WiFi (`net.addWall()`), define the room boundaries below using a `logNormalShadowing` propagation model (`exp=3.2`).

| Room / Zone | Bounds `(X_min, Y_min)` to `(X_max, Y_max)` | Dimensions | Functional Role & Coverage Priority |
| :--- | :--- | :--- | :--- |
| **Bureaux (Open Space)** | `(0, 0)` to `(20, 25)` | `20m × 25m` | High-density staff workspace (`ap1`, `ap2`, `sta1`). |
| **Toilettes (Dead Zone)** | `(20, 12)` to `(30, 25)` | `10m × 13m` | High-attenuation masonry/plumbing core; hosts the designated **Weak-Coverage Test Spot**. |
| **Salle de Conférence** | `(30, 10)` to `(50, 25)` | `20m × 15m` | Executive/meeting zone (`ap4`, `sta3`). |
| **Réception / Lobby** | `(20, 0)` to `(36, 12)` | `16m × 12m` | Visitor entry and waiting area (`ap3`, `sta2`). |
| **Archives / Local Technique** | `(36, 0)` to `(50, 10)` | `14m × 10m` | Secure server/network core (`s1`, `r1`, `h1`, `h_radius`, `c0`). |

### Interior Attenuation Walls (`net.addWall`)
| Wall ID | Start `(X1, Y1)` | End `(X2, Y2)` | Attenuation Loss (`dB`) | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `wall_bureaux_east` | `(20, 0)` | `(20, 25)` | `8 dB` | Separates *Bureaux* from *Toilettes* and *Réception*. |
| `wall_toilettes_south` | `(20, 12)` | `(30, 12)` | `10 dB` | Masonry/plumbing wall isolating *Toilettes* from *Réception*. |
| `wall_toilettes_east` | `(30, 12)` | `(30, 25)` | `10 dB` | Double partition between *Toilettes* and *Salle de Conférence*. |
| `wall_conf_south` | `(30, 10)` | `(50, 10)` | `8 dB` | Separates *Salle de Conférence* from *Réception* and *Local Technique*. |
| `wall_tech_west` | `(36, 0)` | `(36, 10)` | `12 dB` | Reinforced security wall enclosing *Archives / Local Technique*. |

---

## 3. Complete Device Inventory & Coordinates

| Label | Mininet-WiFi Class | Coordinates `(X, Y, Z)` | IPv4 Address / Subnet | Connected To | Role & Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`c0`** | `RemoteController` | `(48, 8.5, 0)` *(Logical)* | `127.0.0.1:6653` | `s1`, `ap1`–`ap4` (OpenFlow 1.3) | OSKen SDN controller for telemetry, QoS, and dynamic steering. |
| **`s1`** | `OVSKernelSwitch` | `(40, 5, 0)` | DPID `0000000000000001` | `ap1`, `ap2`, `ap3`, `ap4`, `r1`, `h1`, `h_radius` | Central Layer 2 OpenFlow switch; enforces 802.1Q VLAN tagging. |
| **`r1`** | `Node` (Linux Router) | `(44, 7, 0)` | `.1` on VLANs `10, 20, 30` | `s1` (Trunk `10,20,30`) | Inter-VLAN gateway (`ip_forward=1`) and firewall (`iptables`). |
| **`h1`** | `Host` | `(46, 3, 0)` | `192.168.30.10/24` | `s1` (Access VLAN 30) | Internal Application / `iperf3` benchmark server. |
| **`h_radius`** | `Host` | `(40, 8.2, 0)` | `192.168.30.20/24` | `s1` (Access VLAN 30) | FreeRADIUS (`radiusd`) server authenticating WPA3-Enterprise (802.1X). |
| **`ap1`** | `OVSKernelAP` | `(8, 19, 0)` | Mgmt: `192.168.30.101/24` | `s1` (Trunk `10,20,30`) | North *Bureaux* AP; Channel `1` (`2.412 GHz`), SSIDs: `Corp-Staff,Corp-Guest`. |
| **`ap2`** | `OVSKernelAP` | `(8, 6, 0)` | Mgmt: `192.168.30.102/24` | `s1` (Trunk `10,20,30`) | South *Bureaux* AP; Channel `6` (`2.437 GHz`), SSIDs: `Corp-Staff,Corp-Guest`. |
| **`ap3`** | `OVSKernelAP` | `(27, 7, 0)` | Mgmt: `192.168.30.103/24` | `s1` (Trunk `10,20,30`) | *Réception* AP; Channel `11` (`2.462 GHz`), SSIDs: `Corp-Staff,Corp-Guest`. |
| **`ap4`** | `OVSKernelAP` | `(40, 17, 0)` | Mgmt: `192.168.30.104/24` | `s1` (Trunk `10,20,30`) | *Salle de Conférence* AP; Channel `1` (`2.412 GHz`), SSIDs: `Corp-Staff,Corp-Guest`. |
| **`sta1`** | `Station` | `(10, 17, 0)` | `192.168.10.11/24` (DHCP/Static) | `ap1` (`Corp-Staff`) | Baseline Staff client (`~2.83m` from `ap1`). |
| **`sta2`** | `Station` | `(29, 5, 0)` | `192.168.20.11/24` (DHCP/Static) | `ap3` (`Corp-Guest`) | Baseline Guest client (`~2.83m` from `ap3`). |
| **`sta3`** | `Station` | `(38, 15, 0)` | `192.168.10.12/24` (DHCP/Static) | `ap4` (`Corp-Staff`) | Baseline Staff client (`~2.83m` from `ap4`). |
| **`weak_spot`** | *Coordinate Marker* | `(25, 18, 0)` | — | — | Designated weak-coverage test position inside *Toilettes* for mobility/handover tests. |

---

## 4. Wired Link Matrix (Star Topology — Zero Loops)

| Link ID | Endpoint A | Endpoint B | Link Type | Switch Port (`s1`) | VLAN Configuration | Bandwidth / Delay |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `link_ap1` | `ap1-eth1` | `s1-eth1` | Wired Ethernet | `s1-eth1` | Trunk (`10, 20, 30`) | `1 Gbps / 1ms` |
| `link_ap2` | `ap2-eth1` | `s1-eth2` | Wired Ethernet | `s1-eth2` | Trunk (`10, 20, 30`) | `1 Gbps / 1ms` |
| `link_ap3` | `ap3-eth1` | `s1-eth3` | Wired Ethernet | `s1-eth3` | Trunk (`10, 20, 30`) | `1 Gbps / 1ms` |
| `link_ap4` | `ap4-eth1` | `s1-eth4` | Wired Ethernet | `s1-eth4` | Trunk (`10, 20, 30`) | `1 Gbps / 1ms` |
| `link_r1` | `r1-eth0` | `s1-eth5` | Wired Ethernet | `s1-eth5` | Trunk (`10, 20, 30`) | `1 Gbps / 1ms` |
| `link_h1` | `h1-eth0` | `s1-eth6` | Wired Ethernet | `s1-eth6` | Access (`VLAN 30`) | `1 Gbps / 1ms` |
| `link_radius` | `h_radius-eth0` | `s1-eth7` | Wired Ethernet | `s1-eth7` | Access (`VLAN 30`) | `1 Gbps / 1ms` |

---

## 5. User Segmentation & Security Architecture

### A. VLAN & Subnet Plan
| VLAN ID | Segment Name | SSID | IPv4 Subnet | Gateway (`r1`) | Security Standard | Access Control Policy (`r1` / OSKen) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **VLAN 10** | **Staff** | `Corp-Staff` | `192.168.10.0/24` | `192.168.10.1` | **WPA3-Enterprise** (`802.1X / EAP-PEAP` or `EAP-TLS`) | Allowed access to `VLAN 30` (`h1`) and WAN; isolated from `VLAN 20`. |
| **VLAN 20** | **Guests** | `Corp-Guest` | `192.168.20.0/24` | `192.168.20.1` | **WPA3-Personal (SAE)** (`ieee80211w=2`) | **Blocked** from `192.168.10.0/24` and `192.168.30.0/24`; WAN/Internet only; rate-limited. |
| **VLAN 30** | **Servers & Mgmt** | *(Wired Only)* | `192.168.30.0/24` | `192.168.30.1` | Physical Port Security (`s1` Access) | Hosts `h1` (`.10`), `h_radius` (`.20`), and AP RADIUS interfaces (`.101`–`.104`). |

### B. WPA3-Enterprise (`hostapd` + FreeRADIUS) Parameters
Each AP (`ap1`–`ap4`) runs two virtual BSS interfaces (`apX-wlan1` for `Corp-Staff` and `apX-wlan2` for `Corp-Guest`):
* **`Corp-Staff` (`apX-wlan1`):**
  * `wpa=2`
  * `wpa_key_mgmt=WPA-EAP-SHA256`
  * `rsn_pairwise=CCMP`
  * `ieee80211w=2` *(Mandatory Protected Management Frames for WPA3)*
  * `auth_server_addr=192.168.30.20`
  * `auth_server_port=1812`
  * `auth_server_shared_secret=ensam_radius_secret`
* **`Corp-Guest` (`apX-wlan2`):**
  * `wpa=2`
  * `wpa_key_mgmt=SAE` *(Simultaneous Authentication of Equals — WPA3-Personal)*
  * `rsn_pairwise=CCMP`
  * `ieee80211w=2`

---

## 6. RF Channel & Power Plan

| Access Point | Location | Frequency Band | Channel | Center Freq | Tx Power | Coverage Radius (Est.) | Interference Mitigation Note |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`ap1`** | North *Bureaux* | `2.4 GHz (802.11g/n)` | **Ch 1** | `2412 MHz` | `15 dBm` | `~14m` | Non-overlapping with adjacent `ap2` (Ch 6). |
| **`ap2`** | South *Bureaux* | `2.4 GHz (802.11g/n)` | **Ch 6** | `2437 MHz` | `15 dBm` | `~14m` | Non-overlapping with `ap1` (Ch 1) and `ap3` (Ch 11). |
| **`ap3`** | *Réception* | `2.4 GHz (802.11g/n)` | **Ch 11** | `2462 MHz` | `14 dBm` | `~12m` | Non-overlapping with `ap2` (Ch 6) and `ap4` (Ch 1). |
| **`ap4`** | *Salle de Conférence* | `2.4 GHz (802.11g/n)` | **Ch 1** | `2412 MHz` | `15 dBm` | `~14m` | Reuses Ch 1 safely (`32m` separation + *Toilettes* double walls from `ap1`). |

---

## 7. OSKen SDN Controller & AI Integration Pipeline

1. **Telemetry Collector (`OSKen` App):**
   * Polls `s1` and `ap1`–`ap4` every `2 seconds` using `OFPPortStatsRequest` and `OFPFlowStatsRequest`.
   * Parses station wireless metrics (`iw dev staX-wlan0 link` / `mac80211_hwsim` RSSI, bitrate, packet retries) and logs features to CSV/DataFrame (`pandas`).
2. **ML Prediction (`scikit-learn`):**
   * **Anomaly / Dead-Zone Detection:** Classifies link degradation when `RSSI < -72 dBm` or retry rate spikes (e.g., when a station moves toward `(25, 18, 0)`).
   * **Load & Channel Optimization:** Predicts AP saturation based on active station count and port byte deltas.
3. **Actuation via OpenFlow:**
   * Installs drop/redirect rules on `s1` (`OFPFlowMod`) to isolate `VLAN 20` guests or throttle high-bandwidth guest flows (`OFPMeterMod`) during peak *Bureaux* hours.

---

## 8. Baseline Verification & Testing Checklist

1. **Connectivity & WPA3 Auth Test:**
   * Verify `sta1` (`192.168.10.11`) and `sta3` (`192.168.10.12`) complete 802.1X EAP authentication against `h_radius` (`192.168.30.20`) and successfully `ping 192.168.30.10` (`h1`).
2. **Segmentation Isolation Test:**
   * From `sta2` (`192.168.20.11` on `Corp-Guest`), run `ping 192.168.10.11` and `ping 192.168.30.10`. Confirm `100% packet loss`.
3. **Baseline RF & Throughput Benchmark:**
   * Measure baseline RSSI (`~ -40` to `-50 dBm`) and `iperf3` TCP throughput at starting coordinates (`sta1` at `(10,17)`, `sta2` at `(29,5)`, `sta3` at `(38,15)`).
4. **Weak-Coverage Dead-Zone Test:**
   * Move `sta1` from `(10, 17, 0)` to **`(25, 18, 0)`** (*Toilettes* test marker) via Mininet-WiFi mobility/CLI (`py sta1.setPosition('25,18,0')`) and record the RSSI drop across the `8 dB` + `10 dB` walls.