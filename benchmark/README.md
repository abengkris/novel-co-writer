# Literary benchmark corpus

Synthetic stories for measuring the evaluators. No private manuscripts: every
case here was written for this benchmark. The dataset version lives in the
folder name and in `cases.json` (`v1/` → `"version": "1.0.0"`); bump the folder
when the schema or an annotation changes in a way that moves the scores.

## Run

```bash
python3 scripts/benchmark.py              # summary; exit 0 pass, 1 failed, 2 invalid corpus
python3 scripts/benchmark.py --json       # machine-readable report
python3 scripts/benchmark.py --corpus PATH
python3 tests/test_benchmark.py           # schema, annotations, reproducibility
```

No network and no paid API: cases marked `"needs": "model"` are listed as
`skipped-model` so future model-backed engines (L-001 … L-004) have a target,
and are never scored by this runner.

## Case fields

| field | meaning |
|---|---|
| `id` | unique case id |
| `category` | one of the ten `coverage` areas, or `surface` for deterministic mechanics |
| `polarity` | `positive` (clean), `negative` (defect present), `ambiguous`, `subjective` |
| `behaviour` | `must-find`, `must-not-find`, or `may-find` |
| `needs` | `deterministic` (scored here) or `model` (listed only) |
| `files` | project-relative files; at least one `chapters/bab-NN.md` |
| `expect` | findings that must appear: `kind`, 1-based `line`, `evidence` span that appears on that line |
| `false_positives` | kinds that must **not** fire, each with a `reason` |
| `accept` | allowed interpretations; required (at least two) for `ambiguous`/`subjective` |
| `notes` | why the case exists |

`KINDS` in `scripts/benchmark.py` is the closed list of deterministic finding
kinds the review engine can emit today (`heading`, `number`, `glossary`,
`spelling`, `voice-ban`, `voice-limit`, `saya`, `em-dash`, `brackets`,
`capital-tag`, `rhythm`, `openers`, `dialogue`). A case that expects a kind
outside that list fails validation on purpose: it would otherwise look covered
while nothing could ever match it.

## Metrics

`scripts/benchmark.py` scores every `needs: deterministic` case against the
case's declared kinds (the kinds in `expect` plus `false_positives`) and prints:

| metric | meaning |
|---|---|
| `precision`, `recall`, `f1` | micro-averaged over all scored cases; a hit needs the same kind, the same 1-based line, and the expected evidence span inside the engine's quote |
| `localization` | of the findings whose kind a case expects, how many landed on the expected line |
| `false_positive_rate` | share of scored cases where a forbidden kind fired or an unexpected finding of an expected kind appeared |
| `actionability` | share of emitted findings that carry a non-empty `action` string |
| `calibration` | per confidence bucket (`high` ≥ 0.9, `medium` ≥ 0.7, `low`), how many findings of expected kinds were supported by the case |
| `other_findings` | findings of kinds the case does not declare (the engine's generic style metrics); not counted as false positives, reported so the noise is visible |

`behaviour: may-find` cases count in the metrics without failing the run — that
is how a known miss (a defect the current engine cannot detect) is recorded:
it lowers recall instead of being quietly dropped. `subjective` cases are never
scored; the report labels them `skipped-model`.

The baseline lives in `benchmark/v1/baseline.json`:

```bash
python3 scripts/benchmark.py --write-baseline benchmark/v1/baseline.json  # after a deliberate improvement
python3 scripts/benchmark.py --baseline benchmark/v1/baseline.json        # regression gate, exit 1 on a drop
```

`precision`, `recall`, `f1`, `localization`, `actionability` must not fall and
`false_positive_rate` must not rise. Raise the baseline only together with a
case that proves the improvement.

## Coverage

`coverage` lists the ten areas the directive names: character inconsistency,
character growth, dialogue quality, subtext, scene effectiveness, timeline
contradiction, foreshadowing and payoff, plot thread consistency, voice drift,
emotional progression. `validate()` fails if an area has no case. `surface`
cases keep the deterministic checks (spelling, canon names, heading numbering,
voice-card bans, dialogue length) measured.

## AI editorial quality evaluation (A-006)

`scripts/ai_eval.py` scores the ten `needs: model` cases through the same
`novel.review_ai_findings` code path a real review uses:

```bash
python3 scripts/ai_eval.py                 # mock run: canned replies, no network
python3 scripts/ai_eval.py --json
python3 scripts/ai_eval.py --baseline      # exit 1 on a drop vs the mock baseline
python3 scripts/ai_eval.py --live --max-usd 0.05   # real provider, explicit budget
```

| metric | meaning |
|---|---|
| `evidence_accuracy` | share of AI findings whose quote is verbatim in the chapter |
| `hallucination_rate` | 1 − evidence_accuracy |
| `actionability` | share of AI findings that carry an action |
| `voice_preservation` | narration metrics unchanged by the reply (chapter replies only; `null` otherwise) |

A **mock** run is never `validated`; only a live run is. A live run needs an
explicit `--max-usd` budget (without it the script exits 2 — no silent paid
calls). The mock baseline is `benchmark/v1/ai_eval_baseline.json`.

Live check (2026-12-21, deepseek-v4.1-flash, `--max-usd 0.05`): 10 cases,
evidence 0.89, hallucination 0.11, actionability 1.00. That is one observation,
not a validated benchmark.
