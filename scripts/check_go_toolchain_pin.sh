#!/usr/bin/env bash
# check_go_toolchain_pin.sh - HRD-125: every Go version declaration in the COVERED CLASS below must equal the
# one value in config/go_toolchain.txt. (It does not claim to find declarations outside that class; see SCOPED OUT.)
# Usage: check_go_toolchain_pin.sh [--list|--runtime] [root]
#   (none)     static check of the covered class (below)
#   --list     print the repo-relative files the check reads, one per line (the test copies exactly these)
#   --runtime  additionally require that the Go the `go` command actually selects in EVERY go.mod directory is
#              the pin (`go env GOVERSION`; needs the pinned toolchain in the module cache or network)
# Invocation contexts (review round 3, I-1): repository-local git variables inherited from an enclosing git
#   process (GIT_DIR, GIT_INDEX_FILE, ... as git exports them to a pre-commit hook) are cleared first
#   (scripts/lib/git_local_env.sh), so the check always inspects the repository at root. The check only reads.
# File discovery: when root contains .git (a git work tree, a linked worktree, or a submodule checkout), git is
#   REQUIRED: `git ls-files -z -co --exclude-per-directory=.gitignore` lists tracked plus untracked files minus
#   the paths the repository's own .gitignore files ignore (gitignored scratch such as .helix-verify/ is NOT
#   read). .git/info/exclude and the user's global excludes file are deliberately NOT applied, so the result
#   does not depend on host-local settings; a directory listed only there IS read (a loud FAIL, never a silent
#   miss). An untracked nested git repository is walked the same way. If git is missing from PATH, or git
#   cannot read the repository at root, the check stops with exit 2 and says why; it never falls back to
#   reading ignored files. Without .git at root (a plain directory, e.g. the test's copies) `find` is used.
#   Both branches skip any path with a submodules/, evidence/, node_modules/ or vendor/ component. Paths may
#   contain spaces and non-ASCII characters; a path containing a newline is refused (exit 2).
# Exit codes: 0 all agree | 1 drift or unparsable declaration (every FAIL line names its file) | 2 pin
#   missing/empty/malformed, no go.mod found, discovery impossible (see above), or usage error.
# Summary line: "checked N declarations" counts every declaration examined, passing or failing.
# COVERED CLASS (inventory taken with a control-needled git grep, HRD-125 review rounds 1-3):
#   * every go.mod (leading blanks allowed): the `go` directive (exactly one) and every
#     `toolchain goX` line (a toolchain differing from the pin FAILs; absence is fine)
#   * every Dockerfile*/Containerfile*/*.dockerfile: ALL `FROM` stages whose image's last path component is
#     `golang`, under any registry (including one with a port, e.g. localhost:5000/golang:TAG). Comment lines
#     are dropped before `\` continuations are joined (as the Dockerfile reference does). A FROM whose image
#     uses ${VAR}/$VAR is resolved with the defaults of the ARGs declared before the first FROM: if it resolves
#     to golang it is refused (a --build-arg can override a default, so it is not a pin); if it cannot be
#     resolved it is refused (the image is unknown); otherwise it is skipped. A tag-less golang FROM is refused.
#   * every Go version mention in README.md, docs/user_guide.md, docs/developer_guide.md, docs/formats.md
#     (all occurrences; each file must mention at least one). A mention is `goX.Y[.Z]` (any case, no space),
#     `Go X.Y[.Z]` / `GO X.Y[.Z]` (capital G, one space), or lower-case `go X.Y.Z` (three components); prose
#     such as "can go 2.5 times faster" is not a version mention.
# SCOPED OUT (reason): EVIDENCE.md - historical host/measurement record (e.g. "go1.26.8 linux/amd64" on the
#   measuring host), not a declaration of the version to use.
#   docs/tracking/helixtrack-outbox.json - generated from the registry, quotes versions from item text.
#   Toolchain-selection inputs that do not exist today (inventory, review rounds 2 and 3) and are NOT checked:
#   ENV GOTOOLCHAIN in a Dockerfile, `export GOTOOLCHAIN=` in own scripts, go.work (gitignored), .go-version,
#   in-image Go downloads, Go mentions in docs other than the four above, prose forms "Go version X" /
#   "golang X" / "Go >= X". Adding any of them means extending this check in the same change.
#   qa/lcp-interop/README.md - runs a digest-pinned golang image (sha256), opaque to a
#   textual check; its Go version is recorded in evidence/lcp-interop-provenance/PROVENANCE.txt ("go1.27.3 alpine").
#   evidence/ and generated tracker docs (docs/Issues*, docs/Fixed*) - historical records, frozen.
# NOTE: `go X.Y.Z` in go.mod is a MINIMUM, not an exact pin: a newer local Go builds with itself. Only the
#   Dockerfile tag is exact; use --runtime to compare the Go actually selected.
set -u
self_dir="$(cd "$(dirname "$0")" && pwd)"
. "$self_dir/lib/git_local_env.sh" || { echo "FAIL cannot load $self_dir/lib/git_local_env.sh"; exit 2; }
git_local_env_clear
mode=static; root=""
for a in "$@"; do case "$a" in --list) mode=list;; --runtime) mode=runtime;; -*) echo "usage: $0 [--list|--runtime] [root]" >&2; exit 2;; *) root="$a";; esac; done
root="${root:-$(cd "$self_dir/.." && pwd)}"
[ -d "$root" ] || { echo "FAIL root '$root' is not a directory"; exit 2; }
DOCS=(README.md docs/user_guide.md docs/developer_guide.md docs/formats.md)
# --- discovery: the branch is decided here, in the main shell, so every refusal exits 2 with its reason
branch=find
if [ -e "$root/.git" ]; then
  command -v git >/dev/null 2>&1 || { echo "FAIL git is not on PATH but '$root' is a git work tree (.git present): its .gitignore cannot be applied and ignored files must not be read; install git or put it on PATH"; exit 2; }
  top="$(git -C "$root" rev-parse --show-toplevel 2>/dev/null)" \
    || { echo "FAIL git cannot read the repository at '$root': $(git -C "$root" rev-parse --show-toplevel 2>&1 >/dev/null | head -3 | tr '\n' ' ')"; exit 2; }
  [ "$(cd "$top" && pwd -P)" = "$(cd "$root" && pwd -P)" ] || { echo "FAIL '$root' has .git but git reports the top level '$top'"; exit 2; }
  branch=git
