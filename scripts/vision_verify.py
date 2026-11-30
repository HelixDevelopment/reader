#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""vision_verify.py - HRD-039 / GAP-003: put the Vision "eyes" on captured screenshots (§11.4.277, §11.4.107).

usage: vision_verify.py --manifest M.json --shots DIR --profile vision [--endpoint URL] [--out DIR]

* GATE FIRST (§11.4.277(A)): `llmctl require-validated <profile>` must exit 0 (LLMCTL_BIN overrides the binary,
  used only by tests). If it does not, NO verdict file is written and the exit status is 3 -- an unvalidated
  model never produces a verdict, so a report cannot bluff.
* The endpoint defaults to `llmctl endpoint <profile>` (printed only for a running + published + validated profile).
* ENDPOINT PINNING: the endpoint used MUST equal `llmctl endpoint <profile>` (the validated, published one). An
  --endpoint that differs is refused (exit 3), so an unvalidated server cannot be substituted. The model id the server
  reports at /v1/models must equal the model id in each chat response (else FAIL), and both are recorded in every verdict.
* MANIFEST SHAPE: at least one golden AND one bad-control case are required (exit 4 otherwise); a manifest with no
  case that can fail proves nothing. "match": "token" on a case makes must_contain / must_not_contain whole-token
  matches (hq-novel does not match hq-novel2); the default "substring" is case-insensitive substring.
