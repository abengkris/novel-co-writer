#!/usr/bin/env bash
set -euo pipefail

AKAR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

"$AKAR/install.sh" "$TMP/skills" >/dev/null
DEST="$TMP/skills/novel-co-writer"

python3 "$DEST/novel.py" --help >/dev/null

python3 "$DEST/novel.py" init "$TMP/demo" --title "Installed" --author "Test" >/dev/null
novel() { python3 "$DEST/novel.py" --dir "$TMP/demo" "$@"; }
cd "$TMP/demo"

test -f chapters/bab-01.md
test -f bible/index.md
test -f bible/canon-glossary.md

novel doctor >/dev/null

novel cards 1 >/dev/null
test -s output/scene-cards/bab-01.md

novel pacing >/dev/null
test -s output/pacing.md

novel cards 2 --plan --adegan 2 >/dev/null
test -s scenes/bab-02.md

novel outline 2 >/dev/null
test -s output/outline/bab-02.md

novel outline --book >/dev/null
test -s output/outline/buku.md

echo "install smoke ok"
