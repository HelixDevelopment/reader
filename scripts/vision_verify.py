#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""vision_verify.py - HRD-039 / GAP-003: put the Vision "eyes" on captured screenshots (§11.4.277, §11.4.107).

usage: vision_verify.py --manifest M.json --shots DIR [--profile vision] [--endpoint URL] [--out DIR]
       vision_verify.py --help        (exactly this one argument; prints this text and exits 0)

LIVE-RUN STATUS: this tool MUST NOT be used for HRD-039's live run (or cited for its closure) until this rework holds an
independent GO. Its verdict records also lack the full §11.4.278(H) / §11.4.289(D) provenance (validation-record id and age,
mmproj sha256, engine version, launch fingerprint, answering-server identity): those fields are written as null and listed
in "provenance_gaps", so a live run made with this version is SHAPE-INCOMPLETE (§11.4.226(2)) until they are filled.

EXIT CODES (closed set; every path ends in exactly one of them, never a bare traceback):
  0  every golden PASSed and every bad-control was REJECTED
  1  a DEFECT was determined (golden FAIL, wrong screen accepted, vacuous control, model mismatch, nondeterministic
     answer, empty answer on a control). 1 OUTRANKS 2 (§11.4.277(A.1)): when the run stops undetermined AFTER a defect
     was determined, the determined defect rows are printed on stdout, "vision_verify: INCOMPLETE - <reason>" is printed
     on stderr, nothing is written to --out, and the exit code is 1.
  2  UNDETERMINED: the tool could not decide and no defect was determined before it stopped (llmctl could not be run or
     timed out, manifest unreadable / not JSON, image missing / unreadable / outside --shots, model call failed,
     malformed or null answer, answer cut off (finish_reason "length") that would otherwise PASS or be REJECTED, empty
     answer with reasoning content, image changed on disk after it was judged, --out unsafe or occupied, outputs could
     not be written, bad usage). Printed as "vision_verify: UNDETERMINED - <reason>". No verdict file and no
     VISION_SHA256SUMS of this run is left behind.
  3  REFUSED: `llmctl require-validated <profile>` failed, no endpoint, a different --endpoint, or /v1/models unreadable.
  4  BAD MANIFEST: the manifest document or a case is structurally wrong, or an output name of this run collides with an
     input (an image or the manifest). Checked before any model call.
  3 and 4 are this tool's own refinements of llmctl's 2 (llmctl maps "no suite" and "not validated" to 2); a caller that
  only knows llmctl's taxonomy MUST treat 3 and 4 as "could not determine", never as a pass.
  Runs that end in 3, 4 or a pre-flight 2 do not touch --out: a previous run's complete set (with its own run_id) stays
  as it was. Only a run that reaches the judging step removes the previous run's outputs (see OUTPUT SAFETY).

* GATE (§11.4.277(A)): `llmctl require-validated <profile>` must exit 0 (LLMCTL_BIN overrides the binary, tests only).
* ENDPOINT PINNING: the endpoint used is `llmctl endpoint <profile>` for the SAME profile; an --endpoint that differs is
  refused. The model id at /v1/models must equal the model id in each chat response (else FAIL-MODEL-MISMATCH).
* MANIFEST: a JSON object with a "cases" list holding at least one golden AND one bad-control. Case keys are a closed set
  (id, image, role, match, must_contain, must_not_contain, control_of, allow_empty_answer, note). "image" is a normalised
  relative path inside --shots (normpath(image) == image, no absolute path, no "..", no control character, no backslash,
  valid UTF-8); goldens need a unique string id and a non-empty must_contain; (image, role) pairs are unique; "match" is "substring"
  (case-insensitive, default) or "token" (whole token: hq-novel does not match hq-novel2); allow_empty_answer is a bool.
* CONTROL PAIRING: a bad-control (control_of = a golden id) is judged with expectations every string of which must appear in
  the paired golden's own transcription (else VACUOUS-CONTROL). An EMPTY or whitespace-only transcription of a control image
  is a defect (EMPTY-ANSWER-CONTROL), not a rejection, unless the case sets "allow_empty_answer": true.
