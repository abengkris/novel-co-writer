# Roadmap Produk: Novel Co-Writer 3.0

Roadmap ini mengganti asumsi "alat pengembang" dengan asumsi "produk untuk penulis".
Dokumen ini adalah acuan untuk v2.31 sampai 3.0. Pendamping teknis tetap
`docs/webui/roadmap.md` (riwayat pembangunan 2.14–2.30, tidak diubah) dan
`DESIGN.md` (bahasa visual).

Sumber: audit dari sisi penulis (prosa, editor, alur kerja), audit logika inti
(voice/fakta, draf AI, detect), dan audit pipeline penerbitan (EPUB/DOCX/PDF,
kit serial, analytics). Bukti lengkap ada di `docs/audit-validasi.md` dan
`docs/audit-keluaran.md`. Setiap temuan di bawah punya `berkas:baris` supaya bisa
diperiksa, bukan dipercaya.

## Tujuan

Novel Co-Writer dipakai tiap hari oleh penulis novel dan penulis serial di
Karyakarsa, Wattpad, WebNovel, RoyalRoad, dan penerbit indie, tanpa harus
memahami terminal.

Kriteria "siap produk" yang dipakai di seluruh roadmap:

1. Penulis baru bisa **menulis kalimat pertama dalam 10 menit** tanpa panduan.
2. **Tidak ada fitur yang mengklaim mengerjakan sesuatu yang tidak dikerjakan.**
3. Berkas keluaran **lolos alat inspeksi standar** (epubcheck) atau jelas menyatakan
   bahwa itu draf.
4. **Penulis memegang kendali**: tidak ada gerbang otomatis yang memblokir naskah
   karena statistik gaya.
5. Semua state tetap **berkas di folder proyek**; tidak ada database, tidak ada akun.

## Temuan audit yang mengubah prioritas

Beberapa temuan awal ternyata keliru atau sudah ditutup. Roadmap ini memakai
temuan yang terbukti, dan mencatat kesalahannya supaya tidak diulang.

| # | Kesimpulan awal | Fakta di kode | Akibat ke roadmap |
|---|---|---|---|
| A1 | "Draf AI bisa terpotong diam-diam ditulis sebagai utuh" | **Sudah ditutup di 2.30.0**: `content: null` dengan `finish_reason: length` jadi galat jelas, `--maks-token`, `--coba` (`writer.py:209-232, 372-396`) | Bukan agenda. Cukup dijaga F5.5 |
| A2 | "`serial` hilang dari versi terpasang" | `publishing.cmd_serial` **ada** (`publishing.py:442-532`) dan dipakai `novel.py:2125`. Yang hilang adalah profil platform | F3 fokus pada mutu keluaran, bukan menghidupkan ulang |
| A3 | "Em dash dan kurung dianggap galat fakta" | **Tidak benar**: keduanya di `cmd_voice` (`novel.py:450-455`), bukan `cmd_fakta`. Dan keduanya ikut memblokir `promote` (`novel.py:1845, 1742-1785`) | F1: turunkan `cmd_voice` ke saran |
| A4 | "Editor butuh target kata per bab" | Belum ada konsep target kata per bab di `novel.json` maupun `scenes/` | F2 menambah kontrak target kata |
| A5 | "Langkah 1 audit selesai dalam 1–2 minggu" | Termasuk migrasi data dan tes | F1 realistis 2 minggu |
| A6 | "Penulis serial terutama memakai HP" | Asumsi, bukan data | D1 diputuskan: laptop dan HP keduanya (K-3) |

## Yang dipertahankan (jangan dibongkar)

- State = berkas Markdown; proyek bisa dibuka di editor lain.
- Tulis atomik, hash `if_match`, snapshot berverifikasi sebelum aksi destruktif.
- Tanpa dependensi Python; `http.server`; token Bearer untuk host non-localhost.
- Panduan EYD/dialog Indonesia (`references/kbbi-eyd/`) sebagai aset lokal.
- Mode Fokus tiga tingkat dan uji geometri peramban yang menjaganya.

## Posisi yang ditolak (sengaja)

- **shadcn / React / Node**: menukar "langsung jalan" dengan toolchain build, dan
  membawa bahasa visual dashboard SaaS yang bertentangan dengan `DESIGN.md`.
- **Pangram `detect` sebagai fitur jual**: dokumentasinya sendiri menyatakan bahasa
  Indonesia belum didukung (`docs/detect.md:13`). Skor untuk prosa Indonesia adalah
  kredibilitas palsu.
- **Gerbang otomatis yang memblokir naskah**: penulis selalu bisa memakai
  `--force`, sehingga gerbang yang salah hanya melatih penulis mengabaikan gerbang.
- **Editor WYSIWYG**: sumber kebenaran tetap Markdown (K4 di roadmap lama).

## Aturan main antar-fase

