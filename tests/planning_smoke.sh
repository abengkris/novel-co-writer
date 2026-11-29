#!/usr/bin/env bash
set -euo pipefail

AKAR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

python3 "$AKAR/novel.py" init "$TMP/demo" --title "Planning Smoke" --author "Test" >/dev/null
cd "$TMP/demo"

cat > chapters/bab-01.md <<'EOF'
# Bab 1 — Uji Adegan

Sari membuka pintu. Hujan turun. "Masih buka?" tanya Rangga.

***

Rangga datang dengan seragam biru. Ia memperbaiki kipas. Sari menyimpan nota.

***

Sari menutup pintu. Ia menghitung uang di botol kecap.
EOF

cat > bible/characters/sari.md <<'EOF'
# Sari Puspita — Protagonis

- Pekerjaan: penjaga laundry.
EOF

cat > bible/characters/rangga.md <<'EOF'
# Rangga Bayu Saputra — Minat Cinta

- Pekerjaan: teknisi AC.
EOF

printf 'bab-01: 5\n' > bible/tension.md

python3 novel.py cards 1 >/dev/null
test -s output/scene-cards/bab-01.md
grep -q '3 adegan' output/scene-cards/bab-01.md
grep -q 'Sari Puspita' output/scene-cards/bab-01.md
grep -q 'Rangga Bayu Saputra' output/scene-cards/bab-01.md

python3 novel.py cards 1 | grep -q 'Sudah ada'
python3 novel.py cards 1 --force >/dev/null

python3 novel.py cards --all --force >/dev/null
test -s output/scene-cards/bab-01.md

rm -f chapters/bab-02.md
python3 novel.py cards 2 --plan --adegan 4 --judul "Rencana Dua" >/dev/null
test -s scenes/bab-02.md
test "$(grep -c '^## Adegan' scenes/bab-02.md)" -eq 4
grep -q 'Rencana Dua' scenes/bab-02.md

python3 novel.py cards 2 --plan --adegan 4 | grep -q 'Sudah ada'
python3 novel.py cards 2 --plan --adegan 2 --force >/dev/null
test "$(grep -c '^## Adegan' scenes/bab-02.md)" -eq 2
if python3 novel.py cards --all --plan >/dev/null 2>&1; then
  echo "--all --plan seharusnya gagal"
  exit 1
fi

python3 novel.py snapshot --label rencana >/dev/null
find revisions -path '*/scenes/bab-02.md' | grep -q .

python3 novel.py pacing >/dev/null
test -s output/pacing.md
grep -q '| 1 |' output/pacing.md
grep -q '| 5 |' output/pacing.md

printf 'bab-01: 8\n' > bible/skor-lain.md
python3 novel.py pacing --tension bible/skor-lain.md >/dev/null
grep -q '| 8 |' output/pacing.md

echo "planning smoke ok"
