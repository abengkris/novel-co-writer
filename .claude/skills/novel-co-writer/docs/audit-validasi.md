# Audit: validasi naskah mengukur hal yang salah

> Dokumen temuan untuk Fase 1 (`docs/roadmap.md`, butir 1.1 dan 1.4). Angka di
> bawah dihasilkan dari kode 2.30.0 dan dari `examples/demo-novel`, bukan
> perkiraan. Perintah pengukuran dicantumkan supaya bisa diulang.

## Ringkasan

`cmd_voice` (`novel.py:412-487`) memberi label "gagal" pada statistik ritme
kalimat, em dash, tanda kurung, tag dialog kapital, dan kata "saya" di narasi.
Semua label itu ikut menolak `promote` (`novel.py:1845`). Padahal:

- Tidak satu pun dari label itu membedakan prosa yang bagus dari yang buruk.
- Sebagian aturannya **salah** untuk kasus yang lazim di Indonesia.
- Ambangnya memakai statistik yang **tidak bisa dicapai** penulis normal.

## Bukti 1: statistik ritme memblokir ritme yang disengaja

Ambang bawaan: rata-rata 8,5 sampai 13,5 kata per kalimat, stdev minimal 5,0
(`publishing.py:254-261`).

| Teks | Rata | Stdev | Lolos? |
|---|---|---|---|
| `examples/demo-novel/chapters/bab-01.md` (narasi) | 10,1 | 5,6 | ya, tipis |

Stdev 5,6 hanya sedikit di atas batas 5,0. Adegan aksi bernada pendek dan
seragam, yang wajar dikejar penulis, akan jatuh di bawahnya. Sebaliknya, draf
mesin dengan panjang kalimat acak akan melaluinya dengan mudah. Angka ini
mengukur **variasi**, bukan mutu, dan variasi yang seragam justru sah.

Ukuran itu juga rapuh: `narasi()` (`novel.py:102-105`) hanya memisahkan kutip
lurus `"…"` dan lengkung `“…”`. Pemisah kata `kalimat()` (`novel.py:111-117`)
memecah pada spasi setelah tanda akhir. Satu kutip yang tidak berpasangan atau
satu format dialog yang tidak dikenal menggeser angka rata-rata, stdev, dan
persentase tanpa satu pun pesan.

## Bukti 2: tag dialog kapital

`TAG_KAPITAL` (`novel.py:72-74`) menandai kutip penutup yang diikuti kata
berhuruf kapital: `Jawab`, `Ucap`, `Kata`, `Tanya`, `Sahut`, `Bisik`, `Teriak`,
`Ujarnya`, `Jawabnya`, `Tanyanya`.

Pola ini berlaku bila tag dialog dimulai dengan huruf kecil setelah **koma**
di dalam kutip (`"Saya pulang," kata ibumu.`). Tetapi bila kalimat di dalam
kutip sudah selesai dengan tanda tanya, seru, atau elipsis, tag itu **memulai
kalimat baru** dan huruf kapitalnya benar:

```
"Kamu kembali?" Tanya ibumu kemarin.
```

Pola yang hanya membaca tanda kutip terus memperlakukan baris ini sebagai
kesalahan, dan `promote` menolaknya. Penulis yang mengikuti kaidah justru
dihukum. Perbaikannya: periksa karakter sebelum kutip penutup. Bila itu `.`,
`?`, `!`, atau `…`, kapital di tag adalah benar.

Harap diuji dengan begitu, karena tata bahasa ini bukan sekadar gaya.

## Bukti 3: "saya" di narasi

`novel.py:447-449` menolak `\bsaya\b` di narasi. Kata itu sah di catatan harian,
surat, lagu, mantra, papan nama, atau teks di dalam cerita yang tidak memakai
tanda kutip. Pisah teks juga sempit: `pisah_teks` (`novel.py:503-511`) hanya
mengenali kutip lurus dan lengkung ganda, sehingga dialog berkutip tunggal
(`'Aku pulang,' katanya.`) dianggap narasi. Kombinasi keduanya menghasilkan
galat palsu pada naskah yang rapi.

## Bukti 4: em dash dan kurung

Keduanya sah dalam prosa Indonesia maupun terjemahan. Melarangnya sebagai
"gagal" memaksa penulis memilih antara gaya dan alat. Sebagai saran, keduanya
berguna. Sebagai gerbang, keduanya hanya mengajarkan `--force`.

## Bukti 5: daftar ejaan ditulis tangan, dan salah di dua arah

Daftar yang berlaku: `DI_LEKAT` dan `EYD_LEKAT` (`novel.py:58-70`), digabung
`data/kbbi-wordlist.json` sebanyak 32 entri. Daftar hitam tulisan tangan selalu
menghasilkan dua jenis salah sekaligus:

1. **Lewat**: kata salah yang tidak terdaftar, misalnya varian yang jarang.
2. **Merugikan**: kata benar yang ikut terdaftar, misalnya `kantung` (valid
   untuk benda kain) ada di `EYD_LEKAT`.

Solusi jangka panjang ada di F7 (`data/lexicon/<lang>.json`). Mulai sekarang
alat harus menyebut dirinya **daftar singkat salah ketik umum**, bukan pemeriksa
EYD, dan dokumentasi harus berhenti menjanjikan cakupan.

## Bukti 6: kartu suara bawaan tidak mandiri

`templates/bible/voice-penulis.md` meminta penulis mengisi sendiri "Kata per
kalimat: [angka]" dan "Stdev: [angka]". Penulis tidak tahu angka wajar, dan
hanya ada satu contoh proyek untuk dibandingkan. Ditambah ambang yang memakai
statistik yang sama, penulis tidak punya cara memutuskan apakah menulis dengan
"baik" menurut alat ini.

## Kesimpulan dan perubahan yang diminta

1. `cmd_voice` mengembalikan saran dan galat secara terpisah. `periksa_berkas`
   hanya membawa galat ke `masalah`. Em dash, kurung, kapital, dan "saya" di
   narasi pindah ke saran.
2. `TAG_KAPITAL` diperbaiki: kapital setelah tanda tanya, seru, atau elipsis
   adalah benar.
3. `pisah_teks` mengenali kutip tunggal.
4. Statistik ritme tetap dihitung dan ditampilkan sebagai catatan, bukan gerbang.
5. Dokumentasi menyebut daftar ejaan sebagai "salah ketik umum".

Perubahan ini bagian dari F1.1 dan F1.4 di `docs/roadmap.md`.
