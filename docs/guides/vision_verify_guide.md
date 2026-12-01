# Guide: check screenshots with a validated Vision model

This guide walks through one verification run of `scripts/vision_verify.py`. Reference:
[vision_verify manual](../manuals/vision_verify_manual.md).

**Status.** Proven only against a loopback fixture and an `llmctl` stub (UNIT-CLASS). A live run is UNCONFIRMED.

## 1. Check that the model is validated

```
llmctl require-validated vision && echo validated
llmctl endpoint vision
```

If `require-validated` does not exit 0, stop: the tool would refuse (exit 3) anyway.

## 2. Write the manifest before you look at any answer

Put the expected strings in a JSON file first, commit it, and only then run the model (§11.4.277(C)).

- One `golden` per screen you expect to see, with strings that must be on it.
- At least one `bad-control`: a different screen, with `control_of` naming the golden it must not pass for.

## 3. Run

```
python3 scripts/vision_verify.py --manifest tests/vision/my_manifest.json --shots /path/to/shots --out /path/to/verdicts
echo "exit=$?"
```

Capture the exit code on its own line right after the command (§11.4.273).

## 4. Read the result

| Exit | What to do |
|---|---|
| 0 | Check the set: `cd /path/to/verdicts && sha256sum -c VISION_SHA256SUMS`. Cite the verdict files by sha256. |
| 1 | A defect. Read the per-case lines; fix the screen or investigate the model (§11.4.277(D)). Never re-run hoping for a pass. |
| 2 | Undetermined. The reason is on stderr. Fix the cause (endpoint down, cut-off answer, ...). Nothing was written. |
| 3 | Refused: the profile is not validated or the endpoint differs. |
| 4 | The manifest is wrong. Fix it before running again. |

## 5. Keep the output directory clean

The tool only removes files it wrote and that are unchanged. If it says a name is "occupied by another writer" after a
crash, remove that file yourself after checking it is not something you need.
