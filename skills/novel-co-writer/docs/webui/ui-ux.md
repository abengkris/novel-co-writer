# Web UI — Arah UI/UX

Prinsip rasa: **meja kerja penulis, bukan dashboard**. Tenang, banyak ruang, teks adalah
tokoh utama. Alat menampilkan keadaan berkas dengan jujur (tersimpan / belum), dan tidak
pernah mengejutkan penulis dengan aksi destruktif.

Dokumen pendamping: `docs/webui/roadmap.md` (riwayat teknis Web UI) dan
`docs/roadmap.md` (arah produk).

> **Penting:** Sejak versi ini Web UI dibangun ulang sesuai `DESIGN.md` di akar repo.
> `DESIGN.md` adalah spesifikasi yang mengikat (token warna, ukuran shell, tipografi,
> komponen, pintasan, dan hook uji). Bagian di bawah dokumen ini menggambarkan arah
> lama tiga kolom berpohon; simpan sebagai catatan sejarah, bukan spesifikasi aktif.
>
> Ringkas isi `DESIGN.md` yang berlaku:
>
> - Satu berkas `webui_assets/index.html` tanpa CDN, tanpa framework, tanpa Node.
> - Shell `100vh`: header 48 px, binder 256 px, inspector 340 px, status bar 32 px.
> - Naskah 18 px (16-22 px lewat `A-`/`A+` di popover `Aa`), `line-height` 1.6/1.85/2.0,
>   lebar 64/68/72ch (maksimum 72ch). Ketiganya disimpan di `localStorage`
>   (`ncw.prose_size`, `ncw.prose_leading`, `ncw.prose_measure`) dan tetap berlaku di Zen.
>   Tema lewat `data-theme="sepia|dark|light"`, font lewat `data-font="serif|sans|mono"`.
>   Font, Tema, dan Bahasa (`ID | EN`) berada di dalam popover `Aa` yang sama, jadi
>   ketiganya tetap terjangkau di ponsel tanpa bar terpisah. Popover dijangkarkan ke
>   tepi kanan tombolnya dan, di bawah 1000 px, menjadi `position: fixed` di
>   `top: 52px; right: 12px` agar tidak terpotong header maupun keluar layar.
>   Opsi aktif memakai `--accent-on-soft` (5.7–6.2:1 di ketiga tema) karena
>   teks 11 px butuh 4.5:1; `--accent-primary` mentah hanya 4.0–4.4:1.
> - Editor = `<textarea>` transparan di atas lapis bayangan `<mark class="codex-underline">`.
>   Tidak ada `contentEditable`; Markdown tersimpan apa adanya.
> - AI hanya berjalan saat penulis memilih teks (`Ctrl+K` atau klik seleksi), lewat
>   toolbar mengambang, dengan kartu diff sebaris dan snapshot sebelum mengganti teks.
>   Aksi seleksi: sensorik, show-don't-tell, tiga variasi ritme, **Kembangkan Adegan**
>   (`expand`, membaca `scenes/bab-NN.md`), dan prompt khusus. Tidak ada generasi bab
>   penuh dari UI (`novel write` tetap di CLI).
> - Konteks Codex dua lapis (`direct` di seleksi, `nearby` di ±1.200 karakter), dikirim
>   sebagai `event: codex_context` sebelum token pertama dan tampil sebagai pill
>   `langsung`/`sekitar`. Mode `show`, `sensory`, dan `variants` menghasilkan tiga
>   variasi (`===VARIASI_N===`) dalam tab; kotak usulan bisa diedit, dan seleksi di
>   dalamnya memunculkan **Sisipkan Frasa Terpilih** (snapshot tetap diambil lebih dulu).
> - Codex (tokoh/lokasi/lore), panduan suara, **pengaturan LLM (BYOK)**, deteksi Pangram,
>   dan riwayat snapshot di inspector kanan; ekspor (DOCX/EPUB/PDF/A5/HTML/Markdown)
>   memakai `POST /api/publish`. Markdown punya cakupan `chapter` (satu bab, tanpa pandoc)
>   atau `book` (gabungan lewat `novel build`).
> - Bila codex/panduan suara belum tersimpan, inspector menampilkan catatan
>   "dibaca dari Bible" dan tombol `data-testid="import-bible"` untuk menyimpannya.
> - Pintasan: `Ctrl+\` Zen, `Ctrl+K` toolbar AI, `Ctrl+Shift+C` entri codex, `Esc` tutup.
> - Binder kiri tiga tingkat (`Novel → Bab → Adegan`). Adegan dibaca dari
>   `scenes/bab-NN.md`; klik adegan memuat babnya lalu membuka **Kartu Adegan**
>   read-only di atas naskah (POV, keinginan, konflik, hasil, target kata). Kartu itu
>   hanya tampilan: isi `chapters/` tidak pernah disentuh. Tombol lipat per bab aktif
>   tanpa membuka bab lain, dan keadaan pohon disimpan di `localStorage`.
> - **Tab Asisten dibagi dua grup** agar panel 340px tidak penuh. **Kerja** selalu
>   terbuka (Pemeriksa Kontinuitas, Catatan Revisi, Cek Diksi); **Pengaturan** terlipat
>   (Voice Guide, Refactor Nama, Kehadiran Tokoh, LLM, Deteksi AI, Snapshot). Tiap
>   bagian memakai `<details>`/`<summary>` native dengan chevron dan badge ringkas
>   (jumlah temuan/catatan/snapshot, status kunci LLM, skor AI) yang tetap terbaca
>   saat terlipat. Semua `id`/`data-testid` lama dipertahankan.
> - **Pemeriksa Kontinuitas AI** di tab Asisten memilih bab serta model audit opsional.
>   Prakiraan karakter, token, dan biaya muncul otomatis sebagai baris chip (tanpa
>   memanggil API); model yang tak ada di tabel harga tampil `harga tidak diketahui`. Setelah diperiksa,
>   temuan tampil read-only dengan tombol **Lompat ke Kutipan** (memilih kalimat di
>   editor tanpa menyimpan) dan **Abaikan** (disimpan per proyek dan bab di
>   `localStorage`).
> - **Mesin Tik** di bar tipografi menambah `50vh` ruang gulir dan memusatkan baris
>   aktif di tengah layar. Keadaan disimpan di `ncw.editor.typewriter`; warna teks
>   editor tidak diubah, jadi lapis bayangan tetap bersih.
> - **Catatan Revisi** di tab Asisten mendaftar komentar `<!-- ... -->` dari seluruh
>   bab. Klik satu catatan memuat babnya lalu memilih komentar itu di editor tanpa
>   menyimpan. **Cek Diksi** menyorot pengulangan kata dan kata tongkat
>   (`crutch_words` di `novel.json`) sepenuhnya offline; daftar kata tongkat bisa
>   ditambah/dihapus langsung dari panel.
> - **Refactor Nama Aman** memakai dua langkah: **Pratinjau** menampilkan jumlah
>   dan cuplikan per berkas tanpa menulis, lalu **Terapkan & Buat Snapshot**
>   menyalin berkas terdampak ke `.novel_history/refactor/` sebelum mengganti
>   secara atomik. Cakupan: bab selalu, kartu adegan dan Codex opsional.
> - **Kehadiran Tokoh** merender tabel `Karakter x Bab`; sel kosong redup,
>   karakter yang absen lebih dari 3 bab berturut-turut diberi tanda `!`, dan
>   klik sel membuka bab itu.
> - Endpoint: `GET /api/bootstrap`, `GET/PUT /api/chapters/<id>`, `POST /api/chapters`,
>   `PUT /api/codex`, `POST /api/codex/import`, `POST /api/snapshots[/restore]`,
>   `POST /api/ai/transform` (SSE), `POST /api/continuity/estimate`,
>   `POST /api/continuity/check`, `GET /api/notes`, `GET /api/analytics/presence`,
>   `POST /api/refactor/preview`, `POST /api/refactor/apply`,
>   `GET /api/settings`, `POST /api/settings/llm`,
>   `POST /api/settings/test`, `POST /api/publish`, `POST /api/detect`.


## 1. Bentuk layar: tiga kolom

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Warung Tutup Pukul Sepuluh  ▾      [Context] [Check] [Build]      ● tersimpan │  top bar
├───────────┬──────────────────────────────────────────────┬───────────────────┤
│ PROYEK    │  Bab 2 — Uang Kembali                        │  KONTEKS    900 ⚙ │
│           │  ─────────────────────────────────────────── │  ───────────────  │
│ chapters  │  Hujan berhenti pukul delapan, dan Karim     │  Kanon            │
│  Bab 1 ✓  │  membuka lagi terpal warungnya. Angin        │  Karim "Pak Karim"│
│  Bab 2 ●  │  membawa bau tanah.                          │  Rp12.000         │
│  Bab 3    │                                              │                   │
│           │  "Bang, masih buka?" tanya Nur.              │  Timeline ≤ Bab 2 │
│ bible     │                                              │  Sabtu, 20.30     │
│  canon    │                                              │                   │
│  timeline │                                              │  Benang terbuka   │
│  voice    │                                              │  Uang kurang 2rb  │
│ scenes    │                                              │                   │
│ output    │                                              │  [Salin konteks]  │
├───────────┴──────────────────────────────────────────────┴───────────────────┤
│ 597 kata · 12 paragraf · check: 2 masalah · Bab 1 ✓ bersih      Ctrl+K       │  status bar
└──────────────────────────────────────────────────────────────────────────────┘
```

