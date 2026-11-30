# SPDX-License-Identifier: Apache-2.0
"""HRD-038 tests for tests/helixqa_web/verify_report.py (post-run report/evidence cross-check)."""
import copy, hashlib, json, os, sys, tempfile, unittest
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
    def setUp(self): self.d = tempfile.mkdtemp(); self.rep = make(self.d)

    def save(self): (Path(self.d) / "report.json").write_text(json.dumps(self.rep))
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
        make(self.d); self.rep = json.load(open(Path(self.d) / "report.json")); self.rep["expected_steps"] = 3; self.save(); self.has("pinned 3")
        make(self.d); self.rep = json.load(open(Path(self.d) / "report.json")); self.rep["expected_cases"] = 2; self.save(); self.has("pinned 2")

    def test_attempts_page_state_and_viewport(self):
        self.rep["cases"][0]["steps"][0]["attempts"] = 0; self.save(); self.has("attempts")
        make(self.d); self.rep = json.load(open(Path(self.d) / "report.json")); del self.rep["cases"][0]["steps"][0]["page_state"]; self.save(); self.has("page_state")
        make(self.d); self.rep = json.load(open(Path(self.d) / "report.json")); self.rep["cases"][0]["steps"][0]["page_state"]["viewport_height"] = 757; self.save(); self.has("viewport")

    def test_bool_attempts_rejected(self):
        self.rep["cases"][0]["steps"][0]["attempts"] = True; self.save(); self.has("attempts")

    def test_duplicate_case_ids(self):
        c = copy.deepcopy(self.rep["cases"][0]); self.rep["cases"].append(c); self.save(); self.has("duplicate case ids")

    def test_pin_errors_in_report(self): self.rep["pin_errors"] = ["x"]; self.save(); self.has("pin_errors")

    def test_no_cases(self): self.rep["cases"] = []; self.save(); self.has("no cases")

    def test_cli_exit_codes(self):
        import subprocess
        cmd = [sys.executable, "-I", str(HERE / "helixqa_web" / "verify_report.py"), self.d]
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        (Path(self.d) / "C1-step01.png").write_bytes(b"evil")
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)
        self.assertEqual(subprocess.run(cmd[:-1], capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
