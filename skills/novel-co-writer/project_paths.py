"""Satu sumber kebenaran untuk lokasi berkas proyek novel.

Proyek baru menyimpan konfigurasi, state workspace UI, dan riwayat snapshot di
dalam direktori ``.ncw/`` di akar novel (pola ``.obsidian/``), sehingga seluruh
folder buku bisa dipindah antar mesin dan repositori Git tanpa kehilangan
konfigurasi. Proyek lama yang belum punya ``.ncw/`` tetap dibaca dan ditulis di
lokasi lamanya di akar proyek, tanpa perlu migrasi lebih dulu.

Modul ini sengaja hanya memakai standard library dan tidak mengimpor modul
proyek lain, supaya bisa dipakai bersama oleh ``novel.py``, ``webui.py``,
``writer.py``, dan ``publishing.py`` tanpa melanggar batas impor.

Hanya ``pathlib``, ``json``, dan ``os`` yang dibutuhkan di sini.
"""

import json
import os
import sys
from pathlib import Path

try:
    import sysconfig
except ImportError:  # pragma: no cover - stdlib selalu ada
    sysconfig = None

NCW_DIR = ".ncw"
LEGACY_NOVEL = "novel.json"
LEGACY_PUBLISHING = "publishing.json"
LEGACY_HISTORY = ".novel_history"

PROJECT_FILE = "project.json"
CODEX_FILE = "codex.json"
PUBLISHING_FILE = "publishing.json"
WORKSPACE_FILE = "workspace.json"
SECRETS_FILE = "secrets.env"
HISTORY_DIR = "history"

#: Baris yang wajib ada di ``.ncw/.gitignore``. State UI dan rahasia tidak
#: boleh ikut ter-commit: diff scroll/lipatan akan berisik dan kunci bocor.
GITIGNORE_LINES = ("workspace.json", "history/", "secrets.env")


def data_share_dirs():
    """Direktori data-files paket, urut dari yang paling mungkin ada.

    ``pip`` menaruh data-files di skema "data" milik Python, yang pada
    Debian/Ubuntu berpangkalan ``/usr/local`` walau ``sys.prefix`` adalah
    ``/usr``. Karena itu ``sysconfig`` dipakai lebih dulu; ``sys.prefix/share``
    tetap disisipkan sebagai cadangan untuk prefix lain (venv, Termux, macOS).
    """
    kandidat = []
    if sysconfig is not None:
        for kunci in ("data", "prefix"):
            try:
                akar = sysconfig.get_path(kunci)
            except (KeyError, AttributeError):
                continue
            if akar:
                jalur = Path(akar) / "share" / "novel-co-writer"
                if jalur not in kandidat:
                    kandidat.append(jalur)
    cadangan = Path(sys.prefix) / "share" / "novel-co-writer"
    if cadangan not in kandidat:
        kandidat.append(cadangan)
    return kandidat

#: Kunci ``workspace.json`` yang boleh diisi lewat ``PUT /api/workspace``.
WORKSPACE_KEYS = (
    "theme", "font", "prose_size", "prose_leading", "prose_measure",
    "typewriter", "diction_check", "binder_collapsed", "active_chapter",
    "active_scene", "ignored_findings",
)


class ProjectPaths:
    """Jalur absolut berkas proyek untuk satu mode tata letak.

    ``mode`` bernilai ``"ncw"`` bila ``.ncw/`` ada, selain itu ``"legacy"``.
    Atribut ``legacy_*`` selalu menunjuk lokasi lama, sehingga migrasi bisa
    membersihkan berkas asal tanpa menebak-nebak.
    """

    __slots__ = ("root", "mode", "ncw_dir", "project_file", "codex_file",
                 "publishing_file", "workspace_file", "history_dir",
                 "secrets_file", "legacy_novel_file", "legacy_publishing_file",
                 "legacy_history_dir")

    def __init__(self, root, mode):
        self.root = Path(root).resolve()
        self.mode = mode
        self.ncw_dir = self.root / NCW_DIR
        self.legacy_novel_file = self.root / LEGACY_NOVEL
        self.legacy_publishing_file = self.root / LEGACY_PUBLISHING
        self.legacy_history_dir = self.root / LEGACY_HISTORY
        if mode == "ncw":
            self.project_file = self.ncw_dir / PROJECT_FILE
            self.codex_file = self.ncw_dir / CODEX_FILE
            self.publishing_file = self.ncw_dir / PUBLISHING_FILE
            self.workspace_file = self.ncw_dir / WORKSPACE_FILE
            self.history_dir = self.ncw_dir / HISTORY_DIR
            self.secrets_file = self.ncw_dir / SECRETS_FILE
        else:
            # Mode lama: semuanya di akar, persis seperti sebelum `.ncw/` ada.
            self.project_file = self.legacy_novel_file
            self.codex_file = self.legacy_novel_file
            self.publishing_file = self.legacy_publishing_file
            self.workspace_file = self.ncw_dir / WORKSPACE_FILE
            self.history_dir = self.legacy_history_dir
            self.secrets_file = self.ncw_dir / SECRETS_FILE

    # -- kenyamanan -------------------------------------------------------
    @property
    def is_legacy(self):
        return self.mode == "legacy"

    @property
    def has_ncw(self):
        return self.mode == "ncw"

    def as_dict(self):
        return {nama: getattr(self, nama) for nama in self.__slots__}

    def __repr__(self):  # pragma: no cover - bantuan debug
        return "ProjectPaths(root=%r, mode=%r)" % (str(self.root), self.mode)


