---
name: novel-co-writer
description: "Novel co-writer toolkit: split story bible, chapter drafting, voice and fact checks, rewrite kits, and one-command export to Markdown, DOCX, and EPUB. Use when starting, continuing, revising, or packaging a novel."
compatibility: "Any agent with file access and shell. Requires Python 3.9+ and pandoc for export."
metadata:
  author: Abengisme
  version: 2.42.0
  category: writing
  tags: [novel, fiction, story-bible, continuity, epub, docx, indonesian]
---

# Novel Co-Writer

One package for writing a novel consistently: a separate bible, voice and fact checks, rewrite kits, and export to Markdown, DOCX, EPUB.

The agent is a co-writer. The writer is the final decision-maker. Do not change canon without permission.

## When to use

- Starting a new novel: premise, outline, bible, first chapter.
- Continuing a novel: writing chapters, keeping continuity.
- Revising: checking voice, facts, dialogue, and length.
- Packaging: producing md, docx, epub with correct metadata.
- Preparing a kit so the writer rewrites by hand.

## Requirements

- Python 3.9 or newer.
- `pandoc` for build. Check with `python3 novel.py doctor`.
- No external Python dependencies.

## Quick start

```bash
novel init ./novel-baru --title "Judul" --author "Nama" --lang id
cd novel-baru
novel doctor
novel check
novel build
```

`init` creates the project structure, `.ncw/project.json` (+ `.ncw/publishing.json`), the bible template, and `assets/epub.css`.
Program code is no longer copied into the project: use the `novel` command from the
installation (or `python3 /path/ke/novel.py --dir .`). `init --vendored` copies the code and
`data/` for projects that must be self-contained.

Message language follows `--lang` before the command, then `NOVEL_LANG`, then
`language` in `.ncw/project.json` (old projects: `novel.json`), then `id`. `--lang` on `init` sets the book language.

## Commands

| Command | Function |
|---|---|
| `init <folder> --title --author [--lang] [--date]` | Create a new project |
| `adopsi [folder]` | Adopt an existing folder as a project, without a config file |
| `migrate-ncw` | Move a legacy project's config into `.ncw/` |
| `start [folder] --title --author` | Guided setup for a new book |
| `doctor` | Check pandoc, config, and required files |
| `check [--ringkas]` | Run the voice and fact checker for all chapters |
| `timeline` | Deterministic timeline and continuity check |
| `continuity` | AI continuity audit with verified quotes |
| `build` | Produce `output/buku.md`, `.docx`, `.epub` |
| `finalize` | Readiness check, snapshot, then export every format |
| `compare lama.md baru.md [--ketat]` | Compare two versions |
| `kit <N>` | Create a kit skeleton for chapter N |
| `riset [N]` | Research ledger summary or a brief for chapter N |
| `snapshot` | Snapshot and restore chapters, bible, scenes |
| `cold-read <N>` | A reading file for a new reader |
| `review <N>` | Chapter review checklist and metrics |
| `cards [N] [--plan]` | Scene cards and plan |
| `scene [N]` | Scene effectiveness candidates from the scene plan |
| `dialogue <N>` | Dialogue and subtext candidates for one chapter |
| `arc [--character NAME]` | Character arc: fields, chapters, evidence |
| `story` | Unified story data: entities, timeline, threads, scenes |
| `dashboard` | One-page project overview |
| `outline [N] [--all] [--book]` | Chapter and whole-book outline |
| `pacing` | Whole-book pacing blueprint |
| `context <N> [--maks-kata] [--cetak]` | Context package for writing chapter N |
| `retrieve <N> [--budget]` | Relevance-based context package with sources and conflicts |
| `tokens [text ...] [--file FILE]` | Labelled token estimates (ranges, no false precision) |
| `usage` | Usage ledger: calls, tokens, cost per model |
| `voice [N] [--build]` | Optional author voice profile and drift comparison |
| `emotion` | Emotion arc map from the author's own annotations |
| `revision {draft\|list\|show\|critique\|approve\|reject} [id]` | Structured revision cycle |
| `promote <N> [--strict-voice] [--force]` | Validate a draft and promote it into `chapters/` |
| `pitch` | Logline, blurb, synopsis, query |
| `detect` | AI detection via Pangram (**experimental**, Indonesian not supported) |
| `package [--force]` | Create front and back matter |
| `report` | Manuscript report and open threads |
| `tui [--plain]` | Project screen and command menu; runs the same commands |
| `validate` | Validate EPUB with epubcheck |
| `pdf` | Print PDF with trim and margins |
| `serial <N> [--format html\|pdf] [--profil wattpad\|karyakarsa\|webnovel\|royalroad] [--force]` | Per-platform paste package in `output/serial/<profil>/`, plus free or paid suggestions |
| `sinopsis [--profil] [--force]` | Public blurb per platform and per-chapter hooks |
| `write <N> [--target] [--maks-token] [--model]` | Draft a chapter via LLM into `drafts/` (optional); the context includes the Codex profile shown in the title, synopsis, scene cards, and previous chapter |

