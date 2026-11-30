#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""verify_report.py - HRD-038 post-run cross-check of the webrunner's report.json against the files it claims.

usage: verify_report.py <shots-dir> --bank <HOST-ONLY copy of the bank yaml> [--viewport 1920x937] [--origin URL]
The expectation comes from the HOST copy of the bank (the cases whose platforms are empty or include "web", exactly what
webrunner -platform web selects), never from report.json alone: report.json is written inside the container (review
round 1, I1: producer and oracle on one source). The runner passes a copy the container never mounts (round 2, I4).
Exit 0 only when: report.json is a real file (not a symlink), valid UTF-8 without a raw control character (C0 other than
newline / tab, DEL, C1, bidi / zero-width / line separators), strict JSON without a duplicate key, whose objects carry only
the keys the webrunner writes (closed key sets for report, case, step and page_state; review round 4, m-R3-1), with unique
case ids; every case and step is an object and
every case has at least one step; the ORDERED report cases equal the host bank selection: same case ids in the same
order, same case names, same number of steps per case, same step names and actions in the same order (round 2, m-R2-1),
and excluded_by_platform equals the bank's non-selected case ids; the report's bank field is the in-container path the
runner passes (/work/banks/bank.yaml); counts add up and are integers (a JSON true is not 1); every case verdict is PASS;
the report's expected_cases / expected_steps are integers, equal the host counts and equal the real counts, and every
expected step PASSed; every PASS step has attempts >= 1, a page_state (with the pinned viewport, a 64-hex
dom_text_sha256 and a url on the app origin, default http://127.0.0.1:4173/) and a screenshot that is a regular
non-symlink file named safe_name(case id)-stepNN.png for ITS OWN case and step index (the webrunner's naming: a
screenshot exchanged between steps or cases is refused), starts with the PNG signature, has the recorded sha256 and is
cited by no other step; the directory holds nothing but report.json and the referenced screenshots.
It prints host_bank_cases_sha256=<hex> (sha256 of the canonical JSON of the bank's test_cases), which the runner keeps in
the host-written verify_report.txt and tests/test_helixqa_banks.py WEB-META compares with the bank.
Every value it prints that came from report.json or from a file name is escaped (control, C1, bidi, zero-width and
newline characters become visible \\xNN / \\uNNNN text; review round 4, I-R3-1), so a container-chosen string can never
move the cursor, set a title or start a line of its own; the runner also passes this output through sanitize.py.
Scope (what it does NOT prove): that the steps did what their names say (the webrunner's job, checked live); each step's
"message" (free text, never printed) is not compared; the PNG bytes beyond the signature and the sha256 are not decoded.
"""
import hashlib, json, os, re, sys

SAFE = re.compile(r"[A-Za-z0-9._-]+-step[0-9][0-9]\.png")  # used with fullmatch: ASCII digits, no trailing newline
ORIGIN = "http://127.0.0.1:4173/"   # tests/helixqa_web/inside_web_bank.sh serves the app here; every page must stay on it
BANK_IN_CONTAINER = "/work/banks/bank.yaml"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
HEX64 = re.compile(r"[0-9a-f]{64}")
REPORT_KEYS = {"bank", "pass", "fail", "skip", "cases", "excluded_by_platform", "expected_cases", "expected_steps", "pin_errors"}
CASE_KEYS = {"id", "name", "verdict", "steps"}
STEP_KEYS = {"name", "action", "verdict", "message", "attempts", "screenshot", "screenshot_sha256", "page_state"}
PAGE_KEYS = {"url", "viewport_width", "viewport_height", "dom_text_sha256"}
# the raw characters a report file must not hold (tools/isolation/sanitize.py _CTL): JSON itself escapes C0 inside
# strings, but C1, bidi and line separators are legal raw JSON and would reach a terminal unchanged
RAW_CTL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060\u2066-\u2069\u061c\ufeff]")
_ESCAPE = re.compile("[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060\u2066-\u2069\u061c\ufeff\ud800-\udfff]")
_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9._-]")


def esc(s):
    """same semantics as tools/isolation/sanitize.escape_text (kept local: this tool runs with python3 -I and no package
    path): every control / C1 / bidi / zero-width / newline / surrogate character becomes a visible escape."""
    def one(m):
        o = ord(m.group())
        if 0xdc80 <= o <= 0xdcff:
            return "\\x%02x" % (o - 0xdc00)
        return "\\x%02x" % o if o < 256 else "\\u%04x" % o
    return _ESCAPE.sub(one, str(s))


def safe_name(s):
    """tests/helixqa_web/runner.go safeName: every character outside [A-Za-z0-9._-] -> "_", then ".." -> "_",
    "" or "." -> "_"."""
    s = _UNSAFE_NAME.sub("_", s).replace("..", "_")
    return "_" if s in ("", ".") else s


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _no_dup(pairs):
    keys = [k for k, _ in pairs]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        raise ValueError(f"duplicate key {dup[0]!r}")
    return dict(pairs)


def _no_const(c):
    raise ValueError(f"non-JSON constant {c}")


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


def verify(d, viewport=(1920, 937), expect=None, sel=None, origin=ORIGIN):
    """expect = (cases, steps) from the host bank (bank_counts); sel = bank_selection(); None only in unit tests of the
    other checks. Returned messages are RAW (they may hold container text); main() escapes them when printing."""
    errs = []
    rp = os.path.join(d, "report.json")
    if os.path.islink(rp) or not os.path.isfile(rp):
        return ["report.json missing or a symlink"]
    with open(rp, "rb") as fh:
        raw = fh.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        return [f"report.json is not valid UTF-8 (raw control bytes refused): {e}"]
    m = RAW_CTL.search(text)
    if m:
        return [f"report.json holds a raw control character U+{ord(m.group()):04X} at offset {m.start()}"]
    try:
        rep = json.loads(text, object_pairs_hook=_no_dup, parse_constant=_no_const)
    except ValueError as e:
        return [f"report.json unreadable: {e}"]
    cases = rep.get("cases") if isinstance(rep, dict) else None
    if not isinstance(cases, list) or not cases or not all(isinstance(c, dict) for c in cases):
        return ["report has no cases"]
    for k in sorted(set(rep) - REPORT_KEYS):
        errs.append(f"unknown report key {k!r}")
    if rep.get("bank") != BANK_IN_CONTAINER:
        errs.append(f"report bank {rep.get('bank')!r} != {BANK_IN_CONTAINER} (the path the runner passes)")
    if sel is not None:
        errs += structure_errors(cases, rep, sel)
    ids = [c.get("id") for c in cases]
    if len(set(ids)) != len(ids):
        errs.append("duplicate case ids in report")
    n_pass = n_fail = n_skip = n_steps = 0
    referenced = set()
    for c in cases:
        for k in sorted(set(c) - CASE_KEYS):
            errs.append(f"case {c.get('id')}: unknown case key {k!r}")
        if not isinstance(c.get("steps"), list) or not c["steps"]:
            errs.append(f"case {c.get('id')} has no steps")
            continue
        if not all(isinstance(s, dict) for s in c["steps"]):
            errs.append(f"case {c.get('id')} has a step that is not an object")
            continue
        want = "PASS" if all(s.get("verdict") == "PASS" for s in c["steps"]) else "FAIL"
        if c.get("verdict") != want:
            errs.append(f"case {c.get('id')} verdict {c.get('verdict')!r} != {want!r} from its steps")
        cid = c.get("id")
        for si, s in enumerate(c["steps"], 1):
            n_steps += 1
            where = f"{cid}/{s.get('name')}"
            for k in sorted(set(s) - STEP_KEYS):
                errs.append(f"{where}: unknown step key {k!r}")
            pg = s.get("page_state")
            if isinstance(pg, dict):
                for k in sorted(set(pg) - PAGE_KEYS):
                    errs.append(f"{where}: unknown page_state key {k!r}")
                url = pg.get("url")
                if not isinstance(url, str) or not url.startswith(origin):
                    errs.append(f"{where}: page_state.url {url!r} is not on the app origin {origin}")
                if not isinstance(pg.get("dom_text_sha256"), str) or not HEX64.fullmatch(pg["dom_text_sha256"]):
                    errs.append(f"{where}: page_state.dom_text_sha256 {pg.get('dom_text_sha256')!r} is not a sha256")
            elif pg is not None:
                errs.append(f"{where}: page_state is not an object")
            v = s.get("verdict")
            if v == "PASS":
                n_pass += 1
                if not is_int(s.get("attempts")) or s["attempts"] < 1:
                    errs.append(f"{where}: attempts missing")
                if not isinstance(pg, dict) or [pg.get("viewport_width"), pg.get("viewport_height")] != list(viewport) \
                        or not all(is_int(pg.get(k)) for k in ("viewport_width", "viewport_height")):
                    errs.append(f"{where}: page_state missing or viewport != {viewport}")
                f = s.get("screenshot")
                if not isinstance(f, str) or not SAFE.fullmatch(f) or "/" in f:
                    errs.append(f"{where}: unsafe or missing screenshot name {f!r}")
                    continue
                own = (safe_name(cid) if isinstance(cid, str) else None, si)
                if own[0] is None or f != f"{own[0]}-step{si:02d}.png":
                    errs.append(f"{f} is not the file of its own step (want {own[0]}-step{si:02d}.png)")
                p = os.path.join(d, f)
                if os.path.islink(p) or not os.path.isfile(p):
                    errs.append(f"{f}: not a regular file"); continue
                with open(p, "rb") as fh:
                    if fh.read(len(PNG_MAGIC)) != PNG_MAGIC:
                        errs.append(f"{f}: not a PNG (no PNG signature)")
                if sha(p) != s.get("screenshot_sha256"):
                    errs.append(f"{f}: sha256 differs from the report")
                if f in referenced:
                    errs.append(f"{f}: screenshot cited by more than one step")
                referenced.add(f)
            elif v == "FAIL":
                n_fail += 1
            else:
                n_skip += 1
    tot = (rep.get("pass"), rep.get("fail"), rep.get("skip"))
    if not all(is_int(x) for x in tot):
        errs.append(f"report totals {tot} are not all integers (a JSON true is not a count)")
    elif tot != (n_pass, n_fail, n_skip):
        errs.append(f"report totals {(rep.get('pass'), rep.get('fail'), rep.get('skip'))} != steps {(n_pass, n_fail, n_skip)}")
    if n_fail or n_skip:
        errs.append(f"{n_fail} FAIL / {n_skip} SKIP steps")
    ec, es = rep.get("expected_cases"), rep.get("expected_steps")
    if not is_int(ec) or not is_int(es):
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
    for f in sorted(os.listdir(d)):
        if f == "report.json" or f in referenced:
            continue
        p = os.path.join(d, f)
        if f.endswith(".png") and not os.path.islink(p) and os.path.isfile(p):
            errs.append(f"unreferenced screenshot {f}")
        else:
            errs.append(f"unexpected entry {f!r} in shots (only report.json and the referenced screenshots belong there)")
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


USAGE = "usage: verify_report.py <shots-dir> --bank <host bank yaml> [--viewport WxH] [--origin URL]"


def main(argv):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors="backslashreplace")
        except Exception:
            pass
    if not argv or argv[0].startswith("-") or "--bank" not in argv or argv.index("--bank") + 1 >= len(argv):
        print(USAGE, file=sys.stderr); return 2
    vp = (1920, 937)
    if "--viewport" in argv:
        vp = tuple(int(x) for x in argv[argv.index("--viewport") + 1].split("x"))
    origin = ORIGIN
    if "--origin" in argv:
        origin = argv[argv.index("--origin") + 1]
    bank = argv[argv.index("--bank") + 1]
    try:
        expect, pins = bank_counts(bank)
        sel, digest = bank_selection(bank), bank_cases_sha256(bank)
    except (OSError, ValueError) as e:
        print(f"FAIL host bank unreadable: {esc(e)}")
        print("verify_report: 1 defect(s)")
        return 1
    print(f"host_bank_cases_sha256={digest}")
    errs = verify(argv[0], vp, expect, sel, origin)
    if pins != expect:
        errs.append(f"host bank metadata pins {pins[0]} / {pins[1]} != its own selected content {expect[0]} / {expect[1]}")
    for e in errs:
        print("FAIL", esc(e))
    print(f"verify_report: {len(errs)} defect(s)")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
