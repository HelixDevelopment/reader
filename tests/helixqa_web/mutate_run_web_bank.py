#!/usr/bin/env python3
"""HRD-038 mutation matrix for run_web_bank.sh (review round 1 of PR #46, finding I2; round 2, I4 and m-R2-4): reviewer
mutants V1, V2, V20 (round 1) and N1, N6, N7, N8, N9 (round 2, rev-pr46b/tools/rev_rwb_mutants.py) are adopted verbatim
(N7 as the same span move) and must be KILLED by tests/test_run_web_bank.py (UNIT-CLASS, fake podman). Temp copy;
working tree untouched. Round 4: reviewer mutants RM1-RM5 and RM8 (round 3, rev-pr46c/tools/rev3_rwb_mutants.py) adopted
verbatim; PW0-PW7 (own) make every rule of the new tree policy tests/helixqa_web/publish_web.py load-bearing. The suite runs with -f (failfast): a mutant is KILLED by its first failing test,
a survivor still runs every test, so the verdict is the same as a full run and the matrix takes minutes, not hours."""
import os, sys
ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import mutlib
S = "tests/helixqa_web/run_web_bank.sh"
P = "tests/helixqa_web/publish_web.py"
VERIFY = 'python3 -I "$HERE/verify_report.py" "$OUT/shots" --bank "$HB" >> "$HW/verify.txt" 2>&1 || RC=$?'
SRC = open(os.path.join(ROOT, S)).read()
# N7 (reviewer): the bank is copied into the mount only AFTER the container run (one span move)
_a = SRC.index('cp "$HB" "$RUN/banks/bank.yaml"; ')
_b = SRC.index("-- sh /work/inside/inside_web_bank.sh || RC=$?\n") + len("-- sh /work/inside/inside_web_bank.sh || RC=$?\n")
N7_SPAN = SRC[_a:_b]
N7_MOVED = N7_SPAN.replace('cp "$HB" "$RUN/banks/bank.yaml"; ', "", 1) + 'cp "$HB" "$RUN/banks/bank.yaml"\n'
M = [
 # reviewer-authored (review.txt table rows V1, V2, V20), adopted verbatim
 (S, "V1 verify `|| RC=$?` -> `|| true` (failed check still exit 0)", VERIFY, VERIFY.replace("|| RC=$?", "|| true")),
 (S, "V2 container `|| RC=$?` -> `|| true` (container failure swallowed)", "-- sh /work/inside/inside_web_bank.sh || RC=$?",
  "-- sh /work/inside/inside_web_bank.sh || true"),
 (S, "V20 `exit 0` inserted after RC=0 (early exit 0, empty evidence)", "\nRC=0\n", "\nRC=0\nexit 0\n"),
 # own: the round-2 hardening must be load-bearing
 (S, "R1 ISO_WORK check removed", '"$R/tools/isolation" "$WORK" "$R" || exit 64', '"$R/tools/isolation" "$WORK" "$R" || true'),
 (S, "R2 --bank dropped from verify_report", '"$OUT/shots" --bank "$HB"', '"$OUT/shots" --bank /dev/null'),
 (S, "R3 exit code forced to 0", 'exit "$RC"', "exit 0"),
 # reviewer-authored, round 2 (review.txt I4 and m-R2-4), adopted verbatim
 (S, "N1 pipefail switched off right after it is set", "set -euo pipefail\n", "set -euo pipefail\nset +o pipefail\n"),
 (S, "N6 bank copy mounted WRITABLE", '-r "$RUN/banks:/work/banks"', '-w "$RUN/banks:/work/banks"'),
 (S, "N7 bank copied only after the container run", N7_SPAN, N7_MOVED),
 (S, "N8 one-hrdiso-at-a-time refusal removed",
  '[ -z "$(podman ps -q --filter name=hrdiso)" ] || { echo "another hrdiso-* container is running; one at a time" >&2; exit 75; }\n', ""),
 (S, "N9 container stdout published unsanitized", '[ ! -f "$RAW/stdout.raw" ] || $SAN < "$RAW/stdout.raw"', '[ ! -f "$RAW/stdout.raw" ] || cat "$RAW/stdout.raw"'),
 # own, round 3: the host-only bank copy and the sha stamps must be load-bearing
 (S, "R4 verify reads the MOUNTED bank copy", '"$OUT/shots" --bank "$HB"', '"$OUT/shots" --bank "$RUN/banks/bank.yaml"'),
 (S, "R5 mounted-bank sha check removed", 'if [ "$MOUNTED_SHA" != "$BANK_SHA" ]; then', "if false; then"),
 (S, "R6 changed bank does not fail the run", '[ "$RC" -ne 0 ] || RC=$BANKRC', "true"),
 (S, "R7 host copy taken AFTER the run (the container's version is verified)", 'HB=$HW/bank.yaml; cp "$BANK" "$HB"; cp "$HB" "$RUN/banks/bank.yaml"',
  'HB=$RUN/banks/bank.yaml; cp "$BANK" "$HB"'),
 (S, "R8 runner sha stamp dropped", 'echo "runner_sha256=$(sha "${BASH_SOURCE[0]}")"; ', ""),
 (S, "R9 report sha stamp of the wrong file", 'sha "$OUT/shots/report.json"', 'sha "$HW/container_proof.json"'),
 # reviewer-authored, round 3 (review.txt I-R3-1 / I-R3-2 / I-R3-3 / I-R3-4), adopted verbatim
 (S, "RM1 publish allow-list dropped (scan without --allow)", '$SIO scan "$OUT" --allow ||', '$SIO scan "$OUT" ||'),
 (S, "RM2 container stderr published unsanitized", '$SAN --prefix "[container:stderr] " < "$RAW/stderr.raw"', 'cat "$RAW/stderr.raw"'),
 (S, "RM3 verify_report.txt published unsanitized", '$SAN --prefix "" < "$HW/verify.txt" | $SIO put "$OUT" verify_report.txt',
  '$SIO put "$OUT" verify_report.txt < "$HW/verify.txt"'),
 (S, "RM4 verify.txt echoed to the terminal unsanitized", '$SAN --prefix "" < "$HW/verify.txt" >&2', 'cat "$HW/verify.txt" >&2'),
 (S, "RM5 deleted mounted bank copy tolerated", '|| MOUNTED_SHA=missing', '|| MOUNTED_SHA=$BANK_SHA'),
 (S, "RM8 one-at-a-time check narrowed to this container's own name", 'podman ps -q --filter name=hrdiso)', 'podman ps -q --filter name=hrdiso-hrd038)'),
 # own, round 4: the tree policy (G5 of the class matrix) and each of its rules
 (S, "PW0 tree policy not run", 'python3 -I "$HERE/publish_web.py" "$OUT" || {', 'true || {'),
 (P, "PW1 container text files published without the sanitize rewrite",
  'safe_io.put(out, name, sanitize.sanitize_bytes(data, PREFIX).encode("utf-8"))', "pass"),
 (P, "PW2 a directory other than shots/ allowed", 'if name != "shots":', "if False:"),
 (P, "PW3 planted host-written names allowed", "elif name in RESERVED:", "elif False:"),
 (P, "PW4 an image outside shots/ allowed", "elif ext in MEDIA:", "elif False:"),
 (P, "PW5 a directory inside shots/ allowed", 'bad.append(f"shots/{name!r}: a directory inside shots/")', "pass"),
 (P, "PW6 a non-PNG file inside shots/ allowed", 'elif name != "report.json" and not name.endswith(".png"):', "elif False:"),
 (P, "PW7 raw control in report.json allowed", "m = RAW_CTL.search(text)", "m = None"),
]
sys.exit(mutlib.run(["tests/helixqa_web", "tests/test_run_web_bank.py", "tests/__init__.py"], M,
                    [sys.executable, "-m", "unittest", "-f", "tests.test_run_web_bank"], timeout=900,
                    links=["tools", "qa"]))
