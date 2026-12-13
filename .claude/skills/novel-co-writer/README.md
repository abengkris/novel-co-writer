<p align="center">
  <img src="docs/assets/ncw-logo.svg" width="96" height="96" alt="Novel Co-Writer">
</p>

# Novel Co-Writer

English quickstart: [`README.en.md`](README.en.md).

Alat untuk menulis novel secara konsisten: bible terpisah, pemeriksa suara dan fakta, kit menulis ulang, dan ekspor ke Markdown, DOCX, EPUB.

## Pasang

Salin folder ini ke direktori skill agent, atau pakai langsung:

```bash
python3 novel.py --help
```

Butuh Python 3.9+ dan `pandoc`.

## MCP Market dan folder skill

Akar repo adalah sumber proyek. Paket skill yang bisa diimpor MCP Market ada di:

```text
skills/novel-co-writer/
```

Impor lewat GitHub dengan URL:

```text
https://github.com/abengkris/novel-co-writer/tree/main/skills/novel-co-writer
```

Ada salinan yang sama di `.claude/skills/novel-co-writer/` untuk Claude Code. Keduanya dihasilkan dari akar repo oleh `scripts/sync_skill.py`.

Folder skill berisi `SKILL.md` di akarnya. Jangan menunjuk ke akar repo untuk import skill.

`chapters/`, `bible/`, `assets/`, `output/`, dan `scenes/` adalah folder **proyek novel** yang dibuat oleh `novel init`. Folder itu tidak ada di paket skill, kecuali sebagai template di `templates/` dan contoh di `examples/`.

## Pasang ke agent

| Agent | Perintah |
|---|---|
| OpenCode | `./install.sh ~/.config/opencode/skills` |
| Claude Code | `./install.sh ~/.claude/skills` |
| Hermes | `./install.sh ~/.hermes/skills/creative` |
| Agent lain | salin `skills/novel-co-writer/` ke folder skill |

`SKILL.md` adalah format Agent Skills, bukan format khusus Claude. Isi paketnya sama untuk semua agent.

### Pasang lewat Skills Hub Hermes

```bash
hermes skills install abengkris/novel-co-writer/skills/novel-co-writer
```

Pakai identifier GitHub tiga bagian itu, bukan URL `SKILL.md` mentah. Pemasangan lewat URL langsung hanya mengambil `SKILL.md` beserta `references/`, `templates/`, `scripts/`, dan `assets/` yang ditautkan, sedangkan paket ini butuh `novel.py`, `data/`, dan `docs/` di akar folder skill. Identifier GitHub mengunduh seluruh isi folder skill, jadi CLI-nya ikut terpasang.

## Web UI

Web UI adalah app bundle: tidak ikut paket skill, dipasang dari repo atau pip.

```bash
python3 webui.py --dir ./buku --port 8080
# buka http://127.0.0.1:8080/
```

Web UI berjalan lokal dari repo atau pip: membaca bab, menyunting berkas yang
diizinkan (dengan cek `if_match` dan riwayat versi), memicu perintah berat sebagai
**background job** yang bisa dipantau dan dibatalkan (termasuk `write` opsional), dan
menjalankan `check`. Saat di-bind ke luar `127.0.0.1`, server mewajibkan token Bearer
(minimal 16 karakter). Detail endpoint, token, job, dan batasan ada di
`docs/webui/serve.md`; cara mengeksposnya dengan aman (TLS/reverse-proxy, systemd) di
`docs/webui/deploy.md`; rencana lengkapnya di `docs/webui/roadmap.md`.

## Pasang lewat pip

```bash
pip install novel-co-writer       # dari PyPI
pip install -e .                  # dari klon repo: modul mengikuti repo
novel --help
```

Pasang di dalam virtual environment; Debian/Ubuntu menolak `pip install` ke
Python sistem (`EXTERNALLY-MANAGED`). Kalau versi terbaru belum terbit di PyPI,
pasang langsung dari tag Git:

