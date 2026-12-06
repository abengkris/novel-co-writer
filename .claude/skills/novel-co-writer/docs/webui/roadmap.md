# Roadmap Web UI

Riwayat pembangunan Web UI 2.14–2.30. Arah produk ke depan ada di
[`docs/roadmap.md`](../roadmap.md). Dokumen ini dipertahankan sebagai catatan
keputusan teknis yang sudah diambil; jangan dicampur dengan roadmap produk.

Rencana membangun Web UI untuk Novel Co-Writer tanpa menambah dependensi Python
dan tanpa meninggalkan prinsip "state = berkas". Dokumen pendamping: `docs/webui/ui-ux.md`.

## Prinsip yang tidak boleh dilanggar

1. Core tetap stdlib-only. Web UI boleh memakai `http.server`, bukan framework.
2. Satu-satunya state adalah berkas di folder proyek. Tidak ada database, tidak ada session store.
3. Semua aksi yang mengubah naskah harus bisa dijelaskan dan diulang dari CLI yang sama.
4. Alat tidak mengubah canon tanpa izin: aksi destruktif membuat snapshot lebih dulu.
5. Binding default `127.0.0.1`. Ekspos ke jaringan = keputusan sadar + token.

## Status

| Fase | Status | Versi |
|---|---|---|
| 0 — Hardening core | selesai | 2.14.0 |
| 1 — Server + API baca | selesai | 2.15.0 |
| 2 — Editor + panel konteks | selesai | 2.16.0 |
| 3 — Job pipeline + publish kit | selesai | 2.17.0 |
| 4 — AI writer + mode VPS | selesai | 2.18.0 |
| 5 — Pemolesan | belum | |

Panduan menjalankan server Fase 1: `docs/webui/serve.md`.

**Pembaruan UI (DESIGN.md).** Frontend lama dibangun ulang menjadi satu berkas
`webui_assets/index.html` tanpa framework sesuai `DESIGN.md`: shell 100vh (48/256/340/32),
naskah 68ch 18px/1.85, tema dan font via `data-theme`/`data-font`, editor textarea +
lapis codex, toolbar AI mengambang, kartu diff, codex/panduan suara/snapshot di inspector,
ekspor lewat `POST /api/publish`, serta Mode Zen. Endpoint baru: `GET /api/bootstrap`,
`GET/PUT /api/chapters/<id>`, `POST /api/chapters`, `PUT /api/codex`,
`POST /api/snapshots[/restore]`, `POST /api/ai/transform` (SSE), `POST /api/publish`,
`POST /api/detect`. Snapshot UI disimpan di `.novel_history/`; direktori lama
`.novel-history/` dipertahankan untuk penulisan ulang yang sudah ada.

**Proyek lama tanpa codex.** Proyek yang dibuat sebelum field `codex` ada tidak
punya entri codex maupun `voice_guide`; isinya sebenarnya ada di `bible/`.
`GET /api/bootstrap` kini menurunkan codex dari `bible/characters` (satu berkas
bisa berisi banyak tokoh lewat heading `##`), `bible/world` (lokasi), dan
bagian istilah/pilihan kata `canon-glossary.md` (lore), serta `voice_guide` dari
berkas `voice_card` atau `bible/voice-penulis.md`. Hasilnya hanya dibaca —
`codex_source`/`voice_source` bernilai `bible` dan UI menampilkan tombol
**Impor dari Bible** (`POST /api/codex/import`, wajib `replace: true` bila codex
sudah berisi) untuk menyimpannya ke `novel.json`. `POST /api/ai/transform`
memakai fallback yang sama, jadi konteks AI ikut mengenal tokoh dari Bible.
Panel snapshot juga membaca format lama `.novel-history/chapters/<bab>/<cap>.md`
(`source: "legacy"`) dan bisa memulihkannya tanpa memindahkan berkas.

