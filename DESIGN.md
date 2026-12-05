---
version: alpha
name: Novel Co-Writer
description: Meja kerja menulis novel. Kertas yang tenang, satu aksen, tanpa ornamen. Minimalis, premium, dan tidak mengganggu selama berjam-jam menulis.
---

# Novel Co-Writer

## Overview

Novel Co-Writer adalah meja kerja untuk menulis novel. Bukan aplikasi produktivitas, bukan dashboard, bukan editor dokumen umum. Satu tugas: **menulis dengan nyaman selama berjam-jam, lalu memeriksa, lalu menerbitkan.**

Kesan yang dituju: **tenang, presisi, dan mahal.** Mahal di sini bukan berarti emas, gradasi, atau bayangan tebal. Mahal berarti sadar akan detail: huruf naskah dipilih dengan sengaja, ruang kosong tidak diperkecil, garis tipis dan konsisten, gerak cepat dan tidak berlebihan. Seperti buku berharga yang sampulnya polos.

Prinsipnya:

1. **Naskah adalah satu-satunya bintang.** Semua elemen yang bukan naskah harus lebih kecil, lebih samar, dan lebih diam. Kalau naskah dan panel tampak sama penting, desainnya gagal.
2. **Satu tugas per layar.** Satu tombol utama, satu status, satu aksen.
3. **Setiap elemen harus membayar dirinya sendiri.** Kalau elemen tidak membantu menulis, memeriksa, atau menerbitkan, elemen itu tidak ada. Bukan disembunyikan di tempat lain, tapi tidak dibuat.
4. **Kualitas di detail yang tak terlihat.** Spasi konsisten, angka tabular, fokus keyboard yang jelas, tidak ada teks loncat saat memuat.
5. **Keheningan.** Tidak ada notifikasi, gamifikasi, warna status, atau badge. Status ada di tempat di mana pengguna membutuhkannya, tidak lebih.

Audiens: penulis novel Indonesia yang menulis 1.000–3.000 kata per sesi, sering di laptop, kadang di ponsel untuk membaca ulang.

### Status implementasi

DESIGN.md adalah acuan. UI (`webui_assets/index.html`) menyusul di commit terpisah. Bedakan dua hal:

- **Sudah ada di UI:** tiga kolom, sidebar berkas, editor + pratinjau, panel lima tab, palet perintah, job drawer, bar bawah ponsel, tema terang/gelap, pengaturan ukuran naskah.
- **Sudah ada di UI:** tiga kolom, sidebar berkas, editor + pratinjau, panel lima tab, palet perintah, job drawer, bar bawah ponsel, tema terang/gelap, pengaturan ukuran naskah, **Mode Fokus tiga tingkat** (kalimat, paragraf, seluruh layar; `Ctrl/Cmd+Shift+F`, `Esc` untuk keluar), dan **toast** sebagai pengganti footer status.
- **Dijadwalkan (belum ada):** pemindahan tab Riwayat ke menu `⋯` sehingga tab tinggal empat, dan pemisahan tombol tema dari menu ke palet saja. Sampai itu dikerjakan, dokumen ini mendahului UI untuk bagian yang disebut.

## Colors

Palet netral hangat dan satu aksen. Tujuannya: kertas tetap bersih tanpa pelangi di sekelilingnya. Mode terang dan gelap memakai nama token yang sama; hanya nilainya yang berubah.

```yaml
colors:
  primary: "#3f5d4b"
  on-primary: "#fffdf8"
  secondary: "#5b5852"
  tertiary: "#8c3b2e"
  neutral: "#f7f4ee"
  surface:
    page: "#f7f4ee"
    paper: "#ffffff"
    panel: "#fffdf8"
  on-surface:
    default: "#22201d"
    muted: "#4f4a43"
    faint: "#6f6960"
  outline: "#e2dbcd"
  selection: "#f3ead6"
  light:
    surface:
      page: "#f7f4ee"
      paper: "#ffffff"
      panel: "#fffdf8"
    on-surface:
      default: "#22201d"
      muted: "#4f4a43"
      faint: "#6f6960"
    outline: "#e2dbcd"
    selection: "#f3ead6"
    fokus-redup: "rgba(34,32,29,.26)"
  dark:
    primary: "#9dbfa5"
    tertiary: "#e39c8a"
    surface:
      page: "#1b1a18"
      paper: "#201e1c"
      panel: "#232120"
    on-surface:
      default: "#f0eadd"
      muted: "#cfc8b8"
      faint: "#a39b8c"
    outline: "#4a453d"
    selection: "#322f29"
    fokus-redup: "rgba(240,234,221,.30)"
```

