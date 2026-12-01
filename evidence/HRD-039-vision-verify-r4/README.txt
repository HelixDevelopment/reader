HRD-039 / PR #47 - round 4 evidence (structural round, §11.4.276(E)(1))

IDENTIFICATION. Every file here is identified by its sha256 in SHA256SUMS (sealed with tools/isolation/seal_evidence.sh).
The runs were made BEFORE the commit that adds them, on the working tree of that commit: each run file starts with a
header naming the sha256 of every input it ran on (scripts/vision_verify.py, tests/test_vision_verify.py,
tests/test_vision_verify_inventory.py, scripts/mutate_vision_verify.py, scripts/mutlib.py, llmctl validate_judge.py).
Check them against the committed files with sha256sum; a header names no commit because none existed yet.
The first-pass and survivors files ran on EARLIER versions of tests/test_vision_verify.py (and, for the first pass,
the first spelling of mutant W8), so their header sha256 values differ from the committed files on purpose: they record
what was found before the last tests were added. Every other run file names the committed bytes.
Where the commit id appears ("head=" in local_gates.txt) it is the PARENT commit dcc126d8, with this change set
uncommitted in the working tree.

EVIDENCE CLASS. UNIT-CLASS only (§11.4.289(C)): a loopback fixture HTTP endpoint and a shell-stub llmctl. No live Vision
run was made. Live behaviour is UNCONFIRMED.

Fixer: a fresh instance (did not author rounds 1-3). Model Opus 5.5 (claude-opus-5-5); reasoning effort not readable
from inside the session, none claimed (§11.4.231(F.2)).

FILES
  convergence_assessment.txt   why rounds 1-3 did not converge, class inventories, finding-by-finding mapping, residual
                               risk, follow-ups that need registry ids (not filed by this round).
  llmctl_contract.txt          llmctl validate_judge.py reply contract re-derived from source with file:line citations;
                               our line for each rule; every deviation and gap.
  red_round4_tests_on_round3_script.txt
                               RED: the round-4 test file run against the round-3 script (dcc126d8):
                               94 tests, failures=27, errors=9. Run before the fix.
  green_run1.txt, green_run2.txt
                               GREEN: 114 tests (109 + 5 inventory) with -W error::ResourceWarning and HRD_LLMCTL_JUDGE
                               set, twice; per-test lines identical between the two runs (only the "Ran ... in Ns" line
                               differs).
  inventory_printout.txt       the mechanical inventory (HRD_INVENTORY_PRINT=1): 47 undetermined sites, 46 mapped to a
                               test that asserts the literal, 1 UNTESTED with its reason.
  mutation_first_pass_run1.txt, mutation_first_pass_run2.txt
                               FIRST full matrix run (twice, identical): 137 mutants, 133 killed, 4 SURVIVED (O2, V9,
                               W8, W14). Kept as found. W8 was an equivalent mutant ("complete" already implies "no
                               incomplete reason"), so it was re-spelled to the edge it meant to test; O2, V9, W14 and
                               the re-spelled W8 each got a test (tests O2_/V9_/W14_ and
                               R33_a_cut_off_FIRST_answer_...).
  survivors_recheck.txt, survivors_recheck2.txt
                               the four mutants alone through the same harness: after 3 tests, W8 still survived;
                               after the 4th test, all 4 KILLED.
  mutation_run1.txt, mutation_run2.txt
                               the full matrix on the final tree, run twice in parallel on separate sandboxes:
                               baseline GREEN, 137 mutants, 137 KILLED, 0 survived, exit 0 in
                               both runs; per-mutant lines identical between the runs.
  mutation_control_needle.txt  the same harness and test command with one equivalent mutant (must SURVIVE) and one real
                               mutant (must be KILLED): equivalent SURVIVED, real KILLED (harness rc 1 as expected).
  local_gates.txt              scripts/gates/run_local_gates.sh: 7/7 passed.

HOW TO CHECK
  cd evidence/HRD-039-vision-verify-r4 && sha256sum -c SHA256SUMS
  sha256sum scripts/vision_verify.py tests/test_vision_verify.py tests/test_vision_verify_inventory.py \
            scripts/mutate_vision_verify.py scripts/mutlib.py      # compare with the run headers
  cd tests && HRD_LLMCTL_JUDGE=<llmctl>/lib/validate_judge.py python3 -W error::ResourceWarning \
            -m unittest test_vision_verify test_vision_verify_inventory
