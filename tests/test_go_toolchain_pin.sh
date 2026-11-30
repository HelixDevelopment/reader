#!/usr/bin/env bash
# Test for scripts/check_go_toolchain_pin.sh (HRD-125): the control must pass, every drift mutant must fail
# with a FAIL line naming the mutated file, every correct-value probe must pass, config errors exit 2.
# Mutants M07..M12, M19, M26 are the reviewer-found survivors of round 1, adopted permanently; T01..T15 and
# the G05..G14, E01/E02, N50/N51, R03, B01 cases close the round-3 reviewer probes and the surviving mutants
# X04, X05, X06, X11, X12 (see tests/mutants_go_toolchain_pin.sh).
# The cases copy the repository's own declaration files (scripts/check_go_toolchain_pin.sh --list), so this
# self-test also fails when the repository itself drifts ("FAIL real tree check"; gate 8 names the file).
# Invocation contexts: repository-local git variables inherited from an enclosing git process (a pre-commit
# hook exports an absolute GIT_INDEX_FILE) are cleared first, so the temporary repositories below never read
# or write another repository's index (review round 3, I-1; tests/test_go_toolchain_pin_contexts.sh X01/X02).
# Exit codes: 0 all cases as expected | 1 any case wrong.
set -u
here="$(cd "$(dirname "$0")/.." && pwd)"; chk="$here/scripts/check_go_toolchain_pin.sh"
. "$here/scripts/lib/git_local_env.sh" || { echo "FAIL cannot load scripts/lib/git_local_env.sh"; exit 1; }
git_local_env_clear
base="$(mktemp -d)"; : "${base:?}"; trap 'rm -rf "${base:?}"' EXIT
bad=0; total=0
while IFS= read -r f; do mkdir -p "$base/master/$(dirname "$f")"; cp "$here/$f" "$base/master/$f"; done < <(bash "$chk" --list "$here")
real="$(bash "$chk" "$here" 2>&1)" || { echo "FAIL real tree check (the repository itself does not pass the check):"; printf '%s\n' "$real" | grep FAIL | head -5; exit 1; }
N0="$(bash "$chk" "$base/master" 2>&1 | sed -nE 's/^checked ([0-9]+) declarations.*/\1/p')"
# case <id> <expect-rc> <expect-grep|-> <shell snippet run inside the copied tree>
case_() {
  local id="$1" erc="$2" eg="$3" snip="$4" t="$base/case_$1"; total=$((total+1))
  cp -r "$base/master" "$t"; ( cd "$t" && eval "$snip" ) >/dev/null 2>&1
  # the edit must have applied (a probe whose sed stops matching would pass vacuously)
  if [ "$id" != C0 ] && diff -rq "$base/master" "$t" >/dev/null 2>&1; then echo "FAIL $id: edit did not change the tree"; bad=$((bad+1)); return; fi
  local out rc; out="$(bash "$chk" "$t" 2>&1)"; rc=$?
  if [ "$rc" != "$erc" ]; then echo "FAIL $id: rc=$rc want $erc: $(printf '%s' "$out" | grep FAIL | head -2 | tr '\n' '|')"; bad=$((bad+1)); return; fi
  if [ "$eg" != - ] && ! printf '%s\n' "$out" | grep -qE "$eg"; then echo "FAIL $id: output lacks /$eg/: $(printf '%s' "$out" | grep -E 'FAIL|checked' | head -2 | tr '\n' '|')"; bad=$((bad+1)); return; fi
  echo "PASS $id (rc=$rc)"; rm -rf "${t:?}"
}
case_ C0 0 "^checked $N0 declarations" ':'
case_ K01 1 '^FAIL core/go.mod' "sed -i 's/^go .*/go 1.26.8/' core/go.mod"
case_ K02 1 '^FAIL server/go.mod' "sed -i 's/^go .*/go 1.26.8/' server/go.mod"
case_ K03 1 '^FAIL tools/verify/go.mod' "sed -i 's/^go .*/go 1.25/' tools/verify/go.mod"
case_ K04 1 '^FAIL server/Dockerfile' "sed -i 's/golang:[0-9.]*-alpine/golang:1.26.8-alpine/' server/Dockerfile"
case_ K05 1 '^FAIL README.md' "sed -i 's/Go 1\.27\.3/Go 1.26.8/' README.md"
case_ K06 1 '^FAIL docs/user_guide.md' "sed -i 's/Go 1\.27\.3/Go 1.26.8/' docs/user_guide.md"
case_ K07 1 '^FAIL docs/developer_guide.md' "sed -i 's/Go 1\.27\.3/Go 1.26.8/' docs/developer_guide.md"
case_ M07 1 '^FAIL docs/formats.md' "sed -i 's/go1\.27\.3/go1.26.8/' docs/formats.md"
case_ M08 1 '^FAIL tools/verify/go.mod' "sed -i 's/^go .*/go 1.25/' tools/verify/go.mod"
case_ M09 1 '^FAIL core/go.mod: toolchain go1.28.0' "printf '\ntoolchain go1.28.0\n' >> core/go.mod"
case_ M10 1 '^FAIL server/go.mod: toolchain go1.27.9' "printf '\ntoolchain go1.27.9\n' >> server/go.mod"
case_ M11 1 '^FAIL server/Dockerfile' "printf '\nFROM golang:1.26.8-alpine AS tools\n' >> server/Dockerfile"
case_ M12 1 '^FAIL server/Dockerfile' "sed -i '1i FROM golang:1.26.8-bookworm AS gen' server/Dockerfile"
case_ M19 1 '^FAIL README.md' "printf '\n**Requirements:** Go 1.26.8, extra\n' >> README.md"
case_ M26 1 '^FAIL docs/developer_guide.md' "printf -- '- Go 1.26 or newer also works\n' >> docs/developer_guide.md"
case_ M13 1 'ARG-based golang' "sed -i '1i ARG GO_VERSION=1.26.8' server/Dockerfile; sed -i 's/^FROM golang:[^ ]*/FROM golang:\${GO_VERSION}-alpine/' server/Dockerfile"
case_ M14 1 'ARG-based golang' "sed -i '1i ARG GO_VERSION=1.27.3' server/Dockerfile; sed -i 's/^FROM golang:[^ ]*/FROM golang:\${GO_VERSION}-alpine/' server/Dockerfile"
case_ M21 1 '^FAIL core/go.mod' "sed -i '/^go /d' core/go.mod"
case_ M22 1 '^FAIL server/Dockerfile' "sed -i 's/^FROM golang:[^ ]*/from golang:1.26.8-alpine/' server/Dockerfile"
case_ M23 1 '^FAIL server/Dockerfile' "sed -i 's#^FROM golang:[^ ]*#FROM docker.io/library/golang:1.26.8-alpine#' server/Dockerfile"
case_ M25 2 'config/go_toolchain.txt' "echo 1.27 > config/go_toolchain.txt"
case_ M27 2 'config/go_toolchain.txt' "rm config/go_toolchain.txt"
case_ M28 1 '^FAIL docs/developer_guide.md' "rm docs/developer_guide.md"
case_ M30 2 'config/go_toolchain.txt' ": > config/go_toolchain.txt"
case_ P15 0 - "sed -i 's/^go .*/go 1.27.3 \/\/ pinned/' core/go.mod"
case_ P16 0 - "sed -i 's/\$/\r/' core/go.mod"
case_ P17 0 - "sed -i 's/\$/\r/' config/go_toolchain.txt"
case_ P18 0 - "sed -i '1i # pin comment' config/go_toolchain.txt"
case_ P29 0 - "sed -i 's/^go .*/go 1.27.3 /' core/go.mod"
case_ P20 0 - "sed -i '/^go /i // go 1.26.8' core/go.mod"
case_ P24 0 - "sed -i 's/^FROM golang:[^ ]*/FROM golang:1.27.3-alpine@sha256:0000000000000000000000000000000000000000000000000000000000000000/' server/Dockerfile"
case_ P31 0 - "printf '\ntoolchain go1.27.3\n' >> core/go.mod"
# m1 parser forms (round 2 survivors N03, N11-N14, N31 plus refused N02)
case_ N02 0 - "sed -i 's/^go /  go /' core/go.mod"
case_ N03 1 '^FAIL core/go.mod: toolchain go1.28.0' "printf '\n  toolchain go1.28.0\n' >> core/go.mod"
case_ N11 1 '^FAIL server/Dockerfile' "printf 'FROM \\\\\ngolang:1.26.8-alpine AS t\n' >> server/Dockerfile"
case_ N12 1 '^FAIL server/Dockerfile' "printf 'FROM docker.io/golang:1.26.8-alpine\n' >> server/Dockerfile"
case_ N13 1 '^FAIL server/Dockerfile' "printf 'FROM mirror.gcr.io/library/golang:1.26.8-alpine\n' >> server/Dockerfile"
case_ N14 1 '^FAIL server/Dockerfile' "printf '   FROM golang:1.26.8-alpine\n' >> server/Dockerfile"
case_ N31 1 '^FAIL README.md' "printf '\nGO 1.26.8 needed\n' >> README.md"
case_ N40 1 '^FAIL x.dockerfile' "printf 'FROM golang:1.26.8\n' > x.dockerfile"
# round 3 tree probes (reviewer T01-T04, T12, T14, T15) and the blind-discovery guard (X12)
case_ T01 1 '^FAIL server/Dockerfile: line [0-9]+: golang 1.26.8' "printf '# a comment ending in a backslash \\\\\nFROM golang:1.26.8-alpine AS c\n' >> server/Dockerfile"
case_ T02 1 '^FAIL server/Dockerfile: line [0-9]+: golang 1.26.8' "printf 'FROM localhost:5000/golang:1.26.8-alpine\n' >> server/Dockerfile"
case_ P02 0 'ok   server/Dockerfile: line [0-9]+: golang 1.27.3-alpine' "printf 'FROM localhost:5000/golang:1.27.3-alpine\n' >> server/Dockerfile"
case_ P03 0 - "printf 'FROM localhost:5000/alpine:3.22\n' >> server/Dockerfile"
case_ T03 1 'ARG-based golang FROM cannot be verified' "sed -i '1i ARG GO_IMAGE=golang:1.26.8-alpine' server/Dockerfile; printf 'FROM \${GO_IMAGE} AS t\n' >> server/Dockerfile"
case_ T03b 1 'cannot be resolved' "printf 'FROM \${NOPE} AS t\n' >> server/Dockerfile"
case_ P04 0 - "sed -i '1i ARG BASE=alpine:3.22' server/Dockerfile; printf 'FROM \${BASE} AS t\n' >> server/Dockerfile"
case_ T04 0 - "mkdir -p 'tools/my tool' && printf 'module m\n\ngo 1.27.3\n' > 'tools/my tool/go.mod'"
case_ T04b 1 '^FAIL tools/my tool/go.mod: go 1.26.8' "mkdir -p 'tools/my tool' && printf 'module m\n\ngo 1.26.8\n' > 'tools/my tool/go.mod'"
case_ T12 0 - "printf '\nThis build can go 2.5 times faster.\n' >> README.md"
case_ T12b 1 '^FAIL README.md: Go 1.26.8' "printf '\nset go 1.26.8 in go.mod\n' >> README.md"
case_ T14 1 'checked [0-9]+ declarations against pin 1.28.0; rc=1' "echo 1.28.0 > config/go_toolchain.txt"
case_ T15 1 "^checked $N0 declarations" "sed -i 's/^go .*/go 1.26.8/' server/go.mod"
case_ B01 2 '^FAIL no go.mod found' "find . -name go.mod -delete"
# the --runtime mode must fail when the selected Go differs (fake go on PATH), pass when it matches
total=$((total+1)); mkdir -p "$base/fakebin"; printf '#!/bin/sh\necho go1.26.8\n' > "$base/fakebin/go"; chmod +x "$base/fakebin/go"
if PATH="$base/fakebin:$PATH" bash "$chk" --runtime "$base/master" >/dev/null 2>&1; then echo "FAIL R01 runtime mismatch passed"; bad=$((bad+1)); else echo "PASS R01 runtime mismatch fails"; fi
total=$((total+1)); printf '#!/bin/sh\necho go1.27.3\n' > "$base/fakebin/go"
if PATH="$base/fakebin:$PATH" bash "$chk" --runtime "$base/master" >/dev/null 2>&1; then echo "PASS R02 runtime match passes"; else echo "FAIL R02 runtime match refused"; bad=$((bad+1)); fi
# R03 (X11): only the server module selects a different Go; every go.mod directory must be checked
total=$((total+1)); printf '#!/bin/sh\ncase "$PWD" in */server) echo go1.26.8;; *) echo go1.27.3;; esac\n' > "$base/fakebin/go"
out="$(PATH="$base/fakebin:$PATH" bash "$chk" --runtime "$base/master" 2>&1)"; rc=$?
if [ $rc = 1 ] && printf '%s\n' "$out" | grep -q '^FAIL runtime server/go.mod'; then echo "PASS R03 runtime checks every go.mod directory"; else echo "FAIL R03 rc=$rc"; bad=$((bad+1)); fi
# git work tree cases: gitignored dirs are not read; untracked-not-ignored files are (I1, round 2)
# gitcase <id> <expect-rc> <grep|-> <snippet run after git init + .gitignore '.helix-verify/'> [env assignments for the check]
gitcase() {
  local id="$1" erc="$2" eg="$3" snip="$4" envs="${5:-}" t="$base/git_$1" src; total=$((total+1)); cp -r "$base/master" "$t"
  ( cd "$t" && git init -q . && printf '.helix-verify/\n' > .gitignore && eval "$snip" ) >/dev/null 2>&1; src=$?
  # the snippet must have applied (n1): it succeeded and changed the tree beyond the .git/.gitignore set-up
  if [ $src != 0 ] || diff -rq -x .git -x .gitignore "$base/master" "$t" >/dev/null 2>&1; then echo "FAIL $id: snippet rc=$src or did not change the tree"; bad=$((bad+1)); return; fi
  local out rc; out="$(env $envs bash "$chk" "$t" 2>&1)"; rc=$?
  if [ "$rc" != "$erc" ] || { [ "$eg" != - ] && ! printf '%s\n' "$out" | grep -qE "$eg"; }; then echo "FAIL $id: rc=$rc want $erc /$eg/: $(printf '%s' "$out" | grep FAIL | head -2 | tr '\n' '|')"; bad=$((bad+1)); return; fi
  echo "PASS $id (rc=$rc)"; rm -rf "${t:?}"
}
IGN="mkdir -p .helix-verify/g/x && printf 'module x\n\ngo 1.16\n' > .helix-verify/g/x/go.mod && printf 'FROM golang:1.16\n' > .helix-verify/g/x/Dockerfile"
DRIFT="printf 'module d\n\ngo 1.26\n'"
gitcase G01 0 - "$IGN"
gitcase G02 1 '^FAIL tests/helixqa_web/go.mod' "$IGN; mkdir -p tests/helixqa_web && $DRIFT > tests/helixqa_web/go.mod"
gitcase G03 1 '^FAIL core/go.mod' "$IGN; git add -A; sed -i 's/^go .*/go 1.26.8/' core/go.mod"
gitcase G05 0 - "git add -A && rm tools/verify/go.mod"                                    # X04: deleted tracked file
gitcase G06 0 - "mkdir -p evidence/x && $DRIFT > evidence/x/go.mod"                        # X05: evidence/ pruned
gitcase G07 1 '^FAIL deploy/Dockerfile.dev' "mkdir -p deploy && printf 'FROM golang:1.26.8\n' > deploy/Dockerfile.dev"  # X06
gitcase G08 1 '^FAIL qa/build.dockerfile' "mkdir -p qa && printf 'FROM golang:1.26.8\n' > qa/build.dockerfile"         # X06
gitcase G09 1 '^FAIL ci/Containerfile.ci' "mkdir -p ci && printf 'FROM golang:1.26.8\n' > ci/Containerfile.ci"          # X06
gitcase G10 1 '^FAIL tools/vérify2/go.mod' "mkdir -p tools/vérify2 && $DRIFT > tools/vérify2/go.mod"                 # T13
gitcase G11 1 '^FAIL nested/go.mod' "mkdir nested && cd nested && git init -q . && $DRIFT > go.mod"                    # T10
gitcase G12 1 '^FAIL hid/go.mod' "printf 'hid/\n' >> .git/info/exclude && mkdir hid && $DRIFT > hid/go.mod"            # T11
gitcase G13 0 - "mkdir -p 'my tool' && printf 'module m\n\ngo 1.27.3\n' > 'my tool/go.mod'"                         # T04
gitcase G14 1 '^FAIL .helix-verify/t/go.mod' "mkdir -p .helix-verify/t && $DRIFT > .helix-verify/t/go.mod && git add -f .helix-verify/t/go.mod"  # T09
# E01/E02 (I-1): an inherited foreign GIT_INDEX_FILE / GIT_DIR must not change what the check reads
git init -q "$base/other" && ( cd "$base/other" && GIT_INDEX_FILE="$base/empty.idx" git read-tree --empty )
gitcase E01 1 '^FAIL .helix-verify/t/go.mod' "mkdir -p .helix-verify/t && $DRIFT > .helix-verify/t/go.mod && git add -f .helix-verify/t/go.mod" "GIT_INDEX_FILE=$base/empty.idx"
gitcase E02 1 '^FAIL .helix-verify/t/go.mod' "mkdir -p .helix-verify/t && $DRIFT > .helix-verify/t/go.mod && git add -f .helix-verify/t/go.mod" "GIT_DIR=$base/other/.git"
# the same ignored files in a NON-git copy ARE read (find fallback), proving the cases above test the git branch
total=$((total+1)); cp -r "$base/master" "$base/nogit"; mkdir -p "$base/nogit/.helix-verify/g" && printf 'module x\n\ngo 1.16\n' > "$base/nogit/.helix-verify/g/go.mod"
if bash "$chk" "$base/nogit" >/dev/null 2>&1; then echo "FAIL G04 non-git fallback ignored extra go.mod"; bad=$((bad+1)); else echo "PASS G04 non-git fallback reads it"; fi
# N50/N51: no git on PATH. A git work tree is refused with an explicit message (never a silent read of
# ignored files); a plain directory still works.
nb="$base/nogitbin"; mkdir -p "$nb"; for c in bash env tr sed grep awk sort find cat dirname wc head tail mkdir cp rm; do p="$(command -v "$c")" && ln -s "$p" "$nb/$c"; done
total=$((total+1)); cp -r "$base/master" "$base/ng"; ( cd "$base/ng" && git init -q . && printf '.helix-verify/\n' > .gitignore ) && mkdir -p "$base/ng/.helix-verify/g" && printf 'module x\n\ngo 1.16\n' > "$base/ng/.helix-verify/g/go.mod"
out="$(PATH="$nb" bash "$chk" "$base/ng" 2>&1)"; rc=$?
if [ $rc = 2 ] && printf '%s\n' "$out" | grep -q 'git is not on PATH' && ! printf '%s\n' "$out" | grep -q helix-verify; then echo "PASS N50 no git + git work tree: explicit exit 2"; else echo "FAIL N50 rc=$rc: $(printf '%s' "$out" | head -2 | tr '\n' '|')"; bad=$((bad+1)); fi
total=$((total+1)); out="$(PATH="$nb" bash "$chk" "$base/master" 2>&1)"; rc=$?
if [ $rc = 0 ]; then echo "PASS N51 no git + plain directory: rc 0"; else echo "FAIL N51 rc=$rc: $(printf '%s' "$out" | grep FAIL | head -2 | tr '\n' '|')"; bad=$((bad+1)); fi
echo "== $((total-bad))/$total cases as expected"
[ $bad = 0 ]
