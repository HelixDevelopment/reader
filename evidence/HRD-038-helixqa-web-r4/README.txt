HRD-038 / PR #46 - review round 4 (STRUCTURAL round, constitution 11.4.276(E)(1)): evidence

Base head 1c081f9fe3807b7e04d98774dd37f9e180f4eb59 (round 3). Main is unchanged at 52526ca, so no merge was needed.
Fresh fixer instance; the round-3 review was NO-GO. Scope and threat boundary are unchanged (11.4.276(E)(2)): a container
that turns hostile after it starts, and an offline forger of the evidence dir (bounded as before: a consistent offline
forgery is not detectable; the 11.4.268 chain is not built).
Home-directory paths in these files are written as "~". Every file is sealed in SHA256SUMS.

EVIDENCE CLASS (11.4.289)
Everything here is UNIT-CLASS. The runner tests drive the REAL run_web_bank.sh, run_container.sh, bindcheck, safe_io,
sanitize, publish_web and verify_report, with a fake podman first on PATH. No container, browser, server or display was
started. Nothing here proves a live run.
UNCONFIRMED: a LIVE in-container run of this runner revision (owed: HRD-038 acceptance, HRD-137).

1. CLASS MATRIX FIRST (11.4.276(C))
class_matrix.txt was written before any fix. It lists:
  - channels K1-K16: every way container-controlled bytes reach a host file, the terminal, or a host decision;
  - guards G1-G8;
  - for every cell, the attack and the test or mutant that pins it;
  - every report.json field, checked or declared out of scope;
  - the impossible cells, each with its reasoning.
The class is "container-controlled bytes that reach a host file or the operator's terminal". Round 3 named members one at
a time (I-R3-1, I-R3-3, I-R3-4; m-R3-1, m-R3-2, m-R3-4). This round closes the class across the whole table.

2. FILES
red/ (RED runs, labelled honestly)
  red/base_head.txt
    The base head.
  red/runner_full.txt
    The round-4 runner tests (incl. the injection table) against the round-3 runner and verify_report, with the round-4
    tests and fakes copied in. 31 failures:
      - 24 injection channels;
      - the prefixed-text test;
      - json_true;
      - 3 layout modes;
      - url;
      - shotswap.
    Some runner tests pass on the round-3 tree. They are PINNING tests, not RED: bank_deleted (MOUNTED_SHA=missing
    already existed), htmldrop (the allow-list scan already refused it), other_hrdiso and non_hrdiso.
  red/runner_tail80.txt
    The tail of the same run.
  red/runner_layout_shotstxt_vs_r3.txt
    The layout test with the fourth mode (shots/notes.txt), added after runner_full.txt, against the round-3 runner.
    All 4 modes fail.
  red/runner_rm3_rm4_new_test.txt
    The new layer-independence test passes on the unmutated runner and fails on reviewer mutants RM3 and RM4.
    It is a pinning test whose RED is the mutant.
  red/verify_report_full.txt
    The round-4 test_verify_report against the round-3 verify_report: 32 failures + 1 error.
  red/verify_report_late4_vs_r3.txt
    The four verify_report tests written after the fix, run against the round-3 verify_report. They fail there.
  red/validator_g7_red.txt
    The new G7 checker tests against the round-3 checker: 8 failures.
unit_*_1.txt / unit_*_2.txt
  test_helixqa_banks (116 OK), test_verify_report (59 OK), test_run_web_bank (27 OK, UNIT-CLASS). Each was run twice.
  The two runs are identical once the "Ran N tests in X s" timing is removed.
go_test_1.txt / go_test_2.txt
  go test -count=1 -v ./... in tests/helixqa_web: ok, both runs identical apart from timings.
mut_vr_1/2.txt
  mutate_verify_report.py: 62 mutants, 62 KILLED, both runs identical.
mut_runner_1/2.txt
  mutate_runner.py (runner.go / main.go): 36 mutants, 36 KILLED, both runs identical.
mut_rwb_1/2.txt
  mutate_run_web_bank.py: 31 mutants, all KILLED, both runs identical. Reviewer mutants RM1-RM5 and RM8 adopted
  verbatim. Own: PW0-PW7 (publish_web tree policy).
mut_val_1/2.txt
  mutate_validator.py (now tracked, m-R3-6): baseline GREEN, 27 rule mutants + 19 sub-check mutants, all KILLED, both
  runs identical.
static_checks.txt
  bash -n, sh -n, shellcheck (all severities) exit 0, py_compile, gofmt (empty), go vet, mutlib.py sha256 ==
  PR #47's copy.
local_gates.txt
  scripts/gates/run_local_gates.sh: 7/7 passed. Before running it, the constitution submodule was initialised at its
  pinned 7ac2926 from a local clone.
registry_check.txt
  scripts/check_registry_references.py: 40 MISSING, the same set as round 3.
