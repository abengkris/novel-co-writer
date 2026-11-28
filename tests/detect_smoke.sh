#!/usr/bin/env bash
set -euo pipefail

AKAR="$(cd "$(dirname "$0")/.." && pwd)"
python3 "$AKAR/tests/mock_pangram.py" >/dev/null 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null || true' EXIT
sleep 1

export PANGRAM_BASE_URL=http://127.0.0.1:8765
export PANGRAM_API_KEY=dummy

HASIL="$(python3 "$AKAR/novel.py" --dir "$AKAR/examples/demo-novel" detect --chapter 1)"
echo "$HASIL" | grep -q 'bab-01'
echo "$HASIL" | grep -q 'AI'

echo "detect smoke ok"
