# Instalasi dan Pemakaian

Novel Co-Writer adalah skill berbasis `SKILL.md` plus CLI Python. Agent yang bisa membaca berkas dan menjalankan shell mendapat fitur penuh. Agent yang hanya bisa membaca teks tetap bisa memakai panduannya, tetapi tidak bisa menjalankan `build`, `validate`, atau `pdf`.

## Kebutuhan

| Alat | Wajib | Untuk |
|---|---|---|
| Python 3.9+ | Ya | CLI |
| pandoc | Ya | build md/docx/epub |
| epubcheck + Java | Tidak | validate |
| xelatex, lualatex, atau tectonic | Tidak | pdf |
| API key Pangram | Tidak | detect |

## pip install

```bash
pip install novel-co-writer       # dari PyPI
pip install .                     # dari klon lokal, pemakaian biasa
pip install -e .                  # dari klon lokal, pengembangan
novel --version
novel init ./buku --title "Judul" --author "Nama"
novel-web --dir ./buku --port 8080
```

Pasang selalu di dalam virtual environment. Debian/Ubuntu menandai Python
sistemnya `EXTERNALLY-MANAGED`, jadi `pip install` ke sana ditolak; kalau
`python3 -m venv` mengeluh "ensurepip is not available", pasang dulu
`apt-get install python3-venv` (atau pakai `pipx`).

Jangan pakai `--no-build-isolation` di venv yang baru dibuat: venv belum punya
`setuptools`, sehingga build galat `BackendUnavailable`. Biarkan build
isolation bawaan; `setuptools` diunduh otomatis.

Kalau belum mau menunggu rilis PyPI, pasang langsung dari repo pada tag tertentu:

```bash
pip install "git+https://github.com/abengkris/novel-co-writer.git@v2.37.0"
```

Paket memasang dua perintah: `novel` dan `novel-web`. Karena modulnya top-level
(bukan package), `templates/`, `data/`, dan `webui_assets/` dikirim sebagai
data-files ke `share/novel-co-writer/` di prefix Python. Keduanya dicari oleh
`project_paths.data_share_dirs()`: pertama di samping modul (repo), lalu di
skema "data" milik Python. Skema itu berbeda antar distro — pada Debian/Ubuntu
`pip` menaruh data-files di `/usr/local/share`, bukan `/usr/share`.

Kalau `novel init` mengeluh template tidak ditemukan pada pemasangan non-editable,
berarti data-files tidak ikut terpasang — pasang ulang tanpa `--no-data` dan
pastikan `pip show -f novel-co-writer` memuat `share/novel-co-writer/templates`.

## MCP Market

MCP Market mengimpor satu folder skill, bukan seluruh repo. Paket skill ada di:

```text
https://github.com/abengkris/novel-co-writer/tree/main/skills/novel-co-writer
```

Tempel URL itu di **Skills → Add skill → Import from GitHub**. Folder tersebut berisi `SKILL.md` di akarnya, plus `data/`, `templates/`, `references/`, `docs/`, `examples/`, dan `tests/`.

Salinan yang sama ada di `.claude/skills/novel-co-writer/` untuk Claude Code. Keduanya dihasilkan dari akar repo.

Akar repo bukan folder skill untuk MCP Market. Akar repo adalah sumber proyek, CI, dan skrip sinkronisasi.

## Repo, skill, dan proyek novel

Tiga hal yang berbeda:

| Lokasi | Isi |
|---|---|
| Akar repo | Sumber utama, README, CI, `scripts/sync_skill.py` |
| `skills/novel-co-writer/` | Paket skill netral untuk MCP Market dan agent lain |
| `.claude/skills/novel-co-writer/` | Salinan paket untuk Claude Code |
| Proyek novel | `chapters/`, `bible/`, `assets/`, `output/`, `scenes/` yang dibuat `novel init` |

`chapters/` dan `bible/` bukan isi paket skill. Yang ada di paket skill adalah `templates/chapters/` dan `templates/bible/` untuk membuat proyek baru.

Setelah mengubah berkas skill di akar repo, jalankan:

```bash
python3 scripts/sync_skill.py
```

CI memeriksa apakah kedua folder salinan masih sinkron.

## Pasang per agent

| Agent | Target | Perintah |
|---|---|---|
| OpenCode | `~/.config/opencode/skills/novel-co-writer` | `./install.sh ~/.config/opencode/skills` |
| Claude Code | `~/.claude/skills/novel-co-writer` | `./install.sh ~/.claude/skills` |
| Hermes | `~/.hermes/skills/creative/novel-co-writer` | `./install.sh ~/.hermes/skills/creative` |
| Agent lain | folder skill masing-masing | salin `skills/novel-co-writer/` |