- Satu fase = satu rilis minor yang bisa dipakai, bukan satu rangkaian commit panjang.
- Setiap fase punya **kriteria selesai** yang bisa diukur tes, bukan "terasa lebih baik".
- Setiap capaian memperbarui `CHANGELOG.md`, `README.md`, dan bagian terkait di
  `docs/`. Dokumentasi yang menjanjikan fitur belum ada dianggap cacat.
- Tes baru wajib: kompatibilitas data lama (proyek 2.30 harus tetap terbuka) dan
  tidak ada regresi pada `tests/test_novel.py`, `tests/test_webui.py`,
  `tests/test_vis_webui.py`, `tests/smoke.sh`.

## Konvensi kode dan bahasa (keputusan K-1)

Keputusan: **isian kode berbahasa Inggris, isian pengguna berbahasa penulis.**

| Lapisan | Bahasa | Keterangan |
|---|---|---|
| Nama fungsi, kelas, variabel, konstanta | Inggris | `cmd_check` boleh; `periksa_berkas` diganti `check_file` saat berkasnya disentuh |
| Komentar dan docstring | Inggris | Aturan berlaku untuk kode baru dan revisi, bukan berkas yang sedang ditinggal |
| `CHANGELOG.md`, pesan commit | Inggris | Mulai F1, `CHANGELOG` ditulis Inggris; sisa Indonesia dibiarkan sebagai riwayat |
| `README.md`, `docs/**`, `SKILL.md` | Indonesia dan Inggris | `README.md` untuk Indonesia, `README.en.md` untuk Inggris |
| Komentar `DESIGN.md`, `docs` | Sesuai audiens | Dokumen produk ditulis ringkas, istilah teknis dimulai bahasa Inggris |
| Pesan terminal, galat, saran | Ikuti bahasa proyek | Lihat K-2 |
| Istilah domain di pesan | Kamus | `masalah` = issue, `tinjau` = review, `bab` = chapter, `draf` = draft |
| Teks UI | Pengaturan bahasa UI | `id` atau `en`, awal `id` untuk pengguna lama |

Konvensi diterapkan sebagai **celah di tiap fase** (bukan satu fase ganti nama
besar). Setiap fase menerjemahkan nama internal dan pesan yang memang disentuh
pekerjaannya. Pada fase terakhir, enam sisa yang belum tersentuh dibersihkan
sekaligus, dibantu pemeriksa baru di `tests/test_bahasa.py` yang menolak nama
publik berbahasa Indonesia pada berkas yang sudah dinyatakan Inggris.

**Jangan diganti.** Nama yang terlihat pengguna tetap bahasa Indonesia karena
merupakan kontrak: perintah CLI (`check`, `build`, `promote`, `serial`), nama
kunci `novel.json`, `publishing.json`, `allowlist.txt`, header HTTP, endpoint
`/api/`, kelas CSS, id DOM, kunci `localStorage`, dan nama berkas proyek.
Mengganti nama itu memutus skrip penulis, template lama, dan uji yang ada,
tanpa menambah pengalaman baru bagi penulis.

**Keputusan pemilik (2026-12-12): dituntaskan, bukan per fase.** Seluruh nama
kode pindah ke bahasa Inggris — fungsi, kelas, variabel, konstanta, komentar,
docstring, dan pesan internal.

**Terminal tetap dua bahasa (K-2 berlaku).** `--lang` → `NOVEL_LANG` →
`novel.json.language` → bawaan. Bedanya: **bawaan menjadi `en`**, bukan `id`,
dan `novel init` menawarkan pilihan bahasa saat onboarding sehingga penulis
tidak perlu tahu flag untuk mendapat bahasa yang dia mau. `id` tetap ada dan
tetap lengkap; ia bukan lagi bawaan.

**Semua keluaran terminal lewat `t()`.** Ini syarat yang membuat dua bahasa itu
nyata, bukan klaim. Keadaan sekarang: `novel.py` 47 `t()` vs 157
`print`/`sys.exit`, `publishing.py` 25 vs 57, dan `writer.py`, `detect.py`,
`webui.py` **nol** `t()` — buktinya `NOVEL_LANG=en novel … write 1` tetap
mencetak bahasa Indonesia. Sasaran: tidak ada lagi teks terminal hardcoded;
setiap string punya kunci di `data/messages/{id,en}.json` (kini 311 kunci,
paritas penuh).

**Urutan wajib:** pindahkan string ke `t()` lebih dulu, baru balik bawaan ke
`en`. Membalik bawaan sebelum migrasi selesai menghasilkan keluaran campur
Inggris-Indonesia, yang lebih buruk daripada sekarang. Setelah migrasi selesai,
`tests/test_bahasa.py` diperluas (atau tes baru) untuk menolak `print`/`sys.exit`
berisi literal di berkas CLI, supaya "semua lewat `t()`" dijaga mesin, bukan
kebiasaan.

