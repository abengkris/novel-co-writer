#!/usr/bin/env bash
set -euo pipefail

AKAR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"

# Mock memilih port bebas sendiri (bind port 0) lalu mencetaknya, supaya tes
# tidak bentrok dengan layanan lain yang sudah memakai port tetap.
python3 "$AKAR/tests/mock_pangram.py" > "$TMP/port.txt" 2> "$TMP/mock.log" &
PID=$!
trap 'kill $PID 2>/dev/null || true; rm -rf "$TMP"' EXIT

PORT=""
for _ in $(seq 100); do
  if [ -s "$TMP/port.txt" ]; then
    PORT="$(tr -dc '0-9' < "$TMP/port.txt")"
    [ -n "$PORT" ] && break
  fi
  sleep 0.1
done

if [ -z "$PORT" ]; then
  echo "GAGAL: mock Pangram tidak pernah melaporkan port." >&2
  sed -n '1,20p' "$TMP/mock.log" >&2 || true
  exit 1
fi

cp -r "$AKAR/examples/demo-novel" "$TMP/demo"
rm -rf "$TMP/demo/output"

export PANGRAM_BASE_URL="http://127.0.0.1:$PORT"
export PANGRAM_API_KEY=dummy

HASIL="$(python3 "$AKAR/novel.py" --dir "$TMP/demo" detect --chapter 1 --eksperimen)"
echo "$HASIL" | grep -q 'bab-01'
echo "$HASIL" | grep -q 'AI'

KEYFILE="$(mktemp)"
printf 'PANGRAM_API_KEY=dummy\n' > "$KEYFILE"
unset PANGRAM_API_KEY
HASIL2="$(python3 "$AKAR/novel.py" --dir "$TMP/demo" detect --chapter 1 --key-file "$KEYFILE" --eksperimen)"
echo "$HASIL2" | grep -q 'bab-01'
rm -f "$KEYFILE"

echo "detect smoke ok"
