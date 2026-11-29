#!/usr/bin/env bash
# Run one worker turn on an OmniRoute model.
#
#   omni-turn.sh <model-id> <prompt-file>            agent turn (default)
#   omni-turn.sh --text <model-id> <prompt-file>     plain completion to stdout
#
# Agent turn: starts a headless Claude Code session whose requests go to the
# gateway, so the model can read the brief, edit files and commit like any
# other worker. It may edit files and run git; nothing else.
#
# Text turn: one chat completion, no tools. Use it when the model cannot
# drive tools; the caller saves the output and writes the report.
#
# Environment (optional):
#   OMNIROUTE_URL      gateway root, default http://localhost:20128
#   OMNIROUTE_API_KEY  gateway key
#
# Exit status is non-zero when the turn could not run. The caller then uses
# the role's fallback model from the roster.
set -euo pipefail

mode="agent"
if [ "${1:-}" = "--text" ]; then
  mode="text"
  shift
fi

if [ $# -ne 2 ]; then
  echo "usage: omni-turn.sh [--text] <model-id> <prompt-file>" >&2
  exit 2
fi

model="$1"
prompt_file="$2"
[ -r "$prompt_file" ] || { echo "cannot read prompt file: $prompt_file" >&2; exit 2; }

url="${OMNIROUTE_URL:-http://localhost:20128}"
url="${url%/}"
url="${url%/v1}"

# A placeholder token keeps the user's own Anthropic credentials from being
# sent to the gateway when no gateway key is set.
token="${OMNIROUTE_API_KEY:-omniroute-local}"

if ! curl -s -m 4 -o /dev/null -H "Authorization: Bearer ${token}" "${url}/v1/models"; then
  echo "gateway not answering at ${url}" >&2
  exit 3
fi

if [ "$mode" = "text" ]; then
  command -v jq >/dev/null 2>&1 || { echo "text mode needs jq" >&2; exit 2; }
  jq -n --arg model "$model" --rawfile prompt "$prompt_file" \
    '{model: $model, messages: [{role: "user", content: $prompt}]}' |
    curl -sS -m 600 --fail-with-body "${url}/v1/chat/completions" \
      -H "Authorization: Bearer ${token}" \
      -H "Content-Type: application/json" \
      -d @- |
    jq -er '.choices[0].message.content'
  exit 0
fi

command -v claude >/dev/null 2>&1 || { echo "claude CLI not found" >&2; exit 2; }

# The base URL is the gateway root: Claude Code appends /v1/messages itself.
env -u ANTHROPIC_API_KEY \
  ANTHROPIC_BASE_URL="$url" \
  ANTHROPIC_AUTH_TOKEN="$token" \
  claude -p \
  --model "$model" \
  --permission-mode acceptEdits \
  --allowedTools "Read,Edit,Write,Glob,Grep,Bash(git *)" \
  <"$prompt_file"
