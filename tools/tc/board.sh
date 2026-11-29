#!/usr/bin/env bash
# The public device board: docs/handoff/DEVICE_HANDOFFS.md on the board branch.
#
# Every change is made on a fresh copy of the remote board in a private
# worktree (.tc/board) and pushed. A rejected push means another device
# changed the board first, so the change starts over from the new board.
# The push is the lock: two devices can never both hold one number.
#
#   board.sh id                     print this clone's device id (creates it)
#   board.sh show                   print the board as it is on the remote
#   board.sh mine                   rows this device holds, and its current number
#   board.sh refresh                fetch everything and pull this branch; run it
#                                   before reading any project file
#   board.sh feed [count]           recent board changes and branch commits: what
#                                   the other devices did
#   board.sh claim <n> [workflow]   reserve device number n; workflow none | boss-worker
#   board.sh claim next [workflow]  reserve the lowest open number
#   board.sh wait-setup [minutes]   wait until the merger has pushed the finished
#                                   setup (default 720 minutes), then pull
#   board.sh preflight              right after the lock: can this repository run the
#                                   workflow here (pushes to the board branch, device
#                                   branches)? Creates and deletes a probe branch
#   board.sh phase <text>           what this session is doing now, for the
#                                   status line (.tc/phase, local only)
#   board.sh set <state> [note]     working | blocked | done, for your current number
#   board.sh all-done               exit 0 when every device is done or merged
#   board.sh merger                 become the designated merger (any device may,
#                                   once the user confirmed; refused while another
#                                   device holds the merge reservation)
#   board.sh merge-reserve [--takeover]
#                                   reserve the merge: only when every device is
#                                   done, and only one device at a time. --takeover
#                                   only after the user confirmed the holder is gone
# Merger only (the device id in DEVICES.md):
#   board.sh reopen <n> <note>      send a done device back
#   board.sh release <n> [note]     free a claim (only after the user agreed)
#   board.sh merged <n>             record that device n was merged (needs the reservation)
#   board.sh merge-finish           every device merged: close the reservation
#   board.sh merge-abandon          give the reservation back without finishing
#
# Exit status: 0 ok, 1 not all done (all-done), 2 usage, 3 identity problem,
# 4 remote problem, 5 refused.
#
# Environment (optional): TC_REMOTE (default origin), TC_BOARD_BRANCH (used by
# wait-setup before DEVICES.md exists here; default: the current branch), TC_WAIT_INTERVAL
# (seconds between wait-setup checks; default 30)
set -u

local_file="local_device_number"
board_rel="docs/handoff/DEVICE_HANDOFFS.md"
devices_rel="docs/handoff/DEVICES.md"
remote="${TC_REMOTE:-origin}"
wt=".tc/board"

die() {
  code="$1"
  shift
  echo "board: $*" >&2
  exit "$code"
}

[ -d .git ] || [ -f .git ] || die 2 "run from the project root (the folder with .git)"

# Local only, no remote needed: what this session is doing, for the status line.
if [ "${1:-}" = "phase" ]; then
  shift
  mkdir -p .tc
  printf '%s\n' "$*" | tr -d '\r' >.tc/phase
  exit 0
fi

# setup_state <DEVICES.md text>: in-progress | done (a missing line means done)
setup_state() {
  case "$(printf '%s\n' "$1" | sed -n 's/^Setup:[[:space:]]*//p' | head -n1 | tr -d '`\r')" in
  "in progress"*) echo in-progress ;;
  *) echo done ;;
  esac
}

