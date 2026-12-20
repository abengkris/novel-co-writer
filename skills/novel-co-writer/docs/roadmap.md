# Product Roadmap: Novel Co-Writer 3.0

This roadmap replaces the "developer tool" assumption with a "product for writers"
assumption. It covers v2.31 through 3.0. The technical companion documents remain
`docs/webui/roadmap.md` (build history 2.14–2.30, unchanged) and `DESIGN.md`
(visual language).

Source: writer-side audit (prose, editor, workflow), core-logic audit
(voice/facts, AI drafts, detect), and publishing-pipeline audit (EPUB/DOCX/PDF,
serial kit, analytics). Full evidence lives in `docs/audit-validasi.md` and
`docs/audit-keluaran.md`. Every finding below carries a `file:line` so it can be
checked, not trusted.

## Goal

Novel Co-Writer is used every day by novel and serial writers on Karyakarsa,
Wattpad, WebNovel, RoyalRoad, and at indie publishers, without having to
understand a terminal.

The "product ready" criteria used throughout this roadmap:

1. A new writer can **write the first sentence within 10 minutes** without a guide.
2. **No feature claims to do something it does not do.**
3. Output files **pass the standard inspection tool** (epubcheck) or clearly say
   that they are a draft.
4. **The writer stays in control**: no automatic gate blocks a manuscript
   because of style statistics.
5. All state stays **files in the project folder**; no database, no accounts.

## Audit findings that changed priorities

Several initial findings turned out to be wrong or already closed. This roadmap
uses the findings that hold, and records the mistakes so they are not repeated.

| # | Initial conclusion | Fact in the code | Effect on the roadmap |
|---|---|---|---|
| A1 | "AI drafts can be silently truncated and written as complete" | **Closed in 2.30.0**: `content: null` with `finish_reason: length` became a clear error, `--maks-token`, `--coba` (`writer.py:209-232, 372-396`) | Not on the agenda. Kept alive by F5.5 |
| A2 | "`serial` is missing from the installed version" | `publishing.cmd_serial` **exists** (`publishing.py:442-532`) and is used by `novel.py:2125`. What was missing is the platform profiles | F3 focuses on output quality, not on reviving the command |
| A3 | "Em dashes and parentheses are treated as fact errors" | **Not true**: both are in `cmd_voice` (`novel.py:450-455`), not in `cmd_fakta`. And both also block `promote` (`novel.py:1845, 1742-1785`) | F1: demote `cmd_voice` to advice |
| A4 | "Editors need a per-chapter word target" | No per-chapter word target concept exists in `novel.json` or `scenes/` | F2 adds a word target contract |
| A5 | "Step 1 of the audit finishes in 1–2 weeks" | Includes data migration and tests | F1 realistically needs 2 weeks |
| A6 | "Serial writers mainly use phones" | Assumption, not data | D1 decided: laptop and phone, both are official targets (K-3) |

## Kept as-is (do not dismantle)

- State = Markdown files; the project can be opened in another editor.
- Atomic writes, `if_match` hash, verified snapshot before destructive actions.
- No Python dependencies; `http.server`; Bearer token for non-localhost hosts.
- Indonesian EYD/dialogue guide (`references/kbbi-eyd/`) as a local asset.
- Three-level Focus Mode and the browser geometry tests that keep it honest.

## Rejected positions (deliberate)

- **shadcn / React / Node**: trades "works immediately" for a build toolchain, and
  brings the SaaS dashboard visual language that `DESIGN.md` rejects.
- **Pangram `detect` as a selling point**: its own documentation states that
  Indonesian is not supported yet (`docs/detect.md:13`). A score for Indonesian
  prose is fake credibility.
- **Automatic gates that block a manuscript**: a writer can always use
  `--force`, so a wrong gate only teaches writers to ignore gates.
- **WYSIWYG editor**: the source of truth stays Markdown (K4 in the old roadmap).

## Rules of the game between phases

