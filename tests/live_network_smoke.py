"""Exercise the shared topology builder with live Mininet-WiFi interfaces."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
SSID = "wifi-smoke"
STATION_IP = "10.240.0.2"
HOST_IP = "10.240.0.3"


def command(*args, node=None):
    launch = subprocess.Popen if node is None else node.popen
    with launch(list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
        try:
            stdout, stderr = process.communicate(timeout=3)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.communicate()
            raise RuntimeError(f"{' '.join(args)} timed out") from exc
        if process.returncode:
            where = f" on {node.name}" if node else ""
            raise RuntimeError(f"{' '.join(args)}{where}: {stderr.strip() or stdout.strip()}")
        return stdout


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def check_interface(node, interface, address=None, carrier=False):
    output = command("ip", "-j", "address", "show", "dev", interface, node=node)
    info = json.loads(output)[0]
    flags = info["flags"]
    require("UP" in flags, f"{node.name}/{interface} is administratively down")
    if carrier:
        require("LOWER_UP" in flags, f"{node.name}/{interface} has no carrier")
    if address:
        require(
            any(ip.get("local") == address and ip.get("prefixlen") == 24
                for ip in info["addr_info"]),
            f"{node.name}/{interface} is missing {address}/24",
        )


def check_forwarding(source, interface, destination):
    route = json.loads(command("ip", "-j", "route", "get", destination, node=source))[0]
    require(route.get("dev") == interface, f"{source.name}: unexpected route {route}")
    command("ping", "-n", "-I", interface, "-c", "1", "-W", "1", destination, node=source)
    neighbors = json.loads(command(
        "ip", "-j", "neigh", "show", "to", destination, "dev", interface, node=source,
    ))
    require(any(entry.get("lladdr") for entry in neighbors),
            f"{source.name}: ARP did not resolve {destination} on {interface}")


def check_until_ready(label, check):
    deadline = time.monotonic() + 10
    while True:
        try:
            check()
        except RuntimeError as exc:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"{label}: {exc}") from exc
            time.sleep(0.25)
        else:
            print(f"PASS {label}", flush=True)
            return


def run_smoke(interference):
    sys.path.insert(0, str(ROOT / "src" / "top"))
    from libs.connectivity import validate_network
    from libs.custom_edit import build_network

    topology = {
        "network": {
            "wmediumd": interference,
            "interference": interference,
        },
        "stations": [{"name": "smsta", "params": {
            "ip": f"{STATION_IP}/24", "position": "2,1,0",
        }}],
        "hosts": [{"name": "smhost", "params": {"ip": f"{HOST_IP}/24"}}],
        "accessPoints": [{"name": "smap", "params": {
            "ssid": SSID, "mode": "g", "channel": "1", "position": "1,1,0",
            "cls": "OVSKernelAP", "failMode": "standalone", "dpid": "0000000000000240",
        }}],
        "links": [
            {"type": "wired", "node1": "smap", "node2": "smhost"},
            {"type": "wifi", "node1": "smsta", "node2": "smap"},
        ],
        "start": {"smap": []},
    }
    net = build_network(topology, validate=False)
    try:
        station, host, ap = net.get("smsta", "smhost", "smap")
        station_radio = next(iter(station.wintfs.values())).name
        ap_radio = next(iter(ap.wintfs.values())).name
        cables = ap.connectionsTo(host)
        require(len(cables) == 1, f"expected one AP-to-host cable, found {len(cables)}")
        ap_cable, host_cable = cables[0]
        ap_port, host_port = ap_cable.name, host_cable.name

        def check_bridge():
            ports = command("ovs-vsctl", "--timeout=2", "list-ports", ap.name).splitlines()
            require({ap_port, ap_radio} <= set(ports), f"{ap.name}: unexpected bridge ports {ports}")
            for port in (ap_port, ap_radio):
                ofport = command("ovs-vsctl", "--timeout=2", "get", "Interface", port, "ofport")
                require(ofport.strip().isdigit() and int(ofport) > 0,
                        f"{ap.name}/{port}: invalid OpenFlow port {ofport.strip()}")

        def check_association():
            output = command("iw", "dev", station_radio, "link", node=station)
            require(output.startswith("Connected to ") and f"SSID: {SSID}" in output,
                    f"{station.name}/{station_radio}: {output.strip()}")

        check_until_ready("wired host interface and carrier",
                          lambda: check_interface(host, host_port, HOST_IP, carrier=True))
        check_until_ready("AP wired interface and carrier",
                          lambda: check_interface(ap, ap_port, carrier=True))
        check_until_ready("AP radio interface", lambda: check_interface(ap, ap_radio))
        check_until_ready("station radio and IPv4 address",
                          lambda: check_interface(station, station_radio, STATION_IP))
        check_until_ready("station association to the test AP", check_association)
        check_until_ready("OVS wired and wireless bridge ports", check_bridge)
        check_until_ready("station to host route, ICMP and ARP",
                          lambda: check_forwarding(station, station_radio, HOST_IP))
        check_until_ready("host to station route, ICMP and ARP",
                          lambda: check_forwarding(host, host_port, STATION_IP))

        # Check the startup diagnostics once the live network has settled.
        results = {check: status for status, check, _ in validate_network(net, topology)}
        expected_checks = (
            "smap interfaces", "smsta interfaces", "smhost interfaces",
            "smsta static IP", "smhost static IP", "smap--smhost wired link",
            "smsta association", "components", "smsta -> smhost", "smhost -> smsta",
        )
        failed = [f"{check} ({results.get(check, 'missing')})" for check in expected_checks
                  if results.get(check) != "PASS"]
        require(not failed, f"startup validator: {', '.join(failed)}")
        print("PASS startup connectivity diagnostics", flush=True)
    finally:
        net.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interference", action="store_true", help="enable wmediumd interference")
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.exit(2, "Live smoke test requires root on an idle Mininet-WiFi host.\n")
    required = ["ip", "iw", "ping", "ovs-vsctl", "hostapd"]
    if args.interference:
        required.append("wmediumd")
    missing = [program for program in required if not shutil.which(program)]
    if missing:
        parser.exit(2, f"Missing required commands: {', '.join(missing)}\n")
    try:
        bridges = command("ovs-vsctl", "--timeout=2", "list-br")
        require("smap" not in bridges.splitlines(), "OVS bridge smap already exists")
        run_smoke(args.interference)
    except Exception as exc:
        parser.exit(1, f"FAIL {exc}\n")


if __name__ == "__main__":
    main()
