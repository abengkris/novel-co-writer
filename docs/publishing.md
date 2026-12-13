# Panduan Penerbitan

Semua data penerbitan ada di `.ncw/publishing.json` (proyek lama: `publishing.json` di akar). Berkas ini opsional: tanpa itu, `build` tetap menghasilkan buku tanpa halaman hak cipta, sampul, dan materi belakang.

## Field

| Field | Tipe | Default | Fungsi |
|---|---|---|---|
| `isbn` | string | `""` | ISBN cetak atau elektronik |
| `publisher` | string | `""` | Nama penerbit |
| `imprint` | string | `""` | Imprint atau lini |
| `copyright_year` | string | tahun dari `date` | Tahun hak cipta |
| `copyright_holder` | string | nama penulis | Pemegang hak cipta |
| `edition` | string | `""` | Keterangan cetakan |
| `bisac` | list | `[]` | Kode kategori BISAC |
| `keywords` | list | `[]` | Kata kunci toko |
| `price` | objek | `{}` | Disiapkan untuk katalog, belum dipakai |
| `trim` | objek | 13 x 19 cm | Ukuran jadi untuk PDF |
| `bleed_mm` | angka | `0` | Bleed tiap sisi untuk PDF |
| `pdf_chapter_start` | string | `"any"` | `"any"` mulai halaman berikutnya; `"right"` paksa halaman ganjil |
| `cover` | string | `assets/cover.jpg` | Berkas sampul |
| `cover_credit` | string | `""` | Kredit ilustrasi |
| `dedication` | string | `""` | Halaman persembahan |
| `acknowledgments` | string | `""` | Ucapan terima kasih |
| `author_bio` | string | `""` | Tentang penulis |
| `also_by` | list | `[]` | Karya lain |
| `website` | string | `""` | Situs atau kontak |

Contoh:

```json
{
  "isbn": "978-602-0000-00-0",
  "publisher": "Penerbit Contoh",
  "imprint": "Lini Fiksi",
  "copyright_year": "2026",
  "copyright_holder": "Nama Penulis",
  "edition": "Cetakan pertama, 2026",
  "bisac": ["FIC000000", "FIC027000"],
  "keywords": ["novel", "slice of life", "laundry"],
  "trim": {"width_cm": 13.0, "height_cm": 19.0},
  "bleed_mm": 3,
  "cover": "assets/cover.jpg",
  "cover_credit": "Ilustrasi oleh ...",
  "dedication": "Untuk ...",
  "acknowledgments": "Terima kasih kepada ...",
  "author_bio": "Nama Penulis menulis ...",
  "also_by": ["Judul Lain (2025)"],
  "website": "https://contoh.id"
}
```

## Sampul

- Format: JPEG atau PNG.
- Ideal: 1600 x 2560 px.
- Minimum yang diperingatkan: 1200 x 1800 px.
- EPUB memakai sampul sebagai halaman tersendiri.
- DOCX menaruh sampul di halaman pertama, lebar 12 cm.
- PDF cetak belum memakai sampul; sampul biasanya dibuat terpisah oleh desainer.

`doctor` membaca dimensi berkas dan memberi peringatan bila terlalu kecil.

## Materi depan dan belakang

`package` menghasilkan:

- **Hak cipta:** pemegang hak cipta, penerbit, imprint, ISBN, edisi, BISAC, kata kunci, kredit sampul, situs.
- **Persembahan:** hanya bila `dedication` diisi.
- **Ucapan terima kasih:** hanya bila diisi.
- **Tentang penulis:** hanya bila `author_bio` diisi.
- **Karya lain:** hanya bila `also_by` berisi.

Semua bagian memakai Heading 1, sehingga muncul di daftar isi EPUB dan DOCX.

## Metadata EPUB

| Field | Metadata |
|---|---|
| `title` | `dc:title` |
| `author` | `dc:creator` |
| `language` | `dc:language` |
| `date` | `dc:date` |
| `uuid` | `dc:identifier` utama |
| `isbn` | `dc:identifier` tambahan, `urn:isbn:...` |
| `publisher` | `dc:publisher` |
| `bisac` | `dc:subject` per kode |
| blurb | `dc:description` |

## Cetak

`novel.py pdf` memakai:

- `trim.width_cm` dan `trim.height_cm`.
- `bleed_mm` di tiap sisi.
- Margin 2 cm atas/bawah, 2 cm dalam, 1,5 cm luar.
- Font DejaVu Serif bila tersedia.

Yang belum dilakukan alat ini:

- Tanda potong.
- Penempatan sampul belakang.
- Konversi warna CMYK.
- Pemeriksaan overprint dan total ink coverage.

Untuk produksi, serahkan PDF dan sampul ke percetakan atau desainer tata letak.

## ISBN dan BISAC

- ISBN di Indonesia dikeluarkan oleh Perpusnas. Untuk ebook, ISBN opsional di beberapa toko, tetapi membantu katalog.
- BISAC adalah kode kategori toko. Contoh fiksi umum: `FIC000000`. Cek daftar resmi sebelum mengisi.
- Jangan mengarang ISBN. Kosongkan bila belum ada.
