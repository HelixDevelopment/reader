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
import hashlib, importlib.util, os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAKES = ROOT / "tests/helixqa_web/unit_fakes"
SCRATCH = Path(os.path.expanduser("~/.cache/claude-tmp"))
COPY = ["tools/isolation", "qa/isolation", "qa/helixqa/fixtures", "qa/helixqa/web_banks", "tests/helixqa_web"]
_spec = importlib.util.spec_from_file_location("hrd038_inject", FAKES / "inject.py")
INJ = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(INJ)
# review round 4 (I-R3-1): what may never reach a published file or the runner's stderr raw
RAW_CTL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060\u2066-\u2069\u061c\ufeff]")
MARKERS = ("verify_report: ", "exit=", "runner_sha256=", "verify_report_sha256=", "host_bank_sha256=", "host_bank_cases_sha256=",
           "report_sha256=", "proof_sha256=", "FAIL the container", "verify_report skipped")
HOST_NAMES = ("verify_report.txt", "container_proof.json", "container_stdout.txt", "container_stderr.txt")


def raw_control(b):
    """None when b is valid UTF-8 without a raw control character, else a short description."""
    try:
        t = b.decode("utf-8")
    except UnicodeDecodeError as e:
        return f"invalid UTF-8 ({e.reason})"
    m = RAW_CTL.search(t)
    return None if m is None else f"raw U+{ord(m.group()):04X} at {m.start()}"


