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

## Coverage

`coverage` lists the ten areas the directive names: character inconsistency,
character growth, dialogue quality, subtext, scene effectiveness, timeline
contradiction, foreshadowing and payoff, plot thread consistency, voice drift,
emotional progression. `validate()` fails if an area has no case. `surface`
cases keep the deterministic checks (spelling, canon names, heading numbering,
voice-card bans, dialogue length) measured.
