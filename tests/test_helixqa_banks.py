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
    container-private preview origin, fill selectors without whitespace, fill values from a fixed throwaway allowlist PER FIELD
    (a credential never goes into the search box), at least one positive assertVisible per case, pinned expected_cases/
    expected_steps equal to the real counts AND to this validator's own lock (WEB_PINS), selectors that resolve in
    clients/web/src and card titles that are fixture titles; metadata.executed is false with the live run OWED to an HRD item
    that exists and is open in docs/workable_items.db, or true (and then no OWED live_run) only with live_evidence: a real
    directory under evidence/ (no symlink on the way and none anywhere below it, no special file), sealed by a SHA256SUMS
    that verifies, whose lines are "<sha256>  ./<relative path>" with no empty, dot, hidden or absolute component and no
    repeated path, and which seals EVERY file of the directory, whose host-written verify_report.txt ENDS with
    "verify_report: 0 defect(s)" / "exit=0", has no FAIL line, and carries six sha256 stamps of which FIVE are compared:
    the current runner, the current verify_report.py, this bank's test_cases (host_bank_cases_sha256), the sealed
    report.json and container proof (an hrdiso-* container, network none, bank mount read-only); host_bank_sha256 is
    format-checked only (informational: setting executed: true rewrites the bank file itself, so the stamp of the file
    cannot be compared), with the report re-verified here against this bank. Offline
    this proves consistency, not provenance: a deliberate forger who writes every file and stamp consistently is not caught
    (that needs the 11.4.268 evidence chain, not built); the runner named in
    metadata.runner exists, starts the browser ONLY through tools/isolation/run_container.sh (hrdiso-* name, raw-capture -o,
    container proof -p outside every rw bind after resolving simple variable assignments), names no browser and drives no
    container engine outside that invocation (except the read-only `podman ps` check), carries no host display/network leak,
    sets pipefail, validates ISO_WORK (bindcheck.iso_error) before its first recursive delete, refuses a tainted output tree
    ($SIO scan --allow), then applies the publish tree policy ($HERE/publish_web.py, before it publishes anything), every `$R/` / `$HERE/` path it names exists, its default bank is this bank, its in-container script
    carries the isolation marker, mounts the bank read-only, and cross-checks report.json with verify_report.py against the
    host-only copy $HB (never a bind source, as far as its sources resolve lexically).
  These runner rules are lexical (a shell script is not executed here); tests/test_run_web_bank.py executes the runner with
  a fake podman (UNIT-CLASS).
It does NOT prove the banks pass against a live server: that needs qa/isolation/run_helixqa_container.sh (http banks) and
tests/helixqa_web/run_web_bank.sh (web banks), both container runs (UNCONFIRMED here).

Run: python3 -m unittest tests.test_helixqa_banks   (needs PyYAML; no network, no container, no GUI)
Every problem is "RULE: detail"; each mutant test asserts WHICH rule fired.
"""
import base64
import os
import hashlib
import json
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
# fill values per selector (review round 1 of PR #46, m2/B1): the throwaway login of start_server.sh MODE=hq goes ONLY into its
# own field, and the search box only takes the search term, so a credential can never be typed into a search field
FILL_BY_SELECTOR = {"input[autocomplete=username]": {"hq-reader"}, "input[type=password]": {"hq-password"}, "input[type=search]": {"hq-comic"}}
# case / step counts per web bank, held HERE and not only in the bank (m2/B5): a bank that drops a step and re-pins its own
# metadata still fails until this lock is changed too, so every shrink is a visible edit of the validator
WEB_PINS = {"helix-web.yaml": (2, 17)}
LIVE_RUN_OWED = re.compile(r"^OWED: .*?\b(HRD-\d{3,})\b")  # executed: false must name the tracked item that owes the live run
ITEMS_DB = "docs/workable_items.db"
TERMINAL_STATUS = re.compile(r"^(Completed|Fixed|Implemented|Obsolete|Done|Closed|Won't)|Fixed\.md", re.I)
STAMPS = ("runner_sha256", "verify_report_sha256", "host_bank_sha256", "host_bank_cases_sha256", "report_sha256", "proof_sha256")
JSX_ATTR = {"autocomplete": "autoComplete", "type": "type"}
INSIDE_MARKER = "# isolation: runs-inside-container"
HOST_LEAK = re.compile(r"--net(?:work)?[= ]host|\bDISPLAY=|WAYLAND_DISPLAY|XAUTHORITY|\bxhost\b|/tmp/\.X11-unix|--privileged")
HOST_BROWSER = re.compile(r"\b(?:chromium(?:-browser)?|google-chrome\S*|firefox|npx\s+playwright|xvfb-run)\b|--remote-debugging-port", re.I)
# outside the run_container.sh invocation a runner may not name a browser binary or cache at all, however computed (m1/V4) ...
BROWSER_TOKEN = re.compile(r"ms-playwright|chrome|chromium|headless_shell|PLAYWRIGHT_BROWSERS_PATH", re.I)
# ... nor drive a container engine directly (m1/V18); the one read-only exception is the "no other hrdiso-*" check
CONTAINER_CLI = re.compile(r"\b(?:podman|docker|nerdctl|buildah|crun|runc)\b")
PODMAN_PS_OK = re.compile(r'^\[ -z "\$\(podman ps -q --filter name=hrdiso\)" \] \|\| \{[^{}]*exit [1-9]\d*; \}$')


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


def statements(code):
    """[(first_index, last_index, text)]: code lines with backslash continuations joined."""
    out, i = [], 0
    while i < len(code):
        j, parts = i, [code[i]]
        while parts[-1].rstrip().endswith("\\") and j + 1 < len(code):
            j += 1
            parts.append(code[j])
        out.append((i, j, " ".join(p.rstrip().rstrip("\\") for p in parts)))
        i = j + 1
    return out


def runner_statement(code):
    """(first, last, text) of the runner's `run_container.sh` command; None when absent."""
    for st in statements(code):
        if re.search(r'"\$R/' + re.escape(CONTAINER_RUNNER) + r'"', st[2]):
            return st
    return None


