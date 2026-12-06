# Paket serial per platform

`serial` mengubah satu bab menjadi paket yang siap ditempel ke platform serial.
Setiap platform mendapat folder sendiri supaya berkas Wattpad tidak tercampur
dengan berkas Karyakarsa.

## Perintah

```bash
python3 novel.py serial 3
python3 novel.py serial 3 --profil wattpad
python3 novel.py serial 3 --profil royalroad --format pdf
python3 novel.py serial 3 --force
```

Profil bawaan: `wattpad`, `karyakarsa`, `webnovel`, `royalroad`. Nama profil
lain bisa ditambahkan lewat `serial/<nama>.json` di proyek. Profil proyek
menimpa nilai bawaan dengan nama yang sama.

## Isi paket

Untuk bab 3 dan profil `wattpad`, hasilnya ada di:

```
output/serial/wattpad/
  bab-03.md      # bab bersih dalam Markdown
  bab-03.html    # fragmen HTML tanpa <head> dan <body>
  bab-03.txt     # teks polos untuk tempel langsung
  bab-03.pdf     # hanya bila --format pdf
  index.json     # daftar bab, kata, dan perkiraan waktu baca
```

`bab-03.md`, `.html`, dan `.txt` berisi isi yang sama dengan pemisah adegan
sudah diganti. Judul internal `# Bab 3 ...` dibuang karena platform punya kolom
judul sendiri. Pemisah `***`, `---`, atau `___` diganti lambang sesuai profil.

`index.json` menyimpan kata per bab dan `kata_bab` untuk keseluruhan bacaan.
`kata` dihitung dari isi yang ditempel, jadi cocok dengan `metrik()` pada
`bab-03.md`.

## Profil

Berkas `templates/serial/<nama>.json` berisi data, bukan kode:

```json
{
  "nama": "Wattpad",
  "dengan_judul": false,
  "pemisah": "⁂",
  "format_judul": "{judul}",
  "batas_judul": 100,
  "panjang_ideal": [1500, 2500],
  "catatan": "Tempel judul di kolom judul, lalu isi bab di kolom cerita."
}
```

Kunci yang bisa dipakai:

- `nama`: nama platform untuk pesan dan `index.json`.
- `dengan_judul`: `true` bila judul ikut di dalam isi.
- `pemisah`: teks pengganti pemisah adegan.
- `format_judul`: pola judul untuk `index.json`, memakai `{nomor}` dan `{judul}`.
- `batas_judul`: batas karakter judul, `0` berarti tanpa batas.
- `panjang_ideal`: rentang kata yang nyaman untuk platform.
- `catatan`: pengingat tempel untuk penulis.

## Pemeriksaan

Setelah paket dibuat, `serial` mencetak peringatan bila:

- judul melewati `batas_judul` platform;
- satu bab lebih dari 5.000 kata, atau di atas `panjang_ideal`;
- ada draf yang belum punya paket;
- ada paket yang drafnya sudah tidak ada.

Peringatan tidak menggagalkan perintah. Paket tetap ditulis supaya penulis bisa
memeriksa hasilnya.

## Menimpa paket lama

Tanpa `--force`, paket yang isinya berbeda tidak ditimpa. Dengan `--force`,
berkas lama dipindah ke `output/serial/_lama/<cap>/<profil>/` lebih dulu, lalu
berkas baru ditulis. Isi lama tetap utuh dan bisa dibuka kembali.

## Tempel ke platform

Langkah di bawah adalah alur umum. Antarmuka platform berubah dari waktu ke
waktu, jadi periksa kolomnya di akun sendiri sebelum menekan terbit.

### Wattpad

1. Buka karya, lalu pilih tombol tambah bagian.
2. Tempel judul dari `index.json` ke kolom judul.
3. Buka `output/serial/wattpad/bab-03.html` di peramban, pilih semua isi, lalu
   salin.
4. Tempel ke kolom cerita. Periksa pemisah adegan tetap muncul.
5. Simpan sebagai draf, baca ulang, lalu terbitkan.

### Karyakarsa

1. Buka editor karya dan pilih bab baru.
2. Tempel judul dari `index.json`.
3. Tempel isi dari `bab-03.html` atau `bab-03.txt`.
4. Bila pemisah adegan hilang, tempel ulang memakai `bab-03.html`.
5. Simpan draf dan periksa pratinjau di peramban ponsel.

### WebNovel

1. Buat bab baru di dashboard karya.
2. Isi kolom judul dari `index.json`.
3. Tempel `bab-03.txt` ke kolom isi.
4. Periksa baris kosong dan pemisah adegan di editor platform.
5. Simpan draf.

### RoyalRoad

1. Buat chapter baru.
2. Isi title dari `index.json`.
3. Tempel `bab-03.txt` atau `bab-03.html` ke editor.
4. Pilih mode editor teks bila HTML ikut terlihat sebagai markup.
5. Simpan draft dan periksa pratinjau.

## Status verifikasi

Yang sudah diperiksa di mesin pengembangan:

- paket Wattpad dan Karyakarsa dibuka di peramban dan tampil tanpa markup
  mentah;
- `index.json` cocok dengan `metrik()` pada berkas Markdown yang sama;
- menimpa paket menghasilkan folder `_lama/` dengan isi lama utuh;
- PDF A5 dibuat dengan font dan bahasa eksplisit.

Langkah tempel di atas belum diuji pada akun platform asli. UI Wattpad,
Karyakarsa, WebNovel, dan RoyalRoad dapat berubah, dan pengujian akun sungguhan
butuh akses yang tidak tersedia saat fase ini dikerjakan. Perlakukan bagian
tempel sebagai panduan awal, bukan jaminan. Bila platform menolak tempelan,
periksa dulu format editor (teks atau kaya) dan batas judul di profil.

## Bila PDF gagal

PDF butuh `pandoc` dan mesin LaTeX (`xelatex`, `lualatex`, atau `tectonic`).
Saat gagal, perintah menyimpan log ke
`output/serial/<profil>/bab-NN.latex.log`. Log memuat perintah yang dijalankan
dan keluaran mesin LaTeX. Kirim isi log itu saat melaporkan masalah.

Kode keluar: `0` berhasil, `1` pandoc atau LaTeX gagal, `2` pandoc atau mesin
PDF tidak ditemukan.
