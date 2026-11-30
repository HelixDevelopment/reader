#!/usr/bin/env bash
# test_go_toolchain_pin_contexts.sh - HRD-125 review round 3 (I-1, convergence note): drive the Go toolchain pin
# check, its self-test and the local gate runner through every REAL invocation context, not only a plain call
# in a clean clone. Every case builds its own scratch git repository ("toy") that carries a copy of THIS
# repository's gate tooling (so a mutated copy of the tooling is what runs) and passes all 9 gates.
# Contexts covered (case ids):
#   X01 pin self-test with an inherited ABSOLUTE GIT_INDEX_FILE (as git exports to a pre-commit hook): the
#       index file must stay byte-identical and the self-test must pass
#   X02 pin self-test with inherited GIT_DIR + GIT_WORK_TREE of another repository: that repository's index
#       must stay byte-identical
#   X03 gate-runner self-test (scripts/gates/test_run_local_gates.sh) with an inherited absolute
#       GIT_INDEX_FILE: byte-identical, self-test passes (slow; set PIN_CTX_SLOW=0 to skip it, reported SKIP)
#   H01 pre-commit hook (installed by scripts/gates/install_hooks.sh), `git commit -a`
#   H02 hook, partial commit `git commit -- <path>` (another staged change must stay staged, uncommitted)
#   H03 hook, plain `git add` + `git commit`
#   H04 hook, `git commit --amend -a`
#   H05 hook, `git commit -a` run from a subdirectory
#   H06 hook, `git commit -a` in a linked worktree (git worktree add)
#   H07 hook, merge commit after a resolved conflict (`git commit --no-edit`)
#   H08 hook, `git commit -a` inside a submodule checkout
#   H09 hook, `git commit -a` in a repository whose path contains spaces and non-ASCII characters
#   H10 hook refuses a Go version drift committed with `git commit -a` (gate 8 checks what is committed)
#   H11 hook in a linked worktree refuses a drift made in THAT worktree (gate 8 checks the worktree, not the
#       main checkout)
#   D01 check run from a subdirectory with a relative path; D02 pin self-test run from a subdirectory
#   D03 check on a submodule checkout: .gitignore applies (ignored drift not read), untracked drift is read
# For every committed hook case: commit rc 0, a new HEAD, the commit changes exactly the expected paths, the
# number of index entries is unchanged, and the hook printed "local gates: 9/9 passed".
# Not covered here (covered elsewhere): no git on PATH, foreign GIT_INDEX_FILE for the check itself, gitignored
# scratch, paths with spaces in the find branch (tests/test_go_toolchain_pin.sh); --root and per-gate wiring
# (scripts/gates/test_run_local_gates.sh). A merge without conflict runs git's pre-merge-commit hook, which
# install_hooks.sh does not install: such a merge is not gated (git behaviour, documented in docs/testing.md).
# Usage: tests/test_go_toolchain_pin_contexts.sh            all cases
#        PIN_CTX_CASES="X01 H01" tests/...                 only the listed cases (used by the mutant runner)
# Exit codes: 0 every selected case as expected | 1 a case wrong | 3 cannot run (constitution submodule missing).
set -u
here="$(cd "$(dirname "$0")/.." && pwd)"
. "$here/scripts/lib/git_local_env.sh" || { echo "FAIL cannot load scripts/lib/git_local_env.sh"; exit 1; }
git_local_env_clear
const="$here/submodules/constitution"
[ -f "$const/scripts/gates/cm_machine_evidence_at_every_gate.sh" ] || { echo "INCONCLUSIVE constitution submodule not initialised under $const"; exit 3; }
base="$(mktemp -d -t pinctx_XXXXXX)"; : "${base:?}"; trap 'chmod -R u+w "${base:?}" 2>/dev/null; rm -rf "${base:?}"' EXIT
pass=0; fail=0; skip=0
ok() { pass=$((pass+1)); echo "PASS $1"; }
bad() { fail=$((fail+1)); echo "FAIL $1"; }
want() { [ -z "${PIN_CTX_CASES:-}" ] && return 0; case " $PIN_CTX_CASES " in *" $1 "*) return 0;; esac; return 1; }
GC=(git -c user.email=t@t -c user.name=t -c protocol.file.allow=always -c init.defaultBranch=main)
HDR=$'id\tcapability\tbluff_type\tseverity\tclaim_status\tlayer\tsource\tevidence_path\tevidence_sha256\tproducer\tlast_verified\tnotes'
mktoy() { # mktoy <dir>: scratch repo with a copy of this repository's gate tooling, committed, all 9 gates pass
  local d="$1" pf
  mkdir -p "$d/docs/evidence" "$d/evidence" "$d/core" "$d/config" "$d/tests" "$d/submodules" || return 1
  cp -r "$here/scripts" "$d/scripts" && cp "$here/tests/test_go_toolchain_pin.sh" "$d/tests/" && cp "$here/config/delivery.conf" "$d/config/" || return 1
  find "$d/scripts" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null
  ln -s "$const" "$d/submodules/constitution"
  while IFS= read -r pf; do mkdir -p "$d/$(dirname "$pf")"; cp "$here/$pf" "$d/$pf"; done < <(bash "$here/scripts/check_go_toolchain_pin.sh" --list "$here")
  { printf 'l1\nl2\nl3\n'; cat "$d/README.md"; } > "$d/README.md.new" && mv "$d/README.md.new" "$d/README.md"
  echo ok > "$d/evidence/a.log"; printf 'package x\n\nfunc F() int { return 1 }\n' > "$d/core/a.go"
  { echo "$HDR"; printf 'LED-001\tcap\tdoc-vs-code-drift\thigh\tVERIFIED\tSOURCE\tREADME.md:2\tevidence/a.log\tnone\tcmd\t2026-11-23\tn\n'; } > "$d/docs/claim_reality_ledger.tsv"
  printf '.helix-verify/\n__pycache__/\n' > "$d/.gitignore"; mkdir -p "$d/.helix-verify/g"; printf 'module x\n\ngo 1.16\n' > "$d/.helix-verify/g/go.mod"
  printf 'notes\n' > "$d/notes.txt"; printf 'other\n' > "$d/other.txt"
  ( cd "$d" && "${GC[@]}" init -q . && "${GC[@]}" add -A && "${GC[@]}" commit -qm init ) >/dev/null 2>&1 || return 1
  bash "$d/scripts/gates/build_evidence_manifest.sh" --root "$d" >/dev/null 2>&1 || return 1
  ( cd "$d" && "${GC[@]}" add -A && "${GC[@]}" commit -qm manifest ) >/dev/null 2>&1 || return 1
}
hook() { # install the pre-commit hook with the toy's own installer into the toy's (common) hooks dir
  local d="$1" hd; hd="$(git -C "$d" rev-parse --path-format=absolute --git-path hooks)"; mkdir -p "$hd"
  bash "$d/scripts/gates/install_hooks.sh" --hooks-dir "$hd" >/dev/null 2>&1
}
idx() { git -C "$1" ls-files | wc -l; }
# hookcheck <id> <dir> <rc> <head-before> <idx-before> <expected changed paths, space-separated, sorted> <log>
hookcheck() {
  local id="$1" d="$2" rc="$3" hb="$4" ib="$5" exp="$6" log="$7" got
  if [ "$rc" != 0 ]; then bad "$id: commit rc=$rc: $(grep -E 'GATE .*FAIL|error|fatal' "$log" | head -3 | tr '\n' '|')"; return; fi
  [ "$(git -C "$d" rev-parse HEAD)" != "$hb" ] || { bad "$id: HEAD unchanged"; return; }
  got="$(git -C "$d" diff --name-only HEAD~1 HEAD | LC_ALL=C sort | tr '\n' ' ' | sed 's/ $//')"
  [ "$got" = "$exp" ] || { bad "$id: committed paths '$got', want '$exp'"; return; }
  [ "$(idx "$d")" = "$ib" ] || { bad "$id: index entries $(idx "$d"), want $ib"; return; }
  grep -q 'local gates: 9/9 passed' "$log" || { bad "$id: hook did not report 9/9: $(grep -E '^(GATE|===)' "$log" | tr '\n' '|')"; return; }
  ok "$id"
}
# --- X01/X02: inherited repository-local variables must not let the pin self-test touch a foreign index
if want X01 || want X02; then
  t="$base/x"; mktoy "$t" || { bad "X: toy repo"; }
  cp "$t/.git/index" "$base/x.index"; s0="$(sha256sum < "$base/x.index")"
  if want X01; then
    out="$(GIT_INDEX_FILE="$base/x.index" bash "$here/tests/test_go_toolchain_pin.sh" 2>&1)"; rc=$?
    { [ $rc = 0 ] && [ "$(sha256sum < "$base/x.index")" = "$s0" ]; } && ok "X01 absolute GIT_INDEX_FILE: index byte-identical, self-test rc 0" \
      || bad "X01 rc=$rc index $( [ "$(sha256sum < "$base/x.index")" = "$s0" ] && echo unchanged || echo CHANGED) entries=$(GIT_INDEX_FILE="$base/x.index" git -C "$t" ls-files 2>/dev/null | wc -l): $(printf '%s\n' "$out" | grep FAIL | head -2 | tr '\n' '|')"
  fi
  if want X02; then
    s1="$(sha256sum < "$t/.git/index")"
    out="$(GIT_DIR="$t/.git" GIT_WORK_TREE="$t" bash "$here/tests/test_go_toolchain_pin.sh" 2>&1)"; rc=$?
    { [ $rc = 0 ] && [ "$(sha256sum < "$t/.git/index")" = "$s1" ]; } && ok "X02 GIT_DIR+GIT_WORK_TREE of another repo: its index byte-identical, self-test rc 0" \
      || bad "X02 rc=$rc: $(printf '%s\n' "$out" | grep FAIL | head -2 | tr '\n' '|')"
  fi
