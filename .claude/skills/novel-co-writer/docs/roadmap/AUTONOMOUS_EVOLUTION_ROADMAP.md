# Autonomous Evolution Roadmap

Working register for the reliability-first evolution of Novel Co-Writer. It sits
next to the product roadmap (`docs/roadmap.md`, phases F1–F7) and does not
replace it: the product roadmap owns features, this document owns the tasks that
make the product trustworthy, testable, and measurable.

Every task has an ID, a scope, acceptance criteria, a test plan, and a status.
A task is `done` only when its acceptance criteria were checked against real
tool output; otherwise it stays `in progress` or `not started`. Commit and PR
references are added when the work lands.

Baseline at the start of this program (2026-12-20, branch `main`):

- Commit `9109162` (`webui: let the embedding page install a storage adapter`),
  version 2.42.0, last release tag `v2.41.0`.
- CI on `9109162` green: `smoke` and `install` on Python 3.9–3.14, `build`,
  `visual`.
- 18 test files, 585 `def test_`, 11,186 lines of Python plus one 3,589-line
  `webui_assets/index.html`.
- Known gaps from the audit (`/root/audit-novel-co-writer-report.md`):
  one flaky visual subtest, 13 test files (127 tests) never run in CI, no CSP,
  in-place snapshot restore, duplicated timeline slicing, documentation drift.

## Task register

### Phase 0 — Reliability and trust

| ID | Title | Priority | Complexity | Depends on | Status |
|---|---|---|---|---|---|
| R-001 | Baseline and regression inventory | P0 | S | — | done |
| R-002 | Stabilize flaky visual test | P0 | M | R-001 | done |
| R-003 | Complete CI test coverage | P0 | S | R-001 | done |
| R-004 | Secure browser response headers | P0 | M | — | done |
| R-005 | Atomic and recoverable snapshot restore | P0 | L | — | done |
| R-006 | Remove duplicated timeline logic | P0 | S | — | done |
| R-007 | Documentation and roadmap integrity | P0 | M | R-002…R-006 | done |
| R-008 | Timing-test budget (bible panel) | P0 | S | R-001 | done |

### Phase 1 — Core writer workflow (W)

| ID | Title | Priority | Complexity | Depends on | Status |
|---|---|---|---|---|---|
| W-001 | Structured editorial review | P1 | L | R-001, R-003 | done |
| W-002 | Shared continuity engine and CLI | P1 | L | R-003, R-006 | done |
| W-003 | Guided onboarding | P1 | L | R-007 | done |
| W-004 | Unified story intelligence integration | P1 | XL | W-001, W-002 | done |
| W-005 | Publishing and finalization workflow | P2 | M | W-001, W-003 | done |

### Phase 2 — Literary evaluation foundation (E)

| ID | Title | Priority | Complexity | Depends on | Status |
|---|---|---|---|---|---|
| E-001 | Literary benchmark corpus | P1 | XL | R-003 | done |
| E-002 | Evaluation metrics | P1 | L | E-001 | done |
| E-003 | Finding quality and evidence contract | P1 | M | W-001, E-001 | done |

### Phase 3 — Literary analysis (L)

| ID | Title | Priority | Complexity | Depends on | Status |
|---|---|---|---|---|---|
| L-001 | Character arc engine | P1 | XL | W-004, E-001, E-003 | done |
| L-002 | Dialogue and subtext analyzer | P1 | XL | W-004, E-001, E-003 | done |
| L-003 | Scene effectiveness analyzer | P1 | XL | W-004, E-001, E-003 | done |
| L-004 | Deterministic timeline and continuity | P1 | L | W-002, W-004, E-001 | done |
| L-005 | Voice profile and drift analyzer | P2 | XL | W-004, E-001, E-003 | done |
| L-006 | Emotional arc mapping | P2 | XL | L-001, L-003, E-001, E-003 | done |

### Phase 4 — AI editorial assistance (A)

| ID | Title | Priority | Complexity | Depends on | Status |
|---|---|---|---|---|---|
| A-001 | Structured revision lifecycle | P1 | XL | W-001, W-004, E-003 | done |
| A-002 | Context retrieval and conflict detection | P1 | XL | W-004, A-001 | done |
| A-003 | Token estimation | P2 | M | A-002 | done |
| A-004 | Retry and provider resilience | P1 | L | A-001 | done |
| A-005 | Cost and usage observability | P2 | M | A-003, A-004 | done |
| A-006 | AI editorial quality evaluation | P1 | XL | E-002, L-001, L-002 | done |

### Phase 5 — Writer experience (U)