Satu-satunya pengecualian bahasa manusia yang tersisa: teks UI di dalam
aplikasi, yang mengikuti pilihan `id`/`en` dan dilayani katalog yang sama.

**Dokumen ikut Inggris** (mengalahkan tabel K-1 pada baris dokumen):
`README.md`, `docs/**`, dan `SKILL.md` ditulis Inggris, lalu `README.en.md`
dihapus setelah isinya diserap. Memelihara dua bahasa untuk dokumen yang sama
adalah beban yang tidak dibayar siapa pun.

**Nama kontrak dibekukan.** Perintah CLI, kunci `novel.json`/`publishing.json`/
`allowlist.txt`, path `/api/`, kelas CSS, id DOM, kunci `localStorage`, header
HTTP, dan nama berkas proyek tetap seperti sekarang. Pengguna mengetiknya dan
skrip serta template lama bergantung padanya; menerjemahkannya memutus hal yang
tidak diminta siapa pun. Ini pengecualian kedua, dan hanya ini.

Artinya F7.7 naik dari "dibersihkan saat disentuh" menjadi pekerjaan yang
memang harus selesai, dan `tests/test_bahasa.py` dijalankan untuk **seluruh**
berkas, bukan hanya yang bertanda.

Urutan yang disepakati:
1. Tandai `# language: en` per berkas **saat berkas itu disentuh**, bukan
   serentak; `writer.py` lebih dulu karena ia satu-satunya modul besar yang
   masih tanpa penanda.
2. Di `writer.py`: `panggil` → `complete`, `panggil_aman` → `complete_safe`.
   Nama yang benar untuk satu POST `/chat/completions` adalah `complete`,
   bukan `call` (ambigu dengan `__call__`) dan bukan `calling` (gerund).
3. Setiap rename wajib lewat `scripts/sync_skill.py`, karena `writer.py` ada
   dalam tiga salinan (akar, `skills/`, `.claude/skills/`) dan CI memeriksa
   ketiganya identik.
4. Pemanggil ikut diperbarui dalam commit yang sama: `webui.py`
   (`panggil_aman`, `stream_chat`) dan tes yang menyebut nama lama.
5. Terjemahan dokumen dikerjakan terakhir, setelah kode stabil, supaya
   dokumentasi tidak dua kali ditulis ulang.

**Skala awal (diukur 2.30.0):** sekitar 187 fungsi dan kelas, 156 `print()`,
55 `sys.exit`/`raise`, dan 56 flag CLI berbahasa Indonesia di lima berkas
Python. Ukuran ini alasan celah dipakai, bukan fase tersendiri.

## Keputusan K-2: bahasa pesan terminal

Pesan terminal mengikuti **bahasa penulis**, dengan urutan prioritas:

1. `--lang <kode>` bila diberikan.
2. Variabel lingkungan `NOVEL_LANG` bila diberikan.
3. `novel.json` → `language`.
4. `id` (bawaan, mempertahankan semua proyek lama dan uji 2.30).

Pesan disimpan sebagai kamus di `data/messages/<kode>.json`. Kunci kamus
bahasa Inggris dan tidak dipakai untuk menyocokkan teks, hanya indeks pesan.
Versi awal mengirim kamus `id` (pindahan dari f-string) dan `en`. Tes mengunci:
konfigurasi 2.30 tanpa `language` tetap mendapat pesan Indonesia identik dengan
sebelum perubahan.

## Keputusan K-3: target perangkat

Penulis memakai **laptop dan HP**, keduanya target resmi. Urutan F2:
ponsel lebih dulu, karena layar ponsel saat ini hanya bisa bernavigasi dan
mengetik. Desktop tidak dikorbankan: setiap perubahan ponsel wajib lulus 15 uji
geometri peramban desktop yang sudah ada. F3 (paket serial) sudah dijadwalkan
setelahnya, sehingga aturan konten per platform (panjang bab, pemisah adegan,
judul) diuji pada lebar 390 px sebelum dipakai penulis.

## Fase 1 — Jujur dan tidak merusak (v2.31.0)

Tujuan: menghapus klaim yang tidak didukung, menghentikan penjagaan yang salah,
dan membereskan kebersihan proyek. Ini prasyarat semua fase berikut; tanpa ini,
fitur baru hanya menambah permukaan yang tidak dipercaya.

