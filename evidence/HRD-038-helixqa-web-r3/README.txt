HRD-038 helixqa web runner - PR #46 review round 3 (round-2 verdict NO-GO at head af330670)

The round-1 and round-2 evidence directories (evidence/HRD-038-helixqa-web/, evidence/HRD-038-helixqa-web-r2/) are
sealed and frozen; they are not modified. Every file here has the home directory replaced by "~" before it was written.

Every file was produced in the delivery clone on the uncommitted round-3 tree (the commit that lands them is the commit
that cites this directory). No container, browser, server or display was started: the runner tests use a FAKE podman
first on PATH (UNIT-CLASS, 11.4.289(C)(1)). Nothing here is evidence of a live run; the live run stays OWED (HRD-038
acceptance, HRD-137) and UNCONFIRMED.

Files
  unit_verify_report.txt            tests.test_verify_report (41): structure vs the host bank selection, totals, pins,
                                    screenshots, case verdict, CLI (host_bank_cases_sha256 printed).
  mutation_verify_report.txt        verify_report.py mutation matrix (M1-M44, M24 removed as equivalent); all KILLED.
  unit_run_web_bank.txt             tests.test_run_web_bank (16): the REAL run_web_bank.sh + run_container.sh + bindcheck
                                    + safe_io + sanitize + verify_report with the fake podman. UNIT-CLASS: control flow.
  mutation_run_web_bank.txt         reviewer mutants V1, V2, V20 (round 1) and N1, N6, N7, N8, N9 (round 2) adopted
                                    verbatim + own R1-R9; all must be KILLED (R6 survived the first run of the
                                    matrix; the banktouch fake mode and its test were added and it is KILLED).
  go_test_runner.txt / mutation_runner.txt   runner.go + main.go (unchanged this round, re-run).
  green_validator.txt               tests.test_helixqa_banks (107): WEB-RUNNER-BANK-RO, WEB-RUNNER-VERIFY --bank "$HB",
                                    WEB-META evidence checks and the attack cases A2-A10.
  validator_rule_meta_mutation.txt  every validator rule disabled in turn (26) + 15 targeted WEB-META / bank-mount
                                    sub-check mutants: the suite must FAIL (KILLED). The first run left 3 survivors
                                    (required-file symlink check, SHA256SUMS comparison, SHA256SUMS must seal the
                                    report): each was shadowed by another check in every test; three tests that
                                    isolate them were added (verify text changed after sealing, seal omits the report,
                                    seal is a symlink).
  red_r3_runner_verify.txt          RED for this round: run_web_bank.sh + verify_report.py of af330670 against the
                                    round-3 suite (see "RED" below).
  red_r3_meta_attacks_af33067.txt   RED: the reviewer's WEB-META attacks (rev_meta_attacks.py) against the af330670
                                    validator: A2, A2b, A6, A7, A8, A9, A10 PASS validate() there.
  green_r3_meta_attacks.txt         GREEN: the same attacks against the round-3 tree: all BLOCKED except A0 and A5
                                    (executed false with an open OWED item: the legitimate state).
  red_r2_true_pair.txt              the true paired RED owed for round 2 (m-R2-3): run_web_bank.sh + verify_report.py of
                                    7d0efb56 (round 1) against the round-2 suite (af330670).
  static_checks.txt                 bash -n, sh -n, shellcheck (all severities), py_compile, gofmt, go vet.
  local_gates.txt                   scripts/gates/run_local_gates.sh.
  registry_references.txt           scripts/check_registry_references.py.
  guard_diff.txt                    tools/isolation/guard/assert_host_untouched.py: findings new against base 52526ca.

Results (this tree)
  unit: verify_report 41 OK, run_web_bank 16 OK, validator 107 OK, go test ok. mutation: verify_report 43/43,
  run_web_bank 17/17, runner.go/main.go 36/36, validator 26 rules + 15 sub-checks 41/41, all KILLED. static checks clean
  (shellcheck all severities exit 0). local gates 7/7. registry check: exit 1 with the same 40 missing paths as the
  round-2 baseline (no path of this PR among them). guard: 43 findings, the 5 new against base are carrier strings.

RED, labelled honestly (m-R2-3)
  Round 2 (frozen file evidence/HRD-038-helixqa-web-r2/red_run_web_bank_on_round1.txt): 5 of its 6 failures were exit-2
  usage errors (the round-1 verify_report has no --bank option), not defects; only the ISO_WORK case was a real defect
  failure. red_r2_true_pair.txt here is the reviewer-style paired RED: round-1 runner + verify_report against the round-2
  suite: behavioural FAILs are bad ISO_WORK deleting below it, one screenshot for all steps exit 0, truncated report exit
  0, zero-step case exit 0; the verify_report ERRORs there are missing functions (interface), not defects.
  Round 3 (red_r3_runner_verify.txt): 23 non-passing tests, of which 6 are behavioural FAILs of the real runner + fake
  container where af330670 exits 0 "0 defect(s)": the container rewrites its bank copy and writes a 1/1 report
  (bankescape), the container appends to its bank copy after a full report (banktouch), and the ids_swapped,
  foreign_ids, redistrib_16_1 and order_rev reports. The other 17 are ERRORs from the new API (structure_errors,
  bank_selection, bank_cases_sha256, verify(sel=...), the new stamp lines): interface, not counted as defect evidence.
  The read-only mount alone stops the rwbank fake on af330670 too; N6 (-r -> -w) is the mutant that shows it matters, and
  it is KILLED in mutation_run_web_bank.txt.

