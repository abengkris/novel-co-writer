<p align="center">
  <img src="docs/assets/ncw-logo.svg" width="96" height="96" alt="Novel Co-Writer">
</p>

# Novel Co-Writer

A toolkit for writing a novel consistently: a split story bible, automatic voice and fact checks, rewrite kits, and export to Markdown, DOCX, and EPUB.

## Requirements

- Python 3.9+
- `pandoc`
- Optional: `epubcheck` and Java for EPUB validation
- Optional: xelatex, lualatex, or tectonic for print PDF

## Install

```bash
curl -fsSL https://novelcowriter.com/get.sh | sh
```

The installer prints one `export PATH="…"` line when its bin directory is not on
your PATH yet; add it to `~/.profile` or `~/.zshrc`, open a new shell, then run
`novel --version`.

That URL is a redirect to `get.sh` in this repository, so the script you run is the
one in git — read it without piping if you prefer:
`curl -fsSL https://novelcowriter.com/get.sh`.

That installs the `novel` and `novel-web` commands for the current user: pipx when
it is available, otherwise a private virtual environment under `~/.local`. No sudo,
no changes to the system Python. `--version`, `--prefix`, `--sync`, `--dry-run` are documented in
`curl -fsSL https://novelcowriter.com/get.sh | sh -s -- --help`.

To also install the skill bundle for an agent (OpenCode, Claude Code, Hermes), keep
using `./install.sh <skills-dir>` from a checkout — see below.

### MCP Market and the skill folder

The repo root is the source project. The importable skill package lives in:

```text
skills/novel-co-writer/
```

Import it over GitHub with:

```text
https://github.com/abengkris/novel-co-writer/tree/main/skills/novel-co-writer
```

The same package is mirrored at `.claude/skills/novel-co-writer/` for Claude Code. Both are generated from the repo root by `scripts/sync_skill.py`.

The skill folder has `SKILL.md` at its root. Do not point an import at the repo root.

`chapters/`, `bible/`, `assets/`, `output/`, and `scenes/` are **novel-project** folders created by `novel init`. They are not part of the skill package, except as templates in `templates/` and examples in `examples/`.

### Install into an agent

| Agent | Command |
|---|---|
| OpenCode | `./install.sh ~/.config/opencode/skills` |
| Claude Code | `./install.sh ~/.claude/skills` |
| Hermes | `./install.sh ~/.hermes/skills/creative` |
| Other agents | copy `skills/novel-co-writer/` into your skills directory |

`SKILL.md` follows the Agent Skills format, not a Claude-only one. The package contents are the same for every agent.

#### Install through the Hermes Skills Hub

```bash
hermes skills install abengkris/novel-co-writer/skills/novel-co-writer
```

Use that three-part GitHub identifier, not a raw `SKILL.md` URL: the URL path only fetches `SKILL.md` plus the `references/`, `templates/`, `scripts/`, and `assets/` files it links to, while this package also needs `novel.py`, `data/`, and `docs/` beside `SKILL.md`. The GitHub identifier downloads the whole skill directory, so the CLI comes with it.

Or clone straight into a skills directory:

```bash
git clone <url> ~/.config/opencode/skills/novel-co-writer
```

### Install with pipx (recommended for the command)

```bash
pipx install novel-co-writer
novel --version
```

pipx gives the CLI its own virtual environment and links `novel` and `novel-web`
onto your PATH. Nothing in the system Python is touched, which is why this is the
shortest path on Debian, Ubuntu, and any Python 3.12+ install.

Sync needs AES-GCM; ask for the extra in the same command:

```bash
pipx install "novel-co-writer[sync]"
```

