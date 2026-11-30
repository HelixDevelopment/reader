#!/usr/bin/env bash
# probe_headers.sh <helix-server-binary> <out.tsv> [extra ENV=VALUE ...]
# HRD-056: starts the REAL server binary on a loopback port (plain HTTP, then TLS), requests every registered
# route class plus 401/404/405 responses with curl and writes one TSV row per (mode, request, header) to <out.tsv>.
# Credentials are throwaway random values generated here, passed only through the server's environment and curl's
# -u/-H; response headers never contain them and they are never written to the output.
# A one-file comic archive is generated in the throwaway directory and ingested through the admin API, so the success
# paths of content, page streams, editions and works are probed too (not only their error paths). No cover exists for
# a comic archive, so the cover success path is covered in-process only. Pre-handler responses of the Go HTTP server
# (a request path with a bad escape, a header block over MaxHeaderBytes) are probed as the class "pre-handler".
# Host safety: loopback only, one server process which this script owns and kills; no container, no display.
set -eu -o pipefail
BIN=${1:?binary}; OUT=${2:?out.tsv}; shift 2
W=$(mktemp -d "${TMPDIR:-/tmp}/hrdhdr.XXXXXX"); # PID is 0 once the server was stopped: never pass 0 (or 1) to kill, `kill 0` signals the whole process group (§11.4.263).
cleanup() { if [ "${PID:-0}" -gt 1 ]; then kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true; fi; rm -rf "${W:?}"; }
trap cleanup EXIT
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
seed() { # seed <scheme>: ingest one comic archive; sets WID EID FID
  local sc=$1 H=(-H "Authorization: Bearer $ADMIN_" -H "Content-Type: application/json")
  mkdir -p "$W/lib"
  python3 - "$W/lib/comic.cbz" <<'PY'
import zipfile, sys, base64
png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
with zipfile.ZipFile(sys.argv[1], "w") as z:
    z.writestr("001.png", png); z.writestr("002.png", png + b"\0")
PY
  curl -sk "${H[@]}" -d "{\"id\":\"lib\",\"protocol\":\"local\",\"root\":\"$W/lib\"}" "$sc://127.0.0.1:$PORT/v1/sources" >/dev/null
  curl -sk "${H[@]}" -d '{"source_id":"lib"}' "$sc://127.0.0.1:$PORT/v1/scans" >/dev/null
  for _ in $(seq 1 50); do curl -sk "${H[@]}" "$sc://127.0.0.1:$PORT/v1/scans" | grep -q '"state":"succeeded"' && break; sleep 0.2; done
  read -r WID EID FID < <(curl -sk -u "$USER_:$PASS_" "$sc://127.0.0.1:$PORT/v1/works" | python3 -c 'import sys,json; w=json.load(sys.stdin)["works"][0]; e=w["editions"][0]; print(w["id"], e["id"], e["files"][0]["id"])')
  [ -n "${FID:-}" ] || { echo "seeding failed" >&2; return 1; }
}
stop() { if [ "${PID:-0}" -gt 1 ]; then kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true; fi; PID=0; }
probe() { # probe <mode> <scheme> <label> <curl args...>
  local mode=$1 scheme=$2 label=$3; shift 3
  local m=(-X "${label%% *}"); [ "${label%% *}" = HEAD ] && m=(--head)   # curl -X HEAD would wait for a body
  curl -sk --max-time 10 -D "$W/h" -o /dev/null "$@" "${m[@]}" "$scheme://127.0.0.1:$PORT${label#* }" || true
  local st; st=$(head -1 "$W/h" | awk '{print $2}')
  for h in content-security-policy x-content-type-options strict-transport-security cache-control x-frame-options referrer-policy permissions-policy alt-svc vary; do
    local v; v=$( { grep -i "^$h:" "$W/h" || true; } | head -1 | cut -d: -f2- | tr -d '\r' | sed 's/^ *//'); printf '%s\t%s\t%s\t%s\t%s\n' "$mode" "$label" "$st" "$h" "${v:--}" >> "$OUT"
  done
}
rawprobe() { # rawprobe <mode> <scheme> <label> <raw request with \\r\\n escapes>: a hand-written HTTP/1.1 request over a raw socket
  python3 - "$1" "$2" "$3" "$4" "$PORT" "$OUT" <<'PY'
import socket, ssl, sys
mode, scheme, label, raw, port, out = sys.argv[1:7]
if raw == "@bigheader":   # 160 headers of 8000 bytes: well over the server's 1 MiB MaxHeaderBytes (an argv entry cannot hold it)
    raw = ("GET /healthz HTTP/1.1\r\nHost: x\r\nConnection: close\r\n" + "".join("X-Big-%d: %s\r\n" % (i, "a" * 8000) for i in range(160)) + "\r\n").encode("latin-1")
else:
    raw = raw.encode().decode("unicode_escape").encode("latin-1")
sock = socket.create_connection(("127.0.0.1", int(port)), timeout=10)
if scheme == "https":
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    sock = ctx.wrap_socket(sock, server_hostname="127.0.0.1")
try:
    sock.sendall(raw)
except OSError:
    pass
buf = b""
try:
    while b"\r\n\r\n" not in buf and len(buf) < 65536:
        d = sock.recv(4096)
        if not d: break
        buf += d
except OSError:
    pass
head = buf.split(b"\r\n\r\n")[0].decode("latin-1").split("\r\n")
status = head[0].split(" ")[1] if head and head[0].startswith("HTTP/") else ""
hdrs = {}
for line in head[1:]:
    k, _, v = line.partition(":"); hdrs.setdefault(k.strip().lower(), v.strip())
with open(out, "a") as f:
    for h in "content-security-policy x-content-type-options strict-transport-security cache-control x-frame-options referrer-policy permissions-policy alt-svc vary".split():
        f.write("\t".join([mode, label, status, h, hdrs.get(h, "-")]) + "\n")
PY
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
  # success paths on the seeded comic archive
  probe "$m" "$s" "GET /v1/works/$WID" "${B[@]}"; probe "$m" "$s" "GET /v1/editions/$EID" "${B[@]}"
  probe "$m" "$s" "GET /v1/files/$FID/content" "${B[@]}"; probe "$m" "$s" "HEAD /v1/files/$FID/content" "${B[@]}"
  probe "$m" "$s" "GET /v1/files/$FID/content?range=206" "${B[@]}" -H "Range: bytes=2-5"
  probe "$m" "$s" "GET /v1/files/$FID/content?range=416" "${B[@]}" -H "Range: bytes=99999999-"
  probe "$m" "$s" "GET /v1/files/$FID/license" "${B[@]}"
  probe "$m" "$s" "GET /opds/1.2/editions/$EID" "${B[@]}"; probe "$m" "$s" "GET /opds/2.0/editions/$EID" "${B[@]}"
  probe "$m" "$s" "GET /opds-pse/stream/$FID/0" "${B[@]}"; probe "$m" "$s" "GET /opds-pse/stream/$FID/9" "${B[@]}"
  probe "$m" "$s" "GET /v1/covers/$EID" "${B[@]}"
  # responses gin writes before its middleware chain (trailing-slash redirects)
  probe "$m" "$s" "GET /v1/works/" "${B[@]}"; probe "$m" "$s" "GET /opds/1.2/" "${B[@]}"; probe "$m" "$s" "GET /healthz/"
  probe "$m" "$s" "POST /users/create/"; probe "$m" "$s" "HEAD /v1/files/$FID/content/" "${B[@]}"
  # pre-handler responses of the Go HTTP server itself (class "pre-handler")
  rawprobe "$m" "$s" "GET /%zz (bad escape)" "GET /%zz HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n"
  rawprobe "$m" "$s" "GET /healthz (header block over MaxHeaderBytes)" "@bigheader"
}
openssl req -x509 -newkey rsa:2048 -nodes -keyout "$W/k.pem" -out "$W/c.pem" -days 1 -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1 >/dev/null 2>&1
start 0 "$@"; seed http; sweep http http; probe http-xfp http "GET /healthz" -H "X-Forwarded-Proto: https"; stop
start 1 "$@"; seed https; sweep tls https; stop
echo "rows=$(($(wc -l < "$OUT")-1))"
