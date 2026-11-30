# SPDX-License-Identifier: Apache-2.0
"""HRD-039 tests for scripts/vision_verify.py.

EVIDENCE CLASS: UNIT-CLASS (constitution §11.4.289(C)). The real script is driven through its real CLI, but the model
endpoint is a loopback fixture HTTP server and llmctl is a shell stub. No model runs; nothing here is live Vision evidence.
Every temporary directory a test creates is removed by its own cleanup."""
import base64, hashlib, json, os, shutil, stat, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "vision_verify.py"
PNG_LIB, PNG_SET = b"\x89PNG-library", b"\x89PNG-settings"
LIB_TEXT = "Helix Reader\nLibrary\nhq-comic\nhq-novel\nhq-mixed\nhq-notes"
ANSWERS = {  # what an HONEST model would transcribe per picture
    hashlib.sha256(PNG_LIB).hexdigest(): LIB_TEXT,
    hashlib.sha256(PNG_SET).hexdigest(): "Server settings\nUsername (optional)\nSave",
}
# blind: answer the library text for every picture; models_status: HTTP status of /v1/models;
# post: ok | 500-on-2nd | null-content | empty-set | nondet
S = {}
G1 = {"id": "G-LIB", "image": "lib.png", "role": "golden", "must_contain": ["Library", "hq-comic"], "must_not_contain": ["Server settings"]}
G2 = {"id": "G-SET", "image": "set.png", "role": "golden", "must_contain": ["Server settings"], "must_not_contain": ["hq-comic"]}
BC = {"image": "set.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"]}  # a blind model answers the same thing for every picture


