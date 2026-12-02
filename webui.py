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
import re
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import novel
import publishing
import writer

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
    ("output", "**/*"),
)

# Semua berkas output/ tampil di sidebar; hanya teks yang bisa dibuka di editor.
TEKS_UNDUH = {
    ".pdf": "application/pdf",
    ".epub": "application/epub+zip",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}
JENIS_TEKS = {".md", ".txt", ".json", ".html", ".css", ".csv", ".svg"}

DIIZINKAN_BACA = {"chapters", "bible", "scenes", "drafts", "rewrite-kit", "output", "revisions"}
BERKAS_AKAR = {"novel.json", "publishing.json", "allowlist.txt"}
DITOLAK_DI_NAMA = {"__pycache__", ".git", ".novel-history"}

# Tulis dibatasi: runtime (novel.py, data/, templates/) tidak boleh disentuh
# dari browser. novel.json ditulis lewat form di fase berikutnya, bukan editor.
DIIZINKAN_TULIS = {"chapters", "scenes", "bible", "drafts", "rewrite-kit"}
BERKAS_TULIS_AKAR = {"publishing.json", "allowlist.txt"}
RIWAYAT = ".novel-history"
MAKS_RIWAYAT = 20
MAKS_TULIS = 5 * 1024 * 1024  # 5 MB

# Job: perintah dijalankan sebagai subprocess supaya bisa dibatalkan.
JOBS = {}
JOBS_LOCK = threading.Lock()
JOB_RUN = threading.Lock()   # satu job berat pada satu waktu
NOMOR_JOB = 0
MAKS_JOB = 20
PERINTAH_JOB = {
    "build", "check", "context", "serial", "snapshot", "package", "report",
    "review", "cards", "outline", "pacing", "validate", "pdf", "write",
    "promote",
}
FLAG_JOB = {
    "--ringkas", "--cetak", "--maks-kata", "--force", "--ketat", "--format",
    "--profil", "--label", "--adegan", "--all", "--book", "--judul",
    "--tension", "--out", "--model", "--target", "--dry-run", "--dengan-skill",
    "--maks-token", "--coba",
}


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


BERKAS_UNDUH = set(TEKS_UNDUH)
BATAS_UNDUH = 60 * 1024 * 1024  # 60 MB


def _cek_unduh(akar, rel):
    """Hanya berkas di output/ dengan tipe yang diizinkan boleh diunduh."""
    p = _path_aman(akar, rel)
    bagian = p.relative_to(akar).parts
    if len(bagian) < 2 or bagian[0] != "output":
        raise GalatAPI(403, "tidak_diizinkan", "Hanya berkas di output/ yang bisa diunduh.")
    if p.suffix.lower() not in BERKAS_UNDUH:
        raise GalatAPI(415, "tipe_tidak_didukung",
                       f"Tipe {p.suffix or '(tanpa ekstensi)'} tidak bisa diunduh lewat API ini.")
    if not p.is_file():
        raise GalatAPI(404, "tidak_ada", f"Berkas tidak ada: {rel}")
    if p.stat().st_size > BATAS_UNDUH:
        raise GalatAPI(413, "terlalu_besar", "Berkas melebihi 60 MB.")
    return p


def _path_tulis(akar, rel):
    """Resolve path yang boleh ditulis; berkas boleh belum ada."""
    if not rel or "\x00" in rel:
        raise GalatAPI(400, "path_kosong", "Parameter path wajib diisi.")
    rel = unquote(rel).lstrip("/")
    bagian = Path(rel).parts
    if any(b in DITOLAK_DI_NAMA or b.startswith(".") for b in bagian):
        raise GalatAPI(400, "path_terlarang", "Path tersembunyi tidak bisa ditulis.")
    calon = (akar / rel).resolve()
    if calon != akar and not calon.is_relative_to(akar):
        raise GalatAPI(400, "path_di_luar_proyek", "Path berada di luar folder proyek.")
    return calon, bagian


def _cek_tulis(akar, rel):
    p, bagian = _path_tulis(akar, rel)
    if len(bagian) == 1:
        if bagian[0] not in BERKAS_TULIS_AKAR:
            raise GalatAPI(403, "tidak_diizinkan",
                           f"Berkas akar ini tidak bisa ditulis dari browser: {rel}")
    elif bagian[0] not in DIIZINKAN_TULIS:
        raise GalatAPI(403, "tidak_diizinkan", f"Folder tidak bisa ditulis: {bagian[0]}/")
    if p.exists() and p.is_dir():
        raise GalatAPI(400, "bukan_berkas", f"Bukan berkas: {rel}")
    return p