- **Primary (Hijau Dalam, `#3F5D4B`):** satu-satunya warna interaksi. Hanya untuk tombol utama, tab aktif, garis kiri item aktif, dan fokus. Jangan pakai warna lain untuk aksi. Nama token berbahasa Inggris; copy-nya tetap Indonesia.
- **On-primary (`#FFFDF8`):** teks di atas tombol utama. Putih hangat agar tidak berkilau keras setelah dua jam menulis.
- **Secondary (Abu Tulis, `#5B5852`):** teks sekunder, label, keterangan. Kontras ~8:1 di atas kertas, aman dibaca sering tanpa mengalahkan naskah.
- **Tertiary (Merah Bata, `#8C3B2E`):** **hanya** untuk masalah: temuan berat dari `check`, status belum disimpan, dan galat. Tidak pernah dekorasi, tidak pernah untuk "penting".
- **Neutral / surface.page (Abu Hangat, `#F7F4EE`):** latar luar editor. Sedikit hangat, bukan abu digital, bukan krem kuning. Membuat kertas putih terlihat menonjol tanpa kontras keras.
- **surface.paper (`#FFFFFF`):** kertas naskah. Putih polos, satu-satunya elemen yang boleh putih murni.
- **surface.panel (`#FFFDF8`):** sidebar dan panel kanan. Sedikit lebih hangat dari kertas supaya naskah tetap pusat.
- **on-surface.default (Tinta, `#22201D`):** teks utama. Hampir hitam, bukan hitam pekat; hitam pekat bergetar di OLED dan melelahkan dibaca lama.
- **on-surface.muted (`#4F4A43`):** path berkas, jumlah kata, toolbar.
- **on-surface.faint (`#6F6960`):** hanya untuk meta yang tidak perlu dibaca saat menulis. Jangan dipakai untuk teks yang berisi informasi.
- **Outline (`#E2DBCD`):** garis pemisah. Garis hanya memisahkan, tidak menghias.
- **Selection (`#F3EAD6`):** hover, penanda berkas aktif, latar konflik. Warna yang paling hemat dipakai.

Mode gelap bukan invert. `surface.paper` tetap lebih terang dari `surface.panel` (kertas di atas meja), `surface.page` paling gelap. Aksen dinaikkan ke `#9DBFA5` supaya tetap lolos kontras.

**Kontras terukur (WCAG 2.1):**

| Pasangan | Rasio | Status |
|---|---:|---|
| on-surface.default / paper | 16.25:1 | AAA |
| on-surface.muted / panel | 8.63:1 | AAA |
| on-surface.faint / panel | 4.37:1 | AA-large (hanya meta ≥16 px) |
| on-primary / primary | 7.18:1 | AAA |
| tertiary / paper | 7.55:1 | AAA |
| dark: on-surface.default / paper | 13.86:1 | AAA |
| dark: primary / panel | 7.96:1 | AAA |

**Aturan warna:** jangan memakai warna sebagai satu-satunya pembeda status. Jangan menaruh teks faint di atas selection. Pratinjau markdown boleh memakai `primary` untuk tautan dan `tertiary` untuk kutipan bermasalah; tidak ada warna lain.

## Typography

Dua keluarga huruf, plus mono untuk hal teknis. Tidak ada huruf ketiga, tidak ada display font.

