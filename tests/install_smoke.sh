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

echo "install smoke ok"
