<p align="center">
  <img src="docs/assets/ncw-logo.svg" width="96" height="96" alt="Novel Co-Writer">
</p>

# Novel Co-Writer

A toolkit for writing a novel with a split story bible, automatic voice and fact checks, rewrite kits, and export to Markdown, DOCX, and EPUB.

The full documentation is in Indonesian. This file is the English quickstart.

## Requirements

- Python 3.9+
- `pandoc`
- Optional: `epubcheck` and Java for EPUB validation
- Optional: xelatex, lualatex, or tectonic for print PDF

## Install

```bash
git clone <url> novel-co-writer
cd novel-co-writer
./install.sh
```

For MCP Market, import the skill folder:

```text
https://github.com/abengkris/novel-co-writer/tree/main/skills/novel-co-writer
```

The same package is mirrored at `.claude/skills/novel-co-writer/` for Claude Code. The repo root is the source project; the importable skill lives in `skills/novel-co-writer/` and has `SKILL.md` at its root. `chapters/`, `bible/`, `assets/`, and `output/` are novel-project folders created by `novel init`, not part of the skill package.

| Agent | Install |
|---|---|
| OpenCode | `./install.sh ~/.config/opencode/skills` |
| Claude Code | `./install.sh ~/.claude/skills` |
| Hermes | `./install.sh ~/.hermes/skills/creative` |
| Other agents | copy `skills/novel-co-writer/` into your skills directory |

Fastest path on Hermes is the Skills Hub:

```bash
hermes skills install abengkris/novel-co-writer/skills/novel-co-writer
```

Use that three-part GitHub identifier, not a raw `SKILL.md` URL: the URL path only fetches `SKILL.md` plus linked `references/`, `templates/`, `scripts/`, and `assets/` files, while this package also needs `novel.py`, `data/`, and `docs/` beside `SKILL.md`. The GitHub identifier downloads the whole skill directory.

Or clone directly into a skills directory:

```bash
git clone <url> ~/.config/opencode/skills/novel-co-writer
```

Or use the CLI from a checkout:

```bash
pip install novel-co-writer       # from PyPI
pip install -e .                  # from a checkout: modules follow the repo
novel --help
```

Install inside a virtual environment; Debian/Ubuntu rejects `pip install` into
the system Python (`EXTERNALLY-MANAGED`). If the newest version is not on PyPI
yet, install straight from a Git tag:

```bash
pip install "git+https://github.com/abengkris/novel-co-writer.git@v2.37.0"
```

## Quick start

```bash
novel init ./my-novel --title "Title" --author "Name" --lang en
cd my-novel
novel doctor
novel check
novel build
```

## Commands

| Command | Purpose |
|---|---|
| `init` | Create a project from templates |
| `doctor` | Check pandoc, config, bible, cover, epubcheck |
| `check` | Voice, fact, and KBBI/EYD checks |
| `build` | Produce Markdown, DOCX, EPUB |
| `compare` | Compare two chapter versions |
| `kit` | Scaffold a rewrite kit |
| `snapshot` | Back up and restore chapters and bible |
| `cold-read` | Prepare a blind reader copy |
| `review` | Chapter review checklist |
| `cards` | Scene cards and pre-draft planning |
| `outline` | Chapter and book outlines from cards |
| `pacing` | Book-level pacing blueprint |
| `pitch` | Logline, blurb, synopsis, query |
| `package` | Generate front and back matter |
| `report` | Manuscript report |
| `validate` | Validate EPUB with epubcheck |
| `pdf` | Print PDF with trim and margins |

## Structure

```
.ncw/project.json   project config (novel.json in a legacy project)
.ncw/publishing.json  ISBN, publisher, BISAC, trim, cover
.ncw/codex.json     characters, locations, lore
chapters/bab-01.md
bible/              timeline, glossary, plot threads, voice, characters, world
assets/epub.css
allowlist.txt
```

## What the checks do

The voice check reads the Voice Card and verifies rhythm, banned words, point of view, and mechanics. The fact check reads the glossary and timeline, flags forbidden variants, and reports amounts missing from the bible. The KBBI/EYD check uses a bundled wordlist; non-standard words fail in narration and only produce notes in dialogue.

## Language

The tool and its documentation are Indonesian-first. The skill description is in English so agents can discover it. The KBBI/EYD references are in Indonesian.

## Docs

- `docs/install.md`
- `docs/commands.md`
- `docs/publishing.md`
- `docs/troubleshooting.md`
- `docs/architecture.md`
- `docs/riset.md`
- `docs/detect.md`
- `CONTRIBUTING.md`
- `ATTRIBUTION.md`

## License

MIT.
