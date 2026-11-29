#!/usr/bin/env bash
# Report which models this machine can dispatch work to.
# Also reports earlier versions of the skill, the project layout and the
# git setup that multi-device work needs.
# Prints key=value lines. Changes nothing. Exits 0 even when nothing is found.
#
# Environment (all optional):
#   OMNIROUTE_URL      gateway root, default http://localhost:20128
#   OMNIROUTE_API_KEY  gateway key, sent as a Bearer token
set -u

url="${OMNIROUTE_URL:-http://localhost:20128}"
url="${url%/}"
url="${url%/v1}"

if command -v claude >/dev/null 2>&1; then
  echo "claude_cli=yes"
  echo "claude_version=$(claude --version 2>/dev/null | head -n1)"
else
  echo "claude_cli=no"
fi

# Earlier versions of this skill (v1 task-coordinator, v2 task-coordinator-v2)
# and which workflow layout this project uses. Nothing is removed here.
for name in task-coordinator task-coordinator-v2 task-coordinator-v3; do
  case "$name" in task-coordinator) ver=v1 ;; *) ver="${name##*-}" ;; esac
  for dir in "${PWD}/.claude/skills/${name}" "${HOME}/.claude/skills/${name}"; do
    if [ -L "$dir" ]; then
      echo "skill=${dir} version=${ver} kind=symlink target=$(readlink -f "$dir" 2>/dev/null || readlink "$dir")"
    elif [ -d "$dir" ]; then
      state="clean"
      if [ -d "$dir/.git" ] && command -v git >/dev/null 2>&1; then
        [ -n "$(git -C "$dir" status --porcelain 2>/dev/null)" ] && state="local-changes"
        [ -z "$(git -C "$dir" remote 2>/dev/null)" ] && state="no-remote"
      else
        state="not-a-git-clone"
      fi
      echo "skill=${dir} version=${ver} kind=directory state=${state}"
    fi
  done
done

h=docs/handoff
if grep -qs '^Workflow layout: 3' "$h/DEVICES.md"; then
  echo "project_layout=3"
  sed -n 's/^\(Devices\|Mode\|Board branch\|Merger device\|Setup\): */\1=/p' "$h/DEVICES.md" | tr -d '`\r' | sed 's/^/project_/; s/ /_/'
elif grep -qs '^Workflow layout: 2' "$h/ROSTER.md" && [ -f "$h/NEXT" ]; then
  echo "project_layout=2"
elif [ -f "$h/ROSTER.md" ]; then
  echo "project_layout=2-early"
elif [ -f "$h/STATUS.md" ]; then
  echo "project_layout=1"
else
  echo "project_layout=none"
fi
if [ -f local_device_number ]; then
  echo "local_device_number=$(sed -n 's/^number=//p' local_device_number | tr -d '\r')"
fi
if command -v git >/dev/null 2>&1 && git rev-parse --git-dir >/dev/null 2>&1; then
  echo "git_branch=$(git branch --show-current 2>/dev/null)"
  echo "git_remote=$(git remote get-url origin 2>/dev/null || echo none)"
  [ "$(git rev-parse --git-dir)" != "$(git rev-parse --git-common-dir)" ] && echo "git_worktree=yes"
else
  echo "git_repo=no"
fi

# Is this session itself already routed through a gateway?
if [ -n "${ANTHROPIC_BASE_URL:-}" ]; then
  echo "session_base_url=${ANTHROPIC_BASE_URL}"
fi

if command -v omniroute >/dev/null 2>&1; then
  echo "omniroute_cli=yes"
else
  echo "omniroute_cli=no"
fi
[ -d "${HOME}/.omniroute" ] && echo "omniroute_data_dir=${HOME}/.omniroute"

echo "omniroute_url=${url}"

if ! command -v curl >/dev/null 2>&1; then
  echo "omniroute_running=unknown"
  echo "note=curl not found, cannot probe the gateway"
  exit 0
fi

body_file="$(mktemp)"
trap 'rm -f "$body_file"' EXIT

auth=()
[ -n "${OMNIROUTE_API_KEY:-}" ] && auth=(-H "Authorization: Bearer ${OMNIROUTE_API_KEY}")

code="$(curl -s -m 4 -o "$body_file" -w '%{http_code}' "${auth[@]}" "${url}/v1/models" 2>/dev/null)"
code="${code:-000}"

case "$code" in
  000)
    echo "omniroute_running=no"
    exit 0
    ;;
  401 | 403)
    echo "omniroute_running=yes"
    echo "omniroute_auth=key-required"
    echo "note=set OMNIROUTE_API_KEY (gateway dashboard, Endpoints) and run again"
    exit 0
    ;;
  200)
    echo "omniroute_running=yes"
    echo "omniroute_auth=ok"
    ;;
  *)
    echo "omniroute_running=unknown"
    echo "note=${url}/v1/models answered HTTP ${code}"
    exit 0
    ;;
esac

# Model ids. "free_hint=yes" only means the id says free; it is not a price.
if command -v jq >/dev/null 2>&1; then
  ids="$(jq -r '.data[]?.id // empty' "$body_file" 2>/dev/null)"
else
  ids="$(grep -o '"id"[[:space:]]*:[[:space:]]*"[^"]*"' "$body_file" | sed 's/.*"\([^"]*\)"$/\1/')"
fi

count=0
while IFS= read -r id; do
  [ -z "$id" ] && continue
  count=$((count + 1))
  case "$id" in
    *free* | *Free* | *FREE*) echo "model=${id} free_hint=yes" ;;
    *) echo "model=${id} free_hint=no" ;;
  esac
done <<<"$ids"
echo "omniroute_models=${count}"
