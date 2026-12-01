HRD-039 round 2 - fixes for the PR #47 round-1 review (NO-GO at 100cb575: I1, I2, minors m2-m8, m10).
Round-1 evidence stays frozen in evidence/HRD-039-vision-verify/ and is not changed.

Evidence class: ALL files here are UNIT-CLASS (constitution 11.4.289 / 11.4.226). The tests drive the real
scripts/vision_verify.py through its real CLI, but the model endpoint is a loopback fixture HTTP server and llmctl is a
shell stub that answers only for one profile. Nothing here proves that a Vision model reads real screenshots correctly.
No live run was made: live behaviour with this code and the checked-in manifest is UNCONFIRMED. The tool's docstring says
it must not be used for HRD-039's live run until this rework holds an independent GO, and its verdicts carry null
provenance fields (listed in "provenance_gaps": validation-record id and age, mmproj sha256, engine version, launch
fingerprint, answering-server identity) that a live run cited for closure must fill.

Files:
  red_new_tests_old_script.txt  the first 34 round-2 tests run against the round-1 script (exit 1: 26 failures, 2 errors);
                             the 2 tests added later (unexpected exception, usage error) were not in this RED run.
                             Many failures share one cause: the fixture endpoint now refuses requests without top_k 1 (m2),
                             so the RED is broad, not one failure per class.
  green_unit_x3.txt          round-2 suite against the round-2 script, three iterations, ResourceWarning raised as error.
  mutation_matrix.txt        python3 scripts/mutate_vision_verify.py: 50 mutants (author M1-M10, M13-M28; reviewer R1-R8;
                             round-2 U1-U16), all KILLED. A first round-2 run had U3, U13 and U14 SURVIVE (the catch-all
                             handler still gave exit 2); the tests now assert the specific UNDETERMINED reason, then all died.
  mutation_control_needle.txt an equivalent (comment-only) mutant through the same harness, reported SURVIVED (exit 1).
  reviewer_probe_failclosed.txt the reviewer's probe_failclosed.py (script path made an env var) against the round-2 script:
                             defect=1, could-not-decide classes=2, missing image key=4 (BAD MANIFEST), no stale SUMS.
  static_checks.txt          py_compile and check_manifest() over the checked-in manifest; scripts/mutlib.py sha256.
  local_gates.txt            scripts/gates/run_local_gates.sh on the round-2 tree, before this directory was sealed.