| ID | Title | Priority | Complexity | Depends on | Status |
|---|---|---|---|---|---|
| U-001 | Mobile navigation | P2 | M | R-001 | done |
| U-002 | Accessibility | P2 | L | U-001 | done |
| U-003 | Unified language behavior | P2 | M | R-007 | done |
| U-004 | Performance and progress feedback | P2 | L | R-001, W-004 | done |
| U-005 | Publishing quality improvements | P2 | M | W-005 | done |
| U-006 | Unified writer dashboard | P2 | XL | W-004, L-001, L-003 | done |

## Phase 1 task detail

### W-001 — Structured editorial review

- **Scope:** `novel review N` produced a static checklist only.
- **Done:** `review_findings()` in `novel.py` builds deterministic findings from
  the existing rules (heading/number, canon glossary, KBBI spelling, voice card
  bans and limits, style notes, rhythm metrics); every finding has id, kind,
  severity, confidence, 1-based line, the quote of that line, the rule that
  fired as evidence, and an action. `review N` writes
  `output/review/bab-NN.json` (`schema: novel-co-writer/review@1`) next to the
  existing Markdown, whose findings table is added above the checklists.
  `--severity` filters, `--json` prints the document, `--dismiss`/`--undismiss`
  record dispositions in `.ncw/workspace.json` (`ignored_findings`, the same
  map the Web UI uses), and `--ai` adds LLM suggestions with `source: "ai"`
  whose quote must appear verbatim in the chapter or it is dropped.
- **Evidence:** `ReviewTerstrukturTest` (6 tests), `ReviewAITest` (2 tests,
  mocked LLM incl. malformed reply and fabricated quote), `test_novel.py`
  158 tests, `test_writer.py` 55 tests, `smoke.sh` ok.
- **Live check (2026-12-20, deepseek-v4.1-flash):** `review 1 --ai` returned 5 suggestions, all with verified quotes and line numbers; model name is sent on the request.

### W-002 — Shared continuity engine and CLI

- **Scope:** continuity logic lived only in `webui.py` (`_continuity_bahan`,
  `_continuity_estimate`, `_continuity_check`); there was no CLI command.
- **Done:** `writer.continuity_context/estimate/check` plus `ContinuityError`
  now own chapter resolution, audit context, prompt, call, and quote
  verification. The Web UI endpoints are thin wrappers over the same engine
  (they still pass the codex derived from `bible/` when none is stored); the
  new `novel continuity N` command uses the project's LLM configuration and
  adds `--estimate`, `--model`, and `--json`, writing
  `output/continuity/bab-NN.json` (`schema: novel-co-writer/continuity@1`).
  Findings gain `line` (1-based) and `evidence` (the verified quote) in
  `writer.parse_temuan`.
- **Evidence:** `KontinuitasCLITest` (5 tests: estimate JSON, missing chapter,
  no key, mocked audit with verified and fabricated quotes, no-verified exit
  0), `KontinuitasAITest` (7 tests incl. line/evidence), `test_novel.py`,
  `test_writer.py`, `smoke.sh`.
- **Live check (2026-12-20, deepseek-v4.1-flash):** `continuity 1 --json` returned 1 verified finding (`found: true`, line 3, evidence = the quote).

### W-003 — Guided onboarding

- **Scope:** a new writer had to know `novel init` flags and the file layout.
- **Done:** `onboarding.py` holds the step machine (basics → character →
  conflict → chapter → done) with state in `.ncw/project.json` under
  `onboarding`. `novel start [folder]` creates the project when the folder has
  none (title/author required only then), applies every step the flags cover,
  resumes where it stopped, and `--skip` finishes without writing. The Web UI
  has a Start page (`#start-page`) driven by `GET/POST /api/onboarding`; it
  appears only while onboarding is pending. `novel init` writes the pending
  state, so projects created before this feature (no `onboarding` key) are
  never touched. Premise and conflict go to `bible/index.md`, the character
  card to `bible/characters/`, chapter 1 to `chapters/bab-01.md` and the three
  scene questions to `scenes/bab-01.md`.
- **Evidence:** `OnboardingTest` (4 tests), `OnboardingWebTest` (5 tests),
  `StartPageVisTest` (2 Chromium tests incl. 390px), `test_novel.py`,
  `test_webui.py`, `smoke.sh`.

### W-004 — Unified story intelligence

- **Scope:** the codex, Bible characters/places, timeline, plot threads,
  scenes, and findings were separate views with no shared references.
