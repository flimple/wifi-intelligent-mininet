# Mininet-WiFi manual setup and network testing

Use this runbook to build a small network by hand, inspect the repository topology, and verify what happens when a link or Wi-Fi association changes. Run the checks in order. Record the expected path before sending traffic so that a passing ping on an unintended path does not hide a topology error.

## 1. Choose a terminal context

Run on an idle Linux Mininet-WiFi lab machine with Open vSwitch running. Use the Python installation that has `mn_wifi` and `mininet`. Commands using `tcpdump`, `iperf3`, or `curl` require those tools on the lab machine.

| Context | How to run commands | What you can inspect |
| --- | --- | --- |
| Linux terminal | `sudo ovs-vsctl show` | OVS, controller process, kernel logs, and host networking |
| Mininet prompt | `nodes`, `net`, `links`, `help` | Emulated topology and CLI operations |
| Node command from Mininet | `sta1 ip -br addr` | Interfaces, addresses, routes, and traffic as seen by that station |
| Interactive node shell | `xterm sta1 h1` from Mininet with X11 and xterm available | Run plain commands such as `ip -br addr` inside each window |
| Host command from Mininet | `sh ovs-vsctl show` | The Linux host from the same session |

The Mininet examples omit the prompt. Run one line at a time. APs, switches, and controllers often share the host namespace. Use the bridge name or interface name explicitly when inspecting them.

From the Linux terminal, check dependencies before starting:

```sh
python3 -c 'import mininet, mn_wifi'
sudo ovs-vsctl --timeout=3 show
modinfo mac80211_hwsim
command -v ip iw ping hostapd ovs-ofctl
command -v wmediumd tcpdump iperf3 curl
```

`modinfo` checks module metadata. A kernel with built-in support may expose the feature differently. The radio checks below verify that startup actually produced usable interfaces.

## 2. Build a small topology by hand

Use one Wi-Fi station, one standalone OVS AP, and one wired host.

```text
sta1 (10.240.0.2/24)  )))  ap1 [SSID manual-lab] ---- h1 (10.240.0.3/24)
```

From the Linux terminal, enter `sudo python3`. Define this function at the Python prompt. Enter a blank line after the function, then call `lab()`. The function enters the Mininet-WiFi CLI and cleans up when you exit it.

```python
from mn_wifi.cli import CLI
from mn_wifi.net import Mininet_wifi
from mn_wifi.node import OVSKernelAP

def lab():
    net = Mininet_wifi(controller=None)
    try:
        sta = net.addStation("sta1", ip="10.240.0.2/24", position="2,1,0")
        ap = net.addAccessPoint(
            "ap1", cls=OVSKernelAP, ssid="manual-lab", mode="g",
            channel="1", position="1,1,0", failMode="standalone",
        )
        host = net.addHost("h1", ip="10.240.0.3/24")
        configure = getattr(net, "configureNodes", None) or net.configureWifiNodes
        configure()
        net.addLink(ap, host)
        net.addLink(sta, ap)
        net.build()
        ap.start([])
        CLI(net)
    finally:
        net.stop()

lab()
```

The AP bridges the radio and wired segment. The two endpoints are on the same subnet and need no default gateway for this test. At the Mininet prompt, enter `exit` to stop the lab and return to Python. Enter `exit()` to return to Linux.

## 3. Start the repository topology

Stop the small lab first. From the repository root, run:

```sh
sudo python3 src/top/main.py --topology src/top/resources/topology.json
```

This opens the topology viewer and Mininet-WiFi CLI. For a headless lab, start the same JSON topology through the shared loader:

```sh
sudo env PYTHONPATH=src/top python3 - <<'PY'
import sys
from mn_wifi.cli import CLI
from main import json_topology, TOPOLOGY_FILE

with open("/dev/tty") as terminal:
    sys.stdin = terminal
    net = json_topology(TOPOLOGY_FILE)
    try:
        CLI(net, stdin=terminal)
    finally:
        net.stop()
PY
```

The checked-in topology uses wmediumd interference mode and controller `c0` on TCP 6653. The addresses below use a /8 prefix. If you load a different JSON file, take addresses, APs, and paths from that file and verify them at runtime.

| Client | Expected AP | Wired path to the host |
| --- | --- | --- |
| `sta1` at `10.0.0.1` | `ap3` | `ap3 → ap1 → s1 → h1` |
| `sta2` at `10.0.0.2` | `ap4` | `ap4 → s1 → h1` |
| `sta3` at `10.0.0.3` | `ap2` | `ap2 → s1 → h1` |

