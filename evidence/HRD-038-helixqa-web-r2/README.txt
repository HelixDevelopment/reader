HRD-038 helixqa web runner - PR #46 review round 2 (round-1 verdict NO-GO at head 7d0efb56)

The round-1 evidence directory evidence/HRD-038-helixqa-web/ is sealed and frozen; it is not modified. Its
unit_verify_report.txt carries /home/<user>/ paths (review m12): every file in THIS directory has the home directory
replaced by "~" before it was written, and the collection script refuses nothing else.

Every file here was produced in the delivery clone on the uncommitted round-2 tree; the commit that lands them is the
commit that cites this directory. No container, browser, server or display was started. Nothing here is evidence of a
live run.

Files
  unit_verify_report.txt          tests.test_verify_report (UNIT): I1 (host pins, shared screenshot, zero-step case,
                                  truncated report claiming 1/1, all 17 steps on one screenshot), VR2, VR4, CLI exit codes.
  mutation_verify_report.txt      verify_report.py mutation matrix, M1-M30 (M19/M20 = reviewer VR2/VR4).
  unit_run_web_bank.txt           tests.test_run_web_bank: the REAL run_web_bank.sh + run_container.sh + bindcheck +
                                  safe_io + sanitize + verify_report with a FAKE podman first on PATH and a stub
                                  start_server.sh. UNIT-CLASS (11.4.289(C)(1)): proves control flow only.
  mutation_run_web_bank.txt       reviewer mutants V1, V2, V20 adopted verbatim + R1-R3; all must be KILLED.
  red_run_web_bank_on_round1.txt  RED: the round-2 suite against the round-1 run_web_bank.sh (head 7d0efb56) fails.
  go_test_runner.txt              go test of tests/helixqa_web (RG1 width-and-height, RG9/flag parsing, m13 step count).
  mutation_runner.txt             runner.go/main.go mutation matrix (M30-M36 new: RG1, m13, RG9, flag defaults).
  green_validator.txt             tests.test_helixqa_banks (I3 WEB-META, B1 per-field fill allowlist, B5 WEB-PIN-LOCK,
                                  V3/V4/V11/V18 lint, pipefail, ISO_WORK-before-rm, --bank) with false-positive guards.
  validator_rule_meta_mutation.txt  every validator rule disabled in turn: the suite must FAIL (KILLED).
  static_checks.txt               bash -n, sh -n, shellcheck (all severities), py_compile, gofmt, go vet.
  local_gates.txt                 scripts/gates/run_local_gates.sh.
  guard_diff.txt                  tools/isolation/guard/assert_host_untouched.py: findings new against base 52526ca.
  registry_references.txt         scripts check_registry_references.py after staging.

Dispositions of the round-1 review
  I1  verify_report.py takes the expected counts from the HOST copy of the bank (--bank, mandatory; run_web_bank.sh
      passes "$RUN/banks/bank.yaml"); refuses a screenshot cited by more than one step and a case with zero steps;
      docstring rewritten with a scope line; YAML errors in the host bank are a defect, not a traceback.
  I2  tests/test_run_web_bank.py executes the runner (UNIT-CLASS); V1/V2/V20 KILLED; set -euo pipefail; ISO_WORK is
      checked with bindcheck.iso_error (the rule run_container.sh applies) before the first rm -rf, exit 64.
  I3  helix-web.yaml: executed: false + live_run "OWED: HRD-038 acceptance ..." + previous_live_run (the rev3 run of the
      previous runner). WEB-META accepts false only with an OWED HRD-nnn live_run; true only with live_evidence (a clean
      run: verify_report.txt "0 defect(s)" and "exit=0", container_proof.json, shots/report.json) AND runner_sha256 equal
      to the current runner file. The live run stays UNCONFIRMED (quiet-host window; HRD-038 acceptance, HRD-137).
  m1  V3 (simple variable assignments resolved before the -p/-w comparison), V4 (no browser token outside the
      run_container invocation), V11 (required "$SIO scan "$OUT" --allow || { ...; exit N; }" after the run), V18 (no
      container engine outside the invocation except the read-only "podman ps" check). Still lexical: a computed command
      name, eval or a sourced helper is outside the rule's reach (the container boundary and run_container.sh remain the
      control).
  m2  B1 FILL_BY_SELECTOR (credentials only in their own field); B5 WEB_PINS lock (2, 17) held in the validator.
  m3  VR2/VR4 killed (M19/M20); verify_report.py opens report.json with a context manager.
  m4  RG1 (width and height compared separately) and RG9 (main.go flag parsing tested) killed (M30, M32-M36).
  m5  run_web_bank.sh false positives gone (published streams renamed container_stdout.txt / container_stderr.txt); the
      remaining 5 new findings (7 in round 1) are carrier strings in the validator (see guard_diff.txt). No existing HRD item covers main-tree
      guard carriers or waivers; none was invented.
  m6  pipefail; m7 ISO_WORK validated first (see I2).
  m8  docs/test-isolation.md lines 29 and 206 and inside_web_bank.sh line 6 updated.
  m9  docs/tracking/pending_ownership.json still lists tests/helixqa_web under HRD-021 (pr null): stale at merge; not
      edited here (registry scope); ownership-map upkeep is HRD-133's lane.
  m10 attribution: see the PR body.
  m11 scripts/mutlib.py docstring corrected.
  m12 this directory is sanitized; the frozen round-1 file is not rewritten.
  m13 runner.go counts the bank's steps of every selected case, run or not; a FAIL-early case no longer under-reports.
