# language: en
"""Structured revision lifecycle: draft → critique → compare → approve.

A revision is stored in ``revisions/proposals/<id>.json`` with its draft text in
``<id>.md`` — never in ``chapters/``. The original manuscript is untouched
until the author explicitly approves; approving takes a verified snapshot first
and refuses when the chapter changed since the draft was made. A rejected
revision keeps its record and text (retention policy: nothing is deleted).
"""

import difflib
import hashlib
import time
import uuid
from pathlib import Path

import publishing
import project_paths
import writer
import usage as usage_mod

SCHEMA = "novel-co-writer/revision@1"
STATES = ("drafted", "critiqued", "applied", "rejected", "failed")


def store(akar):
    return Path(akar) / "revisions" / "proposals"


def _json_path(akar, rid):
    return store(akar) / ("%s.json" % rid)


def _text_path(akar, rid):
    return store(akar) / ("%s.md" % rid)


def new_id():
    return "r-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), uuid.uuid4().hex[:6])


def _stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def list_records(akar):
    folder = store(akar)
    if not folder.is_dir():
        return []
    out = []
    for p in sorted(folder.glob("*.json")):
        data = project_paths.read_json(p, None)
        if isinstance(data, dict) and data.get("schema") == SCHEMA:
            out.append(data)
    return out


def load(akar, rid):
    data = project_paths.read_json(_json_path(akar, rid), None)
    return data if isinstance(data, dict) and data.get("schema") == SCHEMA else None


def text_of(akar, rid):
    p = _text_path(akar, rid)
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def _save(akar, rec, text=None):
    store(akar).mkdir(parents=True, exist_ok=True)
    if text is not None:
        publishing.write_atomic(_text_path(akar, rec["id"]), text)
    rec["updated"] = _stamp()
    project_paths.write_json(_json_path(akar, rec["id"]), rec)
    return rec


def hash_text(text):
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def diff_lines(old, new):
    return list(difflib.unified_diff(str(old).splitlines(), str(new).splitlines(),
                                     fromfile="naskah", tofile="usulan", lineterm=""))


def diff_stats(old, new):
    lines = diff_lines(old, new)
    added = sum(1 for x in lines if x.startswith("+") and not x.startswith("+++"))
    removed = sum(1 for x in lines if x.startswith("-") and not x.startswith("---"))
    return {"added": added, "removed": removed}


def _clean(text):
    text = str(text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines)
    return text.strip() + "\n" if text.strip() else ""


def draft(akar, cfg, chapter, instruction="", konf=None, model=None):
    """Ask the model for a new chapter text; the manuscript is never written."""
    path = Path(akar) / cfg.get("chapters", "chapters") / (chapter + ".md")
    if not path.is_file():
        raise FileNotFoundError(str(path))
    original = path.read_text(encoding="utf-8")
    _, base_hash, _ = publishing.read_file(path)
    rec = {"schema": SCHEMA, "id": new_id(), "chapter": chapter,
           "state": "drafted", "created": _stamp(), "updated": _stamp(),
           "instruction": str(instruction or ""), "model": "",
           "base_hash": base_hash, "draft_hash": "", "source": "llm",
           "history": [{"at": _stamp(), "action": "drafted"}],
           "critique": [], "snapshot": "", "error": ""}
    prompt = ("Rewrite this chapter following the instruction. Return only the new "
              "chapter text, no explanation, no code fence.\n\nInstruction: %s\n\n"
              "Chapter:\n%s" % (instruction or "Improve the prose.", original))
    konf = dict(konf or {})
    if model:
        konf["model"] = model
    rec["model"] = str(konf.get("model") or "")
    chat = {"model": konf.get("model"), "temperature": 0.2,
            "messages": [{"role": "user", "content": prompt}]}
    try:
        text, usage = writer.chat_with_usage(chat, konf)
        text = _clean(text)
        if not text.strip():
            raise RuntimeError("empty reply")
    except (Exception, SystemExit) as e:  # writer.complete exits on HTTP errors
        rec["state"] = "failed"
        rec["error"] = str(getattr(e, "code", None) or e)[:500]
        usage_mod.record(akar, "revision-draft", rec["model"], ok=False,
                         error=rec["error"], chapter=chapter,
                         secret=konf.get("key") or "")
        rec["history"].append({"at": _stamp(), "action": "failed"})
        _save(akar, rec)
        return rec
    usage_mod.record(akar, "revision-draft", rec["model"], usage=usage,
                     chapter=chapter, secret=konf.get("key") or "")
    rec["draft_hash"] = hash_text(text)
    _save(akar, rec, text)
    return rec


def record_critique(akar, rec, findings):
    rec["critique"] = findings
    rec["state"] = "critiqued"
    rec["history"].append({"at": _stamp(), "action": "critiqued"})
    return _save(akar, rec)


def mark(akar, rec, state):
    rec["state"] = state
    rec["history"].append({"at": _stamp(), "action": state})
    return _save(akar, rec)


def approve(akar, rec, snapshot_fn=None, verify_fn=None):
    """Apply a drafted revision — explicit author action, with a verified snapshot.

    Refuses when the chapter changed since the draft (``base_hash`` mismatch)
    or the draft text no longer matches its recorded hash.
    """
    if rec.get("state") == "applied":
        raise RuntimeError("revision already applied")
    chapter = rec["chapter"]
    path = Path(akar) / "chapters" / (chapter + ".md")
    if not path.is_file():
        raise FileNotFoundError(str(path))
    current, current_hash, _ = publishing.read_file(path)
    if rec.get("base_hash") and current_hash != rec["base_hash"]:
        rec["error"] = "chapter changed since the draft"
        rec["state"] = "rejected"
        rec["history"].append({"at": _stamp(), "action": "approve_refused"})
        _save(akar, rec)
        raise RuntimeError("chapter changed since the draft")
    text = text_of(akar, rec["id"])
    if rec.get("draft_hash") and hash_text(text) != rec["draft_hash"]:
        raise RuntimeError("draft text changed")
    if snapshot_fn is not None:
        snap = snapshot_fn(akar, "sebelum-revisi")
        if verify_fn is not None:
            verify_fn(akar, snap)
        rec["snapshot"] = Path(snap).name
    publishing.write_atomic(path, text)
    rec["state"] = "applied"
    rec["history"].append({"at": _stamp(), "action": "applied"})
    return _save(akar, rec)
