# Audit: manuscript validation measures the wrong thing

> A findings document for Phase 1 (`docs/roadmap.md`, items 1.1 and 1.4). The numbers
> below come from the 2.30.0 code and from `examples/demo-novel`, not from estimates.
> The measurement commands are included so they can be repeated.

The function names below are the ones those lines had in 2.30.0, kept next to the frozen
line numbers. The current names are: `cmd_voice` → `check_style`, `TAG_KAPITAL` →
`CAPITAL_TAG`, `pisah_teks` → `split_text` (the old name survives as an alias),
`periksa_berkas` → `check_file`. `narasi()`, `kalimat()`, `DI_LEKAT`, and `EYD_LEKAT`
keep their names.

## Summary

`cmd_voice` (`novel.py:412-487`) labels sentence-rhythm statistics, em dashes,
parentheses, capitalised dialogue tags, and the word "saya" in narration as "failed".
All of those labels also blocked `promote` (`novel.py:1845`). Yet:

- None of those labels separates good prose from bad.
- Some of the rules are **wrong** for cases common in Indonesia.
- The thresholds use statistics a normal writer **cannot reach**.

## Evidence 1: rhythm statistics block deliberate rhythm

Default thresholds: mean 8.5 to 13.5 words per sentence, stdev at least 5.0
(`publishing.py:254-261`).

| Text | Mean | Stdev | Pass? |
|---|---|---|---|
| `examples/demo-novel/chapters/bab-01.md` (narration) | 10.1 | 5.6 | yes, barely |

A stdev of 5.6 is only slightly above the 5.0 limit. An action scene with a short,
uniform cadence, which a writer would reasonably aim for, falls below it. A machine draft
with random sentence lengths passes easily. The number measures **variation**, not
quality, and uniform variation is legitimate.

The measurement is also fragile: `narasi()` (`novel.py:102-105`) only strips straight
`"…"` and curly `“…”` quotes. The word splitter `kalimat()` (`novel.py:111-117`) splits
on a space after an end mark. One unmatched quote or one unknown dialogue format shifts
the mean, the stdev, and the percentages without a single message.

## Evidence 2: capitalised dialogue tags

`TAG_KAPITAL` (`novel.py:72-74`) flags a closing quote followed by a capitalised word:
`Jawab`, `Ucap`, `Kata`, `Tanya`, `Sahut`, `Bisik`, `Teriak`, `Ujarnya`, `Jawabnya`,
`Tanyanya`.

That pattern holds when the dialogue tag starts lowercase after a **comma** inside the
quote (`"Saya pulang," kata ibumu.`). But when the sentence inside the quote already ended
with a question mark, exclamation mark, or ellipsis, that tag **starts a new sentence**
and its capital is correct:

```
"Kamu kembali?" Tanya ibumu kemarin.
```

A pattern that reads only the quote mark keeps treating this line as an error, and
`promote` rejects it. A writer who follows the rule is punished. The fix: check the
character before the closing quote. If it is `.`, `?`, `!`, or `…`, the capital on the tag
is correct.

Please test it that way, because this is grammar, not just style.

## Evidence 3: "saya" in narration

`novel.py:447-449` rejects `\bsaya\b` in narration. That word is legitimate in a diary,
a letter, a song, a spell, a sign, or text inside the story that does not use quote
marks. The text splitter is narrow too: `pisah_teks` (`novel.py:503-511`) only recognises
straight and curly double quotes, so dialogue with single quotes
(`'Aku pulang,' katanya.`) counts as narration. Together they produce false errors on a
clean manuscript.

## Evidence 4: em dash and parentheses

Both are legitimate in Indonesian prose and in translation. Banning them as "failed"
forces the writer to choose between style and the tool. As advice, both are useful. As a
gate, both only teach `--force`.

## Evidence 5: the spelling list is hand-written, and wrong in both directions

The list in force: `DI_LEKAT` and `EYD_LEKAT` (`novel.py:58-70`), merged with
`data/kbbi-wordlist.json`, 32 entries. A hand-written blacklist always produces two kinds
of error at once:

1. **Leaks**: a wrong word that is not listed, for example a rare variant.
2. **Hurts**: a correct word that is listed, for example `kantung` (valid for a cloth bag)
   is in `EYD_LEKAT`.

The long-term fix is in F7 (`data/lexicon/<lang>.json`). For now the tool must call itself
a **short list of common typos**, not an EYD checker, and the documentation has to stop
promising coverage.

## Evidence 6: the default voice card is not self-sufficient

`templates/bible/voice-penulis.md` asks the writer to fill in "Kata per kalimat: [angka]"
and "Stdev: [angka]" (words per sentence, stdev) themselves. The writer does not know a
reasonable number, and there is only one example project to compare against. Together with
thresholds that use the same statistics, the writer has no way to decide whether they are
writing "well" by this tool's measure.

## Conclusion and requested changes

1. `cmd_voice` returns advice and errors separately. `periksa_berkas` carries only errors
   into `masalah`. Em dashes, parentheses, capitals, and "saya" in narration move to
   advice.
2. `TAG_KAPITAL` is fixed: a capital after a question mark, exclamation mark, or ellipsis
   is correct.
3. `pisah_teks` recognises single quotes.
4. Rhythm statistics are still computed and shown as a note, not a gate.
5. The documentation calls the spelling list "common typos".

These changes are part of F1.1 and F1.4 in `docs/roadmap.md`.