# A device may start before the merger pushed anything: wait for the setup.
if [ "${1:-}" = "wait-setup" ]; then
  minutes="${2:-720}"
  case "$minutes" in '' | *[!0-9]*) die 2 "usage: board.sh wait-setup [minutes]" ;; esac
  git remote get-url "$remote" >/dev/null 2>&1 || die 4 "no git remote '$remote'"
  branch="$(sed -n 's/^Board branch:[[:space:]]*//p' "$devices_rel" 2>/dev/null | head -n1 | tr -d '`\r ')"
  # Not set up here yet: the setup is expected on the branch this clone is on.
  # An empty clone has no real branch yet: follow the remote's default one.
  if [ -z "$branch" ] && [ -z "${TC_BOARD_BRANCH:-}" ] && ! git rev-parse -q --verify HEAD >/dev/null; then
    branch="$(git ls-remote --symref "$remote" HEAD 2>/dev/null | sed -n 's|^ref: refs/heads/\([^[:space:]]*\)[[:space:]]*HEAD$|\1|p')"
  fi
  [ -n "$branch" ] || branch="${TC_BOARD_BRANCH:-$(git branch --show-current 2>/dev/null)}"
  branch="${branch:-main}"
  interval="${TC_WAIT_INTERVAL:-30}"
  end=$(($(date +%s) + minutes * 60))
  said=""
  while :; do
    if git fetch -q "$remote" "$branch" 2>/dev/null; then
      text="$(git show "refs/remotes/$remote/$branch:$devices_rel" 2>/dev/null)"
      if [ -n "$text" ] && [ "$(setup_state "$text")" = "done" ] &&
        git cat-file -e "refs/remotes/$remote/$branch:$board_rel" 2>/dev/null; then
        if git rev-parse -q --verify '@{u}' >/dev/null; then
          git pull -q --rebase=merges --autostash 2>/dev/null || die 5 "the setup is pushed, but pulling it conflicted; tell the user"
        elif [ "$(git branch --show-current)" = "$branch" ] || [ -z "$(git rev-parse -q --verify HEAD)" ]; then
          git checkout -q -B "$branch" "refs/remotes/$remote/$branch" 2>/dev/null || die 5 "the setup is pushed, but checking out $branch failed"
          git branch -q --set-upstream-to="$remote/$branch" 2>/dev/null
        fi
        echo "board: the merger's setup is pushed; this device can join now"
        exit 0
      fi
      now="waiting: $([ -n "$text" ] && echo "setup in progress on $remote/$branch" || echo "nothing set up on $remote/$branch yet")"
    else
      now="waiting: cannot reach $remote/$branch yet"
    fi
    [ "$now" = "$said" ] || { echo "board: $now"; said="$now"; }
    [ "$(date +%s)" -lt "$end" ] || die 5 "gave up after $minutes minutes ($now)"
    sleep "$interval"
  done
fi

[ -r "$devices_rel" ] || die 2 "$devices_rel not found: this is not a v3 multi-device project"
branch="$(sed -n 's/^Board branch:[[:space:]]*//p' "$devices_rel" | head -n1 | tr -d '`\r ')"
[ -n "$branch" ] || die 2 "no 'Board branch:' line in $devices_rel"
git remote get-url "$remote" >/dev/null 2>&1 || die 4 "no git remote '$remote'; a multi-device project needs one"

# Right after the lock: does this repository let the workflow run here?
if [ "${1:-}" = "preflight" ]; then
  git fetch -q "$remote" "$branch" 2>/dev/null || die 4 "preflight: cannot fetch $remote/$branch"
  git show "refs/remotes/$remote/$branch:$devices_rel" 2>/dev/null | grep -q '^Setup:' ||
    die 5 "preflight: the lock is not on $remote/$branch; pushing to $branch failed or went elsewhere. Board updates and merges need direct pushes to $branch"
  echo "preflight: ok   direct pushes to $branch (the lock landed there; board updates and merges use the same)"
  pattern="$(sed -n 's/^Device branch:[[:space:]]*//p' "$devices_rel" | head -n1 | tr -d '`\r ')"
  pattern="${pattern:-device/D<n>}"
  probe="${pattern//<n>/0-preflight-$$}"
  if [ "$(sed -n 's/^Mode:[[:space:]]*//p' "$devices_rel" | head -n1 | tr -d '`\r ')" != "shared" ]; then
    git push -q "$remote" "refs/remotes/$remote/$branch:refs/heads/$probe" 2>/dev/null ||
      die 5 "preflight: cannot create branches named like $pattern on $remote. Allow it, or set another 'Device branch:' pattern"
    if git push -q "$remote" --delete "$probe" 2>/dev/null; then
      echo "preflight: ok   device branches ($pattern) can be created"
    else
      echo "preflight: ok   device branches ($pattern) can be created, but the probe $probe could not be deleted; delete it by hand"
    fi
  fi
  echo "preflight: passed"
  exit 0
fi

