#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""publish_web.py - HRD-038 tree policy for the web runner's container-written output (review round 4 of PR #46, class
"container-controlled bytes that reach a host file or the operator's terminal", I-R3-1 / guard G5 of the class matrix).

usage: publish_web.py OUT          exit 0 published, 1 refused (tainted, reasons on stderr, escaped), 2 usage
Runs on the HOST after the container is gone and after `safe_io.py scan OUT --allow` (which already refused links,
special files, hard links, deny-table names, unsafe name characters and non-allow-listed extensions). It enforces the
layout the webrunner and inside_web_bank.sh really produce and makes every remaining container text file safe to read:
  * OUT holds regular files and ONE directory, shots/; shots/ holds no directory and only report.json and *.png files;
  * an image (png, jpg, jpeg, gif, webp) or video (mp4, webm) outside shots/ is refused;
  * the names the host writes itself (verify_report.txt, container_proof.json, container_stdout.txt,
    container_stderr.txt) are refused when the container planted them;
  * shots/report.json must be valid UTF-8 without a raw control character (C0 other than newline / tab, DEL, C1, bidi,
    zero-width, line separators): it stays byte-exact (its sha256 is sealed and re-verified) and is refused instead;
  * every other OUT file (vite.log, chrome.log, cdp-version.json, any other allow-listed text) is REWRITTEN in place
    through tools/isolation/sanitize.py with the prefix "[container] ", so a published container text file can hold no
    terminal control and no line that equals a host marker.
Honest boundary: PNG bytes are kept as they are (binary evidence, hashed, never decoded as text by a host tool); the
rewritten text is still only what the container printed, not evidence that it is true.
"""
import os, re, stat, sys
from pathlib import Path

_ISO = Path(__file__).resolve().parents[2] / "tools" / "isolation"
sys.path.insert(0, str(_ISO))
import safe_io      # noqa: E402  (host-side helpers: no-follow reads, exclusive replace)
import sanitize     # noqa: E402

RESERVED = frozenset({"verify_report.txt", "container_proof.json", "container_stdout.txt", "container_stderr.txt"})
MEDIA = frozenset({"png", "jpg", "jpeg", "gif", "webp", "mp4", "webm"})
PREFIX = "[container] "
RAW_CTL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f​-‏ -‮⁠⁦-⁩؜﻿]")


def problems(out):
    """-> (list of refusal reasons, list of top-level text files to rewrite); reads nothing outside `out`."""
    bad, rewrite = [], []
    for name in sorted(os.listdir(out)):
        st = os.lstat(os.path.join(out, name))
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if stat.S_ISDIR(st.st_mode):
            if name != "shots":
                bad.append(f"directory {name!r}: only shots/ may be a directory")
            continue
        if not stat.S_ISREG(st.st_mode):
            bad.append(f"{name!r}: not a regular file")
        elif name in RESERVED:
            bad.append(f"{name!r}: a host-written name planted by the container")
        elif ext in MEDIA:
            bad.append(f"{name!r}: an image or video outside shots/")
        else:
            rewrite.append(name)
    shots = os.path.join(out, "shots")
    if os.path.isdir(shots) and not os.path.islink(shots):
        for name in sorted(os.listdir(shots)):
            st = os.lstat(os.path.join(shots, name))
            if stat.S_ISDIR(st.st_mode):
                bad.append(f"shots/{name!r}: a directory inside shots/")
            elif not stat.S_ISREG(st.st_mode):
                bad.append(f"shots/{name!r}: not a regular file")
            elif name != "report.json" and not name.endswith(".png"):
                bad.append(f"shots/{name!r}: shots/ holds only report.json and *.png")
        rp = os.path.join(shots, "report.json")
        if os.path.isfile(rp) and not os.path.islink(rp):
            try:
                text = safe_io.read_regular(shots, "report.json").decode("utf-8")
            except UnicodeDecodeError:
                bad.append("shots/report.json: not valid UTF-8")
            except safe_io.Refused as e:
                bad.append(f"shots/report.json: {e}")
            else:
                m = RAW_CTL.search(text)
                if m:
                    bad.append(f"shots/report.json: raw control character U+{ord(m.group()):04X} at offset {m.start()}")
    return bad, rewrite


def main(argv):
    sanitize.safe_streams()
    if len(argv) != 2 or argv[1].startswith("-") or not os.path.isdir(argv[1]):
        print("usage: publish_web.py OUT", file=sys.stderr)
        return 2
    out = argv[1]
    bad, rewrite = problems(out)
    if bad:
        for b in bad:
            print("publish_web: refused " + sanitize.escape_text(b), file=sys.stderr)
        return 1
    for name in rewrite:
        try:
            data = safe_io.read_regular(out, name)
            safe_io.put(out, name, sanitize.sanitize_bytes(data, PREFIX).encode("utf-8"))
        except safe_io.Refused as e:
            print("publish_web: refused " + sanitize.escape_text(e), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
