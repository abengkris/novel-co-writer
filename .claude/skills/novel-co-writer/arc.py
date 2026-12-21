# language: en
"""Character arc: what the card declares, and what the manuscript shows.

The arc lives in the character card (`bible/characters/<slug>.md`) as an
optional ``## Busur`` / ``## Arc`` section with ``- Label: value`` lines::

    ## Busur
    - Keinginan: membuka cabang warung
    - Kebutuhan: diterima tetangga
    - Keadaan awal: penjual kecil yang bertahan
    - Keadaan akhir: pemilik dua warung
    - Titik balik: Bab 4, Bab 9
    - Statis: ya

A card without the section is not a defect: the character is reported as
``declared: false`` with no findings. ``Statis: ya`` marks an intentionally
static character and suppresses stagnation findings.
"""

import re
from pathlib import Path

import findings as contract
import project_paths
import publishing
import story

FIELDS = {
    "keinginan": "desire", "kebutuhan": "need", "keyakinan": "belief",
    "konflik internal": "internal_conflict", "tekanan eksternal": "external_pressure",
    "keadaan awal": "initial_state", "keadaan akhir": "final_state",
    "titik balik": "turning_points", "keputusan": "decisions", "statis": "static",
}
SECTION = re.compile(r"^## (?:Busur|Arc)\s*$.*?(?=^## |\Z)", re.M | re.S)
ENTRY = re.compile(r"^\s*[-*]\s*([^:]+):\s*(.+)$")
YES = ("ya", "yes", "true", "1")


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


def _heading(text):
    for line in str(text or "").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def card_path(akar, entity):
    """The card file a character entity came from, or None for codex-only entries."""
    sumber = str(entity.get("source") or "")
    if sumber.startswith("bible/"):
        return Path(akar) / sumber
    folder = Path(akar) / "bible" / "characters"
    if folder.is_dir():
        for p in sorted(folder.glob("*.md")):
            if p.name.startswith("_"):
                continue
            try:
                teks = p.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if _heading(teks) == entity.get("name"):
                return p
    return None


def parse_card(text):
    """Read the arc section: declared fields, turning-point chapters, static flag."""
    match = SECTION.search(str(text or ""))
    fields = {}
    if match:
        for line in match.group(0).splitlines()[1:]:
            found = ENTRY.match(line)
            if not found:
                continue
            key = FIELDS.get(found.group(1).strip().lower())
            if key:
                fields[key] = found.group(2).strip()
    points = []
    for number in re.findall(r"\bBab\s+(\d+)\b", fields.get("turning_points", ""), re.I):
        if int(number) not in points:
            points.append(int(number))
    return {"declared": bool(match and fields), "fields": fields,
            "turning_points": sorted(points),
            "static": str(fields.get("static") or "").strip().lower() in YES}


def analyse(akar, cfg=None):
    """One record per character: declared arc, evidence per chapter, findings."""
    akar = Path(akar)
    if cfg is None:
        cfg = _load(akar)
    index = story.story_index(akar, cfg)
    folder = akar / cfg.get("chapters", "chapters")
    texts = {}
    for p in sorted(folder.glob("bab-*.md")) if folder.is_dir() else []:
        try:
            texts[p.stem] = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            texts[p.stem] = ""
    scene_chapters = {item["chapter"] for item in index.get("scenes") or []}
    result = []
    for ent in index.get("entities") or []:
        if ent.get("kind") != "character":
            continue
        card = card_path(akar, ent)
        teks = card.read_text(encoding="utf-8") if card and card.is_file() else ""
        arc = parse_card(teks)
        mentioned, scenes = [], []
        for chapter, text in texts.items():
            if any(ref["id"] == ent["id"] for ref in story.link_text(text, index)):
                mentioned.append(chapter)
                if chapter in scene_chapters:
                    scenes.append(chapter)
        item = {"id": ent["id"], "name": ent["name"],
                "source": card.relative_to(akar).as_posix() if card else "codex",
                "declared": arc["declared"], "static": arc["static"],
                "fields": arc["fields"], "turning_points": arc["turning_points"],
                "chapters": mentioned, "scenes": scenes, "findings": []}
        item["findings"] = _findings(item, texts)
        result.append(item)
    return result


def _finding(kind, severity, confidence, chapter, quote, evidence):
    return contract.normalise({
        "kind": kind, "severity": severity, "confidence": confidence,
        "location": {"chapter": chapter, "line": None}, "quote": quote,
        "evidence": evidence, "action": "", "source": "arc",
    }, None, chapter, source="arc")


def _findings(item, texts):
    """Only declared arcs yield findings; missing information is not a defect."""
    if not item["declared"] or item["static"]:
        return []
    out = []
    points = str(item["fields"].get("turning_points") or "")
    for number in item["turning_points"]:
        chapter = "bab-%02d" % number
        if chapter not in texts:
            out.append(_finding("arc-evidence", "warning", 0.6, chapter, points,
                                  "turning point points at a chapter that does not exist"))
        elif chapter not in item["chapters"]:
            out.append(_finding("arc-evidence", "warning", 0.7, chapter, points,
                                  "turning point chapter does not mention this character"))
    if item["fields"].get("final_state") and not item["turning_points"]:
        out.append(_finding("arc-unsupported", "warning", 0.5,
                              item["chapters"][-1] if item["chapters"] else "",
                              str(item["fields"].get("final_state")),
                              "final state declared without any turning point"))
    if (len(item["chapters"]) <= 1 and not item["turning_points"]
            and (item["fields"].get("desire") or item["fields"].get("need"))):
        out.append(_finding("arc-stagnation", "info", 0.4,
                              item["chapters"][0] if item["chapters"] else "",
                              str(item["fields"].get("desire")
                                  or item["fields"].get("need")),
                              "declared desire but the character appears in at most one chapter"))
    return out


def summary(records, name=None):
    """The JSON document `novel arc --json` and GET /api/arc return."""
    data = [r for r in records if not name or r["name"].lower() == str(name).lower()]
    return {"schema": "novel-co-writer/arc@1",
            "characters": data,
            "findings": [f for r in data for f in r["findings"]]}
