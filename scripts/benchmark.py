#!/usr/bin/env python3
# language: en
"""Run the synthetic benchmark corpus against the deterministic review engine.

Usage:
    python3 scripts/benchmark.py [--corpus PATH] [--json]

No network access and no paid API: cases marked ``"needs": "model"`` are
reported as ``skipped-model`` so a future model-backed engine has a target,
but they are never scored here. Exit codes: 0 all deterministic cases pass,
1 a case failed its expectation, 2 the corpus failed schema validation.
"""

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import novel  # noqa: E402
import publishing  # noqa: E402

DEFAULT_CORPUS = ROOT / "benchmark" / "v1" / "cases.json"
KINDS = {"heading", "number", "glossary", "spelling", "voice-ban", "voice-limit",
         "saya", "em-dash", "brackets", "capital-tag", "rhythm", "openers", "dialogue"}
POLARITY = ("positive", "negative", "ambiguous", "subjective")
BEHAVIOUR = ("must-find", "must-not-find", "may-find")
NEEDS = ("deterministic", "model")
PROJECT = {"title": "Benchmark", "author": "Benchmark", "language": "id",
           "date": "2026-01-01", "uuid": "urn:uuid:00000000-0000-0000-0000-000000000000"}


def validate(corpus):
    """Return a list of schema/annotation problems; empty means valid."""
    problems = []
    if not isinstance(corpus, dict):
        return ["corpus is not a JSON object"]
    if not str(corpus.get("version") or "").strip():
        problems.append("missing version")
    coverage = corpus.get("coverage") or []
    cases = corpus.get("cases") or []
    if not cases:
        problems.append("no cases")
    seen = set()
    covered = set()
    for case in cases:
        cid = str(case.get("id") or "")
        if not cid:
            problems.append("case without id")
            continue
        if cid in seen:
            problems.append("duplicate id: " + cid)
        seen.add(cid)
        category = case.get("category")
        covered.add(category)
        if category not in coverage and category != "surface":
            problems.append(cid + ": unknown category " + str(category))
        if case.get("polarity") not in POLARITY:
            problems.append(cid + ": bad polarity")
        if case.get("behaviour") not in BEHAVIOUR:
            problems.append(cid + ": bad behaviour")
        if case.get("needs") not in NEEDS:
            problems.append(cid + ": bad needs")
        files = case.get("files") or {}
        chapters = {k: v for k, v in files.items() if k.startswith("chapters/")}
        if not chapters:
            problems.append(cid + ": no chapter file")
        lines = []
        for text in chapters.values():
            lines.extend(text.splitlines())
        for item in case.get("expect") or []:
            if item.get("kind") not in KINDS:
                problems.append(cid + ": unknown kind " + str(item.get("kind")))
            evidence = str(item.get("evidence") or "")
            if not evidence or not any(evidence in ln for ln in lines):
                problems.append(cid + ": evidence not in a chapter line: " + evidence)
            number = item.get("line")
            if not isinstance(number, int) or not (1 <= number <= len(lines)):
                problems.append(cid + ": line out of range: " + str(number))
            elif evidence and evidence not in "\n".join(lines).splitlines()[number - 1]:
                problems.append(cid + ": evidence not on line %s" % number)
        for fp in case.get("false_positives") or []:
            if fp.get("kind") not in KINDS:
                problems.append(cid + ": unknown false-positive kind")
            if not str(fp.get("reason") or "").strip():
                problems.append(cid + ": false positive without reason")
        if case.get("behaviour") == "must-find" and not (case.get("expect") or []):
            problems.append(cid + ": must-find without expect")
        if case.get("behaviour") == "must-not-find" and not (case.get("false_positives") or []):
            problems.append(cid + ": must-not-find without false_positives")
        if case.get("polarity") in ("ambiguous", "subjective") and not (case.get("accept") or []):
            problems.append(cid + ": ambiguous/subjective needs accept")
    for category in coverage:
        if category not in covered:
            problems.append("coverage missing: " + category)
    return problems