Isi `SKILL.md` sama untuk semua agent. Yang berbeda hanya lokasi pemasangan.

## Cara universal

```bash
git clone https://github.com/abengkris/novel-co-writer.git
cd novel-co-writer
./install.sh ~/.config/opencode/skills
```

Ganti target sesuai agent. Folder tujuan harus berisi `SKILL.md` di akarnya, bukan folder bersarang.

## OpenCode

Global:

```bash
git clone https://github.com/abengkris/novel-co-writer.git \
  ~/.config/opencode/skills/novel-co-writer
```

Atau:

```bash
git clone https://github.com/abengkris/novel-co-writer.git /tmp/ncw
/tmp/ncw/install.sh ~/.config/opencode/skills
```

Mulai sesi baru, lalu panggil `@novel-co-writer` atau minta agent memakai skill itu. OpenCode bisa menjalankan seluruh CLI.

## Claude Code

```bash
mkdir -p ~/.claude/skills
git clone https://github.com/abengkris/novel-co-writer.git \
  ~/.claude/skills/novel-co-writer
```

Untuk satu proyek saja, pasang di `.claude/skills/novel-co-writer` di dalam repo proyek.

Claude Code punya shell, jadi `check`, `build`, `validate`, dan `pdf` bisa dijalankan.

## Claude.ai

Claude.ai menerima skill lewat unggahan, bukan clone langsung.

1. Dari dalam folder repo:

```bash
zip -r novel-co-writer.zip .
```

2. Buka Settings, lalu Capabilities, lalu Skills.
3. Unggah `novel-co-writer.zip`.
4. Pastikan `SKILL.md` ada di akar zip, bukan di dalam subfolder tambahan.

Claude.ai tidak menjalankan perintah shell di komputermu. Artinya skill ini berguna untuk panduan menulis, tetapi `build`, `validate`, `pdf`, dan `detect` tidak bisa dijalankan di sana. Untuk pipeline lengkap, pakai Claude Code, OpenCode, atau Hermes.

## Hermes

Cara tercepat, lewat Skills Hub:

```bash
hermes skills install abengkris/novel-co-writer/skills/novel-co-writer
```

Identifier tiga bagian (`pemilik/repo/folder-skill`) mengunduh seluruh isi folder skill, termasuk `novel.py`, `data/`, `templates/`, dan `docs/`. Jangan pakai URL `SKILL.md` mentah: jalur URL hanya mengunduh `SKILL.md` plus berkas pendukung yang ditautkan di dalamnya, sehingga CLI `novel.py` tidak ikut dan skill jadi tidak bisa dipakai.

Atau clone manual:

```bash
mkdir -p ~/.hermes/skills
git clone https://github.com/abengkris/novel-co-writer.git \
  ~/.hermes/skills/novel-co-writer
```

Atau letakkan di kategori:

```bash
git clone https://github.com/abengkris/novel-co-writer.git \
  ~/.hermes/skills/creative/novel-co-writer
```

Mulai ulang sesi Hermes. Hermes punya shell, jadi seluruh CLI bisa dipakai.

## Agent lain

- **Cursor, Codex, Gemini CLI, Windsurf, dan agent lain:** cari direktori skill atau aturan agent-nya, lalu salin folder ini ke sana. Pastikan `SKILL.md` terbaca.
- **Tanpa dukungan skill:** jalankan CLI dari terminal. Agent yang punya akses shell juga bisa memanggil `python3 novel.py`.
- **MCP:** Novel Co-Writer bukan MCP server. Yang punya MCP adalah Pangram, di `https://www.pangram.com/mcp`.

## Membangun paket (wheel & sdist)

Untuk membuat artefak distribusi (tanpa publikasi), butuh modul `build` (`pip install build`) di samping `setuptools>=77`. Jalankan dari akar repo:

```bash
python3 -m build            # menghasilkan dist/novel_co_writer-<versi>.tar.gz (sdist) dan *.whl
```

Sebelum mempublikasikan apa pun, **periksa isi artefak** — data-files wajib ikut agar `novel init` menemukan `templates/` dan `data/` di pemasangan non-editable:

```bash
# daftar isi wheel: pastikan share/novel-co-writer/ ada
python3 -m zipfile -l dist/novel_co_writer-*.whl | grep -E "share/novel-co-writer/(templates|data|webui_assets)"

# daftar isi sdist: pastikan templates/ dan data/ ikut
tar tzf dist/novel_co_writer-*.tar.gz | grep -E "/(templates|data)/"
```