* DETERMINISM: requests use temperature 0, a fixed seed, top_k 1 and max_tokens MAX_TOKENS; an image judged by several cases
  is transcribed for each case and the answers must be byte-identical (else FAIL-NONDETERMINISTIC).
* COMPLETE ANSWERS ONLY (as llmctl validate_judge): finish_reason "length" with an answer that would PASS (or, for a
  control, be REJECTED) is UNDETERMINED - a cut-off pass is not trusted; a cut-off answer that is already wrong is judged
  as the defect it is. Empty content with reasoning content, and "length" with reasoning content, are UNDETERMINED.
  Every verdict records finish_reason, max_tokens and reasoning_chars.
* EVIDENCE BINDING: each image is read once per model call; the sha256 of exactly those bytes is the verdict's
  image_sha256. When VISION_SHA256SUMS is written the image on disk is hashed again and must still match (else UNDETERMINED).
  The verdict's "prompt" is the prompt text that was sent.
* OUTPUT SAFETY (§11.4.287, §9): every output path is built under realpath(--out) (default: --shots) and every directory
  component below it must be a real directory, never a symlink. The tool deletes only files it wrote itself: each run that
  writes records its files in --out/.vision_verify_owned.json (written first, atomically); the next run that reaches the
  judging step unlinks exactly those entries that are still regular, non-symlink files reached through real directories
  and that are not an input of the new run, then removes the ledger. Nothing else is ever deleted - no directory, no link,
  no file this tool did not write, no input. An output path that is still occupied after that (by a directory, a link, or
  a file not owned) makes the run UNDETERMINED with nothing written. Verdicts are written only after every case was
  judged; VISION_SHA256SUMS is written last; every file is written atomically (temp + rename). VISION_SHA256SUMS paths
  are relative to --out, so `cd OUT && sha256sum -c VISION_SHA256SUMS` checks the judged PNGs even when --out != --shots.
* STDOUT: the report is printed after the outputs are written; if stdout cannot be written the exit code is unchanged (the
  files on disk are the record) and a note goes to stderr.
* WHAT THIS PROVES (honest scope): the listed strings do / do not appear in a validated model's transcription of the pixels.
  It does NOT prove the screen is correct, laid out well, or free of other defects.
