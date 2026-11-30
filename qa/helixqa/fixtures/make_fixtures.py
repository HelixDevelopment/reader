#!/usr/bin/env python3
"""Deterministic Helix HelixQA fixture library.

Every byte is fixed (zip members carry a constant timestamp, no compression
variance) so the catalog identifiers the server derives from the content are
identical on every run; the banks hard-code them as oracles.
Usage: make_fixtures.py <output-dir>
"""
import sys, zipfile
from pathlib import Path

PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8\xff"
STAMP = (2020, 1, 1, 0, 0, 0)


def archive(path, members):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        for name, payload in members:
            info = zipfile.ZipInfo(name, STAMP)
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o644 << 16
            z.writestr(info, payload)


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    archive(out / "hq-comic.cbz", [("p01.png", PNG + b"page-one"), ("p02.png", PNG + b"page-two"), ("p03.png", PNG + b"page-three")])
    archive(out / "hq-mixed.cbz", [("p01.png", PNG + b"a"), ("p02.jpg", JPEG + b"b")])
    (out / "hq-novel.epub").write_bytes(b"PK-helixqa-fixture-epub-bytes-0123456789")
    (out / "hq-notes.txt").write_text("helixqa plain fixture\n")


if __name__ == "__main__":
    main(sys.argv[1])
