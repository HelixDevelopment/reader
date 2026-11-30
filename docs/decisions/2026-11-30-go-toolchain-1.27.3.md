# Decision record: Go toolchain pin stays at 1.27.3 (2026-11-30)

| Field | Value |
|---|---|
| Date | 2026-11-30 |
| Decided by | operator (relayed to the author agent in session, not verbatim; no decision id was issued, UNCONFIRMED) |
| Decision | KEEP Go 1.27.3 as the single declared toolchain version |
| Tracked by | HRD-125 (one declared version plus a consistency check) |
| Status | decided; implementation (config file, check script, mutants) is HRD-125 and is not part of this record |

## Context

The version literal is stated in several places with no single declared source: `core/go.mod` and `server/go.mod` (`go 1.27.3`),
`server/Dockerfile` (`FROM golang:1.27.3-alpine`), `README.md`, `docs/user_guide.md`, `docs/developer_guide.md` and `docs/formats.md`.
`EVIDENCE.md` line 12 records a host with go1.26.8, while `evidence/campaign-2026-11-20/formats/verify.log` was produced with go1.27.3
(`EVIDENCE.md` line 259).

## Decision and reasons

Keep 1.27.3, do not pin down to 1.26.8:

- the host module cache already runs 1.27.3;
- pinning 1.26.8 would break two HRD-070 tests in `core/pkg/lcpfuzz` that assert the Go 1.27.x JSON error wording.

## Consequences

- HRD-125 adds one config file declaring `1.27.3` and a consistency check with a paired mutant per file kind.
- The older go1.26.8 host statement in `EVIDENCE.md` describes the 2026-11-20 campaign host, not the project pin.
- Whether the check is wired into `scripts/gates/run_local_gates.sh` is UNKNOWN and decided in HRD-125.
- Superseded 2026-11-30 by HRD-125 (PR #44): the check is wired into `scripts/gates/run_local_gates.sh` as
  gate 8 (`go_toolchain_pin_check`) and its self-test as gate 9 (`go_toolchain_pin_selftest`).
