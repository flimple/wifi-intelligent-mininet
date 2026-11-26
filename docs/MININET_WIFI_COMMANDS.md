# Mininet-WiFi command guide

These commands use the office baseline topology. Run commands at the `mininet-wifi>` prompt unless the section says to use the Linux terminal.

## Start the topology

From the repository root in the Linux terminal, run:

```bash
sudo python3 src/top/main.py --topology src/top/resources/office_baseline.json
```

## Inspect the network

| Command | What it shows |
| --- | --- |
| `help` | Available CLI commands. |
| `nodes` | Stations, APs, switches, and hosts. |
| `net` | Interfaces and their connections. |
| `links` | Link status. Use `iw` to confirm Wi-Fi association. |
| `dump` | Node details and addresses known to Mininet. |
| `distance sta1 ap1` | Distance between a station and an AP. |
| `sta1 ip -br addr` | Interfaces and IP addresses inside the station. |
| `sta1 ip route` | Routes inside the station. |
| `pingall` | Reachability between endpoints. The verified office baseline returned 0% dropped with 12/12 received. |

## Collect Wi-Fi metrics

```text
sta1 iw dev sta1-wlan0 link
ap1 iw dev ap1-wlan1 info
ap1 iw dev ap1-wlan1 station dump
```

- `link` shows the associated AP’s BSSID, SSID, frequency, reported RSSI, and current transmit bitrate.
- `info` shows the AP’s channel and transmit power.
- `station dump` lists associated clients and any retry and failure counters exposed by the driver. Count the station entries to get the AP’s client count.

Repeat for `sta2` on `ap3` and `sta3` on `ap4`. Record the wireless mode alongside RSSI. The office baseline disables `wmediumd`. Keep its `iw` readings distinct from wall-aware signal estimates.

## Measure latency, loss, and throughput

The wired test endpoint is `h1` at `192.168.30.10`. Both endpoints need `iperf3` available.

```text
sta1 ping -n -c 20 -i 0.2 192.168.30.10
h1 iperf3 -s -D -B 192.168.30.10 -p 5201
sta1 iperf3 -c 192.168.30.10 -p 5201 -t 10 -J
sta1 iperf3 -c 192.168.30.10 -p 5201 -t 10 -R -J
sta1 iperf3 -c 192.168.30.10 -p 5201 -u -b 5M -t 10 -J
```

| Test | What to record |
| --- | --- |
| `ping` | Round-trip latency and missed replies. |
| TCP `iperf3` | Station-to-server throughput. |
| TCP `iperf3 -R` | Server-to-station throughput. |
| UDP `iperf3 -u -b 5M` | Packet loss and jitter at an offered load of 5 Mbps. |
| `-J` | JSON output for the collector to parse. |

For a concurrent-client test, start additional `iperf3` servers on `h1` on ports `5202` and `5203`. Give each station its own port and start the tests together. Running each client command in the foreground measures one station at a time.

## Test weak coverage and compare channel plans

```text
py sta1.position
py sta1.setPosition('25,18,0')
sta1 iw dev sta1-wlan0 link
sta1 ping -n -c 20 -i 0.2 192.168.30.10
py sta1.setPosition('10,17,0')
```

Check the association after each move and keep disconnected samples in the results. For a channel comparison, start each saved JSON channel plan in a fresh run, confirm the actual channels with `iw ... info`, and repeat the same traffic tests at the same positions.

## Inspect segmentation and forwarding

```text
sta1 ip route get 192.168.30.10
sta1 ip neigh
sta1 ping -n -c 3 192.168.30.10
sta2 ping -n -c 3 192.168.30.10
sh ovs-vsctl show
sh ovs-vsctl --columns=name,tag,trunks list Port
sh ovs-ofctl dump-flows s1
```

Once the segmented topology is configured, verify that staff can reach `h1`, guests are blocked from the server network, and guests can reach their allowed test endpoint. When `s1` uses OpenFlow 1.3 with OSKen, inspect the rules with `sh ovs-ofctl -O OpenFlow13 dump-flows s1`.

Use `exit` to shut down the simulation. For more detailed checks, see the [manual testing runbook](MININET_WIFI_MANUAL_TESTING.md).
