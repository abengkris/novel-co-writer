# Review dan Snapshot

Dua hal yang dipakai sebelum dan sesudah merevisi bab. Konsepnya diadaptasi dari `book-writer-skill` (MIT).

## Snapshot sebelum revisi

```bash
novel snapshot --label sebelum-revisi
```

Menyimpan `chapters/`, `bible/`, `scenes/`, dan berkas proyek (`.ncw/project.json`, `.ncw/codex.json`, `.ncw/publishing.json`; proyek lama: `novel.json` dan `publishing.json`) ke `revisions/<waktu>-<label>/`.

```bash
novel snapshot --list
novel snapshot --restore 20261129-080000-sebelum-revisi --force
```

Restore menimpa `chapters/`, `bible/`, dan `scenes/`. Tanpa `--force`, perintah menolak. Sebelum memulihkan, alat membuat snapshot cadangan `sebelum-restore`.

## Checklist review

```bash
novel review 13
```

Menghasilkan `output/review/bab-13.md` berisi metrik dan checklist. Isinya bukan penilaian otomatis; ini daftar yang harus dibaca dan dijawab manusia atau agent.

### Struktur

- Pembuka mengikat dalam satu paragraf.
- Akhir menutup satu beat atau membuka loop.
- Ada satu perubahan: plot, tokoh, tema, atau dunia.
- Taruhan jelas.
- Tempo tidak terburu-buru dan tidak berhenti.

### Prosa

- Ritme bervariasi, tidak semua kalimat pendek.
- Dialog terdengar berbeda antar tokoh.
- Eksposisi masuk lewat tindakan.
- Emosi tidak dijelaskan setelah sudah terlihat.
- Baca keras; tidak ada kalimat yang tersandung.

### Kontinuitas

- Tanggal, hari, dan usia cocok dengan bible.
- Nama, benda, dan harga konsisten.
- Tokoh tidak tahu hal yang belum terjadi.
- Adegan sebelumnya tidak dilupakan.

## Bab pembuka

Untuk bab 1, review menambahkan checklist khusus:

- Genre dan nada terbangun di halaman pertama.
- Tokoh POV jelas dalam tiga paragraf.
- Satu pertanyaan utama dibuka.
- Aturan dunia tersirat, bukan info dump.
- Baris pertama tidak mulai dengan cuaca, bangun tidur, atau deskripsi.
- Halaman pertama punya tarikan ke halaman dua.
- Keinginan atau luka tokoh terasa, bukan dikatakan.

## Tension map

Review juga menyiapkan tabel tension map. Isi skor 1 sampai 10 per adegan. Bentuk yang sehat bergelombang, misalnya 3, 8, 4, 9. Tiga adegan 8+ berturut-turut melelahkan; semua 2 membosankan.

## Pass terfokus

Setelah checklist umum, pilih satu pass:

- **Dialog:** hapus tag, cek apakah suara tokoh masih bisa dibedakan.
- **Sensorik:** tambah bau, bunyi, suhu, dan tekstur di titik yang masih kosong.
- **Tension:** periksa apakah setiap adegan mengubah taruhan.
- **Prosa:** baca keras, potong kalimat yang menjelaskan, gabung kalimat yang terpotong-potong.

Satu pass satu masalah. Jangan mencampur semua dalam satu revisi.
