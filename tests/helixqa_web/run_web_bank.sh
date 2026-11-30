#!/usr/bin/env bash
# run_web_bank.sh - HRD-038: execute qa/helixqa/web_banks/helix-web.yaml in a rootless, network-less container.
# usage: run_web_bank.sh <helix-server-bin> <out-dir below evidence/> [bank.yaml]
#   env: WEBRUNNER = the built webrunner binary (`go build` in tests/helixqa_web with a go.work over the submodules)
#        ISO_WORK  = scratch directory strictly inside ~/.cache/claude-tmp or ~/.cache/helix-iso (tools/isolation/bindcheck.py)
#        WEBDIR    = optional (mutant) copy of clients/web; clients/web must already hold node_modules and the built dist/
#        PW_CACHE  = optional Playwright browser cache bound read-only as /ms-playwright (default ~/.cache/ms-playwright)
# Exit: 0 only when the container run AND the host-side verify_report.py both pass; otherwise non-zero (never masked).
# Control flow is unit-tested with a fake podman on PATH (tests/test_run_web_bank.py, UNIT-CLASS: never evidence of a live run).
# Host side is headless: server + redis via tools/isolation/start_server.sh (MODE=hq: the fixed throwaway credentials the
# bank hard-codes). The browser runs ONLY inside the container made by tools/isolation/run_container.sh (--network none; the
# server is reached through the unix-socket bridge on the container's 127.0.0.1:38191). Nothing touches the host display.
# Output contract of run_container.sh (review rounds 3, 5, 6): the container proof (-p) and the raw streams (-o) stay in a
# HOST-ONLY directory; after the container stopped $OUT is scanned (safe_io scan --allow) and only sanitized copies are published.
# Tree policy (review round 4, G5): $HERE/publish_web.py then refuses any layout but shots/ (report.json + *.png) plus text
# files, any host-written name the container planted and a report.json holding a raw control character, and rewrites every
# other container text file through sanitize.py; verify_report.py escapes every report value it prints.
# Bank (review round 2, I4): the bank is copied ONCE to a host-only file ($HW/bank.yaml, never mounted) and verify_report.py
# reads THAT copy; the container gets its own copy, mounted read-only, whose sha256 must still equal the host copy after the
# run. verify_report.txt (host-written) starts with the sha256 stamps of this runner, verify_report.py, the host bank file,
# the report and the container proof, then verify_report.py adds host_bank_cases_sha256; tests/test_helixqa_banks.py WEB-META
# compares five of these six stamps before a bank may claim executed: true (host_bank_sha256 is informational only).
# Memory: GUI container 1.5 GiB + redis 128 MiB < 2 GiB; one container at a time (refuses if any hrdiso-* is running).
set -euo pipefail
SERVER_BIN=${1:?usage: run_web_bank.sh <helix-server-bin> <out-dir> [bank.yaml]}; OUT=${2:?usage: run_web_bank.sh <helix-server-bin> <out-dir> [bank.yaml]}
HERE=$(cd "$(dirname "$0")" && pwd); R=$(cd "$HERE/../.." && pwd)
BANK=${3:-$R/qa/helixqa/web_banks/helix-web.yaml}; : "${WEBRUNNER:?set WEBRUNNER to the built webrunner binary}"
WORK=${ISO_WORK:?set ISO_WORK to a scratch dir inside ~/.cache/claude-tmp or ~/.cache/helix-iso}
# ISO_WORK is checked with the same rule run_container.sh applies (bindcheck.iso_error) BEFORE anything below it is deleted
python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import bindcheck as b; e = b.iso_error(sys.argv[2], b.home_of(), sys.argv[3]); e and sys.exit("run_web_bank: " + e)' \
  "$R/tools/isolation" "$WORK" "$R" || exit 64
