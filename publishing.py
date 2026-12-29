#!/usr/bin/env python3
# language: en
"""Publishing module for Novel Co-Writer.

Handles front and back matter, the cover, EPUB validation, print PDF,
and manuscript reports.
"""

import argparse
import contextlib
import errno
import hashlib
import html
import json
import os
import re
import shlex
import shutil
import statistics as st
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

# Editable installs (PEP 660) map only the modules known at install time. A
# module added later, like `messages`, would then be invisible even though it
# sits next to this file. Keep sibling imports working without a reinstall.
_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)

import project_paths
import messages

# Per-thread state for the reentrant lock: {resolved_root: [handle, refcount]}.
_local_lock = threading.local()


def _asset_dir(name):
    """Locate a bundled asset directory in a repo clone or an install."""
    candidates = [
        Path(__file__).resolve().parent / name,
    ]
    for akar in project_paths.data_share_dirs():
        candidates.append(akar / name)
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


SERIAL_TEMPLATES = _asset_dir("templates") / "serial"

BAWAAN = {
    "isbn": "",
    "imprint": "",
    "publisher": "",
    "copyright_year": "",
    "copyright_holder": "",
    "edition": "",
    "bisac": [],
    "keywords": [],
    "price": {},
    "trim": {"width_cm": 13.0, "height_cm": 19.0},
    "bleed_mm": 0,
    "pdf_chapter_start": "any",
    "cover": "assets/cover.jpg",
    "cover_credit": "",
    "dedication": "",
    "acknowledgments": "",
    "author_bio": "",
    "also_by": [],
    "website": "",
}


def read_text(path):
    return Path(path).read_text(encoding="utf-8")


