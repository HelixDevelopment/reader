# SPDX-License-Identifier: Apache-2.0
"""HRD-038 tests for tests/helixqa_web/verify_report.py (post-run report/evidence cross-check)."""
import copy, hashlib, json, os, shutil, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "helixqa_web"))
import verify_report as V  # noqa: E402


def make(d, n=2):
    steps = []
    for i in range(n):
        name = f"C1-step{i+1:02d}.png"
        data = f"png{i}".encode()
        (Path(d) / name).write_bytes(data)
        steps.append({"name": f"s{i}", "action": "playwright: x", "verdict": "PASS", "message": "ok", "attempts": 1, "screenshot": name,
                      "screenshot_sha256": hashlib.sha256(data).hexdigest(),
                      "page_state": {"url": "u", "viewport_width": 1920, "viewport_height": 937, "dom_text_sha256": "h"}})
    rep = {"bank": "b", "pass": n, "fail": 0, "skip": 0, "cases": [{"id": "C1", "name": "n", "verdict": "PASS", "steps": steps}], "expected_cases": 1, "expected_steps": n}
    (Path(d) / "report.json").write_text(json.dumps(rep))
    return rep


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
        self.rep["cases"][0]["steps"][1]["verdict"] = "FAIL"; self.rep["pass"], self.rep["fail"] = 1, 1; self.save(); self.has("FAIL")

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
        bank = self.bankfile([{"id": "C1", "platforms": ["web"], "steps": [st, st]}], pins=(1, 2))
        cmd = [sys.executable, "-I", str(HERE / "helixqa_web" / "verify_report.py"), self.d, "--bank", bank]
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        self.assertEqual(subprocess.run(cmd[:-2], capture_output=True).returncode, 2, "--bank is mandatory")
        self.assertEqual(subprocess.run(cmd[:3] + cmd[4:], capture_output=True).returncode, 2, "the shots dir is mandatory")
        shrunk = self.bankfile([{"id": "C1", "platforms": ["web"], "steps": [st, st, st]}], pins=(1, 3))
        self.assertEqual(subprocess.run(cmd[:-1] + [shrunk], capture_output=True).returncode, 1, "host bank 1/3 vs report 1/2")
        lying = self.bankfile([{"id": "C1", "platforms": ["web"], "steps": [st, st]}], pins=(1, 9))
        r = subprocess.run(cmd[:-1] + [lying], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1); self.assertIn("metadata pins", r.stdout)
        self.assertEqual(subprocess.run(cmd[:-1] + [bank + ".missing"], capture_output=True).returncode, 1)
        bad = Path(bank).with_name("bad.yaml"); bad.write_text("test_cases: [unclosed\n")
        r = subprocess.run(cmd[:-1] + [str(bad)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1); self.assertIn("host bank unreadable", r.stdout); self.assertNotIn("Traceback", r.stderr)
        (Path(self.d) / "C1-step01.png").write_bytes(b"evil")
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)

if __name__ == "__main__":
    unittest.main()