[ -z "$(podman ps -q --filter name=hrdiso)" ] || { echo "another hrdiso-* container is running; one at a time" >&2; exit 75; }
"$R/tools/isolation/fresh_out.sh" "$OUT"; OUT=$(cd "$OUT" && pwd)
RUN=$WORK/hrd038; rm -rf "${RUN:?}"; mkdir -p "$RUN/lib" "$RUN/bin" "$RUN/banks" "$RUN/inside"
ST=$RUN/st; HW=$RUN/host-proof; RAW=$HW/raw; mkdir -p "$HW"; mkdir -m 700 "$RAW"
SIO="python3 -I $R/tools/isolation/safe_io.py"; SAN="python3 -I $R/tools/isolation/sanitize.py"
sha() { sha256sum < "$1" | cut -d' ' -f1; }
# shellcheck disable=SC2329 # invoked indirectly by the EXIT trap below
cleanup() { "$R/tools/isolation/start_server.sh" stop "$ST" >/dev/null 2>&1 || true; }
trap cleanup EXIT
python3 -I "$R/qa/helixqa/fixtures/make_fixtures.py" "$RUN/lib"
cp "$WEBRUNNER" "$RUN/bin/webrunner"; chmod 755 "$RUN/bin/webrunner"
WEB=$R/clients/web; [ -z "${WEBDIR:-}" ] || { cp -a "$WEBDIR" "$RUN/web"; WEB=$RUN/web; }   # WEBDIR: a (mutant) copy of the client
HB=$HW/bank.yaml; cp "$BANK" "$HB"; cp "$HB" "$RUN/banks/bank.yaml"; cp "$HERE/inside_web_bank.sh" "$RUN/inside/"
BANK_SHA=$(sha "$HB")
MODE=hq "$R/tools/isolation/start_server.sh" start "$SERVER_BIN" "$ST" "$RUN/lib"
RC=0
"$R/tools/isolation/run_container.sh" -n hrdiso-hrd038 -o "$RAW" -p "$HW/container_proof.json" -m 1536m -c 2 -t 600 \
  -r "$WEB:/work/web" -r "$RUN/inside:/work/inside" -r "$RUN/bin:/work/bin" -r "$RUN/banks:/work/banks" \
  -r "${PW_CACHE:-$HOME/.cache/ms-playwright}:/ms-playwright" -w "$OUT:/out" -b "$ST/sock" \
  -e SERVER=http://127.0.0.1:38191 -e BANK=/work/banks/bank.yaml -e PLAYWRIGHT_BROWSERS_PATH=/ms-playwright -e "NO_AUTOEXIT_SHIM=${NO_AUTOEXIT_SHIM:-}" \
  -- sh /work/inside/inside_web_bank.sh || RC=$?
# the container is gone: refuse a tainted output tree, then publish sanitized streams and the host-written proof (never raw container bytes)
$SIO scan "$OUT" --allow || { echo "run_web_bank: $OUT holds a link, special file, control artifact or non-allow-listed file written by the container: evidence is tainted" >&2; exit 1; }
# tree policy (review round 4, G5): only shots/ as a directory, images only in shots/, no planted host-written name, a
# report.json without raw control; every other container text file is rewritten through sanitize.py ("[container] ")
python3 -I "$HERE/publish_web.py" "$OUT" || { echo "run_web_bank: $OUT breaks the publish layout or holds a raw control in report.json: evidence is tainted" >&2; exit 1; }
[ ! -f "$RAW/stdout.raw" ] || $SAN < "$RAW/stdout.raw" | $SIO put "$OUT" container_stdout.txt
[ ! -f "$RAW/stderr.raw" ] || $SAN --prefix "[container:stderr] " < "$RAW/stderr.raw" | $SIO put "$OUT" container_stderr.txt
[ ! -f "$HW/container_proof.json" ] || $SIO put "$OUT" container_proof.json < "$HW/container_proof.json"
# post-run cross-check: report.json re-derived against the files it claims (hashes, structure, counts, pins, attempts,
# viewport); the expectation comes from the host-only bank copy $HB, which no container ever mounts (review round 2, I4)
{ echo "runner_sha256=$(sha "${BASH_SOURCE[0]}")"; echo "verify_report_sha256=$(sha "$HERE/verify_report.py")"
  echo "host_bank_sha256=$BANK_SHA"; echo "report_sha256=$(sha "$OUT/shots/report.json" 2>/dev/null || echo missing)"
  echo "proof_sha256=$(sha "$HW/container_proof.json" 2>/dev/null || echo missing)"; } > "$HW/verify.txt"
# the mounted copy is read-only; if it still changed (an escape or a wrong mount), the run is refused even when verify passes
MOUNTED_SHA=$(sha "$RUN/banks/bank.yaml" 2>/dev/null) || MOUNTED_SHA=missing
BANKRC=0
if [ "$MOUNTED_SHA" != "$BANK_SHA" ]; then
  echo "FAIL the container changed or removed its bank copy (host $BANK_SHA, mounted $MOUNTED_SHA)" >> "$HW/verify.txt"; BANKRC=1
fi
if [ "$RC" -eq 0 ]; then
  python3 -I "$HERE/verify_report.py" "$OUT/shots" --bank "$HB" >> "$HW/verify.txt" 2>&1 || RC=$?
else
  echo "verify_report skipped: container run failed (exit $RC)" >> "$HW/verify.txt"
fi
[ "$RC" -ne 0 ] || RC=$BANKRC
echo "exit=$RC" >> "$HW/verify.txt"
$SAN --prefix "" < "$HW/verify.txt" | $SIO put "$OUT" verify_report.txt
$SAN --prefix "" < "$HW/verify.txt" >&2
exit "$RC"
