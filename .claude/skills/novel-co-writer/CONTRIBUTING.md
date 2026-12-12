# Berkontribusi

Terima kasih sudah mau membantu. Proyek ini kecil dan sengaja tanpa dependensi Python eksternal.

## Prasyarat

- Python 3.9 atau lebih baru.
- `pandoc` untuk build.
- `epubcheck` dan Java untuk validasi EPUB, opsional.
- xelatex, lualatex, atau tectonic untuk PDF, opsional.

## Menyiapkan

```bash
git clone <url> novel-co-writer
cd novel-co-writer
bash tests/smoke.sh
```

Smoke test membuat proyek sementara, menjalankan init, doctor, build, package, report, dan validate bila tersedia.

## Menjalankan tes

Seluruh perintah berikut hanya butuh Python 3.9+ (dan `pandoc` untuk build/smoke). Jalankan dari akar repo:

```bash
# Unit test (stdlib unittest)
python3 tests/test_novel.py
python3 tests/test_webui.py
python3 tests/test_writer.py
python3 tests/test_roadmap.py

# Smoke test
bash tests/smoke.sh          # init, doctor, build, package, report, validate
bash tests/detect_smoke.sh
bash tests/planning_smoke.sh
bash tests/install_smoke.sh  # uji install.sh di direktori sementara

# Cek sinkronisasi mirror skill
python3 scripts/sync_skill.py --check
```

`tests/test_webui.py` menjalankan server di port acak; sebagian tesnya dilewati
(skip) pada platform non-POSIX. `epubcheck`/Java (validasi EPUB) dan LaTeX (PDF)
opsional — tanpa itu, langkah terkait dilewati otomatis.

## Gaya kode

- Hanya pustaka standar Python.
- Kode, komentar, dan docstring dalam bahasa Inggris. Teks terminal dan UI dua bahasa (`id`/`en`) dan **wajib lewat `messages.t()`** — tidak ada teks terminal hardcoded. Bawaan `en`; `novel init` menawarkan pilihan bahasa. Lihat keputusan pemilik 2026-12-12 di `docs/roadmap.md` (K-1).
- Nama fungsi, kelas, dan variabel dalam bahasa Inggris. Nama kontrak dibekukan: perintah CLI, kunci JSON, path `/api/`, kelas CSS, id DOM, kunci `localStorage`, nama berkas proyek.
- Jangan menaruh path absolut.
- Jangan menambah dependensi tanpa alasan kuat.
- Jangan menulis prosa atau kalimat novel ke dalam kode.

## Menambah fitur

1. Tulis fungsi yang mengembalikan kode keluar integer.
2. Daftarkan subperintah di `main()` atau `publishing.register()`.
3. Tambahkan bagian di `docs/commands.md`.
4. Tambahkan uji di `tests/smoke.sh` bila tidak memperlambat.
5. Jalankan `bash tests/smoke.sh`.

## Dokumentasi

- Dokumen berbahasa Inggris: `README.md`, `docs/**`, dan `SKILL.md`. `README.en.md` dihapus setelah isinya diserap (keputusan pemilik 2026-12-12).
- `description` di frontmatter `SKILL.md` tetap bahasa Inggris agar mudah ditemukan agent.
- Setiap perintah baru wajib punya contoh dan kode keluar di `docs/commands.md`.
- Perubahan perilaku wajib masuk `CHANGELOG.md`.

## Commit

Pesan singkat, kalimat perintah, bahasa Inggris:

```
Add the report command
Fix the epubcheck JAR detection
```

Satu commit satu maksud. Jangan mencampur refactor besar dengan perbaikan kecil.

## Pull request

Sertakan:

- Apa yang berubah dan kenapa.
- Perintah yang dipakai untuk menguji.
- Keluaran `tests/smoke.sh`.
- Perubahan dokumen yang menyertainya.

## Melaporkan bug

Sertakan:

- Perintah yang dijalankan.
- Keluaran lengkap, bukan potongannya.
- Hasil `python3 novel.py doctor`.
- Versi Python dan sistem operasi.

## Lisensi

Dengan berkontribusi, kamu setuju kontribusimu dilisensikan MIT, sama seperti proyek ini.

## Sinkronisasi paket skill

Akar repo adalah sumber utama. Paket yang diimpor MCP Market ada di `skills/novel-co-writer/`, dengan salinan Claude Code di `.claude/skills/novel-co-writer/`.

Setelah mengubah `SKILL.md`, `novel.py`, `publishing.py`, `detect.py`, `data/`, `templates/`, `references/`, `docs/`, `examples/`, atau `tests/`, jalankan:

```bash
python3 scripts/sync_skill.py
```

Jangan mengedit `skills/novel-co-writer/` atau `.claude/skills/novel-co-writer/` secara langsung; perubahan akan tertimpa. CI menjalankan `python3 scripts/sync_skill.py --check`.
