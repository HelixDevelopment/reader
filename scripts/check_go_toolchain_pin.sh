#!/usr/bin/env bash
# check_go_toolchain_pin.sh - HRD-125: every Go version declaration in the COVERED CLASS below must equal the
# one value in config/go_toolchain.txt. (It does not claim to find declarations outside that class; see SCOPED OUT.)
# Usage: check_go_toolchain_pin.sh [--list|--runtime] [root]
#   (none)     static check of the covered class (below)
#   --list     print the repo-relative files the check reads (the test copies exactly these)
#   --runtime  additionally require that the Go the `go` command actually selects in EVERY go.mod directory is
#              the pin (`go env GOVERSION`; needs the pinned toolchain in the module cache or network)
# File discovery: when root is the top level of a git work tree, `git ls-files -co --exclude-standard` (tracked
#   plus untracked-not-ignored; gitignored scratch such as .helix-verify/ third-party clones is NOT read);
#   otherwise (a plain directory, e.g. the test's copies) `find`. Both skip submodules/evidence/node_modules/vendor.
# Exit codes: 0 all agree | 1 drift or unparsable declaration (every FAIL line names its file) | 2 pin
#   missing/empty/malformed, no go.mod found, or usage error.
# COVERED CLASS (inventory taken with a control-needled git grep, HRD-125 review rounds 1-2):
#   * every go.mod (leading blanks allowed): the `go` directive (exactly one) and every
#     `toolchain goX` line (a toolchain differing from the pin FAILs; absence is fine)
#   * every Dockerfile*/Containerfile*/*.dockerfile: ALL `FROM` stages whose image is `golang` under any
#     registry path (`\` continuations joined; ARG-based or tag-less golang FROM is refused with a message)
#   * every `Go X.Y[.Z]` / `goX.Y[.Z]` mention in README.md, docs/user_guide.md, docs/developer_guide.md,
#     docs/formats.md (all occurrences; each file must mention at least one)
# SCOPED OUT (reason): EVIDENCE.md - historical host/measurement record (e.g. "go1.26.8 linux/amd64" on the
#   measuring host), not a declaration of the version to use.
#   docs/tracking/helixtrack-outbox.json - generated from the registry, quotes versions from item text.
#   Toolchain-selection inputs that do not exist today (inventory, round 2 review) and are NOT checked: ENV
#   GOTOOLCHAIN in a Dockerfile, `export GOTOOLCHAIN=` in own scripts, go.work (gitignored), .go-version,
#   in-image Go downloads, Go mentions in docs other than the four above, prose forms "Go version X" /
#   "golang X" / "Go >= X". Adding any of them means extending this check in the same change.
#   qa/lcp-interop/README.md - runs a digest-pinned golang image (sha256), opaque to a
#   textual check; its Go version is recorded in evidence/lcp-interop-provenance/PROVENANCE.txt ("go1.27.3 alpine").
#   evidence/ and generated tracker docs (docs/Issues*, docs/Fixed*) - historical records, frozen.
# NOTE: `go X.Y.Z` in go.mod is a MINIMUM, not an exact pin: a newer local Go builds with itself. Only the
#   Dockerfile tag is exact; use --runtime to compare the Go actually selected.
set -u
mode=static; root=""
for a in "$@"; do case "$a" in --list) mode=list;; --runtime) mode=runtime;; -*) echo "usage: $0 [--list|--runtime] [root]" >&2; exit 2;; *) root="$a";; esac; done
root="${root:-$(cd "$(dirname "$0")/.." && pwd)}"
DOCS="README.md docs/user_guide.md docs/developer_guide.md docs/formats.md"
disc() {
  local top
  top="$(git -C "${root:?}" rev-parse --show-toplevel 2>/dev/null)" || top=""
  if [ -n "$top" ] && [ "$(cd "$top" && pwd -P)" = "$(cd "$root" && pwd -P)" ]; then
    git -C "$root" ls-files -co --exclude-standard | grep -vE '(^|/)(submodules|evidence|node_modules|vendor)/' \
      | grep -E '(^|/)(go\.mod|Dockerfile[^/]*|Containerfile[^/]*|[^/]*\.dockerfile)$' | while read -r f; do [ -f "$root/$f" ] && echo "$f"; done | LC_ALL=C sort -u
  else
    ( cd "${root:?}" && find . \( -name .git -o -name submodules -o -name evidence -o -name node_modules -o -name vendor \) -prune -o \
      -type f \( -name go.mod -o -name 'Dockerfile*' -o -name 'Containerfile*' -o -name '*.dockerfile' \) -print | sed 's#^\./##' | LC_ALL=C sort )
  fi
}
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
  gos="$(printf '%s\n' "$txt" | sed -nE 's/^[ \t]*go[ \t]+([^ \t]+)[ \t]*(\/\/.*)?$/\1/p')"
  c="$(printf '%s\n' "$gos" | grep -c .)"
  if [ "$c" != 1 ]; then bad "$f" "expected exactly one go directive, found $c"
  elif ! printf '%s' "$gos" | grep -qE "^$VRE\$"; then bad "$f" "could not parse go directive '$gos'"
  elif [ "$gos" = "$want" ]; then good "$f" "go $gos"; else bad "$f" "go $gos, want $want"; fi
  tcs="$(printf '%s\n' "$txt" | sed -nE 's/^[ \t]*toolchain[ \t]+go([^ \t]+)[ \t]*(\/\/.*)?$/\1/p')"
  for t in $tcs; do if [ "$t" = "$want" ]; then good "$f" "toolchain go$t"; else bad "$f" "toolchain go$t, want go$want"; fi; done