def marker_counts(text):
    return {k: sum(l.startswith(k) for l in text.splitlines()) for k in MARKERS}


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
        for n in ("podman", "mkreport.py", "inject.py"):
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

    def run_bank(self, mode, iso=None, extra=(), env_extra=None, tag=None, binary=False):
        out = self.r / "evidence" / f"out-{tag or mode}"
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}", FAKELOG=str(self.log), FAKE_MODE=mode,
                   ISO_WORK=str(iso or self.iso), WEBRUNNER=str(self.base / "webrunner.bin"), PW_CACHE=str(self.iso / "pw"))
        for k in ("WEBDIR", "NO_AUTOEXIT_SHIM", "FAKE_PS_NAMES", "FAKE_CHANNEL", "FAKE_INSPECT_LABEL"):
            env.pop(k, None)
        env.update(env_extra or {})
        p = subprocess.run(["bash", str(self.runner), str(self.base / "server.bin"), str(out), *extra], env=env,
                           capture_output=True, text=not binary, timeout=180)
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

    # ---- review round 4 (STRUCTURAL): class "container-controlled bytes that reach a host file or the terminal" ----
    def test_container_bytes_never_reach_host_raw(self):
        # I-R3-1: ONE payload (OSC title, CSI erase, C1 CSI, RLO, NUL, CR, forged verdict / exit / stamp lines) through
        # EVERY container-controlled channel of the class matrix (unit_fakes/inject.py CHANNELS). Asserted for every run:
        # exit code; no raw control byte on the runner's stderr; for a published run no raw control byte in ANY non-PNG
        # file of $OUT, no forged marker line outside verify_report.txt, verify_report.txt carries each marker at most once
        # and ends with the host verdict, and the terminal shows exactly the markers verify_report.txt holds; for a tainted
        # run nothing host-written is published and no verdict reaches the terminal.
        for ch, (want_rc, how) in INJ.CHANNELS.items():
            with self.subTest(channel=ch):
                extra = {"FAKE_CHANNEL": ch}
                if ch == "proof_label":
                    extra["FAKE_INSPECT_LABEL"] = INJ.PAYLOAD.replace("\x00", "")   # argv cannot carry NUL
                p, out, files = self.run_bank("inject", env_extra=extra, tag=ch, binary=True)
                err = p.stderr
                self.assertEqual(p.returncode, want_rc, err.decode(errors="replace")[-2000:])
                self.assertIsNone(raw_control(err), f"runner stderr: {raw_control(err)}")
                terr = err.decode("utf-8")
                if how == "tainted":
                    self.assertIn("evidence is tainted", terr)
                    self.assertEqual({k: v for k, v in marker_counts(terr).items() if v}, {}, "no verdict may reach the terminal")
                    self.assertNotIn("container_proof.json", files)
                    if (out / "verify_report.txt").exists():
                        self.assertEqual((out / "verify_report.txt").read_bytes(), INJ.PAYLOAD.encode(), "only the container's own planted file")
                    continue
                for f in files:
                    if f.endswith(".png"):
                        continue          # binary image evidence: sha256 + signature only, never decoded as text (class matrix K5)
                    b = (out / f).read_bytes()
                    self.assertIsNone(raw_control(b), f"{f}: {raw_control(b)}")
                    if f != "verify_report.txt":
                        self.assertEqual({k: v for k, v in marker_counts(b.decode()).items() if v}, {}, f"forged marker line in {f}")
                v = (out / "verify_report.txt").read_text()
                vc = marker_counts(v)
                self.assertTrue(all(n <= 1 for n in vc.values()), vc)
                self.assertTrue(v.endswith(f"exit={want_rc}\n"), v[-300:])
                self.assertEqual(marker_counts(terr), vc, "the terminal shows exactly the host's own marker lines")
                for f in ("container_stdout.txt", "container_stderr.txt", "vite.log", "chrome.log"):
                    if f in files:
                        lines = (out / f).read_text().splitlines()
                        self.assertTrue(all(l.startswith("[container") for l in lines), (f, lines[:3]))

    def test_verify_output_is_sanitized_even_when_verify_report_prints_raw_bytes(self):
        # Review round 4: G4 (the runner's sanitize of verify.txt, to the published file AND to the terminal) must hold ON
        # ITS OWN, not only behind G6 (verify_report.py escaping what it prints). With the real verify_report no scenario
        # reaches G4 with raw bytes, so reviewer mutants RM3 / RM4 survived the injection table; this test breaks G6 in the
        # COPY (a stand-in verify_report.py that prints the class payload raw on stdout and stderr and exits 0) and asserts
        # that neither verify_report.txt nor the runner's stderr carries a raw control. Pinning test (passes on the
        # unmutated runner); its RED is RM3 / RM4 in tests/helixqa_web/mutate_run_web_bank.py.
        (self.r / "tests/helixqa_web/verify_report.py").write_text(
            "import sys\n"
            f"P = {INJ.PAYLOAD!r}\n"
            "sys.stdout.buffer.write(P.encode()); sys.stdout.flush()\n"
            "sys.stderr.buffer.write(P.encode()); sys.stderr.flush()\n"
            "sys.exit(0)\n")
        p, out, files = self.run_bank("ok", tag="rawverify", binary=True)
        self.assertEqual(p.returncode, 0, p.stderr.decode(errors="replace")[-2000:])
        self.assertIsNone(raw_control(p.stderr), f"runner stderr: {raw_control(p.stderr)}")
        self.assertIn("verify_report.txt", files)
        b = (out / "verify_report.txt").read_bytes()
        self.assertIsNone(raw_control(b), f"verify_report.txt: {raw_control(b)}")
        self.assertTrue(b.endswith(b"exit=0\n"), b[-200:])

    def test_container_text_files_are_published_prefixed(self):
        p, out, files = self.run_bank("ok")
        self.assertEqual(p.returncode, 0, p.stderr)
        for f in ("vite.log", "chrome.log"):
            self.assertEqual((out / f).read_text(), "[container] " + f.split(".")[0] + "\n", "container-written text is rewritten, prefixed")

    def test_bank_deleted_by_the_container_is_refused(self):
        # I-R3-3 / reviewer A7: the full report re-verifies, but the mounted bank copy is gone after the run
        p, out, _ = self.run_bank("bankrm")
        self.assertEqual(p.returncode, 1, p.stderr)
        v = (out / "verify_report.txt").read_text()
        self.assertIn("FAIL the container changed or removed its bank copy", v)
        self.assertIn(", mounted missing)", v)

    def test_file_outside_the_publish_allow_list_is_refused(self):
        # I-R3-2 / reviewer A8: a container-authored .html would run its script in the operator's host browser; and a
        # dot-named agent control file (deny table, refused even without --allow)
        for mode, name in (("htmldrop", "evil.html"), ("dotctl", ".claude/settings.json")):
            with self.subTest(mode=mode):
                p, out, files = self.run_bank(mode)
                self.assertEqual(p.returncode, 1, p.stderr)
                self.assertIn("evidence is tainted", p.stderr)
                self.assertNotIn("verify_report.txt", files)
                self.assertNotIn("container_proof.json", files)

    def test_other_hrdiso_container_is_refused(self):
        # I-R3-4: a DIFFERENT hrdiso-* container is running; the fake honours --filter, so a check narrowed to this
        # runner's own name would miss it
        p, _, _ = self.run_bank("ok", env_extra={"FAKE_PS_NAMES": "web-dev hrdiso-hrd099-other"}, tag="other")
        self.assertEqual(p.returncode, 75, p.stderr)
        self.assertIn("one at a time", p.stderr)
        self.assertFalse([c for c in self.calls() if c.startswith("fake-podman sub=run ")])

    def test_non_hrdiso_container_is_ignored(self):
        # golden-FALSE (11.4.201(1)): containers of other projects never block this runner
        p, _, _ = self.run_bank("ok", env_extra={"FAKE_PS_NAMES": "web-dev postgres-1 hrd038"}, tag="foreign")
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_output_layout_outside_shots_is_refused(self):
        # m-R3-1 / reviewer A3: an image outside shots/, a directory inside shots/, a directory other than shots/, a text
        # file inside shots/
        for mode in ("subpng", "outpng", "outdir", "shotstxt"):
            with self.subTest(mode=mode):
                p, out, files = self.run_bank(mode)
                self.assertEqual(p.returncode, 1, p.stderr)
                self.assertIn("evidence is tainted", p.stderr)
                self.assertNotIn("verify_report.txt", files)

    def test_screenshots_exchanged_between_steps_are_refused(self):
        # m-R3-1 / reviewer A1: each PNG cited once and every sha256 matches, but step 1 cites step 2's file
        p, out, _ = self.run_bank("shotswap")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("is not the file of its own step", (out / "verify_report.txt").read_text())

    def test_page_url_off_the_app_is_refused(self):
        # m-R3-1 / reviewer A2
        p, out, _ = self.run_bank("urloff")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("page_state.url", (out / "verify_report.txt").read_text())

    def test_json_true_is_not_a_pin(self):
        # m-R3-1 / reviewer A4: for a 1-case / 1-step bank, true == 1 in Python; the control (same bank, honest report) passes
        import yaml
        d = yaml.safe_load((self.r / "qa/helixqa/web_banks/helix-web.yaml").read_text())
        c = [c for c in d["test_cases"] if not c.get("platforms") or "web" in c["platforms"]][0]
        c["steps"] = c["steps"][:1]; d["test_cases"] = [c]; d["metadata"].update(expected_cases=1, expected_steps=1)
        bank = self.base / "bank1.yaml"; bank.write_text(yaml.safe_dump(d))
        p, _, _ = self.run_bank("ok", extra=(str(bank),), tag="bank1-ok")
        self.assertEqual(p.returncode, 0, p.stderr)
        p, out, _ = self.run_bank("boolpins", extra=(str(bank),))
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("expected_cases/expected_steps", (out / "verify_report.txt").read_text())


if __name__ == "__main__":
    unittest.main()