- One phase = one usable minor release, not one long series of commits.
- Every phase has **done criteria** that a test can measure, not "feels better".
- Every milestone updates `CHANGELOG.md`, `README.md`, and the related section in
  `docs/`. Documentation that promises a feature that does not exist is a defect.
- New tests are mandatory: compatibility with old data (a 2.30 project must still
  open) and no regression in `tests/test_novel.py`, `tests/test_webui.py`,
  `tests/test_vis_webui.py`, `tests/smoke.sh`.

## Code and language conventions (K-1 decision)

Decision: **code fields are English, user-facing fields speak the writer's language.**

| Layer | Language | Note |
|---|---|---|
| Function, class, variable, constant names | English | `cmd_check` is fine; `periksa_berkas` became `check_file` when the file was touched |
| Comments and docstrings | English | The rule applies to new and revised code, not to files left alone |
| `CHANGELOG.md`, commit messages | English | From F1 on, `CHANGELOG` is written in English; the remaining Indonesian is kept as history |
| `README.md`, `docs/**`, `SKILL.md` | English | `id`/`en` lives only in `data/messages/` and the UI |
| `DESIGN.md` and `docs` comments | Audience-dependent | Product documents are written tersely, technical terms start in English |
| Terminal messages, errors, advice | Follow the project language | See K-2 |
| Domain terms inside messages | Dictionary | `masalah` = issue, `tinjau` = review, `bab` = chapter, `draf` = draft |
| UI text | UI language setting | `id` or `en`, starting with `id` for existing users |

The convention is applied as **gaps inside each phase** (not one big renaming
phase). Each phase translates the internal names and messages its own work
touches. In the final phase, the six untouched leftovers were cleaned up at once,
helped by a new checker in `tests/test_bahasa.py` that rejects Indonesian public
names in files already declared English.

**Do not rename.** User-visible names stay as they are because they are a
contract: CLI commands (`check`, `build`, `promote`, `serial`), the keys in
`novel.json`, `publishing.json`, `allowlist.txt`, HTTP headers, `/api/`
endpoints, CSS classes, DOM ids, `localStorage` keys, and project file names.
Renaming them breaks writer scripts, old templates, and the existing tests,
without adding any new experience for the writer.

**Indonesian flags move to English at 3.0, all of them at once** (owner
decision 2026-12-13). Flags such as `--maks-kata`, `--ringkas`, `--ketat`,
`--eksperimen`, `--judul`, `--adegan`, `--dengan-skill`, the `adopsi`/`riset`
commands, and the `?maks_kata=` query keep their names until then, because a
half-renamed CLI is worse than a consistently Indonesian one. The 3.0 release
adds the English spelling as an alias first (`--maks-kata` and `--max-words`
accepted together, `--help` showing both), documents the deprecation, and drops
the Indonesian spelling in 3.1. Until 3.0 the Python side is already English:
the flag is `--maks-kata`, the attribute is `args.max_words` through `dest=`.

**Owner decision (2026-12-12): finish it, not per phase.** Every code name moves
to English — functions, classes, variables, constants, comments, docstrings, and
internal messages.

**Terminal stays bilingual (K-2 applies).** `--lang` → `NOVEL_LANG` →
`novel.json.language` → default. The default is still `id` in 2.x: flipping it
changes every existing project's output at once, so it ships with the 3.0 flag
rename as one breaking release, together with a language question in
`novel init`. `en` is complete today; only its position as the default is
pending.

**All terminal output goes through `t()`.** That is the condition that makes the
two languages real rather than a claim. State at the time of writing: `novel.py`
had 47 `t()` vs 157 `print`/`sys.exit`, `publishing.py` 25 vs 57, and `writer.py`,
`detect.py`, `webui.py` had **zero** `t()` — the proof being that
`NOVEL_LANG=en novel … write 1` still printed Indonesian. Target: no more
hardcoded terminal text; every string has a key in `data/messages/{id,en}.json`
(311 keys now, full parity).

