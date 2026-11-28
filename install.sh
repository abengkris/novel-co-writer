#!/usr/bin/env bash
# Pasang Novel Co-Writer ke direktori skill.
# Pemakaian: ./install.sh [target]   (default: ~/.config/opencode/skills)
set -euo pipefail

AKAR="$(cd "$(dirname "$0")" && pwd)"
TARGET="${1:-$HOME/.config/opencode/skills}"
DEST="$TARGET/novel-co-writer"

mkdir -p "$DEST"
cp "$AKAR/novel.py" "$AKAR/publishing.py" "$AKAR/SKILL.md" "$AKAR/README.md" "$AKAR/LICENSE" "$DEST/"
cp -r "$AKAR/data" "$AKAR/templates" "$AKAR/references" "$DEST/"

echo "Terpasang di $DEST"
echo "Uji dengan: python3 $DEST/novel.py --help"