def runner_invocation(code):
    """The `run_container.sh` command of the runner, continuation lines joined; None when absent."""
    st = runner_statement(code)
    return st[2] if st else None


def simple_assignments(code):
    """{NAME: value} for variables assigned exactly once, to a literal or plain $VAR text (no $( or ${ ); others unresolved."""
    seen = {}
    for l in code:
        for m in re.finditer(r"(?:^|[;\s])([A-Za-z_]\w*)=(\"[^\"]*\"|[^\s;]*)", l.strip()):
            seen.setdefault(m.group(1), []).append(m.group(2).strip('"'))
    return {k: v[0] for k, v in seen.items() if len(v) == 1 and "$(" not in v[0] and "${" not in v[0]}


def expand(text, env):
    """Resolve $NAME / ${NAME} from simple_assignments; unknown names stay as written."""
    for _ in range(8):
        new = re.sub(r"\$\{?([A-Za-z_]\w*)\}?", lambda m: env.get(m.group(1), m.group(0)), text)
        if new == text:
            return new
        text = new
    return text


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
    st = runner_statement(code)
    inv = st[2] if st else None
    if inv is None or not (root / CONTAINER_RUNNER).is_file() or not re.search(r"\s-n\s+hrdiso-[\w-]+", inv):
        return [f"WEB-RUNNER-ISOLATION: {rel} does not start the browser through {CONTAINER_RUNNER} -n hrdiso-*"]
    first, last = st[0], st[1]
    if not re.search(r"\s-o\s", inv):
        bad.append(f"WEB-RUNNER-RAW: {rel} parses/stores container output but does not use the raw-capture mode -o (attached mode refuses without a terminal, exit 67)")
    env = simple_assignments(code)  # m1/V3: `HW=$OUT/x` must not move the proof under -w "$OUT" by a rename
    proof = re.search(r'\s-p\s+"([^"]+)"', inv)
    rw = [expand(w, env) for w in re.findall(r'\s-w\s+"([^":]+):', inv)]
    if not proof:
        bad.append(f"WEB-RUNNER-PROOF: {rel} writes no container isolation proof (-p)")
    elif any(expand(proof.group(1), env) == w or expand(proof.group(1), env).startswith(w.rstrip("/") + "/") for w in rw):
        bad.append(f"WEB-RUNNER-PROOF: {rel} -p {proof.group(1)} lies inside a container-writable -w source {rw}")
    for i, l in enumerate(code):
        if HOST_LEAK.search(l):
            bad.append(f"WEB-HOST-LEAK: {rel}: {l.strip()[:80]}")
        if HOST_BROWSER.search(l) or (not first <= i <= last and BROWSER_TOKEN.search(l)):
            bad.append(f"WEB-HOST-BROWSER: {rel} names a browser outside the container invocation: {l.strip()[:80]}")
        if not first <= i <= last and CONTAINER_CLI.search(l) and not PODMAN_PS_OK.match(l.strip()):
            bad.append(f"WEB-RUNNER-DIRECT-CONTAINER: {rel} drives a container engine outside {CONTAINER_RUNNER}: {l.strip()[:80]}")
    # m6: a pipeline failure (sanitize | put) must not be masked; m7: ISO_WORK is validated before anything is deleted
    if not any(re.fullmatch(r"set -(?:eu|ue)o pipefail|set -o pipefail", l.strip()) and i < first for i, l in enumerate(code)):
        bad.append(f"WEB-RUNNER-PIPEFAIL: {rel} has no `set -o pipefail` before the container run")
    stmts = statements(code)
    iso = next((a for a, _, t in stmts if "bindcheck" in t and "iso_error(" in t and re.search(r"\|\|\s*exit [1-9]\d*\s*$", t)), None)
    rm = next((a for a, _, t in stmts if re.search(r"\brm\s+-\w*r", t)), None)
    if iso is None or (rm is not None and rm < iso):
        bad.append(f"WEB-RUNNER-ISO: {rel} must refuse (exit) on bindcheck.iso_error(ISO_WORK) before its first recursive delete")
    # m1/V11: after the container stopped, $OUT is scanned for links / special / non-allow-listed files and the run refused
    if not re.search(r'^SIO="python3 -I \$R/tools/isolation/safe_io\.py"(?:;|$)', "\n".join(l.strip() for l in code), re.M) or not any(
            i > last and re.fullmatch(r'\$SIO scan "\$OUT" --allow \|\| \{[^{}]*exit [1-9]\d*; \}', l.strip()) for i, l in enumerate(code)):
        bad.append(f"WEB-RUNNER-TAINT: {rel} does not refuse a tainted output tree ($SIO scan \"$OUT\" --allow || {{ ...; exit N; }}) after the container run")
    # review round 4 (G5): the tree policy runs after the scan and before the host publishes anything into $OUT
    scan_i = next((i for i, l in enumerate(code) if i > last and l.strip().startswith('$SIO scan "$OUT" --allow')), None)
    pub_i = next((i for i, l in enumerate(code) if i > last and re.fullmatch(
        r'python3 -I "\$HERE/publish_web\.py" "\$OUT" \|\| \{[^{}]*exit [1-9]\d*; \}', l.strip())), None)
    put_i = next((i for i, l in enumerate(code) if i > last and re.search(r'\$SIO put "\$OUT"', l)), None)
    if pub_i is None or scan_i is None or pub_i < scan_i or (put_i is not None and put_i < pub_i):
        bad.append(f"WEB-RUNNER-PUBLISH: {rel} must run python3 -I \"$HERE/publish_web.py\" \"$OUT\" || {{ ...; exit N; }} after the "
                   f"tainted-tree scan and before it publishes anything into $OUT")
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
    elif not re.search(r'\$HERE/verify_report\.py" "\$OUT/shots" --bank "\$HB"', "\n".join(code)) or \
            not re.search(r'(?:^|;\s*)HB=\$HW/bank\.yaml; cp "\$BANK" "\$HB"', "\n".join(code), re.M):
        bad.append(f"WEB-RUNNER-VERIFY: {rel} must pass the host-only bank copy (HB=$HW/bank.yaml; cp \"$BANK\" \"$HB\"; --bank \"$HB\") to verify_report.py (I1, I4)")
    # I4: the container's bank copy is read-only, and the host-only copy is never below a bind source
    binds = re.findall(r'\s-([rw])\s+"([^":]+):([^"]+)"', inv)
    hb = expand("$HB", env)
    if [m for m, _, dst in binds if dst == "/work/banks"] != ["r"]:
        bad.append(f"WEB-RUNNER-BANK-RO: {rel} must mount the bank exactly once, read-only (-r \"...:/work/banks\")")
    for _, src, _ in binds:
        sx = expand(src, env).rstrip("/")
        if hb != "$HB" and (hb == sx or hb.startswith(sx + "/")):  # unresolved names compare as written
            bad.append(f"WEB-RUNNER-BANK-RO: {rel} mounts {src}, which holds the host-only bank copy $HB")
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


