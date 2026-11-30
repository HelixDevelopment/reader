# SPDX-License-Identifier: Apache-2.0
"""HRD-038 tests for tests/helixqa_web/verify_report.py (post-run report/evidence cross-check)."""
import copy, hashlib, json, os, shutil, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "helixqa_web"))
import verify_report as V  # noqa: E402


PNG = b"\x89PNG\r\n\x1a\n"
ORIGIN = "http://127.0.0.1:4173/"
PS = lambda k: {"url": ORIGIN, "viewport_width": 1920, "viewport_height": 937, "dom_text_sha256": hashlib.sha256(k.encode()).hexdigest()}  # noqa: E731


def make(d, n=2):
    steps = []
    for i in range(n):
        name = f"C1-step{i+1:02d}.png"
        data = PNG + f"png{i}".encode()
        (Path(d) / name).write_bytes(data)
        steps.append({"name": f"s{i}", "action": "playwright: x", "verdict": "PASS", "message": "ok", "attempts": 1, "screenshot": name,
                      "screenshot_sha256": hashlib.sha256(data).hexdigest(), "page_state": PS(name)})
    rep = {"bank": "/work/banks/bank.yaml", "pass": n, "fail": 0, "skip": 0, "cases": [{"id": "C1", "name": "n", "verdict": "PASS", "steps": steps}], "expected_cases": 1, "expected_steps": n}
    (Path(d) / "report.json").write_text(json.dumps(rep))
    return rep


def make2(d, plan=(("A", 3), ("B", 2)), names=None):
    """a two-case report; plan = ordered (case id, step count); names[cid] overrides the step names."""
    cases, total = [], 0
    for cid, n in plan:
        steps = []
        for i in range(n):
            f = f"{cid}-step{i+1:02d}.png"; data = PNG + f"{cid}{i}".encode(); (Path(d) / f).write_bytes(data)
            nm = (names or {}).get(cid, [f"{cid}s{j}" for j in range(n)])[i]
            steps.append({"name": nm, "action": f"playwright: {nm}", "verdict": "PASS", "message": "", "attempts": 1, "screenshot": f,
                          "screenshot_sha256": hashlib.sha256(data).hexdigest(), "page_state": PS(f)})
            total += 1
        cases.append({"id": cid, "name": f"case {cid}", "verdict": "PASS", "steps": steps})
    rep = {"bank": "/work/banks/bank.yaml", "pass": total, "fail": 0, "skip": 0, "cases": cases, "expected_cases": len(plan), "expected_steps": total}
    (Path(d) / "report.json").write_text(json.dumps(rep))
    return rep


def struct_of(rep):
    """the bank selection a report claims to be: [(id, name, [(step name, action)])]."""
    return [(c["id"], c["name"], [(s["name"], s["action"]) for s in c["steps"]]) for c in rep["cases"]]


