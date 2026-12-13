---
name: novel-co-writer
description: "Novel co-writer toolkit: split story bible, chapter drafting, voice and fact checks, rewrite kits, and one-command export to Markdown, DOCX, and EPUB. Use when starting, continuing, revising, or packaging a novel."
compatibility: "Any agent with file access and shell. Requires Python 3.9+ and pandoc for export."
metadata:
  author: Abengisme
  version: 2.38.0
  category: writing
  tags: [novel, fiction, story-bible, continuity, epub, docx, indonesian]
---

# Novel Co-Writer

Satu paket untuk menulis novel secara konsisten: bible terpisah, pemeriksa suara dan fakta, kit menulis ulang, dan ekspor ke Markdown, DOCX, EPUB.

Agent adalah rekan penulis. Penulis adalah pemutus akhir. Jangan mengubah canon tanpa izin.

## Kapan dipakai

- Memulai novel baru: premis, outline, bible, bab pertama.
- Melanjutkan novel: menulis bab, menjaga kontinuitas.
- Merevisi: memeriksa suara, fakta, dialog, dan panjang.
- Mengemas: menghasilkan md, docx, epub dengan metadata benar.
- Menyiapkan kit agar penulis menulis ulang dengan tangannya sendiri.

## Prasyarat

- Python 3.9 atau lebih baru.
- `pandoc` untuk build. Cek dengan `python3 novel.py doctor`.
- Tidak ada dependensi Python eksternal.

## Mulai cepat

```bash
novel init ./novel-baru --title "Judul" --author "Nama" --lang id
cd novel-baru
novel doctor
novel check
novel build
```

`init` membuat struktur proyek, `.ncw/project.json` (+ `.ncw/publishing.json`), template bible, dan `assets/epub.css`.
Kode program tidak lagi disalin ke proyek: pakai perintah `novel` dari pemasangan
(atau `python3 /path/ke/novel.py --dir .`). `init --vendored` menyalin kode dan
`data/` untuk proyek yang harus mandiri.

Bahasa pesan mengikuti `--lang` sebelum perintah, lalu `NOVEL_LANG`, lalu
`language` di `.ncw/project.json` (proyek lama: `novel.json`), lalu `id`. `--lang` pada `init` mengatur bahasa buku.

## Perintah

| Perintah | Fungsi |
|---|---|
| `init <folder> --title --author [--lang] [--date]` | Buat proyek baru |
| `doctor` | Cek pandoc, config, dan berkas wajib |
| `check [--ringkas]` | Jalankan pemeriksa suara dan fakta untuk semua bab |
| `build` | Hasilkan `output/buku.md`, `.docx`, `.epub` |
| `compare lama.md baru.md [--ketat]` | Bandingkan dua versi |
| `kit <N>` | Buat kerangka kit untuk bab N |
| `riset [N]` | Ringkasan ledger riset atau brief untuk bab N |
| `snapshot` | Snapshot dan restore chapters, bible, scenes |
| `cold-read <N>` | Berkas bacaan untuk pembaca baru |
| `review <N>` | Checklist dan metrik review bab |
| `cards [N] [--plan]` | Kartu adegan dan rencana |
| `outline [N] [--all] [--book]` | Outline bab dan seluruh buku |
| `pacing` | Pacing blueprint seluruh buku |
| `context <N> [--maks-kata] [--cetak]` | Paket konteks untuk menulis bab N |
| `pitch` | Logline, blurb, sinopsis, query |
| `detect` | Deteksi AI lewat Pangram (**eksperimen**, bahasa Indonesia tidak didukung) |
| `package [--force]` | Buat materi depan dan belakang |
| `report` | Laporan naskah dan benang terbuka |
| `validate` | Validasi EPUB dengan epubcheck |
| `pdf` | PDF cetak dengan trim dan margin |
| `serial <N> [--format html\|pdf] [--profil wattpad\|karyakarsa\|webnovel\|royalroad] [--force]` | Paket tempel per platform di `output/serial/<profil>/`, plus saran gratis atau berbayar |
| `sinopsis [--profil] [--force]` | Blurb publik per platform dan pancingan per bab |
| `write <N> [--target] [--maks-token] [--model]` | Draf bab lewat LLM ke `drafts/` (opsional); konteks memuat profil Codex yang muncul di judul, sinopsis, kartu adegan, dan bab sebelumnya |