| # | Pekerjaan | Berkas | Keputusan |
|---|---|---|---|
| 1.1 | `cmd_voice` tidak lagi memblokir. Statistik gaya (rata, sd, p30) pindah ke daftar "saran". Em dash, kurung, tag kapital, "saya di narasi" jadi **saran**, bukan galat. `promote` hanya menolak galat **fakta dan KBBI** | `novel.py:412-487, 1742-1785, 1845` | Penulis tetap melihat saran, dan tidak ada naskah sah yang ditolak otomatis |
| 1.2 | `detect` keluar dari daftar fitur publik. Perintah tetap ada sebagai alat eksperimen dengan peringatan wajib: "bahasa Indonesia belum didukung, skor tidak bermakna" | `detect.py`, `README.md`, `docs/commands.md`, `SKILL.md` | Berhenti menjual skor yang tidak berlaku |
| 1.3 | `init` berhenti menyalin `novel.py`, `publishing.py`, `detect.py`, `writer.py` ke proyek. `--vendored` tetap ada untuk pengguna yang butuh proyek mandiri | `novel.py:189-194` | Satu salinan kode, satu jalur pembaruan. Proyek lama tetap jalan karena `novel` dijalankan dari paket |
| 1.4 | `pisah_teks` mengenali dialog kutip tunggal `'…'` selain `"…"` dan `“…”` | `novel.py:503-511, 107-109` | Tidak ada lagi false positive gaya pada narasi yang salah pisah |
| 1.5 | Angka ribuan: kembalikan daftar angka **beserta konteks baris** supaya bisa diperiksa manusia. Tambah deteksi angka non-ribuan bila glosarium menuliskan bentuk yang sama | `novel.py:533-541` | "Fakta" yang dilaporkan bisa ditelusuri |
| 1.6 | Pengurutan bab satu sumber: `nomor_bab()` publik yang membuang sufiks, dipakai `berkas_bab`, `_nomor_bab`, `outline`, `context`. Deteksi celah nomor dan duplikat angka juga masuk sini | `novel.py:119-121, 1013-1015`; `publishing.py:284-287` | `bab-1.md` dan `bab-02-revisi.md` tidak lagi merusak urutan diam-diam |
| 1.7 | `cmd_package` tidak menimpa `output/materi-*.md` tanpa `--force`; `cmd_serial` menulis `bab-NN.<ext>` hanya bila berbeda atau pakai `--force` | `publishing.py:529, 565-566` | Tidak ada kehilangan suntingan diam-diam |
| 1.8 | Redaksi harga/paket `detect` di dokumentasi; `README.md` dicocokkan dengan isi nyata (termasuk `serial`, `promote`, `report`) | `README.md`, `docs/*` | Klaim = isi |
| 1.9 | Pesan terminal pindah ke kamus `data/messages/<lang>.json` (K-2). Kamus `id` dulu, `en` menyusul; `--lang` dan `NOVEL_LANG` dihormati | `novel.py`, `publishing.py`, `data/messages/` | Bahasa pesan mengikuti bahasa proyek tanpa mengubah keluaran proyek lama |
| 1.10 | Konvensi kode Inggris berlaku: setiap nama internal dan komentar yang **disentuh** 1.1 sampai 1.8 ikut diterjemahkan. `CHANGELOG` fase ini ditulis Inggris | berkas di kolom 1.1 sampai 1.8 | Model konvensi terlihat di rilis pertama, tanpa ganti nama besar |

**Kriteria selesai F1**

- Proyek yang dibuat `init` 2.31 **tidak** berisi `novel.py` atau `publishing.py`.
- Bab berisi em dash lolos `promote` tanpa `--force`.
- Dialog berkutip tunggal tidak lagi dihitung sebagai narasi (dibuktikan tes).
- `bab-10` datang setelah `bab-9` pada seluruh perintah; celah `bab-03` dilaporkan.
- `grep` dokumentasi tidak menemukan klaim "deteksi AI" atau "kontinuitas ketat"
  yang tidak didukung.
- Proyek 2.30 tanpa `language` mendapat pesan terminal Indonesia yang sama
  persis dengan sebelum perubahan (dikunci tes).
- `NOVEL_LANG=en novel check` mengeluarkan pesan Inggris pada sampel uji.
- Tidak ada nama fungsi publik baru berbahasa Indonesia di berkas yang disentuh.
- Seluruh tes lama hijau.

Ukuran: S–M. Risiko: **breaking untuk proyek lama** yang memakai
`promote` sebagai gerbang gaya. Dicatat di `CHANGELOG`, dengan `--strict-voice`
untuk pengguna yang memang ingin perilaku lama.

## Fase 2 — Editor yang bisa ditinggali (v2.32.0)

Tujuan: penulis menulis satu sesi penuh di Web UI tanpa perlu terminal dan tanpa
keinginan membuka aplikasi lain.

