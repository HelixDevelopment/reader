HRD-038 / PR #46 round 4: post-merge check

github/main moved during round 4: 52526ca -> 1380cb7 (PR #44, HRD-125 Go toolchain pin, merged).
It was merged INTO the branch with a merge commit, never a rebase: head ef4e5747781eb679ddd3aa3201368e1ef07439ba, on
top of the round-4 commit.

No file is changed by both main (52526ca..1380cb7) and this PR. The merge changed no file under tests/helixqa_web, the
three test files, or scripts/mutlib.py. So the round-4 mutation harness results (evidence/HRD-038-helixqa-web-r4/,
run on the pre-merge commit) apply to the same bytes of every mutated file. They were not re-run.

Re-run on the merged head, once each:
  go_toolchain_pin.txt
    scripts/check_go_toolchain_pin.sh (from PR #44) now covers tests/helixqa_web/go.mod: go 1.27.3 ok, rc 0.
    This replaces the round-3 PR-body note "PR #44 is not merged, so its pin check does not enforce this go.mod".
  local_gates.txt
    9/9 passed (now including go_toolchain_pin_check and go_toolchain_pin_selftest).
  unit_test_helixqa_banks.txt     116 OK
  unit_test_verify_report.txt     59 OK
  unit_test_run_web_bank.txt      27 OK (UNIT-CLASS, fake podman)
  go_test.txt                     ok

UNIT-CLASS only. The live in-container run stays UNCONFIRMED (HRD-038 acceptance, HRD-137).
