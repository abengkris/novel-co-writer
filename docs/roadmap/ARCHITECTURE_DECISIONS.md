# Architecture and Process Decisions

Short records for choices made during the autonomous evolution program. Each
entry states the context, the decision, and what it costs. Superseded entries
are marked, not deleted.

## AD-001 — Roadmap documents live under `docs/roadmap/`

- **Context:** the program needs a task register, a status file, and a decision
  log, while `docs/roadmap.md` already holds the product roadmap (F1–F7).
- **Decision:** add `docs/roadmap/AUTONOMOUS_EVOLUTION_ROADMAP.md`,
  `IMPLEMENTATION_STATUS.md`, and this file; leave `docs/roadmap.md` as the
  product roadmap and only correct its status table.
- **Cost:** two roadmap locations to keep in sync; `tests/test_roadmap.py`
  continues to guard `docs/roadmap.md` alone.

## AD-002 — Header stacking and boot wait for the flaky visual test

- **Context:** at ≤1000px `#inspector` is a fixed panel (`z-index: 30`). The
  header created a stacking context at `z-index: 20`, so the Aa popover
  (`z-index: 40` inside it) was painted under the inspector whenever the right
  panel was open. The test also clicked before `applyPreferences()` ran.
- **Decision:** raise `#top-header` to `z-index: 40` (above the panels at 30,
  below the modal backdrop at 55) and make the test wait for the boot marker
  (`#novel-title` carrying the project title) instead of `networkidle`.
- **Cost:** the header now stacks above the fixed panels; nothing else overlaps
  its 48px band.

## AD-003 — CI runs every suite in the smoke job

- **Context:** 13 test files (127 tests) were never executed by CI; the sync
  suites skip without `cryptography`.
- **Decision:** install the `sync` extra (`cryptography`) in the smoke job and
  run the remaining suites there on every supported Python version.
- **Cost:** about 85 s extra per Python version in the smoke matrix. No new job
  to maintain; slow suites (`test_webui`, `test_vis_webui`) stay where they are.

## AD-004 — CSP with hashes, no inline allowance

- **Context:** the UI is one HTML file with a single inline `<style>` and
  `<script>`, no inline event handlers, no `eval`, and no `style=` attributes.
  The cloud PWA frames its own copy of the editor, not this server.
- **Decision:** every response carries `Content-Security-Policy` built from the
  sha256 hashes of those two inline blocks, `default-src 'self'`,
  `frame-ancestors 'self'`, `object-src 'none'`, `base-uri 'none'`, plus
  `X-Frame-Options: SAMEORIGIN` for older browsers. Hashes are computed once
  from the file, so editing the page changes them automatically.
- **Cost:** any future inline script or style must keep working through the
  same hash path (a new inline block is covered, an inline event handler is
  not). Cross-origin framing of this server is refused by design.

## AD-005 — Staged snapshot restore with a journal

- **Context:** `snapshot --restore` copied directories over the live ones with
  `copytree(dirs_exist_ok=True)`, so a failure midway left a mixed project.
- **Decision:** `novel.restore_snapshot()` stages the snapshot under
  `revisions/`, verifies it byte for byte, swaps each directory by rename
  (live → `.restore-old-*`, staged → live), writes project files atomically,
  and rolls back on failure. A `revisions/.restore-journal.json` marker makes an
  interrupted run block the next restore. Restore now replaces directory
  content instead of merging, matching "restore" and `docs/revision.md`.
- **Cost:** the swap is per directory, not one filesystem transaction; a crash
  between renames leaves the marker and the `sebelum-restore` backup for a
  manual recovery. Files added after the snapshot are removed by a restore
  (they stay in the backup).

## AD-006 — One timeline slice in `writer.py`

- **Context:** `_timeline_sampai` existed in `novel.py` and `writer.py` with
  slightly different input handling.
- **Decision:** keep the defensive version in `writer.py` as the public
  `timeline_up_to(text, bab)`; `novel context` calls it and the copy in
  `novel.py` is deleted.
- **Cost:** `novel.py` already imports `writer`, so no new dependency; the
  function name is English per K-1.

