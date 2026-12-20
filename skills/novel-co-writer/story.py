# language: en
"""Unified, read-only view of a book's story data.

Markdown stays the source of truth: entities come from the stored codex plus
``bible/characters`` and ``bible/world`` headings, timeline lines and plot
threads are parsed from their Markdown tables, and scenes are the files in
``scenes/``. Nothing here writes or migrates data.

Ids are stable and derived from the data that already exists: ``kind:slug``
(``character:arum``). Two entries with the same name get ``-2``, ``-3`` in
file order so a duplicate never silently merges.
"""

import re
from pathlib import Path

import project_paths
import publishing

KINDS = ("character", "location", "lore")


def slug(text):
    base = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return base or "item"


def _unique_id(kind, name, seen):
    base = "%s:%s" % (kind, slug(name))
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else "%s-%d" % (base, n)


def _first_heading(text, fallback):
    for line in str(text or "").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def _load(akar):
    """Load project data with the codex merged in, for direct callers."""
    jalur = project_paths.resolve_paths(akar)
    data = publishing.load_json(jalur.project_file) if jalur.project_file.is_file() else {}
    if not isinstance(data, dict):
        data = {}
    if jalur.has_ncw:
        data = dict(data, codex=(publishing.load_json(jalur.codex_file)
                                 if jalur.codex_file.is_file() else []))
    cfg = publishing.merge(publishing.PROJECT_DEFAULTS, data)
    cfg["_akar"] = Path(akar).resolve()
    return cfg


def _codex_entries(cfg):
    entries = cfg.get("codex") if isinstance(cfg, dict) else None
    if not isinstance(entries, list):
        return []
    return [e for e in entries if isinstance(e, dict) and str(e.get("name") or "").strip()]


def entities(akar, cfg=None):
    """Story entities with stable ids: codex first, then bible headings."""
    akar = Path(akar)
    if cfg is None:
        cfg = _load(akar)
    seen = {}
    result = []
    named = set()

    for item in _codex_entries(cfg):
        name = str(item.get("name") or "").strip()
        kind = str(item.get("type") or "character").strip().lower()
        if kind not in KINDS:
            kind = "character"
        aliases = item.get("aliases") or []
        if isinstance(aliases, str):
            aliases = [a.strip() for a in aliases.split(",") if a.strip()]
        result.append({
            "id": _unique_id(kind, name, seen),
            "kind": kind,
            "name": name,
            "aliases": [str(a).strip() for a in aliases if str(a).strip()],
            "summary": str(item.get("summary") or "").strip(),
            "source": "codex",
        })
        named.add((kind, name.lower()))

    for folder, kind in (("characters", "character"), ("world", "location")):
        base = akar / "bible" / folder
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.md")):
            if p.name.startswith("_") or not p.is_file():
                continue
            try:
                text = p.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            name = _first_heading(text, p.stem.replace("-", " ").title())
            if (kind, name.lower()) in named:
                continue
            named.add((kind, name.lower()))
            result.append({
                "id": _unique_id(kind, name, seen),
                "kind": kind,
                "name": name,
                "aliases": [],
                "summary": "",
                "source": p.relative_to(akar).as_posix(),
            })
    return result


def timeline(akar):
    """Timeline lines that name a chapter, in file order."""
    p = Path(akar) / "bible" / "timeline.md"
    if not p.is_file():
        return []
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    result = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = re.search(r"\bBab\s+(\d+)\b", line)
        if m:
            result.append({"chapter": int(m.group(1)),
                           "text": line.strip().lstrip("-").strip()})
    return result


def threads(akar):
    """Plot-thread rows from ``bible/plot-threads.md``."""
    p = Path(akar) / "bible" / "plot-threads.md"
    if not p.is_file():
        return []
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    result = []
    for line in text.splitlines():
        b = line.strip()
        if not b.startswith("|"):
            continue
        cells = [c.strip() for c in b.strip("|").split("|")]
        if len(cells) < 4 or set("".join(cells)) <= set("-: "):
            continue
        if cells[0].lower() in ("benang", "thread"):
            continue
        opened = re.search(r"(\d+)", cells[1])
        closed = re.search(r"(\d+)", cells[2])
        result.append({
            "name": cells[0],
            "opened": int(opened.group(1)) if opened else None,
            "closed": int(closed.group(1)) if closed else None,
            "status": cells[3],
        })
    return result


def scenes(akar):
    """Scene plan files under ``scenes/``, in chapter order."""
    base = Path(akar) / "scenes"
    if not base.is_dir():
        return []
    result = []
    for p in sorted(base.glob("bab-*.md")):
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            text = ""
        result.append({
            "chapter": p.stem,
            "path": p.relative_to(Path(akar)).as_posix(),
            "title": _first_heading(text, p.stem),
        })
    return result


def story_index(akar, cfg=None):
    """Everything the story view exposes, in one read-only dictionary."""
    return {
        "entities": entities(akar, cfg),
        "timeline": timeline(akar),
        "threads": threads(akar),
        "scenes": scenes(akar),
    }


def link_text(text, index):
    """Entity ids mentioned in ``text`` (name or alias, word boundary)."""
    haystack = str(text or "")
    if not haystack.strip():
        return []
    found = []
    for ent in index.get("entities") or []:
        for label in [ent["name"]] + list(ent.get("aliases") or []):
            if not label:
                continue
            if re.search(r"\b" + re.escape(label) + r"\b", haystack, re.I):
                found.append({"id": ent["id"], "kind": ent["kind"], "name": ent["name"]})
                break
    return found


def link_findings(findings, index):
    """Attach ``refs`` (entities mentioned by quote or evidence) to findings."""
    for f in findings:
        text = " ".join(str(f.get(k) or "") for k in ("quote", "evidence", "issue"))
        f["refs"] = link_text(text, index)
    return findings
