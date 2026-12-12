# Referensi Perintah

Semua perintah dijalankan dari akar proyek novel, kecuali memakai `--dir`.

```bash
python3 novel.py --dir /path/ke/novel <perintah>
novel --version          # setelah pip install
```

## Bahasa pesan

Pesan terminal mengikuti bahasa penulis. Urutan pemilihan: flag `--lang` sebelum
perintah, lalu variabel lingkungan `NOVEL_LANG`, lalu `language` di berkas proyek
(`.ncw/project.json`, atau `novel.json` pada proyek lama), lalu `id`.

```bash
novel --lang en check
NOVEL_LANG=en novel check
```

`--lang` pada `init` dan `adopsi` mengatur bahasa **buku**, bukan bahasa pesan.
Dukungan kamus saat ini mencakup `init`, `adopsi`, `check`, `promote`, `package`,
dan `serial`; perintah lain masih berbahasa Indonesia sampai F7.

## Kode keluar

| Kode | Arti |
|---|---|
| 0 | Berhasil |
| 1 | Ada masalah yang perlu diperbaiki, atau pemeriksaan gagal |
| 2 | Alat pendukung tidak ditemukan, atau argumen salah |

## `init`

Membuat proyek baru dari template.

```bash
python3 novel.py init ./novel-baru --title "Judul" --author "Nama" --lang id --date 2026-01-01
```

| Opsi | Wajib | Default |
|---|---|---|
| `folder` | ya | |
| `--title` | ya | |
| `--author` | ya | |
| `--lang` | tidak | `id` |
| `--date` | tidak | `2026-01-01` |
| `--vendored` | tidak | mati |

Folder harus kosong atau belum ada. Perintah ini membuat `.ncw/project.json`
dengan UUID baru, lalu menyalin template bible, `publishing.json`, dan
`assets/epub.css`.
Kode program **tidak** disalin: proyek memakai `novel` dari pemasangan, jadi ada
satu salinan kode dan satu jalur pembaruan. Pakai `--vendored` bila proyek harus
mandiri tanpa pemasangan; opsi itu menyalin `novel.py`, `publishing.py`,
`detect.py`, `writer.py`, `messages.py`, dan `data/`.

## `doctor`

Memeriksa prasyarat dan berkas wajib.

```bash
python3 novel.py doctor
```

Yang diperiksa:

- `pandoc` tersedia.
- Berkas proyek (`novel.json` atau `.ncw/project.json`) bisa dibaca.
- Glosarium, timeline, dan Voice Card ada.
- Jumlah bab.
- `publishing.json`, ukuran sampul, `epubcheck`, dan mesin PDF.

Peringatan tidak menggagalkan perintah. Hanya `pandoc` dan berkas proyek yang wajib.

## `check`

Memeriksa fakta, ejaan, dan gaya pada semua bab. Hanya **fakta** dan **ejaan
KBBI** yang menggagalkan pemeriksaan. Gaya hanya muncul sebagai `tinjau:` karena
ritme, em dash, kurung, dan tag dialog adalah pilihan penulis.

Bila `data/kbbi-wordlist.json` tidak ditemukan, perintah menampilkan peringatan
dan melewati pemeriksaan KBBI. Data ikut pemasangan paket, atau ikut tersalin
bila proyek dibuat dengan `init --vendored`.

```bash
python3 novel.py check
python3 novel.py check --ringkas
```

`--ringkas` hanya menampilkan bab yang bermasalah.

Temuan menyebut baris dan kutipannya. Yang menggagalkan ditulis dengan tanda
`-`, yang hanya saran dengan `tinjau:`:

```text
== bab-01.md | OK
  tinjau: tag dialog kapital setelah kutip — baris 5: "Pulang," Kata Sari sambil menutup pintu.
```

Di Web UI, temuan yang punya baris bisa diklik untuk melompat ke baris itu,
termasuk membuka bab lain lebih dulu.

**Menggagalkan:**

- Varian terlarang dari glosarium.
- Judul bab dan nomornya.
- Kata dari `data/kbbi-wordlist.json` di narasi.

**Hanya saran (`tinjau:`):**

- Kata dari daftar `Dilarang` dan `Dibatasi` di Voice Card.
- "Saya", em dash, dan tanda kurung di narasi.
- Tag dialog kapital setelah koma di dalam kutip. Kapital setelah `?`, `!`,
  `.`, atau `…` adalah benar karena memulai kalimat baru.
