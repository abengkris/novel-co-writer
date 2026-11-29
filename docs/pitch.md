# Paket Pitching

Untuk novel yang akan dikirim ke agen atau penerbit tradisional. Bukan untuk penerbitan mandiri.

```bash
novel pitch
```

Menghasilkan `output/pitch.md` berisi:

1. Logline.
2. Blurb.
3. Sinopsis satu halaman.
4. Kerangka query letter.
5. Data buku: BISAC, kata kunci, jumlah kata, bio.
6. Checklist sebelum kirim.

## Sumber isi

Alat membaca berkas proyek kalau ada. Kalau tidak ada, bagian itu diisi placeholder.

| Bagian | Berkas | Kunci `novel.json` |
|---|---|---|
| Logline | `bible/logline.md` | `logline` |
| Blurb | `bible/blurb.md` | `blurb` |
| Sinopsis | `bible/synopsis.md` | `synopsis` |

Kunci di `novel.json` opsional. Isi berkas tanpa judul H1; cukup paragrafnya. Alat tidak mengarang nama agen, comp titles, atau mengisi sinopsis sendiri.

## Logline

25–30 kata. Satu kalimat yang memuat:

- Tokoh utama.
- Keinginan.
- Hambatan.
- Taruhan.

Hindari nama diri kalau tidak perlu. Tulis seperti rekomendasi lisan, bukan sinopsis.

## Blurb

150–200 kata. Ambil dari `bible/blurb.md` atau berkas yang ditunjuk kunci `blurb`. Jangan bocorkan ending. Akhiri dengan pertanyaan atau pilihan yang membuat pembaca ingin tahu.

## Sinopsis

500–700 kata. Sebut ending. Sinopsis untuk agen berbeda dari blurb: agen ingin tahu seluruh busur, termasuk bagaimana konflik selesai.

Urutan yang aman:

1. Tokoh dan kondisi awal.
2. Pemicu.
3. Titik balik.
4. Krisis.
5. Pilihan.
6. Akhir.

## Query Letter

250–350 kata. Struktur:

1. **Sapaan personal.** Nama agen dan alasan memilihnya. Satu kalimat spesifik.
2. **Hook.** Judul, genre, jumlah kata, dan premis dalam dua sampai tiga kalimat.
3. **Tokoh dan konflik.** Apa yang diinginkan, apa yang menghalangi, apa taruhannya.
4. **Bio.** Relevan dengan buku. Bukan riwayat hidup.
5. **Penutup.** Ucapan terima kasih dan informasi kontak.

Jangan mengirim query yang sama tanpa personalisasi. Jangan menyebut comp titles yang tidak kamu baca.

## AI Disclosure

Banyak agen dan penerbit punya kebijakan sendiri soal bantuan AI. Isi bagian `AI disclosure` sesuai kebijakan mereka. Jangan mengklaim naskah sepenuhnya ditulis manusia kalau ada bantuan AI.

## Comp Titles

Sebut dua atau tiga buku yang terbit 3–5 tahun terakhir, di kategori yang sama, dan jelaskan satu kalimat kenapa relevan. Jangan memakai buku yang terlalu besar atau terlalu mirip.

## Sebelum kirim

- [ ] Nama agen dan alasan memilihnya sudah spesifik.
- [ ] Logline 25–30 kata.
- [ ] Blurb tidak membocorkan ending.
- [ ] Sinopsis 500–700 kata dan menyebut ending.
- [ ] Query letter di bawah 350 kata.
- [ ] Comp titles relevan dan terbit 3–5 tahun terakhir.
- [ ] Bio singkat.
- [ ] AI disclosure sesuai kebijakan.

## Atribusi

Struktur query letter dan sinopsis terinspirasi dari `book-writer-skill` (MIT), dengan penyesuaian untuk proyek ini.