Semua perintah dijalankan dari akar proyek (folder berisi `.ncw/project.json`, atau `novel.json` pada proyek lama). Gunakan `--dir` untuk menunjuk proyek lain.

## Struktur proyek

```
.ncw/
  project.json     # metadata proyek (judul, penulis, bahasa, voice)
  codex.json       # entri Codex
  publishing.json  # setelan ekspor dan cetak
  workspace.json   # state UI (tidak ikut Git)
  history/         # snapshot UI dan cadangan (tidak ikut Git)
chapters/bab-01.md ...
scenes/bab-01.md ...
bible/
  index.md
  timeline.md
  canon-glossary.md
  plot-threads.md
  voice.md
  voice-penulis.md
  blurb.md
  characters/
  world/
assets/epub.css
assets/cover.jpg
allowlist.txt
rewrite-kit/
serial/          # profil platform untuk `serial`
output/
```

## `.ncw/project.json`

```json
{
  "title": "Judul",
  "author": "Nama",
  "language": "id",
  "date": "2026-01-01",
  "uuid": "urn:uuid:...",
  "blurb": "bible/blurb.md",
  "voice_card": "bible/voice-penulis.md",
  "glossary": "bible/canon-glossary.md",
  "timeline": "bible/timeline.md",
  "chapters": "chapters",
  "output": "output",
  "css": "assets/epub.css",
  "toc_depth": 1,
  "voice": {
    "rata_min": 8.5,
    "rata_maks": 13.5,
    "sd_min": 5.0,
    "p30_min": 0.5,
    "p30_maks": 8.0,
    "pembuka_min": 35.0,
    "kata_batas": 1.0
  }
}
```

`uuid` dibuat sekali saat `init` supaya build ulang tidak dianggap buku baru.

## Alur kerja

### 1. Kunci bahasa dan POV

Tanya penulis: bahasa apa, orang pertama atau ketiga, tense apa. Simpan di `bible/index.md` dan `bible/voice.md`. Jangan mencampur bahasa.

### 2. Isi bible sebelum menulis

- `timeline.md`: satu-satunya sumber tanggal dan urutan.
- `canon-glossary.md`: ejaan nama, istilah, harga. Tulis varian terlarang dengan pola `"baku" (bukan "varian")` agar `check` bisa menangkapnya.
- `plot-threads.md`: benang yang harus ditutup.
- `voice.md`: aturan narator.
- `voice-penulis.md`: Voice Card dari sampel tulisan asli penulis.

Satu fakta, satu tempat. Jangan menduplikasi angka di dua berkas.

### 2b. Riset (opsional)

Untuk fiksi sejarah, prosedural, atau latar asing, isi `bible/riset/`. Satu berkas per topik dengan pertanyaan, jawaban, sumber, tanggal akses, keyakinan, dan status.

```bash
python3 novel.py riset 13
```

Perintah itu membuat brief pertanyaan untuk bab 13. Entri berstatus `perlu cek` akan muncul sebagai catatan di `check` dan di `report`.

### 3. Tulis bab

Sebelum menulis, susun paket konteks untuk bab itu:

```bash
python3 novel.py context 13
```

Berkas `output/konteks/bab-13.md` berisi kanon, timeline sampai bab 13, larangan voice, benang plot yang masih terbuka, rencana bab, dan jejak bab sebelumnya. Baca berkas itu (atau berikan ke agent penulis) sebagai satu-satunya sumber fakta. Ini pengganti RAG: konteks dipilih deterministik dari bible, bukan dari ingatan model.

Satu berkas per bab: `chapters/bab-01.md`, `bab-02.md`, dan seterusnya. Judul wajib `# Bab N — Judul`.

Jangan menulis bab baru sebelum `check` pada bab sebelumnya bersih.

### 4. Periksa

```bash
python3 novel.py check
```

Yang menggagalkan:

- Kata dari daftar KBBI di narasi (di dialog hanya catatan).
- Varian terlarang dari glosarium, hanya di narasi.
- Format judul dan nomor bab.

