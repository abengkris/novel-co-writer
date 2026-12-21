# language: en
"""Canonical editorial finding: shape, quote verification, and dedupe.

Every engine (deterministic review, AI suggestions, continuity) returns the
same keys so findings can be serialized and rendered the same way:

    id, kind, severity, confidence, location{chapter,line}, quote, evidence,
    action, source, disposition, uncertain, refs

``severity`` is one of ``error`` / ``warning`` / ``info`` in canonical order.
Engines that speak another vocabulary (``high``/``medium``/``low``) are mapped
on the way in. A finding whose quote is not in the chapter is kept but marked
``uncertain`` instead of being dropped: hiding it would hide the engine's
mistakes.
"""

SEVERITY = ("error", "warning", "info")
SEVERITY_MAP = {"error": "error", "warning": "warning", "info": "info",
                "high": "error", "tinggi": "error",
                "medium": "warning", "sedang": "warning",
                "low": "info", "rendah": "info"}
KEYS = ("id", "kind", "severity", "confidence", "location", "quote", "evidence",
        "action", "source", "disposition", "uncertain", "refs")
DEFAULT_CONFIDENCE = 0.6


def rank(severity):
    """Sort key: error first, then warning, then info; unknown sorts last."""
    try:
        return SEVERITY.index(SEVERITY_MAP.get(str(severity), str(severity)))
    except ValueError:
        return len(SEVERITY)


def line_of(text, quote):
    """1-based line where ``quote`` first appears verbatim, or None."""
    if not quote or not text:
        return None
    index = text.find(quote)
    if index < 0:
        return None
    return text.count("\n", 0, index) + 1


def verify(quote, text, line=None):
    """True when the quote is verbatim in the chapter (optionally on ``line``)."""
    if not quote or not text or quote not in text:
        return False
    if line is None:
        return True
    return line_of(text, quote) == line


def normalise(raw, text=None, chapter=None, source=None):
    """Return the canonical finding, keeping engine-specific extra keys."""
    item = dict(raw or {})
    quote = str(item.get("quote") or "").strip()
    location = item.get("location")
    if not isinstance(location, dict):
        location = {}
    line = location.get("line", item.get("line"))
    if line is not None:
        try:
            line = int(line)
        except (TypeError, ValueError):
            line = None
    chapter_id = location.get("chapter") or chapter
    if text is not None:
        if quote:
            line = line_of(text, quote)
            if line is None:
                line = None
        if line is not None and (line < 1 or line > len(text.splitlines())):
            line = None
    try:
        confidence = float(item.get("confidence", DEFAULT_CONFIDENCE))
    except (TypeError, ValueError):
        confidence = DEFAULT_CONFIDENCE
    confidence = max(0.0, min(1.0, confidence))
    uncertain = item.get("uncertain")
    if uncertain is None:
        uncertain = bool(text is not None and quote and not verify(quote, text))
    refs = item.get("refs")
    item.update({
        "id": str(item.get("id") or "%s:%s" % (item.get("kind") or item.get("category")
                                              or "note", line or 0)),
        "kind": str(item.get("kind") or item.get("category") or "note"),
        "severity": SEVERITY_MAP.get(str(item.get("severity") or "").lower(), "warning"),
        "confidence": round(confidence, 3),
        "location": {"chapter": chapter_id, "line": line},
        "quote": quote,
        "evidence": str(item.get("evidence") or item.get("issue") or ""),
        "action": str(item.get("action") or item.get("reference") or ""),
        "source": str(item.get("source") or source or "deterministic"),
        "disposition": str(item.get("disposition") or "open"),
        "uncertain": bool(uncertain),
        "refs": refs if isinstance(refs, list) else [],
    })
    return item


def dedupe(items):
    """Drop repeats of the same kind on the same line with the same quote."""
    seen = set()
    result = []
    for item in items:
        key = (item.get("kind"), (item.get("location") or {}).get("line"),
               item.get("quote"))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def sort_key(item):
    return (rank(item.get("severity")),
            (item.get("location") or {}).get("line") or 0, item.get("kind") or "")