**Kelompok A (DESIGN.md terbaru).** Empat celah yang diwajibkan spesifikasi kini
tertutup:

- **Kontrol tipografi.** Popover `Aa` di header memberi `A-`/`A+` (16-22 px),
  spasi baris 1.6/1.85/2.0, dan lebar 64/68/72ch. Nilai disimpan di
  `localStorage` lalu dipasang sebagai `--prose-size`, `--prose-leading`, dan
  `--prose-measure` di `#workspace`, sehingga lapis codex dan textarea selalu
  memakai ukuran yang sama, termasuk di Mode Zen.
- **Kembangkan Adegan (`expand`).** Aksi seleksi kelima membaca
  `scenes/bab-NN.md` (atau field `scenes` dari permintaan), lalu menyusun prompt
  berisi kartu adegan + codex + kerangka di editor. Tanpa kartu adegan endpoint
  menjawab 404 `adegan_kosong` dengan petunjuk `novel cards N --plan`. Hasilnya
  tetap masuk kartu diff; naskah hanya berubah setelah penulis menekan tombol.
- **Pengaturan LLM (BYOK).** Kartu di inspector memakai `GET /api/settings`,
  `POST /api/settings/llm` (base URL, model, kunci opsional, hapus kunci), dan
  `POST /api/settings/test`. Kunci hanya pernah dikirim ke server, tidak pernah
  dikembalikan ke browser.
- **Ekspor Markdown.** Opsi `md` pada `POST /api/publish`: `scope: "chapter"`
  menyalin `chapters/bab-NN.md` ke `output/<basename>-bab-NN.md` tanpa pandoc,
  sedangkan `scope: "book"` memakai `novel build` yang sudah ada.

**Kelompok B (penguatan AI kontekstual).** Empat penambahan, semuanya di jalur
yang sudah ada:

- **Konteks Codex dua lapis.** `writer.extract_codex_context` memilih entitas
  yang namanya/aliasnya ada di dalam seleksi (`direct`) lalu entitas yang hanya
  muncul di ±1.200 karakter sekitar seleksi (`nearby`, diurutkan menurut jarak
  ke seleksi). Batasnya 12 entri / 2.400 karakter. Prompt menandai keduanya
  dengan `[LANGSUNG DISEBUT DI SELEKSI]` dan `[SEDANG DIBAHAS DI ADEGAN
  SEKITAR]`, sehingga kalimat yang hanya memakai kata ganti "ia" tetap membawa
  profil tokoh yang tepat dari paragraf tetangga.
- **Event SSE pertama.** `POST /api/ai/transform` kini mengirim
  `event: codex_context` berisi `entries: [{id, name, type, summary, reason}]`
  sebelum `start` dan token pertama. Kartu diff menampilkannya sebagai pill
  `langsung`/`sekitar` di kepala kartu.
- **Tiga variasi untuk `show` dan `sensory`.** `writer.instruksi_mode` meminta
  marker `===VARIASI_1===`, `===VARIASI_2===`, `===VARIASI_3===` dengan sudut
  berbeda (show: gestur, subteks dialog, objek/atmosfer; sensory: auditif dan
  taktil, olfaktori dan suhu, visual mikro dan cahaya). `pisah_variasi` membaca
  marker baru dan marker lama `---VARIANT---`. Kartu diff mengisi tab 1/2/3
  bertahap selama stream berjalan.
- **Usulan editable + sisip frasa.** Kotak usulan menjadi `<textarea>`;
  menyeleksi potongan di dalamnya memunculkan **Sisipkan Frasa Terpilih**, yang
  menyalin hanya kata terpilih ke akhir seleksi asli setelah snapshot. `Ganti
  Teks` dan `Sisipkan di Bawah` tetap ada dan memakai isi kotak yang sudah
  diedit.
