# Deteksi AI (Pangram)

**Eksperimen, bukan fitur utama.** Skor untuk prosa Indonesia tidak bermakna
sebagai putusan karena Pangram belum mendukung bahasa Indonesia. Perintah ini
tidak masuk daftar fitur yang dijual; baca hasilnya sebagai eksperimen dan
jangan memakainya untuk menuduh atau membela naskah.

Alat untuk mengukur seberapa besar sebuah teks terbaca sebagai tulisan AI.
Hasilnya adalah sinyal editorial, bukan putusan, dan bukan alat untuk mengecoh
detektor.

## Ringkas

| Jalur | Cara | Catatan |
|---|---|---|
| REST API | `novel.py detect` | Butuh `PANGRAM_API_KEY`, memakai kredit |
| Python SDK | `pip install pangram-sdk` | Untuk integrasi sendiri |
| MCP resmi | `https://www.pangram.com/mcp` | OAuth, tanpa API key di chat |

Bahasa Indonesia **tidak** ada dalam daftar bahasa yang didukung Pangram.
Perintah mencetak peringatan bila `language` proyek tidak didukung, lalu
menanyakan konfirmasi sebelum memakai kredit. Untuk skrip, tambahkan
`--eksperimen`.

Batas kepercayaan: `detect` mengirim teks bab **utuh** ke Pangram. Jangan deteksi naskah yang tidak boleh keluar dari mesin ini. `PANGRAM_BASE_URL` mengarahkan permintaan ke host lain (dipakai tes dengan mock); API key ikut terkirim ke host itu, jadi jangan arahkan ke host yang tidak dipercaya.

## Biaya dan batas gratis

Tidak ada tier API gratis umum. API dan MCP memakai kredit berbayar.

| Jalur | Biaya | Kredit API |
|---|---|---|
| API teks | $0.05 per 100 kata | Beli minimum $5 |
| Bulk API | 20% lebih murah | |
| MCP resmi | Sama dengan API | Memakai saldo yang sama |
| Individual $20/bulan | Trial 7 hari | Tidak termasuk selama trial; $10/bulan setelahnya |
| Professional $65/bulan | | $200/bulan |
| Riset akademik | Gratis | Ajukan, nonkomersial |

Catatan:

- Halaman pricing resmi tidak lagi menampilkan paket gratis 2.000 kata per hari. Beberapa halaman bantuan lama masih menyebutnya. Jangan diandalkan.
- Kredit API terpisah dari kredit scan dashboard.
- Trial Individual bisa dipakai untuk scan manual di web, tanpa API. Batalkan sebelum ditagih $20.
- Harga dan aturan kredit bisa berubah. Cek halaman pricing sebelum membeli.

### Pilihan untuk development

1. **Beli $5 kredit API.** Cukup untuk sekitar 10.000 kata single, atau 12.500 kata bulk.
2. **Trial Individual 7 hari.** Scan manual lewat dashboard, tanpa kredit API.
3. **Kredit riset akademik.** Untuk proyek nonkomersial dengan institusi.
4. **Tunggu.** `--estimate` dan `--balance` gratis dan tidak memakai kredit.

### Biaya novel ini

| Cakupan | Unit | Biaya |
|---|---:|---:|
| Bab 1 | 21 | sekitar $1,05 |
| 5 bab | sekitar 90 | sekitar $4,50 |
| 18 bab, single | 321 | sekitar $16,05 |
| 18 bab, bulk | 321 | sekitar **$12,84** |

Dengan $5, paling jauh sekitar 5 bab. Untuk seluruh novel, siapkan sekitar $15.

## Menyiapkan API key

1. Daftar di <https://www.pangram.com/signup>.
2. Buka <https://www.pangram.com/apikey>.
3. Buat key, lalu:

```bash
export PANGRAM_API_KEY=...
```

Jangan menaruh key di `novel.json`, repo, atau berkas yang ikut ter-commit.

Kalau key tidak terbaca oleh shell agent, simpan di salah satu tempat:

```bash
# proyek
printf 'PANGRAM_API_KEY=...\n' > .env

# global
mkdir -p ~/.config/novel-co-writer
printf 'PANGRAM_API_KEY=...\n' > ~/.config/novel-co-writer/env
chmod 600 ~/.config/novel-co-writer/env
```

Atau tunjuk berkas sendiri:

```bash
novel detect --chapter 1 --key-file /path/ke/key
```

## Perintah

```bash
novel detect --chapter 13
novel detect --all --estimate
novel detect --all
novel detect --file draft.md
novel detect --text "Teks pendek."
novel detect --models
```

| Opsi | Fungsi |
|---|---|
| `--chapter N` | Satu bab |
| `--all` | Semua bab lewat Bulk API |
| `--file` | Berkas teks |
| `--text` | Teks langsung |
| `--estimate` | Hitung unit dan biaya, tanpa memanggil API |
| `--key-file` | Berkas berisi API key |
| `--models` | Tampilkan model yang tersedia untuk key |
| `--balance` | Tampilkan saldo kredit API |
| `--single` | Paksa satu task per teks, meski lebih dari satu |
| `--dashboard-link` | Sertakan tautan dashboard publik |
| `--json` | Cetak hasil mentah |
| `--top N` | Jumlah window AI yang ditampilkan |
| `--timeout` | Batas tunggu detik |
| `--out` | Folder hasil JSON, default `output/deteksi` |
| `--eksperimen` | Kirim tanpa konfirmasi (wajib untuk skrip non-interaktif) |

Hasil mentah disimpan dengan nama waktu, misalnya `output/deteksi/20261128-185334.json`.

## Membaca hasil

```
bab-13: Mixed | AI 42% | assisted 18% | human 40%
   AI-Generated (0.91): potongan kalimat yang paling kuat...
```

| Field | Arti |
|---|---|
| `prediction_short` | `AI`, `Human`, atau `Mixed` |
| `fraction_ai` | Bagian teks yang dinilai dihasilkan AI |
| `fraction_ai_assisted` | Bagian yang dinilai disunting AI |
| `fraction_human` | Bagian yang dinilai tulisan manusia |
| `windows` | Potongan teks dengan label dan keyakinan |

Tampilkan window yang `confidence`-nya `High` saja. Window `Low` mudah berubah dan bukan dasar keputusan.

## Batas

- Detektor bersifat probabilistik. False positive bisa terjadi.
- Teks dikirim ke server Pangram. Jangan kirim naskah yang belum boleh keluar.
- Hasil tidak membuktikan siapa penulisnya.
- Jangan memakai hasil untuk menyisipkan typo, karakter tak terlihat, atau parafrase yang bertujuan mengecoh. Itu bukan perbaikan naskah.

## MCP resmi

Pangram menyediakan MCP hosted:

```
https://www.pangram.com/mcp
```

- OAuth, tanpa API key di klien.
- Alat: `check_for_ai`, `check_for_similarity`, `list_models`.
- Pemakaian dibebankan ke saldo kredit API.
- Tambahkan sebagai remote MCP server di agent yang mendukung MCP, lalu ikuti alur OAuth di browser.

MCP cocok kalau kamu ingin agent memanggil Pangram langsung tanpa CLI. `novel.py detect` cocok kalau kamu ingin hasil tersimpan, bisa dibandingkan antarversi, dan bisa dipakai di pipeline build.

## API versus MCP versus SDK

| Kebutuhan | Pilihan |
|---|---|
| Cek satu bab dari terminal | `novel.py detect` |
| Cek semua bab sekaligus | `novel.py detect --all` |
| Agent memanggil tanpa key | MCP resmi |
| Integrasi Python sendiri | `pangram-sdk` |
| Hasil tersimpan dan bisa diaudit | `novel.py detect` |

## Rujukan

- Dokumentasi: <https://docs.pangram.com/>
- API: <https://docs.pangram.com/api-reference/ai-detection>
- Bulk: <https://docs.pangram.com/api-reference/bulk-api>
- SDK: <https://docs.pangram.com/sdk/python>
- MCP: <https://www.pangram.com/solutions/mcp>