## AD-007 — Book-language artifacts vs terminal language

- **Context:** `--lang en report` still produced an Indonesian document; the
  code does that on purpose (`messages.render(cfg["language"], …)`).
- **Decision:** keep the behaviour and document it: terminal messages follow
  `--lang`/`NOVEL_LANG`/project; `report`, `review`, and `context` documents
  follow the book language from the project file. Unifying them is U-003.
- **Cost:** a writer working in a different interface language sees mixed
  languages between the terminal and the generated document until U-003.

## AD-008 — F4 marked done on evidence

- **Context:** `docs/roadmap.md` still said F4 "not started" although the work
  shipped across 2.33–2.34.
- **Decision:** mark F4 done after checking the code and running `novel build`
  on `examples/demo-novel` (`epubcheck: valid`, per-chapter EPUB files, nav TOC).
  F5 and F6 stay "not started": their features were never built.
- **Cost:** the print-PDF KDP subset was not re-verified on real hardware; the
  roadmap note says so.

## AD-009 — Review findings: one schema, CLI and Web UI share dismissals

- **Context:** `novel review N` was a static checklist; the Web UI already
  stores dismissed continuity findings in `.ncw/workspace.json` under
  `ignored_findings` keyed `<akar>::<bab>`.
- **Decision:** deterministic findings are built in `novel.review_findings()`
  from the existing rules, with a stable id (`kind[:tag]:line`), 1-based line,
  the line's quote, evidence and action; the JSON document carries
  `schema: "novel-co-writer/review@1"`. `--dismiss` writes the same
  `ignored_findings` map the Web UI reads, so a dismissed finding stays
  dismissed in both places. AI suggestions are separate (`source: "ai"`) and a
  quote that is not found verbatim in the chapter is dropped.
- **Cost:** ids include the line number, so editing a chapter can renumber a
  finding and bring back a dismissal; dismissal also needs the `.ncw/` layout
  (legacy projects refuse with a message instead of creating `.ncw/`).

## AD-010 — One continuity engine in `writer.py`

- **Context:** the continuity estimate/check lived only in `webui.py`; there was
  no CLI path and findings had no location.
- **Decision:** `writer.continuity_context/estimate/check` hold the shared
  engine; the Web UI endpoints and the new `novel continuity N` both call it.
  The engine takes `cfg`, `codex`, and `konf` from the caller: the Web UI keeps
  its server-only config and derived codex (from `bible/` when none is stored),
  the CLI passes `load()` config and `konfigurasi(akar)` (project files
  included). `parse_temuan` adds `line` and `evidence` to each finding.
- **Cost:** the two front-ends can still send slightly different context when a
  project has no stored codex (Web UI derives one, CLI does not); this is
  documented in `docs/commands.md`.

## AD-011 — Onboarding state lives in `project.json`

- **Context:** the Start page needs resumable progress shared by the CLI and
  the Web UI; `.ncw/workspace.json` is overwritten by UI flushes of known keys
  and is machine-local.
- **Decision:** `onboarding.py` stores `{"step", "done", "skipped", "answers"}`
  in `.ncw/project.json`. `novel init` seeds it, so older projects (no key) are
  not eligible and the flow never touches an existing book. `novel start`
  drives the same state from the CLI; `GET/POST /api/onboarding` from the Web
  UI.
- **Cost:** a finished onboarding leaves a small `onboarding` block in
  `project.json` that travels with the book on sync.

## AD-012 — Story index is derived, never stored

- **Context:** W-004 asks for shared references between story components
  without duplicating what Markdown already holds.
- **Decision:** `story.py` derives the index on demand from codex, Bible
  headings, timeline, plot threads, and scene files. Ids are `kind:slug`,
  deterministic from names; duplicates get `-2`, `-3` in file order and are
  never merged. Findings gain a `refs` list computed from their own text.
- **Cost:** the index is recomputed per call (cheap for book-sized inputs);
  entity renames change ids, so `refs` are advisory links, not foreign keys.

## AD-013 — `finalize` orchestrates, it does not reimplement

- **Context:** W-005 asks for one readiness answer without changing the
  independent export commands.