def write_atomic(path, teks):
    """Atomic write: tmp in the same directory, then ``os.replace``.

    The Web UI and the CLI can save at any time. Without this, a process killed
    mid-write leaves a half-written manuscript file. The tmp name gets a leading
    dot so it never matches the ``bab-*.md`` pattern.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.novel-tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(teks)
        f.flush()
        os.fsync(f.fileno())
    for percobaan in range(3):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            # Windows: another process may have the target file open.
            if percobaan == 2:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.05)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise


def read_file(path):
    """``(content, sha256, mtime)`` for the ``If-Match`` precondition in the Web UI.

    A file that does not exist yet returns ``(None, "", 0.0)`` so the caller can
    tell "missing" from "empty".
    """
    path = Path(path)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None, "", 0.0
    return data.decode("utf-8"), hashlib.sha256(data).hexdigest(), path.stat().st_mtime


@contextlib.contextmanager
def project_lock(akar, tunggu=30.0):
    """Exclusive lock per project folder, cross-process, reentrant per thread.

    POSIX uses ``fcntl.flock`` (released automatically when the process dies).
    Windows has no ``fcntl``, so an ``O_EXCL`` lock file is used with stale
    detection after 10 minutes. The same fallback applies when the filesystem
    rejects ``flock`` (ENOSYS/EOPNOTSUPP), for example Android/FUSE shared
    storage in ``/sdcard``. The Web UI and the writing CLI commands use it so two
    processes never overwrite each other.

    Reentrant: calling ``project_lock`` again on the same project from the same
    thread does NOT add a new lock (which would hang, because ``flock`` locks per
    open-file-description). The first acquire holds the real lock; nested
    acquires only bump the count. The lock is released when the outermost layer
    exits. Other threads/processes stay blocked. That makes "snapshot inside a
    critical section" safe without self-deadlock.
    """
    akar = Path(str(Path(akar).resolve()))
    tumpukan = getattr(_local_lock, "dipegang", None)
    if tumpukan is None:
        tumpukan = _local_lock.dipegang = {}
    if akar in tumpukan:  # reentrant: inner layer, just count
        tumpukan[akar][1] += 1
        try:
            yield
        finally:
            tumpukan[akar][1] -= 1
        return

    akar.mkdir(parents=True, exist_ok=True)
    lock = akar / ".novel.lock"
    hold = akar / ".novel.lock.hold"
    batas = time.time() + max(0.0, float(tunggu))

    try:
        import fcntl
    except ImportError:  # Windows
        fcntl = None

    if fcntl is not None:
        fh = open(lock, "a+", encoding="utf-8")
        acquired = False
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except OSError as e:
                if not acquired and e.errno in (errno.ENOSYS, errno.EOPNOTSUPP,
                                             errno.ENOLCK, errno.EINVAL):
                    fh.close()
                    fcntl = None  # filesystem without flock: use the O_EXCL path
                    break
                if time.time() >= batas:
                    fh.close()
                    raise TimeoutError(messages.t("pub.locked", akar=akar))
                time.sleep(0.05)
        if fcntl is not None:
            tumpukan[akar] = [fh, 1]
            try:
                yield
            finally:
                del tumpukan[akar]
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                finally:
                    fh.close()
            return

    while True:
        try:
            fd = os.open(hold, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("utf-8"))
            os.close(fd)
            break
        except FileExistsError:
            try:
                basi = time.time() - hold.stat().st_mtime
            except FileNotFoundError:
                continue
            if basi > 600:
                hold.unlink(missing_ok=True)
                continue
            if time.time() >= batas:
                raise TimeoutError(messages.t("pub.locked", akar=akar))
            time.sleep(0.05)
    tumpukan[akar] = [hold, 1]
    try:
        yield
    finally:
        del tumpukan[akar]
        hold.unlink(missing_ok=True)


def merge(bawaan, timpa):
    """Merge two dicts recursively, without mutating either one.

    Nested dicts (``voice`` and ``trim``, for example) merge key by key, so
    overriding one value does not drop the other defaults.
    """
    result = dict(bawaan)
    for key, value in timpa.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = value
    return result


def load_json(path):
    """Read a JSON file, with an error message naming the file and its position."""
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        sys.exit(
            messages.t(
                "pub.invalid_json",
                path=path,
                galat=e.msg,
                baris=e.lineno,
                kolom=e.colno,
            )
        )
    except OSError as e:
        sys.exit(messages.t("pub.read_failed", path=path, galat=e.strerror))


PDF_ENGINES = ("xelatex", "lualatex", "tectonic")
# A hung pandoc/epubcheck must not hold the CLI or an HTTP thread forever.
PANDOC_TIMEOUT = 300


def pdf_engine():
    """Name of the first PDF engine available on PATH, or an empty string."""
    for alat in PDF_ENGINES:
        if shutil.which(alat):
            return alat
    return ""


PROJECT_DEFAULTS = {
    "title": "Judul Novel",
    "author": "Penulis",
    "language": "id",
    "date": "2026-01-01",
    "uuid": "",
    "blurb": "bible/blurb.md",
    "voice_card": "bible/voice-penulis.md",
    "glossary": "bible/canon-glossary.md",
    "timeline": "bible/timeline.md",
    "chapters": "chapters",
    "scenes": "scenes",
    "output": "output",
    "basename": "buku",
    "pangram_model": "pangram-4",
    "css": "assets/epub.css",
    "allowlist": "allowlist.txt",
    "publishing": "publishing.json",
    "toc_depth": 1,
    "target_kata": 0,
    "voice": {
        "rata_min": 8.5,
        "rata_maks": 13.5,
        "sd_min": 5.0,
        "p30_min": 0.5,
        "p30_maks": 8.0,
        "pembuka_min": 35.0,
        "kata_batas": 1.0,
    },
}


def _project_paths(project):
    akar = Path(project).resolve()
    try:
        import project_paths
    except ImportError:  # pragma: no cover - old sdist without this module
        return akar, akar / "novel.json", akar / "publishing.json"
    jalur = project_paths.resolve_paths(akar)
    return akar, jalur.project_file, jalur.publishing_file

def load_config(project):
    """Load novel.json with defaults, the same way novel.load() does."""
    akar, sumber, _ = _project_paths(project)
    # Direct callers (Web UI, tests) do not go through novel.run, so the project
    # language is picked here; --lang/NOVEL_LANG still wins in messages.use_project.
    messages.use_project(messages.project_language(akar))
    if not sumber.exists():
        sys.exit(messages.t("pub.no_project", akar=akar))
    cfg = merge(PROJECT_DEFAULTS, load_json(sumber))
    cfg["_akar"] = akar
    return cfg


def load_publishing(cfg):
    akar, _, bawaan = _project_paths(cfg["_akar"])
    # The current layout's file wins: in `.ncw/` mode that is
    # `.ncw/publishing.json`. A stray root `publishing.json` (an old project
    # file, or the template copy init used to leave behind) must not shadow it.
    p = bawaan
    if not p.exists():
        p = akar / cfg.get("publishing", "publishing.json")
    pub = dict(BAWAAN)
    if p.exists():
        pub = merge(pub, load_json(p))
    return pub


CHAPTER_RE = re.compile(r"^bab-(\d+)(?:[-_.].*)?$", re.I)

# The chapter heading contract: `# Bab N — Title`. Every reader (check,
# review, kit, cold-read, serial, chapter titles) goes through this one
# regex; the catalog example must match it (tests/test_novel.py:
# BabHeadingContractTest). The dash class is lenient — en dash and hyphen
# are accepted too — but the canonical form is the em dash.
CHAPTER_HEADING_RE = re.compile(r"^#\s+Bab\s+(\d+)\s*[—–-]\s*(.+)$", re.M)


def chapter_number(path):
    """Chapter number from `bab-NN.md` (or `bab-NN-revisi.md`); 0 if none.

    Numeric order matters: `bab-10` must come after `bab-9`, and the suffix
    must not start a second chapter 2 (F1.6, docs/audit-keluaran.md).
    """
    m = CHAPTER_RE.match(Path(path).stem)
    return int(m.group(1)) if m else 0


def chapter_files(cfg):
    import glob
    pola = str(cfg["_akar"] / cfg["chapters"] / "bab-*.md")
    return sorted((Path(x) for x in glob.glob(pola)),
                  key=lambda p: (chapter_number(p), p.name))


def duplicate_chapters(files):
    """Return [(number, [name, ...])] for chapter numbers used by more than one file."""
    peta = {}
    for p in files:
        peta.setdefault(chapter_number(p), []).append(Path(p).name)
    return [(n, sorted(name)) for n, name in sorted(peta.items()) if len(name) > 1]


def missing_chapters(files):
    """Return chapter numbers missing between the lowest and highest present."""
    nomor = sorted({chapter_number(p) for p in files} - {0})
    if len(nomor) < 2:
        return []
    return [n for n in range(nomor[0], nomor[-1] + 1) if n not in nomor]


def dialog(teks):
    return [x.strip() for x in re.findall(r'"([^"]*)"|“([^”]*)”', teks) for x in x if x]


def text_metrics(teks):
    t = re.sub(r'"[^"]*"|“[^”]*”', "", teks)
    S = [s for s in re.split(r"(?<=[.!?])\s+", t) if len(s.split()) > 1]
    W = [len(s.split()) for s in S]
    return {
        "kata": len(teks.split()),
        "kalimat": len(S),
        "rata": st.mean(W) if W else 0,
        "sd": st.pstdev(W) if len(W) > 1 else 0,
    }


def assemble_parts(cfg, pub):
    """Split the manuscript into front matter, one part per chapter, back matter.

    Pandoc needs a separate input per chapter, otherwise the EPUB ends up as one
    giant document and the table of contents points into the middle of it.
    """
    akar = cfg["_akar"]
    parts = []
    depan = front_matter(cfg, pub).rstrip("\n")
    if depan.strip():
        parts.append(("00-depan.md", depan))
    p = akar / cfg.get("blurb", "bible/blurb.md")
    if p.exists():
        blurb = p.read_text(encoding="utf-8").strip()
        if blurb:
            parts.append(("01-sinopsis.md", "# Sinopsis\n\n" + blurb))
    for berkas in chapter_files(cfg):
        parts.append((berkas.name, berkas.read_text(encoding="utf-8").rstrip("\n")))
    belakang = back_matter(cfg, pub).rstrip("\n")
    if belakang.strip():
        parts.append(("99-belakang.md", belakang))
    return parts


def assemble_body(cfg, pub):
    """One Markdown body for the .md and .docx outputs."""
    return "\n\n\n".join(teks for _, teks in assemble_parts(cfg, pub))


def _titik(teks):
    teks = teks.strip()
    return teks if teks.endswith((".", "!", "?")) else teks + "."


def front_matter(cfg, pub):
    doc = lambda key, **values: messages.render(cfg.get("language") or messages.DEFAULT, key, **values)  # noqa: E731
    lines = []
    holder = pub.get("copyright_holder") or cfg.get("author", "")
    tahun = pub.get("copyright_year") or str(cfg.get("date", ""))[:4]
    if pub.get("isbn") or pub.get("imprint") or pub.get("publisher") or pub.get("copyright_holder"):
        lines += [doc("doc.front.copyright_title"), ""]
        lines.append(doc("doc.front.copyright_line", tahun=tahun, holder=holder))
        lines.append(doc("doc.front.rights"))
        if pub.get("publisher"):
            lines.append(doc("doc.front.publisher", nilai=_titik(pub["publisher"])))
        if pub.get("imprint"):
            lines.append(doc("doc.front.imprint", nilai=_titik(pub["imprint"])))
        if pub.get("isbn"):
            lines.append(doc("doc.front.isbn", nilai=pub["isbn"]))
        if pub.get("edition"):
            lines.append(_titik(pub["edition"]))
        if pub.get("bisac"):
            lines.append(doc("doc.front.category", nilai=", ".join(pub["bisac"])))
        if pub.get("keywords"):
            lines.append(doc("doc.front.keywords", nilai=", ".join(pub["keywords"])))
        if pub.get("cover_credit"):
            lines.append(doc("doc.front.cover_credit", nilai=_titik(pub["cover_credit"])))
        if pub.get("website"):
            lines.append(pub["website"])
        lines += ["", ""]
    if pub.get("dedication"):
        lines += [doc("doc.front.dedication_title"), "", pub["dedication"].strip(), "", ""]
    return "\n".join(lines)


def back_matter(cfg, pub):
    doc = lambda key, **values: messages.render(cfg.get("language") or messages.DEFAULT, key, **values)  # noqa: E731
    lines = []
    if pub.get("acknowledgments"):
        lines += [doc("doc.back.thanks_title"), "", pub["acknowledgments"].strip(), ""]
    if pub.get("author_bio"):
        lines += [doc("doc.back.about_title"), "", pub["author_bio"].strip(), ""]
    if pub.get("also_by"):
        lines += [doc("doc.back.also_title"), ""] + [f"- {x}" for x in pub["also_by"]] + [""]
    return "\n".join(lines)


def _image_kind(path):
    """Return 'png', 'jpeg', or '' for a file that cannot go into an EPUB."""
    try:
        data = Path(path).read_bytes()[:8]
    except OSError:
        return ""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:2] == b"\xff\xd8":
        return "jpeg"
    return ""


def check_images(cfg, pub):
    """Return (errors, warnings) for the cover and images used in chapters."""
    gagal, saran = [], []
    akar = cfg["_akar"]
    cover = akar / pub.get("cover", "assets/cover.jpg")
    if cover.exists():
        jenis = _image_kind(cover)
        if not jenis:
            gagal.append(f"Sampul {cover.name} bukan JPEG atau PNG; EPUB menolak "
                         "format lain. Simpan ulang sebagai .jpg atau .png.")
        else:
            ukuran = image_size(cover)
            if ukuran and (ukuran[0] < 1200 or ukuran[1] < 1800):
                saran.append(f"Sampul {ukuran[0]}x{ukuran[1]} px; minimal 1200x1800. "
                             "Toko buku bisa menolak di bawah itu.")
    for berkas in chapter_files(cfg):
        teks = berkas.read_text(encoding="utf-8")
        for m in re.finditer(r"!\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", teks):
            tujuan = m.group(1).strip()
            if re.match(r"^[a-z]+://", tujuan, re.I):
                continue
            if not (akar / tujuan).exists():
                gagal.append(f"{berkas.name}: gambar '{tujuan}' tidak ada di proyek.")
    return gagal, saran


def image_size(path):
    p = Path(path)
    if not p.exists():
        return None
    data = p.read_bytes()[:2_000_000]
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:2] == b"\xff\xd8":
        i = 2
        while i < len(data) - 9:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                          0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h = int.from_bytes(data[i + 5:i + 7], "big")
                w = int.from_bytes(data[i + 7:i + 9], "big")
                return w, h
            if marker in (0xD8, 0xD9):
                i += 2
                continue
            length = int.from_bytes(data[i + 2:i + 4], "big")
            i += 2 + length
    return None


def find_epubcheck():
    import os
    jar = os.environ.get("EPUBCHECK_JAR", "")
    if jar and Path(jar).exists() and shutil.which("java"):
        return "jar", jar
    for kandidat in ("/usr/share/java/epubcheck.jar",):
        if Path(kandidat).exists() and shutil.which("java"):
            return "jar", kandidat
    exe = shutil.which("epubcheck")
    if exe:
        p = Path(exe).resolve()
        if p.suffix == ".jar" and shutil.which("java"):
            return "jar", str(p)
        try:
            if p.read_bytes()[:2] == b"PK" and shutil.which("java"):
                return "jar", str(p)
        except OSError:
            pass
        return "exe", exe
    return None, None


OPF_NS = "http://www.idpf.org/2007/opf"
DC_NS = "http://purl.org/dc/elements/1.1/"


def _metadata_baru(pub):
    """Return (tag, text) pairs to add to the OPF metadata block."""
    tambahan = []
    if pub.get("publisher"):
        tambahan.append((f"{{{DC_NS}}}publisher", str(pub["publisher"])))
    if pub.get("isbn"):
        tambahan.append((f"{{{DC_NS}}}identifier", "urn:isbn:" + str(pub["isbn"])))
    for subjek in pub.get("bisac") or []:
        tambahan.append((f"{{{DC_NS}}}subject", str(subjek)))
    return tambahan


def add_epub_metadata(path, pub):
    """Insert publisher, ISBN, and subjects into EPUB/content.opf.

    Parsed instead of string-matched: one whitespace change in the OPF used to
    drop the ISBN and publisher without any error (F4.2).
    """
    tambahan = _metadata_baru(pub)
    if not tambahan:
        return
    ET.register_namespace("", OPF_NS)
    ET.register_namespace("dc", DC_NS)
    opf = "EPUB/content.opf"
    with zipfile.ZipFile(path) as zin:
        if opf not in zin.namelist():
            raise RuntimeError(messages.t("pub.epub_no_opf", opf=opf))
        akar = ET.fromstring(zin.read(opf).decode("utf-8"))
    metadata = akar.find(f"{{{OPF_NS}}}metadata")
    if metadata is None:
        raise RuntimeError(messages.t("pub.opf_no_metadata"))
    for tag, teks in tambahan:
        el = ET.SubElement(metadata, tag)
        el.text = teks
        if tag.endswith("}identifier"):
            el.set("id", "isbn")
    baru = ET.tostring(akar, encoding="utf-8", xml_declaration=True)
    ET.fromstring(baru)
    tmp = str(path) + ".tmp"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == opf:
                data = baru
            zout.writestr(item, data, compress_type=item.compress_type)
    os.replace(tmp, path)


# ---------------------------------------------------------------- serial

SERIAL_PROFILE_DEFAULTS = {
    "nama": "Serial",
    "dengan_judul": False,
    "pemisah": "⁂",
    "format_judul": "{judul}",
    "batas_judul": 0,
    "panjang_ideal": [0, 0],
    "catatan": "",
}
SERIAL_CHAPTER_LIMIT = 5000
SERIAL_WPM = 220
SCENE_BREAK = re.compile(
    r"^\s*(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})\s*$", re.M)


def _as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def serial_profile_names(cfg):
    """Profile names available from the project and the bundled templates."""
    names = set()
    root = cfg.get("_akar", Path("."))
    for folder in (SERIAL_TEMPLATES, root / "serial"):
        if folder.is_dir():
            names.update(p.stem for p in folder.glob("*.json"))
    return sorted(names)


def _serial_profile(cfg, name):
    """Load a platform profile, merging the bundled data with the project."""
    name = (name or "karyakarsa").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        sys.exit(messages.t("serial.unknown_profile", nama=name,
                            daftar=", ".join(serial_profile_names(cfg))))
    profile = dict(SERIAL_PROFILE_DEFAULTS)
    found = False
    for path in (SERIAL_TEMPLATES / f"{name}.json",
                 cfg["_akar"] / "serial" / f"{name}.json"):
        if path.is_file():
            profile = merge(profile, load_json(path))
            found = True
    if not found:
        sys.exit(messages.t("serial.unknown_profile", nama=name,
                            daftar=", ".join(serial_profile_names(cfg))))
    return profile


def _write_safe(path, teks, force=False):
    """Write unless the target already holds other content and --force is off."""
    path = Path(path)
    if path.exists():
        old = path.read_text(encoding="utf-8")
        if old == teks:
            print(messages.t("publish.same", path=path))
            return 0
        if not force:
            sys.exit(messages.t("publish.exists", path=path))
    write_atomic(path, teks)
    return 0


def _serial_title(teks, cfg):
    m = CHAPTER_HEADING_RE.search(teks)
    if m:
        return m.group(2).strip()
    m = re.search(r"^#\s+(.+)$", teks, re.M)
    return m.group(1).strip() if m else messages.render(
        cfg.get("language") or messages.DEFAULT, "doc.serial.untitled")


def _clean_serial(teks, profile):
    """Remove working markers: the internal title and Markdown scene breaks."""
    if not profile.get("dengan_judul", False):
        teks = re.sub(r"^#\s+.*\n?", "", teks, count=1, flags=re.M)
    separator = profile.get("pemisah") or "⁂"
    teks = SCENE_BREAK.sub(f"\n{separator}\n", teks)
    return teks.strip() + "\n"


def _serial_minutes(words):
    if words <= 0:
        return 0
    return max(1, round(words / SERIAL_WPM))


def _serial_index_title(profile, number, title):
    pattern = profile.get("format_judul") or "{judul}"
    try:
        return pattern.format(nomor=number, judul=title)
    except (KeyError, IndexError, ValueError):
        return title


def _load_serial_index(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"bab": []}
    if not isinstance(data, dict) or not isinstance(data.get("bab"), list):
        return {"bab": []}
    return data


def _update_serial_index(path, profile_name, profile, entry):
    data = _load_serial_index(path)
    chapters = []
    for item in data.get("bab", []):
        if not isinstance(item, dict):
            continue
        if _as_int(item.get("nomor")) == entry["nomor"]:
            continue
        chapters.append(item)
    chapters.append(entry)
    chapters.sort(key=lambda item: _as_int(item.get("nomor")))
    return {
        "profil": profile_name,
        "nama": profile.get("nama", profile_name),
        "total_kata": sum(_as_int(item.get("kata")) for item in chapters),
        "total_menit": sum(_as_int(item.get("menit_baca")) for item in chapters),
        "bab": chapters,
    }


def _write_serial_index(path, text):
    path = Path(path)
    if path.exists():
        try:
            if path.read_text(encoding="utf-8") == text:
                return False
        except (OSError, UnicodeDecodeError):
            pass
    write_atomic(path, text)
    return True


def _serial_backup_dir(out_root, profile_name, state):
    if state.get("dir"):
        return state["dir"]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = Path(out_root) / "_lama"
    candidate = base / stamp / profile_name
    number = 2
    while candidate.exists():
        candidate = base / f"{stamp}-{number}" / profile_name
        number += 1
    candidate.mkdir(parents=True, exist_ok=True)
    state["dir"] = candidate
    return candidate


def _backup_serial_file(out_root, profile_name, path, state):
    target = _serial_backup_dir(out_root, profile_name, state) / Path(path).name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(target))
    return target


def _write_serial_text(out_root, profile_name, files, force, state):
    profile_dir = Path(out_root) / profile_name
    profile_dir.mkdir(parents=True, exist_ok=True)
    differing = []
    for name, content in files.items():
        path = profile_dir / name
        if not path.exists():
            continue
        try:
            same = path.read_text(encoding="utf-8") == content
        except (OSError, UnicodeDecodeError):
            same = False
        if not same:
            differing.append(path)
    if differing and not force:
        sys.exit(messages.t("publish.exists", path=differing[0]))
    if differing:
        for path in differing:
            backup = _backup_serial_file(out_root, profile_name, path, state)
            print(messages.t("serial.backup", path=backup))
    written = False
    for name, content in files.items():
        path = profile_dir / name
        if not path.exists():
            write_atomic(path, content)
            written = True
            continue
        try:
            same = path.read_text(encoding="utf-8") == content
        except (OSError, UnicodeDecodeError):
            same = False
        if not same:
            write_atomic(path, content)
            written = True
    if not written:
        print(messages.t("serial.package_same", profil=profile_name,
                         path=profile_dir))
    return written


def _pdf_fonts(cfg=None):
    if not shutil.which("fc-list"):
        return "", ""
    try:
        listing = subprocess.run(["fc-list"], capture_output=True, text=True,
                                 timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return "", ""
    dipilih = str((cfg or {}).get("pdf_font") or "").strip()
    if dipilih and dipilih in listing:
        main = dipilih
    else:
        main = next((f for f in ("DejaVu Serif", "TeX Gyre Termes", "Liberation Serif")
                     if f in listing), "")
    mono = next((f for f in ("DejaVu Sans Mono", "TeX Gyre Cursor", "Liberation Mono")
                 if f in listing), "")
    return main, mono


def _serial_pdf_command(cfg, title, target, engine):
    main, mono = _pdf_fonts(cfg)
    lang = str(cfg.get("language", "id") or "id")
    cmd = [
        "pandoc", "-f", "markdown", "-o", str(target),
        "--pdf-engine", engine,
        "-V", "geometry:a5paper", "-V", "fontsize=11pt",
        "-V", "documentclass=book", "-V", "classoption=openany",
        "-V", f"lang={lang}",
        "--metadata", f"title={title}",
        "--metadata", f"author={cfg.get('author', '')}",
    ]
    if main:
        cmd += ["-V", f"mainfont={main}"]
    if mono:
        cmd += ["-V", f"monofont={mono}"]
    return cmd


def _write_serial_pdf(out_root, profile_name, target, temp_pdf, force, state):
    target, temp_pdf = Path(target), Path(temp_pdf)
    if target.exists():
        if target.read_bytes() == temp_pdf.read_bytes():
            temp_pdf.unlink(missing_ok=True)
            print(messages.t("publish.same", path=target))
            return
        if not force:
            temp_pdf.unlink(missing_ok=True)
            sys.exit(messages.t("publish.exists", path=target))
        backup = _backup_serial_file(out_root, profile_name, target, state)
        print(messages.t("serial.backup", path=backup))
    os.replace(temp_pdf, target)


def _serial_checks(profile, title, chapter_words, draft_numbers, package_numbers):
    lines = []
    platform = profile.get("nama") or "Serial"
    limit = _as_int(profile.get("batas_judul"))
    if limit and len(title) > limit:
        lines.append(messages.t("serial.title_too_long", jumlah=len(title),
                                platform=platform, batas=limit))
    ideal = profile.get("panjang_ideal") or [0, 0]
    low, high = 0, 0
    if isinstance(ideal, (list, tuple)) and len(ideal) >= 2:
        low, high = _as_int(ideal[0]), _as_int(ideal[1])
    if chapter_words > SERIAL_CHAPTER_LIMIT:
        lines.append(messages.t("serial.chapter_over_limit", kata=chapter_words,
                                batas=SERIAL_CHAPTER_LIMIT))
    elif high and chapter_words > high:
        lines.append(messages.t("serial.chapter_long", kata=chapter_words,
                                platform=platform, min=low, maks=high))
    missing = sorted(n for n in draft_numbers - package_numbers if n)
    if missing:
        lines.append(messages.t("serial.package_missing", jumlah=len(missing),
                                daftar=", ".join(f"{n:02d}" for n in missing)))
    stale = sorted(n for n in package_numbers - draft_numbers if n)
    if stale:
        lines.append(messages.t("serial.package_stale", jumlah=len(stale),
                                daftar=", ".join(f"{n:02d}" for n in stale)))
    return lines


def cmd_serial(args):
    cfg = load_config(args.dir)
    bab = int(args.bab)
    chapter_path = (cfg["_akar"] / cfg.get("chapters", "chapters")
                    / f"bab-{bab:02d}.md")
    if not chapter_path.exists():
        sys.exit(messages.t("pub.chapter_missing", path=chapter_path))
    profile_name = (getattr(args, "profil", "") or "karyakarsa").strip()
    profile = _serial_profile(cfg, profile_name)
    raw = chapter_path.read_text(encoding="utf-8")
    title = _serial_title(raw, cfg)
    clean = _clean_serial(raw, profile)
    if not shutil.which("pandoc"):
        print(messages.t("serial.no_pandoc"))
        return 2

    try:
        html_result = subprocess.run(
            ["pandoc", "-f", "markdown", "-t", "html5", "--wrap=none"],
            input=clean, capture_output=True, text=True, timeout=PANDOC_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        print(messages.t("pub.pandoc_failed", galat=messages.t("pub.pandoc_timeout")))
        return 1
    if html_result.returncode != 0:
        print(messages.t("pub.pandoc_failed", galat=(html_result.stderr or "").strip()[:300]))
        return 1
    try:
        plain_result = subprocess.run(
            ["pandoc", "-f", "markdown", "-t", "plain", "--wrap=none"],
            input=clean, capture_output=True, text=True, timeout=PANDOC_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        print(messages.t("pub.pandoc_failed", galat=messages.t("pub.pandoc_timeout")))
        return 1
    if plain_result.returncode != 0:
        print(messages.t("pub.pandoc_failed", galat=(plain_result.stderr or "").strip()[:300]))
        return 1

    words = text_metrics(clean)["kata"]
    chapter_words = text_metrics(raw)["kata"]
    index_title = _serial_index_title(profile, bab, title)
    entry = {
        "nomor": bab,
        "judul": index_title,
        "berkas": f"bab-{bab:02d}",
        "kata": words,
        "kata_bab": chapter_words,
        "menit_baca": _serial_minutes(words),
    }
    out_root = cfg["_akar"] / "output" / "serial"
    profile_dir = out_root / profile_name
    profile_dir.mkdir(parents=True, exist_ok=True)
    index_path = profile_dir / "index.json"
    index = _update_serial_index(index_path, profile_name, profile, entry)
    index_text = json.dumps(index, indent=2, ensure_ascii=False) + "\n"
    # Advice covers every draft, not only the chapters packaged so far, because
    # the writer decides free or paid for the whole book at once.
    advice_entries = []
    for draft in chapter_files(cfg):
        draft_text = draft.read_text(encoding="utf-8")
        advice_entries.append({"nomor": chapter_number(draft),
                               "kata_bab": text_metrics(draft_text)["kata"]})
    files = {
        f"bab-{bab:02d}.md": clean,
        f"bab-{bab:02d}.html": html_result.stdout.rstrip() + "\n",
        f"bab-{bab:02d}.txt": plain_result.stdout.rstrip() + "\n",
        "saran-bab.md": _advice_markdown(profile, profile_name, advice_entries,
                                         _tension_map(cfg)),
    }
    force = getattr(args, "force", False)
    backup_state = {}
    _write_serial_text(out_root, profile_name, files, force, backup_state)
    if _write_serial_index(index_path, index_text):
        print(messages.t("serial.index_saved", path=index_path))
    print(messages.t("serial.package_saved", profil=profile_name,
                     path=profile_dir))

    if getattr(args, "format", "html") == "pdf":
        engine = pdf_engine()
        if not engine:
            print(messages.t("serial.no_pdf"))
            return 2
        log_path = profile_dir / f"bab-{bab:02d}.latex.log"
        temp_pdf = profile_dir / f".bab-{bab:02d}.novel-tmp.pdf"
        temp_pdf.unlink(missing_ok=True)
        cmd = _serial_pdf_command(cfg, index_title, temp_pdf, engine)
        try:
            result = subprocess.run(cmd, input=clean, capture_output=True, text=True,
                                    timeout=PANDOC_TIMEOUT)
        except subprocess.TimeoutExpired:
            temp_pdf.unlink(missing_ok=True)
            print(messages.t("serial.pdf_failed", path=log_path))
            return 1
        if result.returncode != 0 or not temp_pdf.exists() or temp_pdf.stat().st_size == 0:
            log = "$ " + " ".join(shlex.quote(x) for x in cmd) + "\n\n"
            log += (result.stdout or "") + "\n" + (result.stderr or "") + "\n"
            write_atomic(log_path, log)
            temp_pdf.unlink(missing_ok=True)
            print(messages.t("serial.pdf_failed", path=log_path))
            return 1
        target = profile_dir / f"bab-{bab:02d}.pdf"
        _write_serial_pdf(out_root, profile_name, target, temp_pdf, force,
                          backup_state)
        log_path.unlink(missing_ok=True)
        print(messages.t("serial.pdf_saved", path=target,
                         ukuran=target.stat().st_size))

    draft_numbers = {chapter_number(p) for p in chapter_files(cfg)}
    package_numbers = {_as_int(item.get("nomor")) for item in index.get("bab", [])
                       if isinstance(item, dict)}
    print(messages.t("serial.package_summary", profil=profile_name,
                     paket=len(package_numbers), draf=len(draft_numbers)))
    for line in _serial_checks(profile, title, chapter_words,
                               draft_numbers, package_numbers):
        print(line)
    return 0


# ---------------------------------------------------------------- sinopsis

SPOILER_WORDS = {
    "id": (
        "ternyata", "akhirnya", "meninggal", "tewas", "pembunuhnya", "rahasianya",
        "menikah", "hamil", "selamat dari",
    ),
    "en": (
        "turns out", "finally", "at last", "died", "dies", "killed", "dead",
        "the killer", "murderer", "the secret", "married", "marries", "pregnant",
        "survived", "survives",
    ),
}
HOOK_MAX_CHARS = 220
BLURB_MIN_WORDS = 150
BLURB_MAX_WORDS = 200


def _drop_placeholder(text):
    """Return an empty string for template filler such as '[Tulis blurb ...]'."""
    text = (text or "").strip()
    if text.startswith("[") and text.endswith("]") and "\n" not in text:
        return ""
    return text


def _plain_prose(text):
    """Turn Markdown prose into paste-ready text for a platform field."""
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", text or "")
    text = re.sub(r"[*_`]{1,3}", "", text)
    text = re.sub(r"^#+\s*", "", text, flags=re.M)
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.M)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _cut_at_sentence(text, limit):
    """Cut at a sentence boundary at or below `limit` characters."""
    text = text.strip()
    if not limit or len(text) <= limit:
        return text, False
    head = text[:limit]
    stop = max(head.rfind(". "), head.rfind("? "), head.rfind("! "))
    if stop >= limit // 3:
        return head[:stop + 1].strip(), True
    space = head.rfind(" ")
    return (head[:space] if space > 0 else head).strip(), True


def _chapter_hook(text, limit=HOOK_MAX_CHARS):
    """Quote the closing sentences of one chapter, never the next chapter."""
    body = re.sub(r"^#\s+.*\n?", "", text or "", count=1, flags=re.M)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    if not paragraphs:
        return ""
    tail = re.sub(r"\s+", " ", paragraphs[-1]).strip()
    tail = re.sub(r"^>\s*", "", tail)
    if len(tail) <= limit:
        return tail
    sentences = re.split(r"(?<=[.!?\u2026])\s+", tail)
    hook = ""
    for sentence in reversed(sentences):
        candidate = (sentence + " " + hook).strip()
        if len(candidate) > limit:
            break
        hook = candidate
    return hook or _cut_at_sentence(tail, limit)[0]


def _tension_map(cfg):
    """Read `bab-NN: score` pairs from bible/tension.md."""
    path = cfg["_akar"] / "bible" / "tension.md"
    scores = {}
    if not path.exists():
        return scores
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*#?\s*bab[-_ ]?(\d+)\s*[:=]\s*(\d+(?:[.,]\d+)?)", line,
                     re.IGNORECASE)
        if m:
            scores[int(m.group(1))] = float(m.group(2).replace(",", "."))
    return scores


def _spoiler_words(cfg):
    """Built-in markers for the manuscript language, plus the writer's own list."""
    bahasa = (cfg.get("language") or messages.DEFAULT).split("-")[0].lower()
    bawaan = SPOILER_WORDS.get(bahasa, SPOILER_WORDS["id"])
    tambahan = cfg.get("spoiler_words") or []
    if not isinstance(tambahan, list) or not all(isinstance(x, str) for x in tambahan):
        sys.exit(messages.t("pub.spoiler_words_invalid"))
    return bawaan + tuple(x.strip().lower() for x in tambahan if x.strip())


