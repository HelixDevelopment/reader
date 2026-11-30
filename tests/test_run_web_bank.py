# SPDX-License-Identifier: Apache-2.0
"""HRD-038: executing tests of tests/helixqa_web/run_web_bank.sh (review round 1 of PR #46, finding I2).

UNIT-CLASS (§11.4.289(C)(1)). The REAL runner script and the REAL tools/isolation/run_container.sh, bindcheck.py,
safe_io.py, sanitize.py and verify_report.py run in a throw-away copy of the repository. Two doubles stand in for
the host services:
- tests/helixqa_web/unit_fakes/podman is first on PATH and starts nothing.
- unit_fakes/start_server_stub.sh replaces start_server.sh in the copy.
No container, browser, server or display is ever started. A green result here proves the script's CONTROL FLOW
(exit codes, published files, refusals); it never proves a live run.

The scratch space lives under ~/.cache/claude-tmp. run_container's bindcheck admits ISO_WORK only below that root
(or below ~/.cache/helix-iso), and only outside any git checkout. $HOME is never reassigned.
"""
import os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAKES = ROOT / "tests/helixqa_web/unit_fakes"
SCRATCH = Path(os.path.expanduser("~/.cache/claude-tmp"))
COPY = ["tools/isolation", "qa/isolation", "qa/helixqa/fixtures", "qa/helixqa/web_banks",
        "tests/helixqa_web/run_web_bank.sh", "tests/helixqa_web/inside_web_bank.sh", "tests/helixqa_web/verify_report.py"]


class RunWebBank(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.base = Path(tempfile.mkdtemp(prefix="hrd038-unit-", dir=SCRATCH))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.r = self.base / "r"
        for rel in COPY:
            src, dst = ROOT / rel, self.r / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                shutil.copy2(src, dst)
        shutil.copy2(FAKES / "start_server_stub.sh", self.r / "tools/isolation/start_server.sh")
        (self.r / "clients/web").mkdir(parents=True)
        (self.r / "clients/web/README.txt").write_text("unit-class placeholder: the fake podman never reads the client\n")
        (self.r / "evidence").mkdir()
        self.bin = self.base / "fakebin"
        self.bin.mkdir()
        for n in ("podman", "mkreport.py"):
            shutil.copy2(FAKES / n, self.bin / n)
        self.iso = self.base / "iso"
        (self.iso / "pw").mkdir(parents=True)
        (self.base / "server.bin").write_bytes(b"not a server\n")
        (self.base / "webrunner.bin").write_bytes(b"not a webrunner\n")
        self.log = self.base / "podman.log"
        self.runner = self.r / "tests/helixqa_web/run_web_bank.sh"

    def run_bank(self, mode, iso=None, extra=()):
        out = self.r / "evidence" / f"out-{mode}"
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}", FAKELOG=str(self.log), FAKE_MODE=mode,
                   ISO_WORK=str(iso or self.iso), WEBRUNNER=str(self.base / "webrunner.bin"), PW_CACHE=str(self.iso / "pw"))
        for k in ("WEBDIR", "NO_AUTOEXIT_SHIM"):
            env.pop(k, None)
        p = subprocess.run(["bash", str(self.runner), str(self.base / "server.bin"), str(out), *extra], env=env,
                           capture_output=True, text=True, timeout=180)
        files = sorted(str(f.relative_to(out)) for f in out.rglob("*") if f.is_file()) if out.is_dir() else []
        return p, out, files

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_ok_run_exits_0_and_publishes_the_evidence(self):
        p, out, files = self.run_bank("ok")
        self.assertEqual(p.returncode, 0, p.stderr)
        for f in ("container_stdout.txt", "container_proof.json", "verify_report.txt", "shots/report.json", "shots/HLX-WEB-002-step05.png"):
            self.assertIn(f, files)
        self.assertEqual(sum(f.endswith(".png") for f in files), 17)
        v = (out / "verify_report.txt").read_text()
        self.assertIn("verify_report: 0 defect(s)", v)
        self.assertIn("exit=0", v)
        runs = [c for c in self.calls() if c.startswith("fake-podman sub=run ")]
        self.assertEqual(len(runs), 1, "exactly one container run")
        self.assertIn("--name hrdiso-hrd038 --network none", runs[0])
        self.assertIn("stub-start", " ".join(self.calls()))
        self.assertIn("MODE=hq", " ".join(self.calls()))
        self.assertTrue(any(c.startswith("stub-stop") for c in self.calls()), "the server is stopped on exit")

    def test_container_failure_propagates_and_skips_verify(self):
        p, out, _ = self.run_bank("fail3")
        self.assertEqual(p.returncode, 3, p.stderr)
        self.assertIn("verify_report skipped: container run failed (exit 3)", (out / "verify_report.txt").read_text())

    def test_missing_report_fails(self):
        p, out, _ = self.run_bank("noreport")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("report.json missing", (out / "verify_report.txt").read_text())

    def test_symlink_in_output_is_refused_and_nothing_published(self):
        p, out, files = self.run_bank("symlink")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("evidence is tainted", p.stderr)
        self.assertNotIn("verify_report.txt", files)
        self.assertNotIn("container_proof.json", files)

    def test_truncated_report_is_refused_by_host_pins(self):
        p, out, _ = self.run_bank("shrunk")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("!= host bank 2 / 17", (out / "verify_report.txt").read_text())

    def test_one_screenshot_for_all_steps_is_refused(self):
        p, out, _ = self.run_bank("sharedshot")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("cited by more than one step", (out / "verify_report.txt").read_text())

    def test_zero_step_case_is_refused(self):
        p, out, _ = self.run_bank("zerostep")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("HLX-WEB-002 has no steps", (out / "verify_report.txt").read_text())

    def test_missing_image_propagates(self):
        p, out, _ = self.run_bank("noimage")
        self.assertEqual(p.returncode, 66, p.stderr)
        self.assertFalse([c for c in self.calls() if c.startswith("fake-podman sub=run ")])

    def test_bad_iso_work_is_refused_before_any_delete(self):
        # ISO_WORK = the repository copy itself: refused (exit 64) and the existing child is NOT removed
        sentinel = self.r / "hrd038/keep.txt"
        sentinel.parent.mkdir()
        sentinel.write_text("must survive\n")
        p, _, _ = self.run_bank("ok", iso=self.r)
        self.assertEqual(p.returncode, 64, p.stderr)
        self.assertTrue(sentinel.exists(), "the runner deleted below an ISO_WORK it should have refused")
        self.assertFalse(self.calls(), "nothing may run after the refusal")
        # a non-canonical ISO_WORK is refused the same way
        p, _, _ = self.run_bank("ok", iso=Path(f"{self.iso}/../iso"))
        self.assertEqual(p.returncode, 64, p.stderr)


if __name__ == "__main__":
    unittest.main()