- **Decision:** `novel finalize` builds a report from existing helpers
  (`chapter_files`, `duplicate_chapters`, `missing_chapters`, `review_findings`,
  `story.threads`), then calls `make_snapshot` + `verifikasi_snapshot` and the
  existing `cmd_build`/`cmd_pdf`. It never writes to `chapters/`, `bible/`, or
  `scenes/`; the test pins the chapter hash across a full export.
- **Cost:** the checklist is a fixed set of rules, not pluggable; new blocking
  conditions must be added in `_finalize_report`.

## AD-014 — Benchmark corpus is synthetic and versioned by folder

- **Context:** E-001 needs a stable yardstick without private manuscripts and
  without requiring paid APIs.
- **Decision:** `benchmark/v1/cases.json` stores whole mini-projects per case;
  the runner (`scripts/benchmark.py`) builds a throwaway project per case and
  runs the deterministic engine, scoring only `needs: deterministic`. Cases
  needing a model stay listed as `skipped-model` so the next engines have a
  target without pretending coverage. The closed `KINDS` list makes an
  unachievable expectation a validation error instead of a silent pass.
- **Cost:** benchmark/ is a development asset (not shipped in the wheel); a
  new engine kind needs a `KINDS` entry and new cases in the next folder (v2).

## AD-015 — Metrics count declared kinds; known misses stay in

- **Context:** E-002 asks for metrics that cannot be inflated by ignoring hard
  cases, and for a recorded baseline.
- **Decision:** precision/recall use a hit = same kind + same line + expected
  evidence inside the quote, computed over the kinds a case declares;
  undeclared findings are reported separately as `other_findings` instead of
  being scored as false positives (the engine's generic style metrics would
  otherwise dominate). A case may declare `behaviour: may-find`, which counts
  in the metrics but does not fail the run — that is how documented misses
  (e.g. spelling outside the KBBI list) lower recall instead of being dropped.
- **Cost:** the numbers describe the declared slices, not global engine
  precision; a new finding kind must be added to a case before it is measured.

## AD-016 — One canonical finding shape, verified quotes, nothing dropped

- **Context:** E-003 requires compatible findings from every engine, no
  fabricated quotations, and consistent serialisation.
- **Decision:** `findings.normalise()` is the single entry point: canonical
  keys, `error/warning/info` severity (foreign vocabularies mapped),
  `location.line` recomputed by exact substring search, `uncertain: true` when
  the quote is absent (kept, not dropped), confidence clamped, `dedupe()` by
  kind+line+quote. Deterministic review, `review --ai`, and continuity all pass
  through it; the engine's own extra keys (e.g. `found`, `issue`) survive.
- **Cost:** an uncertain finding still reaches the author (by design); the Web
  UI shows severity labels mapped back to high/medium/low so the panel colours
  did not change.

## AD-017 — The arc lives in the card, evidence comes from the chapters

- **Context:** L-001 needs an inspectable arc without a new data store and
  without flagging every character that lacks one.
- **Decision:** the arc is an optional `## Busur` section in
  `bible/characters/<slug>.md` (Markdown stays authoritative, no migration for
  old projects). `arc.analyse()` treats a missing section as `declared: false`,
  honours `Statis: ya`, and derives evidence by checking which chapters mention
  the character through `story.link_text`. Findings go through the canonical
  contract with `source: "arc"` and a chapter-level location, since the claim
  itself lives in the card, not the manuscript.
- **Cost:** field labels are Indonesian (`Keinginan`, `Titik balik`, …) because
  the Bible is Indonesian; an English-only card can use `## Arc` plus the same
  labels only.

## AD-018 — Dialogue candidates are labelled subjective, never verdicts

- **Context:** L-002 asks for dialogue and subtext analysis where heuristics
  only propose candidates and interpretation stays contextual.
- **Decision:** `dialogue.py` is deterministic heuristics only — exposition
  markers, speech length, missing speaker tag, repetition, near-identical
  average line length. Every finding carries `subjective: true`, confidence
  ≤ 0.4 and quotes its line; speaker stats are plain counts. No LLM call, no
  hidden rewriting; dismissals reuse the review `ignored_findings` map.
