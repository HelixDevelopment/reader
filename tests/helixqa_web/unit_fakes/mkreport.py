#!/usr/bin/env python3
"""UNIT-CLASS DOUBLE helper for unit_fakes/podman: writes a SIMULATED webrunner output tree (report.json + PNG-shaped files)
into OUT. Never evidence of a live run. Modes (the checked-in bank pins 2 cases / 12 + 5 = 17 steps):
  ok          2 cases / 17 PASS steps, pins 2/17, one screenshot per step
  shrunk      1 case / 1 PASS step, pins rewritten to 1/1 (truncated but self-consistent; review round 1 S2)
  sharedshot  2 cases / 17 PASS steps, every step cites ONE screenshot (review round 1 S1)
  zerostep    2 cases, the second with zero steps, pins 2/12 (review round 1 S3)"""
import hashlib, json, os, sys
out, mode = sys.argv[1], sys.argv[2]
shots = os.path.join(out, "shots"); os.makedirs(shots, exist_ok=True)
for n, t in (("vite.log", "vite"), ("chrome.log", "chrome")):
    with open(os.path.join(out, n), "w") as f:
        f.write(t + "\n")
plan = {"ok": [("HLX-WEB-001", 12), ("HLX-WEB-002", 5)], "sharedshot": [("HLX-WEB-001", 12), ("HLX-WEB-002", 5)],
        "shrunk": [("HLX-WEB-001", 1)], "zerostep": [("HLX-WEB-001", 12), ("HLX-WEB-002", 0)]}[mode]
cases, total, first = [], 0, None
for cid, n in plan:
    steps = []
    for i in range(1, n + 1):
        if mode == "sharedshot" and first:
            name, digest = first
        else:
            png = b"\x89PNG\r\n\x1a\n" + f"{cid}-{i}".encode()
            name = f"{cid}-step{i:02d}.png"
            with open(os.path.join(shots, name), "wb") as f:
                f.write(png)
            digest = hashlib.sha256(png).hexdigest(); first = first or (name, digest)
        steps.append({"name": f"s{i}", "action": "playwright: x", "verdict": "PASS", "message": "", "attempts": 1,
                      "screenshot": name, "screenshot_sha256": digest,
                      "page_state": {"url": "u", "viewport_width": 1920, "viewport_height": 937, "dom_text_sha256": "ab"}})
        total += 1
    cases.append({"id": cid, "name": cid, "verdict": "PASS", "steps": steps})
rep = {"bank": "b", "pass": total, "fail": 0, "skip": 0, "cases": cases, "expected_cases": len(plan), "expected_steps": total}
with open(os.path.join(shots, "report.json"), "w") as f:
    f.write(json.dumps(rep))