| # | Pekerjaan | Berkas | Keputusan |
|---|---|---|---|
| 2.1 | Toolbar format minimal: **tebal**, *miring*, "kutip", `⁂` adegan, tautan. Tombol membungkus seleksi; riwayat undo browser dipertahankan | `webui_assets/index.html` | Menulis tanpa hafal sintaks Markdown, dan tetap tanpa WYSIWYG |
| 2.2 | Penghitung kata hidup di toolbar editor: kata bab ini / target. Kilasan per bab di pohon berkas (sekali muat, tidak memantau terus) | `webui.py` (`/api/project`), `index.html` | Target kata disimpan di `novel.json`, bukan `scenes/`, supaya ikut snapshot proyek |
| 2.3 | Panel bibel samping: daftar kartu tokoh/tempat/istilah dari `bible/` sebagai daftar yang bisa dibuka tanpa meninggalkan editor | `webui.py`, `index.html` | Berhenti berpindah halaman untuk melihat "siapa itu Raka" |
| 2.4 | Typewriter scrolling di Mode Fokus: baris aktif tetap di sepertiga atas, bukan tengah (lebih nyaman untuk mengetik panjang) | `index.html` (kelas fokus) | Fitur iA Writer yang paling sering disebut penulis, tanpa animasi |
| 2.5 | Batas ukuran teks: peringatan lembut di atas ~60.000 kata per bab dan saran memecah | `webui.py` | Menyiapkan 2.6 tanpa mengejutkan penulis |
| 2.6 | Editor berbasis segmentasi: bila `textarea` terasa berat, ganti dengan editor yang memuat berkas per adegan (paragraf dipisah `⁂`) tanpa mengubah format simpan | `index.html`, `webui.py` | **Hanya dikerjakan bila diukur** (2.5), bukan diasumsikan |
| 2.7 | Ponsel dulu (K-3): toolbar format ringkas di bar atas editor ponsel, hitungan kata di bar bawah, tombol ≥ 44 px, tanpa gulir horizontal baru | `index.html` | Penulis menulis bab penuh di HP tanpa mendekatkan layar ke keyboard |
| 2.8 | Pemeriksa bahasa kode: `tests/test_bahasa.py` menolak nama publik berbahasa Indonesia pada berkas yang ditandai Inggris, dan daftar izin untuk kontrak | `tests/test_bahasa.py` | Konvensi terjaga mesin, bukan kebiasaan |

Selesai: 2.1 (toolbar format), 2.2 (hitungan kata dan `target_kata`), 2.3
(panel bibel), 2.4 (typewriter scrolling), 2.5 (peringatan bab panjang), 2.6
(editor per bagian, setelah diukur), 2.7 (editor ponsel), 2.8 (pemeriksa bahasa
kode). F2 selesai di 2.32.0.

**Kriteria selesai F2**

- Uji peramban: toolbar menghasilkan Markdown yang benar untuk seleksi di dalam
  dan di luar kata; undo mengembalikan satu langkah.
- Penghitung kata cocok dengan `metrik()` CLI untuk berkas yang sama.
- Panel bibel terbuka < 200 ms untuk proyek 200 berkas.
- Typewriter scrolling tidak menggeser overlay fokus relatif terhadap teks.
  Diukur dengan uji geometri yang sudah ada.
- Ponsel: semua tombol baru ≥ 44 px; tidak ada gulir horizontal baru.
- Uji peramban ponsel 390 px: bab penuh bisa ditulis dengan toolbar, hitungan
  kata, dan simpan tanpa kehilangan fokus editor.
- Uji geometri desktop yang lama tetap lulus (desktop tidak dikorbankan).
- `tests/test_bahasa.py` menolak nama fungsi contoh berbahasa Indonesia.

Ukuran: M–L. Risiko: overlay fokus adalah bagian paling rapuh. 2.4 dan 2.6 wajib
lulus pemeriksaan geometri (seluruh uji peramban, 27 tes) sebelum dirilis. 2.7
dikerjakan lebih dulu dari 2.4 sesuai K-3.

## Fase 3 — Keluar untuk platform serial (v2.33.0)

Tujuan: satu perintah menghasilkan paket yang benar-benar siap tempel ke Wattpad,
Karyakarsa, WebNovel, RoyalRoad. Ini fase yang paling mengubah posisi pasar.