def _folder_riwayat(akar, p):
    rel = p.relative_to(akar)
    return akar / RIWAYAT / rel.parent / p.stem


def _simpan_riwayat(akar, p, isi):
    """Simpan versi sebelumnya secara atomik, batasi MAKS_RIWAYAT per berkas."""
    folder = _folder_riwayat(akar, p)
    folder.mkdir(parents=True, exist_ok=True)
    cap = time.strftime("%Y%m%d-%H%M%S")
    nama = f"{cap}-{int(time.time() * 1000) % 1000:03d}.md"
    tujuan = folder / nama
    urutan = 2
    while tujuan.exists():
        nama = f"{cap}-{int(time.time() * 1000) % 1000:03d}-{urutan}.md"
        tujuan = folder / nama
        urutan += 1
    publishing.tulis(tujuan, isi)
    if not tujuan.is_file() or tujuan.read_text(encoding="utf-8") != isi:
        raise RuntimeError(f"Gagal memverifikasi riwayat berkas: {tujuan}")
    versi = sorted(folder.glob("*.md"))
    for lama in versi[:-MAKS_RIWAYAT]:
        lama.unlink(missing_ok=True)
    return nama


def _daftar_riwayat(akar, p):
    folder = _folder_riwayat(akar, p)
    if not folder.exists():
        return []
    hasil = []
    for f in sorted(folder.glob("*.md"), reverse=True):
        try:
            isi = f.read_text(encoding="utf-8")
        except OSError:
            continue
        hasil.append({"versi": f.name, "waktu": f.stat().st_mtime,
                      "kata": len(isi.split())})
    return hasil


def _parse_check(teks):
    """Ubah keluaran ``check`` menjadi daftar bab + masalah (baris bila ada)."""
    bab, total = [], None
    for baris in teks.splitlines():
        m = re.match(r"^==\s+(\S+\.md)\s+\|\s*(.+)$", baris)
        if m:
            bab.append({"berkas": m.group(1), "status": m.group(2).strip(), "masalah": []})
            continue
        if bab and baris.startswith("  - "):
            pesan = baris[4:].strip()
            hit = re.search(r"baris\s+(\d+)", pesan)
            bab[-1]["masalah"].append({"pesan": pesan,
                                       "baris": int(hit.group(1)) if hit else None,
                                       "tinjau": False})
            continue
        if bab and baris.startswith("  tinjau: "):
            bab[-1]["masalah"].append({"pesan": baris.strip()[len("tinjau: "):],
                                       "baris": None, "tinjau": True})
    m = re.search(r"^(\d+) masalah\.$", teks, re.M)
    if m:
        total = int(m.group(1))
    return {"bab": bab, "total": total}


def _validasi_argumen(cmd, args):
    if cmd not in PERINTAH_JOB:
        raise GalatAPI(400, "perintah_ditolak", f"Perintah tidak bisa dijalankan dari UI: {cmd}")
    if not isinstance(args, list) or len(args) > 10:
        raise GalatAPI(400, "argumen_tidak_valid", "Argumen harus list, maksimal 10 item.")
    bersih = []
    for a in args:
        if not isinstance(a, str) or not a or len(a) > 120 or any(c in a for c in "\n\r\x00"):
            raise GalatAPI(400, "argumen_tidak_valid", f"Argumen tidak valid: {a!r}")
        if a.startswith("-") and a not in FLAG_JOB:
            raise GalatAPI(400, "flag_ditolak", f"Flag tidak diizinkan: {a}")
        bersih.append(a)
    return bersih


def _mulai_job(akar, cmd, args):
    global NOMOR_JOB
    with JOBS_LOCK:
        NOMOR_JOB += 1
        jid = f"{NOMOR_JOB:04d}"
        job = {"id": jid, "cmd": cmd, "args": list(args), "status": "antre",
               "log": [], "kode": None, "mulai": time.time(), "selesai": None,
               "diminta_batal": False, "pid": None}
        JOBS[jid] = job
        for usang in sorted(JOBS)[:-MAKS_JOB]:
            if JOBS[usang]["status"] not in ("jalan", "antre"):
                JOBS.pop(usang, None)
    threading.Thread(target=_jalankan_job, args=(akar, jid), daemon=True).start()
    return job


