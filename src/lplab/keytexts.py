"""Long running-key texts screened at natural starting points.

Cicada's solved keys come from meaningful texts, and a running key is most plausibly started at
a natural boundary: a Bible verse, a poem line. Trying every offset of the KJV (~3.4M runes)
with the lead decoder (strict skip-if-same + fillers, :mod:`lplab.nulls`) is too slow, but its
~31k verse starts are not. :func:`screen` decodes a short ciphertext prefix at each anchor with
a small beam and ranks anchors by quadgram fitness; :func:`decode_at` fully decodes the best.

Texts are public domain: the NLTK Gutenberg sample, plus Self-Reliance from Project Gutenberg
#2944 (see data/README.md). They are built into ``data/keytexts/`` (gitignored) with
``lplab keytexts build --corpus <dir>``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import numpy as np
import numpy.typing as npt

from . import nulls
from .ciphers import IDENTITY, Affine, BoolArray
from .gematria import IndexArray, latin_to_indices

KEYTEXT_DIR = Path(__file__).resolve().parents[2] / "data" / "keytexts"
Style = Literal["verses", "lines", "sentences"]
KEYTEXTS: dict[str, Style] = {
    "bible-kjv": "verses",
    "blake-poems": "lines",
    "milton-paradise": "lines",
    "whitman-leaves": "lines",
    "self-reliance": "sentences",  # Emerson 1841; Project Gutenberg #2944, see data/README
}
_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+")
_VERSE = re.compile(r"^\s*\d+:\d+\s+")
IntArray = npt.NDArray[np.int64]


def strip_gutenberg(raw: str) -> str:
    """Body of a Project Gutenberg file, without its licence header and footer."""
    start = re.search(r"^\*\*\* ?START OF.*$", raw, flags=re.M)
    end = re.search(r"^\*\*\* ?END OF.*$", raw, flags=re.M)
    body = raw[start.end() if start else 0 : end.start() if end else len(raw)]
    return body


def extract_section(raw: str, heading: str, next_heading: str) -> str:
    """Text between the last line equal to ``heading`` and the next ``next_heading`` line
    (the last occurrence skips a table of contents)."""
    lines = raw.splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.strip() == heading]
    if not starts:
        raise ValueError(f"heading {heading!r} not found")
    begin = starts[-1] + 1
    stop = next((i for i in range(begin, len(lines)) if lines[i].strip() == next_heading), None)
    if stop is None:
        raise ValueError(f"end heading {next_heading!r} not found after {heading!r}")
    body = "\n".join(lines[begin:stop])
    if not re.search(r"[A-Za-z]", body):
        raise ValueError(f"section {heading!r} is empty (heading only in a table of contents?)")
    return body


def prepare_self_reliance(raw: str) -> str:
    """The exact Self-Reliance body used as a key text, from Gutenberg #2944's raw file: the
    essay from its last "SELF-RELIANCE" heading (after the epigraphs) to "COMPENSATION",
    without the next essay's "III." numeral."""
    body = extract_section(strip_gutenberg(raw.replace("\r", "")), "SELF-RELIANCE", "COMPENSATION")
    return re.sub(r"\n\s*III\.\s*$", "\n", body.rstrip()) + "\n"


def _parse_sentences(raw: str) -> tuple[IndexArray, IntArray]:
    chunks: list[IndexArray] = []
    anchors: list[int] = []
    pos = 0
    for sentence in _SENTENCE_END.split(" ".join(raw.split())):
        runes = latin_to_indices(sentence)
        if runes.size:
            anchors.append(pos)
            chunks.append(runes)
            pos += runes.size
    text = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.uint8)
    return text.astype(np.uint8), np.asarray(anchors, dtype=np.int64)


def parse_text(raw: str, style: Style) -> tuple[IndexArray, IntArray]:
    """Rune stream of the whole text, and the rune offsets of its verse/line/sentence starts."""
    if style == "sentences":
        return _parse_sentences(raw)
    chunks: list[IndexArray] = []
    anchors: list[int] = []
    pos = 0
    for line in raw.splitlines():
        started = False
        if style == "verses":
            m = _VERSE.match(line)
            if m:
                line = line[m.end() :]
                started = True
        elif line.strip():
            started = True
        runes = latin_to_indices(line)
        if runes.size:
            if started:  # only a line (or verse) that holds letters starts a key
                anchors.append(pos)
            chunks.append(runes)
            pos += runes.size
    text = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.uint8)
    return text.astype(np.uint8), np.asarray(anchors, dtype=np.int64)


def build(src_dir: Path, out_dir: Path = KEYTEXT_DIR) -> list[str]:
    """Transliterate every known text found in ``src_dir`` into ``out_dir``/<name>.npz."""
    out_dir.mkdir(parents=True, exist_ok=True)
    built = []
    for name, style in KEYTEXTS.items():
        src = src_dir / f"{name}.txt"
        if not src.exists():
            continue
        runes, anchors = parse_text(src.read_text(encoding="utf-8", errors="ignore"), style)
        np.savez_compressed(out_dir / f"{name}.npz", runes=runes, anchors=anchors)
        built.append(name)
    return built


def load(name: str, data_dir: Path = KEYTEXT_DIR) -> tuple[IndexArray, IntArray]:
    if name not in KEYTEXTS:
        raise KeyError(f"unknown key text {name!r}; known: {sorted(KEYTEXTS)}")
    path = data_dir / f"{name}.npz"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run `lplab keytexts build <corpus dir>`")
    with np.load(path) as z:
        return z["runes"].astype(np.uint8), z["anchors"].astype(np.int64)


def screen(
    ct: IndexArray,
    text: IndexArray,
    anchors: IntArray,
    *,
    prefix: int = 60,
    beam: int = 16,
    sign: int = 1,
    affine: Affine = IDENTITY,
    skip_rule: bool = True,
) -> list[tuple[float, int]]:
    """Score each anchor by decoding the first ``prefix`` runes; best (score, offset) first.

    Scores are the decoder's own objective per ciphertext rune (floored gains minus a fixed
    cost per filler), which does not reward declaring hard-to-read runes to be fillers; a
    plain mean quadgram over the kept runes did (correlation -0.4 with runes kept).
    """
    head = ct[:prefix]
    need = 2 * head.size + 2
    full = 2 * ct.size + 2  # an anchor must leave enough key text for the whole section
    out: list[tuple[float, int]] = []
    for off in anchors.tolist():
        if text.size - off < full:
            continue
        key = text[off : off + need]
        _pt, _mask, objective = nulls.decode_scored(
            head, key, sign=sign, affine=affine, beam=beam, skip_rule=skip_rule
        )
        out.append((objective, int(off)))
    out.sort(key=lambda t: t[0], reverse=True)
    return out


def decode_at(
    ct: IndexArray,
    text: IndexArray,
    offset: int,
    *,
    sign: int = 1,
    affine: Affine = IDENTITY,
    skip_rule: bool = True,
    beam: int = 128,
) -> tuple[IndexArray, BoolArray]:
    """Full decode of ``ct`` with the key text starting at ``offset``."""
    key = text[offset : offset + 2 * ct.size + 2]
    if key.size < 2 * ct.size + 1:
        raise ValueError("key text too short from this offset")
    return nulls.decode(ct, key, sign=sign, affine=affine, beam=beam, skip_rule=skip_rule)