def _spoiler_warnings(blurb, cfg):
    """Deterministic spoiler lint: a prompt to check, not a verdict."""
    doc = lambda key, **values: messages.render(cfg.get("language") or messages.DEFAULT, key, **values)  # noqa: E731
    warnings = []
    text = (blurb or "").lower()
    for word in _spoiler_words(cfg):
        if word in text:
            warnings.append(doc("doc.sinopsis.spoiler_word", kata=word))
    threads = cfg["_akar"] / "bible" / "plot-threads.md"
    if threads.exists():
        for line in threads.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 4:
                continue
            status = cells[-1].lower()
            thread = cells[0].strip("* ")
            if not thread or thread.lower().startswith("benang"):
                continue
            if status in {"selesai", "tertutup", "ditutup"} and thread.lower() in text:
                warnings.append(doc("doc.sinopsis.spoiler_thread", benang=thread))
    return warnings


def _blurb_sources(cfg):
    """Read the writer's blurb and logline; never invent either one.

    Returns (blurb, logline, had_links). Links are stripped from the blurb but
    reported, because Wattpad and RoyalRoad reject them in a description.
    """
    def read(key, default):
        path = cfg["_akar"] / cfg.get(key, default)
        return path.read_text(encoding="utf-8").strip() if path.exists() else ""

    raw = _drop_placeholder(read("blurb", "bible/blurb.md"))
    had_links = bool(re.search(r"https?://|www\.|\]\([^)]+\)", raw, re.IGNORECASE))
    blurb = _plain_prose(raw)
    logline = _plain_prose(_drop_placeholder(read("logline", "bible/logline.md")))
    if not logline and blurb:
        first = re.search(r"^(.+?[.!?])\s", blurb)
        logline = first.group(1).strip() if first else blurb.split("\n")[0]
    return blurb, logline, had_links


