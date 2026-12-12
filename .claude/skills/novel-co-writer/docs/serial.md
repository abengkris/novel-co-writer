# Paket serial per platform

`serial` mengubah satu bab menjadi paket yang siap ditempel ke platform serial.
Setiap platform mendapat folder sendiri supaya berkas Wattpad tidak tercampur
dengan berkas Karyakarsa. `sinopsis` menyiapkan blurb publik dan pancingan per
bab, dan setiap paket membawa `saran-bab.md` berisi saran bab mana yang gratis
dan mana yang berbayar.

## Perintah

```bash
python3 novel.py serial 3
python3 novel.py serial 3 --profil wattpad
python3 novel.py serial 3 --profil royalroad --format pdf
python3 novel.py serial 3 --force

python3 novel.py sinopsis
python3 novel.py sinopsis --profil wattpad
python3 novel.py sinopsis --force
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
  saran-bab.md   # saran gratis atau berbayar per bab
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
  "batas_judul": 80,
  "panjang_ideal": [1500, 2500],
  "monetisasi": "undangan",
  "batas_sinopsis": 2000,
  "sinopsis_min": 80,
  "tanpa_tautan": true,
  "catatan": "Tempel judul di kolom judul, lalu isi bab di kolom cerita."
}
```

Kunci yang bisa dipakai:

- `nama`: nama platform untuk pesan dan `index.json`.
- `dengan_judul`: `true` bila judul ikut di dalam isi.
- `pemisah`: teks pengganti pemisah adegan.
- `format_judul`: pola judul untuk `index.json`, memakai `{nomor}` dan `{judul}`.
- `batas_judul`: batas karakter judul, `0` berarti platform tidak
  mempublikasikan batas dan tidak ada peringatan.
- `panjang_ideal`: rentang kata yang nyaman untuk platform.
- `monetisasi`: `undangan`, `satuan-paket`, `premium`, atau `donasi`. Dipakai
  `saran-bab.md`.
- `batas_sinopsis`: batas karakter deskripsi di platform, `0` bila tidak
  dipublikasikan. Dipakai `sinopsis`.
- `sinopsis_min`: panjang minimum sinopsis dalam karakter, `0` bila tidak ada.
- `tanpa_tautan`: `true` bila platform menolak tautan di deskripsi.
- `catatan`: pengingat tempel untuk penulis.

## Pemeriksaan

Setelah paket dibuat, `serial` mencetak peringatan bila:

- judul melewati `batas_judul` platform;
- satu bab lebih dari 5.000 kata, atau di atas `panjang_ideal`;
- ada draf yang belum punya paket;
- ada paket yang drafnya sudah tidak ada.

Peringatan tidak menggagalkan perintah. Paket tetap ditulis supaya penulis bisa
memeriksa hasilnya.

## Sinopsis publik dan pancingan

```bash
python3 novel.py sinopsis
```

Perintah ini membaca `bible/blurb.md` dan `bible/logline.md`, lalu menulis:

```
output/sinopsis/
  pancingan.md     # kutipan penutup tiap bab
  wattpad.md
  karyakarsa.md
  webnovel.md
  royalroad.md
```

Tiap berkas profil memuat logline, blurb publik yang sudah dipangkas ke batas
platform, jumlah kata, dan daftar peringatan. Tautan dibuang dari versi tempel
karena Wattpad dan RoyalRoad menolaknya di deskripsi.

Peringatan spoiler bersifat lint, bukan putusan. Perintah menandai kata yang
sering muncul di bagian akhir cerita (`ternyata`, `meninggal`, `menikah`, dan
sejenisnya) serta benang `bible/plot-threads.md` yang sudah ditutup dan masih
disebut di blurb. Penulis tetap pemutus akhir.

Daftar kata mengikuti bahasa naskah (`language` di berkas proyek): Indonesia atau
Inggris. Untuk kata khas naskah Anda — nama tokoh, istilah genre — tambahkan
`spoiler_words` di berkas proyek (`novel.json` pada proyek lama, atau
`.ncw/project.json` pada proyek baru):

```json
{ "spoiler_words": ["kebangkitan", "resurrection"] }
```

