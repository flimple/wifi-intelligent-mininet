# Network connectivity implementation

## Implementation overview

The primary simulation previously used an incomplete JSON loader: it created stations, APs and controllers, but ignored declared cables, hosts, switches and many parameters. The editor already implemented these features. The main runner now calls that existing builder rather than implementing network construction again. A new standard-library diagnostic module checks the resulting network after startup. Diagnostics never create links, install flows, change fail mode, select another controller or assign replacement addresses.

Existing working-tree changes were preserved, including the existing topology file, GUI source, controller application and audit document. This implementation does not modify those files. No dependency or controller was added.

## Files created or modified

| File | Changes |
| --- | --- |
| `src/top/main.py` | Replaced incomplete loader with delegation; added CLI options and fallback diagnostics; added lifecycle cleanup. |
| `src/top/libs/custom_edit.py` | Added optional validation argument to existing builder and editor runner; parses settings before allocation and invokes diagnostics after startup. |
| `src/top/libs/connectivity.py` | New modular settings parser, graph traversal, bounded command runner and runtime checks. |
| `tests/test_connectivity.py` | New isolated unit tests; no root privileges, network changes or Mininet installation required. |
| `docs/NETWORK_CONNECTIVITY_IMPLEMENTATION.md` | This implementation and networking explanation. |

## Code changes explained

### Main simulation (`src/top/main.py`)

Previously `json_topology(net, json_file)` manually called `addStation`, `addAccessPoint` and `addController`, selecting only a few JSON parameters. It did not iterate over `links`, `hosts` or `switches`.

The replacement is:

```python
def json_topology(json_file, validate=None):
    from libs.custom_edit import build_network, load_normalized
    data = load_normalized(json_file)
    return build_network(data, validate=validate)
```

The signature changes because `build_network` owns construction of `Mininet_wifi`, including medium and network constructor settings. Creating an empty network first would discard that existing functionality. `load_normalized` preserves normalized JSON directly; custom editor files still follow the editor's existing conversion path. Nothing writes back to the topology file.

`topology(json_file=TOPOLOGY_FILE, validate=None)` now accepts a path and optional validation override. Its `try/finally` stops the GUI and returned network when the CLI exits or GUI/CLI initialization raises. GUI JSON loading uses `apply_walls=False` because the reused builder already applies wall configuration. The pre-existing fallback topology remains available. A small definition dictionary describes its existing nodes, IPs, cables and controller assignments for the same validator; it constructs no new links.

The command entry point uses `argparse` for `--topology`, `--validate-connectivity` and `--no-validate-connectivity`. The validation flags are mutually exclusive and override the JSON setting. The existing launcher executes this main script in a child process, so no launcher replacement or duplicate launching mechanism is necessary. Its hidden-run log and output viewer receive diagnostic output normally.

### Existing builder (`src/top/libs/custom_edit.py`)

`build_network(nd, validate=None)` remains the only JSON network construction implementation. Its existing code handles static addresses through node parameters, class resolution, propagation, medium configuration, explicit wired/Wi-Fi/mesh/ad-hoc links, controller startup and per-datapath controller lists.

New code imports `parse_options` and `validate_network` using a relative import for package use and a direct import for `custom_edit.py --run`. It parses settings before creating resources. After the existing controller/datapath start loop it calls:

```python
try:
    validate_network(net, nd, validate)
except Exception as exc:
    print('[UNKNOWN] connectivity: unexpected diagnostic failure: %s' % exc)
```

This boundary keeps an unexpected diagnostic error from suppressing the interactive simulation. Invalid configuration fails earlier, before network allocation. `run_topology(path, gui=False, validate=None)` forwards the override; the editor's `--run` dispatch recognizes `--no-validate-connectivity`. JSON settings also apply to this path. Standalone Python exports continue to use their existing generated implementation and do not gain diagnostics automatically.

### Settings and graph logic (`src/top/libs/connectivity.py`)

`parse_options(data, enabled=None)` reads an optional top-level object:

```json
{
  "connectivity": {
    "enabled": true,
    "timeout": 20,
    "command_timeout": 2,
    "max_pairs": 64
  }
}
```

