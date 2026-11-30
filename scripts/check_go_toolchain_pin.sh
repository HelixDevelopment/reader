#!/usr/bin/env bash
# Asserts every Go version declaration agrees with config/go_toolchain.txt. Usage: check_go_toolchain_pin.sh [root]
set -u
root="${1:-$(cd "$(dirname "$0")/.." && pwd)}"
want="$(tr -d ' \n' < "${root:?}/config/go_toolchain.txt")"
[ -n "$want" ] || { echo "FAIL: empty pin"; exit 2; }
rc=0
chk() { # file sed-expr [label]
  local got; got="$(sed -nE "$2" "$root/$1" | head -1)"
  if [ "$got" = "$want" ]; then echo "ok   $1 ${3:-go} = $got"; else echo "FAIL $1 ${3:-go} = '${got:-<none>}' want $want"; rc=1; fi
}
chk core/go.mod 's/^go ([0-9.]+)$/\1/p'
chk server/go.mod 's/^go ([0-9.]+)$/\1/p'
chk server/Dockerfile 's/^FROM golang:([0-9.]+)-alpine.*/\1/p'
chk README.md 's/.*\*\*Requirements:\*\* Go ([0-9.]+),.*/\1/p'
chk docs/user_guide.md 's/^- Go ([0-9.]+) for a source build;/\1/p'
chk docs/developer_guide.md 's/^- Go ([0-9.]+), matching both.*/\1/p'
exit $rc