def _advice_row(profile, entry, tension, premium_start):
    """Decide free or paid for one chapter, with a one-line reason."""
    model = str(profile.get("monetisasi") or "")
    number = _as_int(entry.get("nomor"))
    words = _as_int(entry.get("kata_bab")) or _as_int(entry.get("kata"))
    score = tension.get(number)
    score_text = f"{score:g}" if score is not None else "-"
    if model == "undangan":
        return score_text, "gratis", "Wattpad tidak punya kunci bab; uang lewat program undangan."
    if model == "donasi":
        return score_text, "gratis", "RoyalRoad tidak menjual bab; dukungan lewat donasi."
    if model == "satuan-paket":
        if number <= 3:
            return score_text, "gratis", "Tiga bab pertama jadi contoh gratis."
        return score_text, "berbayar", "Jual satuan atau paket per arc setelah bab 3."
    if model == "premium":
        if premium_start is None:
            return score_text, "gratis", "Belum 30 bab; tahan gratis dulu."
        if number < premium_start:
            return score_text, "gratis", f"Gratis sampai bab {premium_start - 1} agar pembaca terikat."
        coins = max(1, (words + 199) // 200)
        return score_text, f"premium ({coins} koin)", f"{words} kata, dihitung per 200 kata."
    return score_text, "gratis", "Profil ini belum menentukan model monetisasi."


def _premium_start(entries, tension):
    """First paid chapter for WebNovel, or None while the free block is short.

    Community practice keeps 30 to 50 chapters free so readers are invested
    before the first premium chapter, which cannot be moved afterwards.
    """
    if not entries:
        return None
    numbers = sorted(_as_int(e.get("nomor")) for e in entries)
    if numbers[-1] < 30:
        return None
    weighted = [(n, tension.get(n)) for n in numbers if n >= 30
                and tension.get(n) is not None]
    if not weighted:
        return 30
    peak = max(score for _, score in weighted)
    return min(n for n, score in weighted if score == peak)


def _advice_markdown(profile, profile_name, entries, tension):
    """Free and paid advice per chapter, derived from data the writer owns."""
    platform = profile.get("nama") or profile_name
    model = str(profile.get("monetisasi") or "belum ditentukan")
    start = _premium_start(entries, tension) if model == "premium" else 0
    lines = [
        f"# Saran gratis dan berbayar: {platform}",
        "",
        f"Model monetisasi profil: {model}.",
        "Dasar: skor tension dari `bible/tension.md`, panjang bab, dan aturan "
        "platform. Saran ini bahan keputusan penulis, bukan janji pendapatan.",
        "",
        "| Bab | Kata | Tension | Keputusan | Alasan |",
        "|---|---|---|---|---|",
    ]
    for entry in sorted(entries, key=lambda e: _as_int(e.get("nomor"))):
        score_text, verdict, reason = _advice_row(profile, entry, tension, start)
        lines.append(f"| {_as_int(entry.get('nomor'))} | "
                     f"{_as_int(entry.get('kata_bab'))} | {score_text} | "
                     f"{verdict} | {reason} |")
    if model == "premium":
        if start is None:
            lines += ["", "Belum 30 bab. Biarkan semua gratis sampai blok gratis "
                          "cukup panjang; bab premium pertama tidak bisa dipindah "
                          "setelah ditetapkan."]
        else:
            lines += ["", f"Premium pertama disarankan di bab {start}: bab dengan "
                          "tension tertinggi setelah bab 30. Bab premium pertama "
                          "tidak bisa dipindah setelah ditetapkan."]
    if not tension:
        lines += ["", "Catatan: `bible/tension.md` belum berisi skor. Saran "
                       "memakai urutan bab saja; isi skor tension agar alasannya kuat."]
    return "\n".join(lines) + "\n"


def cmd_sinopsis(args):
    """Write per-platform public blurbs and a per-chapter hook list."""
    cfg = load_config(args.dir)
    doc = lambda key, **values: messages.render(cfg.get("language") or messages.DEFAULT, key, **values)  # noqa: E731
    blurb, logline, had_links = _blurb_sources(cfg)
    hooks = []
    for path in chapter_files(cfg):
        raw = path.read_text(encoding="utf-8")
        hook = _chapter_hook(raw)
        if hook:
            hooks.append((chapter_number(path), _serial_title(raw, cfg), hook))
    hook_lines = [doc("doc.sinopsis.hooks_title"), "",
                  doc("doc.sinopsis.hooks_intro"), ""]
    for number, title, hook in hooks:
        # Untitled chapters would read "## Bab 1 — Bab"; drop the repeated word.
        shown_title = "" if title == doc("doc.serial.untitled") else title
        heading = (doc("doc.sinopsis.hook_heading", nomor=number, judul=shown_title) if shown_title
                   else doc("doc.sinopsis.hook_heading_bare", nomor=number))
        hook_lines += [heading, "", f"> {hook}", ""]
    out = cfg["_akar"] / cfg["output"] / "sinopsis"
    hook_path = out / "pancingan.md"
    _write_safe(hook_path, "\n".join(hook_lines).rstrip() + "\n",
                getattr(args, "force", False))
    print(messages.t("sinopsis.pancingan", path=hook_path))

    name = (getattr(args, "profil", "") or "").strip()
    names = [name] if name else serial_profile_names(cfg)
    common = []
    if not blurb:
        common.append(doc("doc.sinopsis.no_blurb"))
    if not logline:
        common.append(doc("doc.sinopsis.no_logline"))
    if not hooks:
        common.append(doc("doc.sinopsis.no_chapters"))

    for profile_name in names:
        profile = _serial_profile(cfg, profile_name)
        platform = profile.get("nama") or profile_name
        limit = _as_int(profile.get("batas_sinopsis"))
        minimum = _as_int(profile.get("sinopsis_min"))
        public, cut = _cut_at_sentence(blurb, limit)
        length = len(public)
        lines = [doc("doc.sinopsis.title", platform=platform), ""]
        if limit:
            lines.append(doc(
                "doc.sinopsis.limit",
                limit=limit,
                panjang=length,
                dipotong=doc("doc.sinopsis.cut_suffix") if cut else "",
            ))
        else:
            lines.append(doc("doc.sinopsis.no_limit", panjang=length))
        if minimum:
            lines.append(doc("doc.sinopsis.minimum", minimum=minimum))
        lines += ["", doc("doc.sinopsis.logline_heading"), "",
                  logline or doc("doc.sinopsis.logline_ph"),
                  "", doc("doc.sinopsis.blurb_heading"), "",
                  public or doc("doc.sinopsis.blurb_ph"),
                  ""]
        words = len(public.split())
        enough = BLURB_MIN_WORDS <= words <= BLURB_MAX_WORDS
        lines += [doc("doc.sinopsis.notes_heading"), "",
                  doc(
                      "doc.sinopsis.notes",
                      kata=words,
                      min=BLURB_MIN_WORDS,
                      max=BLURB_MAX_WORDS,
                      status=doc("doc.sinopsis.enough") if enough else doc("doc.sinopsis.check"),
                  ), ""]
        warnings = list(common)
        if had_links and profile.get("tanpa_tautan"):
            warnings.append(doc("doc.sinopsis.dropped_links"))
        if minimum and length < minimum:
            warnings.append(doc("doc.sinopsis.below_minimum", panjang=length, minimum=minimum))
        warnings += _spoiler_warnings(blurb, cfg)
        lines += [doc("doc.sinopsis.warnings_heading"), ""]
        lines += [f"- {w}" for w in warnings] or [doc("doc.sinopsis.no_warnings")]
        target = out / f"{profile_name}.md"
        _write_safe(target, "\n".join(lines).rstrip() + "\n",
                    getattr(args, "force", False))
        print(messages.t("sinopsis.saved", profil=profile_name, path=target))
    if not blurb:
        print(messages.t("sinopsis.skeleton"))
    return 0

def check(cfg):
    pub = load_publishing(cfg)
    akar = cfg["_akar"]
    _, _, pub_path = _project_paths(akar)
    print(
        messages.t(
            "pub.check_publishing_json",
            tanda=messages.t("pub.status_ok") if pub_path.exists() else messages.t("pub.status_warn"),
        )
    )
    cover = akar / pub["cover"]
    if cover.exists():
        ukuran = image_size(cover)
        if ukuran:
            w, h = ukuran
            tanda = messages.t("pub.status_ok") if w >= 1200 and h >= 1800 else messages.t("pub.status_warn")
            print(messages.t("pub.cover_size", tanda=tanda, w=w, h=h))
        else:
            print(messages.t("pub.cover_unreadable", cover=cover))
    else:
        print(messages.t("pub.cover_missing"))
    jenis, _ = find_epubcheck()
    print(messages.t("pub.check_epubcheck", tanda=messages.t("pub.status_ok") if jenis else messages.t("pub.status_warn")))
    mesin = pdf_engine()
    print(
        messages.t(
            "pub.check_pdf",
            tanda=messages.t("pub.status_ok") if mesin else messages.t("pub.status_warn"),
            mesin=mesin or messages.t("pub.none"),
        )
    )


# ------------------------------------------------------------- commands

def cmd_package(args):
    cfg = load_config(args.dir)
    pub = load_publishing(cfg)
    out = cfg["_akar"] / cfg["output"]
    out.mkdir(exist_ok=True)
    depan = front_matter(cfg, pub) or messages.render(cfg.get("language") or messages.DEFAULT, "doc.placeholder.front")
    belakang = back_matter(cfg, pub) or messages.render(cfg.get("language") or messages.DEFAULT, "doc.placeholder.back")
    _write_safe(out / "materi-depan.md", depan, getattr(args, "force", False))
    _write_safe(out / "materi-belakang.md", belakang, getattr(args, "force", False))
    print(messages.t("pub.front_matter", path=out / "materi-depan.md"))
    print(messages.t("pub.back_matter", path=out / "materi-belakang.md"))
    kurang = [k for k in ("isbn", "publisher", "bisac", "keywords", "author_bio")
              if not pub.get(k)]
    if kurang:
        print(messages.t("pub.missing_items", daftar=", ".join(kurang)))
    return 0


def cmd_report(args):
    cfg = load_config(args.dir)
    doc = lambda key, **values: messages.render(cfg.get("language") or messages.DEFAULT, key, **values)  # noqa: E731
    bab = chapter_files(cfg)
    if not bab:
        sys.exit(messages.t("pub.no_chapters"))
    lines = [doc("doc.report.title"), ""]
    lines += [doc("doc.report.columns"), "|---|---:|---:|---:|---:|"]
    total = 0
    chapter_words = []
    for p in bab:
        t = p.read_text(encoding="utf-8")
        m = text_metrics(t)
        total += m["kata"]
        chapter_words.append((p.name, m["kata"]))
        lines.append(f"| {p.stem} | {m['kata']} | {m['kalimat']} | {m['rata']:.1f} | {len(dialog(t))} |")

    rata = total / len(bab)
    menit = total / 220
    lines += ["", doc("doc.report.total", kata=total, menit=f"{menit:.0f}"), "",
              doc("doc.report.average", rata=f"{rata:.0f}"), ""]

    timpang = [(n, k) for n, k in chapter_words if k > rata * 1.25 or k < rata * 0.75]
    if timpang:
        lines += [doc("doc.report.unbalanced"), ""]
        for n, k in timpang:
            lines.append(doc("doc.report.unbalanced_item", nama=n, kata=k, rasio=f"{k / rata:.2f}"))
        lines.append("")

    pt = cfg["_akar"] / "bible" / "plot-threads.md"
    if pt.exists():
        terbuka = [x.strip() for x in pt.read_text(encoding="utf-8").splitlines()
                   if x.strip().startswith("|") and "terbuka" in x.lower()
                   and "---" not in x]
        lines += [doc("doc.report.open_threads"), ""]
        lines += terbuka or [doc("doc.report.none")]
        lines.append("")

    riset_dir = cfg["_akar"] / "bible" / "riset"
    if riset_dir.exists():
        entri = []
        for berkas in sorted(riset_dir.glob("*.md")):
            if berkas.name == "_template.md" or berkas.name.startswith("bab-"):
                continue
            content = berkas.read_text(encoding="utf-8")

            def get_field(label, teks=content):
                m = re.search(rf"^-\s*{re.escape(label)}\s*:\s*(.+)$", teks, re.M | re.I)
                return m.group(1).strip() if m else ""

            entri.append((berkas.name, get_field("Status").lower(), get_field("Dipakai di")))
        if entri:
            lines += [doc("doc.report.research"), ""]
            counts = {}
            for _, status, _ in entri:
                key = status or "belum diisi"
                counts[key] = counts.get(key, 0) + 1
            for key in ("terverifikasi", "perlu cek", "asumsi", "belum diisi"):
                if key in counts:
                    lines.append(doc("doc.report.research_count", status=key, jumlah=counts[key]))
            perlu = [(n, d) for n, s, d in entri if s == "perlu cek"]
            if perlu:
                lines.append("")
                lines.append(doc("doc.report.needs_check"))
                for n, d in perlu:
                    lines.append(doc("doc.report.research_item", nama=n, lokasi=d or doc("doc.report.chapter_missing")))
            lines.append("")

    teks = "\n".join(lines)
    out = cfg["_akar"] / cfg["output"] / "laporan.md"
    write_atomic(out, teks + "\n")
    print(teks)
    print(messages.t("pub.saved_to", path=out))
    return 0


def validate_epub(epub):
    """Run epubcheck on one file. Returns (status, output); status None if absent."""
    jenis, path = find_epubcheck()
    if jenis == "jar":
        cmd = ["java", "-jar", path, str(epub)]
    elif jenis == "exe":
        cmd = [path, str(epub)]
    else:
        return None, ""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=PANDOC_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, messages.t("pub.pandoc_timeout")
    keluaran = (result.stdout or "") + (result.stderr or "")
    ok = result.returncode == 0 and ("No errors" in keluaran or "0 errors" in keluaran)
    return ok, keluaran


def cmd_validate(args):
    cfg = load_config(args.dir)
    name = cfg.get("basename", "buku")
    epub = cfg["_akar"] / cfg["output"] / f"{name}.epub"
    if not epub.exists():
        sys.exit(messages.t("pub.no_epub", nama=name))
    ok, keluaran = validate_epub(epub)
    if ok is None:
        print(messages.t("pub.epubcheck_missing"))
        return 2
    print(keluaran[-4000:])
    print(
        messages.t(
            "pub.epub_status",
            status=messages.t("pub.valid") if ok else messages.t("pub.problem"),
        )
    )
    return 0 if ok else 1


PDF_RUNNING_HEAD = r"""
\widowpenalty=10000
\clubpenalty=10000
\usepackage{fancyhdr}
\pagestyle{fancy}
\fancyhf{}
\fancyhead[LE,RO]{\thepage}
\fancyhead[RE]{\nouppercase{\leftmark}}
\fancyhead[LO]{\nouppercase{\rightmark}}
\renewcommand{\headrulewidth}{0.4pt}
"""

PDF_CROP_PREAMBLE = r"""
\usepackage{eso-pic}
"""


def _pdf_crop_marks(trim_w_cm, trim_h_cm, paper_w_cm=21.0, paper_h_cm=29.7):
    """Draw four corner marks around the trim box on an A4 sheet.

    The crop package keeps the PDF page at trim size, so printers get no marks.
    Here the page stays A4 and the marks sit where the blade should cut.
    """
    w, h = trim_w_cm * 10, trim_h_cm * 10
    left = (paper_w_cm * 10 - w) / 2
    bottom = (paper_h_cm * 10 - h) / 2
    top, right = bottom + h, left + w
    garis = []
    for x, arah in ((left, -1), (right, 1)):
        for y, arah_y in ((bottom, -1), (top, 1)):
            garis.append(f"\\put({x:.2f},{y:.2f}){{\\line({arah},0){{4}}}}")
            garis.append(f"\\put({x:.2f},{y:.2f}){{\\line(0,{arah_y}){{4}}}}")
    return ("\n\\AddToShipoutPictureBG{%\n"
            " \\setlength{\\unitlength}{1mm}%\n"
            " \\begin{picture}(0,0)\n  "
            + "\n  ".join(garis)
            + "\n \\end{picture}}\n")


def _pdf_classoption(pub):
    """Chapters open on a right page unless the project asks otherwise."""
    start = str(pub.get("pdf_chapter_start") or "right").lower()
    return "openany" if start in {"any", "kiri", "verso", "left"} else "openright"


def cmd_pdf(args):
    cfg = load_config(args.dir)
    pub = load_publishing(cfg)
    if not shutil.which("pandoc"):
        print(messages.t("pub.pandoc_missing"))
        return 2
    engine = pdf_engine()
    if not engine:
        print(messages.t("pub.pdf_engine_missing"))
        return 2

    trim = pub.get("trim", {})
    bleed = float(pub.get("bleed_mm", 0) or 0)
    crop = bool(pub.get("crop_marks")) or bleed > 0
    w = float(trim.get("width_cm", 13.0))
    h = float(trim.get("height_cm", 19.0))
    if not crop:
        w += 2 * bleed / 10
        h += 2 * bleed / 10
    gutter = float(pub.get("gutter_mm", 0) or 0)
    content = assemble_body(cfg, pub)
    out = cfg["_akar"] / cfg["output"]
    out.mkdir(exist_ok=True)

    target = out / f"{cfg.get('basename', 'buku')}-cetak.pdf"
    log_path = out / f"{cfg.get('basename', 'buku')}-cetak.latex.log"
    with tempfile.TemporaryDirectory() as tmp:
        body = Path(tmp) / "isi.md"
        body.write_text(content, encoding="utf-8")
        header = Path(tmp) / "kepala.tex"
        kepala = PDF_RUNNING_HEAD
        if crop:
            kepala += PDF_CROP_PREAMBLE + _pdf_crop_marks(w, h)
        header.write_text(kepala, encoding="utf-8")
        if crop:
            # A4 sheet, trim block centred, marks at the cut line.
            geometry = (f"paperwidth=21cm,paperheight=29.7cm,"
                        f"left={(21 - w) / 2:.3f}cm,right={(21 - w) / 2:.3f}cm,"
                        f"top={(29.7 - h) / 2:.3f}cm,bottom={(29.7 - h) / 2:.3f}cm")
        else:
            geometry = (f"paperwidth={w}cm,paperheight={h}cm,"
                        "top=2cm,bottom=2cm,inner=2cm,outer=1.5cm")
        if gutter:
            geometry += f",bindingoffset={gutter}mm"
        cmd = [
            "pandoc", str(body), "-o", str(target),
            "--pdf-engine", engine,
            "-H", str(header),
            "--metadata", f"title={cfg['title']}",
            "--metadata", f"author={cfg['author']}",
            "-V", f"geometry:{geometry}",
            "-V", "fontsize=11pt",
            "-V", "documentclass=book",
            "-V", f"classoption={_pdf_classoption(pub)}",
        ]
        font = None
        dipilih = str(cfg.get("pdf_font") or "").strip()
        if shutil.which("fc-list"):
            font_list = subprocess.run(["fc-list"], capture_output=True, text=True,
                                       timeout=10).stdout
            if dipilih and dipilih in font_list:
                font = dipilih
            elif "DejaVu Serif" in font_list:
                font = "DejaVu Serif"
        if font:
            cmd += ["-V", f"mainfont={font}", "-V", "monofont=DejaVu Sans Mono"]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True,
                                    timeout=PANDOC_TIMEOUT)
        except subprocess.TimeoutExpired:
            write_atomic(log_path, messages.t("pub.pandoc_timeout") + "\n")
            print(messages.t("pub.pdf_failed"))
            print(messages.t("pub.pdf_log", path=log_path))
            return 1
        if result.returncode != 0 or not target.exists():
            log = "$ " + " ".join(shlex.quote(x) for x in cmd) + "\n\n"
            log += (result.stdout or "") + "\n" + (result.stderr or "") + "\n"
            write_atomic(log_path, log)
            print(messages.t("pub.pdf_failed"))
            print(messages.t("pub.pdf_log", path=log_path))
            return 1
    log_path.unlink(missing_ok=True)
    print(messages.t("pub.pdf_written", path=target, ukuran=target.stat().st_size))
    if crop:
        print(messages.t("pub.pdf_crop_marks", w=f"{w:g}", h=f"{h:g}"))
        if bleed:
            print(messages.t("pub.pdf_bleed", mm=f"{bleed:g}"))
    else:
        print(messages.t("pub.pdf_no_marks"))
    if gutter:
        print(messages.t("pub.pdf_gutter", mm=f"{gutter:g}"))
    return 0


