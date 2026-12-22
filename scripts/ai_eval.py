#!/usr/bin/env python3
# language: en
"""AI editorial quality evaluation over the benchmark's model cases.

    python3 scripts/ai_eval.py                 # mock run (no network, free)
    python3 scripts/ai_eval.py --json
    python3 scripts/ai_eval.py --live --max-usd 0.05   # real provider, explicit budget

A mock run replays canned replies through the same review code path and is
never marked validated. A live run needs an explicit ``--max-usd`` budget
(no silent paid calls) and is marked ``validated: true``.

Metrics: evidence_accuracy (quote verbatim in the chapter), hallucination_rate
(1 - accuracy), actionability (finding has an action), voice_preservation
(narration metrics unchanged by the reply). ``--baseline`` exits 1 on a drop.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ai_eval  # noqa: E402

DEFAULT_CORPUS = ROOT / "benchmark" / "v1" / "cases.json"
DEFAULT_BASELINE = ROOT / "benchmark" / "v1" / "ai_eval_baseline.json"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(DEFAULT_CORPUS))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--max-usd", dest="max_usd", default="")
    ap.add_argument("--baseline", nargs="?", const=str(DEFAULT_BASELINE), default="")
    ap.add_argument("--write-baseline", dest="write_baseline", default="")
    args = ap.parse_args(argv)
    corpus = json.loads(Path(args.corpus).read_text(encoding="utf-8"))
    if args.live:
        ok, why = ai_eval.check_live_budget(args.max_usd)
        if not ok:
            print(why)
            return 2
        report = _live(corpus, float(args.max_usd))
    else:
        replies = ai_eval.canned_replies(corpus)
        report = ai_eval.evaluate(corpus, lambda c: replies[c["id"]], live=False)
    if args.write_baseline:
        Path(args.write_baseline).write_text(
            json.dumps({"schema": report["schema"], "mode": "mock",
                        "metrics": report["metrics"]}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    if args.baseline and Path(args.baseline).is_file():
        base = json.loads(Path(args.baseline).read_text(encoding="utf-8")).get("metrics") or {}
        report["regressions"] = ai_eval.baseline_compare(report["metrics"], base)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        m = report["metrics"]
        suara = ("%.2f" % m["voice_preservation"]) if m["voice_preservation"] is not None else "n/a"
        print("ai eval (%s): %d cases | evidence %.2f | hallucination %.2f | "
              "actionability %.2f | voice %s"
              % (report["mode"], m["cases"], m["evidence_accuracy"],
                 m["hallucination_rate"], m["actionability"], suara))
        for r in report.get("regressions") or []:
            print("REGRESSION", r["metric"], r["baseline"], "->", r["now"])
    return 1 if report.get("regressions") else 0


def _live(corpus, max_usd):
    """Call the configured provider once per model case, bounded by max_usd."""
    import writer  # noqa: E402
    konf = writer.konfigurasi(ROOT)
    if not konf.get("key"):
        sys.exit("no LLM key configured")
    harga = writer.harga_model(konf.get("model") or "")
    if not harga:
        sys.exit("model price unknown; a live run needs a priced model")
    budget = max_usd
    used = 0.0
    def reply(case):
        nonlocal used
        text = "\n".join(v for k, v in case["files"].items()
                          if k.startswith("chapters/"))
        prompt = _prompt(text)
        chat = {"model": konf["model"], "temperature": 0.2,
                "messages": [{"role": "user", "content": prompt}]}
        if used >= budget:
            raise SystemExit("live budget exhausted at %s" % case["id"])
        try:
            answer = writer.complete(chat, konf)
        except RuntimeError as e:
            raise SystemExit("live reply failed at %s: %s" % (case["id"], e))
        used += writer.perkiraan_biaya(writer.perkiraan_token(prompt),
                                       writer.perkiraan_token(answer), harga)
        return answer
    return ai_eval.evaluate(corpus, reply, live=True)


def _prompt(text):
    import novel  # noqa: E402
    return novel.review_ai_prompt(text)


if __name__ == "__main__":
    sys.exit(main())
