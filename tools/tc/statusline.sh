#!/usr/bin/env bash
# Claude Code status line for task-coordinator v3: shows, at the bottom of the
# terminal, what this session is doing on this clone (merger, device, waiting).
# It reads .tc/phase (written by `board.sh phase`) and local_device_number;
# both are local to the clone and never committed.
#
# Installed per clone in .claude/settings.local.json:
#   "statusLine": {"type": "command", "command": "bash tools/tc/statusline.sh"}
input="$(cat)"
# The session's folder, from the JSON Claude Code sends; JSON escapes backslashes.
dir="$(printf '%s' "$input" | sed -n 's/.*"current_dir"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n1 | sed 's/\\\\/\\/g')"
[ -n "$dir" ] && cd "$dir" 2>/dev/null
phase="$(head -n1 .tc/phase 2>/dev/null | tr -d '\r')"
n="$(sed -n 's/^number=//p' local_device_number 2>/dev/null | head -n1 | tr -d '\r')"
if [ -n "$phase" ]; then
  printf 'tc ▸ %s' "$phase"
elif [ -n "$n" ]; then
  printf 'tc ▸ DEVICE D%s' "$n"
fi
