#!/usr/bin/env bash
# Pasang Novel Co-Writer ke direktori skill.
# Pemakaian: ./install.sh [target]   (default: ~/.config/opencode/skills)
set -euo pipefail

AKAR="$(cd "$(dirname "$0")" && pwd)"
TARGET="${1:-$HOME/.config/opencode/skills}"
DEST="$TARGET/novel-co-writer"

mkdir -p "$DEST"

cp "$AKAR"/{novel.py,project_paths.py,publishing.py,detect.py,writer.py,messages.py,tui.py,onboarding.py,story.py,findings.py,arc.py,dialogue.py,scene.py,timeline.py,voice.py,emotion.py,revision.py,context.py,tokens.py,retry.py,usage.py,dashboard.py,ai_eval.py,SKILL.md,README.md,LICENSE,CHANGELOG.md,CONTRIBUTING.md,ATTRIBUTION.md,pyproject.toml,install.sh} "$DEST/"
cp -r "$AKAR"/{data,templates,references,docs,examples,tests} "$DEST/"

rm -rf "$DEST/examples/demo-novel/output" "$DEST/tests/__pycache__"

echo "Terpasang di $DEST"
echo "Uji dengan: python3 $DEST/novel.py --help"
