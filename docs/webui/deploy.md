# Running the Web UI on a VPS

Phases 1-4 already run locally. This document is about exposing it to the network
safely. The base rule: **never open a port without TLS and without a token**.

## 1. Token mandatory

```bash
NOVEL_WEB_TOKEN=$(openssl rand -hex 24) \
  novel-web --dir /srv/buku --host 0.0.0.0 --port 8080
```

The server refuses to start when `--host` is not localhost and the token is empty
or shorter than 16 characters. Every `/api/*` needs `Authorization: Bearer
<token>`; static pages stay open (do not put secrets on a page).

Store the token in `~/.config/novel-co-writer/env` with `chmod 600`, not in the
project `.env` — project files are often copied along or shared.

## 2. TLS in front of the server

Do not reach `http://ip-vps:8080` directly. Two options:

**Caddy** (shortest, automatic TLS):

```caddyfile
novel.contoh.id {
    reverse_proxy 127.0.0.1:8080
}
```

The webui server listens on 127.0.0.1 only, Caddy faces the internet.

**SSH tunnel** (no domain, no open port):

```bash
ssh -L 8080:127.0.0.1:8080 user@vps
# then open http://127.0.0.1:8080 on the laptop
```

With a tunnel, run the server without `--host` (default 127.0.0.1) and the token
may be empty because nothing outside can reach it.

## 3. Systemd (optional)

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

`EnvironmentFile` loads `NOVEL_WEB_TOKEN`, `LLM_API_KEY`, `LLM_BASE_URL`, and
`LLM_MODEL` all at once. That file must be `chmod 600` and owned by the service
user.

## 4. What to check before opening a port

- [ ] Token ≥ 16 characters, stored in the server config, not committed to git.
- [ ] TLS on (Caddy/nginx) or access only through an SSH tunnel.
- [ ] `--dir` points at the right project folder, not `/`.
- [ ] Back up the project folder (git or snapshot) before writing remotely.
- [ ] Understand that this server is single-user: no accounts, no isolation between
      users. One token = one owner.
- [ ] `LLM_API_KEY` on the VPS is a dedicated key with a usage cap, not a personal
      key shared across many services.

## 5. Limits that remain

- One project per process; for two novels, run two ports/processes.
- Job logs are kept in memory and lost on restart.
- No built-in rate limiting; rely on a reverse proxy or Cloudflare if the port is
  actually open.
- `detect` (Pangram) deliberately cannot be run from the UI to avoid accidental
  credit use; run it from the CLI.