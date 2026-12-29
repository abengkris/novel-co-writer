# language: en
"""Deterministic timeline and continuity checks.

Everything here is reproducible from the files: the timeline lines in
``bible/timeline.md``, the weekday and age words in the chapter text, the
character cards (``Usia:``), the plot-thread table, and the scene plan
(``Lokasi:``). When the data is missing or ambiguous the report says so in
``unknowns`` instead of guessing — a gap is not a contradiction.
"""

import re
from pathlib import Path

import findings as contract
import project_paths
import publishing
import story

SCHEMA = "novel-co-writer/timeline@1"
DAYS = ("senin", "selasa", "rabu", "kamis", "jumat", "sabtu", "minggu")
MONTHS = ("januari", "februari", "maret", "april", "mei", "juni", "juli",
          "agustus", "september", "oktober", "november", "desember")
RELATIVE = ("kemarin", "besok", "tadi malam", "nanti", "minggu lalu",
            "bulan lalu", "tahun lalu", "lusa")
# Only these make a claim about the neighbouring day; "tiga tahun lalu" is backstory
# and would turn every chapter that mentions the past into an "unknown".
NEAR_RELATIVE = ("kemarin", "besok", "tadi malam", "lusa")
_DATE = re.compile(r"(\d{1,2})\s+(%s)\s*(\d{4})?" % "|".join(MONTHS), re.I)
_AGE = re.compile(r"\b(?:berusia|usia|umur)\w*\s*(?:nya\s*)?(\d{1,3})\b", re.I)
_CARD_AGE = re.compile(r"^-\s*Usia\s*:\s*(\d{1,3})", re.M | re.I)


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


def parse_timeline(text):
    """Timeline lines that name a chapter: weekday, date, raw text."""
    entries = []
    for line in str(text or "").splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = re.search(r"\bBab\s+(\d+)\b", line)
        if not m:
            continue
        low = line.lower()
        day = next((d for d in DAYS if re.search(r"\b%s\b" % d, low)), None)
        date = _DATE.search(line)
        entries.append({"chapter": int(m.group(1)), "weekday": day,
                        "date": ("%s %s %s" % (date.group(1), date.group(2).lower(),
                                               date.group(3) or "")).strip()
                        if date else None,
                        "text": line.strip().lstrip("-").strip()})
    return entries


_DIALOGUE = re.compile(r'"[^"]*"|“[^”]*”')


def _narration(text):
    """Drop quoted dialogue. A weekday a character names is a plan or a deadline
    ("you have until Wednesday"), not the date the chapter happens on."""
    return _DIALOGUE.sub(" ", str(text or ""))


_WEEKDAY_DATE = re.compile(
    r"\bhari\s+(%s)\b|\b(%s)\s+(?:pagi|siang|sore|malam)\b"
    % ("|".join(DAYS), "|".join(DAYS)))


def chapter_signals(text):
    """Weekdays, relative-time words, and ages mentioned in one chapter.

    A weekday only counts as the chapter's date when it is used like one ("hari
    Senin", "Senin pagi"). "sampai Rabu" or "Rabu yang makin dekat" is a deadline
    someone is talking about, not when the scene happens."""
    low = _narration(text).lower()
    days = sorted({(m.group(1) or m.group(2)) for m in _WEEKDAY_DATE.finditer(low)})
    relative = sorted({r for r in RELATIVE if r in low})
    ages = sorted({int(m.group(1)) for m in _AGE.finditer(text or "")})
    return {"weekdays": days, "relative": relative, "ages": ages}


def _finding(kind, severity, confidence, chapter, line, quote, evidence):
    return contract.normalise({
        "id": "%s:%d" % (kind, line or 0),
        "kind": kind, "severity": severity, "confidence": confidence,
        "location": {"chapter": chapter, "line": line}, "quote": quote,
        "evidence": evidence, "action": "", "source": "timeline",
    }, None, chapter, source="timeline")


def _line_of(text, needle):
    for i, line in enumerate(str(text or "").splitlines(), 1):
        if needle.lower() in line.lower():
            return i, line.strip()
    return None, ""


def _card_ages(akar):
    ages = {}
    folder = Path(akar) / "bible" / "characters"
    if not folder.is_dir():
        return ages
    for p in sorted(folder.glob("*.md")):
        if p.name.startswith("_"):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        m = _CARD_AGE.search(text)
        if m:
            name = next((ln[2:].strip() for ln in text.splitlines()
                         if ln.startswith("# ")), p.stem.title())
            ages[name] = int(m.group(1))
    return ages


