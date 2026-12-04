# How the report's measurements were made

These scripts produced every measured number of the report
(`docs/rapport/latex/rapport.pdf`). They talk to a **running** simulation
through its local API; the simulation id and key are read from the
environment (`SIM_ID`, `SIM_KEY`) and must never be written in a file.

## 1. Measure (simulation running, office topology)

| Script | What it does | Output in `docs/rapport/data/` |
|---|---|---|
| `moving.py <cond>` | 2 min of pings (0.2 s) from the moving stations sta1/sta2 to their gateway; signal, AP changes and gaps over time | `moving-<cond>-<time>.json` |
| `autopilot.py <seconds>` | Runs the Intelligent Wi-Fi auto-pilot headless (same steps as the add-on button) | log only |
| `load.py <seconds> <tag>` | 4 parked stations send 4 Mbit/s UDP each with iperf3 (started in the background) | `load-<tag>-<time>.json` |
| `calib.py` | Probe station walks a 4 m grid and records every AP's signal (radio-map calibration) | `calib-<time>.json` |
| `sticky.py <cond>` | Forces parked stations onto a distant AP, then pings | `sticky-<cond>-<time>.json` |
| `campagne.sh <tag> <runs> [load]` | Alternates runs without (`off-<tag>`) and with the AI (`on-<tag>`) | the files above |

Example: `SIM_ID=... SIM_KEY=... bash docs/rapport/mesures/campagne.sh v5 3`

## 2. Analyse (offline, from the JSON files)

| Script | What it gives |
|---|---|
| `compare.py <cond>...` | Per station: loss %, time below −75 dBm, AP changes, longest gap |
| `stats.py <off conds> <on conds>` | Exact permutation test on per-run loss. Report result: `stats.py off-v2,off-v3,off-v5 on-v5` → p = 0.0116 (133/11440) |
| `load_analysis.py` | Loss per signal band, with vs without load, against the model |
| `model_compare.py` | Logistic regression vs random forest, held-out by run → `model-compare-*.json` |

Loss rule (in `compare.loss_pct`): a final missing block that starts at
≥ 125 s is not counted, because the ping started late.

## 3. Train the models

    python3 src/ai/loss_model.py fit 'docs/rapport/data/moving-*.json'
    python3 src/ai/coverage.py <plan.json> docs/rapport/data/calib-*.json

## 4. Build the report

    cd docs/rapport/latex
    python3 build_data.py ../data/coverage-20261204.json   # tables, macros, charts from the data
    latexmk -pdf rapport.tex                                # also notes_personnelles.tex

`build_data.py` writes `latex/data/*` (tables, macros, chart data) and the
coverage figures; the chapters are in `latex/chapitres/`, the style in
`latex/wifi.sty`, the diagrams in `latex/figures/tikz/`.
