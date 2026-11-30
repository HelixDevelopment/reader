#!/usr/bin/env bash
# Paired mutant: the check must PASS on the tree and FAIL on a copy with one declaration changed.
set -u
here="$(cd "$(dirname "$0")/.." && pwd)"
bash "$here/scripts/check_go_toolchain_pin.sh" "$here" || { echo "tree check FAILED"; exit 1; }
tmp="$(mktemp -d)"; : "${tmp:?}"
mkdir -p "$tmp/config" "$tmp/core" "$tmp/server" "$tmp/docs"
for f in config/go_toolchain.txt core/go.mod server/go.mod server/Dockerfile README.md docs/user_guide.md docs/developer_guide.md; do cp "$here/$f" "$tmp/$f"; done
sed -i 's/^go .*/go 1.26.8/' "$tmp/core/go.mod"
if bash "$here/scripts/check_go_toolchain_pin.sh" "$tmp" >/dev/null; then echo "MUTANT SURVIVED"; rm -rf "${tmp:?}"; exit 1; fi
echo "mutant killed"; rm -rf "${tmp:?}"
# second mutant: Dockerfile drift must be caught
tmp="$(mktemp -d)"; : "${tmp:?}"
mkdir -p "$tmp/config" "$tmp/core" "$tmp/server" "$tmp/docs"
for f in config/go_toolchain.txt core/go.mod server/go.mod server/Dockerfile README.md docs/user_guide.md docs/developer_guide.md; do cp "$here/$f" "$tmp/$f"; done
sed -i 's/golang:[0-9.]*-alpine/golang:1.26.8-alpine/' "$tmp/server/Dockerfile"
if bash "$here/scripts/check_go_toolchain_pin.sh" "$tmp" >/dev/null; then echo "MUTANT2 SURVIVED"; rm -rf "${tmp:?}"; exit 1; fi
echo "mutant2 killed"; rm -rf "${tmp:?}"