guard_diff.txt
  The isolation guard has 43 findings. The 5 new against base are the same validator carrier strings as round 3; none
  are in the runner or the new files.
class_matrix.txt
  As above.

3. WHAT CHANGED (by guard of the class matrix)
G5 NEW tests/helixqa_web/publish_web.py
  Runs after the safe_io allow-list scan and before the first host publication.
  Refuses:
    - a directory other than shots/;
    - a directory inside shots/;
    - a shots/ entry other than report.json or *.png;
    - an image or video outside shots/;
    - a host-written name the container planted;
    - a report.json that is not UTF-8 or that holds a raw control.
  Rewrites every other container text file through sanitize.py with the prefix "[container] ".
  New validator rule WEB-RUNNER-PUBLISH pins its place in run_web_bank.sh.
G6 tests/helixqa_web/verify_report.py
  - every container value it prints is escaped (I-R3-1);
  - closed key sets for report, case, step and page_state;
  - strict ints (a bool is refused) for the totals, the pins, attempts and the viewport;
  - bank field == /work/banks/bank.yaml;
  - page_state.url on the app origin;
  - dom_text_sha256 is 64 lowercase hex;
  - screenshot bound to safe_name(case id)-stepNN.png of its own step;
  - PNG signature;
  - every shots/ entry accounted for;
  - report.json read as strict UTF-8, with no raw control, no duplicate key and no NaN or Infinity.
G7 tests/test_helixqa_banks.py live_evidence_problems (m-R3-2)
  - no symlink or special file anywhere below the evidence root;
  - strict SHA256SUMS lines: no empty, dot, hidden or absolute component, and no duplicate path;
  - every file must be sealed.
  The round-3 per-file symlink clause and the per-file "seals the report" loop were removed: the two new rules shadow
  them. Their meta-mutants survived the first round-4 run (see 5).
G4 layer independence
  New test test_verify_output_is_sanitized_even_when_verify_report_prints_raw_bytes (see 5).
K16 fake podman
  Now honours `ps --filter name=`. New tests: another hrdiso-* container is refused (exit 75); a non-hrdiso container
  is ignored.

4. DISPOSITION OF EVERY ROUND-3 FINDING
Source: the round-3 review text, ~/.cache/claude-tmp/rev-pr46c/review.txt.
I-R3-1  The N9 class was closed for one instance only.
  One table-driven injection test (tests/test_run_web_bank.py test_container_bytes_never_reach_host_raw) pushes one
  payload through all 25 channels of unit_fakes/inject.py CHANNELS. The payload holds OSC, CSI, C1 CSI, RLO, NUL, CR
  and forged verdict, exit and stamp lines.
  Asserts:
    - the exit code;
    - no raw control on the runner's stderr;
    - no raw control in any published non-PNG file;
    - no forged marker line outside verify_report.txt;
    - every container text file prefixed;
    - the terminal shows exactly the host's own marker lines.
  Plus the layer-independence test for G4 (section 5).
  Mutants: RM2, RM3, RM4 (reviewer), N9, PW1, VE1, VE2 - all KILLED.
I-R3-2  The publish allow-list was unpinned.
  Reviewer mutant RM1 is adopted and KILLED by the existing htmldrop test (a pinning test: the allow-list was right,
  only unguarded). The new tree policy G5 adds the layout rules on top. PW0-PW7 are KILLED.
I-R3-3  The mounted bank copy being DELETED was untested.
  test_bank_deleted_by_the_container_is_refused (fake mode bankrm). RM5 adopted, KILLED. Pinning test: the round-3
  runner already wrote MOUNTED_SHA=missing.
I-R3-4  N8 was pinned only through a fake that ignored --filter.
  The fake podman now honours `ps --filter name=`. Tests:
    - test_other_hrdiso_container_is_refused (exit 75);
    - test_non_hrdiso_container_is_ignored.
  RM8 adopted, KILLED.
m-R3-1  report.json bound to the host bank was not exhaustive.
  Every field is now either checked or declared out of scope, with closed key sets (class_matrix.txt, field table):
    - url;
    - screenshot bound to its own step;
    - stray shots/ entries;
    - strict int types;
    - dom hash format;
    - PNG signature.
m-R3-2  The WEB-META attack surface was incomplete.
  Refused now:
    - B1: a symlink anywhere below the evidence root;
    - B3: an empty, dot, hidden or absolute seal component;
    - B4: a duplicate seal line;
    - every unsealed file.
  Tests: test_W_symlink_below_evidence_root, test_W_seal_line_*, test_W_unsealed_file. Meta-mutants are in
  mutate_validator.py.
m-R3-3  False "all six stamps" claim.
  CORRECTED. The checker compares FIVE of the six stamps in verify_report.txt: runner, verify_report, host_bank_cases,
  report and proof. host_bank_sha256 is informational and only its format is checked. It cannot be compared: flipping
  executed: true rewrites the bank file. Pinned by test_W_host_bank_sha256_is_informational. The runner header, the
  validator docstring and the PR body are corrected.
