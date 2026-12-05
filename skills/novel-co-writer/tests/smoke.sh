#!/usr/bin/env bash
set -euo pipefail

AKAR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'mv "$TMP/kbbi.bak" "$AKAR/data/kbbi-wordlist.json" 2>/dev/null || true; rm -rf "$TMP"' EXIT

novel() { python3 "$AKAR/novel.py" --dir "$TMP/demo" "$@"; }

python3 "$AKAR/novel.py" init "$TMP/demo" --title "Smoke" --author "Test" >/dev/null
cd "$TMP/demo"

# Default init no longer vendors the code (F1.3); the project runs from the package.
test ! -e novel.py

novel doctor >/dev/null

# Simulate a machine without the KBBI wordlist; move only that file aside.
mv "$AKAR/data/kbbi-wordlist.json" "$TMP/kbbi.bak"
novel check --ringkas > "$TMP/check-no-kbbi.txt" 2>&1 || true
grep -q 'kbbi-wordlist.json tidak ditemukan' "$TMP/check-no-kbbi.txt"
novel doctor > "$TMP/doctor-no-kbbi.txt" 2>&1 || true
grep -q 'WARN kbbi' "$TMP/doctor-no-kbbi.txt"
mv "$TMP/kbbi.bak" "$AKAR/data/kbbi-wordlist.json"

novel build >/dev/null
test -s output/buku.md
test -s output/buku.docx
test -s output/buku.epub

novel package >/dev/null
test -s output/materi-depan.md

novel pitch >/dev/null
test -s output/pitch.md

novel report >/dev/null
test -s output/laporan.md

novel snapshot >/dev/null
test -d revisions

novel cold-read 1 >/dev/null
test -s output/cold-reads/bab-01.md

novel review 1 >/dev/null
test -s output/review/bab-01.md

if command -v epubcheck >/dev/null 2>&1 || [ -f /usr/share/java/epubcheck.jar ]; then
  novel validate >/dev/null
fi

echo "smoke ok"
