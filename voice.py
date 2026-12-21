# language: en
"""Optional author voice profile and drift comparison.

A profile is built from author-approved samples only (files the author names on
the command line) and stored at ``bible/voice-profile.json``. Comparison looks
at narration only — dialogue belongs to the character, not to the narrator — and
never rewrites anything: every difference is a labelled candidate the author can
allow as an intentional change.

A sample shorter than ``MIN_SAMPLE_WORDS`` yields an ``uncertain`` profile: the
numbers are still shown, but no drift finding is raised from a thin baseline.
"""

import json
import re
import statistics as st
from collections import Counter
from pathlib import Path

import findings as contract
import project_paths
import publishing

SCHEMA = "novel-co-writer/voice@1"
MIN_SAMPLE_WORDS = 300
QUOTE = re.compile(r'"[^"]*"|“[^”]*”')
FIRST = re.compile(r"\b(aku|saya|ku)\b", re.I)
THIRD = re.compile(r"\b(ia|dia|nya)\b", re.I)
STOP = set("""yang dan di ke dari untuk pada dengan itu ini karena jika kalau tapi tetapi
lalu dan yang ia dia aku saya kita kami mereka adalah akan sudah telah belum tidak
bukan ada dalam oleh sebagai juga hanya saja lebih sangat sekali para sang si""".split())
THRESH_RHYTHM = 0.30
THRESH_RHYTHM_ABS = 2.5
THRESH_DIALOGUE = 25.0
THRESH_DICTION = 0.15


def _path(akar):
    return Path(akar) / "bible" / "voice-profile.json"


def _narration(text):
    return QUOTE.sub(" ", str(text or ""))


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.split()) > 1]


def metrics(text):
    """Narration metrics for a voice comparison. Dialogue is counted, not judged."""
    text = str(text or "")
    nar = _narration(text)
    sents = _sentences(nar)
    lengths = [len(s.split()) for s in sents]
    words = text.split()
    dialogue = sum(len(m.group(0).split()) for m in QUOTE.finditer(text))
    content = [w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ']+", nar)
               if w.lower() not in STOP and len(w) > 3]
    first = len(FIRST.findall(nar))
    third = len(THIRD.findall(nar))
    return {
        "words": len(words),
        "sentences": len(sents),
        "avg_sentence": round(st.mean(lengths), 2) if lengths else 0.0,
        "sd_sentence": round(st.pstdev(lengths), 2) if len(lengths) > 1 else 0.0,
        "dialogue_share": round(100 * dialogue / len(words), 1) if words else 0.0,
        "first_person_per_1000": round(1000 * first / len(words), 1) if words else 0.0,
        "third_person_per_1000": round(1000 * third / len(words), 1) if words else 0.0,
        "pov": "first" if first > third else ("third" if third else "unknown"),
        "em_dash_per_1000": round(1000 * nar.count("—") / len(words), 1) if words else 0.0,
        "top_words": [w for w, _ in Counter(content).most_common(15)],
    }


def build(samples):
    """Profile from ``[(path, text), ...]`` — author-approved samples only."""
    texts = [t for _, t in samples]
    combined = "\n\n".join(texts)
    base = metrics(combined)
    words = sum(len(t.split()) for t in texts)
    return {"schema": SCHEMA, "samples": [{"path": str(p), "words": len(t.split())}
                                           for p, t in samples],
            "words": words, "uncertain": words < MIN_SAMPLE_WORDS,
            "avg_sentence": base["avg_sentence"], "sd_sentence": base["sd_sentence"],
            "dialogue_share": base["dialogue_share"], "pov": base["pov"],
            "first_person_per_1000": base["first_person_per_1000"],
            "third_person_per_1000": base["third_person_per_1000"],
            "em_dash_per_1000": base["em_dash_per_1000"],
            "top_words": base["top_words"], "allowed": {}}


def load_profile(akar):
    p = _path(akar)
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("schema") == SCHEMA else None


def save_profile(akar, profile):
    p = _path(akar)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def allow(profile, chapter, reason=""):
    profile.setdefault("allowed", {})[chapter] = str(reason or "")
    return profile


def unallow(profile, chapter):
    profile.setdefault("allowed", {}).pop(chapter, None)
    return profile


def _finding(kind, chapter, line, quote, evidence, confidence):
    return contract.normalise({
        "id": "voice:%s:%d" % (kind.split("-", 1)[1], line or 0),
        "kind": kind, "severity": "warning", "confidence": confidence,
        "location": {"chapter": chapter, "line": line}, "quote": quote,
        "evidence": evidence, "action": "", "source": "voice",
        "subjective": True,
    }, None, chapter, source="voice")


def _first_line(text, word):
    for i, line in enumerate(str(text or "").splitlines(), 1):
        if word.lower() in line.lower():
            return i, line.strip()
    return None, ""


def compare(profile, text, chapter):
    """Drift candidates for one chapter against a profile. Never a verdict."""
    m = metrics(text)
    drift = {"chapter": chapter, "avg_sentence": m["avg_sentence"],
             "sd_sentence": m["sd_sentence"], "dialogue_share": m["dialogue_share"],
             "pov": m["pov"], "diction_overlap": 0.0, "allowed": False}
    base = profile.get("top_words") or []
    now = m["top_words"]
    if base and now:
        drift["diction_overlap"] = round(len(set(base) & set(now)) / len(set(base) | set(now)), 2)
    allowed = chapter in (profile.get("allowed") or {})
    drift["allowed"] = allowed
    if allowed:
        return drift, []
    if profile.get("uncertain"):
        return drift, []
    out = []
    a = float(profile.get("avg_sentence") or 0)
    if a and abs(m["avg_sentence"] - a) > max(THRESH_RHYTHM * a, THRESH_RHYTHM_ABS):
        line, quote = _first_line(text, ".")
        out.append(_finding("voice-drift-rhythm", chapter, line, quote,
                            "average sentence %.1f vs profile %.1f — may be intentional"
                            % (m["avg_sentence"], a), 0.5))
    if abs(m["dialogue_share"] - float(profile.get("dialogue_share") or 0)) > THRESH_DIALOGUE:
        out.append(_finding("voice-drift-dialogue", chapter, None, "",
                            "dialogue share %.1f%% vs profile %.1f%% — a dialogue-heavy "
                            "scene is not a defect" % (m["dialogue_share"],
                                                       profile.get("dialogue_share")), 0.3))
    if (profile.get("pov") in ("first", "third") and m["pov"] in ("first", "third")
            and m["pov"] != profile["pov"]):
        word = "aku" if m["pov"] == "first" else "ia"
        line, quote = _first_line(text, word)
        out.append(_finding("voice-drift-pov", chapter, line, quote,
                            "narration is %s-person, profile is %s-person — a POV change "
                            "can be deliberate" % (m["pov"], profile["pov"]), 0.6))
    if base and now and drift["diction_overlap"] < THRESH_DICTION:
        out.append(_finding("voice-drift-diction", chapter, None, "",
                            "top-word overlap %.2f with the profile — diction may have "
                            "shifted" % drift["diction_overlap"], 0.3))
    return drift, out
