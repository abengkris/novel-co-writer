# Pitching Package

For a novel that will be sent to an agent or a traditional publisher. Not for
self-publishing.

```bash
novel pitch
```

Produces `output/pitch.md` containing:

1. Logline.
2. Blurb.
3. One-page synopsis.
4. Query letter skeleton.
5. Book data: BISAC, keywords, word count, bio.
6. Pre-send checklist.

## Where the content comes from

The tool reads the project files when they exist. When they do not, that section is
filled with a placeholder.

| Section | File | Key in the project file |
|---|---|---|
| Logline | `bible/logline.md` | `logline` |
| Blurb | `bible/blurb.md` | `blurb` |
| Synopsis | `bible/synopsis.md` | `synopsis` |

The keys live in `.ncw/project.json` (legacy projects: `novel.json` in the root).
They are optional. Fill the file without an H1 title; the paragraphs are enough. The
tool does not invent agent names or comp titles, and does not write the synopsis for
you.

## Logline

25–30 words. One sentence that carries:

- The main character.
- The want.
- The obstacle.
- The stakes.

Avoid proper names when they are not needed. Write it like a spoken recommendation,
not a synopsis.

## Blurb

150–200 words. Take it from `bible/blurb.md` or the file the `blurb` key points at. Do
not leak the ending. End with a question or a choice that makes the reader want to know.

## Synopsis

500–700 words. Name the ending. A synopsis for an agent differs from a blurb: the agent
wants the whole arc, including how the conflict ends.

A safe order:

1. Character and starting situation.
2. Trigger.
3. Turning point.
4. Crisis.
5. Choice.
6. Ending.

## Query Letter

250–350 words. Structure:

1. **Personal greeting.** The agent's name and why you chose them. One specific sentence.
2. **Hook.** Title, genre, word count, and the premise in two to three sentences.
3. **Character and conflict.** What is wanted, what blocks it, what is at stake.
4. **Bio.** Relevant to the book. Not a life story.
5. **Close.** Thanks and contact information.

Do not send the same query without personalising it. Do not cite comp titles you have
not read.

## AI Disclosure

Many agents and publishers have their own policy on AI help. Fill the `AI disclosure`
section to match their policy. Do not claim the manuscript was written entirely by a
human when AI helped.

## Comp Titles

Cite two or three books published in the last 3–5 years, in the same category, and
explain in one sentence why each is relevant. Do not use a book that is too big or too
similar.

## Before sending

- [ ] The agent's name and the reason are specific.
- [ ] Logline is 25–30 words.
- [ ] Blurb does not leak the ending.
- [ ] Synopsis is 500–700 words and names the ending.
- [ ] Query letter is under 350 words.
- [ ] Comp titles are relevant and published in the last 3–5 years.
- [ ] Bio is short.
- [ ] AI disclosure matches the policy.

## Attribution

The query letter and synopsis structure is inspired by `book-writer-skill` (MIT),
adapted for this project.