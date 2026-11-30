#!/usr/bin/env bash
# HRD-027 paired mutants for the AI-memory search-width change. Each mutant is
# applied to the working tree, the check that must catch it is run, and the file
# is restored from a backup whose sha256 is verified. A mutant counts as KILLED
# only when its check fails. Output: mutation.log (one line per mutant).
#   mutate.sh [unit|live|e2e|all]
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
SERVER="$ROOT/server"
PG="${PG:-hrdiso-hrd027-pg}"
LOG="$HERE/mutation.log"
which="${1:-all}"
LIVE_DSN='postgres://hrd@127.0.0.1:5432/hrd027live?sslmode=disable'
tmp="$(mktemp -d)"
trap 'rm -rf "${tmp:?}"' EXIT

apply() { # file old new
  python3 -I - "$1" "$2" "$3" <<'PY'
import sys
path, old, new = sys.argv[1:]
text = open(path).read()
if text.count(old) != 1:
    sys.exit(f"mutant anchor found {text.count(old)} times in {path}")
open(path, "w").write(text.replace(old, new))
PY
}

unit_aimemory() { ( cd "$SERVER" && go test -count=1 -run 'TestNewPostgresRejectsSearchWidthBeforeDialing' ./internal/aimemory/ ) >"$tmp/out" 2>&1; }
unit_config() { ( cd "$SERVER" && go test -count=1 -run 'TestAIMemorySearchWidth' ./internal/config/ ) >"$tmp/out" 2>&1; }
live() {
  ( cd "$SERVER" && CGO_ENABLED=0 go test -c -o "$tmp/aimem.test" ./internal/aimemory ) >"$tmp/out" 2>&1 || { echo "mutant did not build" >&2; exit 71; }
  podman cp "$tmp/aimem.test" "$PG:/tmp/aimem-mutant.test"
  podman exec -e HELIX_TEST_POSTGRES_DSN="$LIVE_DSN" "$PG" /tmp/aimem-mutant.test -test.run TestLiveSearchWidthApplied -test.count=1 >"$tmp/out" 2>&1
}
e2e() { # killed only by a WIDTH_IGNORED verdict; a harness error aborts the run
  local rc=0; "$HERE/run_width_probe.sh" "mutant-$1" 400 >"$tmp/out" 2>&1 || rc=$?
  case $rc in 0) return 0;; 1) return 1;; *) echo "probe harness error rc=$rc" >&2; cat "$tmp/out" >&2; exit 72;; esac
}

run() { # id file old new check-fn [arg]
  local id="$1" file="$SERVER/$2" old="$3" new="$4" check="$5"
  local sum; sum="$(sha256sum "$file" | cut -d' ' -f1)"
  cp "$file" "$tmp/backup"
  apply "$file" "$old" "$new"
  set +e; "$check" "$id"; local rc=$?; set -e
  cp "$tmp/backup" "$file"
  [ "$(sha256sum "$file" | cut -d' ' -f1)" = "$sum" ] || { echo "restore of $file failed" >&2; exit 70; }
  local verdict=SURVIVED
  if [ "$rc" -ne 0 ]; then
    # a non-zero exit only counts when a test assertion or the probe verdict said so
    if grep -qE -- '--- FAIL|"verdict": "WIDTH_IGNORED"' "$tmp/out"; then verdict=KILLED; else verdict=ERROR; fi
  fi
  local detail; detail="$(grep -E 'search_width_test|config_test|verdict|recall_http|FAIL:' "$tmp/out" | head -3 | tr '\n' ' ' | cut -c1-300)"
  printf '%s\t%s\tcheck=%s\trc=%s\t%s\n' "$id" "$verdict" "$check" "$rc" "$detail" | tee -a "$LOG"
}

echo "# $(date -u +%Y-%m-%dT%H:%M:%SZ) head=$(git -C "$ROOT" rev-parse HEAD) set=$which" >> "$LOG"
case "$which" in unit|all)
  run M3-config-ignores-env internal/config/config.go 'c.AIMemorySearchWidth = n' '_ = n' unit_config
  run M6-config-upper-bound internal/config/config.go 'n < 1 || n > 1000 {' 'n < 1 || n > 100000 {' unit_config
  run M4-store-validation-removed internal/aimemory/postgres.go 'if s.searchWidth < 0 || s.searchWidth > maxSearchWidth {' 'if false {' unit_aimemory
;; esac
case "$which" in live|all)
  run M1-set-config-dropped internal/aimemory/postgres.go "\"SELECT set_config('hnsw.ef_search',\$1,true)\"" '"SELECT $1::text"' live
  run M2-width-leaks-to-session internal/aimemory/postgres.go "set_config('hnsw.ef_search',\$1,true)" "set_config('hnsw.ef_search',\$1,false)" live
;; esac
case "$which" in e2e|all)
  run M5-server-wiring-dropped cmd/helix-server/main.go ', aimemory.WithSearchWidth(cfg.AIMemorySearchWidth))' ')' e2e
;; esac
