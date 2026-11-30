# SPDX-License-Identifier: Apache-2.0
"""HRD-038: executing tests of tests/helixqa_web/run_web_bank.sh (review round 1 of PR #46, finding I2).

UNIT-CLASS (§11.4.289(C)(1)). The REAL runner script and the REAL tools/isolation/run_container.sh, bindcheck.py,
safe_io.py, sanitize.py and verify_report.py run in a throw-away copy of the repository. Two doubles stand in for
the host services:
- tests/helixqa_web/unit_fakes/podman is first on PATH and starts nothing.
- unit_fakes/start_server_stub.sh replaces start_server.sh in the copy.
No container, browser, server or display is ever started. A green result here proves the script's CONTROL FLOW
(exit codes, published files, refusals); it never proves a live run.
The fake reads the bank through the /work/banks mount and builds the report from it, as the real webrunner does.

The scratch space lives under ~/.cache/claude-tmp. run_container's bindcheck admits ISO_WORK only below that root
(or below ~/.cache/helix-iso), and only outside any git checkout. $HOME is never reassigned.
"""
import hashlib, os, shutil, subprocess, tempfile, unittest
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

    def patch_sanitize_to_fail(self):
        """UNIT-CLASS test patch of the COPY's sanitize.py CLI: exit 7 when the input holds SANITIZE-FAIL-TRIGGER (only the
        fake's stdout does); the library functions and every other input are unchanged."""
        p = self.r / "tools/isolation/sanitize.py"
        s = p.read_text()
        guard = 'if __name__ == "__main__":\n'
        self.assertEqual(s.count(guard), 1)
        p.write_text(s.replace(guard, 'if __name__ == "__main__":  # unit-test patch (FAKE_SANITIZE_FAIL)\n'
                                       '    import io\n    _d = sys.stdin.buffer.read(); sys.stdin = io.TextIOWrapper(io.BytesIO(_d)); main(sys.argv)\n'
                                       '    sys.exit(7 if b"SANITIZE-FAIL-TRIGGER" in _d else 0)\n' + guard))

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
        self.assertTrue(v.endswith("verify_report: 0 defect(s)\nexit=0\n"), v)
        bank_sha = hashlib.sha256((self.r / "qa/helixqa/web_banks/helix-web.yaml").read_bytes()).hexdigest()
        stamps = dict(l.split("=", 1) for l in v.splitlines() if l.split("=", 1)[0].endswith("_sha256"))
        self.assertEqual(stamps["runner_sha256"], hashlib.sha256(self.runner.read_bytes()).hexdigest())
        self.assertEqual(stamps["verify_report_sha256"], hashlib.sha256((self.runner.parent / "verify_report.py").read_bytes()).hexdigest())
        self.assertEqual(stamps["host_bank_sha256"], bank_sha)
        self.assertEqual(stamps["report_sha256"], hashlib.sha256((out / "shots/report.json").read_bytes()).hexdigest())
        self.assertEqual(stamps["proof_sha256"], hashlib.sha256((out / "container_proof.json").read_bytes()).hexdigest())
        self.assertIn("host_bank_cases_sha256", stamps)
        # the container read the bank through a READ-ONLY mount of a copy equal to the host bank (I4 / N6 / N7)
        self.assertIn(f"fake-podman bank mount=ro sha256={bank_sha}", self.calls())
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

    def test_structure_differing_from_the_bank_is_refused(self):
        # review round 2, m-R2-1: totals 2 / 17 unchanged, structure wrong; each passed with exit 0 at round-2 head
        for mode, line in (("ids_swapped", "report case ids ['HLX-WEB-002', 'HLX-WEB-001'] != host bank selection"),
                           ("foreign_ids", "report case ids ['X', 'Y'] != host bank selection"),
                           ("redistrib_16_1", "case HLX-WEB-001 has 16 steps != host bank 12"),
                           ("order_rev", "report case ids ['HLX-WEB-002', 'HLX-WEB-001'] != host bank selection")):
            with self.subTest(mode=mode):
                p, out, _ = self.run_bank(mode)
                self.assertEqual(p.returncode, 1, p.stderr)
                self.assertIn(line, (out / "verify_report.txt").read_text())

    def test_bank_mount_is_read_only_and_verify_uses_the_host_copy(self):
        # review round 2, I4 / N6: the container rewrites the bank when it can and writes a 1/1 report matching that rewrite
        p, out, _ = self.run_bank("rwbank")
        self.assertEqual(p.returncode, 1, p.stderr)
        v = (out / "verify_report.txt").read_text()
        self.assertIn("!= host bank 2 / 17", v)
        self.assertNotIn("changed or removed its bank copy", v, "a read-only mount leaves the bank unchanged")
        self.assertTrue(any(c.startswith("fake-podman bank mount=ro ") for c in self.calls()), self.calls())

    def test_bank_changed_by_the_container_is_refused(self):
        # the mounted copy changes anyway (simulated escape): the sha check refuses the run, and verify still reads the
        # host-only copy, so the 1/1 report does not pass against the rewritten bank
        p, out, _ = self.run_bank("bankescape")
        self.assertEqual(p.returncode, 1, p.stderr)
        v = (out / "verify_report.txt").read_text()
        self.assertIn("FAIL the container changed or removed its bank copy", v)
        self.assertIn("report case ids ['HLX-WEB-001'] != host bank selection ['HLX-WEB-001', 'HLX-WEB-002']", v)
        self.assertTrue(v.endswith("exit=1\n"), v)

    def test_bank_touched_by_the_container_fails_even_when_verify_passes(self):
        # the report is complete and matches the host-only copy, so verify_report passes; the mounted copy was changed
        # anyway (simulated escape) and that alone must fail the run (review round 3, own mutant R6)
        p, out, _ = self.run_bank("banktouch")
        self.assertEqual(p.returncode, 1, p.stderr)
        v = (out / "verify_report.txt").read_text()
        self.assertIn("FAIL the container changed or removed its bank copy", v)
        self.assertIn("verify_report: 0 defect(s)\n", v)
        self.assertTrue(v.endswith("exit=1\n"), v)

    def test_running_hrdiso_container_is_refused(self):
        # review round 2, N8: one hrdiso-* container at a time
        p, _, _ = self.run_bank("busy")
        self.assertEqual(p.returncode, 75, p.stderr)
        self.assertIn("one at a time", p.stderr)
        self.assertFalse([c for c in self.calls() if c.startswith("fake-podman sub=run ")])

    def test_container_stdout_is_published_sanitized(self):
        # review round 2, N9: escape sequences and a forged host verdict line on the container's stdout
        p, out, _ = self.run_bank("dirtyout")
        self.assertEqual(p.returncode, 0, p.stderr)
        raw = (out / "container_stdout.txt").read_bytes()
        for b in (b"\x1b", b"\x07", b"\r"):
            self.assertNotIn(b, raw)
        lines = raw.decode().splitlines()
        self.assertTrue(lines and all(l.startswith("[container] ") for l in lines), lines)
        self.assertIn("[container] verify_report: 0 defect(s)", lines)

    def test_failing_sanitize_stops_the_run(self):
        # review round 2, N1: a failing first stage of `$SAN ... | $SIO put ...` must not be masked by the successful put
        self.patch_sanitize_to_fail()
        p, out, files = self.run_bank("sanfail")
        self.assertEqual(p.returncode, 7, p.stderr)
        self.assertNotIn("verify_report.txt", files)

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