- Ejaan "di" ditempel dan daftar salah ketik umum.
- Rata-rata kalimat, stdev, kalimat 30+ kata, pembuka unik.
- Angka ribuan yang tidak ada di glosarium atau timeline. Setiap baris yang
  memuatnya dilaporkan sendiri, dengan kutipannya, supaya bisa diperiksa.
- Kata KBBI yang muncul di dialog.

Kata KBBI di narasi menggagalkan pemeriksaan. Di dialog hanya menjadi catatan, karena dialog adalah suara tokoh. Kata di `allowlist.txt` dilewati.

Dialog berkutip tunggal (`'Aku pulang,' katanya.`) ikut dipisahkan dari narasi,
selama kutipnya membuka kalimat dan berakhir dengan tanda baca. Apostrof di
tengah kata seperti `'90-an` tidak dianggap kutip.

**Urutan dan nomor bab.** Semua perintah membaca bab dalam urutan angka:
`bab-9.md` sebelum `bab-10.md`, bukan urutan huruf. Nomor diambil dari awalan
nama berkas, jadi `bab-02-revisi.md` tetap bab 2. Bila dua berkas memakai nomor
yang sama, `check` gagal dan menyebut pasangannya, karena keduanya akan masuk
sebagai dua bab dalam EPUB. Nomor yang hilang di tengah (misalnya tidak ada
`bab-03`) dilaporkan sebagai catatan, tidak menggagalkan.

## `promote`

Memindahkan `drafts/bab-NN.md` ke `chapters/bab-NN.md` setelah diperiksa.

```bash
python3 novel.py promote 13
python3 novel.py promote 13 --strict-voice
python3 novel.py promote 13 --force
```

| Opsi | Fungsi |
|---|---|
| `--strict-voice` | Perlakukan saran gaya (ritme, em dash, kurung, tag kapital, "saya" di narasi) sebagai galat, seperti sebelum 2.31 |
| `--force` | Tetap promosikan meski ada galat fakta atau KBBI |

Tanpa `--force`, draf berisi galat fakta atau KBBI ditolak. Saran gaya hanya
ditampilkan. Sebelum menulis, perintah membuat snapshot terverifikasi; bila
snapshot gagal, promote dibatalkan.

## `build`

Menghasilkan tiga berkas.

```bash
python3 novel.py build
```

| Berkas | Isi |
|---|---|
| `output/<basename>.md` | Judul, materi depan, Sinopsis, semua bab, materi belakang |
| `output/<basename>.docx` | Metadata, sampul bila ada, page break sebelum setiap Heading 1 |
| `output/<basename>.epub` | EPUB 3, metadata, sampul, TOC, CSS, deskripsi |

`<basename>` diambil dari berkas proyek, default `buku`.

Butuh `pandoc`. Sampul diambil dari `publishing.json` (`cover`), default `assets/cover.jpg`. Bila tidak ada, build tetap berjalan tanpa sampul.

## `compare`

Membandingkan dua versi bab.

```bash
python3 novel.py compare chapters/bab-06.md drafts/bab-06-baru.md
python3 novel.py compare lama.md baru.md --ketat
```

| Opsi | Fungsi |
|---|---|
| `--ketat` | Gagal bila dialog berubah atau panjang di luar 90–110% |
| `--maks N` | Batas jumlah baris yang ditampilkan, default 12 |

Yang dibandingkan: jumlah kata, rata-rata, stdev, dialog hilang/tambah/ubah, angka, dan nama.

## `kit`

Membuat kerangka kit menulis ulang.

```bash
python3 novel.py kit 6
python3 novel.py kit 6 --force
```

Tanpa `--force`, kit yang sudah ada tidak ditimpa.

Menghasilkan `rewrite-kit/bab-06.md` berisi tabel beat kosong, kutipan dialog, angka, nama, dan instruksi. Agent melengkapi beat dan larangan; penulis menulis draf di `rewrite/`.

## `snapshot`

Menyimpan dan memulihkan salinan `chapters/`, `bible/`, dan `scenes/`.

```bash
python3 novel.py snapshot --label sebelum-revisi
python3 novel.py snapshot --list
python3 novel.py snapshot --restore 20261129-083234-sebelum-revisi --force
```

| Opsi | Fungsi |
|---|---|
| `--label` | Label tambahan pada nama snapshot |
| `--list` | Tampilkan snapshot yang ada |
| `--restore NAMA` | Pulihkan snapshot |
| `--force` | Izinkan restore menimpa berkas |

