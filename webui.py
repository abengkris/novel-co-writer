#!/usr/bin/env python3
# language: en
"""Novel Co-Writer Web UI server — standard library only.

One project per server: read, edit files (If-Match + history), and run heavy
commands as background jobs. Every command goes through ``novel.run(argv)`` so
its messages and exit codes match the terminal exactly.

Built-in safety:
- Binds 127.0.0.1 only unless ``--host`` changes it and ``NOVEL_WEB_TOKEN`` is set.
- The ``Host`` header is validated (anti DNS-rebinding).
- File paths must stay inside the project folder and on the read allowlist.
- Command execution is serialized because ``sys.stdout`` is global.

Run:  python3 webui.py --dir /path/to/project --port 8080
"""

import argparse
import base64
import concurrent.futures
import contextlib
import hashlib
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

# Same as publishing: old editable installs do not map new modules.
_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)

import detect
import messages
import novel
import onboarding
import story
import dashboard as dashboard_mod
import scene
import timeline as timeline_module
import voice as voice_module
import emotion as emotion_module
import context as context_module
import arc as arcs_module
import dialogue as dialogue_module
import project_paths
import publishing
import writer

BASE = Path(__file__).resolve().parent

# Project lock wait limit for Web UI writes (seconds); can be overridden by env.
TUNGGU_LOCK = 30.0


@contextlib.contextmanager
def _write_lock(akar):
    """Hold the project lock for one Web UI write critical section.

    ``TimeoutError`` becomes ``GalatAPI`` 503 ``proyek_terkunci`` so a request
    that fails to get the lock does NOT touch any file and the client gets a
    clear message (not a 500).
    """
    try:
        with publishing.project_lock(akar, tunggu=TUNGGU_LOCK):
            yield
    except TimeoutError as e:
        raise GalatAPI(503, "proyek_terkunci", galat=e) from e


@contextlib.contextmanager
def _write_lock_execution(akar):
    """Hold EKSEKUSI then the project lock — the global EKSEKUSI -> projlock order.

    Used by endpoints whose critical section calls ``_wajib_snapshot`` (which
    runs ``novel.run`` in-process and asks for EKSEKUSI again). Because EKSEKUSI
    (an RLock) is acquired FIRST on the same thread, the nested request becomes
    reentrant — and cross-thread ABBA is prevented too: every projlock holder
    that will ask for EKSEKUSI already holds EKSEKUSI. Atomicity holds: the
    whole body (read-hash -> If-Match -> snapshot -> history -> write) sits
    under the same projlock.
    """
    with EKSEKUSI:
        with _write_lock(akar):
            yield


def _folder_aset():
    """webui_assets/ next to the module (repo) or under share/ (pip install)."""
    for kandidat in [BASE / "webui_assets"] + [
            akar / "webui_assets" for akar in project_paths.data_share_dirs()]:
        if kandidat.is_dir():
            return kandidat
    return BASE / "webui_assets"


ASET = _folder_aset()
_CSP_CACHE = {}


def _csp_header():
    """CSP for every response: the page's inline <style>/<script> by hash only."""
    key = str(ASET / "index.html")
    if key not in _CSP_CACHE:
        raw = (ASET / "index.html").read_bytes()
        sources = {"style": [], "script": []}
        for tag in ("style", "script"):
            pattern = re.compile(rb"<%s>(.*?)</%s>" % (tag.encode(), tag.encode()), re.S)
            for m in pattern.finditer(raw):
                b64 = base64.b64encode(hashlib.sha256(m.group(1)).digest()).decode("ascii")
                sources[tag].append("'sha256-" + b64 + "'")
        _CSP_CACHE[key] = "; ".join([
            "default-src 'self'",
            "script-src 'self' " + " ".join(sources["script"]),
            "style-src 'self' " + " ".join(sources["style"]),
            "img-src 'self' data:",
            "font-src 'self'",
            "connect-src 'self'",
            "object-src 'none'",
            "base-uri 'none'",
            "form-action 'self'",
            "frame-ancestors 'self'",
        ])
    return _CSP_CACHE[key]
BATAS_BACA = 2 * 1024 * 1024  # 2 MB, enough for the longest chapter
EKSEKUSI = threading.RLock()   # sys.stdout is global: one command at a time.
# RLock (not Lock) so a path that holds EKSEKUSI and then (via snapshot ->
# novel.run in-process) asks for EKSEKUSI again on the SAME THREAD does not
# self-deadlock. This is NOT the cross-thread ABBA fix; the global order
# (EKSEKUSI -> project lock) is (see _write_lock_execution).

KELOMPOK = (
    ("chapters", "*.md"),
    ("bible", "**/*.md"),
    ("scenes", "*.md"),
    ("output", "**/*"),
)

# Every output/ file shows in the sidebar; only text files can open in the editor.
DOWNLOAD_MIME = {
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
# Readable root files. `novel.json`/`publishing.json` remain for old projects;
# in `.ncw/` mode their counterparts live inside `.ncw/` (see `.ncw` in
# DIIZINKAN_BACA) and `workspace.json`/`secrets.env` are not listed.
ROOT_FILES = {"novel.json", "publishing.json", "allowlist.txt"}
NCW_ROOT_FILES = {"project.json", "codex.json", "publishing.json"}
REJECTED_NAMES = {"__pycache__", ".git", ".novel-history", ".novel_history"}

# Writes are limited: runtime files (novel.py, data/, templates/) must not be
# touched from the browser. novel.json is written by a form later, not the editor.
WRITABLE_DIRS = {"chapters", "scenes", "bible", "drafts", "rewrite-kit"}
WRITABLE_ROOT_FILES = {"publishing.json", "allowlist.txt"}
LEGACY_HISTORY = ".novel-history"
SNAPSHOT_DIR = ".novel_history"
LEGACY_SNAPSHOT_DIR = LEGACY_HISTORY
SNAPSHOT_MAX_LIST = 200
MAX_HISTORY = 20
MAX_WRITE = 5 * 1024 * 1024  # 5 MB
CHAPTER_WORD_LIMIT = 60000  # soft warning threshold, not a hard limit
SEGMENT_WORD_THRESHOLD = 10000  # above this the editor loads the file in parts

# Jobs: commands run as a subprocess so they can be cancelled.
JOBS = {}
JOBS_LOCK = threading.Lock()
JOB_RUN = threading.Lock()   # one heavy job at a time
NOMOR_JOB = 0
MAKS_JOB = 20
JOBS_MAX_LOG = 4000          # cap log memory per job (lines)
JOBS_MAX_LINE = 1000        # maximum length of one stored log line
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
    """HTTP error carrying a language-neutral code and its catalog message.

    Callers pass the interpolation values, never the text: the message comes
    from `ui.err.<kode>` in the active language. `message=` is the escape hatch
    for text produced elsewhere (pandoc output, provider errors).
    """

    def __init__(self, status, kode, message=None, varian=None, **value):
        self.status = status
        self.kode = kode
        key = "ui.err." + kode + ("." + varian if varian else "")
        self.message = message if message is not None else messages.t(key, **value)
        super().__init__(self.message)


def _path_aman(akar, rel):
    """Resolve ``rel`` inside ``akar``; reject traversal and hidden names.

    One narrow exception: config files under ``.ncw/`` may be read through the
    API because they are book data (``project.json``, ``codex.json``,
    ``publishing.json``). ``workspace.json``, ``history/``, and
    ``secrets.env`` are still rejected in ``_check_read``.
    """
    if not rel or "\x00" in rel:
        raise GalatAPI(400, "path_kosong")
    rel = unquote(rel)
    if "\x00" in rel:
        raise GalatAPI(400, "path_kosong")
    rel = rel.lstrip("/")
    parts = Path(rel).parts
    ncw = len(parts) == 2 and parts[0] == ".ncw" and parts[1] in NCW_ROOT_FILES
    if any(b in REJECTED_NAMES or (b.startswith(".") and not ncw) for b in parts):
        raise GalatAPI(400, "path_terlarang")
    calon = (akar / rel).resolve()
    if calon != akar and not calon.is_relative_to(akar):
        raise GalatAPI(400, "path_di_luar_proyek")
    if not calon.exists():
        raise GalatAPI(404, "tidak_ada", rel=rel)
    if not calon.is_file():
        raise GalatAPI(400, "bukan_berkas", rel=rel)
    return calon


def _check_read(akar, rel):
    p = _path_aman(akar, rel)
    parts = p.relative_to(akar).parts
    if len(parts) == 1:
        if parts[0] not in ROOT_FILES:
            raise GalatAPI(403, "tidak_diizinkan", varian="akar_baca", rel=rel)
    elif parts[0] == ".ncw":
        # `workspace.json`, `history/`, and `secrets.env` must not be read
        # through the API: machine-local state and secrets.
        if len(parts) != 2 or parts[1] not in NCW_ROOT_FILES:
            raise GalatAPI(403, "tidak_diizinkan", varian="ncw", rel=rel)
    elif parts[0] not in DIIZINKAN_BACA:
        raise GalatAPI(403, "tidak_diizinkan", varian="folder_baca", folder=parts[0])
    return p


DOWNLOAD_TYPES = set(DOWNLOAD_MIME)
DOWNLOAD_LIMIT = 60 * 1024 * 1024  # 60 MB


def _check_download(akar, rel):
    """Only files under output/ with an allowed type may be downloaded."""
    p = _path_aman(akar, rel)
    parts = p.relative_to(akar).parts
    if len(parts) < 2 or parts[0] != "output":
        raise GalatAPI(403, "tidak_diizinkan", varian="unduh")
    if p.suffix.lower() not in DOWNLOAD_TYPES:
        raise GalatAPI(415, "tipe_tidak_didukung", ekstensi=p.suffix or '(tanpa ekstensi)')
    if not p.is_file():
        raise GalatAPI(404, "tidak_ada", varian="unduh", rel=rel)
    if p.stat().st_size > DOWNLOAD_LIMIT:
        raise GalatAPI(413, "terlalu_besar")
    return p


def _write_path(akar, rel):
    """Resolve a writable path; the file may not exist yet."""
    if not rel or "\x00" in rel:
        raise GalatAPI(400, "path_kosong")
    rel = unquote(rel)
    if "\x00" in rel:
        raise GalatAPI(400, "path_kosong")
    rel = rel.lstrip("/")
    parts = Path(rel).parts
    if any(b in REJECTED_NAMES or b.startswith(".") for b in parts):
        raise GalatAPI(400, "path_terlarang", varian="tulis")
    calon = (akar / rel).resolve()
    if calon != akar and not calon.is_relative_to(akar):
        raise GalatAPI(400, "path_di_luar_proyek")
    return calon, parts


def _check_write(akar, rel):
    p, parts = _write_path(akar, rel)
    if len(parts) == 1:
        if parts[0] not in WRITABLE_ROOT_FILES:
            raise GalatAPI(403, "tidak_diizinkan", varian="akar_tulis", rel=rel)
    elif parts[0] not in WRITABLE_DIRS:
        raise GalatAPI(403, "tidak_diizinkan", varian="folder_tulis", folder=parts[0])
    if p.exists() and p.is_dir():
        raise GalatAPI(400, "bukan_berkas", rel=rel)
    return p


def _history_folder(akar, p):
    """Folder of older versions of file ``p``.

    ``.ncw/`` mode keeps them in ``.ncw/history/editor/`` (Git-ignored); old
    mode stays in ``.novel-history/`` so legacy projects do not change.
    """
    rel = p.relative_to(akar)
    jalur = project_paths.resolve_paths(akar)
    if jalur.has_ncw:
        return jalur.history_dir / "editor" / rel.parent / p.stem
    return akar / LEGACY_HISTORY / rel.parent / p.stem


def _save_history(akar, p, content):
    """Save the previous version atomically, capped at MAX_HISTORY per file."""
    folder = _history_folder(akar, p)
    folder.mkdir(parents=True, exist_ok=True)
    cap = time.strftime("%Y%m%d-%H%M%S")
    name = f"{cap}-{int(time.time() * 1000) % 1000:03d}.md"
    tujuan = folder / name
    urutan = 2
    while tujuan.exists():
        name = f"{cap}-{int(time.time() * 1000) % 1000:03d}-{urutan}.md"
        tujuan = folder / name
        urutan += 1
    publishing.write_atomic(tujuan, content)
    if not tujuan.is_file() or tujuan.read_text(encoding="utf-8") != content:
        raise RuntimeError(f"Gagal memverifikasi riwayat berkas: {tujuan}")
    version = sorted(folder.glob("*.md"))
    for lama in version[:-MAX_HISTORY]:
        lama.unlink(missing_ok=True)
    return name


def _list_history(akar, p):
    folder = _history_folder(akar, p)
    if not folder.exists():
        return []
    result = []
    for f in sorted(folder.glob("*.md"), reverse=True):
        try:
            content = f.read_text(encoding="utf-8")
        except OSError:
            continue
        result.append({"versi": f.name, "waktu": f.stat().st_mtime,
                      "kata": len(content.split())})
    return result


# `check` output is localized, so the panel reads the location marker from
# both catalogs instead of hardcoding one language.
def _pola(key, name):
    """Regex matching a catalog template in any language, capturing its number."""
    pola = []
    for kode in messages.CODES:
        teks = messages.CATALOG.get(kode, {}).get(key)
        if not teks or "{%s}" % name not in teks:
            continue
        kiri, kanan = teks.split("{%s}" % name, 1)
        pola.append(re.escape(kiri) + r"(\d+)" + re.escape(kanan))
    return "|".join(pola) or r"(?!)"


_LINE_RX = _pola("check.lokasi_saja", "nomor")
_TOTAL_RX = "^(?:%s)$" % _pola("check.total", "jumlah")


def _nomor(hit):
    """The line number from either language's location marker."""
    if not hit:
        return None
    return int(next(g for g in hit.groups() if g))


def _parse_check(teks):
    """Turn ``check`` output into a list of chapters + issues (with lines if any)."""
    bab, total = [], None
    for line in teks.splitlines():
        m = re.match(r"^==\s+(\S+\.md)\s+\|\s*(.+)$", line)
        if m:
            bab.append({"berkas": m.group(1), "status": m.group(2).strip(), "masalah": []})
            continue
        if bab and line.startswith("  - "):
            message = line[4:].strip()
            hit = re.search(_LINE_RX, message)
            bab[-1]["masalah"].append({"pesan": message, "baris": _nomor(hit),
                                       "tinjau": False})
            continue
        tinjau = messages.t("cli.check_review_item", teks="").strip()
        if bab and line.startswith("  " + tinjau):
            message = line.strip()[len(tinjau):].strip()
            hit = re.search(_LINE_RX, message)
            bab[-1]["masalah"].append({"pesan": message, "baris": _nomor(hit),
                                       "tinjau": True})
    m = re.search(_TOTAL_RX, teks, re.M)
    if m:
        total = int(next(g for g in m.groups() if g))
    return {"bab": bab, "total": total}


def _validasi_argumen(cmd, args):
    if cmd not in PERINTAH_JOB:
        raise GalatAPI(400, "perintah_ditolak", cmd=cmd)
    if not isinstance(args, list) or len(args) > 10:
        raise GalatAPI(400, "argumen_tidak_valid")
    bersih = []
    for a in args:
        if not isinstance(a, str) or not a or len(a) > 120 or any(c in a for c in "\n\r\x00"):
            raise GalatAPI(400, "argumen_tidak_valid", varian="isi", nilai=a)
        if a.startswith("-") and a not in FLAG_JOB:
            raise GalatAPI(400, "flag_ditolak", flag=a)
        bersih.append(a)
    return bersih


def _env_positif(name, bawaan):
    """Read a positive number from env; invalid value -> use the default (validation)."""
    mentah = os.environ.get(name)
    if mentah is None or str(mentah).strip() == "":
        return float(bawaan)
    try:
        value = float(mentah)
    except (TypeError, ValueError):
        return float(bawaan)
    if value != value or value <= 0 or value == float("inf"):  # NaN/inf/<=0
        return float(bawaan)
    return value


def _job_timeout():
    return _env_positif("NOVEL_JOB_TIMEOUT", 300.0)


def _job_grace():
    return _env_positif("NOVEL_JOB_GRACE", 5.0)


_PUNYA_KILLPG = hasattr(os, "killpg") and hasattr(os, "getpgid")


def _sinyal_grup(proses, sig):
    """Send ``sig`` to the whole job process group. Return True when sent.

    Jobs start with ``start_new_session=True`` so the child leads its group
    (pgid == pid). We NEVER signal the server's own group (guard
    ``pgid != pgid_self``); if setsid has not run yet, fall back to a
    per-process signal so the server cannot be killed by accident.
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
    """SIGTERM the group -> grace -> SIGKILL when needed.

    Returns ``(stopped, forced_sigkill, signalled)``. ``signalled`` False means
    the process had already exited on its own before any signal was sent.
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


def _chapter_count(akar):
    """Number of chapter files — the honest denominator for a job's progress."""
    try:
        return len(list((Path(akar) / "chapters").glob("bab-*.md")))
    except OSError:
        return 0


def _baca_aliran(proses, job):
    """Consume combined stdout+stderr without blocking the supervisor.

    Sole consumer: drain the pipe so the child never stalls on write even when
    output floods (no pipe deadlock). The log is trimmed to keep memory bounded.
    """
    try:
        for line in proses.stdout:
            teks = line.rstrip("\n")
            if len(teks) > JOBS_MAX_LINE:
                teks = teks[:JOBS_MAX_LINE] + " …"
            job["log"].append(teks)
            # A chapter heading line is real work finished, not an estimate.
            if teks.startswith("== bab-") and " | " in teks:
                job["progress_done"] = job.get("progress_done", 0) + 1
            kelebihan = len(job["log"]) - JOBS_MAX_LOG
            if kelebihan > 0:
                del job["log"][:kelebihan]
    except (ValueError, OSError):
        pass


def _open_process(perintah):
    """Popen with its own process group when the platform supports it."""
    kwargs = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                  text=True, bufsize=1, cwd=str(BASE))
    if os.name == "posix":
        kwargs["start_new_session"] = True
    else:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(perintah, **kwargs)


