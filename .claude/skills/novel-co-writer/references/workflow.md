# Alur Kerja

## 1. Sebelum menulis

Tentukan dan catat:

- Bahasa. Satu bahasa untuk seluruh novel.
- POV dan tense.
- Premis dalam satu paragraf.
- Tokoh utama: keinginan, ketakutan, kebiasaan.
- Latar: satu lokasi utama, satu sistem yang mengatur hidup tokoh.
- Batas waktu cerita.

Simpan di `bible/index.md`, `bible/voice.md`, dan `bible/characters/`.

## 2. Bible

Urutan pengisian:

1. `timeline.md`: tanggal dan urutan. Ini satu-satunya sumber kronologi.
2. `canon-glossary.md`: nama, tempat, istilah, harga. Tulis varian terlarang dengan pola `"baku" (bukan "varian")`.
3. `plot-threads.md`: benang yang dibuka dan harus ditutup.
4. `voice.md`: aturan narator.
5. `voice-penulis.md`: Voice Card penulis.

Setiap fakta hanya boleh tinggal di satu berkas. Berkas lain merujuk.

## 3. Outline

Bagi novel menjadi bab. Setiap bab punya:

- Satu perubahan: ada yang tahu, ada yang memilih, ada yang kehilangan.
- Satu adegan rutin yang memperlihatkan dunia.
- Satu pertanyaan yang belum dijawab di akhir.

Simpan di `outline.md` di akar proyek.

## 4. Menulis bab

- Satu berkas per bab: `chapters/bab-01.md`.
- Judul: `# Bab 1 — Judul`.
- Jangan menulis bab baru sebelum bab sebelumnya lolos `check`.

## 5. Memeriksa

```bash
python3 novel.py check
```

Tiga lapis:

1. Suara: ritme, kata terlarang, "saya" di narasi, mekanika.
2. Fakta: varian ejaan, judul, angka di luar bible.
3. Mata manusia: baca keras, cari kalimat yang menjelaskan perasaan yang sudah terlihat.

## 6. Membangun

```bash
python3 novel.py build
```

Periksa:

- Halaman judul dan metadata.
- Daftar isi.
- Page break antarbab di DOCX.
- Blurb di EPUB.
- Ejaan nama di seluruh berkas.

## 7. Revisi

Bandingkan versi:

```bash
python3 novel.py compare chapters/bab-06.md drafts/bab-06-baru.md --ketat
```

Yang harus sama: dialog, angka, nama, urutan.
Yang boleh berubah: ritme, diksi, panjang paragraf.

## 8. Kit menulis ulang

Kalau penulis ingin menulis ulang dengan tangannya sendiri:

1. `python3 novel.py kit 6`
2. Lengkapi tabel beat dan larangan.
3. Penulis menulis `rewrite/bab-06.md` dari kit.
4. `check` dan `compare --ketat`.
5. Agent hanya menandai, penulis yang mengubah kalimat.