def has_ncw(root):
    """True bila ``<root>/.ncw`` ada sebagai direktori."""
    return (Path(root) / NCW_DIR).is_dir()


def resolve_paths(root):
    """Pilih tata letak ``.ncw/`` atau lama untuk ``root``.

    ``.ncw/`` menang begitu ada. Proyek lama yang masih punya ``novel.json``
    di akar tetap memakai jalur lama, termasuk ``.novel_history/``.
    """
    return ProjectPaths(root, "ncw" if has_ncw(root) else "legacy")


# ---------------------------------------------------------------- JSON I/O

def read_json(path, default=None):
    """Baca JSON; kembalikan ``default`` bila berkas tidak ada atau rusak."""
    try:
        teks = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return default
    if not teks.strip():
        return default
    try:
        return json.loads(teks)
    except ValueError:
        return default


def write_json(path, data):
    """Tulis JSON secara atomik: tmp di folder yang sama lalu ``os.replace``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    isi = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    tmp = path.with_name("." + path.name + ".ncw-tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(isi)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return path


# ---------------------------------------------------------------- `.ncw/`

def ensure_ncw_gitignore(ncw_dir):
    """Buat/lengkapi ``.ncw/.gitignore`` tanpa menghapus baris pengguna.

    Idempoten: dipanggil setiap kali ``.ncw/`` dibuat atau workspace disimpan,
    dan hanya menambah baris yang belum ada.
    """
    ncw_dir = Path(ncw_dir)
    ncw_dir.mkdir(parents=True, exist_ok=True)
    jalur = ncw_dir / ".gitignore"
    lama = []
    if jalur.is_file():
        try:
            lama = jalur.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            lama = []
    ada = {b.strip() for b in lama}
    tambah = [b for b in GITIGNORE_LINES if b not in ada]
    if not tambah and jalur.is_file():
        return jalur
    isi = "\n".join(lama + tambah).strip() + "\n"
    tmp = jalur.with_name(jalur.name + ".ncw-tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(isi)
    os.replace(tmp, jalur)
    return jalur


def init_ncw(root):
    """Siapkan kerangka ``.ncw/`` kosong beserta ``.gitignore``-nya."""
    ncw_dir = Path(root) / NCW_DIR
    ncw_dir.mkdir(parents=True, exist_ok=True)
    (ncw_dir / HISTORY_DIR).mkdir(parents=True, exist_ok=True)
    ensure_ncw_gitignore(ncw_dir)
    return ncw_dir


# ------------------------------------------------------- baca/tulis proyek

def load_project(root):
    """Kembalikan ``(metadata, codex)`` dari mode yang sedang aktif.

    Di mode ``.ncw/`` metadata dan codex adalah dua berkas terpisah. Di mode
    lama keduanya masih menyatu di ``novel.json`` dengan kunci ``codex``.
    """
    jalur = resolve_paths(root)
    if jalur.has_ncw:
        meta = read_json(jalur.project_file, {})
        codex = read_json(jalur.codex_file, [])
        if not isinstance(meta, dict):
            meta = {}
        if not isinstance(codex, list):
            codex = []
        return meta, codex
    data = read_json(jalur.project_file, {})
    if not isinstance(data, dict):
        data = {}
    codex = data.pop("codex", [])
    return data, codex if isinstance(codex, list) else []


def save_project_meta(root, meta):
    """Tulis metadata proyek. Di mode lama, codex lama ikut dipertahankan."""
    jalur = resolve_paths(root)
    if jalur.has_ncw:
        return write_json(jalur.project_file, meta)
    data = dict(meta)
    # `load_project` sudah memisahkan codex; simpan kembali agar mode lama tidak
    # kehilangan entri saat metadata ditulis ulang.
    _, codex = load_project(root)
    mentah = read_json(jalur.project_file, {})
    if codex or (isinstance(mentah, dict) and "codex" in mentah):
        data["codex"] = codex
    return write_json(jalur.project_file, data)


def save_codex(root, codex):
    """Tulis codex. Mode ``.ncw/`` memakai ``codex.json``, mode lama ``novel.json``."""
    jalur = resolve_paths(root)
    if jalur.has_ncw:
        return write_json(jalur.codex_file, list(codex))
    data = read_json(jalur.project_file, {})
    if not isinstance(data, dict):
        data = {}
    data["codex"] = list(codex)
    return write_json(jalur.project_file, data)


def projects_present(root):
    """True bila folder tampak seperti proyek (``.ncw/`` atau ``novel.json``)."""
    jalur = resolve_paths(root)
    return jalur.has_ncw or jalur.project_file.is_file()


# ------------------------------------------------------------- env/secrets

def read_env_file(path):
    """Pasangan ``KEY=VALUE`` dari berkas gaya ``.env``; kosong bila tak ada."""
    nilai = {}
    try:
        baris_baris = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return nilai
    for baris in baris_baris:
        baris = baris.strip()
        if baris.startswith("export "):
            baris = baris[7:].strip()
        if not baris or baris.startswith("#") or "=" not in baris:
            continue
        kunci, isi = baris.split("=", 1)
        nilai[kunci.strip()] = isi.strip().strip('"').strip("'")
    return nilai


def project_secrets_file(root):
    """Lokasi ``.ncw/secrets.env`` (boleh belum ada)."""
    return Path(root) / NCW_DIR / SECRETS_FILE
