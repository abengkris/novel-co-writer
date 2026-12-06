# Pemecahan Masalah

## `pandoc: command not found`

`build` membutuhkan pandoc.

```bash
sudo apt-get install pandoc
```

Cek dengan `pandoc --version`.

## `novel.json tidak ditemukan`

Jalankan perintah dari akar proyek, atau tunjuk foldernya:

```bash
python3 novel.py --dir /path/ke/novel check
```

Kalau foldernya memang berisi naskah lama tetapi belum punya `novel.json`:

```bash
novel adopsi /path/ke/novel --author "Nama"
```

## `Mesin PDF tidak ditemukan`

`serial --format pdf` dan `pdf` membutuhkan satu mesin LaTeX: `xelatex`,
`lualatex`, atau `tectonic`. Cek dengan `which xelatex tectonic`.

Nama paket berbeda antar manajer paket — ini penyebab kesalahan paling sering:

| Lingkungan | Perintah |
|---|---|
| Ubuntu/Debian/proot | `apt-get install texlive-xetex texlive-fonts-recommended` |
| Termux (pkg) | `pkg install texlive-xetex texlive-fonts-recommended` (nama bisa beda; cek `pkg search texlive`) |
| macOS | `brew install --cask mactex-no-gui` |
| Tanpa TeX Live | unduh `tectonic` dari rilis GitHub, taruh di `PATH` |

Catatan: di apt namanya **`texlive-fonts-recommended`** (bertanda hubung).
`texlive-fontsrecommended` hanya ada di repo Termux, sehingga apt akan menjawab
`Unable to locate package`. Di proot yang sudah root, jalankan tanpa `sudo`.

Setelah memasang, klik **Periksa ulang** di tab Publish; Web UI membaca ulang
`PATH` dan menampilkan mesin yang terdeteksi. Server tidak pernah menjalankan
`apt`/`pkg` sendiri.

## Tes koneksi AI: `HTTP 403` atau `HTTP 401`

Panel AI menampilkan status, isi balasan penyedia, dan saran. Arti umumnya:

| Balasan | Arti |
|---|---|
| 401 | Kunci salah atau kadaluarsa. Isi ulang API key. |
| 403 | Kunci tidak punya izin untuk model itu, base URL di balik WAF yang memblokir klien non-browser, atau endpoint salah. |
| 404 | Base URL biasanya harus berakhir `/v1`. |
| 429 | Kuota atau rate limit; tunggu lalu coba lagi. |

Sejak 2.23.0 klien mengirim `User-Agent: novel-co-writer/...` (banyak WAF menolak
`Python-urllib`), dan bila `/models` ditolak atau tidak tersedia, koneksi diuji
dengan satu permintaan chat kecil. Status "OK · kunci diterima" berarti kunci dan
base URL benar meski penyedia tidak punya daftar model.

## `flock tidak didukung` / `Errno 38` di `/sdcard`

Penyimpanan bersama Android menolak `fcntl.flock`. Sejak 2.21.0 kunci proyek
otomatis memakai berkas `.novel.lock.hold` (`O_EXCL`) pada filesystem seperti itu,
jadi `check`, `build`, dan Web UI tetap jalan. Tidak ada yang perlu disetel.

## `init` menolak folder

Folder tujuan harus kosong atau belum ada. Pindahkan isinya, atau pakai nama lain.

## `check` gagal pada rata-rata atau stdev

Itu pemeriksaan ritme, bukan ejaan. Baca angkanya:

- Rata-rata terlalu rendah: kalimat terlalu pendek dan seragam. Gabungkan beberapa.
- Rata-rata terlalu tinggi: kalimat terlalu panjang. Pecah.
- Stdev rendah: variasi kurang. Sisipkan kalimat pendek dan satu kalimat panjang.

Ambang ada di `novel.json` pada objek `voice`. Ubah bila novel ini memang punya ritme berbeda.

## `check` bilang `data/kbbi-wordlist.json` tidak ditemukan

Paket tidak menemukan daftar KBBI. Pemeriksaan EYD dasar tetap jalan, tetapi
daftar kata KBBI dilewati.

