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
  * web banks (qa/helixqa/web_banks/*.yaml, HRD-038): only `playwright:` steps with upstream verbs, navigation only to the
    container-private preview origin, fill selectors without whitespace, fill values from a fixed throwaway allowlist, at least
    one positive assertVisible per case, pinned expected_cases/expected_steps equal to the real counts, selectors that resolve
    in clients/web/src and card titles that are fixture titles; the runner named in metadata.runner exists, starts the browser
    ONLY through tools/isolation/run_container.sh (hrdiso-* name, raw-capture -o, container proof -p outside every rw bind),
    carries no host display/network leak and no host browser launch, every `$R/` / `$HERE/` path it names exists, its default
    bank is this bank, its in-container script carries the isolation marker, and it cross-checks report.json (verify_report.py).
It does NOT prove the banks pass against a live server: that needs qa/isolation/run_helixqa_container.sh (http banks) and
tests/helixqa_web/run_web_bank.sh (web banks), both container runs (UNCONFIRMED here).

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
CONTAINER_RUNNER = "tools/isolation/run_container.sh"
WEB_STEP_KEYS = {"name", "action", "expected"}
# verbs upstream autonomous.PlaywrightExecutor.Execute dispatches on (lower-cased), submodules/helixqa/pkg/autonomous/playwright_executor.go
WEB_VERBS = {"navigate", "click", "fill", "type", "waitfor", "assertvisible", "assertnotvisible", "press"}
WEB_ORIGIN = "http://127.0.0.1:4173/"  # vite preview INSIDE the container (tests/helixqa_web/inside_web_bank.sh); never a host or external URL
FILL_OK = {"hq-reader", "hq-password", "hq-comic"}  # throwaway login of start_server.sh MODE=hq + the search query
JSX_ATTR = {"autocomplete": "autoComplete", "type": "type"}
INSIDE_MARKER = "# isolation: runs-inside-container"
HOST_LEAK = re.compile(r"--net(?:work)?[= ]host|\bDISPLAY=|WAYLAND_DISPLAY|XAUTHORITY|\bxhost\b|/tmp/\.X11-unix|--privileged")
HOST_BROWSER = re.compile(r"\b(?:chromium(?:-browser)?|google-chrome\S*|firefox|npx\s+playwright|xvfb-run)\b|--remote-debugging-port", re.I)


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
        if rel not in ALLOWED_FILES and not re.fullmatch(r"(?:web_)?banks/[\w.-]+\.yaml", rel):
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
    bad += web_problems(qa, root, seen)
    cat = qa / "banks/helix-catalog.yaml"
    if cat.exists() and FIXTURE_SHA["hq-novel.epub"] not in cat.read_text():
        bad.append("FIXTURE-ORACLE: catalog bank no longer cites the pinned epub sha256")
    bad += fixture_problems(qa / "fixtures/make_fixtures.py")
    return bad


def code_lines(text):
    """Non-comment, non-blank lines (a leading `#` comment line documents, it does not execute)."""
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


def runner_invocation(code):
    """The `run_container.sh` command of the runner, continuation lines joined; None when absent."""
    for i, l in enumerate(code):
        if re.search(r'"\$R/' + re.escape(CONTAINER_RUNNER) + r'"', l):
            parts = [l]
            while parts[-1].rstrip().endswith("\\") and i + 1 < len(code):
                i += 1
                parts.append(code[i])
            return " ".join(p.rstrip().rstrip("\\") for p in parts)
    return None


def runner_refs(text):
    """Repo paths the runner names as "$R/<path>" and runner-dir paths it names as "$HERE/<path>"."""
    code = "\n".join(code_lines(text))
    return sorted(set(re.findall(r"\$R/([\w./-]+)", code))), sorted(set(re.findall(r"\$HERE/([\w./-]+)", code)))


def runner_problems(where, rel, root, bank_rel):
    bad = []
    if not isinstance(rel, str) or not rel or rel.startswith("/") or ".." in rel.split("/") or not (root / rel).is_file():
        return [f"WEB-RUNNER: {where} metadata.runner {rel!r} is not an existing repo file"]
    path = root / rel
    text = path.read_text()
    code = code_lines(text)
    inv = runner_invocation(code)
    if inv is None or not (root / CONTAINER_RUNNER).is_file() or not re.search(r"\s-n\s+hrdiso-[\w-]+", inv):
        return [f"WEB-RUNNER-ISOLATION: {rel} does not start the browser through {CONTAINER_RUNNER} -n hrdiso-*"]
    if not re.search(r"\s-o\s", inv):
        bad.append(f"WEB-RUNNER-RAW: {rel} parses/stores container output but does not use the raw-capture mode -o (attached mode refuses without a terminal, exit 67)")
    proof = re.search(r'\s-p\s+"([^"]+)"', inv)
    rw = re.findall(r'\s-w\s+"([^":]+):', inv)
    if not proof:
        bad.append(f"WEB-RUNNER-PROOF: {rel} writes no container isolation proof (-p)")
    elif any(proof.group(1) == w or proof.group(1).startswith(w.rstrip("/") + "/") for w in rw):
        bad.append(f"WEB-RUNNER-PROOF: {rel} -p {proof.group(1)} lies inside a container-writable -w source {rw}")
    for l in code:
        if HOST_LEAK.search(l):
            bad.append(f"WEB-HOST-LEAK: {rel}: {l.strip()[:80]}")
        if HOST_BROWSER.search(l):
            bad.append(f"WEB-HOST-BROWSER: {rel} launches a browser on the host: {l.strip()[:80]}")
    reps, heres = runner_refs(text)
    for r in reps:
        if not (root / r.rstrip("/")).exists():
            bad.append(f"WEB-RUNNER-REF: {rel} names $R/{r}, which does not exist")
    for h in heres:
        if not (path.parent / h.rstrip("/")).exists():
            bad.append(f"WEB-RUNNER-REF: {rel} names $HERE/{h}, which does not exist")
    if bank_rel not in reps:
        bad.append(f"WEB-RUNNER-BANK: {rel} does not default to $R/{bank_rel}")
    if "verify_report.py" not in heres:
        bad.append(f"WEB-RUNNER-VERIFY: {rel} does not cross-check report.json with $HERE/verify_report.py")
    inner = re.search(r"\s--\s+sh\s+/work/inside/([\w.-]+)", inv)
    if not inner or inner.group(1) not in heres or INSIDE_MARKER not in (path.parent / inner.group(1)).read_text():
        bad.append(f"WEB-RUNNER-INSIDE: {rel} must run one of its own $HERE scripts in the container, carrying '{INSIDE_MARKER}'")
    else:
        for l in code_lines((path.parent / inner.group(1)).read_text()):
            if HOST_LEAK.search(l):
                bad.append(f"WEB-HOST-LEAK: {inner.group(1)}: {l.strip()[:80]}")
    return bad


def client_source(root):
    src = root / "clients/web/src"
    return "\n".join(p.read_text() for p in sorted(src.rglob("*.tsx")) if ".test." not in p.name) if src.is_dir() else ""


def selector_problems(where, sel, src, titles):
    m = re.fullmatch(r"role=(\w+)(?:\[name='([^']*)'\])?", sel)
    if m:
        role, name = m.groups()
        if name is None:
            return [] if f'role="{role}"' in src else [f"WEB-SELECTOR: {where} role={role} not in clients/web/src"]
        if name.startswith("Open "):
            out = [] if "aria-label={`Open ${" in src else [f"WEB-SELECTOR: {where} card label 'Open <title>' not in clients/web/src"]
            return out + ([] if name[5:] in titles else [f"WEB-FIXTURE: {where} title {name[5:]!r} is not a fixture title {sorted(titles)}"])
        return [] if (f">{name}<" in src or f'aria-label="{name}"' in src) else [f"WEB-SELECTOR: {where} accessible name {name!r} not in clients/web/src"]
    m = re.fullmatch(r"input\[(\w+)=([\w-]+)\]", sel)
    if m:
        attr, val = m.groups()
        return [] if attr in JSX_ATTR and f'{JSX_ATTR[attr]}="{val}"' in src else [f"WEB-SELECTOR: {where} {sel} not in clients/web/src"]
    return [f"WEB-SELECTOR: {where} unsupported selector form {sel!r}"]


def web_problems(qa, root, seen):
    bad = []
    src = client_source(root)
    if not src:
        bad.append("WEB-SELECTOR: clients/web/src missing: selectors cannot be resolved")
    titles = {k.rsplit(".", 1)[0] for k in FIXTURE_SHA}
    for b in sorted((qa / "web_banks").glob("*.yaml")):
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
        meta = doc.get("metadata")
        meta = meta if isinstance(meta, dict) else {}
        ec, es = meta.get("expected_cases"), meta.get("expected_steps")
        pinned = all(isinstance(v, int) and not isinstance(v, bool) for v in (ec, es))
        if meta.get("executed") is not True or not pinned:
            bad.append(f"WEB-META: {b.name} metadata needs executed: true and integer expected_cases/expected_steps")
        bad += runner_problems(b.name, meta.get("runner"), root, f"qa/helixqa/web_banks/{b.name}")
        cases = doc["test_cases"]
        if not isinstance(cases, list) or not cases:
            bad.append(f"CASES-EMPTY: {b.name}")
            continue
        nsteps = 0
        for c in cases:
            cid = c.get("id")
            if CASE_KEYS - c.keys():
                bad.append(f"CASE-FIELDS: {b.name}:{cid} missing {sorted(CASE_KEYS - c.keys())}")
            if set(c) - CASE_KEYS:
                bad.append(f"UNKNOWN-KEY: {b.name}:{cid} case keys {sorted(set(c) - CASE_KEYS)}")
            if cid in seen:
                bad.append(f"DUP-ID: {cid}")
            seen.add(cid)
            if "web" not in (c.get("platforms") or []):
                bad.append(f"WEB-PLATFORM: {b.name}:{cid} platforms {c.get('platforms')!r} lack 'web' (webrunner -platform web would exclude it)")
            if not c.get("steps"):
                bad.append(f"STEPS-EMPTY: {b.name}:{cid}")
                continue
            positive = False
            for s in c["steps"]:
                nsteps += 1
                where = f"{b.name}:{cid}:{s.get('name')}"
                if set(s) - WEB_STEP_KEYS:
                    bad.append(f"UNKNOWN-KEY: {where} step keys {sorted(set(s) - WEB_STEP_KEYS)}")
                m = re.fullmatch(r"playwright: (\w+) (\S.*)", str(s.get("action", "")))
                if not m or m.group(1).lower() not in WEB_VERBS:
                    bad.append(f"WEB-ACTION: {where} {s.get('action')!r}")
                    continue
                verb, arg = m.group(1).lower(), m.group(2)
                if verb == "navigate":
                    if not arg.startswith(WEB_ORIGIN):
                        bad.append(f"WEB-URL: {where} navigates to {arg!r}, not the container-private {WEB_ORIGIN}")
                    continue
                if verb in ("fill", "type"):
                    sel, _, val = arg.partition(" ")  # upstream splitSelectorValue splits at the FIRST whitespace
                    if sel.count("[") != sel.count("]") or sel.count("'") % 2 or not val:
                        bad.append(f"WEB-FILL: {where} selector {sel!r} is cut by upstream's first-whitespace split (value {val!r})")
                        continue
                    if val not in FILL_OK:
                        bad.append(f"CRED-FILL: {where} fill value not in the fixed throwaway allowlist")
                    arg = sel
                if verb == "press":
                    continue
                positive = positive or verb == "assertvisible"
                bad += selector_problems(where, arg, src, titles)
            if not positive:
                bad.append(f"WEB-ORACLE: {b.name}:{cid} has no positive assertVisible step")
        if pinned and (len(cases), nsteps) != (ec, es):
            bad.append(f"WEB-PIN: {b.name} has {len(cases)} cases / {nsteps} steps, metadata pins {ec} / {es}")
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


WEB_BANK = "web_banks/helix-web.yaml"
WEB_RUNNER = "tests/helixqa_web/run_web_bank.sh"


def copy_root(dst):
    """A throw-away repo copy holding exactly what validate() reads: qa/helixqa, the http isolation runner, router.go,
    clients/web/src and every file the REAL web runner names ($R/..., $HERE/...). Mutants edit only this copy."""
    shutil.copytree(ROOT / "qa/helixqa", dst / "qa/helixqa", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "clients/web/src", dst / "clients/web/src")
    files = {ISOLATION_RUNNER, "server/internal/httpapi/router.go", CONTAINER_RUNNER, WEB_RUNNER}
    if (ROOT / WEB_RUNNER).is_file():
        reps, heres = runner_refs((ROOT / WEB_RUNNER).read_text())
        files |= {r for r in reps if not r.startswith(("qa/helixqa/", "clients/web"))} | {"tests/helixqa_web/" + h for h in heres}
    for f in sorted(files):
        if (ROOT / f).is_file():
            (dst / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / f, dst / f)
    (dst / "clients/web").mkdir(parents=True, exist_ok=True)


class Mutants(unittest.TestCase):
    """Each mutant is applied to a fresh copy; the rule named must be the one that fires."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "root"
        self.qa = self.root / "qa/helixqa"
        copy_root(self.root)

    def tearDown(self):
        self._td.cleanup()

    def kills(self, rule, mutator):
        mutator()
        probs = validate(self.qa, root=self.root)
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
        self.assertEqual(validate(self.qa, root=self.root), [])

    # reviewer R1-R6 and the first-round mutants all required a host runner to exist: it may not
    def test_host_runner_file_any_name(self):
        for name in ("run_helixqa_banks.sh", "runner.py", "banks/extra.sh"):
            with self.subTest(name=name):
                (self.qa / name).write_text("echo x\n")
                self.assertTrue(any(p.startswith("HOST-RUNNER:") for p in validate(self.qa, root=self.root)))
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
        self.assertTrue(any(p.startswith("BANK-SHAPE:") for p in validate(self.qa, root=self.root)))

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
        self.assertTrue(any(x.startswith("FIXTURE-ORACLE:") for x in validate(self.qa, root=self.root)))

    # web bank (HRD-038): the bank
    def wcase(self, cid, fn):
        return self.doc(WEB_BANK, lambda d: fn(self.case(d, cid)))

    def test_W_skip_step(self):
        self.kills("UNKNOWN-KEY", self.wcase("HLX-WEB-001", lambda c: c["steps"][0].update({"_skip": True})))

    def test_W_requires_env(self):
        self.kills("UNKNOWN-KEY", self.wcase("HLX-WEB-002", lambda c: c.__setitem__("requires_env", ["HQ_NEVER_SET"])))

    def test_W_http_step_in_web_bank(self):
        self.kills("WEB-ACTION", self.text(WEB_BANK, "playwright: waitFor role=alert", "http: GET /v1/works"))

    def test_W_unknown_verb(self):
        self.kills("WEB-ACTION", self.text(WEB_BANK, "playwright: waitFor role=alert", "playwright: hover role=alert"))

    def test_W_external_url(self):
        self.kills("WEB-URL", self.text(WEB_BANK, 'action: "playwright: navigate http://127.0.0.1:4173/", expected: "client loads', 'action: "playwright: navigate https://example.com/", expected: "client loads'))

    def test_W_host_url(self):
        self.kills("WEB-URL", self.text(WEB_BANK, 'action: "playwright: navigate http://127.0.0.1:4173/", expected: "client reloads', 'action: "playwright: navigate http://127.0.0.1:38191/", expected: "client reloads'))

    def test_W_fill_selector_with_space(self):
        self.kills("WEB-FILL", self.text(WEB_BANK, "playwright: fill input[type=search] hq-comic", "playwright: fill input[aria-label='Search library'] hq-comic"))

    def test_W_fill_real_password(self):
        self.kills("CRED-FILL", self.text(WEB_BANK, "fill input[type=password] hq-password", "fill input[type=password] Tr0ub4dor&3xyzQ"))

    def test_W_platform(self):
        self.kills("WEB-PLATFORM", self.wcase("HLX-WEB-002", lambda c: c.__setitem__("platforms", ["android"])))

    def test_W_negative_only_case(self):
        self.kills("WEB-ORACLE", self.text(WEB_BANK, "playwright: assertVisible role=button[name='Open hq-comic']\", expected: \"comic still", "playwright: assertNotVisible role=button[name='Open hq-notes']\", expected: \"comic still"))

    def test_W_pin_steps(self):
        self.kills("WEB-PIN", self.text(WEB_BANK, "expected_steps: 17", "expected_steps: 16"))

    def test_W_pin_bool(self):
        self.kills("WEB-META", self.text(WEB_BANK, "expected_cases: 2", "expected_cases: true"))

    def test_W_not_executed(self):
        self.kills("WEB-META", self.text(WEB_BANK, "executed: true", "executed: false"))

    def test_W_title_not_a_fixture(self):
        self.kills("WEB-FIXTURE", self.text(WEB_BANK, "assertVisible role=button[name='Open hq-notes']", "assertVisible role=button[name='Open hq-missing']"))

    def test_W_name_not_in_client(self):
        self.kills("WEB-SELECTOR", self.text(WEB_BANK, "click role=button[name='Save']", "click role=button[name='Sign in']"))

    def test_W_input_not_in_client(self):
        self.kills("WEB-SELECTOR", self.text(WEB_BANK, "fill input[autocomplete=username] hq-reader", "fill input[type=email] hq-reader"))

    def test_W_client_source_missing(self):
        self.kills("WEB-SELECTOR", lambda: shutil.rmtree(self.root / "clients/web/src"))

    def test_W_web_bank_in_http_dir(self):
        def f():
            (self.qa / WEB_BANK).rename(self.qa / "banks/helix-web.yaml")
        self.kills("ACTION-FORM", f)

    def test_W_dup_id_across_dirs(self):
        self.kills("DUP-ID", self.text(WEB_BANK, "id: HLX-WEB-002", "id: HLX-AUTH-001"))

    def test_W_secret_shape(self):
        self.kills("SECRET-SHAPE", self.text(WEB_BANK, "# SPDX-License-Identifier: Apache-2.0", "# ghp_" + "a" * 36))

    # web bank (HRD-038): the runner it names
    def rtext(self, rel, old, new):
        def f():
            p = self.root / rel
            s = p.read_text()
            self.assertIn(old, s)
            p.write_text(s.replace(old, new, 1))
        return f

    def test_W_runner_missing(self):
        self.kills("WEB-RUNNER", self.text(WEB_BANK, "runner: \"tests/helixqa_web/run_web_bank.sh\"", "runner: \"tests/helixqa_web/nope.sh\""))

    def test_W_runner_escapes_repo(self):
        self.kills("WEB-RUNNER", self.text(WEB_BANK, "runner: \"tests/helixqa_web/run_web_bank.sh\"", "runner: \"../run_web_bank.sh\""))

    def test_W_runner_on_host(self):
        self.kills("WEB-RUNNER-ISOLATION", self.rtext(WEB_RUNNER, '"$R/tools/isolation/run_container.sh"', 'bash'))

    def test_W_container_runner_missing(self):
        self.kills("WEB-RUNNER-ISOLATION", lambda: (self.root / CONTAINER_RUNNER).unlink())

    def test_W_container_name(self):
        self.kills("WEB-RUNNER-ISOLATION", self.rtext(WEB_RUNNER, "-n hrdiso-hrd038", "-n web-hrd038"))

    def test_W_no_raw_capture(self):
        self.kills("WEB-RUNNER-RAW", self.rtext(WEB_RUNNER, ' -o "$RAW"', ""))

    def test_W_proof_in_rw_dir(self):
        self.kills("WEB-RUNNER-PROOF", self.rtext(WEB_RUNNER, '-p "$HW/container_proof.json"', '-p "$OUT/container_proof.json"'))

    def test_W_no_proof(self):
        self.kills("WEB-RUNNER-PROOF", self.rtext(WEB_RUNNER, ' -p "$HW/container_proof.json"', ""))

    def test_W_host_network(self):
        self.kills("WEB-HOST-LEAK", self.rtext(WEB_RUNNER, "-m 1536m", "--network=host -m 1536m"))

    def test_W_host_display(self):
        self.kills("WEB-HOST-LEAK", self.rtext(WEB_RUNNER, '-e BANK=/work/banks/bank.yaml', '-e DISPLAY=:0 -e BANK=/work/banks/bank.yaml'))

    def test_W_inside_display(self):
        self.kills("WEB-HOST-LEAK", self.rtext("tests/helixqa_web/inside_web_bank.sh", "set -eu\n", "set -eu\nexport DISPLAY=:0\n"))

    def test_W_host_browser(self):
        self.kills("WEB-HOST-BROWSER", self.rtext(WEB_RUNNER, "set -eu\n", "set -eu\nchromium --headless about:blank &\n"))

    def test_W_dangling_repo_ref(self):
        self.kills("WEB-RUNNER-REF", self.rtext(WEB_RUNNER, '"$R/tools/isolation/start_server.sh" start', '"$R/tools/isolation/no_such_server.sh" start'))

    def test_W_dangling_here_ref(self):
        self.kills("WEB-RUNNER-REF", lambda: (self.root / "tests/helixqa_web/verify_report.py").unlink())

    def test_W_runner_default_bank(self):
        self.kills("WEB-RUNNER-BANK", self.rtext(WEB_RUNNER, "$R/qa/helixqa/web_banks/helix-web.yaml", "$R/qa/helixqa/banks/helix-auth.yaml"))

    def test_W_no_report_cross_check(self):
        self.kills("WEB-RUNNER-VERIFY", self.rtext(WEB_RUNNER, '"$HERE/verify_report.py"', '"$HERE/inside_web_bank.sh"'))

    def test_W_inside_marker(self):
        self.kills("WEB-RUNNER-INSIDE", self.rtext("tests/helixqa_web/inside_web_bank.sh", INSIDE_MARKER, "# runs anywhere"))

    def test_W_comment_is_not_code(self):
        # a leak mentioned only in a comment is documentation, never a finding (false-positive guard, 11.4.201(1))
        self.rtext(WEB_RUNNER, "set -eu\n", "set -eu\n# never use --network=host or DISPLAY=: chromium runs only in the container\n")()
        self.assertEqual(validate(self.qa, root=self.root), [])


if __name__ == "__main__":
    unittest.main()
