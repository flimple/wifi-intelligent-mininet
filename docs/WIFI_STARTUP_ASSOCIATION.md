# Wi-Fi startup association

The default topology passed wired-link and IP checks, but its stations started disconnected. A scan and manual join let `sta3` reach `h1` with wmediumd interference enabled.

## Changes

1. Update the shared topology builder to verify explicitly declared infrastructure links after AP startup. For a disconnected station on an open network in interference mode, scan and retry joining the intended BSSID within a bounded startup window.
2. Keep the existing Mininet-WiFi authentication path for secured networks. Preserve existing associations and respect the configured AP range.
3. Resolve the kernel-reported BSSID to the running AP in the startup validator. Report skipped pings for confirmed disconnected stations that have no alternate declared path. Give ping a shorter deadline than its subprocess timeout.
4. Cover association recovery, incorrect BSSIDs, and skipped probes with automated tests.

## Verification

Run `python3 -m unittest discover -s tests`. On the Mininet host, exit any existing simulation, then start the saved topology with `sudo python3 src/top/libs/custom_edit.py --run src/top/resources/topology.json`.

Check that `sta3 iw dev sta3-wlan0 link` reports `ap2-ssid` without a manual scan or join. Ping from `sta3` to `10.0.0.4` and from `h1` to `10.0.0.3`. Both checks should report zero loss and zero duplicates. The default placement puts `sta1` about 45 metres from its declared AP, whose configured range is 40 metres.