fi
if want X03; then
  if [ "${PIN_CTX_SLOW:-1}" = 0 ]; then skip=$((skip+1)); echo "SKIP X03 (PIN_CTX_SLOW=0)"; else
    t="$base/x3"; mktoy "$t" || bad "X03: toy repo"; cp "$t/.git/index" "$base/x3.index"; s0="$(sha256sum < "$base/x3.index")"
    out="$(GIT_INDEX_FILE="$base/x3.index" bash "$here/scripts/gates/test_run_local_gates.sh" 2>&1)"; rc=$?
    { [ $rc = 0 ] && [ "$(sha256sum < "$base/x3.index")" = "$s0" ]; } && ok "X03 gate self-test with absolute GIT_INDEX_FILE: byte-identical, rc 0" \
      || bad "X03 rc=$rc index $( [ "$(sha256sum < "$base/x3.index")" = "$s0" ] && echo unchanged || echo CHANGED): $(printf '%s\n' "$out" | grep FAIL | head -2 | tr '\n' '|')"
  fi
fi
# --- H01..H11: the real pre-commit hook under real git commands
hc() { # hc <id> <dir-to-commit-in> <toy> <expected paths> <commit args...>  (edits done by the caller)
  local id="$1" cd_="$2" d="$3" exp="$4"; shift 4
  local hb ib rc log="$base/$id.log"; hb="$(git -C "$d" rev-parse HEAD)"; ib="$(idx "$d")"
  ( cd "$cd_" && "${GC[@]}" commit "$@" ) > "$log" 2>&1; rc=$?
  hookcheck "$id" "$d" "$rc" "$hb" "$ib" "$exp" "$log"
}
if want H01; then t="$base/h01"; mktoy "$t" && hook "$t" && echo more >> "$t/notes.txt" && hc H01 "$t" "$t" "notes.txt" -qam probe; fi
if want H02; then t="$base/h02"; if mktoy "$t" && hook "$t"; then echo more >> "$t/notes.txt"; echo staged >> "$t/other.txt"; git -C "$t" add other.txt
  hc H02 "$t" "$t" "notes.txt" -qm probe -- notes.txt
  [ "$(git -C "$t" diff --cached --name-only)" = other.txt ] && ok "H02b other staged change still staged" || bad "H02b staged set: $(git -C "$t" diff --cached --name-only | tr '\n' ' ')"; fi; fi
