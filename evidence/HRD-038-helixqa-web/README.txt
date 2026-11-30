# HRD-038 helixqa_web re-delivery: evidence

Recorded on 2026-11-30, in a fresh clone of `github/main` (base `52526ca772160969b2f736cc6f25d2e1a023c28a`).
No container and no GUI was started. Every run below is offline: validator, unit tests, mutants and static checks.

## What this PR does

It re-delivers the web-client HelixQA runner that PR #10 removed, adapted to the current isolation contract of `tools/isolation/run_container.sh`.

## Files and their classification (against the primary-tree untracked candidates)

| File | Classification |
|---|---|
| `tests/helixqa_web/{inside_web_bank.sh,main.go,runner.go,verify_report.py,mutate_verify_report.py}` | Copied unchanged |
| `tests/test_verify_report.py` | Copied unchanged |
| `scripts/mutlib.py` | Copied unchanged |
| `tests/helixqa_web/run_web_bank.sh` | STALE, then rewritten (see below) |
| `tests/helixqa_web/go.mod` | `go 1.26`, changed to `go 1.27.3` (operator pin, HRD-125 / PR #44) |
| `tests/helixqa_web/runner_test.go` | Default bank path changed to `qa/helixqa/web_banks/` |
| `tests/helixqa_web/mutate_runner.py` | go.work changed to `go 1.27.3`; bank path changed to `web_banks/` |
| `qa/helixqa/web_banks/helix-web.yaml` | Moved from `qa/helixqa/banks/` (it was held back from PR #42). Only the header comments changed; every non-comment line is identical. |
| `tests/test_helixqa_banks.py` | NEW `WEB-*` rules and 37 new paired mutants |

Why `run_web_bank.sh` was stale:

- `-p` (the proof file) pointed inside the rw `-w $OUT` bind.
- There was no host-only `-o` raw-capture directory.
- It referenced the old `banks/` path.

`run_container.sh` refuses the `-p` case (exit 64).

Why the bank moved:

- `qa/isolation/run_helixqa_container.sh` passes the whole `banks/` directory to `helixqa http`.
- `helixqa http` SKIPs every playwright-only case and exits 0 (HRD-082).

Not included:

- `vision_manifest.json`: only HRD-039's vision_verify reads it.
- `go.work` and `go.work.sum`: gitignored.
- `evidence/campaign-2026-11-23/helixqa/*`: HRD-021 scope.

## Evidence files

| File | Content |
|---|---|
| `red1_runner_absent.txt` | Validator RED: the bank names a runner that does not exist (WEB-RUNNER). exit=1 |
| `red2_stale_runner.txt` | Validator RED on the stale runner: WEB-RUNNER-RAW, WEB-RUNNER-PROOF, WEB-RUNNER-REF, WEB-RUNNER-BANK. exit=1 |
| `green_validator.txt` | Validator GREEN on this branch: 0 problems. exit=0 |
| `green_validator_all_mutants.txt` | `tests.test_helixqa_banks`: 66 tests OK, including all old and new mutants |
| `validator_rule_meta_mutation.txt` + `meta_mutate_validator.py.txt` (the script, stored as .txt for the publish allow-list; run it as python3) | Each of the 20 new rule emissions disabled in a temp copy: 20/20 KILLED |
| `go_test_runner.txt` | `go test` for the runner under go1.27.3: 19 PASS, 0 FAIL |
| `mutation_runner.txt` | runner.go mutation matrix: 29/29 KILLED |
| `unit_verify_report.txt` | `tests.test_verify_report`: 16 OK |
| `mutation_verify_report.txt` | verify_report.py mutation matrix: 18/18 KILLED |
| `static_checks.txt` | `bash -n`, `sh -n`, shellcheck, py_compile, `gofmt -l`, `go vet` |
| `go_toolchain_pin_pr44.txt` | PR #44's pin check, read-only on a copy: our go.mod is ok, and the control FAILs |
| `registry_references.txt` / `registry_references_after_stage.txt` | Registry reference check: missing goes from 42 to 40. The two `tests/helixqa_web` doc links resolve. Control needle found |

## UNCONFIRMED

These were not run, because no container run was allowed:

- A LIVE in-container run of the adapted `run_web_bank.sh`. Until that run exists, the bank's `executed: true` claim and HLX-WEB-001/002 PASS stay UNCONFIRMED for this revision.
