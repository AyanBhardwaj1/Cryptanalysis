# Known issues

Gotchas and their fixes. Read at session start.
Format: `- **Symptom**: cause → fix (YYYY-MM-DD)`
- **Interrupter search finds 13-18 "interrupters" on wrong keys**: greedy search overfits by deleting key steps → per-skip penalty `SKIP_PENALTY=0.25` in `refine_interrupters` (2026-11-10)
- **Greedy interrupter/skip decisions misalign after clustered events**: undecided later branch points default to "no", corrupting the lookahead window → decide jointly over the next few branch points in the window (2026-11-10)
- **mypy rejects `Literal[tuple]` page names and lambdas in comprehensions**: → `Literal[...]` aliases in corpus/ciphers with `get_args`, closure factory functions in hypotheses.py (2026-11-10)
- **Ruff strips `# noqa: BLE001`** (rule not selected): keep the explanation as a normal comment instead (2026-11-10)
- **Research sites blocked from cloud sessions** (uncovering-cicada fandom, web.archive.org, arxiv, cryptool): research relied on GitHub repos; allow those hosts in the environment to go deeper (2026-11-10)
- **`sqlite3.ProgrammingError` from Haiku keyword threads**: store connection was thread-bound → `check_same_thread=False` + one RLock around every access (2026-11-10)
- **A skip-rule sweep over all sequences takes ~11 min on 4 cores**: LM-guided decode ~0.1 s per variant → keep `affine_mode` identity unless the planner has a reason (2026-11-10)
- **A test looping over seeds never varied**: `skiprule.encrypt` with q=1 ignores the RNG, so a fixed key gives the same ciphertext for every seed → vary the key per seed (2026-12-15)
- **Conclusions flipped with the word-length baseline**: the vocabulary baseline differs from LP-style prose → always report `fit-fillers` under `--baseline lp` too, and treat best-of-20 baselines as post hoc (2026-12-23)
- **Ranking by mean quadgram over kept runes rewards declaring fillers**: the decoder picks the worst-reading runes as fillers, so kept runes look better → rank by `nulls.decode_scored`'s objective instead (2026-12-24)
- **A periodic synthetic key text makes positive controls pass on sort ties**: repeated copies give identical scores → use non-repeating text and assert a margin (2026-12-24)
- **An edit silently did not apply after `ruff format` reshaped the line**: assert the old text is present in scripted replacements (`assert old in s`) (2026-12-24)
- **Digraph runes spanned word gaps** ("at home" -> A,TH,O,M,E): `latin_to_indices` ran over whole lines → transliterate each run of letters separately; bump `hypotheses.TRANSLIT_VERSION` whenever rune spelling changes (2026-12-31)
- **Positional match understates a correct decode**: an early dropped/extra rune shifts every later position → judge planted-key controls by the decode's combined score, not position-by-position equality (2026-12-31)