if want H03; then t="$base/h03"; mktoy "$t" && hook "$t" && echo more >> "$t/notes.txt" && git -C "$t" add notes.txt && hc H03 "$t" "$t" "notes.txt" -qm probe; fi
if want H04; then t="$base/h04"; if mktoy "$t" && hook "$t"; then echo a >> "$t/notes.txt"; ( cd "$t" && "${GC[@]}" commit -qam first --no-verify ) >/dev/null 2>&1
  echo b >> "$t/other.txt"; hb="$(git -C "$t" rev-parse HEAD)"; ib="$(idx "$t")"; log="$base/H04.log"
  ( cd "$t" && "${GC[@]}" commit -q --amend -a --no-edit ) > "$log" 2>&1; rc=$?
  hookcheck H04 "$t" "$rc" "$hb" "$ib" "notes.txt other.txt" "$log"; fi; fi
if want H05; then t="$base/h05"; mktoy "$t" && hook "$t" && echo more >> "$t/notes.txt" && hc H05 "$t/core" "$t" "notes.txt" -qam probe; fi
if want H06 || want H11; then t="$base/h06"; if mktoy "$t" && hook "$t" && git -C "$t" worktree add -q "$base/h06wt" -b wtb >/dev/null 2>&1; then
  w="$base/h06wt"
  if want H06; then echo more >> "$w/notes.txt"; hc H06 "$w" "$w" "notes.txt" -qam probe; fi
  if want H11; then sed -i 's/^go .*/go 1.26.8/' "$w/core/go.mod"; hb="$(git -C "$w" rev-parse HEAD)"
    ( cd "$w" && "${GC[@]}" commit -qam drift ) > "$base/H11.log" 2>&1; rc=$?
    { [ $rc != 0 ] && [ "$(git -C "$w" rev-parse HEAD)" = "$hb" ] && grep -q '^GATE go_toolchain_pin_check FAIL' "$base/H11.log"; } \
      && ok "H11 worktree drift refused by gate 8" || bad "H11 rc=$rc: $(grep -E '^(GATE|===)' "$base/H11.log" | tr '\n' '|')"; fi
  else bad "H06: worktree setup"; fi; fi
