#!/usr/bin/env python3
"""Offline validator for qa/helixqa (HRD-021): bank schema, referenced paths, secret-shaped values, forbidden runner flags.

Run: python3 -m unittest tests.test_helixqa_banks   (needs PyYAML; no network, no container, no GUI)
Each rule has a paired mutant: the same validator run on a corrupted copy MUST report a problem.
"""
import base64
import hashlib
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FIRST_SEGMENTS = {"healthz", "readyz", "v1", "opds", "opds-pse", "users", "syncs", "no"}
FAKE_PREFIXES = ("hq-", "0123456789", "wrong", "bad", "x", "short", "junk", "d", "nope")
SECRET_SHAPES = [re.compile(p) for p in (
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"AKIA[0-9A-Z]{16}", r"gh[pousr]_[A-Za-z0-9]{30,}",
    r"AIza[0-9A-Za-z_-]{30,}", r"xox[abprs]-[0-9A-Za-z-]{10,}", r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.")]
FORBIDDEN_RUNNER = [r"--net(work)?[= ]host", r"--privileged", r"\bDISPLAY=", r"\bxvfb", r"xdotool", r"--force", r"\bsudo\b",
                    r"podman run[^\n]*--name (?!hrdiso-)", r"docker run"]
REQUIRED_CASE = {"id", "name", "category", "priority", "platforms", "steps", "expected_result"}
UNGUARDED_REMOVE = "rm -rf " + '"$WORK"'


def _fakeish(v):
    return isinstance(v, str) and v.startswith(FAKE_PREFIXES)


def validate(qa):
    """Return a list of problems for the qa/helixqa tree at `qa`."""
    bad = []
    banks = sorted((qa / "banks").glob("*.yaml"))
    if not banks:
        bad.append("no banks")
    seen = set()
    router = (ROOT / "server/internal/httpapi/router.go").read_text()
    for b in banks:
        text = b.read_text()
        for rx in SECRET_SHAPES:
            if rx.search(text):
                bad.append(f"{b.name}: secret-shaped value {rx.pattern[:20]}")
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as e:
            bad.append(f"{b.name}: yaml {e}")
            continue
        if not isinstance(doc, dict) or not {"version", "name", "test_cases"} <= doc.keys():
            bad.append(f"{b.name}: missing top-level keys")
            continue
        for c in doc["test_cases"]:
            miss = REQUIRED_CASE - c.keys()
            if miss:
                bad.append(f"{b.name}:{c.get('id')}: missing {sorted(miss)}")
            if c.get("id") in seen:
                bad.append(f"{b.name}: duplicate id {c['id']}")
            seen.add(c.get("id"))
            for s in c.get("steps", []):
                m = re.fullmatch(r"http: (GET|POST|PUT|DELETE|HEAD) (/\S*)", s.get("action", ""))
                if not m:
                    bad.append(f"{b.name}:{c['id']}: bad action {s.get('action')!r}")
                    continue
                parts = m.group(2).split("?")[0].strip("/").split("/")
                if parts[0] not in FIRST_SEGMENTS:
                    bad.append(f"{b.name}:{c['id']}: unknown route root /{parts[0]}")
                if parts[0] == "v1" and len(parts) > 1 and f'"/{parts[1]}' not in router and f"/v1/{parts[1]}" not in router:
                    bad.append(f"{b.name}:{c['id']}: /v1/{parts[1]} not in router")
                if not ({"expect_status", "expect_body_contains", "expect_body_not_contains"} & s.keys()):
                    bad.append(f"{b.name}:{c['id']}: step without oracle")
                for k, v in (s.get("headers") or {}).items():
                    if k.lower() == "authorization":
                        scheme, _, tok = str(v).partition(" ")
                        if scheme == "Basic":
                            if not _fakeish(base64.b64decode(tok).decode()):
                                bad.append(f"{b.name}:{c['id']}: non-fake Basic credential")
                        elif not _fakeish(tok):
                            bad.append(f"{b.name}:{c['id']}: non-fake token")
                    elif k.lower() == "x-auth-key" and not _fakeish(str(v)):
                        bad.append(f"{b.name}:{c['id']}: non-fake x-auth-key")
    run = qa / "run_helixqa_banks.sh"
    r = run.read_text() if run.exists() else ""
    if not r:
        bad.append("runner missing")
    for rx in FORBIDDEN_RUNNER:
        if re.search(rx, r):
            bad.append(f"runner: forbidden {rx}")
    if "hrdiso-" not in r:
        bad.append("runner: no hrdiso- container name")
    if UNGUARDED_REMOVE in r:
        bad.append("runner: unguarded recursive remove")
    for ref in re.findall(r'\$HERE/([\w./-]+)', r):
        if not (qa / ref).exists():
            bad.append(f"runner: referenced path missing {ref}")
    return bad


class Real(unittest.TestCase):
    def test_real_files_clean(self):
        self.assertEqual(validate(ROOT / "qa/helixqa"), [])

    def test_fixture_builder_deterministic(self):
        h = []
        for _ in range(2):
            with tempfile.TemporaryDirectory() as d:
                subprocess.run([sys.executable, "-I", str(ROOT / "qa/helixqa/fixtures/make_fixtures.py"), d], check=True)
                h.append(sorted((p.name, hashlib.sha256(p.read_bytes()).hexdigest()) for p in Path(d).iterdir()))
        self.assertEqual(h[0], h[1])
        self.assertEqual(len(h[0]), 4)


class Mutants(unittest.TestCase):
    def setUp(self):
        import shutil
        self._td = tempfile.TemporaryDirectory()
        self.qa = Path(self._td.name) / "helixqa"
        shutil.copytree(ROOT / "qa/helixqa", self.qa)

    def tearDown(self):
        self._td.cleanup()

    def mutate(self, rel, old, new):
        p = self.qa / rel
        s = p.read_text()
        self.assertIn(old, s)
        p.write_text(s.replace(old, new, 1))
        return validate(self.qa)

    def test_baseline_copy_clean(self):
        self.assertEqual(validate(self.qa), [])

    def test_mutant_net_host(self):
        self.assertTrue(self.mutate("run_helixqa_banks.sh", "podman run -d", "podman run --net=host -d"))

    def test_mutant_container_name(self):
        self.assertTrue(self.mutate("run_helixqa_banks.sh", "--name hrdiso-hq-redis", "--name hq-redis"))

    def test_mutant_unguarded_remove(self):
        self.assertTrue(self.mutate("run_helixqa_banks.sh", '"${WORK:?}"', '"$WORK"'))

    def test_mutant_secret_shape(self):
        self.assertTrue(self.mutate("banks/helix-auth.yaml", "Bearer hq-admin-token", "Bearer ghp_" + "a" * 36))

    def test_mutant_real_looking_bearer(self):
        self.assertTrue(self.mutate("banks/helix-auth.yaml", "Bearer hq-admin-token", "Bearer Zk3jQ9vLw2PxR7"))

    def test_mutant_bad_action(self):
        self.assertTrue(self.mutate("banks/helix-kosync.yaml", 'action: "http: GET /users/auth"', 'action: "GET /users/auth"'))

    def test_mutant_unknown_route(self):
        self.assertTrue(self.mutate("banks/helix-kosync.yaml", "http: GET /users/auth", "http: GET /admin/auth"))

    def test_mutant_duplicate_id(self):
        self.assertTrue(self.mutate("banks/helix-kosync.yaml", "HLX-KOS-002", "HLX-KOS-001"))

    def test_mutant_missing_fixture(self):
        (self.qa / "fixtures/make_fixtures.py").unlink()
        self.assertTrue(validate(self.qa))

    def test_mutant_no_oracle(self):
        self.assertTrue(self.mutate("banks/helix-kosync.yaml", "expect_status: 201, expect_body_contains: '{\"username\":\"hq-kosync\"}', ", ""))


if __name__ == "__main__":
    unittest.main()