- Kolom kiri 240 px: pohon berkas, dikelompokkan sesuai struktur proyek. Bab menampilkan
  status check (✓ bersih, ● ada masalah, kosong = belum diperiksa).
- Kolom tengah: editor. Lebar baris dibatasi ~72 karakter, font serif untuk naskah,
  monospace hanya untuk blok kode.
- Kolom kanan 320-380 px: panel tab (Konteks / Check / Publish / Bibel / AI). Bisa diciutkan.
- Top bar: nama novel + pemilih proyek, tombol aksi utama, indikator simpan.
- Status bar: metrik bab aktif, status check, pintasan.

## 2. Layar dan alur

### 2.1 Gerbang proyek

```
┌──────────────────────────────────────────────┐
│  Novel Co-Writer                             │
│                                              │
│  Buka proyek    /home/abeng/buku   [Buka]    │
│  Proyek terakhir                             │
│   • Warung Tutup Pukul Sepuluh               │
│   • Latihan                                  │
│                                              │
│  ── atau ──                                  │
│  Buat proyek baru                            │
│   Judul  [____________]                      │
│   Penulis[____________]                      │
│   Bahasa [id ▾]                              │
│                              [Buat proyek]   │
└──────────────────────────────────────────────┘
```
Tanpa proyek terbuka tidak ada elemen lain. Setelah dibuat, pengguna langsung masuk ke
`bible/index.md` dengan checklist bible di panel kanan: "Isi timeline", "Isi canon",
"Voice card" — karena urutan kerja CLI memang begitu.