Every command is run from the project root (the folder containing `.ncw/project.json`, or `novel.json` in old projects). Use `--dir` to point at another project.

## Project structure

```
.ncw/
  project.json     # project metadata (title, author, language, voice)
  codex.json       # Codex entries
  publishing.json  # export and print settings
  workspace.json   # UI state (not tracked by Git)
  history/         # UI snapshots and backups (not tracked by Git)
chapters/bab-01.md ...
scenes/bab-01.md ...
bible/
  index.md
  timeline.md
  canon-glossary.md
  plot-threads.md
  voice.md
  voice-penulis.md
  blurb.md
  characters/
  world/
assets/epub.css
assets/cover.jpg
allowlist.txt
rewrite-kit/
serial/          # platform profiles for `serial`
output/
```

## `.ncw/project.json`

```json
{
  "title": "Judul",
  "author": "Nama",
  "language": "id",
  "date": "2026-01-01",
  "uuid": "urn:uuid:...",
  "blurb": "bible/blurb.md",
  "voice_card": "bible/voice-penulis.md",
  "glossary": "bible/canon-glossary.md",
  "timeline": "bible/timeline.md",
  "chapters": "chapters",
  "output": "output",
  "css": "assets/epub.css",
  "toc_depth": 1,
  "voice": {
    "rata_min": 8.5,
    "rata_maks": 13.5,
    "sd_min": 5.0,
    "p30_min": 0.5,
    "p30_maks": 8.0,
    "pembuka_min": 35.0,
    "kata_batas": 1.0
  }
}
```

`uuid` is generated once at `init` so a rebuild is not treated as a new book.

## Workflow

### 1. Lock language and POV

Ask the writer: which language, first or third person, which tense. Store it in `bible/index.md` and `bible/voice.md`. Do not mix languages.

### 2. Fill the bible before writing

- `timeline.md`: the single source of dates and order.
- `canon-glossary.md`: spelling of names, terms, prices. Write forbidden variants with the pattern `"standard" (not "variant")` so `check` can catch them.
- `plot-threads.md`: threads that must be closed.
- `voice.md`: narrator rules.
- `voice-penulis.md`: the Voice Card from samples of the writer's own writing.

One fact, one place. Do not duplicate a number in two files.

### 2b. Research (optional)

For historical, procedural, or foreign-setting fiction, fill `bible/riset/`. One file per topic with questions, answers, sources, access dates, confidence, and status.

```bash
python3 novel.py riset 13
```

That command creates a question brief for chapter 13. Entries with status `perlu cek` will show up as notes in `check` and in `report`.

### 3. Write a chapter

Before writing, assemble the context package for that chapter:

```bash
python3 novel.py context 13
```

The file `output/konteks/bab-13.md` contains the canon, the timeline up to chapter 13, voice restrictions, still-open plot threads, the chapter plan, and the trail of the previous chapter. Read that file (or hand it to a writing agent) as the single source of facts. This replaces RAG: the context is chosen deterministically from the bible, not from model memory.

One file per chapter: `chapters/bab-01.md`, `bab-02.md`, and so on. The title must be `# Bab N — Judul`.

Do not write a new chapter before `check` on the previous chapter is clean.

### 4. Check

```bash
python3 novel.py check
```

What fails the check:

- Words from the KBBI list in narration (in dialogue they are only notes).
- Forbidden variants from the glossary, only in narration.
- Title and chapter-number format.

What is only a suggestion (`tinjau:`):

- Words from `### Dilarang` and `### Dibatasi` in the Voice Card.
- "Saya" in narration, em dashes, parentheses, capitalized dialogue tags after a comma.
  Capitalization after `?`, `!`, `.`, or `…` is correct.
- Joined "di" spelling and a list of common typos.
- Average sentence, stdev, 30+ word sentences, unique openings.
- Thousand-scale numbers that are not in the glossary or timeline, together with the line
  and its quote.
- A chapter number used by two files. This fails `check`, because both will
  appear as two chapters.

Style is the writer's choice, so it does not reject the draft. `promote` only rejects
fact errors and KBBI; `promote --strict-voice` restores the old behaviour that makes
style suggestions a gate.

`--ringkas` only shows chapters with problems. Exit code 1 if there is a failure.

### 4b. Review and snapshot

Before revising a chapter, make a snapshot:

```bash
python3 novel.py snapshot --label sebelum-revisi
```

Create a review checklist:

```bash
python3 novel.py review 13
```

Prepare a cold read for a new reader:

```bash
python3 novel.py cold-read 13
```

Give `output/cold-reads/bab-13.md` to an agent or a new reader without the outline and bible. Do not give any other context.

### 4c. Scene cards and pacing

Split a chapter into scene cards:

```bash
python3 novel.py cards 13
python3 novel.py cards --all
python3 novel.py cards 13 --plan --adegan 4 --judul "Hujan"
```

Without `--plan`, the contents of `output/scene-cards/bab-13.md`: POV, location, goal, conflict, outcome, reaction, function, hook, and tension. Existing cards are not overwritten without `--force`.