```yaml
typography:
  manuscript:
    fontFamily: Iowan Old Style, Charter, Georgia, serif
    fontSize: 18px
    fontWeight: 400
    lineHeight: 1.7
    letterSpacing: 0em
  manuscript-large:
    fontFamily: Iowan Old Style, Charter, Georgia, serif
    fontSize: 21px
    fontWeight: 400
    lineHeight: 1.7
    letterSpacing: 0em
  chapter-title:
    fontFamily: Iowan Old Style, Charter, Georgia, serif
    fontSize: 19px
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: -0.01em
  ui-body:
    fontFamily: Inter, -apple-system, Segoe UI, Roboto, sans-serif
    fontSize: 15px
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: 0em
  ui-small:
    fontFamily: Inter, -apple-system, Segoe UI, Roboto, sans-serif
    fontSize: 13px
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: 0em
  ui-label:
    fontFamily: Inter, -apple-system, Segoe UI, Roboto, sans-serif
    fontSize: 12px
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: 0.08em
  mono:
    fontFamily: ui-monospace, SFMono-Regular, Menlo, monospace
    fontSize: 13px
    fontWeight: 400
    lineHeight: 1.55
    letterSpacing: 0em
```

- **Naskah:** serif 18 px (bisa diubah pengguna, rentang 15–26 px), line-height 1.7. Ini nilai yang sudah dipakai UI; DESIGN.md mengikuti UI, bukan sebaliknya. Token `manuscript-large` (21 px) adalah titik atas pengaturan ukuran pengguna. Ini pengaturan paling penting di seluruh aplikasi. Jangan ubah tanpa menulis 30 menit dan membaca ulang hasilnya.
- **Judul bab:** serif satu baris di atas naskah. Bukan judul besar yang memakan ruang. Cukup `Bab 01 — Jaket Biru`.
- **UI:** sans netral untuk tombol, label, daftar berkas. Ukuran 13–15 px. Jangan pernah lebih besar dari naskah.
- **Label:** kapital, spasi huruf 0.08em, warna muted. Hanya untuk judul grup sidebar (`BAB`, `BIBLE`, `RENCANA`). Fungsinya menandai, bukan menonjol.
- **Mono:** hanya untuk path berkas, log job, dan keluaran perintah. Jangan untuk UI utama atau naskah.

Aturan lain:

- Naskah selalu **rata kiri**, tidak pernah justify. Justify merusak spasi antarkata dan membuat mata lelah.
- Spasi antarparagraf 1em; tanpa indent di paragraf pertama.
- Angka yang bisa berubah (jumlah kata, nomor baris) memakai `font-variant-numeric: tabular-nums` agar tidak menggeser saat diperbarui.
- Maksimal dua bobot per layar (400 dan 600). Tidak ada 700 di UI.

## Layout

Layout tetap, tidak berubah-ubah.

- **Desktop (≥1080 px):** tiga kolom — sidebar `240px`, editor fleksibel, panel `330px`. Di 880–1080 px menyusut jadi `200px / fleksibel / 280px`.
- **Editor:** naskah di tengah, lebar maksimal `65ch`. Padding halaman mengikuti `spacing.page-*`.
- **Ponsel (<880 px):** satu kolom, tiga layar — Naskah / Tulis / Alat — lewat bar bawah tetap. Target sentuh minimal 44 px. Bar bawah menghormati `env(safe-area-inset-bottom)`.
- **Skala spasi** 4/8/12/16/24/32 px saja. Pengecualian hanya padding halaman naskah dan gutter toolbar.
- **Naskah mengalir terus.** Tidak ada paginasi, tidak ada "halaman 1 dari 3". Paginasi memecah fokus.

```yaml
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  xxl: 32px
  page-top: 40px
  page-bottom: 64px
  page-side: 48px
  page-side-mobile: 16px
  toolbar-x: 28px
  sidebar: 240px
  inspector: 330px
  manuscript-max: 65ch
  lg:
    page-side: 48px
    toolbar-x: 28px
  sm:
    page-side: 16px
    toolbar-x: 14px
```

**Toolbar editor hanya berisi** empat hal: path berkas di kiri, status simpan, jumlah kata, dan tombol Pratinjau. Tidak ada tombol lain. Fokus, tema, dan ukuran huruf ada di palet perintah, bukan di toolbar.

**Header hanya berisi** monogram `N`, judul proyek yang bisa diklik untuk ganti proyek, status simpan, dan satu menu `⋯`. Tidak ada deretan tombol.

