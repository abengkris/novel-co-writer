# Ledger Riset

Ledger riset adalah catatan kecil untuk hal yang harus benar di dunia nyata. Ini bukan mesin pencari dan bukan fact-checker otomatis. Ini tempat menyimpan pertanyaan, jawaban, sumber, dan tingkat keyakinan.

## Kapan dipakai

- Fiksi sejarah.
- Prosedural: medis, hukum, kepolisian.
- Latar di luar Indonesia.
- Tokoh dari budaya yang bukan milik penulis.
- Detail teknis yang mudah salah: pelayaran, penerbangan, listrik, obat.

Untuk fiksi kontemporer di lingkungan yang penulis kenal, sering tidak perlu.

## Struktur

```
bible/riset/
  _template.md
  igd-kelas-dua.md
  harga-laundry-2026.md
  bab-13.md
```

- `_template.md` contoh format.
- Satu berkas per topik untuk entri ledger.
- `bab-NN.md` adalah brief pertanyaan untuk satu bab, dibuat oleh `novel riset N`.

## Format entri

```markdown
# IGD Kelas Dua

- Pertanyaan: Apa saja fasilitas dan prosedur IGD kelas dua di RSUD?
- Jawaban: ...
- Sumber: https://... atau wawancara ...
- Tanggal akses: 2026-11-28
- Keyakinan: sedang
- Dipakai di: Bab 13, Bab 14
- Status: perlu cek

## Catatan

- ...
```

Status:

| Status | Arti |
|---|---|
| `terverifikasi` | Ada sumber yang bisa dicek |
| `perlu cek` | Belum yakin, perlu verifikasi |
| `asumsi` | Sengaja dikarang untuk fiksi, jangan diklaim sebagai fakta |

## Perintah

```bash
novel riset 13      # buat brief pertanyaan untuk bab 13
novel riset         # ringkasan ledger
```

`novel check` menambahkan catatan, bukan kegagalan, untuk:

- Entri berstatus `perlu cek`.
- Entri `terverifikasi` tanpa sumber.
- Entri tanpa status.

`novel report` menampilkan hitungan status dan daftar yang perlu dicek.

## Aturan

- Jangan mengarang sumber. Kalau belum ada, tulis `asumsi`.
- Catat tanggal akses. Web berubah.
- Jangan menyalin kutipan panjang berhak cipta. Ringkas.
- Bedakan fakta dunia nyata dari canon novel. Canon tetap di glosarium dan timeline.
- Verifikasi tetap tugas manusia.
