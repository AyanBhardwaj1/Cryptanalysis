"""Build data/length_baselines.json: word-length distributions (in runes) per public-domain text.

Usage: python scripts/build_length_baselines.py CORPUS_DIR

CORPUS_DIR is the NLTK Gutenberg sample (see data/README.md). Each text's words are
transliterated with LP spelling rules (TH, NG, EA... are one rune), so lengths are comparable
with the Liber Primus word lengths.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np

from lplab.fillerfit import BASELINE_PATH, MAX_LEN
from lplab.gematria import latin_to_indices


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus_dir", type=Path)
    args = ap.parse_args()
    out: dict[str, list[float]] = {}
    for f in sorted(args.corpus_dir.glob("*.txt")):
        text = f.read_text(encoding="utf-8", errors="ignore")
        lens = [latin_to_indices(w).size for w in re.findall(r"[A-Za-z]+", text)]
        counts = np.bincount(np.clip(lens, 0, MAX_LEN - 1), minlength=MAX_LEN).astype(float)
        counts[0] = 0.0
        out[f.stem] = [round(float(x), 8) for x in counts / counts.sum()]
        print(f"{f.stem}: {len(lens)} words")
    BASELINE_PATH.write_text(json.dumps(out, indent=0, sort_keys=True), encoding="utf-8")
    print(f"saved {BASELINE_PATH}")


if __name__ == "__main__":
    main()