### Install into a virtual environment

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install novel-co-writer          # from PyPI
pip install -e .                     # from a checkout: modules follow the repo
novel --help
```

`pip install` into the system Python fails with
`error: externally-managed-environment` on Debian/Ubuntu and on Python 3.12+
(PEP 668). Use pipx or a venv; `--break-system-packages` can break the OS Python
and is not needed for anything here.

If the newest version is not on PyPI yet, install straight from a Git tag:

```bash
pipx install "git+https://github.com/abengkris/novel-co-writer.git@v2.42.0"
```

`./install.sh` and running `novel.py` directly remain the primary paths. A pip or
pipx install is how you get the `novel` command anywhere.

## Quick start

```bash
novel init ./my-novel --title "Title" --author "Name" --lang en
cd my-novel
novel doctor
```

From a checkout without installing, replace `novel` with
`python3 /path/to/novel-co-writer/novel.py --dir .`. The code is not copied into
the project; `init --vendored` selects a standalone project.

Fill in `bible/`, write `chapters/bab-01.md`, then:

```bash
novel check
novel build
```

Output lands in `output/`.

## Web UI

The Web UI is an app bundle: it is not part of the skill package, and is installed from the repo or pip.

```bash
python3 webui.py --dir ./buku --port 8080
# open http://127.0.0.1:8080/
```

It runs locally from the repo or pip: it reads chapters, edits the files it is
allowed to (with an `if_match` check and version history), runs heavy commands as
**background jobs** you can watch and cancel (including the optional `write`), and
runs `check`. When bound outside `127.0.0.1`, the server requires a Bearer token
(at least 16 characters). Endpoints, tokens, jobs, and limits are in
`docs/webui/serve.md`; exposing it safely (TLS/reverse proxy, systemd) in
`docs/webui/deploy.md`; the full plan in `docs/webui/roadmap.md`.

## Commands

| Command | Purpose |
|---|---|
| `init` | Create a project from templates |
| `doctor` | Check pandoc, config, bible, cover, epubcheck |
| `check` | Voice, fact, and KBBI/EYD checks; style notes are separate |
| `build` | Produce Markdown, DOCX, EPUB |
| `compare` | Compare two chapter versions |
| `kit` | Scaffold a rewrite kit |
| `snapshot` | Back up and restore chapters and bible |
| `cold-read` | Prepare a blind reader copy |
| `review` | Chapter review checklist |
| `cards` | Scene cards and pre-draft planning |
| `outline` | Chapter and book outlines from cards |
| `pacing` | Book-level pacing blueprint |
| `context` | Context pack for writing one chapter |
| `pitch` | Logline, blurb, synopsis, query |
| `package` | Generate front and back matter (`--force` to overwrite) |
| `report` | Manuscript report |
| `tui` | Project screen and command menu (`--plain` prints it as text) |
| `validate` | Validate EPUB with epubcheck |
| `pdf` | Print PDF with trim and margins |
| `serial` | Per-platform serial packages in `output/serial/<profile>/` (Markdown, HTML, text, PDF; `--force` to overwrite) |
| `promote` | Move a draft into `chapters/` after it is checked |
| `write` | Draft a chapter through an LLM (optional, into `drafts/`) |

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

Code, comments, docstrings, and documentation are English. Terminal messages and
the Web UI stay bilingual (`id`/`en`) and read their text from
`data/messages/{id,en}.json`; `--lang` or `NOVEL_LANG` picks the terminal
language. The KBBI/EYD wordlist and references are Indonesian, because they
describe Indonesian usage.

## Documentation

- `docs/roadmap.md`: product direction from 2.31 to 3.0 and the ready-to-use criteria.
- `docs/install.md`: install in OpenCode, Claude Code, Claude.ai, Hermes, and other agents.
- `docs/commands.md`: reference for every command.
- `docs/cold-read.md`: cold read for a new reader.
- `docs/revision.md`: review checklist, tension map, and snapshots.
- `docs/pitch.md`: logline, synopsis, and query letter.
- `docs/planning.md`: scene cards, tension curve, and pacing blueprint.
- `docs/publishing.md`: `.ncw/publishing.json` fields, cover, ISBN, print.
- `docs/serial.md`: per-platform packages and paste guides for Wattpad, Karyakarsa, WebNovel, RoyalRoad.
- `docs/troubleshooting.md`: pandoc, epubcheck, LaTeX, pip.
- `docs/architecture.md`: file map and how to add a feature.
- `docs/riset.md`: research ledger and source rules.
- `docs/detect.md`: AI detection through the Pangram API and MCP. Experimental only: Indonesian is not supported, so the score is not a verdict.
- `docs/webui/serve.md`: Web UI endpoints, tokens, jobs (timeout/cancel), and limits.
- `docs/webui/deploy.md`: exposing the Web UI safely (TLS/reverse proxy, systemd, tokens).
- `CONTRIBUTING.md`: contribution rules and how to run the unit and smoke tests.
- `ATTRIBUTION.md`: sources for KBBI, EYD, and external tools.

## Principles

- The bible is canon.
- One fact, one place.
- The author decides, the agent does the work.
- No tricks to fool detectors.

MIT licensed.