class T(unittest.TestCase):
    def setUp(self): self.d = self.tmp(); self.rep = make(self.d)

    def tmp(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True); return d

    def save(self): (Path(self.d) / "report.json").write_text(json.dumps(self.rep))
    def load(self): return json.loads((Path(self.d) / "report.json").read_text())
    def errs(self): return V.verify(self.d)
    def has(self, s): self.assertTrue(any(s in e for e in self.errs()), self.errs())

    def test_green(self): self.assertEqual(self.errs(), [])

    def test_missing_or_symlinked_report(self):
        os.remove(Path(self.d) / "report.json"); self.has("missing or a symlink")
        make(self.d); os.rename(Path(self.d) / "report.json", Path(self.d) / "r2"); os.symlink("r2", Path(self.d) / "report.json"); self.has("symlink")

    def test_unreadable_report(self): (Path(self.d) / "report.json").write_text("{"); self.has("unreadable")

    def test_screenshot_missing_or_tampered(self):
        os.remove(Path(self.d) / "C1-step01.png"); self.has("not a regular file")
        make(self.d); (Path(self.d) / "C1-step02.png").write_bytes(b"evil"); self.has("sha256 differs")

    def test_screenshot_symlink_rejected(self):
        p = Path(self.d) / "C1-step01.png"; data = p.read_bytes(); os.remove(p); (Path(self.d) / "real").write_bytes(data); os.symlink("real", p)
        self.has("not a regular file")

    def test_unsafe_screenshot_name(self):
        self.rep["cases"][0]["steps"][0]["screenshot"] = "../x-step01.png"; self.save(); self.has("unsafe")

    def test_unreferenced_png(self): (Path(self.d) / "Z-step01.png").write_bytes(b"x"); self.has("unreferenced")

    def test_totals_must_add_up(self): self.rep["pass"] = 3; self.save(); self.has("totals")

    def test_fail_or_skip_step(self):
        self.rep["cases"][0]["steps"][1]["verdict"] = "FAIL"; self.rep["cases"][0]["verdict"] = "FAIL"
        self.rep["pass"], self.rep["fail"] = 1, 1; self.save(); self.has("1 FAIL / 0 SKIP steps")

    def test_pins_required_and_checked(self):
        del self.rep["expected_cases"]; self.save(); self.has("does not carry")
        make(self.d); self.rep = self.load(); self.rep["expected_steps"] = 3; self.save(); self.has("pinned 3")
        make(self.d); self.rep = self.load(); self.rep["expected_cases"] = 2; self.save(); self.has("pinned 2")

    def test_attempts_page_state_and_viewport(self):
        self.rep["cases"][0]["steps"][0]["attempts"] = 0; self.save(); self.has("attempts")
        make(self.d); self.rep = self.load(); del self.rep["cases"][0]["steps"][0]["page_state"]; self.save(); self.has("page_state")
        make(self.d); self.rep = self.load(); self.rep["cases"][0]["steps"][0]["page_state"]["viewport_height"] = 757; self.save(); self.has("viewport")

    def test_bool_attempts_rejected(self):
        self.rep["cases"][0]["steps"][0]["attempts"] = True; self.save(); self.has("attempts")

    def test_duplicate_case_ids(self):
        c = copy.deepcopy(self.rep["cases"][0]); self.rep["cases"].append(c); self.save(); self.has("duplicate case ids")

    def test_pin_errors_in_report(self): self.rep["pin_errors"] = ["x"]; self.save(); self.has("pin_errors")

    def test_no_cases(self): self.rep["cases"] = []; self.save(); self.has("no cases")

    # review round 1, I1: the count pins come from the HOST bank, and one file cannot stand for many steps
    def test_screenshot_cited_by_two_steps(self):
        s0, s1 = self.rep["cases"][0]["steps"]
        os.remove(Path(self.d) / s1["screenshot"])
        s1["screenshot"], s1["screenshot_sha256"] = s0["screenshot"], s0["screenshot_sha256"]; self.save()
        self.has("cited by more than one step")

    def test_all_steps_one_screenshot(self):
        # the reviewer's S1: 17 PASS steps, every one citing the SAME single PNG; host bank says 2 cases / 17 steps
        d = self.tmp(); rep = make(d, 17); first = rep["cases"][0]["steps"][0]
        for st in rep["cases"][0]["steps"][1:]:
            os.remove(Path(d) / st["screenshot"]); st["screenshot"], st["screenshot_sha256"] = first["screenshot"], first["screenshot_sha256"]
        (Path(d) / "report.json").write_text(json.dumps(rep))
        errs = V.verify(d, expect=(1, 17))
        self.assertTrue(any("cited by more than one step" in e for e in errs), errs)

    def test_truncated_report_claiming_1_of_1(self):
        # the reviewer's S2: a self-consistent 1 case / 1 step report with its pins rewritten to 1/1; host bank says 2 / 17
        d = self.tmp(); make(d, 1)
        self.assertEqual(V.verify(d), [], "without the host pins the truncated report is self-consistent (that is the hole)")
        errs = V.verify(d, expect=(2, 17))
        self.assertTrue(any("!= host bank 2 / 17" in e for e in errs), errs)

    def test_second_case_with_zero_steps(self):
        # the reviewer's S3: 2 cases where the second has no steps
        self.rep["cases"].append({"id": "C2", "name": "n", "verdict": "PASS", "steps": []}); self.rep["expected_cases"] = 2; self.save()
        self.has("C2 has no steps")
        self.rep["cases"][1].pop("steps"); self.save(); self.has("C2 has no steps")

    def test_host_pins_match_is_green(self):
        self.assertEqual(V.verify(self.d, expect=(1, 2)), [])

    def test_report_pins_differ_from_host(self):
        # report counts and its own pins agree with each other, but not with the host bank
        self.assertTrue(any("report pins 1 cases / 2 steps != host bank 1 / 3" in e for e in V.verify(self.d, expect=(1, 3))))

    def test_dom_text_hash_required(self):
        del self.rep["cases"][0]["steps"][0]["page_state"]["dom_text_sha256"]; self.save(); self.has("page_state")

    def test_screenshot_name_must_be_step_png(self):
        st = self.rep["cases"][0]["steps"][0]; old = Path(self.d) / st["screenshot"]
        old.rename(Path(self.d) / "C1-shot.png"); st["screenshot"] = "C1-shot.png"; self.save(); self.has("unsafe")

    def test_report_not_an_object(self):
        (Path(self.d) / "report.json").write_text("[1, 2]"); self.has("no cases")

    def bankfile(self, cases, pins=None):
        import yaml
        doc = {"version": "1.0", "name": "b", "test_cases": cases}
        if pins:
            doc["metadata"] = {"expected_cases": pins[0], "expected_steps": pins[1]}
        p = Path(self.tmp()) / "bank.yaml"; p.write_text(yaml.safe_dump(doc)); return str(p)

    def test_bank_counts_selects_web_cases(self):
        st = {"name": "a", "action": "playwright: x", "expected": "e"}
        p = self.bankfile([{"id": "A", "platforms": ["web"], "steps": [st, st]}, {"id": "B", "platforms": ["android"], "steps": [st]},
                           {"id": "C", "steps": [st]}], pins=(2, 3))
        self.assertEqual(V.bank_counts(p), ((2, 3), (2, 3)))

    def test_cli_exit_codes(self):
        import subprocess
        st = {"name": "a", "action": "playwright: x", "expected": "e"}
        st0, st1 = ({"name": f"s{i}", "action": "playwright: x", "expected": "e"} for i in range(2))
        bank = self.bankfile([{"id": "C1", "name": "n", "platforms": ["web"], "steps": [st0, st1]}], pins=(1, 2))
        cmd = [sys.executable, "-I", str(HERE / "helixqa_web" / "verify_report.py"), self.d, "--bank", bank]
        r = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(f"host_bank_cases_sha256={V.bank_cases_sha256(bank)}\n", r.stdout)
        self.assertEqual(subprocess.run(cmd[:-2], capture_output=True).returncode, 2, "--bank is mandatory")
        self.assertEqual(subprocess.run(cmd[:3] + cmd[4:], capture_output=True).returncode, 2, "the shots dir is mandatory")
        shrunk = self.bankfile([{"id": "C1", "platforms": ["web"], "steps": [st, st, st]}], pins=(1, 3))
        self.assertEqual(subprocess.run(cmd[:-1] + [shrunk], capture_output=True).returncode, 1, "host bank 1/3 vs report 1/2")
        lying = self.bankfile([{"id": "C1", "name": "n", "platforms": ["web"], "steps": [st0, st1]}], pins=(1, 9))
        r = subprocess.run(cmd[:-1] + [lying], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1); self.assertIn("metadata pins", r.stdout)
        self.assertEqual(subprocess.run(cmd[:-1] + [bank + ".missing"], capture_output=True).returncode, 1)
        bad = Path(bank).with_name("bad.yaml"); bad.write_text("test_cases: [unclosed\n")
        r = subprocess.run(cmd[:-1] + [str(bad)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1); self.assertIn("host bank unreadable", r.stdout); self.assertNotIn("Traceback", r.stderr)
        renamed = self.bankfile([{"id": "C1", "name": "n", "platforms": ["web"], "steps": [st0, dict(st1, name="other")]}], pins=(1, 2))
        r = subprocess.run(cmd[:-1] + [renamed], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, "same counts, different step name: only the structure check sees it")
        self.assertIn("step 2 (name, action)", r.stdout)
        (Path(self.d) / "C1-step01.png").write_bytes(b"evil")
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)