**Mandatory order:** move strings into `t()` first, then flip the default to
`en`. Flipping the default before the migration finishes produces mixed
English-Indonesian output, which is worse than what we had. Once the migration is
done, `tests/test_bahasa.py` is extended (or a new test added) to reject literal
`print`/`sys.exit` calls in CLI files, so that "everything goes through `t()`" is
enforced by a machine rather than by habit.

The only remaining human-language exception: UI text inside the application,
which follows the `id`/`en` setting and is served by the same catalogs.

**Documents follow English too** (this overrides the document row of the K-1
table): `README.md`, `docs/**`, and `SKILL.md` are written in English, and
`README.en.md` was deleted after its content was absorbed. Maintaining two
languages for the same document is a burden nobody pays for. Done as of 2.38.0.

**Contract names are frozen.** CLI commands, the keys in
`novel.json`/`publishing.json`/`allowlist.txt`, `/api/` paths, CSS classes, DOM
ids, `localStorage` keys, HTTP headers, and project file names stay as they are.
Users type them and old scripts and templates depend on them; translating them
breaks things nobody asked to break. This is the second exception, and the only
one.

That made F7.7 move from "cleaned up when touched" to work that actually has to
finish, and `tests/test_bahasa.py` now runs for **every** file, not only the
marked ones.

**F7.7 is complete (2.38.0).** Every Python module carries `# language: en`, with
English comments, docstrings, and public names, and `tests/test_bahasa.py`
enforces the whole tree instead of one file.

The agreed order:
1. Mark `# language: en` per file **when that file is touched**, not all at once;
   `writer.py` first because it was the only big module still without a marker.
2. In `writer.py`: `panggil` → `complete`, `panggil_aman` → `complete_safe`.
   The correct name for a single `POST /chat/completions` is `complete`, not
   `call` (ambiguous with `__call__`) and not `calling` (gerund).
3. Every rename goes through `scripts/sync_skill.py`, because `writer.py` exists
   in three copies (root, `skills/`, `.claude/skills/`) and CI checks that all
   three are identical.
4. Callers are updated in the same commit: `webui.py`
   (`panggil_aman`, `stream_chat`) and the tests that name the old name.
5. Document translation is done last, after the code is stable, so the docs are
   not rewritten twice.

**Starting scale (measured at 2.30.0):** about 187 functions and classes, 156
`print()` calls, 55 `sys.exit`/`raise`, and 56 Indonesian CLI flags across five
Python files. That size is the reason gaps were used instead of a dedicated
phase.

## K-2 decision: terminal message language

Terminal messages follow **the writer's language**, in priority order:

1. `--lang <code>` when given.
2. The `NOVEL_LANG` environment variable when given.
3. `novel.json` → `language`.
4. `id` (default, preserving every old project and the 2.30 tests).

Messages are stored as dictionaries in `data/messages/<code>.json`. Catalog keys
are English and are not used to match text, only as message indexes. The first
version shipped the `id` catalog (moved out of f-strings) and `en`. A test locks
it down: a 2.30 configuration without `language` still gets Indonesian messages
identical to before the change.

## K-3 decision: device targets

Writers use **a laptop and a phone**, both are official targets. F2 order:
phone first, because today the phone screen can only navigate and type. Desktop
is not sacrificed: every phone change must pass the 15 existing desktop browser
geometry tests. F3 (serial package) is scheduled after that, so the per-platform
content rules (chapter length, scene breaks, titles) are tested at 390 px width
before writers see them.

## Phase 1 — Honest and non-destructive (v2.31.0)

Goal: remove unsupported claims, stop the wrong guards, and tidy the project.
This is the prerequisite for every later phase; without it, new features only add
surface nobody trusts.