fi
git_list() { # git_list <dir> <prefix>: tracked + untracked-not-ignored files, NUL-separated; nested repos walked
  local d="$1" p="$2" e
  while IFS= read -r -d '' e; do
    case "$e" in
      */) [ -e "$d/$e.git" ] && git_list "$d/$e" "$p$e" ;;
      *) printf '%s\0' "$p$e" ;;
    esac
  done < <(git -C "$d" ls-files -z -co --exclude-per-directory=.gitignore)
}
disc0() {
  local f
  if [ "$branch" = git ]; then git_list "$root" ""; else
    ( cd "$root" && find . \( -name .git -o -name submodules -o -name evidence -o -name node_modules -o -name vendor \) -prune -o \
      -type f \( -name go.mod -o -name 'Dockerfile*' -o -name 'Containerfile*' -o -name '*.dockerfile' \) -print0 ) | sed -z 's#^\./##'
  fi | while IFS= read -r -d '' f; do
    case "/$f" in */submodules/*|*/evidence/*|*/node_modules/*|*/vendor/*) continue ;; esac
    case "${f##*/}" in go.mod|Dockerfile*|Containerfile*|*.dockerfile) ;; *) continue ;; esac
    [ -f "$root/$f" ] && printf '%s\0' "$f"
  done | LC_ALL=C sort -zu
}
files=(); while IFS= read -r -d '' f; do files+=("$f"); done < <(disc0)
for f in "${files[@]}"; do case "$f" in *$'\n'*) echo "FAIL a discovered path contains a newline (unsupported): $(printf '%q' "$f")"; exit 2;; esac; done
if [ "$mode" = list ]; then echo config/go_toolchain.txt; [ ${#files[@]} -gt 0 ] && printf '%s\n' "${files[@]}"; printf '%s\n' "${DOCS[@]}"; exit 0; fi
cfg="$root/config/go_toolchain.txt"
[ -f "$cfg" ] || { echo "FAIL config/go_toolchain.txt: missing"; exit 2; }
want="$(tr -d '\r' < "$cfg" | sed -E 's/[ \t]+$//; /^[ \t]*(#.*)?$/d')"
[ "$(printf '%s\n' "$want" | grep -c .)" = 1 ] && printf '%s' "$want" | grep -qE '^[0-9]+\.[0-9]+\.[0-9]+$' \
  || { echo "FAIL config/go_toolchain.txt: need exactly one X.Y.Z line (comments with # allowed), got: '$want'"; exit 2; }
rc=0; n=0
bad() { echo "FAIL $1: $2"; rc=1; n=$((n+1)); }
good() { echo "ok   $1: $2"; n=$((n+1)); }
VRE='[0-9]+\.[0-9]+(\.[0-9]+)?'
gomods=(); others=()
for f in "${files[@]}"; do case "${f##*/}" in go.mod) gomods+=("$f");; *) others+=("$f");; esac; done
[ "${#gomods[@]}" -gt 0 ] || { echo "FAIL no go.mod found under '$root' ($branch discovery)"; exit 2; }
for f in "${gomods[@]}"; do
  txt="$(tr -d '\r' < "$root/$f")"
  gos="$(printf '%s\n' "$txt" | sed -nE 's/^[ \t]*go[ \t]+([^ \t]+)[ \t]*(\/\/.*)?$/\1/p')"
  c="$(printf '%s\n' "$gos" | grep -c .)"
  if [ "$c" != 1 ]; then bad "$f" "expected exactly one go directive, found $c"
  elif ! printf '%s' "$gos" | grep -qE "^$VRE\$"; then bad "$f" "could not parse go directive '$gos'"
  elif [ "$gos" = "$want" ]; then good "$f" "go $gos"; else bad "$f" "go $gos, want $want"; fi
  tcs="$(printf '%s\n' "$txt" | sed -nE 's/^[ \t]*toolchain[ \t]+go([^ \t]+)[ \t]*(\/\/.*)?$/\1/p')"
  for t in $tcs; do if [ "$t" = "$want" ]; then good "$f" "toolchain go$t"; else bad "$f" "toolchain go$t, want go$want"; fi; done
