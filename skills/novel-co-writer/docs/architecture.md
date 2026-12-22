# Architecture

## File map

```
novel.py            main CLI
publishing.py       front/back matter, cover, validate, pdf, report, serial
project_paths.py    .ncw/ vs legacy root resolution (the only place that decides)
messages.py         message catalog lookup (id/en)
detect.py           optional AI detection (Pangram)
writer.py           draft chapter over an OpenAI-compatible LLM
webui.py            local Web UI server (stdlib only)
tui.py              terminal project screen
sync_client.py      E2EE sync to ncw-cloud
sync_merge.py       three-way merge for sync conflicts
onboarding.py       guided new-book setup (`novel start`)
findings.py         finding records and dismissals
story.py            unified story index (entities, timeline, threads, scenes)
arc.py              character arc analysis
dialogue.py         dialogue and subtext candidates
scene.py            scene effectiveness candidates
timeline.py         deterministic timeline and continuity checks
voice.py            author voice profile and drift
emotion.py          emotional arc from the author's own annotations
revision.py         structured revision lifecycle (draft/critique/approve)
context.py          context pack for one chapter
tokens.py           labelled token estimates
retry.py            bounded backoff for transient provider failures
usage.py            local usage ledger (`novel usage`)
dashboard.py        one read-only project overview (`novel dashboard`)
ai_eval.py          AI editorial quality evaluation over the benchmark
data/
  kbbi-wordlist.json
templates/
  publishing.json
  allowlist.txt
  assets/epub.css
  bible/...
  chapters/bab-01.md
  rewrite-kit/_template.md
references/
  workflow.md
  voice-card.md
  kbbi-eyd/...
scenes/             planning cards before a chapter is written
docs/
  roadmap.md          product direction 2.31–3.0 (reference for the next phases)
scripts/sync_skill.py
tests/smoke.sh
skills/novel-co-writer/           neutral skill package (sync output)
.claude/skills/novel-co-writer/   Claude Code copy (sync output)
```

## Data flow

```
init
  └─ copies templates, creates .ncw/project.json and the UUID

scenes/bab-*.md
  ├─ cards --plan (planning source, part of the snapshot)
  ├─ outline (per-chapter summary into output/outline/)
  └─ outline --book (whole-book map)

chapters/bab-*.md
  └─ check
       ├─ voice: bible/voice-penulis.md + project config
       ├─ fakta: bible/canon-glossary.md + bible/timeline.md
       └─ KBBI: data/kbbi-wordlist.json + allowlist.txt

build
  ├─ publishing.assemble_parts
  │    ├─ front matter (copyright, dedication)
  │    ├─ blurb
  │    ├─ all chapters
  │    └─ back matter
  ├─ pandoc -> docx (page break, cover)
  └─ pandoc -> epub (metadata, cover, CSS)
       └─ publishing.add_epub_metadata (ISBN, publisher, BISAC)
```

## Configuration

`.ncw/project.json` is the main source (legacy projects: `novel.json` in the
root). Missing values use `publishing.PROJECT_DEFAULTS`, aliased as `BAWAAN` in
`novel.py`.

Important fields:

- `title`, `author`, `language`, `date`, `uuid`.
- `chapters`, `scenes`, `output`, `blurb`, `css`.
- `voice_card`, `glossary`, `timeline`, `publishing`.
- `toc_depth`.
- `target_kata`: word target per chapter for the Web UI counter. `0` or missing
  means no target; the number is part of the project snapshot.
- `voice`: rhythm check thresholds.

## Voice checker

1. Read the `### Dilarang` and `### Dibatasi` sections of the Voice Card.
2. Split narration and dialogue.
3. Compute mean, median, stdev, the percentage of sentences with 30+ words, and
   opening variety.
4. Check mechanics: "saya", em dashes, parentheses, capital tags, "di" spelling,
   the EYD list.
5. KBBI words are checked separately; a hit in narration fails, a hit in dialogue
   is a note.

The thresholds in the project configuration are deliberately editable. Novels
with a different voice need different thresholds.

## Fact checker

1. Read every `"baku" (bukan "varian")` pattern from the glossary.
2. Check variants in narration only.
3. Match the chapter number in the title against the file name.
4. Collect thousands numbers from the glossary and the timeline.
5. Flag chapter numbers that are not in the bible as a review, not a failure.

## Skill package for MCP Market

The repo root is the main source. MCP Market imports one folder that contains
`SKILL.md` at its root, namely `skills/novel-co-writer/`. The same copy is written
to `.claude/skills/novel-co-writer/` for Claude Code.

Flow:

1. Change files in the repo root.
2. Run `python3 scripts/sync_skill.py`.
3. Commit the root and both copy folders.
4. CI runs `python3 scripts/sync_skill.py --check`.

Do not edit the copy folders directly.

## Adding a command

1. Write `cmd_xxx(args)` in `novel.py` or `publishing.py`.
2. Register the subparser in `main()` or `publishing.register()`.
3. Return an integer exit code.
4. Add a section in `docs/commands.md`.
5. Add a test in `tests/smoke.sh` when it is quick.

## Adding a check

1. Add a function that returns `(gagal, catatan)`.
2. Call it from `cmd_check`.
3. Make sure the message follows the project language and names the location.
4. Add the threshold to the project configuration when it can be configured.
5. Update `docs/commands.md`.

## Templates

Placeholders replaced during `init`: `{{TITLE}}`, `{{AUTHOR}}`, `{{LANG}}`,
`{{DATE}}`.

Do not put absolute paths in templates. Use paths relative to the project root.

## Project configuration

The project configuration is read through one source of default values,
`publishing.PROJECT_DEFAULTS`. `novel.BAWAAN` is an alias to it, and
`publishing.load_config()` / `detect.load_config()` use the same loader. That way
a project with a minimal `.ncw/project.json` (or a legacy `novel.json`) can still
run `report`, `package`, or `serial`, and keys such as `output`/`chapters` are
never missing.

## I/O layer (2.14.0)

Three helpers in `publishing.py` are the shared contract of the CLI and the Web UI:

- `write_atomic(path, teks)`: atomic write through a tmp file `.<name>.novel-tmp`
  in the same directory, `fsync`, then `os.replace`. A failure halfway does not
  truncate the old manuscript; `novel.write` delegates here so there is only one
  implementation.
- `read_file(path) -> (isi, sha256, mtime)`: the `If-Match` precondition for the
  web editor.
- `project_lock(akar, tunggu)`: a cross-process exclusive lock (`fcntl.flock` on
  POSIX, an `O_EXCL` file plus stale detection on Windows). Commands that write
  (`build`, `check`, `context`, `snapshot`, and the like) take this lock; read
  commands and `detect` do not, because they can run for a long time.

`novel.run(argv) -> (kode, stdout, stderr)` runs the CLI in-process: it catches
`SystemExit` from `sys.exit("...")` as well as from argparse, and returns the
output as a string. The Web UI uses this path so messages, exit codes, and side
effects are identical to the terminal, without copying command logic.

Runtime files in the project folder: `.novel.lock` (present as long as the project
has been run), `*.novel-tmp` (temporary), `.novel-history/` (Web UI file history).
All three go into the `.gitignore` created by `init`.

## Design principles

- One fact, one place.
- The tool does not change canon without permission.
- No tricks to fool detectors.
- Checks must be explainable and recomputable.
- Stdlib scripts, no external Python dependencies.