| # | Work | Files | Decision |
|---|---|---|---|
| 1.1 | `cmd_voice` no longer blocks. Style statistics (mean, sd, p30) move to the "advice" list. Em dashes, parentheses, capital tags, "saya in narration" become **advice**, not errors. `promote` only rejects **fact and KBBI** errors | `novel.py:412-487, 1742-1785, 1845` | The writer still sees the advice, and no valid manuscript is rejected automatically |
| 1.2 | `detect` leaves the public feature list. The command stays as an experimental tool with a mandatory warning: "Indonesian is not supported yet, the score is meaningless" | `detect.py`, `README.md`, `docs/commands.md`, `SKILL.md` | Stop selling a score that does not apply |
| 1.3 | `init` stops copying `novel.py`, `publishing.py`, `detect.py`, `writer.py` into the project. `--vendored` stays for users who need a self-contained project | `novel.py:189-194` | One copy of the code, one upgrade path. Old projects keep working because `novel` runs from the package |
| 1.4 | `pisah_teks` recognises single-quoted dialogue `'…'` in addition to `"…"` and `“…”` | `novel.py:503-511, 107-109` | No more style false positives on narration that was split wrong |
| 1.5 | Thousands numbers: return the list of numbers **with the line context** so a human can check it. Add non-thousands number detection when the glossary spells out the same form | `novel.py:533-541` | Reported "facts" are traceable |
| 1.6 | One source for chapter ordering: a public `nomor_bab()` that strips suffixes, used by `berkas_bab`, `_nomor_bab`, `outline`, `context`. Gap detection and duplicate numbers land here too | `novel.py:119-121, 1013-1015`; `publishing.py:284-287` | `bab-1.md` and `bab-02-revisi.md` no longer break the order silently |
| 1.7 | `cmd_package` does not overwrite `output/materi-*.md` without `--force`; `cmd_serial` writes `bab-NN.<ext>` only when it differs or with `--force` | `publishing.py:529, 565-566` | No silent loss of edits |
| 1.8 | Remove the pricing/package copy of `detect` from the docs; match `README.md` to the real content (including `serial`, `promote`, `report`) | `README.md`, `docs/*` | Claim = content |
| 1.9 | Terminal messages move into the `data/messages/<lang>.json` catalog (K-2). The `id` catalog first, `en` follows; `--lang` and `NOVEL_LANG` are honoured | `novel.py`, `publishing.py`, `data/messages/` | Message language follows the project language without changing the output of old projects |
| 1.10 | The English code convention applies: every internal name and comment **touched** by 1.1 to 1.8 is translated. This phase's `CHANGELOG` entry is written in English | files in the 1.1 to 1.8 column | The convention is visible in the first release, without a big rename |

**Done criteria F1**

- A project created by `init` 2.31 does **not** contain `novel.py` or `publishing.py`.
- A chapter containing an em dash passes `promote` without `--force`.
- Single-quoted dialogue is no longer counted as narration (proven by a test).
- `bab-10` comes after `bab-9` in every command; a `bab-03` gap is reported.
- `grep` over the docs finds no unsupported "AI detection" or "strict continuity"
  claim.
- A 2.30 project without `language` gets exactly the same Indonesian terminal
  messages as before the change (locked by a test).
- `NOVEL_LANG=en novel check` emits English messages on the test sample.
- No new Indonesian public function names in the touched files.
- Every old test stays green.

Size: S–M. Risk: **breaking for old projects** that use `promote` as a style
gate. Noted in `CHANGELOG`, with `--strict-voice` for users who really want the
old behaviour.

## Phase 2 — An editor you can live in (v2.32.0)

Goal: a writer spends one full session in the Web UI without needing a terminal
and without wanting to open another application.