def _findings(case):
    """Run the deterministic review engine on a throwaway project for one case."""
    tmp = Path(tempfile.mkdtemp(prefix="ncw-bench-")) / case["id"]
    try:
        (tmp / ".ncw").mkdir(parents=True)
        (tmp / ".ncw" / "project.json").write_text(json.dumps(PROJECT), encoding="utf-8")
        for rel, text in (case.get("files") or {}).items():
            path = tmp / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        cfg = novel.load(tmp)
        found = []
        for p in sorted((tmp / "chapters").glob("bab-*.md")):
            found.extend(novel.review_findings(cfg, p, publishing.chapter_number(p)))
        return found
    finally:
        shutil.rmtree(tmp.parent, ignore_errors=True)


def _ratio(part, total):
    return round(part / total, 4) if total else 0.0


def _bucket(confidence):
    try:
        value = float(confidence)
    except (TypeError, ValueError):
        return "unknown"
    if value >= 0.9:
        return "high"
    if value >= 0.7:
        return "medium"
    return "low"


def _score_case(case, found):
    """Per-case confusion counts over the kinds the case declares."""
    expected = case.get("expect") or []
    expected_kinds = {e["kind"] for e in expected}
    forbidden = {t["kind"] for t in case.get("false_positives") or []}
    matched = [False] * len(expected)
    tp = fp = 0
    used = set()
    for index, item in enumerate(expected):
        for pos, f in enumerate(found):
            if pos in used or f["kind"] != item["kind"]:
                continue
            if f["location"]["line"] != item.get("line"):
                continue
            if item["evidence"] not in (f.get("quote") or ""):
                continue
            matched[index] = True
            used.add(pos)
            break
        tp += 1 if matched[index] else 0
    by_kind = [f for f in found if f["kind"] in expected_kinds]
    on_expected_line = 0
    for f in by_kind:
        if any(f["kind"] == e["kind"] and f["location"]["line"] == e.get("line")
               for e in expected):
            on_expected_line += 1
    for pos, f in enumerate(found):
        if pos in used:
            continue
        if f["kind"] in forbidden or f["kind"] in expected_kinds:
            fp += 1
    fn = sum(1 for hit in matched if not hit)
    other = [f for f in found if f["kind"] not in expected_kinds | forbidden]
    return {"tp": tp, "fp": fp, "fn": fn,
            "by_kind": len(by_kind), "on_expected_line": on_expected_line,
            "other": len(other), "findings": found,
            "missing": [expected[i] for i, hit in enumerate(matched) if not hit],
            "unexpected": [t for t in case.get("false_positives") or []
                           if any(f["kind"] == t["kind"] for f in found)]}


