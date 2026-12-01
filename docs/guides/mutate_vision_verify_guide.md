# Guide: run the vision_verify mutation matrix

Reference: [mutation matrix manual](../manuals/mutate_vision_verify_manual.md).

## 1. Run the tests first

```
cd tests && python3 -W error::ResourceWarning -m unittest test_vision_verify test_vision_verify_inventory; cd ..
```

They must pass before mutation testing means anything.

## 2. Run the matrix

```
HRD_LLMCTL_JUDGE=/path/to/llmctl/lib/validate_judge.py \
  python3 scripts/mutate_vision_verify.py > mutation.txt 2>&1
echo "exit=$?"
```

It takes about 100 minutes. Output is buffered, so the file fills late.

## 3. Read the result

- The last line must say `0 survived/invalid`, and the exit must be 0.
- A `SURVIVED` mutant means a change the tests do not notice. Add a test that fails on it, then run again.
- `PATTERN-NOT-UNIQUE` means the code changed and the mutant no longer applies once. Re-spell the mutant.

## 4. Repeat

Run it a second time and compare: both runs must list the same mutants with the same result (§11.4.50).
