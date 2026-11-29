# Decisions

One short record per major decision. Newest last.

## ADR-1 Split by layer, not by the names in the request (2026-11-29)

The request lists work under "yasser1" and "yasser2", but those lists cut
across the same files (the editor, the viewer, the builder). Splitting by
name would put two devices in the same 7,500-line editor and the same viewer.
**Decision:** D1 = simulator runtime, library API and viewer (plus the
restructure); D2 = editor, AI and checks. **Rejected:** by person (overlapping
files everywhere); by feature with regions in every file (fragile merges).

## ADR-2 Structure of `manual-test`, data local (2026-11-29)

`src/top/` keeps the `manual-test` shape: `main.py`, `libs/`, `resources/`,
and a local `data/` folder (Git ignores all but its README). Result CSVs and
anything personal or generated move there; experiment scripts move to
`src/top/experiments/`. **Rejected:** tracked `data/results/` at the root (it
is personal output, and the request says to keep it local).

## ADR-3 Simulator as a library: JSON-RPC over localhost with keys (2026-11-29)

Outside modules control a running simulation through a small JSON-RPC 2.0
server inside the simulation process, on 127.0.0.1. Each simulation has an id
and a key shown in the viewer; a registry directory lists running
simulations. Works the same when the simulator is compiled, because callers
only need the client. **Rejected:** importing the simulator in-process (needs
root and Mininet in the caller, impossible from a compiled binary); HTTP
framework (extra dependency); Unix sockets (TCP keeps the door open for an
AI running on another PC later).

## ADR-4 Enterprise Wi-Fi without third-party apps: hostapd's internal EAP server (2026-11-29)

hostapd 2.12 on this machine includes an EAP server and SAE (WPA3).
**Decision:** default `AuthService.kind = internal` (hostapd `eap_server=1`,
EAP user file generated from the auth DB per login decision), FreeRADIUS as
the alternative already used by the enterprise demo. Decisions (allow, VLAN)
come from `authdb.decide()` at run time.

## ADR-5 DHCP servers: dnsmasq default, plus udhcpd, Kea, ISC dhcpd (2026-11-29)

All four are packaged for Ubuntu 26.04 (checked with apt). dnsmasq stays the
default (lightweight, already used); BusyBox udhcpd is the smallest; Kea is
the maintained ISC server; ISC dhcpd is the classic one many guides use.

## ADR-6 Topology additions live in new top-level sections and node "x" keys (2026-11-29)

Node `params` must stay valid Mininet keyword arguments, so new per-node
settings go under `x`. The editor already preserves unknown keys, so older
files and older editors keep working.

## ADR-7 Check command: the unit tests (2026-11-29)

`python3 -m unittest discover -s tests`: no root, no Mininet, GUI tests skip
without a display. Live checks (`tests/checks/`, `tests/live_network_smoke.py`)
run on a Mininet-WiFi machine before the merge, not on every commit.

## ADR-8 Scope cut: no Windows build, no 802.11k/v/r roaming (2026-11-29)

The user removed both from the plan. **Decision:** the editor is built for
Linux only (`build/editor/build_linux.sh`, one CI job); the per-SSID
802.11k/v/r feature, its schema keys (`Roaming`, `Ssid.roaming`) and the
"roaming tour" routine generator are dropped. Routines that move stations
(manual path, random walk) stay. The existing roaming demos
(`experiments/check_enterprise.py --roam-*`, `benchmark_roaming.py`) are
working code the request did not name, so they stay until the user says
otherwise. **Rejected:** keeping Windows as "best effort" (untestable here,
and the user asked to remove it).