Daftar itu digabung dengan daftar bawaan, dicocokkan tanpa membedakan huruf
besar-kecil. Nilai selain daftar teks ditolak dengan pesan galat, bukan
diabaikan diam-diam.

Bila `bible/blurb.md` masih berisi placeholder, hasilnya kerangka, bukan blurb.
Perintah tidak mengarang sinopsis. `pancingan.md` hanya memakai kalimat penutup
bab itu sendiri, dipotong paling banyak 220 karakter, sehingga tidak mungkin
membocorkan bab berikutnya.

## Saran gratis dan berbayar

Setiap paket membawa `output/serial/<profil>/saran-bab.md`:

| Bab | Kata | Tension | Keputusan | Alasan |
|---|---|---|---|---|
| 1 | 1.500 | 3 | gratis | Tiga bab pertama jadi contoh gratis. |
| 4 | 1.600 | 5 | berbayar | Jual satuan atau paket per arc setelah bab 3. |

Saran dihitung dari data yang penulis miliki sendiri: skor tension di
`bible/tension.md`, panjang bab, serta model monetisasi profil. Ini bahan
keputusan, bukan janji pendapatan.

Aturan per profil:

- `wattpad` (`undangan`): semua gratis. Wattpad tidak punya tombol kunci bab;
  uang lewat Paid Stories dan Creators Program yang bersifat undangan.
- `royalroad` (`donasi`): semua gratis. Dukungan lewat tautan PayPal atau
  Patreon tanpa potongan platform.
- `karyakarsa` (`satuan-paket`): bab 1 sampai 3 gratis, sisanya boleh dijual
  satuan atau paket per arc.
- `webnovel` (`premium`): semua gratis sampai 30 bab. Setelah itu premium mulai
  di bab dengan tension tertinggi, dan biaya koin dihitung per 200 kata. Bab
  premium pertama tidak bisa dipindah setelah ditetapkan, jadi jangan buru-buru.

Isi `bible/tension.md` agar alasannya kuat. Tanpa skor tension, saran hanya
memakai urutan bab dan mengatakannya.

## Apa yang dibutuhkan tiap platform

Angka di bawah diambil dari dokumentasi publik platform pada Desember 2026.
Tidak ada unggahan ke akun asli; antarmuka bisa berubah. Sumber ada di akhir
bagian.

### Wattpad

- Deskripsi maksimal 2.000 karakter, tanpa tautan eksternal.
- Maksimal 25 tag, tiap tag 2 sampai 128 karakter, tanpa spasi, titik, atau
  tanda hubung.
- Maksimal 200 bagian (part) per cerita. Judul bagian dan judul Seri maksimal
  80 karakter.
- Tidak ada kunci bab. Paid Stories dan Creators Program hanya lewat undangan.

### Karyakarsa

- Satu Seri berisi banyak Karya, satu bab per karya.
- Tiap karya dipilih: gratis, satuan, paket, atau satuan dan paket sekaligus.
  Harga ditentukan kreator.
- Banner disarankan rasio 1:1. Berkas maksimal 128 MB. Ada flag Konten Dewasa.
- Tidak ada batas karakter sinopsis yang dipublikasikan.

### WebNovel

- Bab premium minimal 1.000 kata. Biaya koin dihitung per penanda 200 kata, jadi
  bab 1.200 kata sekitar 7 koin. Panduan editor menyarankan 1.500 sampai 2.000
  kata per bab.
- Bab bisa disaring editor mulai 4.000 kata terbit. Lamaran kontrak butuh 12.000
  kata terbit.
- Bab premium pertama ditetapkan sekali. Ada Fast Pass dan Privilege.
- Tidak ada batas karakter sinopsis yang dipublikasikan; praktik aman 100 sampai
  200 kata.

### RoyalRoad

- Isi bab minimal 500 karakter, saran di bawah 10.000 kata, 2.000 kata titik
  henti yang nyaman.
- Sinopsis minimal 50 karakter, tanpa tautan. Genre maksimal 4, tag bebas.
- Tinjauan manual 12 sampai 24 jam. Tag AI-Assisted atau AI-Generated wajib bila
  relevan.