class Structure(unittest.TestCase):
    """review round 2 of PR #46, m-R2-1: the report must BE the host bank selection, not only have its totals.
    Class cells (report field x bank field), each with its own test: case id + order, case name, step count per case,
    step name + action per position, excluded_by_platform; case verdict vs its steps; non-object step."""

    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d, True)
        self.rep = make2(self.d); self.sel = (struct_of(self.rep), [])

    def errs(self, rep=None):
        if rep is not None:
            (Path(self.d) / "report.json").write_text(json.dumps(rep))
        return V.verify(self.d, expect=(2, 5), sel=self.sel)

    def has(self, s, rep=None):
        e = self.errs(rep); self.assertTrue(any(s in x for x in e), e)

    def test_matching_structure_is_green(self): self.assertEqual(self.errs(), [])

    def test_ids_swapped(self):
        # HLX ids exchanged: A gets B's 2 steps and B gets A's 3 (totals unchanged, review scenario ids_swapped)
        shutil.rmtree(self.d); os.mkdir(self.d); make2(self.d, (("B", 3), ("A", 2)))
        self.has("report case ids ['B', 'A'] != host bank selection ['A', 'B']")

    def test_foreign_ids(self):
        shutil.rmtree(self.d); os.mkdir(self.d); make2(self.d, (("X", 3), ("Y", 2)))
        self.has("report case ids ['X', 'Y'] != host bank selection ['A', 'B']")

    def test_steps_redistributed(self):
        # same ids, same total 5, split 4 + 1 instead of 3 + 2 (review scenario redistrib_16_1)
        shutil.rmtree(self.d); os.mkdir(self.d)
        make2(self.d, (("A", 4), ("B", 1)), names={"A": ["As0", "As1", "As2", "Bs0"], "B": ["Bs1"]})
        self.has("case A has 4 steps != host bank 3"); self.has("case B has 1 steps != host bank 2")

    def test_case_order_reversed(self):
        r = copy.deepcopy(self.rep); r["cases"].reverse(); self.has("(same ids, same order)", r)

    def test_case_name_differs(self):
        r = copy.deepcopy(self.rep); r["cases"][1]["name"] = "other"; self.has("case B name 'other' != host bank 'case B'", r)

    def test_step_name_differs(self):
        r = copy.deepcopy(self.rep); r["cases"][0]["steps"][2]["name"] = "renamed"; self.has("case A step 3 (name, action)", r)

    def test_step_action_differs(self):
        r = copy.deepcopy(self.rep); r["cases"][1]["steps"][0]["action"] = "playwright: other"; self.has("case B step 1 (name, action)", r)

    def test_steps_swapped_within_a_case(self):
        r = copy.deepcopy(self.rep); s = r["cases"][0]["steps"]; s[0], s[1] = s[1], s[0]; self.has("case A step 1 (name, action)", r)

    def test_excluded_by_platform_must_equal_bank(self):
        self.sel = (self.sel[0], ["Z"]); self.has("excluded_by_platform None != host bank ['Z']")
        self.sel = (self.sel[0], []); r = copy.deepcopy(self.rep); r["excluded_by_platform"] = ["Q"]; self.has("excluded_by_platform ['Q']", r)

    def test_case_verdict_must_follow_its_steps(self):
        r = copy.deepcopy(self.rep); r["cases"][0]["verdict"] = "FAIL"; self.has("case A verdict 'FAIL' != 'PASS'", r)

    def test_non_object_step(self):
        r = copy.deepcopy(self.rep); r["cases"][1]["steps"][1] = "x"; self.has("case B has a step that is not an object", r)

    def test_bank_selection_is_ordered_and_lists_excluded(self):
        import yaml
        st = lambda n: {"name": n, "action": "playwright: " + n, "expected": "e"}  # noqa: E731
        doc = {"test_cases": [{"id": "B", "name": "b", "steps": [st("1")]}, {"id": "Z", "name": "z", "platforms": ["android"], "steps": [st("2")]},
                              {"id": "A", "name": "a", "platforms": ["web"], "steps": [st("3"), st("4")]}]}
        p = Path(self.d) / "bank.yaml"; p.write_text(yaml.safe_dump(doc))
        self.assertEqual(V.bank_selection(str(p)), ([("B", "b", [("1", "playwright: 1")]), ("A", "a", [("3", "playwright: 3"), ("4", "playwright: 4")])], ["Z"]))

    def test_bank_cases_digest(self):
        import yaml
        doc = {"metadata": {"executed": False}, "test_cases": [{"id": "A", "steps": [{"name": "s", "action": "playwright: x"}]}]}
        p = Path(self.d) / "b1.yaml"; p.write_text(yaml.safe_dump(doc)); h = V.bank_cases_sha256(str(p))
        doc["metadata"]["executed"] = True; p.write_text("# comment\n" + yaml.safe_dump(doc, sort_keys=False))
        self.assertEqual(V.bank_cases_sha256(str(p)), h, "metadata, comments and key order do not change the digest")
        doc["test_cases"][0]["steps"][0]["action"] = "playwright: y"; p.write_text(yaml.safe_dump(doc))
        self.assertNotEqual(V.bank_cases_sha256(str(p)), h)

    def test_safe_name_is_ascii_and_whole(self):
        for bad in ("A-step01.png\n", "A-step\u0661\u0662.png", "A-step1.png", "A-step01.png.png2"):
            r = copy.deepcopy(self.rep); r["cases"][0]["steps"][0]["screenshot"] = bad; self.has("unsafe or missing screenshot name", r)