These values are the defaults. Durations must be finite numbers greater than zero and at most 120 seconds. `max_pairs` must be an integer from 1 to 4096. Booleans are rejected as numeric settings; unknown keys are rejected to expose misspellings. Explicit node addresses are parsed with `ipaddress.ip_interface`; this validator supports IPv4. The parser does not mutate input. Disabled validation skips runtime checks, but malformed settings/explicit IPs are still rejected during preflight.

`components(graph)` performs graph traversal over an adjacency dictionary. It includes isolated nodes. Controller nodes are excluded: a control channel does not transport endpoint data. Runtime wired links and verified station/AP associations contribute graph edges. Multiple groups produce FAIL; incomplete observations or unsupported mesh/ad-hoc graph coverage produce UNKNOWN. This is a Layer 2 structural diagnostic, not an IP route calculation. Deliberately separate networks can therefore produce a disconnected-components finding.

### Runtime checks (`Validator.run`)

1. Resolve each declared data-plane node using `net.get`.
2. Read namespace interfaces and addresses with `ip -j address show`. Compare runtime Mininet interface names against kernel interfaces. Missing interfaces or no data interfaces produce FAIL. Compare each explicit static IPv4 address and prefix against observed addresses. Missing endpoint IPv4 addresses also produce FAIL. Inspection errors produce UNKNOWN.
3. Check every declared wired link against the existing `net.links` interface pair. Missing cables produce FAIL. This proves object presence, not cable operational state; endpoint probes test resulting reachability.
4. For stations and cars, inspect each wireless interface with `iw dev INTERFACE link` and resolve the reported BSSID to the AP whose radio has that MAC address. Compare observed APs with explicit station-to-AP Wi-Fi definitions. A different/missing association produces FAIL with radio/range/security guidance. Inaccessible state produces UNKNOWN. No reassociation is attempted.
5. Report graph components.
6. Probe ordered station/car/host pairs, up to `max_pairs`, with `ping -n -c 1 -W 1 -w 1 ADDRESS` inside the source namespace. Up to eight probes run in parallel, so failing pings (about one second each) no longer use up the budget of the controller and flow-table checks. Each node is probed at its configured address when that address is present. Ordered pairs exercise both directions. PASS requires a received packet; nonzero ping exit is FAIL, while missing information/time budget/tool failures may be UNKNOWN. Omitted pairs are explicitly reported UNKNOWN. Fewer than two endpoints also produces UNKNOWN coverage.
7. Read each AP/switch OVS Bridge controller references and their `is_connected` values. All attached references must be connected for PASS. A disconnected/missing controller with an explicit nonempty start list produces FAIL; standalone bridges without a controller report SKIP, and unspecified controller intent yields UNKNOWN. Expected controller names are included in explanations. This does not independently compare live controller targets to configured addresses; those are configured by the existing builder.
8. Inspect `ovs-ofctl dump-flows` after ping, allowing reactive controllers an opportunity to install rules. Explicit `protocols` is passed through `-O` solely for this inspection. No rules, or only empty/drop actions, produces FAIL. At least one non-drop rule produces PASS for the flow table check. Endpoint pings remain the forwarding evidence. Inspection failure produces UNKNOWN, never an automatic OpenFlow version/fail-mode change.

Each result is stored as `(status, check, explanation)` and printed as `[PASS]`, `[FAIL]` `[UNKNOWN]` or `[SKIP]`. `validate_network` returns the result list for programmatic callers. Failures are advisory and do not prevent entering the CLI.

### Command bounding (`Validator.command`)

Every external check uses an argument list and `communicate(timeout=...)`. Namespace commands use `node.popen`, avoiding the node's shared interactive shell. Global OVS commands use `subprocess.Popen`. Each command receives the smaller of its per-command timeout and the remaining total monotonic-time budget. A timed-out process is killed and reaped. Once the budget is exhausted, remaining checks report UNKNOWN without launching commands. OVS database commands also set their own one-second timeout.

Validation runs synchronously between network initialization and interactive startup. Default external-command waiting is bounded by approximately 20 seconds overall, plus Python traversal/process cleanup overhead. The launcher GUI remains in its separate process. This budget does not bound Mininet construction, controller start routines or GUI initialization themselves.

