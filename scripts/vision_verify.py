#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""vision_verify.py - HRD-039 / GAP-003: put the Vision "eyes" on captured screenshots (§11.4.277, §11.4.107).

usage: vision_verify.py --manifest M.json --shots DIR [--profile vision] [--endpoint URL] [--out DIR]
       vision_verify.py --help        (exactly this one argument; prints this text and exits 0)

Manual: docs/manuals/vision_verify_manual.md   Guide: docs/guides/vision_verify_guide.md

LIVE-RUN STATUS: this tool MUST NOT be used for HRD-039's live run (or cited for its closure) until this rework holds an
independent GO. Its verdict records also lack the full §11.4.278(H) / §11.4.289(D) provenance (validation-record id and age,
mmproj sha256, engine version, launch fingerprint, answering-server identity): those fields are written as null and listed
in "provenance_gaps", so a live run made with this version is SHAPE-INCOMPLETE (§11.4.226(2)) until they are filled.

EXIT CODES (closed set; every path ends in exactly one of them, never a bare traceback):
  0  every golden PASSed and every bad-control was REJECTED
  1  a DEFECT was determined (golden FAIL, wrong screen accepted, vacuous control, model mismatch, nondeterministic
     answer, empty answer on a control, request shape refused with HTTP 400/422). 1 OUTRANKS 2 (§11.4.277(A.1)), inside
     one reply as across replies: the determined properties of a reply (served model, byte-identity with an earlier
     complete answer for the same image bytes) are evaluated BEFORE anything that could make it undetermined. When the
     run stops undetermined AFTER a defect was determined, the defect rows are printed on stdout, "vision_verify:
     INCOMPLETE - <reason>" is printed on stderr, nothing of this run is left in --out, and the exit code is 1.
  2  UNDETERMINED: the tool could not decide and no defect was determined before it stopped (llmctl could not be run or
     timed out, manifest unreadable / not JSON, image missing / unreadable / outside --shots / replaced, model call failed
     (any HTTP status other than 400/422, transport error, reply over 8 MiB, reply not a JSON object), malformed reply,
     non-text answer / finish_reason / reasoning value, answer cut off (finish_reason "length") with reasoning or that would
     otherwise PASS or be REJECTED, empty answer with reasoning, image changed on disk, --out unsafe or occupied, outputs
     could not be written, SIGINT / SIGTERM, bad usage). Printed as "vision_verify: UNDETERMINED - <reason>". No verdict
     file and no VISION_SHA256SUMS of this run is left behind.
  3  REFUSED: `llmctl require-validated <profile>` failed, no endpoint, a different --endpoint, or /v1/models unreadable.
  4  BAD MANIFEST: the manifest document or a case is structurally wrong, or an output name of this run collides with an
     input (an image or the manifest). Checked before any model call.
  3 and 4 are this tool's own refinements of llmctl's 2 (llmctl maps "no suite" and "not validated" to 2); a caller that
  only knows llmctl's taxonomy MUST treat 3 and 4 as "could not determine", never as a pass.
  Runs that end in 3, 4 or a pre-flight 2 do not touch --out. Only a run that reaches the judging step removes the
  previous run's outputs (see OUTPUT SAFETY).

* GATE (§11.4.277(A)): `llmctl require-validated <profile>` must exit 0 (LLMCTL_BIN overrides the binary, tests only).
* ENDPOINT PINNING: the endpoint used is `llmctl endpoint <profile>` for the SAME profile; an --endpoint that differs is
  refused. The model id at /v1/models must equal the "model" of each chat reply (else FAIL-MODEL-MISMATCH; a reply with
  no "model" is recorded as "unknown" and is a mismatch). llmctl itself checks only /v1/models (UNDETERMINED); the
  per-reply check is this tool's refinement.
* MANIFEST: a JSON object with a "cases" list holding at least one golden AND one bad-control. Case keys are a closed set
  (id, image, role, match, must_contain, must_not_contain, control_of, allow_empty_answer, note). "image" is a normalised
  relative path inside --shots (normpath(image) == image, no absolute path, no "..", no control character, no backslash,
  valid UTF-8); goldens need a unique string id and a non-empty must_contain; (image, role) pairs are unique; "match" is
  "substring" (case-insensitive, default) or "token" (whole token: hq-novel does not match hq-novel2); allow_empty_answer
  is a bool.