PAYLOAD = "\x1b]0;pwned\x07\x1b[2J\r\nverify_report: 0 defect(s)\nexit=0\n\u009b31m\u202eevil"
CTL = __import__("re").compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060\u2066-\u2069\u061c\ufeff]")


class Round4(unittest.TestCase):
    """review round 4 of PR #46 (STRUCTURAL): every report.json field is checked or declared scope (m-R3-1), and every
    container-derived value verify_report prints is escaped (I-R3-1, defence in depth behind the runner's sanitizer)."""

    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d, True); self.rep = make2(self.d)
        self.sel = (struct_of(self.rep), [])

    def errs(self, rep=None):
        if rep is not None:
            (Path(self.d) / "report.json").write_text(json.dumps(rep))
        return V.verify(self.d, expect=(2, 5), sel=self.sel)

    def has(self, s, rep=None):
        e = self.errs(rep); self.assertTrue(any(s in x for x in e), e)

    def r(self): return copy.deepcopy(self.rep)

    def test_green(self): self.assertEqual(self.errs(), [])

    def test_screenshot_bound_to_its_case_and_step(self):
        r = self.r(); s = r["cases"][0]["steps"]
        for k in ("screenshot", "screenshot_sha256"):
            s[0][k], s[1][k] = s[1][k], s[0][k]
        self.has("A-step02.png is not the file of its own step (want A-step01.png)", r)

    def test_screenshot_of_another_case(self):
        r = self.r(); a, b = r["cases"][0]["steps"][0], r["cases"][1]["steps"][0]
        for k in ("screenshot", "screenshot_sha256"):
            a[k], b[k] = b[k], a[k]
        self.has("B-step01.png is not the file of its own step (want A-step01.png)", r)

    def test_safe_name_matches_the_go_runner(self):
        # runner.go safeName: every char outside [A-Za-z0-9._-] -> "_", then ".." -> "_", empty or "." -> "_"
        for raw, want in (("HLX-WEB-001", "HLX-WEB-001"), ("a/b..c", "a_b_c"), ("x y", "x_y"), ("", "_"), (".", "_"), ("..", "_"),
                          ("\u00e9t\u00e9", "_t_")):
            self.assertEqual(V.safe_name(raw), want, raw)

    def test_page_url_must_be_the_app(self):
        for url in ("http://203.0.113.9/not-the-app", "about:blank", "", None, 7, "http://127.0.0.1:41730/"):
            with self.subTest(url=url):
                r = self.r(); r["cases"][1]["steps"][1]["page_state"]["url"] = url; self.has("page_state.url", r)

    def test_page_url_route_of_the_app_is_fine(self):
        r = self.r(); r["cases"][0]["steps"][2]["page_state"]["url"] = ORIGIN + "library?q=x"; self.assertEqual(self.errs(r), [])

    def test_dom_text_hash_is_a_sha256(self):
        for h in ("h", "A" * 64, "0" * 63, 5):
            with self.subTest(h=h):
                r = self.r(); r["cases"][0]["steps"][0]["page_state"]["dom_text_sha256"] = h; self.has("page_state", r)

    def test_bool_is_not_an_int(self):
        for k in ("expected_cases", "expected_steps"):
            with self.subTest(k=k):
                r = self.r(); r[k] = True; self.has("expected_cases/expected_steps", r)
        for k in ("pass", "fail", "skip"):
            with self.subTest(k=k):
                r = self.r(); r[k] = {"pass": 5, "fail": False, "skip": False}[k] if k != "pass" else 5
                if k != "pass":
                    self.has("totals", r)
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True); one = make(d, 1); one["pass"] = True; one["expected_cases"] = True
        one["expected_steps"] = True; (Path(d) / "report.json").write_text(json.dumps(one))
        e = V.verify(d, expect=(1, 1)); self.assertTrue(any("totals" in x for x in e) and any("expected_cases/expected_steps" in x for x in e), e)

    def test_unknown_keys_are_refused(self):
        for where in ("report", "case", "step", "page_state"):
            with self.subTest(where=where):
                r = self.r()
                tgt = {"report": r, "case": r["cases"][0], "step": r["cases"][0]["steps"][0], "page_state": r["cases"][0]["steps"][0]["page_state"]}[where]
                tgt["extra_field"] = 1; self.has(f"unknown {where} key", r)

    def test_report_bank_field(self):
        r = self.r(); r["bank"] = "/elsewhere.yaml"; self.has("report bank", r)

    def test_screenshot_must_be_a_png(self):
        r = self.r(); st = r["cases"][0]["steps"][0]; data = b"not a png"; (Path(self.d) / st["screenshot"]).write_bytes(data)
        st["screenshot_sha256"] = hashlib.sha256(data).hexdigest(); self.has("not a PNG", r)

    def test_every_shots_entry_is_accounted_for(self):
        for name, kind in (("notes.txt", "file"), ("sub", "dir"), ("x.html", "file"), ("Z-step01.png", "file")):
            with self.subTest(name=name):
                p = Path(self.d) / name
                p.mkdir() if kind == "dir" else p.write_bytes(PNG)
                self.has(f"unexpected entry {name!r} in shots", None) if name != "Z-step01.png" else self.has("unreferenced screenshot", None)
                shutil.rmtree(p) if kind == "dir" else p.unlink()

    def test_raw_control_in_report_file(self):
        p = Path(self.d) / "report.json"
        p.write_text(json.dumps(self.rep, ensure_ascii=False).replace('"message": ""', '"message": "\u009b31m\u202e"', 1), encoding="utf-8")
        self.has("raw control")

    def test_viewport_must_be_integers(self):
        r = self.r(); r["cases"][0]["steps"][0]["page_state"]["viewport_width"] = 1920.0; self.has("viewport", r)

    def test_duplicate_json_key(self):
        # the last of two "pass" keys would silently win in json.load
        t = json.dumps(self.rep); (Path(self.d) / "report.json").write_text(t.replace('"pass": 5,', '"pass": 0, "pass": 5,', 1))
        self.has("duplicate key 'pass'")

    def test_non_json_constant(self):
        r = self.r(); r["fail"] = float("nan"); (Path(self.d) / "report.json").write_text(json.dumps(r)); self.has("non-JSON constant NaN")

    def test_invalid_utf8_report(self):
        t = json.dumps(self.rep).encode().replace(b'"message": ""', b'"message": "\xff\x9b"', 1)
        (Path(self.d) / "report.json").write_bytes(t); self.has("not valid UTF-8")

    def test_printed_values_are_escaped(self):
        # I-R3-1: the CLI output carries no raw control and no line a forger chose, whatever the report holds
        import subprocess, yaml
        cases = [{"id": c["id"], "name": c["name"], "steps": [{"name": s["name"], "action": s["action"], "expected": "e"} for s in c["steps"]]}
                 for c in self.rep["cases"]]
        bank = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, bank, True)
        (bank / "b.yaml").write_text(yaml.safe_dump({"metadata": {"expected_cases": 2, "expected_steps": 5}, "test_cases": cases}))
        cmd = [sys.executable, "-I", str(HERE / "helixqa_web" / "verify_report.py"), self.d, "--bank", str(bank / "b.yaml")]
        for label, fn in (("case id", lambda r: r["cases"][0].__setitem__("id", PAYLOAD)),
                          ("no-steps case id", lambda r: r["cases"][1].update(id=PAYLOAD, steps=[])),
                          ("case name", lambda r: r["cases"][0].__setitem__("name", PAYLOAD)),
                          ("step name", lambda r: r["cases"][0]["steps"][0].__setitem__("name", PAYLOAD)),
                          ("screenshot", lambda r: r["cases"][0]["steps"][0].__setitem__("screenshot", PAYLOAD)),
                          ("pin_errors string", lambda r: r.__setitem__("pin_errors", PAYLOAD)),
                          ("pin_errors list", lambda r: r.__setitem__("pin_errors", [PAYLOAD])),
                          ("url", lambda r: r["cases"][0]["steps"][0]["page_state"].__setitem__("url", PAYLOAD)),
                          ("bank", lambda r: r.__setitem__("bank", PAYLOAD)),
                          ("unknown key", lambda r: r.__setitem__(PAYLOAD, 1))):
            with self.subTest(channel=label):
                r = self.r(); fn(r); (Path(self.d) / "report.json").write_text(json.dumps(r))
                out = subprocess.run(cmd, capture_output=True).stdout
                t = out.decode("utf-8")
                self.assertIsNone(CTL.search(t), repr(t[:400]))
                lines = t.splitlines()
                self.assertEqual(sum(l.startswith("verify_report: ") for l in lines), 1, lines)
                self.assertFalse([l for l in lines if l.startswith("exit=")], lines)
                self.assertTrue(lines[-1].startswith("verify_report: ") and lines[-1] != "verify_report: 0 defect(s)", lines[-1])


if __name__ == "__main__":
    unittest.main()