kv() { sed -n "s/^$1=//p" "$local_file" 2>/dev/null | head -n1 | tr -d '\r'; }
here_host() { printf '%s' "${HOSTNAME:-$(hostname)}"; }

write_local() {
  printf '# Written by tools/tc/board.sh. Not committed. Delete it only to stop being this device.\nnumber=%s\ndevice_id=%s\nhost=%s\npath=%s\n' \
    "$1" "$2" "$(here_host)" "$PWD" >"$local_file"
}

# The device id is per clone. A copied clone carries the file along; host and
# path catch that, so two devices never share an id.
ensure_id() {
  id="$(kv device_id)"
  if [ -n "$id" ]; then
    if [ "$(kv host)" != "$(here_host)" ] || [ "$(kv path)" != "$PWD" ]; then
      die 3 "$local_file was written at $(kv host):$(kv path), not here. Ask the user: if this folder was moved, correct the host and path lines; if it was copied, delete the file and claim a number again"
    fi
    return
  fi
  id="$(od -An -N4 -tx1 /dev/urandom 2>/dev/null | tr -d ' \n')"
  [ -n "$id" ] || id="$(printf '%04x%04x' "$RANDOM" "$RANDOM")"
  write_local "" "$id"
}

fetch() { git fetch -q "$remote" "$branch" 2>/dev/null || die 4 "cannot fetch $remote/$branch"; }
remote_file() { git show "refs/remotes/$remote/$branch:$1" 2>/dev/null; }

# field <board text> <n> <column>: 3 tasks, 4 state, 5 claimed by, 6 workflow
field() {
  printf '%s\n' "$1" | awk -F'|' -v d="D$2" -v f="$3" '
    { k = $2; gsub(/^[ \t]+|[ \t]+$/, "", k) }
    k == d { v = $f; gsub(/^[ \t]+|[ \t]+$/, "", v); print v; exit }'
}

rows() { printf '%s\n' "$1" | awk -F'|' '{ k = $2; gsub(/[ \t]/, "", k) } k ~ /^D[0-9]+$/ { print }'; }

open_numbers() {
  rows "$1" | awk -F'|' '{ k = $2; s = $4; gsub(/[ \t]/, "", k); gsub(/[ \t]/, "", s) } s == "open" { printf "%s ", k }'
}

merger_id() { remote_file "$devices_rel" | sed -n 's/^Merger device:[[:space:]]*//p' | head -n1 | tr -d '`\r '; }

require_merger() {
  ensure_id
  fetch
  [ "$(merger_id)" = "$id" ] || die 5 "only the merger device ($(merger_id)) may do this"
}

# The merge reservation lives in DEVICES.md next to the merger id:
#   Merge state: open | reserved | finished   (a missing line means open)
# These read and write the fresh worktree copy inside change().
dev_key() { sed -n "s/^$1:[[:space:]]*//p" "$wt/$devices_rel" | head -n1 | tr -d '`\r '; }
set_dev_key() {
  if grep -q "^$1:" "$wt/$devices_rel"; then
    sed "s/^$1:.*/$1: $2/" "$wt/$devices_rel" >"$wt/$devices_rel.tmp" && mv "$wt/$devices_rel.tmp" "$wt/$devices_rel"
  else
    printf '%s: %s\n' "$1" "$2" >>"$wt/$devices_rel"
  fi
}
merge_state() { local m; m="$(dev_key 'Merge state')"; echo "${m:-open}"; }
not_done() { rows "$board" | awk -F'|' '{ k = $2; s = $4; gsub(/[ \t]/, "", k); gsub(/[ \t]/, "", s) } s != "done" && s != "merged" { printf "%s(%s) ", k, s }'; }

clean_note() { printf '%s' "$*" | tr '|\r\n' '/  '; }

# set_row <n> <state> <claimed> <workflow> <note>, in the worktree copy
set_row() {
  awk -F'|' -v OFS='|' -v d="D$1" -v s="$2" -v c="$3" -v w="$4" -v u="$(date +%F)" -v t="$5" '
    { k = $2; gsub(/^[ \t]+|[ \t]+$/, "", k) }
    k == d { $4 = " " s " "; $5 = " " c " "; $6 = " " w " "; $7 = " " u " "; $8 = " " t " " }
    { print }' "$wt/$board_rel" >"$wt/$board_rel.tmp" && mv "$wt/$board_rel.tmp" "$wt/$board_rel"
}