| # | Work | Files | Decision |
|---|---|---|---|
| 2.1 | Minimal format toolbar: **bold**, *italic*, "quote", `⁂` scene break, link. Buttons wrap the selection; the browser undo history is preserved | `webui_assets/index.html` | Write without memorising Markdown syntax, and still no WYSIWYG |
| 2.2 | Live word counter in the editor toolbar: words in this chapter / target. Per-chapter glance in the file tree (loaded once, not polled) | `webui.py` (`/api/project`), `index.html` | The word target lives in `novel.json`, not `scenes/`, so it is part of the project snapshot |
| 2.3 | Side bible panel: a list of character/place/term cards from `bible/` that opens without leaving the editor | `webui.py`, `index.html` | Stop navigating away to check "who is Raka" |
| 2.4 | Typewriter scrolling in Focus Mode: the active line stays in the top third, not the middle (easier for long typing sessions) | `index.html` (focus class) | The iA Writer feature writers mention most, without animation |
| 2.5 | Text size limit: soft warning above ~60,000 words per chapter and a split suggestion | `webui.py` | Prepares 2.6 without surprising the writer |
| 2.6 | Segmented editor: if the `textarea` feels heavy, replace it with an editor that loads the file per scene (paragraphs separated by `⁂`) without changing the save format | `index.html`, `webui.py` | **Only if measured** (2.5), not assumed |
| 2.7 | Phone first (K-3): compact format toolbar in the top bar of the phone editor, word count in the bottom bar, buttons ≥ 44 px, no new horizontal scroll | `index.html` | Writers write a whole chapter on the phone without bringing the screen close to the keyboard |
| 2.8 | Code language checker: `tests/test_bahasa.py` rejects Indonesian public names in files marked English, plus an allowlist for contracts | `tests/test_bahasa.py` | The convention is enforced by a machine, not by habit |

Done: 2.1 (format toolbar), 2.2 (word count and `target_kata`), 2.3 (bible panel),
2.4 (typewriter scrolling), 2.5 (long-chapter warning), 2.6 (per-section editor,
after measuring), 2.7 (phone editor), 2.8 (code language checker). F2 finished in
2.32.0.

**Done criteria F2**

- Browser test: the toolbar produces correct Markdown for a selection inside and
  outside a word; undo restores one step.
- The word counter matches the CLI `metrik()` for the same file.
- The bible panel opens in < 200 ms for a 200-file project.
- Typewriter scrolling does not shift the focus overlay relative to the text.
  Measured with the existing geometry tests.
- Phone: every new button ≥ 44 px; no new horizontal scroll.
- 390 px phone browser test: a full chapter can be written with the toolbar, word
  count, and save without losing editor focus.
- The old desktop geometry tests still pass (desktop is not sacrificed).
- `tests/test_bahasa.py` rejects an example Indonesian function name.

Size: M–L. Risk: the focus overlay is the most fragile part. 2.4 and 2.6 must pass
the geometry review (all browser tests, 27 tests) before release. 2.7 is done
before 2.4 per K-3.

## Phase 3 — Shipping to serial platforms (v2.33.0)

Goal: one command produces a package that is genuinely ready to paste into
Wattpad, Karyakarsa, WebNovel, RoyalRoad. This is the phase that changes the
market position most.

| # | Work | Files | Decision |
|---|---|---|---|
| 3.1 | `serial` produces a **per-platform package** in `output/serial/<profile>/`: clean `bab-NN.md`, `bab-NN.html` without `<head>`, plain `bab-NN.txt` for pasting, `index.json` with chapter titles, word counts, estimated reading time | `publishing.py:442-532` | Paste, instead of opening a file and copying from the browser |
| 3.2 | Built-in profiles shipped: `wattpad.json`, `karyakarsa.json`, `webnovel.json`, `royalroad.json`. Content: scene separator, title format, ideal length, paste notes | `templates/serial/*.json` | Profiles are no longer two keys with no content |
| 3.3 | Per-platform checks: title character limit, chapters published vs drafts, warning when a chapter is > 5,000 words (Wattpad is comfortable at ~1,500–2,500) | `publishing.py`, `novel.py` | Writers do not discover the problem on the platform |
| 3.4 | Backup draft before overwriting a serial package: the old package moves to `output/serial/_lama/<stamp>` | `publishing.py` | Overwriting no longer deletes edits that were ready to publish |
| 3.5 | `--format pdf`: explicit font and language, scene separators preserved, LaTeX log saved to `output/serial/bab-NN.latex.log` on failure | `publishing.py:490-512` | A writer can diagnose a failure |
| 3.6 | "Paste to the platform" documentation per platform, including title character limits, description, tags, and the monetisation model | `docs/serial.md` (new) | Real onboarding, assembled from the platforms' public documentation |
| 3.7 | `sinopsis` writes the public blurb per platform: trimmed to the character limit, no links, plus a per-chapter hook from that chapter's closing sentence | `publishing.py`, `templates/serial/*.json` | A synopsis ready to paste without inventing a premise or leaking the next chapter |
| 3.8 | `saran-bab.md` in every package: free-or-paid decision from the tension score, chapter length, and the platform's monetisation model | `publishing.py` | The writer knows which chapters to lock, with a reason that can be checked |

