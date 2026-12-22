# Command Reference

All commands run from the novel project root, unless you use `--dir`.

```bash
python3 novel.py --dir /path/ke/novel <command>
novel --version          # after pip install
```

## Message language

Terminal messages follow the writer's language. Selection order: the `--lang`
flag before the command, then the `NOVEL_LANG` environment variable, then
`language` in the project file (`.ncw/project.json`, or `novel.json` in a legacy
project), then `id`.

```bash
novel --lang en check
NOVEL_LANG=en novel check
```

`--lang` on `init` and `adopsi` sets the **book** language, not the message
language, so a `--lang` after the subcommand does not change terminal messages.

Terminal messages for every command come from the `data/messages/` catalog
(`id` and `en`). The documents a command writes follow the **book** language
from the project file instead: `report`, `review`, `context`, `retrieve` and
the `check` notes stay in the manuscript language even when `--lang en` is
active. An unknown locale code (`--lang fr`, `NOVEL_LANG=fr`) falls back to
`id` without an error.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | There is an issue to fix, or a check failed |
| 2 | A supporting tool was not found, or the arguments are wrong |

## `init`

Creates a new project from the template.

```bash
python3 novel.py init ./novel-baru --title "Judul" --author "Nama" --lang id --date 2026-01-01
```

| Option | Required | Default |
|---|---|---|
| `folder` | yes | |
| `--title` | yes | |
| `--author` | yes | |
| `--lang` | no | `id` |
| `--date` | no | `2026-01-01` |
| `--vendored` | no | off |

The folder must be empty or not exist yet. The command creates
`.ncw/project.json` with a new UUID, then copies the bible template,
`publishing.json`, and `assets/epub.css`.
The program code is **not** copied: the project uses `novel` from the
installation, so there is one copy of the code and one upgrade path. Use
`--vendored` when the project must stand alone without an installation; that
option copies `novel.py`, `publishing.py`, `detect.py`, `writer.py`,
`messages.py`, and `data/`.

## `finalize`

```bash
python3 novel.py finalize
python3 novel.py finalize --no-export
python3 novel.py finalize --no-export --json
python3 novel.py finalize --pdf --snapshot sebelum-kirim
```

The publishing checklist in one command. It reports **blocking problems**
(missing `title`/`author`/`uuid`/`language`, no chapters, duplicate chapter
headings, chapter-number gaps, `error`-severity findings, missing `pandoc`) and
**warnings** (remaining findings, plot threads that are still open) — warnings
never stop the export. When nothing blocks, it snapshots the project (default
label `sebelum-terbit`, verified byte-for-byte) and then runs the same build as
`novel build`: `output/<basename>.md`, `.docx`, `.epub`, plus `epubcheck`
output. The manuscript files are never modified; `--pdf` additionally tries
`novel pdf` and reports it as skipped when LaTeX is absent.

| Option | Function |
|---|---|
| `--no-export` | Checklist only; nothing is written (no snapshot, no output) |
| `--json` | Print the readiness report (`schema: novel-co-writer/finalize@1`) |
| `--pdf` | Also try the PDF export (needs a LaTeX engine) |
| `--snapshot NAME` | Snapshot label (default `sebelum-terbit`) |

Exit codes: 0 ready (and exported unless `--no-export`), 1 blocked, 2 never
returned directly — a failed export is reported as a blocking item.

## Retry policy

Provider calls (`writer.complete`, `writer.complete_safe`, `writer.stream_chat`)
retry **transient** failures with bounded exponential backoff and jitter
(`retry.py`): HTTP 408/425/429/500/502/503/504, timeouts, connection errors and
malformed JSON get at most `retry.MAX_ATTEMPTS` (3) attempts, delay
`0.5s × 2^(n-1)` capped at 8s, jittered 50–100%. Permanent failures (400, 401,
403, 404) and a cancelled call (`KeyboardInterrupt`) fail on the first attempt.
`novel write --coba N` still retries an empty reply separately.

A revision is applied at most once: `novel revision approve` refuses a record
whose state is already `applied`, and `revision` takes the project lock.

## `usage`

```bash
python3 novel.py usage
python3 novel.py usage --json
```

Summarises the local LLM usage ledger, `.ncw/usage.jsonl` (git-ignored):
one JSON line per LLM call with `kind` (write, continuity, revision-draft),
`model`, `provider`, `chapter`, `ok`/`error`, the provider `usage` when it was
sent, our `estimated` numbers otherwise, and `cost_usd` (or `None` with
`cost_source: "unknown"` when the model price is not in the table).
`novel usage` prints calls, tokens, cost, unknown-price calls, errors, and a
per-model breakdown.

The ledger never stores prompt text, manuscript text, or a credential: error
messages are redacted of the API key.

## `tokens`

```bash
python3 novel.py tokens "Hujan turun."
python3 novel.py tokens --file chapters/bab-01.md --model gpt-4.1-mini --json
```

A labelled token estimate: a tokenizer when one is installed (`tiktoken`),
otherwise a provider-aware character heuristic (CJK one token per char, Latin
by provider family). The answer is always a range (`low`..`high`) with
`label: "estimated"` and `method` — never a point pretending to be exact.
Provider-reported `usage` is kept separate with `label: "actual"`
(`tokens.actual`).

| Option | Function |
|---|---|
| `text...` | Text to count (joined with spaces) |
| `--file PATH` | Read the text from a file |
| `--model NAME` | Sets the provider family |
| `--json` | Print the JSON document |

## `retrieve`

```bash
python3 novel.py retrieve 3
python3 novel.py retrieve 3 --json --budget 1500
```