Yang hanya saran (`tinjau:`):

- Kata dari `### Dilarang` dan `### Dibatasi` di Voice Card.
- "Saya" di narasi, em dash, tanda kurung, tag dialog kapital setelah koma.
  Kapital setelah `?`, `!`, `.`, atau `…` adalah benar.
- Ejaan "di" ditempel dan daftar salah ketik umum.
- Rata-rata kalimat, stdev, kalimat 30+ kata, pembuka unik.
- Angka ribuan yang tidak ada di glosarium atau timeline, lengkap dengan baris
  dan kutipannya.
- Nomor bab yang dipakai dua berkas. Ini menggagalkan `check`, karena keduanya
  akan tampil sebagai dua bab.

Gaya adalah pilihan penulis, jadi tidak menolak draf. `promote` hanya menolak
galat fakta dan KBBI; `promote --strict-voice` mengembalikan perilaku lama yang
menjadikan saran gaya sebagai gerbang.

`--ringkas` hanya menampilkan bab yang bermasalah. Kode keluar 1 bila ada kegagalan.

### 4b. Review dan snapshot

Sebelum merevisi bab, buat snapshot:

```bash
python3 novel.py snapshot --label sebelum-revisi
```

Buat checklist review:

```bash
python3 novel.py review 13
```

Siapkan cold read untuk pembaca baru:

```bash
python3 novel.py cold-read 13
```

Beri `output/cold-reads/bab-13.md` ke agent atau pembaca baru tanpa outline dan bible. Jangan beri konteks lain.

### 4c. Kartu adegan dan pacing

Pecah bab menjadi kartu adegan:

```bash
python3 novel.py cards 13
python3 novel.py cards --all
python3 novel.py cards 13 --plan --adegan 4 --judul "Hujan"
```

Tanpa `--plan`, isi `output/scene-cards/bab-13.md`: POV, lokasi, tujuan, konflik, hasil, reaksi, fungsi, hook, dan tension. Kartu yang sudah ada tidak ditimpa tanpa `--force`.

Lihat pacing seluruh buku:

```bash
python3 novel.py pacing
```

Isi `bible/tension.md` dengan skor 1-10 per bab agar kurva tension muncul:

```text
bab-01: 3
bab-02: 5
```

Dengan `--plan`, alat membuat `scenes/bab-13.md` berisi kartu rencana kosong tanpa membutuhkan naskah. `--adegan` mengatur jumlah kartu, `--judul` mengisi judul. Berkas ini sumber perencanaan dan ikut `snapshot`.

Setelah kartu diisi, ringkas menjadi satu halaman:

```bash
python3 novel.py outline 13
```

Hasil di `output/outline/bab-13.md`: tabel adegan, beat berurutan, catatan, dan peringatan kolom kosong. `--all` memproses semua kartu rencana.

Untuk peta seluruh buku:

```bash
python3 novel.py outline --book
```

Hasil di `output/outline/buku.md`: ringkasan total, peta bab, beat per bab, dan peringatan.

Hasil `pacing` di `output/pacing.md`: panjang bab, adegan, dialog, kurva tension, grid struktur, dan catatan anomali.

### 5. Paket penerbitan

Isi `publishing.json`: ISBN, penerbit, imprint, tahun hak cipta, kategori BISAC, kata kunci, trim, bleed, sampul, persembahan, ucapan terima kasih, dan bio penulis.

```bash
python3 novel.py package
```

Materi depan (hak cipta, persembahan) dan belakang (ucapan terima kasih, tentang penulis) otomatis masuk saat `build`.

Sampul: taruh di `assets/cover.jpg` atau `.png`, minimal 1200x1800 px, ideal 1600x2560 px.

### 6. Bangun

```bash
python3 novel.py build
```

Menghasilkan:

- `output/buku.md`: judul, blurb sebagai halaman Sinopsis, lalu semua bab.
- `output/buku.docx`: metadata, halaman judul, page break sebelum setiap Heading 1.
- `output/buku.epub`: EPUB 3, metadata, `dc:description`, ISBN, penerbit, subjek BISAC, sampul, TOC, CSS.

### 7. Validasi dan cetak