- **Cost:** the heuristics will misfire on stylised dialogue (a 40-word speech
  is not automatically bad) — which is why they are `info` + dismissible and
  the wording says "may", not "is".

## AD-019 — Scene cards are parsed once, in `scene.py`

- **Context:** L-003 needs the scene plan, and `webui.py` already had a parser
  for the binder — a second parser would drift.
- **Decision:** `scene.parse_cards` is the single parser (`webui.parse_scene_cards`
  is the same function); `scene.analyse` adds labelled candidates on top of the
  parsed cards. A quiet scene is never called unnecessary: a missing change is
  a question, not a verdict, and everything is `info` + dismissible.
- **Cost:** findings only exist where a scene plan exists — a chapter without
  `scenes/bab-NN.md` is not analysed (no plan, no claim).

## AD-020 — Timeline checks report unknowns, not guesses

- **Context:** L-004 asks for reproducible contradictions with explicit
  uncertainty and one implementation for CLI and Web UI.
- **Decision:** `timeline.py` reads only what the files state — timeline
  weekday/date, chapter weekday words, card ages, plot-thread openings, scene
  `Lokasi:` — and turns any gap into an `unknowns` entry instead of a finding.
  `timeline.analyse()` is the single entry point for `novel timeline` and
  `GET /api/timeline`.
- **Cost:** weekday comparison only works when both sides name the day (an
  Indonesian day word); dates without a year cannot be ordered (year 0 sorts
  first) so `timeline-order` stays quiet for them.

## AD-021 — A voice profile is opt-in and built only from author samples

- **Context:** L-005 forbids generic style normalisation and needs
  author-approved baselines.
- **Decision:** `voice.py` stores `bible/voice-profile.json` built only from
  `--sample` files; comparison is narration-only metrics plus a top-word
  overlap; all findings are `subjective: true` warnings that say "may be
  intentional", and `--allow bab-NN` records a deliberate change. A profile
  under 300 words is marked `uncertain` and produces no findings. Nothing is
  rewritten.
- **Cost:** the thresholds (rhythm 30%, dialogue share 25 pts, overlap 0.15)
  are heuristics calibrated on a handful of samples; treat the candidates as
  questions, not verdicts.

## AD-022 — Emotional maps come from author labels, not measurements

- **Context:** L-006 forbids presenting emotional intensity as objective fact
  and imposes no single ideal curve.
- **Decision:** the map reads an optional Markdown table in
  `bible/emotional-arc.md`; `Tingkat` is the author's word (low/medium/high
  just for sorting the text sparkline). Findings are labelled candidates
  (`subjective: true`, `source: "emotion"`), an annotation whose `Peristiwa`
  is not in the chapter is `uncertain`, and no annotation is not a defect.
- **Cost:** the map only exists where the author annotates; nothing infers an
  emotion from prose (that would be a claim, not evidence).

## AD-023 — A revision is a proposal file; only `approve` writes the chapter

- **Context:** A-001 requires the original manuscript untouched during
  drafting, separate drafts, provenance, and an explicit writer action to
  apply.
- **Decision:** proposals live in `revisions/proposals/<id>.json` + `.md`
  (outside `chapters/`, ignored by sync). The record carries `base_hash` and
  `draft_hash`; `approve` refuses when either no longer matches, takes a
  verified `sebelum-revisi` snapshot, then `write_atomic`. `reject` keeps the
  record (retention: nothing is deleted).
- **Cost:** no Web UI surface yet — the lifecycle is CLI only; the existing
  `drafts/` + `novel promote` flow is unchanged and independent.

## AD-024 — A separate relevance-first context pack, sources on every section

- **Context:** A-002 asks for measurable relevance, traceable sources,
  transparent truncation and no silent conflict merge — without breaking the
  existing `novel context N` writer pack.
- **Decision:** `context.build` returns a new `novel-co-writer/context@1`
  document: ordered pieces with `relevance` (direct/supporting/background),
  a `source` per section, `conflicts` from `timeline.analyse`, and `dropped` /
  `truncated` for the budget. It never replaces the old pack.