## Execution flow

1. The existing launcher starts `src/top/main.py`, or the user runs it directly.
2. The runner resolves the selected topology path. If present, the editor's normalizer reads it.
3. The builder checks validation settings and explicit IPv4 syntax.
4. Existing builder code configures medium and propagation, creates all declared nodes, applies node parameters, configures wireless interfaces and adds only declared links.
5. The builder builds the network, starts controllers and starts each named AP/switch with its configured controller list.
6. Enabled diagnostics inspect state, test connectivity and report findings within the configured budget.
7. The builder returns the network; the viewer and CLI start. Failures remain visible in terminal output or the launcher's simulation log.
8. On normal CLI exit or GUI/CLI error, the main runner stops its viewer and network.

Example:

```sh
sudo -E python3 src/top/main.py --topology src/top/resources/topology.json
sudo -E python3 src/top/main.py --no-validate-connectivity
sudo -E python3 src/top/libs/custom_edit.py --run src/top/resources/topology.json --no-validate-connectivity
```

The supplied JSON has isolated hosts/switches and AP groups without a common backbone. Reporting this is expected; the implementation preserves its definitions.

## Networking concepts

**IP addresses and prefixes:** A static address such as `10.0.0.1/24` assigns an endpoint identity and specifies its local subnet. The existing builder passes this to Mininet. Validation compares both address and prefix. Giving endpoints addresses alone does not provide physical connectivity, forwarding or routes. No DHCP or new routing algorithm is introduced.

**Wi-Fi association:** A station must connect to an AP with compatible radio/security settings and sufficient signal. A requested JSON Wi-Fi link is intent; it does not prove the kernel completed association. The validator checks kernel state and Mininet bookkeeping together.

**OVS bridges and controllers:** An OVS AP/switch is a data-plane bridge. A controller connection carries OpenFlow control messages and does not guarantee that endpoint frames can cross the bridge. Existing JSON `start`, controller class/address/port and node `protocols`/`failMode` settings remain under the existing builder's control.

**OpenFlow forwarding:** Rules match packets and specify actions, potentially dropping, outputting, sending to the controller or moving through tables. A table-miss rule can allow reactive learning; an apparently nonempty table may still drop all relevant traffic. The implementation consequently separates controller status, rule inspection and endpoint ping results. Secure mode and explicit OpenFlow settings are never overridden. No NORMAL rule is installed and no standalone fallback is applied.

**Connectivity checks:** Ping exercises ARP resolution and ICMP request/reply delivery. A successful probe establishes reachability for that source/destination at that moment. Failure may reflect missing links, association, controller/rules, addressing or ICMP policy. One probe is deliberately inexpensive but can miss transient recovery; UNKNOWN means insufficient evidence, not success.

## Testing and verification

Executed `python3 -m unittest discover -s tests -v`: **9 tests passed**. Tests cover default/overridden options, invalid settings, invalid IP syntax, disconnected graph traversal, disabled checks causing no network access, timeout process cleanup, static-IP/link/ping failures, successful/failed wireless associations, and a connected controller with an empty flow table still failing forwarding inspection. Mocked runtime objects make these safe without root or network emulation.

Executed syntax compilation of all three affected Python modules with `PYTHONPYCACHEPREFIX=/tmp/wifi-connectivity-pycache python3 -m py_compile ...`: **passed**. An initial compilation attempt could not write into an existing library cache directory because of permissions; redirecting bytecode output to `/tmp` resolved that verification issue without changing directory ownership.

No privileged Mininet-WiFi simulation, live controller handshake, real kernel association, GUI session or actual ping was run. Test PASS results establish Python logic only, not emulated-network connectivity. No packages were installed.

## Limitations and future improvements