done
for f in "${others[@]}"; do
  out="$(tr -d '\r' < "$root/$f" | awk -v want="$want" -v f="$f" '
    function subst(s,   o, tok, nm) { o=""
      while (match(s, /\$\{[A-Za-z_][A-Za-z0-9_]*\}|\$[A-Za-z_][A-Za-z0-9_]*/)) {
        tok=substr(s, RSTART, RLENGTH); nm=tok; gsub(/[${}]/, "", nm); o=o substr(s, 1, RSTART-1); s=substr(s, RSTART+RLENGTH)
        if (nm in arg) o=o arg[nm]; else o=o tok }
      return o s }
    { l=$0
      if (l ~ /^[ \t]*#/) next
      if (cont != "") { l = cont " " l; cont="" }
      if (l ~ /\\[ \t]*$/) { sub(/\\[ \t]*$/, "", l); cont=l; next }
      low=tolower(l)
      if (low ~ /^[ \t]*arg[ \t]/) { if (!seenfrom) { sub(/^[ \t]*[^ \t]+[ \t]+/, "", l); k=split(l, a, /[ \t]+/)
          for (j=1; j<=k; j++) if (a[j] ~ /^[A-Za-z_][A-Za-z0-9_]*=/) { nm=a[j]; sub(/=.*/, "", nm); v=a[j]; sub(/^[^=]*=/, "", v); gsub(/^["\047]|["\047]$/, "", v); arg[nm]=v } }
        next }
      if (low !~ /^[ \t]*from[ \t]/) next
      seenfrom=1; sub(/^[ \t]+/, "", l); n=split(l, w, /[ \t]+/); i=2; while (i<=n && w[i] ~ /^--/) i++
      raw=w[i]; ref=raw
      if (ref ~ /\$/) { ref=subst(ref); if (ref ~ /\$/) { print "FAIL " f ": line " NR ": ARG-based FROM image " raw " cannot be resolved (give the ARG a literal default before the first FROM, or use a literal image)"; next } }
      at=index(ref, "@"); if (at) ref=substr(ref, 1, at-1)
      lc=0; for (p=1; p<=length(ref); p++) { ch=substr(ref, p, 1); if (ch == "/") lc=0; else if (ch == ":") lc=p }
      if (lc) { name=substr(ref, 1, lc-1); tag=substr(ref, lc+1) } else { name=ref; tag="" }
      comp=name; sub(/^.*\//, "", comp)
      if (comp != "golang") next
      if (raw ~ /\$/) { print "FAIL " f ": line " NR ": ARG-based golang FROM cannot be verified (" raw " resolves to " ref "; use a literal tag)"; next }
      if (tag == "") { print "FAIL " f ": line " NR ": golang FROM without a version tag (" raw ")"; next }
      if (match(tag, /^[0-9]+\.[0-9]+(\.[0-9]+)?/)) v=substr(tag, 1, RLENGTH); else { print "FAIL " f ": line " NR ": could not parse golang tag " tag; next }
      if (v == want) print "ok   " f ": line " NR ": golang " tag; else print "FAIL " f ": line " NR ": golang " tag ", want " want }')"
  [ -n "$out" ] || continue
  printf '%s\n' "$out"
  printf '%s\n' "$out" | grep -q '^FAIL' && rc=1
  n=$((n+$(printf '%s\n' "$out" | grep -cE '^(ok|FAIL) ')))
done
for f in "${DOCS[@]}"; do
  if [ ! -f "$root/$f" ]; then bad "$f" "missing"; continue; fi
  vs="$(tr -d '\r' < "$root/$f" | grep -oE "\b([Gg][Oo]$VRE|G[Oo] $VRE|go [0-9]+\.[0-9]+\.[0-9]+)\b" | sed -E 's/^[Gg][Oo] ?//')"
  if [ -z "$vs" ]; then bad "$f" "no Go version mention found"; continue; fi
  for v in $vs; do if [ "$v" = "$want" ]; then good "$f" "Go $v"; else bad "$f" "Go $v, want $want"; fi; done
done
if [ "$mode" = runtime ]; then
  for f in "${gomods[@]}"; do
    got="$(cd "$root/$(dirname "$f")" && go env GOVERSION 2>&1)"
    if [ "$got" = "go$want" ]; then good "runtime $f" "go env GOVERSION = $got"; else bad "runtime $f" "go env GOVERSION = '$got', want go$want"; fi
  done
fi
echo "checked $n declarations against pin $want; rc=$rc"
exit $rc