- **Cost:** relevance is a simple ordering (named entities first), not a
  scored retrieval model; a conflict list is only as complete as the
  deterministic timeline checks.

## AD-025 — Token numbers are estimates with a range; provider usage is actual

- **Context:** A-003 asks for provider-appropriate estimation, a safe fallback
  when no tokenizer exists, and a distinction between estimated and actual
  usage — with no false precision.
- **Decision:** `tokens.detail` returns `tokens` plus `low`/`high`, `label:
  "estimated"`, `method` (tokenizer or heuristic) and `provider`. Provider
  `usage` is returned separately by `tokens.actual` with `label: "actual"`.
  The context budget uses the upper bound so the budget is respected.
- **Cost:** the heuristic is approximate by design; a range wider than the
  truth is acceptable, a point that looks exact is not.

## AD-026 — Retry only transient failures, bounded, and never twice-apply a revision

- **Context:** A-004 asks for bounded retries with backoff and jitter, actionable
  errors, no duplicate manuscript mutation, and no state corruption on provider
  failure.
- **Decision:** one `retry.call` helper wraps the provider POSTs; classification
  lives in `retry.retryable` (HTTP 408/425/429/5xx, timeouts, connection
  errors, malformed JSON). Permanent errors and `KeyboardInterrupt` are not
  retried. `revision.approve` refuses an already-`applied` record and the
  `revision` command takes the project lock.
- **Cost:** the default 3 attempts add up to ~1.5s of sleep on a hard outage;
  a retried streaming connection re-opens from the start (no resume).

## AD-027 — A local usage ledger without prompt text or credentials

- **Context:** A-005 asks for transparent cost records, unknown cost marked
  unknown, no sensitive content logged by default, and no paid API call in
  tests.
- **Decision:** `.ncw/usage.jsonl` (git-ignored) holds one line per call:
  kind, model, provider, chapter, ok/error, provider `usage` (actual) or
  estimated counts, `cost_usd` from `writer.harga_model` or `None` with
  `cost_source: "unknown"`. Error text is redacted of the API key. No prompt
  or manuscript text is written. Tests use the local mock provider only.
- **Cost:** the ledger grows by one line per call and is never pruned; a
  missing `usage` block falls back to our estimate, labelled `estimated`.

## AD-028 — AI quality claims come from a scored run; mock is never validated

- **Context:** A-006 forbids claiming validated AI quality without actual test
  evidence, requires mock and live runs clearly separated, and requires paid
  tests to need an existing approved budget.
- **Decision:** `ai_eval.evaluate` returns `mode` (mock/live) and `validated`
  (true only for live). A live run needs `--max-usd > 0` or exits 2. The same
  `novel.review_ai_findings` path scores evidence accuracy, hallucination
  rate, actionability and voice preservation. A mock baseline makes a
  regression visible.
- **Cost:** the mock baseline is canned, so it only proves the scorer works;
  the live number is a single observation, not a benchmark.

## AD-029 — A mobile drawer gets a backdrop, Escape and focus return

- **Context:** U-001 asks that the mobile drawer not obscure interaction
  unpredictably, that the backdrop behave correctly, and that keyboard and
  touch work.
- **Decision:** one `#drawer-backdrop` element plus `drawerTerbuka()` /
  `syncDrawer()` / `tutupDrawer()` in the page script: shown only while a
  mobile drawer (binder <=760px, inspector <=1000px) is open; tap closes it;
  Escape closes it before anything else; focus moves into the drawer and
  returns to its toggle; `aria-expanded`/`aria-controls` are set.
- **Cost:** a JS-measured breakpoint (window.innerWidth) mirrors the CSS media
  queries; a CSS-only drawer would need :has() and cannot move focus.

## AD-030 — Accessibility: skip link, honest live regions, tab semantics

- **Context:** U-002 asks that controls have accessible names, important
  status updates are announced, focus order is logical, and there are no
  unnecessary live announcements.
- **Decision:** one skip link as the first tab stop; `aria-live="polite"` on
  toast, save status and continuity status only (no live region on every
  counter); tabs get `aria-selected`/`aria-controls` + arrow keys;
  `role="dialog" aria-modal="true"` on the export modal (the other two modals
  already had it). Control names come from wrapping labels — the AX tree
  audit confirmed zero nameless controls.
