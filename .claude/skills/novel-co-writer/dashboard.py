# language: en
"""Unified writer dashboard: one read-only overview assembled from stored data.

Every number is taken from the function that already owns it — review_findings,
story.story_index, arc.analyse, revision.list_records, _finalize_report — so
the dashboard cannot disagree with the command it summarises. Nothing is
recomputed and nothing is written.

A value that is not recorded is ``None`` (``null`` in JSON); a value that is
really zero is ``0``. An absent target is not a target of zero.
"""

from pathlib import Path

import project_paths

SCHEMA = "novel-co-writer/dashboard@1"


def _raw(akar):
    """The project file as stored, so an absent key stays absent."""
    jalur = project_paths.resolve_paths(akar)
    data = project_paths.read_json(jalur.project_file, {})
    return data if isinstance(data, dict) else {}


def _count(values):
    out = {"error": 0, "warning": 0, "info": 0}
    for f in values:
        sev = str(f.get("severity") or "info")
        out[sev] = out.get(sev, 0) + 1
    return out


def build(akar, cfg=None):
    """The dashboard document (schema ``novel-co-writer/dashboard@1``)."""
    import novel  # lazy: novel.py imports dashboard to register the command

    akar = Path(akar)
    if cfg is None:
        cfg = novel.load(str(akar))
    else:
        cfg = dict(cfg)
        cfg.setdefault("_akar", akar)
    raw = _raw(akar)
    files = novel.chapter_files(cfg)

    chapters, all_findings = [], []
    for path in files:
        teks = path.read_text(encoding="utf-8", errors="replace")
        number = novel.publishing.chapter_number(path)
        findings = novel.review_findings(cfg, path, number)
        dismissed = novel._review_dispositions(akar, path.stem)
        for f in findings:
            f["disposition"] = "dismissed" if f["id"] in dismissed else "open"
        all_findings.extend(findings)
        chapters.append({
            "id": path.stem,
            "title": novel._chapter_title(teks, path),
            "words": len(teks.split()),
            "findings": _count(findings),
            "open": sum(1 for f in findings if f["disposition"] == "open"),
        })

    open_findings = [f for f in all_findings if f["disposition"] == "open"]
    index = novel.story.story_index(akar, cfg)
    arcs = novel.arcs.analyse(akar, cfg)
    records = novel.revision_mod.list_records(akar)
    readiness = novel._finalize_report(cfg)

    by_state = {}
    for rec in records:
        state = str(rec.get("state") or "unknown")
        by_state[state] = by_state.get(state, 0) + 1
    latest = None
    if records:
        newest = max(records, key=lambda r: str(r.get("updated") or r.get("created") or ""))
        latest = {"id": newest.get("id"), "chapter": newest.get("chapter"),
                  "state": newest.get("state"), "updated": newest.get("updated")}

    return {
        "schema": SCHEMA,
        "project": {
            "title": cfg.get("title") or None,
            "author": cfg.get("author") or None,
            "language": cfg.get("language") or None,
            "chapters": len(files),
            "words": sum(c["words"] for c in chapters),
            # Absent is None, an explicit 0 stays 0.
            "daily_word_target": raw.get("daily_word_target"),
            "target_kata": raw.get("target_kata"),
        },
        "chapters": chapters,
        "findings": {
            "total": len(all_findings),
            "open": len(open_findings),
            "dismissed": len(all_findings) - len(open_findings),
            **_count(all_findings),
        },
        "story": {
            "entities": len(index.get("entities") or []),
            "timeline": len(index.get("timeline") or []),
            "threads": {"total": len(index.get("threads") or []),
                        "open": sum(1 for t in (index.get("threads") or [])
                                    if str(t.get("status") or "").strip().lower()
                                    not in novel._THREAD_DONE)},
            "scenes": len(index.get("scenes") or []),
            "arcs": {"characters": len(arcs),
                     "declared": sum(1 for a in arcs if a.get("declared"))},
        },
        "revisions": {"total": len(records), "by_state": by_state, "latest": latest},
        "readiness": {"ready": bool(readiness["ready"]),
                      "blocking": len(readiness["blocking"]),
                      "warnings": len(readiness["warnings"])},
    }


def render(doc, lang=None):
    """Plain-text view of the dashboard (bilingual via the message catalog)."""
    import messages

    say = lambda key, **kw: messages.render(lang, key, **kw)  # noqa: E731
    p = doc["project"]
    out = [say("doc.dashboard.title", judul=p.get("title") or "-"), ""]
    out.append(say("doc.dashboard.project", bab=p["chapters"], kata=p["words"],
                   target=p.get("target_kata") if p.get("target_kata") is not None else "-"))
    out.append(say("doc.dashboard.findings", total=doc["findings"]["total"],
                   open=doc["findings"]["open"], dismissed=doc["findings"]["dismissed"]))
    out.append(say("doc.dashboard.story", entitas=doc["story"]["entities"],
                   threads=doc["story"]["threads"]["open"],
                   arcs=doc["story"]["arcs"]["characters"]))
    out.append(say("doc.dashboard.revisions", total=doc["revisions"]["total"]))
    out.append(say("doc.dashboard.readiness",
                   siap=say("doc.dashboard.ready" if doc["readiness"]["ready"]
                            else "doc.dashboard.not_ready"),
                   blocking=doc["readiness"]["blocking"],
                   warnings=doc["readiness"]["warnings"]))
    return "\n".join(out) + "\n"