**Done criteria F3**

- The Wattpad and Karyakarsa packages open in a browser: no raw markup.
- `index.json` matches the `metrik()` word count.
- Test: overwriting an old package produces a `_lama/` folder, old content intact.
- The paste guide carries the limits and steps from the platforms' public docs. Uploading to real accounts has not been tested (2026-12-06 decision: no real accounts).

Done: 3.1 (per-profile package), 3.2 (four built-in profiles), 3.3 (title and
length checks), 3.4 (`_lama/` backup), 3.5 (PDF font and LaTeX log), 3.6 (paste
guide from the platforms' public documentation), 3.7 (public synopsis and
per-chapter hook), 3.8 (free-or-paid advice). This phase stays **in progress**
because uploading to a platform account has never been run; platform interfaces
can change and the guide needs rechecking when that happens.

Size: M. Risk: platforms change their rules. Profiles must be data, not code.

## Phase 4 — A book that passes an editor (v2.34.0)

Goal: EPUB accepted by bookstores and editors, tidy DOCX, print PDF that passes
KDP/IngramSpark.

| # | Work | Files | Decision |
|---|---|---|---|
| 4.1 | Per-chapter EPUB: `susun_isi` returns a list of files (front, each chapter, back); pandoc runs with `--split-level=1`. Per-file navigation | `publishing.py:306-320`; `novel.py:298-341` | Chapters are no longer h1 in one giant file |
| 4.2 | `tambah_metadata_epub` based on an OPF parser (not `"  </metadata>"` string matching). Hard error when the insertion fails | `publishing.py:418-439` | ISBN/publisher no longer disappear silently |
| 4.3 | `build` runs `validate` automatically when `epubcheck` is present; an EPUB that fails is not marked done | `novel.py:278-346` | No broken EPUB "succeeds" |
| 4.4 | Cover: reject formats other than JPEG/PNG with a clear message; check the minimum size; images inside chapters are validated for existence | `publishing.py:369-393`, `novel.py:336` | No broken image is shipped |
| 4.5 | EPUB CSS for Indonesian: `text-align: justify` replaced with `hyphens` when the engine supports it, or left-aligned; scene separators preserved | `templates/assets/epub.css` | No inter-word gaps on Kindle/iBooks |
| 4.6 | Print PDF: crop marks, gutter, `openright` default, widow/orphan penalties, simple running head, LaTeX log saved | `publishing.py:680-730` | Either it meets print-file requirements, or it is declared a "reading PDF" |

**Done criteria F4**

- `epubcheck` 0 errors on the demo project and the 20-chapter test project.
- The EPUB table of contents lists every chapter as a separate entry.
- ISBN and publisher appear in the OPF of the test EPUB.
- The test print PDF passes the KDP check (subset) and Indonesian text does not
  produce empty glyphs.

Size: M–L. Risk: per-chapter EPUB touches the build and the build tests. Do it as
a separate, easily reverted commit, with an epubcheck test in CI when available,
or keep a checked-by-hand snapshot of the output.

