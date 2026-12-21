# language: en
"""Dialogue and subtext: candidate detection only, interpretation is labelled.

Heuristics find candidates (an expository line, two speakers who sound the
same, a line repeated too often, an unattributed quote). They never claim to
be a literary verdict: every finding is marked ``subjective: true`` with low
confidence and quotes the exchange it came from. Speaker statistics
(`speakers`) are numbers, not judgments — read them, do not rank writers by
them.

Findings use the canonical contract (``findings.normalise``) with
``source: "dialogue"`` and a stable id ``dialogue:<tag>:<line>`` so the author
can dismiss them with ``novel dialogue N --dismiss ID``.
"""

import re
from pathlib import Path

import findings as contract
import project_paths
import publishing

SCHEMA = "novel-co-writer/dialogue@1"
QUOTE = re.compile(r'"([^"]*)"|“([^”]*)”')
SPEAKER_AFTER = re.compile(
    r'^\s*,?\s*(?:kata|ujar|tanya|sahut|jawab|seru)\s+([A-Z][\w-]*)')
SPEAKER_BEFORE = re.compile(
    r'\b([A-Z][\w-]*)\s+(?:berkata|berujar|bertanya|menjawab|menyahut|berseru)\b')
EXPOSITORY = ("seperti yang", "sebagaimana", "seperti yang kamu tahu",
              "ingat", "tadi", "yang sudah", "seperti yang kita")
REPEAT_MIN = 3
LONG_LINE = 40
EXPOSITION_WORDS = 20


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


def parse(text):
    """Dialogue lines with their 1-based line and, when present, the speaker."""
    items = []
    for number, line in enumerate(str(text or "").splitlines(), 1):
        for match in QUOTE.finditer(line):
            quote = (match.group(1) if match.group(1) is not None
                     else match.group(2) or "").strip()
            if not quote:
                continue
            after = SPEAKER_AFTER.search(line[match.end():])
            before = SPEAKER_BEFORE.search(line[:match.start()])
            speaker = None
            if after:
                speaker = after.group(1)
            elif before:
                speaker = before.group(1)
            items.append({"line": number, "quote": quote, "speaker": speaker})
    return items


def speaker_stats(items):
    """Numeric per-speaker facts. Numbers, not literary judgments."""
    stats = {}
    for item in items:
        name = item.get("speaker")
        if not name:
            continue
        slot = stats.setdefault(name, {"lines": 0, "words": 0, "questions": 0,
                                        "exclamations": 0, "longest": 0})
        words = len(item["quote"].split())
        slot["lines"] += 1
        slot["words"] += words
        slot["questions"] += 1 if "?" in item["quote"] else 0
        slot["exclamations"] += 1 if "!" in item["quote"] else 0
        slot["longest"] = max(slot["longest"], words)
    for slot in stats.values():
        slot["avg_words"] = round(slot["words"] / slot["lines"], 1) if slot["lines"] else 0.0
    return stats


def _finding(kind, severity, confidence, chapter, line, quote, evidence):
    return contract.normalise({
        "id": "dialogue:%s:%d" % (kind.split("-", 1)[1], line or 0),
        "kind": kind, "severity": severity, "confidence": confidence,
        "location": {"chapter": chapter, "line": line}, "quote": quote,
        "evidence": evidence, "action": "", "source": "dialogue",
        "subjective": True,
    }, None, chapter, source="dialogue")


def _candidates(items, chapter):
    """Heuristic candidates — each says 'may be', never 'is'."""
    out = []
    by_quote = {}
    for item in items:
        by_quote.setdefault(item["quote"], []).append(item)

    for item in items:
        quote = item["quote"]
        words = len(quote.split())
        low = quote.lower()
        if words >= EXPOSITION_WORDS and any(m in low for m in EXPOSITORY):
            out.append(_finding("dialogue-exposition", "info", 0.3, chapter,
                                item["line"], quote,
                                "long line with an explanatory marker; may read as exposition"))
        if words >= LONG_LINE:
            out.append(_finding("dialogue-long-speech", "info", 0.25, chapter,
                                item["line"], quote,
                                "one speech of %d words; may be a monologue" % words))
        if not item.get("speaker"):
            out.append(_finding("dialogue-unattributed", "info", 0.3, chapter,
                                item["line"], quote,
                                "quote has no speaker tag on its line; speaker is ambiguous"))

    for quote, group in by_quote.items():
        if len(group) >= REPEAT_MIN:
            out.append(_finding("dialogue-repetition", "info", 0.4, chapter,
                                group[0]["line"], quote,
                                "same line appears %d times; may be intentional" % len(group)))

    stats = speaker_stats(items)
    names = sorted(stats)
    closest = None
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            sa, sb = stats[a], stats[b]
            if sa["lines"] >= 3 and sb["lines"] >= 3:
                gap = abs(sa["avg_words"] - sb["avg_words"])
                if gap < 1.0 and (closest is None or gap < closest[0]):
                    closest = (gap, a, b)
    if closest:
        _, a, b = closest
        first = next(it for it in items if it.get("speaker") == a)
        out.append(_finding(
            "dialogue-voice-flat", "info", 0.3, chapter, first["line"],
            first["quote"],
            "speakers %s and %s have nearly the same average line length "
            "(%.1f vs %.1f); their voices may not be distinct"
            % (a, b, stats[a]["avg_words"], stats[b]["avg_words"])))
    return contract.dedupe(out)


def analyse(akar, cfg=None, chapter=None):
    """Document for one chapter (``bab-01``) or every chapter."""
    akar = Path(akar)
    if cfg is None:
        cfg = _load(akar)
    folder = akar / cfg.get("chapters", "chapters")
    paths = sorted(folder.glob("bab-*.md")) if folder.is_dir() else []
    if chapter:
        paths = [p for p in paths if p.stem == chapter]
    report = {"schema": SCHEMA, "chapter": chapter, "chapters": [],
              "speakers": {}, "findings": []}
    for p in paths:
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        items = parse(text)
        stats = speaker_stats(items)
        report["chapters"].append({"chapter": p.stem, "lines": len(items),
                                   "speakers": stats})
        for name, slot in stats.items():
            report["speakers"].setdefault(name, {"lines": 0, "words": 0})
            report["speakers"][name]["lines"] += slot["lines"]
            report["speakers"][name]["words"] += slot["words"]
        report["findings"].extend(_candidates(items, p.stem))
    report["findings"] = sorted(report["findings"], key=contract.sort_key)
    return report