done
for f in $(disc | grep -vE '(^|/)go\.mod$'); do
  out="$(tr -d '\r' < "$root/$f" | awk -v want="$want" -v f="$f" '
    { l=$0; if (cont != "") { l = cont " " l; cont="" }
      if (l ~ /\\[ \t]*$/) { sub(/\\[ \t]*$/, "", l); cont=l; next }
      if (tolower(l) !~ /^[ \t]*from[ \t]/) next
      sub(/^[ \t]+/, "", l); n=split(l, w, /[ \t]+/); i=2; while (i<=n && w[i] ~ /^--/) i++
      img=w[i]; base=img; sub(/[@:].*$/, "", base); m=split(base, parts, "/")
      if (parts[m] != "golang") next
      sub(/^[^:@]*\//, "", img); t=img
      if (img ~ /\$/) { print "FAIL " f ": line " NR ": ARG-based golang FROM cannot be verified (use a literal tag)"; next }
      if (w[i] !~ /:/ || w[i] ~ /@/ && w[i] !~ /golang:/) { print "FAIL " f ": line " NR ": golang FROM without a version tag (" w[i] ")"; next }
      t=w[i]; sub(/^[^:]*:/, "", t); sub(/@.*/, "", t)
      if (match(t, /^[0-9]+\.[0-9]+(\.[0-9]+)?/)) v=substr(t, 1, RLENGTH); else { print "FAIL " f ": line " NR ": could not parse golang tag " t; next }
      if (v == want) print "ok   " f ": line " NR ": golang " t; else print "FAIL " f ": line " NR ": golang " t ", want " want }')"
  [ -n "$out" ] && printf '%s\n' "$out"
  printf '%s\n' "$out" | grep -q '^FAIL' && rc=1
  n=$((n+$(printf '%s\n' "$out" | grep -c '^ok')))
done
for f in $DOCS; do
  if [ ! -f "$root/$f" ]; then bad "$f" "missing"; continue; fi
  vs="$(tr -d '\r' < "$root/$f" | grep -ioE "\bgo ?$VRE\b" | sed -E 's/^[Gg][Oo] ?//')"
  if [ -z "$vs" ]; then bad "$f" "no Go version mention found"; continue; fi
  for v in $vs; do if [ "$v" = "$want" ]; then good "$f" "Go $v"; else bad "$f" "Go $v, want $want"; fi; done
done
if [ "$mode" = runtime ]; then
  for f in $gomods; do
    got="$(cd "$root/$(dirname "$f")" && go env GOVERSION 2>&1)"
    if [ "$got" = "go$want" ]; then good "runtime $f" "go env GOVERSION = $got"; else bad "runtime $f" "go env GOVERSION = '$got', want go$want"; fi
  done
fi
[ "$n" -gt 0 ] || { echo "FAIL no declaration was checked (blind instrument)"; exit 2; }
echo "checked $n declarations against pin $want; rc=$rc"
exit $rc