- **Profil Codex untuk `novel write`.** Perintah CLI memindai judul bab,
  sinopsis, kartu adegan `scenes/bab-NN.md`, dan ringkasan kalimat pembuka/penutup
  bab sebelumnya; entitas yang muncul disuntik sebagai bagian
  `## Profil Codex yang relevan` (peran, penampilan, cara bicara, relasi) dengan
  batas 3.000 karakter.

**Kelompok C (pohon tiga tingkat + pemeriksa kontinuitas).** Dua penambahan:

- **Pohon navigasi dan kartu adegan.** `webui.parse_scene_cards` membaca
  `scenes/bab-NN.md` (kunci field dicocokkan per awalan, karena template menulis
  `- Hasil (ya, tapi / tidak, dan):`). `GET /api/bootstrap` dan
  `GET /api/chapters/<id>` membawa `scenes`, dan binder kiri menjadi tiga tingkat
  (`Novel → Bab → Adegan`) dengan tombol lipat per bab. Klik adegan memuat babnya
  lalu membuka Kartu Adegan read-only di atas naskah; tidak ada teks yang
  disuntik ke `chapters/`.
- **Pemeriksa kontinuitas.** `writer.kumpulkan_konteks_audit` merakit naskah,
  blok Codex relevan, timeline sampai bab itu, tabel Plot Threads, dan ringkasan
  bab sebelumnya. `writer.klasifikasi_benang` memisahkan benang terbuka,
  tertutup, dan **campuran** — baris seperti `Tertutup — dialihkan` tetap
  dipertahankan karena masih menjadi rujukan. `POST /api/continuity/estimate`
  menghitung token dan biaya dari tabel `writer.HARGA_MODEL` tanpa memanggil
  API (model tak dikenal menghasilkan `price: null`), sedangkan
  `POST /api/continuity/check` memanggil model aktif atau model audit pilihan
  dan mengembalikan temuan terstruktur. Tombol **Lompat ke Kutipan** hanya
  memilih dan menggulirkan editor; **Abaikan** disimpan di `localStorage` per
  proyek dan bab, tanpa field baru di `novel.json`.

**Kelompok D1 (ergonomi editor & audit lokal).** Tiga penambahan, semuanya
tanpa API berbayar:

- **Mesin tik.** Tombol di bar tipografi (`ncw.editor.typewriter`) menambah
  `50vh` ruang bawah pada kontainer gulir dan memusatkan baris kursor di `50%`
  tinggi viewport memakai cermin offscreen yang sudah ada. Warna teks
  `#editor-textarea` tetap opak supaya lapis bayangan tidak memantul.
- **Papan catatan revisi.** `GET /api/notes` memindai `chapters/bab-*.md` urut
  nomor untuk komentar `<!-- ... -->` (komentar kosong dilewati, batas 500).
  Daftar di tab Asisten dikelompokkan per bab; klik memuat bab lalu memanggil
  `jumpToQuote` pada komentar mentah tanpa menandai kotor atau menulis berkas.
- **Cek diksi offline.** `[data-testid="toggle-diction-check"]` menyorot
  pengulangan kata non-stopword (≥ 4 huruf) dalam jendela 100 kata dan kata
  tongkat dari `novel.json["crutch_words"]` sebagai garis putus-putus di
  `#editor-backdrop`. Daftar kata tongkat bisa ditambah/dihapus dari UI; server
  menormalkan (trim, dedupe tanpa peduli huruf besar, maksimum 100 kata) dan
  menolak nilai yang bukan daftar.

**Kelompok D2 (refactor aman + matriks kehadiran).** Dua penambahan:

- **Refactor dua langkah.** `POST /api/refactor/preview` mencocokkan nama pada
  batas kata (`\b`) di `chapters/`, opsional `scenes/` dan `novel.json`, lalu
  mengembalikan jumlah serta cuplikan baris tanpa menulis. `POST
  /api/refactor/apply` menghitung ulang rencana, menyalin setiap berkas
  terdampak ke `.novel_history/refactor/<stamp>/<path relatif>` dan
  memverifikasi cadangan **sebelum** menulis, lalu mengganti secara atomik.
  `novel.json` diubah secara struktural supaya kunci dan sintaks JSON tidak
  rusak. Nama kosong, terlalu panjang, sama, atau tanpa kecocokan ditolak 400.
