# language: en
"""AI editorial quality evaluation: evidence accuracy, hallucinated quotes,
actionability, voice preservation — with mock and live runs kept apart.

A *mock* run replays canned model replies through the same code path as a
live run (``novel.review_ai_findings``) and costs nothing. A *live* run calls
the configured provider and therefore needs an explicit budget flag; without
one it is refused. The report never claims validated quality from a mock run:
``validated`` is true only for a live run.
"""

import json
import re
from pathlib import Path

import novel
import voice as voice_mod

SCHEMA = "novel-co-writer/ai-eval@1"
LIVE_BUDGET_ENV = "NCW_AI_EVAL_BUDGET_USD"


def model_cases(corpus):
    return [c for c in corpus.get("cases") or [] if c.get("needs") == "model"]


def _chapter_text(case):
    return "\n".join(v for k, v in (case.get("files") or {}).items()
                     if k.startswith("chapters/"))


def score(findings, text):
    """Evidence accuracy, hallucination rate, actionability for one reply."""
    total = len(findings)
    if not total:
        return {"findings": 0, "evidence_accuracy": 0.0,
                "hallucination_rate": 0.0, "actionability": 0.0,
                "quotes_verified": 0}
    verified = sum(1 for f in findings if f.get("quote") and f["quote"] in text)
    with_action = sum(1 for f in findings if str(f.get("action") or "").strip())
    return {"findings": total,
            "evidence_accuracy": round(verified / total, 4),
            "hallucination_rate": round(1 - verified / total, 4),
            "actionability": round(with_action / total, 4),
            "quotes_verified": verified}


def voice_preservation(before, after):
    """How much the narration voice metrics moved (0 = identical)."""
    a, b = voice_mod.metrics(before), voice_mod.metrics(after)
    keys = ("avg_sentence", "sd_sentence", "dialogue_share")
    delta = 0.0
    for k in keys:
        base = float(a.get(k) or 0)
        delta += abs(float(b.get(k) or 0) - base) / (abs(base) or 1.0)
    return round(1.0 - min(1.0, delta / len(keys)), 4)


def is_chapter_like(reply):
    """True when a reply is a rewritten chapter (so voice can be compared)."""
    return str(reply or "").lstrip().startswith("# Bab")


def evaluate(corpus, reply_fn, live=False):
    """Run every model case through ``reply_fn(case) -> model reply text``."""
    rows = []
    for case in model_cases(corpus):
        text = _chapter_text(case)
        reply = reply_fn(case)
        findings = novel.review_ai_findings(reply, text, case["id"])
        s = score(findings, text)
        s.update({"id": case["id"], "category": case["category"],
                  "voice_preservation": voice_preservation(text, reply)
                  if is_chapter_like(reply) else None})
        rows.append(s)
    n = len(rows) or 1
    voice = [r["voice_preservation"] for r in rows if r["voice_preservation"] is not None]
    agg = {
        "cases": len(rows),
        "evidence_accuracy": round(sum(r["evidence_accuracy"] for r in rows) / n, 4),
        "hallucination_rate": round(sum(r["hallucination_rate"] for r in rows) / n, 4),
        "actionability": round(sum(r["actionability"] for r in rows) / n, 4),
        "voice_preservation": round(sum(voice) / len(voice), 4) if voice else None,
        "cases_with_findings": sum(1 for r in rows if r["findings"]),
    }
    return {"schema": SCHEMA, "mode": "live" if live else "mock",
            "validated": bool(live), "metrics": agg, "cases": rows}


def canned_replies(corpus):
    """Deterministic mock replies: a mix of honest and hallucinated findings."""
    replies = {}
    for case in model_cases(corpus):
        text = _chapter_text(case)
        lines = [ln for ln in text.splitlines() if ln.strip()][1:2] or [text[:40]]
        quote = lines[0].strip()[:60]
        honest = {"quote": quote, "issue": "Perlu ditinjau.", "severity": "medium",
                  "action": "Baca ulang adegan ini."}
        made_up = {"quote": "kalimat karangan yang tidak ada", "issue": "Karangan.",
                   "severity": "low", "action": ""}
        replies[case["id"]] = json.dumps({"findings": [honest, made_up]})
    return replies


def check_live_budget(argv_budget):
    """A live run needs an explicit positive budget (no silent paid calls)."""
    try:
        value = float(argv_budget or 0)
    except (TypeError, ValueError):
        value = 0.0
    if value <= 0:
        return False, "live evaluation needs an explicit budget (--max-usd)"
    return True, ""


def baseline_compare(now, base):
    """Regressions: a metric that got worse than the recorded baseline."""
    out = []
    for key in ("evidence_accuracy", "actionability", "voice_preservation"):
        if base.get(key) is None or now.get(key) is None:
            continue
        if now[key] < base[key]:
            out.append({"metric": key, "baseline": base[key], "now": now[key]})
    if base.get("hallucination_rate") is not None and now.get("hallucination_rate") is not None \
            and now["hallucination_rate"] > base["hallucination_rate"]:
        out.append({"metric": "hallucination_rate", "baseline": base["hallucination_rate"],
                    "now": now["hallucination_rate"]})
    return out
