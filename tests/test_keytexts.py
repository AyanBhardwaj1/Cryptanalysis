"""Long running-key texts (KJV, Blake, ...) screened at anchor offsets under the lead model."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from lplab import corpus, keytexts, nulls, skiprule
from lplab.gematria import latin_to_indices


def _synthetic_text() -> tuple[np.ndarray, np.ndarray]:
    """A 'book' made of LP solved plaintext with sentence-start anchors."""
    parts = [corpus.load_solution(n).runes for n in corpus.SOLVED] * 3
    text = np.concatenate(parts)
    anchors = np.cumsum([0] + [p.size for p in parts[:-1]])
    return text, anchors


def _plant(text: np.ndarray, offset: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    pt = corpus.load_solution("0_koan_1").runes[:300]
    rng = np.random.default_rng(seed)
    enc = skiprule.encrypt(pt, text[offset : offset + 2 * pt.size + 2], q=1.0)
    ct, _ = nulls.insert_fillers(enc, rate=0.08, rng=rng)
    return ct, pt


def test_parse_kjv_anchors_marks_verse_starts() -> None:
    raw = "1:1 In the beginning God created\n1:2 And the earth was without form\n"
    _runes, anchors = keytexts.parse_text(raw, style="verses")
    assert anchors.tolist()[0] == 0
    assert len(anchors) == 2
    assert anchors[1] == latin_to_indices("In the beginning God created").size


def test_parse_lines_marks_nonempty_line_starts() -> None:
    raw = "Tyger Tyger burning bright\n\nIn the forests of the night\n"
    _, anchors = keytexts.parse_text(raw, style="lines")
    assert len(anchors) == 2


def test_screen_ranks_the_planted_anchor_first() -> None:
    text, anchors = _synthetic_text()
    true = int(anchors[7])
    ct, _ = _plant(text, true, seed=1)
    ranked = keytexts.screen(ct, text, anchors, prefix=60, beam=16, skip_rule=True)
    assert ranked[0][1] == true


def test_screen_respects_sign_and_returns_sorted_scores() -> None:
    text, anchors = _synthetic_text()
    ct, _ = _plant(text, int(anchors[3]), seed=2)
    ranked = keytexts.screen(ct, text, anchors, prefix=40, beam=8, sign=-1)
    scores = [s for s, _ in ranked]
    assert scores == sorted(scores, reverse=True)


def test_full_decode_of_planted_anchor_recovers_plaintext() -> None:
    text, anchors = _synthetic_text()
    true = int(anchors[5])
    ct, pt = _plant(text, true, seed=3)
    dec, _ = keytexts.decode_at(ct, text, true, skip_rule=True)
    assert np.mean(dec[: pt.size] == pt[: dec.size]) > 0.97


def test_build_and_load_round_trip(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "bible-kjv.txt").write_text(
        "1:1 In the beginning\n1:2 And the earth\n", encoding="utf-8"
    )
    out = tmp_path / "keytexts"
    keytexts.build(src, out)
    runes, anchors = keytexts.load("bible-kjv", out)
    assert runes.dtype == np.uint8 and anchors.size == 2


def test_load_rejects_unknown_or_missing_texts(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        keytexts.load("not-a-text", tmp_path)
    with pytest.raises(FileNotFoundError):
        keytexts.load("bible-kjv", tmp_path)