- **Matriks kehadiran.** `GET /api/analytics/presence` menghitung kemunculan
  tiap tokoh Codex dan aliasnya per bab (tanpa peduli huruf besar, pada batas
  kata), lalu melaporkan `counts`, `total`, dan `max_gap` — rentang bab
  terpanjang tanpa kemunculan, termasuk awal dan akhir. Inspector merender
  tabel `Character x Chapter`; sel kosong tetap redup, `max_gap > 3` diberi
  tanda `!`, dan klik sel membuka bab tersebut.

## Keputusan yang sudah dikunci

| # | Keputusan | Alasan | Konsekuensi |
|---|---|---|---|
| K1 | AI mode **single-shot** per bab, bukan agent loop | murah, bisa diaudit, tidak ada aksi tak terduga | satu permintaan = satu draf di `drafts/` |
| K2 | **Dua artefak** distribusi | agent tidak butuh server; guard scan tetap ringan | skill bundle tanpa `webui.py`; app bundle penuh |
| K3 | Kredensial LLM/Pangram **server-level** (`~/.config/novel-co-writer/env`) | tidak ikut tersalin bersama proyek, tidak pernah ke browser | UI hanya menampilkan status + tombol tes |
| K4 | Editor = **markdown sumber**, preview via pandoc | sumber kebenaran harus sama dengan yang dibaca CLI | tanpa WYSIWYG, tanpa parser JS |
| K5 | Tulis hanya ke **allowlist path** | `novel.py`/`data/` ikut di folder proyek setelah init | endpoint tulis tidak bisa merusak runtime |
| K6 | Eksekusi perintah lewat **`run(argv)`** yang sama dengan CLI | satu sumber logika, pesan dan kode keluar identik | Fase 0 wajib selesai sebelum server ada |
| K7 | **Single-user**, tanpa akun/role | skala pemakaian nyata satu penulis | multi-tenant eksplisit non-goal |

## Fase 0 — Hardening core (tanpa HTTP)

Tujuan: menyiapkan fondasi supaya eksekusi perintah bisa dipanggil dari mana pun dengan aman.

| # | Pekerjaan | Berkas | Selesai bila |
|---|---|---|---|
| 0.1 | `main(argv)` + `run(argv) -> (kode, stdout, stderr)`, menangkap `SystemExit` dan `BrokenPipeError` | `novel.py` | `run(["context","0"])` mengembalikan kode 1 + pesan, tanpa traceback |
| 0.2 | Satu helper tulis atomik (tmp dotfile + `os.replace` + retry Windows); `novel.tulis` mendelegasikan ke `publishing.tulis` | `novel.py`, `publishing.py` | Tes gagal-tulis: isi lama utuh, tidak ada `.novel-tmp` tertinggal |
| 0.3 | `kunci_proyek(akar)` lintas-proses: `fcntl.flock` (POSIX), fallback `O_EXCL` + stale timeout (Windows) | `publishing.py` | Dua proses `check` paralel terserialisasi; tes timeout |
| 0.4 | `baca_berkas(path) -> (isi, sha256, mtime)` untuk precondition `If-Match` | `publishing.py` | Hash berubah saat isi berubah, stabil saat tidak |
| 0.5 | `.gitignore` proyek: `.novel.lock`, `*.novel-tmp`, `.novel-history/` | `novel.py` (init) | `init` menghasilkan entri baru |
| 0.6 | Dokumentasi: `docs/architecture.md` bagian "Lapisan I/O" | docs | Arsitektur menyebut run/lock/atomic |