**Tidak ada footer.** Jumlah kata pindah ke toolbar editor; status check pindah ke tab Check; notifikasi singkat memakai toast di bawah tengah yang hilang sendiri. Status yang sama tidak boleh muncul di dua tempat.

## Elevation & Depth

Elevasi hampir tidak ada. Bayangan hanya memisahkan lapisan yang memang melayang, bukan menghias.

- **Halaman naskah:** tanpa bayangan, di desktop maupun ponsel. Yang memisahkan kertas dari latar adalah warna dan padding.
- **Menu `⋯`, palet, dan toast:** `0 10px 28px rgba(0,0,0,0.14)` di mode terang; `0 10px 28px rgba(0,0,0,0.5)` di mode gelap.
- **Sisanya:** tanpa bayangan. Sidebar, panel, toolbar, tombol, dan tab tidak punya bayangan.
- **Hierarki lewat warna**, bukan bayangan: kertas putih > panel hangat > latar luar yang lebih gelap.

Jangan pakai bayangan jilidan, tepi halaman tebal, efek buku 3D, atau gradasi latar. Itu ornamen.

## Shapes

Bentuk konsisten dan hampir kotak. Kesannya presisi alat tulis, bukan aplikasi mainan.

```yaml
rounded:
  sm: 4px
  md: 8px
  lg: 12px
  full: 999px
```

- **Tombol dan input:** `{rounded.md}` (8 px).
- **Kertas naskah:** tanpa radius. Panel tanpa radius. Garis lurus.
- **Item sidebar dan baris masalah:** `{rounded.sm}`.
- **Menu dan palet:** `{rounded.lg}`.
- **Pil (`{rounded.full}`):** **hanya** tombol bar bawah ponsel dan input Saring. Bukan untuk tombol desktop.

Panel tidak punya kartu. Panel adalah daftar dan teks, bukan kotak-kotak berbingkai. Kalau muncul kotak berbingkai di panel, itu tanda desainnya perlu disederhanakan.

## Motion & Micro-interaction

Gerak dipakai untuk umpan balik, bukan untuk menghibur.

- **Umpan balik langsung** (hover, fokus, tekan): `{motion.state-change}` — 120 ms, `ease-out`. Cukup terasa tanpa tertinggal.
- **Permukaan masuk** (palet, menu, toast): `{motion.surface-enter}` — 160 ms, `cubic-bezier(0.2, 0, 0, 1)`.
- **Permukaan keluar:** `{motion.surface-exit}` — 100 ms, `ease-in`. Keluar selalu lebih cepat daripada masuk.
- **Tidak ada yang beranimasi loop.** Tidak ada spinner berputar terus di tempat yang terbaca; kemajuan job cukup teks status dan log.
- **Tidak ada animasi tata letak.** Lebar panel tidak beranimasi; perpindahan layar ponsel tanpa slide.
- Hormati `prefers-reduced-motion`: semua transisi dan animasi dimatikan.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 160ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 100ms
    delay: 0ms
    timingFunction: ease-in
