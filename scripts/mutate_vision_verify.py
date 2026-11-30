#!/usr/bin/env python3
"""HRD-039 mutation matrix for scripts/vision_verify.py (runs on a temp copy; the working tree is never modified)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mutlib
V = "scripts/vision_verify.py"
MF = "tests/vision/helixqa_web_manifest.json"
M = [
 (V, "M1 gate skipped (unvalidated model used)", "if g.returncode != 0:", "if False:"),
 (V, "M2 missing strings ignored", "missing = [m for m in must if not _has(answer, m, match)]", "missing = []"),
 (V, "M3 forbidden strings ignored", "hit = [m for m in must_not if _has(answer, m, match)]", "hit = []"),
 (V, "M4 bad-control always 'rejected'", '("REJECTED-AS-EXPECTED" if not ok else "ACCEPTED-WRONG-SCREEN")', '"REJECTED-AS-EXPECTED"'),
 (V, "M5 golden always PASS", '("PASS" if ok else "FAIL")', '"PASS"'),
 (V, "M6 exit code always 0", "return 1 if bad else 0", "return 0"),
 (V, "M7 case-sensitive judge", "return term.lower() in answer.lower()", "return term in answer"),
 (V, "M8 image sha not of the image", '"image_sha256": sha256_file(png)', '"image_sha256": "0"*64'),
 (V, "M9 endpoint pinning dropped", "if ep and ep.rstrip", "if False and ep.rstrip"),
 (V, "M10 model mismatch ignored", "mismatch = model != smodel", "mismatch = False"),
 (V, "M13 bad-control not required", 'errs.append("manifest has no bad-control case")', "pass"),
 (V, "M14 token match degraded to substring", 'if match == "token":', "if False:"),
 (V, "M15 verdict does not record endpoint", '"endpoint": ep,', ""),
 (V, "M16 duplicate (image, role) allowed", "if key in seen:", "if False:"),
 (V, "M17 empty golden must_contain allowed", 'if not c.get("must_contain"):', "if False:"),
 (V, "M18 golden id not required", 'if not c.get("id"):', "if False:"),
 (V, "M19 duplicate golden id allowed", 'elif c["id"] in ids:', "elif False:"),
 (V, "M20 control_of not validated", 'if c.get("control_of") not in ids:', "if False:"),
 (V, "M21 expectation-less control allowed", 'if not (c.get("must_contain") or c.get("must_not_contain")):', "if False:"),
 (V, "M22 vacuous control accepted", 'if vacuous:', "if False:"),
 (V, "M23 vacuity ignores must_not_contain", 'c.get("must_contain", []) + c.get("must_not_contain", [])', 'c.get("must_contain", [])'),
 (V, "M24 controls judged before goldens", 'key=lambda c: c.get("role", "golden") != "golden"', 'key=lambda c: c.get("role", "golden") == "golden"'),
 (V, "M25 vacuity checked against nothing", 'pa = golden_answer.get(c["control_of"], "")', 'pa = answer'),
 (MF, "M26 checked-in manifest: duplicate golden id", '"id": "G-SET"', '"id": "G-LIB"'),
 (MF, "M27 checked-in manifest: a golden degraded to substring match", '"role": "golden",\n   "match": "token",\n   "must_contain": [\n    "Library"', '"role": "golden",\n   "match": "substring",\n   "must_contain": [\n    "Library"'),
 (MF, "M28 checked-in manifest: must_not_contain bad-control loses its forbidden string", '"must_not_contain": [\n    "hq-novel"\n   ],\n   "note": "the library', '"must_not_contain": [],\n   "note": "the library'),
]
paths = [V, "scripts/mutlib.py", "tests/test_vision_verify.py", MF]
sys.exit(mutlib.run(paths, M, [sys.executable, "-m", "unittest", "test_vision_verify"], "tests"))