A relevance-first context pack for one chapter: the scene plan
(`scenes/bab-NN.md`), the chapter, the codex entities named in them
(`relevance: "direct"`), the timeline up to the chapter and the open plot
threads (`supporting`), then the rest of the codex (`background`). Every
section carries the file it came from (`source`), and `sources` lists them all.
Conflicts between sources (the deterministic timeline checks) are reported in
`conflicts` — never merged away. When the token budget runs out, `dropped` lists
exactly what was cut and `truncated` is true.

`--json` emits `schema: novel-co-writer/context@1`; `GET /api/retrieve?chapter=3`
serves the same document. This is a separate, opt-in pack: the existing
`novel context N` writer pack is unchanged.

| Option | Function |
|---|---|
| `bab` | Chapter number |
| `--budget N` | Token budget (default 3000) |
| `--json` | Print the JSON document to stdout |

## `revision`

```bash
python3 novel.py revision draft --bab 3 --instruction "tighten the opening"
python3 novel.py revision list
python3 novel.py revision show r-20261221-150636-de6acc
python3 novel.py revision critique r-...
python3 novel.py revision approve r-...
python3 novel.py revision reject r-...
```

The structured revision lifecycle — `draft → critique → compare → approve`:

- `draft` asks the model for a new chapter text and stores it in
  `revisions/proposals/<id>.md` plus `<id>.json` (`schema:
  novel-co-writer/revision@1`, state, model, instruction, `base_hash`,
  `draft_hash`, `history`). **`chapters/` is not touched.**
- `show` prints a unified diff against the current chapter; `critique` records
  `review_findings` on the draft text.
- `approve` is the only way to change the chapter: it refuses when the chapter
  changed since the draft (`base_hash` mismatch → state `rejected`), takes a
  verified `sebelum-revisi` snapshot, then writes the draft atomically and
  records the snapshot name. `reject` marks the revision and keeps its record
  and text for reference.
- A failed generation is recorded as `failed` with its error; the manuscript
  stays untouched.

| Option | Function |
|---|---|
| `draft --bab N --instruction TEXT [--model NAME]` | Draft a revision (needs an LLM key) |
| `list` | All proposals with state and model |
| `show ID` | Unified diff of a proposal |
| `critique ID` | Deterministic review findings on the draft |
| `approve ID` / `reject ID` | The author's explicit decision |

## `emotion`

```bash
python3 novel.py emotion
python3 novel.py emotion --json
```

An emotional arc map from the author's own annotations in
`bible/emotional-arc.md`:

```markdown
| Bab | Tokoh | Emosi | Tingkat | Peristiwa |
|---|---|---|---|---|
| 1 | Arum | cemas | rendah | membuka warung |
| 2 | Arum | marah | tinggi | penawaran pembeli |
```

