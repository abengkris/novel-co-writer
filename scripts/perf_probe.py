#!/usr/bin/env python3
"""U-004: a small, repeatable performance probe.

Builds a synthetic 60-chapter novel in a temp folder and measures the three
numbers U-004 talks about: the /api/check latency, the /api/bootstrap payload,
and the build time when pandoc is installed.

    python3 scripts/perf_probe.py [--json] [--chapters 60] [--write-baseline FILE]

The output is JSON so a baseline file can be diffed. Nothing here is a hard
gate: the numbers vary with the machine, so the test only checks the shape.
"""

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))

import novel  # noqa: E402
import webui  # noqa: E402

SENTENCE = "Kalimat uji tentang hujan dan pasar. "


def buat_proyek(chapters, folder):
    """A synthetic novel with `chapters` chapters of 200 sentences each."""
    assert novel.run(["init", str(folder), "--title", "Perf", "--author", "Uji"])[0] == 0
    for i in range(1, chapters + 1):
        (folder / "chapters" / f"bab-{i:02d}.md").write_text(
            f"# Bab {i} — Judul {i}\n\n" + SENTENCE * 200 + "\n", encoding="utf-8")
    return folder


def ukur(chapters=60):
    tmp = Path(tempfile.mkdtemp(prefix="ncw-perf-"))
    try:
        proyek = buat_proyek(chapters, tmp / "buku")
        t0 = time.perf_counter()
        keluar = webui._jalankan(proyek, ["check"])
        check_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        boot = webui._bootstrap(proyek)
        boot_s = time.perf_counter() - t0
        hasil = {
            "chapters": chapters,
            "check_seconds": round(check_s, 2),
            "check_output_chars": len(keluar["keluaran"]),
            "bootstrap_seconds": round(boot_s, 2),
            "bootstrap_bytes": len(json.dumps(boot)),
            "translations_bytes": len(json.dumps(boot.get("translations", {}))),
        }
        if shutil.which("pandoc"):
            t0 = time.perf_counter()
            novel.run(["--dir", str(proyek), "build"])
            hasil["build_seconds"] = round(time.perf_counter() - t0, 2)
        return hasil
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chapters", type=int, default=60)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write-baseline", default="")
    args = ap.parse_args(argv)
    hasil = ukur(args.chapters)
    if args.write_baseline:
        Path(args.write_baseline).write_text(
            json.dumps(hasil, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(hasil, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
