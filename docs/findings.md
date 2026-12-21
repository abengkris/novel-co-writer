# Finding contract

Every engine returns the same finding shape: the deterministic review rules,
`novel review --ai`, and the continuity audit. `findings.py` owns the shape, the
quote verification, and the dedupe.

| key | meaning |
|---|---|
| `id` | stable id (`kind[:tag]:line`) used for dismissals |
| `kind` | rule family, e.g. `spelling`, `glossary`, `voice-ban`, `ai`, `plot` |
| `severity` | `error`, `warning`, or `info` — error blocks `novel finalize` |
| `confidence` | 0.0–1.0, the engine's own certainty |
| `location` | `{"chapter": "bab-01", "line": 12}`; `line` is `null` when the finding has no line or cannot be located |
| `quote` | the manuscript text the finding is about |
| `evidence` | what supports it: the rule, the metric, or the model's issue statement |
| `action` | the suggested fix, when the engine has one |
| `source` | `deterministic`, `ai`, or `continuity` |
| `disposition` | `open`, `dismissed`, or `kept` (author decision, stored in `.ncw/workspace.json`) |
| `uncertain` | `true` when the quote is not verbatim in the chapter or the model gave no usable location |
| `refs` | codex/Bible entities mentioned by the finding (`story.link_findings`) |

## Rules

- **No fabricated quotations.** A quote is located by exact substring search in
  the chapter. If it is not there, the finding is kept with `uncertain: true`
  and `location.line: null` — never silently dropped, never given a line it
  does not have.
- **Severity vocabulary.** Engines that speak `high`/`medium`/`low` are mapped
  to `error`/`warning`/`info` on the way in; `confidence` is clamped to 0–1.
- **Duplicates.** `findings.dedupe()` drops repeats of the same kind, line, and
  quote, so two engines reporting the same sentence yield one finding.
- **Serialisation.** Findings are JSON-serialisable as-is and are what
  `output/review/bab-NN.json`, `output/continuity/bab-NN.json`, and the Web UI
  panels render.
