# Add-ons: your own intelligent Wi-Fi

The app builds and runs the network; what it *does* intelligently is up to
you. An add-on is a Python file in `src/top/addons/` that the simulator
viewer runs (Tools > Add-ons). The folder is yours: Git keeps only its
`.gitkeep`.

## Make one

1. Start a simulation from the launcher.
2. Viewer: **Tools > Add-ons > New...**, give it a name. It writes
   `src/top/addons/<name>.py` from a template and lists it.
3. Edit the file, **Refresh**, pick it, **Run**. Its output appears in
   **Tools > Output**; **Stop** ends an agent.

## The file

```python
NAME = 'Smart channels'
DESCRIPTION = 'Moves busy APs to a free channel.'
EVERY_S = 10            # 0 = run once; > 0 = an agent, runs again every 10 s

def run(sim, log):
    for ap in sim.devices()['aps']:
        m = dict((x['kind'], x['values'])
                 for x in sim.get_measures(ap, ['channel', 'airtime']))
        if m['airtime']['busy_pct'] > 70:
            sim.set_band(ap, '5')
            log('%s moved to 5 GHz' % ap)
```

`sim` is the simulator API, the same object an outside program gets from
`src.top.libs.custom_gui.connect(id, key)`. So an add-on can also run as
a separate program, on its own computer clock, without changes. Everything
it can do is in `src/top/libs/custom_gui.py` (section "simulator API:
formats and error codes"):

| Area | Calls |
|---|---|
| Devices | `devices()`, `get_stats(device)` |
| Measures | `get_measures(device, kinds, target, count)`: rssi, association, bitrate, ping, packet_loss, throughput, jitter, clients, channel, noise, airtime, flows, routes, firewall, dhcp_leases... |
| Movement | `get_position`, `set_position`, `take_control`, `release_control`, `create_routine`, `start_routine`, `stop_routine` |
| Radio | `set_channel(ap, n)`, `set_band(ap, '2.4' / '5')`, `force_connect(sta, ap)`, `force_disconnect(sta)` |
| Security | `ban_ip`, `allow_ip`, `get_ip_list`, `auth_reload()` |
| Display | `heatmap_load(data)`, `heatmap_enable`, `heatmap_clear` |
| Clock | `get_clock()`, `set_clock('08:00')` |
| Shell | `run_commands(device, ['iw dev ...'])` |

Every call that changes the network refreshes it before returning, and
runs one node command at a time with the viewer and the API.

## Ideas

- **Load balancing**: move stations off an AP whose `clients` count is high
  (`force_connect`).
- **Channel planning**: `src/ai/planner.py`'s `plan_channels` /
  `auto_switch` as an agent.
- **Coverage map**: `planner.heatmap(...)` then `sim.heatmap_load(h)`.
- **Security**: ban an IP that pings too much (`get_measures(..,
  'traffic')`, `ban_ip`).
- **AI**: collect rows with `get_measures`, train
  `src/ai/forest.RandomForest`, act on its predictions.
