# `scripts/mutlib.py` manual

A small shared mutation-matrix harness. It copies the listed repository files into a temporary directory, applies one
mutant at a time to the copy, runs a test command, and restores the file. The working tree is never written.

This file is byte-identical with the copy on PR #46 (`task/HRD-038-helixqa-web-runner`, sha256
`f67513b030a0779145d0023290979243d4cd1800fea01091d927b96e3dad15cb`), so whichever pull request lands second has no
conflict on it.

Task-oriented walk-through: [mutlib guide](../guides/mutlib_guide.md).

## API

```python
import mutlib
rc = mutlib.run(paths, mutants, test_argv, test_cwd_rel=".", env=None, timeout=300, prepare=None, links=())
```

| Argument | Meaning |
|---|---|
| `paths` | Repository-relative files or directories copied into the sandbox (no `__pycache__`, `node_modules`, `*.png`). |
| `mutants` | List of `(file_rel, label, old, new)`. `old` must occur exactly once in `file_rel`. |
| `test_argv` | Command run for the baseline and for each mutant. |
| `test_cwd_rel` | Directory, relative to the sandbox, the command runs in. |
| `env` | Extra environment: a dict, or a function of the sandbox path that returns one. |
| `timeout` | Seconds per test run; a timeout returns 124 and counts as killed. |
| `prepare` | Optional function called with the sandbox path before the baseline. |
| `links` | Repository paths symlinked read-only into the sandbox (large dependencies; never mutated). |

## Result

- Prints `baseline on the copy: GREEN` (or `RED (rc=N)`, then stops with 1).
- Prints one line per mutant: `KILLED`, `SURVIVED`, or `PATTERN-NOT-UNIQUE (n)`.
- Returns 0 only when the baseline is GREEN and every mutant is killed.
- Removes the sandbox at the end. It only deletes the directory it created with `tempfile.mkdtemp(prefix="mut-")`.

## Limits

- Mutants run one after another, never in parallel within one call.
- A mutant that the tests do not import (for example in an unlisted file) can only survive or be reported as not unique.
