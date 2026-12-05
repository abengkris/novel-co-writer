# Menjalankan Web UI

Fase 1 (baca) dan Fase 2 (tulis) sudah tersedia: melihat struktur proyek, membaca dan
mengedit berkas, preview markdown, menyusun paket konteks, menjalankan `check`,
membuat snapshot, serta riwayat berkas dengan tombol pulihkan.

## Jalankan

```bash
# dari clone repo
python3 webui.py --dir ./buku --port 8080

# setelah pip install -e .
novel-web --dir ./buku --port 8080

# port acak (dipilih OS), berguna untuk tes
python3 webui.py --dir ./buku --port 0
```

Buka `http://127.0.0.1:8080/`. Tanpa `--dir`, server memakai direktori saat ini
dan menolak jalan kalau `novel.json` tidak ada.

## Ekspos ke jaringan (sadar risiko)

Default hanya `127.0.0.1`. Untuk VPS:

```bash
NOVEL_WEB_TOKEN=$(openssl rand -hex 24) \
  python3 webui.py --dir ./buku --host 0.0.0.0 --port 8080
```

Aturan yang ditegakkan server:

- Host non-localhost tanpa token → server menolak start (kode 2).
- Token < 16 karakter → ditolak.
- Semua `/api/*` butuh `Authorization: Bearer <token>`; halaman statis tetap terbuka.
- Header `Host` divalidasi (anti DNS-rebinding); host aneh dibalas 421.
- Token sebaiknya disimpan di `~/.config/novel-co-writer/env` dengan `chmod 600`,
  bukan di `.env` proyek.
- Tanpa TLS, token dikirim dalam teks jelas. Taruh di belakang reverse proxy
  (Caddy/nginx) atau akses lewat SSH tunnel:

```bash
ssh -L 8080:127.0.0.1:8080 user@vps
```

## Endpoint

| Metode | Path | Keterangan |
|---|---|---|
| GET | `/` | halaman UI |
| GET | `/api/project` | judul, penulis, bahasa, jumlah bab, akar, `target_kata`, ambang kata |
| GET | `/api/tree` | daftar berkas per kelompok + jumlah kata |
| GET | `/api/bible` | kartu tokoh, tempat, dan istilah untuk panel Bibel |
| GET | `/api/file?path=` | isi berkas + sha256 + mtime (allowlist baca) |
| PUT | `/api/file` | `{path, isi, if_match}` → 200 atau 409 |
| GET | `/api/preview?path=` | HTML dari pandoc (atau mode teks bila pandoc tidak ada) |
| GET | `/api/unduh?path=&unduh=1` | kirim berkas `output/` (pdf, epub, docx, html, json, md, txt, css) |
| GET | `/api/check` | keluaran check + `rinci.bab[].masalah[]` |
| GET | `/api/context?bab=&maks_kata=` | keluaran `novel context N --cetak` |
| GET | `/api/history?path=` | daftar versi riwayat |
| GET | `/api/history?path=&versi=` | isi satu versi |
| POST | `/api/history/restore` | `{path, versi, if_match}`; snapshot dulu |
| POST | `/api/snapshot` | `{label}` |
| GET | `/api/settings` | status kunci LLM/Pangram (tanpa nilai) |
| POST | `/api/settings/llm` | simpan base URL, model, API key ke config server |
| POST | `/api/settings/test` | uji koneksi (`/models`) |
| POST | `/api/promote` | `{bab, if_match}`: drafts/bab-NN.md → chapters/ |
| POST | `/api/run` | `{cmd, args[]}` → 202 `{id}` |
| GET | `/api/jobs` | 10 job terakhir |
| GET | `/api/jobs/{id}` | status + log bertahap |
| POST | `/api/jobs/{id}/cancel` | hentikan job yang berjalan |

Contoh:

```bash
curl -s localhost:8080/api/project | head
curl -s "localhost:8080/api/context?bab=2&maks_kata=800"
curl -s -H "Authorization: Bearer <token>" localhost:8080/api/check
```

Semua respons `application/json` kecuali halaman dan aset. Galat berbentuk:

```json
{"error": {"kode": "path_di_luar_proyek", "pesan": "Path berada di luar folder proyek."}}
```