def cmd_pitch(args):
    cfg = load_config(args.dir)
    pub = load_publishing(cfg)
    akar = cfg["_akar"]
    doc = lambda key, **values: messages.render(cfg.get("language") or messages.DEFAULT, key, **values)  # noqa: E731

    def get_field(key, bawaan):
        p = akar / cfg.get(key, bawaan)
        return p.read_text(encoding="utf-8").strip() if p.exists() else ""

    blurb = get_field("blurb", "bible/blurb.md")
    logline = get_field("logline", "bible/logline.md")
    sinopsis = get_field("synopsis", "bible/synopsis.md")

    bab = chapter_files(cfg)
    total = sum(len(x.read_text(encoding="utf-8").split()) for x in bab)
    def as_list(value):
        if isinstance(value, str):
            return [value] if value.strip() else []
        return list(value or [])

    sinopsis_tampil = sinopsis or doc("doc.pitch.sinopsis")
    bisac = ", ".join(as_list(pub.get("bisac"))) or doc("doc.pitch.bisac_ph")
    keywords = ", ".join(as_list(pub.get("keywords"))) or doc("doc.pitch.keywords_ph")
    bio = pub.get("author_bio") or doc("doc.pitch.bio_ph")

    content = doc(
        "doc.pitch.body",
        judul=cfg["title"],
        penulis=cfg["author"],
        logline=logline or doc("doc.pitch.logline_ph"),
        blurb=blurb or doc("doc.pitch.blurb_ph"),
        sinopsis=sinopsis_tampil,
        bisac=bisac,
        kata_kunci=keywords,
        total=total,
        bio=bio,
    )
    out = akar / cfg["output"] / "pitch.md"
    write_atomic(out, content)
    print(messages.t("pub.pitch_path", path=out))
    if pub.get("bisac"):
        print(messages.t("pub.pitch_summary", kata=total, bab=len(bab), bisac=bisac))
    else:
        # No BISAC yet: say nothing rather than print the doc's "[fill in BISAC]" marker.
        print(messages.t("pub.pitch_summary_nobisac", kata=total, bab=len(bab)))
    return 0