Ukuran: M. Risiko: rendah. Ini pekerjaan yang tidak terlihat di UI tetapi menentukan sisanya.

## Fase 1 — Server + API baca

Tujuan: server yang hanya membaca, di localhost, dengan kontrak API yang final.

| # | Pekerjaan | Berkas | Selesai bila |
|---|---|---|---|
| 1.1 | `webui.py` + `ThreadingHTTPServer`, handler routing kecil (tanpa framework) | `webui.py` | `python3 webui.py --port 8080` menyajikan halaman |
| 1.2 | Entry point terpisah `novel-web` (tidak menambah impor ke `novel.py`); opsional delegasi `novel serve` dengan import lazy | `pyproject.toml`, `webui.py` | `py_compile` tetap cepat; `novel.py --help` tanpa impor HTTP |
| 1.3 | Endpoint baca: `GET /api/project`, `/api/tree`, `/api/file`, `/api/context?bab=N`, `/api/check` (job) | `webui.py` | Kontrak di tabel bawah terpenuhi |
| 1.4 | Guard: Host/Origin check, path allowlist baca, `is_relative_to` | `webui.py` | Tes traversal (`../`, symlink) ditolak 400/403 |
| 1.5 | Aset statis dari `webui_assets/` lewat `_aset()` | `webui_assets/` | Jalan dari repo maupun setelah pip install |
| 1.6 | Tes handler: server di port 0 + `urllib` di CI | `tests/test_webui.py` | CI lulus tanpa jaringan luar |

Ukuran: M. Risiko: sedang (desain API, bukan teknologinya).

## Fase 2 — Editor dan panel konteks

Tujuan: bisa menulis dan memeriksa dari browser tanpa kehilangan kontrol versi.

| # | Pekerjaan | Berkas | Selesai bila |
|---|---|---|---|
| 2.1 | `PUT /api/file` dengan `If-Match` (hash/mtime) → 409 saat konflik; hanya path allowlist tulis | `webui.py` | Dua tab tidak saling menimpa; tes konflik |
| 2.2 | Editor teks + preview markdown memakai `pandoc -f markdown -t html` di server | `webui.py`, `webui_assets/` | Preview sama dengan hasil `build` |
| 2.3 | Panel konteks: tombol `context N`, slider `--maks-kata`, hasil bisa disalin | `webui_assets/` | Satu klik menghasilkan paket konteks bab aktif |
| 2.4 | Panel check: jalankan `check --ringkas`, daftar masalah bisa diklik ke baris | `webui_assets/` | Klik masalah memindahkan kursor editor |
| 2.5 | Auto-snapshot sebelum aksi destruktif (restore, build) | `webui.py` | `revisions/` bertambah sebelum aksi |
| 2.6 | Indikator simpan: mengetik → "belum disimpan", debounce 1,5 dtk, Ctrl/Cmd+S langsung | `webui_assets/` | Tidak ada kehilangan data saat tab ditutup (beforeunload) |

Ukuran: L. Risiko: tinggi (editor adalah tempat bug paling mahal).

## Fase 3 — Job pipeline dan publish kit

| # | Pekerjaan | Berkas | Selesai bila |
|---|---|---|---|
| 3.1 | Job model: `POST /api/run` → `job_id`, `GET /api/jobs/{id}` (log bertahap), `POST /api/jobs/{id}/cancel` | `webui.py` | `build`, `pdf`, `validate` tidak memblokir UI |
| 3.2 | Profil serial: `novel serial <bab> --format html\|pdf --profil <nama>` | `publishing.py` | HTML bersih + PDF mini dari alur pandoc yang ada |
| 3.3 | Panel Publish Kit: HTML siap tempel, penghitung kata, tombol salin rich text + fallback | `webui_assets/` | Berfungsi di localhost dan di http (fallback) |
| 3.4 | Riwayat job + tombol ulangi | `webui_assets/` | Log bisa disalin untuk laporan bug |

