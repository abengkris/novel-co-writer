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

python3 - <<'PYFILL'
from pathlib import Path

p = Path("scenes/bab-02.md")
t = p.read_text(encoding="utf-8")
blok = """- POV:
- Lokasi dan waktu:
- Pembuka (gambaran):
- Keinginan:
- Konflik:
- Hasil (ya, tapi / tidak, dan):
- Reaksi:
- Fungsi cerita (plot / karakter / tema / dunia):
- Hook ke adegan berikut:
- Tension 1-10:
- Target kata:"""
isi1 = """- POV: Sari
- Lokasi dan waktu: Laundry, malam
- Pembuka (gambaran): Hujan
- Keinginan: ingin menutup laundry
- Konflik: Rangga datang
- Hasil (ya, tapi / tidak, dan): ya, tapi hujan
- Reaksi: mengelap meja
- Fungsi cerita (plot / karakter / tema / dunia): karakter
- Hook ke adegan berikut: seragam basah.
- Tension 1-10: 4
- Target kata: 800"""
isi2 = """- POV: Rangga
- Lokasi dan waktu: Teras, pagi
- Pembuka (gambaran): Air tergenang
- Keinginan: pamit
- Konflik:
- Hasil (ya, tapi / tidak, dan): tidak, dan pergi
- Reaksi: memperbaiki engsel
- Fungsi cerita (plot / karakter / tema / dunia): plot
- Hook ke adegan berikut: tiket bus
- Tension 1-10: 8
- Target kata: 1.600"""
assert t.count(blok) == 2
p.write_text(t.replace(blok, isi1, 1).replace(blok, isi2, 1), encoding="utf-8")
PYFILL

python3 novel.py outline 2 >/dev/null
test -s output/outline/bab-02.md
grep -q '2 adegan | target 2.400 kata' output/outline/bab-02.md
grep -q 'tension 4 → 8' output/outline/bab-02.md
grep -q 'Adegan 2: konflik belum diisi' output/outline/bab-02.md
if grep -q '\.\.' output/outline/bab-02.md; then
  echo "outline menghasilkan titik ganda"
  exit 1
fi
grep -q 'Ingin menutup laundry' output/outline/bab-02.md
if grep -q 'Ingin ingin' output/outline/bab-02.md; then
  echo "outline menggandakan kata ingin"
  exit 1
fi

python3 novel.py outline --all >/dev/null
test -s output/outline/bab-02.md

python3 novel.py cards 3 --plan --adegan 1 --judul "Bab Tiga" >/dev/null
python3 - <<'PYTARGET'
from pathlib import Path
p = Path("scenes/bab-03.md")
t = p.read_text(encoding="utf-8")
t = t.replace("- Target kata:", "- Target kata: 1.000", 1)
p.write_text(t, encoding="utf-8")
PYTARGET

python3 novel.py outline --book >/dev/null
test -s output/outline/buku.md
grep -q '2 bab | 3 adegan | target 3.400 kata' output/outline/buku.md
grep -q 'Bab 3 — Bab Tiga' output/outline/buku.md
grep -q 'Bab 2 — Adegan 2: konflik belum diisi' output/outline/buku.md
if python3 novel.py outline --book --all >/dev/null 2>&1; then
  echo "--book --all seharusnya gagal"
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
