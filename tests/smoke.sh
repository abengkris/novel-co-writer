#!/usr/bin/env bash
set -euo pipefail

AKAR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

python3 "$AKAR/novel.py" init "$TMP/demo" --title "Smoke" --author "Test" >/dev/null
cd "$TMP/demo"

python3 novel.py doctor >/dev/null

mv data data.bak
python3 novel.py check --ringkas > "$TMP/check-no-kbbi.txt" 2>&1 || true
grep -q 'kbbi-wordlist.json tidak ditemukan' "$TMP/check-no-kbbi.txt"
python3 novel.py doctor > "$TMP/doctor-no-kbbi.txt" 2>&1 || true
grep -q 'WARN kbbi' "$TMP/doctor-no-kbbi.txt"
mv data.bak data

python3 novel.py build >/dev/null
test -s output/buku.md
test -s output/buku.docx
test -s output/buku.epub

python3 novel.py package >/dev/null
test -s output/materi-depan.md

python3 novel.py pitch >/dev/null
test -s output/pitch.md

python3 novel.py report >/dev/null
test -s output/laporan.md

python3 novel.py snapshot >/dev/null
test -d revisions

python3 novel.py cold-read 1 >/dev/null
test -s output/cold-reads/bab-01.md

python3 novel.py review 1 >/dev/null
test -s output/review/bab-01.md

if command -v epubcheck >/dev/null 2>&1 || [ -f /usr/share/java/epubcheck.jar ]; then
  python3 novel.py validate >/dev/null
fi

echo "smoke ok"