`Tingkat` is the author's label (`rendah`/`sedang`/`tinggi`, or low/medium/high)
— never a measurement, and no ideal curve is imposed. The report gives each
character's trajectory, the story-level line per chapter, and two labelled
candidates (`subjective: true`, `source: "emotion"`): `emotion-transition-unsupported`
(the emotion changes with no `Peristiwa` recorded) and `emotion-stagnation`
(the same emotion for three or more consecutive annotated chapters — "may be
intentional"). Rows whose `Peristiwa` is not found in the chapter text are
marked `uncertain`. No annotations means an empty report, not a defect.

`--json` emits `schema: novel-co-writer/emotion@1` with `characters`, `story`,
`findings`; `GET /api/emotion` serves the same document. The terminal view
prints a text sparkline from the author's own levels.

| Option | Function |
|---|---|
| `--json` | Print the JSON document to stdout |

## `voice`

```bash
python3 novel.py voice --build --sample sampel-1.md --sample sampel-2.md
python3 novel.py voice
python3 novel.py voice 3 --json
python3 novel.py voice 3 --allow bab-03
```

An **optional** author voice profile, built only from sample files the author
names on the command line (never from the manuscript being edited), stored at
`bible/voice-profile.json`. Comparison looks at narration only — dialogue
belongs to the character — and reports labelled candidates (`subjective: true`,
`source: "voice"`): `voice-drift-rhythm` (average sentence length far from the
profile), `voice-drift-dialogue` (dialogue share), `voice-drift-pov` (first vs
third person), `voice-drift-diction` (top-word overlap). Every candidate says
"may be intentional"; `--allow bab-03` marks a chapter as a deliberate change
and silences its findings. A profile built from fewer than 300 words is
`uncertain` and raises nothing. Nothing is rewritten.

| Option | Function |
|---|---|
| `--build --sample FILE` | Build/update the profile from author-approved samples (repeatable) |
| `bab` | Compare only this chapter |
| `--json` | Print `schema: novel-co-writer/voice@1` with profile + per-chapter drift |
| `--allow BAB` / `--unallow BAB` | Mark a chapter as an intentional change |

`GET /api/voice?chapter=bab-01` serves the same comparison.

## `timeline`

```bash
python3 novel.py timeline
python3 novel.py timeline 3 --json
```

Deterministic timeline and continuity checks over what the files already say:

- `timeline-date` — the weekday in a chapter disagrees with the weekday in
  `bible/timeline.md` for that chapter;
- `timeline-age` — an age in the text disagrees with `Usia:` in a character card;
- `timeline-order` — a chapter is dated before the previous dated chapter;
- `timeline-knowledge` — a plot thread is mentioned in a chapter before the one
  that opens it (`bible/plot-threads.md`);
- `timeline-location` — a scene card's `Lokasi:` is never named in the chapter.

Missing or ambiguous data is reported under `unknowns` (no timeline entry, no
date, a relative-time word, more than one weekday) and is never turned into a
contradiction. `--json` emits `schema: novel-co-writer/timeline@1` with
`entries`, `findings`, `unknowns`; `GET /api/timeline?chapter=bab-01` serves
the same document (same `timeline.analyse()`).

| Option | Function |
|---|---|
| `bab` | Chapter number (default: whole book) |
| `--json` | Print the JSON document to stdout |

## `scene`

```bash
python3 novel.py scene 3
python3 novel.py scene --json
python3 novel.py scene 3 --dismiss scene:goal-missing:1
```

Reads the scene plan in `scenes/bab-NN.md` (the `## Adegan N` cards the Web UI
binder already renders — the parser now lives in `scene.py` and is shared) and
asks **what the scene is for**: a goal, conflict or resistance, and a recorded
change (knowledge, relationship, stakes, situation). Candidates are `info`,
`subjective: true`, `source: "scene"`: `scene-goal-missing`,
`scene-conflict-missing`, `scene-no-change`, and `scene-repetition` (two
consecutive scenes share the same goal or conflict). A quiet reflective scene
is never called unnecessary — a missing change is phrased as a question, not a
verdict.

`--json` returns `schema: novel-co-writer/scene@1` with the parsed cards per
chapter; `GET /api/scene?chapter=bab-01` serves the same document. Dismissals
use the review `ignored_findings` map; ids are `scene:<tag>:<number>`.

| Option | Function |
|---|---|
| `bab` | Chapter number (default: every chapter with a plan) |
| `--json` | Print the JSON document to stdout |
| `--dismiss ID` / `--undismiss ID` | Author decision on one finding |

## `dialogue`

```bash
python3 novel.py dialogue 3
python3 novel.py dialogue 3 --json
python3 novel.py dialogue 3 --dismiss dialogue:exposition:12
```

Heuristic **candidates** for dialogue problems in one chapter — never a
literary verdict. Every finding is `subjective: true`, low confidence, quotes
the line, and uses `source: "dialogue"`: `dialogue-exposition` (long line with
an explanatory marker), `dialogue-long-speech` (a single speech of 40+ words),
`dialogue-unattributed` (quote with no speaker tag on its line),
`dialogue-repetition` (the same line three or more times), and
`dialogue-voice-flat` (two speakers with three or more lines whose average
line length differs by less than one word).

`--json` returns `schema: novel-co-writer/dialogue@1` plus `speakers` —
numeric per-speaker facts (`lines`, `words`, `avg_words`, `questions`,
`exclamations`, `longest`). These are counts, not a judgment about the prose.
Dismissals use the same `ignored_findings` map as `novel review`; finding ids
are `dialogue:<tag>:<line>`. `GET /api/dialogue?chapter=bab-01` serves the same
document.

| Option | Function |
|---|---|
| `--json` | Print the JSON document to stdout |
| `--dismiss ID` / `--undismiss ID` | Author decision on one finding |

## `arc`

```bash
python3 novel.py arc
python3 novel.py arc --character Arum
python3 novel.py arc --json
```

Reads the optional `## Busur` (or `## Arc`) section of every character card in
`bible/characters/`:

```markdown
## Busur
- Keinginan: membuka cabang warung
- Kebutuhan: diterima tetangga
- Keyakinan: uang menyelesaikan segalanya
- Konflik internal: takut gagal seperti ayahnya
- Tekanan eksternal: harga bahan naik
- Keadaan awal: penjual kecil yang bertahan
- Keadaan akhir: pemilik dua warung
- Titik balik: Bab 4, Bab 9
- Statis: ya
```

A card without the section is reported as `declared: false` — missing arc
information is not a defect, and `Statis: ya` marks an intentionally static
character. Findings are deterministic and advisory (`source: "arc"`):
`arc-evidence` (a turning point points at a chapter that does not exist or does
not mention the character), `arc-unsupported` (a final state declared with no
turning point at all), and `arc-stagnation` (a declared desire but the character
appears in at most one chapter). `--json` emits
`schema: novel-co-writer/arc@1`; the Web UI reads the same data from
`GET /api/arc` and shows a turning-point count in the codex hover card.

| Option | Function |
|---|---|
| `--character NAME` | Only this character; exit 1 when the name is unknown |
| `--json` | Print the JSON document to stdout |

## `story`

```bash
python3 novel.py story
python3 novel.py story --json
```

Reads the stored codex, `bible/characters`, `bible/world`, `bible/timeline.md`,
`bible/plot-threads.md`, and `scenes/` into one read-only index. Nothing is
written or migrated; the Markdown stays the source of truth. The Web UI exposes
the same index at `GET /api/story`.

Every entity gets a stable id `kind:slug` (`character:arum`,
`location:pasar-sari`). A duplicate name keeps both entries with `-2`, `-3`
suffixes in file order instead of silently merging. Review and continuity
findings carry `refs` — the entities whose name or alias appears in the
finding's quote, evidence, or issue — so a finding can be traced back to the
codex and Bible. A name that matches nothing yields an empty `refs` list.

| Option | Function |
|---|---|
| `--json` | Print the full index (`entities`, `timeline`, `threads`, `scenes`) |

## `dashboard`

```bash
python3 novel.py dashboard
python3 novel.py dashboard --json
```

One read-only overview of the project from the data already stored: chapters
and words, open findings (dismissed ones counted apart), story entities and
open threads, revision proposals, and publishing readiness. Every number is
taken from the function that owns it (`review_findings`, `story_index`,
`arc.analyse`, `revision.list_records`, `_finalize_report`), so the dashboard
cannot disagree with the command it summarises. Nothing is written except
`output/dasbor.md` (the plain-text view). A value that is not recorded is
`null` — an absent target is not a target of zero.

The Web UI shows the same document in the Asisten panel (`GET /api/dashboard`).

| Option | Function |
|---|---|
| `--json` | Print the dashboard document (`schema: novel-co-writer/dashboard@1`) |

## `start`

Guided setup for a new book: it creates the project when the folder has none,
then walks through four optional steps — book basics, main character, core
conflict, and the first chapter. Run it again to resume; `--skip` finishes
without writing anything else. `novel init` keeps working as before, and a
project whose onboarding is finished (or absent, for older projects) is not
modified.

```bash
novel start ./buku --title "Hujan" --author "Nama" --genre misteri --target 1500
novel start ./buku --character Arum --desire "menemukan surat" --conflict "Harga naik"
novel start ./buku --chapter-title "Warung Tutup" --opening "Hujan berhenti."
novel start ./buku --skip
```

| Option | Function |
|---|---|
| `folder` | Project folder (default: current directory) |
| `--title`, `--author` | Book title and author; required only when the folder has no project yet |
| `--lang`, `--date` | Book language and start date for a new project |
| `--genre` | Genre (optional) |
| `--target` | Target words per chapter (optional) |
| `--premise` | One-paragraph premise (optional), written as `## Premis` in `bible/index.md` |
| `--character`, `--desire`, `--flaw` | Main character card under `bible/characters/` (optional) |
| `--conflict` | Core conflict line (optional), written as `## Konflik inti` in `bible/index.md` |
| `--chapter-title`, `--opening` | Chapter 1 heading and first line; also fills `scenes/bab-01.md` with three questions |
| `--skip` | Finish onboarding without writing anything else |

Progress lives in `.ncw/project.json` under `onboarding` (`step`, `done`,
`skipped`, `answers`), so the CLI and the Web UI Start page share the same
state; the Web UI uses `GET/POST /api/onboarding`. Exit codes: 0 success
(including "already finished"), 2 on an invalid answer or a missing project
without `--title`/`--author`.

## `doctor`

Checks prerequisites and required files.

```bash
python3 novel.py doctor
```

What it checks:

- `pandoc` is available.
- The project file (`.ncw/project.json`) can be read.
- The glossary, timeline, and Voice Card exist.
- The chapter count.
- `publishing.json`, cover size, `epubcheck`, and the PDF engine.

Warnings do not fail the command. Only `pandoc` and the project file are required.

## `check`

Checks facts, spelling, and style across every chapter. Only **facts** and
**KBBI spelling** fail the check. Style only appears as `tinjau:` because
rhythm, em dash, parentheses, and dialogue tags are the writer's choices.

If `data/kbbi-wordlist.json` is missing, the command prints a warning and skips
the KBBI check. The data ships with the package, or is copied along when the
project was created with `init --vendored`.

```bash
python3 novel.py check
python3 novel.py check --ringkas
```

`--ringkas` shows only the chapters with problems.

Findings cite the line and its quote. Failures are written with a `-`,
suggestions with `tinjau:`:

```text
== bab-01.md | OK
  tinjau: dialogue tag capitalized after the quote — line 5: "Pulang," Kata Sari sambil menutup pintu.
```

In the Web UI, a finding that has a line can be clicked to jump to that line,
including opening another chapter first.

**Fails the check:**

- Forbidden glossary variants.
- The chapter title and its number.
- Words from `data/kbbi-wordlist.json` in the narration.

**Suggestion only (`tinjau:`):**

- Words from the `Dilarang` and `Dibatasi` lists in the Voice Card.
- "Saya", em dash, and parentheses in the narration.
- Dialogue tag capitalized after a comma inside a quote. A capital after `?`,
  `!`, `.`, or `…` is correct because it starts a new sentence.
- Glued `"di"` spelling and the common misspelling list.
- Average sentence length, stdev, sentences of 30+ words, unique openings.
- Thousands-separated numbers not in the glossary or timeline. Every line that
  contains one is reported on its own, with its quote, so it can be checked.
- KBBI words that appear in dialogue.

KBBI words in the narration fail the check. In dialogue they are only a note,
because dialogue is the character's voice. Words in `allowlist.txt` are skipped.

Single-quoted dialogue (`'Aku pulang,' katanya.`) is also separated from the
narration, as long as the quote opens a sentence and ends with punctuation. An
apostrophe inside a word such as `'90-an` is not treated as a quote.

**Chapter order and numbering.** All commands read chapters in numeric order:
`bab-9.md` before `bab-10.md`, not alphabetical order. The number comes from the
file-name prefix, so `bab-02-revisi.md` is still chapter 2. If two files use the
same number, `check` fails and names the pair, because both would enter the EPUB
as two chapters. A gap in the middle (for example no `bab-03`) is reported as a
note, not a failure.

## `promote`

Moves `drafts/bab-NN.md` to `chapters/bab-NN.md` after checking.

```bash
python3 novel.py promote 13
python3 novel.py promote 13 --strict-voice
python3 novel.py promote 13 --force
```

| Option | Function |
|---|---|
| `--strict-voice` | Treat style suggestions (rhythm, em dash, parentheses, capitalized tag, "saya" in narration) as errors, as before 2.31 |
| `--force` | Promote anyway even with fact or KBBI errors |

Without `--force`, a draft with fact or KBBI errors is rejected. Style
suggestions are only shown. Before writing, the command makes a verified
snapshot; if the snapshot fails, the promote is cancelled.

## `build`

Produces three files.

```bash
python3 novel.py build
```

| File | Contents |
|---|---|
| `output/<basename>.md` | Title, front matter, Synopsis, all chapters, back matter |
| `output/<basename>.docx` | Metadata, cover if any, page break before every Heading 1 |
| `output/<basename>.epub` | EPUB 3, metadata, cover, TOC, CSS, description |

`<basename>` comes from the project file, default `buku`.

Requires `pandoc`. The cover comes from `publishing.json` (`cover`), default
`assets/cover.jpg`. If absent, the build still runs without a cover.

## `compare`

Compares two versions of a chapter.

```bash
python3 novel.py compare chapters/bab-06.md drafts/bab-06-baru.md
python3 novel.py compare lama.md baru.md --ketat
```

| Option | Function |
|---|---|
| `--ketat` | Fail if dialogue changed or the length is outside 90–110% |
| `--maks N` | Limit on the number of lines shown, default 12 |

What is compared: word count, average, stdev, dialogue lost/added/changed,
numbers, and names.

## `kit`

Creates the scaffold for a rewrite kit.

```bash
python3 novel.py kit 6
python3 novel.py kit 6 --force
```

Without `--force`, an existing kit is not overwritten.

Produces `rewrite-kit/bab-06.md` with an empty beat table, dialogue quotes,
numbers, names, and instructions. The agent fills in the beats and the
prohibitions; the writer writes the draft in `rewrite/`.

## `snapshot`

Saves and restores a copy of `chapters/`, `bible/`, and `scenes/`.

```bash
python3 novel.py snapshot --label sebelum-revisi
python3 novel.py snapshot --list
python3 novel.py snapshot --restore 20261129-083234-sebelum-revisi --force
```

| Option | Function |
|---|---|
| `--label` | Extra label on the snapshot name |
| `--list` | Show the existing snapshots |
| `--restore NAME` | Restore a snapshot |
| `--force` | Allow the restore to overwrite files |

A restore overwrites `chapters/`, `bible/`, and `scenes/`. Without `--force`, the
command refuses. Before restoring, the tool makes a backup snapshot named
`sebelum-restore`. The swap is staged and verified first, and a failed restore
puts the previous files back; see `docs/revision.md` for the exact guarantee.

## `cold-read`

```bash
python3 novel.py cold-read 13
```

Produces `output/cold-reads/bab-13.md` with the chapter text and questions for a
new reader. Give that file to an agent or a reader without the outline and bible.

## `review`

```bash
python3 novel.py review 13
python3 novel.py review 13 --severity error --json
python3 novel.py review 13 --dismiss spelling:apotik:3
python3 novel.py review 13 --ai
```

Produces `output/review/bab-13.md` (metrics, the findings table, the structure,
prose, continuity, and tension-map checklists, plus an opening-chapter checklist
for chapter 1) and `output/review/bab-13.json` (the same findings, machine
readable). The manuscript is never modified.

| Option | Function |
|---|---|
| `--json` | Print the JSON document to stdout instead of the summary lines |
| `--severity LEVEL` | Minimum severity shown: `info` (default), `warning`, `error` |
| `--dismiss ID` | Mark one finding dismissed (repeatable); stored in `.ncw/workspace.json` under `ignored_findings` |
| `--undismiss ID` | Show a dismissed finding again (repeatable) |
| `--ai` | Ask the configured LLM for suggestions (needs a key); kept apart with `source: "ai"` |

Every finding carries an `id`, `kind`, `severity` (`info`/`warning`/`error`),
`confidence`, `location` (`chapter`, 1-based `line`), `quote` (that line of the
file), `evidence` (the rule that fired), `action`, `source`
(`deterministic` or `ai`), and `disposition` (`open` or `dismissed`). AI
suggestions whose quote is not found verbatim in the chapter are dropped, so an
unsupported claim is never shown as a finding.

The JSON document is `schema: "novel-co-writer/review@1"`:

```json
{
  "schema": "novel-co-writer/review@1",
  "chapter": "bab-13",
  "chapter_number": 13,
  "title": "Hujan",
  "language": "id",
  "metrics": {"words": 1200, "sentences": 80, "average": 15.0, "stdev": 6.1,
              "dialogue_lines": 12, "dialogue_words_percent": 18,
              "paragraphs": 22, "scenes": 2},
  "findings": [
    {"id": "spelling:apotik:3", "kind": "spelling", "severity": "error",
     "confidence": 0.95, "location": {"chapter": "bab-13", "line": 3},
     "quote": "...", "evidence": "KBBI: 'apotik' -> 'apotek'",
     "action": "Replace 'apotik' with 'apotek'.", "source": "deterministic",
     "disposition": "open"}
  ],
  "summary": {"total": 1, "error": 1, "warning": 0, "info": 0, "dismissed": 0}
}
```

Exit codes: 0 on success (findings do not fail the command), 1 on an unknown
`--dismiss` id, a missing chapter file, or `--ai` without an LLM key.

## `continuity`

```bash
python3 novel.py continuity 13
python3 novel.py continuity 13 --estimate
python3 novel.py continuity 13 --estimate --json
python3 novel.py continuity 13 --model gpt-4.1-mini --json
```

Checks one chapter against the codex, timeline, and plot threads with the
configured LLM. It is the same engine the Web UI calls through
`/api/continuity/check` and `/api/continuity/estimate` (`writer.continuity_*`);
the CLI reads the project's LLM configuration too, the Web UI only the server
configuration. `--estimate` prints the token/cost estimate without touching the
network.

| Option | Function |
|---|---|
| `--estimate` | Token/cost estimate only; never calls the LLM |
| `--model NAME` | Override the configured model |
| `--max-tokens N` | Answer budget for the audit; reasoning models need a larger one |
| `--json` | Print the JSON document to stdout |

Every finding follows the shared contract (`docs/findings.md`) and carries `kind`, `severity` (`error`/`warning`/`info`), `confidence`, `uncertain`, `location`, `quote`,
`issue`, `reference`, `found` (the quote appears verbatim in the chapter),
`line` (1-based line of the quote when found), `evidence` (the verified quote,
empty when not found), and `refs` (codex/Bible entities mentioned by the
finding). The report is written to
`output/continuity/bab-NN.json` with `schema: "novel-co-writer/continuity@1"`.

Exit codes: 0 when no finding is verified, 1 when at least one finding is
verified (`found: true`), 2 when the chapter is missing or empty, the chapter
number is invalid, or no LLM key is configured.

## `cards`

```bash
python3 novel.py cards 13
python3 novel.py cards --all
python3 novel.py cards 13 --force

python3 novel.py cards 13 --plan
python3 novel.py cards 13 --plan --adegan 4 --judul "Hujan"
```

Without `--plan`: splits the chapter at `***`, `* * *`, or `---`, then writes
`output/scene-cards/bab-13.md`. One card per scene holds words, dialogue,
detected characters, opening, closing, and columns for POV, goal, conflict,
outcome, reaction, function, hook, and tension.

With `--plan`: creates `scenes/bab-13.md` with empty plan cards, without needing
a manuscript. `--adegan` sets the number of cards (default 3, maximum 12).
`--judul` fills in the chapter title.

Existing files are not overwritten without `--force`. `--plan` cannot be combined
with `--all`.

## `outline`

```bash
python3 novel.py outline 13
python3 novel.py outline --all
python3 novel.py outline --book
```

Merges the cards in `scenes/bab-13.md` into `output/outline/bab-13.md`.

Contents: a target word-count and tension summary, a scene table, sequential
beats, notes, and warnings for empty columns.

`--all` processes every `scenes/bab-*.md`. `--book` merges everything into
`output/outline/buku.md`: chapter map, total targets, tension range, beats per
chapter, and warnings. `--book` stands alone.

Without plan cards, the command stops and suggests `novel cards N --plan`.

## `pacing`

```bash
python3 novel.py pacing
python3 novel.py pacing --tension bible/tension.md
```

Produces `output/pacing.md`: a per-chapter table, a length chart, a tension
curve, a structure grid, and anomaly notes.

The tension score is read from `bible/tension.md`, one line per chapter:

```text
bab-01: 3
bab-02: 5
```

## `context`

```bash
python3 novel.py context 13
python3 novel.py context 13 --maks-kata 2000
python3 novel.py context 13 --cetak
```

Assembles one context file for writing chapter N into `output/konteks/bab-NN.md`.
It holds:

- Canon: `bible/canon-glossary.md` (spelling, terms, fixed numbers).
- Timeline only up to chapter N; entries for chapters not yet written are excluded.
- Voice Card: the Dilarang/Dibatasi words plus the engine thresholds from the project file.
- Plot threads whose status is not yet closed.
- The chapter plan from `scenes/bab-NN.md` when present (POV, location, target word count).
- The trail of the previous chapter: title, word count, opening and closing sentence.
- Names and thousands-separated numbers already used, flagged when not yet in the bible.

This file replaces RAG: give it to the agent before writing a chapter, so facts
are not pulled from memory.

| Option | Required | Default |
|---|---|---|
| `bab` | yes | |
| `--maks-kata` | no | `1200` |
| `--out` | no | `output/konteks` |
| `--cetak` | no | write file |

A section that exceeds the budget is cut line by line and reported on stdout;
raise `--maks-kata` if needed. Each section keeps a minimum of 30 words, so a very
small budget can slightly exceed the limit.

## `riset`

Manages the research ledger.

```bash
python3 novel.py riset
python3 novel.py riset 13
```

Without a chapter number: a status summary and a list of entries with status
`perlu cek`.

With a chapter number: creates `bible/riset/bab-NN.md` with a list of numbers and
names to verify. An existing file is not overwritten unless `--force` is used.

`check` adds a note for entries that are `perlu cek`, `terverifikasi` without a
source, or have no status. The note does not fail the run.

## `detect`

**Experimental.** AI detection via Pangram. Indonesian is not supported by
Pangram, so the score for Indonesian prose **is not meaningful as a verdict**.
This command is not part of the main feature list; read it as an experiment only.

Requires `PANGRAM_API_KEY` and consumes credits. Before sending text, the command
asks for confirmation. For non-interactive scripts, add `--eksperimen`.

```bash
python3 novel.py detect --chapter 13
python3 novel.py detect --all --estimate
python3 novel.py detect --all
```

| Option | Function |
|---|---|
| `--chapter N` | A single chapter |
| `--all` | Every chapter via the Bulk API |
| `--file` | A text file |
| `--text` | Text directly |
| `--estimate` | Estimate units and cost, without the API |
| `--models` | List models for the key |
| `--balance` | API credit balance |
| `--key-file` | A file holding the API key |
| `--single` | One task per text |
| `--dashboard-link` | Public dashboard link |
| `--json` | Raw result to the screen |
| `--top N` | Number of windows shown |
| `--timeout` | Wait limit in seconds |
| `--out` | Result folder, default `output/deteksi` |
| `--eksperimen` | Send without confirmation (required for scripts) |

Exit codes: 0 success, 1 API failure or missing key. See `docs/detect.md`.

There is no general free API tier. The minimum API credit is $5. The Individual
Trial does not include API credit. Non-commercial academic research can apply for
free credit.

## `pitch`

Builds a pitching package for an agent or publisher.

```bash
python3 novel.py pitch
```

Produces `output/pitch.md`: logline, blurb, synopsis, query-letter skeleton, book
data, and a checklist.

Content comes from `bible/logline.md`, `bible/blurb.md`, and `bible/synopsis.md`
when present. Empty sections stay as placeholders for the writer to fill.

## `package`

Builds the front and back matter from `publishing.json`.

```bash
python3 novel.py package
python3 novel.py package --force
```

An existing file whose content differs is not overwritten. The command fails and
asks for `--force`, so a manual edit is not lost. If the content is identical, the
command finishes without rewriting.

| File | Contents |
|---|---|
| `output/materi-depan.md` | Copyright, dedication |
| `output/materi-belakang.md` | Acknowledgments, about the author, other works |

This material also enters automatically at `build`, even if `package` was not run.

## `tui`

```bash
novel tui
novel tui --plain
```

One screen with the title, chapters, word count, and target, plus a menu that runs
`doctor`, `check`, `cards`, `report`, `build`, and `snapshot` for the current
project. Every entry names the command it runs, so a writer can move to the CLI
when they want to.

Keys: `↑`/`↓` (or `j`/`k`) select, `Enter` runs, `r` clears the output, `q` quits.
The actions go through the same in-process runner the Web UI uses, so messages,
exit codes, and side effects match typing the command.

`--plain` prints the same screen as text. It is the fallback when stdout is not a
terminal, on Windows without `windows-curses`, and it is what the tests exercise.

## `report`

Builds a manuscript report.

```bash
python3 novel.py report
```

Contents: words per chapter, sentences, average, dialogue, total words, a reading
time estimate at 220 words per minute, lopsided chapters, and plot threads still
open.

The result is saved to `output/laporan.md`.

## `validate`

Validates the EPUB with `epubcheck`.

```bash
python3 novel.py validate
```

Looks for `epubcheck` on PATH, or a JAR at `/usr/share/java/epubcheck.jar`, or
`EPUBCHECK_JAR`. If only the JAR exists, it runs it via `java -jar`.

Exit codes: 0 valid, 1 there is a problem, 2 `epubcheck` not found.

## `pdf`

Builds the print PDF.

```bash
python3 novel.py pdf
```

Uses `xelatex`, `tectonic`, or `lualatex`, whichever is available. Page size =
trim + 2 x bleed from `publishing.json`. Margin 2 cm, DejaVu font when available.

`pdf_chapter_start` in `publishing.json` sets the start of chapters: `"any"`
(default) starts on the next page; `"right"` forces a new chapter on an odd page,
which adds blank pages.

Crop marks are not added yet. The bleed is already in the page size.

Exit codes: 0 success, 1 failure, 2 PDF engine not found.

## `serial`

A serial package, one chapter per platform: Wattpad, Karyakarsa, WebNovel, RoyalRoad.

```bash
python3 novel.py serial 3
python3 novel.py serial 3 --format pdf
python3 novel.py serial 3 --profil wattpad
python3 novel.py serial 3 --profil webnovel --force
```

Results in `output/serial/<profil>/`: `bab-03.md`, `bab-03.html` (a fragment
without `<head>`), `bab-03.txt`, `index.json`, and `saran-bab.md` (a free or paid
recommendation per chapter). The `pdf` format adds `bab-03.pdf`.
The built-in profiles come from `templates/serial/*.json`; a project can add or
override via `serial/<nama>.json`. The full paste guide is in `docs/serial.md`.

Old results are not overwritten when their content differs; use `--force` to
replace them. With `--force`, the old package is first moved to
`output/serial/_lama/<cap>/<profil>/`.

- HTML: a pandoc fragment with `<p>`, `<em>`, `<blockquote>` intact. The title
  `# Bab N ...` is dropped because the platform has its own title field, then
  stored in `index.json`. The scene break `***` is replaced with the profile symbol.
- PDF: A5 page (`geometry:a5paper`), 11 pt, `openany`, explicit font and language.
  Requires xelatex/tectonic/lualatex. On failure, the LaTeX log is saved to
  `output/serial/<profil>/bab-NN.latex.log`.
- Checks: the title character limit, a warning for chapters above 5,000 words, and
  a difference between the package count and the draft. Warnings do not fail the
  command.
- `saran-bab.md`: a free-or-paid decision per chapter from the tension score in
  `bible/tension.md`, chapter length, and the profile `monetisasi`. Wattpad and
  RoyalRoad are always free because they have no chapter lock; Karyakarsa is free
  for the first 3 chapters; WebNovel is premium after 30 chapters with a coin cost
  per 200 words.

Exit codes: 0 success, 1 pandoc/LaTeX failure, 2 pandoc or the PDF engine missing.

## `sinopsis`

The public blurb per platform and per-chapter hooks.

```bash
python3 novel.py sinopsis
python3 novel.py sinopsis --profil wattpad
python3 novel.py sinopsis --force
```

Produces `output/sinopsis/<profil>.md` for each profile (`wattpad`,
`karyakarsa`, `webnovel`, `royalroad`) and `output/sinopsis/pancingan.md`.

The material comes from `bible/blurb.md` and `bible/logline.md`; the command does
not invent a synopsis. If the blurb is still a placeholder, the result is a
skeleton and a warning mentions it.

- The blurb is trimmed to the profile `batas_sinopsis` at a sentence boundary.
  Wattpad 2,000 characters; the other platforms do not publish a limit.
- Links are stripped from the paste version and reported, because Wattpad and
  RoyalRoad reject them in the description.
- A spoiler warning flags words that often appear at the end of the story and
  `bible/plot-threads.md` threads that are already closed. This is a lint, not a
  verdict. The word list follows the manuscript's language; `spoiler_words` in the
  project file adds custom words.
- `pancingan.md` uses the closing sentence of each chapter, cut to at most 220
  characters, so it does not leak the next chapter.

Old files are not overwritten without `--force`.

Exit codes: 0 success, 1 unknown profile.

## `adopsi`

Adopts a folder that already holds a manuscript but has no project file — for
example an old project built with its own script.

```bash
novel adopsi ../buku-lama
novel adopsi ../buku-lama --title "Judul" --author "Nama" --date 2026-11-27
```

What it creates: `.ncw/project.json` (metadata + uuid), `publishing.json` if not
present, the `output/`, `drafts/`, `scenes/` folders, and any missing
`.gitignore` lines.
The manuscript, bible, and other files are **not changed**. The command refuses to
run if the project file already exists, or if the folder has neither `chapters/`
nor `bible/`.

With no arguments, the title is read from the H1 in `outline.md`
(`# Outline — Judul`), the author and uuid from the `*.sh` script
(`penulis="..."`, `urn:uuid:...`), then the folder name.
Values given via options always win.

## `migrate-ncw`

Moves a legacy project (root files `novel.json`, `publishing.json`, `history/`)
into the `.ncw/` layout so the configuration travels with the book folder.

```bash
novel migrate-ncw
novel migrate-ncw ~/novel/book --dry-run
```

The command writes `.ncw/` next to the old files, verifies the result, and only
then removes `novel.json`, `publishing.json`, and `history/`. If anything fails
midway, the legacy project is left untouched. The manuscript, bible, and codex
content are not changed. A project that already uses `.ncw/` is rejected, and
`--dry-run` prints the plan without writing.

## `write`

Drafts a single chapter via an OpenAI-compatible LLM. Optional; without an API key,
the other commands still run.

```bash
python3 novel.py write 13
python3 novel.py write 13 --target 1500 --model gpt-4.1-mini
python3 novel.py write 13 --dry-run
python3 novel.py write 13 --maks-token 8000 --coba 4
```

Flow: assemble the context package (`context N`), send one request to the LLM, then
write the result to `drafts/bab-13.md`. It **never** writes to `chapters/`.

Reasoning models (`reasoning_content`, e.g. `deepseek-*-flash`) spend part of
`max_tokens` thinking before writing. If the whole budget is spent while thinking,
the provider replies `finish_reason: length` with `content: null`.
The command no longer fails with `AttributeError`: it retries up to `--coba` times,
then stops with a message naming the reasoning tokens and the options that can be
raised. Some proxies reject a large `max_tokens` with a 502 error; if that happens,
lower `--target` or use a model without reasoning.

## LLM configuration

Configuration sources are read with a **first match wins** priority:

1. **Process environment variables** — `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT`.
2. **User configuration** — `~/.config/novel-co-writer/env` (or `NOVEL_CONFIG_DIR`/env when pointed elsewhere).
3. **Project configuration** — `.env` in the project folder (only the `write` CLI).
4. **Application default** — base `https://api.openai.com/v1`, model `gpt-4.1-mini`, timeout `180`.

Notes:
- **Empty values** are treated as "not set" and fall through to the next source.
- An **`LLM_TIMEOUT`** that is not a positive integer falls back to the default (it does not stop the program).
- **`.env` in the working directory (`. ./.env`)** is deliberately **not** read; put per-project configuration in `<project-folder>/.env`, or global configuration in `~/.config/novel-co-writer/env`.
- **The CLI** uses the whole order above (including the project `.env`).
- **The Web UI** uses only **server configuration**: the process environment, the user configuration, and the default — it does **not** use the project `.env`. The Settings panel, the connection test, and the settings display never take credentials from a project, so switching projects does not use another project's credentials.

The Web UI panel stores server credentials atomically to
`~/.config/novel-co-writer/env` with permission `0600`. The API never returns the
API key (including its last characters).

### PANGRAM configuration (detect) — a different order

The `PANGRAM_API_KEY` configuration in `detect.py` does **not** use the same order;
it is a separate subsystem. Its order (first found wins): environment
`PANGRAM_API_KEY` → `--key-file` → project `.env` → `./.env` (working directory) →
`~/.config/novel-co-writer/env`. This difference is deliberate so it is not taken
as a uniform rule; see `docs/detect.md`.

| Option | Default | Remarks |
|---|---|---|
| `bab` | required | chapter number |
| `--maks-kata` | 1200 | word budget of the context package |
| `--target` | 1500 | chapter target words |
| `--maks-token` | automatic (~2.2x target) | `max_tokens` budget; raise it for reasoning models |
| `--coba` | 3 | retries on an empty reply |
| `--model` | from configuration | override the model |
| `--dengan-skill` | off | include SKILL.md in the system prompt |
| `--dry-run` | off | count the prompt, without calling the API |

Exit codes: 0 draft written, 1 configuration/network/LLM failure, 2 context failed.

## `scripts/ai_eval.py` — AI editorial quality evaluation

```bash
python3 scripts/ai_eval.py                 # mock (canned replies, free)
python3 scripts/ai_eval.py --live --max-usd 0.05
```

Scores the benchmark's `needs: model` cases through `novel.review_ai_findings`:
`evidence_accuracy`, `hallucination_rate`, `actionability`, `voice_preservation`.
Mock runs are never `validated`; a live run needs an explicit `--max-usd`
budget and is marked `validated: true`. `--baseline` exits 1 on a drop.