Restore menimpa `chapters/`, `bible/`, dan `scenes/`. Tanpa `--force`, perintah menolak. Sebelum memulihkan, alat membuat snapshot cadangan `sebelum-restore`.

## `cold-read`

```bash
python3 novel.py cold-read 13
```

Menghasilkan `output/cold-reads/bab-13.md` berisi teks bab dan pertanyaan untuk pembaca baru. Berikan berkas itu ke agent atau pembaca tanpa outline dan bible.

## `review`

```bash
python3 novel.py review 13
```

Menghasilkan `output/review/bab-13.md` berisi metrik, checklist struktur, prosa, kontinuitas, tension map, dan checklist bab pembuka untuk bab 1.

## `cards`

```bash
python3 novel.py cards 13
python3 novel.py cards --all
python3 novel.py cards 13 --force

python3 novel.py cards 13 --plan
python3 novel.py cards 13 --plan --adegan 4 --judul "Hujan"
```

Tanpa `--plan`: memecah bab pada `***`, `* * *`, atau `---`, lalu menulis `output/scene-cards/bab-13.md`. Satu kartu per adegan berisi kata, dialog, tokoh terdeteksi, pembuka, penutup, dan kolom POV, tujuan, konflik, hasil, reaksi, fungsi, hook, serta tension.

Dengan `--plan`: membuat `scenes/bab-13.md` berisi kartu rencana kosong, tanpa membutuhkan naskah. `--adegan` mengatur jumlah kartu (default 3, maksimal 12). `--judul` mengisi judul bab.

Berkas yang sudah ada tidak ditimpa tanpa `--force`. `--plan` tidak bisa digabung dengan `--all`.

## `outline`

```bash
python3 novel.py outline 13
python3 novel.py outline --all
python3 novel.py outline --book
```

Menggabungkan kartu di `scenes/bab-13.md` menjadi `output/outline/bab-13.md`.

Isi: ringkasan target kata dan tension, tabel adegan, beat berurutan, catatan, dan peringatan untuk kolom yang kosong.

`--all` memproses semua `scenes/bab-*.md`. `--book` menggabungkan semuanya menjadi `output/outline/buku.md`: peta bab, total target, rentang tension, beat per bab, dan peringatan. `--book` berdiri sendiri.

Tanpa kartu rencana, perintah berhenti dan menyarankan `novel cards N --plan`.

## `pacing`

```bash
python3 novel.py pacing
python3 novel.py pacing --tension bible/tension.md
```

Menghasilkan `output/pacing.md`: tabel per bab, grafik panjang, kurva tension, grid struktur, dan catatan anomali.

Skor tension dibaca dari `bible/tension.md`, satu baris per bab:

```text
bab-01: 3
bab-02: 5
```

## `context`

```bash
python3 novel.py context 13
python3 novel.py context 13 --maks-kata 2000
python3 novel.py context 13 --cetak
```

Menyusun satu berkas konteks untuk menulis bab N di `output/konteks/bab-NN.md`. Isinya:

- Kanon: `bible/canon-glossary.md` (ejaan, istilah, angka tetap).
- Timeline hanya sampai bab N; entri bab yang belum ditulis tidak ikut.
- Voice Card: kata Dilarang/Dibatasi plus ambang mesin dari berkas proyek.
- Benang plot yang statusnya belum tutup.
- Rencana bab dari `scenes/bab-NN.md` bila ada (POV, lokasi, target kata).
- Jejak bab sebelumnya: judul, jumlah kata, kalimat pembuka dan penutup.
- Nama dan angka ribuan yang sudah dipakai, ditandai bila belum ada di bible.

Berkas ini pengganti RAG: berikan ke agent sebelum menulis bab, supaya fakta tidak diambil dari ingatan.

| Opsi | Wajib | Default |
|---|---|---|
| `bab` | ya | |
| `--maks-kata` | tidak | `1200` |
| `--out` | tidak | `output/konteks` |
| `--cetak` | tidak | tulis berkas |

Bagian yang melebihi anggaran dipotong per baris dan dilaporkan di stdout; naikkan `--maks-kata` bila perlu. Tiap bagian tetap minimal 30 kata, jadi anggaran yang sangat kecil bisa sedikit melewati batas.

## `riset`

Mengelola ledger riset.

```bash
python3 novel.py riset
python3 novel.py riset 13
```

Tanpa nomor bab: ringkasan status dan daftar entri yang perlu dicek.

Dengan nomor bab: membuat `bible/riset/bab-NN.md` berisi daftar angka dan nama yang perlu diverifikasi. File yang sudah ada tidak ditimpa kecuali memakai `--force`.

