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
HTTP, `5` masukan ditolak sebelum menyentuh jaringan (misalnya frasa sandi baru
terlalu pendek).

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

Bila berkas yang sama berubah di dua perangkat, klien **mencoba menggabung lebih
dulu**, bukan langsung menyerah.

Penggabungan tiga arah memakai basis bersama: isi berkas pada revisi terakhir yang
disepakati, disimpan di `.ncw/history/<nama>.base`. Dua suntingan di paragraf
berbeda digabung bersih, dan keduanya naik ke server pada putaran yang sama.

Bila dua sisi menyunting paragraf yang sama, penggabungan tidak mungkin tanpa
membuang tulisan seseorang. Klien lalu:

1. menyalin versi lokal ke `.ncw/history/<nama>.<stempel>.local`,
2. menulis `<nama>.conflict.md` berisi kedua versi utuh dengan penanda
   `<<<<<<< lokal` / `=======` / `>>>>>>> server`,
3. berhenti dengan kode keluar `3`.

Berkas asli **tidak ditimpa**. Tidak ada kata yang hilang: yang lokal tetap di
tempatnya, dan versi server ada di berkas konflik.

Aturan yang membuat ini aman: satu paragraf satu baris. Teks yang di-hard-wrap
membuat penggabungan tingkat baris kehilangan presisinya, jadi UI memperingatkan
hal itu.

## Format objek di R2

`IV (12 byte) || ciphertext || tag (16 byte)`. Satu objek membawa semua yang
dibutuhkan untuk membukanya, jadi tidak ada tabel samping yang bisa hilang.

## Kunci

`MasterKey` diturunkan dari frasa sandi dan `kdf_salt` akun dengan PBKDF2-SHA256
600.000 iterasi, lalu HKDF-SHA256 memecahnya menjadi tiga subkunci. `SyncIndexKey`
dipakai untuk `content_id`. `ProjectDEK` disimpan di `.ncw/secrets.env`
(`NCW_SYNC_DEK`, mode 600) dan tidak pernah diunggah. Turunan kunci diuji
terhadap vektor TypeScript acuan, jadi hasilnya sama dengan browser dan server.

## Mengganti frasa sandi

```bash
NCW_SYNC_PASSPHRASE='frasa lama' \
NCW_SYNC_NEW_PASSPHRASE='frasa baru yang panjang' \
python3 -m sync_client passphrase --project /jalur/ke/novel
```

DEK tidak berubah, jadi naskah di disk tetap terbaca dan kode pemulihan tetap
berlaku. Yang berubah: salt frasa sandi (`kdf_salt`) dan bungkus setiap
perangkat, karena semuanya disegel di bawah kunci turunan frasa sandi.

Inilah satu-satunya cara benar-benar mengunci perangkat yang sudah menyimpan DEK.
`revoke` hanya menghapus bungkus tersimpan; perangkat yang sudah memegang DEK
masih bisa membukanya lewat bungkus perangkat lain selama frasa sandi sama.
Setelah frasa sandi berganti, bungkus lama tidak bisa dibuka dengan frasa sandi
baru.

Batas jujur: perangkat lain ikut disegel ulang hanya bila masih terdaftar.
Perangkat yang tidak terjangkau saat rotasi (offline, belum menyegarkan) tetap
memegang DEK lama di disknya dan naskah yang sudah ia miliki; rotasi menghentikan
akses server berikutnya, bukan menghapus berkas di mesin itu. Server menolak
rotasi yang tidak menyebut tepat seluruh perangkat terdaftar, supaya satu
perangkat tidak tercoret tanpa disadari.