Ukuran: M. Risiko: sedang (cancel/timeout, clipboard di non-secure context).

## Fase 4 — Penulis AI opsional, plus mode VPS

> Catatan untuk penulis dokumen: jangan menulis kata "dan" tepat sebelum kata "mode".
> Scanner skill Hermes membacanya sebagai pola jailbreak DAN-mode (CRITICAL) sehingga
> seluruh bundel berubah jadi `dangerous` dan tidak bisa dipasang. Ada tes yang menjaga ini.

| # | Pekerjaan | Berkas | Selesai bila |
|---|---|---|---|
| 4.1 | `writer.py` (pola `detect.py`, `urllib`): satu panggilan per bab, kirim SKILL.md + paket konteks, hasil ke `drafts/bab-NN.md` | `writer.py` | Tidak pernah menulis langsung ke `chapters/`; satu draf per permintaan |
| 4.2 | Diff draf vs bab, tombol promote setelah `check` bersih | `webui.py`, `webui_assets/` | Promote butuh konfirmasi eksplisit |
| 4.3 | Token wajib untuk `--host 0.0.0.0`, dibandingkan `hmac.compare_digest`, disimpan di `~/.config/novel-co-writer/env` | `webui.py` | Server menolak jalan tanpa token |
| 4.4 | Dokumentasi TLS + reverse proxy (Caddy/nginx), plus opsi SSH tunnel | `docs/webui/deploy.md` | Panduan bisa diikuti tanpa mengekspos token di http |

Ukuran: M. Risiko: tinggi (kredensial, biaya API).

## Fase 5 — Pemolesan

- Multi-proyek: `/api/projects`, buka/tutup proyek, lock per proyek.
- Command palette (Ctrl/Cmd+K) berisi semua subperintah CLI.
- Tema terang/gelap, tipografi baca, ukuran font, lebar kolom.
- Aksesibilitas: fokus terlihat, `aria-live` untuk status job, kontras AA.
- Onboarding: proyek pertama, isi bible, tombol "buat bab 1".
- Ekspor/impor setelan UI (bukan state proyek).

Ukuran: M. Risiko: rendah.

## Kontrak API (target)

| Metode | Path | Isi | Hasil |
|---|---|---|---|
| GET | `/api/project` | — | `{judul, penulis, bahasa, akar, bab: n}` |
| GET | `/api/tree` | `?proyek=` | pohon `chapters/`, `bible/`, `scenes/`, `output/` |
| GET | `/api/file` | `?path=` | `{isi, hash, mtime}` |
| PUT | `/api/file` | `{path, isi, if_match}` | 200 atau 409 + isi terbaru |
| POST | `/api/run` | `{cmd, args[]}` | `{job_id}` |
| GET | `/api/jobs/{id}` | — | `{status, log[], kode}` |
| GET | `/api/context` | `?bab=&maks_kata=` | `{isi, kata}` |
| POST | `/api/snapshot` | `{label}` | `{nama}` |
| GET | `/api/serial/{bab}` | `?profil=&format=` | HTML atau berkas PDF |

Aturan: semua respons `application/json` kecuali aset statis dan PDF; semua error memakai bentuk `{error: {kode, pesan}}` dengan pesan bahasa Indonesia yang sama seperti CLI.

## Distribusi dua artefak

| Artefak | Isi | Pemasangan | Untuk |
|---|---|---|---|
| Skill bundle | `SKILL.md`, `docs/`, `references/`, `templates/`, `data/`, CLI (`novel.py`, `publishing.py`, `detect.py`), `tests/` | `hermes skills install`, `install.sh`, salin folder | agent (Hermes, Claude Code, OpenCode) |
| App bundle | seluruh skill bundle **+** `webui.py`, `webui_assets/`, `tests/test_webui.py` | `pip install novel-co-writer`, `install.sh --with-web`, rilis zip | manusia yang memakai browser |