m-R3-4  The m5-remainder item is not registered.
  NOT CLOSED BY THIS ROUND. The dispatch for this round lists follow-ups that need registry ids; it does not have the
  fixer register them. The item text is in section 7, ready to register. The guard count is still 43 vs 38 base; the
  5 extra are the same carrier strings.
m-R3-5  No convergence assessment.
  See section 6 (round 3 and round 4).
m-R3-6  The meta-mutation script was untracked.
  tests/helixqa_web/mutate_validator.py is tracked. It checks for a GREEN baseline first and needs each pattern exactly
  once.
n-R3-1  mutlib.py was not byte-identical with PR #47.
  scripts/mutlib.py now carries PR #47's bytes (sha256 b27a9a06...).
n-R3-2  The scan-refusal message omitted "control artifact".
  The message now reads "link, special file, control artifact or non-allow-listed file". The tainted tree staying
  under evidence/ is pre-existing isolation-tool behaviour, as the review says; unchanged.
n-R3-3  No action (as the review says).

5. SURVIVORS FOUND IN THIS ROUND, AND WHAT WAS DONE
- RM3 and RM4 survived the first round-4 runner matrix.
  Cause: once G6 escaped everything verify_report prints, no test reached the runner's own sanitize of verify.txt with
  raw bytes. G4 sat behind G6 and was not load-bearing on its own.
  Fix: a test that replaces the copy's verify_report.py with a stand-in printing the raw payload. RM3 and RM4 are now
  KILLED (red/runner_rm3_rm4_new_test.txt).
- Validator checks "required file may be a symlink" and "SHA256SUMS may omit the report" survived.
  Cause: the new G7 rules shadow them.
  Fix: the shadowed code was removed (round-3 code of this unmerged PR, superseded by round-4 rules), and the harness
  list now mutates "required file missing" instead.
- M61 (a non-object page_state accepted) is equivalent and is not in the verify_report matrix. A PASS step with such a
  page_state already fails "page_state missing", and a FAIL step already fails the run. This is documented in the
  harness docstring.
- Failfast note: mutate_run_web_bank.py runs the suite with -f. A killed mutant stops at its first failing test; a
  survivor still runs the full suite, so a survivor is never missed.

6. CONVERGENCE ASSESSMENTS (11.4.276(E)(1), m-R3-5)
Round 3 (from the round-3 review)
  - Same class as earlier rounds (the review's own grouping):
    - I-R3-1: the N9 class;
    - I-R3-4: N8;
    - I-R3-3: I4;
    - m-R3-1: m-R2-1;
    - m-R3-2: m-R2-2;
    - m-R3-4: m-R2-5.
    Each round-2 class was closed one member at a time.
  - New class: I-R3-2, m-R3-3, m-R3-5, m-R3-6, n-R3-1, n-R3-2.
  - No regression and no wrong-layer evidence.
  - Two or more same-class findings, at least one non-minor: this forced the STRUCTURAL round (this one).
Round 4 (this round)
  - Structural actions:
    - fresh fixer instance;
    - class matrix written before any fix;
    - one table-driven test over every channel instead of one test per member;
    - the field table closed with closed key sets;
    - the tree policy replaces layered per-file checks.
  - Mutation discovered two kinds of non-load-bearing code in this round's own result:
    - a defence layer behind another (G4 behind G6), now tested on its own;
    - checks shadowed by stronger rules, now removed.
  - Within the round, an I-R3-1-class gap did show up: reviewer mutants RM3 and RM4 survived the first round-4 matrix
    run (section 5). It was closed inside the round, and the final matrix kills them. After the fixes, no finding from
    rounds 1-3 survives in the round-4 harness results.

7. FOLLOW-UPS THAT NEED REGISTRY IDS (not created by this PR; no id is invented here)
- m5 remainder
  5 isolation-guard findings are carrier strings in the validator's own HOST_LEAK regex and its mutant and comment
  fixtures (tests/test_helixqa_banks.py). This needs a guard waiver or carrier rule for the main tree. No existing HRD
  item covers it.
- m9
  Ownership-map upkeep when a PR lands a mapped path (docs/tracking/pending_ownership.json is hand-maintained; HRD-133
  scope).
- PR #47 mutlib.py docstring
  It still describes the round-2 behaviour. This PR carries PR #47's bytes unchanged, so the fix belongs in PR #47.

8. STILL UNCONFIRMED
- A LIVE in-container run of this runner revision (HRD-038 acceptance, HRD-137).
- Whether clients/web must hold node_modules and dist before a run.
- Whether start_server.sh MODE=hq lets the client's API calls through the socket bridge.
- Independent source-correctness GO and self-review: PENDING.