`check` menambahkan catatan untuk entri `perlu cek`, `terverifikasi` tanpa sumber, atau tanpa status. Catatan tidak menggagalkan.

## `detect`

**Eksperimen.** Deteksi AI lewat Pangram. Bahasa Indonesia tidak didukung
Pangram, jadi skor untuk prosa Indonesia **tidak bermakna sebagai putusan**.
Perintah ini tidak masuk daftar fitur utama; baca sebagai eksperimen saja.

Butuh `PANGRAM_API_KEY` dan memakai kredit. Sebelum mengirim teks, perintah
menanyakan konfirmasi. Untuk skrip non-interaktif, tambahkan `--eksperimen`.

```bash
python3 novel.py detect --chapter 13
python3 novel.py detect --all --estimate
python3 novel.py detect --all
```

| Opsi | Fungsi |
|---|---|
| `--chapter N` | Satu bab |
| `--all` | Semua bab lewat Bulk API |
| `--file` | Berkas teks |
| `--text` | Teks langsung |
| `--estimate` | Perkiraan unit dan biaya, tanpa API |
| `--models` | Daftar model untuk key |
| `--balance` | Saldo kredit API |
| `--key-file` | Berkas berisi API key |
| `--single` | Satu task per teks |
| `--dashboard-link` | Tautan dashboard publik |
| `--json` | Hasil mentah ke layar |
| `--top N` | Jumlah window yang ditampilkan |
| `--timeout` | Batas tunggu detik |
| `--out` | Folder hasil, default `output/deteksi` |
| `--eksperimen` | Kirim tanpa konfirmasi (wajib untuk skrip) |

Kode keluar: 0 berhasil, 1 gagal API atau key tidak ada. Lihat `docs/detect.md`.

Tidak ada tier API gratis umum. Kredit API minimum $5. Trial Individual tidak termasuk kredit API. Riset akademik nonkomersial bisa mengajukan kredit gratis.

## `pitch`

Membuat paket pitching untuk agen atau penerbit.

```bash
python3 novel.py pitch
```

Menghasilkan `output/pitch.md`: logline, blurb, sinopsis, kerangka query letter, data buku, dan checklist.

Isi diambil dari `bible/logline.md`, `bible/blurb.md`, dan `bible/synopsis.md` bila ada. Bagian yang kosong tetap menjadi placeholder untuk diisi penulis.

## `package`

Membuat materi depan dan belakang dari `publishing.json`.

```bash
python3 novel.py package
python3 novel.py package --force
```

Berkas yang sudah ada dan isinya berbeda tidak ditimpa. Perintah gagal dan
meminta `--force`, supaya suntingan tangan tidak hilang. Bila isinya sama,
perintah selesai tanpa menulis ulang.

| Berkas | Isi |
|---|---|
| `output/materi-depan.md` | Hak cipta, persembahan |
| `output/materi-belakang.md` | Ucapan terima kasih, tentang penulis, karya lain |

Materi ini juga otomatis masuk saat `build`, meski `package` belum dijalankan.

## `report`

Membuat laporan naskah.

```bash
python3 novel.py report
```

Isi: kata per bab, kalimat, rata-rata, dialog, total kata, estimasi waktu baca 220 kata per menit, bab yang timpang, dan benang plot yang masih terbuka.

Hasil disimpan di `output/laporan.md`.

## `validate`

Memvalidasi EPUB dengan `epubcheck`.

```bash
python3 novel.py validate
```

Mencari `epubcheck` di PATH, atau JAR di `/usr/share/java/epubcheck.jar`, atau `EPUBCHECK_JAR`. Bila hanya ada JAR, dijalankan lewat `java -jar`.

Kode keluar: 0 valid, 1 ada masalah, 2 `epubcheck` tidak ditemukan.

## `pdf`

Membuat PDF cetak.

```bash
python3 novel.py pdf
```

Memakai `xelatex`, `tectonic`, atau `lualatex`, mana yang tersedia. Ukuran halaman = trim + 2 x bleed dari `publishing.json`. Margin 2 cm, font DejaVu bila ada.

`pdf_chapter_start` di `publishing.json` mengatur awal bab: `"any"` (default) mulai di halaman berikutnya; `"right"` memaksa bab baru di halaman ganjil, yang menambah halaman kosong.

Tanda potong belum ditambahkan. Bleed sudah masuk ukuran halaman.

