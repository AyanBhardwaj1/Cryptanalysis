# Progress

## Done
- Core lab: gematria, corpus, unified cipher engine, interrupter detection, rune-space
  quadgrams + vocabulary, C kernel with numba fallback, stats, hypothesis registry, SQLite
  store, parallel runner, CLI. `lplab verify` reproduces 9/9 solved sections blind.
- Claude orchestration: Opus planner with schema-validated JSON plans, Haiku keyword and judge
  workers, cost ledger + budget cap, heuristic planner for offline runs, breakthrough file.
- Deep research (reports/, research_notes/): doublet deficit is the key constraint; community
  ledgers have exhausted plain additive families.
- Research-driven additions: mechanism screen (`lplab screen`), `skip_rule` family with an
  LM-guided decoder (exact recovery on planted keys at q=1.0 and 0.81), ciphertext transforms,
  interrupter skip penalty, line-wrap-aware word bounds, one-rune A/I rule, HTML report.
- Project skills: `run-experiment`, `add-cipher-family` (each with an eval case).
- Independent review (0 critical / 3 high / 4 medium / 1 low) all fixed with regression
  tests: thread-safe store, per-run breakthrough, compute caps on every family, LLM budget
  checked per call, stale pending rows re-run, duplicate plans fall back, autokey+affine.
- Ruled out: every number-sequence keystream (primes, totient primes, naturals, totient
  naturals, Fibonacci, squares, triangular; both signs; offsets 0-10; 58 affine maps) under
  the skip-if-same rule, on all 9 unsolved sections. Best combined 0.087 (noise < 0.45).
- Filler/null-rune decoder (`lplab.nulls`, family `null_insert`): beam search that decides
  which runes are inserted fillers. Positive controls: planted fillers recovered (99.9%
  plaintext, ~99% filler mask) across signs/affines; wrong keys flag <10%; 0.4 fillers/word
  reproduces the two-rune-word deficit; fillers alone don't lower doublets.
- Ruled out: lore keywords (184) and number sequences (7 x offsets 0-10) as plain Vigenere
  keys with inserted fillers, both signs, all 9 sections. Best combined 0.130 (noise).

## Next
- Run `lplab orchestrate --planner claude` with an API key and a budget; nothing has been run
  against the live API yet (no key in the build session).
- Run the skill eval cases (`claude plugin eval .` from each skill dir) and review.
- Combine fillers with the skip-if-same rule in one decoder (each explains one anomaly; only
  together could they explain both) and sweep LP running keys through it.
- Why ~19% of doublets survive: test triggers for the skip rule (Latin-letter comparison,
  lag-2 comparison, gated by interrupters).
- Key-reuse test at the repeated 6-gram D-J-U-B-E-I.
- Word-separator-aware (30-symbol) n-gram model; simulated annealing for running keys.
- Diff `data/pages` against rtkd/iddqd master transcription (erratum BELEIUE -> BELIEUE).

## Log
- [2026-11-10] Omega setup added (CLAUDE.md, docs, builder/reviewer agents, reflect skill).
- [2026-11-10] Built lplab core + Claude orchestrator; deep research; skip-rule family,
  mechanism screen, scoring fixes, report, project skills, review fixes. Experiments: heuristic
  smoke runs (best ~0.07) and the skip-rule x sequence sweep (best 0.087): all noise.
- [2026-12-14] Filler/null-rune decoder + `null_insert` family (181 tests). Sweep of 252
  keyword/sequence hypotheses with fillers on all sections: best 0.130, noise.
