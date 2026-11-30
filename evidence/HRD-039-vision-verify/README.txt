HRD-039 - Vision verifier tooling (scripts/vision_verify.py), its tests, paired mutation matrix and checked-in web manifest.

Evidence class: ALL files here are UNIT-CLASS (constitution 11.4.289 / 11.4.226). The tests drive the real
scripts/vision_verify.py through its real CLI, but the model endpoint is a loopback fixture HTTP server and llmctl is a
shell stub (tests/test_vision_verify.py). Nothing here proves that a Vision model reads the real screenshots correctly.
No live run was made for this PR: a live run (llmctl require-validated vision + real endpoint + the checked-in manifest
over the HelixQA web screenshots) is UNCONFIRMED for this exact code and manifest.

Older evidence on main (evidence/campaign-2026-11-23/gap-fix/hrd039/green_vision_verify.txt) records a live run with an
EARLIER manifest (3 goldens incl. HLX-WEB-002-step05.png, 1 control); it does not cover the manifest in this PR.

Files:
  red_script_absent.txt      RED baseline: the test suite run on github/main before scripts/vision_verify.py existed (exit 1).
  green_unit_x3.txt          the same suite after the implementation, three iterations (17 tests, OK each, exit 0).
  mutation_matrix.txt        scripts/mutate_vision_verify.py: 26 paired mutants (23 on the verifier, 3 on the checked-in
                             manifest), every one KILLED; mutants run on a mkdtemp copy only.
  mutation_control_needle.txt an equivalent (comment-only) mutant through the same harness is reported SURVIVED (exit 1),
                             so the harness can see a surviving mutant.
  static_checks.txt          py_compile of the four Python files; check_manifest() over the checked-in manifest = no errors;
                             sha256 of scripts/mutlib.py (byte-identical to the copy in PR #46).
  local_gates.txt            scripts/gates/run_local_gates.sh 7/7 on the task tree before this directory was sealed.
