"""Terminal messages in the project language (decision K-2).

Catalogs live in `data/messages/<code>.json`. Message keys are English and are
never matched against text. Language comes from `--lang`, then `NOVEL_LANG`,
then the project file (`language`), then `id`. Project data (file names, command
names, headings a writer typed) is passed in as arguments and is never
translated.
"""

# language: en

import json
import os
import sys
from pathlib import Path

DEFAULT = "id"
CODES = ("id", "en")
_ACTIVE = DEFAULT
_CATALOG = {}


def _catalog_dir():
    candidates = [
        Path(__file__).resolve().parent / "data" / "messages",
    ]
    # Cadangan: `messages` bisa dimuat sendirian (mis. dari finder editable
    # lama) tanpa akar repo di sys.path. Impor malas supaya modul ini tetap
    # bisa berdiri sendiri, dan jatuh ke jalur di samping berkas bila
    # `project_paths` tak terjangkau.
    try:
        import project_paths
        akar_paket = project_paths.data_share_dirs()
    except ImportError:  # pragma: no cover - hanya pada pemuatan terpisah
        akar_paket = []
    for akar in akar_paket:
        candidates.append(akar / "data" / "messages")
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


def _load():
    catalog = {}
    for code in CODES:
        path = _catalog_dir() / f"{code}.json"
        if path.exists():
            try:
                catalog[code] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                catalog[code] = {}
    return catalog


CATALOG = _load()


def active():
    return _ACTIVE


def use(code):
    """Switch the message language; unknown codes fall back to `id`."""
    global _ACTIVE, _CATALOG
    code = (code or "").strip().lower()
    if code.split("-")[0] not in CATALOG or not CATALOG.get(code.split("-")[0]):
        code = DEFAULT
    else:
        code = code.split("-")[0]
    _ACTIVE = code
    _CATALOG = CATALOG.get(code, {})


_EXPLICIT = None   # from --lang or NOVEL_LANG; beats the project setting


def begin(flag=None):
    """Reset per-invocation state and remember an explicit `--lang`.

    `novel.run()` executes many commands in one process (tests, Web UI), so
    the explicit request must not survive into the next invocation.
    """
    global _EXPLICIT
    _EXPLICIT = flag or os.environ.get("NOVEL_LANG") or None
    return _EXPLICIT


def select(flag=None, project=None):
    """Pick the language: --lang, NOVEL_LANG, the project file, then `id`.

    An explicit request is remembered so a loader that runs later with only
    the project value cannot override it.
    """
    global _EXPLICIT
    explicit = flag or os.environ.get("NOVEL_LANG")
    if explicit:
        _EXPLICIT = explicit
    chosen = _EXPLICIT or project
    if chosen:
        use(chosen)
    else:
        use(DEFAULT)
    return _ACTIVE


def use_project(project=None):
    """Pick the language from the project alone; an explicit --lang still wins.

    Loaders call this directly (Web UI, tests), so it must not re-read
    NOVEL_LANG over an explicit flag the way `select` would.
    """
    use(_EXPLICIT or os.environ.get("NOVEL_LANG") or project or DEFAULT)
    return _ACTIVE


def project_language(root):
    """Bahasa proyek dari `.ncw/project.json` atau `novel.json` lama."""
    try:
        import project_paths
    except ImportError:  # pragma: no cover - dipakai saat dimuat terpisah
        project_paths = None
    if project_paths is not None:
        meta, _ = project_paths.load_project(root)
        value = meta.get("language")
        return value if isinstance(value, str) and value.strip() else None
    try:
        data = json.loads((Path(root) / "novel.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = data.get("language")
    return value if isinstance(value, str) and value.strip() else None


def _template(key):
    if not _CATALOG:
        use(DEFAULT)
    fallback = CATALOG.get(DEFAULT, {})
    return _CATALOG.get(key) or fallback.get(key) or key


def t(key, **values):
    text = _template(key)
    try:
        return text.format(**values)
    except (KeyError, IndexError):
        return text


def render(code, key, **values):
    """Message in an explicit language, independent of the one in use.

    Document bodies follow the manuscript language (the project file's `language`), not the
    interface language: an English-speaking writer working on an Indonesian novel
    still wants an Indonesian report, and an English novel should not get Indonesian
    headings just because the terminal was left at its default.
    """
    catalog = CATALOG.get((code or "").split("-")[0].lower()) or {}
    text = catalog.get(key) or CATALOG.get(DEFAULT, {}).get(key) or key
    try:
        return text.format(**values)
    except (KeyError, IndexError):
        return text
