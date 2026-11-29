#!/usr/bin/env bash
set -euo pipefail

AKAR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
python3 "$AKAR/tests/mock_pangram.py" >/dev/null 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null || true; rm -rf "$TMP"' EXIT
sleep 1

cp -r "$AKAR/examples/demo-novel" "$TMP/demo"
rm -rf "$TMP/demo/output"

export PANGRAM_BASE_URL=http://127.0.0.1:8765
export PANGRAM_API_KEY=dummy

HASIL="$(python3 "$AKAR/novel.py" --dir "$TMP/demo" detect --chapter 1)"
echo "$HASIL" | grep -q 'bab-01'
echo "$HASIL" | grep -q 'AI'

KEYFILE="$(mktemp)"
printf 'PANGRAM_API_KEY=dummy\n' > "$KEYFILE"
HASIL2="$(env -u PANGRAM_API_KEY python3 "$AKAR/novel.py" --dir "$TMP/demo" detect --chapter 1 --key-file "$KEYFILE")"
echo "$HASIL2" | grep -q 'bab-01'
rm -f "$KEYFILE"

echo "detect smoke ok"