| # | Pekerjaan | Berkas | Keputusan |
|---|---|---|---|
| 3.1 | `serial` menghasilkan **paket per platform** di `output/serial/<profil>/`: `bab-NN.md` bersih, `bab-NN.html` tanpa `<head>`, `bab-NN.txt` polos untuk tempel, `index.json` berisi judul bab, jumlah kata, perkiraan waktu baca | `publishing.py:442-532` | Menempel, bukan membuka berkas lalu menyalin dari browser |
| 3.2 | Profil bawaan yang disertakan: `wattpad.json`, `karyakarsa.json`, `webnovel.json`, `royalroad.json`. Isi: pemisah adegan, format judul, panjang ideal, catatan tempel | `templates/serial/*.json` | Profil bukan lagi dua kunci tanpa isi |
| 3.3 | Pemeriksaan per platform: batas karakter judul, jumlah bab terbit vs draf, peringatan bila satu bab > 5.000 kata (Wattpad nyaman ~1.500–2.500) | `publishing.py`, `novel.py` | Penulis tidak menemukan masalahnya di platform |
| 3.4 | Draf cadangan sebelum menimpa paket serial: paket lama dipindah ke `output/serial/_lama/<cap>` | `publishing.py` | Menimpa tidak lagi menghapus suntingan siap tayang |
| 3.5 | `--format pdf`: font dan bahasa eksplisit, pemisah adegan tidak hilang, log LaTeX disimpan ke `output/serial/bab-NN.latex.log` saat gagal | `publishing.py:490-512` | Kegagalan bisa didiagnosis penulis |
| 3.6 | Dokumentasi "tempel ke platform" per platform, termasuk batas karakter judul, deskripsi, tag, serta model monetisasi | `docs/serial.md` (baru) | Onboarding nyata, disusun dari dokumentasi publik platform |
| 3.7 | `sinopsis` menulis blurb publik per platform: dipangkas ke batas karakter, tanpa tautan, plus pancingan per bab dari kalimat penutup bab itu | `publishing.py`, `templates/serial/*.json` | Sinopsis siap tempel tanpa mengarang premis atau membocorkan bab berikutnya |
| 3.8 | `saran-bab.md` di tiap paket: keputusan gratis atau berbayar dari skor tension, panjang bab, serta model monetisasi platform | `publishing.py` | Penulis tahu bab mana yang dikunci, lengkap dengan alasan yang bisa diperiksa |

**Kriteria selesai F3**

- Paket Wattpad dan Karyakarsa dibuka di peramban: tidak ada markup mentah.
- `index.json` cocok dengan jumlah kata `metrik()`.
- Uji: menimpa paket lama menghasilkan folder `_lama/`, isi lama utuh.
- Panduan tempel memuat batas dan langkah dari dokumentasi publik platform. Unggahan ke akun asli belum diuji (keputusan 2026-12-06: tidak memakai akun asli).

Selesai: 3.1 (paket per profil), 3.2 (empat profil bawaan), 3.3 (pemeriksaan
judul dan panjang), 3.4 (cadangan `_lama/`), 3.5 (PDF font dan log LaTeX), 3.6
(panduan tempel dari dokumentasi publik platform), 3.7 (sinopsis publik dan
pancingan per bab), 3.8 (saran gratis atau berbayar). Fase ini tetap berstatus
jalan karena unggahan ke akun platform belum pernah dijalankan; antarmuka
platform bisa berubah dan panduan perlu diperiksa ulang saat itu terjadi.

Ukuran: M. Risiko: platform mengubah aturannya. Profil harus berupa data, bukan kode.

## Fase 4 — Buku yang lolos editor (v2.34.0)

Tujuan: EPUB yang diterima toko buku dan editor, DOCX yang rapi, PDF cetak yang
lolos KDP/IngramSpark.

| # | Pekerjaan | Berkas | Keputusan |
|---|---|---|---|
| 4.1 | EPUB per bab: `susun_isi` menghasilkan daftar berkas (depan, tiap bab, belakang); pandoc dijalankan `--split-level=1`. Navigasi per berkas | `publishing.py:306-320`; `novel.py:298-341` | Bab bukan lagi h1 di satu berkas raksasa |
| 4.2 | `tambah_metadata_epub` berbasis parser OPF (bukan pencocokan string `"  </metadata>"`). Galat keras bila penyisipan gagal | `publishing.py:418-439` | ISBN/penerbit tidak lagi hilang diam-diam |
| 4.3 | `build` menjalankan `validate` otomatis bila `epubcheck` ada; EPUB yang gagal tidak ditandai selesai | `novel.py:278-346` | Tidak ada EPUB cacat yang "berhasil" |
| 4.4 | Sampul: tolak format selain JPEG/PNG dengan pesan yang jelas; periksa ukuran minimum; gambar di dalam bab divalidasi keberadaannya | `publishing.py:369-393`, `novel.py:336` | Tidak ada gambar rusak terkirim |
| 4.5 | CSS EPUB untuk bahasa Indonesia: `text-align: justify` diganti `hyphens` bila mesin mendukung, atau rata kiri; pemisah adegan tetap | `templates/assets/epub.css` | Tidak ada celah antarkata di Kindle/iBooks |
| 4.6 | PDF cetak: tanda potong, guter, `openright` default, widow/orphan penalty, running head sederhana, log LaTeX tersimpan | `publishing.py:680-730` | Lolos syarat file cetak, atau dinyatakan "PDF baca" |

**Kriteria selesai F4**

- `epubcheck` 0 galat pada proyek demo dan proyek uji 20 bab.
- Daftar isi EPUB menampilkan setiap bab sebagai entri terpisah.
- ISBN dan penerbit muncul di OPF EPUB hasil uji.
- PDF cetak uji lolos pemeriksaan KDP (subset) dan teks Indonesia tidak
  memunculkan karakter kosong.

