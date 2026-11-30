#!/usr/bin/env bash
# run_helixqa_banks.sh - execute the Helix HelixQA banks against a freshly started helix-server.
#
# usage: run_helixqa_banks.sh <helix-server-binary> <helixqa-binary> <out-dir> <label>
#
# What it does (everything is created and removed by this script, loopback only):
#   1. builds the deterministic fixture library (fixtures/make_fixtures.py) in a temp dir
#   2. ensures a disposable redis:7.4-alpine container (podman, rootless, 127.0.0.1:26379) and FLUSHES it
#      so the stateful KOSync bank always starts from an empty store
#   3. starts the server (in-memory catalog) on 127.0.0.1:28090, registers + scans the fixture library
#   4. runs `helixqa http` over banks/ and saves <label>.txt (verbose) and <label>.json (machine report)
#   5. stops the server it started (by its own PID only)
# Exit status is helixqa's own: 0 only when every case PASSed.
# The redis container is left running for a follow-up run; remove with: podman rm -f hrdiso-hq-redis
set -u
SERVER_BIN=$1; HQA_BIN=$2; OUT=$3; LABEL=$4
HERE=$(cd "$(dirname "$0")" && pwd)
PORT=28090; BASE=http://127.0.0.1:$PORT; ADMIN='Authorization: Bearer hq-admin-token'
mkdir -p "$OUT"; WORK=$(mktemp -d); SRV_PID=
cleanup() { [ -n "$SRV_PID" ] && kill "$SRV_PID" 2>/dev/null; wait "$SRV_PID" 2>/dev/null; rm -rf "${WORK:?}"; }
trap cleanup EXIT

ss -ltn 2>/dev/null | grep -q ":$PORT " && { echo "port $PORT already in use" >&2; exit 69; }
python3 -I "$HERE/fixtures/make_fixtures.py" "$WORK/lib" || exit 70
podman container exists hrdiso-hq-redis || podman run -d --rm --name hrdiso-hq-redis -p 127.0.0.1:26379:6379 docker.io/library/redis:7.4-alpine >/dev/null || exit 71
for _ in $(seq 1 30); do [ "$(podman exec hrdiso-hq-redis redis-cli ping 2>/dev/null)" = PONG ] && break; sleep 1; done
podman exec hrdiso-hq-redis redis-cli flushall >/dev/null || exit 72

HELIX_ADDRESS=127.0.0.1:$PORT HELIX_REDIS_URL=redis://127.0.0.1:26379 HELIX_ADMIN_TOKEN=hq-admin-token \
HELIX_OPDS_USERNAME=hq-reader HELIX_OPDS_PASSWORD=hq-password HELIX_KOSYNC_REGISTRATION=true HELIX_HTTP3=false \
HELIX_COVER_CACHE="$WORK/covers" HELIX_EXTERNAL_URL=$BASE GIN_MODE=release \
  "$SERVER_BIN" > "$OUT/$LABEL.server.log" 2>&1 &
SRV_PID=$!
for _ in $(seq 1 60); do curl -fs "$BASE/readyz" >/dev/null 2>&1 && break; kill -0 "$SRV_PID" 2>/dev/null || { echo "server died" >&2; exit 73; }; sleep 0.5; done
curl -fs -XPOST "$BASE/v1/sources" -H "$ADMIN" -d "{\"id\":\"hq-lib\",\"protocol\":\"local\",\"root\":\"$WORK/lib\"}" >/dev/null || exit 74
curl -fs -XPOST "$BASE/v1/scans" -H "$ADMIN" -d '{"source_id":"hq-lib","prefix":""}' >/dev/null || exit 75
for _ in $(seq 1 40); do curl -fs "$BASE/v1/scans" -H "$ADMIN" | grep -q '"state":"succeeded"' && break; sleep 0.25; done

"$HQA_BIN" http --banks "$HERE/banks" --base-url "$BASE" --verbose --json > "$OUT/$LABEL.raw.txt" 2> "$OUT/$LABEL.stderr.txt"
RC=$?
python3 -I - "$OUT/$LABEL.raw.txt" "$OUT/$LABEL" <<'PY'
import sys
raw = open(sys.argv[1], "rb").read().decode("utf-8", "replace")  # failure excerpts may embed binary page bytes
i = raw.index("\n{\n") + 1
open(sys.argv[2] + ".txt", "w", encoding="utf-8").write(raw[:i])
open(sys.argv[2] + ".json", "w", encoding="utf-8").write(raw[i:])
PY
rm -f "$OUT/$LABEL.raw.txt"
echo "helixqa exit=$RC" | tee "$OUT/$LABEL.exit"
exit $RC
