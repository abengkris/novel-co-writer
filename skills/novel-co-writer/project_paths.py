# language: en
"""Single source of truth for novel project file locations.

A new project keeps configuration, UI workspace state, and snapshot history in
a ``.ncw/`` directory at the novel root (the ``.obsidian/`` pattern), so the
whole book folder can move between machines and Git repositories without
losing configuration. Old projects without ``.ncw/`` are still read and written
in their old locations at the project root, with no migration needed first.

This module deliberately uses only the standard library and imports no other
project module, so ``novel.py``, ``webui.py``, ``writer.py``, and
``publishing.py`` can share it without breaking the import boundaries.

Only ``pathlib``, ``json``, and ``os`` are needed here.
"""

import json
import os
import sys
from pathlib import Path

try:
    import sysconfig
except ImportError:  # pragma: no cover - stdlib is always present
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

#: Lines that must exist in ``.ncw/.gitignore``. UI state and secrets must not
#: be committed: scroll/fold diffs are noisy and keys leak.
GITIGNORE_LINES = ("workspace.json", "history/", "secrets.env", "usage.jsonl")


def data_share_dirs():
    """Package data-file directories, ordered most-likely-present first.

    ``pip`` puts data-files in Python's "data" scheme, which on Debian/Ubuntu
    is rooted at ``/usr/local`` even though ``sys.prefix`` is ``/usr``. That is
    why ``sysconfig`` is tried first; ``sys.prefix/share`` is still appended as
    a fallback for other prefixes (venv, Termux, macOS).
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

#: ``workspace.json`` keys that may be set via ``PUT /api/workspace``.
WORKSPACE_KEYS = (
    "theme", "font", "prose_size", "prose_leading", "prose_measure",
    "typewriter", "diction_check", "binder_collapsed", "active_chapter",
    "active_scene", "ignored_findings", "ai_disclosure",
)


class ProjectPaths:
    """Absolute project file paths for one layout mode.

    ``mode`` is ``"ncw"`` when ``.ncw/`` exists, otherwise ``"legacy"``.
    The ``legacy_*`` attributes always point at the old location, so migration
    can clean up the source files without guessing.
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
            # Legacy mode: everything at the root, exactly as before `.ncw/` existed.
            self.project_file = self.legacy_novel_file
            self.codex_file = self.legacy_novel_file
            self.publishing_file = self.legacy_publishing_file
            self.workspace_file = self.ncw_dir / WORKSPACE_FILE
            self.history_dir = self.legacy_history_dir
            self.secrets_file = self.ncw_dir / SECRETS_FILE

    # -- convenience ------------------------------------------------------
    @property
    def is_legacy(self):
        return self.mode == "legacy"

    @property
    def has_ncw(self):
        return self.mode == "ncw"

    def as_dict(self):
        return {nama: getattr(self, nama) for nama in self.__slots__}

    def __repr__(self):  # pragma: no cover - debug helper
        return "ProjectPaths(root=%r, mode=%r)" % (str(self.root), self.mode)


def has_ncw(root):
    """True when ``<root>/.ncw`` exists as a directory."""
    return (Path(root) / NCW_DIR).is_dir()


def resolve_paths(root):
    """Choose the ``.ncw/`` or legacy layout for ``root``.

    ``.ncw/`` wins as soon as it exists. An old project that still has
    ``novel.json`` at the root keeps using the legacy paths, including
    ``.novel_history/``.
    """
    return ProjectPaths(root, "ncw" if has_ncw(root) else "legacy")


# ---------------------------------------------------------------- JSON I/O

def read_json(path, default=None):
    """Read JSON; return ``default`` when the file is missing or broken."""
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
    """Write JSON atomically: tmp in the same folder, then ``os.replace``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    tmp = path.with_name("." + path.name + ".ncw-tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return path


# ---------------------------------------------------------------- `.ncw/`

def ensure_ncw_gitignore(ncw_dir):
    """Create/complete ``.ncw/.gitignore`` without removing user lines.

    Idempotent: called every time ``.ncw/`` is created or the workspace is
    saved, and only adds lines that are not there yet.
    """
    ncw_dir = Path(ncw_dir)
    ncw_dir.mkdir(parents=True, exist_ok=True)
    jalur = ncw_dir / ".gitignore"
    previous = []
    if jalur.is_file():
        try:
            previous = jalur.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            previous = []
    ada = {b.strip() for b in previous}
    tambah = [b for b in GITIGNORE_LINES if b not in ada]
    if not tambah and jalur.is_file():
        return jalur
    content = "\n".join(previous + tambah).strip() + "\n"
    tmp = jalur.with_name(jalur.name + ".ncw-tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    os.replace(tmp, jalur)
    return jalur


def init_ncw(root):
    """Prepare an empty ``.ncw/`` skeleton together with its ``.gitignore``."""
    ncw_dir = Path(root) / NCW_DIR
    ncw_dir.mkdir(parents=True, exist_ok=True)
    (ncw_dir / HISTORY_DIR).mkdir(parents=True, exist_ok=True)
    ensure_ncw_gitignore(ncw_dir)
    return ncw_dir


# ------------------------------------------------------- project read/write

def load_project(root):
    """Return ``(metadata, codex)`` from the currently active mode.

    In ``.ncw/`` mode metadata and codex are two separate files. In legacy
    mode both are still merged in ``novel.json`` under the ``codex`` key.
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
    """Write project metadata. In legacy mode, the old codex is preserved."""
    jalur = resolve_paths(root)
    if jalur.has_ncw:
        return write_json(jalur.project_file, meta)
    data = dict(meta)
    # `load_project` already split out codex; write it back so legacy mode does
    # not lose entries when the metadata is rewritten.
    _, codex = load_project(root)
    mentah = read_json(jalur.project_file, {})
    if codex or (isinstance(mentah, dict) and "codex" in mentah):
        data["codex"] = codex
    return write_json(jalur.project_file, data)


def save_codex(root, codex):
    """Write codex. ``.ncw/`` mode uses ``codex.json``, legacy mode ``novel.json``."""
    jalur = resolve_paths(root)
    if jalur.has_ncw:
        return write_json(jalur.codex_file, list(codex))
    data = read_json(jalur.project_file, {})
    if not isinstance(data, dict):
        data = {}
    data["codex"] = list(codex)
    return write_json(jalur.project_file, data)


def projects_present(root):
    """True when the folder looks like a project (``.ncw/`` or ``novel.json``)."""
    jalur = resolve_paths(root)
    return jalur.has_ncw or jalur.project_file.is_file()


# ------------------------------------------------------------- env/secrets

def read_env_file(path):
    """``KEY=VALUE`` pairs from a ``.env``-style file; empty when absent."""
    values = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return values
    for line in lines:
        line = line.strip()
        if line.startswith("export "):
            line = line[7:].strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        kunci, content = line.split("=", 1)
        values[kunci.strip()] = content.strip().strip('"').strip("'")
    return values


def project_secrets_file(root):
    """Location of ``.ncw/secrets.env`` (may not exist yet)."""
    return Path(root) / NCW_DIR / SECRETS_FILE
