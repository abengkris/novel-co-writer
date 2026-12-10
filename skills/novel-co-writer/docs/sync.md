# Sinkronisasi `.ncw/`

`sync_client.py` mengunggah berkas novel ke ncw-cloud dalam bentuk terenkripsi.
Server tidak pernah melihat isi bab: yang dikirim hanya `content_id` (HMAC
ber-kunci klien atas digest plaintext) dan ciphertext.

## Yang disinkronkan

Selalu: `chapters/*.md`, `scenes/*.md`, `.ncw/project.json`, `.ncw/codex.json`,
`.ncw/publishing.json`.

Tidak pernah: `.ncw/workspace.json` (state UI dan state sinkron), `.ncw/history/`
(snapshot lokal), `.ncw/secrets.env` (kunci).

## Menjalankan

```bash
pip install 'novel-co-writer[sync]'   # sekali, untuk AES-256-GCM

export NCW_API_BASE=https://api.novelcowriter.com
export NCW_API_TOKEN=ncw_live_...      # token ber-scope sync
export NCW_PROJECT_ID=<uuid proyek di server>
export NCW_SYNC_PASSPHRASE='frasa sandi Anda'
export NCW_SYNC_KDF_SALT='<users.kdf_salt, base64>'

python3 -m sync_client push --project /jalur/ke/novel
```

Keluaran: `revisi N: X diunggah, Y dihapus, Z diunduh, W tidak berubah`.

Kode keluar: `0` berhasil, `2` variabel lingkungan kurang, `3` konflik, `4` galat
HTTP.

## Apa yang terjadi saat push

1. Manifes lokal disusun dan `content_id` tiap berkas dihitung.
2. `POST /v1/sync/<id>/plan` mengembalikan berkas yang perlu diunggah, yang perlu
   diunduh, dan konflik.
3. Setiap unggahan disegel (AES-256-GCM, AAD `projectId|path|file_uuid`) lalu
   dikirim langsung ke R2 lewat URL PUT presigned. Ukuran yang ditandatangani
   adalah ukuran objek, bukan tebakan.
4. `POST /v1/sync/<id>/commit` memverifikasi ukuran lewat HEAD dan menaikkan
   revisi.

## Konflik

Bila berkas yang sama berubah di dua perangkat, klien **tidak** menimpa. Versi
lokal disalin ke `.ncw/history/<path>.<stempel>.local`, lalu proses berhenti
dengan kode `3`. Pull dan gabungkan secara sadar; penggabungan baris-per-baris
otomatis ada di M2.6.

## Format objek di R2

`IV (12 byte) || ciphertext || tag (16 byte)`. Satu objek membawa semua yang
dibutuhkan untuk membukanya, jadi tidak ada tabel samping yang bisa hilang.

## Kunci

`MasterKey` diturunkan dari frasa sandi dan `kdf_salt` akun dengan PBKDF2-SHA256
600.000 iterasi, lalu HKDF-SHA256 memecahnya menjadi tiga subkunci. `SyncIndexKey`
dipakai untuk `content_id`. `ProjectDEK` disimpan di `.ncw/secrets.env`
(`NCW_SYNC_DEK`, mode 600) dan tidak pernah diunggah. Turunan kunci diuji
terhadap vektor TypeScript acuan, jadi hasilnya sama dengan browser dan server.
