# Panduan KBBI

KBBI adalah kamus resmi. KBBI menentukan apakah sebuah kata ada dan apa bentuk bakunya. KBBI tidak mengatur tanda baca atau huruf kapital dalam kalimat. Itu wilayah EYD.

## Cara memakai

1. **Periksa katanya.** Kalau tidak ada di daftar baku, usulkan bentuk baku.
2. **Periksa maknanya.** Kata bisa baku tetapi salah konteks. Lihat `meaning-traps.md`.
3. **Sisihkan nama diri.** Nama orang, tempat, merek, dan istilah karangan bukan kata KBBI. Masukkan ke `allowlist.txt`.

## Narasi dan dialog

- **Narasi:** wajib memakai bentuk baku. `apotik` menjadi `apotek`.
- **Dialog:** bentuk tidak baku boleh dipakai kalau itu suara tokoh. "Gue nggak tahu" bukan kesalahan kalau tokohnya memang bicara begitu. Tandai sebagai catatan, bukan kegagalan.

`data/kbbi-wordlist.json` hanya memuat kesalahan umum, bukan KBBI lengkap. KBBI lengkap berhak cipta dan tidak punya API offline yang stabil.
