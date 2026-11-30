#!/usr/bin/env bash
# Test for scripts/check_go_toolchain_pin.sh (HRD-125): the control must pass, every drift mutant must fail
# with a FAIL line naming the mutated file, every correct-value probe must pass, config errors exit 2.
# Mutants M07..M12, M19, M26 are the reviewer-found survivors of round 1, adopted permanently.
# Exit codes: 0 all cases as expected | 1 any case wrong.
set -u
here="$(cd "$(dirname "$0")/.." && pwd)"; chk="$here/scripts/check_go_toolchain_pin.sh"
base="$(mktemp -d)"; : "${base:?}"; trap 'rm -rf "${base:?}"' EXIT
bad=0; total=0
while read -r f; do mkdir -p "$base/master/$(dirname "$f")"; cp "$here/$f" "$base/master/$f"; done < <(bash "$chk" --list "$here")
bash "$chk" "$here" >/dev/null || { echo "FAIL real tree check"; exit 1; }
# case <id> <expect-rc> <expect-grep|-> <shell snippet run inside the copied tree>
case_() {
  local id="$1" erc="$2" eg="$3" snip="$4" t="$base/case_$1"; total=$((total+1))
  cp -r "$base/master" "$t"; ( cd "$t" && eval "$snip" ) >/dev/null 2>&1
  # the edit must have applied (a probe whose sed stops matching would pass vacuously)
  if [ "$id" != C0 ] && diff -rq "$base/master" "$t" >/dev/null 2>&1; then echo "FAIL $id: edit did not change the tree"; bad=$((bad+1)); return; fi
  local out rc; out="$(bash "$chk" "$t" 2>&1)"; rc=$?
  if [ "$rc" != "$erc" ]; then echo "FAIL $id: rc=$rc want $erc"; bad=$((bad+1)); return; fi
  if [ "$eg" != - ] && ! printf '%s\n' "$out" | grep -qE "$eg"; then echo "FAIL $id: output lacks /$eg/: $(printf '%s' "$out" | grep FAIL | head -2)"; bad=$((bad+1)); return; fi
  echo "PASS $id (rc=$rc)"; rm -rf "${t:?}"
}
case_ C0 0 - ':'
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
case_ M13 1 'ARG-based' "sed -i '1i ARG GO_VERSION=1.26.8' server/Dockerfile; sed -i 's/^FROM golang:[^ ]*/FROM golang:\${GO_VERSION}-alpine/' server/Dockerfile"
case_ M14 1 'ARG-based' "sed -i '1i ARG GO_VERSION=1.27.3' server/Dockerfile; sed -i 's/^FROM golang:[^ ]*/FROM golang:\${GO_VERSION}-alpine/' server/Dockerfile"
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
# the --runtime mode must fail when the selected Go differs (fake go on PATH), pass when it matches
total=$((total+1)); mkdir -p "$base/fakebin"; printf '#!/bin/sh\necho go1.26.8\n' > "$base/fakebin/go"; chmod +x "$base/fakebin/go"
if PATH="$base/fakebin:$PATH" bash "$chk" --runtime "$base/master" >/dev/null 2>&1; then echo "FAIL R01 runtime mismatch passed"; bad=$((bad+1)); else echo "PASS R01 runtime mismatch fails"; fi
total=$((total+1)); printf '#!/bin/sh\necho go1.27.3\n' > "$base/fakebin/go"
if PATH="$base/fakebin:$PATH" bash "$chk" --runtime "$base/master" >/dev/null 2>&1; then echo "PASS R02 runtime match passes"; else echo "FAIL R02 runtime match refused"; bad=$((bad+1)); fi
# I1 (round 2 review): in a git work tree, gitignored dirs are not read; untracked-not-ignored files are
gitcase() { # id expect-rc grep snippet(run after git init + .gitignore '.helix-verify/')
  local id="$1" erc="$2" eg="$3" snip="$4" t="$base/git_$1"; total=$((total+1)); cp -r "$base/master" "$t"
  ( cd "$t" && git init -q . && printf '.helix-verify/\n' > .gitignore && eval "$snip" ) >/dev/null 2>&1
  local out rc; out="$(bash "$chk" "$t" 2>&1)"; rc=$?
  if [ "$rc" != "$erc" ] || { [ "$eg" != - ] && ! printf '%s\n' "$out" | grep -qE "$eg"; }; then echo "FAIL $id: rc=$rc want $erc /$eg/"; bad=$((bad+1)); return; fi
  echo "PASS $id (rc=$rc)"; rm -rf "${t:?}"
}
IGN="mkdir -p .helix-verify/g/x && printf 'module x\n\ngo 1.16\n' > .helix-verify/g/x/go.mod && printf 'FROM golang:1.16\n' > .helix-verify/g/x/Dockerfile"
gitcase G01 0 - "$IGN"
gitcase G02 1 '^FAIL tests/helixqa_web/go.mod' "$IGN; mkdir -p tests/helixqa_web && printf 'module w\n\ngo 1.26\n' > tests/helixqa_web/go.mod"
gitcase G03 1 '^FAIL core/go.mod' "$IGN; git add -A; sed -i 's/^go .*/go 1.26.8/' core/go.mod"
# the same ignored files in a NON-git copy ARE read (find fallback), proving the cases above test the git branch
total=$((total+1)); cp -r "$base/master" "$base/nogit"; mkdir -p "$base/nogit/.helix-verify/g" && printf 'module x\n\ngo 1.16\n' > "$base/nogit/.helix-verify/g/go.mod"
if bash "$chk" "$base/nogit" >/dev/null 2>&1; then echo "FAIL G04 non-git fallback ignored extra go.mod"; bad=$((bad+1)); else echo "PASS G04 non-git fallback reads it"; fi
echo "== $((total-bad))/$total cases as expected"
[ $bad = 0 ]