def item_status(root, item):
    """status of a tracked item in docs/workable_items.db (read-only), None when absent; raises OSError when unreadable."""
    import sqlite3
    db = root / ITEMS_DB
    if not db.is_file():
        raise OSError(f"{ITEMS_DB} missing")
    con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        row = con.execute("select status from items where atm_id = ?", (item,)).fetchone()
    finally:
        con.close()
    return row[0] if row else None


def sha_file(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def evidence_dir(root, ev):
    """the live_evidence directory, or an error: a relative path below evidence/, no '..', no symlink on any component."""
    if not isinstance(ev, str) or not ev.startswith("evidence/") or ".." in ev.split("/") or "\\" in ev:
        return None, "live_evidence must be a relative path below evidence/"
    p = root
    for part in [x for x in ev.split("/") if x]:
        p = p / part
        if p.is_symlink():
            return None, f"live_evidence {ev} goes through the symlink {p.relative_to(root)}"
    if not p.is_dir():
        return None, f"live_evidence {ev} is not a directory"
    return p, None


def live_evidence_problems(root, ev, meta, bank_path):
    """problems of an executed: true claim; [] only when every check below holds (see the module docstring)."""
    d, err = evidence_dir(root, ev)
    if err:
        return [err]
    need = ("verify_report.txt", "container_proof.json", "shots/report.json", "SHA256SUMS")
    # review round 3, m-R3-2 (B1): no symlink and no special file ANYWHERE below the evidence root
    files = set()
    for dp, dns, fns in os.walk(d):
        for n in dns + fns:
            q = Path(dp) / n
            if q.is_symlink():
                return [f"{ev}/{q.relative_to(d)} is a symlink below the evidence root"]
            if n in fns and not q.is_file():
                return [f"{ev}/{q.relative_to(d)} is not a regular file"]
        files |= {str((Path(dp) / n).relative_to(d)) for n in fns}
    for f in need:  # a symlinked need file was already refused by the walk above (round 4 removed the shadowed clause)
        if not (d / f).is_file():
            return [f"{ev}/{f} is missing or not a regular file"]
    sums = {}
    for line in (d / "SHA256SUMS").read_text(errors="replace").splitlines():
        # B3: every component non-empty, never "." / ".." / hidden / absolute (seal_evidence.sh writes "./<rel>" lines)
        m = re.fullmatch(r"([0-9a-f]{64})  \./([A-Za-z0-9_][\w.-]*(?:/[A-Za-z0-9_][\w.-]*)*)", line, re.ASCII)
        if not m:
            return [f"{ev}/SHA256SUMS has a malformed line {line[:60]!r}"]
        if m.group(2) in sums:  # B4: a repeated key never silently lets the last line win
            return [f"{ev}/SHA256SUMS seals {m.group(2)} twice"]
        sums[m.group(2)] = m.group(1)
    # the three required files exist (checked above), so the every-file-sealed rule below also covers a missing seal line
    # for them (round 4 removed the round-3 per-file loop it shadowed)
    unsealed = sorted(files - set(sums) - {"SHA256SUMS"})
    if unsealed:
        return [f"{ev}/{unsealed[0]} is not sealed in SHA256SUMS (every evidence file must be)"]
    for f, h in sums.items():
        q = d / f
        if q.is_symlink() or not q.is_file() or sha_file(q) != h:
            return [f"{ev}/{f} does not match SHA256SUMS (missing, symlink or changed after sealing)"]
    lines = (d / "verify_report.txt").read_text(errors="replace").splitlines()
    body = [l for l in lines if l.strip()]
    if body[-2:] != ["verify_report: 0 defect(s)", "exit=0"] or any(l.startswith("FAIL") for l in lines) or \
            sum(l.startswith("verify_report: ") for l in lines) != 1 or sum(l.startswith("exit=") for l in lines) != 1:
        return [f"{ev}/verify_report.txt is not ONE clean run ending in 'verify_report: 0 defect(s)' / 'exit=0' with no FAIL line"]
    st = {}
    for l in lines:
        k, _, v = l.partition("=")
        if k in STAMPS:
            if k in st or not re.fullmatch(r"[0-9a-f]{64}", v):
                return [f"{ev}/verify_report.txt stamp {k} is repeated or not a sha256"]
            st[k] = v
    if set(st) != set(STAMPS):
        return [f"{ev}/verify_report.txt lacks the stamps {sorted(set(STAMPS) - set(st))} (a runner that predates them, or a typed file)"]
    runner = root / meta["runner"]
    cases = yaml.safe_load(bank_path.read_text())["test_cases"]
    want = {"runner_sha256": sha_file(runner), "verify_report_sha256": sha_file(runner.parent / "verify_report.py"),
            "host_bank_cases_sha256": hashlib.sha256(json.dumps(cases, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest(),
            "report_sha256": sha_file(d / "shots/report.json"), "proof_sha256": sha_file(d / "container_proof.json")}
    for k, v in want.items():
        if st[k] != v:
            return [f"{ev}/verify_report.txt {k} {st[k][:12]}... != {v[:12]}... (another runner, verify_report, bank or report)"]
    if meta.get("runner_sha256") != want["runner_sha256"]:
        return [f"metadata.runner_sha256 does not match the current {meta['runner']}"]
    try:
        proof = json.loads((d / "container_proof.json").read_text())
    except ValueError:
        proof = None
    binds = proof.get("binds") if isinstance(proof, dict) else None
    if not isinstance(proof, dict) or not str(proof.get("name", "")).startswith("hrdiso-") or proof.get("network_mode") != "none" \
            or proof.get("privileged") is not False or not isinstance(binds, list) or \
            [b.split(":")[2].split(",")[0] if len(str(b).split(":")) > 2 else "?" for b in binds if ":/work/banks:" in str(b)] != ["ro"]:
        return [f"{ev}/container_proof.json is not an hrdiso-* container with network none, unprivileged, bank mounted read-only once"]
    import importlib.util  # the verify_report.py next to THIS runner (a mutant copy in the tests), loaded from its path
    spec = importlib.util.spec_from_file_location(f"verify_report_{abs(hash(str(runner.parent)))}", runner.parent / "verify_report.py")
    vr = importlib.util.module_from_spec(spec); spec.loader.exec_module(vr)
    errs = vr.verify(str(d / "shots"), expect=vr.bank_counts(str(bank_path))[0], sel=vr.bank_selection(str(bank_path)))
    return [f"{ev}/shots does not re-verify against this bank: {errs[0]}"] if errs else []


def meta_problems(name, meta, pinned, root, bank_path=None):
    """WEB-META (review round 1 of PR #46, I3; round 2, m-R2-2): `executed` is a claim about THIS runner revision.
    false is the honest provisional state and must name, in live_run "OWED: ... HRD-nnn ...", an item that exists and is
    open in docs/workable_items.db. true must not still say OWED and passes only live_evidence_problems(): consistency of a
    sealed evidence dir with the current runner, verify_report.py and bank (see the module docstring for what it does NOT
    prove)."""
    ex = meta.get("executed")
    if not isinstance(ex, bool) or not pinned:
        return [f"WEB-META: {name} metadata needs a boolean executed and integer expected_cases/expected_steps"]
    lr = meta.get("live_run")
    if ex is False:
        m = LIVE_RUN_OWED.match(lr) if isinstance(lr, str) else None
        if not m:
            return [f"WEB-META: {name} executed: false needs live_run: \"OWED: ... HRD-nnn ...\" naming the item that owes the live run"]
        try:
            status = item_status(root, m.group(1))
        except OSError as e:
            return [f"WEB-META: {name} cannot confirm {m.group(1)}: {e}"]
        if status is None or TERMINAL_STATUS.search(status):
            return [f"WEB-META: {name} live_run names {m.group(1)}, which is {'not in ' + ITEMS_DB if status is None else 'closed (' + status + ')'}"]
        return []
    if isinstance(lr, str) and lr.lstrip().upper().startswith("OWED"):
        return [f"WEB-META: {name} executed: true contradicts live_run {lr[:40]!r} (still OWED)"]
    if not isinstance(meta.get("runner"), str) or not (root / meta["runner"]).is_file() or bank_path is None:
        return [f"WEB-META: {name} executed: true needs an existing metadata.runner"]
    return [f"WEB-META: {name} executed: true but {p}" for p in live_evidence_problems(root, meta.get("live_evidence"), meta, bank_path)]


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
        bad += meta_problems(b.name, meta, pinned, root, b)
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
                    if val not in FILL_BY_SELECTOR.get(sel, set()):
                        bad.append(f"CRED-FILL: {where} fill value not in the fixed throwaway allowlist for {sel!r}")
                    arg = sel
                if verb == "press":
                    continue
                positive = positive or verb == "assertvisible"
                bad += selector_problems(where, arg, src, titles)
            if not positive:
                bad.append(f"WEB-ORACLE: {b.name}:{cid} has no positive assertVisible step")
        if pinned and (len(cases), nsteps) != (ec, es):
            bad.append(f"WEB-PIN: {b.name} has {len(cases)} cases / {nsteps} steps, metadata pins {ec} / {es}")
        if WEB_PINS.get(b.name) != (len(cases), nsteps):
            bad.append(f"WEB-PIN-LOCK: {b.name} has {len(cases)} cases / {nsteps} steps; the validator's lock is {WEB_PINS.get(b.name)}")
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
    files = {ISOLATION_RUNNER, "server/internal/httpapi/router.go", CONTAINER_RUNNER, WEB_RUNNER, ITEMS_DB}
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

    # I3: executed is a claim about THIS runner revision
    def test_W_executed_true_without_evidence(self):
        self.kills("WEB-META", self.wmeta(lambda m: (m.__setitem__("executed", True), m.pop("live_run"))))

    def test_W_executed_not_bool(self):
        self.kills("WEB-META", self.wmeta(lambda m: m.__setitem__("executed", "yes")))

    def test_W_provisional_without_owed_item(self):
        self.kills("WEB-META", self.wmeta(lambda m: m.__setitem__("live_run", "OWED: someday")))

    def test_W_provisional_without_live_run(self):
        self.kills("WEB-META", self.wmeta(lambda m: m.pop("live_run")))

    def live_evidence(self, mode="ok", proof=None, verify=None, seal=True, rel="evidence/HRD-038-live"):
        """a live_evidence dir shaped like run_web_bank.sh output: mkreport.py (UNIT-CLASS fake) report from THIS bank,
        a container proof, verify_report.txt = the runner's stamps + the real verify_report.py CLI output + exit line, sealed
        by the real seal_evidence.sh. Returns the metadata update of an executed: true claim."""
        d = self.root / rel
        d.mkdir(parents=True)
        bank, runner = self.qa / WEB_BANK, self.root / WEB_RUNNER
        subprocess.run([sys.executable, "-I", str(ROOT / "tests/helixqa_web/unit_fakes/mkreport.py"), str(d), mode, str(bank)], check=True)
        (d / "container_proof.json").write_text(json.dumps(proof or {
            "name": "hrdiso-hrd038", "network_mode": "none", "privileged": False,
            "binds": ["/iso/hrd038/banks:/work/banks:ro,rprivate,rbind", "/ev/out:/out:rw,rprivate,rbind"]}, indent=2) + "\n")
        if verify is None:
            r = subprocess.run([sys.executable, "-I", str(runner.parent / "verify_report.py"), str(d / "shots"), "--bank", str(bank)],
                               capture_output=True, text=True)
            verify = "".join(f"{k}={sha_file(f)}\n" for k, f in (("runner_sha256", runner), ("verify_report_sha256", runner.parent / "verify_report.py"),
                             ("host_bank_sha256", bank), ("report_sha256", d / "shots/report.json"), ("proof_sha256", d / "container_proof.json")))
            verify += r.stdout + f"exit={r.returncode}\n"
        elif verify == "forged-clean":  # every stamp consistent, the verdict typed clean
            cases = yaml.safe_load(bank.read_text())["test_cases"]
            digest = hashlib.sha256(json.dumps(cases, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()
            verify = "".join(f"{k}={sha_file(f)}\n" for k, f in (("runner_sha256", runner), ("verify_report_sha256", runner.parent / "verify_report.py"),
                             ("host_bank_sha256", bank), ("report_sha256", d / "shots/report.json"), ("proof_sha256", d / "container_proof.json")))
            verify += f"host_bank_cases_sha256={digest}\nverify_report: 0 defect(s)\nexit=0\n"
        (d / "verify_report.txt").write_text(verify)
        if seal:
            subprocess.run(["bash", str(ROOT / "tools/isolation/seal_evidence.sh"), str(d)], check=True, capture_output=True)
        sha = sha_file(runner)
        return lambda m: (m.update({"executed": True, "live_evidence": rel, "runner_sha256": sha}), m.pop("live_run", None))

    def test_W_executed_true_with_current_evidence_is_clean(self):
        # golden-FALSE (11.4.201(1)): a claim backed by a sealed, stamped, re-verifying run of the CURRENT runner passes
        self.wmeta(self.live_evidence())()
        self.assertEqual(validate(self.qa, root=self.root), [])

    def test_W_executed_true_old_runner_evidence(self):
        ok = self.live_evidence()
        self.kills("WEB-META", self.wmeta(lambda m: (ok(m), m.__setitem__("runner_sha256", "0" * 64))))

    def test_W_executed_true_evidence_of_an_older_runner(self):
        # the stamps were made by another runner revision: the evidence is not evidence for this one
        ok = self.live_evidence()
        self.kills("WEB-META", lambda: (self.rtext(WEB_RUNNER, "set -euo pipefail\n", "set -euo pipefail\n# newer revision\n")(), self.wmeta(lambda m: ok(m) or m.__setitem__("runner_sha256", sha_file(self.root / WEB_RUNNER)))()))

    def test_W_executed_true_other_verify_report(self):
        ok = self.live_evidence()
        self.kills("WEB-META", lambda: (self.rtext("tests/helixqa_web/verify_report.py", "import hashlib", "import hashlib  # changed")(), self.wmeta(ok)()))

    def test_W_executed_true_dirty_evidence(self):
        self.kills("WEB-META", self.wmeta(self.live_evidence(mode="shrunk")))

    def test_W_executed_true_evidence_outside_evidence_dir(self):
        ok = self.live_evidence()
        self.kills("WEB-META", self.wmeta(lambda m: (ok(m), m.__setitem__("live_evidence", "qa/helixqa"))))

    # review round 2, m-R2-2: reviewer attacks A2, A2b, A6, A7, A8, A9, A10 (rev-pr46b/tools/rev_meta_attacks.py), each refused
    def test_W_A2_fabricated_evidence(self):
        d = self.root / "evidence/fab"; (d / "shots").mkdir(parents=True)
        for f in ("verify_report.txt", "container_proof.json", "shots/report.json"):
            (d / f).write_text("{}")
        (d / "verify_report.txt").write_text("verify_report: 0 defect(s)\nexit=0\n")
        subprocess.run(["bash", str(ROOT / "tools/isolation/seal_evidence.sh"), str(d)], check=True, capture_output=True)
        sha = sha_file(self.root / WEB_RUNNER)
        self.kills("WEB-META", self.wmeta(lambda m: (m.update(executed=True, live_evidence="evidence/fab", runner_sha256=sha), m.pop("live_run"))))

    def test_W_A2b_report_swapped_after_the_run(self):
        # a real-looking report copied in after the run, everything re-sealed: the host stamp still names the original report
        ok = self.live_evidence()
        d = self.root / "evidence/HRD-038-live"
        other = self.root / "evidence/other"
        self.live_evidence(mode="sharedshot", rel="evidence/other")
        shutil.copy2(other / "shots/report.json", d / "shots/report.json")
        subprocess.run(["bash", str(ROOT / "tools/isolation/seal_evidence.sh"), str(d)], check=True, capture_output=True)
        self.kills("WEB-META", self.wmeta(ok))

    def test_W_restamped_report_that_does_not_match_the_bank(self):
        # every stamp consistent (a forger re-stamped), but the report attributes the steps to the wrong cases
        self.kills("WEB-META", self.wmeta(self.live_evidence(mode="ids_swapped", verify="forged-clean")))

    def test_W_forged_clean_text_over_a_good_report_is_accepted_offline(self):
        # honest boundary, pinned: a consistent forgery over a report that DOES re-verify is not detectable offline
        self.wmeta(self.live_evidence(verify="forged-clean"))()
        self.assertEqual(validate(self.qa, root=self.root), [])

    def test_W_A6_dirty_text_containing_clean_lines(self):
        ok = self.live_evidence()
        p = self.root / "evidence/HRD-038-live/verify_report.txt"
        p.write_text(p.read_text() + "FAIL x\nverify_report: 3 defect(s)\nexit=1\nverify_report: 0 defect(s)\nexit=0\n")
        subprocess.run(["bash", str(ROOT / "tools/isolation/seal_evidence.sh"), str(p.parent)], check=True, capture_output=True)
        self.kills("WEB-META", self.wmeta(ok))

    def test_W_A7_evidence_symlink_outside_repo(self):
        outside = Path(self._td.name) / "outside"
        ok = self.live_evidence(rel="evidence/real")
        shutil.move(str(self.root / "evidence/real"), outside)
        os.symlink(outside, self.root / "evidence/link")
        self.kills("WEB-META", self.wmeta(lambda m: (ok(m), m.__setitem__("live_evidence", "evidence/link"))))

    def test_W_A8_A9_owed_item_must_exist(self):
        for item in ("HRD-999", "HRD-0001"):
            with self.subTest(item=item):
                self.kills("WEB-META", self.wmeta(lambda m: m.__setitem__("live_run", f"OWED: {item} never")))

    def test_W_owed_item_must_be_open(self):
        import sqlite3
        con = sqlite3.connect(f"file:{ROOT / ITEMS_DB}?mode=ro&immutable=1", uri=True)
        closed = [r[0] for r in con.execute("select atm_id, status from items") if TERMINAL_STATUS.search(r[1])]
        con.close()
        self.assertTrue(closed, "the register holds no closed item to test with")
        self.kills("WEB-META", self.wmeta(lambda m: m.__setitem__("live_run", f"OWED: {closed[0]} live run")))

    def test_W_owed_item_register_missing(self):
        self.kills("WEB-META", lambda: (self.root / ITEMS_DB).unlink())

    def test_W_A10_executed_true_while_still_owed(self):
        ok = self.live_evidence()
        lr = yaml.safe_load((self.qa / WEB_BANK).read_text())["metadata"]["live_run"]
        self.kills("WEB-META", self.wmeta(lambda m: (ok(m), m.__setitem__("live_run", lr))))

    def test_W_evidence_changed_after_sealing(self):
        ok = self.live_evidence()
        (self.root / "evidence/HRD-038-live/shots/HLX-WEB-001-step01.png").write_bytes(b"\x89PNG changed")
        self.kills("WEB-META", self.wmeta(ok))

    def test_W_verify_text_changed_after_sealing(self):
        # only the SHA256SUMS comparison sees this: the last two lines, the stamps and the report are untouched
        ok = self.live_evidence()
        v = self.root / "evidence/HRD-038-live/verify_report.txt"
        v.write_text("note: retyped after the run\n" + v.read_text())
        self.kills("WEB-META", self.wmeta(ok))

    def test_W_seal_omits_the_report(self):
        # a SHA256SUMS that seals only part of the evidence: every listed file still matches
        ok = self.live_evidence()
        sums = self.root / "evidence/HRD-038-live/SHA256SUMS"
        sums.write_text("".join(l + "\n" for l in sums.read_text().splitlines() if not l.endswith("./shots/report.json")))
        self.kills("WEB-META", self.wmeta(ok))

    def test_W_seal_is_a_symlink(self):
        # SHA256SUMS itself is not listed in SHA256SUMS: only the regular-file check of the required files sees a link
        ok = self.live_evidence()
        sums = self.root / "evidence/HRD-038-live/SHA256SUMS"
        other = self.root / "evidence/elsewhere"; other.mkdir(parents=True)
        (other / "SHA256SUMS").write_bytes(sums.read_bytes()); sums.unlink(); sums.symlink_to(other / "SHA256SUMS")
        self.kills("WEB-META", self.wmeta(ok))

    # review round 3, m-R3-2 (reviewer attacks B1, B3, B4) and the unsealed-file member of the same class (round 4)
    def reseal_add(self, line):
        sums = self.root / "evidence/HRD-038-live/SHA256SUMS"
        sums.write_text(sums.read_text() + line + "\n")

    def test_W_seal_line_absolute_path(self):
        ok = self.live_evidence()
        outside = Path(self._td.name) / "outside.txt"; outside.write_text("x\n")
        self.reseal_add(f"{sha_file(outside)}  .//{str(outside).lstrip('/')}")
        self.kills("WEB-META", self.wmeta(ok))

    def test_W_seal_line_empty_or_dot_component(self):
        # each line names a file that exists and carries its real sha256: only the path shape is wrong
        for bad in ("shots//report.json", "shots/./report.json", "./verify_report.txt", ".hidden"):
            with self.subTest(path=bad):
                self.tearDown(); self.setUp()
                ok = self.live_evidence(); d = self.root / "evidence/HRD-038-live"
                if bad == ".hidden":
                    (d / bad).write_text("hidden\n")
                self.reseal_add(f"{sha_file(d / bad)}  ./{bad}")
                self.kills("WEB-META", self.wmeta(ok))

    def test_W_seal_line_duplicate(self):
        # B4: a duplicate key - the first line holds a wrong hash, the last the right one; the last no longer silently wins
        ok = self.live_evidence()
        sums = self.root / "evidence/HRD-038-live/SHA256SUMS"
        sums.write_text("0" * 64 + "  ./verify_report.txt\n" + sums.read_text())
        self.kills("WEB-META", self.wmeta(ok))

    def test_W_unsealed_file(self):
        ok = self.live_evidence()
        # a top-level text file nothing else reads (a PNG in shots/ would already fail the re-verification)
        (self.root / "evidence/HRD-038-live/notes.txt").write_text("added after sealing\n")
        self.kills("WEB-META", self.wmeta(ok))

    def test_W_symlink_below_evidence_root(self):
        # B1: shots/ itself is a link to a copy outside the evidence dir; every leaf still matches SHA256SUMS
        ok = self.live_evidence()
        d = self.root / "evidence/HRD-038-live"; outside = Path(self._td.name) / "shots-elsewhere"
        shutil.move(str(d / "shots"), outside); os.symlink(outside, d / "shots")
        self.kills("WEB-META", self.wmeta(ok))

    def test_W_host_bank_sha256_is_informational(self):
        # m-R3-3, pinned: host_bank_sha256 is format-checked only (setting executed: true rewrites the bank file, so the
        # stamp of the bank file cannot be compared); host_bank_cases_sha256 is the compared bank stamp
        ok = self.live_evidence(); d = self.root / "evidence/HRD-038-live"
        v = d / "verify_report.txt"
        v.write_text(re.sub(r"(?m)^host_bank_sha256=[0-9a-f]{64}$", "host_bank_sha256=" + "a" * 64, v.read_text()))
        subprocess.run(["bash", str(ROOT / "tools/isolation/seal_evidence.sh"), str(d)], check=True, capture_output=True)
        self.wmeta(ok)()
        self.assertEqual(validate(self.qa, root=self.root), [])

    def test_W_evidence_not_sealed(self):
        self.kills("WEB-META", self.wmeta(self.live_evidence(seal=False)))

    def test_W_proof_not_isolated(self):
        base = {"name": "hrdiso-hrd038", "network_mode": "none", "privileged": False, "binds": ["/b:/work/banks:ro,rbind"]}
        for k, v in (("network_mode", "host"), ("binds", ["/b:/work/banks:rw,rbind"]), ("name", "web"), ("privileged", True)):
            with self.subTest(field=k):
                self.tearDown(); self.setUp()
                self.kills("WEB-META", self.wmeta(self.live_evidence(proof=dict(base, **{k: v}))))

    def wmeta(self, fn):
        return self.doc(WEB_BANK, lambda d: fn(d["metadata"]))

    # m2/B5 and B1
    def test_W_shrink_and_repin(self):
        def f():
            self.wcase("HLX-WEB-002", lambda c: c["steps"].pop())()
            self.wmeta(lambda m: m.__setitem__("expected_steps", 16))()
        self.kills("WEB-PIN-LOCK", f)

    def test_W_credential_in_search_box(self):
        self.kills("CRED-FILL", self.text(WEB_BANK, "fill input[type=search] hq-comic", "fill input[type=search] hq-reader"))

    def test_W_search_term_in_password_field(self):
        self.kills("CRED-FILL", self.text(WEB_BANK, "fill input[type=password] hq-password", "fill input[type=password] hq-comic"))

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
        self.kills("WEB-HOST-BROWSER", self.rtext(WEB_RUNNER, "set -euo pipefail\n", "set -euo pipefail\nchromium --headless about:blank &\n"))

    # m1 lint evasions (reviewer V4, V18, V11, V3) and m6 / m7 / I1 runner hardening
    def test_W_V4_host_browser_computed_path(self):
        self.kills("WEB-HOST-BROWSER", self.rtext(WEB_RUNNER, "RC=0\n", 'RC=0\nB=$(ls -d ~/.cache/ms-playwright/*/chrome-linux/chrome | head -1); "$B" --headless &\n'))

    def test_W_V18_direct_podman_run(self):
        self.kills("WEB-RUNNER-DIRECT-CONTAINER", self.rtext(WEB_RUNNER, "RC=0\n", "RC=0\npodman run --rm -d alpine sleep 1\n"))

    def test_W_V11_taint_scan_removed(self):
        self.kills("WEB-RUNNER-TAINT", self.rtext(WEB_RUNNER, '$SIO scan "$OUT" --allow || {', 'true || {'))

    def test_W_publish_policy_missing(self):
        self.kills("WEB-RUNNER-PUBLISH", self.rtext(WEB_RUNNER, 'python3 -I "$HERE/publish_web.py" "$OUT" || {', 'true || {'))

    def test_W_publish_policy_does_not_exit(self):
        self.kills("WEB-RUNNER-PUBLISH", self.rtext(WEB_RUNNER, 'evidence is tainted" >&2; exit 1; }\n[ ! -f', 'evidence is tainted" >&2; }\n[ ! -f'))

    def test_W_publish_policy_after_a_publication(self):
        def f():
            p = self.root / WEB_RUNNER; t = p.read_text()
            line = next(l for l in t.splitlines(keepends=True) if l.startswith('python3 -I "$HERE/publish_web.py"'))
            t = t.replace(line, "", 1); i = t.index('[ ! -f "$HW/container_proof.json" ]')
            j = t.index("\n", i) + 1; p.write_text(t[:j] + line + t[j:])
        self.kills("WEB-RUNNER-PUBLISH", f)

    def test_W_taint_scan_does_not_exit(self):
        self.kills("WEB-RUNNER-TAINT", self.rtext(WEB_RUNNER, "evidence is tainted\" >&2; exit 1; }", "evidence is tainted\" >&2; }"))

    def test_W_V3_proof_moved_under_out_by_variable(self):
        self.kills("WEB-RUNNER-PROOF", self.rtext(WEB_RUNNER, "HW=$RUN/host-proof", "HW=$OUT/host-proof"))

    def test_W_no_pipefail(self):
        self.kills("WEB-RUNNER-PIPEFAIL", self.rtext(WEB_RUNNER, "set -euo pipefail\n", "set -eu\n"))

    def test_W_iso_check_removed(self):
        self.kills("WEB-RUNNER-ISO", self.rtext(WEB_RUNNER, '"$R/tools/isolation" "$WORK" "$R" || exit 64', '"$R/tools/isolation" "$WORK" "$R" || true'))

    def test_W_iso_check_after_delete(self):
        def f():
            p = self.root / WEB_RUNNER
            s = p.read_text()
            line = 'RUN=$WORK/hrd038; rm -rf "${RUN:?}"; mkdir -p "$RUN/lib" "$RUN/bin" "$RUN/banks" "$RUN/inside"\n'
            self.assertIn(line, s)
            p.write_text(s.replace(line, "").replace("# ISO_WORK is checked", line + "# ISO_WORK is checked", 1))
        self.kills("WEB-RUNNER-ISO", f)

    def test_W_verify_without_host_bank(self):
        self.kills("WEB-RUNNER-VERIFY", self.rtext(WEB_RUNNER, '"$OUT/shots" --bank "$HB"', '"$OUT/shots" --bank "$OUT/shots/bank.yaml"'))

    def test_W_verify_reads_the_mounted_bank(self):
        # round 2, I4: the copy the container can see is not the oracle
        self.kills("WEB-RUNNER-VERIFY", self.rtext(WEB_RUNNER, '"$OUT/shots" --bank "$HB"', '"$OUT/shots" --bank "$RUN/banks/bank.yaml"'))

    def test_W_bank_mounted_writable(self):
        # round 2, reviewer mutant N6
        self.kills("WEB-RUNNER-BANK-RO", self.rtext(WEB_RUNNER, '-r "$RUN/banks:/work/banks"', '-w "$RUN/banks:/work/banks"'))

    def test_W_host_bank_copy_mounted(self):
        self.kills("WEB-RUNNER-BANK-RO", self.rtext(WEB_RUNNER, '-r "$RUN/bin:/work/bin"', '-r "$RUN/bin:/work/bin" -r "$HW:/work/hw"'))

    def test_W_podman_ps_check_is_not_a_finding(self):
        # false-positive guards (11.4.201(1)): the read-only `podman ps` check and the browser cache INSIDE the invocation
        probs = validate(self.qa, root=self.root)
        self.assertFalse([p for p in probs if p.startswith(("WEB-RUNNER-DIRECT-CONTAINER", "WEB-HOST-BROWSER"))], probs)

    def test_W_dangling_repo_ref(self):
        self.kills("WEB-RUNNER-REF", self.rtext(WEB_RUNNER, '"$R/tools/isolation/start_server.sh" start', '"$R/tools/isolation/no_such_server.sh" start'))

    def test_W_dangling_here_ref(self):
        self.kills("WEB-RUNNER-REF", lambda: (self.root / "tests/helixqa_web/verify_report.py").unlink())

    def test_W_runner_default_bank(self):
        self.kills("WEB-RUNNER-BANK", self.rtext(WEB_RUNNER, "$R/qa/helixqa/web_banks/helix-web.yaml", "$R/qa/helixqa/banks/helix-auth.yaml"))

    def test_W_no_report_cross_check(self):
        self.kills("WEB-RUNNER-VERIFY", self.rtext(WEB_RUNNER, 'python3 -I "$HERE/verify_report.py" "$OUT/shots"', 'python3 -I "$HERE/inside_web_bank.sh" "$OUT/shots"'))

    def test_W_inside_marker(self):
        self.kills("WEB-RUNNER-INSIDE", self.rtext("tests/helixqa_web/inside_web_bank.sh", INSIDE_MARKER, "# runs anywhere"))

    def test_W_comment_is_not_code(self):
        # a leak mentioned only in a comment is documentation, never a finding (false-positive guard, 11.4.201(1))
        self.rtext(WEB_RUNNER, "set -euo pipefail\n", "set -euo pipefail\n# never use --network=host or DISPLAY=: chromium runs only in the container\n")()
        self.assertEqual(validate(self.qa, root=self.root), [])


if __name__ == "__main__":
    unittest.main()