### 2.2 Editor bab

Baris alat di atas editor memuat lima tombol format (tebal, miring, kutip,
pemisah adegan `⁂`, tautan), status simpan, dan hitungan kata bab ini terhadap
`target_kata` di `novel.json`. Tombol membungkus seleksi dengan Markdown dan
mempertahankan undo peramban. Di ponsel tombol menjadi 44 px dan hitungan kata
pindah ke bar bawah. Pohon berkas menampilkan jumlah kata tiap bab sekali saat
dimuat, bukan memantau berkas terus-menerus.

Di Mode Fokus (kalimat/paragraf) baris aktif ditahan di sepertiga atas
(typewriter scrolling), jadi mata tidak mengejar teks yang turun setiap baris
baru. Pengguliran hanya terjadi saat mengetik atau memindahkan kursor; saat
penulis menggulir sendiri, lapis fokus tidak melawan.

Berkas di atas 10.000 kata dimuat per bagian. Pemisah adegan `⁂` dipakai lebih
dulu; bagian yang masih terlalu besar dipecah di batas paragraf. Bar bagian
menampilkan pilihan bagian dan tombol sebelumnya/berikutnya; simpan selalu
mengembalikan satu berkas utuh, dan hitungan kata tetap jumlah seluruh berkas.
Di atas 60.000 kata muncul peringatan lembut di atas editor dengan saran
memecah bab; peringatan itu disembunyikan di Mode Fokus.

Panel kanan default = **Konteks**. Ada tombol "Susun konteks" yang menjalankan
`context N` dan slider anggaran kata (600/1200/2000). Hasilnya bisa disalin satu klik
untuk ditempel ke AI eksternal — ini alur utama sekarang, sebelum writer.py ada.

Tab **Check** menampilkan hasil `check --ringkas`:

```
┌ Check ──────────────────────────────────┐
│ 2 masalah                               │
│  ▸ baris 14  rata-rata 5.0 (target     │
│              9.0-13.5)                  │
│  ▸ baris 31  kata dilarang: 'sangat'   │
│                                         │
│  tinjau: angka 12.000 tidak ada di     │
│  bible                                  │
│                        [Jalankan lagi]  │
└─────────────────────────────────────────┘
```
Klik item memindahkan kursor ke baris itu dan menyorot kata terkait.

### 2.3 Papan rencana