Ukuran: M–L. Risiko: EPUB per bab menyentuh build dan tes build. Kerjakan
sebagai commit tersendiri yang mudah dibalik, dengan tes epubcheck di CI bila
tersedia, atau simpan snapshot keluaran yang diperiksa manual.

## Fase 5 — AI yang benar-benar membantu (v2.35.0)

Tujuan: AI menjadi alat menulis, bukan generator bab. Tiga asisten sempit,
dengan potongan konteks yang bisa diaudit dan tombol terima/tolak per paragraf.

| # | Pekerjaan | Berkas | Keputusan |
|---|---|---|---|
| 5.1 | `write --pembuka`: lima pilihan pembuka ≤ 120 kata dari `scenes/` + bibel | `writer.py`, `novel.py` | Membantu blokir terbesar penulis serial: halaman pertama |
| 5.2 | `write --beat`: tujuh beat adegan dari `scenes/bab-NN.md`, dibagi per seperempat adegan | `writer.py` | Mengubah papan rencana menjadi teks |
| 5.3 | `write --lanjut`: menyambung 300 kata dari kalimat terakhir editor | `writer.py`, `webui.py` | Alur yang paling sering dipakai ChatGPT |
| 5.4 | Potongan konteks **terlihat**: `--dry-run` mencetak setiap bagian konteks beserta berapa kata dipotong, bukan menyisipkan "(dipotong)" diam-diam | `novel.py:1874-1888, 2065`; `writer.py:356-359` | Penulis tahu apa yang dibaca model |
| 5.5 | Cek `finish_reason` di semua jalur, termasuk sukses: bila `length`, draf **tidak** ditulis dan saran menurunkan `--target` | `writer.py:364-396` | Tidak ada draf terpotong yang tampak lengkap |
| 5.6 | Tombol "Sisipkan" per paragraf hasil AI di Web UI; tidak pernah menimpa naskah langsung | `index.html`, `webui.py` | Kontrol penuh, sesuai prinsip pemutus akhir |
| 5.7 | Harga diperkirakan dari jumlah token aktual (bukan `kata × 1,4`); tokenizer opsional, bila tidak ada tampilkan rentang | `writer.py:371, 376-377` | Anggaran bisa dipercaya |

**Kriteria selesai F5**

- Draf AI 3.000 kata di model 4k token menghasilkan galat jelas, bukan berkas separuh.
- `--dry-run` menunjukkan setiap bagian konteks dan jumlah kata yang dibuang.
- Hasil AI tidak pernah masuk `chapters/` tanpa aksi penulis.
- Uji: `--lanjut` menyambung kalimat terakhir persis, tanpa pengulangan kata kunci.

Ukuran: M–L. Risiko biaya model. Semua asisten harus gagal murah saat tanpa kunci.

## Fase 6 — Onboarding untuk penulis non-teknis (v2.36.0)

Tujuan: penulis baru tidak pernah melihat terminal.

| # | Pekerjaan | Berkas | Keputusan |
|---|---|---|---|
| 6.1 | `novel ini` interaktif: judul, penulis, genre, target kata per bab, lalu proyek siap dengan **satu** bab kosong dan `scenes/bab-01.md` terisi tiga pertanyaan (siapa, ingin apa, apa yang menghalangi) | `novel.py:141-201` | Dinding 15 berkas templat diganti satu pintu |
| 6.2 | Halaman "Mulai" di Web UI bila proyek kosong: tiga langkah, tombol isi premis yang menulis `scenes/bab-01.md` | `index.html`, `webui.py` | Bab pertama tanpa terminal dan tanpa membaca dokumentasi |
| 6.3 | Paket satu klik: installer yang membawa pandoc (Windows/macOS). Bila berat, skrip `install.sh`/`.ps1` yang memverifikasi dan memasang pandoc | `install.sh` (ada), baru `install.ps1` | Tidak lagi "pasang pandoc dulu" |
| 6.4 | Proyek contoh yang bisa dibuka penuh di Web UI (`novel contoh`), bukan folder `examples/` untuk pengembang | `novel.py` | Belajar dengan memutar, bukan membaca |

**Kriteria selesai F6**

- Uji manual dengan lima penulis yang tidak pernah melihat repo: setiap orang
  menghasilkan bab pertama dalam < 10 menit.
- `novel ini` pada folder kosong menghasilkan proyek yang lolos `doctor` dan `build`.
- Windows: `install.ps1` berhasil pada mesin bersih (uji di VM).

Ukuran: M. Risiko installer. Pastikan tidak menambah dependensi Python.

## Fase 7 — Internasionalisasi dan pembersihan bahasa (v3.0.0)

Tujuan: penulis di luar Indonesia, dan kode yang konsisten berbahasa Inggris.
Prasyarat: F1–F6 sudah stabil.

