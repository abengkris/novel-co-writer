#!/usr/bin/env python3
"""Server Web UI Novel Co-Writer — hanya standard library.

Server untuk satu proyek: baca, sunting berkas (If-Match + riwayat), dan jalankan
perintah berat sebagai background job. Semua perintah dijalankan lewat
``novel.run(argv)`` supaya pesan dan kode keluarnya identik dengan terminal.

Keamanan bawaan:
- Hanya mengikat 127.0.0.1 kecuali ``--host`` diubah dan ``NOVEL_WEB_TOKEN`` diisi.
- Header ``Host`` divalidasi (anti DNS-rebinding).
- Path berkas wajib berada di dalam folder proyek dan di allowlist baca.
- Eksekusi perintah diserialisasi karena ``sys.stdout`` bersifat global.

Jalankan:  python3 webui.py --dir /path/ke/proyek --port 8080
"""

import argparse
import concurrent.futures
import contextlib
import hmac
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse, urlsplit

# Sama seperti publishing: editable install lama tidak memetakan modul baru.
_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)

import detect
import messages
import novel
import project_paths
import publishing
import writer

BASE = Path(__file__).resolve().parent

# Batas tunggu lock proyek untuk penulisan Web UI (detik); bisa ditimpa env.
TUNGGU_LOCK = 30.0


@contextlib.contextmanager
def _kunci_tulis(akar):
    """Pegang project lock untuk satu critical section tulis endpoint Web UI.

    ``TimeoutError`` diterjemahkan menjadi ``GalatAPI`` 503 ``proyek_terkunci``
    supaya request yang gagal mendapat lock TIDAK mengubah berkas dan klien
    menerima pesan yang jelas (bukan 500).
    """
    try:
        with publishing.kunci_proyek(akar, tunggu=TUNGGU_LOCK):
            yield
    except TimeoutError as e:
        raise GalatAPI(503, "proyek_terkunci",
                       f"Proyek sedang dipakai proses lain, coba lagi: {e}") from e


@contextlib.contextmanager
def _kunci_tulis_eksekusi(akar):
    """Pegang EKSEKUSI lalu project lock — urutan global EKSEKUSI -> projlock.

    Dipakai endpoint yang di dalam critical section-nya memanggil
    ``_wajib_snapshot`` (yang menjalankan ``novel.run`` in-process dan meminta
    EKSEKUSI lagi). Dengan EKSEKUSI (RLock) diakuisisi LEBIH DULU di thread yang
    sama, permintaan ulang di dalamnya menjadi reentrant — sekaligus mencegah
    ABBA lintas-thread: semua pemegang projlock yang akan meminta EKSEKUSI sudah
    memegang EKSEKUSI lebih dulu. Atomicity tetap: seluruh body (baca-hash ->
    If-Match -> snapshot -> history -> tulis) berada di bawah projlock yang sama.
    """
    with EKSEKUSI:
        with _kunci_tulis(akar):
            yield


def _folder_aset():
    """webui_assets/ di samping modul (repo) atau di share/ (pip install)."""
    for kandidat in [BASE / "webui_assets"] + [
            akar / "webui_assets" for akar in project_paths.data_share_dirs()]:
        if kandidat.is_dir():
            return kandidat
    return BASE / "webui_assets"


ASET = _folder_aset()
BATAS_BACA = 2 * 1024 * 1024  # 2 MB, cukup untuk bab terpanjang
EKSEKUSI = threading.RLock()   # sys.stdout global: satu perintah pada satu waktu.
# RLock (bukan Lock) supaya jalur yang memegang EKSEKUSI lalu (via snapshot ->
# novel.run in-process) meminta EKSEKUSI lagi pada THREAD YANG SAMA tidak
# self-deadlock. Ini BUKAN solusi ABBA lintas-thread; urutan global (EKSEKUSI ->
# project lock) yang menyelesaikannya (lihat _kunci_tulis_eksekusi).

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

DIIZINKAN_BACA = {"chapters", "bible", "scenes", "drafts", "rewrite-kit", "output",
                  "revisions", ".ncw"}
# Berkas akar yang boleh dibaca. `novel.json`/`publishing.json` tetap ada untuk
# proyek lama; di mode `.ncw/` padanannya ada di dalam `.ncw/` (lihat `.ncw`
# di DIIZINKAN_BACA) dan `workspace.json`/`secrets.env` tidak ikut terdaftar.
BERKAS_AKAR = {"novel.json", "publishing.json", "allowlist.txt"}
BERKAS_AKAR_NCW = {"project.json", "codex.json", "publishing.json"}
DITOLAK_DI_NAMA = {"__pycache__", ".git", ".novel-history", ".novel_history"}

# Tulis dibatasi: runtime (novel.py, data/, templates/) tidak boleh disentuh
# dari browser. novel.json ditulis lewat form di fase berikutnya, bukan editor.
DIIZINKAN_TULIS = {"chapters", "scenes", "bible", "drafts", "rewrite-kit"}
BERKAS_TULIS_AKAR = {"publishing.json", "allowlist.txt"}
RIWAYAT = ".novel-history"
SNAPSHOT_DIR = ".novel_history"
LEGACY_SNAPSHOT_DIR = RIWAYAT
SNAPSHOT_MAX_LIST = 200
MAKS_RIWAYAT = 20
MAKS_TULIS = 5 * 1024 * 1024  # 5 MB
CHAPTER_WORD_LIMIT = 60000  # soft warning threshold, not a hard limit
SEGMENT_WORD_THRESHOLD = 10000  # above this the editor loads the file in parts

# Job: perintah dijalankan sebagai subprocess supaya bisa dibatalkan.
JOBS = {}
JOBS_LOCK = threading.Lock()
JOB_RUN = threading.Lock()   # satu job berat pada satu waktu
NOMOR_JOB = 0
MAKS_JOB = 20
JOBS_MAX_LOG = 4000          # batasi memori log per job (baris)
JOBS_MAX_BARIS = 1000        # panjang maksimum satu baris log yang disimpan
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
    """Resolve ``rel`` di dalam ``akar``; tolak traversal dan nama tersembunyi.

    Satu pengecualian sempit: berkas konfigurasi di ``.ncw/`` boleh dibaca
    lewat API karena itu data buku (``project.json``, ``codex.json``,
    ``publishing.json``). ``workspace.json``, ``history/``, dan
    ``secrets.env`` tetap ditolak di ``_cek_baca``.
    """
    if not rel or "\x00" in rel:
        raise GalatAPI(400, "path_kosong", "Parameter path wajib diisi.")
    rel = unquote(rel).lstrip("/")
    bagian = Path(rel).parts
    ncw = len(bagian) == 2 and bagian[0] == ".ncw" and bagian[1] in BERKAS_AKAR_NCW
    if any(b in DITOLAK_DI_NAMA or (b.startswith(".") and not ncw) for b in bagian):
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
    elif bagian[0] == ".ncw":
        # `workspace.json`, `history/`, dan `secrets.env` tidak boleh dibaca
        # lewat API: state lokal mesin dan rahasia.
        if len(bagian) != 2 or bagian[1] not in BERKAS_AKAR_NCW:
            raise GalatAPI(403, "tidak_diizinkan",
                           f"Berkas .ncw/ ini tidak bisa dibaca lewat API: {rel}")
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
    """Folder versi lama berkas ``p``.

    Mode ``.ncw/`` menyimpannya di ``.ncw/history/editor/`` (Git-ignored);
    mode lama tetap di ``.novel-history/`` agar proyek lama tidak berubah.
    """
    rel = p.relative_to(akar)
    jalur = project_paths.resolve_paths(akar)
    if jalur.has_ncw:
        return jalur.history_dir / "editor" / rel.parent / p.stem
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
            pesan = baris.strip()[len("tinjau: "):]
            hit = re.search(r"baris\s+(\d+)", pesan)
            bab[-1]["masalah"].append({"pesan": pesan,
                                       "baris": int(hit.group(1)) if hit else None,
                                       "tinjau": True})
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


def _env_positif(nama, bawaan):
    """Baca env angka positif; nilai tidak valid -> pakai bawaan (validasi)."""
    mentah = os.environ.get(nama)
    if mentah is None or str(mentah).strip() == "":
        return float(bawaan)
    try:
        nilai = float(mentah)
    except (TypeError, ValueError):
        return float(bawaan)
    if nilai != nilai or nilai <= 0 or nilai == float("inf"):  # NaN/inf/<=0
        return float(bawaan)
    return nilai


def _job_timeout():
    return _env_positif("NOVEL_JOB_TIMEOUT", 300.0)


def _job_grace():
    return _env_positif("NOVEL_JOB_GRACE", 5.0)


_PUNYA_KILLPG = hasattr(os, "killpg") and hasattr(os, "getpgid")


def _sinyal_grup(proses, sig):
    """Kirim ``sig`` ke seluruh process group job. Kembalikan True bila terkirim.

    Job dijalankan dengan ``start_new_session=True`` sehingga anak menjadi
    pemimpin grup (pgid == pid). Kami TIDAK pernah menyinyal grup milik server
    sendiri (guard ``pgid != pgid_self``); bila belum sempat setsid, jatuh ke
    sinyal per-proses agar tak berisiko membunuh server.
    """
    if proses is None or proses.poll() is not None:
        return False
    if _PUNYA_KILLPG:
        try:
            pgid = os.getpgid(proses.pid)
            pgid_self = os.getpgid(0)
        except (ProcessLookupError, PermissionError, OSError):
            pgid = pgid_self = None
        if pgid is not None and pgid != pgid_self:
            try:
                os.killpg(pgid, sig)
                return True
            except (ProcessLookupError, PermissionError, OSError):
                pass
    try:
        if sig == signal.SIGKILL:
            proses.kill()
        else:
            proses.terminate()
        return True
    except OSError:
        return False


def _hentikan_job(proses, grace):
    """SIGTERM ke grup -> grace -> SIGKILL bila perlu.

    Kembalikan ``(berhenti, dipaksa_sigkill, tersinyal)``. ``tersinyal`` False
    berarti proses sudah mati sendiri sebelum sempat disinyal.
    """
    if proses is None:
        return True, False, False
    if proses.poll() is not None:
        return True, False, False
    tersinyal = _sinyal_grup(proses, signal.SIGTERM)
    try:
        proses.wait(timeout=grace)
        return True, False, tersinyal
    except subprocess.TimeoutExpired:
        pass
    _sinyal_grup(proses, signal.SIGKILL)
    try:
        proses.wait(timeout=max(grace, 5.0))
        return True, True, tersinyal
    except subprocess.TimeoutExpired:
        return False, True, tersinyal


def _baca_aliran(proses, job):
    """Konsumsi stdout+stderr gabungan tanpa memblokir pengawas.

    Satu-satunya konsumen: mendrain pipe sehingga anak tidak macet di write
    walau output membanjir (tak ada pipe deadlock). Log dipangkas agar memori
    tetap terbatas.
    """
    try:
        for baris in proses.stdout:
            teks = baris.rstrip("\n")
            if len(teks) > JOBS_MAX_BARIS:
                teks = teks[:JOBS_MAX_BARIS] + " …"
            job["log"].append(teks)
            kelebihan = len(job["log"]) - JOBS_MAX_LOG
            if kelebihan > 0:
                del job["log"][:kelebihan]
    except (ValueError, OSError):
        pass