Satu halaman dengan tiga bagian: kartu adegan (`scenes/bab-NN.md`), outline, pacing.
Kartu adegan tampil sebagai tabel yang bisa diisi langsung (POV, lokasi, konflik, hasil,
target kata), karena formatnya memang `- POV: ...` per adegan. Tombol "Buat rencana bab"
memanggil `cards N --plan --adegan 4`.

### 2.4 Publish kit

```
┌ Publish Kit — Bab 2 ─────────── [KaryaKarsa ▾] ┐
│ 597 kata · 3 adegan · dialog 22%               │
│                                                │
│ [HTML bersih]  [PDF mini A5]                   │
│ ┌────────────────────────────────────────────┐ │
│ │ Hujan berhenti pukul delapan...            │ │
│ │                                            │ │
│ │ *italic* tetap utuh saat ditempel          │ │
│ └────────────────────────────────────────────┘ │
│ [Salin rich text]   [Unduh PDF]                │
└────────────────────────────────────────────────┘
```
Tanpa judul internal `# Bab` dan tanpa penanda kerja. Tombol salin memakai Clipboard API
bila tersedia (localhost/https); bila tidak, jatuh ke mode "pilih semua lalu Ctrl+C"
dengan teks yang sudah terpilih otomatis.

### 2.5 Job drawer

Drawer di bawah, muncul saat build/pdf/serial berjalan:

```
┌ Job #12  build ───────────────────── ✓ selesai 2,1 s ┐
│ pandoc: isi.md -> buku.docx                            │
│ pandoc: isi.md -> buku.epub                            │
│ epubcheck: no errors                                   │
│ [Salin log]  [Buka output/]                            │
└────────────────────────────────────────────────────────┘
```
Log bertahap (polling/SSE), bisa dibatalkan, dan tetap ada setelah selesai.

### 2.6 Batas tulis dan riwayat berkas

| Path | Hak | Catatan |
|---|---|---|
| `chapters/*.md`, `scenes/*.md`, `bible/**/*.md` | tulis | editor penuh |
| `publishing.json`, `allowlist.txt` | tulis | editor teks dengan validasi JSON |
| `novel.json` | tulis lewat form | judul, penulis, bahasa, ambang voice; JSON mentah hanya di "advanced" |
| `drafts/**`, `rewrite-kit/**` | tulis | hasil AI/kit |
| `output/**`, `revisions/**` | baca | dihasilkan ulang oleh perintah |
| `novel.py`, `publishing.py`, `detect.py`, `data/**` | baca | runtime; tidak bisa ditimpa dari browser |

Setiap simpan menyimpan versi sebelumnya ke `.novel-history/<path>/<stempel>.md`,
maksimal 20 versi per berkas. Menu `⋯` → "Cadangkan versi" membuka dialog berisi
daftar waktu + jumlah kata, dengan tombol "Pulihkan" per baris (konfirmasi inline;
versi sekarang dicadangkan lebih dulu).

### 2.7 Draf AI (single-shot)

```
┌ Draf AI — Bab 2 ────────────────────────────────┐
│ Model: gpt-5-mini · konteks 1.180 kata          │
│ [Tulis draf]                                    │
│ ─────────────────────────────────────────────── │
│ ✓ draf siap: drafts/bab-02.md (1.640 kata)      │
│   check: 3 masalah · 1 kata dilarang            │
│ [Lihat diff]  [Promote ke chapters/]  [Hapus]   │
└─────────────────────────────────────────────────┘
```
Promote butuh konfirmasi dan selalu menjalankan `check` dulu; bila masih bermasalah,
tombol menampilkan "Promote meski ada 3 masalah" sebagai pilihan eksplisit. Draf tidak
pernah menimpa `chapters/` tanpa langkah ini.

### 2.8 Pengaturan kredensial

```
┌ Pengaturan ─────────────────────────────────────┐
│ LLM (OpenAI-compatible)                         │
│   Base URL  [http://127.0.0.1:11434/v1       ]  │
│   Model     [qwen2.5:14b                     ]  │
│   API key   [••••••••abcd]  [Ganti] [Hapus]     │
│   [Tes koneksi]   ✓ 12 model tersedia           │
│                                                 │
│ Pangram                                         │
│   Base URL  [https://text.external-api...    ]  │
│   API key   [belum diisi]  [Isi]                │
│                                                 │
│ Disimpan di ~/.config/novel-co-writer/env       │
└─────────────────────────────────────────────────┘
```
Nilai kunci tidak pernah dikirim kembali ke browser; field hanya menulis atau menghapus.

## 3. Interaksi dan keadaan

