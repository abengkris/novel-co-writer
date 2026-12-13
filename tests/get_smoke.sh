#!/usr/bin/env bash
# get.sh must produce a working `novel` without touching the system Python.
set -euo pipefail

AKAR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

PREFIX="$TMP/prefix"

# 1. --help works and is not empty
"$AKAR/get.sh" --help >"$TMP/help.txt"
grep -q -- '--prefix' "$TMP/help.txt"

# 2. dry run changes nothing
"$AKAR/get.sh" --prefix "$PREFIX" --from "$AKAR" --dry-run >"$TMP/dry.txt"
test ! -e "$PREFIX/bin/novel"
grep -qi 'venv\|pipx' "$TMP/dry.txt"

# 3. real install from the local tree, pipx disabled so the venv path runs
PATH="$(dirname "$(command -v sh)"):/usr/bin:/bin" \
  "$AKAR/get.sh" --prefix "$PREFIX" --from "$AKAR" --no-pipx >"$TMP/out.txt"

test -x "$PREFIX/bin/novel"
VERSI="$("$PREFIX/bin/novel" --version)"
echo "$VERSI" | grep -q 'novel-co-writer'

# 4. the installed copy really runs a command in a fresh project
"$PREFIX/bin/novel" init "$TMP/buku" --title "Uji" --author "Nama" >/dev/null
cd "$TMP/buku"
"$PREFIX/bin/novel" tui --plain | grep -q "Uji"

echo "get smoke ok"