## Phase 5 — AI that actually helps (v2.35.0)

Goal: AI becomes a writing tool, not a chapter generator. Three narrow assistants,
with context slices that can be audited and an accept/reject button per paragraph.

| # | Work | Files | Decision |
|---|---|---|---|
| 5.1 | `write --pembuka`: five opening options ≤ 120 words from `scenes/` + the bible | `writer.py`, `novel.py` | Helps with serial writers' biggest block: the first page |
| 5.2 | `write --beat`: seven scene beats from `scenes/bab-NN.md`, split per scene quarter | `writer.py` | Turns the planning board into text |
| 5.3 | `write --lanjut`: continues 300 words from the editor's last sentence | `writer.py`, `webui.py` | The flow people use ChatGPT for most |
| 5.4 | Context slices are **visible**: `--dry-run` prints each context part and how many words were cut, instead of inserting "(truncated)" silently | `novel.py:1874-1888, 2065`; `writer.py:356-359` | The writer knows what the model reads |
| 5.5 | Check `finish_reason` on every path, including success: if `length`, the draft is **not** written and the advice suggests lowering `--target` | `writer.py:364-396` | No truncated draft that looks complete |
| 5.6 | "Insert" button per AI paragraph in the Web UI; never overwrites the manuscript directly | `index.html`, `webui.py` | Full control, per the final-switch principle |
| 5.7 | Price estimated from actual token counts (not `kata × 1.4`); tokenizer optional, show a range when unavailable | `writer.py:371, 376-377` | The budget can be trusted |

**Done criteria F5**

- A 3,000-word AI draft on a 4k-token model produces a clear error, not a half-written file.
- `--dry-run` shows every context part and how many words were dropped.
- AI output never lands in `chapters/` without a writer action.
- Test: `--lanjut` continues the last sentence exactly, without repeating keywords.

Size: M–L. Risk: model cost. Every assistant must fail cheaply without a key.

## Phase 6 — Onboarding for non-technical writers (v2.36.0)

Goal: a new writer never sees a terminal.

| # | Work | Files | Decision |
|---|---|---|---|
| 6.1 | Interactive `novel ini`: title, author, genre, per-chapter word target, then a project ready with **one** empty chapter and `scenes/bab-01.md` filled with three questions (who, wants what, what blocks it) | `novel.py:141-201` | The 15-template-file wall is replaced by one door |
| 6.2 | "Start" page in the Web UI when the project is empty: three steps, a button that fills in the premise and writes `scenes/bab-01.md` | `index.html`, `webui.py` | First chapter without a terminal and without reading the docs |
| 6.3 | One-click package: an installer that bundles pandoc (Windows/macOS). If too heavy, `install.sh`/`.ps1` scripts that verify and install pandoc | `install.sh` (exists), new `install.ps1` | No more "install pandoc first" |
| 6.4 | Sample project that opens fully in the Web UI (`novel contoh`), not an `examples/` folder for developers | `novel.py` | Learn by playing, not by reading |

**Done criteria F6**

- Manual test with five writers who have never seen the repo: each produces a
  first chapter in < 10 minutes.
- `novel ini` in an empty folder produces a project that passes `doctor` and `build`.
- Windows: `install.ps1` succeeds on a clean machine (tested in a VM).

Size: M. Risk: the installer. Make sure it adds no Python dependencies.

## Phase 7 — Internationalization and language cleanup (v3.0.0)

Goal: writers outside Indonesia, and code that is consistently English.
Prerequisite: F1–F6 are stable.

