#!/usr/bin/env python3
"""Sinkronkan paket skill ke .claude/skills/novel-co-writer.

Folder itu adalah yang diimpor MCP Market dan agent lain yang mencari
SKILL.md di dalam subfolder repo. Sumber utama tetap di akar repo.
"""

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

AKAR = Path(__file__).resolve().parents[1]
TUJUAN = AKAR / ".claude" / "skills" / "novel-co-writer"

BERKAS = [
    "SKILL.md",
    "README.md",
    "README.en.md",
    "LICENSE",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "ATTRIBUTION.md",
    "pyproject.toml",
    "install.sh",
    "novel.py",
    "publishing.py",
    "detect.py",
]

FOLDER = [
    "data",
    "templates",
    "references",
    "docs",
    "examples",
    "tests",
]

ABAIKAN = {"__pycache__", ".DS_Store"}
ABAIKAN_AKHIRAN = (".pyc", ".pyo")


def _hash(path):
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _sumber():
    hasil = {}
    for nama in BERKAS:
        p = AKAR / nama
        if not p.exists():
            sys.exit(f"Berkas sumber tidak ditemukan: {p}")
        hasil[nama] = p
    for nama in FOLDER:
        p = AKAR / nama
        if not p.exists():
            sys.exit(f"Folder sumber tidak ditemukan: {p}")
        for x in p.rglob("*"):
            if x.is_dir():
                continue
            if x.name in ABAIKAN or x.name.endswith(ABAIKAN_AKHIRAN):
                continue
            hasil[x.relative_to(AKAR).as_posix()] = x
    return hasil


def _tujuan():
    hasil = {}
    if not TUJUAN.exists():
        return hasil
    for x in TUJUAN.rglob("*"):
        if x.is_dir():
            continue
        if x.name in ABAIKAN or x.name.endswith(ABAIKAN_AKHIRAN):
            continue
        hasil[x.relative_to(TUJUAN).as_posix()] = x
    return hasil


def periksa():
    sumber = _sumber()
    tujuan = _tujuan()
    masalah = []

    for nama in sorted(set(sumber) - set(tujuan)):
        masalah.append(f"hilang: {nama}")
    for nama in sorted(set(tujuan) - set(sumber)):
        masalah.append(f"berlebih: {nama}")
    for nama in sorted(set(sumber) & set(tujuan)):
        if _hash(sumber[nama]) != _hash(tujuan[nama]):
            masalah.append(f"berbeda: {nama}")

    if masalah:
        print(f"Mirror skill tidak sinkron: {TUJUAN}")
        for x in masalah:
            print(f"  {x}")
        print("Jalankan: python3 scripts/sync_skill.py")
        return 1
    print(f"Mirror skill sinkron: {len(sumber)} berkas")
    return 0


def tulis():
    sumber = _sumber()
    if TUJUAN.exists():
        shutil.rmtree(TUJUAN)
    for nama, asal in sorted(sumber.items()):
        target = TUJUAN / nama
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(asal, target)
    print(f"Mirror skill ditulis: {TUJUAN}")
    print(f"{len(sumber)} berkas")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Sinkronkan paket skill ke .claude/skills/novel-co-writer")
    ap.add_argument("--check", action="store_true", help="periksa tanpa menulis")
    args = ap.parse_args()
    return periksa() if args.check else tulis()


if __name__ == "__main__":
    sys.exit(main())