- **Done:** `story.py` builds a read-only index (`entities`, `timeline`,
  `threads`, `scenes`) from the data that already exists — no new files, no
  migration. Ids are `kind:slug` with `-2`/`-3` suffixes for duplicates.
  `story.link_findings` adds `refs` (entities named in a finding's quote,
  evidence, or issue) to `novel review` and `novel continuity` output.
  `novel story [--json]` prints the index; `GET /api/story` serves the same
  data. Markdown remains portable and readable.
- **Evidence:** `StoryTest` (6 tests: codex+bible ids, duplicates, timeline/
  threads/scenes, finding links, legacy `novel.json` project, 60-chapter
  project), `StoryWebTest` (1), `test_novel.py`, `test_webui.py`.

### W-005 — Publishing and finalization workflow

- **Scope:** validation, report, snapshot, EPUB and PDF were separate commands
  with no single readiness answer.
- **Done:** `novel finalize` gathers metadata, chapter numbering, deterministic
  findings, open plot threads, and tool availability into one checklist with
  blocking problems separated from warnings. When nothing blocks it snapshots
  the project (verified) and runs the existing `build`; `--pdf` chains `pdf`.
  Independent commands are unchanged.
- **Evidence:** `FinalisasiTest` (4 tests: missing metadata blocks without
  writing, chapter gap and wrong heading number block, ready project exports
  with a verified snapshot and an unchanged manuscript hash, JSON schema), plus
  `smoke.sh` (which runs `build`).

### E-001 — Literary benchmark corpus

- **Scope:** no shared yardstick for the evaluators, and no way to tell
  covered territory from wishful thinking.
- **Done:** `benchmark/v1/cases.json` holds 16 synthetic cases (Indonesian
  prose written for the benchmark, no private manuscripts): 6 deterministic
  cases scored now (spelling, canon name, heading number, voice-card ban, plus
  two must-not-find controls) and 10 model cases, one per directive area, with
  `expect` evidence spans, `false_positives` reasons, and two accepted
  interpretations each. `scripts/benchmark.py` validates the schema, runs the
  deterministic review engine on throwaway projects, and reports
  `skipped-model` for the rest — no network, no paid API. `benchmark/README.md`
  documents fields, coverage, and the version rule.
- **Evidence:** `tests/test_benchmark.py` (5 tests: schema/coverage, version +
  README, evidence spans and interpretations, deterministic reproducible run
  6 pass / 10 skipped, CLI `--json` plus invalid corpus exit 2 and failing
  expectation exit 1). Wired into the CI "Suite lainnya" step.

### E-002 — Evaluation metrics

- **Scope:** the benchmark scored pass/fail per case and nothing else; no
  precision/recall, no localization, no baseline to regress against.
- **Done:** `scripts/benchmark.py` now micro-averages TP/FP/FN over the kinds
  each case declares and reports precision, recall, F1, localization accuracy,
  false-positive rate, actionability, per-confidence calibration buckets, and
  the count of undeclared findings. `behaviour: may-find` cases count without
  failing, which is how a known miss (spelling outside the 32-entry KBBI list)
  lowers recall honestly. Baseline `benchmark/v1/baseline.json` plus
  `--baseline`/`--write-baseline` give a regression gate (exit 1 on a drop).
- **Baseline (corpus v1.0.0):** P 1.00, R 0.80, F1 0.89, localization 1.00,
  FPR 0.00, actionability 1.00, 21 undeclared findings, 10 subjective cases
  labeled `skipped-model`.
- **Evidence:** `tests/test_benchmark.py` 8 tests (metric identities, no-finding
  and all-model edge cases, reproducibility, baseline pass, inflated-baseline
  regression exit 1).

### E-003 — Finding quality and evidence contract

- **Scope:** three engines returned three shapes (review used
  `error/warning/info` with `location`, continuity used `high/medium/low` with a
  flat `line`, AI findings were dropped when the quote was not verbatim).
- **Done:** `findings.py` defines the canonical keys, maps foreign severity
  vocabularies, locates every quote by exact substring, marks an unverifiable
  quote `uncertain` with `line: null` instead of dropping it, clamps
  confidence, and dedupes by kind+line+quote. `novel review` (deterministic and
  AI) and the continuity engine both pass through it; the Web UI renders
  canonical severity and the canonical kind. `docs/findings.md` is the public
  contract.
- **Evidence:** `tests/test_findings.py` (6 tests: canonical keys, quote
  verification, invalid location normalisation, severity mapping and rank,
  duplicate dedupe, review + continuity same shape); `ReviewAITest` (fabricated
  quote now `uncertain`), `KontinuitasAITest` (severity `error`, `uncertain`),
  benchmark unchanged at 7/7 with the v1 baseline.