def _buka_proses(perintah):
    """Popen dengan process group sendiri bila platform mendukung."""
    kwargs = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                  text=True, bufsize=1, cwd=str(BASE))
    if os.name == "posix":
        kwargs["start_new_session"] = True
    else:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(perintah, **kwargs)


def _mulai_job(akar, cmd, args):
    global NOMOR_JOB
    with JOBS_LOCK:
        NOMOR_JOB += 1
        jid = f"{NOMOR_JOB:04d}"
        job = {"id": jid, "cmd": cmd, "args": list(args), "status": "antre",
               "log": [], "kode": None, "mulai": time.time(), "selesai": None,
               "diminta_batal": False, "pid": None, "timeout": False}
        JOBS[jid] = job
        for usang in sorted(JOBS)[:-MAKS_JOB]:
            if JOBS[usang]["status"] not in ("jalan", "antre"):
                JOBS.pop(usang, None)
    threading.Thread(target=_jalankan_job, args=(akar, jid), daemon=True).start()
    return job


def _jalankan_job(akar, jid):
    job = JOBS[jid]
    with JOB_RUN:  # job berat antre, bukan berjalan bersamaan
        if job.get("diminta_batal"):
            job["status"] = "dibatalkan"
            job["selesai"] = time.time()
            return
        skrip = BASE / "novel.py"
        dasar = ([sys.executable, str(skrip)] if skrip.exists()
                 else [sys.executable, "-m", "novel"])
        perintah = dasar + ["--dir", str(akar), job["cmd"], *job["args"]]
        job["status"] = "jalan"
        # Deadline dihitung saat EKSEKUSI dimulai, bukan saat masuk antrean.
        batas = _job_timeout()
        grace = _job_grace()
        tenggat = time.time() + batas
        proses = None
        pembaca = None
        dipaksa = False
        try:
            proses = _buka_proses(perintah)
            job["pid"] = getattr(proses, "pid", None)
            job["_proses"] = proses  # untuk sinyal cepat dari /cancel (tidak diserialisasi)
            pembaca = threading.Thread(target=_baca_aliran, args=(proses, job),
                                       daemon=True)
            pembaca.start()

            mode = "normal"
            while True:
                kode = proses.poll()
                if kode is not None:
                    break
                if job.get("diminta_batal"):
                    mode = "batal"
                    break
                if time.time() >= tenggat:
                    mode = "timeout"
                    break
                time.sleep(0.1)

            if mode in ("batal", "timeout"):
                berhenti, dipaksa, _ = _hentikan_job(proses, grace)
                kode = proses.poll()
                if kode is None:
                    try:
                        kode = proses.wait(timeout=max(grace, 5.0))
                    except subprocess.TimeoutExpired:
                        kode = None
                if not berhenti:
                    job["log"].append(
                        "PERINGATAN: proses job mungkin masih hidup; "
                        "penghentian gagal (bukan klaim bersih).")
            else:
                kode = proses.poll()

            job["kode"] = kode
            if mode == "timeout":
                job["timeout"] = True
                job["status"] = "gagal"
                job["log"].append(
                    f"Job melewati batas waktu {batas:g} detik; proses dihentikan"
                    + (" dengan SIGKILL setelah grace period." if dipaksa else "."))
            elif mode == "batal" or job.get("diminta_batal"):
                # Race: proses bisa mati karena signal pembatalan SEBELUM loop
                # sempat melihat bendera. Permintaan batal tetap menang atas
                # kematian alami yang terjadi bersamaan.
                job["status"] = "dibatalkan"
            else:
                job["status"] = "selesai" if kode == 0 else "gagal"
        except Exception as e:  # jangan biarkan thread mati diam-diam
            job["log"].append(f"Gagal menjalankan perintah: {e}")
            job["status"] = "gagal"
            job["kode"] = job["kode"] if job["kode"] is not None else 1
            if proses is not None:
                try:
                    _hentikan_job(proses, grace)
                except OSError:
                    pass
        finally:
            if proses is not None:
                # Pastikan tidak ada proses tertinggal & direap.
                try:
                    if proses.poll() is None:
                        _hentikan_job(proses, grace)
                except OSError:
                    pass
                # Jangan biarkan cleanup menggantung: join terbatas, lalu tutup pipe.
                if pembaca is not None:
                    pembaca.join(timeout=grace + 5.0)
                try:
                    if proses.stdout is not None:
                        proses.stdout.close()
                except (OSError, ValueError):
                    pass
            job["selesai"] = time.time()
            job["pid"] = None
            job.pop("_proses", None)


def _ringkas_job(job, penuh=False):
    data = {"id": job["id"], "cmd": job["cmd"], "args": job["args"],
            "status": job["status"], "kode": job["kode"],
            "mulai": job["mulai"], "selesai": job["selesai"],
            "timeout": bool(job.get("timeout", False))}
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
    jalur = project_paths.resolve_paths(akar)
    if not jalur.project_file.exists():
        raise GalatAPI(409, "bukan_proyek", "novel.json tidak ada di folder ini.")
    data, _ = project_paths.load_project(akar)
    bab = sorted((akar / data.get("chapters", "chapters")).glob("bab-*.md"))
    return {
        "akar": str(akar),
        "judul": data.get("title", ""),
        "penulis": data.get("author", ""),
        "bahasa": data.get("language", "id"),
        "bab": len(bab),
        "target_kata": data.get("target_kata", 0),
        "batas_kata_bab": CHAPTER_WORD_LIMIT,
        "batas_segmen": SEGMENT_WORD_THRESHOLD,
    }


# ---------------------------------------------------------------- API Web UI baru

CODEX_TYPES = ("character", "location", "lore")
CODEX_MAX_ENTRIES = 500
CODEX_MAX_TEXT = 4000
AI_CONTEXT_CHARS = 1200
AI_MAX_PROMPT_CHARS = 16000
SNAPSHOT_RE = re.compile(r"^(bab-\d{2,3})_(\d{8}-\d{6}-\d{3})(?:-\d+)?\.md$")
LEGACY_STAMP_RE = re.compile(r"^\d{8}-\d{6}-\d{3}\.md$")
LEGACY_BAB_RE = re.compile(r"^bab-\d{2,3}$")
CHAPTER_ID_RE = re.compile(r"^bab-(\d{1,3})$")

FONT_FALLBACK = {
    "serif": ["Lora", "Liberation Serif", "Noto Serif", "Georgia", "serif"],
    "sans": ["Inter", "Liberation Sans", "Noto Sans", "system-ui", "sans-serif"],
    "mono": ["JetBrains Mono", "Liberation Mono", "DejaVu Sans Mono", "monospace"],
}


def _chapter_id(raw):
    teks = str(raw or "").strip()
    if teks.isdigit():
        nomor = int(teks)
    else:
        m = CHAPTER_ID_RE.match(teks)
        nomor = int(m.group(1)) if m else 0
    if not (1 <= nomor <= 999):
        raise GalatAPI(400, "bab_tidak_valid", "Id bab harus bab-NN atau angka 1-999.")
    return "bab-%02d" % nomor


def _chapter_path(akar, raw, must_exist=True):
    cid = _chapter_id(raw)
    p = (akar / "chapters" / (cid + ".md")).resolve()
    if not p.is_relative_to(akar):
        raise GalatAPI(400, "path_di_luar_proyek", "Path bab di luar proyek.")
    if must_exist and not p.is_file():
        raise GalatAPI(404, "bab_tidak_ada", "Bab tidak ditemukan: " + cid)
    return cid, p


def _chapter_title(text, p):
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return p.stem.replace("-", " ").title()


def _chapter_entry(p):
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        text = ""
    return {
        "id": p.stem,
        "number": publishing.chapter_number(p),
        "filename": p.name,
        "title": _chapter_title(text, p),
        "words": len(text.split()),
    }


def _chapters(akar):
    folder = akar / "chapters"
    hasil = []
    if folder.is_dir():
        for p in folder.glob("bab-*.md"):
            if p.is_file():
                entri = _chapter_entry(p)
                entri["scenes"] = _scenes_for(akar, entri["id"])["scenes"]
                hasil.append(entri)
    hasil.sort(key=lambda x: (x["number"], x["filename"]))
    return hasil


def _system_fonts():
    semua = []
    if shutil.which("fc-list"):
        try:
            r = subprocess.run(["fc-list", ":", "family"],
                               capture_output=True, text=True, timeout=10)
            for baris in r.stdout.splitlines():
                for nama in baris.split(","):
                    nama = nama.strip()
                    if nama and nama not in semua:
                        semua.append(nama)
        except (OSError, subprocess.SubprocessError):
            pass
    semua.sort(key=str.lower)
    hasil = {"serif": [], "sans": [], "mono": [], "all": semua}
    for nama in semua:
        low = nama.lower()
        if "mono" in low:
            hasil["mono"].append(nama)
        elif "serif" in low or "times" in low or "georgia" in low or "lora" in low:
            hasil["serif"].append(nama)
        elif "sans" in low or "inter" in low or "arial" in low or "helvetica" in low:
            hasil["sans"].append(nama)
    for kunci in ("serif", "sans", "mono"):
        if not hasil[kunci]:
            hasil[kunci] = list(FONT_FALLBACK[kunci])
    return hasil


def _snapshot_stamp():
    return time.strftime("%Y%m%d-%H%M%S") + "-%03d" % (int(time.time() * 1000) % 1000)


def _snapshot_dir(akar):
    """Folder snapshot UI, mengikuti tata letak ``.ncw/`` atau lama."""
    return project_paths.resolve_paths(akar).history_dir


def _snapshot_save(akar, chapter_id, text):
    cid = _chapter_id(chapter_id)
    folder = _snapshot_dir(akar)
    folder.mkdir(parents=True, exist_ok=True)
    nama = cid + "_" + _snapshot_stamp() + ".md"
    tujuan = folder / nama
    urutan = 2
    while tujuan.exists():
        nama = cid + "_" + _snapshot_stamp() + "-%d.md" % urutan
        tujuan = folder / nama
        urutan += 1
    publishing.tulis(tujuan, text)
    return nama


def _snapshot_list(akar):
    folder = _snapshot_dir(akar)
    hasil = []
    if folder.is_dir():
        for p in folder.glob("*.md"):
            if not p.is_file():
                continue
            m = SNAPSHOT_RE.match(p.name)
            if not m:
                continue
            try:
                kata = len(p.read_text(encoding="utf-8").split())
            except (OSError, UnicodeDecodeError):
                kata = 0
            hasil.append({"name": p.name, "chapter_id": m.group(1),
                          "timestamp": m.group(2), "words": kata,
                          "mtime": p.stat().st_mtime, "source": "ui"})
    hasil.extend(_snapshot_list_legacy(akar))
    hasil.sort(key=lambda x: (x["timestamp"], x["name"]), reverse=True)
    return hasil[:SNAPSHOT_MAX_LIST]

def _legacy_snapshot_dir(akar):
    return akar / LEGACY_SNAPSHOT_DIR