```bash
pip install "git+https://github.com/abengkris/novel-co-writer.git@v2.37.0"
```

Cara utama tetap `./install.sh` atau menjalankan `novel.py` langsung. Pemasangan pip berguna untuk memakai perintah `novel` dari mana saja.

## Mulai

```bash
novel init ./novel-baru --title "Judul" --author "Nama" --lang id
cd novel-baru
novel doctor
```

Dari clone repo tanpa pemasangan, ganti `novel` dengan
`python3 /path/ke/novel-co-writer/novel.py --dir .`. Kode tidak disalin ke proyek;
`init --vendored` memilih proyek mandiri.

Isi `bible/`, tulis `chapters/bab-01.md`, lalu:

```bash
novel check
novel build
```

Hasil ada di `output/`.

## Perintah

| Perintah | Fungsi |
|---|---|
| `init` | Buat proyek baru |
| `doctor` | Cek prasyarat |
| `check` | Cek fakta dan ejaan; saran gaya terpisah |
| `build` | Hasilkan md, docx, epub |
| `compare` | Bandingkan dua versi |
| `kit` | Kerangka kit menulis ulang |
| `snapshot` | Snapshot dan restore |
| `cold-read` | Berkas untuk pembaca baru |
| `review` | Checklist review bab |
| `cards` | Kartu adegan dan rencana |
| `outline` | Outline bab dan seluruh buku |
| `pacing` | Pacing blueprint seluruh buku |
| `context` | Paket konteks untuk menulis satu bab |
| `pitch` | Logline, blurb, sinopsis, query |
| `package` | Materi depan dan belakang (`--force` untuk menimpa) |
| `report` | Laporan naskah |
| `validate` | Validasi EPUB |
| `pdf` | PDF cetak |
| `serial` | Paket serial per platform di `output/serial/<profil>/` (Markdown, HTML, teks, PDF; `--force` untuk menimpa) |
| `promote` | Pindahkan draf ke `chapters/` setelah dicek |
| `write` | Draf bab lewat LLM (opsional, ke `drafts/`) |

## Dokumentasi

- `docs/roadmap.md`: arah produk 2.31 sampai 3.0 dan kriteria siap pakai.
- `docs/install.md`: pasang di OpenCode, Claude Code, Claude.ai, Hermes, dan agent lain.
- `docs/commands.md`: referensi semua perintah.
- `docs/cold-read.md`: cold read untuk pembaca baru.
- `docs/revision.md`: checklist review, tension map, dan snapshot.
- `docs/pitch.md`: logline, sinopsis, dan query letter.
- `docs/planning.md`: kartu adegan, kurva tension, dan pacing blueprint.
- `docs/publishing.md`: field `.ncw/publishing.json`, sampul, ISBN, cetak.
- `docs/serial.md`: paket per platform dan panduan tempel ke Wattpad, Karyakarsa, WebNovel, RoyalRoad.
- `docs/troubleshooting.md`: pandoc, epubcheck, LaTeX, pip.
- `docs/architecture.md`: peta berkas dan cara menambah fitur.
- `docs/riset.md`: ledger riset dan aturan sumber.
- `docs/detect.md`: deteksi AI Pangram lewat API dan MCP. Eksperimen saja: bahasa Indonesia belum didukung, jadi skornya tidak dipakai sebagai putusan.
- `docs/webui/serve.md`: endpoint Web UI, token, job (timeout/pembatalan), dan batasan.
- `docs/webui/deploy.md`: mengekspos Web UI dengan aman (TLS/reverse-proxy, systemd, token).
- `CONTRIBUTING.md`: aturan kontribusi dan cara menjalankan unit test + smoke test.
- `ATTRIBUTION.md`: sumber KBBI, EYD, dan alat eksternal.

## Prinsip

- Bible adalah canon.
- Satu fakta, satu tempat.
- Penulis memutuskan, agent mengerjakan.
- Tidak ada trik mengecoh detektor.

Lisensi MIT.