"""
import argparse, base64, datetime, hashlib, json, os, re, stat, subprocess, sys, tempfile, urllib.request, uuid

PROMPT = ("Transcribe every piece of text visible in this screenshot, exactly as written, one item per line. "
          "Do not describe the picture and do not add anything that is not visible.")
MAX_TOKENS = 512
SUMS = "VISION_SHA256SUMS"
LEDGER = ".vision_verify_owned.json"
CASE_KEYS = {"id", "image", "role", "match", "must_contain", "must_not_contain", "control_of", "allow_empty_answer", "note"}
PROVENANCE_GAPS = ["llmctl_validation_record_id", "llmctl_validation_record_age_s", "mmproj_sha256", "engine_version",
                   "launch_fingerprint", "answering_server_identity"]
DEFECTS = ("FAIL", "ACCEPTED-WRONG-SCREEN", "FAIL-MODEL-MISMATCH", "VACUOUS-CONTROL", "FAIL-NONDETERMINISTIC",
           "EMPTY-ANSWER-CONTROL")
HELP = __doc__


class Undetermined(Exception):
    """The tool could not decide; exit 2 (or 1 when a defect was already determined)."""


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
    """True when p is a normalised, non-empty relative path with no '..', no control character, no backslash
    and only valid UTF-8 text (no lone surrogate from a non-UTF-8 file name)."""
    if not isinstance(p, str) or not p or os.path.isabs(p) or p.startswith("~"):
        return False
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in p) or "\\" in p:
        return False
    try:  # a name with a non-UTF-8 byte arrives as a lone surrogate and cannot be written to VISION_SHA256SUMS
        p.encode("utf-8")
    except UnicodeEncodeError:
        return False
    if os.path.normpath(p) != p:
        return False
    return ".." not in p.split("/")


def _strings(v):
    return isinstance(v, list) and all(isinstance(s, str) and s for s in v)


def check_manifest(doc):
    if not isinstance(doc, dict) or "cases" not in doc:
        return ["manifest is not a JSON object with a \"cases\" list"]
    cases = doc["cases"]
    if not isinstance(cases, list):
        return ["manifest 'cases' is not a list"]
    errs = []
    if not cases:
        errs.append("manifest has 0 cases")
    good = [c for c in cases if isinstance(c, dict)]
    roles = [c.get("role", "golden") for c in good]
    if "golden" not in roles:
        errs.append("manifest has no golden case")
    if "bad-control" not in roles:
        errs.append("manifest has no bad-control case")
    seen, ids = set(), {}
    for c in cases:
        if not isinstance(c, dict):
            errs.append(f"case {c!r} is not an object")
            continue
        unknown = sorted(set(c) - CASE_KEYS)
        if unknown:
            errs.append(f"case {c.get('image')!r} has unknown key(s) {unknown}")
        role = c.get("role", "golden")
        if "image" not in c:
            errs.append(f"case {c.get('id')!r} has no image")
        elif not safe_rel(c["image"]):
            errs.append(f"image {c['image']!r} is not a normalised relative path inside --shots "
                        "(absolute, '..', './', '//', trailing '/', control character, backslash or non-UTF-8 byte)")
        if role not in ("golden", "bad-control"):
            errs.append(f"unknown role {role!r}")
        if c.get("match", "substring") not in ("substring", "token"):
            errs.append(f"unknown match {c.get('match')!r}")
        for k in ("must_contain", "must_not_contain"):
            if not _strings(c.get(k, [])):
                errs.append(f"{k} of {c.get('image')!r} must be a list of non-empty strings")
        if "allow_empty_answer" in c and not isinstance(c["allow_empty_answer"], bool):
            errs.append(f"allow_empty_answer of {c.get('image')!r} must be true or false (a JSON bool)")
        if "note" in c and not isinstance(c["note"], str):
            errs.append(f"note of {c.get('image')!r} must be a string")
        img = c.get("image") if isinstance(c.get("image"), str) else None
        key = (img, role if isinstance(role, str) else None)
        if img is not None and key in seen:
            errs.append(f"duplicate (image, role) case {key}")
        seen.add(key)
        if role == "golden":
            if not c.get("must_contain"):
                errs.append(f"golden {img!r} has an empty must_contain (asserts nothing)")
            gid = c.get("id")
            if not gid:
                errs.append(f"golden {img!r} has no id")
            elif not isinstance(gid, str):
                errs.append(f"golden {img!r} id must be a string")
            elif gid in ids:
                errs.append(f"duplicate golden id {gid!r}")
            else:
                ids[gid] = c
    for c in good:
        if c.get("role", "golden") == "bad-control":
            co = c.get("control_of")
            if not isinstance(co, str) or co not in ids:
                errs.append(f"bad-control {c.get('image')!r} control_of {co!r} is not a golden id")
            if not (c.get("must_contain") or c.get("must_not_contain")):
                errs.append(f"bad-control {c.get('image')!r} has no expectations")
    return errs


def vname(c):
    return f"{c['image']}.{c.get('role', 'golden')}.vision.json"


def ask(endpoint, png_path):
    """One model call. Returns a dict with the answer, the model id, finish_reason, reasoning_chars, the sha256 of the exact
    bytes sent, and the prompt / max_tokens / sampling actually sent."""
    try:
        timeout = int(os.environ.get("LLMCTL_VALIDATE_TIMEOUT", "180"))
    except ValueError:
        raise Undetermined("LLMCTL_VALIDATE_TIMEOUT is not an integer")
    try:
        with open(png_path, "rb") as f:
            raw = f.read()
    except OSError as ex:
        raise Undetermined(f"cannot read image {png_path}: {ex}")
    prompt = PROMPT
    body = {"temperature": 0, "seed": 1, "top_k": 1, "max_tokens": MAX_TOKENS,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(raw).decode()}}]}]}
    req = urllib.request.Request(endpoint.rstrip("/") + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.load(r)
        ch = d["choices"][0]
        msg = ch["message"]
        content, model = msg["content"], d.get("model", "unknown")
        finish, reasoning = ch.get("finish_reason"), msg.get("reasoning_content")
    except Exception as ex:  # noqa: BLE001 - any failure of the model call is "could not determine"
        raise Undetermined(f"model call for {png_path} failed: {type(ex).__name__}: {ex}")
    if not isinstance(content, str):
        raise Undetermined(f"model answer for {png_path} is not text: {type(content).__name__}")
    if finish is not None and not isinstance(finish, str):
        raise Undetermined(f"finish_reason for {png_path} is not text: {type(finish).__name__}")
    if reasoning is not None and not isinstance(reasoning, str):
        raise Undetermined(f"reasoning_content for {png_path} is not text: {type(reasoning).__name__}")
    return {"answer": content, "model": model, "finish_reason": finish, "reasoning_chars": len(reasoning or ""),
            "sha256": hashlib.sha256(raw).hexdigest(), "prompt": prompt, "max_tokens": body["max_tokens"],
            "sampling": {"temperature": body["temperature"], "seed": body["seed"], "top_k": body["top_k"]}}


# ------------------------------------------------------------------------------------------------ output safety helpers

def _owned_path(out_real, rel):
    """Absolute path of a previously written output when every directory component below out_real is a real directory
    (lstat, never a symlink) and the leaf is a regular file; otherwise None (nothing to delete)."""
    cur = out_real
    parts = rel.split("/")
    for comp in parts[:-1]:
        cur = os.path.join(cur, comp)
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            return None
        if not stat.S_ISDIR(st.st_mode):
            return None
    p = os.path.join(cur, parts[-1])
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return None
    return p if stat.S_ISREG(st.st_mode) else None


def _valid_output_rel(rel):
    return safe_rel(rel) and (rel == SUMS or rel.endswith(".vision.json"))


def remove_owned(out_real, inputs):
    """Delete the files the previous run recorded in the ledger (see OUTPUT SAFETY), then the ledger. Returns the list
    of deleted relative paths."""
    led = os.path.join(out_real, LEDGER)
    try:
        st = os.lstat(led)
    except FileNotFoundError:
        return []
    if not stat.S_ISREG(st.st_mode):
        raise Undetermined(f"{led} is not a regular file (link or directory); refusing to use it")
    try:
        with open(led) as f:
            doc = json.load(f)
        files = doc["files"]
    except (OSError, ValueError, KeyError, TypeError) as ex:
        raise Undetermined(f"cannot read the ownership ledger {led}: {type(ex).__name__}: {ex}; remove it by hand")
    if not isinstance(files, list) or not all(isinstance(r, str) and _valid_output_rel(r) for r in files):
        raise Undetermined(f"the ownership ledger {led} lists an entry that is not an output name; remove it by hand")
    deleted = []
    for rel in files:
        p = _owned_path(out_real, rel)
        if p is None or p in inputs or os.path.realpath(p) in inputs:
            continue
        try:
            os.unlink(p)
        except OSError as ex:
            raise Undetermined(f"cannot remove the previous run's output {p}: {ex}")
        deleted.append(rel)
    try:
        os.unlink(led)
    except OSError as ex:
        raise Undetermined(f"cannot remove the ownership ledger {led}: {ex}")
    return deleted


def check_output_slot(out_real, rel):
    """Refuse when an output path is not reachable through real directories, or is still occupied."""
    cur = out_real
    parts = rel.split("/")
    for comp in parts[:-1]:
        cur = os.path.join(cur, comp)
        if os.path.lexists(cur) and not stat.S_ISDIR(os.lstat(cur).st_mode):
            raise Undetermined(f"output directory {cur} is a link or a file; refusing to write through it")
    p = os.path.join(out_real, rel)
    if os.path.lexists(p):
        raise Undetermined(f"output path {p} is occupied by a file, link or directory this tool does not own; "
                           "remove it or choose another --out")


def write_output(out_real, rel, text):
    """Atomic write of out_real/rel; every directory component below out_real is created or must be a real directory."""
    cur = out_real
    for comp in rel.split("/")[:-1]:
        cur = os.path.join(cur, comp)
        if not os.path.lexists(cur):
            os.mkdir(cur)
        elif not stat.S_ISDIR(os.lstat(cur).st_mode):
            raise OSError(f"{cur} is a link or a file")
    p = os.path.join(out_real, rel)
    fd, tmp = tempfile.mkstemp(prefix=".vv-", dir=os.path.dirname(p))
    try:
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, p)
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise
    return p


def _inside(root, p):
    return p != root and os.path.commonpath([root, p]) == root


# ------------------------------------------------------------------------------------------------------------ the run

def preflight(a):
    """Everything checked without the model. Returns (cases, shots_real, out_real, inputs) or an int exit code."""
    try:
        with open(a.manifest) as f:
            doc = json.load(f)
    except (OSError, ValueError) as ex:
        raise Undetermined(f"cannot read manifest {a.manifest}: {type(ex).__name__}: {ex}")
    merrs = check_manifest(doc)
    if merrs:
        print("vision_verify: BAD MANIFEST - " + "; ".join(merrs), file=sys.stderr)
        return 4
    cases = doc["cases"]
    shots_real = os.path.realpath(a.shots)
    if not os.path.isdir(shots_real):
        raise Undetermined(f"--shots {a.shots} is not a directory")
    out_real = os.path.realpath(a.out if a.out is not None else a.shots)
    if os.path.lexists(out_real) and not os.path.isdir(out_real):
        raise Undetermined(f"--out {out_real} exists and is not a directory")
    inputs = {os.path.realpath(a.manifest), os.path.abspath(a.manifest)}
    for c in cases:
        lex = os.path.join(shots_real, c["image"])
        real = os.path.realpath(lex)
        if not _inside(shots_real, real):
            raise Undetermined(f"image {c['image']!r} resolves outside --shots ({real}); refusing to read it")
        if not os.path.isfile(real) or not os.access(real, os.R_OK):
            raise Undetermined(f"image {c['image']!r} not found or unreadable under --shots {a.shots}")
        inputs.update((lex, real))
    clashes = []
    for rel in [vname(c) for c in cases] + [SUMS, LEDGER]:
        o = os.path.join(out_real, rel)
        if o in inputs or (os.path.lexists(o) and os.path.realpath(o) in inputs):
            clashes.append(rel)
    if clashes:
        print(f"vision_verify: BAD MANIFEST - output name(s) {clashes} collide with an input (an image or the manifest) "
              f"in --out {out_real}; rename the input or choose another --out", file=sys.stderr)
        return 4
    return cases, shots_real, out_real, inputs


def run(a, argv):
    """Returns (exit_code, stdout_lines)."""
    run_id, started = uuid.uuid4().hex, datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pf = preflight(a)
    if isinstance(pf, int):
        return pf, []
    cases, shots_real, out_real, inputs = pf

    g = llmctl("require-validated", a.profile)
    if g.returncode != 0:
        print(f"vision_verify: REFUSED - llmctl require-validated {a.profile} exit {g.returncode}: "
              f"{(g.stderr or g.stdout).strip()[:300]}", file=sys.stderr)
        return 3, []
    e = llmctl("endpoint", a.profile)
    if e.returncode != 0 or not e.stdout.strip():
        print(f"vision_verify: REFUSED - no endpoint for {a.profile}: {(e.stderr or e.stdout).strip()[:300]}", file=sys.stderr)
        return 3, []
    validated_ep = e.stdout.strip()
    if a.endpoint and a.endpoint.rstrip("/") != validated_ep.rstrip("/"):
        print(f"vision_verify: REFUSED - --endpoint {a.endpoint} is not the validated endpoint {validated_ep} "
              f"(llmctl endpoint {a.profile})", file=sys.stderr)
        return 3, []
    ep = validated_ep
    try:
        smodel = served_model(ep)
    except Exception as ex:  # noqa: BLE001
        print(f"vision_verify: REFUSED - cannot read {ep}/v1/models: {ex}", file=sys.stderr)
        return 3, []

    # ---- the judging step starts: remove the previous run's owned outputs, then make sure every slot is free
    if os.path.isdir(out_real):
        remove_owned(out_real, inputs)
    vrels = {id(c): vname(c) for c in cases}
    for rel in list(vrels.values()) + [SUMS, LEDGER]:
        check_output_slot(out_real, rel)

    bad, rows, written = 0, [], []
    try:
        # ---- judge every case in memory; nothing is written until all cases are decided
        golden, seen = {}, {}
        for c in sorted(cases, key=lambda c: c.get("role", "golden") != "golden"):
            png = os.path.join(shots_real, c["image"])
            r = ask(ep, png)
            answer, model, finish, rchars = r["answer"], r["model"], r["finish_reason"], r["reasoning_chars"]
            role = c.get("role", "golden")
            match = c.get("match", "substring")
            if not answer.strip() and rchars:
                raise Undetermined(f"answer for {c['image']} is empty but the model produced {rchars} reasoning characters")
            if finish == "length" and rchars:
                raise Undetermined(f"answer for {c['image']} was cut off (finish_reason length) while reasoning")
            ok, missing, hit = judge(answer, c.get("must_contain", []), c.get("must_not_contain", []), match)
            mismatch = model != smodel
            prev = seen.get(c["image"])
            if prev is not None and prev[1] != r["sha256"]:
                raise Undetermined(f"image {c['image']} changed on disk between two model calls")
            nondet = prev is not None and prev[0] != answer
            seen.setdefault(c["image"], (answer, r["sha256"]))
            if role == "golden":
                golden[c["id"]] = (answer, finish)
            vacuous = []
            if role == "bad-control":
                pa, pfinish = golden.get(c["control_of"], ("", None))
                vacuous = [t for t in c.get("must_contain", []) + c.get("must_not_contain", []) if not _has(pa, t, match)]
                if vacuous and pfinish == "length":
                    raise Undetermined(f"control {c['image']} looks vacuous but its golden's answer was cut off")
            verdict = ("PASS" if ok else "FAIL") if role == "golden" else ("REJECTED-AS-EXPECTED" if not ok else "ACCEPTED-WRONG-SCREEN")
            if role == "bad-control" and not answer.strip() and not c.get("allow_empty_answer", False):
                verdict = "EMPTY-ANSWER-CONTROL"
            if vacuous:
                verdict = "VACUOUS-CONTROL"
            if nondet:
                verdict = "FAIL-NONDETERMINISTIC"
            if mismatch:
                verdict = "FAIL-MODEL-MISMATCH"
            if finish == "length" and verdict in ("PASS", "REJECTED-AS-EXPECTED"):
                raise Undetermined(f"answer for {c['image']} was cut off (finish_reason length) and would be {verdict}; "
                                   "a cut-off pass is not trusted")
            if verdict in DEFECTS:
                bad += 1
            rows.append({"image": c["image"], "image_sha256": r["sha256"], "role": role, "profile": a.profile,
                         "model": model, "served_model": smodel, "endpoint": ep, "llmctl_require_validated": 0,
                         "match": match, "id": c.get("id"), "control_of": c.get("control_of"), "vacuous_strings": vacuous,
                         "prompt": r["prompt"], "answer": answer, "finish_reason": finish, "max_tokens": r["max_tokens"],
                         "reasoning_chars": rchars, "must_contain": c.get("must_contain", []),
                         "must_not_contain": c.get("must_not_contain", []), "missing": missing, "forbidden_hit": hit,
                         "verdict": verdict, "verdict_file": vrels[id(c)], "run_id": run_id, "started_utc": started,
                         "argv": list(argv), "sampling": r["sampling"], "provenance_gaps": PROVENANCE_GAPS,
                         **{k: None for k in PROVENANCE_GAPS}})

        # ---- write: ledger first, verdicts, then VISION_SHA256SUMS last; on failure remove this run's files
        lines, done = [], set()
        for r in rows:
            img = os.path.join(shots_real, r["image"])
            try:
                now = sha256_file(img)
            except OSError as ex:
                raise Undetermined(f"cannot re-read image {r['image']}: {ex}")
            if now != r["image_sha256"]:
                raise Undetermined(f"image {r['image']} changed on disk after it was judged")
            for rel, h in ((os.path.relpath(img, out_real), now), (r["verdict_file"], None)):
                if rel not in done:
                    done.add(rel)
                    lines.append([h, rel])
        if any("\n" in rel or "\\" in rel for _, rel in lines):
            raise Undetermined("a VISION_SHA256SUMS path would contain a newline or a backslash")
        try:
            os.makedirs(out_real, exist_ok=True)
            ledger = json.dumps({"tool": "vision_verify", "run_id": run_id,
                                 "files": [r["verdict_file"] for r in rows] + [SUMS]}, indent=2)
            written.append(write_output(out_real, LEDGER, ledger))
            for r in rows:
                written.append(write_output(out_real, r["verdict_file"], json.dumps(r, indent=2, sort_keys=True)))
            text = "".join(f"{h or sha256_file(os.path.join(out_real, rel))}  {rel}\n" for h, rel in lines)
            written.append(write_output(out_real, SUMS, text))
        except OSError as ex:
            raise Undetermined(f"cannot write outputs to {out_real}: {ex}")
    except Exception as ex:  # noqa: BLE001 - classified below: never lose a determined defect, never leave this run's files
        for p in reversed(written):
            if os.path.isfile(p) and not os.path.islink(p):
                os.unlink(p)
        if bad:  # §11.4.277(A.1): a determined wrong result outranks "could not determine"
            why = str(ex) if isinstance(ex, Undetermined) else f"unexpected {type(ex).__name__}: {ex}"
            print(f"vision_verify: INCOMPLETE - {why}", file=sys.stderr)
            out = [f"{r['verdict']:22s} {r['role']:12s} {r['image']}" for r in rows if r["verdict"] in DEFECTS]
            out.append(f"vision_verify: INCOMPLETE - {bad} defect(s) determined before the run stopped; "
                       f"nothing written; run_id {run_id}")
            return 1, out
        raise
    out = [f"{r['verdict']:22s} {r['role']:12s} {r['image']}" for r in rows]
    out.append(f"vision_verify: {len(rows)} images, {bad} defect(s), run_id {run_id}")
    return (1 if bad else 0), out


def parse(argv):
    ap = Usage(add_help=False, allow_abbrev=False, prog="vision_verify.py")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--shots", required=True)
    ap.add_argument("--profile", default="vision")
    ap.add_argument("--endpoint")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    for k in ("manifest", "shots", "profile", "out", "endpoint"):
        v = getattr(a, k)
        if v is not None and not v.strip():
            raise Undetermined(f"usage: --{k} must not be empty")
    return a


def _emit(lines):
    """Print the report; when stdout cannot be written, say so on stderr and keep the exit code (the files are the record)."""
    try:
        for ln in lines:
            print(ln)
        sys.stdout.flush()
    except OSError as ex:
        try:
            fd = os.open(os.devnull, os.O_WRONLY)
            os.dup2(fd, sys.stdout.fileno())
            os.close(fd)
        except (OSError, ValueError):
            pass
        print(f"vision_verify: note - stdout could not be written ({ex}); the files in --out are the record",
              file=sys.stderr)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv == ["--help"]:
            _emit([HELP.rstrip()])
            return 0
        a = parse(argv)
        rc, lines = run(a, argv)
        _emit(lines)
        return rc
    except Undetermined as ex:
        print(f"vision_verify: UNDETERMINED - {ex}", file=sys.stderr)
        return 2
    except Exception as ex:  # noqa: BLE001 - an unforeseen failure is never reported as a defect (exit 1)
        print(f"vision_verify: UNDETERMINED - unexpected {type(ex).__name__}: {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