| # | Pekerjaan | Berkas | Keputusan |
|---|---|---|---|
| 7.1 | Pisahkan aturan ejaan/gaya dari kode: `data/lexicon/<lang>.json` dan `data/style/<lang>.json`; bahasa dari `novel.json` | `novel.py:58-74, 459-470` | KBBI/EYD tidak lagi hardcode |
| 7.2 | Bahasa UI: `id` dan `en` dari kamus JSON sekecil mungkin, tanpa bundel i18n | `index.html` | Antarmuka tidak lagi hanya Indonesia untuk UI |
| 7.3 | Panduan dialog per bahasa (kutip tunggal di Inggris, tanda pisah di Prancis/Spanyol, `«»` di Prancis) | `references/`, `publishing.py` | Keluaran tidak mengubah tanda baca penulis |
| 7.4 | "Fakta" per bahasa: angka, tanggal, format nama | `novel.py` | Prosa Inggris tidak ditandai salah ejaan Indonesia |
| 7.5 | Profil serial bahasa Inggris (RoyalRoad, Wattpad EN) | `templates/serial/` | Memenuhi target pasar global |
| 7.6 | Kamus pesan terminal `id` dan `en` lengkap untuk semua perintah (K-2) | `data/messages/` | Pesan mengikuti bahasa proyek pada seluruh perintah |
| 7.7 | Bersihkan sisa kode berbahasa Indonesia yang belum tersentuh fase lain (nama fungsi, komentar, docstring). Aktifkan `tests/test_bahasa.py` untuk seluruh berkas | `novel.py`, `publishing.py`, `webui.py`, `writer.py`, `detect.py` | Nama publik yang terlihat pengguna tetap, sisanya Inggris |

**Kriteria selesai F7**

- Proyek `--lang en` tidak menjalankan aturan Indonesia; tes dengan prosa Inggris.
- Web UI tampil Inggris tanpa teks Indonesia tersisa (uji pemindaian string).
- `NOVEL_LANG=en` menghasilkan pesan terminal Inggris pada lima perintah uji.
- `tests/test_bahasa.py`: tidak ada nama fungsi atau kelas publik berbahasa
  Indonesia di berkas yang sudah dibersihkan.
- Nama kontrak (perintah CLI, kunci JSON, id DOM, endpoint) tidak berubah; uji
  `smoke.sh` dan seluruh uji lama tetap hijau.

Ukuran: L. Risiko paling besar, jadi jangan dimulai sebelum enam fase lain stabil.

## Di luar cakupan (untuk sekarang)

- Database, akun, sinkronisasi cloud, kolaborasi realtime.
- Aplikasi ponsel native.
- WYSIWYG.
- Penerbitan langsung ke platform lewat API (tidak ada API publik yang stabil).

## Urutan dan titik keputusan

```
F1 Jujur ──► F2 Editor ──► F3 Paket serial ──► F4 EPUB/PDF ──► F5 AI ──► F6 Onboarding ──► F7 i18n + bahasa kode
   (wajib)       (wajib)         (pasar)            (pasar)        (nilai)    (pertumbuhan)    (global)
```

**Titik keputusan D1 (diputuskan 2026-12-05): laptop dan HP, keduanya.**
Urutan F2: ponsel dulu, desktop tetap utuh (lihat K-3). Setiap perubahan ponsel
wajib lulus uji geometri desktop yang ada.

**Titik keputusan D2 (sebelum F3):** satu platform dulu atau empat sekaligus?
Saran: Karyakarsa dan Wattpad bersamaan (pasar Indonesia), WebNovel/RoyalRoad
di rilis berikut setelah formatnya terbukti.

**Titik keputusan D3 (sebelum F5):** apakah AI masuk rilis gratis atau perlu
kunci yang dipasang pengguna. Saran saat ini: tanpa kunci, asisten AI **tidak
tampil sama sekali** di UI, bukan tampil lalu gagal.

## Status

| Fase | Versi target | Status | Mitra |
|---|---|---|---|
| F1 — Jujur dan tidak merusak | 2.31.0 | selesai | — |
| F2 — Editor yang bisa ditinggali | 2.32.0 | selesai | — |
| F3 — Keluar untuk platform serial | 2.33.0 | jalan | — |
| F4 — Buku yang lolos editor | 2.34.0 | belum | — |
| F5 — AI yang benar-benar membantu | 2.35.0 | belum | — |
| F6 — Onboarding untuk penulis non-teknis | 2.36.0 | belum | — |
| F7 — Internasionalisasi dan pembersihan bahasa | 3.0.0 | belum | — |

Status diperbarui di tabel ini setiap fase dimulai dan selesai. Kolom "Mitra"
adalah penulis yang ikut menguji fase itu di proyek nyata; kosong berarti
"belum ada yang menguji di luar repo", dan itu jujur, bukan tanda selesai.
