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


def run(corpus):
    """Score every deterministic case; model cases are listed, not scored."""
    results = []
    for case in corpus.get("cases") or []:
        if case.get("needs") != "deterministic":
            results.append({"id": case["id"], "category": case["category"],
                            "status": "skipped-model"})
            continue
        found = _findings(case)
        missing, unexpected = [], []
        for expected in case.get("expect") or []:
            matched = any(f["kind"] == expected["kind"]
                          and f["location"]["line"] == expected.get("line")
                          and expected["evidence"] in (f.get("quote") or "")
                          for f in found)
            if not matched:
                missing.append(expected)
        for trap in case.get("false_positives") or []:
            if any(f["kind"] == trap["kind"] for f in found):
                unexpected.append(trap)
        results.append({"id": case["id"], "category": case["category"],
                        "status": "fail" if (missing or unexpected) else "pass",
                        "missing": missing, "unexpected": unexpected})
    passed = sum(1 for r in results if r["status"] == "pass")
    failed = sum(1 for r in results if r["status"] == "fail")
    skipped = sum(1 for r in results if r["status"] == "skipped-model")
    return {"version": corpus.get("version"), "cases": len(results),
            "passed": passed, "failed": failed, "skipped_model": skipped,
            "results": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", default=str(DEFAULT_CORPUS))
    parser.add_argument("--json", action="store_true")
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
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
