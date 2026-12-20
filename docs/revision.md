# Review and Snapshot

Two things used before and after revising a chapter. The concept is adapted from
`book-writer-skill` (MIT).

## Snapshot before a revision

```bash
novel snapshot --label sebelum-revisi
```

Saves `chapters/`, `bible/`, `scenes/`, and the project files (`.ncw/project.json`,
`.ncw/codex.json`, `.ncw/publishing.json`; legacy projects: `novel.json` and
`publishing.json` in the root) into `revisions/<timestamp>-<label>/`. Each snapshot is
verified against SHA-256 hashes before it is accepted.

```bash
novel snapshot --list
novel snapshot --restore 20261129-080000-sebelum-revisi --force
```

A restore replaces `chapters/`, `bible/`, `scenes/`, and the project files the
snapshot carries with the snapshot's content (files added after the snapshot are
removed, but they are in the backup). Without `--force`, the command refuses.
Before restoring, the tool makes a backup snapshot labelled `sebelum-restore`.

The restore is staged: the snapshot is copied into a hidden folder under
`revisions/` and verified byte for byte, then each directory is swapped by rename
and each project file is written atomically. If a step fails, the previous
directories and files are put back and the command exits non-zero. The swap is
per directory, not one filesystem transaction: while it runs,
`revisions/.restore-journal.json` records the backup name, and an interrupted run
leaves the marker behind so the next restore refuses until you restore the
`sebelum-restore` backup (or delete the marker) yourself.

## Review checklist

```bash
novel review 13
```

Produces `output/review/bab-13.md` with metrics and checklists. It is not an automatic
judgement; it is a list a human or an agent has to read and answer.

### Structure

- The opening binds within one paragraph.
- The ending closes one beat or opens a loop.
- There is one change: plot, character, theme, or world.
- The stakes are clear.
- The pace is neither rushed nor stalled.

### Prose

- The rhythm varies; not every sentence is short.
- Dialogue sounds different per character.
- Exposition arrives through action.
- Emotions are not explained after they have been shown.
- Read it aloud; no sentence stumbles.

### Continuity

- Dates, days, and ages match the bible.
- Names, objects, and prices are consistent.
- A character does not know what has not happened yet.
- The previous scene is not forgotten.

## Opening chapter

For chapter 1, review adds a dedicated checklist:

- Genre and tone are established on the first page.
- The POV character is clear within three paragraphs.
- One main question is opened.
- World rules are implied, not info-dumped.
- The first line does not start with weather, waking up, or description.
- The first page pulls into the second.
- The character's want or wound is felt, not stated.

## Tension map

Review also prepares a tension map table. Score each scene 1 to 10. A healthy shape
waves, for example 3, 8, 4, 9. Three 8+ scenes in a row are tiring; all 2s are dull.

## Focused pass

After the general checklist, pick one pass:

- **Dialogue:** strip the tags, check whether the voices are still distinguishable.
- **Sensory:** add smell, sound, temperature, and texture where they are missing.
- **Tension:** check whether every scene changes the stakes.
- **Prose:** read aloud, cut sentences that explain, join choppy sentences.

One pass, one problem. Do not mix everything into a single revision.