### L-001 — Character arc engine

- **Scope:** no representation of a character arc, no way to check whether a
  declared turning point is supported by the manuscript.
- **Done:** `arc.py` reads an optional `## Busur`/`## Arc` section from each
  character card (desire, need, belief, internal conflict, external pressure,
  initial and final state, turning points, decisions) and cross-checks turning
  points against the chapters that mention the character (via `story.link_text`)
  and the scene files. Findings are canonical (`source: "arc"`):
  `arc-evidence`, `arc-unsupported`, `arc-stagnation`. `novel arc
  [--character NAME] [--json]` prints it; `GET /api/arc` serves the same
  document and the codex hover card shows the turning-point count. Cards
  without the section are `declared: false` (not a defect); `Statis: ya`
  suppresses stagnation noise.
- **Evidence:** `tests/test_arc.py` 9 tests (positive arc, unsupported
  transformation, static character, turning point without evidence, missing
  chapter, no section, multiple characters, CLI JSON + unknown name exit 1,
  legacy `novel.json` project).

### L-002 — Dialogue and subtext analyzer

- **Scope:** no way to look at dialogue in context; only a raw word-count metric.
- **Done:** `dialogue.py` parses dialogue lines with speaker attribution and
  proposes labelled candidates: `dialogue-exposition`, `dialogue-long-speech`,
  `dialogue-unattributed`, `dialogue-repetition`, `dialogue-voice-flat`. All
  are `subjective: true`, `source: "dialogue"`, confidence ≤ 0.4, quote the
  line, and reuse the review dismiss map (`dialogue:<tag>:<line>`).
  `novel dialogue N [--json] [--dismiss ID]`; `GET /api/dialogue?chapter=`
  serves the same document with numeric per-speaker statistics.
- **Evidence:** `tests/test_dialogue.py` 7 tests (clean dialogue, exposition,
  long speech + unattributed, repetition + flat voices, speaker numbers,
  dismiss/undismiss via CLI, missing chapter + unknown id) and `DialogueWebTest`.

### L-003 — Scene effectiveness analyzer

- **Scope:** scene plans existed as cards in the binder but nothing asked
  whether a scene has a goal, resistance, or a change.
- **Done:** the scene-card parser moved from `webui.py` into `scene.py` (one
  parser for CLI and UI). `scene.analyse()` reports labelled candidates:
  `scene-goal-missing`, `scene-conflict-missing`, `scene-no-change`,
  `scene-repetition` (consecutive cards share goal or conflict). All `info`,
  `subjective: true`, `source: "scene"`, dismissible via the review map
  (`scene:<tag>:<number>`). `novel scene [N] [--json]`; `GET /api/scene`.
- **Evidence:** `tests/test_scene.py` 8 tests (high-impact scene, quiet
  reflective scene, missing goal/conflict/change, repetition, setup+payoff,
  deliberate slowdown stays info, CLI JSON + dismiss, parser identity with the
  Web UI) and `SceneWebTest`.

### L-004 — Deterministic timeline and continuity

- **Scope:** the timeline existed as a Bible file; nothing checked a chapter
  against it.
