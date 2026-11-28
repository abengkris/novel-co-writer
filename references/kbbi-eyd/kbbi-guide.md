# KBBI Guide

KBBI (Kamus Besar Bahasa Indonesia) is the official dictionary. It decides if a word exists and what its standard form is. It does NOT decide punctuation or capitalisation in a sentence. That is EYD.

How to use:
1. Check word itself. If not in standard list, suggest standard form.
2. Check meaning. A word can be standard but wrong for context. See meaning-traps.md.
3. Keep proper nouns out. Names, places, brands, invented terms are not KBBI words. Put them in allowlist.

Narration: must use standard words. apotik -> apotek.
Dialogue: may use non-standard if it shows voice. Gue nggak tahu in dialogue is not an error if character speaks that way. Flag as Review, not Must fix.

Wordlist.json contains common errors only. It is not full KBBI. Full KBBI is copyrighted and has no stable free API for offline scripts.
