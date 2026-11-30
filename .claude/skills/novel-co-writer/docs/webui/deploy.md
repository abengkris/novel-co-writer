# Menjalankan Web UI di VPS

Fase 1-4 sudah berjalan lokal. Dokumen ini soal mengeksposnya ke jaringan dengan
aman. Aturan dasarnya: **jangan pernah buka port tanpa TLS dan tanpa token**.

## 1. Token wajib

```bash
NOVEL_WEB_TOKEN=$(openssl rand -hex 24) \
  novel-web --dir /srv/buku --host 0.0.0.0 --port 8080
```

Server menolak start bila `--host` bukan localhost dan token kosong atau kurang
dari 16 karakter. Semua `/api/*` membutuhkan `Authorization: Bearer <token>`;
halaman statis tetap terbuka (jangan taruh rahasia di halaman).

Simpan token di `~/.config/novel-co-writer/env` dengan `chmod 600`, bukan di
`.env` proyek — file proyek sering ikut tersalin atau dibagikan.

## 2. TLS di depan server

Jangan akses `http://ip-vps:8080` langsung. Dua pilihan:

**Caddy** (paling singkat, TLS otomatis):

```caddyfile
novel.contoh.id {
    reverse_proxy 127.0.0.1:8080
}
```

Server webui mendengarkan di 127.0.0.1 saja, Caddy yang menghadap internet.

**SSH tunnel** (tanpa domain, tanpa membuka port):

```bash
ssh -L 8080:127.0.0.1:8080 user@vps
# lalu buka http://127.0.0.1:8080 di laptop
```

Dengan tunnel, jalankan server tanpa `--host` (default 127.0.0.1) dan token boleh
kosong karena tidak ada yang bisa menjangkaunya dari luar.

## 3. Systemd (opsional)

```ini
[Unit]
Description=Novel Co-Writer Web UI
After=network.target

[Service]
User=penulis
WorkingDirectory=/home/penulis/novel-co-writer
EnvironmentFile=/home/penulis/.config/novel-co-writer/env
ExecStart=/usr/bin/python3 webui.py --dir /home/penulis/buku --host 127.0.0.1 --port 8080
Restart=on-failure
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

`EnvironmentFile` memuat `NOVEL_WEB_TOKEN`, `LLM_API_KEY`, `LLM_BASE_URL`, dan
`LLM_MODEL` sekaligus. File itu harus `chmod 600` milik user service.

## 4. Yang perlu diperiksa sebelum membuka port

- [ ] Token ≥ 16 karakter, disimpan di config server, tidak masuk git.
- [ ] TLS aktif (Caddy/nginx) atau akses hanya lewat SSH tunnel.
- [ ] `--dir` menunjuk folder proyek yang benar, bukan `/`.
- [ ] Backup folder proyek (git atau snapshot) sebelum menulis dari jauh.
- [ ] Paham bahwa server ini single-user: tidak ada akun, tidak ada isolasi antar
      pengguna. Satu token = satu pemilik.
- [ ] `LLM_API_KEY` di VPS adalah kunci khusus, dengan batas pemakaian, bukan kunci
      pribadi yang dipakai di banyak layanan.

## 5. Batasan yang masih ada

- Satu proyek per proses; untuk dua novel, jalankan dua port/proses.
- Log job disimpan di memori dan hilang saat restart.
- Tidak ada rate limiting bawaan; andalkan reverse proxy atau Cloudflare bila port
  memang terbuka.
- `detect` (Pangram) sengaja tidak bisa dijalankan dari UI untuk menghindari
  pemakaian kredit tak sengaja; jalankan dari CLI.