def reset():
    S.clear(); S.update(blind=False, served="fake-vision", models_status=200, post="ok", n=0, bodies=[])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, obj):
        out = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)

    def do_GET(self):
        if S["models_status"] != 200:
            return self._send(S["models_status"], {"error": "models refused"})
        self._send(200, {"data": [{"id": S["served"]}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        S["n"] += 1; S["bodies"].append({k: body.get(k) for k in ("temperature", "seed", "top_k")})
        if (body.get("temperature"), body.get("seed"), body.get("top_k")) != (0, 1, 1):
            return self._send(400, {"error": "non-deterministic sampling requested"})
        if S["post"] == "500-on-2nd" and S["n"] >= 2:
            return self._send(500, {"error": "boom"})
        if S["post"] == "null-content":
            return self._send(200, {"model": "fake-vision", "choices": [{"message": {"content": None}}]})
        raw = base64.b64decode(body["messages"][0]["content"][1]["image_url"]["url"].split(",", 1)[1])
        ans = ANSWERS[hashlib.sha256(PNG_LIB if S["blind"] else raw).hexdigest()]
        if S["post"] == "empty-set" and raw == PNG_SET:
            ans = ""
        if S["post"] == "nondet":
            ans += f"\nnoise-{S['n']}"
        self._send(200, {"model": "fake-vision", "choices": [{"message": {"content": ans}}]})


sys.path.insert(0, str(ROOT / "scripts"))
import vision_verify as V  # noqa: E402


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def setUp(self):
        reset()
        self.d = Path(tempfile.mkdtemp(prefix="vv-test-"))
        self.addCleanup(self._rm)
        (self.d / "lib.png").write_bytes(PNG_LIB); (self.d / "set.png").write_bytes(PNG_SET)
        self.out = self.d / "o"
        self.manifest = self.d / "m.json"
        self.write_manifest([
            G1, G2,
            {"image": "set.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library", "hq-comic"], "must_not_contain": []},
            {"image": "lib.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"], "must_not_contain": ["hq-comic"]}])

    def _rm(self):
        d = str(self.d)
        assert d.startswith(tempfile.gettempdir()) and os.path.basename(d).startswith("vv-test-"), d  # only the dir this test made
        shutil.rmtree(d)

    def write_manifest(self, cases):
        self.manifest.write_text(json.dumps({"cases": cases}))

    def llmctl(self, rc=0, prof="vision", endpoint_rc=0, path_name=None):
        """Stub: answers only for profile `prof`; require-validated exits rc; endpoint prints the URL and exits endpoint_rc."""
        p = self.d / (path_name or f"llmctl-{prof}-{rc}-{endpoint_rc}")
        p.write_text(f'#!/bin/sh\n'
                     f'[ "$1" = require-validated ] && [ "$2" = "{prof}" ] && exit {rc}\n'
                     f'[ "$1" = require-validated ] && echo "not validated: $2" >&2 && exit 5\n'
                     f'[ "$1" = endpoint ] && [ "$2" = "{prof}" ] && echo {self.url} && exit {endpoint_rc}\n'
                     f'[ "$1" = endpoint ] && echo "no endpoint: $2" >&2 && exit 7\nexit 9\n')
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
        return str(p)

    def run_v(self, rc=0, extra=(), llbin=None, out=None, env_extra=None):
        env = dict(os.environ, LLMCTL_BIN=llbin or self.llmctl(rc), **(env_extra or {}))
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--manifest", str(self.manifest), "--shots", str(self.d),
                               "--out", str(out or self.out), *extra], capture_output=True, text=True, env=env, timeout=120)

    def verdict(self, name, out=None):
        with open((out or self.out) / name) as f:
            return json.load(f)

    def assert_sums_valid(self, out=None):
        out = out or self.out
        lines = (out / "VISION_SHA256SUMS").read_text().splitlines()
        self.assertTrue(lines)
        for ln in lines:
            h, rel = ln.split("  ", 1)
            self.assertEqual(h, hashlib.sha256((out / rel).read_bytes()).hexdigest(), rel)
        if shutil.which("sha256sum"):
            r = subprocess.run(["sha256sum", "-c", "VISION_SHA256SUMS"], cwd=out, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return lines

    def assert_undetermined(self, r, out=None, reason=None):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("vision_verify: UNDETERMINED - ", r.stderr)
        if reason:  # the specific class is named, not swallowed by the catch-all "unexpected" handler
            self.assertIn(reason, r.stderr); self.assertNotIn("unexpected", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertNotIn("PASS", r.stdout)
        self.assertFalse(((out or self.out) / "VISION_SHA256SUMS").exists())

    # ---------------------------------------------------------------- determined outcomes

    def test_green_golden_pass_and_bad_control_rejected(self):
        r = self.run_v()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("REJECTED-AS-EXPECTED", r.stdout)
        v = self.verdict("lib.png.golden.vision.json")
        self.assertEqual(v["verdict"], "PASS")
        self.assertEqual(v["image_sha256"], hashlib.sha256(PNG_LIB).hexdigest())
        lines = self.assert_sums_valid()
        names = [ln.split("  ", 1)[1] for ln in lines]
        self.assertIn("lib.png.golden.vision.json", names)
        self.assertIn(os.path.join("..", "lib.png"), names)  # the judged PNG itself, relative to --out
        self.assertTrue(S["bodies"] and all(b == {"temperature": 0, "seed": 1, "top_k": 1} for b in S["bodies"]))

    def test_unvalidated_model_refused_and_writes_no_verdict(self):
        r = self.run_v(rc=1)
        self.assertEqual(r.returncode, 3)
        self.assertIn("REFUSED", r.stderr)
        self.assertFalse(self.out.exists())

    def test_blind_model_accepting_wrong_screen_fails_the_run(self):
        S["blind"] = True
        r = self.run_v()
        self.assertEqual(r.returncode, 1)
        self.assertIn("ACCEPTED-WRONG-SCREEN", r.stdout)

    def test_wrong_golden_fails(self):
        # the golden is the only defect: its control (library judged with settings text) is correctly rejected
        self.write_manifest([{"id": "G-SET", "image": "set.png", "role": "golden", "must_contain": ["hq-comic"]},
                             {"image": "lib.png", "role": "bad-control", "control_of": "G-SET", "must_contain": ["Server settings"]}])
        r = self.run_v()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FAIL                   golden       set.png", r.stdout)
        self.assertIn("REJECTED-AS-EXPECTED   bad-control  lib.png", r.stdout)
        self.assertIn("1 defect(s)", r.stdout)

    def test_forbidden_text_fails(self):
        self.write_manifest([{"id": "G-LIB", "image": "lib.png", "role": "golden", "must_contain": ["Library"], "must_not_contain": ["hq-novel"]}, BC])
        self.assertEqual(self.run_v().returncode, 1)

    def test_explicit_endpoint_different_from_llmctl_is_refused(self):
        r = self.run_v(extra=("--endpoint", "http://127.0.0.1:1"))
        self.assertEqual(r.returncode, 3); self.assertIn("not the validated endpoint", r.stderr)
        self.assertFalse(self.out.exists())

    def test_explicit_endpoint_equal_to_llmctl_is_accepted(self):
        self.assertEqual(self.run_v(extra=("--endpoint", self.url + "/")).returncode, 0)

    def test_endpoint_is_asked_for_the_validated_profile(self):
        # the stub only answers for profile "other": the endpoint must be requested for the same profile that was validated
        r = self.run_v(extra=("--profile", "other"), llbin=self.llmctl(prof="other"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.verdict("lib.png.golden.vision.json")["profile"], "other")
        r = self.run_v(extra=("--profile", "other"), llbin=self.llmctl(prof="vision"), out=self.d / "o2")
        self.assertEqual(r.returncode, 3); self.assertFalse((self.d / "o2").exists())

    def test_endpoint_command_failure_is_refused_even_if_it_prints_a_url(self):
        r = self.run_v(llbin=self.llmctl(endpoint_rc=1))
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr); self.assertIn("no endpoint", r.stderr)
        self.assertFalse(self.out.exists())

    def test_models_endpoint_refusal_is_refused(self):
        S["models_status"] = 500
        r = self.run_v()
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr); self.assertIn("/v1/models", r.stderr)
        self.assertFalse(self.out.exists())
        self.assertEqual(S["n"], 0)

    def test_model_mismatch_is_a_failure_and_recorded(self):
        S["served"] = "other-model"
        r = self.run_v(); self.assertEqual(r.returncode, 1); self.assertIn("FAIL-MODEL-MISMATCH", r.stdout)

    def test_verdict_records_endpoint_models_run_and_provenance_gaps(self):
        self.run_v()
        v = self.verdict("lib.png.golden.vision.json")
        self.assertEqual((v["endpoint"], v["served_model"], v["model"], v["match"]), (self.url, "fake-vision", "fake-vision", "substring"))
        self.assertRegex(v["run_id"], r"^[0-9a-f]{32}$")
        self.assertRegex(v["started_utc"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertIn("--manifest", v["argv"])
        self.assertEqual(v["sampling"], {"temperature": 0, "seed": 1, "top_k": 1})
        self.assertTrue(v["provenance_gaps"])
        self.assertTrue(all(v[k] is None for k in v["provenance_gaps"]))
        self.assertEqual(self.verdict("set.png.bad-control.vision.json")["run_id"], v["run_id"])

    def test_each_run_gets_a_new_run_id(self):
        self.run_v(); a = self.verdict("lib.png.golden.vision.json")["run_id"]
        self.run_v(); b = self.verdict("lib.png.golden.vision.json")["run_id"]
        self.assertNotEqual(a, b)

    def test_manifest_without_cases_golden_or_bad_control_is_rejected(self):
        for cases in ([], [G1], [BC]):
            self.write_manifest(cases)
            r = self.run_v(); self.assertEqual(r.returncode, 4, cases); self.assertIn("BAD MANIFEST", r.stderr)
        self.write_manifest([G1, BC]); self.assertEqual(self.run_v().returncode, 0)

    def test_token_match_distinguishes_similar_titles(self):
        k = hashlib.sha256(PNG_LIB).hexdigest()
        ANSWERS[k] += "\nhq-novel2"
        try:
            only = {"id": "G-LIB", "image": "lib.png", "role": "golden", "must_contain": ["Library"], "must_not_contain": ["hq-novel"], "match": "token"}
            # the library really lists hq-novel AND hq-novel2: a golden forbidding hq-novel must FAIL in both modes here...
            self.write_manifest([only, BC]); self.assertEqual(self.run_v().returncode, 1)
            # ...but when only hq-novel2 is present, token mode must not confuse it with hq-novel
            ANSWERS[k] = "Library\nhq-novel2"
            self.write_manifest([only, BC]); self.assertEqual(self.run_v().returncode, 0)
            self.write_manifest([dict(only, match="substring"), BC]); self.assertEqual(self.run_v().returncode, 1)
        finally:
            ANSWERS[k] = LIB_TEXT

    def test_substring_match_is_case_insensitive(self):
        self.write_manifest([dict(G1, must_contain=["LIBRARY", "HQ-COMIC"]), BC])
        self.assertEqual(self.run_v().returncode, 0)

    def test_manifest_rules(self):
        cm = V.check_manifest
        self.assertEqual(cm([G1, BC]), [])
        self.assertTrue(any("empty must_contain" in e for e in cm([dict(G1, must_contain=[]), BC])))
        self.assertTrue(any("empty must_contain" in e for e in cm([{k: v for k, v in G1.items() if k != "must_contain"}, BC])))
        self.assertTrue(any("no id" in e for e in cm([{k: v for k, v in G1.items() if k != "id"}, BC])))
        self.assertTrue(any("duplicate golden id" in e for e in cm([G1, dict(G1, image="x.png"), BC])))
        self.assertTrue(any("duplicate (image, role)" in e for e in cm([G1, G1, BC])))
        self.assertTrue(any("duplicate (image, role)" in e for e in cm([G1, BC, dict(BC, control_of="G-LIB")])))
        self.assertTrue(any("is not a golden id" in e for e in cm([G1, dict(BC, control_of="nope")])))
        self.assertTrue(any("is not a golden id" in e for e in cm([G1, {k: v for k, v in BC.items() if k != "control_of"}])))
        self.assertTrue(any("no expectations" in e for e in cm([G1, {"image": "s.png", "role": "bad-control", "control_of": "G-LIB"}])))
        self.assertTrue(any("unknown role" in e for e in cm([G1, BC, dict(BC, image="z.png", role="maybe")])))
        self.assertTrue(any("unknown match" in e for e in cm([dict(G1, match="regex"), BC])))
        self.assertTrue(any("has no image" in e for e in cm([{k: v for k, v in G1.items() if k != "image"}, BC])))
        for bad in ("/etc/passwd", "../lib.png", "sub/../../x.png", "", "~/x.png"):
            self.assertTrue(any("not a relative path" in e or "has no image" in e for e in cm([dict(G1, image=bad), BC])), bad)
        self.assertEqual(cm([dict(G1, image="sub/lib.png"), BC]), [])
        self.assertTrue(any("non-empty strings" in e for e in cm([dict(G1, must_contain=["Library", ""]), BC])))

    def test_case_without_image_and_unsafe_paths_are_bad_manifest_before_any_call(self):
        for case in ({k: v for k, v in G1.items() if k != "image"}, dict(G1, image="../lib.png"), dict(G1, image=str(self.d / "lib.png"))):
            self.write_manifest([case, BC])
            r = self.run_v()
            self.assertEqual(r.returncode, 4, (case, r.stderr)); self.assertIn("BAD MANIFEST", r.stderr)
        self.assertEqual(S["n"], 0)

    def test_vacuous_control_is_a_defect(self):
        vac = {"image": "set.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library", "NotOnAnyScreen"]}
        self.write_manifest([G1, vac])
        r = self.run_v(); self.assertEqual(r.returncode, 1); self.assertIn("VACUOUS-CONTROL", r.stdout)

    def test_must_not_contain_control_needs_its_string_on_the_paired_golden(self):
        ok = {"image": "lib.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"], "must_not_contain": ["hq-comic"]}
        self.write_manifest([G1, ok]); self.assertEqual(self.run_v().returncode, 0)
        self.write_manifest([G1, dict(ok, must_not_contain=["ghost"])])
        r = self.run_v(); self.assertEqual(r.returncode, 1); self.assertIn("VACUOUS-CONTROL", r.stdout)

    def test_goldens_are_judged_before_controls_regardless_of_manifest_order(self):
        self.write_manifest([BC, G1]); self.assertEqual(self.run_v().returncode, 0)

    def test_empty_answer_on_a_control_is_a_defect_unless_allowed(self):
        S["post"] = "empty-set"
        self.write_manifest([G1, BC])
        r = self.run_v(); self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("EMPTY-ANSWER-CONTROL", r.stdout)
        self.write_manifest([G1, dict(BC, allow_empty_answer=True)])
        r = self.run_v(); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertIn("REJECTED-AS-EXPECTED", r.stdout)

    def test_same_image_answered_differently_is_nondeterministic(self):
        S["post"] = "nondet"
        self.write_manifest([G1, {"image": "lib.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"], "must_not_contain": ["hq-comic"]}])
        r = self.run_v(); self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("FAIL-NONDETERMINISTIC", r.stdout)

    def test_image_in_subfolder_with_separate_out(self):
        (self.d / "sub").mkdir(); (self.d / "sub" / "lib.png").write_bytes(PNG_LIB)
        self.write_manifest([dict(G1, image="sub/lib.png"), BC])
        out = self.d / "elsewhere" / "o"
        r = self.run_v(out=out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((out / "sub" / "lib.png.golden.vision.json").is_file())
        self.assert_sums_valid(out)

    def test_sums_hash_the_judged_png_not_a_same_named_file_in_out(self):
        self.out.mkdir(); (self.out / "lib.png").write_bytes(b"decoy")
        self.assertEqual(self.run_v().returncode, 0)
        lines = self.assert_sums_valid()
        self.assertIn(f"{hashlib.sha256(PNG_LIB).hexdigest()}  {os.path.join('..', 'lib.png')}", lines)

    # ---------------------------------------------------------------- could not determine: exit 2, no SUMS, no PASS

    def test_undetermined_missing_image_before_any_model_call(self):
        (self.d / "set.png").unlink()
        self.assert_undetermined(self.run_v(), reason="not found or unreadable"); self.assertEqual(S["n"], 0)

    def test_undetermined_http_500_mid_run(self):
        S["post"] = "500-on-2nd"
        self.assert_undetermined(self.run_v(), reason="model call for")
        self.assertFalse(self.out.exists() and any(self.out.iterdir()))

    def test_undetermined_null_content(self):
        S["post"] = "null-content"
        self.assert_undetermined(self.run_v(), reason="is not text")

    def test_undetermined_llmctl_absent(self):
        self.assert_undetermined(self.run_v(llbin=str(self.d / "no-such-llmctl")), reason="cannot run llmctl")

    def test_undetermined_manifest_not_json(self):
        self.manifest.write_text("{not json")
        self.assert_undetermined(self.run_v(), reason="cannot read manifest"); self.assertEqual(S["n"], 0)

    def test_undetermined_bad_timeout_setting(self):
        self.assert_undetermined(self.run_v(env_extra={"LLMCTL_VALIDATE_TIMEOUT": "soon"}), reason="not an integer")

    def test_undetermined_output_not_writable(self):
        blocker = self.d / "blocker"
        blocker.write_text("a file where --out's parent should be")
        self.assert_undetermined(self.run_v(out=blocker / "o"), out=blocker / "o", reason="cannot write outputs")

    def test_unexpected_exception_is_undetermined_not_a_defect(self):
        orig = V.run
        def boom(*a, **k):
            raise RuntimeError("unforeseen")
        V.run = boom
        try:
            with open(os.devnull, "w") as dn:
                saved, sys.stderr = sys.stderr, dn
                try:
                    rc = V.main(["--manifest", str(self.manifest), "--shots", str(self.d)])
                finally:
                    sys.stderr = saved
        finally:
            V.run = orig
        self.assertEqual(rc, 2)

    def test_usage_error_is_undetermined(self):
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), "--shots", str(self.d)], capture_output=True, text=True, timeout=60)
        self.assert_undetermined(r, reason="usage:")

    def test_failed_rerun_leaves_no_stale_outputs(self):
        self.assertEqual(self.run_v().returncode, 0)
        self.assertTrue((self.out / "VISION_SHA256SUMS").exists())
        S["post"] = "500-on-2nd"; S["n"] = 0
        self.assert_undetermined(self.run_v(), reason="model call for")
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), [])  # old verdicts of this manifest and old SUMS removed

    def test_checked_in_manifest_shape(self):
        with open(ROOT / "tests" / "vision" / "helixqa_web_manifest.json") as f:
            m = json.load(f)["cases"]
        roles = [c["role"] for c in m]
        self.assertIn("golden", roles)
        self.assertTrue(any(c["role"] == "bad-control" and c.get("must_not_contain") for c in m), "need a bad-control exercising must_not_contain")
        self.assertTrue(any(c["role"] == "bad-control" and c.get("must_contain") for c in m), "need a bad-control exercising must_contain")
        self.assertTrue(all(c.get("match") == "token" for c in m), "titles must use token matching")
        self.assertEqual(sorted(c["role"] for c in m), ["bad-control", "bad-control", "golden", "golden"])
        self.assertEqual(V.check_manifest(m), [])


if __name__ == "__main__":
    unittest.main()
