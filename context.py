# language: en
"""Context retrieval with traceable sources, conflict detection, and a budget.

Selection is relevance-first: the chapter's own scene plan and the entities it
names come first, then the timeline up to the chapter, open plot threads, and
the codex entries those mention. Every section records the file it came from.
Conflicts between sources are reported, never merged away. When the token
budget runs out the report says exactly what was cut.
"""

import re
from pathlib import Path

import findings as contract
import messages
import publishing
import story
import timeline as timeline_module
import tokens as token_mod

SCHEMA = "novel-co-writer/context@1"
DEFAULT_BUDGET = 3000


def _load(akar):
    jalur = Path(akar)
    data = publishing.load_json(jalur / ".ncw" / "project.json") \
        if (jalur / ".ncw" / "project.json").is_file() else {}
    if not isinstance(data, dict):
        data = {}
    return publishing.merge(publishing.PROJECT_DEFAULTS, data)


def _read(p):
    try:
        return Path(p).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _name_hits(text, entities):
    found = story.link_text(text, {"entities": entities})
    return {f["id"] for f in found}


def collect(akar, cfg, chapter):
    """Relevant pieces with their source file, ordered by relevance."""
    akar = Path(akar)
    number = int(re.search(r"(\d+)", str(chapter)).group(1))
    index = story.story_index(akar, cfg)
    entities = index.get("entities") or []
    pieces = []

    plan_path = akar / "scenes" / ("bab-%02d.md" % number)
    plan = _read(plan_path)
    if plan.strip():
        pieces.append({"name": "scene_plan", "source": "scenes/bab-%02d.md" % number,
                       "text": plan.strip(), "relevance": "direct"})

    chapter_path = akar / cfg.get("chapters", "chapters") / ("bab-%02d.md" % number)
    chapter_text = _read(chapter_path)
    if chapter_text.strip():
        pieces.append({"name": "chapter", "source": chapter_path.relative_to(akar).as_posix(),
                       "text": chapter_text.strip(), "relevance": "direct"})

    # Entities: those named in the plan or the chapter first, then the rest of the codex.
    mentioned = _name_hits(plan + "\n" + chapter_text, entities)
    for ent in entities:
        if ent["id"] in mentioned:
            pieces.append({"name": "entity:" + ent["id"],
                           "source": ent.get("source") or "codex",
                           "text": "%s (%s): %s" % (ent["name"], ent["kind"],
                                                    ent.get("summary") or ""),
                           "relevance": "direct"})

    tl_path = akar / "bible" / "timeline.md"
    tl = _read(tl_path)
    if tl.strip():
        upto = "\n".join(e["text"] for e in timeline_module.parse_timeline(tl)
                         if e["chapter"] <= number)
        if upto:
            pieces.append({"name": "timeline", "source": "bible/timeline.md",
                           "text": upto, "relevance": "supporting"})

    threads = index.get("threads") or []
    open_threads = [t for t in threads if t.get("opened") and t["opened"] <= number
                    and (t.get("closed") is None or t["closed"] > number)]
    if open_threads:
        pieces.append({"name": "threads", "source": "bible/plot-threads.md",
                       "text": "\n".join(messages.render(cfg.get("language") or messages.DEFAULT,
                                              "doc.context.thread_line",
                                              name=t["name"], opened=t["opened"])
                                         for t in open_threads),
                       "relevance": "supporting"})

    for ent in entities:
        if ent["id"] not in mentioned and ent.get("summary"):
            pieces.append({"name": "entity:" + ent["id"],
                           "source": ent.get("source") or "codex",
                           "text": "%s (%s): %s" % (ent["name"], ent["kind"],
                                                    ent["summary"]),
                           "relevance": "background"})
    return pieces


def conflicts(akar, cfg, chapter):
    """Contradictions between sources for this chapter — never silently merged."""
    out = []
    for f in timeline_module.analyse(akar, cfg, str(chapter)).get("findings") or []:
        out.append({"kind": f["kind"], "detail": f["evidence"],
                    "sources": [f["location"].get("chapter") or "",
                                "bible/timeline.md"],
                    "confidence": f["confidence"]})
    return out


def build(akar, cfg, chapter, budget=DEFAULT_BUDGET, model=""):
    """The context pack: sections with sources, token use, conflicts, cuts."""
    pieces = collect(akar, cfg, chapter)
    used = 0
    sections, dropped = [], []
    for piece in pieces:
        detail = token_mod.detail(piece["text"], model)
        if used + detail["high"] > budget:
            dropped.append({"name": piece["name"], "source": piece["source"],
                            "tokens": detail["tokens"]})
            continue
        used += detail["tokens"]
        sections.append({"name": piece["name"], "source": piece["source"],
                         "relevance": piece["relevance"], "tokens": detail["tokens"],
                         "token_low": detail["low"], "token_high": detail["high"],
                         "chars": len(piece["text"]), "text": piece["text"]})
    return {"schema": SCHEMA, "chapter": str(chapter), "budget_tokens": budget,
            "used_tokens": used, "sections": sections,
            "dropped": dropped, "truncated": bool(dropped),
            "conflicts": conflicts(akar, cfg, chapter),
            "token_label": "estimated", "token_method": "heuristic"
            if not _has_tokenizer() else "tokenizer",
            "token_provider": token_mod.provider_of(model),
            "sources": sorted({s["source"] for s in sections})}


def _has_tokenizer():
    return token_mod._tokenizer("a", "") is not None


def render(doc, lang=None):
    """Plain text view of the pack, with the source of each section."""
    say = lambda key, **kw: messages.render(lang, key, **kw)  # noqa: E731
    lines = [say("doc.retrieve.title", chapter=doc["chapter"],
                 budget=doc["budget_tokens"], used=doc["used_tokens"]), ""]
    for sec in doc["sections"]:
        lines += ["## %s  [%s]" % (sec["name"], sec["source"]), sec["text"], ""]
    for item in doc["dropped"]:
        lines.append(say("doc.retrieve.dropped", name=item["name"], tokens=item["tokens"]))
    return "\n".join(lines).rstrip() + "\n"