- Tidak ada bab berbayar; donasi lewat PayPal atau Patreon tanpa potongan.

Sumber: support.wattpad.com (artikel deskripsi, tag, batas bagian, Series FAQ,
Paid Stories), help.karyakarsa.com (Menu Karya), inkstone.webnovel.com (panduan
kontrak dan premium), royalroad.com/support/knowledgebase/83 dan 84.

## Menimpa paket lama

Tanpa `--force`, paket yang isinya berbeda tidak ditimpa. Dengan `--force`,
berkas lama dipindah ke `output/serial/_lama/<cap>/<profil>/` lebih dulu, lalu
berkas baru ditulis. Isi lama tetap utuh dan bisa dibuka kembali. Aturan yang
sama berlaku untuk `output/sinopsis/`.

## Tempel ke platform

Langkah di bawah adalah alur umum. Antarmuka platform berubah dari waktu ke
waktu, jadi periksa kolomnya di akun sendiri sebelum menekan terbit.

### Wattpad

1. Buka karya, lalu pilih tombol tambah bagian.
2. Tempel judul dari `index.json` ke kolom judul. Maksimal 80 karakter.
3. Buka `output/serial/wattpad/bab-03.html` di peramban, pilih semua isi, lalu
   salin.
4. Tempel ke kolom cerita. Periksa pemisah adegan tetap muncul.
5. Simpan sebagai draf, baca ulang, lalu terbitkan.

### Karyakarsa

1. Buka editor karya dan pilih bab baru.
2. Tempel judul dari `index.json`.
3. Tempel isi dari `bab-03.html` atau `bab-03.txt`.
4. Bila pemisah adegan hilang, tempel ulang memakai `bab-03.html`.
5. Tentukan gratis atau berbayar sesuai `saran-bab.md`.
6. Simpan draf dan periksa pratinjau di peramban ponsel.

### WebNovel

1. Buat bab baru di dashboard karya.
2. Isi kolom judul dari `index.json`.
3. Tempel `bab-03.txt` ke kolom isi.
4. Periksa baris kosong dan pemisah adegan di editor platform.
5. Simpan draf.

### RoyalRoad

1. Buat chapter baru.
2. Isi title dari `index.json`.
3. Tempel `bab-03.txt` atau `bab-03.html` ke editor. Sinopsis minimal 50
   karakter dan tanpa tautan.
4. Pilih mode editor teks bila HTML ikut terlihat sebagai markup.
5. Simpan draft dan periksa pratinjau.

## Status verifikasi

Yang sudah diperiksa di mesin pengembangan:

- paket Wattpad dan Karyakarsa dibuka di peramban dan tampil tanpa markup
  mentah;
- `index.json` cocok dengan `metrik()` pada berkas Markdown yang sama;
- menimpa paket menghasilkan folder `_lama/` dengan isi lama utuh;
- PDF A5 dibuat dengan font dan bahasa eksplisit;
- `sinopsis` memangkas blurb ke batas platform dan membuang tautan;
- `saran-bab.md` mengikuti model monetisasi tiap profil.

Batas dan aturan platform di atas berasal dari dokumentasi publik, bukan dari
unjuk rasa unggah ke akun asli. Langkah tempel belum diuji di akun Wattpad,
Karyakarsa, WebNovel, atau RoyalRoad. Perlakukan panduan ini sebagai titik awal
yang beralasan, bukan jaminan. Bila platform menolak tempelan, periksa dulu
format editor (teks atau kaya) dan batas judul di profil.

## Bila PDF gagal

PDF butuh `pandoc` dan mesin LaTeX (`xelatex`, `lualatex`, atau `tectonic`).
Saat gagal, perintah menyimpan log ke
`output/serial/<profil>/bab-NN.latex.log`. Log memuat perintah yang dijalankan
dan keluaran mesin LaTeX. Kirim isi log itu saat melaporkan masalah.

Kode keluar: `0` berhasil, `1` pandoc atau LaTeX gagal, `2` pandoc atau mesin
PDF tidak ditemukan.
