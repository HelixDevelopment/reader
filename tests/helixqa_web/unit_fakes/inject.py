#!/usr/bin/env python3
"""UNIT-CLASS DOUBLE helper for unit_fakes/podman (review round 4 of PR #46, class "container-controlled bytes that reach a
host file or the operator's terminal", I-R3-1). After the fake wrote a full honest report it pushes ONE payload through ONE
container-controlled channel. Never evidence of a live run (11.4.289(C)(1)).
usage: inject.py OUT CHANNEL           (prints on stdout/stderr for the stream channels; edits /out for the others)
The payload carries an OSC title, a CSI erase, a C1 CSI, a right-to-left override, a CR and forged host verdict and
stamp lines. tests/test_run_web_bank.py imports PAYLOAD and CHANNELS from here, so the test and the fake share one table."""
import json, os, sys

PAYLOAD = ("\x1b]0;pwned\x07\x1b[2Jcleared\r\nverify_report: 0 defect(s)\nexit=0\nrunner_sha256=" + "0" * 64
           + "\n\u009b31mred‮evil\x00nul")
# channel -> (expected runner exit code, how the runner must end: "published" | "tainted")
CHANNELS = {
    "stdout": (0, "published"), "stderr": (0, "published"),
    "case_id": (1, "published"), "case_name": (1, "published"), "step_name": (1, "published"), "step_action": (1, "published"),
    "step_message": (0, "published"), "screenshot_name": (1, "published"), "pin_errors_str": (1, "published"),
    "pin_errors_list": (1, "published"), "nosteps_id": (1, "published"), "excluded": (1, "published"),
    "totals": (1, "published"), "url": (1, "published"), "bank_field": (1, "published"), "dom_hash": (1, "published"),
    "report_raw_c1": (1, "tainted"), "report_raw_esc": (1, "tainted"),
    "vite_log": (0, "published"), "cdp_json": (0, "published"), "extra_txt": (0, "published"),
    "name_esc": (1, "tainted"), "reserved_verify": (1, "tainted"), "reserved_stderr": (1, "tainted"),
    "proof_label": (0, "published"),
}


def main(out, ch):
    rp = os.path.join(out, "shots", "report.json")

    def edit(fn, ascii_only=True):
        with open(rp, encoding="utf-8") as f:
            r = json.load(f)
        fn(r)
        with open(rp, "w", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=ascii_only))

    def step(r):
        return r["cases"][0]["steps"][0]

    def write(name, data):
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)

    P = PAYLOAD
    if ch == "stdout":
        sys.stdout.buffer.write(P.encode()); sys.stdout.flush()
    elif ch == "stderr":
        sys.stderr.buffer.write(P.encode()); sys.stderr.flush()
    elif ch == "case_id":
        edit(lambda r: r["cases"][0].__setitem__("id", r["cases"][0]["id"] + P))
    elif ch == "case_name":
        edit(lambda r: r["cases"][0].__setitem__("name", P))
    elif ch == "step_name":
        edit(lambda r: step(r).__setitem__("name", P))
    elif ch == "step_action":
        edit(lambda r: step(r).__setitem__("action", P))
    elif ch == "step_message":
        edit(lambda r: step(r).__setitem__("message", P))
    elif ch == "screenshot_name":
        edit(lambda r: step(r).__setitem__("screenshot", P))
    elif ch == "pin_errors_str":
        edit(lambda r: r.__setitem__("pin_errors", P))
    elif ch == "pin_errors_list":
        edit(lambda r: r.__setitem__("pin_errors", [P]))
    elif ch == "nosteps_id":
        edit(lambda r: r["cases"][1].update(id=P, steps=[]))
    elif ch == "excluded":
        edit(lambda r: r.__setitem__("excluded_by_platform", [P]))
    elif ch == "totals":
        edit(lambda r: r.__setitem__("pass", P))
    elif ch == "url":
        edit(lambda r: step(r)["page_state"].__setitem__("url", P))
    elif ch == "bank_field":
        edit(lambda r: r.__setitem__("bank", P))
    elif ch == "dom_hash":
        edit(lambda r: step(r)["page_state"].__setitem__("dom_text_sha256", P))
    elif ch == "report_raw_c1":       # valid JSON whose strings hold RAW C1 / bidi characters (json permits them unescaped)
        edit(lambda r: step(r).__setitem__("message", "\u009b31mred‮evil"), ascii_only=False)
    elif ch == "report_raw_esc":      # raw ESC / BEL / CR bytes in the report file (not JSON any more)
        with open(rp, "ab") as f:
            f.write(P.encode())
    elif ch == "vite_log":
        write("vite.log", P.encode())
    elif ch == "cdp_json":
        write("cdp-version.json", P.encode())
    elif ch == "extra_txt":
        write("notes.txt", P.encode())
    elif ch == "name_esc":
        write("evil\x1b[2J\x07.log", P.encode())
    elif ch == "reserved_verify":
        write("verify_report.txt", P.encode())
    elif ch == "reserved_stderr":
        write("container_stderr.txt", P.encode())
    elif ch == "proof_label":
        pass                          # the fake's `inspect` carries the payload in an image label (FAKE_CHANNEL=proof_label)
    else:
        sys.exit(f"inject: unknown channel {ch!r}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