```bash
python3 novel.py validate
python3 novel.py pdf
```

`validate` membutuhkan `epubcheck`. `pdf` membutuhkan xelatex, lualatex, atau tectonic. Bila belum terpasang, perintah memberi instruksi, bukan gagal diam-diam.

### 8. Bandingkan versi

```bash
python3 novel.py compare chapters/bab-06.md drafts/bab-06-baru.md --ketat
```

Menampilkan perubahan jumlah kata, metrik, dialog yang hilang/bertambah/berubah. `--ketat` gagal bila dialog berubah atau panjang bergeser lebih dari 10%.

### 9. Deteksi AI (eksperimen)

```bash
export PANGRAM_API_KEY=...
python3 novel.py detect --chapter 1 --estimate
python3 novel.py detect --chapter 1 --eksperimen
```

Memakai kredit Pangram. Tidak ada tier API gratis; minimum $5. Trial Individual
tidak termasuk kredit API. Riset akademik bisa mengajukan kredit gratis. Hasil
adalah sinyal editorial, bukan putusan. Jangan memakai hasil untuk mengecoh
detektor. Bahasa Indonesia tidak ada dalam daftar bahasa yang didukung Pangram,
jadi skornya tidak bermakna untuk prosa Indonesia. Perintah ini sengaja tidak
dijadikan fitur utama; tanyakan penulis sebelum dipakai.

MCP resmi tersedia di `https://www.pangram.com/mcp` lewat OAuth, dengan alat `check_for_ai`, `check_for_similarity`, dan `list_models`.

### 10. Kit menulis ulang

```bash
python3 novel.py kit 6
```

Membuat `rewrite-kit/bab-06.md` berisi kerangka: tabel beat kosong, kutipan dialog, angka, nama, dan instruksi. Agent melengkapi beat dan larangan; penulis menulis ulang dengan tangannya sendiri.

## Aturan untuk agent

- Jangan mengubah alur, tokoh, atau canon tanpa izin penulis.
- Jangan menambah nama, angka, atau peristiwa yang tidak ada di bible.
- Dialog yang sudah ada dipertahankan kata per kata saat merevisi gaya.
- Jangan mengejar skor detektor AI. Jangan menyisipkan karakter tak terlihat, typo, atau parafrase untuk mengecoh detektor.
- Tunjukkan perubahan dan minta persetujuan sebelum menimpa naskah utama.
- Kalau penulis memakai jalur tulisan tangan, agent menyiapkan kit dan memeriksa, bukan menulis prosa akhir.

## Bahasa

- `id`: `check` sudah menjalankan EYD dasar dan daftar KBBI dari `data/kbbi-wordlist.json`. Panduan lengkap ada di `references/kbbi-eyd/eyd-guide.md`. Skill `kbbi-eyd-editor` tetap opsional untuk proofreading mendalam.
- `en`: ikuti gaya fiksi Inggris standar.
- Jangan mencampur bahasa dalam satu novel.

## Dokumentasi

- `docs/install.md`: pemasangan per agent.
- `docs/commands.md`: semua perintah, opsi, kode keluar.
- `docs/cold-read.md`: cold read untuk pembaca baru.
- `docs/revision.md`: checklist review, tension map, dan snapshot.
- `docs/pitch.md`: logline, sinopsis, dan query letter.
- `docs/planning.md`: kartu adegan, kurva tension, dan pacing blueprint.
- `docs/publishing.md`: `publishing.json`, sampul, ISBN, BISAC, cetak.
- `docs/troubleshooting.md`: pandoc, epubcheck, LaTeX, pip.
- `docs/architecture.md`: peta berkas, alur, cara menambah pemeriksaan.
- `docs/riset.md`: ledger riset dan aturan sumber.
- `docs/detect.md`: deteksi AI Pangram (eksperimen), biaya, API, dan MCP.
- `CONTRIBUTING.md` dan `ATTRIBUTION.md`.

## Portabilitas

Folder ini mandiri. Salin ke direktori skill agent apa pun, atau jalankan `python3 novel.py` langsung tanpa agent. Tidak ada path absolut selain yang diberikan pengguna.

## Lisensi

MIT.