## AI: draf satu bab

Tab AI memakai `novel write`, satu panggilan per bab:

1. Isi Base URL, model, dan API key di tab AI → Simpan. Nilai disimpan di
   `~/.config/novel-co-writer/env` (mode 600) dan tidak pernah dikirim balik ke browser.
2. Pilih bab (di tab Publish), atur target kata, klik **Tulis draf bab**.
3. Server menjalankan job `write`; draf masuk `drafts/bab-NN.md`.
4. Untuk format PDF, panel menampilkan **Buka PDF** dan **Unduh PDF**. Keduanya
   mengambil berkas lewat `GET /api/unduh` (blob, jadi tetap bisa dipakai bila
   nanti ada token), bukan membuka path berkas langsung.
5. **Promote ke chapters/** menyalin draf ke `chapters/`, membuat snapshot
   `sebelum-promote`, menyimpan versi lama ke riwayat, lalu menjalankan `check`.

Draf tidak pernah menimpa `chapters/` tanpa langkah promote. Bila `check` menemukan
masalah voice/fakta, job check berakhir kode 1 dan panel job menampilkan temuannya.

Panduan VPS: `docs/webui/deploy.md`.

## Tab Check

`GET /api/check` menjalankan `check --ringkas` lalu memecah keluarannya. Temuan
yang menyebut `baris N` ditampilkan dengan kutipan barisnya; klik temuan itu
untuk membuka bab yang bersangkutan dan menyorot barisnya (di ponsel otomatis
pindah ke layar Tulis). Temuan statistik tetap tidak bisa diklik.

## Tab Bibel

Tab Bibel menampilkan kartu dari `bible/characters/`, `bible/world/`, dan
`bible/canon-glossary.md` tanpa meninggalkan editor. Klik kartu untuk membaca
ringkasan berkas di panel; isi editor dan berkas aktif tidak berubah. Tombol
**Buka berkas** memindahkan editor ke berkas bible itu secara eksplisit.

`GET /api/bible` hanya mengirim nama, path, nomor baris, dan ringkas satu
baris. Isi lengkap dimuat lewat `/api/file` saat kartu dibuka, jadi daftar
tetap ringan: 200 kartu diproses di bawah 200 ms.

## Berkas panjang

`GET /api/project` juga mengirim `batas_kata_bab` (60.000) dan `batas_segmen`
(10.000). Di atas `batas_segmen`, editor memuat berkas per bagian: pemisah
adegan `⁂` dipakai lebih dulu, lalu bagian yang masih terlalu besar dipecah di
batas paragraf. `PUT /api/file` tetap menerima satu berkas utuh; editor
menyambung semua bagian sebelum menyimpan, jadi format di disk tidak berubah.
Di atas `batas_kata_bab` editor menampilkan peringatan lembut dengan saran
memecah bab.

## Sidebar berkas

Sidebar memakai accordion per grup dan tree untuk subfolder:

- **Bab** datar dan terbuka secara bawaan; **Bible** terbuka dengan subfolder
  (`characters/`, `world/`, `riset/`) tertutup; **Keluaran** terbuka bila ≤12 berkas;
  **Akar** tertutup.
- Subfolder memakai caret dan garis indentasi; kedalaman mengikuti direktori
  sebenarnya (`output/serial/`, `bible/characters/`).
- Keadaan buka/tutup disimpan di `localStorage` (`ncw-pohon`), dan berkas yang
  sedang dibuka otomatis membuka grup/folder leluhurnya.
- Kotak **Saring berkas…** menyaring lintas grup; saat saringan aktif semua grup
  yang cocok dibuka tanpa mengubah keadaan tersimpan.

`GET /api/tree` mengirim `rel` (path di dalam grup, mis. `serial/bab-01.pdf`)
selain `path`, `nama`, `jenis`, `teks`, dan `kata`.

## Keluaran

Grup **Keluaran** menampilkan semua berkas di `output/`, bukan hanya markdown:
`buku.md`, `buku.docx`, `buku.epub`, `serial/bab-01.pdf`, `serial/bab-01.html`,
`laporan.md`, `konteks/*.md`, dan `deteksi/*.json`.

- Berkas teks (`.md`, `.txt`, `.json`, `.html`, `.css`, `.csv`, `.svg`) dibuka di
  editor seperti berkas lain, tetapi tidak bisa disimpan dari editor karena
  `output/` hanya-baca.
- Berkas biner (`.pdf`, `.epub`, `.docx`) membuka panel ringkas dengan tombol
  **Buka** dan **Unduh**, memakai `GET /api/unduh`.
- Tipe lain (mis. `.png`) tidak dilayani: `415 tipe_tidak_didukung`.

## Beberapa proyek

Server melayani satu proyek aktif, tetapi bisa berpindah di antara proyek yang
berada di folder induk proyek awal (atau folder `--allow`):

```bash
novel-web --dir ~/novel/buku-1 --allow ~/arsip/novel
```

- `GET /api/projects` mendaftar proyek (folder berisi `novel.json`) di root yang
  diizinkan; root itu sendiri ikut didaftar.
- `POST /api/open {"path": "..."}` mengganti proyek aktif. Path di luar daftar
  ditolak 403, path kosong 400.
- Job yang sedang berjalan tetap memakai proyek saat job dikirim; daftar berkas
  dan editor langsung mengikuti proyek baru.

Root yang diizinkan **tidak** diperluas lewat API, hanya lewat `--allow` saat
start, supaya server tidak bisa dipakai membaca folder sembarang.

## Palet perintah dan tampilan

- `Ctrl+K` (atau `Cmd+K`) membuka palet: konteks, check, build, serial, cadangkan
  versi, tulis draf AI, pindah tab, ganti proyek, tema, ukuran naskah. Panah atas/bawah
  untuk memilih, Enter menjalankan, Esc menutup.
- Tema: terang, gelap, atau ikut sistem. Ukuran naskah 15-26 px. Keduanya
  disimpan di `localStorage` peramban, bukan di proyek.
- Aksesibilitas: tautan "Lewati ke editor", `aria-live` pada status simpan/jalan,
  `role="dialog"` + `aria-modal` pada palet, fokus kembali ke tombol proyek saat
  palet ditutup, dan `prefers-reduced-motion` dihormati.

## Di ponsel

Pada layar ≤700 px tata letak berubah jadi tiga layar dengan bar bawah tetap:

| Layar | Isi |
|---|---|
| Berkas | daftar bab/bible/keluaran penuh lebar |
| Tulis | editor saja, tanpa panel samping |
| Panel | Konteks/Check/Publish/Bibel/AI; versi berkas lewat menu `⋯` |

Memilih berkas otomatis berpindah ke layar Tulis. Bar bawah memakai label
Naskah / Tulis / Alat dan tinggi sentuh 48 px.

Header ponsel dibuat dua baris dan hanya memuat aksi yang sering dipakai:

| Baris | Isi |
|---|---|
| 1 | monogram **N**, judul proyek (serif, elipsis bila panjang), meta `penulis · N bab`, tombol **Simpan** |
| 2 | **Pratinjau**, **Periksa**, dan menu **⋯** |

Menu ⋯ berisi **Ekspor naskah** (md/docx/epub), **Cadangkan versi**, dan **Palet
perintah**. Path proyek dipindah ke tooltip tombol judul, bukan ditampilkan. Tombol
tidak melebar (lebar mengikuti label, tinggi 40 px) supaya deretan tetap ringkas.
Editor memakai lebar penuh, dan body diberi padding bawah setinggi bar plus
`env(safe-area-inset-bottom)` supaya footer tidak tertutup.

## Job dan batasan

`POST /api/run` hanya menerima perintah daftar putih (`build`, `check`, `context`,
`serial`, `snapshot`, `package`, `report`, `review`, `cards`, `outline`, `pacing`,
`validate`, `pdf`, `write`) dengan argumen 120 karakter ke bawah, tanpa baris baru,
dan hanya flag yang dikenal. `init` dan `detect` sengaja ditolak: `init` menulis
struktur baru, `detect` memakai kredit API pihak ketiga.

Job dijalankan sebagai subprocess `novel.py` dengan process group sendiri, sehingga
bisa dihentikan dan tidak menyentuh `sys.stdout` server. Satu job berat berjalan pada
satu waktu; sisanya mengantre. Log disimpan di memori (maks 20 job) dan hilang saat
server berhenti.

### Timeout dan pembatalan job

- **`NOVEL_JOB_TIMEOUT`** — batas waktu absolut satu job, dalam detik (bawaan **300**).
- **`NOVEL_JOB_GRACE`** — tenggang antara SIGTERM dan SIGKILL, dalam detik (bawaan **5**).
- Nilai kosong, bukan angka, atau ≤ 0 diabaikan dan kembali ke bawaan.

Timeout bersifat **absolut** dan mulai dihitung **ketika job mulai dieksekusi**, bukan
saat masuk antrean. Saat batas tercapai (atau saat dibatalkan lewat
`POST /api/jobs/{id}/cancel`), server mengirim **SIGTERM** ke seluruh process group job,
menunggu selama `NOVEL_JOB_GRACE`, lalu mengirim **SIGKILL** bila proses belum berhenti.
Proses kemudian di-reap dan pipe/reader thread dibersihkan secara terbatas agar tidak
menggantung.

Status job: `antre` → `jalan` → `selesai` | `gagal` | `dibatalkan`. Job yang melewati
batas waktu berakhir `gagal` dengan `timeout: true`; pembatalan yang diminta berakhir
`dibatalkan`. Bila proses mati bersamaan dengan permintaan batal, status `dibatalkan`
yang dipakai.

Batasan platform: alur timeout/grace/process-group di atas teruji pada **POSIX (Linux)**.
Perilaku process group dan penghentian proses di Windows (dan filesystem Android/FUSE)
belum diverifikasi menyeluruh — jangan mengandalkan jaminan yang sama di sana.

## Editor dan batas tulis

Menulis hanya diizinkan ke `chapters/`, `scenes/`, `bible/`, `drafts/`,
`rewrite-kit/`, plus berkas akar `publishing.json` dan `allowlist.txt`.
Runtime (`novel.py`, `publishing.py`, `detect.py`, `webui.py`, `data/`,
`templates/`, `novel.json`) tidak bisa ditimpa dari browser.

Setiap `PUT` wajib menyertakan `if_match` berisi sha256 versi yang sedang dibuka.
Bila berkas berubah di tempat lain, server membalas 409 beserta isi terbaru, dan UI
menawarkan Muat ulang / Timpa / Simpan salinan. Sebelum menimpa, isi lama disalin ke
`.novel-history/<path>/<stempel>.md` (maksimal 20 versi per berkas).

Pratinjau memakai `pandoc -f markdown -t html` di server, lalu hasilnya dibersihkan
di browser (elemen `script`, `iframe`, `object`, `style`, dan atribut `on*` dibuang)
sebelum dimasukkan ke DOM. Tidak ada library markdown di sisi klien.

## Allowlist baca

Boleh dibaca lewat API: isi `chapters/`, `bible/`, `scenes/`, `drafts/`,
`rewrite-kit/`, `output/`, `revisions/`, serta tiga berkas akar
`novel.json`, `publishing.json`, `allowlist.txt`.

Tidak boleh: `novel.py`, `publishing.py`, `detect.py`, `webui.py`, `data/`,
`templates/`, dan semua path tersembunyi (`.git`, `.novel-history`).
Percobaan traversal (`../`) dibalas 400.

## Batasan yang disengaja

- Satu proyek per proses server; untuk berpindah proyek gunakan `POST /api/open`
  (proyek harus berada di folder yang diizinkan). Menjalankan dua novel sekaligus
  perlu dua proses/port.
- Eksekusi perintah diserialisasi di dalam proses karena `sys.stdout` global; job berat
  berjalan satu per satu, sisanya mengantre.
- Belum ada form `novel.json`; berkas itu sengaja tidak bisa ditulis dari editor.
- `detect` (Pangram) sengaja tidak bisa dijalankan dari UI untuk menghindari pemakaian
  kredit tak sengaja; jalankan dari CLI.

## Tes

```bash
python3 tests/test_webui.py
```

Tes menjalankan server di port acak, membuat proyek sementara, lalu memeriksa
halaman, API baca, token, traversal, host aneh, dan perintah `check`/`context`.