Kode keluar: 0 berhasil, 1 gagal, 2 mesin PDF tidak ditemukan.

## `serial`

Paket serial satu bab per platform: Wattpad, Karyakarsa, WebNovel, RoyalRoad.

```bash
python3 novel.py serial 3
python3 novel.py serial 3 --format pdf
python3 novel.py serial 3 --profil wattpad
python3 novel.py serial 3 --profil webnovel --force
```

Hasil di `output/serial/<profil>/`: `bab-03.md`, `bab-03.html` (fragmen tanpa
`<head>`), `bab-03.txt`, `index.json`, dan `saran-bab.md` (saran gratis atau
berbayar per bab). Format `pdf` menambah `bab-03.pdf`.
Profil bawaan berasal dari `templates/serial/*.json`; proyek bisa menambah atau
menimpa lewat `serial/<nama>.json`. Panduan tempel lengkap ada di
`docs/serial.md`.

Hasil lama tidak ditimpa bila isinya berbeda; pakai `--force` untuk
menggantinya. Dengan `--force`, paket lama dipindah ke
`output/serial/_lama/<cap>/<profil>/` lebih dulu.

- HTML: fragmen pandoc dengan `<p>`, `<em>`, `<blockquote>` utuh. Judul
  `# Bab N ...` dibuang karena platform punya kolom judul sendiri, lalu
  disimpan di `index.json`. Pemisah adegan `***` diganti lambang profil.
- PDF: halaman A5 (`geometry:a5paper`), 11 pt, `openany`, font dan bahasa
  eksplisit. Butuh xelatex/tectonic/lualatex. Saat gagal, log LaTeX disimpan ke
  `output/serial/<profil>/bab-NN.latex.log`.
- Pemeriksaan: batas karakter judul, peringatan bab di atas 5.000 kata, dan
  selisih jumlah paket dengan draf. Peringatan tidak menggagalkan perintah.
- `saran-bab.md`: keputusan gratis atau berbayar per bab dari skor tension
  `bible/tension.md`, panjang bab, dan `monetisasi` profil. Wattpad dan
  RoyalRoad selalu gratis karena tidak punya kunci bab; Karyakarsa gratis 3 bab
  pertama; WebNovel premium setelah 30 bab dengan biaya koin per 200 kata.

Kode keluar: 0 berhasil, 1 pandoc/LaTeX gagal, 2 pandoc atau mesin PDF tidak ada.

## `sinopsis`

Blurb publik per platform dan pancingan per bab.

```bash
python3 novel.py sinopsis
python3 novel.py sinopsis --profil wattpad
python3 novel.py sinopsis --force
```

Menghasilkan `output/sinopsis/<profil>.md` untuk tiap profil (`wattpad`,
`karyakarsa`, `webnovel`, `royalroad`) dan `output/sinopsis/pancingan.md`.

Bahan diambil dari `bible/blurb.md` dan `bible/logline.md`; perintah tidak
mengarang sinopsis. Bila blurb masih placeholder, hasilnya kerangka dan
peringatan menyebutkannya.

- Blurb dipangkas ke `batas_sinopsis` profil pada batas kalimat. Wattpad 2.000
  karakter; platform lain tidak mempublikasikan batas.
- Tautan dibuang dari versi tempel dan dilaporkan, karena Wattpad dan RoyalRoad
  menolaknya di deskripsi.
- Peringatan spoiler menandai kata yang sering muncul di akhir cerita dan benang
  `bible/plot-threads.md` yang sudah ditutup. Ini lint, bukan putusan. Daftar
  kata mengikuti bahasa naskah; `spoiler_words` di berkas proyek menambah kata
  sendiri.
- `pancingan.md` memakai kalimat penutup tiap bab, dipotong paling banyak 220
  karakter, sehingga tidak membocorkan bab berikutnya.

Berkas lama tidak ditimpa tanpa `--force`.

Kode keluar: 0 berhasil, 1 profil tidak dikenal.

## `adopsi`

Memakai folder yang sudah berisi naskah tetapi belum punya berkas proyek — misalnya
proyek lama yang dibangun dengan skrip sendiri.

```bash
novel adopsi ../buku-lama
novel adopsi ../buku-lama --title "Judul" --author "Nama" --date 2026-11-27
```

Yang dibuat: `.ncw/project.json` (metadata + uuid), `publishing.json` bila belum ada,
folder `output/`, `drafts/`, `scenes/`, dan baris `.gitignore` yang belum ada.
Naskah, bible, dan berkas lain **tidak diubah**. Perintah menolak jalan bila
berkas proyek sudah ada, atau bila folder tidak punya `chapters/` maupun `bible/`.

