# Research Ledger

The research ledger is a small record of things that have to be right in the real
world. It is not a search engine and not an automatic fact-checker. It is a place to
keep questions, answers, sources, and confidence levels.

## When to use it

- Historical fiction.
- Procedural work: medical, legal, police.
- A setting outside Indonesia.
- Characters from a culture that is not the writer's own.
- Technical detail that is easy to get wrong: sailing, aviation, electricity, medicine.

For contemporary fiction in a setting the writer knows, it is often unnecessary.

## Structure

```
bible/riset/
  _template.md
  igd-kelas-dua.md
  harga-laundry-2026.md
  bab-13.md
```

- `_template.md` is an example format.
- One file per topic for ledger entries.
- `bab-NN.md` is a question brief for one chapter, created by `novel riset N`.

## Entry format

```markdown
# IGD Kelas Dua

- Pertanyaan: Apa saja fasilitas dan prosedur IGD kelas dua di RSUD?
- Jawaban: ...
- Sumber: https://... atau wawancara ...
- Tanggal akses: 2026-11-28
- Keyakinan: sedang
- Dipakai di: Bab 13, Bab 14
- Status: perlu cek

## Catatan

- ...
```

The field labels above are the contract the parser reads (`Status`, `Dipakai di`,
`Sumber`, `Keyakinan`); keep them as written even in an English project.

Status:

| Status | Meaning |
|---|---|
| `terverifikasi` | There is a source that can be checked |
| `perlu cek` | Not sure yet, needs verification |
| `asumsi` | Deliberately invented for fiction, never claim it as fact |

## Command

```bash
novel riset 13      # create a question brief for chapter 13
novel riset         # ledger summary
```

`novel check` adds a note, not a failure, for:

- Entries with status `perlu cek`.
- `terverifikasi` entries without a source.
- Entries without a status.

`novel report` shows the status counts and the list that needs checking.

## Rules

- Do not invent a source. When there is none yet, write `asumsi`.
- Record the access date. The web changes.
- Do not copy long copyrighted quotes. Summarise.
- Keep real-world fact separate from novel canon. Canon stays in the glossary and the
  timeline.
- Verification is still a human job.