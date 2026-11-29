# Atribusi

## KBBI dan EYD

`data/kbbi-wordlist.json` dan `references/kbbi-eyd/` disusun dari panduan KBBI dan EYD, dengan bahan awal dari skill `kbbi-eyd-editor`. Isinya daftar kesalahan umum, bukan KBBI lengkap.

- KBBI: Badan Pengembangan dan Pembinaan Bahasa, Kementerian Pendidikan.
- EYD: Ejaan yang Disempurnakan, edisi 2022.

KBBI lengkap berhak cipta. Proyek ini tidak menyalin isi kamus, hanya memuat pasangan kata yang lazim salah.

## Pandoc

`build`, `pdf`, dan ekspor memanggil `pandoc` sebagai alat eksternal. Pandoc tidak dibundel. Lisensi Pandoc: GPL-2.0-or-later.

## epubcheck

`validate` memanggil `epubcheck` sebagai alat eksternal. EPUBcheck tidak dibundel. Lisensi: W3C Software Notice and License.

## Font

PDF memakai DejaVu Serif bila tersedia. Font tidak dibundel. Lisensi DejaVu: Bitstream Vera dan Public Domain.

## CSS EPUB

`templates/assets/epub.css` ditulis untuk proyek ini dan dilisensikan MIT. Versi sebelumnya menyalin stylesheet bawaan pandoc; sekarang tidak lagi.

## book-writer-skill

Konsep cold reader, revision checklist, tension map, revision snapshot, scene card, pacing blueprint, serta struktur query letter dan sinopsis diadaptasi dari [book-writer-skill](https://github.com/kshanxs/book-writer-skill) oleh Shubhanshu Shukla, lisensi MIT.

## Lisensi proyek

MIT. Lihat `LICENSE`.
