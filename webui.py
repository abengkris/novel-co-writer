#!/usr/bin/env python3
"""Server Web UI Novel Co-Writer — hanya standard library.

Fase 1: server baca-saja untuk satu proyek. Semua perintah dijalankan lewat
``novel.run(argv)`` supaya pesan dan kode keluarnya identik dengan terminal.

Keamanan bawaan:
- Hanya mengikat 127.0.0.1 kecuali ``--host`` diubah dan ``NOVEL_WEB_TOKEN`` diisi.
- Header ``Host`` divalidasi (anti DNS-rebinding).
- Path berkas wajib berada di dalam folder proyek dan di allowlist baca.
- Eksekusi perintah diserialisasi karena ``sys.stdout`` bersifat global.

Jalankan:  python3 webui.py --dir /path/ke/proyek --port 8080
"""

import argparse
import hmac
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import novel

BASE = Path(__file__).resolve().parent


def _folder_aset():
    """webui_assets/ di samping modul (repo) atau di share/ (pip install)."""
    for kandidat in (BASE / "webui_assets",
                     Path(sys.prefix) / "share" / "novel-co-writer" / "webui_assets"):
        if kandidat.is_dir():
            return kandidat
    return BASE / "webui_assets"


ASET = _folder_aset()
BATAS_BACA = 2 * 1024 * 1024  # 2 MB, cukup untuk bab terpanjang
EKSEKUSI = threading.Lock()   # sys.stdout global: satu perintah pada satu waktu

KELOMPOK = (
    ("chapters", "*.md"),
    ("bible", "**/*.md"),
    ("scenes", "*.md"),
    ("output", "**/*.md"),
)

DIIZINKAN_BACA = {"chapters", "bible", "scenes", "drafts", "rewrite-kit", "output", "revisions"}
BERKAS_AKAR = {"novel.json", "publishing.json", "allowlist.txt"}
DITOLAK_DI_NAMA = {"__pycache__", ".git", ".novel-history"}


class GalatAPI(Exception):
    def __init__(self, status, kode, pesan):
        super().__init__(pesan)
        self.status = status
        self.kode = kode
        self.pesan = pesan


def _path_aman(akar, rel):
    """Resolve ``rel`` di dalam ``akar``; tolak traversal dan nama tersembunyi."""
    if not rel or "\x00" in rel:
        raise GalatAPI(400, "path_kosong", "Parameter path wajib diisi.")
    rel = unquote(rel).lstrip("/")
    bagian = Path(rel).parts
    if any(b in DITOLAK_DI_NAMA or b.startswith(".") for b in bagian):
        raise GalatAPI(400, "path_terlarang", "Path tersembunyi tidak boleh dibaca.")
    calon = (akar / rel).resolve()
    if calon != akar and not calon.is_relative_to(akar):
        raise GalatAPI(400, "path_di_luar_proyek", "Path berada di luar folder proyek.")
    if not calon.exists():
        raise GalatAPI(404, "tidak_ada", f"Berkas tidak ditemukan: {rel}")
    if not calon.is_file():
        raise GalatAPI(400, "bukan_berkas", f"Bukan berkas: {rel}")
    return calon


def _cek_baca(akar, rel):
    p = _path_aman(akar, rel)
    bagian = p.relative_to(akar).parts
    if len(bagian) == 1:
        if bagian[0] not in BERKAS_AKAR:
            raise GalatAPI(403, "tidak_diizinkan", f"Berkas akar tidak bisa dibaca lewat API: {rel}")
    elif bagian[0] not in DIIZINKAN_BACA:
        raise GalatAPI(403, "tidak_diizinkan", f"Folder tidak diizinkan: {bagian[0]}/")
    return p


def _proyek(akar):
    cfg_path = akar / "novel.json"
    if not cfg_path.exists():
        raise GalatAPI(409, "bukan_proyek", "novel.json tidak ada di folder ini.")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    bab = sorted((akar / cfg.get("chapters", "chapters")).glob("bab-*.md"))
    return {
        "akar": str(akar),
        "judul": cfg.get("title", ""),
        "penulis": cfg.get("author", ""),
        "bahasa": cfg.get("language", "id"),
        "bab": len(bab),
    }