| Keadaan | Perilaku |
|---|---|
| Mengetik | indikator "belum disimpan", autosave 1,5 dtk setelah diam, Ctrl/Cmd+S langsung |
| Konflik 409 | dialog "Berkas berubah di tempat lain" + pilihan Muat ulang / Timpa / Simpan sebagai salinan |
| Tab ditutup | `beforeunload` bila ada perubahan belum tersimpan |
| Aksi destruktif | restore snapshot, build, serial → snapshot otomatis + toast "cadangan dibuat" |
| Job berjalan | tombol aksi berubah jadi "Batalkan", editor tetap bisa dipakai |
| Error | pesan sama seperti CLI (bahasa Indonesia, menyebut berkas/baris), tidak ada stack trace di UI |
| Kosong | "Belum ada bab. Buat bab 1" / "Bible belum diisi. Mulai dari timeline." |

Pintasan: `Ctrl/Cmd+K` palette perintah, `Ctrl/Cmd+S` simpan, `Ctrl/Cmd+Enter` jalankan
check, `Alt+←/→` bab sebelumnya/berikutnya, `Ctrl/Cmd+B` ciutkan panel kiri.

## 4. Bahasa visual

Sumber kebenaran token ada di [`DESIGN.md`](../../DESIGN.md) (format DESIGN.md, token YAML).
Jangan menulis ulang nilai warna/ukuran di dokumen ini; sebut nama tokennya saja.

- Warna interaksi: `{colors.primary}`, satu aksen saja. Merah `{colors.tertiary}` hanya untuk
  masalah, bukan dekorasi. Mode gelap memakai grup `{colors.dark.*}` dengan nama yang sama.
- Kertas naskah `{colors.surface.paper}`, panel `{colors.surface.panel}`, latar
  `{colors.surface.page}`. Hirarki lewat warna, tanpa bayangan halaman.
- Tipografi: `{typography.manuscript}` untuk naskah (default 18 px, `line-height` 1.8),
  `{typography.ui-body}` dan `{typography.ui-small}` untuk UI, `{typography.mono}` untuk log.
- Gerak: hanya `{motion.state-change}` dan `{motion.surface-enter}`; tidak ada animasi loop.
- Status check memakai teks + penanda bentuk, bukan warna saja (aksesibilitas).

## 5. Aksesibilitas

- Semua tombol punya label teks atau `aria-label`; fokus terlihat jelas.
- `aria-live="polite"` untuk status simpan dan status job.
- Kontras minimal AA; ukuran klik minimal 32 px (44 px di ponsel).
- Navigasi keyboard penuh untuk alur: buka proyek → pilih bab → konteks → check.
- `prefers-reduced-motion` dihormati.

## 6. Responsif

- ≥ 1080 px: tiga kolom (`{spacing.sidebar}` / fleksibel / `{spacing.inspector}`).
- 880–1080 px: kolom menyusut, panel kanan tetap terlihat.
- < 880 px: tiga layar (Naskah / Tulis / Alat) lewat bar bawah; kolom tidak ditumpuk.
- Ponsel: editor penuh, karena laptop dan HP sama-sama target resmi (K-3).
  Toolbar format di bar atas editor, hitungan kata di bar bawah, tombol minimal
  44 px, tanpa gulir horizontal baru. Layar Tulis dipakai untuk mengetik; layar
  Naskah dan Alat tetap satu ketukan jauhnya. Bar bagian untuk berkas panjang
  ikut mengecil: pilihan bagian dan tombol pindah tetap 44 px.

## 7. Yang sengaja tidak dibuat

- Dashboard berisi grafik yang tidak dipakai saat menulis.
- Notifikasi, gamifikasi, atau streak.
- Modal untuk hal yang bisa inline.
- Editor WYSIWYG. Markdown terlihat apa adanya; preview terpisah, karena sumber
  kebenaran harus teks yang sama dengan yang dibaca CLI.
- Tombol "Tulis bab otomatis" sebelum writer.py menulis ke `drafts/` dengan diff.

## 8. Urutan pembuatan UI

1. Kerangka tiga kolom + pohon berkas + editor read-only (data dari API Fase 1).
2. Simpan dengan If-Match + indikator simpan + konflik (Fase 2).
3. Panel konteks dan check (Fase 2).
4. Papan rencana (Fase 2/3).
5. Publish kit + job drawer (Fase 3).
6. Layar proyek baru, pengaturan, mode gelap, pintasan (Fase 5).

Setiap langkah harus bisa dipakai tanpa langkah berikutnya. UI tidak boleh menunggu
backend lengkap untuk mulai berguna.
