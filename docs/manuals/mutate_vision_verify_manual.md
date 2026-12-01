# `scripts/mutate_vision_verify.py` manual (HRD-039)

The mutation matrix for [`vision_verify.py`](vision_verify_manual.md). It applies each mutant, one at a time, to a
throw-away copy of the files and runs the tests against that copy. A mutant is **KILLED** when the tests fail and
**SURVIVED** when they still pass. The working tree is never written. The harness is [`mutlib.py`](mutlib_manual.md).

Task-oriented walk-through: [mutation matrix guide](../guides/mutate_vision_verify_guide.md).

## Synopsis

```
HRD_LLMCTL_JUDGE=/path/to/llmctl/lib/validate_judge.py python3 scripts/mutate_vision_verify.py
```

| Variable | Meaning |
|---|---|
| `HRD_LLMCTL_JUDGE` | Optional. llmctl's `lib/validate_judge.py`. When set, the inventory test also checks the llmctl reply contract inside every mutant. When unset, that one test is skipped, never faked. |

## What it runs

For every mutant: `python3 -m unittest test_vision_verify test_vision_verify_inventory` in the copy's `tests/` directory,
with a 300-second limit (a hang counts as killed).

Files copied into the sandbox: `scripts/vision_verify.py`, `scripts/mutlib.py`, `tests/test_vision_verify.py`,
`tests/test_vision_verify_inventory.py`, `tests/vision/helixqa_web_manifest.json`.

## Output and exit code

```
baseline on the copy: GREEN
M1 gate skipped (unvalidated model used): KILLED
...
mutation: 137 mutants, 0 survived/invalid; working tree untouched
```

Exit 0 only when the baseline is GREEN and every mutant is KILLED. Exit 1 when the baseline is RED, a mutant survives,
or a pattern is not found exactly once (`PATTERN-NOT-UNIQUE`; the matrix is stale).

## Mutant families

| Prefix | Origin |
|---|---|
| `M*` | Author mutants (judging and manifest rules). |
| `R*` | Round-1 reviewer mutants. |
| `U*`, `S*`, `H*`, `D*`, `N*`, `E*`, `T1`-`T2` | Round 2 (reviewer ids kept). |
| `P*`, `T3+`, `O*`, `I*` | Round 3: exit precedence, truncation and reasoning, output safety, input trust. |
| `V3`-`V13` | Round-3 reviewer mutants, adopted (re-spelled where the code moved). |
| `W*` | Round 4: llmctl reply contract, ledger v2, no-clobber publish, signals. |
| `M26`-`M28` | Mutants of the checked-in manifest `tests/vision/helixqa_web_manifest.json`. |

Each mutant is a `(file, label, old, new)` tuple. `old` must occur exactly once in the file.

## Runtime

About 45 seconds per mutant on the development host (2026-11-30), so roughly 100 minutes for the full matrix. Two runs
can go in parallel; each uses its own temporary copy.

Evidence class: UNIT-CLASS (§11.4.289(C)). A killed mutant proves the tests notice that change; it does not prove the
tool right against a live model.