The wired host is `h1` at `10.0.0.4`. For the rest of the runbook, commands use the small lab unless the section says otherwise. Substitute the runtime interface names and destination IPs when testing the repository topology.

## 4. Verify topology, interfaces, and association

At the Mininet prompt:

```text
help
nodes
net
links
dump
sta1 ip -br link
sta1 ip -br -4 addr
sta1 iw dev
h1 ip -br link
h1 ip -br -4 addr
sh ovs-vsctl list-ports ap1
```

Confirm that station and host exist, both have the expected IPv4 address and prefix, and the AP bridge has a radio port and a wired port. Use `net` and the node's `ip -br link` output to identify interfaces. The small lab usually uses `sta1-wlan0` and `h1-eth0`. Determine the AP port names from OVS.

```text
sta1 iw dev sta1-wlan0 link
sta1 iw dev sta1-wlan0 station dump
h1 ip link show dev h1-eth0
sh iw dev
sh ovs-ofctl show ap1
```

The station should show `Connected to`, the expected SSID, and the BSSID that belongs to the intended AP. Inspect the AP radio with `sh iw dev AP_RADIO info`, replacing `AP_RADIO` with its actual name. Wired interfaces should be administratively up and typically show `LOWER_UP` with the peer up. OVS bridge ports should have valid OpenFlow port numbers. If `ovs-ofctl` reports a protocol negotiation error, inspect `sh ovs-vsctl get Bridge ap1 protocols` and select the matching version, for example `sh ovs-ofctl -O OpenFlow13 show ap1`.

## 5. Test routing, ARP, and reachability from both nodes

```text
sta1 ip -4 route
sta1 ip -4 route get 10.240.0.3
h1 ip -4 route get 10.240.0.2
sta1 ping -n -I sta1-wlan0 -c 3 -W 1 10.240.0.3
h1 ping -n -I h1-eth0 -c 3 -W 1 10.240.0.2
sta1 ip neigh show dev sta1-wlan0
h1 ip neigh show dev h1-eth0
```

Each route should use the intended interface and source address. In this same-subnet lab, successful traffic should leave a neighbor entry with a MAC address for the peer. `STALE` can be normal. Persistent `INCOMPLETE` or `FAILED` points to a neighbor-resolution problem. On a routed topology, check the next hop in the routing table and look for the gateway MAC in the neighbor table.

On the repository topology, test every intended station-to-host path and its reverse:

```text
sta1 ping -n -c 3 -W 1 10.0.0.4
sta2 ping -n -c 3 -W 1 10.0.0.4
sta3 ping -n -c 3 -W 1 10.0.0.4
h1 ping -n -c 3 -W 1 10.0.0.1
h1 ping -n -c 3 -W 1 10.0.0.2
h1 ping -n -c 3 -W 1 10.0.0.3
```

Use `pingall` as a quick sweep if the CLI supports it. With wireless nodes, check the output to see which endpoints it actually exercised. If station-to-station traffic is a requirement, test all three station pairs explicitly in both directions. For intended isolation, verify that the prohibited flow fails and that an allowed control flow still succeeds.

## 6. Inspect OVS and controller forwarding

Run these from the repository topology's Mininet prompt:

```text
sh ovs-vsctl show
sh ovs-vsctl get-controller s1
sh ovs-vsctl --columns=target,is_connected list Controller
sh ss -ltnp '( sport = :6653 )'
sh ovs-ofctl show s1
sh ovs-ofctl dump-flows s1
sh ovs-ofctl dump-ports s1
```

Check the controller target and connection on the bridges in the expected path. Send traffic and compare flow and port counters before and after it. Reactive controllers may install flows only after traffic starts. In the standalone lab, an empty controller target is expected. To inspect learned MAC addresses with OVS normal switching, use `sh ovs-appctl fdb/show ap1`.

If a ping fails, use two `xterm` windows or a second Linux terminal to capture traffic while the Mininet CLI sends the ping. In a station window, run `timeout 20 tcpdump -ni sta1-wlan0 -c 20 'arp or icmp'`. In an `h1` window, run the same command on `h1-eth0`. In the Linux terminal, use `sudo timeout 20 tcpdump -ni AP_WIRED_PORT -c 20 'arp or icmp'` with the real AP port. Check where the request first disappears and whether the reply follows the expected path.

## 7. Test a TCP service and measure traffic

Run these in the small lab. The same commands work on the repository topology after replacing `10.240.0.3` with `10.0.0.4`.