# change <apply-function> <commit message>: fetch, apply, push; retry if another device won
change() {
  local apply="$1" msg="$2" try
  for try in 1 2 3 4 5 6; do
    fetch
    git worktree prune 2>/dev/null
    if [ -e "$wt/.git" ]; then
      git -C "$wt" checkout -q -f --detach "refs/remotes/$remote/$branch" || die 4 "cannot refresh $wt"
    else
      mkdir -p "$(dirname "$wt")"
      git worktree add -q --detach "$wt" "refs/remotes/$remote/$branch" 2>/dev/null || die 4 "cannot create worktree $wt"
    fi
    board="$(cat "$wt/$board_rel")" || die 2 "$board_rel missing on $remote/$branch"
    "$apply" # validates against this fresh board, edits it, or dies
    git -C "$wt" diff --quiet -- "$board_rel" "$devices_rel" && return 0
    git -C "$wt" commit -q -m "$msg" -m "Device: $id" -- "$board_rel" "$devices_rel" || die 4 "cannot commit the board"
    git -C "$wt" push -q "$remote" "HEAD:refs/heads/$branch" 2>/dev/null && return 0
    echo "board: another device changed the board first; retrying ($try)" >&2
  done
  die 4 "could not update the board after 6 tries"
}

# --- commands -------------------------------------------------------------

cmd="${1:-}"
[ $# -gt 0 ] && shift

case "$cmd" in
id)
  ensure_id
  echo "$id"
  ;;

show)
  fetch
  remote_file "$board_rel" || die 2 "$board_rel missing on $remote/$branch"
  ;;

mine)
  ensure_id
  fetch
  board="$(remote_file "$board_rel")"
  cur="$(kv number)"
  echo "device_id=$id"
  echo "current=${cur:-none}"
  [ "$(merger_id)" = "$id" ] && echo "merger=yes"
  rows "$board" | awk -F'|' -v me="$id" '
    { k = $2; s = $4; c = $5; w = $6; gsub(/[ \t]/, "", k); gsub(/[ \t]/, "", s); gsub(/[ \t]/, "", c); gsub(/[ \t]/, "", w) }
    c == me { print "holds=" k " state=" s " workflow=" w }'
  if [ -n "$cur" ] && [ "$(field "$board" "$cur" 5)" != "$id" ]; then
    echo "lost=D$cur (the board no longer shows this device holding it: released or taken)"
  fi
  ;;

refresh)
  # Before reading any project file: what others pushed must be here first.
  git fetch -q --all --prune 2>/dev/null || die 4 "cannot fetch"
  cur="$(git branch --show-current)"
  if git rev-parse -q --verify '@{u}' >/dev/null; then
    if ! git pull -q --rebase=merges --autostash 2>/dev/null; then
      git rebase --abort 2>/dev/null
      die 5 "pulling $cur conflicted; nothing was changed. Someone edited a path you also edited: tell the user, set your row blocked"
    fi
  fi
  if [ -n "$cur" ] && [ "$cur" != "$branch" ]; then
    behind="$(git rev-list --count "HEAD..refs/remotes/$remote/$branch" -- . ":(exclude)$board_rel" ":(exclude)$devices_rel" 2>/dev/null)"
    if [ "${behind:-0}" -gt 0 ]; then
      echo "board: $branch has $behind commit(s) outside the board that $cur lacks; if they touch what you use (contracts, shared files, split-file markers): git merge $remote/$branch"
    fi
  fi
  echo "board: refreshed ${cur:-detached HEAD}"
  ;;

feed)
  # What the other devices did, from their commits.
  count="${1:-10}"
  case "$count" in *[!0-9]*) die 2 "usage: board.sh feed [count]" ;; esac
  git fetch -q --all --prune 2>/dev/null || die 4 "cannot fetch"
  echo "== board (claims, states, merge)"
  git log -n "$count" --format='%h %cr  %s' "refs/remotes/$remote/$branch" -- "$board_rel" "$devices_rel"
  echo "== branches, newest first"
  git for-each-ref --sort=-committerdate --count="$count" \
    --format='%(refname:lstrip=3)  %(committerdate:relative)  %(subject)' "refs/remotes/$remote/" | grep -v '^HEAD '
  ;;

