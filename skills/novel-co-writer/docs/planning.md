# Scene Cards and Pacing

Three tools for looking at a novel from three distances: one scene, one chapter, then the whole book.

## Plan cards (before writing)

```bash
novel cards 13 --plan
novel cards 13 --plan --adegan 4 --judul "Hujan"
novel cards 13 --plan --force
```

Creates `scenes/bab-13.md` without needing `chapters/bab-13.md`. Default is three cards. `--adegan` accepts 1–12. `--judul` sets the chapter title; without it, the tool uses the manuscript title when there is one, or `[Judul Bab N]`.

Files in `scenes/` are the planning source, not output. They are covered by `snapshot` and are not in `.gitignore`.

Contents of each card:

- POV
- Location and time
- Opening image
- Want
- Conflict
- Outcome
- Reaction
- Story function
- Hook
- Tension
- Word target
- Notes

A short pre-writing checklist closes the file. After the chapter is written, `novel cards N` still works for comparing plan with manuscript.

## Chapter outline

```bash
novel outline 13
novel outline --all
```

Reads `scenes/bab-13.md`, then writes `output/outline/bab-13.md` as a one-page summary.

It contains:

- A summary of scene count, total word target, and tension range.
- A table: POV, location and time, conflict → outcome, function, tension, target.
- Sequential beats, one line per scene.
- Notes that have been filled in.
- Warnings for required columns that are still empty.

`--all` builds outlines for every file in `scenes/`. Card files are not modified; an outline is derived only and can be rebuilt.

Example result:

```text
3 adegan | target 2.400 kata | tension 4 → 8

1. **Sari** di **Laundry, malam** — *Hujan mengetuk atap*. Ingin menutup laundry; tetapi Rangga datang basah; hasil ya, tapi ia membuka pintu. Hook: seragam Rangga menetes di lantai.
```

When the conflict, outcome, or word target column is empty, the outline is still built and flags it under **Peringatan**.

## Whole-book outline

```bash
novel outline --book
```

Merges every `scenes/bab-*.md` into `output/outline/buku.md`.

It contains:

- A summary of chapter count, scenes, total word target, and tension range.
- A chapter map: title, scene count, target, tension, and POV.
- One section per chapter with sequential beats.
- Warnings for chapters without cards, empty required columns, and incomplete word targets.

`--book` stands alone; it is not combined with a chapter number or `--all`. For per-chapter outlines, use `novel outline N` or `novel outline --all`.

## Cards from the manuscript

```bash
novel cards 13
```

Splits `chapters/bab-13.md` on scene breaks (`***`, `* * *`, or `---`) and writes `output/scene-cards/bab-13.md`.

File contents:

- Summary: scene count, words, dialogue, and detected characters.
- A table of the opening and closing of each scene.
- One card per scene with POV, location and time, want, conflict, outcome, reaction, story function, hook, and tension score.

Example:

```bash
novel cards 13
novel cards --all
novel cards 13 --force
```

`--all` builds cards for every chapter. Without `--force`, existing cards are skipped.

Cards do not overwrite an existing file without `--force`, because those files usually already hold notes.

### Filling in a card

For each scene, answer:

| Column | Question |
|---|---|
| POV | Who experiences this scene? |
| Location and time | Where, when, and for how long? |
| Want | What does the character want to achieve in this scene? |
| Conflict | What stands in the way? A person, a force, or themselves? |
| Outcome | Success, failure, "yes, but", or "no, and"? |
| Reaction | How does the character react after that outcome? |
| Story function | Plot, character, theme, or world? Pick one main answer. |
| Hook | What question does this open for the next scene? |
| Tension | 1–10. Does this scene raise or lower the pressure? |

A scene without conflict is usually a summary, not a scene. If the conflict column is empty, consider merging or cutting it.

Detected characters come from titles in `bible/characters/`. The detection is crude: nicknames, honorifics, and characters who are only mentioned are not always caught. Check by hand.

## Pacing blueprint

```bash
novel pacing
```

Produces `output/pacing.md` containing:

1. Total words, median, and chapter length range.
2. A per-chapter table: words, scenes, dialogue, average sentence, and tension score.
3. A bar chart of chapter length.
4. A tension curve.
5. A structure grid based on the percentage position of each chapter.
6. Notes on length and tension anomalies.

### Tension score

Create `bible/tension.md`:

```text
bab-01: 3
bab-02: 4
bab-03: 6
```

Scale 1–10:

| Score | Feel |
|---:|---|
| 1–3 | Calm, a pause, or setup |
| 4–6 | Moderate pressure, the problem starts to bite |
| 7–8 | High, the reader cannot stop |
| 9–10 | Peak, used sparingly |

A healthy curve undulates. Rising without pause exhausts the reader; flat bores them. The tool flags a curve that is too flat, all scores 8+, or three consecutive chapters with the same score.

Scores may be decimal, for example `7.5`. The file is optional; without scores, the curve section only shows how to fill it in.

### Chapter length notes

The tool flags chapters under 65% of the median or over 150% of it. That is not a verdict. A short chapter can be deliberate for pace; a long one can be deliberate for a climax. What matters is that the choice is conscious.

### Structure grid

The grid maps percentage positions to chapters: opening, inciting incident, first threshold, complication, midpoint, low point, dark night, climax, and resolution.

Those positions are only a reference. Slice-of-life, literary, or serial novels can use other shapes. Fill in the "Peran" column yourself and adjust when the reference does not fit.

## Suggested workflow

1. `novel cards N --plan` to create plan cards.
2. Fill in POV, goal, conflict, outcome, and word target.
3. `novel outline N` to merge the cards into one page.
4. `novel outline --book` once several chapters have cards, to see the manuscript map.
5. Write or revise the chapter.
6. `novel cards N` to compare plan with manuscript.
7. `novel pacing` after several chapters to see length and the tension curve.
8. Fill `bible/tension.md` from the scene cards or your own judgement.
9. Repeat after a major revision.

## Attribution

The scene card and pacing blueprint concepts are adapted from `book-writer-skill` (MIT), adjusted for Indonesian-language novels and manuscripts that already exist.