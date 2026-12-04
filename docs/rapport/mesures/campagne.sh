#!/bin/bash
# Alternating off / on campaign on a running simulation.
# Usage: SIM_ID=<id> SIM_KEY=<key> bash campagne.sh <tag> <runs> [load]
#   tag   name of the condition, e.g. v5 (files moving-off-v5-*, moving-on-v5-*)
#   runs  number of off/on pairs
#   load  add 16 Mbit/s of background traffic (4 x 4 Mbit/s, load.py)
# The simulator's id and key come from the environment: never write them here.
set -u
: "${SIM_ID:?set SIM_ID}" "${SIM_KEY:?set SIM_KEY}"
D=$(cd "$(dirname "$0")" && pwd)
TAG=${1:?tag}; RUNS=${2:-3}; LOAD=${3:-}
LOG=${LOG_DIR:-$(mktemp -d)}; echo "logs in $LOG"
run() {   # $1 = off | on
  local L=
  if [ -n "$LOAD" ]; then python3 "$D/load.py" 150 "$1-$TAG" > "$LOG/load-$1-$i.log" 2>&1 & L=$!; sleep 4; fi
  python3 "$D/moving.py" "$1-$TAG" > "$LOG/moving-$1-$i.log" 2>&1
  grep -h written "$LOG/moving-$1-$i.log"
  [ -n "$L" ] && wait "$L"
}
for i in $(seq 1 "$RUNS"); do
  run off; sleep 10
  python3 "$D/autopilot.py" 175 > "$LOG/autopilot-$i.log" 2>&1 & A=$!; sleep 15
  run on; wait "$A"; sleep 10
done
echo done