claim)
  n="${1:-}"
  wf="${2:-}"
  case "$n" in next) ;; '' | *[!0-9]*) die 2 "usage: board.sh claim <number|next> [none|boss-worker]" ;; esac
  want="$n"
  case "$wf" in '' | none | boss-worker) ;; *) die 2 "workflow must be none or boss-worker" ;; esac
  ensure_id
  apply_claim() {
    local state claimed cur cstate
    # During the setup only the merger may claim, so its number is reserved
    # before any waiting device can race for it.
    if [ "$(setup_state "$(cat "$wt/$devices_rel")")" != "done" ] && [ "$(dev_key 'Merger device')" != "$id" ]; then
      die 5 "the merger is still setting up; run board.sh wait-setup and claim when it returns"
    fi
    if [ "$want" = next ]; then
      n="$(open_numbers "$board" | awk '{ print $1 }' | tr -d 'D')"
      [ -n "$n" ] || die 5 "no open numbers: every device number is held"
    fi
    state="$(field "$board" "$n" 4)"
    claimed="$(field "$board" "$n" 5)"
    [ -n "$state" ] || die 5 "there is no device D$n on the board, so it has no tasks. Open numbers: $(open_numbers "$board")"
    cur="$(kv number)"
    # Taking a new number needs the current one finished; returning to a
    # number you already hold (e.g. a reopened one) is always allowed.
    if [ "$claimed" != "$id" ] && [ -n "$cur" ] && [ "$cur" != "$n" ] && [ "$(field "$board" "$cur" 5)" = "$id" ]; then
      cstate="$(field "$board" "$cur" 4)"
      case "$cstate" in done | merged) ;; *) die 5 "you hold D$cur ($cstate). Finish it (set done) or have the merger release it before taking another number" ;; esac
    fi
    if [ "$state" = "open" ]; then
      set_row "$n" claimed "$id" "${wf:-none}" "-"
    elif [ "$claimed" = "$id" ]; then
      [ "$state" = "merged" ] && die 5 "D$n is already merged"
      [ -n "$wf" ] && set_row "$n" "$state" "$id" "$wf" "$(field "$board" "$n" 8)"
    else
      die 5 "D$n is reserved by device $claimed ($state). Open numbers: $(open_numbers "$board")"
    fi
  }
  change apply_claim "docs(board): D${n} claimed"
  write_local "$n" "$id"
  echo "board: you are device D$n"
  ;;

set)
  st="${1:-}"
  [ $# -gt 0 ] && shift
  note="$(clean_note "$*")"
  case "$st" in working | blocked | done) ;; *) die 2 "usage: board.sh set working|blocked|done [note]" ;; esac
  ensure_id
  n="$(kv number)"
  [ -n "$n" ] || die 5 "this device holds no number; claim one first"
  if [ "$st" = "done" ]; then
    # Done means the merger can take it as it is on the remote.
    [ -z "$(git status --porcelain --untracked-files=no)" ] || die 5 "uncommitted changes; commit and push before marking done"
    git rev-parse -q --verify '@{u}' >/dev/null || die 5 "the current branch has no upstream; push it with -u before marking done"
    git fetch -q "$remote" 2>/dev/null
    [ "$(git rev-list --count '@{u}..HEAD')" = "0" ] || die 5 "commits not pushed; push before marking done"
  fi
  apply_set() {
    [ "$(field "$board" "$n" 5)" = "$id" ] || die 5 "the board does not show this device holding D$n"
    [ "$(field "$board" "$n" 4)" = "merged" ] && die 5 "D$n is merged; nothing left to change"
    set_row "$n" "$st" "$id" "$(field "$board" "$n" 6)" "${note:--}"
  }
  change apply_set "docs(board): D$n $st"
  ;;

all-done)
  fetch
  board="$(remote_file "$board_rel")" || die 2 "$board_rel missing on $remote/$branch"
  waiting="$(rows "$board" | awk -F'|' '{ k = $2; s = $4; gsub(/[ \t]/, "", k); gsub(/[ \t]/, "", s) } s != "done" && s != "merged" { printf "%s(%s) ", k, s }')"
  [ -z "$(rows "$board")" ] && die 2 "the board has no device rows"
  if [ -n "$waiting" ]; then
    echo "not done: $waiting"
    exit 1
  fi
  echo "all devices done"
  ;;