- Diagnostics are a startup snapshot, without monitoring, retries or controller/association settling delays. Slow startup can cause temporary failures; rerun via Python or use the CLI for investigation.
- A construction failure inside the builder now stops the half-built network before the error is raised, and unknown classes or link endpoints are rejected before anything is created. Main cleanup covers networks returned to it.
- The graph models wired links and infrastructure associations; mesh/ad-hoc graphs are explicitly UNKNOWN. It does not model VLANs, tunnels, routing or spanning tree.
- A wired link object does not prove carrier/administrative state. Missing declared interface-name intent beyond runtime Mininet interfaces is not independently reconstructed.
- Controller inspection verifies attached connection states, not target identity. OpenFlow inspection of non-OVS datapaths or incompatible default protocol negotiation yields UNKNOWN. Rules are not symbolically evaluated for each endpoint pair.
- Endpoints are pinged at their configured IPv4 address when present, otherwise at the first observed global IPv4 address. IPv6 and per-interface IP-list definitions require further work.
- Total budget and pair cap may omit probes on larger networks; omissions are reported. Ping is one packet per direction and does not characterize loss, throughput or application availability.
- The editor keeps file keys it does not model (such as this `connectivity` block) when it saves, in both formats. Normalized input is not rewritten by the runner.
- Standalone exported scripts do not automatically import these diagnostics. The primary launcher and editor's direct run path do.
- Potential next work includes integration fixtures on an isolated Mininet host, controller target comparison, explicit per-interface expectations and optional bounded settling/retry logic.

## Repeated viewer warnings for disconnected hosts

The supplied topology declares `h1` with `10.0.0.4/8` but has no wired link
to it. Both `main.py` (`json_topology`) and `custom_edit.py --run`
(`run_topology`) call `load_normalized` and the same `build_network`.
Mininet's `configHosts()` calls `host.defaultIntf()` during construction;
an interface-less host produces the single expected startup warning. An IP
parameter alone cannot assign an address to a nonexistent interface.

`main.py` additionally starts `WifiGUI`; the editor runner does so only with
`--gui`. The repeated call chain was:

```text
WifiGUI.start() -> _data() -> snapshot() -> _info(host, 'host') -> node.IP()
WifiGUI._loop() -> _data() -> snapshot() -> _info(host, 'host') -> node.IP()
node.IP() -> node.intf(None) -> node.defaultIntf() -> warning
```

The bridge polls every `refresh=0.3` seconds. It builds a fresh snapshot even
when unchanged data is not sent to the window. `_info()` previously called
`IP()` unconditionally for hosts, stations and cars. Mininet prints the warning
before the missing interface causes an exception, so the existing exception
handler did not prevent terminal flooding. This is bridge polling in the
Mininet process, not the Tk rendering loop or a CLI command.

`custom_gui.py` now checks the live `intfs`/`wintfs` collections before that
lookup. An interface-less endpoint remains in the snapshot with no runtime IP;
the viewer does not substitute its configured IP. Nodes with interfaces still
use their normal `IP()` implementation, including wireless endpoints. The
check runs on every snapshot so adding or removing interfaces is reflected.
No logging filters, network changes, automatic links, or CLI changes were
introduced. Startup warnings and connectivity FAIL/UNKNOWN findings remain
visible; GUI polling, tooltips, controls and both CLI entry points remain intact.

`tests/test_gui_snapshot.py` exercises repeated snapshots of an unlinked host,
ensures `IP()` is never called for it, verifies live interface addition/removal
and runtime addresses, and checks station/car IP details with wireless-only
interfaces. `python3 -m unittest discover -s tests -v` passes all **11 tests**.
These tests require neither root nor a display nor Mininet. Installed Mininet
source was inspected to confirm the warning path; a privileged topology run
and interactive GUI/CLI session were not performed.

## Office baseline startup verification

The office baseline uses HFSC on all five wired links at the configured
1 Gbps rate and 1 ms delay. The association retry handles a scan or connect
already in progress and checks the station's observed BSSID again before
reporting a warning. A standalone bridge with no configured controller
reports `SKIP`. A flow-table `PASS` confirms that a non-drop rule is present.
Endpoint ping results establish reachability.

In the live office baseline restart on 2026-11-27, all three stations joined
their expected APs and all 12 directed startup pings passed. All five
flow-table checks passed and the standalone controller checks reported
`SKIP`. The startup log showed no HTB or Wi-Fi retry warnings. The live
verification used the startup output. Direct inspection with
`sh tc qdisc show dev s1-eth1` remains unrecorded.
