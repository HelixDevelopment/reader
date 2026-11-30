#!/usr/bin/env python3
"""UNIT-CLASS DOUBLE helper for unit_fakes/podman: writes a SIMULATED webrunner output tree (report.json + PNG-shaped files)
into OUT, built the way the real webrunner builds it: case ids, case names, step names and actions come from the bank the
container was given (BANK = the mounted bank copy). Never evidence of a live run.
usage: mkreport.py OUT MODE BANK   (the checked-in bank selects 2 cases / 12 + 5 = 17 steps)
Each step's page_state carries the app origin URL and a 64-hex dom_text_sha256, as the real webrunner's would.
Modes:
  ok          the bank selection, every step PASS, one screenshot per step, pins = real counts
  shrunk      first case, first step only, pins rewritten to 1/1 (truncated but self-consistent; review round 1 S2)
  sharedshot  the full selection, every step cites ONE screenshot (review round 1 S1)
  zerostep    the second case with zero steps (review round 1 S3)
  ids_swapped / foreign_ids / redistrib_16_1 / order_rev   totals unchanged, structure wrong (review round 2, m-R2-1):
              case ids exchanged; ids X / Y; the first case takes all but one step of the second; cases in reverse order"""
import hashlib, json, os, sys
import yaml

out, mode, bank = sys.argv[1], sys.argv[2], sys.argv[3]
with open(bank, encoding="utf-8") as fh:
    doc = yaml.safe_load(fh)
sel = [c for c in doc["test_cases"] if not c.get("platforms") or "web" in c["platforms"]]
plan = [[c["id"], c["name"], [(s["name"], s["action"]) for s in c["steps"]]] for c in sel]
if mode == "shrunk":
    plan = [[plan[0][0], plan[0][1], plan[0][2][:1]]]
elif mode == "zerostep":
    plan[1][2] = []
elif mode == "ids_swapped":
    plan[0][0], plan[1][0] = plan[1][0], plan[0][0]
elif mode == "foreign_ids":
    plan[0][0], plan[1][0] = "X", "Y"
elif mode == "redistrib_16_1":
    plan[0][2], plan[1][2] = plan[0][2] + plan[1][2][:-1], plan[1][2][-1:]
elif mode == "order_rev":
    plan.reverse()
elif mode not in ("ok", "sharedshot"):
    sys.exit(f"mkreport: unknown mode {mode}")
shots = os.path.join(out, "shots"); os.makedirs(shots, exist_ok=True)
for n, t in (("vite.log", "vite"), ("chrome.log", "chrome")):
    with open(os.path.join(out, n), "w") as f:
        f.write(t + "\n")
cases, total, first = [], 0, None
for cid, cname, steps_in in plan:
    steps = []
    for i, (sname, action) in enumerate(steps_in, 1):
        if mode == "sharedshot" and first:
            name, digest = first
        else:
            png = b"\x89PNG\r\n\x1a\n" + f"{cid}-{i}".encode()
            name = f"{cid}-step{i:02d}.png"
            with open(os.path.join(shots, name), "wb") as f:
                f.write(png)
            digest = hashlib.sha256(png).hexdigest(); first = first or (name, digest)
        steps.append({"name": sname, "action": action, "verdict": "PASS", "message": "", "attempts": 1,
                      "screenshot": name, "screenshot_sha256": digest,
                      "page_state": {"url": "http://127.0.0.1:4173/", "viewport_width": 1920, "viewport_height": 937,
                                     "dom_text_sha256": hashlib.sha256(f"{cid} {i}".encode()).hexdigest()}})
        total += 1
    cases.append({"id": cid, "name": cname, "verdict": "PASS", "steps": steps})
rep = {"bank": "/work/banks/bank.yaml", "pass": total, "fail": 0, "skip": 0, "cases": cases,
       "expected_cases": len(plan), "expected_steps": total}
with open(os.path.join(shots, "report.json"), "w") as f:
    f.write(json.dumps(rep))
