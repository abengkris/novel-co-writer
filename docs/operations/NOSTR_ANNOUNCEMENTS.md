# Nostr announcement ledger

Every public announcement for this repository is recorded here before it is
considered done. Announcements are English only, link to verifiable GitHub
evidence, and are published with `nostr-post "<text>"` (local signer at
`127.0.0.1:9191`). The command takes the text as its only argument — it does
**not** parse flags, so `nostr-post --help` publishes the literal string
`--help`.

| # | Event type | GitHub identifier | Published (UTC) | Nostr event id | Status |
|---|---|---|---|---|---|
| 0 | accidental probe | `--help` literal | 2026-12-21T00:59Z | `5ad7b89948f2c79ad56c0c6b65ed7814ad8d482f25d353e2a42b42c5cb320b8b` | Published (accidental, no deletion route on the signer) |
| 1 | Phase 0 milestone | PR #2 `bfbde0e`…`31ab1a9` | — | — | Pending |
| 2 | Phase 1 milestone | PR #3, #4, #5, #6, #7 | — | — | Pending |
| 3 | Phase 2 evaluation foundation | PR #8, #9, #10 | — | — | Pending |

## Rules

- One announcement per push/PR/merge/release event; consolidated text for a
  batch of commits in the same push.
- Never announce before the GitHub operation is verified (merge confirmed, CI
  green, release page exists).
- Before publishing, check this table for the same GitHub identifier.
- A failed or uncertain publish is recorded as `Failed` / `Pending` with the
  reason; never mark it published without an event id.
- No secrets, keys, private manuscript text, or unverified claims in the text.