def analyse(akar, cfg=None, chapter=None):
    """Report for one chapter (``bab-01``) or the whole book."""
    akar = Path(akar)
    if cfg is None:
        cfg = _load(akar)
    folder = akar / cfg.get("chapters", "chapters")
    paths = sorted(folder.glob("bab-*.md")) if folder.is_dir() else []
    if chapter:
        paths = [p for p in paths if p.stem == chapter]
    tl_path = akar / "bible" / "timeline.md"
    entries = parse_timeline(tl_path.read_text(encoding="utf-8")
                             if tl_path.is_file() else "")
    by_chapter = {}
    for e in entries:
        by_chapter.setdefault(e["chapter"], e)
    findings, unknowns = [], []
    for p in paths:
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            text = ""
        number = int(p.stem.split("-")[1]) if "-" in p.stem else 0
        sig = chapter_signals(text)
        entry = by_chapter.get(number)
        if not entry:
            unknowns.append({"chapter": p.stem, "reason": "no timeline entry"})
        elif not entry.get("weekday") and not entry.get("date"):
            unknowns.append({"chapter": p.stem, "reason": "timeline entry has no date"})
        dekat = [r for r in sig["relative"] if r in NEAR_RELATIVE]
        if dekat:
            unknowns.append({"chapter": p.stem,
                             "reason": "relative time: " + ", ".join(dekat)})
        if entry and entry.get("weekday") and sig["weekdays"]:
            if len(sig["weekdays"]) > 1:
                unknowns.append({"chapter": p.stem,
                                 "reason": "ambiguous weekday: " + ", ".join(sig["weekdays"])})
            elif sig["weekdays"][0] != entry["weekday"]:
                line, quote = _line_of(text, sig["weekdays"][0])
                findings.append(_finding(
                    "timeline-date", "warning", 0.9, p.stem, line, quote,
                    "timeline Bab %d says %s; chapter says %s"
                    % (number, entry["weekday"], sig["weekdays"][0])))
        for name, age in _card_ages(akar).items():
            for said in sig["ages"]:
                if said != age and name.lower() in text.lower():
                    line, quote = _line_of(text, str(said))
                    findings.append(_finding(
                        "timeline-age", "warning", 0.8, p.stem, line, quote,
                        "card says %s is %d; chapter says %d" % (name, age, said)))
    findings.extend(_order_findings(entries))
    findings.extend(_knowledge_findings(akar, cfg, paths))
    findings.extend(_location_findings(akar, cfg, paths))
    return {"schema": SCHEMA, "chapter": chapter, "entries": entries,
            "findings": sorted(contract.dedupe(findings), key=contract.sort_key),
            "unknowns": unknowns}


def _order_findings(entries):
    """A chapter dated before the previous chapter is an ordering contradiction."""
    out = []
    dated = [e for e in entries if e.get("date")]
    for prev, cur in zip(dated, dated[1:]):
        if cur["chapter"] <= prev["chapter"]:
            continue
        a = _date_key(prev["date"])
        b = _date_key(cur["date"])
        if a and b and b < a:
            out.append(_finding(
                "timeline-order", "warning", 0.8, "bab-%02d" % cur["chapter"], None,
                cur["text"], "Bab %d is dated %s, before Bab %d (%s)"
                % (cur["chapter"], cur["date"], prev["chapter"], prev["date"])))
    return out


def _date_key(text):
    m = _DATE.search(text or "")
    if not m:
        return None
    year = int(m.group(3)) if m.group(3) else 0
    return (year, MONTHS.index(m.group(2).lower()), int(m.group(1)))


def _knowledge_findings(akar, cfg, paths):
    """A plot thread mentioned before the chapter that opens it."""
    out = []
    for thread in story.threads(akar):
        opened = thread.get("opened")
        name = str(thread.get("name") or "").strip()
        if not opened or not name:
            continue
        for p in paths:
            number = int(p.stem.split("-")[1]) if "-" in p.stem else 0
            if number >= opened:
                continue
            try:
                text = p.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if name.lower() in text.lower():
                line, quote = _line_of(text, name)
                out.append(_finding(
                    "timeline-knowledge", "warning", 0.7, p.stem, line, quote,
                    "thread '%s' is opened in Bab %d but mentioned in Bab %d"
                    % (name, opened, number)))
    return out


def _location_findings(akar, cfg, paths):
    """A scene card's declared location that the chapter text never mentions."""
    out = []
    scene_dir = akar / "scenes"
    for p in paths:
        scene_file = scene_dir / (p.stem + ".md")
        if not scene_file.is_file():
            continue
        try:
            plan = scene_file.read_text(encoding="utf-8")
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for m in re.finditer(r"^-\s*Lokasi\s*:\s*(.+)$", plan, re.M | re.I):
            name = m.group(1).strip()
            if name and name.lower() not in text.lower():
                out.append(_finding(
                    "timeline-location", "info", 0.4, p.stem, None, name,
                    "scene plan declares location '%s' but the chapter never names it"
                    % name))
    return out
