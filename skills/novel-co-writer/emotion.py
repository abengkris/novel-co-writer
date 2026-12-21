# language: en
"""Emotional arc mapping from the author's own annotations.

The map is built from an optional table in ``bible/emotional-arc.md``::

    | Bab | Tokoh | Emosi | Tingkat | Peristiwa |
    |---|---|---|---|---|
    | 1 | Arum | cemas | sedang | Menemukan kaleng |
    | 2 | Arum | marah | tinggi | |

``Tingkat`` (low/medium/high) is the author's own label, not a measurement:
the report never turns it into a score. ``Peristiwa`` names the event or
decision behind the change. Missing data is not a defect — the report simply
has no rows. The output is an interpretation the author can inspect: every
entry keeps the author's words, and every finding says which reading it came
from.
"""

import re
from pathlib import Path

import findings as contract
import project_paths
import publishing

SCHEMA = "novel-co-writer/emotion@1"
LEVELS = {"rendah": "low", "low": "low", "sedang": "medium", "medium": "medium",
          "tinggi": "high", "high": "high"}
LEVEL_RANK = {"low": 1, "medium": 2, "high": 3}
STAGNATION_RUN = 3


def _load(akar):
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


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_table(text):
    """Rows from ``bible/emotional-arc.md``: chapter, character, emotion, level, event."""
    rows, header = [], None
    for line in str(text or "").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = _cells(line)
        if set("".join(cells)) <= set("-: "):
            continue
        low = [c.lower() for c in cells]
        if header is None and ("bab" in low or "chapter" in low):
            header = low
            continue
        if header is None:
            continue
        row = dict(zip(header, cells))
        chapter = row.get("bab") or row.get("chapter") or ""
        match = re.search(r"\d+", chapter)
        if not match:
            continue
        name = (row.get("tokoh") or row.get("character") or "").strip()
        emotion = (row.get("emosi") or row.get("emotion") or "").strip()
        if not emotion:
            continue
        level = LEVELS.get((row.get("tingkat") or row.get("level") or "").strip().lower())
        rows.append({"chapter": int(match.group(0)), "name": name or "—",
                     "emotion": emotion, "level": level,
                     "event": (row.get("peristiwa") or row.get("event") or "").strip()})
    return rows


def _chapter_texts(akar, cfg):
    folder = Path(akar) / cfg.get("chapters", "chapters")
    out = {}
    if folder.is_dir():
        for p in sorted(folder.glob("bab-*.md")):
            try:
                out[p.stem] = p.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                out[p.stem] = ""
    return out


def _finding(kind, chapter, quote, evidence, confidence):
    return contract.normalise({
        "id": "emotion:%s:%d" % (kind.split("-", 1)[1], chapter),
        "kind": kind, "severity": "info" if kind == "emotion-stagnation" else "warning",
        "confidence": confidence,
        "location": {"chapter": "bab-%02d" % chapter, "line": None},
        "quote": quote, "evidence": evidence, "action": "",
        "source": "emotion", "subjective": True,
    }, None, "bab-%02d" % chapter, source="emotion")


def analyse(akar, cfg=None):
    """Per-character trajectories, the story line, and interpretation findings."""
    akar = Path(akar)
    if cfg is None:
        cfg = _load(akar)
    p = akar / "bible" / "emotional-arc.md"
    text = p.read_text(encoding="utf-8") if p.is_file() else ""
    rows = parse_table(text)
    texts = _chapter_texts(akar, cfg)
    characters = {}
    for row in rows:
        chapter = "bab-%02d" % row["chapter"]
        evidence = texts.get(chapter, "")
        row["evidence"] = bool(row["event"]) and row["event"] in evidence
        row["uncertain"] = bool(row["event"]) and not row["evidence"]
        characters.setdefault(row["name"], []).append(row)
    findings = []
    story = []
    for name, items in characters.items():
        items.sort(key=lambda r: r["chapter"])
        for i, row in enumerate(items):
            prev = items[i - 1] if i else None
            if prev and prev["emotion"].lower() != row["emotion"].lower() and not row["event"]:
                findings.append(_finding(
                    "emotion-transition-unsupported", row["chapter"], row["emotion"],
                    "emotion changes from '%s' to '%s' with no event or decision recorded"
                    % (prev["emotion"], row["emotion"]), 0.4))
        i = 0
        while i < len(items):
            j = i
            while j + 1 < len(items) and items[j + 1]["emotion"].lower() == items[i]["emotion"].lower():
                j += 1
            if j - i + 1 >= STAGNATION_RUN:
                findings.append(_finding(
                    "emotion-stagnation", items[i]["chapter"], items[i]["emotion"],
                    "same emotion '%s' from Bab %d to Bab %d — may be intentional"
                    % (items[i]["emotion"], items[i]["chapter"], items[j]["chapter"]), 0.3))
            i = j + 1
    for chapter in sorted({r["chapter"] for r in rows}):
        here = [r for r in rows if r["chapter"] == chapter]
        story.append({"chapter": chapter,
                      "emotions": sorted({r["emotion"] for r in here}),
                      "characters": sorted({r["name"] for r in here})})
    return {"schema": SCHEMA, "characters": characters, "story": story,
            "findings": sorted(contract.dedupe(findings), key=contract.sort_key)}


def sparkline(items):
    """A tiny text view of one character's levels — for the terminal only."""
    out = []
    for row in items:
        rank = LEVEL_RANK.get(row.get("level") or "")
        out.append("·" * (rank or 1))
    return " ".join(out) if out else "(no level recorded)"
