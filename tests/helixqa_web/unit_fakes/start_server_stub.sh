#!/usr/bin/env bash
# UNIT-CLASS DOUBLE (tests/test_run_web_bank.py): replaces tools/isolation/start_server.sh in the test's throw-away repo copy.
# No redis, no server: it only creates the socket directory the -b bridge needs and logs its calls.
set -eu
case $1 in
  start) mkdir -p "$3/sock"; chmod 700 "$3/sock"; echo "stub-start st=$3 MODE=${MODE:-}" >> "${FAKELOG:?}";;
  stop) echo "stub-stop $2" >> "${FAKELOG:?}";;
esac
