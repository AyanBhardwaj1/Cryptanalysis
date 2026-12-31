# Data

- `pages/*.txt`: Liber Primus rune transcription by relikd, from
  https://github.com/relikd/LiberPrayground (`pages/`). `solved_*.txt` hold the published
  plaintext (in runes) of the solved sections. Separators: `•` space, `⁘` period, `⁚` comma,
  `⁖` semicolon, `⁜` chapter mark. The upstream repository has no license file; the LP itself
  is Cicada 3301's public puzzle text. Credit to relikd for the careful transcription.
- `ngrams.npz`: rune-space unigram/bigram/quadgram log10 tables.
- `vocab.txt.gz`: rune-spelled English vocabulary with counts.
- `length_baselines.json`: word-length distribution (in runes) of each Gutenberg sample text,
  used by `lplab fit-fillers --baseline/--compare`. Built by
  `python scripts/build_length_baselines.py gutenberg/` (same corpus as below; Project
  Gutenberg headers are not stripped, which shifts each distribution very slightly).

Both generated files come from `scripts/build_ngrams.py` run over the NLTK Gutenberg sample
(public-domain texts: KJV Bible, Milton, Blake, Whitman, Melville, Austen, Shakespeare, ...)
plus the solved LP plaintext:

    curl -LO https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/corpora/gutenberg.zip
    unzip gutenberg.zip && python scripts/build_ngrams.py gutenberg/

## Running-key texts (`lplab keytexts`, built into `data/keytexts/`, gitignored)

- `bible-kjv`, `blake-poems`, `milton-paradise`, `whitman-leaves`: from the NLTK Gutenberg
  sample above. `lplab keytexts build --corpus gutenberg/`
- `self-reliance`: Ralph Waldo Emerson, "Self-Reliance" (1841, public domain), from Project
  Gutenberg eBook #2944 "Essays — First Series",
  https://www.gutenberg.org/cache/epub/2944/pg2944.txt
  (sha256 5d9d28c12da8bd9aaf3043e9a2d08fbd46116efd5a3736490a393599aef6d278 as fetched
  2026-12-31). The key text is exactly `keytexts.prepare_self_reliance(raw)`: the essay from
  its last "SELF-RELIANCE" heading (so the epigraphs are excluded) to "COMPENSATION", without
  the trailing "III." numeral. It starts "I read the other day" and ends "the triumph of
  principles." Save that as `self-reliance.txt` in a folder and run
  `lplab keytexts build --corpus <folder>`.
