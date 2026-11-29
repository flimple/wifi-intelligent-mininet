#!/usr/bin/env bash
# Run the relay unattended: one fresh headless Claude Code session per turn,
# on the model the baton names, until the baton says STOP.
#
# Each turn costs what it would cost to clear the session, switch model and
# say "check what you have to do": nothing is carried between turns and no
# session sits in the middle dispatching.
#
#   tools/tc/relay.sh            run from the project root
#
# The baton is <root>/handoff/NEXT. <root> is docs for a single device, and
# docs/devices/D<n> on a multi-device project, where n is read from
# local_device_number. Its first line that is not a comment is
#   <model> <ROLE> <task> <claude|omniroute> [fallback-model]
# or
#   STOP <reason>
#
# Environment (optional):
#   TC_ROOT          the workflow folder, overriding the detection above
#   TC_MAX_TURNS     stop after this many turns (default 40)
#   TC_CLAUDE_FLAGS  flags for each session (default: --permission-mode acceptEdits)
#
# Usage per turn is appended to .tc/usage.tsv when jq is installed.
set -u

root="${TC_ROOT:-}"
if [ -z "$root" ]; then
  n="$(sed -n 's/^number=//p' local_device_number 2>/dev/null | head -n1 | tr -d '\r')"
  if [ -n "$n" ]; then root="docs/devices/D${n}"; else root="docs"; fi
fi
next_file="${root}/handoff/NEXT"
max_turns="${TC_MAX_TURNS:-40}"
read -r -a flags <<<"${TC_CLAUDE_FLAGS:---permission-mode acceptEdits}"
here="$(cd "$(dirname "$0")" && pwd)"
usage_log=".tc/usage.tsv"

[ -r "$next_file" ] || { echo "relay: $next_file not found; run from the project root" >&2; exit 2; }
command -v claude >/dev/null 2>&1 || { echo "relay: claude CLI not found" >&2; exit 2; }

read_next() {
  grep -v -e '^[[:space:]]*#' -e '^[[:space:]]*$' "$next_file" | head -n1
}

# run_turn <model> <role> <task> <prompt>
run_turn() {
  local model="$1" role="$2" task="$3" prompt="$4" out rc
  if command -v jq >/dev/null 2>&1; then
    out="$(claude -p --model "$model" "${flags[@]}" --output-format json "$prompt")"
    rc=$?
    printf '%s\n' "$out" | jq -r '.result // empty' 2>/dev/null || printf '%s\n' "$out"
    mkdir -p "$(dirname "$usage_log")"
    [ -s "$usage_log" ] || printf 'date\ttask\trole\tmodel\tinput\toutput\tcost_usd\n' >"$usage_log"
    printf '%s\n' "$out" | jq -r --arg d "$(date +%F)" --arg t "$task" --arg r "$role" --arg m "$model" \
      '[$d, $t, $r, $m, (.usage.input_tokens // ""), (.usage.output_tokens // ""), (.total_cost_usd // "")] | @tsv' \
      >>"$usage_log" 2>/dev/null
    return $rc
  fi
  claude -p --model "$model" "${flags[@]}" "$prompt"
}

turn=0
while [ "$turn" -lt "$max_turns" ]; do
  line="$(read_next)"
  if [ -z "$line" ]; then
    echo "relay: $next_file is empty; nothing to do"
    exit 0
  fi

  read -r model role task via fallback <<<"$line"
  if [ "$model" = "STOP" ]; then
    echo "relay: ${line}"
    exit 0
  fi
  if [ -z "${via:-}" ]; then
    echo "relay: cannot read baton line: $line" >&2
    exit 2
  fi

  turn=$((turn + 1))
  echo "relay: turn ${turn}: ${role} ${task} on ${model} (${via})"

  prompt="You are running unattended in the task-coordinator relay as ${role}, task ${task}. Follow CLAUDE.md: your workflow files are under ${root}/. Read your role file and the brief, take this one turn exactly as the role file says, close the turn (${root}/handoff/STATUS.md and ${root}/handoff/NEXT), then stop. Nobody can answer questions during this run: if you need the user, write it under 'Waiting on the user' in STATUS, set NEXT to 'STOP <reason>', and stop."

  if [ "$via" = "omniroute" ]; then
    prompt_file="$(mktemp)"
    printf '%s\n' "$prompt" >"$prompt_file"
    "$here/omni-turn.sh" "$model" "$prompt_file"
    rc=$?
    rm -f "$prompt_file"
  else
    run_turn "$model" "$role" "$task" "$prompt"
    rc=$?
  fi

  if [ "$rc" -ne 0 ] || [ "$(read_next)" = "$line" ]; then
    if [ -n "${fallback:-}" ] && [ "$fallback" != "$model" ]; then
      echo "relay: ${model} did not complete the turn; retrying on ${fallback}"
      run_turn "$fallback" "$role" "$task" "$prompt The model first assigned to this turn (${model}) could not run it; note that in STATUS History. If you are the subboss taking a boss turn, follow ${root}/roles/SUBBOSS.md first."
      rc=$?
    fi
  fi

  if [ "$rc" -ne 0 ]; then
    echo "relay: turn failed (exit ${rc}); stopping" >&2
    exit 1
  fi
  if [ "$(read_next)" = "$line" ]; then
    echo "relay: the baton did not move after ${role} ${task}; stopping" >&2
    exit 4
  fi
done

echo "relay: reached TC_MAX_TURNS=${max_turns}; run again to continue"
exit 0