if want H07; then t="$base/h07"; if mktoy "$t" && hook "$t"; then
  ( cd "$t" && git checkout -qb side && echo side > notes.txt && "${GC[@]}" commit -qam side --no-verify && git checkout -q main \
    && echo main > notes.txt && "${GC[@]}" commit -qam mainside --no-verify && { "${GC[@]}" merge -q side >/dev/null 2>&1; true; } \
    && echo merged > notes.txt && git add notes.txt ) >/dev/null 2>&1
  hb="$(git -C "$t" rev-parse HEAD)"; ib="$(idx "$t")"; log="$base/H07.log"
  ( cd "$t" && "${GC[@]}" commit -q --no-edit ) > "$log" 2>&1; rc=$?
  hookcheck H07 "$t" "$rc" "$hb" "$ib" "notes.txt" "$log"
  [ "$(git -C "$t" rev-list --parents -1 HEAD | wc -w)" = 3 ] && ok "H07b merge commit has two parents" || bad "H07b not a merge commit"; fi; fi
if want H08 || want D03; then t="$base/h08toy"; s="$base/h08super"; if mktoy "$t" && mkdir -p "$s" && ( cd "$s" && "${GC[@]}" init -q . && "${GC[@]}" submodule add -q "$t" sub && "${GC[@]}" commit -qm sub ) >/dev/null 2>&1; then
  m="$s/sub"; mkdir -p "$m/.helix-verify/g"; printf 'module x\n\ngo 1.16\n' > "$m/.helix-verify/g/go.mod"
  if want D03; then
    out="$(bash "$here/scripts/check_go_toolchain_pin.sh" "$m" 2>&1)"; rc=$?; [ $rc = 0 ] && ok "D03a submodule: ignored drift not read" || bad "D03a rc=$rc: $(printf '%s\n' "$out" | grep FAIL | head -2)"
    mkdir -p "$m/extra"; printf 'module e\n\ngo 1.26\n' > "$m/extra/go.mod"
    out="$(bash "$here/scripts/check_go_toolchain_pin.sh" "$m" 2>&1)"; rc=$?; { [ $rc = 1 ] && printf '%s\n' "$out" | grep -q '^FAIL extra/go.mod'; } && ok "D03b submodule: untracked drift read" || bad "D03b rc=$rc"
    rm -rf "${m:?}/extra"
  fi
  if want H08; then hook "$m" && echo more >> "$m/notes.txt" && hc H08 "$m" "$m" "notes.txt" -qam probe; fi
  else bad "H08: submodule setup"; fi; fi
if want H09; then t="$base/dir with space/vé toy"; mkdir -p "$base/dir with space"; mktoy "$t" && hook "$t" && echo more >> "$t/notes.txt" && hc H09 "$t" "$t" "notes.txt" -qam probe; fi
if want H10; then t="$base/h10"; if mktoy "$t" && hook "$t"; then sed -i 's/^go .*/go 1.26.8/' "$t/core/go.mod"; hb="$(git -C "$t" rev-parse HEAD)"
  ( cd "$t" && "${GC[@]}" commit -qam drift ) > "$base/H10.log" 2>&1; rc=$?
  { [ $rc != 0 ] && [ "$(git -C "$t" rev-parse HEAD)" = "$hb" ] && grep -q '^GATE go_toolchain_pin_check FAIL' "$base/H10.log"; } \
    && ok "H10 drift refused by gate 8 under commit -a" || bad "H10 rc=$rc: $(grep -E '^(GATE|===)' "$base/H10.log" | tr '\n' '|')"; fi; fi
# --- D01/D02: invocation from a subdirectory
if want D01; then t="$base/d01"; mktoy "$t" && { out="$(cd "$t/core" && bash ../scripts/check_go_toolchain_pin.sh 2>&1)"; rc=$?
  { [ $rc = 0 ] && ! printf '%s\n' "$out" | grep -q helix-verify; } && ok "D01 check from a subdirectory (default root)" || bad "D01 rc=$rc"; }; fi
if want D02; then t="$base/d02"; mktoy "$t" && { out="$(cd "$t/core" && bash ../tests/test_go_toolchain_pin.sh 2>&1)"; rc=$?
  [ $rc = 0 ] && ok "D02 pin self-test from a subdirectory" || bad "D02 rc=$rc: $(printf '%s\n' "$out" | grep FAIL | head -2)"; }; fi
echo "== $pass passed, $fail failed, $skip skipped"
[ $fail = 0 ] && [ $pass -gt 0 ]
