#!/usr/bin/env python3
"""HRD-038 mutation matrix for verify_report.py (temp copy; working tree untouched).
Round 4 of PR #46: M6, M7, M11, M13, M17, M19 and M37 follow the code they mutate (same intent, new text); M45-M62 are the
round-4 checks (m-R3-1 field coverage, I-R3-1 escaping: VE1 / VE2). M61 (a non-object page_state accepted) is not in the
matrix: it is equivalent - a PASS step with such a page_state already fails "page_state missing", a FAIL step already fails
the run."""
import os, sys
ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import mutlib
V = "tests/helixqa_web/verify_report.py"
M = [
 (V, "M1 symlinked report allowed", "os.path.islink(rp) or not os.path.isfile(rp)", "not os.path.isfile(rp)"),
 (V, "M2 unreadable report ignored", 'return [f"report.json unreadable: {e}"]', "return []"),
 (V, "M3 empty cases allowed", "if not isinstance(cases, list) or not cases or not all(isinstance(c, dict) for c in cases):", "if not isinstance(cases, list):"),
 (V, "M4 duplicate ids allowed", "if len(set(ids)) != len(ids):", "if False:"),
 (V, "M5 attempts not required", 'or s["attempts"] < 1:', 'or False:'),
 (V, "M6 bool accepted as an int (attempts, totals, pins)", "return isinstance(v, int) and not isinstance(v, bool)", "return isinstance(v, int)"),
 (V, "M7 page state not required", 'if not isinstance(pg, dict) or [pg.get("viewport_width")', 'if False and [pg.get("viewport_width")'),
 (V, "M8 unsafe name allowed", 'if not isinstance(f, str) or not SAFE.fullmatch(f) or "/" in f:', "if not f:"),
 (V, "M9 symlink screenshot allowed", "if os.path.islink(p) or not os.path.isfile(p):", "if not os.path.isfile(p):"),
 (V, "M10 sha not compared", 'if sha(p) != s.get("screenshot_sha256"):', "if False:"),
 (V, "M11 totals not compared", "elif tot != (n_pass, n_fail, n_skip):", "elif False:"),
 (V, "M12 FAIL/SKIP tolerated", "if n_fail or n_skip:", "if False:"),
 (V, "M13 unpinned allowed", "if not is_int(ec) or not is_int(es):", "if False:"),
 (V, "M14 case pin ignored", "if len(cases) != ec:", "if False:"),
 (V, "M15 step pin ignored", "if n_steps != es or n_pass != es:", "if False:"),
 (V, "M16 pin_errors ignored", 'if rep.get("pin_errors"):', "if False:"),
 (V, "M17 stray png reported as a mere unexpected entry", 'if f.endswith(".png") and not os.path.islink(p) and os.path.isfile(p):', "if False:"),
 (V, "M18 exit always 0", "return 1 if errs else 0", "return 0"),
 # review round 1 (PR #46): I1 host pins, shared screenshot, empty case; m3 VR2 / VR4 (reviewer-authored, adopted).
 # A separate 'report counts != host' check was dropped as equivalent: counts == report pins (M14/M15) and report pins == host (M23) imply it.
# M24 (main does not pass the host counts) was dropped in round 3 as equivalent: with the bank selection passed (M37), the
# ordered structure check makes the report's case and step counts equal the host's, and M14/M15 make the pins equal those counts.
 (V, "M19 (VR2) dom_text_sha256 not required", 'if not isinstance(pg.get("dom_text_sha256"), str) or not HEX64.fullmatch(pg["dom_text_sha256"]):', "if False:"),
 (V, "M20 (VR4) SAFE accepts any png name", 'SAFE = re.compile(r"[A-Za-z0-9._-]+-step[0-9][0-9]\\.png")', 'SAFE = re.compile(r".*\\.png")'),
 (V, "M21 screenshot shared by steps allowed", "if f in referenced:", "if False:"),
 (V, "M22 zero-step case allowed", 'if not isinstance(c.get("steps"), list) or not c["steps"]:', 'if not isinstance(c.get("steps"), list):'),
 (V, "M23 report pins vs host ignored", "if expect is not None and (ec, es) != tuple(expect):", "if False:"),
 (V, "M25 --bank optional", 'or "--bank" not in argv or', "or"),
 (V, "M26 bank platform filter dropped", 'if isinstance(c, dict) and (not c.get("platforms") or platform in c["platforms"])]', "if isinstance(c, dict)]"),
 (V, "M27 bank metadata pins not compared", "if pins != expect:", "if False:"),
 (V, "M28 unreadable host bank passes", 'print("verify_report: 1 defect(s)")\n        return 1', 'print("verify_report: 1 defect(s)")\n        return 0'),
 (V, "M29 non-object report crashes or passes", 'cases = rep.get("cases") if isinstance(rep, dict) else None', 'cases = rep.get("cases")'),
 (V, "M30 malformed host bank yaml crashes", "raise ValueError(f\"{path}: yaml {e}\") from e", "raise"),
 # review round 2 (PR #46): m-R2-1 report structure == host bank selection; n2 SAFE ASCII digits + whole-name match
 (V, "M31 structure check not run", "errs += structure_errors(cases, rep, sel)", "pass"),
 (V, "M32 case order ignored (ids compared as a set)", "if got != want:", "if sorted(map(str, got)) != sorted(map(str, want)):"),
 (V, "M33 case name ignored", 'if c.get("name") != cname:', "if False:"),
 (V, "M34 per-case step count ignored", "if len(gsteps) != len(wsteps):", "if False:"),
 (V, "M35 step name/action ignored", "if g != w:", "if False:"),
 (V, "M36 excluded_by_platform ignored", 'if (rep.get("excluded_by_platform") or []) != excluded:', "if False:"),
 (V, "M37 main does not pass the bank selection", "errs = verify(argv[0], vp, expect, sel, origin)", "errs = verify(argv[0], vp, expect, None, origin)"),
 (V, "M38 case verdict not checked", 'if c.get("verdict") != want:', "if False:"),
 (V, "M39 non-object step accepted", 'if not all(isinstance(s, dict) for s in c["steps"]):', "if False:"),
 (V, "M40 SAFE prefix match instead of whole name", "SAFE.fullmatch(f)", "SAFE.match(f)"),
 (V, "M41 SAFE accepts Unicode digits", "-step[0-9][0-9]", "-step\\d\\d"),
 (V, "M42 bank digest depends on key order", "sort_keys=True, separators", "separators"),
 (V, "M43 bank digest not printed", 'print(f"host_bank_cases_sha256={digest}")', "pass"),
 (V, "M44 bank selection ignores the platform filter", "    sel = selected(doc, platform)\n    struct", "    sel = list(doc['test_cases'])\n    struct"),
 # round 4 (PR #46 review round 3): m-R3-1 every report field checked or declared scope; I-R3-1 printed values escaped
 (V, "VE1 printed defects not escaped", 'print("FAIL", esc(e))', 'print("FAIL", e)'),
 (V, "VE2 escape function is a no-op", "return _ESCAPE.sub(one, str(s))", "return str(s)"),
 (V, "M45 totals type not checked", "if not all(is_int(x) for x in tot):", "if False:"),
 (V, "M46 unknown report keys accepted", "for k in sorted(set(rep) - REPORT_KEYS):", "for k in []:"),
 (V, "M47 unknown case keys accepted", "for k in sorted(set(c) - CASE_KEYS):", "for k in []:"),
 (V, "M48 unknown step keys accepted", "for k in sorted(set(s) - STEP_KEYS):", "for k in []:"),
 (V, "M49 unknown page_state keys accepted", "for k in sorted(set(pg) - PAGE_KEYS):", "for k in []:"),
 (V, "M50 report bank field not checked", "if rep.get(\"bank\") != BANK_IN_CONTAINER:", "if False:"),
 (V, "M51 page url not checked", "if not isinstance(url, str) or not url.startswith(origin):", "if False:"),
 (V, "M52 screenshot not bound to its (case, step)", 'if own[0] is None or f != f"{own[0]}-step{si:02d}.png":', "if False:"),
 (V, "M53 step index counted from 0", 'for si, s in enumerate(c["steps"], 1):', 'for si, s in enumerate(c["steps"], 0):'),
 (V, "M54 safe_name keeps \"..\"", '.replace("..", "_")', ""),
 (V, "M55 PNG signature not checked", "if fh.read(len(PNG_MAGIC)) != PNG_MAGIC:", "if False:"),
 (V, "M56 raw control in report.json accepted", "m = RAW_CTL.search(text)", "m = None"),
 (V, "M57 duplicate JSON key accepted", "object_pairs_hook=_no_dup, ", ""),
 (V, "M58 NaN / Infinity accepted", ", parse_constant=_no_const", ""),
 (V, "M59 invalid UTF-8 replaced instead of refused", 'text = raw.decode("utf-8")', 'text = raw.decode("utf-8", "replace")'),
 (V, "M60 unexpected shots entries ignored", 'if f == "report.json" or f in referenced:', "if True:"),
 (V, "M62 viewport accepted as a bool or float", 'or not all(is_int(pg.get(k)) for k in ("viewport_width", "viewport_height")):', ":"),
]
sys.exit(mutlib.run([V, "tests/test_verify_report.py", "scripts/mutlib.py"], M, [sys.executable, "-m", "unittest", "test_verify_report"], "tests"))
