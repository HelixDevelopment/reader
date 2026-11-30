# SPDX-License-Identifier: Apache-2.0
"""HRD-039 tests for scripts/vision_verify.py: fake OpenAI-style endpoint + fake llmctl (no model, no host impact)."""
import base64, hashlib, json, os, stat, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "vision_verify.py"
PNG_LIB, PNG_SET = b"\x89PNG-library", b"\x89PNG-settings"
ANSWERS = {  # what an HONEST model would transcribe per picture
    hashlib.sha256(PNG_LIB).hexdigest(): "Helix Reader\nLibrary\nhq-comic\nhq-novel\nhq-mixed\nhq-notes",
    hashlib.sha256(PNG_SET).hexdigest(): "Server settings\nUsername (optional)\nSave",
}
BLIND = {"on": False}
MODEL = {"served": "fake-vision"}
G1 = {"id": "G-LIB", "image": "lib.png", "role": "golden", "must_contain": ["Library", "hq-comic"], "must_not_contain": ["Server settings"]}
G2 = {"id": "G-SET", "image": "set.png", "role": "golden", "must_contain": ["Server settings"], "must_not_contain": ["hq-comic"]}
BC = {"image": "set.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"]}  # a blind model answers the same thing for every picture


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        out = json.dumps({"data": [{"id": MODEL["served"]}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        url = body["messages"][0]["content"][1]["image_url"]["url"]
        raw = base64.b64decode(url.split(",", 1)[1])
        ans = ANSWERS[hashlib.sha256(raw).hexdigest()]
        if BLIND["on"]:
            ans = ANSWERS[hashlib.sha256(PNG_LIB).hexdigest()]
        out = json.dumps({"model": "fake-vision", "choices": [{"message": {"content": ans}}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)


sys.path.insert(0, str(ROOT / "scripts"))
import vision_verify as V  # noqa: E402


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()

    def setUp(self):
        BLIND["on"] = False; MODEL["served"] = "fake-vision"
        self.d = Path(tempfile.mkdtemp())
        (self.d / "lib.png").write_bytes(PNG_LIB); (self.d / "set.png").write_bytes(PNG_SET)
        self.manifest = self.d / "m.json"
        self.manifest.write_text(json.dumps({"cases": [
            G1, G2,
            {"image": "set.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library", "hq-comic"], "must_not_contain": []},
            {"image": "lib.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"], "must_not_contain": ["hq-comic"]}]}))

    def llmctl(self, rc):
        p = self.d / f"llmctl{rc}"
        p.write_text(f"#!/bin/sh\n[ \"$1\" = require-validated ] && exit {rc}\n[ \"$1\" = endpoint ] && echo {self.url} && exit 0\nexit 9\n")
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
        return str(p)

    def run_v(self, rc=0, extra=()):
        env = dict(os.environ, LLMCTL_BIN=self.llmctl(rc))
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--manifest", str(self.manifest), "--shots", str(self.d), "--out", str(self.d / "o"), *extra],
                              capture_output=True, text=True, env=env)

    def test_green_golden_pass_and_bad_control_rejected(self):
        r = self.run_v()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("REJECTED-AS-EXPECTED", r.stdout)
        v = json.load(open(self.d / "o" / "lib.png.golden.vision.json"))
        self.assertEqual(v["verdict"], "PASS")
        self.assertEqual(v["image_sha256"], hashlib.sha256(PNG_LIB).hexdigest())
        sums = (self.d / "o" / "VISION_SHA256SUMS").read_text()
        self.assertIn("lib.png.golden.vision.json", sums)

    def test_unvalidated_model_refused_and_writes_no_verdict(self):
        r = self.run_v(rc=1)
        self.assertEqual(r.returncode, 3)
        self.assertIn("REFUSED", r.stderr)
        self.assertFalse((self.d / "o").exists())

    def test_blind_model_accepting_wrong_screen_fails_the_run(self):
        BLIND["on"] = True
        r = self.run_v()
        self.assertEqual(r.returncode, 1)
        self.assertIn("ACCEPTED-WRONG-SCREEN", r.stdout)

    def test_wrong_golden_fails(self):
        self.manifest.write_text(json.dumps({"cases": [{"id": "G-SET", "image": "set.png", "role": "golden", "must_contain": ["hq-comic"]}, dict(BC, control_of="G-SET", must_contain=["Server settings"])]}))
        r = self.run_v()
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL", r.stdout)

    def test_forbidden_text_fails(self):
        self.manifest.write_text(json.dumps({"cases": [{"id": "G-LIB", "image": "lib.png", "role": "golden", "must_contain": ["Library"], "must_not_contain": ["hq-novel"]}, BC]}))
        self.assertEqual(self.run_v().returncode, 1)

    def test_explicit_endpoint_different_from_llmctl_is_refused(self):
        r = self.run_v(extra=("--endpoint", "http://127.0.0.1:1"))
        self.assertEqual(r.returncode, 3); self.assertIn("not the validated endpoint", r.stderr)
        self.assertFalse((self.d / "o").exists())

    def test_explicit_endpoint_equal_to_llmctl_is_accepted(self):
        self.assertEqual(self.run_v(extra=("--endpoint", self.url + "/")).returncode, 0)

    def test_model_mismatch_is_a_failure_and_recorded(self):
        MODEL["served"] = "other-model"
        r = self.run_v(); self.assertEqual(r.returncode, 1); self.assertIn("FAIL-MODEL-MISMATCH", r.stdout)

    def test_verdict_records_endpoint_and_models(self):
        self.run_v()
        v = json.load(open(self.d / "o" / "lib.png.golden.vision.json"))
        self.assertEqual((v["endpoint"], v["served_model"], v["model"], v["match"]), (self.url, "fake-vision", "fake-vision", "substring"))

    def test_manifest_without_cases_golden_or_bad_control_is_rejected(self):
        g = G1
        b = BC
        for cases in ([], [g], [b]):
            self.manifest.write_text(json.dumps({"cases": cases}))
            r = self.run_v(); self.assertEqual(r.returncode, 4, cases); self.assertIn("BAD MANIFEST", r.stderr)
        self.manifest.write_text(json.dumps({"cases": [g, b]})); self.assertEqual(self.run_v().returncode, 0)

    def test_token_match_distinguishes_similar_titles(self):
        ANSWERS[hashlib.sha256(PNG_LIB).hexdigest()] += "\nhq-novel2"
        try:
            only = {"id": "G-LIB", "image": "lib.png", "role": "golden", "must_contain": ["Library"], "must_not_contain": ["hq-novel"], "match": "token"}
            bc = BC
            # the library really lists hq-novel AND hq-novel2: a golden forbidding hq-novel must FAIL in both modes here...
            self.manifest.write_text(json.dumps({"cases": [only, bc]})); self.assertEqual(self.run_v().returncode, 1)
            # ...but when only hq-novel2 is present, token mode must not confuse it with hq-novel
            ANSWERS[hashlib.sha256(PNG_LIB).hexdigest()] = "Library\nhq-novel2"
            self.manifest.write_text(json.dumps({"cases": [only, bc]})); self.assertEqual(self.run_v().returncode, 0)
            sub = dict(only, match="substring")
            self.manifest.write_text(json.dumps({"cases": [sub, bc]})); self.assertEqual(self.run_v().returncode, 1)
        finally:
            ANSWERS[hashlib.sha256(PNG_LIB).hexdigest()] = "Helix Reader\nLibrary\nhq-comic\nhq-novel\nhq-mixed\nhq-notes"

    def test_substring_match_is_case_insensitive(self):
        self.manifest.write_text(json.dumps({"cases": [dict(G1, must_contain=["LIBRARY", "HQ-COMIC"]), BC]}))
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

    def test_vacuous_control_is_a_defect(self):
        # control expects "Settings-only" text that the paired golden (library) never shows -> the control proves nothing
        vac = {"image": "set.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library", "NotOnAnyScreen"]}
        self.manifest.write_text(json.dumps({"cases": [G1, vac]}))
        r = self.run_v(); self.assertEqual(r.returncode, 1); self.assertIn("VACUOUS-CONTROL", r.stdout)

    def test_must_not_contain_control_needs_its_string_on_the_paired_golden(self):
        ok = {"image": "lib.png", "role": "bad-control", "control_of": "G-LIB", "must_contain": ["Library"], "must_not_contain": ["hq-comic"]}
        self.manifest.write_text(json.dumps({"cases": [G1, ok]})); self.assertEqual(self.run_v().returncode, 0)
        vac = dict(ok, must_not_contain=["ghost"])
        self.manifest.write_text(json.dumps({"cases": [G1, vac]})); r = self.run_v(); self.assertEqual(r.returncode, 1); self.assertIn("VACUOUS-CONTROL", r.stdout)

    def test_goldens_are_judged_before_controls_regardless_of_manifest_order(self):
        self.manifest.write_text(json.dumps({"cases": [BC, G1]})); self.assertEqual(self.run_v().returncode, 0)

    def test_checked_in_manifest_shape(self):
        m = json.load(open(ROOT / "tests" / "vision" / "helixqa_web_manifest.json"))["cases"]
        roles = [c["role"] for c in m]
        self.assertIn("golden", roles)
        self.assertTrue(any(c["role"] == "bad-control" and c.get("must_not_contain") for c in m), "need a bad-control exercising must_not_contain")
        self.assertTrue(any(c["role"] == "bad-control" and c.get("must_contain") for c in m), "need a bad-control exercising must_contain")
        self.assertTrue(all(c.get("match") == "token" for c in m), "titles must use token matching")
        self.assertEqual(sorted(c["role"] for c in m), ["bad-control", "bad-control", "golden", "golden"])
        self.assertEqual(V.check_manifest(m), [])


if __name__ == "__main__":
    unittest.main()
