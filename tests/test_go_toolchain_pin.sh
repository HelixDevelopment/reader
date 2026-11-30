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
# the --runtime mode must fail when the selected Go differs (fake go on PATH), pass when it matches
total=$((total+1)); mkdir -p "$base/fakebin"; printf '#!/bin/sh\necho go1.26.8\n' > "$base/fakebin/go"; chmod +x "$base/fakebin/go"
if PATH="$base/fakebin:$PATH" bash "$chk" --runtime "$base/master" >/dev/null 2>&1; then echo "FAIL R01 runtime mismatch passed"; bad=$((bad+1)); else echo "PASS R01 runtime mismatch fails"; fi
total=$((total+1)); printf '#!/bin/sh\necho go1.27.3\n' > "$base/fakebin/go"
if PATH="$base/fakebin:$PATH" bash "$chk" --runtime "$base/master" >/dev/null 2>&1; then echo "PASS R02 runtime match passes"; else echo "FAIL R02 runtime match refused"; bad=$((bad+1)); fi
echo "== $((total-bad))/$total cases as expected"
[ $bad = 0 ]