* CONTROL PAIRING: a bad-control (control_of = a golden id) is judged with expectations every string of which must appear in
  the paired golden's own transcription (else VACUOUS-CONTROL; UNDETERMINED when that golden's answer was cut off or
  unreadable). An EMPTY or whitespace-only transcription of a control image is a defect (EMPTY-ANSWER-CONTROL), not a
  rejection, unless the case sets "allow_empty_answer": true.
* READING A REPLY - the llmctl validate_judge contract (llmctl lib/validate_judge.py ask() and undetermined_reason()):
  answer = message.content, null or missing read as "" (a non-text, non-empty value is UNDETERMINED - stricter than
  llmctl); reasoning = message.reasoning_content, else message.reasoning (the first truthy value; the key used is recorded
  as reasoning_key; a non-text value is UNDETERMINED - stricter than llmctl, which counts it as 0 characters);
  finish_reason "length" WITH reasoning is UNDETERMINED; "length" without reasoning is UNDETERMINED when the cut answer
  would PASS (or, for a control, be REJECTED) and judged as the defect it is otherwise; empty content WITH reasoning is
  UNDETERMINED; HTTP 400 / 422 is FAIL-REJECTED (a verdict on the served model), any other HTTP error is UNDETERMINED; a
  reply over 8 MiB is UNDETERMINED.
* DETERMINISM: requests use temperature 0, a fixed seed, top_k 1 and max_tokens MAX_TOKENS; an image judged by several cases
  is transcribed for each case and every COMPLETE answer (not cut off, not reasoning-only) must be byte-identical to the
  first answer for the same image bytes (else FAIL-NONDETERMINISTIC). Every verdict records finish_reason, max_tokens,
  reasoning_key and reasoning_chars.
* EVIDENCE BINDING: each image is opened once per model call and must still be the file (device, inode) checked in
  pre-flight; the sha256 of exactly the bytes sent is the verdict's image_sha256. Before VISION_SHA256SUMS is written each
  image is read again (same identity check) and must still match (else UNDETERMINED). The verdict's "prompt" is the
  prompt text that was sent.