- **Done:** `timeline.py` reports reproducible contradictions: `timeline-date`
  (weekday vs `bible/timeline.md`), `timeline-age` (text vs the card's `Usia:`),
  `timeline-order` (a chapter dated before the previous one),
  `timeline-knowledge` (a plot thread mentioned before it opens),
  `timeline-location` (a scene card's `Lokasi:` never named in the chapter).
  Missing or ambiguous data goes to `unknowns` (no entry, no date, relative
  time, two weekdays) and never becomes a contradiction. `novel timeline
  [N] [--json]`; `GET /api/timeline`; both call `timeline.analyse()`.
- **Evidence:** `tests/test_timeline.py` 9 tests (date contradiction, age
  contradiction, event ordering, character knowledge, missing date, relative
  time, ambiguous weekday, location, CLI JSON without data) and
  `TimelineWebTest`.

### L-005 — Voice profile and drift analyzer

- **Scope:** the voice card existed as prose rules; there was no optional
  author voice profile to compare a chapter against.
- **Done:** `voice.py` builds a profile from author-approved `--sample` files
  (`bible/voice-profile.json`), compares narration only (sentence rhythm,
  dialogue share, POV, diction overlap) and reports labelled candidates:
  `voice-drift-rhythm`, `voice-drift-dialogue`, `voice-drift-pov`,
  `voice-drift-diction`. `--allow bab-03` records an intentional change and
  silences that chapter; a profile under 300 words is `uncertain` and raises
  nothing. `novel voice --build ...`, `novel voice [N] [--json]`; `GET
  /api/voice`. No manuscript text is ever modified.
- **Evidence:** `tests/test_voice.py` 7 tests (profile + no drift, rhythm and
  POV drift, allow/unallow, short sample uncertain, no profile/missing sample,
  third-person consistent, dialogue not narration) and `VoiceWebTest`.

### L-006 — Emotional arc mapping

- **Scope:** no representation of emotional progression, no link from an
  emotion change to an event or decision.
- **Done:** `emotion.py` reads the optional `bible/emotional-arc.md` table
  (Bab, Tokoh, Emosi, Tingkat, Peristiwa) and returns per-character
  trajectories plus the story line per chapter. Candidates: `emotion-transition-unsupported`
  (emotion changes with no event recorded), `emotion-stagnation` (same emotion
  3+ consecutive chapters — "may be intentional"). `Tingkat` is the author's
  label, never a measurement; a `Peristiwa` not in the chapter text marks the
  row `uncertain`. No annotations → empty report. `novel emotion [--json]`
  (text sparkline in the terminal); `GET /api/emotion`.
- **Evidence:** `tests/test_emotion.py` 8 tests (table parse + trajectory,
  unsupported transition, stagnation, gradual progression clean, multiple
  characters, intentionally flat section, no annotation + CLI JSON, level is a
  label) and `EmotionWebTest`.

### A-001 — Structured revision lifecycle

- **Scope:** revisions had no lifecycle: `draft`/`promote` only moved a file
  the author wrote by hand.
- **Done:** `revision.py` + `novel revision draft|list|show|critique|approve|reject`.
  A draft lives in `revisions/proposals/<id>.{json,md}` with provenance
  (`model`, `instruction`, `base_hash`, `draft_hash`, `history`, `state`) and
  never touches `chapters/`. `show` is a unified diff, `critique` records
  deterministic review findings on the draft, `approve` is the only write:
  it refuses when the chapter changed since the draft, takes a verified
  `sebelum-revisi` snapshot, then writes atomically. `reject` keeps the record.
  A failed generation is recorded as `failed` with the error.
- **Evidence:** `tests/test_revision.py` 8 tests (draft separate, diff,
  approve with snapshot, reject kept, failed draft, stale base hash refused,
  critique recorded, list + unknown id).

### A-002 — Context retrieval and conflict detection

- **Scope:** the writer pack (`novel context N`) was a fixed set of sections
  with no source labels, no conflict report, and no token budget.
- **Done:** `context.py` builds a relevance-first pack: scene plan and the
  chapter first, codex entities named in them (`direct`), timeline up to the
  chapter and open plot threads (`supporting`), rest of the codex
  (`background`). Every section has a `source` file; `conflicts` carries the
  deterministic timeline contradictions (never merged away); `dropped` /
  `truncated` show exactly what the token budget cut. `novel retrieve N
  [--budget N] [--json]`; `GET /api/retrieve?chapter=`. The existing writer
  pack is untouched.
- **Evidence:** `tests/test_context.py` 7 tests (relevance order, source
  tracing + timeline cut-off, conflict reported, budget cut transparent,
  long novel small budget, no context no error, CLI JSON + render) and
  `RetrieveWebTest` 2.

### A-003 — Token estimation

- **Scope:** token counts were one flat `chars / 4` guess (`writer.perkiraan_token`),
  never labelled, and the context budget used a single number with no range.
- **Done:** `tokens.py` — provider family from the model name, CJK-aware
  character heuristic, optional `tiktoken` when installed, `detail()` returns
  `tokens` + `low`/`high` + `label: "estimated"` + `method`; `actual(usage)`
  labels provider numbers separately (`label: "actual"`). `novel tokens TEXT
  [--file] [--model] [--json]`. `context.build` now budgets by the upper bound
  and carries `token_low`/`token_high` per section plus `token_label` /
  `token_method` / `token_provider`; `continuity_estimate` adds `token_label`,
  `input_tokens_low/high`, `token_method`; `continuity_check` returns the
  provider `usage` when present.
- **Evidence:** `tests/test_tokens.py` 11 tests (empty, label + range,
  unicode/CJK, id/en parity, long context, tokenizer unavailable, actual
  usage, provider detection, CLI JSON, budget by upper bound, per-section
  range).

### A-004 — Retry and provider resilience

- **Scope:** a transient provider failure (429, 5xx, timeout) failed the call
  at once; only an empty reply was retried (`novel write --coba`).
- **Done:** `retry.py` — `retryable()` (429/5xx/timeout/connection/malformed
  JSON transient; 400/401/403/404 and `KeyboardInterrupt` permanent),
  `delay_for()` (exponential, capped, jittered), `call()` (bounded attempts,
  last error re-raised as-is). `writer.complete`, `complete_safe`/
  `chat_with_usage` and `stream_chat` use it. `revision.approve` refuses a
  second apply of an already-`applied` record; `revision` is in
  `PERINTAH_MENULIS` (project lock).
- **Evidence:** `tests/test_retry.py` 13 tests (jittered growth, classification,
  attempt bound, permanent not retried, cancellation not retried, first-try
  no sleep; 503/429/500 recovered with usage kept, 401 not retried, malformed
  body retried, usage returned; approve twice refused).

### A-005 — Cost and usage observability

- **Scope:** token usage was returned by the provider (A-003/A-004) but never
  recorded; there was no usage summary and no cost view.
- **Done:** `usage.py` appends one line per LLM call to `.ncw/usage.jsonl`
  (git-ignored): kind, model, provider, chapter, ok/error, provider `usage`
  (actual) or our `estimated` numbers, `cost_usd` or `None` +
  `cost_source: "unknown"` when the price is unknown. Calls recorded from
  `writer.continuity_check` (success and failure), `revision.draft` and
  `novel write`. `novel usage [--json]` prints calls, tokens, cost, unknown
  price count, errors and per-model totals. No prompt text, manuscript text
  or credential is stored; the API key is redacted from errors.
- **Evidence:** `tests/test_usage.py` 8 tests (empty, actual usage accounting,
  missing usage metadata, unknown price, provider error + redaction, no
  manuscript/prompt text stored, continuity check records, CLI JSON).

### A-006 — AI editorial quality evaluation

- **Scope:** no way to measure whether AI editorial output is any good; no
  evidence-accuracy, hallucination or voice-preservation measure.
- **Done:** `ai_eval.py` + `scripts/ai_eval.py` score the ten `needs: model`
  benchmark cases through the same `novel.review_ai_findings` path: evidence
  accuracy (quote verbatim), hallucination rate, actionability, voice
  preservation (chapter replies only). Mock runs (canned replies, no network)
  are never `validated`; a live run needs an explicit `--max-usd` budget.
  `--baseline` / `--write-baseline` with `benchmark/v1/ai_eval_baseline.json`
  make a regression visible. `review_ai_prompt` / `review_ai_findings` were
  split out of `_review_ai` so evaluation uses the real code path.
- **Evidence:** `tests/test_ai_eval.py` 8 tests; live check 2026-12-21
  (deepseek-v4.1-flash, --max-usd 0.05): evidence 0.89, hallucination 0.11,
  actionability 1.00 — one observation, not a validated benchmark.

### U-001 — Mobile navigation

- **Scope:** at <=760px the binder opened as a 256px overlay with no backdrop
  and no focus handling; at <=1000px the inspector was the same kind of
  overlay.
- **Done:** `#drawer-backdrop` (z-index 29, below the panels) shows while a
  mobile drawer is open and closes it on tap; `Escape` closes the drawer
  first; focus moves into the drawer on open and returns to the toggle on
  close; `aria-expanded`/`aria-controls` on both toggle buttons; the drawer
  closes after a chapter is picked; `resize` re-syncs the state. On desktop
  neither panel is a drawer, so no backdrop appears.
- **Evidence:** 4 new `tests/test_vis_webui.py` tests (390px backdrop + tap
  close + focus restore, 320px + Escape, 768px inspector drawer, 1280px no
  backdrop) plus the existing mobile tests still pass.

### U-002 — Accessibility

- **Scope:** 0 `aria-live`, no skip link, tabs without `aria-selected`, an
  export modal without a dialog role, and an audit of button names.
- **Done:** skip link (`#skip-link`, first tab stop, jumps to the editor);
  `aria-live="polite"` + `role="status"` on `#toast` and `#continuity-status`
  and `aria-live` on `#save-status`; tabs get `aria-selected`/`aria-controls`,
  `role="tabpanel"` on both panels and Left/Right arrow navigation;
  `#export-modal` is a `role="dialog" aria-modal="true"`; the AX tree audit
  found every control already has an accessible name (labels wrap inputs).
- **Evidence:** 5 new `tests/test_vis_webui.py` tests (skip link first tab
  stop + Enter, AX-tree nameless-control audit across four panels, aria-live
  attributes, tab aria-selected + arrow keys, focus in/out of the mobile
  drawer); vis suite 49 OK.

### U-003 — Unified language behavior

- **Scope:** `check` printed Indonesian notes under `--lang en` (style notes,
  rhythm, spelling, glossary, heading, numbers), and the `review` and
  `context` documents were Indonesian even for an English book.
- **Done:** every `check` note, the whole `review` markdown and the whole
  `context` document now come from `data/messages/{id,en}.json`
  (`check.note.*`, `doc.review.*`, `doc.context.*`, `doc.retrieve.*`);
  documents follow the book language (`messages.render(cfg["language"])`),
  terminal text follows `--lang`/`NOVEL_LANG`/project; an unsupported locale
  falls back to `id`; `docs/commands.md` states the two axes explicitly.
- **Evidence:** `tests/test_lang.py` 6 tests (English no-leak `check`, Indonesian
  unchanged, review/context/retrieve follow the book language, missing
  `language` → id, `--lang fr` → id, `NOVEL_LANG=fr` → id); `test_novel` 177 OK,
  `test_context` 7 OK, `test_bahasa` 7 OK, `test_help_bahasa` 3 OK.

### U-004 — Performance and progress feedback

- **Scope:** `/api/check` took 6 s on a 60-chapter novel, `/api/bootstrap`
  shipped 178 KB (167 KB of it the whole terminal message catalog), and a
  running job gave no sign of life beyond its log.
- **Done:** one `finditer` per banned word in `check_style` (was `search` +
  `findall` twice) and one `re.search` per sentence for unique openers;
  bootstrap ships only the `ui.*` keys the page calls (202 of 1156);
  `_system_fonts()` cached; a job now carries `elapsed` and, for `check`,
  `progress: {done, total}` counted from the real `== bab-NN.md | ...` lines
  (no progress for commands that do not print them). No async processing.
- **Evidence:** `scripts/perf_probe.py` + `docs/operations/PERFORMANCE.md`
  (check 6.0→4.0 s, bootstrap 178.5→49.4 KB, build unchanged);
  `tests/test_perf.py` 5 tests (ui-only translations, payload size, fonts
  cache, check progress honest, no progress for other commands).

### U-005 — Publishing quality improvements

- **Scope:** `load_publishing` preferred a stray root `publishing.json` over
  `.ncw/publishing.json` (init wrote both, with an unsubstituted
  `{{AUTHOR}}` in the `.ncw/` copy); a pandoc failure crashed with a
  traceback instead of an actionable message.
- **Done:** `.ncw/publishing.json` is the single copy (init no longer writes
  a root copy and fills `{{AUTHOR}}`); `load_publishing` reads the current
  layout first; a pandoc failure prints the exit code and writes the command
  plus its output to `output/<name>.build.log` and returns 1.
- **Evidence:** `tests/test_publishing_quality.py` 7 tests (ncw publishing
  wins, copyright_holder filled, special characters + chapter order in the
  EPUB, ISBN/publisher/bisac in the OPF, pandoc failure message + log, EPUB
  passes epubcheck, 12-chapter export).

### U-006 — Unified writer dashboard

- **Scope:** no single view of project state: chapters, findings, story,
  revisions and readiness lived in separate commands.
- **Done:** `dashboard.py` (`novel-co-writer/dashboard@1`) builds one read-only
  document from the functions that own each number (`review_findings`,
  `story_index`, `arc.analyse`, `revision.list_records`, `_finalize_report`);
  `novel dashboard [--json]` writes `output/dasbor.md`; `GET /api/dashboard`
  and a "Dasbor Penulis" section in the Web UI Asisten panel show the same
  document. A missing value is `null`, a real zero is `0` (absent target is
  not a target of zero).
- **Evidence:** `tests/test_dashboard.py` 9 tests (empty project, missing
  target vs zero, numbers equal the summarised command, dismissed counted
  apart, small and large novel, missing metadata flagged, revisions/readiness,
  CLI json + render, `/api/dashboard`); `test_docs`, `test_bahasa` OK.

## Phase 0 task detail

### R-001 — Baseline and regression inventory

- **Scope:** record commit, environment, test inventory, CI coverage, and the
  audit findings that are still true; create this roadmap, the status file, and
  the decision log.
- **Acceptance:** baseline numbers reproducible from the repo; every audit
  finding re-checked against the code; no task claimed without evidence.
- **Evidence:** `git rev-parse HEAD`, `python3 --version`, per-file test counts,
  `docs/roadmap/IMPLEMENTATION_STATUS.md`.

### R-002 — Stabilize flaky visual test

- **Scope:** `HeaderShellTest.test_header_utuh_di_semua_lebar` failed at width
  900 in one full run and passed in isolation.
- **Root cause:** at ≤1000px `#inspector` becomes a fixed panel at `z-index: 30`,
  while `#top-header` created a stacking context at `z-index: 20`; the Aa popover
  (`z-index: 40` inside the header) was painted under the inspector. The test
  also relied on `networkidle` instead of waiting for boot to finish
  (`applyPreferences()` sets `data-hide-right`).
- **Fix:** header `z-index: 40` (above the panels at 30, below the modal backdrop
  at 55); `_buka()` waits for `#novel-title` to carry the project title; new
  regression test `test_popover_aa_tetap_di_atas_inspector` opens the right panel
  at 900px and checks the popover controls are hit-testable.
- **Acceptance / test plan:** probe returns the control itself for
  `elementFromPoint`; `HeaderShellTest` (4 tests) green; full visual suite green.

### R-003 — Complete CI test coverage

- **Scope:** 13 test files with 127 tests were never run by CI.
- **Fix:** `.github/workflows/test.yml` installs the `sync` extra
  (`cryptography`, otherwise the sync suites skip) and runs the 13 suites in the
  smoke job on every supported Python version.
- **Acceptance / test plan:** each of the 13 files runs green locally
  (≈85 s total) and appears in the CI run of the PR.

### R-004 — Secure browser response headers

- **Scope:** `webui.py` sent no CSP or frame protection.
- **Fix:** every response carries `Content-Security-Policy` with the sha256
  hashes of the page's single inline `<style>` and `<script>` (no
  `unsafe-inline`, no `unsafe-eval`), `frame-ancestors 'self'`, `object-src
  'none'`, `base-uri 'none'`, plus `X-Frame-Options: SAMEORIGIN` for older
  browsers. The cloud PWA frames its own copy of the editor, so no origin needs
  to be allowlisted.
- **Acceptance / test plan:** `HeaderKeamananTest` checks the headers on `/` and
  `/api/project` and that the hashes match the file; a Chromium probe confirms
  the page boots and the popover works with the policy active and no console
  errors.

### R-005 — Atomic and recoverable snapshot restore

- **Scope:** `novel snapshot --restore` copied directories over the live ones
  with `copytree(dirs_exist_ok=True)`, so a failure midway left a mixed project.
- **Fix:** `novel.restore_snapshot()` stages a copy under `revisions/`, verifies
  it byte for byte, swaps each directory by rename (live → `.restore-old-*`,
  staged → live), writes project files atomically, and rolls back on failure. A
  `revisions/.restore-journal.json` marker makes an interrupted run block the
  next restore instead of stacking on a half-swapped project. Restore now
  replaces the directory content (files added after the snapshot are removed;
  they remain in the `sebelum-restore` backup).
- **Acceptance / test plan:** `SnapshotIntegrityTest` adds success, failure
  mid-swap (rollback), and leftover-journal cases; documented in
  `docs/revision.md` and `docs/commands.md`.

### R-006 — Remove duplicated timeline logic

- **Scope:** `_timeline_sampai` existed twice (`novel.py` and `writer.py`) with
  different edge handling.
- **Fix:** one public `writer.timeline_up_to(text, bab)`; `novel context` calls
  it; the `novel.py` copy is deleted.
- **Acceptance / test plan:** `TimelineUpToTest` covers chapter boundaries,
  empty input, lines without a chapter number, and string `bab`.

### R-007 — Documentation and roadmap integrity

- **Scope:** roadmap statuses, `docs/commands.md` language note and missing
  `migrate-ncw`, `CONTRIBUTING.md` default language, `docs/webui/serve.md`
  endpoint table, restore guarantees.
- **Fix:** status table marks F4 done with evidence (verified `epubcheck: valid`
  on `examples/demo-novel`); language note says terminal messages are bilingual
  while `report`/`review`/`context` follow the book language; `migrate-ncw` is
  documented; `CONTRIBUTING.md` says default `id`; `serve.md` lists every
  `/api/` route and the security headers.
- **Acceptance / test plan:** `tests/test_roadmap.py` and
  `tests/test_help_bahasa.py` stay green; a doc link/inventory check lives in
  `tests/test_docs.py` (see IMPLEMENTATION_STATUS.md for its status).

## Delivery rules

- One branch per coherent batch (`feat/roadmap-phase-0-reliability`), small
  commits with English imperative messages.
- A task does not advance to `done` without real test output in the PR.
- Live LLM paths stay labelled "live validation pending" while no API key is
  available; deterministic and mock-based checks are still required.
- Mirrored files (`docs/`, tests, modules) are re-synced with
  `python3 scripts/sync_skill.py` before every commit that touches them.
