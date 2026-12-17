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
- Combined model: a *strict* skip-if-same keystream with ~0.4 fillers/word inserted after
  encryption matches both page statistics at once (0.58-0.75% doublets vs 0.66%; 16-18%
  two-rune words vs 15.5%); the fillers re-create the surviving doublets. Decoder:
  `null_insert` with `skip_rule=true` (exact recovery on planted text; fillers-only reads 15%).
- Ruled out under the combined model: number sequences (7 x offsets 0-10), 184 lore keywords,
  and all 9 solved LP texts as running keys (offsets 0-150), both signs, all sections:
  414 hypotheses, best combined 0.142 (noise).
- `lplab fit-fillers` (`lplab.fillerfit`): falsification test of the lead hypothesis. Fits the
  filler rate per section from word lengths alone (per-word Poisson or per-gap Bernoulli) and
  predicts each section's doublet rate. Result: per section the predictions mostly hold
  (per-gap: p8-14 p=0.04 and p40-53 p=0.06 uncorrected, none after correcting for 9 tests),
  but pooled, the filler rate needed for the word lengths over-predicts doublets (per-gap:
  0.92% vs 0.66% observed, p=0.001; per-word: 0.81%, p=0.07). The formula under-predicts
  slightly vs simulation, so the true overshoot is if anything larger. No simple filler model
  fits the full word-length histogram (long words of 7-12 runes are over-represented). The
  model only matches the pooled doublets if fillers equal a neighbour 1 in 42 (per-gap) or
  1 in 36 (per-word) instead of 1 in 29 (`lplab fit-fillers` prints this; point estimates).

## Next
- Run `lplab orchestrate --planner claude` with an API key and a budget; nothing has been run
  against the live API yet (no key in the build session).
- Run the skill eval cases (`claude plugin eval .` from each skill dir) and review.
- Combined model with longer running keys: the unsolved pages' own ciphertext and outside
  texts named by Cicada (e.g. Self-Reliance, Liber AL) need adding to the corpus first.
- Refine the filler model: fillers that avoid repeating a neighbour, or drawn from a
  non-uniform rune distribution (test: filler-candidate runes' frequencies); check whether
  the long-word excess points at compound words / no-space joins instead of fillers.
- Baseline word lengths from text closer to LP style (KJV-only, Blake, Emerson) before
  concluding the word-length shape rejects fillers.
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
- [2026-12-15] Combined skip-if-same + filler decoder; one model matches both anomalies.
  Review fixes (plain-path dedup, post-skip doublets). 414-hypothesis sweep: best 0.142, noise.
- [2026-12-16] Filler-hypothesis falsification test (`lplab fit-fillers`): consistent per
  section, but pooled the word-length-implied filler rate over-predicts doublets (p=0.001
  per-gap, 0.07 per-word). Lead hypothesis weakened; needs non-uniform fillers to survive.
