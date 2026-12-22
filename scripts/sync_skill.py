#!/usr/bin/env python3
"""Sinkronkan paket skill ke folder distribusi.

Dua folder dihasilkan dari sumber yang sama:
- skills/novel-co-writer/          (netral, untuk MCP Market dan agent lain)
- .claude/skills/novel-co-writer/  (jalur Claude Code)

Sumber utama tetap di akar repo.
"""

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

AKAR = Path(__file__).resolve().parents[1]
TUJUAN = [
    AKAR / "skills" / "novel-co-writer",
    AKAR / ".claude" / "skills" / "novel-co-writer",
]

BERKAS = [
    "SKILL.md",
    "README.md",
    "LICENSE",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "ATTRIBUTION.md",
    "pyproject.toml",
    "install.sh",
    "novel.py",
    "project_paths.py",
    "publishing.py",
    "detect.py",
    "writer.py",
    "messages.py",
    "tui.py",
    "onboarding.py",
    "story.py",
    "findings.py",
    "arc.py",
    "dialogue.py",
    "scene.py",
    "timeline.py",
    "voice.py",
    "emotion.py",
    "revision.py",
    "context.py",
    "tokens.py",
    "retry.py",
    "usage.py",
    "dashboard.py",
    "ai_eval.py",
]

FOLDER = [
    "data",
    "templates",
    "references",
    "docs",
    "examples",
    "tests",
]

ABAIKAN = {"__pycache__", ".DS_Store", "output", "revisions", "drafts", "rewrite"}
ABAIKAN_AKHIRAN = (".pyc", ".pyo")
# Hanya untuk app bundle: Web UI tidak ikut paket skill (keputusan K2 di
# docs/webui/roadmap.md) supaya bundel tetap ramping dan lolos guard.
LEWATI = {"tests/test_webui.py", "webui.py"}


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
            rel = x.relative_to(AKAR)
            if rel.as_posix() in LEWATI:
                continue
            if any(part in ABAIKAN for part in rel.parts):
                continue
            if x.name.endswith(ABAIKAN_AKHIRAN):
                continue
            hasil[rel.as_posix()] = x
    return hasil


def _tujuan(folder):
    hasil = {}
    if not folder.exists():
        return hasil
    for x in folder.rglob("*"):
        if x.is_dir():
            continue
        rel = x.relative_to(folder)
        if rel.as_posix() in LEWATI:
            continue
        if any(part in ABAIKAN for part in rel.parts):
            continue
        if x.name.endswith(ABAIKAN_AKHIRAN):
            continue
        hasil[rel.as_posix()] = x
    return hasil


def periksa():
    sumber = _sumber()
    masalah = []

    for folder in TUJUAN:
        tujuan = _tujuan(folder)
        for nama in sorted(set(sumber) - set(tujuan)):
            masalah.append(f"{folder.relative_to(AKAR)}: hilang: {nama}")
        for nama in sorted(set(tujuan) - set(sumber)):
            masalah.append(f"{folder.relative_to(AKAR)}: berlebih: {nama}")
        for nama in sorted(set(sumber) & set(tujuan)):
            if _hash(sumber[nama]) != _hash(tujuan[nama]):
                masalah.append(f"{folder.relative_to(AKAR)}: berbeda: {nama}")

    if masalah:
        print("Mirror skill tidak sinkron:")
        for x in masalah:
            print(f"  {x}")
        print("Jalankan: python3 scripts/sync_skill.py")
        return 1
    print(f"Mirror skill sinkron: {len(sumber)} berkas x {len(TUJUAN)} folder")
    return 0


def tulis():
    sumber = _sumber()
    for folder in TUJUAN:
        if folder.exists():
            shutil.rmtree(folder)
        for nama, asal in sorted(sumber.items()):
            target = folder / nama
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(asal, target)
        print(f"Mirror skill ditulis: {folder}")
    print(f"{len(sumber)} berkas x {len(TUJUAN)} folder")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Sinkronkan paket skill ke skills/ dan .claude/skills/")
    ap.add_argument("--check", action="store_true", help="periksa tanpa menulis")
    args = ap.parse_args()
    return periksa() if args.check else tulis()


if __name__ == "__main__":
    sys.exit(main())