Tanpa argumen, judul dibaca dari H1 `outline.md` (`# Outline — Judul`), penulis dan
uuid dibaca dari skrip `*.sh` (`penulis="..."`, `urn:uuid:...`), lalu nama folder.
Nilai yang diberikan lewat opsi selalu menang.

## `write`

Draf satu bab lewat LLM OpenAI-compatible. Opsional; tanpa API key, perintah lain tetap jalan.

```bash
python3 novel.py write 13
python3 novel.py write 13 --target 1500 --model gpt-4.1-mini
python3 novel.py write 13 --dry-run
python3 novel.py write 13 --maks-token 8000 --coba 4
```

Alur: menyusun paket konteks (`context N`), mengirim satu permintaan ke LLM, lalu
menulis hasil ke `drafts/bab-13.md`. **Tidak pernah** menulis ke `chapters/`.

Model penalaran (`reasoning_content`, mis. `deepseek-*-flash`) memakai sebagian
`max_tokens` untuk berpikir sebelum menulis. Bila seluruh anggaran habis saat
berpikir, penyedia membalas `finish_reason: length` dengan `content: null`.
Perintah ini tidak lagi gagal dengan `AttributeError`: ia mengulang sampai
`--coba` kali, lalu berhenti dengan pesan yang menyebut token penalaran dan
opsi yang bisa dinaikkan. Sebagian proxy menolak `max_tokens` besar dengan
galat 502; bila itu terjadi, turunkan `--target` atau pakai model tanpa penalaran.

## Konfigurasi LLM

Sumber konfigurasi dibaca dengan **prioritas pertama menang**:

1. **Environment variable proses** — `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT`.
2. **Konfigurasi pengguna** — `~/.config/novel-co-writer/env` (atau `NOVEL_CONFIG_DIR`/env bila diarahkan).
3. **Konfigurasi proyek** — `.env` di folder proyek (hanya CLI `write`).
4. **Default aplikasi** — base `https://api.openai.com/v1`, model `gpt-4.1-mini`, timeout `180`.

Catatan:
- **Nilai kosong** dianggap "tidak disetel" dan dilanjutkan ke sumber berikutnya.
- **`LLM_TIMEOUT`** yang bukan bilangan bulat positif kembali ke default (tidak membuat program berhenti).
- **`.env` di working directory (`. ./.env`)** sengaja **tidak** dibaca; taruh konfigurasi per proyek di `<folder-proyek>/.env`, atau global di `~/.config/novel-co-writer/env`.
- **CLI** memakai seluruh urutan di atas (termasuk `.env` proyek).
- **Web UI** hanya memakai **konfigurasi server**: environment proses, konfigurasi pengguna, dan default — **tidak** memakai `.env` proyek. Panel Pengaturan, uji koneksi, dan tampilan pengaturan tidak pernah mengambil kredensial dari proyek, sehingga berpindah proyek tidak memakai kredensial proyek lain.

Panel Web UI menyimpan kredensial server secara atomik ke `~/.config/novel-co-writer/env` dengan permission `0600`. API tidak pernah mengembalikan API key (termasuk potongan terakhirnya).

### Konfigurasi PANGRAM (detect) — urutan berbeda

Konfigurasi `PANGRAM_API_KEY` di `detect.py` **tidak** memakai urutan yang sama; ini subsistem terpisah. Urutannya (pertama yang ketemu dipakai): environment `PANGRAM_API_KEY` → `--key-file` → `.env` proyek → `./.env` (working directory) → `~/.config/novel-co-writer/env`. Perbedaan ini disengaja agar tidak dianggap sebagai aturan yang seragam; lihat `docs/detect.md`.

| Opsi | Default | Keterangan |
|---|---|---|
| `bab` | wajib | nomor bab |
| `--maks-kata` | 1200 | anggaran kata paket konteks |
| `--target` | 1500 | target kata bab |
| `--maks-token` | otomatis (~2,2x target) | anggaran `max_tokens`; naikkan untuk model penalaran |
| `--coba` | 3 | percobaan ulang bila balasan kosong |
| `--model` | dari konfigurasi | override model |
| `--dengan-skill` | mati | sertakan SKILL.md di system prompt |
| `--dry-run` | mati | hitung prompt, tanpa memanggil API |

Kode keluar: 0 draf ditulis, 1 konfigurasi/jaringan/LLM gagal, 2 context gagal.