```

## Voice & Content Strategy

Copy adalah bagian dari desain. Kalimat panjang membuat UI terasa belum selesai.

- **Nada:** tenang, ringkas, dan faktual. Tanpa tanda seru, tanpa pemasaran, tanpa basa-basi ("Yuk, mulai!").
- **Kapitalisasi:** sentence case untuk tombol, label, dan judul layar. Hanya label grup sidebar yang kapital penuh.
- **Istilah baku:** "berkas" (bukan "file"), "bab" (bukan "chapter"), "naskah", "panel", "simpan", "pratinjau". Satu istilah untuk satu konsep; jangan berganti-ganti.
- **Label aksi** memakai kata kerja yang menyebut **hasilnya**: "Simpan", "Ekspor naskah", "Cadangkan versi", "Periksa naskah". Bukan "OK", "Submit", "Proses".
- **Status** memakai kalimat pendek tanpa titik: `tersimpan`, `belum disimpan`, `check: bersih`, `check: 3 temuan`.
- **Keadaan kosong** menjelaskan apa yang seharusnya ada, lalu memberi satu langkah berikutnya: "Pilih berkas di kolom kiri untuk mulai menulis."
- **Galat** menyebut apa yang gagal dan apa langkah berikutnya, tanpa kode teknis di UI. Kode teknis hanya di log job.
- **Angka dan waktu:** jumlah kata tanpa pemisah ribuan di UI kecil (`12450 kata`), waktu lokal `id-ID` format pendek. Satuan dipisah spasi (`18 px`).

## Components

```yaml
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    rounded: "{rounded.md}"
    padding: 6px 12px
    height: 32px
    typography: "{typography.ui-small}"
  button-primary-hover:
    backgroundColor: "#34503f"
  button-ghost:
    backgroundColor: "{colors.surface.panel}"
    textColor: "{colors.on-surface.default}"
    rounded: "{rounded.md}"
    padding: 6px 12px
    height: 32px
  button-ghost-hover:
    backgroundColor: "{colors.selection}"
  field:
    backgroundColor: "{colors.surface.panel}"
    textColor: "{colors.on-surface.default}"
    rounded: "{rounded.full}"
    padding: 6px 12px
    height: 34px
  sidebar-item:
    backgroundColor: transparent
    textColor: "{colors.on-surface.default}"
    rounded: "{rounded.sm}"
    padding: 4px 6px
    height: 28px
  sidebar-item-active:
    backgroundColor: "{colors.selection}"
    textColor: "{colors.on-surface.default}"
  editor-page:
    backgroundColor: "{colors.surface.paper}"
    textColor: "{colors.on-surface.default}"
    padding: "{spacing.page-top} {spacing.page-side} {spacing.page-bottom}"
    width: "{spacing.manuscript-max}"
  toolbar:
    backgroundColor: "{colors.surface.page}"
    textColor: "{colors.on-surface.muted}"
    height: 44px
  tab-active:
    backgroundColor: transparent
    textColor: "{colors.on-surface.default}"
    height: 40px
  command-palette:
    backgroundColor: "{colors.surface.panel}"
    textColor: "{colors.on-surface.default}"
    rounded: "{rounded.lg}"
    width: 620px
  check-item:
    backgroundColor: transparent
    textColor: "{colors.on-surface.default}"
    rounded: "{rounded.sm}"
    padding: 6px 8px
  check-item-hover:
    backgroundColor: "{colors.selection}"