Class "report.json bound to the host bank" (11.4.276(C)), every cell and the test that pins it
  report field              bank field                       check / test
  cases[].id, order         selected test_cases[].id, order  structure_errors: test_ids_swapped, test_foreign_ids,
                                                             test_case_order_reversed; runner: test_structure_differing_...
  cases[].name              test_cases[].name                test_case_name_differs
  len(cases[].steps)        len(test_cases[].steps)          test_steps_redistributed, test_second_case_with_zero_steps
  steps[].name, .action     steps[].name, .action            test_step_name_differs, test_step_action_differs,
                                                             test_steps_swapped_within_a_case
  excluded_by_platform      cases whose platforms omit web   test_excluded_by_platform_must_equal_bank
  expected_cases/_steps     metadata pins, re-counted on     test_report_pins_differ_from_host,
                            the host copy                    test_truncated_report_claiming_1_of_1
  pass/fail/skip            sum of step verdicts             test_totals_must_add_up, test_fail_or_skip_step
  cases[].verdict           its steps' verdicts              test_case_verdict_must_follow_its_steps
  steps[] entries           (objects)                        test_non_object_step
  the bank file itself      host-only copy $HB, never        runner: test_bank_mount_is_read_only_and_verify_uses_the_
                            mounted; mounted copy :ro and     host_copy, test_bank_changed_by_the_container_is_refused,
                                                             test_bank_touched_by_the_container_fails_even_when_verify_
                                                             passes;
                            sha256-compared after the run     validator: WEB-RUNNER-BANK-RO, WEB-RUNNER-VERIFY
  Fields with no bank counterpart, checked on their own: screenshot (safe name, one file per step, sha256, no symlink,
  no unreferenced PNG), attempts, page_state (viewport, dom_text_sha256). Not compared, stated as scope: the report's
  "bank" path string (it is the container path) and step "message" (free text); the bank's category, priority and step
  "expected" text (the oracle lives in the runner, not in the report).

Dispositions of the round-2 review
  I4      the bank is copied to a host-only file $HW/bank.yaml ($HB) that is never mounted; verify_report always reads
          $HB; the mounted copy stays -r (:ro) and its sha256 is compared with $HB after the run (a change refuses the
          run even when verify passes). verify.txt carries stamps runner_sha256, verify_report_sha256, host_bank_sha256,
          host_bank_cases_sha256, report_sha256, proof_sha256. N6 adopted and KILLED; new validator rule
          WEB-RUNNER-BANK-RO (the /work/banks bind must be exactly -r; no bind may expose $HB).
  m-R2-1  verify_report compares the ORDERED (case id, name, step count, step name/action) and excluded_by_platform with
          the host bank selection; the class table above lists every cell.
  m-R2-2  WEB-META executed: true now needs: an existing evidence/ directory (no "..", no symlink on any component), a
          SHA256SUMS that seals verify_report.txt, container_proof.json and shots/report.json and matches every listed
          file, a verify text whose last two lines are exactly "verify_report: 0 defect(s)" / "exit=0" with no FAIL
          line, all six stamps equal to the CURRENT runner, verify_report.py, bank and the sealed report/proof, a proof
          of an hrdiso-* container with network none, not privileged, bank bind ro, and the report re-verified against
          the current bank by the current verify_report.py. executed: false needs an OWED HRD-nnn that exists in
          docs/workable_items.db and is not closed; true together with OWED is refused. Honest boundary (pinned by
          test_W_forged_clean_text_over_a_good_report_is_accepted_offline): a forger who writes a consistent set
          offline is not caught; offline consistency is not provenance (11.4.268 tamper-evident chain not built).
  m-R2-3  RED relabelled and the paired RED added (above).
  m-R2-4  N1 (failing sanitize stops the run, real check), N7 (bank copied after the run), N8 (one hrdiso-* at a time),
          N9 (container stdout published unsanitized) adopted, each with a killing test.
  m-R2-5  docs/tracking/pending_ownership.json is hand-maintained (read only by scripts/check_registry_references.py; no
          generator exists); its note says "Remove an entry when its path lands", so the tests/helixqa_web entry is
          removed in this PR, which lands that path. To be filed (not invented as registry rows here): a task for the
          main-tree guard carrier strings / waivers in tests/test_helixqa_banks.py (m5 remainder), and a task for
          ownership-map upkeep when a PR lands a mapped path (m9).
  n1      helix-web.yaml description no longer claims an in-container execution.
  n2      verify_report.py SAFE regex is [A-Za-z0-9._-]+-step[0-9][0-9]\.png with fullmatch.