def _pohon(akar):
    hasil = {}
    for nama, pola in KELOMPOK:
        folder = akar / nama
        berkas = []
        if folder.exists():
            for p in sorted(folder.glob(pola)):
                if p.is_file():
                    berkas.append({"path": p.relative_to(akar).as_posix(),
                                   "nama": p.name,
                                   "kata": len(p.read_text(encoding="utf-8").split())})
        hasil[nama] = berkas
    for nama in ("publishing.json", "allowlist.txt", "novel.json"):
        if (akar / nama).exists():
            hasil.setdefault("akar", []).append({"path": nama, "nama": nama, "kata": 0})
    return hasil


def _jalankan(akar, argumen):
    """Jalankan perintah CLI secara serial; kembalikan kode + keluaran."""
    with EKSEKUSI:
        kode, keluar, galat = novel.run(["--dir", str(akar), *argumen])
    return {"kode": kode, "keluaran": (keluar + galat).strip()}


def buat_handler(akar, token="", host_diizinkan=None):
    akar = Path(akar).resolve()
    host_diizinkan = set(host_diizinkan or {"127.0.0.1", "localhost", "::1"})

    class Handler(BaseHTTPRequestHandler):
        server_version = "NovelWeb/1.0"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # ringkas, tanpa query string
            sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

        # ------------------------------------------------------------ util HTTP
        def _kirim(self, status, isi, tipe="application/json; charset=utf-8", tambahan=None):
            badan = isi if isinstance(isi, bytes) else isi.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", tipe)
            self.send_header("Content-Length", str(len(badan)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (tambahan or {}).items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(badan)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _json(self, status, obj):
            self._kirim(status, json.dumps(obj, ensure_ascii=False, indent=2))

        def _galat(self, exc):
            self._json(exc.status, {"error": {"kode": exc.kode, "pesan": exc.pesan}})

        # ------------------------------------------------------------ penjaga
        def _cek_host(self):
            host = (self.headers.get("Host") or "").strip()
            if not host:
                raise GalatAPI(400, "host_kosong", "Header Host wajib ada.")
            nama = host.split(":")[0].strip("[]").lower()
            if nama not in host_diizinkan:
                raise GalatAPI(421, "host_tidak_dikenal", f"Host tidak diizinkan: {nama}")

        def _cek_token(self):
            if not token:
                return
            kepala = self.headers.get("Authorization") or ""
            dikirim = kepala[7:].strip() if kepala.lower().startswith("bearer ") else ""
            if not hmac.compare_digest(dikirim, token):
                raise GalatAPI(401, "token_salah", "Butuh header Authorization: Bearer <token>.")

        # ------------------------------------------------------------ routing
        def do_GET(self):
            try:
                self._cek_host()
                url = urlparse(self.path)
                jalur = url.path
                q = parse_qs(url.query)

                if jalur in ("/", "/index.html"):
                    return self._aset("index.html")
                if jalur.startswith("/assets/"):
                    return self._aset(jalur[len("/assets/"):])
                if jalur.startswith("/api/"):
                    self._cek_token()
                    return self._api(jalur, q)
                raise GalatAPI(404, "tidak_ada", f"Jalur tidak dikenal: {jalur}")
            except GalatAPI as e:
                self._galat(e)
            except Exception as e:  # jaring terakhir: jangan matikan thread handler
                self._json(500, {"error": {"kode": "internal", "pesan": str(e)}})

        def _aset(self, nama):
            calon = (ASET / unquote(nama)).resolve()
            if not calon.is_relative_to(ASET) or not calon.is_file():
                raise GalatAPI(404, "aset_tidak_ada", f"Aset tidak ada: {nama}")
            tipe = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8",
                ".svg": "image/svg+xml",
            }.get(calon.suffix, "application/octet-stream")
            self._kirim(200, calon.read_bytes(), tipe)

        def _satu(self, q, nama, default=""):
            nilai = q.get(nama, [default])
            return nilai[0] if nilai else default

        def _api(self, jalur, q):
            if jalur == "/api/project":
                return self._json(200, _proyek(akar))

            if jalur == "/api/tree":
                return self._json(200, {"akar": str(akar), "pohon": _pohon(akar)})

            if jalur == "/api/file":
                rel = self._satu(q, "path")
                p = _cek_baca(akar, rel)
                if p.stat().st_size > BATAS_BACA:
                    raise GalatAPI(413, "terlalu_besar", "Berkas melebihi 2 MB.")
                isi = p.read_text(encoding="utf-8")
                self._json(200, {
                    "path": p.relative_to(akar).as_posix(),
                    "isi": isi,
                    "kata": len(isi.split()),
                    "baris": isi.count("\n") + (1 if isi else 0),
                })

            if jalur == "/api/context":
                bab = self._satu(q, "bab")
                if not bab.isdigit() or not (1 <= int(bab) <= 999):
                    raise GalatAPI(400, "bab_tidak_valid", "Parameter bab harus 1-999.")
                maks = self._satu(q, "maks_kata", "1200")
                if not maks.isdigit() or not (200 <= int(maks) <= 8000):
                    raise GalatAPI(400, "maks_tidak_valid", "maks_kata harus 200-8000.")
                return self._json(200, _jalankan(akar, ["context", bab, "--cetak", "--maks-kata", maks]))

            if jalur == "/api/check":
                return self._json(200, _jalankan(akar, ["check", "--ringkas"]))

            raise GalatAPI(404, "tidak_ada", f"Endpoint tidak dikenal: {jalur}")

    return Handler


def buat_server(akar, host="127.0.0.1", port=8080, token=""):
    akar = Path(akar).resolve()
    if not akar.is_dir():
        raise GalatAPI(400, "folder_tidak_ada", f"Folder proyek tidak ada: {akar}")
    if not (akar / "novel.json").exists():
        raise GalatAPI(409, "bukan_proyek", f"novel.json tidak ditemukan di {akar}")
    diizinkan = {"127.0.0.1", "localhost", "::1"}
    if host not in diizinkan:
        diizinkan.add(host)
    server = ThreadingHTTPServer((host, port), buat_handler(akar, token, diizinkan))
    server.daemon_threads = True
    return server


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="novel-web",
        description="Web UI Novel Co-Writer (stdlib, baca-saja pada Fase 1).",
        epilog=(
            "Contoh:\n"
            "  novel-web --dir ./buku --port 8080\n"
            "  NOVEL_WEB_TOKEN=rahasia novel-web --dir ./buku --host 0.0.0.0 --port 8080"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--dir", default=".", help="akar proyek novel (default: direktori saat ini)")
    ap.add_argument("--host", default="127.0.0.1", help="alamat bind (default: 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8080, help="port (default: 8080; 0 = acak)")
    ap.add_argument("--token", default="", help="token Bearer; default dari NOVEL_WEB_TOKEN")
    args = ap.parse_args(argv)

    token = args.token or os.environ.get("NOVEL_WEB_TOKEN", "").strip()
    terbuka = args.host not in ("127.0.0.1", "localhost", "::1")
    if terbuka and not token:
        print("Menolak mengikat ke luar localhost tanpa token.")
        print("Setel NOVEL_WEB_TOKEN (minimal 16 karakter) atau pakai --host 127.0.0.1.")
        return 2
    if terbuka and len(token) < 16:
        print("Token terlalu pendek; minimal 16 karakter untuk host non-localhost.")
        return 2

    try:
        server = buat_server(args.dir, args.host, args.port, token)
    except GalatAPI as e:
        print(f"Gagal: {e.pesan}")
        return 2
    except OSError as e:
        print(f"Gagal membuka port {args.host}:{args.port}: {e}")
        return 2

    alamat = server.server_address
    print(f"Novel Web UI: http://{alamat[0]}:{alamat[1]}/")
    print(f"Proyek: {Path(args.dir).resolve()}")
    if token:
        print("Token aktif: permintaan /api/* butuh Authorization: Bearer <token>.")
    print("Ctrl+C untuk berhenti.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBerhenti.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