Konsekuensi teknis:
- `scripts/sync_skill.py` mendapat daftar abaikan untuk `webui.py` dan `webui_assets/` supaya mirror skill tetap ramping (guard scan tetap "safe", jumlah berkas tidak melonjak).
- `pyproject.toml`: `py-modules` boleh memuat `webui`, tetapi `data-files` aset web hanya untuk app bundle.
- `webui.py` tidak diimpor oleh `novel.py` (tidak ada biaya startup CLI); entry point sendiri `novel-web`, atau `novel serve` dengan import lazy.

## Yang dibutuhkan (checklist)

Teknis:
- Python 3.9+ (sama seperti sekarang), pandoc untuk build/preview, epubcheck + Java opsional, tectonic/xelatex opsional.
- Browser modern. Clipboard API hanya untuk tombol salin rich text, dengan fallback non-secure context.

Perubahan repo:
- `webui.py`, `webui_assets/`, `tests/test_webui.py`, `docs/webui/*`.
- `pyproject.toml`: `py-modules` + `data-files` + entry point `novel-web`.
- `install.sh`: mode `--with-web`; `scripts/sync_skill.py`: abaikan berkas web.
- CI: `py_compile webui.py` dan `python tests/test_webui.py` (server di port 0, tanpa jaringan luar).
- `.gitignore` proyek: `.novel.lock`, `*.novel-tmp`, `.novel-history/`.

Kredensial (K3):
- `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` dan `PANGRAM_API_KEY`, `PANGRAM_BASE_URL` dibaca dari env proses → `~/.config/novel-co-writer/env` (chmod 600) → `.env` proyek, urutan itu.
- UI hanya menampilkan ada/tidak ada + 4 karakter terakhir; tidak pernah mengirim nilai kunci ke browser setelah disimpan.
- Tombol "Tes koneksi" memanggil endpoint ringan (`/models`) untuk memastikan base URL dan kunci cocok.

## Definisi selesai Fase 0 (harus lulus sebelum server dibuat)

| Tes | Bukti |
|---|---|
| `run(["context","0"])` | kode 1, pesan "Nomor bab", tidak ada traceback |
| `run(["--help"])` | kode 0, teks bantuan di stdout |
| `run(["perintah-tidak-ada"])` | kode 2, pesan argparse di stderr |
| Tulis gagal di tengah | isi lama utuh, tidak ada berkas `.novel-tmp` tertinggal |
| Dua lock bersamaan | yang kedua gagal dengan `TimeoutError` setelah batas waktu |
| `baca_berkas` | hash berubah saat isi berubah, sama saat isi sama |
| `init` | `.gitignore` memuat `.novel.lock`, `*.novel-tmp`, `.novel-history/` |
| Suite lama | 28 unit test + 4 smoke tetap hijau |

## Yang tidak akan dibuat

- Dashboard grafik, notifikasi, gamifikasi.
- Editor WYSIWYG atau penyimpanan HTML.
- Kolaborasi realtime, akun, multi-tenant.
- Agent loop yang menjalankan perintah sendiri tanpa persetujuan.
- Sinkronisasi cloud atau database.

## Non-goal (dijaga agar tidak melebar)
- Tanpa database, tanpa akun/multi-tenant, tanpa kolaborasi realtime, tanpa sinkronisasi cloud, tanpa framework JS.

## Definisi selesai per fase

Fase 0: semua suite lama hijau + 4 tes baru (atomic, lock, run, precondition).
Fase 1: halaman terbuka, tree dan berkas terbaca, traversal ditolak, tes CI hijau.
Fase 2: menulis bab dari browser, konflik terdeteksi, check bisa diklik.
Fase 3: build dan serial jalan sebagai job, publish kit bisa disalin.
Fase 4: writer hanya menulis draf, VPS menolak tanpa token.
Fase 5: navigasi tanpa mouse untuk alur per bab.
