# data/ — your local files (not in Git)

Everything in this folder stays on your computer. Git ignores it, except
this README. That keeps the repository clean: only code, docs and the example
topologies in `../resources/` are shared.

| Folder / file | What goes there | Written by |
|---|---|---|
| `topology.json` | the topology `main.py` runs by default (falls back to `../resources/topology.json`) | the editor |
| `topologies/` | other topologies you save | the editor |
| `results/` | measurement CSVs, benchmark output | `experiments/collect_wifi.py`, `experiments/benchmark_roaming.py` |
| `ai/` | AI datasets, trained models, heatmaps | `src/ai/` |
| `auth/` | the authentication database (accounts, attributes, VLAN rules) | the editor, the simulator |
| `logs/` | simulation logs | the launcher |

The examples in `../resources/` (`topology.json`, `office_baseline.json`)
are tracked; copy one here to start from it.