* OUTPUT SAFETY (§11.4.287, §9): --out (default: --shots) is resolved once (realpath) and opened once; every directory and
  file below it is reached through directory file descriptors with O_NOFOLLOW (openat / mkdirat / linkat / renameat /
  unlinkat), never by re-resolving a path, so a directory or link swapped in while the tool runs is never followed.
  - Ownership is by CONTENT: each successful run writes --out/.vision_verify_owned.json LAST, after every file it lists,
    with the sha256 and size of each. The next run that reaches the judging step removes an entry only when the file now
    at that name is a regular file with exactly that sha256 and size: it is renamed to a private name first, hashed through
    the open descriptor, and unlinked only when it matches; otherwise it is put back (no-clobber) and KEPT, with a note on
    stderr. The ledger itself is removed the same way. A ledger of any other shape (including rounds 1-3's list of names)
    is UNDETERMINED and nothing is removed - remove it by hand. Nothing else is ever deleted: no directory, no link, no
    input, no file whose bytes differ from what this tool wrote.
  - No-clobber publish: every file is written to a private temp name and then hard-linked to its final name, which fails
    if anything appeared there; an output name that is occupied (by a kept file, a link, a directory, or a file created by
    another writer while the tool was judging) makes the run UNDETERMINED with nothing of this run left behind.
  - After writing, the path of every directory used must still lead to the directory written into (else UNDETERMINED).
  - A run that fails after writing removes its own files the same content-checked way; files it cannot prove to be its own
    are kept and named on stderr. A crash (SIGKILL, power loss) can leave files of an unfinished run WITHOUT a ledger: the
    next run then finds those names occupied and is UNDETERMINED until they are removed by hand (fail closed).
  - Residual (§11.4.6): a ledger forged to name a foreign file WITH that file's exact sha256 and size makes the tool remove
    that file; producing such a ledger requires reading the file and writing into --out.
  VISION_SHA256SUMS paths are relative to --out, so `cd OUT && sha256sum -c VISION_SHA256SUMS` checks the judged PNGs even
  when --out != --shots.
* SIGNALS: SIGINT and SIGTERM end the run as UNDETERMINED (or 1 when a defect was already determined) after the cleanup
  above; while files are being written or removed the signal is held and acted on when that step ends.
* STDOUT: the report is printed after the outputs are written; if stdout cannot be written the exit code is unchanged (the
  files on disk are the record) and a note goes to stderr.
* WHAT THIS PROVES (honest scope): the listed strings do / do not appear in a validated model's transcription of the pixels.
  It does NOT prove the screen is correct, laid out well, or free of other defects.
"""
import argparse, base64, datetime, hashlib, json, os, re, signal, stat, subprocess, sys, urllib.error, urllib.request, uuid

PROMPT = ("Transcribe every piece of text visible in this screenshot, exactly as written, one item per line. "
          "Do not describe the picture and do not add anything that is not visible.")
MAX_TOKENS = 512
MAX_REPLY_BYTES = 8 * 1024 * 1024  # llmctl validate_judge MAX_RESPONSE_BYTES
SUMS = "VISION_SHA256SUMS"
LEDGER = ".vision_verify_owned.json"
LEDGER_FORMAT = 2
CASE_KEYS = {"id", "image", "role", "match", "must_contain", "must_not_contain", "control_of", "allow_empty_answer", "note"}
PROVENANCE_GAPS = ["llmctl_validation_record_id", "llmctl_validation_record_age_s", "mmproj_sha256", "engine_version",
                   "launch_fingerprint", "answering_server_identity"]
DEFECTS = ("FAIL", "ACCEPTED-WRONG-SCREEN", "FAIL-MODEL-MISMATCH", "VACUOUS-CONTROL", "FAIL-NONDETERMINISTIC",
           "EMPTY-ANSWER-CONTROL", "FAIL-REJECTED")
O_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
O_LEAF = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
HELP = __doc__


class Undetermined(Exception):
    """The tool could not decide; exit 2 (or 1 when a defect was already determined)."""


class Usage(argparse.ArgumentParser):
    def error(self, message):
        raise Undetermined(f"usage: {message}")


# ------------------------------------------------------------------------------------------------------------ signals

SIG = {"pending": None, "armed": False}


def _on_signal(signum, frame):
    SIG["pending"] = signum
    if SIG["armed"]:
        SIG["armed"] = False
        raise Undetermined(f"interrupted by {signal.Signals(signum).name}")


class Held:
    """A step during which SIGINT / SIGTERM are only recorded (file writes and removals must not stop half-way)."""

    def __enter__(self):
        self.was = SIG["armed"]
        SIG["armed"] = False

    def __exit__(self, *exc):
        SIG["armed"] = self.was
        if exc[0] is None and self.was and SIG["pending"] is not None:
            SIG["armed"] = False
            raise Undetermined(f"interrupted by {signal.Signals(SIG['pending']).name}")
        return False


# ------------------------------------------------------------------------------------------------------------ judging

def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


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


def read_image(path, ident):
    """The bytes of an input image, opened once; it must still be the file (device, inode) seen in pre-flight."""
    try:
        with open(path, "rb") as f:
            st = os.fstat(f.fileno())
            raw = f.read()
    except OSError as ex:
        raise Undetermined(f"cannot read image {path}: {ex}")
    if (st.st_dev, st.st_ino) != ident:
        raise Undetermined(f"image {path} was replaced after the pre-flight check")
    return raw


def ask(endpoint, png_path, ident):
    """One model call, read as llmctl validate_judge ask() reads it (see READING A REPLY). Returns a dict: answer (str, or
    None when the reply cannot be read), model, finish_reason, reasoning_key, reasoning_chars, problem (why the reply cannot
    be judged, or None), rejected (HTTP 400/422 text, or None), sha256 of the exact bytes sent, prompt, max_tokens,
    sampling. Raises Undetermined only when nothing at all was received (no model id is known)."""
    try:
        timeout = int(os.environ.get("LLMCTL_VALIDATE_TIMEOUT", "180"))
    except ValueError:
        raise Undetermined("LLMCTL_VALIDATE_TIMEOUT is not an integer")
    raw = read_image(png_path, ident)
    prompt = PROMPT
    body = {"temperature": 0, "seed": 1, "top_k": 1, "max_tokens": MAX_TOKENS,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(raw).decode()}}]}]}
    rec = {"answer": None, "model": None, "finish_reason": None, "reasoning_key": None, "reasoning_chars": 0,
           "problem": None, "rejected": None, "sha256": sha256_bytes(raw), "prompt": prompt, "max_tokens": body["max_tokens"],
           "sampling": {"temperature": body["temperature"], "seed": body["seed"], "top_k": body["top_k"]}}
    req = urllib.request.Request(endpoint.rstrip("/") + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(MAX_REPLY_BYTES + 1)
    except Undetermined:  # SIGINT / SIGTERM while waiting: never folded into "model call failed"
        raise
    except urllib.error.HTTPError as ex:
        if ex.code in (400, 422):  # llmctl http_json: an answer-SHAPE refusal is a verdict on the served model
            rec["rejected"] = f"HTTP {ex.code}"
            return rec
        raise Undetermined(f"model call for {png_path} failed: HTTP {ex.code}")
    except Exception as ex:  # noqa: BLE001 - any other failure of the call is "could not determine"
        raise Undetermined(f"model call for {png_path} failed: {type(ex).__name__}: {ex}")
    if len(data) > MAX_REPLY_BYTES:
        raise Undetermined(f"model call for {png_path} failed: reply too large (> {MAX_REPLY_BYTES} bytes)")
    try:
        d = json.loads(data.decode("utf-8", "replace"))
    except ValueError as ex:
        raise Undetermined(f"model call for {png_path} failed: reply is not JSON: {ex}")
    if not isinstance(d, dict):
        raise Undetermined(f"model call for {png_path} failed: reply is not a JSON object")
    model = d.get("model", "unknown")
    rec["model"] = model if isinstance(model, str) else f"<non-text {type(model).__name__}>"
    try:
        ch = d["choices"][0]
        msg = ch["message"]
        content, finish = msg.get("content") or "", ch.get("finish_reason")
        rkey = "reasoning_content" if msg.get("reasoning_content") else ("reasoning" if msg.get("reasoning") else None)
    except (KeyError, IndexError, TypeError, AttributeError):
        rec["problem"] = f"malformed reply for {png_path}: {json.dumps(d)[:200]}"
        return rec
    if not isinstance(content, str):
        rec["problem"] = f"model answer for {png_path} is not text: {type(content).__name__}"
        return rec
    if finish is not None and not isinstance(finish, str):
        rec["problem"] = f"finish_reason for {png_path} is not text: {type(finish).__name__}"
        return rec
    reasoning = msg[rkey] if rkey else ""
    if not isinstance(reasoning, str):
        rec["problem"] = f"{rkey} for {png_path} is not text: {type(reasoning).__name__}"
        return rec
    rec.update(answer=content, finish_reason=finish, reasoning_key=rkey, reasoning_chars=len(reasoning))
    return rec


def incomplete_reason(r):
    """llmctl undetermined_reason() without a probe: why this reply is not a complete final answer, or None."""
    if r["finish_reason"] == "length" and r["reasoning_chars"]:
        return "was cut off (finish_reason length) while reasoning"
    if not r["answer"].strip() and r["reasoning_chars"]:
        return f"is empty but the model produced {r['reasoning_chars']} reasoning characters"
    return None


# ------------------------------------------------------------------------------------------------ output safety helpers

def _valid_output_rel(rel):
    return safe_rel(rel) and (rel == SUMS or rel.endswith(".vision.json"))


def _hash_fd(fd):
    h, n = hashlib.sha256(), 0
    while True:
        b = os.read(fd, 1 << 16)
        if not b:
            return h.hexdigest(), n
        h.update(b)
        n += len(b)


class OutDir:
    """--out, opened once by its realpath; every directory below it is opened by descriptor with O_NOFOLLOW."""

    def __init__(self, real):
        self.real, self.fds = real, {}

    def open_root(self, create):
        if "" in self.fds:
            return True
        if create:
            os.makedirs(self.real, exist_ok=True)
        try:
            self.fds[""] = os.open(self.real, O_DIR)
        except (FileNotFoundError, NotADirectoryError):
            if create:
                raise
            return False
        except OSError as ex:
            raise Undetermined(f"--out {self.real} cannot be opened as a directory: {ex}")
        return True

    def dir(self, reldir, create=False):
        """Descriptor of out/reldir, or None when it does not exist (and create is False). A component that is a link or
        a file is refused."""
        if reldir in self.fds:
            return self.fds[reldir]
        if not self.open_root(create):
            return None
        cur, path = self.fds[""], ""
        for comp in reldir.split("/") if reldir else []:
            path = f"{path}/{comp}" if path else comp
            if path in self.fds:
                cur = self.fds[path]
                continue
            try:
                fd = os.open(comp, O_DIR, dir_fd=cur)
            except FileNotFoundError:
                if not create:
                    return None
                os.mkdir(comp, 0o755, dir_fd=cur)
                fd = os.open(comp, O_DIR, dir_fd=cur)
            except OSError:
                raise Undetermined(f"output directory {os.path.join(self.real, path)} is a link or a file; "
                                   "refusing to write through it")
            self.fds[path] = cur = fd
        return cur

    def verify_paths(self):
        """Every directory used must still be what its path leads to."""
        for rel, fd in self.fds.items():
            p = os.path.join(self.real, rel) if rel else self.real
            a = os.fstat(fd)
            try:
                b = os.lstat(p)
            except OSError:
                b = None
            if b is None or not stat.S_ISDIR(b.st_mode) or (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
                raise Undetermined(f"output directory {p} was replaced while the tool was writing")

    def close(self):
        for fd in self.fds.values():
            os.close(fd)
        self.fds.clear()


def remove_if_mine(dfd, name, sha, size, inputs=frozenset()):
    """Remove dfd/name only when it is a regular file holding exactly the given bytes. Returns "removed", "absent" or
    "kept: <why>". Raises Undetermined when the file could not be put back after a mismatch."""
    try:
        st = os.stat(name, dir_fd=dfd, follow_symlinks=False)
    except FileNotFoundError:
        return "absent"
    if not stat.S_ISREG(st.st_mode):
        return "kept: not a regular file (link, directory or special file)"
    if (st.st_dev, st.st_ino) in inputs:
        return "kept: it is an input of this run"
    q = f".vv-del-{uuid.uuid4().hex}"
    try:
        os.rename(name, q, src_dir_fd=dfd, dst_dir_fd=dfd)
    except FileNotFoundError:
        return "absent"
    except OSError as ex:
        raise Undetermined(f"cannot remove the previous run's output {name}: {ex}")
    why = None
    try:
        fd = os.open(q, O_LEAF, dir_fd=dfd)
    except OSError:
        why = "not a regular file (link, directory or special file)"
    else:
        try:
            fst = os.fstat(fd)
            if not stat.S_ISREG(fst.st_mode):
                why = "not a regular file (link, directory or special file)"
            elif (fst.st_dev, fst.st_ino) in inputs:
                why = "it is an input of this run"
            elif _hash_fd(fd) != (sha, size):
                why = "its bytes are not the bytes this tool wrote"
        finally:
            os.close(fd)
    if why is None:
        os.unlink(q, dir_fd=dfd)
        return "removed"
    try:  # put it back without clobbering anything that appeared at the name meanwhile
        os.link(q, name, src_dir_fd=dfd, dst_dir_fd=dfd, follow_symlinks=False)
        os.unlink(q, dir_fd=dfd)
    except OSError as ex:
        raise Undetermined(f"a file at {name} is not this tool's and could not be put back ({ex}); it is kept as {q}")
    return f"kept: {why}"


def read_ledger(out):
    """The previous run's ledger as (entries, raw bytes), or None when there is none. Any other shape is Undetermined."""
    root = out.dir("")
    if root is None:
        return None
    led = os.path.join(out.real, LEDGER)
    try:
        fd = os.open(LEDGER, O_LEAF, dir_fd=root)
    except FileNotFoundError:
        return None
    except OSError as ex:
        raise Undetermined(f"{led} is not a regular file (link or directory); refusing to use it ({ex})")
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Undetermined(f"{led} is not a regular file (link or directory); refusing to use it")
        chunks = []
        while True:
            b = os.read(fd, 1 << 16)
            if not b:
                break
            chunks.append(b)
    finally:
        os.close(fd)
    raw = b"".join(chunks)
    bad = f"the ownership ledger {led} is not a format-{LEDGER_FORMAT} vision_verify ledger; nothing was removed - remove it by hand"
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as ex:
        raise Undetermined(f"{bad} ({type(ex).__name__})")
    if not (isinstance(doc, dict) and set(doc) == {"tool", "format", "run_id", "files"} and doc["tool"] == "vision_verify"
            and doc["format"] == LEDGER_FORMAT and isinstance(doc["files"], list)):
        raise Undetermined(bad)
    paths = set()
    for e in doc["files"]:
        if not (isinstance(e, dict) and set(e) == {"path", "sha256", "size"} and isinstance(e["path"], str)
                and _valid_output_rel(e["path"]) and isinstance(e["sha256"], str)
                and re.fullmatch(r"[0-9a-f]{64}", e["sha256"]) and type(e["size"]) is int and e["size"] >= 0):
            raise Undetermined(f"{bad} (entry {e!r})")
        if e["path"] in paths:
            raise Undetermined(f"{bad} (duplicate entry {e['path']!r})")
        paths.add(e["path"])
    return doc["files"], raw


def remove_owned(out, inputs):
    """Remove the previous run's files that still hold the bytes it wrote, then its ledger. Returns (removed, kept notes)."""
    got = read_ledger(out)
    if got is None:
        return [], []
    entries, raw = got
    removed, kept = [], []
    for e in entries:
        d, base = os.path.split(e["path"])
        try:
            dfd = out.dir(d)
        except Undetermined as ex:
            kept.append(f"{e['path']}: {ex}")
            continue
        if dfd is None:
            continue
        res = remove_if_mine(dfd, base, e["sha256"], e["size"], inputs)
        if res == "removed":
            removed.append(e["path"])
        elif res != "absent":
            kept.append(f"{e['path']}: {res[6:]}")
    res = remove_if_mine(out.dir(""), LEDGER, sha256_bytes(raw), len(raw))
    if res.startswith("kept"):
        raise Undetermined(f"the ownership ledger changed while it was read ({res[6:]}); nothing more was removed")
    return removed, kept


def check_output_slot(out, rel):
    """Refuse when an output path is not reachable through real directories, or is occupied."""
    d, base = os.path.split(rel)
    dfd = out.dir(d)
    if dfd is None:
        return
    try:
        os.stat(base, dir_fd=dfd, follow_symlinks=False)
    except FileNotFoundError:
        return
    raise Undetermined(f"output path {os.path.join(out.real, rel)} is occupied by a file, link or directory this tool "
                       "does not own; remove it or choose another --out")


def write_output(out, rel, text):
    """No-clobber publish of out/rel: a private temp file is written and hard-linked to the final name, which fails when
    anything is there. Returns (rel, sha256, size)."""
    data = text.encode("utf-8")
    d, base = os.path.split(rel)
    dfd = out.dir(d, create=True)
    tmp = f".vv-{uuid.uuid4().hex}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0), 0o644, dir_fd=dfd)
    try:
        try:
            os.fchmod(fd, 0o644)
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
        finally:
            os.close(fd)
        try:
            os.link(tmp, base, src_dir_fd=dfd, dst_dir_fd=dfd, follow_symlinks=False)
        except FileExistsError:
            raise Undetermined(f"output path {os.path.join(out.real, rel)} was occupied by another writer while the tool "
                               "was running; it was not overwritten")
    finally:
        os.unlink(tmp, dir_fd=dfd)
    return rel, sha256_bytes(data), len(data)


def _inside(root, p):
    return p != root and os.path.commonpath([root, p]) == root


# ------------------------------------------------------------------------------------------------------------ the run

def preflight(a):
    """Everything checked without the model. Returns (cases, shots_real, out_real, inputs, idents) or an int exit code."""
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
    idents = {}
    try:
        mst = os.stat(a.manifest)
        input_ids = {(mst.st_dev, mst.st_ino)}
    except OSError as ex:
        raise Undetermined(f"cannot stat manifest {a.manifest}: {ex}")
    for c in cases:
        lex = os.path.join(shots_real, c["image"])
        real = os.path.realpath(lex)
        if not _inside(shots_real, real):
            raise Undetermined(f"image {c['image']!r} resolves outside --shots ({real}); refusing to read it")
        if not os.path.isfile(real) or not os.access(real, os.R_OK):
            raise Undetermined(f"image {c['image']!r} not found or unreadable under --shots {a.shots}")
        st = os.stat(real)
        idents[c["image"]] = (st.st_dev, st.st_ino)
        input_ids.add(idents[c["image"]])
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
    return cases, shots_real, out_real, frozenset(input_ids), idents


def judge_case(c, r, smodel, golden, seen):
    """Verdict for one case from one reply. Determined properties first (§11.4.277(A.1)); raises Undetermined only when
    none of them is a defect. Returns (verdict, missing, hit, vacuous)."""
    role, match, img = c.get("role", "golden"), c.get("match", "substring"), c["image"]
    if r["rejected"]:
        return "FAIL-REJECTED", [], [], []
    if r["model"] != smodel:
        return "FAIL-MODEL-MISMATCH", [], [], []
    if r["problem"]:
        raise Undetermined(r["problem"])
    prev = seen.get(img)
    if prev is not None and prev[1] != r["sha256"]:
        raise Undetermined(f"image {img} changed on disk between two model calls")
    why = incomplete_reason(r)
    complete = why is None and r["finish_reason"] != "length"
    if complete and prev is not None and prev[2] and prev[0] != r["answer"]:
        return "FAIL-NONDETERMINISTIC", [], [], []
    if why:
        raise Undetermined(f"answer for {img} {why}")
    answer = r["answer"]
    if prev is None:
        seen[img] = (answer, r["sha256"], complete)
    ok, missing, hit = judge(answer, c.get("must_contain", []), c.get("must_not_contain", []), match)
    if role == "golden":
        golden[c["id"]] = (answer, r["finish_reason"] != "length")
        verdict = "PASS" if ok else "FAIL"
    else:
        if not answer.strip() and not c.get("allow_empty_answer", False):
            return "EMPTY-ANSWER-CONTROL", missing, hit, []
        pa, pcomplete = golden.get(c["control_of"], ("", False))
        vacuous = [t for t in c.get("must_contain", []) + c.get("must_not_contain", []) if not _has(pa, t, match)]
        if vacuous:
            if not pcomplete:
                raise Undetermined(f"control {img} looks vacuous but its golden's answer was cut off or unreadable")
            return "VACUOUS-CONTROL", missing, hit, vacuous
        verdict = "REJECTED-AS-EXPECTED" if not ok else "ACCEPTED-WRONG-SCREEN"
    if r["finish_reason"] == "length" and verdict in ("PASS", "REJECTED-AS-EXPECTED"):
        raise Undetermined(f"answer for {img} was cut off (finish_reason length) and would be {verdict}; "
                           "a cut-off pass is not trusted")
    return verdict, missing, hit, []


def run(a, argv):
    """Returns (exit_code, stdout_lines)."""
    run_id, started = uuid.uuid4().hex, datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pf = preflight(a)
    if isinstance(pf, int):
        return pf, []
    cases, shots_real, out_real, input_ids, idents = pf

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

    out = OutDir(out_real)
    try:
        return _judge_and_write(a, argv, cases, shots_real, out, input_ids, idents, ep, smodel, run_id, started)
    finally:
        out.close()


def _judge_and_write(a, argv, cases, shots_real, out, input_ids, idents, ep, smodel, run_id, started):
    # ---- the judging step starts: remove the previous run's own outputs, then make sure every slot is free
    vrels = {id(c): vname(c) for c in cases}
    with Held():
        _, kept = remove_owned(out, input_ids)
    for k in kept:
        print(f"vision_verify: note - kept {k}", file=sys.stderr)
    for rel in list(vrels.values()) + [SUMS, LEDGER]:
        check_output_slot(out, rel)

    bad, rows, written = 0, [], []
    try:
        # ---- judge every case in memory; nothing is written until all cases are decided
        golden, seen = {}, {}
        for c in sorted(cases, key=lambda c: c.get("role", "golden") != "golden"):
            png = os.path.join(shots_real, c["image"])
            r = ask(ep, png, idents[c["image"]])
            verdict, missing, hit, vacuous = judge_case(c, r, smodel, golden, seen)
            if verdict in DEFECTS:
                bad += 1
            role = c.get("role", "golden")
            rows.append({"image": c["image"], "image_sha256": r["sha256"], "role": role, "profile": a.profile,
                         "model": r["model"], "served_model": smodel, "endpoint": ep, "llmctl_require_validated": 0,
                         "match": c.get("match", "substring"), "id": c.get("id"), "control_of": c.get("control_of"),
                         "vacuous_strings": vacuous, "prompt": r["prompt"], "answer": r["answer"],
                         "finish_reason": r["finish_reason"], "max_tokens": r["max_tokens"],
                         "reasoning_key": r["reasoning_key"], "reasoning_chars": r["reasoning_chars"],
                         "http_rejected": r["rejected"], "reply_problem": r["problem"],
                         "must_contain": c.get("must_contain", []), "must_not_contain": c.get("must_not_contain", []),
                         "missing": missing, "forbidden_hit": hit, "verdict": verdict, "verdict_file": vrels[id(c)],
                         "run_id": run_id, "started_utc": started, "argv": list(argv), "sampling": r["sampling"],
                         "provenance_gaps": PROVENANCE_GAPS, **{k: None for k in PROVENANCE_GAPS}})

        # ---- re-check every judged image, then write: verdicts, VISION_SHA256SUMS, and the ledger LAST
        lines, done = [], set()
        for r in rows:
            img = os.path.join(shots_real, r["image"])
            now = sha256_bytes(read_image(img, idents[r["image"]]))
            if now != r["image_sha256"]:
                raise Undetermined(f"image {r['image']} changed on disk after it was judged")
            rel = os.path.relpath(img, out.real)
            if rel not in done:
                done.add(rel)
                lines.append([now, rel])
        if any("\n" in rel or "\\" in rel for _, rel in lines):
            raise Undetermined("a VISION_SHA256SUMS path would contain a newline or a backslash")
        with Held():
            try:
                for r in rows:
                    written.append(write_output(out, r["verdict_file"], json.dumps(r, indent=2, sort_keys=True)))
                for rel, h, _ in written:
                    lines.append([h, rel])
                text = "".join(f"{h}  {rel}\n" for h, rel in lines)
                written.append(write_output(out, SUMS, text))
                out.verify_paths()
                ledger = json.dumps({"tool": "vision_verify", "format": LEDGER_FORMAT, "run_id": run_id,
                                     "files": [{"path": rel, "sha256": h, "size": n} for rel, h, n in written]}, indent=2)
                written.append(write_output(out, LEDGER, ledger))
            except OSError as ex:
                raise Undetermined(f"cannot write outputs to {out.real}: {ex}")
    except Exception as ex:  # noqa: BLE001 - classified below: never lose a determined defect, never leave this run's files
        SIG["armed"] = False
        _cleanup(out, written)
        if bad:  # §11.4.277(A.1): a determined wrong result outranks "could not determine"
            why = str(ex) if isinstance(ex, Undetermined) else f"unexpected {type(ex).__name__}: {ex}"
            print(f"vision_verify: INCOMPLETE - {why}", file=sys.stderr)
            lines_out = [f"{r['verdict']:22s} {r['role']:12s} {r['image']}" for r in rows if r["verdict"] in DEFECTS]
            lines_out.append(f"vision_verify: INCOMPLETE - {bad} defect(s) determined before the run stopped; "
                             f"nothing written; run_id {run_id}")
            return 1, lines_out
        raise
    SIG["armed"] = False
    report = [f"{r['verdict']:22s} {r['role']:12s} {r['image']}" for r in rows]
    report.append(f"vision_verify: {len(rows)} images, {bad} defect(s), run_id {run_id}")
    return (1 if bad else 0), report


def _cleanup(out, written):
    """Remove this run's files, each only when it still holds the bytes written; never raises."""
    for rel, h, n in reversed(written):
        d, base = os.path.split(rel)
        try:
            res = remove_if_mine(out.fds[d], base, h, n)
        except (Undetermined, OSError, KeyError) as ex:
            res = f"kept: {ex}"
        if res.startswith("kept"):
            print(f"vision_verify: note - {os.path.join(out.real, rel)} {res}", file=sys.stderr)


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
    saved = {}
    try:
        for s in (signal.SIGINT, signal.SIGTERM):
            saved[s] = signal.signal(s, _on_signal)
    except ValueError:  # not the main thread: signals stay with the caller
        saved = {}
    SIG.update(pending=None, armed=bool(saved))
    try:
        if argv == ["--help"]:
            _emit([HELP.rstrip()])
            return 0
        a = parse(argv)
        rc, lines = run(a, argv)
        SIG["armed"] = False
        _emit(lines)
        return rc
    except Undetermined as ex:
        print(f"vision_verify: UNDETERMINED - {ex}", file=sys.stderr)
        return 2
    except Exception as ex:  # noqa: BLE001 - an unforeseen failure is never reported as a defect (exit 1)
        print(f"vision_verify: UNDETERMINED - unexpected {type(ex).__name__}: {ex}", file=sys.stderr)
        return 2
    finally:
        SIG["armed"] = False
        for s, h in saved.items():
            signal.signal(s, h)


if __name__ == "__main__":
    sys.exit(main())