def run(corpus):
    """Score every deterministic case; model cases are listed, not scored."""
    results = []
    totals = {"tp": 0, "fp": 0, "fn": 0, "by_kind": 0, "on_expected_line": 0,
              "other": 0, "findings": 0, "with_action": 0,
              "cases_fp": 0, "scored": 0}
    calibration = {}
    for case in corpus.get("cases") or []:
        if case.get("needs") != "deterministic":
            results.append({"id": case["id"], "category": case["category"],
                            "status": "skipped-model"})
            continue
        found = _findings(case)
        scored = _score_case(case, found)
        for key in ("tp", "fp", "fn", "by_kind", "on_expected_line", "other"):
            totals[key] += scored[key]
        totals["findings"] += len(found)
        totals["with_action"] += sum(1 for f in found if str(f.get("action") or "").strip())
        totals["cases_fp"] += 1 if scored["fp"] else 0
        totals["scored"] += 1
        expected_kinds = {e["kind"] for e in case.get("expect") or []}
        for f in found:
            if f["kind"] not in expected_kinds:
                continue
            bucket = _bucket(f.get("confidence"))
            slot = calibration.setdefault(bucket, {"n": 0, "supported": 0})
            slot["n"] += 1
            slot["supported"] += 1 if any(
                f["kind"] == e["kind"] and f["location"]["line"] == e.get("line")
                for e in case.get("expect") or []) else 0
        results.append({"id": case["id"], "category": case["category"],
                        "status": "fail" if (
                            (scored["missing"] and case.get("behaviour") == "must-find")
                            or scored["unexpected"]) else "pass",
                        "tp": scored["tp"], "fp": scored["fp"], "fn": scored["fn"],
                        "missing": scored["missing"],
                        "unexpected": scored["unexpected"]})
    passed = sum(1 for r in results if r["status"] == "pass")
    failed = sum(1 for r in results if r["status"] == "fail")
    skipped = sum(1 for r in results if r["status"] == "skipped-model")
    precision = _ratio(totals["tp"], totals["tp"] + totals["fp"])
    recall = _ratio(totals["tp"], totals["tp"] + totals["fn"])
    metrics = {
        "scored_cases": totals["scored"],
        "tp": totals["tp"], "fp": totals["fp"], "fn": totals["fn"],
        "precision": precision,
        "recall": recall,
        "f1": round(2 * precision * recall / (precision + recall), 4)
        if (precision + recall) else 0.0,
        "localization": _ratio(totals["on_expected_line"], totals["by_kind"]),
        "false_positive_rate": _ratio(totals["cases_fp"], totals["scored"]),
        "actionability": _ratio(totals["with_action"], totals["findings"]),
        "other_findings": totals["other"],
        "calibration": calibration,
    }
    return {"version": corpus.get("version"), "cases": len(results),
            "passed": passed, "failed": failed, "skipped_model": skipped,
            "metrics": metrics, "results": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", default=str(DEFAULT_CORPUS))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--baseline", help="compare metrics with a baseline file")
    parser.add_argument("--write-baseline", help="write metrics to a baseline file")
    args = parser.parse_args(argv)
    corpus = json.loads(Path(args.corpus).read_text(encoding="utf-8"))
    problems = validate(corpus)
    if problems:
        if args.json:
            print(json.dumps({"valid": False, "problems": problems}, indent=2))
        else:
            for line in problems:
                print("invalid:", line)
        return 2
    report = run(corpus)
    if args.write_baseline:
        Path(args.write_baseline).write_text(
            json.dumps({"version": report["version"], "metrics": report["metrics"]},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    regresi = []
    if args.baseline and Path(args.baseline).is_file():
        base = json.loads(Path(args.baseline).read_text(encoding="utf-8")).get("metrics") or {}
        for key in ("precision", "recall", "f1", "localization",
                    "false_positive_rate", "actionability"):
            if key not in base:
                continue
            now = report["metrics"][key]
            worse = (now > base[key]) if key == "false_positive_rate" else (now < base[key])
            if worse:
                regresi.append({"metric": key, "baseline": base[key], "now": now})
    if regresi:
        report["regressions"] = regresi
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("corpus v%s: %d cases, %d passed, %d failed, %d skipped (model)"
              % (report["version"], report["cases"], report["passed"],
                 report["failed"], report["skipped_model"]))
        for item in report["results"]:
            if item["status"] == "fail":
                print("FAIL", item["id"], "missing:", item["missing"],
                      "unexpected:", item["unexpected"])
        m = report["metrics"]
        print("deterministic: P %.2f R %.2f F1 %.2f | localization %.2f | FPR %.2f "
              "| actionability %.2f | other findings %d"
              % (m["precision"], m["recall"], m["f1"], m["localization"],
                 m["false_positive_rate"], m["actionability"], m["other_findings"]))
        print("subjective: %d cases not scored (model required)" % report["skipped_model"])
        for item in report.get("regressions") or []:
            print("REGRESSION", item["metric"], "baseline", item["baseline"], "now", item["now"])
    return 1 if (report["failed"] or report.get("regressions")) else 0


if __name__ == "__main__":
    sys.exit(main())
