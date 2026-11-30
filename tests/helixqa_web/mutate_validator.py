#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""HRD-038 meta-mutation of the validator tests/test_helixqa_banks.py (review round 3 of PR #46, m-R3-6: the script that
produced the round-3 evidence lived outside the repository and had no baseline check; it is tracked here).

usage: python3 tests/helixqa_web/mutate_validator.py        (from anywhere; exit 0 = baseline GREEN and every mutant KILLED)
Each mutant is applied to a TEMP copy of tests/test_helixqa_banks.py whose ROOT still points at this repository (the
validator reads the real banks, runner and register); the working tree is never written. Two kinds:
  * RULE  every emission of one rule ("RULE: ...") is renamed "DISABLED-RULE: ...", so the rule can never fire;
  * CHECK one sub-check of WEB-META / WEB-RUNNER-BANK-RO / WEB-RUNNER-PUBLISH is switched off (the old text must occur
          exactly once, otherwise the mutant is INVALID and counted as a failure).
The unmutated copy must pass first (baseline GREEN, 11.4.273): a red baseline makes every "KILLED" meaningless.
A mutant is KILLED when the suite fails. UNIT-CLASS: it proves the validator's own tests see each rule, nothing about a run.
"""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.."))
SRC = open(os.path.join(ROOT, "tests/test_helixqa_banks.py")).read()
ANCHOR = "ROOT = Path(__file__).resolve().parent.parent"
RULES = ["WEB-RUNNER", "WEB-RUNNER-ISOLATION", "WEB-RUNNER-RAW", "WEB-RUNNER-PROOF", "WEB-HOST-LEAK", "WEB-HOST-BROWSER",
         "WEB-RUNNER-REF", "WEB-RUNNER-BANK", "WEB-RUNNER-VERIFY", "WEB-RUNNER-INSIDE", "WEB-SELECTOR", "WEB-FIXTURE",
         "WEB-META", "WEB-ACTION", "WEB-URL", "WEB-FILL", "CRED-FILL", "WEB-PLATFORM", "WEB-ORACLE", "WEB-PIN", "WEB-PIN-LOCK",
         "WEB-RUNNER-DIRECT-CONTAINER", "WEB-RUNNER-PIPEFAIL", "WEB-RUNNER-ISO", "WEB-RUNNER-TAINT", "WEB-RUNNER-BANK-RO",
         "WEB-RUNNER-PUBLISH"]
CHECKS = [
    # round 3 (review round 2, m-R2-2 / I4)
    ("owed item must exist/be open", "if status is None or TERMINAL_STATUS.search(status):", "if False:"),
    ("register unreadable tolerated", 'return [f"WEB-META: {name} cannot confirm {m.group(1)}: {e}"]', "return []"),
    ("true + OWED tolerated", 'if isinstance(lr, str) and lr.lstrip().upper().startswith("OWED"):', "if False:"),
    ("symlink on the evidence path tolerated", "        if p.is_symlink():\n            return None", "        if False:\n            return None"),
    # round 4 removed two round-3 checks this list used to mutate: "required file may be a symlink" and "SHA256SUMS may
    # omit the report". Both SURVIVED the first round-4 run because the new rules shadow them (the walk refuses any
    # symlink below the root first; the every-file-sealed rule refuses a missing seal line of an existing file), so the
    # shadowed code was deleted; the rules that now cover those cases are mutated below.
    ("required file missing", "        if not (d / f).is_file():\n            return [f\"{ev}/{f} is missing", "        if False:\n            return [f\"{ev}/{f} is missing"),
    ("SHA256SUMS not verified", "if q.is_symlink() or not q.is_file() or sha_file(q) != h:", "if False:"),
    ("verdict substring instead of final lines",
     'if body[-2:] != ["verify_report: 0 defect(s)", "exit=0"] or any(l.startswith("FAIL") for l in lines) or \\\n'
     '            sum(l.startswith("verify_report: ") for l in lines) != 1 or sum(l.startswith("exit=") for l in lines) != 1:',
     'if "verify_report: 0 defect(s)" not in lines or "exit=0" not in lines:'),
    ("stamps optional", "if set(st) != set(STAMPS):", "if False:"),
    ("stamp values not compared", "        if st[k] != v:\n", "        if False:\n"),
    ("container proof not checked", '    if not isinstance(proof, dict) or not str(proof.get("name", "")).startswith("hrdiso-")',
     '    if False and not isinstance(proof, dict) or False and not str(proof.get("name", "")).startswith("hrdiso-")'),
    ("report not re-verified", 'return [f"{ev}/shots does not re-verify against this bank: {errs[0]}"] if errs else []', "return []"),
    ("bank mount mode not checked", 'if [m for m, _, dst in binds if dst == "/work/banks"] != ["r"]:', "if False:"),
    ("host copy under a bind tolerated", 'if hb != "$HB" and (hb == sx or hb.startswith(sx + "/")):', "if False:"),
    ("verify may read any bank", '--bank "\\$HB"\', "\\n".join(code))', '--bank "\', "\\n".join(code))'),
    # round 4 (review round 3, m-R3-2 B1 / B3 / B4 and the unsealed-file member of the class)
    ("symlink below the evidence root tolerated", "            if q.is_symlink():\n                return [f\"{ev}/{q.relative_to(d)} is a symlink",
     "            if False:\n                return [f\"{ev}/{q.relative_to(d)} is a symlink"),
    ("seal line may hold an empty / dot / absolute component",
     r'm = re.fullmatch(r"([0-9a-f]{64})  \./([A-Za-z0-9_][\w.-]*(?:/[A-Za-z0-9_][\w.-]*)*)", line, re.ASCII)',
     r'm = re.fullmatch(r"([0-9a-f]{64})  \./([\w./-]+)", line)'),
    ("seal line may repeat a path (last wins)", "if m.group(2) in sums:", "if False:"),
    ("a file may stay unsealed", "    if unsealed:\n", "    if False:\n"),
    # round 4 (G5): the tree policy must run after the scan and before any publication
    ("publish policy may follow a publication", "(put_i is not None and put_i < pub_i)", "False"),
]


def run_suite(text):
    td = tempfile.mkdtemp(prefix="metamut-")
    try:
        os.makedirs(os.path.join(td, "tests"))
        with open(os.path.join(td, "tests/test_helixqa_banks.py"), "w") as f:
            f.write(text.replace(ANCHOR, f"ROOT = Path({ROOT!r})"))
        return subprocess.run([sys.executable, "-m", "unittest", "test_helixqa_banks"], cwd=os.path.join(td, "tests"),
                              capture_output=True, timeout=1800).returncode
    finally:
        shutil.rmtree(td, ignore_errors=True)


def main():
    if SRC.count(ANCHOR) != 1:
        print("meta-mutation: ROOT anchor not found once; cannot point the copy at the repository"); return 1
    base = run_suite(SRC)
    print("baseline on the copy:", "GREEN" if base == 0 else f"RED (rc={base})")
    if base:
        return 1
    bad = 0
    for r in RULES:
        pat = re.compile(r'(\[?f?)"' + re.escape(r) + r":")
        n = len(pat.findall(SRC))
        if n == 0:
            print(f"{r:28s} sites=0 INVALID (no emission found)"); bad += 1; continue
        rc = run_suite(pat.sub(lambda m: m.group(1) + '"DISABLED-' + r + ":", SRC))
        print(f"{r:28s} sites={n} {'KILLED' if rc else 'SURVIVED'}"); bad += 0 if rc else 1
    for label, old, new in CHECKS:
        n = SRC.count(old)
        if n != 1:
            print(f"CHECK {label}: PATTERN-NOT-UNIQUE ({n})"); bad += 1; continue
        rc = run_suite(SRC.replace(old, new))
        print(f"CHECK {label}: {'KILLED' if rc else 'SURVIVED'}"); bad += 0 if rc else 1
    print(f"meta-mutation: {len(RULES)} rules + {len(CHECKS)} checks, {bad} survived/invalid")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