Paket dan folder skill sudah membawa `data/`; jalankan `novel` dari pemasangan
itu, bukan dari salinan proyek yang tidak lengkap. Bila proyek memang mandiri,
salin ulang data dari pemasangan:

```bash
cp -a ~/.config/opencode/skills/novel-co-writer/data .
```

## `check` menandai kata KBBI di dialog

Itu catatan, bukan kegagalan. Dialog boleh memakai bentuk tidak baku bila cocok dengan tokoh.

Kalau kata itu memang disengaja, tambahkan ke `allowlist.txt`:

```
kalo | suara Pak Darto | 2026-11-28
```

## `'saya' di narasi` padahal ada di dialog

Pemeriksa memotong kutip lurus (`"..."`) dan kutip keriting (`“...”`). Kalau tanda kutipnya tidak berpasangan, potongan bisa gagal. Periksa jumlah kutip di bab itu.

## `epubcheck` tidak ditemukan

Pasang:

```bash
sudo apt-get install epubcheck default-jre-headless
```

Atau unduh dari <https://github.com/w3c/epubcheck>, lalu:

```bash
EPUBCHECK_JAR=/path/epubcheck.jar python3 novel.py validate
```

## `epubcheck: Exec format error`

Di Debian/Ubuntu, `/usr/bin/epubcheck` adalah symlink ke JAR, bukan skrip. Versi terbaru `novel.py` sudah mendeteksi ini dan menjalankan `java -jar`. Kalau masih gagal, pastikan `java` terpasang.

## `pdf` bilang mesin tidak ditemukan

Pasang salah satu:

```bash
sudo apt-get install texlive-xetex texlive-luatex
```

atau tectonic dari <https://tectonic-typesetting.github.io/>.

## `pdf` gagal dengan `metric data not found`

TeX Live tidak lengkap. Error seperti:

```
Font \TU/lmr/m/n/10.95=[lmroman10-regular] not loadable
```

artinya `luaotfload` tidak ada. Pasang:

```bash
sudo apt-get install texlive-luatex lmodern
```

## PDF tidak punya tanda potong

Itu memang belum dilakukan. Ukuran halaman sudah mencakup bleed. Minta percetakan menambahkan crop mark, atau tambahkan di perangkat tata letak.

## `pip install` berhasil tetapi `init` gagal

Pemasangan pip non-editable tidak membawa folder `templates`. Untuk pemakaian penuh, pakai `install.sh` atau clone langsung ke direktori skill.

Mode editable dari hasil clone aman:

```bash
pip install -e /path/ke/novel-co-writer
```

## `ModuleNotFoundError: No module named 'messages'` setelah upgrade

Gejala: `novel-web` gagal start padahal `messages.py` ada di folder repo.

```text
File ".../publishing.py", line 28, in <module>
    import messages
ModuleNotFoundError: No module named 'messages'
```

Penyebab: instalasi editable (PEP 660) mencatat daftar modul saat dipasang.
Modul yang ditambahkan belakangan (`messages.py`) tidak ikut terdaftar, dan
folder repo tidak otomatis ada di `sys.path`.

Perbaikan terbaik adalah memasang ulang supaya daftar modul diperbarui:

```bash
pip install -e /path/ke/novel-co-writer --force-reinstall --no-deps
```

Versi ini juga menambahkan cadangan di `publishing.py` dan `webui.py`: folder
modul sendiri di-*append* ke `sys.path`, jadi modul tetangga tetap ditemukan
walau metadata editable sudah usang.

## EPUB ditolak toko

Jalankan:

```bash
python3 novel.py validate
```

Penyebab umum: metadata kosong, XHTML tidak valid, sampul terlalu kecil, atau ISBN ganda. Perbaiki, lalu build ulang.

## Jumlah kata berbeda dengan hitungan editor

`build` menyertakan materi depan, blurb, dan materi belakang di `buku.md`. Untuk menghitung isi bab saja:

```bash
wc -w chapters/bab-*.md
```

## Berkas berantakan di Windows

Alat ini memakai path POSIX. Jalankan lewat WSL, atau Git Bash. Jangan mencampur path Windows dan Linux dalam satu perintah.