* CONTROL PAIRING: a bad-control is the image of a DIFFERENT screen judged with the expectations of a golden screen
  (control_of = that golden's id), or the same screen judged with a must_not_contain string that really is on it. For the
  control to be non-vacuous, EVERY string in its must_contain / must_not_contain must appear in the paired golden's own
  transcription (else verdict VACUOUS-CONTROL, a defect). Goldens need a unique id and a non-empty must_contain; (image,
  role) pairs are unique.
* WHAT THIS PROVES (honest scope): the judge shows that the listed strings do / do not appear in a validated model's
  transcription of the pixels. It does NOT prove the screen is correct, laid out well, or free of other defects.
* Per image: the model is asked, at temperature 0, to transcribe every visible text item; a DETERMINISTIC judge
  (no model in the judge) checks the transcription for the manifest's must_contain / must_not_contain strings.
  Case role "golden" must PASS; role "bad-control" (a screenshot of the WRONG screen judged against this screen's
  expectations) must be REJECTED -- if the oracle accepts it, the whole run FAILs (the eyes are blind).
* Output beside each image: <image>.<role>.vision.json (sha256 of the PNG, profile, model, prompt, answer, verdict) and a
  SHA256SUMS manifest over PNGs + verdicts. Exit 0 only when every golden PASSed and every bad-control was rejected.
"""
import argparse, base64, hashlib, json, os, re, subprocess, sys, urllib.request

PROMPT = ("Transcribe every piece of text visible in this screenshot, exactly as written, one item per line. "
          "Do not describe the picture and do not add anything that is not visible.")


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
    return subprocess.run([os.environ.get("LLMCTL_BIN", "llmctl"), *args], capture_output=True, text=True, timeout=60)


def served_model(endpoint):
    with urllib.request.urlopen(endpoint.rstrip("/") + "/v1/models", timeout=30) as r:
        d = json.load(r)
    return d["data"][0]["id"]


def check_manifest(cases):
    roles = [c.get("role", "golden") for c in cases]
    errs = []
    if not cases:
        errs.append("manifest has 0 cases")
    if "golden" not in roles:
        errs.append("manifest has no golden case")
    if "bad-control" not in roles:
        errs.append("manifest has no bad-control case")
    seen, ids = set(), {}
    for c in cases:
        role = c.get("role", "golden")
        if role not in ("golden", "bad-control"):
            errs.append(f"unknown role {role!r}")
        if c.get("match", "substring") not in ("substring", "token"):
            errs.append(f"unknown match {c.get('match')!r}")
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
        if c.get("role", "golden") == "bad-control":
            if c.get("control_of") not in ids:
                errs.append(f"bad-control {c.get('image')!r} control_of {c.get('control_of')!r} is not a golden id")
            if not (c.get("must_contain") or c.get("must_not_contain")):
                errs.append(f"bad-control {c.get('image')!r} has no expectations")
    return errs


def ask(endpoint, png_path, seed=1):
    b64 = base64.b64encode(open(png_path, "rb").read()).decode()
    body = {"temperature": 0, "seed": seed, "max_tokens": 512,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]}]}
    req = urllib.request.Request(endpoint.rstrip("/") + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=int(os.environ.get("LLMCTL_VALIDATE_TIMEOUT", "180"))) as r:
        d = json.load(r)
    return d["choices"][0]["message"]["content"], d.get("model", "unknown")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--shots", required=True)
    ap.add_argument("--profile", default="vision")
    ap.add_argument("--endpoint")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    out = a.out or a.shots

    g = llmctl("require-validated", a.profile)
    if g.returncode != 0:
        print(f"vision_verify: REFUSED - llmctl require-validated {a.profile} exit {g.returncode}: "
              f"{(g.stderr or g.stdout).strip()[:300]}", file=sys.stderr)
        return 3
    ep = a.endpoint
    e = llmctl("endpoint", a.profile)
    if e.returncode != 0 or not e.stdout.strip():
        print(f"vision_verify: REFUSED - no endpoint for {a.profile}: {(e.stderr or e.stdout).strip()[:300]}", file=sys.stderr)
        return 3
    validated_ep = e.stdout.strip()
    if ep and ep.rstrip("/") != validated_ep.rstrip("/"):
        print(f"vision_verify: REFUSED - --endpoint {ep} is not the validated endpoint {validated_ep} (llmctl endpoint {a.profile})", file=sys.stderr)
        return 3
    ep = validated_ep
    try:
        smodel = served_model(ep)
    except Exception as ex:  # noqa: BLE001
        print(f"vision_verify: REFUSED - cannot read {ep}/v1/models: {ex}", file=sys.stderr)
        return 3

    cases = json.load(open(a.manifest))["cases"]
    merrs = check_manifest(cases)
    if merrs:
        print("vision_verify: BAD MANIFEST - " + "; ".join(merrs), file=sys.stderr)
        return 4
    os.makedirs(out, exist_ok=True)
    bad, rows, golden_answer = 0, [], {}
    for c in sorted(cases, key=lambda c: c.get("role", "golden") != "golden"):
        png = os.path.join(a.shots, c["image"])
        answer, model = ask(ep, png)
        role = c.get("role", "golden")
        match = c.get("match", "substring")
        ok, missing, hit = judge(answer, c.get("must_contain", []), c.get("must_not_contain", []), match)
        mismatch = model != smodel
        if role == "golden":
            golden_answer[c["id"]] = answer
        vacuous = []
        if role == "bad-control":
            pa = golden_answer.get(c["control_of"], "")
            vacuous = [t for t in c.get("must_contain", []) + c.get("must_not_contain", []) if not _has(pa, t, match)]
        verdict = ("PASS" if ok else "FAIL") if role == "golden" else ("REJECTED-AS-EXPECTED" if not ok else "ACCEPTED-WRONG-SCREEN")
        if vacuous:
            verdict = "VACUOUS-CONTROL"
        if mismatch:
            verdict = "FAIL-MODEL-MISMATCH"
        if verdict in ("FAIL", "ACCEPTED-WRONG-SCREEN", "FAIL-MODEL-MISMATCH", "VACUOUS-CONTROL"):
            bad += 1
        rec = {"image": c["image"], "image_sha256": sha256_file(png), "role": role, "profile": a.profile, "model": model, "served_model": smodel, "endpoint": ep, "llmctl_require_validated": 0, "match": match, "id": c.get("id"), "control_of": c.get("control_of"), "vacuous_strings": vacuous,
               "prompt": PROMPT, "answer": answer, "must_contain": c.get("must_contain", []),
               "must_not_contain": c.get("must_not_contain", []), "missing": missing, "forbidden_hit": hit, "verdict": verdict}
        vname = f"{c['image']}.{role}.vision.json"
        rec["verdict_file"] = vname
        json.dump(rec, open(os.path.join(out, vname), "w"), indent=2, sort_keys=True)
        rows.append(rec)
        print(f"{verdict:22s} {role:12s} {c['image']}")
    with open(os.path.join(out, "VISION_SHA256SUMS"), "w") as f:
        for r in rows:
            for n in sorted({r["image"], r["verdict_file"]}):
                path = os.path.join(out, n) if os.path.exists(os.path.join(out, n)) else os.path.join(a.shots, n)
                f.write(f"{sha256_file(path)}  {n}\n")
    print(f"vision_verify: {len(rows)} images, {bad} defect(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