| # | Work | Files | Decision |
|---|---|---|---|
| 7.1 | Separate spelling/style rules from code: `data/lexicon/<lang>.json` and `data/style/<lang>.json`; language from `novel.json` | `novel.py:58-74, 459-470` | KBBI/EYD is no longer hardcoded |
| 7.2 | UI language: `id` and `en` from the smallest possible JSON catalog, no i18n bundle | `index.html` | The interface is no longer Indonesian-only |
| 7.3 | Dialogue guide per language (single quotes in English, dashes in French/Spanish, `«»` in French) | `references/`, `publishing.py` | Output does not alter the writer's punctuation |
| 7.4 | Per-language "facts": numbers, dates, name formats | `novel.py` | English prose is not flagged with Indonesian spelling errors |
| 7.5 | English serial profiles (RoyalRoad, Wattpad EN) | `templates/serial/` | Meets the global market target |
| 7.6 | Complete `id` and `en` terminal message catalogs for every command (K-2) | `data/messages/` | Messages follow the project language across all commands |
| 7.7 | Clean up the Indonesian code left untouched by other phases (function names, comments, docstrings). Enable `tests/test_bahasa.py` for every file — **done in 2.38.0** | `novel.py`, `publishing.py`, `webui.py`, `writer.py`, `detect.py` | User-visible public names stay, the rest is English |

**Done criteria F7**

- A `--lang en` project does not run Indonesian rules; test with English prose.
- The Web UI shows English with no Indonesian text left (string scan test).
- `NOVEL_LANG=en` produces English terminal messages on five test commands.
- `tests/test_bahasa.py`: no Indonesian public function or class names in files
  that have been cleaned up.
- Contract names (CLI commands, JSON keys, DOM ids, endpoints) are unchanged;
  `smoke.sh` and every old test stay green.

Size: L. Biggest risk, so do not start before the other six phases are stable.

## Out of scope (for now)

- Database, accounts, cloud sync, realtime collaboration.
- Native phone application.
- WYSIWYG.
- Publishing directly to a platform through an API (no stable public API exists).

## Sequence and decision points

```
F1 Honest ──► F2 Editor ──► F3 Serial package ──► F4 EPUB/PDF ──► F5 AI ──► F6 Onboarding ──► F7 i18n + code language
  (required)    (required)       (market)           (market)      (value)  (growth)          (global)
```

**D1 decision point (decided 2026-12-05): laptop and phone, both are official targets.**
F2 order: phone first, desktop stays intact (see K-3). Every phone
change must pass the existing desktop geometry tests.

**D2 decision point (before F3):** one platform first or all four at once?
Suggestion: Karyakarsa and Wattpad together (Indonesian market), WebNovel/RoyalRoad
in the next release once the format is proven.

**D3 decision point (before F5):** whether AI ships in the free release or needs
a user-installed key. Current suggestion: without a key, the AI assistants **do
not appear at all** in the UI, rather than appearing and then failing.

## Status

| Phase | Target version | Status | Partners |
|---|---|---|---|
| F1 — Honest and non-destructive | 2.31.0 | done | — |
| F2 — An editor you can live in | 2.32.0 | done | — |
| F3 — Shipping to serial platforms | 2.33.0 | in progress | — |
| F4 — A book that passes an editor | 2.34.0 | done | — |
| F5 — AI that actually helps | 2.35.0 | not started | — |
| F6 — Onboarding for non-technical writers | 2.36.0 | in progress | 6.1–6.2 done (`novel start` + Web UI Start page); 6.3–6.4 not started |
| F7 — Internationalization and language cleanup | 3.0.0 | in progress | F7.7 done in 2.38.0 (English code, comments, names, docs); flags and default language at 3.0 |

The status is updated in this table as each phase starts and finishes. The
"Partners" column lists the writers who tested that phase on a real project; empty
means "nobody outside the repo has tested it yet", and that is honest, not a sign
of completion.

F4's work landed across 2.33–2.34 (per-chapter EPUB via `--split-level=1`, OPF
metadata parsed in `publishing.add_epub_metadata`, `build` running `epubcheck`
when present, image checks, print-PDF crop marks); on 2026-12-20 `novel build`
on `examples/demo-novel` printed `epubcheck: valid`. F5 and F6 were never
started — their planned version numbers went to sync work in 2.35–2.36.
