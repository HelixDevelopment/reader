#!/usr/bin/env bash
# HRD-027: does the real helix-server honour HELIX_AI_MEMORY_EF_SEARCH?
#
# Builds the server and the probe on the host (non-GUI, allowed by
# docs/test-isolation.md), copies both into a rootless pgvector container that
# has NO network (--network none), recreates the database, starts the real
# server inside the container on loopback, and runs the probe against it.
# Everything that talks to PostgreSQL or HTTP happens inside the container.
#
#   run_width_probe.sh <label> [width]
#     label  output name, for example red-1 or green-2
#     width  value given to HELIX_AI_MEMORY_EF_SEARCH (default 400)
#
# Environment: PG (container name, default hrdiso-hrd027-pg; must start hrdiso-).
# Output: <label>.json (probe verdict), <label>.server.log, <label>.meta.txt.
# Exit code: the probe's (0 WIDTH_APPLIED, 1 WIDTH_IGNORED, 3 INCONCLUSIVE, 2 error).
set -euo pipefail
label="${1:?label required}"
width="${2:-400}"
case "$label" in *[!A-Za-z0-9_-]*|'') echo "bad label" >&2; exit 64;; esac
case "$width" in *[!0-9]*|'') echo "bad width" >&2; exit 64;; esac
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
PG="${PG:-hrdiso-hrd027-pg}"
case "$PG" in hrdiso-*) ;; *) echo "container name must start hrdiso-" >&2; exit 64;; esac
podman inspect "$PG" >/dev/null
[ "$(podman inspect -f '{{.HostConfig.NetworkMode}}' "$PG")" = none ] || { echo "$PG must run with --network none" >&2; exit 65; }
work="$(mktemp -d)"
trap 'rm -rf "${work:?}"' EXIT
( cd "$ROOT/server" && CGO_ENABLED=0 go build -o "$work/helix-server" ./cmd/helix-server && CGO_ENABLED=0 go build -o "$work/widthprobe" internal/aimemory/widthprobe/probe.go )
{
  echo "label=$label width=$width time=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_head=$(git -C "$ROOT" rev-parse HEAD) dirty_files=$(git -C "$ROOT" status --porcelain | wc -l)"
  echo "helix_server_sha256=$(sha256sum "$work/helix-server" | cut -d' ' -f1)"
  echo "widthprobe_sha256=$(sha256sum "$work/widthprobe" | cut -d' ' -f1)"
  echo "container=$PG image=$(podman inspect -f '{{.ImageName}}' "$PG") image_id=$(podman inspect -f '{{.Image}}' "$PG") network=$(podman inspect -f '{{.HostConfig.NetworkMode}}' "$PG")"
  for f in internal/aimemory/postgres.go internal/config/config.go cmd/helix-server/main.go; do
    echo "source $f sha256=$(sha256sum "$ROOT/server/$f" | cut -d' ' -f1)"
  done
} > "$HERE/$label.meta.txt"
podman cp "$work/helix-server" "$PG:/tmp/helix-server"
podman cp "$work/widthprobe" "$PG:/tmp/widthprobe"
stop_server() { podman exec "$PG" bash -c 'if [ -s /tmp/hs.pid ]; then kill "$(cat /tmp/hs.pid)" 2>/dev/null; for _ in $(seq 1 40); do kill -0 "$(cat /tmp/hs.pid)" 2>/dev/null || break; sleep 0.25; done; rm -f /tmp/hs.pid; fi'; }
stop_server
podman exec "$PG" psql -U hrd -d postgres -qc 'DROP DATABASE IF EXISTS widthprobe' -c 'CREATE DATABASE widthprobe' >/dev/null
podman exec "$PG" psql -U hrd -d widthprobe -qc 'CREATE EXTENSION vector' >/dev/null
DSN='postgres://hrd@127.0.0.1:5432/widthprobe?sslmode=disable'
podman exec -d \
  -e HELIX_ADDRESS=127.0.0.1:18080 -e HELIX_ADMIN_TOKEN=widthprobe-local-token \
  -e HELIX_POSTGRES_DSN="$DSN" -e HELIX_AI_MEMORY=1 -e HELIX_EMBEDDING_DIMENSIONS=384 \
  -e HELIX_AI_MEMORY_EF_SEARCH="$width" -e HELIX_HTTP3=false \
  "$PG" bash -c 'echo $$ > /tmp/hs.pid; exec /tmp/helix-server > /tmp/helix-server.log 2>&1'
for _ in $(seq 1 60); do
  podman exec "$PG" bash -c '(echo > /dev/tcp/127.0.0.1/18080) 2>/dev/null' && break || sleep 0.5
done
set +e
podman exec "$PG" /tmp/widthprobe -server http://127.0.0.1:18080 -dsn "$DSN" -token widthprobe-local-token -width "$width" > "$HERE/$label.json"
rc=$?
set -e
podman exec "$PG" cat /tmp/helix-server.log > "$HERE/$label.server.log" 2>&1 || true
stop_server
echo "probe_exit=$rc" >> "$HERE/$label.meta.txt"
cat "$HERE/$label.json"
exit "$rc"