- **Cost:** the AX-tree audit is a Playwright test only (no axe-core
  dependency); a screen-reader pass is still the real proof.

## AD-031 — One language per output: terminal axis and document axis

- **Context:** U-003 asks that user-facing language is predictable and that no
  output is accidentally mixed. AD-007 kept two axes on purpose: terminal
  messages follow `--lang`/`NOVEL_LANG`/project, documents follow the book
  language. What was missing was that `check` notes and the `review`/`context`
  documents were hardcoded Indonesian, so `--lang en` still produced them.
- **Decision:** keep the two axes, and move every remaining string into
  `data/messages/{id,en}.json` (`check.note.*`, `doc.review.*`,
  `doc.context.*`, `doc.retrieve.*`). An unsupported locale falls back to
  `id` (predictable, no error). `docs/commands.md` names both axes.
- **Cost:** the book language still wins for documents — a writer on an
  English terminal with an Indonesian book gets an Indonesian report, on
  purpose (AD-007). A real i18n layer for rule text (7.1/7.4) is still open.

## AD-032 — Performance: measure first, honest progress only

- **Context:** U-004 asks for a measured baseline, no false progress, and no
  async processing without justification. A 60-chapter synthetic novel showed
  `/api/check` at 6 s and `/api/bootstrap` at 178 KB, 167 KB of which was the
  whole terminal message catalog the page never reads.
- **Decision:** fix the two hot spots without new architecture — one
  `finditer` per banned word, one `re.search` per sentence for openers,
  bootstrap ships only `ui.*` keys (202 of 1156), `_system_fonts()` cached.
  Job progress is `{done, total}` counted from real `check` output lines and
  `None` for every other command; `elapsed` is added to every job. No async
  processing.
- **Cost:** the fonts cache never refreshes after a font is installed (a
  server restart fixes it); progress only exists for `check`.

## AD-033 — Publishing: one publishing.json, and pandoc failures that speak

- **Context:** U-005 asks that export behaviour is preserved, output is
  structurally valid, errors are actionable, and the manuscript is never
  silently modified. `init` wrote `publishing.json` twice (root template copy
  with `{{AUTHOR}}` and `.ncw/publishing.json`), and `load_publishing` read
  the root copy first, so edits to the documented `.ncw/` file were ignored.
  A pandoc failure raised a bare traceback.
- **Decision:** `.ncw/publishing.json` is the only copy in a new project and
  `load_publishing` prefers the current layout's path; a pandoc failure
  prints the exit code and writes `output/<name>.build.log` (command + output)
  and returns 1 instead of raising.
- **Cost:** old projects with only a root `publishing.json` still work (the
  fallback is kept); the build log is left behind until the next success.

## AD-034 — The dashboard summarises; it never recomputes

- **Context:** U-006 asks for one project overview whose numbers reflect the
  actual stored data with no duplicate source of truth and where missing data
  is distinguished from zero.
- **Decision:** `dashboard.build` calls the function that owns each number
  (`review_findings`, `story_index`, `arc.analyse`, `revision.list_records`,
  `_finalize_report`) and never keeps its own copy; a value read from the
  project file is returned as stored, so an absent `daily_word_target` is
  `null` while an explicit `0` stays `0`. The Web UI reads the same document
  through `GET /api/dashboard`.
- **Cost:** the dashboard recomputes findings per chapter on each request
  (about 1.5 s on 60 chapters); no cache until a real need appears.

## AD-035 — Nostr is a low-volume feed

- **Context:** ledger rows 0–45 announced every PR opened and every PR merged —
  42 of 46 posts in two days, for a repo whose public surface is a CLI.
- **Decision:** policy v2 in `docs/operations/NOSTR_ANNOUNCEMENTS.md`: only a
  `release`, a finished `milestone`, a `security` note, or one headline
  `feature` per week (at merge only). PR opened and routine PR merges are not
  announced; rows 0–45 stay as history.
- **Cost:** some user-visible work is announced only at the next release, and
  the ledger is no longer a complete record of activity.