merger)
  ensure_id
  apply_merger_handover() {
    grep -q '^Merger device:' "$wt/$devices_rel" || die 2 "no 'Merger device:' line in $devices_rel"
    [ "$(merge_state)" = "finished" ] && die 5 "the merge is finished"
    [ "$(merge_state)" = "reserved" ] && [ "$(dev_key 'Merger device')" != "$id" ] &&
      die 5 "device $(dev_key 'Merger device') holds the merge reservation; wait until it finishes or abandons"
    set_dev_key "Merger device" "$id"
  }
  change apply_merger_handover "docs(board): merger is now device $id"
  echo "board: this device ($id) is the merger"
  ;;

merge-reserve)
  takeover="${1:-}"
  [ -z "$takeover" ] || [ "$takeover" = "--takeover" ] || die 2 "usage: board.sh merge-reserve [--takeover]"
  ensure_id
  apply_reserve() {
    local holder
    holder="$(dev_key 'Merger device')"
    [ "$(merge_state)" = "finished" ] && die 5 "the merge is already finished"
    [ -z "$(not_done)" ] || die 5 "not every device is done: $(not_done)"
    if [ "$(merge_state)" = "reserved" ] && [ "$holder" != "$id" ] && [ -z "$takeover" ]; then
      die 5 "device $holder already reserved the merge; only one device merges at a time"
    fi
    set_dev_key "Merger device" "$id"
    set_dev_key "Merge state" reserved
  }
  change apply_reserve "docs(board): merge reserved by device $id"
  echo "board: this device ($id) holds the merge reservation"
  ;;

merge-finish | merge-abandon)
  ensure_id
  apply_close() {
    [ "$(merge_state)" = "reserved" ] && [ "$(dev_key 'Merger device')" = "$id" ] || die 5 "this device does not hold the merge reservation"
    if [ "$cmd" = "merge-finish" ]; then
      left="$(rows "$board" | awk -F'|' '{ k = $2; s = $4; gsub(/[ \t]/, "", k); gsub(/[ \t]/, "", s) } s != "merged" { printf "%s ", k }')"
      [ -z "$left" ] || die 5 "not merged yet: $left"
      set_dev_key "Merge state" finished
    else
      set_dev_key "Merge state" open
    fi
  }
  change apply_close "docs(board): $cmd by device $id"
  ;;

reopen | release | merged)
  n="${1:-}"
  [ $# -gt 0 ] && shift
  note="$(clean_note "$*")"
  case "$n" in '' | *[!0-9]*) die 2 "usage: board.sh $cmd <number> [note]" ;; esac
  [ "$cmd" = "reopen" ] && [ -z "$note" ] && die 2 "reopen needs a note saying what is wrong"
  require_merger
  apply_merger() {
    local state
    [ "$(dev_key 'Merger device')" = "$id" ] || die 5 "this device is no longer the merger"
    state="$(field "$board" "$n" 4)"
    [ -n "$state" ] || die 5 "there is no device D$n"
    case "$cmd" in
    reopen)
      [ "$state" = "done" ] || die 5 "D$n is $state, not done"
      set_row "$n" reopened "$(field "$board" "$n" 5)" "$(field "$board" "$n" 6)" "$note"
      ;;
    release)
      [ "$state" = "merged" ] && die 5 "D$n is merged"
      set_row "$n" open "-" "-" "${note:-released by the merger}"
      ;;
    merged)
      [ "$(merge_state)" = "reserved" ] || die 5 "reserve the merge first (board.sh merge-reserve)"
      [ "$state" = "done" ] || die 5 "D$n is $state, not done"
      set_row "$n" merged "$(field "$board" "$n" 5)" "$(field "$board" "$n" 6)" "${note:--}"
      ;;
    esac
  }
  change apply_merger "docs(board): D$n $cmd"
  ;;

*)
  sed -n '2,46p' "$0" | sed 's/^# \{0,1\}//'
  [ -z "$cmd" ] || exit 2
  ;;
esac
