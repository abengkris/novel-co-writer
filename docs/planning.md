# Kartu Adegan dan Pacing

Dua alat untuk melihat novel dari dua jarak: satu adegan, lalu seluruh buku.

## Kartu rencana (sebelum menulis)

```bash
novel cards 13 --plan
novel cards 13 --plan --adegan 4 --judul "Hujan"
novel cards 13 --plan --force
```

Membuat `scenes/bab-13.md` tanpa membutuhkan `chapters/bab-13.md`. Default tiga kartu. `--adegan` menerima 1–12. `--judul` mengisi judul bab; tanpa itu, alat memakai judul naskah kalau sudah ada, atau `[Judul Bab N]`.

Berkas di `scenes/` adalah sumber perencanaan, bukan output. Berkas ini ikut `snapshot` dan tidak masuk `.gitignore`.

Isi tiap kartu:

- POV
- Lokasi dan waktu
- Gambaran pembuka
- Keinginan
- Konflik
- Hasil
- Reaksi
- Fungsi cerita
- Hook
- Tension
- Target kata
- Catatan

Di akhir ada checklist singkat sebelum menulis. Setelah bab ditulis, `novel cards N` tetap bisa dipakai untuk membandingkan rencana dengan naskah.

## Kartu dari naskah

```bash
novel cards 13
```

Memecah `chapters/bab-13.md` pada pemisah adegan (`***`, `* * *`, atau `---`) dan menulis `output/scene-cards/bab-13.md`.

Isi berkas:

- Ringkasan: jumlah adegan, kata, dialog, dan tokoh yang terdeteksi.
- Tabel pembuka dan penutup tiap adegan.
- Satu kartu per adegan dengan kolom POV, lokasi dan waktu, keinginan, konflik, hasil, reaksi, fungsi cerita, hook, dan skor tension.

Contoh:

```bash
novel cards 13
novel cards --all
novel cards 13 --force
```

`--all` membuat kartu untuk semua bab. Tanpa `--force`, kartu yang sudah ada dilewati.

Kartu tidak menimpa berkas yang sudah ada tanpa `--force`, karena biasanya sudah diisi catatan.

### Mengisi kartu

Untuk setiap adegan, jawab:

| Kolom | Pertanyaan |
|---|---|
| POV | Siapa yang mengalami adegan ini? |
| Lokasi dan waktu | Di mana, kapan, dan berapa lama? |
| Keinginan | Apa yang ingin dicapai tokoh di adegan ini? |
| Konflik | Apa yang menghalangi? Orang, kekuatan, atau diri sendiri? |
| Hasil | Berhasil, gagal, "ya, tapi", atau "tidak, dan"? |
| Reaksi | Bagaimana tokoh bereaksi setelah hasil itu? |
| Fungsi cerita | Plot, karakter, tema, atau dunia? Pilih satu utama. |
| Hook | Pertanyaan apa yang dibuka untuk adegan berikut? |
| Tension | 1–10. Apakah adegan ini menaikkan atau menurunkan tekanan? |

Adegan tanpa konflik biasanya ringkasan, bukan adegan. Kalau kolom konflik kosong, pertimbangkan menggabungkan atau memotongnya.

Tokoh terdeteksi diambil dari judul di `bible/characters/`. Deteksi ini kasar: nama panggilan, julukan, dan tokoh yang hanya disebut tidak selalu tertangkap. Periksa manual.

## Pacing blueprint

```bash
novel pacing
```

Menghasilkan `output/pacing.md` berisi:

1. Ringkasan total kata, median, dan rentang panjang bab.
2. Tabel per bab: kata, adegan, dialog, rata-rata kalimat, dan skor tension.
3. Grafik batang panjang bab.
4. Kurva tension.
5. Grid struktur berdasarkan persentase posisi bab.
6. Catatan anomali panjang dan tension.

### Skor tension

Buat `bible/tension.md`:

```text
bab-01: 3
bab-02: 4
bab-03: 6
```

Skala 1–10:

| Skor | Rasa |
|---:|---|
| 1–3 | Tenang, jeda, atau pengantar |
| 4–6 | Tekanan sedang, masalah mulai terasa |
| 7–8 | Tinggi, pembaca sulit berhenti |
| 9–10 | Puncak, dipakai jarang |

Kurva yang sehat bergelombang. Naik terus tanpa jeda membuat pembaca lelah; datar membuat bosan. Alat ini menandai kurva yang terlalu datar, semua skor 8+, atau tiga bab berturut-turut dengan skor sama.

Skor boleh desimal, misalnya `7.5`. Berkas ini opsional; tanpa skor, bagian kurva hanya menampilkan cara mengisinya.

### Catatan panjang bab

Alat menandai bab yang kurang dari 65% median atau lebih dari 150% median. Itu bukan vonis. Bab pendek bisa disengaja untuk tempo cepat; bab panjang bisa disengaja untuk klimaks. Yang penting keputusan itu sadar.

### Grid struktur

Grid memetakan posisi persentase ke bab: pembuka, pemicu, ambang pertama, komplikasi, midpoint, titik terendah, malam tergelap, klimaks, dan resolusi.

Posisi ini hanya patokan. Novel slice-of-life, literer, atau berseri bisa memakai bentuk lain. Isi kolom "Peran" sendiri dan sesuaikan kalau patokan tidak cocok.

## Alur kerja yang disarankan

1. Tulis atau revisi bab.
2. `novel cards N` untuk melihat adegan dan mengisi tujuan, konflik, serta hasil.
3. `novel pacing` setelah beberapa bab untuk melihat panjang dan kurva tension.
4. Isi `bible/tension.md` dari kartu adegan atau penilaian sendiri.
5. Ulangi setelah revisi besar.

## Atribusi

Konsep scene card dan pacing blueprint diadaptasi dari `book-writer-skill` (MIT), dengan penyesuaian untuk novel berbahasa Indonesia dan naskah yang sudah ada.