See the whole-book pacing:

```bash
python3 novel.py pacing
```

Fill `bible/tension.md` with a 1-10 score per chapter so the tension curve appears:

```text
bab-01: 3
bab-02: 5
```

With `--plan`, the tool creates `scenes/bab-13.md` containing empty plan cards without needing a manuscript. `--adegan` sets the number of cards, `--judul` fills in the title. This file is the planning source and is covered by `snapshot`.

After the cards are filled, summarize them into one page:

```bash
python3 novel.py outline 13
```

The result is in `output/outline/bab-13.md`: scene table, ordered beats, notes, and empty-column warnings. `--all` processes every plan card.

For a whole-book map:

```bash
python3 novel.py outline --book
```

The result is in `output/outline/buku.md`: total summary, chapter map, beats per chapter, and warnings.

The `pacing` result is in `output/pacing.md`: chapter length, scenes, dialogue, tension curve, structure grid, and anomaly notes.

### 5. Publishing package

Fill `publishing.json`: ISBN, publisher, imprint, copyright year, BISAC category, keywords, trim, bleed, cover, dedication, acknowledgments, and author bio.

```bash
python3 novel.py package
```

Front matter (copyright, dedication) and back matter (acknowledgments, about the author) are added automatically during `build`.

Cover: place it at `assets/cover.jpg` or `.png`, at least 1200x1800 px, ideally 1600x2560 px.

### 6. Build

```bash
python3 novel.py build
```

Produces:

- `output/buku.md`: title, blurb as a Synopsis page, then all chapters.
- `output/buku.docx`: metadata, title page, page break before each Heading 1.
- `output/buku.epub`: EPUB 3, metadata, `dc:description`, ISBN, publisher, BISAC subjects, cover, TOC, CSS.

### 7. Validate and print

```bash
python3 novel.py validate
python3 novel.py pdf
```

`validate` requires `epubcheck`. `pdf` requires xelatex, lualatex, or tectonic. If they are not installed, the command gives instructions instead of failing silently.

### 8. Compare versions

```bash
python3 novel.py compare chapters/bab-06.md drafts/bab-06-baru.md --ketat
```

Shows changes in word count, metrics, dialogue that was lost/added/changed. `--ketat` fails if dialogue changes or length shifts by more than 10%.

### 9. AI detection (experimental)

```bash
export PANGRAM_API_KEY=...
python3 novel.py detect --chapter 1 --estimate
python3 novel.py detect --chapter 1 --eksperimen
```

Uses Pangram credits. There is no free API tier; minimum $5. The Individual
trial does not include API credits. Academic research can apply for free credits. The result
is an editorial signal, not a verdict. Do not use the result to fool
detectors. Indonesian is not in Pangram's list of supported languages,
so the score is meaningless for Indonesian prose. This command is deliberately not
made a main feature; ask the writer before using it.

The official MCP is available at `https://www.pangram.com/mcp` via OAuth, with the tools `check_for_ai`, `check_for_similarity`, and `list_models`.

### 10. Rewrite kit

```bash
python3 novel.py kit 6
```

Creates `rewrite-kit/bab-06.md` containing a skeleton: an empty beat table, dialogue quotes, numbers, names, and instructions. The agent fills in the beats and restrictions; the writer rewrites by hand.

## Rules for the agent

- Do not change plot, characters, or canon without the writer's permission.
- Do not add names, numbers, or events that are not in the bible.
- Existing dialogue is kept word for word when revising style.
- Do not chase an AI-detector score. Do not insert invisible characters, typos, or paraphrases to fool detectors.
- Show changes and get approval before overwriting the main manuscript.
- If the writer uses the by-hand path, the agent prepares the kit and checks, not writes the final prose.

## Language

- `id`: `check` already runs basic EYD and the KBBI list from `data/kbbi-wordlist.json`. The full guide is in `references/kbbi-eyd/eyd-guide.md`. The `kbbi-eyd-editor` skill remains optional for deeper proofreading.
- `en`: follow standard English fiction style.
- Do not mix languages within one novel.

## Documentation

- `docs/install.md`: installation per agent.
- `docs/commands.md`: all commands, options, exit codes.
- `docs/cold-read.md`: cold read for a new reader.
- `docs/revision.md`: review checklist, tension map, and snapshot.
- `docs/pitch.md`: logline, synopsis, and query letter.
- `docs/planning.md`: scene cards, tension curve, and pacing blueprint.
- `docs/publishing.md`: `publishing.json`, cover, ISBN, BISAC, print.
- `docs/troubleshooting.md`: pandoc, epubcheck, LaTeX, pip.
- `docs/architecture.md`: file map, flow, how to add a check.
- `docs/riset.md`: research ledger and source rules.
- `docs/detect.md`: Pangram AI detection (experimental), cost, API, and MCP.
- `CONTRIBUTING.md` and `ATTRIBUTION.md`.

## Portability

This folder is self-contained. Copy it into any agent skill directory, or run `python3 novel.py` directly without an agent. There are no absolute paths other than the ones the user provides.

## License

MIT.
