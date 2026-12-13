# Cold Read

The writer knows what a scene *means*. A new reader does not. A cold read gives one
chapter to a reader who knows no outline, bible, or plan, then asks what actually
arrived.

The concept is adapted from `book-writer-skill` (MIT).

## Command

```bash
novel cold-read 13
```

Writes `output/cold-reads/bab-13.md` with the chapter text and eight questions.
Give that file to a fresh agent or a human reader.

The generated file is still Indonesian: `cmd_cold_read` writes it directly instead
of going through the message catalog. The questions below are its translation; the
wording in the file differs.

## Rules

- Do not give an outline, timeline, bible, or the writer's opinion.
- For a later chapter, a short spoiler-free summary may go above the text.
- The reader reads once, in order.
- Do not ask the reader to rewrite or fix. Ask for reactions, not solutions.
- Keep the result in `output/cold-reads/bab-13-hasil.md` or a separate document.

## Questions

1. **Hook.** Where did you start to care? Quote the line.
2. **Bored.** Where did your attention leave? Quote the line.
3. **Confused.** Where were you unsure who, where, when, or why?
4. **Feeling.** What did you feel, and where? Which part felt told rather than lived?
5. **Belief.** Where did a character or event stop feeling real?
6. **Voice.** If the names and dialogue tags were removed, could you tell who speaks?
7. **Familiar.** Which line felt like something you have read often?
8. **Continue.** Do you want to read the next chapter? Which question pulls you?

## Reading the result

- Notes that appear from two readers, or that match a `check` finding, come first.
- A reader's reaction is evidence, not an instruction. The writer's intent still decides.
- A clean `check` does not mean the chapter works. A cold read tests what a script cannot count.

## Limits

This does not replace a human beta reader. A fresh agent still carries the model's bias.
Use it as an extra signal, not a verdict.