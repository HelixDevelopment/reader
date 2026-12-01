# Guide: write a mutation matrix with mutlib

Reference: [mutlib manual](../manuals/mutlib_manual.md).

## 1. List the files the tests need

```python
PATHS = ["scripts/my_tool.py", "scripts/mutlib.py", "tests/test_my_tool.py"]
```

## 2. Write mutants

Each mutant changes one piece of logic the tests must notice. `old` must appear exactly once in the file.

```python
MUTANTS = [
    ("scripts/my_tool.py", "X1 accept empty input", "if not data:\n        return 2", "if False:\n        return 2"),
]
```

## 3. Run

```python
import sys, mutlib
sys.exit(mutlib.run(PATHS, MUTANTS, [sys.executable, "-m", "unittest", "test_my_tool"], test_cwd_rel="tests"))
```

## 4. Act on survivors

A survivor is a gap in the tests, not a reason to delete the mutant. Write a test that fails on it, then re-run.

Keep `scripts/mutlib.py` identical with the other copies in the repository; change it in one pull request.