def _snapshot_list_legacy(akar):
    """Per-chapter snapshots written by older versions, read-only.

    The old writer stored ``.novel-history/chapters/<bab>/<stamp>.md``. The UI
    reads them in place so nothing has to be migrated before it can restore.
    """
    base = _legacy_snapshot_dir(akar) / "chapters"
    hasil = []
    if not base.is_dir():
        return hasil
    for folder in base.iterdir():
        if not folder.is_dir():
            continue
        m = LEGACY_BAB_RE.match(folder.name)
        if not m:
            continue
        cid = _chapter_id(folder.name)
        for p in folder.glob("*.md"):
            if not LEGACY_STAMP_RE.match(p.name) or not p.is_file():
                continue
            try:
                kata = len(p.read_text(encoding="utf-8").split())
            except (OSError, UnicodeDecodeError):
                kata = 0
            hasil.append({"name": p.name, "chapter_id": cid,
                          "timestamp": p.name[:-3], "words": kata,
                          "mtime": p.stat().st_mtime, "source": "legacy"})
    return hasil

def _legacy_snapshot_path(akar, cid, name):
    """Resolve a legacy snapshot path, rejecting traversal and stray names."""
    if not LEGACY_STAMP_RE.match(name):
        raise GalatAPI(400, "snapshot_tidak_valid", "Nama snapshot lama tidak valid.")
    folder = _legacy_snapshot_dir(akar).resolve()
    sumber = (folder / "chapters" / cid / name).resolve()
    if not sumber.is_relative_to(folder) or not sumber.is_file():
        raise GalatAPI(404, "snapshot_tidak_ada", "Snapshot tidak ditemukan.")
    return sumber