def register(sub):
    p = sub.add_parser(
        "sinopsis",
        help=messages.t("help.sinopsis.help"),
        description=(
            messages.t("help.sinopsis.description")
        ),
        epilog=(
            messages.t("help.sinopsis.epilog")
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--profil", default="",
                   help=messages.t("help.sinopsis.profil"))
    p.add_argument("--force", action="store_true",
                   help=messages.t("help.sinopsis.force"))
    p.set_defaults(func=cmd_sinopsis)

    p = sub.add_parser(
        "pitch",
        help=messages.t("help.pitch.help"),
        description=messages.t("help.pitch.description"),
        epilog=messages.t("help.pitch.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.set_defaults(func=cmd_pitch)

    p = sub.add_parser(
        "package",
        help=messages.t("help.package.help"),
        description=messages.t("help.package.description"),
        epilog=messages.t("help.package.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--force", action="store_true",
                   help=messages.t("help.package.force"))
    p.set_defaults(func=cmd_package)

    p = sub.add_parser(
        "report",
        help=messages.t("help.report.help"),
        description=messages.t("help.report.description"),
        epilog=messages.t("help.report.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.set_defaults(func=cmd_report)

    p = sub.add_parser(
        "validate",
        help=messages.t("help.validate.help"),
        description=messages.t("help.validate.description"),
        epilog=messages.t("help.validate.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser(
        "pdf",
        help=messages.t("help.pdf.help"),
        description=messages.t("help.pdf.description"),
        epilog=messages.t("help.pdf.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.set_defaults(func=cmd_pdf)

    p = sub.add_parser(
        "serial",
        help=messages.t("help.serial.help"),
        description=messages.t("help.serial.description"),
        epilog=(
            messages.t("help.serial.epilog")
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("bab", type=int, help=messages.t("help.serial.bab"))
    p.add_argument("--format", choices=("html", "pdf"), default="html", help=messages.t("help.serial.format"))
    p.add_argument("--profil", default="karyakarsa", help=messages.t("help.serial.profil"))
    p.add_argument("--force", action="store_true",
                   help=messages.t("help.serial.force"))
    p.set_defaults(func=cmd_serial)
