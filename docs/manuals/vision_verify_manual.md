# `scripts/vision_verify.py` manual (HRD-039)

`vision_verify.py` sends captured screenshots to a **validated** Vision model and checks each transcription against a
manifest of expected strings that was written before the run (§11.4.277, §11.4.107). It is a judge with a closed set of
exit codes. It does not take screenshots; it only reads them.

**Status.** Every result in this repository comes from a loopback fixture server and an `llmctl` stub (UNIT-CLASS,
§11.4.289(C)). No live Vision run has been made with this version: live behaviour is UNCONFIRMED. The tool must not be
used for HRD-039's live run until this rework holds an independent GO. Verdict files leave the provenance fields of
§11.4.278(H) null and list them under `provenance_gaps`.

Task-oriented walk-through: [vision_verify guide](../guides/vision_verify_guide.md).

## Synopsis

```
python3 scripts/vision_verify.py --manifest M.json --shots DIR [--profile vision] [--endpoint URL] [--out DIR]
python3 scripts/vision_verify.py --help
```

| Option | Meaning |
|---|---|
| `--manifest` | JSON object with a `cases` list (see Manifest). Required. |
| `--shots` | Directory that holds the screenshots. Every `image` path is relative to it and must stay inside it. Required. |
| `--profile` | `llmctl` profile (default `vision`). Gated by `llmctl require-validated <profile>`. |
| `--endpoint` | Optional. Must equal `llmctl endpoint <profile>`; any other value is refused (exit 3). |
| `--out` | Where verdicts are written (default: `--shots`). |

Environment: `LLMCTL_BIN` (alternative `llmctl` binary; tests only), `LLMCTL_VALIDATE_TIMEOUT` (seconds per model call,
default 180).

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Every golden PASSed and every bad-control was REJECTED. |
| 1 | A defect was determined: `FAIL`, `ACCEPTED-WRONG-SCREEN`, `FAIL-MODEL-MISMATCH`, `VACUOUS-CONTROL`, `FAIL-NONDETERMINISTIC`, `EMPTY-ANSWER-CONTROL`, `FAIL-REJECTED`. Also when the run stopped undetermined *after* a defect was found (`INCOMPLETE`; nothing is written). |
| 2 | UNDETERMINED: the tool could not decide (see the list in `--help`). Nothing of this run is left in `--out`. |
| 3 | REFUSED: not validated, no endpoint, a different `--endpoint`, or `/v1/models` unreadable. |
| 4 | BAD MANIFEST, or an output name collides with an input. |

Codes 3 and 4 are this tool's refinements of llmctl's 2; a caller that only knows llmctl's codes must treat them as
"could not determine", never as a pass.

## Manifest

```json
{"cases": [
  {"id": "G-LIB", "image": "lib.png", "role": "golden", "match": "token",
   "must_contain": ["Library", "hq-comic"], "must_not_contain": ["Server settings"]},
  {"image": "set.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"]}
]}
```

- At least one `golden` and one `bad-control`. Allowed keys: `id`, `image`, `role`, `match`, `must_contain`,
  `must_not_contain`, `control_of`, `allow_empty_answer`, `note`.
- `match`: `substring` (default, case-insensitive) or `token` (whole token; `hq-novel` does not match `hq-novel2`).
- A golden needs a unique string `id` and a non-empty `must_contain`.
- A bad-control names its golden in `control_of`; every one of its strings must appear in that golden's own
  transcription, else the control is `VACUOUS-CONTROL`. An empty control answer is `EMPTY-ANSWER-CONTROL` unless
  `"allow_empty_answer": true`.

## How a reply is read (llmctl contract)

The rules are those of llmctl `lib/validate_judge.py` `ask()` and `undetermined_reason()` (pinned copy at llmctl
`391d8177650bdb7eb2a94107a755c733d6ea4a2f`, file sha256 `b2efc849…5c9d`). The file:line citations and every deviation are in
`evidence/HRD-039-vision-verify-r4/llmctl_contract.txt`.

- Answer: `message.content`; null or missing is read as `""`. Reasoning: `message.reasoning_content`, else `message.reasoning`.
- `finish_reason: "length"` with reasoning, or an empty answer with reasoning: UNDETERMINED.
- `finish_reason: "length"` without reasoning: judged, except that a cut-off answer that would PASS (or be REJECTED) is
  UNDETERMINED.
- HTTP 400 / 422: `FAIL-REJECTED`. Any other HTTP error, a transport error, or a reply over 8 MiB: UNDETERMINED.
- Stricter than llmctl: a non-text answer, `finish_reason` or reasoning value is UNDETERMINED; a reply whose `model`
  differs from `/v1/models` is `FAIL-MODEL-MISMATCH` (llmctl checks only `/v1/models`).
- One reply is judged determined-first: a model mismatch or a nondeterministic answer is the defect even when the same
  reply could not otherwise be judged.

## Outputs

| File | Content |
|---|---|
| `<image>.<role>.vision.json` | One verdict per case: verdict, transcription, sha256 of the bytes sent, sampling, `reasoning_key`, `reasoning_chars`, `finish_reason`, `http_rejected`, run id. |
| `VISION_SHA256SUMS` | sha256 of every judged PNG and every verdict file, paths relative to `--out`. |
| `.vision_verify_owned.json` | Ownership ledger (format 2): the path, sha256 and size of every file the run wrote. Written last. |

`cd OUT && sha256sum -c VISION_SHA256SUMS` checks the set.

## Output safety

- `--out` is opened once; every directory below it is reached through directory descriptors with `O_NOFOLLOW`. A link
  or file where a directory is expected is refused.
- The next run removes a ledger entry only when the file there still has exactly the recorded sha256 and size. Any other
  file is kept, with a note on stderr. Directories and links are never removed.
- Outputs are published with a no-clobber hard link: if anything appears at an output name, the run is UNDETERMINED
  and nothing is overwritten.
- A run that fails after writing removes its own files the same content-checked way.
- After a crash (SIGKILL, power loss) without a ledger, the names of the unfinished run are occupied; the next run is
  UNDETERMINED until they are removed by hand.
- Residual risk: a ledger forged with the exact sha256 and size of a foreign file makes the tool remove that file.

## Signals

SIGINT and SIGTERM end the run as UNDETERMINED (2), or 1 when a defect was already found, after cleanup. While files are
being written or removed, the signal is held until that step ends.

## Known limits

- Single host, loopback fixture only; no live Vision run (UNCONFIRMED).
- Provenance fields of §11.4.278(H) / §11.4.289(D) are null (`provenance_gaps`).
- One transcription per case; repeated determinism runs (N > 1) are not implemented.
- llmctl applies an overall per-request deadline and sends a bearer key for loopback endpoints; this tool uses only a
  socket timeout and sends no key.

## See also

[mutation matrix manual](mutate_vision_verify_manual.md), [mutlib manual](mutlib_manual.md),
[vision_verify guide](../guides/vision_verify_guide.md).
