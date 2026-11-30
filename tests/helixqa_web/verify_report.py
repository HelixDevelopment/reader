#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""verify_report.py - HRD-038 post-run cross-check of the webrunner's report.json against the files it claims.

usage: verify_report.py <shots-dir> --bank <HOST-ONLY copy of the bank yaml> [--viewport 1920x937]
The expectation comes from the HOST copy of the bank (the cases whose platforms are empty or include "web", exactly what
webrunner -platform web selects), never from report.json alone: report.json is written inside the container (review
round 1, I1: producer and oracle on one source). The runner passes a copy the container never mounts (round 2, I4).
Exit 0 only when: report.json is a real file (not a symlink) with unique case ids; every case and step is an object and
every case has at least one step; the ORDERED report cases equal the host bank selection: same case ids in the same
order, same case names, same number of steps per case, same step names and actions in the same order (round 2, m-R2-1),
and excluded_by_platform equals the bank's non-selected case ids; counts add up; every case verdict is PASS; the
report's expected_cases / expected_steps are present, equal the host counts and equal the real counts, and every
expected step PASSed; every PASS step has attempts >= 1, a page_state (with the pinned viewport and a dom_text_sha256)
and a screenshot that is a regular non-symlink file with a safe <case>-stepNN.png name inside the directory, whose
sha256 equals the recorded one and which no other step cites; no PNG in the directory is unreferenced.
It prints host_bank_cases_sha256=<hex> (sha256 of the canonical JSON of the bank's test_cases), which the runner keeps in
the host-written verify_report.txt and tests/test_helixqa_banks.py WEB-META compares with the bank.
Scope (what it does NOT prove): that the steps did what their names say (the webrunner's job, checked live); the
report's "bank" field (an in-container path, no content) and each step's "message" (free text) are not compared.
"""
import hashlib, json, os, re, sys

SAFE = re.compile(r"[A-Za-z0-9._-]+-step[0-9][0-9]\.png")  # used with fullmatch: ASCII digits, no trailing newline


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def structure_errors(cases, rep, sel):
    """m-R2-1: the ORDERED report cases against the host bank selection sel = (struct, excluded) from bank_selection()."""
    struct, excluded = sel
    errs = []
    got, want = [c.get("id") for c in cases], [w[0] for w in struct]
    if got != want:
        errs.append(f"report case ids {got} != host bank selection {want} (same ids, same order)")
    for c, (cid, cname, wsteps) in zip(cases, struct):
        if c.get("id") != cid:
            continue  # already reported above
        if c.get("name") != cname:
            errs.append(f"case {cid} name {c.get('name')!r} != host bank {cname!r}")
        rsteps = c.get("steps") if isinstance(c.get("steps"), list) else []
        gsteps = [(s.get("name"), s.get("action")) if isinstance(s, dict) else None for s in rsteps]
        if len(gsteps) != len(wsteps):
            errs.append(f"case {cid} has {len(gsteps)} steps != host bank {len(wsteps)}")
        for i, (g, w) in enumerate(zip(gsteps, wsteps), 1):
            if g != w:
                errs.append(f"case {cid} step {i} (name, action) {g!r} != host bank {w!r}")
    if (rep.get("excluded_by_platform") or []) != excluded:
        errs.append(f"excluded_by_platform {rep.get('excluded_by_platform')!r} != host bank {excluded}")
    return errs


def verify(d, viewport=(1920, 937), expect=None, sel=None):
    """expect = (cases, steps) from the host bank (bank_counts); sel = bank_selection(); None only in unit tests of the
    other checks."""
    errs = []
    rp = os.path.join(d, "report.json")
    if os.path.islink(rp) or not os.path.isfile(rp):
        return ["report.json missing or a symlink"]
    try:
        with open(rp, encoding="utf-8") as fh:
            rep = json.load(fh)
    except ValueError as e:
        return [f"report.json unreadable: {e}"]
    cases = rep.get("cases") if isinstance(rep, dict) else None
    if not isinstance(cases, list) or not cases or not all(isinstance(c, dict) for c in cases):
        return ["report has no cases"]
    if sel is not None:
        errs += structure_errors(cases, rep, sel)
    ids = [c.get("id") for c in cases]
    if len(set(ids)) != len(ids):
        errs.append("duplicate case ids in report")
    n_pass = n_fail = n_skip = n_steps = 0
    referenced = set()
    for c in cases:
        if not isinstance(c.get("steps"), list) or not c["steps"]:
            errs.append(f"case {c.get('id')} has no steps")
            continue
        if not all(isinstance(s, dict) for s in c["steps"]):
            errs.append(f"case {c.get('id')} has a step that is not an object")
            continue
        want = "PASS" if all(s.get("verdict") == "PASS" for s in c["steps"]) else "FAIL"
        if c.get("verdict") != want:
            errs.append(f"case {c.get('id')} verdict {c.get('verdict')!r} != {want!r} from its steps")
        for s in c["steps"]:
            n_steps += 1
            v = s.get("verdict")
            if v == "PASS":
                n_pass += 1
                if not isinstance(s.get("attempts"), int) or isinstance(s.get("attempts"), bool) or s["attempts"] < 1:
                    errs.append(f"{c.get('id')}/{s.get('name')}: attempts missing")
                pg = s.get("page_state")
                if not pg or [pg.get("viewport_width"), pg.get("viewport_height")] != list(viewport) or not pg.get("dom_text_sha256"):
                    errs.append(f"{c.get('id')}/{s.get('name')}: page_state missing or viewport != {viewport}")
                f = s.get("screenshot")
                if not isinstance(f, str) or not SAFE.fullmatch(f) or "/" in f:
                    errs.append(f"{c.get('id')}/{s.get('name')}: unsafe or missing screenshot name {f!r}")
                    continue
                p = os.path.join(d, f)
                if os.path.islink(p) or not os.path.isfile(p):
                    errs.append(f"{f}: not a regular file"); continue
                if sha(p) != s.get("screenshot_sha256"):
                    errs.append(f"{f}: sha256 differs from the report")
                if f in referenced:
                    errs.append(f"{f}: screenshot cited by more than one step")
                referenced.add(f)
            elif v == "FAIL":
                n_fail += 1
            else:
                n_skip += 1
    if (rep.get("pass"), rep.get("fail"), rep.get("skip")) != (n_pass, n_fail, n_skip):
        errs.append(f"report totals {(rep.get('pass'), rep.get('fail'), rep.get('skip'))} != steps {(n_pass, n_fail, n_skip)}")
    if n_fail or n_skip:
        errs.append(f"{n_fail} FAIL / {n_skip} SKIP steps")
    ec, es = rep.get("expected_cases"), rep.get("expected_steps")
    if not isinstance(ec, int) or not isinstance(es, int):
        errs.append("report does not carry pinned expected_cases/expected_steps")
    else:
        if len(cases) != ec:
            errs.append(f"{len(cases)} cases != pinned {ec}")
        if n_steps != es or n_pass != es:
            errs.append(f"{n_steps} steps / {n_pass} PASS != pinned {es}")
        if expect is not None and (ec, es) != tuple(expect):
            errs.append(f"report pins {ec} cases / {es} steps != host bank {expect[0]} / {expect[1]}")
    if rep.get("pin_errors"):
        errs.append(f"pin_errors present: {rep['pin_errors']}")
    for f in os.listdir(d):
        if f.endswith(".png") and f not in referenced:
            errs.append(f"unreferenced screenshot {f}")
    return errs


def load_bank(path):
    """the parsed bank at `path`; raises ValueError on an unusable bank."""
    import yaml  # host-side only; the container never runs this
    try:
        with open(path, encoding="utf-8") as fh:
            doc = yaml.safe_load(fh)
    except yaml.YAMLError as e:
        raise ValueError(f"{path}: yaml {e}") from e
    if not isinstance(doc, dict) or not isinstance(doc.get("test_cases"), list):
        raise ValueError(f"{path}: not a bank (no test_cases list)")
    return doc


def selected(doc, platform="web"):
    return [c for c in doc["test_cases"] if isinstance(c, dict) and (not c.get("platforms") or platform in c["platforms"])]


def bank_counts(path, platform="web"):
    """(cases, steps) the webrunner selects from the bank at `path` (cases whose platforms are empty or include
    `platform`), and the bank's own metadata pins; raises ValueError on an unusable bank."""
    doc = load_bank(path)
    sel = selected(doc, platform)
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    return (len(sel), sum(len(c.get("steps") or []) for c in sel)), (meta.get("expected_cases"), meta.get("expected_steps"))


def bank_selection(path, platform="web"):
    """([(case id, case name, [(step name, step action), ...]), ...] in bank order, [ids of the non-selected cases])."""
    doc = load_bank(path)
    sel = selected(doc, platform)
    struct = [(c.get("id"), c.get("name"), [(s.get("name"), s.get("action")) if isinstance(s, dict) else None
                                            for s in (c.get("steps") or [])]) for c in sel]
    return struct, [c.get("id") for c in doc["test_cases"] if isinstance(c, dict) and c not in sel]


def bank_cases_sha256(path):
    """sha256 of the canonical JSON of the bank's test_cases (independent of metadata, comments and key order)."""
    tc = load_bank(path)["test_cases"]
    return hashlib.sha256(json.dumps(tc, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


USAGE = "usage: verify_report.py <shots-dir> --bank <host bank yaml> [--viewport WxH]"


def main(argv):
    if not argv or argv[0].startswith("-") or "--bank" not in argv or argv.index("--bank") + 1 >= len(argv):
        print(USAGE, file=sys.stderr); return 2
    vp = (1920, 937)
    if "--viewport" in argv:
        vp = tuple(int(x) for x in argv[argv.index("--viewport") + 1].split("x"))
    bank = argv[argv.index("--bank") + 1]
    try:
        expect, pins = bank_counts(bank)
        sel, digest = bank_selection(bank), bank_cases_sha256(bank)
    except (OSError, ValueError) as e:
        print(f"FAIL host bank unreadable: {e}")
        print("verify_report: 1 defect(s)")
        return 1
    print(f"host_bank_cases_sha256={digest}")
    errs = verify(argv[0], vp, expect, sel)
    if pins != expect:
        errs.append(f"host bank metadata pins {pins[0]} / {pins[1]} != its own selected content {expect[0]} / {expect[1]}")
    for e in errs:
        print("FAIL", e)
    print(f"verify_report: {len(errs)} defect(s)")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
