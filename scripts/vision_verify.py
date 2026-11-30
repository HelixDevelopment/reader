#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""vision_verify.py - HRD-039 / GAP-003: put the Vision "eyes" on captured screenshots (§11.4.277, §11.4.107).

usage: vision_verify.py --manifest M.json --shots DIR --profile vision [--endpoint URL] [--out DIR]

LIVE-RUN STATUS: this tool MUST NOT be used for HRD-039's live run (or cited for its closure) until the round-2
fail-closed rework (PR #47 review finding I1: UNDETERMINED exit code, pre-flight, no stale outputs) holds an independent
GO. Its verdict records also lack the full §11.4.278(H) / §11.4.289(D) provenance (validation-record id and age, mmproj
sha256, engine version, launch fingerprint, answering-server identity): those fields are written as null and listed in
"provenance_gaps", so a live run made with this version is SHAPE-INCOMPLETE (§11.4.226(2)) until they are filled.

EXIT CODES (closed set; every path ends in exactly one of them, never a bare traceback):
  0  every golden PASSed and every bad-control was REJECTED
  1  a DEFECT was determined (golden FAIL, wrong screen accepted, vacuous control, model mismatch, nondeterministic
     answer, empty answer on a control)
  2  UNDETERMINED: the tool could not decide (llmctl could not be run or timed out, manifest unreadable / not JSON,
     image missing or unreadable, model call failed, malformed or null answer, output could not be written, bad usage).
     Matches llmctl's taxonomy (§11.4.277(A.1): 1 = wrong result, 2 = could not determine). Printed as
     "vision_verify: UNDETERMINED - <reason>". No verdict file and no VISION_SHA256SUMS of this run is left behind.
  3  REFUSED: `llmctl require-validated <profile>` failed, no endpoint, a different --endpoint, or /v1/models unreadable.
  4  BAD MANIFEST: structural manifest error (see check_manifest), checked before any model call.

* GATE (§11.4.277(A)): `llmctl require-validated <profile>` must exit 0 (LLMCTL_BIN overrides the binary, tests only).
* ENDPOINT PINNING: the endpoint used is `llmctl endpoint <profile>` for the SAME profile; an --endpoint that differs is
  refused. The model id at /v1/models must equal the model id in each chat response (else FAIL-MODEL-MISMATCH).
* MANIFEST: at least one golden AND one bad-control; every case has a relative "image" path inside --shots (no absolute
  path, no ".."); goldens need a unique id and a non-empty must_contain; (image, role) pairs are unique; "match" is
  "substring" (case-insensitive, default) or "token" (whole token: hq-novel does not match hq-novel2).
* CONTROL PAIRING: a bad-control (control_of = a golden id) is judged with expectations every string of which must appear in
  the paired golden's own transcription (else VACUOUS-CONTROL). An EMPTY transcription of a control image is a defect
  (EMPTY-ANSWER-CONTROL), not a rejection, unless the case sets "allow_empty_answer": true.
* DETERMINISM: requests use temperature 0, a fixed seed and top_k 1; an image judged by several cases is transcribed for
  each case and the answers must be identical (else FAIL-NONDETERMINISTIC).
* NO STALE OUTPUT: before judging, the verdict files this run will write and VISION_SHA256SUMS are removed from --out (exact
  regular-file names only, never a directory). Verdicts are written only after every case was judged; VISION_SHA256SUMS is
  written last, atomically (temp + rename). Every verdict carries run_id and started_utc. VISION_SHA256SUMS paths are
  relative to --out, so `cd OUT && sha256sum -c VISION_SHA256SUMS` checks the judged PNGs even when --out != --shots.
* WHAT THIS PROVES (honest scope): the listed strings do / do not appear in a validated model's transcription of the pixels.
  It does NOT prove the screen is correct, laid out well, or free of other defects.
"""
import argparse, base64, datetime, hashlib, json, os, re, subprocess, sys, tempfile, urllib.request, uuid

PROMPT = ("Transcribe every piece of text visible in this screenshot, exactly as written, one item per line. "
          "Do not describe the picture and do not add anything that is not visible.")
SUMS = "VISION_SHA256SUMS"
PROVENANCE_GAPS = ["llmctl_validation_record_id", "llmctl_validation_record_age_s", "mmproj_sha256", "engine_version",
                   "launch_fingerprint", "answering_server_identity"]
DEFECTS = ("FAIL", "ACCEPTED-WRONG-SCREEN", "FAIL-MODEL-MISMATCH", "VACUOUS-CONTROL", "FAIL-NONDETERMINISTIC",
           "EMPTY-ANSWER-CONTROL")


class Undetermined(Exception):
    """The tool could not decide; exit 2."""


class Usage(argparse.ArgumentParser):
    def error(self, message):
        raise Undetermined(f"usage: {message}")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def _has(answer, term, match):
    if match == "token":
        return re.search(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", answer, re.IGNORECASE) is not None
    return term.lower() in answer.lower()


def judge(answer, must, must_not, match="substring"):
    """Deterministic judge: returns (ok, missing, forbidden_hit). Case-insensitive; match = substring | token."""
    missing = [m for m in must if not _has(answer, m, match)]
    hit = [m for m in must_not if _has(answer, m, match)]
    return (not missing and not hit), missing, hit


def llmctl(*args):
    try:
        return subprocess.run([os.environ.get("LLMCTL_BIN", "llmctl"), *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as ex:
        raise Undetermined(f"cannot run llmctl {' '.join(args)}: {type(ex).__name__}: {ex}")


def served_model(endpoint):
    with urllib.request.urlopen(endpoint.rstrip("/") + "/v1/models", timeout=30) as r:
        d = json.load(r)
    return d["data"][0]["id"]


def safe_rel(p):
    """True when p is a non-empty relative path with no '..' component."""
    if not isinstance(p, str) or not p or os.path.isabs(p) or p.startswith("~"):
        return False
    return ".." not in p.replace("\\", "/").split("/")


def check_manifest(cases):
    if not isinstance(cases, list):
        return ["manifest 'cases' is not a list"]
    roles = [c.get("role", "golden") if isinstance(c, dict) else None for c in cases]
    errs = []
    if not cases:
        errs.append("manifest has 0 cases")
    if "golden" not in roles:
        errs.append("manifest has no golden case")
    if "bad-control" not in roles:
        errs.append("manifest has no bad-control case")
    seen, ids = set(), {}
    for c in cases:
        if not isinstance(c, dict):
            errs.append(f"case {c!r} is not an object")
            continue
        role = c.get("role", "golden")
        if "image" not in c:
            errs.append(f"case {c.get('id') or c!r} has no image")
        elif not safe_rel(c["image"]):
            errs.append(f"image {c['image']!r} is not a relative path inside --shots (absolute or '..')")
        if role not in ("golden", "bad-control"):
            errs.append(f"unknown role {role!r}")
        if c.get("match", "substring") not in ("substring", "token"):
            errs.append(f"unknown match {c.get('match')!r}")
        for k in ("must_contain", "must_not_contain"):
            v = c.get(k, [])
            if not isinstance(v, list) or not all(isinstance(s, str) and s for s in v):
                errs.append(f"{k} of {c.get('image')!r} must be a list of non-empty strings")
        key = (c.get("image"), role)
        if key in seen:
            errs.append(f"duplicate (image, role) case {key}")
        seen.add(key)
        if role == "golden":
            if not c.get("must_contain"):
                errs.append(f"golden {c.get('image')!r} has an empty must_contain (asserts nothing)")
            if not c.get("id"):
                errs.append(f"golden {c.get('image')!r} has no id")
            elif c["id"] in ids:
                errs.append(f"duplicate golden id {c['id']!r}")
            else:
                ids[c["id"]] = c
    for c in cases:
        if isinstance(c, dict) and c.get("role", "golden") == "bad-control":
            if c.get("control_of") not in ids:
                errs.append(f"bad-control {c.get('image')!r} control_of {c.get('control_of')!r} is not a golden id")
            if not (c.get("must_contain") or c.get("must_not_contain")):
                errs.append(f"bad-control {c.get('image')!r} has no expectations")
    return errs


def ask(endpoint, png_path, seed=1):
    try:
        timeout = int(os.environ.get("LLMCTL_VALIDATE_TIMEOUT", "180"))
    except ValueError:
        raise Undetermined("LLMCTL_VALIDATE_TIMEOUT is not an integer")
    try:
        with open(png_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
    except OSError as ex:
        raise Undetermined(f"cannot read image {png_path}: {ex}")
    body = {"temperature": 0, "seed": seed, "top_k": 1, "max_tokens": 512,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]}]}
    req = urllib.request.Request(endpoint.rstrip("/") + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.load(r)
        content, model = d["choices"][0]["message"]["content"], d.get("model", "unknown")
    except Exception as ex:  # noqa: BLE001 - any failure of the model call is "could not determine"
        raise Undetermined(f"model call for {png_path} failed: {type(ex).__name__}: {ex}")
    if not isinstance(content, str):
        raise Undetermined(f"model answer for {png_path} is not text: {type(content).__name__}")
    return content, model


def _write_atomic(path, text):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".vv-", dir=d)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def run(a, argv):
    out = a.out or a.shots
    run_id, started = uuid.uuid4().hex, datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # ---- pre-flight: everything that can be checked without the model, before the first model call
    try:
        with open(a.manifest) as f:
            doc = json.load(f)
        cases = doc["cases"]
    except (OSError, ValueError, KeyError, TypeError) as ex:
        raise Undetermined(f"cannot read manifest {a.manifest}: {type(ex).__name__}: {ex}")
    merrs = check_manifest(cases)
    if merrs:
        print("vision_verify: BAD MANIFEST - " + "; ".join(merrs), file=sys.stderr)
        return 4
    for c in cases:
        png = os.path.join(a.shots, c["image"])
        if not os.path.isfile(png) or not os.access(png, os.R_OK):
            raise Undetermined(f"image {c['image']!r} not found or unreadable under --shots {a.shots}")

    g = llmctl("require-validated", a.profile)
    if g.returncode != 0:
        print(f"vision_verify: REFUSED - llmctl require-validated {a.profile} exit {g.returncode}: "
              f"{(g.stderr or g.stdout).strip()[:300]}", file=sys.stderr)
        return 3
    e = llmctl("endpoint", a.profile)
    if e.returncode != 0 or not e.stdout.strip():
        print(f"vision_verify: REFUSED - no endpoint for {a.profile}: {(e.stderr or e.stdout).strip()[:300]}", file=sys.stderr)
        return 3
    validated_ep = e.stdout.strip()
    if a.endpoint and a.endpoint.rstrip("/") != validated_ep.rstrip("/"):
        print(f"vision_verify: REFUSED - --endpoint {a.endpoint} is not the validated endpoint {validated_ep} "
              f"(llmctl endpoint {a.profile})", file=sys.stderr)
        return 3
    ep = validated_ep
    try:
        smodel = served_model(ep)
    except Exception as ex:  # noqa: BLE001
        print(f"vision_verify: REFUSED - cannot read {ep}/v1/models: {ex}", file=sys.stderr)
        return 3

    # ---- no stale evidence: remove exactly the regular files this run names (never a directory, never a link)
    vnames = {id(c): f"{c['image']}.{c.get('role', 'golden')}.vision.json" for c in cases}
    if os.path.isdir(out):
        for n in list(vnames.values()) + [SUMS]:
            p = os.path.join(out, n)
            if os.path.isfile(p) and not os.path.islink(p):
                os.unlink(p)

    # ---- judge every case in memory; nothing is written until all cases are decided
    bad, rows, golden_answer, seen_answer = 0, [], {}, {}
    for c in sorted(cases, key=lambda c: c.get("role", "golden") != "golden"):
        png = os.path.join(a.shots, c["image"])
        answer, model = ask(ep, png)
        role = c.get("role", "golden")
        match = c.get("match", "substring")
        ok, missing, hit = judge(answer, c.get("must_contain", []), c.get("must_not_contain", []), match)
        mismatch = model != smodel
        nondet = c["image"] in seen_answer and seen_answer[c["image"]] != answer
        seen_answer.setdefault(c["image"], answer)
        if role == "golden":
            golden_answer[c["id"]] = answer
        vacuous = []
        if role == "bad-control":
            pa = golden_answer.get(c["control_of"], "")
            vacuous = [t for t in c.get("must_contain", []) + c.get("must_not_contain", []) if not _has(pa, t, match)]
        verdict = ("PASS" if ok else "FAIL") if role == "golden" else ("REJECTED-AS-EXPECTED" if not ok else "ACCEPTED-WRONG-SCREEN")
        if role == "bad-control" and not answer.strip() and not c.get("allow_empty_answer"):
            verdict = "EMPTY-ANSWER-CONTROL"
        if vacuous:
            verdict = "VACUOUS-CONTROL"
        if nondet:
            verdict = "FAIL-NONDETERMINISTIC"
        if mismatch:
            verdict = "FAIL-MODEL-MISMATCH"
        if verdict in DEFECTS:
            bad += 1
        rec = {"image": c["image"], "image_sha256": sha256_file(png), "role": role, "profile": a.profile, "model": model,
               "served_model": smodel, "endpoint": ep, "llmctl_require_validated": 0, "match": match, "id": c.get("id"),
               "control_of": c.get("control_of"), "vacuous_strings": vacuous, "prompt": PROMPT, "answer": answer,
               "must_contain": c.get("must_contain", []), "must_not_contain": c.get("must_not_contain", []),
               "missing": missing, "forbidden_hit": hit, "verdict": verdict, "verdict_file": vnames[id(c)],
               "run_id": run_id, "started_utc": started, "argv": list(argv),
               "sampling": {"temperature": 0, "seed": 1, "top_k": 1},
               "provenance_gaps": PROVENANCE_GAPS, **{k: None for k in PROVENANCE_GAPS}}
        rows.append(rec)

    # ---- write: verdicts (atomic each), then VISION_SHA256SUMS last; on failure remove this run's files
    written = []
    try:
        for r in rows:
            p = os.path.join(out, r["verdict_file"])
            _write_atomic(p, json.dumps(r, indent=2, sort_keys=True))
            written.append(p)
        lines, done = [], set()
        for r in rows:
            for p in (os.path.join(a.shots, r["image"]), os.path.join(out, r["verdict_file"])):
                rel = os.path.relpath(p, out)
                if rel not in done:
                    done.add(rel)
                    lines.append(f"{sha256_file(p)}  {rel}\n")
        _write_atomic(os.path.join(out, SUMS), "".join(lines))
    except OSError as ex:
        for p in written:
            if os.path.isfile(p):
                os.unlink(p)
        raise Undetermined(f"cannot write outputs to {out}: {ex}")
    for r in rows:
        print(f"{r['verdict']:22s} {r['role']:12s} {r['image']}")
    print(f"vision_verify: {len(rows)} images, {bad} defect(s), run_id {run_id}")
    return 1 if bad else 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        ap = Usage()
        ap.add_argument("--manifest", required=True)
        ap.add_argument("--shots", required=True)
        ap.add_argument("--profile", default="vision")
        ap.add_argument("--endpoint")
        ap.add_argument("--out")
        a = ap.parse_args(argv)
        return run(a, argv)
    except Undetermined as ex:
        print(f"vision_verify: UNDETERMINED - {ex}", file=sys.stderr)
        return 2
    except Exception as ex:  # noqa: BLE001 - an unforeseen failure is never reported as a defect (exit 1)
        print(f"vision_verify: UNDETERMINED - unexpected {type(ex).__name__}: {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
