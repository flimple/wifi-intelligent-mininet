#!/usr/bin/env bash
# Split files: several devices edit one file, each only inside its own regions.
#
#   // tc:region D2.parser        any comment syntax; the key is the word after
#   ...only device D2 edits here...   "tc:region ", its owner the part before
#   // tc:end                     the first dot (D2). Regions do not nest.
#
# The merger writes the markers at setup. Everything outside a region, and the
# markers themselves, belong to the merger. Files that cannot hold comments
# (JSON, lockfiles) are never split.
#
#   regions.sh list <file>                 keys and owners in the file
#   regions.sh check <file> <n> [ref]      exit 0 if device n changed nothing
#                                          outside its own regions. ref: the
#                                          version to check (default: the working
#                                          file), compared with its merge-base
#                                          with origin/<board branch>
#   regions.sh compose <file> <n> [ref]    during the merge of device n: rewrite
#                                          <file> as HEAD, with every region of
#                                          D<n> taken from ref (default
#                                          origin/ + the "Device branch:" pattern). Then git add it.
#
# Exit status: 0 ok, 1 check found changes outside the regions, 2 usage or
# malformed markers.
set -u

die() {
  code="$1"
  shift
  echo "regions: $*" >&2
  exit "$code"
}

# Region markers -> "key" per region start; "END" per end.
scan() {
  awk '
    { i = index($0, "tc:region ") }
    i { split(substr($0, i + 10), w, /[ \t]/); print "K " w[1] " " NR; next }
    index($0, "tc:end") { print "E - " NR }'
}

validate() { # stdin text, $1 label
  scan | awk -v f="$1" '
    $1 == "K" { if (open) { print f ": region " k " (line " ln ") has no tc:end before line " $3; bad = 1; exit }
                if (seen[$2]++) { print f ": key " $2 " used twice"; bad = 1; exit }
                if ($2 !~ /^D[0-9]+(\.|$)/) { print f ": key " $2 " (line " $3 ") does not start with D<n>"; bad = 1; exit }
                open = 1; k = $2; ln = $3 }
    $1 == "E" { if (!open) { print f ": tc:end on line " $3 " without a region"; bad = 1; exit } open = 0 }
    END { if (!bad && open) { print f ": region " k " (line " ln ") is never closed"; bad = 1 } exit bad }' >&2
}

# body <key>: the lines between the region's markers
body() {
  awk -v k="$1" '
    on && index($0, "tc:end") { exit }
    on { print }
    { i = index($0, "tc:region ") }
    i { split(substr($0, i + 10), w, /[ \t]/); if (w[1] == k) on = 1 }'
}

# mask <n>: the text with the bodies of D<n>'s regions removed
mask() {
  awk -v d="D$1" '
    skip && index($0, "tc:end") { skip = 0 }
    !skip { print }
    { i = index($0, "tc:region ") }
    i { split(substr($0, i + 10), w, /[ \t]/); o = w[1]; sub(/\..*/, "", o); if (o == d) skip = 1 }'
}

board_branch() {
  sed -n 's/^Board branch:[[:space:]]*//p' docs/handoff/DEVICES.md 2>/dev/null | head -n1 | tr -d '`\r '
}

cmd="${1:-}"
file="${2:-}"
[ -n "$cmd" ] && [ -n "$file" ] || { sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

case "$cmd" in
list)
  [ -r "$file" ] || die 2 "cannot read $file"
  validate "$file" <"$file" || exit 2
  scan <"$file" | awk '$1 == "K" { o = $2; sub(/\..*/, "", o); print $2 " owner=" o " line=" $3 }'
  ;;

check)
  n="${3:-}"
  ref="${4:-}"
  case "$n" in '' | *[!0-9]*) die 2 "usage: regions.sh check <file> <n> [ref]" ;; esac
  bb="$(board_branch)"
  [ -n "$bb" ] || die 2 "no 'Board branch:' line in docs/handoff/DEVICES.md"
  if [ -n "$ref" ]; then
    new="$(git show "$ref:$file" 2>/dev/null)" || die 2 "$file not in $ref"
    base_commit="$(git merge-base "$ref" "origin/$bb")" || die 2 "no merge-base of $ref and origin/$bb"
  else
    new="$(cat "$file" 2>/dev/null)" || die 2 "cannot read $file"
    base_commit="$(git merge-base HEAD "origin/$bb")" || die 2 "no merge-base of HEAD and origin/$bb"
  fi
  base="$(git show "$base_commit:$file" 2>/dev/null)" || die 2 "$file not in the base $base_commit"
  printf '%s\n' "$new" | validate "$file" || exit 2
  if diff <(printf '%s\n' "$base" | mask "$n") <(printf '%s\n' "$new" | mask "$n") >/dev/null; then
    echo "regions: $file: D$n changed only its own regions"
  else
    echo "regions: $file: D$n changed lines outside its regions (or another device's, or the markers):" >&2
    diff <(printf '%s\n' "$base" | mask "$n") <(printf '%s\n' "$new" | mask "$n") | head -n 20 >&2
    exit 1
  fi
  ;;

compose)
  n="${3:-}"
  case "$n" in '' | *[!0-9]*) die 2 "usage: regions.sh compose <file> <n> [ref]" ;; esac
  # The device branch pattern from DEVICES.md, e.g. "Device branch: device/D<n>"
  pattern="$(sed -n 's/^Device branch:[[:space:]]*//p' docs/handoff/DEVICES.md 2>/dev/null | head -n1 | tr -d '`\r ')"
  pattern="${pattern:-device/D<n>}"
  ref="${4:-origin/${pattern//<n>/$n}}"
  ours="$(git show "HEAD:$file" 2>/dev/null)" || die 2 "$file not in HEAD"
  theirs="$(git show "$ref:$file" 2>/dev/null)" || die 2 "$file not in $ref"
  printf '%s\n' "$ours" | validate "HEAD:$file" || exit 2
  printf '%s\n' "$theirs" | validate "$ref:$file" || exit 2
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  for k in $(printf '%s\n' "$ours" | scan | awk -v d="D$n" '$1 == "K" { o = $2; sub(/\..*/, "", o); if (o == d) print $2 }'); do
    printf '%s\n' "$theirs" | scan | awk -v k="$k" '$1 == "K" && $2 == k { f = 1 } END { exit !f }' ||
      die 2 "region $k is missing in $ref:$file; reopen D$n"
    printf '%s\n' "$theirs" | body "$k" >"$tmp/$k"
  done
  # HEAD outside D<n>'s regions; inside them, the device's lines.
  printf '%s\n' "$ours" | awk -v d="D$n" -v dir="$tmp" '
    skip && index($0, "tc:end") { skip = 0 }
    !skip { print }
    { i = index($0, "tc:region ") }
    i { split(substr($0, i + 10), w, /[ \t]/); o = w[1]; sub(/\..*/, "", o)
        if (o == d) { skip = 1; f = dir "/" w[1]; while ((getline l < f) > 0) print l; close(f) } }' >"$file"
  echo "regions: $file composed from HEAD and $ref (regions of D$n); now git add it"
  ;;

*) die 2 "unknown command $cmd" ;;
esac
