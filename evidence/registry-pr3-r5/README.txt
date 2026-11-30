# HRD-138 / PR 45 review round 5 (structural, last round per section 11.4.276)

Verdict being answered: evidence/reviews/HRD-138-3e94e1b4.txt (NO-GO at 3e94e1b; I4, m1-m3).
Engine scripts/workable_items.py unchanged (sha256 d8bd7f6ebe215f75d74cb21b2ab7212d349a7577cbcb99ed56268a213924ab77).

| File | What |
|---|---|
| gate-key-space.txt | Definition of the offender-key space, cell counts per space, why the full space is pairwise, corrected COMMIT_GATE_IMPOSSIBLE, K3 cell labels |
| gate-mutants-run1.jsonl, run2.jsonl | 38 jobs (2 controls, 36 mutants) against the full unit file; byte-identical (sha256 44aead42...) |
| gate-mutants-run1.txt, run2.txt | Human tables; identical except the `time` lines |
| gate_mutants_r5.py.txt | Harness that produced the runs (`python3 gate_mutants_r5.py <repo> <out.jsonl>`) |
| r3-N08-equivalence.txt | Proof that r3-N08 is an equivalent mutant (0 disagreeing cells in both runs) |
| reviewer-probe_r4.py.txt, reviewer-mutants_r4.py.txt | Reviewer round-4 artifacts adopted |
| reviewer-probes-head-run1/2.jsonl | The 62 reviewer probes against the head engine, twice; identical to the reviewer's head_probe.jsonl (sha256 778a29a0...) |
| unit-no-reportlab.txt, unit-with-reportlab.txt | tests.test_workable_items: 107 tests OK (1 skip without reportlab) |
| pr-deliver.txt | tests.test_pr_deliver: 55 tests OK |
| verify-workable-items.txt | scripts/verify_workable_items.py with reportlab: 256/256 PASS (22 new standing mutants rejected) |
| verify-workable-items-without-reportlab.txt | Same without reportlab: 255 PASS, 1 FAIL = mutation-pdf-values-unescaped, whose test skips without reportlab (environment, not a defect) |
| local-gates.txt | scripts/gates/run_local_gates.sh: 7/7 passed |
| ENVIRONMENT.txt | Host, python, head before commit, author model |