def _novel_raw(akar):
    """Metadata proyek sebagai dict, dengan ``codex`` dari berkasnya.

    Mode ``.ncw/`` memisahkan codex ke ``codex.json``; di sini keduanya
    disatukan lagi supaya pemanggil lama tidak perlu tahu tata letaknya.
    """
    jalur = project_paths.resolve_paths(akar)
    try:
        data = json.loads(jalur.project_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise GalatAPI(409, "novel_rusak", "novel.json tidak bisa dibaca: %s" % e)
    if not isinstance(data, dict):
        raise GalatAPI(409, "novel_rusak", "novel.json bukan objek JSON.")
    # Hanya mode `.ncw/` yang memisahkan codex ke `codex.json`; di mode lama
    # `codex_file` sama dengan `novel.json`, jadi jangan dibaca terpisah.
    codex = project_paths.read_json(jalur.codex_file, None) if jalur.has_ncw else None
    if codex is None:
        codex = data.get("codex")
    data["codex"] = codex if isinstance(codex, list) else []
    return data


def _normalise_codex(items):
    if not isinstance(items, list):
        raise GalatAPI(400, "codex_tidak_valid", "codex harus berupa list.")
    hasil = []
    for item in items[:CODEX_MAX_ENTRIES]:
        if not isinstance(item, dict):
            continue
        nama = str(item.get("name") or "").strip()[:120]
        if not nama:
            continue
        jenis = str(item.get("type") or "character").strip().lower()
        if jenis not in CODEX_TYPES:
            jenis = "character"
        aliases = item.get("aliases") or []
        if isinstance(aliases, str):
            aliases = aliases.split(",")
        bersih = []
        for a in aliases[:20]:
            a = str(a).strip()[:80]
            if a and a not in bersih:
                bersih.append(a)
        slug = re.sub(r"[^a-z0-9]+", "-", nama.lower()).strip("-") or "entry"
        hasil.append({"id": slug, "name": nama, "type": jenis,
                      "summary": str(item.get("summary") or "")[:CODEX_MAX_TEXT],
                      "aliases": bersih})
    return hasil


def _normalise_crutch(nilai):
    """Trim, drop blanks, and dedupe case-insensitively. Cap count and length."""
    if not isinstance(nilai, list):
        return []
    hasil = []
    terlihat = set()
    for item in nilai:
        if not isinstance(item, str):
            continue
        teks = " ".join(item.split())[:60].strip()
        if not teks:
            continue
        kunci = teks.lower()
        if kunci in terlihat:
            continue
        terlihat.add(kunci)
        hasil.append(teks)
        if len(hasil) >= 100:
            break
    return hasil


def _write_novel(akar, updates):
    data = _novel_raw(akar)
    if "codex" in updates:
        data["codex"] = _normalise_codex(updates.get("codex"))
    if "voice_guide" in updates:
        data["voice_guide"] = str(updates.get("voice_guide") or "")[:20000]
    if "daily_word_target" in updates:
        try:
            target = int(updates.get("daily_word_target") or 0)
        except (TypeError, ValueError):
            target = 0
        data["daily_word_target"] = max(0, min(target, 100000))
    if "pdf_font" in updates:
        data["pdf_font"] = str(updates.get("pdf_font") or "")[:120]
    if "crutch_words" in updates:
        if not isinstance(updates.get("crutch_words"), list):
            raise GalatAPI(400, "crutch_tidak_valid",
                           "crutch_words wajib berupa daftar kata.")
        data["crutch_words"] = _normalise_crutch(updates.get("crutch_words"))
    # Mode `.ncw/` menaruh codex di `codex.json`; mode lama tetap di `novel.json`.
    jalur = project_paths.resolve_paths(akar)
    meta = dict(data)
    codex = meta.pop("codex", [])
    project_paths.write_json(jalur.project_file, meta)
    if jalur.has_ncw:
        project_paths.write_json(jalur.codex_file, codex)
    else:
        meta["codex"] = codex
        project_paths.write_json(jalur.project_file, meta)
    return data


def _workspace_raw(akar):
    """State UI portabel dari ``.ncw/workspace.json``; ``{}`` bila belum ada."""
    data = project_paths.read_json(project_paths.resolve_paths(akar).workspace_file, {})
    return data if isinstance(data, dict) else {}


def _workspace_normalise(nilai):
    """Saring state UI agar hanya kunci yang dikenal yang disimpan.

    Nilai sengaja tidak divalidasi ketat: berkas ini lokal mesin dan bukan data
    buku, jadi tipe yang aneh cukup diabaikan alih-alih menggagalkan simpan.
    """
    if not isinstance(nilai, dict):
        return {}
    hasil = {}
    for kunci in project_paths.WORKSPACE_KEYS:
        if kunci not in nilai:
            continue
        v = nilai[kunci]
        if kunci == "prose_size":
            try:
                v = max(10, min(40, int(v)))
            except (TypeError, ValueError):
                continue
        elif kunci in ("typewriter", "diction_check"):
            v = bool(v)
        elif kunci == "binder_collapsed" and not isinstance(v, dict):
            continue
        elif kunci == "ignored_findings":
            # Diterima sebagai list (bentuk lama) atau peta
            # `{"<akar>::<bab>": [id, ...]}` (bentuk portabel per bab).
            if isinstance(v, dict):
                v = {str(k)[:400]: [str(x)[:400] for x in (vals or [])[:500]]
                     for k, vals in list(v.items())[:100] if isinstance(vals, list)}
            elif isinstance(v, list):
                v = [str(x)[:400] for x in v[:500]]
            else:
                continue
        elif kunci in ("theme", "font", "prose_leading", "prose_measure",
                       "active_chapter", "active_scene"):
            if not isinstance(v, (str, int, float)) and v is not None:
                continue
            v = "" if v is None else str(v)[:80]
        hasil[kunci] = v
    return hasil


def _workspace_save(akar, nilai):
    """Simpan state UI; no-op untuk proyek lama yang belum punya ``.ncw/``.

    Proyek legacy tetap bersih: membuat ``.ncw/`` diam-diam akan mengubah mode
    pembacaan proyek itu. Migrasi dilakukan eksplisit lewat ``novel migrate-ncw``.
    """
    jalur = project_paths.resolve_paths(akar)
    if not jalur.has_ncw:
        return {}
    data = _workspace_normalise(nilai)
    project_paths.ensure_ncw_gitignore(jalur.ncw_dir)
    project_paths.write_json(jalur.workspace_file, data)
    return data


def _bootstrap(akar):
    data = _novel_raw(akar)
    cfg = publishing.gabung(publishing.BAWAAN_PROYEK, data)
    katalog = {kode: dict(messages.CATALOG.get(kode, {})) for kode in messages.CODES}
    codex, codex_sumber = _effective_codex(akar, data)
    voice, voice_sumber = _effective_voice(akar, data)
    target = data.get("daily_word_target")
    if target in (None, ""):
        target = data.get("target_kata", 0)
    return {
        "title": cfg.get("title", ""),
        "author": cfg.get("author", ""),
        "akar": str(akar),
        "language": cfg.get("language", "id"),
        "locale": messages.active(),
        "codex": codex,
        "codex_source": codex_sumber,
        "voice_guide": voice,
        "voice_source": voice_sumber,
        "pdf_font": str(data.get("pdf_font") or ""),
        "crutch_words": _normalise_crutch(data.get("crutch_words")),
        "daily_word_target": int(target or 0),
        "target_kata": int(data.get("target_kata") or 0),
        "chapters": _chapters(akar),
        "translations": katalog,
        "fonts": _system_fonts(),
        "snapshots": _snapshot_list(akar),
        "workspace": _workspace_raw(akar),
        "ncw": project_paths.resolve_paths(akar).has_ncw,
    }


def _codex_hits(codex, text):
    low = text.lower()
    hits = []
    for item in codex:
        for nama in [item.get("name")] + list(item.get("aliases") or []):
            nama = str(nama or "").strip()
            if len(nama) < 2:
                continue
            pola = r"(?<!\w)" + re.escape(nama.lower()) + r"(?!\w)"
            if re.search(pola, low):
                hits.append(item)
                break
    return hits[:24]


def _context_window(text, start, end, chars=AI_CONTEXT_CHARS):
    start = max(0, min(int(start), len(text)))
    end = max(start, min(int(end), len(text)))
    return text[max(0, start - chars):start], text[start:end], text[end:end + chars]


MODE_INSTRUKSI = {mode: writer.instruksi_mode(mode)
                  for mode in ("sensory", "show", "variants", "expand", "custom")}
SISTEM_AI = ("Kamu editor novel berbahasa Indonesia. Kamu hanya mengembalikan teks "
             "pengganti untuk pilihan yang diberikan. Patuhi voice guide dan codex. "
             "Jangan menambah penjelasan, judul, atau pagar kode.")

# Scene cards (scenes/bab-NN.md) feed the 3-tier binder and the beat card.
SCENE_MAX_CARDS = 60
SCENE_MAX_VALUE = 400
_SCENE_FIELDS = (
    ("pov", ("pov",)),
    ("goal", ("keinginan", "tujuan", "goal")),
    ("conflict", ("konflik", "conflict")),
    ("outcome", ("hasil", "outcome")),
    ("hook", ("hook",)),
)
_SCENE_PREFIX_FIELDS = (
    ("location", "lokasi"),
    ("opening", "pembuka"),
    ("tension", "tension"),
    ("target_words", "target"),
)


def _scene_value(nilai):
    nilai = " ".join(str(nilai or "").split())
    if len(nilai) > SCENE_MAX_VALUE:
        return nilai[:SCENE_MAX_VALUE - 1].rstrip() + "…"
    return nilai


def _scene_number(nilai):
    """Last number in the value: "sekitar 1.200 kata" -> 1200."""
    angka = re.findall(r"\d+", str(nilai or "").replace(".", "").replace(",", ""))
    return int(angka[-1]) if angka else 0


def parse_scene_cards(teks, bab):
    """Parse ``scenes/bab-NN.md`` into the scene list the binder renders.

    Returns ``{"ada", "number", "judul", "status", "scenes"}``. A heading pair
    with no fields still becomes a row so an unfinished plan keeps its shape.
    """
    teks = teks or ""
    hasil = {"ada": bool(teks.strip()), "number": int(bab or 0), "judul": "",
             "status": "", "scenes": []}
    m = re.search(r"^#\s*Rencana Adegan\s*—\s*Bab\s+\d+\s*—\s*(.+)$", teks, re.M)
    if m:
        hasil["judul"] = m.group(1).strip()
    m = re.search(r"^Status:[ \t]*(.*)$", teks, re.M)
    if m:
        hasil["status"] = m.group(1).strip()
    potongan = re.split(r"^##\s*Adegan\s+(\d+)\s*$", teks, flags=re.M)
    for i in range(1, len(potongan), 2):
        if len(hasil["scenes"]) >= SCENE_MAX_CARDS:
            break
        nomor = int(potongan[i])
        isi = re.split(r"^##\s", potongan[i + 1], maxsplit=1, flags=re.M)[0]
        kartu = {"number": nomor, "title": "Adegan %d" % nomor,
                 "pov": "", "goal": "", "conflict": "", "outcome": "",
                 "target_words": 0, "hook": "", "location": "", "opening": "",
                 "tension": 0, "notes": ""}
        for baris in isi.splitlines():
            m = re.match(r"^-\s*([^:]+):\s*(.*)$", baris)
            if not m:
                continue
            kunci = m.group(1).strip().lower()
            nilai = m.group(2).strip()
            cocok = False
            for medan, kunci_kunci in _SCENE_FIELDS:
                if any(kunci.startswith(k) for k in kunci_kunci):
                    kartu[medan] = _scene_value(nilai)
                    cocok = True
                    break
            if cocok:
                continue
            for medan, awalan in _SCENE_PREFIX_FIELDS:
                if not kunci.startswith(awalan):
                    continue
                if medan in ("tension", "target_words"):
                    kartu[medan] = _scene_number(nilai)
                else:
                    kartu[medan] = _scene_value(nilai)
                break
        m = re.search(r"^Catatan:[ \t]*(.*)$", isi, re.M)
        if m:
            sisa = isi[m.end():].strip()
            kartu["notes"] = _scene_value(" ".join(
                x for x in (m.group(1).strip(), sisa) if x))
        hasil["scenes"].append(kartu)
    return hasil


def _scenes_for(akar, cid):
    p = akar / "scenes" / (cid + ".md")
    try:
        teks = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        teks = ""
    return parse_scene_cards(teks, int(cid.split("-")[1]) if "-" in cid else 0)


NOTE_RE = re.compile(r"<!--(.*?)-->", re.DOTALL)
NOTE_MAX = 500


def _notes_for(akar):
    """Inline revision notes: HTML comments in every chapter, in chapter order.

    ``pandoc`` drops comments during export, so they are safe to leave in the
    manuscript. Only non-blank comments become entries; a bare ``<!-- -->`` is
    noise, not a note.
    """
    catatan = []
    for entri in _chapters(akar):
        p = akar / "chapters" / entri["filename"]
        try:
            teks = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for m in NOTE_RE.finditer(teks):
            isi = m.group(1).strip()
            if not isi:
                continue
            catatan.append({
                "chapter_id": entri["id"],
                "chapter_title": entri["title"],
                "line": teks.count("\n", 0, m.start()) + 1,
                "raw_match": m.group(0),
                "text": isi,
            })
            if len(catatan) >= NOTE_MAX:
                return catatan
    return catatan


REFACTOR_MAX_TEXT = 240
REFACTOR_MAX_SNIPPETS = 20
REFACTOR_MAX_NAME = 120


def _refactor_pola(nama, case_sensitive):
    """Word-boundary match that also works for names with punctuation."""
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(r"(?<!\w)" + re.escape(nama) + r"(?!\w)", flags)


def _refactor_args(payload):
    old = str(payload.get("old_name") or "").strip()
    new = str(payload.get("new_name") or "").strip()
    if not old or not new:
        raise GalatAPI(400, "refactor_tidak_valid",
                       "Nama lama dan nama baru wajib diisi.")
    if len(old) > REFACTOR_MAX_NAME or len(new) > REFACTOR_MAX_NAME:
        raise GalatAPI(400, "refactor_tidak_valid",
                       "Nama maksimum %d karakter." % REFACTOR_MAX_NAME)
    if old == new:
        raise GalatAPI(400, "refactor_sama", "Nama lama dan baru sama.")
    return {
        "old": old,
        "new": new,
        "case_sensitive": bool(payload.get("case_sensitive")),
        "include_scenes": payload.get("include_scenes", True) is not False,
        "include_codex": payload.get("include_codex", True) is not False,
    }


def _refactor_berkas(akar, args):
    hasil = []
    folder = akar / "chapters"
    if folder.is_dir():
        for p in sorted(folder.glob("bab-*.md")):
            if p.is_file():
                hasil.append((p, "chapter"))
    if args["include_scenes"]:
        folder = akar / "scenes"
        if folder.is_dir():
            for p in sorted(folder.glob("bab-*.md")):
                if p.is_file():
                    hasil.append((p, "scene"))
    if args["include_codex"]:
        # Refactor menyentuh berkas Codex di lokasi mode aktifnya.
        p = project_paths.resolve_paths(akar).codex_file
        if p.is_file():
            hasil.append((p, "codex"))
    return hasil


def _refactor_snippets(teks, pola):
    hasil = []
    for nomor, baris in enumerate(teks.splitlines(), 1):
        if pola.search(baris):
            hasil.append({"line": nomor, "text": baris.strip()[:REFACTOR_MAX_TEXT]})
            if len(hasil) >= REFACTOR_MAX_SNIPPETS:
                break
    return hasil


def _refactor_entry(akar, p, kind, teks, pola, count):
    entri = {
        "path": p.relative_to(akar).as_posix(),
        "kind": kind,
        "count": count,
        "lines": _refactor_snippets(teks, pola),
    }
    if kind in ("chapter", "scene"):
        entri["title"] = _chapter_title(teks, p)
    return entri


def _refactor_preview(akar, payload):
    args = _refactor_args(payload)
    pola = _refactor_pola(args["old"], args["case_sensitive"])
    files = []
    total = 0
    for p, kind in _refactor_berkas(akar, args):
        try:
            teks = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        jumlah = len(pola.findall(teks))
        if not jumlah:
            continue
        total += jumlah
        files.append(_refactor_entry(akar, p, kind, teks, pola, jumlah))
    return {
        "old_name": args["old"],
        "new_name": args["new"],
        "case_sensitive": args["case_sensitive"],
        "include_scenes": args["include_scenes"],
        "include_codex": args["include_codex"],
        "total": total,
        "files": files,
    }


def _ganti_json(nilai, pola, baru):
    """Replace matches inside JSON string values only, never keys or syntax."""
    if isinstance(nilai, str):
        return pola.sub(lambda m: baru, nilai), len(pola.findall(nilai))
    if isinstance(nilai, list):
        hasil, total = [], 0
        for item in nilai:
            baru_item, jumlah = _ganti_json(item, pola, baru)
            hasil.append(baru_item)
            total += jumlah
        return hasil, total
    if isinstance(nilai, dict):
        hasil, total = {}, 0
        for kunci, item in nilai.items():
            baru_item, jumlah = _ganti_json(item, pola, baru)
            hasil[kunci] = baru_item
            total += jumlah
        return hasil, total
    return nilai, 0


def _refactor_rencana(akar, args):
    """Read every affected file and prepare its replacement without writing."""
    pola = _refactor_pola(args["old"], args["case_sensitive"])
    rencana = []
    for p, kind in _refactor_berkas(akar, args):
        try:
            teks = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if kind == "codex":
            try:
                data = json.loads(teks)
            except ValueError:
                continue
            baru, jumlah = _ganti_json(data, pola, args["new"])
            if jumlah:
                hasil = json.dumps(baru, indent=2, ensure_ascii=False) + "\n"
                rencana.append((p, kind, teks, hasil, jumlah))
            continue
        hasil, jumlah = pola.subn(lambda m: args["new"], teks)
        if jumlah:
            rencana.append((p, kind, teks, hasil, jumlah))
    return pola, rencana


def _refactor_apply(akar, payload):
    args = _refactor_args(payload)
    with _kunci_tulis(akar):
        pola, rencana = _refactor_rencana(akar, args)
        if not rencana:
            raise GalatAPI(400, "refactor_kosong",
                           "Tidak ada kecocokan untuk diganti.")
        stamp = _snapshot_stamp()
        dasar_refactor = project_paths.resolve_paths(akar).history_dir / "refactor"
        folder = dasar_refactor / stamp
        urutan = 2
        while folder.exists():
            folder = dasar_refactor / (stamp + "-%d" % urutan)
            urutan += 1
        # Semua cadangan ditulis dan diverifikasi sebelum satu berkas diubah.
        backups = []
        for p, kind, lama, baru, jumlah in rencana:
            tujuan = folder / p.relative_to(akar)
            publishing.tulis(tujuan, lama)
            if tujuan.read_text(encoding="utf-8") != lama:
                raise RuntimeError("Cadangan refactor gagal diverifikasi: %s" % tujuan)
            backups.append(tujuan.relative_to(akar).as_posix())
        total = 0
        files = []
        for p, kind, lama, baru, jumlah in rencana:
            publishing.tulis(p, baru)
            total += jumlah
            files.append(_refactor_entry(akar, p, kind, lama, pola, jumlah))
    return {
        "old_name": args["old"],
        "new_name": args["new"],
        "case_sensitive": args["case_sensitive"],
        "total": total,
        "files": files,
        "backup_dir": folder.relative_to(akar).as_posix(),
        "backups": backups,
    }


def _presence(akar):
    data = _novel_raw(akar)
    codex = _normalise_codex(data.get("codex") or [])
    tokoh = [c for c in codex if c.get("type") == "character"]
    chapters = _chapters(akar)
    isi = []
    for c in chapters:
        try:
            isi.append((akar / "chapters" / c["filename"]).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            isi.append("")
    hasil = []
    for c in tokoh:
        istilah = []
        for nama in [c["name"]] + list(c.get("aliases") or []):
            nama = str(nama or "").strip()
            if nama and nama.lower() not in [x.lower() for x in istilah]:
                istilah.append(nama)
        pola = [_refactor_pola(nama, False) for nama in istilah]
        counts = [sum(len(p.findall(teks)) for p in pola) for teks in isi]
        max_gap = run = 0
        for n in counts:
            if n == 0:
                run += 1
                max_gap = max(max_gap, run)
            else:
                run = 0
        hasil.append({
            "id": c["id"],
            "name": c["name"],
            "aliases": c.get("aliases") or [],
            "counts": counts,
            "total": sum(counts),
            "max_gap": max_gap,
        })
    return {
        "chapters": [{"id": c["id"], "number": c["number"], "title": c["title"]}
                     for c in chapters],
        "characters": hasil,
    }


def _continuity_bahan(akar, payload):
    """Resolve chapter, configuration, and audit context for a continuity call."""
    cid, p = _chapter_path(akar, payload.get("chapter"), must_exist=True)
    bab = int(publishing.chapter_number(p) or cid.split("-")[1])
    data = _novel_raw(akar)
    cfg = publishing.gabung(publishing.BAWAAN_PROYEK, data)
    codex, _ = _effective_codex(akar, data)
    teks, rincian = writer.kumpulkan_konteks_audit(akar, cfg, bab, codex)
    naskah = p.read_text(encoding="utf-8")
    return {"cid": cid, "bab": bab, "cfg": cfg, "ctx": teks,
            "rincian": rincian, "naskah": naskah,
            "judul": _chapter_title(naskah, p)}


def _continuity_estimate(akar, payload):
    """Character/token/cost estimate. Never calls the LLM endpoint."""
    bahan = _continuity_bahan(akar, payload)
    if not bahan["naskah"].strip():
        raise GalatAPI(400, "audit_kosong", "Bab ini masih kosong; tidak ada yang diaudit.")
    konf = writer.konfigurasi(akar, sertakan_proyek=False)
    model = str(payload.get("model") or "").strip() or konf["model"]
    masuk = writer.perkiraan_token(bahan["ctx"])
    keluar = writer.perkiraan_token(writer.instruksi_audit(bahan["bab"])) + \
        writer.AUDIT_MAKS_TOKEN // 4
    harga = writer.harga_model(model)
    biaya = writer.perkiraan_biaya(masuk, keluar, harga)
    return {
        "chapter": bahan["cid"],
        "title": bahan["judul"],
        "model": model,
        "price_known": harga is not None,
        "chars": len(bahan["ctx"]),
        "input_tokens": masuk,
        "output_tokens": keluar,
        "sections": bahan["rincian"],
        "price": None if biaya is None else {
            "input_usd": masuk * harga[0] / 1_000_000,
            "output_usd": keluar * harga[1] / 1_000_000,
            "total_usd": biaya,
            "currency": "USD",
        },
    }


def _continuity_check(akar, payload):
    """Single-shot continuity audit returning structured findings."""
    bahan = _continuity_bahan(akar, payload)
    if not bahan["naskah"].strip():
        raise GalatAPI(400, "audit_kosong", "Bab ini masih kosong; tidak ada yang diaudit.")
    konf = writer.konfigurasi(akar, sertakan_proyek=False)
    if not konf["key"]:
        raise GalatAPI(400, "kunci_llm", "LLM_API_KEY belum diisi di server.")
    model = str(payload.get("model") or "").strip()
    if model:
        konf["model"] = model
    prompt = bahan["ctx"] + "\n\n" + writer.instruksi_audit(bahan["bab"])
    chat = {"model": konf["model"], "temperature": 0.2,
            "max_tokens": writer.AUDIT_MAKS_TOKEN,
            "messages": [{"role": "system", "content": writer.SISTEM_AUDIT},
                         {"role": "user", "content": prompt}]}
    try:
        jawaban = writer.panggil_aman(chat, konf)
    except RuntimeError as e:
        raise GalatAPI(502, "audit_gagal", str(e)) from e
    return {"chapter": bahan["cid"], "title": bahan["judul"],
            "model": konf["model"],
            "findings": writer.parse_temuan(jawaban, bahan["naskah"])}


def _ai_chat(akar, payload):
    mode = str(payload.get("mode") or "custom")
    if mode not in MODE_INSTRUKSI:
        mode = "custom"
    cid, p = _chapter_path(akar, payload.get("chapter"), must_exist=True)
    text = p.read_text(encoding="utf-8")
    start = int(payload.get("start") or 0)
    end = int(payload.get("end") or 0)
    if not (0 <= start < end <= len(text)):
        selected = str(payload.get("selected") or "")
        idx = text.find(selected) if selected else -1
        if idx < 0:
            raise GalatAPI(400, "pilihan_tidak_valid", "Pilihan teks tidak ditemukan di bab.")
        start, end = idx, idx + len(selected)
    before, selected, after = _context_window(text, start, end)
    data = _novel_raw(akar)
    codex, _ = _effective_codex(akar, data)
    codex_ctx = writer.extract_codex_context(codex, text, start, end)
    voice, _ = _effective_voice(akar, data)
    instruksi = MODE_INSTRUKSI[mode] or str(payload.get("instruction") or "").strip()
    if mode == "custom" and not instruksi:
        raise GalatAPI(400, "instruksi_kosong", "Tulis instruksi untuk mode custom.")
    kartu_adegan = ""
    if mode == "expand":
        dari_kartu = str(payload.get("scenes") or "").strip()
        if dari_kartu:
            kartu_adegan = dari_kartu[:AI_MAX_PROMPT_CHARS]
        else:
            scene_p = akar / "scenes" / (cid + ".md")
            if scene_p.is_file():
                kartu_adegan = scene_p.read_text(encoding="utf-8")[:8000]
            else:
                raise GalatAPI(404, "adegan_kosong",
                               "Belum ada scenes/%s.md. Buat dengan "
                               "`novel cards %d --plan`." % (cid, int(cid.split("-")[1])))
    bagian = []
    if voice.strip():
        bagian.append("VOICE & STYLE GUIDE:\n" + voice.strip())
    blok_codex = writer.format_codex_context(codex_ctx)
    if blok_codex:
        bagian.append(blok_codex)
    if kartu_adegan:
        bagian.append("KARTU ADEGAN:\n" + kartu_adegan)
    if mode == "expand":
        bagian.append("KERANGKA DI EDITOR:\n" + selected)
        bagian.append("KONTEKS SEBELUM:\n" + before)
        bagian.append("KONTEKS SESUDAH:\n" + after)
    else:
        bagian.append("KONTEKS SEBELUM:\n" + before)
        bagian.append("PILIHAN YANG DIUBAH:\n" + selected)
        bagian.append("KONTEKS SESUDAH:\n" + after)
    bagian.append("INSTRUKSI:\n" + instruksi)
    bagian.append("Balas HANYA teks pengganti.")
    prompt = "\n\n".join(bagian)[:AI_MAX_PROMPT_CHARS]
    konf = writer.konfigurasi(akar, sertakan_proyek=False)
    if not konf["key"]:
        raise GalatAPI(400, "kunci_llm", "LLM_API_KEY belum diisi di server.")
    return {"model": konf["model"], "stream": True,
            "messages": [{"role": "system", "content": SISTEM_AI},
                         {"role": "user", "content": prompt}],
            "temperature": 0.8}, konf, codex_ctx


def _publish(akar, payload):
    fmt = str(payload.get("format") or "docx").lower()
    scope = str(payload.get("scope") or "book").lower()
    try:
        chapter = int(payload.get("chapter") or 1)
    except (TypeError, ValueError):
        chapter = 1
    validate = bool(payload.get("validate"))
    font = str(payload.get("font") or "").strip()[:120]
    if fmt not in ("docx", "epub", "pdf", "a5", "html", "md"):
        raise GalatAPI(400, "format_tidak_valid", "Format export tidak dikenal.")
    if fmt == "md" and scope not in ("chapter", "book"):
        raise GalatAPI(400, "scope_tidak_valid", "Scope Markdown harus chapter atau book.")
    # A single-chapter Markdown copy is a plain file write; every other format
    # (and the merged manuscript) goes through pandoc-backed `novel build`.
    butuh_pandoc = fmt != "md" or scope == "book"
    if butuh_pandoc and not shutil.which("pandoc"):
        raise GalatAPI(400, "pandoc_tidak_ada", "pandoc belum terpasang.")
    if font and fmt in ("pdf", "a5"):
        _write_novel(akar, {"pdf_font": font})
    logs = []
    files = []
    cfg = publishing.muat_cfg(akar)
    out = akar / cfg.get("output", "output")
    nama = cfg.get("basename", "buku")
    if fmt == "md":
        out.mkdir(parents=True, exist_ok=True)
        if scope == "chapter":
            cid, p = _chapter_path(akar, payload.get("chapter"), must_exist=True)
            dest = out / ("%s-%s.md" % (nama, cid))
            publishing.tulis(dest, p.read_text(encoding="utf-8"))
            files.append(dest)
        else:
            kode, keluar, galat = novel.run(["--dir", str(akar), "build"])
            logs.append(keluar + galat)
            if kode != 0:
                raise GalatAPI(500, "build_gagal", (keluar + galat).strip()[:2000])
            files.append(out / (nama + ".md"))
    elif fmt in ("docx", "epub", "html"):
        kode, keluar, galat = novel.run(["--dir", str(akar), "build"])
        logs.append(keluar + galat)
        if kode != 0:
            raise GalatAPI(500, "build_gagal", (keluar + galat).strip()[:2000])
        if fmt == "docx":
            files.append(out / (nama + ".docx"))
        elif fmt == "epub":
            files.append(out / (nama + ".epub"))
        else:
            md = out / (nama + ".md")
            html = out / (nama + ".html")
            hasil = subprocess.run(
                ["pandoc", str(md), "-o", str(html), "--standalone",
                 "--metadata", "title=" + cfg.get("title", ""),
                 "--metadata", "author=" + cfg.get("author", ""),
                 "--metadata", "lang=" + cfg.get("language", "id")],
                capture_output=True, text=True)
            if hasil.returncode != 0:
                raise GalatAPI(500, "html_gagal", (hasil.stderr or "").strip()[:2000])
            files.append(html)
    elif fmt == "pdf":
        kode, keluar, galat = novel.run(["--dir", str(akar), "pdf"])
        logs.append(keluar + galat)
        if kode != 0:
            raise GalatAPI(500, "pdf_gagal", (keluar + galat).strip()[:2000])
        files.append(out / (nama + "-cetak.pdf"))
    else:
        kode, keluar, galat = novel.run(["--dir", str(akar), "serial", str(chapter),
                                         "--format", "pdf", "--force"])
        logs.append(keluar + galat)
        if kode != 0:
            raise GalatAPI(500, "a5_gagal", (keluar + galat).strip()[:2000])
        profil = str(payload.get("profile") or "karyakarsa")
        files.append(akar / "output" / "serial" / profil / ("bab-%02d.pdf" % chapter))
    if validate and fmt == "epub":
        kode, keluar, galat = novel.run(["--dir", str(akar), "validate"])
        logs.append(keluar + galat)
    hasil = []
    for f in files:
        if f.is_file():
            hasil.append({"path": f.relative_to(akar).as_posix(),
                          "size": f.stat().st_size})
    return {"ok": True, "format": fmt, "files": hasil,
            "log": "\n".join(logs).strip()[:8000]}


def _detect(akar, payload):
    teks = str(payload.get("text") or "").strip()
    if not teks:
        cid, p = _chapter_path(akar, payload.get("chapter"), must_exist=True)
        teks = p.read_text(encoding="utf-8")
    if not teks.strip():
        raise GalatAPI(400, "teks_kosong", "Teks kosong.")
    cfg = publishing.muat_cfg(akar)
    kode_bahasa = str(cfg.get("language", "id")).split("-")[0].lower()
    if kode_bahasa not in detect.BAHASA_DIDUKUNG:
        raise GalatAPI(400, "bahasa_tidak_didukung",
                       "Pangram belum mendukung bahasa proyek ini (%s)." % kode_bahasa)
    kunci = os.environ.get("PANGRAM_API_KEY", "").strip()
    if not kunci:
        kunci = _baca_env_server().get("PANGRAM_API_KEY", "").strip()
    if not kunci:
        raise GalatAPI(400, "kunci_pangram", "PANGRAM_API_KEY belum diisi di server.")
    os.environ["PANGRAM_API_KEY"] = kunci
    model = cfg.get("pangram_model", "pangram-4")
    try:
        hasil = detect.task(teks, model, None, 120)
    except SystemExit as e:
        raise GalatAPI(502, "pangram_gagal", str(e))
    return {"ok": True, "model": model, "result": hasil}


def _bible_title(text, p):
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return p.stem.replace("-", " ").replace("_", " ").title()


def _bible_summary(text):
    for line in text.splitlines():
        item = line.strip()
        if not item or item.startswith("#"):
            continue
        return item[2:].strip() if item.startswith("- ") else item
    return ""


BIBLE_HEAD_BYTES = 4096  # enough for the title and the first summary line


BIBLE_SKIP_FILES = ("index.md", "readme.md")
BIBLE_META_RE = re.compile(
    r"^file ini (adalah )?satu-satunya sumber|^file ini untuk|^aturan:", re.I)
BIBLE_PERSON_HEAD_RE = re.compile(r"^(pak|bu|mbak|mas|bapak|ibu|haji|hj)\.?\s", re.I)
BIBLE_PLACEHOLDER_RE = re.compile(r"^\s*[\[\{<]")

def _bible_plain(text):
    text = re.sub(r"[`*_>#]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()

def _bible_first_sentence(text, limit=240):
    baris = [l for l in str(text).splitlines() if not BIBLE_META_RE.match(l.strip())
             and not l.strip().startswith("#")]
    text = _bible_plain(" ".join(baris))
    if not text:
        return ""
    potong = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)
    kalimat = (potong[0] if len(potong[0]) >= 24 or len(potong) == 1
               else potong[0] + " " + potong[1])
    return kalimat[:limit].strip()

def _bible_name_and_role(text, p):
    judul = ""
    for line in text.splitlines():
        if line.startswith("# "):
            judul = line[2:].strip()
            break
    if not judul:
        judul = p.stem.replace("-", " ").replace("_", " ").title()
    if " — " in judul:
        nama, peran = judul.split(" — ", 1)
    elif re.search(r"\s+[—–-]\s+", judul):
        nama, peran = re.split(r"\s+[—–-]\s+", judul, maxsplit=1)
    else:
        nama, peran = judul, ""
    return nama.strip(), peran.strip()

def _bible_info_line(text, key):
    for line in text.splitlines():
        item = line.strip()
        if item.startswith("- ") and item[2:].lower().startswith(key.lower()):
            return item[2:].split(":", 1)[-1].strip()
    return ""

def _bible_aliases(text, nama):
    alias = []
    for line in text.splitlines():
        item = line.strip()
        if not item.startswith("- "):
            continue
        if not item[2:].lower().startswith("nama panggilan:"):
            continue
        for kandidat in re.split(r"[;,]", item[2:].split(":", 1)[-1]):
            # "Sari; \"Nduk\" hanya dari Bibi" -> keep Sari and Nduk only.
            kandidat = re.sub(r"\(.*?\)", "", kandidat)
            kandidat = re.sub(r"^.*?[\"“]([^\"”]+)[\"”].*$", r"\1", kandidat)
            kandidat = kandidat.strip().strip('"“”.,')
            if not kandidat or len(kandidat) > 40:
                continue
            if kandidat.lower() == nama.lower() or kandidat in alias:
                continue
            alias.append(kandidat)
    return alias

def _bible_sections(text, level):
    """Split Markdown by a heading level, yielding (heading, body) pairs."""
    pola = re.compile(r"^#{%d} (.+)$" % level)
    hasil, judul, baris = [], None, []
    for line in text.splitlines():
        m = pola.match(line)
        if m:
            if judul is not None:
                hasil.append((judul, "\n".join(baris)))
            judul, baris = m.group(1).strip(), []
        elif judul is not None:
            baris.append(line)
    if judul is not None:
        hasil.append((judul, "\n".join(baris)))
    return hasil

def _bible_person_summary(body):
    for key, label in (("peran", "Peran"), ("usia", "Usia"),
                       ("pekerjaan", "Pekerjaan")):
        nilai = _bible_info_line(body, key)
        if nilai and not nilai.lower().startswith("nama") and not BIBLE_PLACEHOLDER_RE.search(nilai):
            return "%s: %s" % (label, _bible_plain(nilai))
    for line in body.splitlines():
        item = line.strip()
        if item.startswith("- ") and not BIBLE_META_RE.search(item):
            return _bible_first_sentence(item[2:])
    return _bible_first_sentence(body)

def _bible_character_entries(text, p, src):
    nama, peran = _bible_name_and_role(text, p)
    entries = []
    sections = _bible_sections(text, 2)
    orang = [(j, b) for j, b in sections if BIBLE_PERSON_HEAD_RE.match(j)]
    if orang:
        # Satu berkas berisi beberapa tokoh minor, mis. "## Pak Darto".
        for judul, body in orang:
            entries.append({"name": judul, "type": "character",
                            "summary": _bible_person_summary(body),
                            "aliases": []})
        return entries
    ringkas = ""
    info = next((b for j, b in sections if "info dasar" in j.lower()), "")
    if info:
        bagian = []
        for key in ("usia / pekerjaan / tempat tinggal", "pekerjaan", "usia"):
            nilai = _bible_info_line(info, key)
            if nilai:
                bagian.append(_bible_plain(nilai))
        ringkas = " · ".join(bagian)
    if peran:
        ringkas = ("%s — %s" % (peran, ringkas)) if ringkas else peran
    if not ringkas:
        for judul, body in sections:
            if judul and "cara bicara" not in judul.lower():
                ringkas = _bible_first_sentence(body)
                break
    semua = [nama.lower()]
    lengkap = _bible_info_line(text, "nama lengkap")
    if lengkap:
        semua.append(lengkap.lower())
    alias = [a for a in _bible_aliases(text, nama) if a.lower() not in semua]
    entries.append({"name": nama, "type": "character", "summary": ringkas,
                    "aliases": alias})
    return entries

def _bible_location_entries(text, p):
    nama, peran = _bible_name_and_role(text, p)
    ringkas = ""
    for judul, body in _bible_sections(text, 2):
        if re.search(r"catatan|penulis", judul, re.I):
            continue
        for line in body.splitlines():
            item = line.strip()
            if not item.startswith("- ") or BIBLE_META_RE.search(item):
                continue
            # Skip labels that merely repeat the heading, e.g. "- Nama: ...".
            kunci = item[2:].split(":", 1)[0].strip().lower()
            if kunci in ("nama", "nama lengkap"):
                continue
            ringkas = _bible_first_sentence(item[2:].split(":", 1)[-1])
            break
        if ringkas:
            break
    if not ringkas:
        ringkas = _bible_first_sentence(
            "\n".join(l for l in text.splitlines() if not l.startswith("#")))
    if peran:
        ringkas = ("%s — %s" % (peran, ringkas)) if ringkas else peran
    return [{"name": nama, "type": "location", "summary": ringkas, "aliases": []}]

def _bible_term_entries(text):
    entries = []
    section = ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if not line.startswith("- ") or not section:
            continue
        if not re.search(r"istilah|pilihan kata", section, re.I):
            continue
        body = line[2:].strip()
        if re.search(r"\bbukan\b", body, re.I) is None:
            continue  # notes and rules, not a fixed term
        m = re.match(r'^["“]([^"”]+)["”]', body)
        if m:
            nama = m.group(1).strip()
            ringkas = body.replace(m.group(0), nama).strip()
        else:
            nama = re.sub(r"\s*\(bukan.*$", "", body).split(" — ")[0].strip()
            nama = nama.strip('"“”').split(":")[0].strip()
            ringkas = body
        if not nama or len(nama) > 60:
            continue
        entries.append({"name": nama, "type": "lore",
                        "summary": _bible_plain(ringkas), "aliases": []})
    return entries

def _bible_codex(akar):
    """Derive codex entries from ``bible/`` for projects that predate codex.

    Read-only: nothing is written until the author imports the result. The
    shape matches ``_normalise_codex`` so imported entries keep stable ids.
    """
    bible = akar / "bible"
    if not bible.is_dir():
        return []
    entries = []

    def berkas(folder):
        base = bible / folder
        if not base.is_dir():
            return []
        return [p for p in sorted(base.rglob("*.md"))
                if p.is_file() and p.name.lower() not in BIBLE_SKIP_FILES
                and not p.name.startswith("_")]

    for p in berkas("characters"):
        entries.extend(_bible_character_entries(_bible_read(p), p, "characters"))
    for p in berkas("world"):
        entries.extend(_bible_location_entries(_bible_read(p), p))
    glossary = bible / "canon-glossary.md"
    if glossary.is_file():
        entries.extend(_bible_term_entries(_bible_read(glossary)))
    # Template placeholders ("[Nama]", "[istilah baku]") are not real entries.
    bersih = [e for e in entries if not BIBLE_PLACEHOLDER_RE.search(e["name"])]
    return _normalise_codex(bersih)

def _bible_read(p):
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""

VOICE_GUIDE_MAX = 20000

def _bible_voice(akar, data):
    """Voice guide text from the project's ``voice_card`` file, if any."""
    p = None
    kartu = str(data.get("voice_card") or "").strip()
    if kartu:
        kandidat = (akar / kartu)
        try:
            if kandidat.is_file() and kandidat.resolve().is_relative_to(akar.resolve()):
                p = kandidat
        except (OSError, ValueError):
            p = None
    if p is None:
        bawaan = akar / "bible" / "voice-penulis.md"
        if bawaan.is_file():
            p = bawaan
    if p is None:
        return ""
    return _bible_read(p)[:VOICE_GUIDE_MAX].strip()

def _effective_codex(akar, data):
    """Stored codex when present, otherwise one derived from the Bible."""
    try:
        codex = _normalise_codex(data.get("codex") or [])
    except GalatAPI:
        codex = []
    if codex:
        return codex, "novel"
    turunan = _bible_codex(akar)
    return turunan, ("bible" if turunan else "novel")

def _effective_voice(akar, data):
    voice = str(data.get("voice_guide") or "").strip()
    if voice:
        return voice, "novel"
    turunan = _bible_voice(akar, data)
    return turunan, ("bible" if turunan else "novel")

def _bible_card(root, p):
    text = ""
    try:
        fd = os.open(p, os.O_RDONLY)
        try:
            text = os.read(fd, BIBLE_HEAD_BYTES).decode("utf-8", "replace")
        finally:
            os.close(fd)
    except OSError:
        text = ""
    return {
        "nama": _bible_title(text, p),
        "path": p.relative_to(root).as_posix(),
        "baris": 0,  # 0 means show the whole file
        "ringkas": _bible_summary(text),
    }


def _bible_folder_cards(root, folder):
    base = root / "bible" / folder
    if not base.is_dir():
        return []
    files = sorted(Path(current) / name for current, _, names in os.walk(base)
                   for name in names if name.endswith(".md")
                   and not name.startswith("_"))
    if len(files) > 32:
        # Filesystem latency dominates on large projects; four readers keep
        # the panel under the 200 ms budget for 200 cards.
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(lambda p: _bible_card(root, p), files))
    return [_bible_card(root, p) for p in files]


def _bible_term_cards(root):
    p = root / "bible" / "canon-glossary.md"
    if not p.is_file():
        return []
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    cards = []
    section = ""
    for number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if not line.startswith("- ") or not section:
            continue
        if not re.search(r"istilah|pilihan kata", section, re.I):
            continue
        body = line[2:].strip()
        name = re.sub(r"\s*\(bukan.*$", "", body).strip().strip('"“”')
        if not name or name.startswith("["):
            continue
        cards.append({
            "nama": name,
            "path": p.relative_to(root).as_posix(),
            "baris": number,
            "ringkas": body,
        })
    return cards


def _bible_cards(root):
    """Character, place, and term cards for the side panel.

    File contents are not sent: the list stays light for a 200-file project,
    and details load through /api/file when a card opens.
    """
    groups = []
    for heading, folder in (("Tokoh", "characters"), ("Tempat", "world")):
        cards = _bible_folder_cards(root, folder)
        if cards:
            groups.append({"judul": heading, "kartu": cards})
    terms = _bible_term_cards(root)
    if terms:
        groups.append({"judul": "Istilah", "kartu": terms})
    return {"grup": groups}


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
    # Berkas konfigurasi di akar proyek atau di `.ncw/`, tergantung mode.
    jalur = project_paths.resolve_paths(akar)
    kandidat = [jalur.project_file, jalur.codex_file, jalur.publishing_file,
                akar / "allowlist.txt"]
    terlihat = set()
    for p in kandidat:
        if not p.exists() or p in terlihat:
            continue
        terlihat.add(p)
        rel = p.relative_to(akar).as_posix()
        hasil.setdefault("akar", []).append({
            "path": rel, "nama": p.name, "rel": rel,
            "jenis": "json" if p.suffix == ".json" else "txt",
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


def _host_kanonik(nama):
    """Kanonikalisasi nama host: lowercase, IPv6 ``[::1]`` -> ``::1``."""
    n = (nama or "").strip().lower()
    if n.startswith("[") and n.endswith("]"):
        n = n[1:-1]
    return n


def _origin_kanonik(skema, host, port):
    """Bentuk kanonik ``(skema, host, port)`` atau None bila tidak valid."""
    skema = (skema or "").lower()
    if skema not in ("http", "https"):
        return None
    host = _host_kanonik(host)
    if not host:
        return None
    port_bawaan = 443 if skema == "https" else 80
    try:
        port = int(port) if port not in (None, "") else port_bawaan
    except (TypeError, ValueError):
        return None
    if not (0 < port < 65536):
        return None
    return (skema, host, port)


def _set_origin_diizinkan(host_diizinkan, skema, port, skema_tambahan=None):
    """Bangun himpunan origin (skema, host, port) yang diizinkan.

    ``port`` adalah port AKTUAL hasil bind (bukan 0). ``skema`` default ``http``;
    ``skema_tambahan`` (mis. ``{"https"}``) untuk reverse-proxy HTTPS — harus
    eksplisit, tidak menebak dari header proxy.
    """
    daftar_skema = {(skema or "http").lower()}
    for s in (skema_tambahan or []):
        s = (s or "").lower()
        if s in ("http", "https"):
            daftar_skema.add(s)
    hasil = set()
    for host in host_diizinkan:
        for s in daftar_skema:
            o = _origin_kanonik(s, host, port)
            if o:
                hasil.add(o)
    return hasil


def buat_handler(ctx, token="", host_diizinkan=None, origin_diizinkan=None):
    host_diizinkan = set(host_diizinkan or {"127.0.0.1", "localhost", "::1"})
    origin_diizinkan = set(origin_diizinkan or ())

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
            if getattr(self, "_tanpa_badan", False):
                return
            try:
                self.wfile.write(badan)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _json(self, status, obj):
            self._kirim(status, json.dumps(obj, ensure_ascii=False, indent=2))

        def _sse(self, potongan):
            """Stream Server-Sent Events; each item is a JSON-serialisable dict."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                for item in potongan:
                    nama = item.pop("event", None) if isinstance(item, dict) else None
                    badan = ""
                    if nama:
                        badan += "event: " + str(nama) + "\n"
                    badan += "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"
                    self.wfile.write(badan.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _galat(self, exc):
            self._json(exc.status, {"error": {"kode": exc.kode, "pesan": exc.pesan}})

        # ------------------------------------------------------------ penjaga
        def _cek_host(self):
            host = (self.headers.get("Host") or "").strip()
            if not host:
                raise GalatAPI(400, "host_kosong", "Header Host wajib ada.")
            # Pisahkan host dan port dengan aman, termasuk IPv6 [::1]:8080.
            if host.startswith("["):
                akhir = host.find("]")
                nama = _host_kanonik(host[:akhir + 1]) if akhir != -1 else _host_kanonik(host)
            else:
                nama = _host_kanonik(host.split(":", 1)[0])
            if nama not in host_diizinkan:
                raise GalatAPI(421, "host_tidak_dikenal", f"Host tidak diizinkan: {nama}")

        def _cek_token(self):
            if not token:
                return
            kepala = self.headers.get("Authorization") or ""
            dikirim = kepala[7:].strip() if kepala.lower().startswith("bearer ") else ""
            if not hmac.compare_digest(dikirim, token):
                raise GalatAPI(401, "token_salah", "Butuh header Authorization: Bearer ***")

        def _cek_asal(self):
            """Tolak permintaan tulis dari origin lain (CSRF / tab jahat).

            Aturan:
            - Tanpa header Origin: diizinkan (klien non-browser lokal: CLI/curl).
              Browser SELALU mengirim Origin pada permintaan lintas-origin, jadi
              celah CSRF tetap tertutup.
            - Origin ``null`` (sandbox/file/data): ditolak eksplisit.
            - Origin dibandingkan LENGKAP (skema, host, port) terhadap origin
              server. Skema TIDAK diambil dari header Origin; memakai skema yang
              dikonfigurasi (default http, atau tambahan eksplisit utk HTTPS).
            - Malformed (username/password, host kosong, port invalid, skema
              bukan http/https) ditolak.
            """
            asal = self.headers.get("Origin")
            if asal is None or asal.strip() == "":
                return  # kompatibilitas klien non-browser lokal
            if asal.strip().lower() == "null":
                raise GalatAPI(403, "asal_null", "Origin 'null' ditolak.")
            try:
                u = urlsplit(asal)
                if u.username is not None or u.password is not None:
                    raise GalatAPI(403, "asal_ditolak", "Origin memuat kredensial; ditolak.")
                # Origin yang sah HANYA scheme://host:port — tanpa path/query/fragment.
                if u.path not in ("", "/") or u.query or u.fragment:
                    raise GalatAPI(403, "asal_ditolak",
                                   "Origin memuat path/query/fragment; ditolak.")
                port = u.port  # memicu ValueError bila port invalid
            except ValueError:
                raise GalatAPI(403, "asal_ditolak", "Origin tidak valid (port/format).")
            kanon = _origin_kanonik(u.scheme, u.hostname, port)
            if kanon is None or kanon not in origin_diizinkan:
                raise GalatAPI(403, "asal_ditolak", "Origin tidak diizinkan.")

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
        def do_HEAD(self):
            # BaseHTTPRequestHandler menjawab 501 untuk metode tanpa `do_HEAD`, dan
            # itu terjadi sebelum routing mana pun: pemeriksa tautan, `curl -I`, dan
            # beberapa crawler melihat 501 padahal GET-nya 200. Menjawab lewat
            # do_GET lalu membuang badannya memberi header yang identik.
            self._tanpa_badan = True
            self.do_GET()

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
                ".png": "image/png",
                ".ico": "image/x-icon",
                ".webp": "image/webp",
                ".jpg": "image/jpeg",
                ".webmanifest": "application/manifest+json",
            }.get(calon.suffix, "application/octet-stream")
            self._kirim(200, calon.read_bytes(), tipe)

        def _satu(self, q, nama, default=""):
            nilai = q.get(nama, [default])
            return nilai[0] if nilai else default

        def _api(self, jalur, q):
            if jalur == "/api/project":
                return self._json(200, _proyek(self.akar))

            if jalur == "/api/bootstrap":
                return self._json(200, _bootstrap(self.akar))

            if jalur.startswith("/api/chapters/"):
                cid, p = _chapter_path(self.akar, jalur.rsplit("/", 1)[-1])
                isi, hash_, mtime = publishing.baca_berkas(p)
                return self._json(200, {
                    "id": cid,
                    "title": _chapter_title(isi or "", p),
                    "isi": isi or "",
                    "hash": hash_,
                    "mtime": mtime,
                    "words": len((isi or "").split()),
                    "scenes": _scenes_for(self.akar, cid)["scenes"],
                })

            if jalur == "/api/bible":
                return self._json(200, _bible_cards(self.akar))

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

            if jalur == "/api/notes":
                return self._json(200, {"notes": _notes_for(self.akar)})

            if jalur == "/api/analytics/presence":
                return self._json(200, _presence(self.akar))

            if jalur == "/api/check":
                # Full check: notes now carry lines the panel can jump to, and
                # they no longer block, so --ringkas would hide them entirely.
                hasil = _jalankan(self.akar, ["check"])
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
                konf = writer.konfigurasi(self.akar, sertakan_proyek=False)
                envs = _baca_env_server()
                pangram = (os.environ.get("PANGRAM_API_KEY")
                           or envs.get("PANGRAM_API_KEY") or "")
                return self._json(200, {
                    "llm": {"base_url": konf["base"], "model": konf["model"],
                            "key_set": bool(konf["key"]),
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
                jalur = urlparse(self.path).path
                if jalur == "/api/workspace":
                    # State UI portabel. Proyek legacy yang belum punya `.ncw/`
                    # mengembalikan 200 no-op agar folder lama tidak berubah
                    # mode hanya karena membuka Web UI.
                    with _kunci_tulis(self.akar):
                        tersimpan = _workspace_save(self.akar, data.get("workspace", data))
                    return self._json(200, {
                        "workspace": tersimpan,
                        "ncw": project_paths.resolve_paths(self.akar).has_ncw,
                    })
                if jalur.startswith("/api/chapters/"):
                    cid, p = _chapter_path(self.akar, jalur.rsplit("/", 1)[-1])
                    isi = data.get("isi")
                    if not isinstance(isi, str):
                        raise GalatAPI(400, "isi_tidak_valid", "Field isi wajib berupa string.")
                    with _kunci_tulis(self.akar):
                        lama, hash_lama, _ = publishing.baca_berkas(p)
                        if str(data.get("if_match") or "") != hash_lama:
                            return self._json(409, {
                                "error": {"kode": "konflik",
                                          "pesan": "Bab berubah di tempat lain."},
                                "sekarang": {"isi": lama or "", "hash": hash_lama},
                            })
                        if lama is not None and lama != isi:
                            _snapshot_save(self.akar, cid, lama)
                        publishing.tulis(p, isi)
                        _, hash_baru, mtime = publishing.baca_berkas(p)
                    return self._json(200, {"id": cid, "hash": hash_baru, "mtime": mtime,
                                            "words": len(isi.split()),
                                            "chars": len(isi)})
                if jalur == "/api/codex":
                    with _kunci_tulis(self.akar):
                        _write_novel(self.akar, data)
                    return self._json(200, _bootstrap(self.akar))
                rel = str(data.get("path") or "")
                isi = data.get("isi")
                if not isinstance(isi, str):
                    raise GalatAPI(400, "isi_tidak_valid", "Field isi wajib berupa string.")
                p = _cek_tulis(self.akar, rel)
                with _kunci_tulis(self.akar):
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
                                 "mtime": mtime, "kata": len(isi.split()),
                                 "baris": isi.count("\n") + (1 if isi else 0)})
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
                if jalur == "/api/chapters":
                    data = self._badan()
                    nomor = max([c["number"] for c in _chapters(self.akar)] or [0]) + 1
                    if nomor > 999:
                        raise GalatAPI(400, "bab_penuh", "Nomor bab sudah mencapai 999.")
                    cid = "bab-%02d" % nomor
                    p = self.akar / "chapters" / (cid + ".md")
                    with _kunci_tulis(self.akar):
                        if p.exists():
                            raise GalatAPI(409, "bab_ada", "Bab sudah ada: " + cid)
                        isi = "# Bab %d\n\n" % nomor
                        publishing.tulis(p, isi)
                    return self._json(201, {"id": cid, "title": _chapter_title(isi, p),
                                          "isi": isi, "words": len(isi.split())})
                if jalur == "/api/snapshots":
                    data = self._badan()
                    cid, p = _chapter_path(self.akar, data.get("chapter"), must_exist=True)
                    with _kunci_tulis(self.akar):
                        isi = data.get("text")
                        if not isinstance(isi, str):
                            isi = p.read_text(encoding="utf-8")
                        nama = _snapshot_save(self.akar, cid, isi)
                    return self._json(201, {"name": nama, "snapshots": _snapshot_list(self.akar)})
                if jalur == "/api/codex/import":
                    # Server-side derivation only: never trust client entries,
                    # and never overwrite manual codex without `replace`.
                    data = self._badan()
                    with _kunci_tulis(self.akar):
                        data_lama = _novel_raw(self.akar)
                        derived = _bible_codex(self.akar)
                        if not derived:
                            raise GalatAPI(404, "bible_kosong",
                                           "Tidak ada entri Bible yang bisa diimpor.")
                        if (_normalise_codex(data_lama.get("codex") or [])
                                and data.get("replace") is not True):
                            return self._json(409, {"error": {
                                "kode": "codex_ada",
                                "pesan": "Codex sudah berisi. Kirim replace: true untuk menimpa."}})
                        updates = {"codex": derived}
                        voice = _bible_voice(self.akar, data_lama)
                        if data.get("voice", True) and voice and not str(
                                data_lama.get("voice_guide") or "").strip():
                            updates["voice_guide"] = voice
                        _write_novel(self.akar, updates)
                    return self._json(200, _bootstrap(self.akar))
                if jalur == "/api/snapshots/restore":
                    data = self._badan()
                    nama = str(data.get("name") or "")
                    sumber_mode = str(data.get("source") or "ui")
                    if sumber_mode == "legacy":
                        cid = _chapter_id(data.get("chapter") or "")
                        sumber = _legacy_snapshot_path(self.akar, cid, nama)
                    elif sumber_mode == "ui":
                        m = SNAPSHOT_RE.match(nama)
                        if not m:
                            raise GalatAPI(400, "snapshot_tidak_valid",
                                           "Nama snapshot tidak valid.")
                        folder = _snapshot_dir(self.akar).resolve()
                        sumber = (folder / nama).resolve()
                        if not sumber.is_relative_to(folder) or not sumber.is_file():
                            raise GalatAPI(404, "snapshot_tidak_ada", "Snapshot tidak ditemukan.")
                        cid = m.group(1)
                    else:
                        raise GalatAPI(400, "snapshot_tidak_valid",
                                       "source harus 'ui' atau 'legacy'.")
                    cid, p = _chapter_path(self.akar, cid, must_exist=True)
                    with _kunci_tulis(self.akar):
                        lama, hash_lama, _ = publishing.baca_berkas(p)
                        if data.get("if_match") not in (None, "") and str(data["if_match"]) != hash_lama:
                            return self._json(409, {"error": {"kode": "konflik",
                                "pesan": "Bab berubah di tempat lain."}})
                        if lama is not None and lama != sumber.read_text(encoding="utf-8"):
                            _snapshot_save(self.akar, cid, lama)
                        isi = sumber.read_text(encoding="utf-8")
                        publishing.tulis(p, isi)
                        _, hash_baru, mtime = publishing.baca_berkas(p)
                    return self._json(200, {"id": cid, "hash": hash_baru, "mtime": mtime,
                                            "isi": isi, "words": len(isi.split())})
                if jalur == "/api/ai/transform":
                    data = self._badan()
                    chat, konf, codex_ctx = _ai_chat(self.akar, data)
                    def aliran():
                        yield {"event": "codex_context", "type": "codex_context",
                               "entries": codex_ctx}
                        yield {"type": "start"}
                        try:
                            for potongan in writer.stream_chat(chat, konf):
                                yield {"type": "token", "text": potongan}
                            yield {"type": "done"}
                        except RuntimeError as e:
                            yield {"type": "error", "message": str(e)}
                    return self._sse(aliran())
                if jalur == "/api/publish":
                    with _kunci_tulis_eksekusi(self.akar):
                        hasil = _publish(self.akar, self._badan())
                    return self._json(200, hasil)
                if jalur == "/api/detect":
                    return self._json(200, _detect(self.akar, self._badan()))
                if jalur == "/api/continuity/estimate":
                    return self._json(200, _continuity_estimate(self.akar, self._badan()))
                if jalur == "/api/continuity/check":
                    return self._json(200, _continuity_check(self.akar, self._badan()))
                if jalur == "/api/refactor/preview":
                    return self._json(200, _refactor_preview(self.akar, self._badan()))
                if jalur == "/api/refactor/apply":
                    return self._json(200, _refactor_apply(self.akar, self._badan()))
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
                    # Kirim sinyal cepat ke process group agar cancellation tidak
                    # bergantung pada output. Pengawas di _jalankan_job tetap
                    # yang memimpin SIGTERM -> grace -> SIGKILL dan reaping.
                    proses = job.get("_proses")
                    if proses is not None:
                        try:
                            _sinyal_grup(proses, signal.SIGTERM)
                        except OSError:
                            pass
                    elif job.get("pid"):
                        # Fallback: petik PID tanpa membunuh server sendiri.
                        pid = job["pid"]
                        if pid and pid != os.getpid():
                            try:
                                os.kill(pid, signal.SIGTERM)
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
                    konf = writer.konfigurasi(self.akar, sertakan_proyek=False)
                    if not konf["key"]:
                        raise GalatAPI(400, "kunci_kosong", "API key belum diisi.")
                    try:
                        model = writer.daftar_model(konf)
                    except Exception as e:  # jaringan/HTTP: laporkan, jangan 500
                        pesan = writer._sensor(str(e)[:700], konf)
                        return self._json(200, {"ok": False, "pesan": pesan,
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
                    with _kunci_tulis_eksekusi(self.akar):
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
                            cek = novel.check_draft(cfg, draf, nomor_bab=nomor_bab)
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
                        # Snapshot berjalan DI DALAM lock yang sama; karena
                        # kunci_proyek reentrant per-thread, panggilan snapshot ->
                        # CLI -> _jalankan tidak deadlock.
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
                    with _kunci_tulis_eksekusi(self.akar):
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
        cfg = json.loads(project_paths.resolve_paths(p).project_file.read_text(
            encoding="utf-8"))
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
            if project_paths.projects_present(c) and c not in hasil:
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
    # Handler thread bersifat daemon dan dikuras eksplisit lewat
    # drain_handlers(). Jangan biarkan server_close() menunggu thread tanpa
    # batas pada versi Python yang men-track thread daemon.
    block_on_close = False

    def __init__(self, *args, **kwargs):
        self._handler_condition = threading.Condition()
        # dict, bukan set: token per-request dengan pop(key, default) idempotent.
        self._handlers = {}
        self._closing = False
        self._serve_ready = threading.Event()
        self._serve_started = False
        super().__init__(*args, **kwargs)

    def service_actions(self):
        self._serve_started = True
        self._serve_ready.set()

    def tunggu_siap(self, timeout):
        """Tunggu sampai serve_forever benar-benar masuk loop."""
        return self._serve_ready.wait(timeout)

    def loop_berjalan(self):
        return self._serve_started

    def serve_forever(self, poll_interval=0.5):
        # Reset latch saat loop keluar pada jalur apa pun. Tanpa ini,
        # loop_berjalan() tetap True setelah loop mati dan shutdown() bisa
        # menunggu event yang tidak akan pernah di-set lagi.
        try:
            super().serve_forever(poll_interval)
        finally:
            self._serve_started = False

    def process_request(self, request, client_address):
        # Reservasi SEBELUM thread dibuat/dijalankan. Token per-request membuat
        # decrement idempotent: pop(request) aman dipanggil dua kali dan tidak
        # pernah menghasilkan counter negatif.
        with self._handler_condition:
            closing = self._closing
            if not closing:
                self._handlers[request] = object()
        if closing:
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            # Startup thread gagal: batalkan reservasi, lalu teruskan error.
            with self._handler_condition:
                self._handlers.pop(request, None)
                self._handler_condition.notify_all()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._handler_condition:
                self._handlers.pop(request, None)
                self._handler_condition.notify_all()

    def stop_accepting(self):
        with self._handler_condition:
            self._closing = True

    def drain_handlers(self, timeout):
        deadline = time.monotonic() + max(0.0, float(timeout))
        with self._handler_condition:
            while self._handlers:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False, len(self._handlers)
                self._handler_condition.wait(remaining)
            return True, 0

    def handle_error(self, request, client_address):
        galat = sys.exc_info()[1]
        if isinstance(galat, GALAT_KONEKSI):
            return
        super().handle_error(request, client_address)


def buat_server(akar, host="127.0.0.1", port=8080, token="", allow=None,
                skema="http", origin_tambahan=None):
    akar = Path(akar).resolve()
    if not akar.is_dir():
        raise GalatAPI(400, "folder_tidak_ada", f"Folder proyek tidak ada: {akar}")
    if not project_paths.projects_present(akar):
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
    # Bind dulu agar port AKTUAL (termasuk port 0 acak) diketahui, lalu bangun
    # himpunan origin yang diizinkan dari port itu dan pasang handler final.
    srv = ServerWeb((host, port), buat_handler(ctx, token, diizinkan))
    port_aktual = srv.server_address[1]
    origin_ok = _set_origin_diizinkan(diizinkan, skema, port_aktual, origin_tambahan)
    srv.RequestHandlerClass = buat_handler(ctx, token, diizinkan, origin_ok)
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="novel-web",
        description="Web UI Novel Co-Writer (stdlib): baca, sunting, dan jalankan job untuk satu proyek.",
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