```text
h1 mkdir -p /tmp/mininet-manual-http
h1 sh -c 'python3 -m http.server 8000 --bind 10.240.0.3 --directory /tmp/mininet-manual-http >/tmp/mininet-manual-http.log 2>&1 & echo $! >/tmp/mininet-manual-http.pid'
h1 ss -ltn '( sport = :8000 )'
sta1 curl --fail --max-time 5 -sS -o /dev/null -w '%{http_code}\n' http://10.240.0.3:8000/
h1 sh -c 'kill "$(cat /tmp/mininet-manual-http.pid)"'
```

Expect HTTP 200. If ping passes and HTTP fails, check the listener address and port before investigating forwarding.

```text
h1 sh -c 'iperf3 -s -B 10.240.0.3 >/tmp/mininet-manual-iperf.log 2>&1 & echo $! >/tmp/mininet-manual-iperf.pid'
h1 ss -ltn '( sport = :5201 )'
sta1 iperf3 -c 10.240.0.3 -t 5
sta1 iperf3 -c 10.240.0.3 -R -t 5
sta1 iperf3 -c 10.240.0.3 -u -b 1M -t 5
h1 sh -c 'kill "$(cat /tmp/mininet-manual-iperf.pid)"'
```

Record TCP throughput in each direction and UDP loss and jitter at the stated offered rate. Record ping loss and RTT separately. Before comparing runs, keep station positions, channels, interference mode, and traffic load consistent. If testing a change to one of those settings, vary it alone where practical. If the topology includes DNS, DHCP, or routing services, also check their actual behavior from a client. For example, use `sta1 getent ahostsv4 lab.example` for a configured DNS name, verify the assigned prefix and default route for DHCP, and use `sta1 ip route get DESTINATION` for a destination on another subnet. The two example topologies use static addresses.

## 8. Change the topology and test recovery

### Wired link failure

Run this on the repository topology. First establish that `sta1` and `sta2` can both reach `h1`. Then bring down the wired segment unique to `sta1`:

```text
link ap3 ap1 down
links
sta1 iw dev sta1-wlan0 link
sta1 ping -n -c 3 -W 1 10.0.0.4
sta2 ping -n -c 3 -W 1 10.0.0.4
link ap3 ap1 up
links
sta1 ping -n -c 3 -W 1 10.0.0.4
h1 ping -n -c 3 -W 1 10.0.0.1
```

If `sta1` stays associated with `ap3`, its path to `h1` should fail during the outage, while `sta2` should still reach `h1`. If `sta1` associates elsewhere and still reaches the host, record the new BSSID and path. After restoration verify both directions and inspect the viewer if running. Record separately whether the viewer displays the link's operational state. An administratively down link can remain present in the topology.

### Wi-Fi association loss

Run this on the small open-SSID lab. Start with working ping, then take the station radio down and back up:

```text
sta1 ip link set dev sta1-wlan0 down
sta1 iw dev sta1-wlan0 link
sta1 ping -n -c 3 -W 1 10.240.0.3
sta1 ip link set dev sta1-wlan0 up
sta1 iw dev sta1-wlan0 link
```

Verify loss of association and traffic during the outage. After raising the interface, check whether the station reassociates automatically. If it stays disconnected, record that outcome and reconnect explicitly:

```text
sta1 iw dev sta1-wlan0 connect manual-lab
sta1 iw dev sta1-wlan0 link
sta1 ip -br -4 addr
sta1 ping -n -c 3 -W 1 10.240.0.3
h1 ping -n -c 3 -W 1 10.240.0.2
```

Allow association to settle and confirm the BSSID before pinging. For a mobility test, repeat the same observations at defined positions. For a saved edit such as adding an AP, changing a channel, or deleting a link, restart with the edited JSON and repeat the inventory, BSSID, expected-path, and reachability checks against that configuration.

## 9. Record results and shut down

| Scenario | Expected | Observed | Evidence | Result |
| --- | --- | --- | --- | --- |
| Baseline | Correct BSSID and bidirectional traffic | | SSID, BSSID, ping and routes | |
| Wired outage | Affected path fails and control path stays up, subject to reassociation | | Link state, BSSID and both ping results | |
| Wired restoration | Affected path works again in both directions | | Recovery time and ping | |
| Radio outage and restoration | Traffic fails while down and returns after association | | BSSID, address and ping | |
| Service and performance | TCP service answers and traffic meets the lab target | | HTTP status, RTT, throughput, UDP loss and jitter | |

Record the topology filename or commit, Mininet-WiFi and OVS versions, controller, interference mode, and any manual recovery step. If traffic fails, work from interfaces and association through routing, ARP, OVS forwarding, and the application listener.

Stop any test services you started, then enter `exit` at the Mininet prompt. On an idle lab machine, use `sudo mn -c` only if an interrupted run left stale Mininet resources. It performs host-wide Mininet cleanup.
