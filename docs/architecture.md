# Arsitektur

## Peta berkas

```
novel.py            CLI utama
publishing.py       materi depan/belakang, sampul, validate, pdf, report
data/
  kbbi-wordlist.json
templates/
  novel.json? tidak, dibuat oleh init
  publishing.json
  allowlist.txt
  assets/epub.css
  bible/...
  chapters/bab-01.md
  rewrite-kit/_template.md
references/
  workflow.md
  voice-card.md
  kbbi-eyd/...
scenes/             kartu rencana sebelum bab ditulis
docs/
  roadmap.md          arah produk 2.31–3.0 (acuan fase berikutnya)
scripts/sync_skill.py
tests/smoke.sh
skills/novel-co-writer/           paket skill netral (hasil sync)
.claude/skills/novel-co-writer/   salinan Claude Code (hasil sync)
```

## Alur data

```
init
  └─ menyalin template, membuat novel.json dan UUID

scenes/bab-*.md
  ├─ cards --plan (sumber rencana, ikut snapshot)
  ├─ outline (ringkasan per bab ke output/outline/)
  └─ outline --book (peta seluruh buku)

chapters/bab-*.md
  └─ check
       ├─ voice: bible/voice-penulis.md + novel.json
       ├─ fakta: bible/canon-glossary.md + bible/timeline.md
       └─ KBBI: data/kbbi-wordlist.json + allowlist.txt

build
  ├─ publishing.susun_isi
  │    ├─ materi depan (hak cipta, persembahan)
  │    ├─ blurb
  │    ├─ semua bab
  │    └─ materi belakang
  ├─ pandoc -> docx (page break, sampul)
  └─ pandoc -> epub (metadata, sampul, CSS)
       └─ publishing.tambah_metadata_epub (ISBN, penerbit, BISAC)
```

## Konfigurasi

`novel.json` adalah sumber utama. Nilai yang tidak ada memakai `BAWAAN` di `novel.py`.

Field penting:

- `title`, `author`, `language`, `date`, `uuid`.
- `chapters`, `scenes`, `output`, `blurb`, `css`.
- `voice_card`, `glossary`, `timeline`, `publishing`.
- `toc_depth`.
- `target_kata`: target kata per bab untuk hitungan di Web UI. `0` atau tidak
  ada berarti tidak ada target; angkanya ikut snapshot proyek.
- `voice`: ambang pemeriksaan ritme.

## Pemeriksa suara

1. Baca bagian `### Dilarang` dan `### Dibatasi` dari Voice Card.
2. Pisahkan narasi dan dialog.
3. Hitung rata-rata, median, stdev, persentase kalimat 30+ kata, dan keragaman pembuka.
4. Periksa mekanika: "saya", em dash, kurung, tag kapital, ejaan "di", daftar EYD.
5. Kata KBBI dicek terpisah; di narasi gagal, di dialog catatan.

Ambang di `novel.json` sengaja bisa diubah. Novel dengan suara berbeda butuh ambang berbeda.

## Pemeriksa fakta

1. Baca semua pola `"baku" (bukan "varian")` dari glosarium.
2. Cek varian hanya di narasi.
3. Cocokkan nomor bab di judul dengan nama berkas.
4. Kumpulkan angka ribuan dari glosarium dan timeline.
5. Tandai angka bab yang tidak ada di bible sebagai tinjauan, bukan kegagalan.

## Paket skill untuk MCP Market

Akar repo adalah sumber utama. MCP Market mengimpor satu folder yang berisi `SKILL.md` di akarnya, yaitu `skills/novel-co-writer/`. Salinan yang sama ditulis ke `.claude/skills/novel-co-writer/` untuk Claude Code.

Alur:

1. Ubah berkas di akar repo.
2. Jalankan `python3 scripts/sync_skill.py`.
3. Commit akar dan kedua folder salinan.
4. CI menjalankan `python3 scripts/sync_skill.py --check`.

Jangan mengedit folder salinan secara langsung.

## Menambah perintah

1. Tulis `cmd_xxx(args)` di `novel.py` atau `publishing.py`.
2. Daftarkan subparser di `main()` atau `publishing.register()`.
3. Kembalikan kode keluar integer.
4. Tambahkan bagian di `docs/commands.md`.
5. Tambahkan uji di `tests/smoke.sh` bila cepat.

## Menambah pemeriksaan

1. Tambahkan fungsi yang mengembalikan `(gagal, catatan)`.
2. Panggil dari `cmd_check`.
3. Pastikan pesan memakai bahasa Indonesia dan menyebut lokasi.
4. Tambahkan ambang ke `novel.json` bila bisa diatur.
5. Perbarui `docs/commands.md`.

## Template

Placeholder yang diganti saat `init`: `{{TITLE}}`, `{{AUTHOR}}`, `{{LANG}}`, `{{DATE}}`.

Jangan menaruh path absolut di template. Gunakan path relatif terhadap akar proyek.

## Konfigurasi proyek

`novel.json` dibaca lewat satu sumber nilai bawaan, `publishing.BAWAAN_PROYEK`.
`novel.BAWAAN` adalah alias ke sana, dan `publishing.muat_cfg()` /
`detect.muat_cfg()` memakai loader yang sama. Dengan begitu proyek dengan
`novel.json` minimal tetap bisa menjalankan `report`, `package`, atau `serial`,
dan kunci seperti `output`/`chapters` tidak pernah hilang.

## Lapisan I/O (2.14.0)

Tiga helper di `publishing.py` menjadi kontrak bersama CLI dan Web UI:

- `tulis(path, teks)`: tulis atomik lewat berkas tmp `.<nama>.novel-tmp` di direktori
  yang sama, `fsync`, lalu `os.replace`. Gagal di tengah tidak memotong naskah lama;
  `novel.tulis` mendelegasikan ke sini supaya hanya ada satu implementasi.
- `baca_berkas(path) -> (isi, sha256, mtime)`: precondition `If-Match` untuk editor web.
- `kunci_proyek(akar, tunggu)`: lock eksklusif lintas proses (`fcntl.flock` di POSIX,
  berkas `O_EXCL` + deteksi basi di Windows). Perintah yang menulis (`build`, `check`,
  `context`, `snapshot`, dan sejenisnya) mengambil lock ini; perintah baca dan `detect`
  tidak, karena bisa berjalan lama.

`novel.run(argv) -> (kode, stdout, stderr)` menjalankan CLI di dalam proses: menangkap
`SystemExit` dari `sys.exit("...")` maupun argparse, dan mengembalikan keluaran sebagai
string. Web UI memakai jalur ini supaya pesan, kode keluar, dan efek sampingnya identik
dengan terminal, tanpa menyalin logika perintah.

Berkas runtime di folder proyek: `.novel.lock` (ada selama proyek pernah dijalankan),
`*.novel-tmp` (sementara), `.novel-history/` (riwayat berkas Web UI). Ketiganya masuk
`.gitignore` yang dibuat `init`.

## Prinsip desain

- Satu fakta, satu tempat.
- Alat tidak mengubah canon tanpa izin.
- Tidak ada trik mengecoh detektor.
- Pemeriksaan harus bisa dijelaskan dan dihitung ulang.
- Skrip stdlib, tanpa dependensi Python eksternal.
