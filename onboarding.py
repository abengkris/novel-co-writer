# language: en
"""Guided onboarding: set up a new book one step at a time.

State lives in `.ncw/project.json` under ``onboarding``:
``{"step": "basics"|"character"|"conflict"|"chapter"|"done",
   "done": bool, "skipped": bool, "answers": {...}}``.
A project created by ``novel init`` starts at ``basics``; projects created
before this feature have no ``onboarding`` key and are not eligible, so the
flow never touches an existing book.
"""

import re
from pathlib import Path

import project_paths
import publishing

STEPS = ("basics", "character", "conflict", "chapter", "done")
FIELDS = {
    "basics": ("title", "author", "genre", "target_words", "premise"),
    "character": ("character_name", "character_desire", "character_flaw"),
    "conflict": ("conflict",),
    "chapter": ("chapter_title", "opening_line"),
}
SCENE_TEMPLATE = (
    "# Rencana Bab 1 — %s\n\n"
    "- Siapa yang menanggung adegan ini?\n"
    "- Ia mau apa?\n"
    "- Apa yang menghalangi?\n"
)


class OnboardingError(RuntimeError):
    """Refusal from the onboarding engine; ``code`` names the failure."""

    def __init__(self, code, detail=None):
        super().__init__(code)
        self.code = code
        self.detail = detail


def _file(akar):
    return project_paths.resolve_paths(akar).project_file


def _read(akar):
    data = project_paths.read_json(_file(akar), {})
    return data if isinstance(data, dict) else {}


def state(akar):
    raw = _read(akar).get("onboarding")
    raw = raw if isinstance(raw, dict) else {}
    step = raw.get("step") if raw.get("step") in STEPS else "done"
    return {"step": step,
            "done": bool(raw.get("done")) or step == "done",
            "skipped": bool(raw.get("skipped")),
            "answers": dict(raw.get("answers") or {})}


def eligible(akar):
    """True when this project was created with onboarding still pending."""
    return not state(akar)["done"]


def _save(akar, st):
    data = _read(akar)
    data["onboarding"] = {"step": st["step"], "done": bool(st["done"]),
                          "skipped": bool(st["skipped"]),
                          "answers": st["answers"]}
    project_paths.write_json(_file(akar), data)
    return st


def skip(akar):
    st = state(akar)
    st.update(done=True, skipped=True, step="done")
    return _save(akar, st)


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "tokoh"


def _set_section(teks, title, body):
    """Replace a ``## title`` section or append it to the document."""
    pola = re.compile(r"^## %s\s*$.*?(?=^## |\Z)" % re.escape(title), re.M | re.S)
    blok = "## %s\n\n%s\n\n" % (title, body.strip())
    if pola.search(teks):
        return pola.sub(blok, teks, count=1)
    return (teks.rstrip() + "\n\n" + blok).lstrip("\n")


def _apply_basics(akar, answers, new):
    data = _read(akar)
    written = []
    title = str(new.get("title") or "").strip()
    author = str(new.get("author") or "").strip()
    if title:
        data["title"] = title
        written.append("title")
    if author:
        data["author"] = author
        written.append("author")
    if not str(data.get("title") or "").strip() or not str(data.get("author") or "").strip():
        raise OnboardingError("title")
    if new.get("genre"):
        data["genre"] = str(new["genre"]).strip()[:80]
        written.append("genre")
    if new.get("target_words") not in (None, ""):
        try:
            words = int(new["target_words"])
        except (TypeError, ValueError):
            raise OnboardingError("target_words")
        if words < 0:
            raise OnboardingError("target_words")
        data["target_kata"] = words
        written.append("target_kata")
    premise = str(new.get("premise") or "").strip()
    if premise:
        data["premise"] = premise
        index = akar / "bible" / "index.md"
        teks = index.read_text(encoding="utf-8") if index.exists() else "# %s\n" % data["title"]
        publishing.write_atomic(index, _set_section(teks, "Premis", premise))
        written.append("premise")
    project_paths.write_json(_file(akar), data)
    return written


def _apply_character(akar, answers, new):
    name = str(new.get("character_name") or "").strip()
    if not name:
        return []
    desire = str(new.get("character_desire") or "").strip()
    flaw = str(new.get("character_flaw") or "").strip()
    p = akar / "bible" / "characters" / (_slug(name) + ".md")
    teks = "\n".join([
        "# " + name, "",
        "- Peran: tokoh utama",
        "- Usia:",
        "- Penampilan:",
        "- Keinginan: " + desire,
        "- Ketakutan: " + flaw,
        "- Kebiasaan:",
        "- Cara bicara:",
        "- Rahasia:",
        "",
    ])
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        publishing.write_atomic(p, teks)
    return ["character"]


def _apply_conflict(akar, answers, new):
    conflict = str(new.get("conflict") or "").strip()
    if not conflict:
        return []
    index = akar / "bible" / "index.md"
    teks = index.read_text(encoding="utf-8") if index.exists() else "# %s\n" % _read(akar).get("title", "")
    publishing.write_atomic(index, _set_section(teks, "Konflik inti", conflict))
    return ["conflict"]


def _apply_chapter(akar, answers, new):
    title = str(new.get("chapter_title") or "").strip() or "Judul"
    opening = str(new.get("opening_line") or "").strip()
    p = akar / "chapters" / "bab-01.md"
    body = ["# Bab 1 — %s" % title, "",
            opening or "[Tulis adegan pertama di sini.]", ""]
    p.parent.mkdir(parents=True, exist_ok=True)
    publishing.write_atomic(p, "\n".join(body))
    written = ["chapter"]
    scene = akar / "scenes" / "bab-01.md"
    if not scene.exists():
        scene.parent.mkdir(parents=True, exist_ok=True)
        publishing.write_atomic(scene, SCENE_TEMPLATE % title)
        written.append("scene")
    return written


_HANDLERS = {"basics": _apply_basics, "character": _apply_character,
             "conflict": _apply_conflict, "chapter": _apply_chapter}


def apply(akar, answers):
    """Apply the answers for the current step and advance one step."""
    akar = Path(akar)
    st = state(akar)
    if st["done"]:
        raise OnboardingError("done")
    step = st["step"]
    new = {k: v for k, v in (answers or {}).items() if v not in (None, "")}
    written = _HANDLERS[step](akar, st["answers"], new)
    st["answers"].update(new)
    st["step"] = STEPS[STEPS.index(step) + 1]
    st["done"] = st["step"] == "done"
    _save(akar, st)
    return st, written


def run(akar, answers):
    """Apply every step the answers cover, stopping at the first without input."""
    answers = answers or {}
    written = []
    st = state(akar)
    for _ in STEPS:
        if st["done"]:
            break
        fields = FIELDS.get(st["step"], ())
        if not any(answers.get(f) not in (None, "") for f in fields):
            break
        st, done = apply(akar, answers)
        written.extend(done)
    return st, written