def _jalankan_job(akar, jid):
    job = JOBS[jid]
    with JOB_RUN:  # job berat antre, bukan berjalan bersamaan
        if job["diminta_batal"]:
            job["status"] = "dibatalkan"
            job["selesai"] = time.time()
            return
        skrip = BASE / "novel.py"
        dasar = ([sys.executable, str(skrip)] if skrip.exists()
                 else [sys.executable, "-m", "novel"])
        perintah = dasar + ["--dir", str(akar), job["cmd"], *job["args"]]
        job["status"] = "jalan"
        proses = None
        try:
            proses = subprocess.Popen(
                perintah, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, cwd=str(BASE),
            )
            job["pid"] = proses.pid
            for baris in proses.stdout:
                job["log"].append(baris.rstrip("\n"))
                if job["diminta_batal"]:
                    proses.terminate()
                    break
            kode = proses.wait(timeout=60)
            job["kode"] = kode
            job["status"] = ("dibatalkan" if job["diminta_batal"]
                             else ("selesai" if kode == 0 else "gagal"))
        except Exception as e:  # jangan biarkan thread mati diam-diam
            job["log"].append(f"Gagal menjalankan perintah: {e}")
            job["status"] = "gagal"
            job["kode"] = job["kode"] if job["kode"] is not None else 1
        finally:
            if proses is not None:
                try:
                    if proses.poll() is None:
                        proses.terminate()
                        proses.wait(timeout=10)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                if proses.stdout is not None:
                    proses.stdout.close()
            job["selesai"] = time.time()
            job["pid"] = None


def _ringkas_job(job, penuh=False):
    data = {"id": job["id"], "cmd": job["cmd"], "args": job["args"],
            "status": job["status"], "kode": job["kode"],
            "mulai": job["mulai"], "selesai": job["selesai"]}
    data["log"] = job["log"][-600:] if penuh else job["log"][-20:]
    return data


def _env_server():
    return writer.config_dir() / "env"


def _baca_env_server():
    p = _env_server()
    if not p.exists():
        return {}
    return writer._dari_berkas(p)


def _simpan_env_server(nilai):
    """Tulis kredensial server dengan mode 600; kunci tidak pernah dikembalikan."""
    p = _env_server()
    p.parent.mkdir(parents=True, exist_ok=True)
    isi = "".join(f"{k}={v}\n" for k, v in sorted(nilai.items()) if str(v).strip())
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(isi, encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)
    os.chmod(p, 0o600)


def _pratinjau(teks):
    """Markdown ke HTML memakai pandoc; tanpa pandoc kembalikan mode teks."""
    if not shutil.which("pandoc"):
        return {"mode": "teks", "html": ""}
    hasil = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "html", "--wrap=none"],
        input=teks, capture_output=True, text=True,
    )
    if hasil.returncode != 0:
        raise GalatAPI(500, "pandoc_gagal", (hasil.stderr or "pandoc gagal")[:300])
    return {"mode": "html", "html": hasil.stdout}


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
                if not p.is_file():
                    continue
                jenis = p.suffix.lower()
                kata = 0
                if jenis in JENIS_TEKS and p.stat().st_size <= BATAS_BACA:
                    try:
                        kata = len(p.read_text(encoding="utf-8").split())
                    except (OSError, UnicodeDecodeError):
                        kata = 0
                rel = p.relative_to(folder).as_posix()
                berkas.append({"path": p.relative_to(akar).as_posix(),
                               "nama": p.name, "rel": rel, "jenis": jenis.lstrip("."),
                               "teks": jenis in JENIS_TEKS, "kata": kata})
        hasil[nama] = berkas
    for nama in ("publishing.json", "allowlist.txt", "novel.json"):
        if (akar / nama).exists():
            hasil.setdefault("akar", []).append({"path": nama, "nama": nama, "rel": nama,
                                                 "jenis": "json" if nama.endswith(".json") else "txt",
                                                 "teks": True, "kata": 0})
    return hasil


def _jalankan(akar, argumen):
    """Jalankan perintah CLI secara serial; kembalikan kode + keluaran."""
    with EKSEKUSI:
        kode, keluar, galat = novel.run(["--dir", str(akar), *argumen])
    return {"kode": kode, "keluaran": (keluar + galat).strip()}


def _path_snapshot_dari_keluaran(akar, keluaran):
    """Ambil path direktori snapshot dari keluaran ``novel snapshot``."""
    akar = Path(akar).resolve()
    revisions = (akar / "revisions").resolve()
    for baris in reversed(keluaran.splitlines()):
        m = re.match(r"^Snapshot:\s*(.+)$", baris.strip())
        if not m:
            continue
        calon = Path(m.group(1).strip())
        if not calon.is_absolute():
            calon = akar / calon
        calon = calon.resolve()
        if calon.is_relative_to(revisions):
            return calon
    return None


