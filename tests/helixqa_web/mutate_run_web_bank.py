#!/usr/bin/env python3
"""HRD-038 mutation matrix for run_web_bank.sh (review round 1 of PR #46, finding I2): reviewer mutants V1, V2 and V20 are
adopted verbatim and must be KILLED by tests/test_run_web_bank.py (UNIT-CLASS, fake podman). Temp copy; working tree untouched."""
import os, sys
ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import mutlib
S = "tests/helixqa_web/run_web_bank.sh"
VERIFY = 'python3 -I "$HERE/verify_report.py" "$OUT/shots" --bank "$RUN/banks/bank.yaml" > "$HW/verify.txt" 2>&1 || RC=$?'
M = [
 # reviewer-authored (review.txt table rows V1, V2, V20), adopted verbatim
 (S, "V1 verify `|| RC=$?` -> `|| true` (failed check still exit 0)", VERIFY, VERIFY.replace("|| RC=$?", "|| true")),
 (S, "V2 container `|| RC=$?` -> `|| true` (container failure swallowed)", "-- sh /work/inside/inside_web_bank.sh || RC=$?",
  "-- sh /work/inside/inside_web_bank.sh || true"),
 (S, "V20 `exit 0` inserted after RC=0 (early exit 0, empty evidence)", "\nRC=0\n", "\nRC=0\nexit 0\n"),
 # own: the round-2 hardening must be load-bearing
 (S, "R1 ISO_WORK check removed", '"$R/tools/isolation" "$WORK" "$R" || exit 64', '"$R/tools/isolation" "$WORK" "$R" || true'),
 (S, "R2 --bank dropped from verify_report", '"$OUT/shots" --bank "$RUN/banks/bank.yaml"', '"$OUT/shots" --bank /dev/null'),
 (S, "R3 exit code forced to 0", 'exit "$RC"', "exit 0"),
]
sys.exit(mutlib.run(["tests/helixqa_web", "tests/test_run_web_bank.py", "tests/__init__.py"], M,
                    [sys.executable, "-m", "unittest", "tests.test_run_web_bank"], timeout=600,
                    links=["tools", "qa"]))
