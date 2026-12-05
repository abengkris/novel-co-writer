# Audit: kelayakan produk (paket serial, EPUB, cetak)

> Dokumen temuan untuk Fase 3 dan Fase 4 (`docs/roadmap.md`). Semua temuan
> menunjuk `berkas:baris` di 2.30.0 supaya bisa diperiksa ulang. Yang bisa
> diukur, diukur; yang tidak, dinyatakan sebagai syarat uji di roadmap.

## Untuk penulis serial (Wattpad, Karyakarsa, WebNovel, RoyalRoad)

### 1. `serial` ada, tetapi keluarannya belum bisa dipakai

`publishing.cmd_serial` (`publishing.py:475-532`) menulis satu berkas
`output/serial/bab-NN.html` atau `.pdf`. Itu saja.

- Tidak ada paket per platform, tidak ada berkas `index` yang menyebut judul,
  jumlah kata, atau perkiraan waktu baca.
- `--profil` hanya mengubah dua kunci, `dengan_judul` dan `pemisah`
  (`publishing.py:444`). Tidak ada ukuran gambar, batas karakter, atau petunjuk
  tempel.
- HTML yang dihasilkan berupa dokumen penuh dengan `<head>`
  (`publishing.py:522-527`). Menempelkannya ke penyunting platform menghasilkan
  markup mentah, bukan teks berformat. Petunjuk "siap tempel" di
  `docs/commands.md` tidak sesuai kenyataan.
- Setiap kali dijalankan, berkas lama ditimpa (`publishing.py:529`). Suntingan
  yang sudah dirapikan di platform bisa hilang dari paket tanpa cadangan.

**Syarat (F3):** teks polos yang bisa ditempel, HTML fragmen, `index.json`, dan
folder `_lama/` sebelum menimpa. Profil platform sebagai data, bukan kode.

### 2. Panduan tempel belum ada

Belum ada dokumen yang menjelaskan, per platform, urutan yang diuji penulis:
judul, deskripsi, tag, gambar, lalu isi. Tanpa panduan ini, paket serial hanya
memindahkan pekerjaan menempel ke penulis.

**Syarat (F3.6):** `docs/serial.md` dengan langkah yang diuji di platform asli.

## Untuk penerbit dan penulis buku (EPUB, DOCX, PDF)

### 3. EPUB: satu berkas untuk seluruh buku

`susun_isi` (`publishing.py:306-320`) menggabungkan materi depan, sinopsis,
semua bab, dan materi belakang dengan pemisah `\n\n\n`. `cmd_build`
(`novel.py:298-341`) memberi pandoc satu berkas itu saja, tanpa
`--split-level`. Akibatnya EPUB berisi satu dokumen XHTML. Setiap bab hanya
`<h1>` di dalam dokumen yang sama, dan daftar isi menunjuk jangkar di berkas
satu-satunya.

Pedoman EPUB (EPUB 3) mengizinkan ini secara teknis, tetapi pembaca dan editor
menganggapnya sebagai satu bab raksasa. Tidak ada pemisahan halaman per bab yang
dipercaya mesin baca.

**Syarat (F4.1):** satu berkas per bab, `--split-level=1`, navigasi per berkas,
diuji dengan `epubcheck`.

### 4. Metadata penerbit sering hilang tanpa pesan

`tambah_metadata_epub` (`publishing.py:418-439`) hanya menyisipkan ISBN,
penerbit, dan BISAC bila OPF memuat string `"  </metadata>"` tepat seperti itu.
Bila versi pandoc memakai indentasi atau spasi berbeda, penyisipan **dilewati
tanpa galat** dan `build` tetap mencetak "epub". Tidak ada pemeriksaan ulang
setelah berkas ditulis.

**Syarat (F4.2):** parser OPF (XML) tanpa pencocokan string, dan galat keras bila
penyisipan gagal.

### 5. Tidak ada gerbang validasi

`epubcheck` hanya berjalan bila penulis menjalankan `novel validate`
(`publishing.py:672`). `build` tidak menandai EPUB yang gagal.

**Syarat (F4.3):** `build` menjalankan `validate` bila tersedia dan tidak
menyatakan "selesai" untuk EPUB yang gagal.

### 6. Sampul dan gambar tidak diperiksa

`--epub-cover-image` diteruskan apa adanya (`novel.py:336`). WEBP, HEIC, atau
TIFF CMYK lolos ke EPUB lalu gagal di alat pembaca. Gambar di dalam bab tidak
pernah dicek keberadaannya. `ukuran_gambar` (`publishing.py:369-393`) hanya
mengenali PNG dan JPEG.

**Syarat (F4.4):** tolak format salah dengan pesan jelas, periksa ukuran
minimum, validasi gambar di dalam bab.

### 7. PDF cetak belum memenuhi syarat file cetak

`bleed_mm` hanya membesarkan halaman (`publishing.py:689-690`). Komentar di
berkasnya sendiri menyebut tidak ada tanda potong, guter, atau CMYK. `openright`
hanya bila `pdf_chapter_start` disetel, sehingga bab baru mulai di halaman mana
saja. Tidak ada widow/orphan kontrol, tidak ada running head.

**Syarat (F4.6):** tentukan target. Bila "PDF baca", nyatakan di dokumentasi.
Bila "file cetak", tambah tanda potong, guter, `openright`, dan pemeriksaan
font.

### 8. Kegagalan PDF tidak bisa didiagnosis

`cmd_serial --format pdf` membuang log LaTeX saat gagal (`publishing.py:509-511`),
sehingga penulis tidak tahu glif atau perintah mana yang salah.

**Syarat (F3.5):** simpan log ke `output/serial/bab-NN.latex.log` dan sebut
lokasinya.

## Risiko diam-diam di urutan bab

`berkas_bab` memakai `sorted(glob("bab-*.md"))` (`novel.py:119-121`,
`publishing.py:284-287`). Penyortiran ini berdasarkan huruf, jadi `bab-1.md`
muncul sebelum `bab-02.md`. `_nomor_bab` (`novel.py:1013-1015`) mengambil deret
angka pertama, sehingga `bab-02-revisi.md` terbaca sebagai bab 2 dan menimpa
kartu `bab-02.md`. Tidak ada deteksi celah (`bab-03` hilang tetapi `bab-04` ada).

**Syarat (F1.6):** satu fungsi nomor bab, deteksi celah, dan deteksi duplikat.

## Ringkasan prioritas

| Temuan | Dampak | Fase |
|---|---|---|
| Paket serial tidak ada | Pasar utama tidak terlayani | F3 |
| EPUB satu berkas | Ditolak editor | F4 |
| Metadata hilang diam-diam | ISBN tidak muncul | F4 |
| Tanpa gerbang validasi | EPUB cacat dikirim | F4 |
| PDF tanpa tanda potong/guter | Bukan file cetak | F4 |
| Urutan bab rapuh | Bab tertukar tanpa pesan | F1 |