def _wajib_snapshot(akar, label=None):
    """Jalankan snapshot dan verifikasi keutuhannya; gagal = batalkan operasi."""
    arg = ["snapshot"] + (["--label", label] if label else [])
    snap = _jalankan(akar, arg)
    if snap.get("kode") != 0:
        detail = snap.get("keluaran") or "perintah snapshot gagal"
        raise GalatAPI(500, "snapshot_gagal",
                       f"Snapshot gagal dibuat; operasi dibatalkan: {detail}")
    keluaran = snap.get("keluaran") or ""
    dest = _path_snapshot_dari_keluaran(akar, keluaran)
    if dest is None or not dest.is_dir():
        raise GalatAPI(500, "snapshot_tidak_valid",
                       "Snapshot tidak menghasilkan folder cadangan yang valid; operasi dibatalkan.")
    try:
        novel.verifikasi_snapshot(akar, dest)
    except Exception as e:
        raise GalatAPI(500, "snapshot_tidak_valid",
                       f"Verifikasi snapshot gagal; operasi dibatalkan: {e}") from e
    return snap


def buat_handler(ctx, token="", host_diizinkan=None):
    host_diizinkan = set(host_diizinkan or {"127.0.0.1", "localhost", "::1"})

    class Handler(BaseHTTPRequestHandler):
        server_version = "NovelWeb/1.0"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # ringkas, tanpa query string
            sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

        def handle_one_request(self):
            """Klien yang memutus koneksi bukan galat; tutup tanpa traceback."""
            try:
                super().handle_one_request()
            except GALAT_KONEKSI:
                self.close_connection = True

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

        def _cek_asal(self):
            """Tolak permintaan tulis dari origin lain (CSRF / tab jahat)."""
            asal = self.headers.get("Origin")
            if not asal:
                return
            nama = (urlparse(asal).hostname or "").lower()
            if nama not in host_diizinkan:
                raise GalatAPI(403, "asal_ditolak", f"Origin tidak diizinkan: {nama}")

        def _badan(self):
            try:
                panjang = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise GalatAPI(400, "panjang_tidak_valid", "Content-Length tidak valid.")
            if panjang > MAKS_TULIS:
                raise GalatAPI(413, "terlalu_besar", "Badan permintaan melebihi 5 MB.")
            mentah = self.rfile.read(panjang) if panjang else b"{}"
            try:
                return json.loads(mentah.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise GalatAPI(400, "json_rusak", "Badan permintaan bukan JSON valid.")

        # ------------------------------------------------------------ routing
        def do_GET(self):
            self.akar = ctx["akar"]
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
                return self._json(200, _proyek(self.akar))

            if jalur == "/api/tree":
                return self._json(200, {"akar": str(self.akar), "pohon": _pohon(self.akar)})

            if jalur == "/api/unduh":
                p = _cek_unduh(self.akar, self._satu(q, "path"))
                lampiran = self._satu(q, "unduh") == "1"
                disposisi = "attachment" if lampiran else "inline"
                tipe = TEKS_UNDUH.get(p.suffix.lower(), "application/octet-stream")
                return self._kirim(200, p.read_bytes(), tipe, {
                    "Content-Disposition": f'{disposisi}; filename="{p.name}"'})

            if jalur == "/api/file":
                rel = self._satu(q, "path")
                p = _cek_baca(self.akar, rel)
                if p.suffix.lower() not in JENIS_TEKS:
                    raise GalatAPI(415, "biner",
                                   f"{p.name} adalah berkas biner; pakai tombol Buka/Unduh.")
                if p.stat().st_size > BATAS_BACA:
                    raise GalatAPI(413, "terlalu_besar", "Berkas melebihi 2 MB.")
                isi, hash_, mtime = publishing.baca_berkas(p)
                self._json(200, {
                    "path": p.relative_to(self.akar).as_posix(),
                    "isi": isi,
                    "hash": hash_,
                    "mtime": mtime,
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
                return self._json(200, _jalankan(self.akar, ["context", bab, "--cetak", "--maks-kata", maks]))

            if jalur == "/api/check":
                hasil = _jalankan(self.akar, ["check", "--ringkas"])
                hasil["rinci"] = _parse_check(hasil["keluaran"])
                return self._json(200, hasil)

            if jalur == "/api/preview":
                p = _cek_baca(self.akar, self._satu(q, "path"))
                if p.stat().st_size > BATAS_BACA:
                    raise GalatAPI(413, "terlalu_besar", "Berkas melebihi 2 MB.")
                data = _pratinjau(p.read_text(encoding="utf-8"))
                data["path"] = p.relative_to(self.akar).as_posix()
                return self._json(200, data)

            if jalur == "/api/history":
                p = _cek_tulis(self.akar, self._satu(q, "path"))
                versi = self._satu(q, "versi")
                if versi:
                    if not re.fullmatch(r"[A-Za-z0-9._-]+\.md", versi):
                        raise GalatAPI(400, "versi_tidak_valid", "Nama versi tidak valid.")
                    folder = _folder_riwayat(self.akar, p).resolve()
                    sumber = (folder / versi).resolve()
                    if not sumber.is_relative_to(folder) or not sumber.is_file():
                        raise GalatAPI(404, "versi_tidak_ada", "Versi riwayat tidak ditemukan.")
                    return self._json(200, {"versi": versi,
                                            "isi": sumber.read_text(encoding="utf-8")})
                return self._json(200, {"path": p.relative_to(self.akar).as_posix(),
                                        "versi": _daftar_riwayat(self.akar, p)})

            if jalur == "/api/settings":
                konf = writer.konfigurasi(self.akar)
                envs = _baca_env_server()
                pangram = (os.environ.get("PANGRAM_API_KEY")
                           or envs.get("PANGRAM_API_KEY") or "")
                return self._json(200, {
                    "llm": {"base_url": konf["base"], "model": konf["model"],
                            "key_set": bool(konf["key"]),
                            "key_tail": konf["key"][-4:] if konf["key"] else "",
                            "di_server": "LLM_API_KEY" in envs},
                    "pangram": {"key_set": bool(pangram)},
                })

            if jalur == "/api/pdf/engine":
                mesin = publishing.mesin_pdf()
                return self._json(200, {"ada": bool(mesin), "mesin": mesin,
                                        "perintah": _perintah_mesin_pdf()})

            if jalur == "/api/projects":
                return self._json(200, {
                    "akar": str(self.akar),
                    "proyek": [_info_proyek(p) for p in _daftar_proyek(ctx["roots"])],
                })

            if jalur == "/api/jobs":
                with JOBS_LOCK:
                    daftar = [_ringkas_job(j, penuh=False) for j in JOBS.values()]
                daftar.sort(key=lambda x: x["id"], reverse=True)
                return self._json(200, {"jobs": daftar[:10]})

            if jalur.startswith("/api/jobs/"):
                jid = jalur.rsplit("/", 1)[-1]
                job = JOBS.get(jid)
                if not job:
                    raise GalatAPI(404, "job_tidak_ada", f"Job tidak ditemukan: {jid}")
                return self._json(200, _ringkas_job(job, penuh=True))

            raise GalatAPI(404, "tidak_ada", f"Endpoint tidak dikenal: {jalur}")

        # ------------------------------------------------------------ tulis
        def do_PUT(self):
            self.akar = ctx["akar"]
            try:
                self._cek_host()
                self._cek_token()
                self._cek_asal()
                data = self._badan()
                rel = str(data.get("path") or "")
                isi = data.get("isi")
                if not isinstance(isi, str):
                    raise GalatAPI(400, "isi_tidak_valid", "Field isi wajib berupa string.")
                p = _cek_tulis(self.akar, rel)
                lama, hash_lama, _ = publishing.baca_berkas(p)
                if str(data.get("if_match") or "") != hash_lama:
                    return self._json(409, {
                        "error": {"kode": "konflik", "pesan": "Berkas berubah di tempat lain."},
                        "sekarang": {"isi": lama or "", "hash": hash_lama},
                    })
                if lama is not None and lama != isi:
                    _simpan_riwayat(self.akar, p, lama)
                publishing.tulis(p, isi)
                _, hash_baru, mtime = publishing.baca_berkas(p)
                self._json(200, {"path": p.relative_to(self.akar).as_posix(), "hash": hash_baru,
                                 "mtime": mtime, "kata": len(isi.split())})
            except GalatAPI as e:
                self._galat(e)
            except Exception as e:
                self._json(500, {"error": {"kode": "internal", "pesan": str(e)}})

        def do_POST(self):
            self.akar = ctx["akar"]
            try:
                self._cek_host()
                self._cek_token()
                self._cek_asal()
                jalur = urlparse(self.path).path
                if jalur == "/api/open":
                    data = self._badan()
                    tujuan = str(data.get("path") or "").strip()
                    if not tujuan:
                        raise GalatAPI(400, "path_kosong", "Field path wajib diisi.")
                    p = Path(tujuan).resolve()
                    if p not in _daftar_proyek(ctx["roots"]):
                        raise GalatAPI(403, "di_luar_izin",
                                       "Proyek tidak ada di folder yang diizinkan.")
                    ctx["akar"] = p
                    return self._json(200, {"akar": str(p), "proyek": _proyek(p)})

                if jalur == "/api/run":
                    data = self._badan()
                    cmd = str(data.get("cmd") or "")
                    if not cmd:
                        raise GalatAPI(400, "perintah_kosong", "Field cmd wajib diisi.")
                    args = _validasi_argumen(cmd, data.get("args") or [])
                    job = _mulai_job(self.akar, cmd, args)
                    return self._json(202, {"id": job["id"], "status": job["status"]})

                if jalur.startswith("/api/jobs/") and jalur.endswith("/cancel"):
                    jid = jalur.split("/")[3]
                    job = JOBS.get(jid)
                    if not job:
                        raise GalatAPI(404, "job_tidak_ada", f"Job tidak ditemukan: {jid}")
                    job["diminta_batal"] = True
                    pid = job.get("pid")
                    if pid:
                        try:
                            os.kill(pid, 15)
                        except OSError:
                            pass
                    return self._json(200, {"id": jid, "status": job["status"],
                                            "diminta_batal": True})

                if jalur == "/api/settings/llm":
                    data = self._badan()
                    nilai = _baca_env_server()
                    base = str(data.get("base_url") or "").strip().rstrip("/")
                    model = str(data.get("model") or "").strip()
                    kunci = str(data.get("api_key") or "").strip()
                    if base and not re.match(r"^https?://[A-Za-z0-9_.:\-/]+$", base):
                        raise GalatAPI(400, "base_tidak_valid", "Base URL harus http(s)://…")
                    if model and not re.fullmatch(r"[A-Za-z0-9._:/-]{1,80}", model):
                        raise GalatAPI(400, "model_tidak_valid", "Nama model tidak valid.")
                    if kunci and len(kunci) < 8:
                        raise GalatAPI(400, "kunci_terlalu_pendek", "API key minimal 8 karakter.")
                    if base:
                        nilai["LLM_BASE_URL"] = base
                    if model:
                        nilai["LLM_MODEL"] = model
                    if kunci:
                        nilai["LLM_API_KEY"] = kunci
                    if data.get("hapus_key"):
                        nilai.pop("LLM_API_KEY", None)
                    _simpan_env_server(nilai)
                    return self._json(200, {"ok": True,
                                            "key_set": bool(nilai.get("LLM_API_KEY")),
                                            "base_url": nilai.get("LLM_BASE_URL", writer.BASE_BAWAAN),
                                            "model": nilai.get("LLM_MODEL", writer.MODEL_BAWAAN)})

                if jalur == "/api/settings/test":
                    konf = writer.konfigurasi(self.akar)
                    if not konf["key"]:
                        raise GalatAPI(400, "kunci_kosong", "API key belum diisi.")
                    try:
                        model = writer.daftar_model(konf)
                    except Exception as e:  # jaringan/HTTP: laporkan, jangan 500
                        return self._json(200, {"ok": False, "pesan": str(e)[:700],
                                                "base_url": konf["base"]})
                    return self._json(200, {"ok": True, "jumlah": len(model),
                                            "contoh": model[:5], "base_url": konf["base"],
                                            "catatan": "" if model else
                                            "daftar model tidak tersedia; kunci diuji lewat chat"})

                if jalur == "/api/promote":
                    data = self._badan()
                    bab = str(data.get("bab") or "").strip()
                    if not bab.isdigit() or not (1 <= int(bab) <= 999):
                        raise GalatAPI(400, "bab_tidak_valid", "Nomor bab harus 1-999.")
                    nomor_bab = int(bab)
                    draf = self.akar / "drafts" / f"bab-{nomor_bab:02d}.md"
                    if not draf.exists():
                        raise GalatAPI(404, "draf_tidak_ada",
                                       f"Belum ada draf: drafts/bab-{nomor_bab:02d}.md")
                    target = self.akar / "chapters" / f"bab-{nomor_bab:02d}.md"
                    lama, hash_lama, _ = publishing.baca_berkas(target)
                    if str(data.get("if_match") or "") != hash_lama:
                        return self._json(409, {
                            "error": {"kode": "konflik",
                                      "pesan": "Berkas bab berubah di tempat lain."},
                            "sekarang": {"isi": lama or "", "hash": hash_lama},
                        })

                    if_match_draf = str(data.get("if_match_draf") or "").strip()
                    paksa = bool(data.get("paksa"))
                    try:
                        cfg = novel.muat(str(self.akar))
                        cek = novel.periksa_berkas(cfg, draf, nomor_bab=nomor_bab)
                    except (RuntimeError, SystemExit) as e:
                        raise GalatAPI(422, "draf_tidak_terbaca", str(e)) from e

                    if if_match_draf and if_match_draf != cek["hash"]:
                        return self._json(409, {
                            "error": {"kode": "draf_berubah",
                                      "pesan": "Berkas draf berubah setelah dimuat; muat ulang sebelum promote."},
                            "sekarang": {"isi": cek["isi"], "hash": cek["hash"]},
                        })

                    tinjau = list(cek["tinjau"])
                    if cek["dialog_pendek"]:
                        tinjau.append("dialog pendek (bukan kegagalan)")
                    ringkasan_validasi = {
                        "ok": cek["ok"],
                        "masalah": cek["masalah"],
                        "tinjau": tinjau,
                    }

                    if not cek["ok"] and not paksa:
                        contoh = "; ".join(cek["masalah"][:3])
                        return self._json(422, {
                            "error": {
                                "kode": "validasi_gagal",
                                "pesan": (f"Draf memiliki {len(cek['masalah'])} masalah check "
                                          f"({contoh}). Perbaiki draf sebelum promote."),
                            },
                            "validasi": ringkasan_validasi,
                        })

                    _, hash_draf_kini, _ = publishing.baca_berkas(draf)
                    if hash_draf_kini != cek["hash"]:
                        return self._json(409, {
                            "error": {"kode": "draf_berubah",
                                      "pesan": "Berkas draf berubah saat validasi; promote dibatalkan."},
                        })

                    isi = cek["isi"]
                    snap = _wajib_snapshot(self.akar, "sebelum-promote")

                    _, hash_draf_akhir, _ = publishing.baca_berkas(draf)
                    if hash_draf_akhir != cek["hash"]:
                        return self._json(409, {
                            "error": {"kode": "draf_berubah",
                                      "pesan": "Berkas draf berubah setelah validasi; promote dibatalkan."},
                        })
                    _, hash_target_akhir, _ = publishing.baca_berkas(target)
                    if hash_target_akhir != hash_lama:
                        return self._json(409, {
                            "error": {"kode": "konflik",
                                      "pesan": "Berkas bab berubah di tempat lain saat promote."},
                        })

                    if lama is not None and lama != isi:
                        _simpan_riwayat(self.akar, target, lama)
                    publishing.tulis(target, isi)
                    _, hash_baru, mtime = publishing.baca_berkas(target)
                    return self._json(200, {"path": target.relative_to(self.akar).as_posix(),
                                            "hash": hash_baru, "mtime": mtime,
                                            "kata": cek["kata"],
                                            "snapshot": snap["keluaran"],
                                            "validasi": ringkasan_validasi})

                if jalur == "/api/snapshot":
                    label = str(self._badan().get("label") or "").strip()
                    if label and not re.fullmatch(r"[A-Za-z0-9 _-]{1,40}", label):
                        raise GalatAPI(400, "label_tidak_valid",
                                       "Label hanya huruf, angka, spasi, - dan _ (maks 40).")
                    return self._json(200, _wajib_snapshot(self.akar, label or None))
                if jalur == "/api/history/restore":
                    data = self._badan()
                    p = _cek_tulis(self.akar, str(data.get("path") or ""))
                    versi = str(data.get("versi") or "")
                    if not re.fullmatch(r"[A-Za-z0-9._-]+\.md", versi):
                        raise GalatAPI(400, "versi_tidak_valid", "Nama versi tidak valid.")
                    folder = _folder_riwayat(self.akar, p).resolve()
                    sumber = (folder / versi).resolve()
                    if not sumber.is_relative_to(folder) or not sumber.is_file():
                        raise GalatAPI(404, "versi_tidak_ada", "Versi riwayat tidak ditemukan.")
                    lama, hash_lama, _ = publishing.baca_berkas(p)
                    if str(data.get("if_match") or "") != hash_lama:
                        return self._json(409, {
                            "error": {"kode": "konflik", "pesan": "Berkas berubah di tempat lain."},
                            "sekarang": {"isi": lama or "", "hash": hash_lama},
                        })
                    isi = sumber.read_text(encoding="utf-8")
                    snap = _wajib_snapshot(self.akar, "sebelum-restore")
                    if lama is not None and lama != isi:
                        _simpan_riwayat(self.akar, p, lama)
                    publishing.tulis(p, isi)
                    _, hash_baru, mtime = publishing.baca_berkas(p)
                    return self._json(200, {"path": p.relative_to(self.akar).as_posix(),
                                            "hash": hash_baru, "mtime": mtime,
                                            "kata": len(isi.split()),
                                            "snapshot": snap["keluaran"]})
                raise GalatAPI(404, "tidak_ada", f"Endpoint tidak dikenal: {jalur}")
            except GalatAPI as e:
                self._galat(e)
            except Exception as e:
                self._json(500, {"error": {"kode": "internal", "pesan": str(e)}})

    return Handler


def _perintah_mesin_pdf():
    """Saran pemasangan mesin PDF; hanya teks, tidak pernah dijalankan server.

    Nama paket berbeda antara apt (Ubuntu/Debian) dan pkg (Termux): apt memakai
    ``texlive-fonts-recommended`` bertanda hubung. Perintah apt diverifikasi
    terhadap image proot Ubuntu yang dipakai proyek ini.
    """
    termux = os.environ.get("PREFIX", "").startswith("/data/data/com.termux")
    linux = sys.platform.startswith("linux")
    saran = [
        {"label": "Ubuntu/Debian (termasuk proot)",
         "teks": "apt-get install texlive-xetex texlive-fonts-recommended",
         "catatan": "±300 MB; tanpa sudo bila sudah root",
         "cocok": linux and not termux},
        {"label": "macOS",
         "teks": "brew install --cask mactex-no-gui",
         "catatan": "±4 GB",
         "cocok": sys.platform == "darwin"},
        {"label": "Tectonic (satu biner)",
         "teks": "https://github.com/tectonic-typesetting/tectonic/releases",
         "catatan": "unduh rilis sesuai OS, taruh tectonic di PATH",
         "cocok": termux},
    ]
    if termux:
        saran.insert(0, {
            "label": "Termux (Android)",
            "teks": "pkg install texlive-xetex texlive-fonts-recommended",
            "catatan": "bila nama paket tidak ada, cek dengan pkg search texlive",
            "cocok": True})
    return saran


def _info_proyek(p):
    try:
        cfg = json.loads((Path(p) / "novel.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"path": str(p), "judul": "(tidak terbaca)"}
    return {"path": str(p), "judul": cfg.get("title", "(tanpa judul)"),
            "penulis": cfg.get("author", "")}


def _daftar_proyek(roots):
    """Proyek di root yang diizinkan: root itu sendiri dan anak-anaknya."""
    hasil = []
    for r in roots:
        kandidat = [r]
        try:
            kandidat += [x for x in r.iterdir() if x.is_dir()]
        except OSError:
            continue
        for c in kandidat:
            if (c / "novel.json").exists() and c not in hasil:
                hasil.append(c)
    return sorted(hasil, key=lambda x: str(x).lower())


GALAT_KONEKSI = (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)


class ServerWeb(ThreadingHTTPServer):
    """ThreadingHTTPServer yang tidak berisik saat peramban menutup koneksi.

    Reload, tab ditutup, atau tombol Back membuat klien memutus socket ketika
    server masih membaca. Itu bukan kesalahan server, jadi tidak perlu
    traceback; galat lain tetap dilaporkan seperti biasa.
    """

    daemon_threads = True

    def handle_error(self, request, client_address):
        galat = sys.exc_info()[1]
        if isinstance(galat, GALAT_KONEKSI):
            return
        super().handle_error(request, client_address)


def buat_server(akar, host="127.0.0.1", port=8080, token="", allow=None):
    akar = Path(akar).resolve()
    if not akar.is_dir():
        raise GalatAPI(400, "folder_tidak_ada", f"Folder proyek tidak ada: {akar}")
    if not (akar / "novel.json").exists():
        raise GalatAPI(409, "bukan_proyek",
                       f"novel.json tidak ditemukan di {akar}. "
                       f"Jalankan `novel adopsi {akar}` untuk menjadikannya proyek.")
    roots = [akar.parent]
    for extra in (allow or []):
        p = Path(extra).resolve()
        if p.is_dir() and p not in roots:
            roots.append(p)
    ctx = {"akar": akar, "roots": roots}
    diizinkan = {"127.0.0.1", "localhost", "::1"}
    if host not in diizinkan:
        diizinkan.add(host)
    return ServerWeb((host, port), buat_handler(ctx, token, diizinkan))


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
    ap.add_argument("--allow", action="append", default=[],
                    help="folder tambahan yang boleh dibuka (bisa diulang)")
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
        server = buat_server(args.dir, args.host, args.port, token, allow=args.allow)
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
