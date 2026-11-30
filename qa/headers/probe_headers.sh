#!/usr/bin/env bash
# probe_headers.sh <helix-server-binary> <out.tsv> [extra ENV=VALUE ...]
# HRD-056: starts the REAL server binary on a loopback port (plain HTTP, then TLS), requests every registered
# route class plus 401/404/405 responses with curl and writes one TSV row per (mode, request, header) to <out.tsv>.
# Credentials are throwaway random values generated here, passed only through the server's environment and curl's
# -u/-H; response headers never contain them and they are never written to the output.
# Host safety: loopback only, one server process which this script owns and kills; no container, no display.
set -eu -o pipefail
BIN=${1:?binary}; OUT=${2:?out.tsv}; shift 2
W=$(mktemp -d "${TMPDIR:-/tmp}/hrdhdr.XXXXXX"); trap 'kill "${PID:-0}" 2>/dev/null || true; wait "${PID:-0}" 2>/dev/null || true; rm -rf "${W:?}"' EXIT
USER_=u$RANDOM$RANDOM; PASS_=$(head -c12 /dev/urandom | base64 | tr -dc A-Za-z0-9); ADMIN_=$(head -c12 /dev/urandom | base64 | tr -dc A-Za-z0-9)
PORT=${HDR_PORT:-18761}
: > "$OUT"; printf 'mode\trequest\tstatus\theader\tvalue\n' >> "$OUT"
start() { # start <tls 0|1>
  local tls=$1; shift; local env=(HELIX_ADDRESS=127.0.0.1:$PORT HELIX_OPDS_USERNAME=$USER_ HELIX_OPDS_PASSWORD=$PASS_ HELIX_ADMIN_TOKEN=$ADMIN_ HELIX_COVER_CACHE=$W/covers HELIX_KOSYNC_REGISTRATION=true)
  [ "$tls" = 1 ] && env+=(HELIX_TLS_CERT=$W/c.pem HELIX_TLS_KEY=$W/k.pem)
  env "${env[@]}" "$@" "$BIN" >"$W/server.log" 2>&1 & PID=$!
  for _ in $(seq 1 50); do curl -sk -o /dev/null "http$([ "$tls" = 1 ] && echo s)://127.0.0.1:$PORT/healthz" && return 0; sleep 0.2; done
  echo "server did not start" >&2; tail -5 "$W/server.log" >&2; return 1
}
stop() { kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true; PID=0; }
probe() { # probe <mode> <scheme> <label> <curl args...>
  local mode=$1 scheme=$2 label=$3; shift 3
  local m=(-X "${label%% *}"); [ "${label%% *}" = HEAD ] && m=(--head)   # curl -X HEAD would wait for a body
  curl -sk --max-time 10 -D "$W/h" -o /dev/null "$@" "${m[@]}" "$scheme://127.0.0.1:$PORT${label#* }" || true
  local st; st=$(head -1 "$W/h" | awk '{print $2}')
  for h in content-security-policy x-content-type-options strict-transport-security cache-control x-frame-options referrer-policy permissions-policy alt-svc vary; do
    local v; v=$( { grep -i "^$h:" "$W/h" || true; } | head -1 | cut -d: -f2- | tr -d '\r' | sed 's/^ *//'); printf '%s\t%s\t%s\t%s\t%s\n' "$mode" "$label" "$st" "$h" "${v:--}" >> "$OUT"
  done
}
sweep() { # sweep <mode> <scheme>
  local m=$1 s=$2 B=(-u "$USER_:$PASS_") A=(-H "Authorization: Bearer $ADMIN_")
  probe "$m" "$s" "GET /healthz"; probe "$m" "$s" "GET /readyz"; probe "$m" "$s" "GET /v1/formats"; probe "$m" "$s" "GET /v1/protocols"
  probe "$m" "$s" "GET /v1/works" "${B[@]}"; probe "$m" "$s" "GET /v1/works/nope" "${B[@]}"; probe "$m" "$s" "GET /v1/editions/nope" "${B[@]}"
  probe "$m" "$s" "GET /v1/covers/nope" "${B[@]}"; probe "$m" "$s" "HEAD /v1/covers/nope" "${B[@]}"
  probe "$m" "$s" "GET /v1/files/nope/content" "${B[@]}"; probe "$m" "$s" "GET /v1/files/nope/license" "${B[@]}"
  probe "$m" "$s" "GET /opds/1.2" "${B[@]}"; probe "$m" "$s" "GET /opds/1.2/opensearch.xml" "${B[@]}"; probe "$m" "$s" "GET /opds/1.2/publications" "${B[@]}"
  probe "$m" "$s" "GET /opds/2.0" "${B[@]}"; probe "$m" "$s" "GET /opds/2.0/publications" "${B[@]}"; probe "$m" "$s" "GET /opds/1.2/editions/nope" "${B[@]}"
  probe "$m" "$s" "GET /opds-pse/stream/nope/0" "${B[@]}"
  probe "$m" "$s" "GET /users/auth"; probe "$m" "$s" "POST /users/create"; probe "$m" "$s" "GET /syncs/progress/doc"
  probe "$m" "$s" "GET /v1/scans" "${A[@]}"; probe "$m" "$s" "GET /v1/sync/progress/u/b" "${A[@]}"
  probe "$m" "$s" "GET /v1/works?noauth=1"   # no credentials -> 401
  probe "$m" "$s" "GET /v1/scans?noauth=1"
  probe "$m" "$s" "GET /no-such-route"; probe "$m" "$s" "POST /healthz"
}
openssl req -x509 -newkey rsa:2048 -nodes -keyout "$W/k.pem" -out "$W/c.pem" -days 1 -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1 >/dev/null 2>&1
start 0 "$@"; sweep http http; probe http-xfp http "GET /healthz" -H "X-Forwarded-Proto: https"; stop
start 1 "$@"; sweep tls https; stop
echo "rows=$(($(wc -l < "$OUT")-1))"
