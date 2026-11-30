#!/usr/bin/env python3
"""Offline validator for qa/helixqa (HRD-021).

What it proves (STATIC only; it never starts a server, a container or helixqa):
  * every bank parses, has only known keys, no empty bank / case / steps, no skip-style or env-gated keys,
    unique case ids, only `http: METHOD /path` actions with no unresolved {placeholder};
  * every (method, path) matches a real route of server/internal/httpapi/router.go (method-aware, groups resolved);
  * every step has a positive oracle (integer expect_status), negative-only steps are refused;
  * credentials are an EXACT allowlist of the fixed throwaway literals (headers AND request bodies), no secret shapes;
  * qa/helixqa holds only the banks and the fixture builder: NO host runner (banks run only through
    qa/isolation/run_helixqa_container.sh, which must exist and consume these paths);
  * the fixture builder's output equals the pinned sha256 values, and the epub pin is the oracle the catalog bank cites.
It does NOT prove the banks pass against a live server: that needs qa/isolation/run_helixqa_container.sh (UNCONFIRMED here).

Run: python3 -m unittest tests.test_helixqa_banks   (needs PyYAML; no network, no container, no GUI)
Every problem is "RULE: detail"; each mutant test asserts WHICH rule fired.
"""
import base64
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TOP_KEYS = {"version", "name", "description", "metadata", "test_cases"}
CASE_KEYS = {"id", "name", "category", "priority", "platforms", "steps", "expected_result"}
STEP_KEYS = {"name", "action", "body", "headers", "expect_status", "expect_body_contains", "expect_body_not_contains", "expected"}
BASIC_OK = {base64.b64encode(s.encode()).decode() for s in ("hq-reader:hq-password", "hq-reader:bad")}
BEARER_OK = {"hq-admin-token", "wrong"}
HEADER_OK = {
    "x-auth-user": {"hq-kosync", "hq-nobody"},
    "x-auth-key": {"0123456789abcdef0123456789abcdef", "wrongwrongwrong"},
    "x-request-id": {"hq-request-id-0001"},
}
FREE_HEADERS = {"range", "if-range"}
BODY_OK = {
    "username": {"hq-kosync", "hq-shortpw", "x"},
    "password": {"0123456789", "0123456789abcdef0123456789abcdef", "short"},
    "document": {"hq-doc-1", "hq-doc-9"},
    "progress": {"/body/p[3]", "x"},
    "device": {"d", "hq-dev"},
    "device_id": {"hq-dev-1"},
}
SECRET_SHAPES = [re.compile(p) for p in (
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"AKIA[0-9A-Z]{16}", r"gh[pousr]_[A-Za-z0-9]{30,}",
    r"AIza[0-9A-Za-z_-]{30,}", r"xox[abprs]-[0-9A-Za-z-]{10,}", r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.")]
# sha256 of the files make_fixtures.py writes (pinned; the epub value is also the oracle the catalog bank cites)
FIXTURE_SHA = {
    "hq-comic.cbz": "ce39d9acb75f4829062c7567178dff682e5c9c8261181ecaa97a3876142e742d",
    "hq-mixed.cbz": "61086c3fa6602bf0b2fc834145accc790a35a0feeb8e51167a53d3ed57780f26",
    "hq-notes.txt": "3e7b40ebaec7c93de353ebb61d531f13f8b4389dfe991ed16882b3d41eac6749",
    "hq-novel.epub": "0dbd9bc58a50ff0c19fb25a07f669a9781c35c8f8c157089cd7557bed6bc452f",
}
ALLOWED_FILES = {"fixtures/make_fixtures.py"}
ISOLATION_RUNNER = "qa/isolation/run_helixqa_container.sh"


def routes(root):
    """[(METHOD, regex)] from router.go: `<var>.<METHOD>("path"` with `<var> := r.Group("prefix")` resolved."""
    src = (root / "server/internal/httpapi/router.go").read_text()
    prefix = {"r": ""}
    for m in re.finditer(r"(\w+)\s*:=\s*r\.Group\(([^)]*)\)", src):
        arg = m.group(2).strip()
        prefix[m.group(1)] = "/opds-pse/stream/" if "PageStreamPrefix" in arg else arg.strip('"')
    out = []
    for m in re.finditer(r'\b(\w+)\.(GET|POST|PUT|DELETE|HEAD)\("([^"]*)"', src):
        v, meth, path = m.groups()
        if v not in prefix:
            continue
        full = (prefix[v].rstrip("/") + "/" + path.lstrip("/")).rstrip("/") or "/"
        out.append((meth, re.compile(re.sub(r":[^/]+", "[^/]+", full) + "$")))
    return out


def validate(qa, root=ROOT):
    """Return a list of 'RULE: detail' problems for the qa/helixqa tree at `qa`."""
    bad = []
    for f in sorted(p for p in qa.rglob("*") if p.is_file()):
        rel = f.relative_to(qa).as_posix()
        if rel not in ALLOWED_FILES and not re.fullmatch(r"banks/[\w.-]+\.yaml", rel):
            bad.append(f"HOST-RUNNER: unexpected file qa/helixqa/{rel} (banks run only via {ISOLATION_RUNNER})")
    iso = root / ISOLATION_RUNNER
    if not iso.exists() or "qa/helixqa/banks" not in iso.read_text() or "make_fixtures.py" not in iso.read_text():
        bad.append(f"ISOLATION-RUNNER: {ISOLATION_RUNNER} missing or does not consume the banks/fixtures")
    banks = sorted((qa / "banks").glob("*.yaml"))
    if not banks:
        bad.append("BANKS-EMPTY: no banks")
    table = routes(root) if (root / "server/internal/httpapi/router.go").exists() else []
    if not table:
        bad.append("ROUTE: router table empty or router.go missing")
    seen = set()
    for b in banks:
        text = b.read_text()
        for rx in SECRET_SHAPES:
            if rx.search(text):
                bad.append(f"SECRET-SHAPE: {b.name} matches {rx.pattern[:24]}")
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as e:
            bad.append(f"BANK-SHAPE: {b.name} yaml {e}")
            continue
        if not isinstance(doc, dict) or not {"version", "name", "test_cases"} <= doc.keys() or set(doc) - TOP_KEYS:
            bad.append(f"BANK-SHAPE: {b.name} top-level keys {sorted(doc) if isinstance(doc, dict) else doc!r}")
            continue
        cases = doc["test_cases"]
        if not isinstance(cases, list) or not cases:
            bad.append(f"CASES-EMPTY: {b.name}")
            continue
        for c in cases:
            cid = c.get("id")
            if CASE_KEYS - c.keys():
                bad.append(f"CASE-FIELDS: {b.name}:{cid} missing {sorted(CASE_KEYS - c.keys())}")
            if set(c) - CASE_KEYS:
                bad.append(f"UNKNOWN-KEY: {b.name}:{cid} case keys {sorted(set(c) - CASE_KEYS)}")
            if cid in seen:
                bad.append(f"DUP-ID: {cid}")
            seen.add(cid)
            if not c.get("steps"):
                bad.append(f"STEPS-EMPTY: {b.name}:{cid}")
                continue
            for s in c["steps"]:
                where = f"{b.name}:{cid}:{s.get('name')}"
                if set(s) - STEP_KEYS:
                    bad.append(f"UNKNOWN-KEY: {where} step keys {sorted(set(s) - STEP_KEYS)}")
                m = re.fullmatch(r"http: (GET|POST|PUT|DELETE|HEAD) (/\S*)", str(s.get("action", "")))
                if not m:
                    bad.append(f"ACTION-FORM: {where} {s.get('action')!r}")
                    continue
                meth, full = m.groups()
                path = full.split("?")[0]
                if "{" in full or "}" in full:
                    bad.append(f"PLACEHOLDER: {where} {full}")
                if not any(mm == meth and rx.match(path) for mm, rx in table) and (meth, path) != ("GET", "/no/such/route"):
                    bad.append(f"ROUTE: {where} {meth} {path} not in router")
                if not isinstance(s.get("expect_status"), int):
                    bad.append(f"ORACLE: {where} no integer expect_status")
                for k, v in (s.get("headers") or {}).items():
                    kl, v = k.lower(), str(v)
                    if kl == "authorization":
                        scheme, _, tok = v.partition(" ")
                        if not ((scheme == "Basic" and tok in BASIC_OK) or (scheme == "Bearer" and tok in BEARER_OK)):
                            bad.append(f"CRED-HEADER: {where} authorization not in the fixed allowlist")
                    elif kl in HEADER_OK:
                        if v not in HEADER_OK[kl]:
                            bad.append(f"CRED-HEADER: {where} {kl} not in the fixed allowlist")
                    elif kl not in FREE_HEADERS:
                        bad.append(f"CRED-HEADER: {where} unexpected header {kl}")
                body = s.get("body")
                if isinstance(body, dict):
                    for k, v in body.items():
                        if k != "percentage" and (k not in BODY_OK or str(v) not in BODY_OK[k]):
                            bad.append(f"CRED-BODY: {where} body field {k} not in the fixed allowlist")
                elif body is not None and str(body) != "junk":
                    bad.append(f"CRED-BODY: {where} raw body not allowlisted")
    cat = qa / "banks/helix-catalog.yaml"
    if cat.exists() and FIXTURE_SHA["hq-novel.epub"] not in cat.read_text():
        bad.append("FIXTURE-ORACLE: catalog bank no longer cites the pinned epub sha256")
    bad += fixture_problems(qa / "fixtures/make_fixtures.py")
    return bad


def build_fixtures(builder):
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([sys.executable, "-I", str(builder), d], check=True, capture_output=True)
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(d).iterdir()}


def fixture_problems(builder):
    if not builder.exists():
        return ["FIXTURE-HASH: fixture builder missing"]
    try:
        got = build_fixtures(builder)
    except subprocess.CalledProcessError:
        return ["FIXTURE-HASH: fixture builder failed"]
    diff = sorted(k for k in set(got) | set(FIXTURE_SHA) if got.get(k) != FIXTURE_SHA.get(k))
    return [f"FIXTURE-HASH: builder output differs from the pinned sha256 for {diff}"] if diff else []


class Real(unittest.TestCase):
    def test_real_files_clean(self):
        self.assertEqual(validate(ROOT / "qa/helixqa"), [])

    def test_fixture_builder_deterministic(self):
        b = ROOT / "qa/helixqa/fixtures/make_fixtures.py"
        self.assertEqual(build_fixtures(b), build_fixtures(b))

    def test_route_table_nonempty(self):
        self.assertGreaterEqual(len(routes(ROOT)), 30)


class Mutants(unittest.TestCase):
    """Each mutant is applied to a fresh copy; the rule named must be the one that fires."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.qa = Path(self._td.name) / "helixqa"
        shutil.copytree(ROOT / "qa/helixqa", self.qa)

    def tearDown(self):
        self._td.cleanup()

    def kills(self, rule, mutator):
        mutator()
        probs = validate(self.qa)
        self.assertTrue(any(p.startswith(rule + ":") for p in probs), f"{rule} did not fire; got {probs}")

    def text(self, rel, old, new):
        def f():
            p = self.qa / rel
            s = p.read_text()
            self.assertIn(old, s)
            p.write_text(s.replace(old, new, 1))
        return f

    def doc(self, rel, fn):
        def f():
            p = self.qa / rel
            d = yaml.safe_load(p.read_text())
            fn(d)
            p.write_text(yaml.safe_dump(d, sort_keys=False, allow_unicode=True))
        return f

    @staticmethod
    def case(d, cid):
        return next(c for c in d["test_cases"] if c["id"] == cid)

    def test_baseline_clean(self):
        self.assertEqual(validate(self.qa), [])

    # reviewer R1-R6 and the first-round mutants all required a host runner to exist: it may not
    def test_host_runner_file_any_name(self):
        for name in ("run_helixqa_banks.sh", "runner.py", "banks/extra.sh"):
            with self.subTest(name=name):
                (self.qa / name).write_text("echo x\n")
                self.assertTrue(any(p.startswith("HOST-RUNNER:") for p in validate(self.qa)))
                (self.qa / name).unlink()

    def test_isolation_runner_required(self):
        self.assertTrue(any(p.startswith("ISOLATION-RUNNER:") for p in validate(self.qa, root=Path(self._td.name))))

    # vacuous / skipped coverage (B1-B5)
    def test_B1_empty_cases(self):
        self.kills("CASES-EMPTY", self.doc("banks/helix-auth.yaml", lambda d: d.__setitem__("test_cases", [])))

    def test_B2_empty_steps(self):
        self.kills("STEPS-EMPTY", self.doc("banks/helix-auth.yaml", lambda d: self.case(d, "HLX-AUTH-001").__setitem__("steps", [])))

    def test_B3_skip_step(self):
        self.kills("UNKNOWN-KEY", self.doc("banks/helix-auth.yaml", lambda d: self.case(d, "HLX-AUTH-001")["steps"][0].update({"_skip": True})))

    def test_B4_requires_env(self):
        self.kills("UNKNOWN-KEY", self.doc("banks/helix-auth.yaml", lambda d: self.case(d, "HLX-AUTH-003").__setitem__("requires_env", ["HQ_NEVER_SET"])))

    def test_B5_placeholder(self):
        self.kills("PLACEHOLDER", self.text("banks/helix-catalog.yaml", "http: GET /v1/works/work-9e44855f23b37abfca66edb1", "http: GET /v1/works/{work_id}"))

    def test_empty_bank_file(self):
        for f in (self.qa / "banks").glob("*.yaml"):
            f.write_text("")
        self.assertTrue(any(p.startswith("BANK-SHAPE:") for p in validate(self.qa)))

    # credentials (B6-B9 and the prefix-heuristic weakness)
    def test_B6_basic_password(self):
        b = base64.b64encode(b"hq-reader:Tr0ub4dor&3xyzQ").decode()
        self.kills("CRED-HEADER", self.text("banks/helix-auth.yaml", 'Authorization: "Basic aHEtcmVhZGVyOmhxLXBhc3N3b3Jk"', 'Authorization: "Basic ' + b + '"'))

    def test_B7_bearer_d_prefix(self):
        self.kills("CRED-HEADER", self.text("banks/helix-auth.yaml", "Bearer hq-admin-token", "Bearer d8Qf2LkZ9wPx7RmT4vYc"))

    def test_B7b_bearer_hq_prefix_not_enough(self):
        self.kills("CRED-HEADER", self.text("banks/helix-auth.yaml", "Bearer hq-admin-token", "Bearer hq-Zk3jQ9vLw2PxR7"))

    def test_B8a_key_d_prefix(self):
        old = 'x-auth-key: "0123456789abcdef0123456789abcdef"}, expect_status: 200, expect_body_contains: \'{"authorized"'
        self.kills("CRED-HEADER", self.text("banks/helix-kosync.yaml", old, old.replace("0123456789abcdef0123456789abcdef", "d41d8cd98f00b204e9800998ecf8427e")))

    def test_B9_body_password(self):
        self.kills("CRED-BODY", self.text("banks/helix-kosync.yaml", 'password: "0123456789abcdef0123456789abcdef"}, expect_status: 201', 'password: "Sup3rS3cretP@ss!"}, expect_status: 201'))

    def test_secret_shape(self):
        self.kills("SECRET-SHAPE", self.text("banks/helix-kosync.yaml", "# SPDX-License-Identifier: Apache-2.0", "# AKIA" + "ABCDEFGHIJKLMNOP"))

    # routes / methods / oracles (B10-B12)
    def test_B10_wrong_method(self):
        self.kills("ROUTE", self.text("banks/helix-health-meta.yaml", "http: GET /v1/formats", "http: DELETE /v1/formats"))

    def test_B11_unknown_opds_path(self):
        self.kills("ROUTE", self.text("banks/helix-opds.yaml", "http: GET /opds/1.2/editions/edition-3e9ca79384826e50cdb28606", "http: GET /opds/9.9/editions/edition-3e9ca79384826e50cdb28606"))

    def test_no_prefix_hole(self):
        self.kills("ROUTE", self.text("banks/helix-kosync.yaml", "http: GET /users/auth", "http: GET /no/admin"))

    def test_B12_negative_only(self):
        self.kills("ORACLE", self.doc("banks/helix-kosync.yaml", lambda d: self.case(d, "HLX-KOS-004")["steps"][1].pop("expect_status")))

    def test_non_http_action(self):
        self.kills("ACTION-FORM", self.text("banks/helix-kosync.yaml", 'action: "http: GET /users/auth"', 'action: "GET /users/auth"'))

    def test_duplicate_id(self):
        self.kills("DUP-ID", self.text("banks/helix-kosync.yaml", "HLX-KOS-002", "HLX-KOS-001"))

    # fixtures (F1, F2)
    def test_F1_byte_drift(self):
        self.kills("FIXTURE-HASH", self.text("fixtures/make_fixtures.py", '0123456789"', '0123456788"'))

    def test_F2_wall_clock_stamp(self):
        self.kills("FIXTURE-HASH", self.text("fixtures/make_fixtures.py", "STAMP = (2020, 1, 1, 0, 0, 0)", "import time\nSTAMP = time.localtime()[:6]"))

    def test_fixture_builder_missing(self):
        self.kills("FIXTURE-HASH", lambda: (self.qa / "fixtures/make_fixtures.py").unlink())

    def test_epub_oracle_dropped_from_bank(self):
        p = self.qa / "banks/helix-catalog.yaml"
        p.write_text(p.read_text().replace(FIXTURE_SHA["hq-novel.epub"], "0" * 64))
        self.assertTrue(any(x.startswith("FIXTURE-ORACLE:") for x in validate(self.qa)))


if __name__ == "__main__":
    unittest.main()
