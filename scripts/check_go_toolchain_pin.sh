#!/usr/bin/env bash
# check_go_toolchain_pin.sh - HRD-125: every Go version declaration this repository owns must equal the one
# value in config/go_toolchain.txt.
# Usage: check_go_toolchain_pin.sh [--list|--runtime] [root]
#   (none)     static check of the covered class (below)
#   --list     print the repo-relative files the check reads (the test copies exactly these)
#   --runtime  additionally require that the Go the `go` command actually selects in core/ is the pin
#              (`go env GOVERSION`; needs the pinned toolchain in the module cache or network)
# Exit codes: 0 all agree | 1 drift or unparsable declaration (every FAIL line names its file) | 2 pin
#   missing/empty/malformed, no go.mod found, or usage error.
# COVERED CLASS (inventory taken with a control-needled git grep, HRD-125 review round 1):
#   * every go.mod outside submodules/evidence/node_modules/vendor: the `go` directive (exactly one) and every
#     `toolchain goX` line (a toolchain differing from the pin FAILs; absence is fine)
#   * every Dockerfile*/Containerfile* there: ALL `FROM golang...` stages (ARG-based or tag-less golang FROM is
#     refused with a message, never guessed)
#   * every `Go X.Y[.Z]` / `goX.Y[.Z]` mention in README.md, docs/user_guide.md, docs/developer_guide.md,
#     docs/formats.md (all occurrences; each file must mention at least one)
# SCOPED OUT (reason): qa/lcp-interop/README.md - runs a digest-pinned golang image (sha256), opaque to a
#   textual check; its Go version is recorded in evidence/lcp-interop-provenance/PROVENANCE.txt ("go1.27.3 alpine").
#   evidence/ and generated tracker docs (docs/Issues*, docs/Fixed*) - historical records, frozen.
# NOTE: `go X.Y.Z` in go.mod is a MINIMUM, not an exact pin: a newer local Go builds with itself. Only the
#   Dockerfile tag is exact; use --runtime to compare the Go actually selected.
set -u
mode=static; root=""
for a in "$@"; do case "$a" in --list) mode=list;; --runtime) mode=runtime;; -*) echo "usage: $0 [--list|--runtime] [root]" >&2; exit 2;; *) root="$a";; esac; done
root="${root:-$(cd "$(dirname "$0")/.." && pwd)}"
DOCS="README.md docs/user_guide.md docs/developer_guide.md docs/formats.md"
disc() { ( cd "${root:?}" && find . \( -name .git -o -name submodules -o -name evidence -o -name node_modules -o -name vendor \) -prune -o \
  -type f \( -name go.mod -o -name 'Dockerfile*' -o -name 'Containerfile*' \) -print | sed 's#^\./##' | LC_ALL=C sort ); }
if [ "$mode" = list ]; then echo config/go_toolchain.txt; disc; for d in $DOCS; do echo "$d"; done; exit 0; fi
cfg="${root:?}/config/go_toolchain.txt"
[ -f "$cfg" ] || { echo "FAIL config/go_toolchain.txt: missing"; exit 2; }
want="$(tr -d '\r' < "$cfg" | sed -E 's/[ \t]+$//; /^[ \t]*(#.*)?$/d')"
[ "$(printf '%s\n' "$want" | grep -c .)" = 1 ] && printf '%s' "$want" | grep -qE '^[0-9]+\.[0-9]+\.[0-9]+$' \
  || { echo "FAIL config/go_toolchain.txt: need exactly one X.Y.Z line (comments with # allowed), got: '$want'"; exit 2; }
rc=0; n=0
bad() { echo "FAIL $1: $2"; rc=1; }
good() { echo "ok   $1: $2"; n=$((n+1)); }
VRE='[0-9]+\.[0-9]+(\.[0-9]+)?'
gomods="$(disc | grep -E '(^|/)go\.mod$')"
[ -n "$gomods" ] || { echo "FAIL no go.mod found under $root"; exit 2; }
for f in $gomods; do
  txt="$(tr -d '\r' < "$root/$f")"
  gos="$(printf '%s\n' "$txt" | sed -nE 's/^go[ \t]+([^ \t]+)[ \t]*(\/\/.*)?$/\1/p')"
  c="$(printf '%s\n' "$gos" | grep -c .)"
  if [ "$c" != 1 ]; then bad "$f" "expected exactly one go directive, found $c"
  elif ! printf '%s' "$gos" | grep -qE "^$VRE\$"; then bad "$f" "could not parse go directive '$gos'"
  elif [ "$gos" = "$want" ]; then good "$f" "go $gos"; else bad "$f" "go $gos, want $want"; fi
  tcs="$(printf '%s\n' "$txt" | sed -nE 's/^toolchain[ \t]+go([^ \t]+)[ \t]*(\/\/.*)?$/\1/p')"
  for t in $tcs; do if [ "$t" = "$want" ]; then good "$f" "toolchain go$t"; else bad "$f" "toolchain go$t, want go$want"; fi; done
done
for f in $(disc | grep -E '(^|/)(Dockerfile|Containerfile)[^/]*$'); do
  out="$(tr -d '\r' < "$root/$f" | awk -v want="$want" -v f="$f" '
    { l=$0; if (tolower(l) !~ /^[ \t]*from[ \t]/) next
      n=split(l, w, /[ \t]+/); i=2; while (i<=n && w[i] ~ /^--/) i++
      img=w[i]; sub(/^(docker\.io\/library\/|index\.docker\.io\/library\/)/, "", img)
      if (img !~ /^golang([:@]|$)/) next
      if (img ~ /\$/) { print "FAIL " f ": line " NR ": ARG-based golang FROM cannot be verified (use a literal tag)"; next }
      if (img !~ /^golang:/) { print "FAIL " f ": line " NR ": golang FROM without a version tag (" img ")"; next }
      t=img; sub(/^golang:/, "", t); sub(/@.*/, "", t)
      if (match(t, /^[0-9]+\.[0-9]+(\.[0-9]+)?/)) v=substr(t, 1, RLENGTH); else { print "FAIL " f ": line " NR ": could not parse golang tag " t; next }
      if (v == want) print "ok   " f ": line " NR ": golang " t; else print "FAIL " f ": line " NR ": golang " t ", want " want }')"
  [ -n "$out" ] && printf '%s\n' "$out"
  printf '%s\n' "$out" | grep -q '^FAIL' && rc=1
done
for f in $DOCS; do
  if [ ! -f "$root/$f" ]; then bad "$f" "missing"; continue; fi
  vs="$(tr -d '\r' < "$root/$f" | grep -oE "\b[Gg]o ?$VRE\b" | sed -E 's/^[Gg]o ?//')"
  if [ -z "$vs" ]; then bad "$f" "no Go version mention found"; continue; fi
  for v in $vs; do if [ "$v" = "$want" ]; then good "$f" "Go $v"; else bad "$f" "Go $v, want $want"; fi; done
done
if [ "$mode" = runtime ]; then
  got="$(cd "$root/core" && go env GOVERSION 2>&1)"
  if [ "$got" = "go$want" ]; then good "runtime" "go env GOVERSION in core = $got"; else bad "runtime" "go env GOVERSION in core = '$got', want go$want"; fi
fi
[ "$n" -gt 0 ] || { echo "FAIL no declaration was checked (blind instrument)"; exit 2; }
echo "checked $n declarations against pin $want; rc=$rc"
exit $rc
