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
# post: ok | 500-on-2nd | null-content | empty-set | nondet;  ovr: {call number: {content, finish, reasoning, status}};
# swap: (path, new bytes, after call number) - the fixture rewrites a screenshot on disk after that call
S = {}
G1 = {"id": "G-LIB", "image": "lib.png", "role": "golden", "must_contain": ["Library", "hq-comic"], "must_not_contain": ["Server settings"]}
G2 = {"id": "G-SET", "image": "set.png", "role": "golden", "must_contain": ["Server settings"], "must_not_contain": ["hq-comic"]}
BC = {"image": "set.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"]}  # a blind model answers the same thing for every picture


def reset():
    S.clear(); S.update(blind=False, served="fake-vision", models_status=200, post="ok", n=0, bodies=[], ovr={}, swap=None)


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
        S["n"] += 1
        S["bodies"].append({k: body.get(k) for k in ("temperature", "seed", "top_k", "max_tokens")})
        S["bodies"][-1]["prompt"] = body["messages"][0]["content"][0]["text"]
        if (body.get("temperature"), body.get("seed"), body.get("top_k")) != (0, 1, 1):
            return self._send(400, {"error": "non-deterministic sampling requested"})
        if S["swap"] and S["swap"][2] == S["n"]:
            Path(S["swap"][0]).write_bytes(S["swap"][1])
        if S["post"] == "500-on-2nd" and S["n"] >= 2:
            return self._send(500, {"error": "boom"})
        if S["post"] == "null-content":
            return self._send(200, {"model": "fake-vision", "choices": [{"message": {"content": None}, "finish_reason": "stop"}]})
        raw = base64.b64decode(body["messages"][0]["content"][1]["image_url"]["url"].split(",", 1)[1])
        ans, fr, reasoning = ANSWERS[hashlib.sha256(PNG_LIB if S["blind"] else raw).hexdigest()], "stop", None
        if S["post"] == "empty-set" and raw == PNG_SET:
            ans = ""
        if S["post"] == "nondet":
            ans += f"\nnoise-{S['n']}"
        cap = 4 * int(body.get("max_tokens") or 0)  # emulate a token budget: about 4 characters per token
        if len(ans) > cap:
            ans, fr = ans[:cap], "length"
        o = S["ovr"].get(S["n"])
        if o:
            if "status" in o:
                return self._send(o["status"], {"error": "overridden"})
            ans, fr, reasoning = o.get("content", ans), o.get("finish", fr), o.get("reasoning", reasoning)
        msg = {"content": ans}
        if reasoning is not None:
            msg["reasoning_content"] = reasoning
        self._send(200, {"model": "fake-vision", "choices": [{"message": msg, "finish_reason": fr}]})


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

    def _rm(self, d=None):
        d = str(d or self.d)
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

    def run_v(self, rc=0, extra=(), llbin=None, out=None, env_extra=None, default_out=False, stdout=None, preexec=None):
        """The real CLI. default_out=True omits --out (so --out defaults to --shots)."""
        env = dict(os.environ, LLMCTL_BIN=llbin or self.llmctl(rc), **(env_extra or {}))
        argv = [sys.executable, "-I", "-B", str(SCRIPT), "--manifest", str(self.manifest), "--shots", str(self.d)]
        if not default_out:
            argv += ["--out", str(out or self.out)]
        kw = dict(stdout=stdout, stderr=subprocess.PIPE) if stdout is not None else dict(capture_output=True)
        return subprocess.run(argv + list(extra), text=True, env=env, timeout=120, preexec_fn=preexec, **kw)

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

    def assert_undetermined(self, r, out=None, reason=None, keep=()):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("vision_verify: UNDETERMINED - ", r.stderr)
        if reason:  # the specific class is named, not swallowed by the catch-all "unexpected" handler
            self.assertIn(reason, r.stderr); self.assertNotIn("unexpected", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertNotIn("PASS", r.stdout)
        self.assert_no_outputs(out or self.out, keep)

    def assert_no_outputs(self, out, keep=()):
        """No file of this tool (verdict, VISION_SHA256SUMS, ledger, temp) anywhere under out."""
        if out.exists():
            left = [str(p) for p in out.rglob("*") if p.name.endswith(".vision.json") or p.name in
                    ("VISION_SHA256SUMS", ".vision_verify_owned.json") or p.name.startswith(".vv-")]
            left = [p for p in left if not any(p == str(k) or p.startswith(str(k) + os.sep) for k in keep)]
            self.assertEqual(left, [])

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
        self.assertTrue(S["bodies"] and all(b == {"temperature": 0, "seed": 1, "top_k": 1, "max_tokens": 512, "prompt": V.PROMPT}
                                            for b in S["bodies"]))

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
        cm = lambda cases: V.check_manifest({"cases": cases})  # noqa: E731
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
            self.assertTrue(any("relative path" in e or "has no image" in e for e in cm([dict(G1, image=bad), BC])), bad)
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

    # ================================================================ round 3 (PR #47 review round 2, I-1 / I-2 / I-3 and m-a..m-i)
    # Class matrix (exit precedence x output file x input trust), every row driven through the real CLI:
    #   precedence: defect-then-{HTTP 500, null answer, cut-off pass, reasoning-only, image changed, write failure} -> 1
    #   output file: owned regular file (removed), directory / link / unowned file at an output name (kept, exit 2),
    #                link in an output parent (never followed), output name == input (exit 4), ledger tampered (exit 2)
    #   input trust: aliased spellings, link escaping --shots, image changed after judging, manifest typing, usage

    FAIL_FIRST = [dict(G1, must_contain=["NotOnScreen"]), G2, BC]  # golden lib.png FAILs on call 1 (goldens go first)

    def assert_incomplete_defect(self, r, out=None):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FAIL                   golden       lib.png", r.stdout)
        self.assertIn("vision_verify: INCOMPLETE - ", r.stderr)
        self.assertIn("1 defect(s) determined before the run stopped", r.stdout)
        self.assertNotIn("PASS", r.stdout); self.assertNotIn("Traceback", r.stderr)
        self.assert_no_outputs(out or self.out)

    def test_I1_defect_then_model_failure_exits_1(self):
        self.write_manifest(self.FAIL_FIRST)
        for name, ovr in (("http 500", {"status": 500}), ("null answer", {"content": None}),
                          ("cut-off pass", {"content": "Server settings", "finish": "length"}),
                          ("reasoning only", {"content": "", "reasoning": "let me think"})):
            with self.subTest(name):
                reset(); S["ovr"] = {2: ovr}
                self.assert_incomplete_defect(self.run_v(out=self.d / name.replace(" ", "_")), self.d / name.replace(" ", "_"))

    def test_I1_defect_then_image_changed_after_judging_exits_1(self):
        self.write_manifest(self.FAIL_FIRST)
        S["swap"] = (str(self.d / "set.png"), b"\x89PNG-replaced", 3)  # after the last call: caught by the SUMS re-hash
        r = self.run_v(); self.assert_incomplete_defect(r); self.assertIn("changed on disk after it was judged", r.stderr)

    def test_I1_defect_then_write_failure_exits_1(self):
        self.write_manifest(self.FAIL_FIRST)
        blocker = self.d / "blocker"; blocker.write_text("x")
        r = self.run_v(out=blocker / "o"); self.assert_incomplete_defect(r, blocker / "o")
        self.assertIn("cannot write outputs", r.stderr)

    def test_I1_unexpected_error_after_a_defect_still_exits_1(self):
        # In-process unit test with one injected fault (a double, legal in a unit test, 11.4.289(C)(1)): writing
        # VISION_SHA256SUMS raises an error class the tool does not name. The determined defect must still win (exit 1,
        # INCOMPLETE) and the files this run already wrote must be removed.
        import contextlib, io
        self.write_manifest(self.FAIL_FIRST)
        orig_write, orig_env = V.write_output, os.environ.get("LLMCTL_BIN")

        def write_or_fail(out_real, rel, text):
            if rel == V.SUMS:
                raise RuntimeError("injected fault while writing VISION_SHA256SUMS")
            return orig_write(out_real, rel, text)
        V.write_output = write_or_fail
        os.environ["LLMCTL_BIN"] = self.llmctl(0)
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = V.main(["--manifest", str(self.manifest), "--shots", str(self.d), "--out", str(self.out)])
        finally:
            V.write_output = orig_write
            if orig_env is None:
                os.environ.pop("LLMCTL_BIN", None)
            else:
                os.environ["LLMCTL_BIN"] = orig_env
        self.assertEqual(rc, 1, out.getvalue() + err.getvalue())
        self.assertIn("FAIL                   golden       lib.png", out.getvalue())
        self.assertIn("1 defect(s) determined before the run stopped", out.getvalue())
        self.assertIn("vision_verify: INCOMPLETE - unexpected RuntimeError: injected fault", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())
        self.assert_no_outputs(self.out)

    def test_I2_request_and_record_carry_prompt_max_tokens_finish_reason(self):
        self.assertEqual(self.run_v().returncode, 0)
        self.assertTrue(S["bodies"])
        for b in S["bodies"]:
            self.assertEqual((b["max_tokens"], b["prompt"]), (V.MAX_TOKENS, V.PROMPT))
        self.assertEqual(V.MAX_TOKENS, 512)
        for name in ("lib.png.golden.vision.json", "set.png.bad-control.vision.json"):
            v = self.verdict(name)
            self.assertEqual((v["finish_reason"], v["max_tokens"], v["reasoning_chars"], v["prompt"]), ("stop", 512, 0, V.PROMPT))

    def test_I2_cut_off_answer_that_would_pass_is_undetermined(self):
        self.write_manifest([G2, dict(BC, control_of="G-SET", image="lib.png", must_contain=["Server settings"])])
        S["ovr"] = {1: {"content": "Server settings", "finish": "length"}}  # the forbidden part might be in the cut
        self.assert_undetermined(self.run_v(), reason="cut off")

    def test_I2_cut_off_control_that_would_be_rejected_is_undetermined(self):
        self.write_manifest([G1, BC])
        S["ovr"] = {2: {"content": "Server", "finish": "length"}}
        self.assert_undetermined(self.run_v(), reason="cut off")

    def test_I2_cut_off_answer_that_is_already_wrong_is_judged(self):
        self.write_manifest([G2, dict(BC, control_of="G-SET", image="lib.png", must_contain=["Server settings"])])
        S["ovr"] = {1: {"content": "Server settings\nhq-comic", "finish": "length"}}  # forbidden string already visible
        r = self.run_v(); self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("FAIL ", r.stdout)
        self.assertEqual(self.verdict("set.png.golden.vision.json")["finish_reason"], "length")
        self.write_manifest([dict(G2, id="G-X", image="lib.png", must_contain=["Library"], must_not_contain=[]),
                             dict(BC, control_of="G-X", image="set.png")])
        reset(); S["ovr"] = {2: {"content": "Library", "finish": "length"}}  # control accepted although cut: a defect
        r = self.run_v(); self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("ACCEPTED-WRONG-SCREEN", r.stdout)

    def test_I2_reasoning_without_answer_or_while_cut_off_is_undetermined(self):
        for ovr, reason in (({"content": "", "reasoning": "thinking"}, "reasoning characters"),
                            ({"content": "  ", "reasoning": "thinking"}, "reasoning characters"),
                            ({"content": "Library\nhq-comic", "finish": "length", "reasoning": "t"}, "while reasoning")):
            with self.subTest(reason=reason, ovr=ovr):
                reset(); S["ovr"] = {1: ovr}
                self.assert_undetermined(self.run_v(), reason=reason)

    def test_I2_non_text_finish_reason_or_reasoning_is_undetermined(self):
        for ovr, reason in (({"finish": 5}, "finish_reason for"), ({"reasoning": 5}, "reasoning_content for")):
            with self.subTest(reason=reason):
                reset(); S["ovr"] = {1: ovr}
                self.assert_undetermined(self.run_v(), reason=reason)

    def test_I2_control_vacuous_only_because_its_golden_was_cut_is_not_judged_vacuous(self):
        # the golden FAILs on a visible forbidden string although cut off; its control's string may sit in the lost part
        self.write_manifest([G2, dict(BC, control_of="G-SET", image="lib.png", must_contain=["Username"])])
        S["ovr"] = {1: {"content": "Server settings\nhq-comic", "finish": "length"}}
        r = self.run_v()
        self.assert_incomplete_defect_row(r, "FAIL                   golden       set.png")
        self.assertIn("golden's answer was cut off", r.stderr); self.assertNotIn("VACUOUS", r.stdout)

    def assert_incomplete_defect_row(self, r, row):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(row, r.stdout); self.assertIn("vision_verify: INCOMPLETE - ", r.stderr)
        self.assert_no_outputs(self.out)

    def test_I2_reasoning_chars_recorded(self):
        S["ovr"] = {1: {"reasoning": "abc"}}
        self.assertEqual(self.run_v().returncode, 0)
        self.assertEqual(self.verdict("lib.png.golden.vision.json")["reasoning_chars"], 3)

    def test_I3_default_out_is_shots_and_every_input_survives_reruns(self):
        (self.d / "notes.json").write_text("{}"); (self.d / "keep.txt").write_text("k")
        (self.d / "sub").mkdir(); (self.d / "sub" / "other.json").write_text("[]")
        before = {p: p.read_bytes() for p in self.d.rglob("*") if p.is_file()}
        for i in range(3):
            r = self.run_v(default_out=True)
            self.assertEqual(r.returncode, 0, (i, r.stdout + r.stderr))
            for p, b in before.items():
                self.assertEqual(p.read_bytes(), b, p)  # every input and every unrelated file is untouched
            self.assert_sums_valid(self.d)
        self.assertTrue((self.d / ".vision_verify_owned.json").is_file())

    def _first_run(self, out=None):
        r = self.run_v(out=out); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_I3_rerun_removes_exactly_the_owned_files(self):
        self._first_run()
        (self.out / "mine.json").write_text("m"); (self.out / "x.vision.json").write_text("not ours")
        self.write_manifest([G1, dict(BC, image="lib.png", must_contain=["Library"], must_not_contain=["hq-comic"])])
        self.assertEqual(self.run_v().returncode, 0)
        names = sorted(p.name for p in self.out.iterdir())
        self.assertEqual(names, sorted([".vision_verify_owned.json", "VISION_SHA256SUMS", "lib.png.bad-control.vision.json",
                                        "lib.png.golden.vision.json", "mine.json", "x.vision.json"]))  # set.png verdicts gone

    def test_I3_directory_at_an_owned_name_is_kept_and_refused(self):
        self._first_run()
        vd = self.out / "lib.png.golden.vision.json"; vd.unlink(); vd.mkdir(); (vd / "keep").write_text("k")
        r = self.run_v(); self.assert_undetermined(r, reason="occupied", keep=[vd])
        self.assertEqual((vd / "keep").read_text(), "k")

    def test_I3_symlink_at_an_owned_name_is_kept_and_refused(self):
        self._first_run()
        victim = self.d / "victim.txt"; victim.write_text("victim")
        for name in ("lib.png.golden.vision.json", "VISION_SHA256SUMS"):
            with self.subTest(name):
                ln = self.out / name
                if ln.exists() or ln.is_symlink():
                    ln.unlink()
                ln.symlink_to(victim)
                r = self.run_v(); self.assert_undetermined(r, reason="occupied", keep=[ln])
                self.assertTrue(ln.is_symlink()); self.assertEqual(victim.read_text(), "victim")
                ln.unlink(); self._first_run()

    def test_I3_unowned_file_at_an_output_name_is_kept_and_refused(self):
        self.out.mkdir(); f = self.out / "lib.png.golden.vision.json"; f.write_text("mine")
        r = self.run_v(); self.assert_undetermined(r, reason="occupied", keep=[f]); self.assertEqual(f.read_text(), "mine")

    def test_I3_symlinked_output_subdirectory_is_never_followed(self):
        (self.d / "sub").mkdir(); (self.d / "sub" / "lib.png").write_bytes(PNG_LIB)
        self.write_manifest([dict(G1, image="sub/lib.png"), BC])
        self._first_run()
        victim = self.d / "victimdir"; victim.mkdir(); vf = victim / "lib.png.golden.vision.json"; vf.write_text("victim")
        shutil.rmtree(self.out / "sub"); (self.out / "sub").symlink_to(victim)
        r = self.run_v(); self.assert_undetermined(r, reason="link or a file")
        self.assertEqual(vf.read_text(), "victim"); self.assertEqual(sorted(p.name for p in victim.iterdir()), [vf.name])

    def test_I3_output_name_colliding_with_an_input_is_bad_manifest(self):
        shutil.copy(self.d / "lib.png", self.d / "lib.png.golden.vision.json")
        shutil.copy(self.d / "set.png", self.d / "VISION_SHA256SUMS")
        for cases in ([G1, dict(G1, id="G-ALIAS", image="lib.png.golden.vision.json"), BC],
                      [G1, dict(BC, image="VISION_SHA256SUMS")]):
            with self.subTest(cases=cases):
                reset(); self.write_manifest(cases)
                llbin = self.llmctl()
                before = {p: p.read_bytes() for p in self.d.iterdir() if p.is_file()}
                r = self.run_v(default_out=True, llbin=llbin)
                self.assertEqual(r.returncode, 4, r.stdout + r.stderr); self.assertIn("collide with an input", r.stderr)
                self.assertEqual(S["n"], 0)
                self.assertEqual({p: p.read_bytes() for p in self.d.iterdir() if p.is_file()}, before)

    def test_I3_previous_output_that_is_now_an_input_is_not_deleted(self):
        r = self.run_v(default_out=True); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        img = self.d / "lib.png.golden.vision.json"; img.write_bytes(PNG_LIB)  # the operator re-used the name for a screenshot
        self.write_manifest([dict(G1, image="lib.png.golden.vision.json"), BC])
        r = self.run_v(default_out=True); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(img.read_bytes(), PNG_LIB)

    def test_I3_tampered_ledger_is_refused_and_deletes_nothing(self):
        self._first_run()
        led = self.out / ".vision_verify_owned.json"
        for doc in ({"files": ["../lib.png"]}, {"files": ["lib.png"]}, {"files": "x"}, ["x"], "not json"):
            with self.subTest(doc=doc):
                led.write_text(doc if isinstance(doc, str) else json.dumps(doc))
                before = sorted(p.name for p in self.out.iterdir())
                r = self.run_v(); self.assertEqual(r.returncode, 2, r.stderr); self.assertIn("ownership ledger", r.stderr)
                self.assertEqual(sorted(p.name for p in self.out.iterdir()), before)
                self.assertEqual((self.d / "lib.png").read_bytes(), PNG_LIB)
        victim = self.d / "victim.json"; victim.write_text(json.dumps({"files": ["lib.png.golden.vision.json"]}))
        led.unlink(); led.symlink_to(victim)
        r = self.run_v(); self.assertEqual(r.returncode, 2, r.stderr); self.assertIn("not a regular file", r.stderr)
        self.assertTrue(led.is_symlink()); self.assertTrue((self.out / "lib.png.golden.vision.json").is_file())

    def test_md_refusal_and_bad_manifest_leave_the_previous_set_untouched(self):
        self._first_run(); old = self.verdict("lib.png.golden.vision.json")["run_id"]
        self.assertEqual(self.run_v(rc=1).returncode, 3)
        self.write_manifest([G1]); self.assertEqual(self.run_v().returncode, 4)
        self.assertEqual(self.verdict("lib.png.golden.vision.json")["run_id"], old); self.assert_sums_valid()

    def test_H3_H4_write_failure_leaves_no_file_of_this_run(self):
        import resource, signal
        long = "d" * 120
        (self.d / long).mkdir()
        cases = []
        for i in range(10):
            (self.d / long / f"lib{i}.png").write_bytes(PNG_LIB); (self.d / long / f"set{i}.png").write_bytes(PNG_SET)
            cases += [dict(G1, id=f"G{i}", image=f"{long}/lib{i}.png"), dict(BC, control_of=f"G{i}", image=f"{long}/set{i}.png")]
        self.write_manifest(cases)
        self._first_run()
        # the ledger (written first) and every verdict fit under the limit; VISION_SHA256SUMS (written last) does not,
        # so the failure happens after this run already wrote files (round-3 fix: the ledger is checked too)
        biggest = max([p.stat().st_size for p in self.out.rglob("*.vision.json")] +
                      [(self.out / ".vision_verify_owned.json").stat().st_size])
        sums = (self.out / "VISION_SHA256SUMS").stat().st_size
        self.assertGreater(sums, biggest + 1024)
        lim = biggest + 512

        def limit():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (lim, lim))
        r = self.run_v(out=self.d / "o2", preexec=limit)
        self.assert_undetermined(r, out=self.d / "o2", reason="cannot write outputs")

    def test_ma_verdict_binds_the_bytes_that_were_judged(self):
        self.assertEqual(self.run_v().returncode, 0)
        self.assertEqual(self.verdict("set.png.bad-control.vision.json")["image_sha256"], hashlib.sha256(PNG_SET).hexdigest())
        reset(); S["swap"] = (str(self.d / "lib.png"), b"\x89PNG-replaced", 1)  # replaced after the model read it
        self.write_manifest([G1, BC])
        self.assert_undetermined(self.run_v(out=self.d / "o2"), out=self.d / "o2", reason="changed on disk after it was judged")

    def test_ma_image_changed_between_two_calls_is_undetermined(self):
        self.write_manifest([G1, {"image": "lib.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"],
                                  "must_not_contain": ["hq-comic"]}])
        S["swap"] = (str(self.d / "lib.png"), b"\x89PNG-settings", 1)
        self.assert_undetermined(self.run_v(), reason="between two model calls")

    def test_mb_aliased_or_unnormalised_image_names_are_bad_manifest(self):
        for img in ("./lib.png", "sub//lib.png", "lib.png/", "sub/./lib.png", "se\nt.png", "a\\b.png"):
            with self.subTest(img=img):
                self.write_manifest([G1, dict(BC, image=img)])
                r = self.run_v(); self.assertEqual(r.returncode, 4, (img, r.stderr)); self.assertIn("BAD MANIFEST", r.stderr)

    def test_mb_image_name_that_is_not_valid_text_is_bad_manifest(self):
        # a file name with a byte that is not UTF-8 arrives as a lone surrogate; it cannot be written to the UTF-8
        # VISION_SHA256SUMS, so it is refused before any model call instead of failing after judging
        name = os.fsdecode(b"\xff.png")
        (self.d / name).write_bytes(PNG_SET)
        self.write_manifest([G1, dict(BC, image=name)])
        r = self.run_v()
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr); self.assertIn("BAD MANIFEST", r.stderr)
        self.assertEqual(S.get("bodies", []), [])
        self.assert_no_outputs(self.out)

    def test_mc_help_only_exact_and_usage_errors_are_undetermined(self):
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), "--help"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0); self.assertIn("EXIT CODES", r.stdout)
        for extra in (["-h"], ["--he"], ["--man", str(self.manifest), "--shots", str(self.d)],
                      ["--help", "--manifest", str(self.manifest)], ["--manifest", str(self.manifest), "--shots", str(self.d), "--bogus"]):
            with self.subTest(extra=extra):
                r = subprocess.run([sys.executable, "-I", str(SCRIPT), *extra], capture_output=True, text=True, timeout=60)
                self.assert_undetermined(r, reason="usage:")

    def test_me_manifest_typing_is_bad_manifest_never_unexpected(self):
        for doc in ([G1, BC], {"x": 1}, {"cases": {"a": 1}}, {"cases": [dict(G1, image=["lib.png"]), BC]},
                    {"cases": [G1, dict(BC, control_of=["G-LIB"])]}, {"cases": [dict(G1, id={"a": 1}), BC]},
                    {"cases": [dict(G1, id=7), BC]}, {"cases": [G1, dict(BC, allow_empty_answer="false")]},
                    {"cases": [G1, dict(BC, must_not_contian=["x"])]}, {"cases": [dict(G1, note=3), BC]},
                    {"cases": [G1, dict(BC, role=["bad-control"])]}):
            with self.subTest(doc=doc):
                self.manifest.write_text(json.dumps(doc))
                r = self.run_v(); self.assertEqual(r.returncode, 4, r.stderr); self.assertIn("BAD MANIFEST", r.stderr)
                self.assertNotIn("unexpected", r.stderr)
        self.assertEqual(S["n"], 0)

    def test_me_allow_empty_answer_true_is_honoured(self):
        S["post"] = "empty-set"; self.write_manifest([G1, dict(BC, allow_empty_answer=True)])
        self.assertEqual(self.run_v().returncode, 0)

    def test_mf_image_link_escaping_shots_is_refused(self):
        outside = Path(tempfile.mkdtemp(prefix="vv-test-")); self.addCleanup(self._rm, outside)
        (outside / "x.png").write_bytes(PNG_LIB)
        (self.d / "lib.png").unlink(); (self.d / "lib.png").symlink_to(outside / "x.png")
        self.assert_undetermined(self.run_v(), reason="resolves outside --shots"); self.assertEqual(S["n"], 0)
        (self.d / "lib.png").unlink(); (self.d / "real.png").write_bytes(PNG_LIB); (self.d / "lib.png").symlink_to(self.d / "real.png")
        self.assertEqual(self.run_v().returncode, 0)  # a link that stays inside --shots is fine

    def test_mg_unwritable_stdout_keeps_the_documented_exit_code(self):
        if not os.path.exists("/dev/full"):
            self.skipTest("no /dev/full on this host")
        with open("/dev/full", "w") as full:
            r = self.run_v(stdout=full)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("stdout could not be written", r.stderr)
        self.assert_sums_valid()

    def test_mh_nondeterminism_is_byte_exact(self):
        two = [G1, {"image": "lib.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"],
                    "must_not_contain": ["hq-comic"]}]
        for variant in (LIB_TEXT.swapcase(), LIB_TEXT.replace("\n", "\n "), LIB_TEXT + " "):
            with self.subTest(variant=variant):
                reset(); self.write_manifest(two); S["ovr"] = {2: {"content": variant}}
                r = self.run_v(); self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("FAIL-NONDETERMINISTIC", r.stdout)

    def test_mh_whitespace_only_control_answer_is_a_defect(self):
        S["ovr"] = {2: {"content": " \n\t "}}  # G1 then the set.png control
        self.write_manifest([G1, BC])
        r = self.run_v(); self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("EMPTY-ANSWER-CONTROL", r.stdout)

    def test_mi_empty_arguments_are_refused(self):
        for k in ("--shots", "--out", "--manifest", "--profile"):
            with self.subTest(k=k):
                argv = {"--manifest": str(self.manifest), "--shots": str(self.d), "--out": str(self.out)}
                argv[k] = ""
                r = subprocess.run([sys.executable, "-I", str(SCRIPT), *sum(([a, b] for a, b in argv.items()), [])],
                                   capture_output=True, text=True, timeout=60, env=dict(os.environ, LLMCTL_BIN=self.llmctl()))
                self.assert_undetermined(r, reason="must not be empty"); self.assertEqual(S["n"], 0)

    def test_checked_in_manifest_shape(self):
        with open(ROOT / "tests" / "vision" / "helixqa_web_manifest.json") as f:
            m = json.load(f)["cases"]
        roles = [c["role"] for c in m]
        self.assertIn("golden", roles)
        self.assertTrue(any(c["role"] == "bad-control" and c.get("must_not_contain") for c in m), "need a bad-control exercising must_not_contain")
        self.assertTrue(any(c["role"] == "bad-control" and c.get("must_contain") for c in m), "need a bad-control exercising must_contain")
        self.assertTrue(all(c.get("match") == "token" for c in m), "titles must use token matching")
        self.assertEqual(sorted(c["role"] for c in m), ["bad-control", "bad-control", "golden", "golden"])
        self.assertEqual(V.check_manifest({"cases": m}), [])


if __name__ == "__main__":
    unittest.main()
