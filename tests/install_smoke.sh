#!/usr/bin/env bash
set -euo pipefail

AKAR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

"$AKAR/install.sh" "$TMP/skills" >/dev/null
DEST="$TMP/skills/novel-co-writer"

python3 "$DEST/novel.py" --help >/dev/null

python3 "$DEST/novel.py" init "$TMP/demo" --title "Installed" --author "Test" >/dev/null
cd "$TMP/demo"

test -f chapters/bab-01.md
test -f bible/index.md
test -f bible/canon-glossary.md

python3 novel.py doctor >/dev/null

python3 novel.py cards 1 >/dev/null
test -s output/scene-cards/bab-01.md

python3 novel.py pacing >/dev/null
test -s output/pacing.md

python3 novel.py cards 2 --plan --adegan 2 >/dev/null
test -s scenes/bab-02.md

python3 novel.py outline 2 >/dev/null
test -s output/outline/bab-02.md

python3 novel.py outline --book >/dev/null
test -s output/outline/buku.md

echo "install smoke ok"
