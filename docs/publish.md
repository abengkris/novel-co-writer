# Rilis dan Publikasi

Dokumen ini mengatur dua hal yang sering tertukar: **rilis** (commit + tag di
GitHub) dan **publikasi** (unggah artefak ke PyPI supaya `pip install
novel-co-writer` jalan).

## Alur rilis

1. Naikkan versi di tiga tempat — `novel.py` (`VERSI`), `pyproject.toml`
   (`version`), dan `SKILL.md` (`version:`) — lalu sinkronkan cermin:
   `python3 scripts/sync_skill.py`.
2. Lebur blok `## Unreleased` di `CHANGELOG.md` menjadi satu judul
   `## <versi> — <tanggal>`.
3. Commit rilis, lalu buat tag anotasi:

   ```bash
   git tag -a vX.Y.Z -m "Novel Co-Writer X.Y.Z"
   git push origin main
   git push origin vX.Y.Z
   ```

4. Tag `v*` memicu dua workflow: `test.yml` (matriks Python 3.9–3.14) dan
   `publish.yml` (build + unggah ke PyPI).

Penjaga versi: `publish.yml` gagal kalau nama tag tidak sama dengan versi di
`pyproject.toml`. Ini sengaja — nomor versi PyPI tidak bisa dipakai ulang, jadi
salah unggah berarti harus naik versi lagi.

### Pesan commit yang mengutip perintah

Jangan menaruh backtick di dalam `git commit -m "..."`. Shell di dalam tanda kutip
ganda tetap menjalankan isi backtick, jadi sebuah kalimat seperti "sebabnya
`python -m` menaruh cwd" berubah menjadi "sebabnya  menaruh cwd" — perintahnya
dieksekusi dan hasilnya disisipkan sebagai teks. Yang lebih buruk, `` `novel
--version` `` menyisipkan keluaran versi apa pun yang kebetulan terpasang.

Tulis pesan ke berkas lalu pakai `git commit -F`, atau pakai tanda kutip tunggal
untuk pesan pendek tanpa variabel. Kalau pesan sudah terlanjur salah dan belum
dibagikan, `git commit --amend -F` memperbaikinya.

## Verifikasi paket yang benar-benar terpasang

Langkah ini mudah dilewati, dan kalau dilewati hasilnya menipu: sebuah uji bisa
mengaku "paket rilis lulus" padahal yang dijalankan adalah kode repo.

Sebabnya `python -m` menaruh direktori kerja di `sys.path[0]`. Menjalankan
`python -m sync_client` dari akar repo membuat `sync_client.py` lokal menang atas
yang terpasang dari PyPI. `novel --version` pun bisa menipu dengan cara yang sama,
karena ia mengimpor `novel.py` dari cwd.

Jalankan dari **luar repo**, dengan `PYTHONPATH` dikosongkan, dan berhenti kalau
jalur modul bukan `site-packages`:

```bash
cd /tmp && rm -rf v && python3 -m venv v
./v/bin/pip install "novel-co-writer[sync]==X.Y.Z"
PYTHONPATH= ./v/bin/python - <<'PY'
import novel, sync_client, sync_merge
for m in (novel, sync_client, sync_merge):
    assert "site-packages" in m.__file__, f"{m.__name__} dari {m.__file__}, bukan paket terpasang"
    print(f"{m.__name__:12s} -> {m.__file__}")
print("versi:", novel.VERSI)
PY
```

Asersi itu bukan formalitas. Ia menangkap dua kegagalan yang hasilnya terlihat
benar: uji yang berjalan di repo, dan uji yang berjalan pada versi lama yang
terpasang di sistem.

## Publikasi ke PyPI (Trusted Publishing)

Paket diunggah lewat OIDC, tanpa token tersimpan di repo. Workflow publikasi
ada di `.github/workflows/publish.yml`.

### Sekali saja: daftarkan pending publisher

Sebelum proyeknya ada di PyPI, daftarkan *pending publisher* di
<https://pypi.org/manage/account/publishing/>:

| Kolom | Nilai |
|---|---|
| PyPI Project Name | `novel-co-writer` |
| Owner | `abengkris` |
| Repository name | `novel-co-writer` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

Nilai itu bukan tebakan: Run `publish` mencetak klaim OIDC-nya, dan kelima
kolom di atas persis mencocokkannya —

```text
repository       : abengkris/novel-co-writer
repository_owner : abengkris
workflow_ref     : abengkris/novel-co-writer/.github/workflows/publish.yml@refs/tags/v2.34.1
environment      : pypi
```

Kalau kolom environment dikosongkan di formulir PyPI, `environment: pypi` di
`publish.yml` harus dihapus juga — keduanya harus sepakat.

Pending publisher **tidak** memesan nama sampai benar-benar dipakai unggah
pertama; kalau orang lain mendaftarkan nama itu lebih dulu, pendaftaran ini
batal. Karena itu segera jalankan rilis setelah mendaftar.

### Tiap rilis berikutnya

Cukup `git push origin vX.Y.Z`. Job `publish` akan:

1. memastikan tag cocok dengan versi,
2. membangun sdist + wheel,
3. memeriksa metadata (`twine check --strict`),
4. mengunggah ke PyPI dengan identitas OIDC.

Setelah unggah pertama, pending publisher berubah menjadi publisher biasa, dan
tidak ada konfigurasi tambahan.

### Cadangan: unggah manual dengan token

Kalau Trusted Publishing belum siap (mis. unggah pertama tanpa pending
publisher), pakai token API sekali pakai:

```bash
python -m build
python -m twine check --strict dist/*
python -m twine upload dist/*      # isi token pypi-... saat diminta
```

Jangan pernah menyimpan token di repo, `.env`, atau skrip. Kalau perlu dipakai
di CI, taruh sebagai secret (mis. `secrets.PYPI_API_TOKEN`) dan hapus lagi
setelah proyeknya terdaftar.

## Diuji-coba di TestPyPI

Untuk membuktikan seluruh alur tanpa menyentuh PyPI asli, arahkan workflow ke
TestPyPI lewat `repository-url: https://test.pypi.org/legacy/`. TestPyPI punya
akun dan pending publisher terpisah; pakai versi uji (mis. `0.0.1`) supaya
tidak bentrok dengan nomor rilis sungguhan.

Verifikasi hasilnya:

```bash
pip install --index-url https://test.pypi.org/simple/ novel-co-writer
```