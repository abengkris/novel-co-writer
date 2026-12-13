# AI Detection (Pangram)

**An experiment, not a main feature.** A score for Indonesian prose means nothing
as a verdict because Pangram does not support Indonesian yet. This command is not
on the feature list for sale; read the result as an experiment and do not use it to
accuse or defend a manuscript.

A tool for measuring how much a text reads as AI writing. The result is an editorial
signal, not a verdict, and not a tool for fooling detectors.

## At a glance

| Route | How | Note |
|---|---|---|
| REST API | `novel.py detect` | Needs `PANGRAM_API_KEY`, spends credit |
| Python SDK | `pip install pangram-sdk` | For your own integration |
| Official MCP | `https://www.pangram.com/mcp` | OAuth, no API key in chat |

Indonesian is **not** in the list of languages Pangram supports. The command prints a
warning when the project `language` is unsupported, then asks for confirmation before
spending credit. For scripts, add `--eksperimen`.

Trust boundary: `detect` sends the chapter text **whole** to Pangram. Do not detect a
manuscript that may not leave this machine. `PANGRAM_BASE_URL` points the request at
another host (the tests use it for a mock); the API key goes to that host too, so never
point it at a host you do not trust.

## Cost and free limits

There is no general free API tier. The API and the MCP both spend paid credit.

| Route | Cost | API credit |
|---|---|---|
| Text API | $0.05 per 100 words | Buy a $5 minimum |
| Bulk API | 20% cheaper | |
| Official MCP | Same as the API | Uses the same balance |
| Individual $20/month | 7-day trial | Not included during the trial; $10/month after |
| Professional $65/month | | $200/month |
| Academic research | Free | Apply, noncommercial |

Notes:

- The official pricing page no longer shows a free 2,000-words-per-day plan. Some old
  help pages still mention it. Do not count on it.
- API credit is separate from dashboard scan credit.
- The Individual trial can be used for manual scans on the web, without the API. Cancel
  before the $20 charge.
- Prices and credit rules can change. Check the pricing page before buying.

### Options for development

1. **Buy $5 of API credit.** Enough for about 10,000 words single, or 12,500 words bulk.
2. **7-day Individual trial.** Manual scans through the dashboard, without API credit.
3. **Academic research credit.** For a noncommercial project with an institution.
4. **Wait.** `--estimate` and `--balance` are free and spend no credit.

### Cost for this novel

| Scope | Unit | Cost |
|---|---:|---:|
| Chapter 1 | 21 | about $1.05 |
| 5 chapters | about 90 | about $4.50 |
| 18 chapters, single | 321 | about $16.05 |
| 18 chapters, bulk | 321 | about **$12.84** |

With $5, about 5 chapters at most. For the whole novel, budget about $15.

## Setting up the API key

1. Sign up at <https://www.pangram.com/signup>.
2. Open <https://www.pangram.com/apikey>.
3. Create a key, then:

```bash
export PANGRAM_API_KEY=...
```

Do not put the key in `.ncw/project.json` (legacy: `novel.json` in the root), the repo,
or any file that gets committed.

If the agent's shell does not see the key, store it in one of these places:

```bash
# project
printf 'PANGRAM_API_KEY=...\n' > .env

# global
mkdir -p ~/.config/novel-co-writer
printf 'PANGRAM_API_KEY=...\n' > ~/.config/novel-co-writer/env
chmod 600 ~/.config/novel-co-writer/env
```

Or point at your own file:

```bash
novel detect --chapter 1 --key-file /path/ke/key
```

## Command

```bash
novel detect --chapter 13
novel detect --all --estimate
novel detect --all
novel detect --file draft.md
novel detect --text "Teks pendek."
novel detect --models
```

| Option | Function |
|---|---|
| `--chapter N` | One chapter |
| `--all` | Every chapter through the Bulk API |
| `--file` | A text file |
| `--text` | Text directly |
| `--estimate` | Count units and cost, without calling the API |
| `--key-file` | A file holding the API key |
| `--models` | List the models available to the key |
| `--balance` | Show the API credit balance |
| `--single` | Force one task per text, even when there is more than one |
| `--dashboard-link` | Include the public dashboard link |
| `--json` | Print the raw result |
| `--top N` | How many AI windows to show |
| `--timeout` | Wait limit in seconds |
| `--out` | Folder for the JSON result, default `output/deteksi` |
| `--eksperimen` | Send without confirmation (required for non-interactive scripts) |

The raw result is saved under a timestamped name, for example
`output/deteksi/20261128-185334.json`.

## Reading the result

```
bab-13: Mixed | AI 42% | assisted 18% | human 40%
   AI-Generated (0.91): potongan kalimat yang paling kuat...
```

The second line is real output: the text after the score is the excerpt Pangram returns
("the strongest sentence fragment..."), so it stays as the service sent it.

| Field | Meaning |
|---|---|
| `prediction_short` | `AI`, `Human`, or `Mixed` |
| `fraction_ai` | Share of the text judged AI-generated |
| `fraction_ai_assisted` | Share judged AI-edited |
| `fraction_human` | Share judged human-written |
| `windows` | Text windows with a label and a confidence |

Show only windows whose `confidence` is `High`. A `Low` window changes easily and is no
basis for a decision.

## Limits

- Detectors are probabilistic. False positives happen.
- The text goes to the Pangram server. Do not send a manuscript that may not leave yet.
- The result does not prove who wrote the text.
- Do not use the result to insert typos, invisible characters, or paraphrases meant to
  fool the detector. That is not fixing the manuscript.

## Official MCP

Pangram provides a hosted MCP:

```
https://www.pangram.com/mcp
```

- OAuth, no API key in the client.
- Tools: `check_for_ai`, `check_for_similarity`, `list_models`.
- Usage is charged to the API credit balance.
- Add it as a remote MCP server in an agent that supports MCP, then follow the OAuth flow
  in the browser.

The MCP fits when you want an agent to call Pangram directly without the CLI.
`novel.py detect` fits when you want saved results that can be compared across versions
and used in a build pipeline.

## API versus MCP versus SDK

| Need | Choice |
|---|---|
| Check one chapter from the terminal | `novel.py detect` |
| Check every chapter at once | `novel.py detect --all` |
| An agent calling without a key | Official MCP |
| Your own Python integration | `pangram-sdk` |
| Saved, auditable results | `novel.py detect` |

## References

- Documentation: <https://docs.pangram.com/>
- API: <https://docs.pangram.com/api-reference/ai-detection>
- Bulk: <https://docs.pangram.com/api-reference/bulk-api>
- SDK: <https://docs.pangram.com/sdk/python>
- MCP: <https://www.pangram.com/solutions/mcp>