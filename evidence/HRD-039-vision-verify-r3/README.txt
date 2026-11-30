HRD-039 round 3 - fixes for the PR #47 round-2 review (NO-GO at 1a7faf8b: I-1, I-2, I-3, minors m-a .. m-i).
Round-1 and round-2 evidence stay frozen in evidence/HRD-039-vision-verify/ and evidence/HRD-039-vision-verify-r2/.

Evidence class: ALL files here are UNIT-CLASS (constitution 11.4.289(C) / 11.4.226). The tests drive the real
scripts/vision_verify.py through its real CLI (python3 -I -B, subprocess), but the model endpoint is a loopback fixture
HTTP server and llmctl is a shell stub that answers for one profile. Nothing here proves that a Vision model reads real
screenshots correctly. No live run was made: live behaviour with this code and the checked-in manifest is UNCONFIRMED.
Verdicts still carry null provenance fields listed in "provenance_gaps" (follow-up m1).

Class matrix closed in round 3 (exit precedence x output file x input trust). Every row is a test through the real CLI
and at least one paired mutant that the test kills:
  exit precedence   defect determined, then UNDETERMINED (http 500, null content, cut-off pass, reasoning only, image
                    changed, write failure) -> exit 1, defect rows printed, "INCOMPLETE" on stderr, nothing written
                    (test_I1_*; mutants P1-P4). 3/4 refusals and pre-flight 2 never touch --out (test_md_*; O-group).
  truncation        finish_reason and reasoning recorded with max_tokens and prompt; length + PASS/REJECTED and
                    reasoning-only -> UNDETERMINED; a cut-off answer that is already wrong is judged; a control vacuous
                    only because its golden was cut is not judged vacuous (test_I2_*; S1-S4, S2b, T1-T13).
  output files      run-owned ledger .vision_verify_owned.json; only regular, non-symlink, ledger-listed files reached
                    through real directories are removed; inputs never removed; output/input name collisions -> 4;
                    a directory, symlink or unowned file at an output name -> 2 and kept; a tampered ledger -> 2 and
                    nothing deleted; default --out == --shots survives reruns (test_I3_*, test_H3_H4_*, test_mg_*;
                    D1-D4, H1-H4, O1-O9).
  input trust       image bytes hashed once per call and bound to the verdict; SUMS re-hash; image changed between
                    calls -> 2; realpath containment in --shots; normpath / control-char / backslash / non-UTF-8 names -> 4;
                    closed case-key set and typed fields -> 4; exact --help only, no abbreviations; empty arguments
                    -> 2; unwritable stdout keeps the exit code (test_ma_* .. test_mi_*; N1-N4, E1-E3, I1-I13).

Files:
  red_new_tests_old_script.txt  the round-3 suite (67 tests at that time) against the round-2 script 1a7faf8:
                             exit 1, failures=53, errors=3. Two tests were added after this RED run; the file lists only
                             failing tests, so which two is not recorded here (UNCONFIRMED); both are GREEN below.
  red_round3b.txt            second RED, after the first full mutation run: H3, H4 and P4 SURVIVED (the write-failure
                             test's limit also stopped the ledger, so nothing had been written yet; no test reached the
                             unexpected-error-after-a-defect path). The tests were fixed and a new test found a real
                             defect: an image name with a non-UTF-8 byte ran the model and then failed as UNDETERMINED
                             'unexpected UnicodeEncodeError'; it is now BAD MANIFEST before any call (mutant I13).
                             This file is that test run against the script before the fix (1 failure).
                             The first full run's file was overwritten by the rerun; its result lines were
                             "mutation: 107 mutants, 3 survived/invalid" with H3, H4 and P4 SURVIVED, the other 104 KILLED.
  green_unit_x3.txt          the 71-test round-3 suite against the round-3 script, three iterations, ResourceWarning
                             raised as error, each with the script and test sha256.
  mutation_matrix.txt        python3 scripts/mutate_vision_verify.py: 108 mutants (105 on the script, 3 on the
                             checked-in manifest), run with python3 -u after the fixes above; see its last lines.
  mutation_control_needle.txt an equivalent (comment-only) mutant through the same harness, reported SURVIVED (exit 1).
  reviewer_probes_r3.txt     the reviewer's round-2 probe2.py and probe3.py against the round-3 script; three read lines
                             patched to tolerate absent verdict files / --out (the header states the change).
                             "finish_reason recorded=False" on T1 means no verdict file exists (the run is UNDETERMINED
                             and writes nothing); "A image-missing ... SUMS present" is the documented rule that a
                             pre-flight 2, a 3 or a 4 leaves the previous run's set untouched.
  static_checks.txt          py_compile; scripts/mutlib.py sha256 b27a9a06... and byte-identical to round 2; registry
                             (workable_items.db, Issues/Fixed, tracking) and tests/helixqa_web untouched.
  local_gates.txt            scripts/gates/run_local_gates.sh on the round-3 tree before commit: 7/7 PASS.