def _start_job(akar, cmd, args):
    global NOMOR_JOB
    with JOBS_LOCK:
        NOMOR_JOB += 1
        jid = f"{NOMOR_JOB:04d}"
        job = {"id": jid, "cmd": cmd, "args": list(args), "status": "antre",
               "log": [], "kode": None, "mulai": time.time(), "selesai": None,
               "diminta_batal": False, "pid": None, "timeout": False,
               # Only `check` prints one `== bab-NN.md | ...` line per chapter,
               # so it is the only command with an honest progress count.
               "progress_done": 0,
               "progress_total": _chapter_count(akar) if cmd == "check" else 0}
        JOBS[jid] = job
        for usang in sorted(JOBS)[:-MAKS_JOB]:
            if JOBS[usang]["status"] not in ("jalan", "antre"):
                JOBS.pop(usang, None)
    threading.Thread(target=_jalankan_job, args=(akar, jid), daemon=True).start()
    return job


def _jalankan_job(akar, jid):
    job = JOBS[jid]
    with JOB_RUN:  # heavy jobs queue, they never run concurrently
        if job.get("diminta_batal"):
            job["status"] = "dibatalkan"
            job["selesai"] = time.time()
            return
        skrip = BASE / "novel.py"
        dasar = ([sys.executable, str(skrip)] if skrip.exists()
                 else [sys.executable, "-m", "novel"])
        perintah = dasar + ["--dir", str(akar), job["cmd"], *job["args"]]
        job["status"] = "jalan"
        # The deadline starts when EKSEKUSI begins, not when the job is queued.
        batas = _job_timeout()
        grace = _job_grace()
        tenggat = time.time() + batas
        proses = None
        pembaca = None
        dipaksa = False
        try:
            proses = _open_process(perintah)
            job["pid"] = getattr(proses, "pid", None)
            job["_proses"] = proses  # for the fast signal from /cancel (not serialized)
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
                    messages.t("ui.job.timeout", batas=batas)
                    + (messages.t("ui.job.timeout_kill") if dipaksa else "."))
            elif mode == "batal" or job.get("diminta_batal"):
                # Race: the process may die from the cancel signal BEFORE the
                # loop sees the flag. A cancel request still wins over a
                # natural exit that happens at the same time.
                job["status"] = "dibatalkan"
            else:
                job["status"] = "selesai" if kode == 0 else "gagal"
        except Exception as e:  # never let the thread die silently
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
                # Make sure no process is left behind and all are reaped.
                try:
                    if proses.poll() is None:
                        _hentikan_job(proses, grace)
                except OSError:
                    pass
                # Never let cleanup hang: bounded join, then close the pipe.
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
            "timeout": bool(job.get("timeout", False)),
            "elapsed": round((job["selesai"] or time.time()) - job["mulai"], 1)}
    total = job.get("progress_total") or 0
    data["progress"] = ({"done": job.get("progress_done", 0), "total": total}
                        if total else None)
    data["log"] = job["log"][-600:] if penuh else job["log"][-20:]
    return data


def _env_server():
    return writer.config_dir() / "env"


def _baca_env_server():
    p = _env_server()
    if not p.exists():
        return {}
    return writer._from_file(p)


def _save_server_env(value):
    """Write server credentials with mode 600; the key is never returned."""
    p = _env_server()
    p.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(f"{k}={v}\n" for k, v in sorted(value.items()) if str(v).strip())
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.chmod(str(tmp), 0o600)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    os.replace(tmp, p)
    os.chmod(p, 0o600)


