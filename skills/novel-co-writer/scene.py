# language: en
"""Scene effectiveness: what the scene plan says, and what the chapter shows.

The plan lives in ``scenes/bab-NN.md`` (``## Adegan N`` cards with POV, goal,
conflict, outcome, hook, tension, target words). This module parses those
cards (shared with the Web UI) and reports **narrative function** candidates:

- a card with no goal, no conflict, or no recorded change;
- two consecutive cards that share the same goal or conflict.

A quiet scene is not a defect: a scene is never called unnecessary because it
lacks physical action. Every finding says what the scene is for and what the
neighbouring scenes do, quotes the card text, and stays ``info``.
"""

import re
from pathlib import Path

import findings as contract
import project_paths
import publishing

SCHEMA = "novel-co-writer/scene@1"
SCENE_MAX_CARDS = 60
SCENE_MAX_VALUE = 400
_FIELDS = (
    ("pov", ("pov",)),
    ("goal", ("keinginan", "tujuan", "goal")),
    ("conflict", ("konflik", "conflict")),
    ("outcome", ("hasil", "outcome")),
    ("hook", ("hook",)),
)
_PREFIX = (("location", "lokasi"), ("opening", "pembuka"),
           ("tension", "tension"), ("target_words", "target"))


def _value(value):
    value = " ".join(str(value or "").split())
    if len(value) > SCENE_MAX_VALUE:
        return value[:SCENE_MAX_VALUE - 1].rstrip() + "…"
    return value


def _number(value):
    digits = re.findall(r"\d+", str(value or "").replace(".", "").replace(",", ""))
    return int(digits[-1]) if digits else 0


def parse_cards(text, chapter):
    """Parse ``scenes/bab-NN.md`` into the scene list the binder renders."""
    text = text or ""
    result = {"ada": bool(text.strip()), "number": int(chapter or 0), "judul": "",
              "status": "", "scenes": []}
    m = re.search(r"^#\s*Rencana Adegan\s*—\s*Bab\s+\d+\s*—\s*(.+)$", text, re.M)
    if m:
        result["judul"] = m.group(1).strip()
    m = re.search(r"^Status:[ \t]*(.*)$", text, re.M)
    if m:
        result["status"] = m.group(1).strip()
    chunks = re.split(r"^##\s*Adegan\s+(\d+)\s*$", text, flags=re.M)
    for i in range(1, len(chunks), 2):
        if len(result["scenes"]) >= SCENE_MAX_CARDS:
            break
        number = int(chunks[i])
        content = re.split(r"^##\s", chunks[i + 1], maxsplit=1, flags=re.M)[0]
        card = {"number": number, "title": "Adegan %d" % number,
                "pov": "", "goal": "", "conflict": "", "outcome": "",
                "target_words": 0, "hook": "", "location": "", "opening": "",
                "tension": 0, "notes": ""}
        for line in content.splitlines():
            m = re.match(r"^-\s*([^:]+):\s*(.*)$", line)
            if not m:
                continue
            key = m.group(1).strip().lower()
            value = m.group(2).strip()
            matched = False
            for field, keys in _FIELDS:
                if any(key.startswith(k) for k in keys):
                    card[field] = _value(value)
                    matched = True
                    break
            if matched:
                continue
            for field, prefix in _PREFIX:
                if not key.startswith(prefix):
                    continue
                card[field] = _number(value) if field in ("tension", "target_words") else _value(value)
                break
        m = re.search(r"^Catatan:[ \t]*(.*)$", content, re.M)
        if m:
            rest = content[m.end():].strip()
            card["notes"] = _value(" ".join(x for x in (m.group(1).strip(), rest) if x))
        result["scenes"].append(card)
    return result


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


def _finding(kind, chapter, number, quote, evidence, confidence=0.4):
    return contract.normalise({
        "id": "scene:%s:%d" % (kind.split("-", 1)[1], number),
        "kind": kind, "severity": "info", "confidence": confidence,
        "location": {"chapter": chapter, "line": None}, "quote": quote,
        "evidence": evidence, "action": "", "source": "scene",
        "subjective": True,
    }, None, chapter, source="scene")


def _analyse_cards(cards, chapter):
    out = []
    total = len(cards)
    for i, card in enumerate(cards):
        num = card["number"]
        quote = "## Adegan %d" % num
        if not card["goal"]:
            out.append(_finding("scene-goal-missing", chapter, num, quote,
                                "no goal recorded: what does the POV character want "
                                "in this scene?"))
        if not card["conflict"]:
            out.append(_finding("scene-conflict-missing", chapter, num, quote,
                                "no conflict or resistance recorded: what stands in "
                                "the way?"))
        if not card["outcome"]:
            out.append(_finding("scene-no-change", chapter, num, quote,
                                "no change recorded (knowledge, relationship, stakes, "
                                "or situation): a quiet reflective scene can be fine"))
        if i + 1 < total and card["goal"] and card["goal"] == cards[i + 1]["goal"]:
            out.append(_finding("scene-repetition", chapter, num, quote,
                                "same goal as scene %d; may be one scene split in two"
                                % cards[i + 1]["number"]))
        if i + 1 < total and card["conflict"] and card["conflict"] == cards[i + 1]["conflict"]:
            out.append(_finding("scene-repetition", chapter, num, quote,
                                "same conflict as scene %d; may be one scene split in two"
                                % cards[i + 1]["number"]))
    return contract.dedupe(out)


def analyse(akar, cfg=None, chapter=None):
    """Document for one chapter (``bab-01``) or every chapter with a plan."""
    akar = Path(akar)
    if cfg is None:
        cfg = _load(akar)
    folder = akar / "scenes"
    paths = sorted(folder.glob("bab-*.md")) if folder.is_dir() else []
    if chapter:
        paths = [p for p in paths if p.stem == chapter]
    report = {"schema": SCHEMA, "chapter": chapter, "chapters": [], "findings": []}
    for p in paths:
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        parsed = parse_cards(text, p.stem.split("-")[1])
        cards = parsed["scenes"]
        report["chapters"].append({"chapter": p.stem, "title": parsed["judul"],
                                   "status": parsed["status"],
                                   "scenes": cards})
        report["findings"].extend(_analyse_cards(cards, p.stem))
    report["findings"] = sorted(report["findings"], key=contract.sort_key)
    return report