```

### Tombol utama

`{components.button-primary}`. Latar aksen, teks putih hangat, tinggi 32 px. **Hanya satu per layar.** Contoh: "Simpan" saat ada perubahan, "Buat paket" di panel Publish. Kalau semua tombol terlihat utama, tidak ada yang utama.

### Tombol ghost

`{components.button-ghost}`. Latar panel, tinta, border 1 px. Untuk aksi sekunder: Pratinjau, Periksa, dan aksi di panel. Saat tombol utama dinonaktifkan, tombol ghost tetap tenang: tidak berubah warna, hanya garis.

### Sidebar

Baris berkas `{components.sidebar-item}`: nama di kiri, jumlah kata kecil di kanan, tinggi 28 px. Angka tabular. Tidak ada ikon berkas, tidak ada dot status, tidak ada badge.

Berkas aktif memakai `{components.sidebar-item-active}`: latar selection plus garis kiri aksen 2 px. Itu saja penandanya, tanpa tebal huruf.

Grup `BAB`, `BIBLE`, `RENCANA`, `KELUARAN`, `AKAR` memakai label kapital. Grup bisa dilipat; status lipat disimpan di `localStorage`.

Input Saring `{components.field}` berbentuk pil berborder tipis di atas daftar. Fokus hanya mengubah warna border, tanpa ring tebal.

### Halaman editor

`{components.editor-page}`. Kertas putih, tanpa bayangan, tanpa garis tepi. Di dalamnya: satu baris judul bab kecil, lalu naskah.

Mode Tulis bisa diedit. Mode Pratinjau menampilkan markdown yang sama tanpa toolbar tambahan, dan tetap memakai tipografi naskah yang sama. WYSIWYG tidak dipakai: sumber kebenaran adalah teks Markdown yang sama dengan yang dibaca CLI. Tautan dibuka di tab baru supaya editor tidak hilang tanpa peringatan.

**Mode Fokus** punya tiga tingkat, mengikuti iA Writer:

- **Kalimat** — kalimat aktif bertinta penuh, sisanya meredup ke `{colors.light.fokus-redup}` di mode terang atau `{colors.dark.fokus-redup}` di mode gelap. Kursor pindah, kalimat aktif ikut berganti.
- **Paragraf** — sama, tetapi satu paragraf penuh yang bertinta penuh.
- **Seluruh layar** — hanya menyembunyikan chrome: sidebar, panel, header, bar bawah, dan konflik. Kertas menempati sisa layar.

Di ketiga mode, yang tersisa di atas kertas hanyalah satu baris tipis: path berkas, jumlah kata, dan tombol "Keluar fokus". `Ctrl/Cmd+Shift+F` memutar kalimat → paragraf → layar → keluar; `Esc` keluar; palet perintah bisa membuka mode tertentu langsung. Mode disimpan di `localStorage`.

Peredupan hanya berlaku saat **menulis**, bukan saat mengedit. Konteks yang meredup tetap terbaca samar dengan sengaja: menghapusnya akan membuat penulis kehilangan kalimat sebelumnya, yang justru dibutuhkan. Jangan membuat teks nonaktif benar-benar tak terlihat.

Implementasi memakai lapis `<pre>` berisi tiga potongan (sebelum, aktif, sesudah) dengan tipografi identik dengan naskah; `<textarea>` tetap menerima ketikan, tetapi teksnya transparan dan kursor aslinya tersembunyi saat mode kalimat/paragraf aktif. Kursor digambar sebagai elemen semu di ujung kalimat/paragraf aktif, jadi yang terlihat adalah tempat ketikan terjadi, bukan posisi kursor textarea yang bisa meleset dari teks panjang. Ketikan menyambung di ujung aktif; memindahkan kursor ke kalimat lain memindahkan kursor ketik ke ujung kalimat itu. Lapis ikut bergulir bersama naskah, dan tepinya terpotong di tepi kertas. Tombol **Pratinjau** keluar dari mode kalimat/paragraf karena pratinjau bukan tempat menulis.

Di layar sempit (≤ 880 px) hanya **Seluruh layar** yang tersedia: keyboard ponsel dan gulir dokumen membuat peredupan di atas `<textarea>` rawan meleset. Mode kalimat/paragraf diturunkan ke seluruh layar, dan palet perintah tidak menawarkannya.

### Toolbar editor

`{components.toolbar}`. Tinggi 44 px, satu garis bawah, tanpa bayangan. Isi kiri ke kanan: path berkas (mono, muted), status simpan (`tersimpan` / `belum disimpan`), jumlah kata (tabular), tombol Pratinjau.

Status simpan tidak memakai ikon centang yang berkedip. Cukup teks. Saat gagal, teks berubah menjadi `gagal menyimpan` berwarna tertiary dan toast menampilkan alasan.

### Tab panel

Lima tab: **Konteks**, **Check**, **Riwayat**, **Publish**, **AI**. Tab nonaktif muted; tab aktif `{components.tab-active}` dengan garis bawah aksen 2 px.

Ini lima tab yang ada di UI sekarang. **Riwayat pindah ke menu `⋯` sebagai "Cadangkan versi"** sehingga tab tinggal empat. Jangan menambah tab baru tanpa menghapus yang lama.

### Panel Konteks

Ringkasan bab: tokoh, tiga fakta kunci, dan benang yang masih terbuka. Satu tombol: "Salin konteks". Tanpa teks penjelas panjang. Kalau tidak ada bab dipilih, tampilkan satu kalimat keadaan kosong.

### Panel Check

Daftar masalah `{components.check-item}`: baris singkat, satu baris keterangan. Maksimal tiga temuan tampil langsung; "Tampilkan semua" membuka sisanya. Klik temuan melompat ke baris di editor. Temuan berat memakai penanda teks, bukan blok merah penuh.

Tombol utama di panel ini hanya "Periksa naskah".

### Panel Riwayat

Daftar versi: waktu, label snapshot, ukuran. Satu tombol "Pulihkan" per baris, dengan konfirmasi inline (bukan modal) berisi "Cadangkan versi sekarang dulu?". Tidak ada tombol "Hapus riwayat".

### Panel Publish

Formulir pendek: bab, format, profil. Satu tombol utama "Buat paket". Keluaran terbaru muncul sebagai satu baris tautan "Buka" / "Unduh". Bantuan mesin PDF hanya muncul bila mesin tidak ditemukan.

### Panel AI

Pengaturan kunci diringkas: satu baris status "Kunci: tersimpan / belum diatur" dan dialog kecil untuk mengubahnya. Bagian draf: input target kata, tombol "Tulis draf bab", lalu pratinjau draf dan "Promote ke chapters/". Draf selalu berakhir di `drafts/`, tidak pernah langsung ke `chapters/`.

### Job drawer

Bar tipis di bawah editor saat build, check, atau ekspor berjalan: judul job, status, dan tombol "Batalkan". Log dibuka hanya bila diklik, memakai mono. Selesai → bar menghilang dan hasil muncul di panel tempat job itu dimulai. Dokumen `ui-ux.md` menyebut ini "Konsol job"; istilah baku di DESIGN.md adalah **job drawer**.

### Palet perintah

`{components.command-palette}`. Overlay tengah dengan latar gelap tipis. Input di atas, daftar perintah di bawah. Dibuka `Ctrl/Cmd+K`, ditutup `Esc`, navigasi panah dan Enter.

Perintah: Susun konteks, Periksa naskah, Ekspor naskah, Cadangkan versi, Buat paket serial, Tulis draf AI, Tema terang / gelap / ikut sistem, Naskah lebih besar / kecil, Mode fokus, Buka proyek, Muat ulang dari server.

### Toast

Notifikasi singkat di bawah tengah, satu baris, teks saja tanpa ikon ramai. Muncul 4 detik, hilang sendiri, bisa ditutup dengan Esc. Tidak pernah menumpuk lebih dari satu.

### Header

Kiri: monogram `N` (aksen, radius 8 px), judul proyek yang bisa diklik untuk membuka daftar proyek, dan meta singkat (penulis · jumlah bab). Kanan: tombol Pratinjau dan Periksa (aksi yang dipakai tiap menit), menu `⋯`, lalu tombol Simpan. Menu `⋯` berisi Ekspor naskah, Cadangkan versi, Palet perintah, Mode fokus, dan Tema.

Tidak ada sub-bar status di header, tidak ada deretan tombol teknis, tidak ada tombol Simpan ganda. Status simpan tampil di toolbar editor, bukan di header.

## Do's and Don'ts

### Do

- Utamakan naskah. Semua elemen lain lebih kecil, lebih samar, dan lebih diam.
- Satu tombol utama per layar.
- Pakai satu aksen hijau untuk semua interaksi.
- Biarkan ruang kosong bekerja. Lebih lega lebih baik daripada padat.
- Uji setiap perubahan dengan menulis 30 menit dan membaca ulang, bukan dengan melihat tangkapan layar 30 detik.
- Pakai teks singkat satu kalimat. Kalau butuh paragraf, UI-nya belum jelas.
- Jaga konsistensi: komponen yang sama terlihat sama di semua tempat.
- Pakai angka tabular untuk nilai yang berubah.
- Pastikan fokus keyboard terlihat di semua elemen interaktif.

### Don't

- Jangan pakai ornamen: drop cap, ornamen `❦`, bayangan jilidan, efek buku 3D, gradasi, atau dekorasi halaman.
- Jangan pakai paginasi di editor. Naskah mengalir terus.
- Jangan pakai justify.
- Jangan pakai banyak warna untuk status. Satu aksen dan satu warna masalah sudah cukup.
- Jangan tambah tombol, kartu, atau panel baru hanya karena bisa. Elemen baru harus menggantikan atau menyederhanakan yang lama.
- Jangan duplikasi status di dua tempat. Jumlah kata hanya di toolbar; status check hanya di panel Check.
- Jangan pakai bayangan tebal, radius besar, atau animasi ramai.
- Jangan memakai ikon dekoratif. Kalau ikon tidak menggantikan teks, ikon itu tidak perlu.
- Jangan menaruh tombol utama di dua tempat yang sama-sama terlihat.