Bila aset tidak muncul, periksa `pip show -f novel-co-writer` pada instalasi uji dan pastikan `[tool.setuptools.data-files]` di `pyproject.toml` mencakup folder tersebut. Prosedur ini **tidak** mengunggah atau menerbitkan apa pun; publikasi (mis. `twine upload`) di luar cakupan dokumen ini.

## Verifikasi

```bash
python3 ~/.config/opencode/skills/novel-co-writer/novel.py --help
```

Buat proyek percobaan:

```bash
python3 ~/.config/opencode/skills/novel-co-writer/novel.py \
  init /tmp/demo-novel --title "Demo" --author "Nama"
python3 ~/.config/opencode/skills/novel-co-writer/novel.py \
  --dir /tmp/demo-novel doctor
```

`init` tidak menyalin kode ke proyek. Proyek memakai `novel` dari pemasangan,
jadi ada satu salinan kode dan satu jalur pembaruan. Bila proyek harus mandiri,
pakai `init --vendored`; opsi itu menyalin kode dan `data/`.

## Alur pakai

```bash
# proyek baru
novel init ./buku --title "Judul" --author "Nama" --lang id
cd buku

# isi bible, lalu tulis bab di chapters/

novel check
novel build
novel validate
novel pdf
novel report
novel package
novel kit 6
novel riset 6
novel detect --chapter 1
```

| Perintah | Fungsi |
|---|---|
| `check` | Suara, fakta, KBBI/EYD |
| `build` | md, docx, epub |
| `validate` | epubcheck |
| `pdf` | PDF cetak |
| `report` | Laporan naskah |
| `pitch` | Logline, blurb, sinopsis, query |
| `package` | Materi depan dan belakang |
| `kit` | Kerangka menulis ulang |
| `snapshot` | Cadangan dan restore |
| `cold-read` | Berkas untuk pembaca baru |
| `cards` | Kartu adegan dan rencana |
| `outline` | Outline bab dan seluruh buku |
| `pacing` | Pacing blueprint seluruh buku |
| `review` | Checklist review bab |
| `riset` | Ledger riset |
| `detect` | Deteksi AI Pangram |

## Buka sebagai vault Obsidian

Akar proyek adalah akar vault. Arahkan Obsidian ke folder buku (Open folder as
vault): `chapters/`, `bible/`, dan `output/` langsung muncul sebagai catatan
Markdown, jadi bab bisa ditulis di Obsidian tanpa alat lain.

Konfigurasi tinggal di `.ncw/`, mengikuti pola `.obsidian/`: satu folder
tersembunyi di akar yang dibaca `novel` dan tidak mengganggu vault. Isinya
`project.json` (metadata dan `uuid`), `publishing.json`, `codex.json`,
`workspace.json` (state UI), `history/` (snapshot), dan `secrets.env`.

`.ncw/.gitignore` sudah menutup `workspace.json`, `history/`, dan
`secrets.env`; tidak perlu menambahkannya ke Git secara manual. Yang tetap ikut
ter-commit adalah `project.json`, `publishing.json`, dan `codex.json`, supaya
konfigurasi buku ikut pindah mesin.

Nama berkas di `chapters/` adalah kontrak: `bab-01.md`, `bab-02.md`, dan
seterusnya. Mengganti nama atau memindahkannya ke subfolder membuat `check`,
`promote`, `pancingan`, dan `build` tidak menemukannya.

Proyek lama yang belum punya `.ncw/` tetap jalan: konfigurasinya dibaca dari
`novel.json` dan `publishing.json` di akar folder.

## Memperbarui

```bash
cd ~/.config/opencode/skills/novel-co-writer
git pull
```

Proyek baru tidak menyimpan kode, jadi cukup perbarui folder skill atau paket.
Proyek lama yang dibuat sebelum 2.31 masih memakai salinan sendiri; perbarui
semua berkas yang dibutuhkannya, atau buat ulang dengan `init --vendored`:

```bash
cp ~/.config/opencode/skills/novel-co-writer/{novel.py,publishing.py,detect.py,writer.py,messages.py} .
cp -r ~/.config/opencode/skills/novel-co-writer/data .
```

## API key Pangram

```bash
export PANGRAM_API_KEY=...
```

Atau simpan di `.env` proyek, `~/.config/novel-co-writer/env`, atau pakai `--key-file`. Tidak ada tier API gratis; lihat `docs/detect.md`.

## Pemecahan masalah

- `pandoc: command not found`: pasang pandoc.
- `epubcheck` tidak ada: pasang `epubcheck` dan Java.
- PDF gagal karena font: pasang `texlive-luatex` dan `lmodern`.
- `novel.json tidak ditemukan`: jalankan dari akar proyek, atau pakai `--dir`.
- Windows: pakai WSL atau Git Bash.
