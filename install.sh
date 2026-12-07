#!/usr/bin/env bash
# Pasang Novel Co-Writer ke direktori skill.
# Pemakaian: ./install.sh [target]   (default: ~/.config/opencode/skills)
set -euo pipefail

AKAR="$(cd "$(dirname "$0")" && pwd)"
TARGET="${1:-$HOME/.config/opencode/skills}"
DEST="$TARGET/novel-co-writer"

mkdir -p "$DEST"

cp "$AKAR"/{novel.py,project_paths.py,publishing.py,detect.py,writer.py,messages.py,SKILL.md,README.md,README.en.md,LICENSE,CHANGELOG.md,CONTRIBUTING.md,ATTRIBUTION.md,pyproject.toml,install.sh} "$DEST/"
cp -r "$AKAR"/{data,templates,references,docs,examples,tests} "$DEST/"

rm -rf "$DEST/examples/demo-novel/output" "$DEST/tests/__pycache__"

echo "Terpasang di $DEST"
echo "Uji dengan: python3 $DEST/novel.py --help"