def _pratinjau(teks):
    """Markdown to HTML via pandoc; without pandoc return text mode."""
    if not shutil.which("pandoc"):
        return {"mode": "teks", "html": ""}
    try:
        result = subprocess.run(
            ["pandoc", "-f", "markdown", "-t", "html", "--wrap=none"],
            input=teks, capture_output=True, text=True,
            timeout=publishing.PANDOC_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise GalatAPI(504, "pandoc_gagal",
                       message=messages.t("pub.pandoc_timeout"))
    if result.returncode != 0:
        raise GalatAPI(500, "pandoc_gagal", message=(result.stderr or messages.t("ui.err.pandoc_gagal"))[:300])
    return {"mode": "html", "html": result.stdout}


def _project(akar):
    jalur = project_paths.resolve_paths(akar)
    if not jalur.project_file.exists():
        raise GalatAPI(409, "bukan_proyek")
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


# ------------------------------------------------------------ new Web UI API

CODEX_TYPES = ("character", "location", "lore")
CODEX_MAX_ENTRIES = 500
CODEX_MAX_TEXT = 4000
AI_CONTEXT_CHARS = 1200
AI_MAX_PROMPT_CHARS = 16000
SNAPSHOT_RE = re.compile(r"^(bab-\d{2,3})_(\d{8}-\d{6}-\d{3})(?:-\d+)?\.md$")
LEGACY_STAMP_RE = re.compile(r"^\d{8}-\d{6}-\d{3}\.md$")
LEGACY_CHAPTER_RE = re.compile(r"^bab-\d{2,3}$")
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
        raise GalatAPI(400, "bab_tidak_valid")
    return "bab-%02d" % nomor


def _chapter_path(akar, raw, must_exist=True):
    cid = _chapter_id(raw)
    p = (akar / "chapters" / (cid + ".md")).resolve()
    if not p.is_relative_to(akar):
        raise GalatAPI(400, "path_di_luar_proyek", varian="bab")
    if must_exist and not p.is_file():
        raise GalatAPI(404, "bab_tidak_ada", cid=cid)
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
    result = []
    if folder.is_dir():
        for p in folder.glob("bab-*.md"):
            if p.is_file():
                entri = _chapter_entry(p)
                entri["scenes"] = _scenes_for(akar, entri["id"])["scenes"]
                result.append(entri)
    result.sort(key=lambda x: (x["number"], x["filename"]))
    return result


_FONTS_CACHE = None


def _system_fonts():
    """Font families from fc-list, cached: the call takes ~0.4 s per bootstrap."""
    global _FONTS_CACHE
    if _FONTS_CACHE is not None:
        return _FONTS_CACHE
    semua = []
    if shutil.which("fc-list"):
        try:
            r = subprocess.run(["fc-list", ":", "family"],
                               capture_output=True, text=True, timeout=10)
            for line in r.stdout.splitlines():
                for name in line.split(","):
                    name = name.strip()
                    if name and name not in semua:
                        semua.append(name)
        except (OSError, subprocess.SubprocessError):
            pass
    semua.sort(key=str.lower)
    result = {"serif": [], "sans": [], "mono": [], "all": semua}
    for name in semua:
        low = name.lower()
        if "mono" in low:
            result["mono"].append(name)
        elif "serif" in low or "times" in low or "georgia" in low or "lora" in low:
            result["serif"].append(name)
        elif "sans" in low or "inter" in low or "arial" in low or "helvetica" in low:
            result["sans"].append(name)
    for key in ("serif", "sans", "mono"):
        if not result[key]:
            result[key] = list(FONT_FALLBACK[key])
    _FONTS_CACHE = result
    return result


def _snapshot_stamp():
    return time.strftime("%Y%m%d-%H%M%S") + "-%03d" % (int(time.time() * 1000) % 1000)


def _snapshot_dir(akar):
    """UI snapshot folder, following the ``.ncw/`` or the legacy layout."""
    return project_paths.resolve_paths(akar).history_dir


def _snapshot_save(akar, chapter_id, text):
    cid = _chapter_id(chapter_id)
    folder = _snapshot_dir(akar)
    folder.mkdir(parents=True, exist_ok=True)
    name = cid + "_" + _snapshot_stamp() + ".md"
    tujuan = folder / name
    urutan = 2
    while tujuan.exists():
        name = cid + "_" + _snapshot_stamp() + "-%d.md" % urutan
        tujuan = folder / name
        urutan += 1
    publishing.write_atomic(tujuan, text)
    return name


def _snapshot_list(akar):
    folder = _snapshot_dir(akar)
    result = []
    if folder.is_dir():
        for p in folder.glob("*.md"):
            if not p.is_file():
                continue
            m = SNAPSHOT_RE.match(p.name)
            if not m:
                continue
            try:
                words = len(p.read_text(encoding="utf-8").split())
            except (OSError, UnicodeDecodeError):
                words = 0
            result.append({"name": p.name, "chapter_id": m.group(1),
                          "timestamp": m.group(2), "words": words,
                          "mtime": p.stat().st_mtime, "source": "ui"})
    result.extend(_snapshot_list_legacy(akar))
    result.sort(key=lambda x: (x["timestamp"], x["name"]), reverse=True)
    return result[:SNAPSHOT_MAX_LIST]

def _legacy_snapshot_dir(akar):
    return akar / LEGACY_SNAPSHOT_DIR

def _snapshot_list_legacy(akar):
    """Per-chapter snapshots written by older versions, read-only.

    The old writer stored ``.novel-history/chapters/<bab>/<stamp>.md``. The UI
    reads them in place so nothing has to be migrated before it can restore.
    """
    base = _legacy_snapshot_dir(akar) / "chapters"
    result = []
    if not base.is_dir():
        return result
    for folder in base.iterdir():
        if not folder.is_dir():
            continue
        m = LEGACY_CHAPTER_RE.match(folder.name)
        if not m:
            continue
        cid = _chapter_id(folder.name)
        for p in folder.glob("*.md"):
            if not LEGACY_STAMP_RE.match(p.name) or not p.is_file():
                continue
            try:
                words = len(p.read_text(encoding="utf-8").split())
            except (OSError, UnicodeDecodeError):
                words = 0
            result.append({"name": p.name, "chapter_id": cid,
                          "timestamp": p.name[:-3], "words": words,
                          "mtime": p.stat().st_mtime, "source": "legacy"})
    return result

def _legacy_snapshot_path(akar, cid, name):
    """Resolve a legacy snapshot path, rejecting traversal and stray names."""
    if not LEGACY_STAMP_RE.match(name):
        raise GalatAPI(400, "snapshot_tidak_valid")
    folder = _legacy_snapshot_dir(akar).resolve()
    sumber = (folder / "chapters" / cid / name).resolve()
    if not sumber.is_relative_to(folder) or not sumber.is_file():
        raise GalatAPI(404, "snapshot_tidak_ada")
    return sumber


def _novel_raw(akar):
    """Project metadata as a dict, with ``codex`` from its own file.

    ``.ncw/`` mode splits the codex into ``codex.json``; here both are merged
    again so old callers need not know the layout.
    """
    jalur = project_paths.resolve_paths(akar)
    try:
        data = json.loads(jalur.project_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise GalatAPI(409, "novel_rusak", galat=e)
    if not isinstance(data, dict):
        raise GalatAPI(409, "novel_rusak", varian="bukan_objek")
    # Only `.ncw/` mode splits the codex into `codex.json`; in old mode
    # `codex_file` is `novel.json`, so do not read it separately.
    codex = project_paths.read_json(jalur.codex_file, None) if jalur.has_ncw else None
    if codex is None:
        codex = data.get("codex")
    data["codex"] = codex if isinstance(codex, list) else []
    return data


def _normalise_codex(items):
    if not isinstance(items, list):
        raise GalatAPI(400, "codex_tidak_valid")
    result = []
    for item in items[:CODEX_MAX_ENTRIES]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:120]
        if not name:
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
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "entry"
        result.append({"id": slug, "name": name, "type": jenis,
                      "summary": str(item.get("summary") or "")[:CODEX_MAX_TEXT],
                      "aliases": bersih})
    return result


def _normalise_crutch(value):
    """Trim, drop blanks, and dedupe case-insensitively. Cap count and length."""
    if not isinstance(value, list):
        return []
    result = []
    terlihat = set()
    for item in value:
        if not isinstance(item, str):
            continue
        teks = " ".join(item.split())[:60].strip()
        if not teks:
            continue
        key = teks.lower()
        if key in terlihat:
            continue
        terlihat.add(key)
        result.append(teks)
        if len(result) >= 100:
            break
    return result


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
            raise GalatAPI(400, "crutch_tidak_valid")
        data["crutch_words"] = _normalise_crutch(updates.get("crutch_words"))
    # `.ncw/` mode puts the codex in `codex.json`; old mode keeps it in `novel.json`.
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
    """Portable UI state from ``.ncw/workspace.json``; ``{}`` when absent."""
    data = project_paths.read_json(project_paths.resolve_paths(akar).workspace_file, {})
    return data if isinstance(data, dict) else {}


def _workspace_normalise(value):
    """Filter UI state so only known keys are stored.

    Values are deliberately not validated strictly: this file is machine-local
    and not book data, so odd types are ignored instead of failing the save.
    """
    if not isinstance(value, dict):
        return {}
    result = {}
    for key in project_paths.WORKSPACE_KEYS:
        if key not in value:
            continue
        v = value[key]
        if key == "prose_size":
            try:
                v = max(10, min(40, int(v)))
            except (TypeError, ValueError):
                continue
        elif key in ("typewriter", "diction_check"):
            v = bool(v)
        elif key == "binder_collapsed" and not isinstance(v, dict):
            continue
        elif key == "ignored_findings":
            # Accepted as a list (old shape) or a map
            # `{"<akar>::<bab>": [id, ...]}` (portable per-chapter shape).
            if isinstance(v, dict):
                v = {str(k)[:400]: [str(x)[:400] for x in (vals or [])[:500]]
                     for k, vals in list(v.items())[:100] if isinstance(vals, list)}
            elif isinstance(v, list):
                v = [str(x)[:400] for x in v[:500]]
            else:
                continue
        elif key in ("theme", "font", "prose_leading", "prose_measure",
                       "active_chapter", "active_scene"):
            if not isinstance(v, (str, int, float)) and v is not None:
                continue
            v = "" if v is None else str(v)[:80]
        result[key] = v
    return result


def _workspace_save(akar, value):
    """Save UI state; no-op for old projects that have no ``.ncw/``.

    Legacy projects stay clean: silently creating ``.ncw/`` would change that
    project's read mode. Migration is explicit via ``novel migrate-ncw``.
    """
    jalur = project_paths.resolve_paths(akar)
    if not jalur.has_ncw:
        return {}
    data = _workspace_normalise(value)
    project_paths.ensure_ncw_gitignore(jalur.ncw_dir)
    project_paths.write_json(jalur.workspace_file, data)
    return data


def _onboarding_payload(akar):
    st = onboarding.state(akar)
    return {"eligible": not st["done"], "step": st["step"], "done": st["done"],
            "skipped": st["skipped"], "answers": st["answers"],
            "steps": list(onboarding.STEPS)}


def _onboarding_apply(akar, payload):
    if payload.get("skip"):
        onboarding.skip(akar)
    else:
        try:
            onboarding.run(akar, payload)
        except onboarding.OnboardingError as e:
            raise GalatAPI(400, "onboarding_tidak_valid", galat=str(e)) from e
    return _onboarding_payload(akar)


def _bootstrap(akar):
    data = _novel_raw(akar)
    cfg = publishing.merge(publishing.PROJECT_DEFAULTS, data)
    # The page only calls t() with ui.* keys; shipping the other 200+ terminal
    # strings would double the payload (167 KB -> 38 KB).
    katalog = {kode: {k: v for k, v in messages.CATALOG.get(kode, {}).items()
                      if k.startswith("ui.")}
               for kode in messages.CODES}
    codex, codex_sumber = _effective_codex(akar, data)
    try:
        arcs = {item["name"].lower(): item for item in arcs_module.analyse(akar, cfg)}
    except Exception:
        arcs = {}
    codex = [dict(ent, arc={"declared": info["declared"],
                            "points": len(info["turning_points"])})
             if (info := arcs.get(str(ent.get("name") or "").lower()))
             else dict(ent)
             for ent in codex]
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
        for name in [item.get("name")] + list(item.get("aliases") or []):
            name = str(name or "").strip()
            if len(name) < 2:
                continue
            pola = r"(?<!\w)" + re.escape(name.lower()) + r"(?!\w)"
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
# Scene cards (scenes/bab-NN.md) feed the 3-tier binder and the beat card.
# Parsing lives in scene.py so the CLI and the Web UI read one format.
SCENE_MAX_CARDS = 60
SCENE_MAX_VALUE = 400
parse_scene_cards = scene.parse_cards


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
            content = m.group(1).strip()
            if not content:
                continue
            catatan.append({
                "chapter_id": entri["id"],
                "chapter_title": entri["title"],
                "line": teks.count("\n", 0, m.start()) + 1,
                "raw_match": m.group(0),
                "text": content,
            })
            if len(catatan) >= NOTE_MAX:
                return catatan
    return catatan


REFACTOR_MAX_TEXT = 240
REFACTOR_MAX_SNIPPETS = 20
REFACTOR_MAX_NAME = 120


def _refactor_pola(name, case_sensitive):
    """Word-boundary match that also works for names with punctuation."""
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", flags)


def _refactor_args(payload):
    old = str(payload.get("old_name") or "").strip()
    new = str(payload.get("new_name") or "").strip()
    if not old or not new:
        raise GalatAPI(400, "refactor_tidak_valid")
    if len(old) > REFACTOR_MAX_NAME or len(new) > REFACTOR_MAX_NAME:
        raise GalatAPI(400, "refactor_tidak_valid", varian="panjang",
                       maks=REFACTOR_MAX_NAME)
    if old == new:
        raise GalatAPI(400, "refactor_sama")
    return {
        "old": old,
        "new": new,
        "case_sensitive": bool(payload.get("case_sensitive")),
        "include_scenes": payload.get("include_scenes", True) is not False,
        "include_codex": payload.get("include_codex", True) is not False,
    }


def _refactor_files(akar, args):
    result = []
    folder = akar / "chapters"
    if folder.is_dir():
        for p in sorted(folder.glob("bab-*.md")):
            if p.is_file():
                result.append((p, "chapter"))
    if args["include_scenes"]:
        folder = akar / "scenes"
        if folder.is_dir():
            for p in sorted(folder.glob("bab-*.md")):
                if p.is_file():
                    result.append((p, "scene"))
    if args["include_codex"]:
        # Refactor touches the Codex file wherever the active mode keeps it.
        p = project_paths.resolve_paths(akar).codex_file
        if p.is_file():
            result.append((p, "codex"))
    return result


def _refactor_snippets(teks, pola):
    result = []
    for nomor, line in enumerate(teks.splitlines(), 1):
        if pola.search(line):
            result.append({"line": nomor, "text": line.strip()[:REFACTOR_MAX_TEXT]})
            if len(result) >= REFACTOR_MAX_SNIPPETS:
                break
    return result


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
    for p, kind in _refactor_files(akar, args):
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


def _ganti_json(value, pola, baru):
    """Replace matches inside JSON string values only, never keys or syntax."""
    if isinstance(value, str):
        return pola.sub(lambda m: baru, value), len(pola.findall(value))
    if isinstance(value, list):
        result, total = [], 0
        for item in value:
            baru_item, jumlah = _ganti_json(item, pola, baru)
            result.append(baru_item)
            total += jumlah
        return result, total
    if isinstance(value, dict):
        result, total = {}, 0
        for key, item in value.items():
            baru_item, jumlah = _ganti_json(item, pola, baru)
            result[key] = baru_item
            total += jumlah
        return result, total
    return value, 0


def _refactor_rencana(akar, args):
    """Read every affected file and prepare its replacement without writing."""
    pola = _refactor_pola(args["old"], args["case_sensitive"])
    rencana = []
    for p, kind in _refactor_files(akar, args):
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
                result = json.dumps(baru, indent=2, ensure_ascii=False) + "\n"
                rencana.append((p, kind, teks, result, jumlah))
            continue
        result, jumlah = pola.subn(lambda m: args["new"], teks)
        if jumlah:
            rencana.append((p, kind, teks, result, jumlah))
    return pola, rencana


def _refactor_apply(akar, payload):
    args = _refactor_args(payload)
    with _write_lock(akar):
        pola, rencana = _refactor_rencana(akar, args)
        if not rencana:
            raise GalatAPI(400, "refactor_kosong")
        stamp = _snapshot_stamp()
        dasar_refactor = project_paths.resolve_paths(akar).history_dir / "refactor"
        folder = dasar_refactor / stamp
        urutan = 2
        while folder.exists():
            folder = dasar_refactor / (stamp + "-%d" % urutan)
            urutan += 1
        # Every backup is written and verified before any file is changed.
        backups = []
        for p, kind, lama, baru, jumlah in rencana:
            tujuan = folder / p.relative_to(akar)
            publishing.write_atomic(tujuan, lama)
            if tujuan.read_text(encoding="utf-8") != lama:
                raise RuntimeError("Cadangan refactor gagal diverifikasi: %s" % tujuan)
            backups.append(tujuan.relative_to(akar).as_posix())
        total = 0
        files = []
        for p, kind, lama, baru, jumlah in rencana:
            publishing.write_atomic(p, baru)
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
    characters = [c for c in codex if c.get("type") == "character"]
    chapters = _chapters(akar)
    content = []
    for c in chapters:
        try:
            content.append((akar / "chapters" / c["filename"]).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            content.append("")
    result = []
    for c in characters:
        terms = []
        for name in [c["name"]] + list(c.get("aliases") or []):
            name = str(name or "").strip()
            if name and name.lower() not in [x.lower() for x in terms]:
                terms.append(name)
        pola = [_refactor_pola(name, False) for name in terms]
        counts = [sum(len(p.findall(teks)) for p in pola) for teks in content]
        max_gap = run = 0
        for n in counts:
            if n == 0:
                run += 1
                max_gap = max(max_gap, run)
            else:
                run = 0
        result.append({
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
        "characters": result,
    }


def _continuity_call(fn, akar, payload):
    """Run one continuity engine call with the Web UI's config and codex.

    The engine lives in `writer.py` so the CLI (`novel continuity N`) and this
    endpoint share chapter resolution, context assembly, the prompt, and quote
    verification. The Web UI keeps its derived codex (from `bible/`) when the
    project stores none.
    """
    data = _novel_raw(akar)
    cfg = publishing.merge(publishing.PROJECT_DEFAULTS, data)
    codex, _ = _effective_codex(akar, data)
    try:
        return fn(akar, payload.get("chapter"), model=payload.get("model") or "",
                  cfg=cfg, codex=codex)
    except writer.ContinuityError as e:
        raise GalatAPI(e.status, e.code, message=e.message) from e


def _continuity_estimate(akar, payload):
    return _continuity_call(writer.continuity_estimate, akar, payload)


def _continuity_check(akar, payload):
    return _continuity_call(writer.continuity_check, akar, payload)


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
            raise GalatAPI(400, "pilihan_tidak_valid")
        start, end = idx, idx + len(selected)
    before, selected, after = _context_window(text, start, end)
    data = _novel_raw(akar)
    codex, _ = _effective_codex(akar, data)
    codex_ctx = writer.extract_codex_context(codex, text, start, end)
    voice, _ = _effective_voice(akar, data)
    instruksi = MODE_INSTRUKSI[mode] or str(payload.get("instruction") or "").strip()
    if mode == "custom" and not instruksi:
        raise GalatAPI(400, "instruksi_kosong")
    scene_card = ""
    if mode == "expand":
        from_card = str(payload.get("scenes") or "").strip()
        if from_card:
            scene_card = from_card[:AI_MAX_PROMPT_CHARS]
        else:
            scene_p = akar / "scenes" / (cid + ".md")
            if scene_p.is_file():
                scene_card = scene_p.read_text(encoding="utf-8")[:8000]
            else:
                raise GalatAPI(404, "adegan_kosong",
                               cid=cid, nomor=int(cid.split("-")[1]))
    parts = []
    if voice.strip():
        parts.append("VOICE & STYLE GUIDE:\n" + voice.strip())
    blok_codex = writer.format_codex_context(codex_ctx)
    if blok_codex:
        parts.append(blok_codex)
    if scene_card:
        parts.append("KARTU ADEGAN:\n" + scene_card)
    if mode == "expand":
        parts.append("KERANGKA DI EDITOR:\n" + selected)
        parts.append("KONTEKS SEBELUM:\n" + before)
        parts.append("KONTEKS SESUDAH:\n" + after)
    else:
        parts.append("KONTEKS SEBELUM:\n" + before)
        parts.append("PILIHAN YANG DIUBAH:\n" + selected)
        parts.append("KONTEKS SESUDAH:\n" + after)
    parts.append("INSTRUKSI:\n" + instruksi)
    parts.append("Balas HANYA teks pengganti.")
    prompt = "\n\n".join(parts)[:AI_MAX_PROMPT_CHARS]
    konf = writer.konfigurasi(akar, include_project=False)
    if not konf["key"]:
        raise GalatAPI(400, "kunci_llm")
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
        raise GalatAPI(400, "format_tidak_valid")
    if fmt == "md" and scope not in ("chapter", "book"):
        raise GalatAPI(400, "scope_tidak_valid")
    # A single-chapter Markdown copy is a plain file write; every other format
    # (and the merged manuscript) goes through pandoc-backed `novel build`.
    butuh_pandoc = fmt != "md" or scope == "book"
    if butuh_pandoc and not shutil.which("pandoc"):
        raise GalatAPI(400, "pandoc_tidak_ada")
    if font and fmt in ("pdf", "a5"):
        _write_novel(akar, {"pdf_font": font})
    logs = []
    files = []
    cfg = publishing.load_config(akar)
    out = akar / cfg.get("output", "output")
    name = cfg.get("basename", "buku")
    if fmt == "md":
        out.mkdir(parents=True, exist_ok=True)
        if scope == "chapter":
            cid, p = _chapter_path(akar, payload.get("chapter"), must_exist=True)
            dest = out / ("%s-%s.md" % (name, cid))
            publishing.write_atomic(dest, p.read_text(encoding="utf-8"))
            files.append(dest)
        else:
            kode, keluar, galat = novel.run(["--dir", str(akar), "build"])
            logs.append(keluar + galat)
            if kode != 0:
                raise GalatAPI(500, "build_gagal", message=(keluar + galat).strip()[:2000])
            files.append(out / (name + ".md"))
    elif fmt in ("docx", "epub", "html"):
        kode, keluar, galat = novel.run(["--dir", str(akar), "build"])
        logs.append(keluar + galat)
        if kode != 0:
            raise GalatAPI(500, "build_gagal", message=(keluar + galat).strip()[:2000])
        if fmt == "docx":
            files.append(out / (name + ".docx"))
        elif fmt == "epub":
            files.append(out / (name + ".epub"))
        else:
            md = out / (name + ".md")
            html = out / (name + ".html")
            try:
                result = subprocess.run(
                    ["pandoc", str(md), "-o", str(html), "--standalone",
                     "--metadata", "title=" + cfg.get("title", ""),
                     "--metadata", "author=" + cfg.get("author", ""),
                     "--metadata", "lang=" + cfg.get("language", "id")],
                    capture_output=True, text=True,
                    timeout=publishing.PANDOC_TIMEOUT)
            except subprocess.TimeoutExpired:
                raise GalatAPI(504, "html_gagal",
                               message=messages.t("pub.pandoc_timeout"))
            if result.returncode != 0:
                raise GalatAPI(500, "html_gagal", message=(result.stderr or "").strip()[:2000])
            files.append(html)
    elif fmt == "pdf":
        kode, keluar, galat = novel.run(["--dir", str(akar), "pdf"])
        logs.append(keluar + galat)
        if kode != 0:
            raise GalatAPI(500, "pdf_gagal", message=(keluar + galat).strip()[:2000])
        files.append(out / (name + "-cetak.pdf"))
    else:
        kode, keluar, galat = novel.run(["--dir", str(akar), "serial", str(chapter),
                                         "--format", "pdf", "--force"])
        logs.append(keluar + galat)
        if kode != 0:
            raise GalatAPI(500, "a5_gagal", message=(keluar + galat).strip()[:2000])
        profil = str(payload.get("profile") or "karyakarsa")
        files.append(akar / "output" / "serial" / profil / ("bab-%02d.pdf" % chapter))
    if validate and fmt == "epub":
        kode, keluar, galat = novel.run(["--dir", str(akar), "validate"])
        logs.append(keluar + galat)
    result = []
    for f in files:
        if f.is_file():
            result.append({"path": f.relative_to(akar).as_posix(),
                          "size": f.stat().st_size})
    return {"ok": True, "format": fmt, "files": result,
            "log": "\n".join(logs).strip()[:8000]}


def _detect(akar, payload):
    teks = str(payload.get("text") or "").strip()
    if not teks:
        cid, p = _chapter_path(akar, payload.get("chapter"), must_exist=True)
        teks = p.read_text(encoding="utf-8")
    if not teks.strip():
        raise GalatAPI(400, "teks_kosong")
    cfg = publishing.load_config(akar)
    kode_bahasa = str(cfg.get("language", "id")).split("-")[0].lower()
    if kode_bahasa not in detect.SUPPORTED_LANGUAGES:
        raise GalatAPI(400, "bahasa_tidak_didukung", bahasa=kode_bahasa)
    key = os.environ.get("PANGRAM_API_KEY", "").strip()
    if not key:
        key = _baca_env_server().get("PANGRAM_API_KEY", "").strip()
    if not key:
        raise GalatAPI(400, "kunci_pangram")
    os.environ["PANGRAM_API_KEY"] = key
    model = cfg.get("pangram_model", "pangram-4")
    try:
        result = detect.task(teks, model, None, 120)
    except SystemExit as e:
        raise GalatAPI(502, "pangram_gagal", message=str(e))
    return {"ok": True, "model": model, "result": result}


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
    line = [l for l in str(text).splitlines() if not BIBLE_META_RE.match(l.strip())
             and not l.strip().startswith("#")]
    text = _bible_plain(" ".join(line))
    if not text:
        return ""
    potong = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)
    kalimat = (potong[0] if len(potong[0]) >= 24 or len(potong) == 1
               else potong[0] + " " + potong[1])
    return kalimat[:limit].strip()

def _bible_name_and_role(text, p):
    title = ""
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            break
    if not title:
        title = p.stem.replace("-", " ").replace("_", " ").title()
    if " — " in title:
        name, peran = title.split(" — ", 1)
    elif re.search(r"\s+[—–-]\s+", title):
        name, peran = re.split(r"\s+[—–-]\s+", title, maxsplit=1)
    else:
        name, peran = title, ""
    return name.strip(), peran.strip()

def _bible_info_line(text, key):
    for line in text.splitlines():
        item = line.strip()
        if item.startswith("- ") and item[2:].lower().startswith(key.lower()):
            return item[2:].split(":", 1)[-1].strip()
    return ""

def _bible_aliases(text, name):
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
            if kandidat.lower() == name.lower() or kandidat in alias:
                continue
            alias.append(kandidat)
    return alias

def _bible_sections(text, level):
    """Split Markdown by a heading level, yielding (heading, body) pairs."""
    pola = re.compile(r"^#{%d} (.+)$" % level)
    result, title, lines = [], None, []
    for line in text.splitlines():
        m = pola.match(line)
        if m:
            if title is not None:
                result.append((title, "\n".join(lines)))
            title, lines = m.group(1).strip(), []
        elif title is not None:
            lines.append(line)
    if title is not None:
        result.append((title, "\n".join(lines)))
    return result

def _bible_person_summary(body):
    for key, label in (("peran", "Peran"), ("usia", "Usia"),
                       ("pekerjaan", "Pekerjaan")):
        value = _bible_info_line(body, key)
        if value and not value.lower().startswith("nama") and not BIBLE_PLACEHOLDER_RE.search(value):
            return "%s: %s" % (label, _bible_plain(value))
    for line in body.splitlines():
        item = line.strip()
        if item.startswith("- ") and not BIBLE_META_RE.search(item):
            return _bible_first_sentence(item[2:])
    return _bible_first_sentence(body)

def _bible_character_entries(text, p, src):
    name, peran = _bible_name_and_role(text, p)
    entries = []
    sections = _bible_sections(text, 2)
    orang = [(j, b) for j, b in sections if BIBLE_PERSON_HEAD_RE.match(j)]
    if orang:
        # One file may hold several minor characters, e.g. "## Pak Darto".
        for title, body in orang:
            entries.append({"name": title, "type": "character",
                            "summary": _bible_person_summary(body),
                            "aliases": []})
        return entries
    ringkas = ""
    info = next((b for j, b in sections if "info dasar" in j.lower()), "")
    if info:
        parts = []
        for key in ("usia / pekerjaan / tempat tinggal", "pekerjaan", "usia"):
            value = _bible_info_line(info, key)
            if value:
                parts.append(_bible_plain(value))
        ringkas = " · ".join(parts)
    if peran:
        ringkas = ("%s — %s" % (peran, ringkas)) if ringkas else peran
    if not ringkas:
        for title, body in sections:
            if title and "cara bicara" not in title.lower():
                ringkas = _bible_first_sentence(body)
                break
    semua = [name.lower()]
    lengkap = _bible_info_line(text, "nama lengkap")
    if lengkap:
        semua.append(lengkap.lower())
    alias = [a for a in _bible_aliases(text, name) if a.lower() not in semua]
    entries.append({"name": name, "type": "character", "summary": ringkas,
                    "aliases": alias})
    return entries

def _bible_location_entries(text, p):
    name, peran = _bible_name_and_role(text, p)
    ringkas = ""
    for title, body in _bible_sections(text, 2):
        if re.search(r"catatan|penulis", title, re.I):
            continue
        for line in body.splitlines():
            item = line.strip()
            if not item.startswith("- ") or BIBLE_META_RE.search(item):
                continue
            # Skip labels that merely repeat the heading, e.g. "- Nama: ...".
            key = item[2:].split(":", 1)[0].strip().lower()
            if key in ("nama", "nama lengkap"):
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
    return [{"name": name, "type": "location", "summary": ringkas, "aliases": []}]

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
            name = m.group(1).strip()
            ringkas = body.replace(m.group(0), name).strip()
        else:
            name = re.sub(r"\s*\(bukan.*$", "", body).split(" — ")[0].strip()
            name = name.strip('"“”').split(":")[0].strip()
            ringkas = body
        if not name or len(name) > 60:
            continue
        entries.append({"name": name, "type": "lore",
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

    def files(folder):
        base = bible / folder
        if not base.is_dir():
            return []
        return [p for p in sorted(base.rglob("*.md"))
                if p.is_file() and p.name.lower() not in BIBLE_SKIP_FILES
                and not p.name.startswith("_")]

    for p in files("characters"):
        entries.extend(_bible_character_entries(_bible_read(p), p, "characters"))
    for p in files("world"):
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
    card = str(data.get("voice_card") or "").strip()
    if card:
        kandidat = (akar / card)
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


def _tree(akar):
    result = {}
    for name, pola in KELOMPOK:
        folder = akar / name
        files = []
        if folder.exists():
            for p in sorted(folder.glob(pola)):
                if not p.is_file():
                    continue
                jenis = p.suffix.lower()
                words = 0
                if jenis in JENIS_TEKS and p.stat().st_size <= BATAS_BACA:
                    try:
                        words = len(p.read_text(encoding="utf-8").split())
                    except (OSError, UnicodeDecodeError):
                        words = 0
                rel = p.relative_to(folder).as_posix()
                files.append({"path": p.relative_to(akar).as_posix(),
                               "nama": p.name, "rel": rel, "jenis": jenis.lstrip("."),
                               "teks": jenis in JENIS_TEKS, "kata": words})
        result[name] = files
    # Config files at the project root or in `.ncw/`, depending on mode.
    jalur = project_paths.resolve_paths(akar)
    kandidat = [jalur.project_file, jalur.codex_file, jalur.publishing_file,
                akar / "allowlist.txt"]
    terlihat = set()
    for p in kandidat:
        if not p.exists() or p in terlihat:
            continue
        terlihat.add(p)
        rel = p.relative_to(akar).as_posix()
        result.setdefault("akar", []).append({
            "path": rel, "nama": p.name, "rel": rel,
            "jenis": "json" if p.suffix == ".json" else "txt",
            "teks": True, "kata": 0})
    return result


def _jalankan(akar, argumen):
    """Run a CLI command serially; return code + output."""
    with EKSEKUSI:
        kode, keluar, galat = novel.run(["--dir", str(akar), *argumen])
    return {"kode": kode, "keluaran": (keluar + galat).strip()}


def _path_snapshot_dari_keluaran(akar, keluaran):
    """Extract the snapshot directory path from ``novel snapshot`` output."""
    akar = Path(akar).resolve()
    revisions = (akar / "revisions").resolve()
    for line in reversed(keluaran.splitlines()):
        m = re.match(r"^Snapshot:\s*(.+)$", line.strip())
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
    """Run a snapshot and verify its integrity; failure = abort the operation."""
    arg = ["snapshot"] + (["--label", label] if label else [])
    snap = _jalankan(akar, arg)
    if snap.get("kode") != 0:
        detail = snap.get("keluaran") or "perintah snapshot gagal"
        raise GalatAPI(500, "snapshot_gagal", detail=detail)
    keluaran = snap.get("keluaran") or ""
    dest = _path_snapshot_dari_keluaran(akar, keluaran)
    if dest is None or not dest.is_dir():
        raise GalatAPI(500, "snapshot_tidak_valid", varian="folder")
    try:
        novel.verifikasi_snapshot(akar, dest)
    except Exception as e:
        raise GalatAPI(500, "snapshot_tidak_valid", varian="verifikasi", galat=e) from e
    return snap


def _host_kanonik(name):
    """Canonicalize a host name: lowercase, IPv6 ``[::1]`` -> ``::1``."""
    n = (name or "").strip().lower()
    if n.startswith("[") and n.endswith("]"):
        n = n[1:-1]
    return n


def _origin_kanonik(skema, host, port):
    """Canonical ``(scheme, host, port)`` or None when invalid."""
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
    """Build the allowed origin set (scheme, host, port).

    ``port`` is the ACTUAL bound port (not 0). ``skema`` defaults to ``http``;
    ``skema_tambahan`` (e.g. ``{"https"}``) is for an HTTPS reverse proxy — it
    must be explicit, never guessed from a proxy header.
    """
    schemes = {(skema or "http").lower()}
    for s in (skema_tambahan or []):
        s = (s or "").lower()
        if s in ("http", "https"):
            schemes.add(s)
    result = set()
    for host in host_diizinkan:
        for s in schemes:
            o = _origin_kanonik(s, host, port)
            if o:
                result.add(o)
    return result


def make_handler(ctx, token="", host_diizinkan=None, origin_diizinkan=None):
    host_diizinkan = set(host_diizinkan or {"127.0.0.1", "localhost", "::1"})
    origin_diizinkan = set(origin_diizinkan or ())

    class Handler(BaseHTTPRequestHandler):
        server_version = "NovelWeb/1.0"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # terse, no query string
            sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

        def handle_one_request(self):
            """A client dropping the connection is not an error; close without a traceback."""
            try:
                super().handle_one_request()
            except GALAT_KONEKSI:
                self.close_connection = True

        # ------------------------------------------------------------ HTTP utils
        def _send(self, status, content, tipe="application/json; charset=utf-8", tambahan=None):
            badan = content if isinstance(content, bytes) else content.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", tipe)
            self.send_header("Content-Length", str(len(badan)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", _csp_header())
            self.send_header("X-Frame-Options", "SAMEORIGIN")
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
            self._send(status, json.dumps(obj, ensure_ascii=False, indent=2))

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
                    name = item.pop("event", None) if isinstance(item, dict) else None
                    badan = ""
                    if name:
                        badan += "event: " + str(name) + "\n"
                    badan += "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"
                    self.wfile.write(badan.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _galat(self, exc):
            self._json(exc.status, {"error": {"kode": exc.kode, "pesan": exc.message}})

        def _internal(self, exc):
            # The detail goes to the operator's stderr, never to the browser:
            # a traceback can carry absolute paths.
            sys.stderr.write("internal error: %r\n" % (exc,))
            self._json(500, {"error": {"kode": "internal",
                                       "pesan": messages.t("ui.err.internal")}})

        # ------------------------------------------------------------ guards
        def _check_host(self):
            host = (self.headers.get("Host") or "").strip()
            if not host:
                raise GalatAPI(400, "host_kosong")
            # Split host and port safely, including IPv6 [::1]:8080.
            if host.startswith("["):
                akhir = host.find("]")
                name = _host_kanonik(host[:akhir + 1]) if akhir != -1 else _host_kanonik(host)
            else:
                name = _host_kanonik(host.split(":", 1)[0])
            if name not in host_diizinkan:
                raise GalatAPI(421, "host_tidak_dikenal", nama=name)

        def _check_token(self):
            if not token:
                return
            kepala = self.headers.get("Authorization") or ""
            dikirim = kepala[7:].strip() if kepala.lower().startswith("bearer ") else ""
            if not hmac.compare_digest(dikirim, token):
                raise GalatAPI(401, "token_salah")

        def _check_origin(self):
            """Reject write requests from another origin (CSRF / hostile tab).

            Rules:
            - No Origin header: allowed (local non-browser clients: CLI/curl).
              Browsers ALWAYS send Origin on cross-origin requests, so the CSRF
              hole stays closed.
            - Origin ``null`` (sandbox/file/data): rejected explicitly.
            - Origin is compared IN FULL (scheme, host, port) against the
              server origin. The scheme is NOT taken from the Origin header; the
              configured scheme is used (default http, or an explicit extra for
              HTTPS).
            - Malformed (username/password, empty host, invalid port, scheme
              other than http/https) is rejected.
            """
            asal = self.headers.get("Origin")
            if asal is None or asal.strip() == "":
                return  # local non-browser client compatibility
            if asal.strip().lower() == "null":
                raise GalatAPI(403, "asal_null")
            try:
                u = urlsplit(asal)
                if u.username is not None or u.password is not None:
                    raise GalatAPI(403, "asal_ditolak", varian="kredensial")
                # A valid origin is ONLY scheme://host:port — no path/query/fragment.
                if u.path not in ("", "/") or u.query or u.fragment:
                    raise GalatAPI(403, "asal_ditolak", varian="path")
                port = u.port  # raises ValueError when the port is invalid
            except ValueError:
                raise GalatAPI(403, "asal_ditolak", varian="format")
            kanon = _origin_kanonik(u.scheme, u.hostname, port)
            if kanon is None or kanon not in origin_diizinkan:
                raise GalatAPI(403, "asal_ditolak", varian="izin")

        def _badan(self):
            try:
                panjang = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise GalatAPI(400, "panjang_tidak_valid")
            if panjang > MAX_WRITE:
                raise GalatAPI(413, "terlalu_besar", varian="badan")
            mentah = self.rfile.read(panjang) if panjang else b"{}"
            try:
                return json.loads(mentah.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise GalatAPI(400, "json_rusak")

        # ------------------------------------------------------------ routing
        def do_HEAD(self):
            # BaseHTTPRequestHandler answers 501 for methods without `do_HEAD`,
            # before any routing: link checkers, `curl -I`, and some crawlers
            # see a 501 while GET returns 200. Answering through do_GET and
            # dropping the body yields identical headers.
            self._tanpa_badan = True
            self.do_GET()

        def do_GET(self):
            self.akar = ctx["akar"]
            try:
                self._check_host()
                url = urlparse(self.path)
                jalur = url.path
                q = parse_qs(url.query)

                if jalur in ("/", "/index.html"):
                    return self._aset("index.html")
                if jalur.startswith("/assets/"):
                    return self._aset(jalur[len("/assets/"):])
                if jalur.startswith("/api/"):
                    self._check_token()
                    return self._api(jalur, q)
                raise GalatAPI(404, "tidak_ada", varian="jalur", jalur=jalur)
            except GalatAPI as e:
                self._galat(e)
            except Exception as e:  # last resort: never kill the handler thread
                self._internal(e)

        def _aset(self, name):
            name = unquote(name)
            if "\x00" in name:
                raise GalatAPI(400, "path_kosong")
            calon = (ASET / name).resolve()
            if not calon.is_relative_to(ASET) or not calon.is_file():
                raise GalatAPI(404, "aset_tidak_ada", nama=name)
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
            self._send(200, calon.read_bytes(), tipe)

        def _satu(self, q, name, default=""):
            value = q.get(name, [default])
            return value[0] if value else default

        def _api(self, jalur, q):
            if jalur == "/api/project":
                return self._get_project()
            if jalur == "/api/bootstrap":
                return self._get_bootstrap()
            if jalur.startswith("/api/chapters/"):
                return self._get_chapter(jalur)
            if jalur == "/api/bible":
                return self._get_bible()
            if jalur == "/api/tree":
                return self._get_tree()
            if jalur == "/api/unduh":
                return self._get_download(q)
            if jalur == "/api/file":
                return self._get_file(q)
            if jalur == "/api/context":
                return self._get_context(q)
            if jalur == "/api/retrieve":
                return self._get_retrieve(q)
            if jalur == "/api/emotion":
                return self._get_emotion()
            if jalur == "/api/voice":
                return self._get_voice(q)
            if jalur == "/api/timeline":
                return self._get_timeline(q)
            if jalur == "/api/scene":
                return self._get_scene(q)
            if jalur == "/api/dialogue":
                return self._get_dialogue(q)
            if jalur == "/api/arc":
                return self._get_arc()
            if jalur == "/api/story":
                return self._get_story()
            if jalur == "/api/dashboard":
                return self._get_dashboard()
            if jalur == "/api/onboarding":
                return self._get_onboarding()
            if jalur == "/api/notes":
                return self._get_notes()
            if jalur == "/api/analytics/presence":
                return self._get_presence()
            if jalur == "/api/check":
                return self._get_check()
            if jalur == "/api/preview":
                return self._get_preview(q)
            if jalur == "/api/history":
                return self._get_history(q)
            if jalur == "/api/settings":
                return self._get_settings()
            if jalur == "/api/pdf/engine":
                return self._get_pdf_engine()
            if jalur == "/api/projects":
                return self._get_projects()
            if jalur == "/api/jobs":
                return self._get_jobs()
            if jalur.startswith("/api/jobs/"):
                return self._get_job(jalur)

            raise GalatAPI(404, "tidak_ada", varian="endpoint", jalur=jalur)

        def _get_project(self):
            return self._json(200, _project(self.akar))

        def _get_bootstrap(self):
            return self._json(200, _bootstrap(self.akar))

        def _get_chapter(self, jalur):
            cid, p = _chapter_path(self.akar, jalur.rsplit("/", 1)[-1])
            content, hash_, mtime = publishing.read_file(p)
            return self._json(200, {
                "id": cid,
                "title": _chapter_title(content or "", p),
                "isi": content or "",
                "hash": hash_,
                "mtime": mtime,
                "words": len((content or "").split()),
                "scenes": _scenes_for(self.akar, cid)["scenes"],
            })

        def _get_bible(self):
            return self._json(200, _bible_cards(self.akar))

        def _get_tree(self):
            return self._json(200, {"akar": str(self.akar), "pohon": _tree(self.akar)})

        def _get_download(self, q):
            p = _check_download(self.akar, self._satu(q, "path"))
            lampiran = self._satu(q, "unduh") == "1"
            disposisi = "attachment" if lampiran else "inline"
            tipe = DOWNLOAD_MIME.get(p.suffix.lower(), "application/octet-stream")
            return self._send(200, p.read_bytes(), tipe, {
                "Content-Disposition": f'{disposisi}; filename="{p.name}"'})

        def _get_file(self, q):
            rel = self._satu(q, "path")
            p = _check_read(self.akar, rel)
            if p.suffix.lower() not in JENIS_TEKS:
                raise GalatAPI(415, "biner", nama=p.name)
            if p.stat().st_size > BATAS_BACA:
                raise GalatAPI(413, "terlalu_besar", varian="berkas")
            content, hash_, mtime = publishing.read_file(p)
            self._json(200, {
                "path": p.relative_to(self.akar).as_posix(),
                "isi": content,
                "hash": hash_,
                "mtime": mtime,
                "kata": len(content.split()),
                "baris": content.count("\n") + (1 if content else 0),
            })

        def _get_context(self, q):
            bab = self._satu(q, "bab")
            if not bab.isdigit() or not (1 <= int(bab) <= 999):
                raise GalatAPI(400, "bab_tidak_valid", varian="param")
            maks = self._satu(q, "maks_kata", "1200")
            if not maks.isdigit() or not (200 <= int(maks) <= 8000):
                raise GalatAPI(400, "maks_tidak_valid")
            return self._json(200, _jalankan(self.akar, ["context", bab, "--cetak", "--maks-kata", maks]))

        def _get_retrieve(self, q):
            chapter_rc = str((q.get("chapter") or [""])[0]) or None
            if not chapter_rc or not chapter_rc.isdigit():
                raise GalatAPI(400, "bab_tidak_valid", varian="param")
            budget = str((q.get("budget") or [""])[0]) or str(context_module.DEFAULT_BUDGET)
            if not budget.isdigit():
                raise GalatAPI(400, "anggaran_tidak_valid")
            data_rc = _novel_raw(self.akar)
            cfg_rc = publishing.merge(publishing.PROJECT_DEFAULTS, data_rc)
            return self._json(200, context_module.build(
                self.akar, cfg_rc, "bab-%02d" % int(chapter_rc), int(budget)))

        def _get_emotion(self):
            data_em = _novel_raw(self.akar)
            cfg_em = publishing.merge(publishing.PROJECT_DEFAULTS, data_em)
            return self._json(200, emotion_module.analyse(self.akar, cfg_em))

        def _get_voice(self, q):
            chapter_vc = str((q.get("chapter") or [""])[0]) or None
            profile = voice_module.load_profile(self.akar)
            if not profile:
                return self._json(200, {"schema": voice_module.SCHEMA,
                                        "profile": None, "chapters": []})
            data_vc = _novel_raw(self.akar)
            cfg_vc = publishing.merge(publishing.PROJECT_DEFAULTS, data_vc)
            folder = self.akar / cfg_vc.get("chapters", "chapters")
            paths = sorted(folder.glob("bab-*.md")) if folder.is_dir() else []
            if chapter_vc:
                paths = [p for p in paths if p.stem == chapter_vc]
            out = []
            for p in paths:
                try:
                    text = p.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                drift, items = voice_module.compare(profile, text, p.stem)
                out.append({"chapter": p.stem, "drift": drift, "findings": items})
            return self._json(200, {"schema": voice_module.SCHEMA,
                                    "profile": profile, "chapters": out})

        def _get_timeline(self, q):
            chapter_tl = str((q.get("chapter") or [""])[0]) or None
            data_tl = _novel_raw(self.akar)
            cfg_tl = publishing.merge(publishing.PROJECT_DEFAULTS, data_tl)
            return self._json(200, timeline_module.analyse(self.akar, cfg_tl, chapter_tl))

        def _get_scene(self, q):
            chapter_name = str((q.get("chapter") or [""])[0]) or None
            data_sc = _novel_raw(self.akar)
            cfg_sc = publishing.merge(publishing.PROJECT_DEFAULTS, data_sc)
            return self._json(200, scene.analyse(self.akar, cfg_sc, chapter_name))

        def _get_dialogue(self, q):
            bab = str((q.get("chapter") or [""])[0]) or None
            data_dlg = _novel_raw(self.akar)
            cfg_dlg = publishing.merge(publishing.PROJECT_DEFAULTS, data_dlg)
            return self._json(200, dialogue_module.analyse(self.akar, cfg_dlg, bab))

        def _get_arc(self):
            data_arc = _novel_raw(self.akar)
            cfg_arc = publishing.merge(publishing.PROJECT_DEFAULTS, data_arc)
            return self._json(200, arcs_module.summary(arcs_module.analyse(self.akar, cfg_arc)))

        def _get_story(self):
            data = _novel_raw(self.akar)
            cfg = publishing.merge(publishing.PROJECT_DEFAULTS, data)
            return self._json(200, story.story_index(self.akar, cfg))

        def _get_dashboard(self):
            data = _novel_raw(self.akar)
            cfg = publishing.merge(publishing.PROJECT_DEFAULTS, data)
            return self._json(200, dashboard_mod.build(self.akar, cfg))

        def _get_onboarding(self):
            return self._json(200, _onboarding_payload(self.akar))

        def _get_notes(self):
            return self._json(200, {"notes": _notes_for(self.akar)})

        def _get_presence(self):
            return self._json(200, _presence(self.akar))

        def _get_check(self):
            # Full check: notes now carry lines the panel can jump to, and
            # they no longer block, so --ringkas would hide them entirely.
            result = _jalankan(self.akar, ["check"])
            result["rinci"] = _parse_check(result["keluaran"])
            return self._json(200, result)

        def _get_preview(self, q):
            p = _check_read(self.akar, self._satu(q, "path"))
            if p.stat().st_size > BATAS_BACA:
                raise GalatAPI(413, "terlalu_besar", varian="berkas")
            data = _pratinjau(p.read_text(encoding="utf-8"))
            data["path"] = p.relative_to(self.akar).as_posix()
            return self._json(200, data)

        def _get_history(self, q):
            p = _check_write(self.akar, self._satu(q, "path"))
            version = self._satu(q, "versi")
            if version:
                if not re.fullmatch(r"[A-Za-z0-9._-]+\.md", version):
                    raise GalatAPI(400, "versi_tidak_valid")
                folder = _history_folder(self.akar, p).resolve()
                sumber = (folder / version).resolve()
                if not sumber.is_relative_to(folder) or not sumber.is_file():
                    raise GalatAPI(404, "versi_tidak_ada")
                return self._json(200, {"versi": version,
                                        "isi": sumber.read_text(encoding="utf-8")})
            return self._json(200, {"path": p.relative_to(self.akar).as_posix(),
                                    "versi": _list_history(self.akar, p)})

        def _get_settings(self):
            konf = writer.konfigurasi(self.akar, include_project=False)
            envs = _baca_env_server()
            pangram = (os.environ.get("PANGRAM_API_KEY")
                       or envs.get("PANGRAM_API_KEY") or "")
            return self._json(200, {
                "llm": {"base_url": konf["base"], "model": konf["model"],
                        "key_set": bool(konf["key"]),
                        "di_server": "LLM_API_KEY" in envs},
                "pangram": {"key_set": bool(pangram)},
            })

        def _get_pdf_engine(self):
            mesin = publishing.pdf_engine()
            return self._json(200, {"ada": bool(mesin), "mesin": mesin,
                                    "perintah": _perintah_mesin_pdf()})

        def _get_projects(self):
            return self._json(200, {
                "akar": str(self.akar),
                "proyek": [_project_info(p) for p in _list_projects(ctx["roots"])],
            })

        def _get_jobs(self):
            with JOBS_LOCK:
                jobs = [_ringkas_job(j, penuh=False) for j in JOBS.values()]
            jobs.sort(key=lambda x: x["id"], reverse=True)
            return self._json(200, {"jobs": jobs[:10]})

        def _get_job(self, jalur):
            jid = jalur.rsplit("/", 1)[-1]
            job = JOBS.get(jid)
            if not job:
                raise GalatAPI(404, "job_tidak_ada", jid=jid)
            return self._json(200, _ringkas_job(job, penuh=True))

        # ------------------------------------------------------------ writes
        def do_PUT(self):
            self.akar = ctx["akar"]
            try:
                self._check_host()
                self._check_token()
                self._check_origin()
                data = self._badan()
                jalur = urlparse(self.path).path
                if jalur == "/api/workspace":
                    # Portable UI state. A legacy project without `.ncw/` gets
                    # a 200 no-op so an old folder does not change mode just
                    # because the Web UI was opened.
                    with _write_lock(self.akar):
                        tersimpan = _workspace_save(self.akar, data.get("workspace", data))
                    return self._json(200, {
                        "workspace": tersimpan,
                        "ncw": project_paths.resolve_paths(self.akar).has_ncw,
                    })
                if jalur.startswith("/api/chapters/"):
                    cid, p = _chapter_path(self.akar, jalur.rsplit("/", 1)[-1])
                    content = data.get("isi")
                    if not isinstance(content, str):
                        raise GalatAPI(400, "isi_tidak_valid")
                    with _write_lock(self.akar):
                        lama, hash_lama, _ = publishing.read_file(p)
                        if str(data.get("if_match") or "") != hash_lama:
                            return self._json(409, {
                                "error": {"kode": "konflik",
                                          "pesan": messages.t("ui.konflik.bab")},
                                "sekarang": {"isi": lama or "", "hash": hash_lama},
                            })
                        if lama is not None and lama != content:
                            _snapshot_save(self.akar, cid, lama)
                        publishing.write_atomic(p, content)
                        _, hash_baru, mtime = publishing.read_file(p)
                    return self._json(200, {"id": cid, "hash": hash_baru, "mtime": mtime,
                                            "words": len(content.split()),
                                            "chars": len(content)})
                if jalur == "/api/codex":
                    with _write_lock(self.akar):
                        _write_novel(self.akar, data)
                    return self._json(200, _bootstrap(self.akar))
                rel = str(data.get("path") or "")
                content = data.get("isi")
                if not isinstance(content, str):
                    raise GalatAPI(400, "isi_tidak_valid")
                p = _check_write(self.akar, rel)
                with _write_lock(self.akar):
                    lama, hash_lama, _ = publishing.read_file(p)
                    if str(data.get("if_match") or "") != hash_lama:
                        return self._json(409, {
                            "error": {"kode": "konflik", "pesan": messages.t("ui.konflik.berkas")},
                            "sekarang": {"isi": lama or "", "hash": hash_lama},
                        })
                    if lama is not None and lama != content:
                        _save_history(self.akar, p, lama)
                    publishing.write_atomic(p, content)
                    _, hash_baru, mtime = publishing.read_file(p)
                self._json(200, {"path": p.relative_to(self.akar).as_posix(), "hash": hash_baru,
                                 "mtime": mtime, "kata": len(content.split()),
                                 "baris": content.count("\n") + (1 if content else 0)})
            except GalatAPI as e:
                self._galat(e)
            except Exception as e:
                self._internal(e)

        def do_POST(self):
            self.akar = ctx["akar"]
            try:
                self._check_host()
                self._check_token()
                self._check_origin()
                jalur = urlparse(self.path).path
                if jalur == "/api/chapters":
                    return self._post_chapters()
                if jalur == "/api/onboarding":
                    return self._post_onboarding()
                if jalur == "/api/snapshots":
                    return self._post_snapshots()
                if jalur == "/api/codex/import":
                    return self._post_codex_import()
                if jalur == "/api/snapshots/restore":
                    return self._post_snapshots_restore()
                if jalur == "/api/ai/transform":
                    return self._post_ai_transform()
                if jalur == "/api/publish":
                    return self._post_publish()
                if jalur == "/api/detect":
                    return self._post_detect()
                if jalur == "/api/continuity/estimate":
                    return self._post_continuity_estimate()
                if jalur == "/api/continuity/check":
                    return self._post_continuity_check()
                if jalur == "/api/refactor/preview":
                    return self._post_refactor_preview()
                if jalur == "/api/refactor/apply":
                    return self._post_refactor_apply()
                if jalur == "/api/open":
                    return self._post_open()
                if jalur == "/api/run":
                    return self._post_run()
                if jalur.startswith("/api/jobs/") and jalur.endswith("/cancel"):
                    return self._post_jobs_cancel(jalur)
                if jalur == "/api/settings/llm":
                    return self._post_settings_llm()
                if jalur == "/api/settings/test":
                    return self._post_settings_test()
                if jalur == "/api/promote":
                    return self._post_promote()
                if jalur == "/api/snapshot":
                    return self._post_snapshot()
                if jalur == "/api/history/restore":
                    return self._post_history_restore()
                raise GalatAPI(404, "tidak_ada", varian="endpoint", jalur=jalur)
            except GalatAPI as e:
                self._galat(e)
            except Exception as e:
                self._internal(e)

        def _post_chapters(self):
            data = self._badan()
            nomor = max([c["number"] for c in _chapters(self.akar)] or [0]) + 1
            if nomor > 999:
                raise GalatAPI(400, "bab_penuh")
            cid = "bab-%02d" % nomor
            p = self.akar / "chapters" / (cid + ".md")
            with _write_lock(self.akar):
                if p.exists():
                    raise GalatAPI(409, "bab_ada", cid=cid)
                content = "# Bab %d\n\n" % nomor
                publishing.write_atomic(p, content)
            return self._json(201, {"id": cid, "title": _chapter_title(content, p),
                                  "isi": content, "words": len(content.split())})

        def _post_onboarding(self):
            data = self._badan()
            with _write_lock(self.akar):
                state = _onboarding_apply(self.akar, data)
            return self._json(200, state)

        def _post_snapshots(self):
            data = self._badan()
            cid, p = _chapter_path(self.akar, data.get("chapter"), must_exist=True)
            with _write_lock(self.akar):
                content = data.get("text")
                if not isinstance(content, str):
                    content = p.read_text(encoding="utf-8")
                name = _snapshot_save(self.akar, cid, content)
            return self._json(201, {"name": name, "snapshots": _snapshot_list(self.akar)})

        def _post_codex_import(self):
            # Server-side derivation only: never trust client entries,
            # and never overwrite manual codex without `replace`.
            data = self._badan()
            with _write_lock(self.akar):
                old_data = _novel_raw(self.akar)
                derived = _bible_codex(self.akar)
                if not derived:
                    raise GalatAPI(404, "bible_kosong")
                if (_normalise_codex(old_data.get("codex") or [])
                        and data.get("replace") is not True):
                    return self._json(409, {"error": {
                        "kode": "codex_ada",
                        "pesan": messages.t("ui.codex.ada")}})
                updates = {"codex": derived}
                voice = _bible_voice(self.akar, old_data)
                if data.get("voice", True) and voice and not str(
                        old_data.get("voice_guide") or "").strip():
                    updates["voice_guide"] = voice
                _write_novel(self.akar, updates)
            return self._json(200, _bootstrap(self.akar))

        def _post_snapshots_restore(self):
            data = self._badan()
            name = str(data.get("name") or "")
            sumber_mode = str(data.get("source") or "ui")
            if sumber_mode == "legacy":
                cid = _chapter_id(data.get("chapter") or "")
                sumber = _legacy_snapshot_path(self.akar, cid, name)
            elif sumber_mode == "ui":
                m = SNAPSHOT_RE.match(name)
                if not m:
                    raise GalatAPI(400, "snapshot_tidak_valid", varian="nama")
                folder = _snapshot_dir(self.akar).resolve()
                sumber = (folder / name).resolve()
                if not sumber.is_relative_to(folder) or not sumber.is_file():
                    raise GalatAPI(404, "snapshot_tidak_ada")
                cid = m.group(1)
            else:
                raise GalatAPI(400, "snapshot_tidak_valid", varian="source")
            cid, p = _chapter_path(self.akar, cid, must_exist=True)
            with _write_lock(self.akar):
                lama, hash_lama, _ = publishing.read_file(p)
                if data.get("if_match") not in (None, "") and str(data["if_match"]) != hash_lama:
                    return self._json(409, {"error": {"kode": "konflik",
                        "pesan": messages.t("ui.konflik.bab")}})
                if lama is not None and lama != sumber.read_text(encoding="utf-8"):
                    _snapshot_save(self.akar, cid, lama)
                content = sumber.read_text(encoding="utf-8")
                publishing.write_atomic(p, content)
                _, hash_baru, mtime = publishing.read_file(p)
            return self._json(200, {"id": cid, "hash": hash_baru, "mtime": mtime,
                                    "isi": content, "words": len(content.split())})

        def _post_ai_transform(self):
            data = self._badan()
            # Configuration first, then the notice: answering "accept the
            # notice" only to then hear "no key" is two refusals for one fix.
            if not writer.konfigurasi(self.akar, include_project=False)["key"]:
                raise GalatAPI(400, "kunci_llm")
            # M4.4: the first call in a project is refused until the client
            # has recorded that the managed relay reads prompt plaintext.
            # Recorded in `.ncw/workspace.json` so it travels with the book.
            if not _workspace_raw(self.akar).get("ai_disclosure"):
                raise GalatAPI(400, "disclosure_ai")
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

        def _post_publish(self):
            with _write_lock_execution(self.akar):
                result = _publish(self.akar, self._badan())
            return self._json(200, result)

        def _post_detect(self):
            return self._json(200, _detect(self.akar, self._badan()))

        def _post_continuity_estimate(self):
            return self._json(200, _continuity_estimate(self.akar, self._badan()))

        def _post_continuity_check(self):
            return self._json(200, _continuity_check(self.akar, self._badan()))

        def _post_refactor_preview(self):
            return self._json(200, _refactor_preview(self.akar, self._badan()))

        def _post_refactor_apply(self):
            return self._json(200, _refactor_apply(self.akar, self._badan()))

        def _post_open(self):
            data = self._badan()
            tujuan = str(data.get("path") or "").strip()
            if not tujuan:
                raise GalatAPI(400, "path_kosong", varian="field")
            p = Path(tujuan).resolve()
            if p not in _list_projects(ctx["roots"]):
                raise GalatAPI(403, "di_luar_izin")
            ctx["akar"] = p
            return self._json(200, {"akar": str(p), "proyek": _project(p)})

        def _post_run(self):
            data = self._badan()
            cmd = str(data.get("cmd") or "")
            if not cmd:
                raise GalatAPI(400, "perintah_kosong")
            args = _validasi_argumen(cmd, data.get("args") or [])
            job = _start_job(self.akar, cmd, args)
            return self._json(202, {"id": job["id"], "status": job["status"]})

        def _post_jobs_cancel(self, jalur):
            jid = jalur.split("/")[3]
            job = JOBS.get(jid)
            if not job:
                raise GalatAPI(404, "job_tidak_ada", jid=jid)
            job["diminta_batal"] = True
            # Send a quick signal to the process group so cancellation
            # does not depend on output. The supervisor in _jalankan_job
            # still leads SIGTERM -> grace -> SIGKILL and reaping.
            proses = job.get("_proses")
            if proses is not None:
                try:
                    _sinyal_grup(proses, signal.SIGTERM)
                except OSError:
                    pass
            elif job.get("pid"):
                # Fallback: signal the PID without killing the server itself.
                pid = job["pid"]
                if pid and pid != os.getpid():
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except OSError:
                        pass
            return self._json(200, {"id": jid, "status": job["status"],
                                    "diminta_batal": True})

        def _post_settings_llm(self):
            data = self._badan()
            value = _baca_env_server()
            base = str(data.get("base_url") or "").strip().rstrip("/")
            model = str(data.get("model") or "").strip()
            key = str(data.get("api_key") or "").strip()
            if base and not re.match(r"^https?://[A-Za-z0-9_.:\-/]+$", base):
                raise GalatAPI(400, "base_tidak_valid")
            if model and not re.fullmatch(r"[A-Za-z0-9._:/-]{1,80}", model):
                raise GalatAPI(400, "model_tidak_valid")
            if key and len(key) < 8:
                raise GalatAPI(400, "kunci_terlalu_pendek")
            if base:
                value["LLM_BASE_URL"] = base
            if model:
                value["LLM_MODEL"] = model
            if key:
                value["LLM_API_KEY"] = key
            if data.get("hapus_key"):
                value.pop("LLM_API_KEY", None)
            _save_server_env(value)
            return self._json(200, {"ok": True,
                                    "key_set": bool(value.get("LLM_API_KEY")),
                                    "base_url": value.get("LLM_BASE_URL", writer.BASE_BAWAAN),
                                    "model": value.get("LLM_MODEL", writer.MODEL_BAWAAN)})

        def _post_settings_test(self):
            konf = writer.konfigurasi(self.akar, include_project=False)
            if not konf["key"]:
                raise GalatAPI(400, "kunci_kosong")
            try:
                model = writer.list_models(konf)
            except Exception as e:  # network/HTTP: report it, no 500
                message = writer._sensor(str(e)[:700], konf)
                return self._json(200, {"ok": False, "pesan": message,
                                        "base_url": konf["base"]})
            return self._json(200, {"ok": True, "jumlah": len(model),
                                    "contoh": model[:5], "base_url": konf["base"],
                                    "catatan": "" if model else
                                    messages.t("ui.model.tanpa_daftar")})

        def _post_promote(self):
            data = self._badan()
            bab = str(data.get("bab") or "").strip()
            if not bab.isdigit() or not (1 <= int(bab) <= 999):
                raise GalatAPI(400, "bab_tidak_valid", varian="nomor")
            chapter_number = int(bab)
            draft = self.akar / "drafts" / f"bab-{chapter_number:02d}.md"
            if not draft.exists():
                raise GalatAPI(404, "draf_tidak_ada", nomor=chapter_number)
            target = self.akar / "chapters" / f"bab-{chapter_number:02d}.md"
            with _write_lock_execution(self.akar):
                lama, hash_lama, _ = publishing.read_file(target)
                if str(data.get("if_match") or "") != hash_lama:
                    return self._json(409, {
                        "error": {"kode": "konflik",
                                  "pesan": messages.t("ui.konflik.bab")},
                        "sekarang": {"isi": lama or "", "hash": hash_lama},
                    })

                if_match_draft = str(data.get("if_match_draf") or "").strip()
                paksa = bool(data.get("paksa"))
                try:
                    cfg = novel.load(str(self.akar))
                    check = novel.check_draft(cfg, draft, chapter_number=chapter_number)
                except (RuntimeError, SystemExit) as e:
                    raise GalatAPI(422, "draf_tidak_terbaca", message=str(e)) from e

                if if_match_draft and if_match_draft != check["hash"]:
                    return self._json(409, {
                        "error": {"kode": "draf_berubah",
                                  "pesan": messages.t("ui.konflik.draf_dimuat")},
                        "sekarang": {"isi": check["isi"], "hash": check["hash"]},
                    })

                tinjau = list(check["tinjau"])
                if check["dialog_pendek"]:
                    tinjau.append("dialog pendek (bukan kegagalan)")
                ringkasan_validasi = {
                    "ok": check["ok"],
                    "masalah": check["masalah"],
                    "tinjau": tinjau,
                }

                if not check["ok"] and not paksa:
                    contoh = "; ".join(check["masalah"][:3])
                    return self._json(422, {
                        "error": {
                            "kode": "validasi_gagal",
                            "pesan": (f"Draf memiliki {len(check['masalah'])} masalah check "
                                      f"({contoh}). Perbaiki draf sebelum promote."),
                        },
                        "validasi": ringkasan_validasi,
                    })

                _, hash_draf_kini, _ = publishing.read_file(draft)
                if hash_draf_kini != check["hash"]:
                    return self._json(409, {
                        "error": {"kode": "draf_berubah",
                                  "pesan": messages.t("ui.konflik.draf_validasi")},
                    })

                content = check["isi"]
                # The snapshot runs INSIDE the same lock; because the
                # project lock is reentrant per thread, the snapshot ->
                # CLI -> _jalankan call does not deadlock.
                snap = _wajib_snapshot(self.akar, "sebelum-promote")

                _, hash_draf_akhir, _ = publishing.read_file(draft)
                if hash_draf_akhir != check["hash"]:
                    return self._json(409, {
                        "error": {"kode": "draf_berubah",
                                  "pesan": messages.t("ui.konflik.draf_pasca_validasi")},
                    })
                _, hash_target_akhir, _ = publishing.read_file(target)
                if hash_target_akhir != hash_lama:
                    return self._json(409, {
                        "error": {"kode": "konflik",
                                  "pesan": messages.t("ui.konflik.bab_promote")},
                    })

                if lama is not None and lama != content:
                    _save_history(self.akar, target, lama)
                publishing.write_atomic(target, content)
                _, hash_baru, mtime = publishing.read_file(target)
                return self._json(200, {"path": target.relative_to(self.akar).as_posix(),
                                        "hash": hash_baru, "mtime": mtime,
                                        "kata": check["kata"],
                                        "snapshot": snap["keluaran"],
                                        "validasi": ringkasan_validasi})

        def _post_snapshot(self):
            label = str(self._badan().get("label") or "").strip()
            if label and not re.fullmatch(r"[A-Za-z0-9 _-]{1,40}", label):
                raise GalatAPI(400, "label_tidak_valid")
            return self._json(200, _wajib_snapshot(self.akar, label or None))

        def _post_history_restore(self):
            data = self._badan()
            p = _check_write(self.akar, str(data.get("path") or ""))
            version = str(data.get("versi") or "")
            if not re.fullmatch(r"[A-Za-z0-9._-]+\.md", version):
                raise GalatAPI(400, "versi_tidak_valid")
            folder = _history_folder(self.akar, p).resolve()
            sumber = (folder / version).resolve()
            if not sumber.is_relative_to(folder) or not sumber.is_file():
                raise GalatAPI(404, "versi_tidak_ada")
            with _write_lock_execution(self.akar):
                lama, hash_lama, _ = publishing.read_file(p)
                if str(data.get("if_match") or "") != hash_lama:
                    return self._json(409, {
                        "error": {"kode": "konflik", "pesan": messages.t("ui.konflik.berkas")},
                        "sekarang": {"isi": lama or "", "hash": hash_lama},
                    })
                content = sumber.read_text(encoding="utf-8")
                snap = _wajib_snapshot(self.akar, "sebelum-restore")
                if lama is not None and lama != content:
                    _save_history(self.akar, p, lama)
                publishing.write_atomic(p, content)
                _, hash_baru, mtime = publishing.read_file(p)
                return self._json(200, {"path": p.relative_to(self.akar).as_posix(),
                                        "hash": hash_baru, "mtime": mtime,
                                        "kata": len(content.split()),
                                        "snapshot": snap["keluaran"]})
    return Handler


def _perintah_mesin_pdf():
    """PDF engine install suggestions; text only, the server never runs them.

    Package names differ between apt (Ubuntu/Debian) and pkg (Termux): apt uses
    the hyphenated ``texlive-fonts-recommended``. The apt command is verified
    against the proot Ubuntu image this project uses.
    """
    termux = os.environ.get("PREFIX", "").startswith("/data/data/com.termux")
    linux = sys.platform.startswith("linux")
    saran = [
        {"label": "Ubuntu/Debian (termasuk proot)",
         "teks": "apt-get install texlive-xetex texlive-fonts-recommended",
         "catatan": messages.t("ui.latex.catatan_apt"),
         "cocok": linux and not termux},
        {"label": "macOS",
         "teks": "brew install --cask mactex-no-gui",
         "catatan": "±4 GB",
         "cocok": sys.platform == "darwin"},
        {"label": "Tectonic (satu biner)",
         "teks": "https://github.com/tectonic-typesetting/tectonic/releases",
         "catatan": messages.t("ui.latex.catatan_tectonic"),
         "cocok": termux},
    ]
    if termux:
        saran.insert(0, {
            "label": "Termux (Android)",
            "teks": "pkg install texlive-xetex texlive-fonts-recommended",
            "catatan": messages.t("ui.latex.catatan_termux"),
            "cocok": True})
    return saran


def _project_info(p):
    try:
        cfg = json.loads(project_paths.resolve_paths(p).project_file.read_text(
            encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"path": str(p), "judul": messages.t("ui.proyek.tak_terbaca")}
    return {"path": str(p), "judul": cfg.get("title") or messages.t("ui.proyek.tanpa_judul"),
            "penulis": cfg.get("author", "")}


def _list_projects(roots):
    """Projects under an allowed root: the root itself and its children."""
    result = []
    for r in roots:
        kandidat = [r]
        try:
            kandidat += [x for x in r.iterdir() if x.is_dir()]
        except OSError:
            continue
        for c in kandidat:
            if project_paths.projects_present(c) and c not in result:
                result.append(c)
    return sorted(result, key=lambda x: str(x).lower())


GALAT_KONEKSI = (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)


class ServerWeb(ThreadingHTTPServer):
    """ThreadingHTTPServer that stays quiet when the browser closes a socket.

    Reload, a closed tab, or the Back button makes the client drop the socket
    while the server is still reading. That is not a server error, so no
    traceback is needed; other errors are still reported as usual.
    """

    daemon_threads = True
    # Handler threads are daemons and are drained explicitly through
    # drain_handlers(). Do not let server_close() wait on threads without a
    # bound on Python versions that track daemon threads.
    block_on_close = False

    def __init__(self, *args, **kwargs):
        self._handler_condition = threading.Condition()
        # dict, not set: a per-request token makes pop(key, default) idempotent.
        self._handlers = {}
        self._closing = False
        self._serve_ready = threading.Event()
        self._serve_started = False
        super().__init__(*args, **kwargs)

    def service_actions(self):
        self._serve_started = True
        self._serve_ready.set()

    def tunggu_siap(self, timeout):
        """Wait until serve_forever has actually entered its loop."""
        return self._serve_ready.wait(timeout)

    def loop_berjalan(self):
        return self._serve_started

    def serve_forever(self, poll_interval=0.5):
        # Reset the latch when the loop exits on any path. Without this,
        # loop_berjalan() stays True after the loop dies and shutdown() may
        # wait on an event that will never be set again.
        try:
            super().serve_forever(poll_interval)
        finally:
            self._serve_started = False

    def process_request(self, request, client_address):
        # Reserve BEFORE the thread is created/started. The per-request token
        # makes the decrement idempotent: pop(request) is safe twice and never
        # drives the counter negative.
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
            # Thread startup failed: undo the reservation, then re-raise.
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


def make_server(akar, host="127.0.0.1", port=8080, token="", allow=None,
                skema="http", origin_tambahan=None):
    akar = Path(akar).resolve()
    if not akar.is_dir():
        raise GalatAPI(400, "folder_tidak_ada", akar=akar)
    if not project_paths.projects_present(akar):
        raise GalatAPI(409, "bukan_proyek", varian="akar", akar=akar)
    roots = [akar.parent]
    for extra in (allow or []):
        p = Path(extra).resolve()
        if p.is_dir() and p not in roots:
            roots.append(p)
    ctx = {"akar": akar, "roots": roots}
    diizinkan = {"127.0.0.1", "localhost", "::1"}
    if host not in diizinkan:
        diizinkan.add(host)
    # Bind first so the ACTUAL port (including a random port 0) is known, then
    # build the allowed origin set from that port and install the final handler.
    srv = ServerWeb((host, port), make_handler(ctx, token, diizinkan))
    port_aktual = srv.server_address[1]
    origin_ok = _set_origin_diizinkan(diizinkan, skema, port_aktual, origin_tambahan)
    srv.RequestHandlerClass = make_handler(ctx, token, diizinkan, origin_ok)
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="novel-web",
        description=messages.t("help.web.description"),
        epilog=(
            messages.t("help.web.epilog")
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--dir", default=".", help=messages.t("help.web.dir"))
    ap.add_argument("--host", default="127.0.0.1", help=messages.t("help.web.host"))
    ap.add_argument("--port", type=int, default=8080, help=messages.t("help.web.port"))
    ap.add_argument("--token", default="", help=messages.t("help.web.token"))
    ap.add_argument("--allow", action="append", default=[],
                    help=messages.t("help.web.allow"))
    args = ap.parse_args(argv)
    # Server terminal text follows the project language; NOVEL_LANG still wins.
    messages.use_project(messages.project_language(Path(args.dir)))

    token = args.token or os.environ.get("NOVEL_WEB_TOKEN", "").strip()
    terbuka = args.host not in ("127.0.0.1", "localhost", "::1")
    if terbuka and not token:
        print(messages.t("web.no_token"))
        print(messages.t("web.set_token"))
        return 2
    if terbuka and len(token) < 16:
        print(messages.t("web.short_token"))
        return 2

    try:
        server = make_server(args.dir, args.host, args.port, token, allow=args.allow)
    except GalatAPI as e:
        print(messages.t("cli.error_prefix", galat=e.message))
        return 2
    except OSError as e:
        print(messages.t("web.port_failed", host=args.host, port=args.port, galat=e))
        return 2

    address = server.server_address
    print(messages.t("web.ready", host=address[0], port=address[1]))
    print(messages.t("web.project", path=Path(args.dir).resolve()))
    if token:
        print(messages.t("web.token_active"))
    print(messages.t("web.ctrl_c"))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(messages.t("web.stopped"))
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
