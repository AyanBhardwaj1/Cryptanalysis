"""Filler/null runes: inserted junk that consumes no key and carries no plaintext.

Positive controls first: a decoder that can't strip planted nulls from a solved page can't
find real ones.
"""

from __future__ import annotations

import numpy as np
import pytest
from pydantic import ValidationError

from lplab import corpus, nulls
from lplab import hypotheses as H
from lplab.gematria import indices_to_runes, latin_to_indices


def _key(n: int, word: str = "DIVINITY") -> np.ndarray:
    return np.resize(latin_to_indices(word), n + 2)


def _koan() -> np.ndarray:
    return corpus.load_solution("0_koan_1").runes


def test_encrypt_inserts_nulls_and_marks_them() -> None:
    pt = _koan()
    ct, mask = nulls.encrypt(pt, _key(pt.size), rate=0.08, rng=np.random.default_rng(3))
    assert ct.size == pt.size + int(mask.sum())
    assert 0.04 < mask.mean() < 0.12


def test_decode_without_nulls_is_plain_vigenere() -> None:
    pt = _koan()
    ct, _ = nulls.encrypt(pt, _key(pt.size), rate=0.0)
    dec, mask = nulls.decode(ct, _key(ct.size))
    assert not mask.any()
    assert np.array_equal(dec, pt)


def test_decode_strips_planted_nulls() -> None:
    pt = _koan()
    ct, true_mask = nulls.encrypt(pt, _key(pt.size), rate=0.08, rng=np.random.default_rng(5))
    dec, mask = nulls.decode(ct, _key(ct.size))
    assert dec.size == pt.size
    assert np.mean(dec == pt) > 0.97
    assert np.mean(mask == true_mask) > 0.97


def test_decode_with_wrong_key_does_not_delete_its_way_to_english() -> None:
    pt = _koan()
    ct, _ = nulls.encrypt(pt, _key(pt.size), rate=0.08, rng=np.random.default_rng(5))
    _, mask = nulls.decode(ct, _key(ct.size, "CICADA"))
    assert mask.mean() < 0.10


def test_nulls_explain_the_two_rune_word_deficit() -> None:
    # one filler per ~2.5 words turns English's ~23% two-rune words into the pages' ~16%
    words = [
        corpus.load_solution(n).runes[s:e]
        for n in corpus.SOLVED
        for s, e in corpus.load(n).word_bounds()
    ]
    base = nulls.two_rune_share(words)
    padded = nulls.two_rune_share(
        nulls.pad_words(words, per_word=0.4, rng=np.random.default_rng(1))
    )
    assert base > 0.20
    assert padded < base - 0.04


def test_bounds_after_removing_nulls_shrink_words() -> None:
    mask = np.array([0, 1, 0, 0, 0, 1], dtype=np.bool_)
    assert nulls.strip_bounds([(0, 3), (3, 6)], mask) == [(0, 2), (2, 4)]


def test_null_insert_hypothesis_runs_and_reports_null_count() -> None:
    h = H.parse({"family": "null_insert", "page": "p54-55", "key_source": "keyword",
                 "keys": ["DIVINITY", "PRIMES"]})  # fmt: skip
    cands = H.execute(h, top_k=2)
    assert len(cands) == 2
    assert all("nulls=" in c.detail for c in cands)


def test_null_insert_requires_key_material_and_bounded_beam() -> None:
    with pytest.raises(ValidationError):
        H.parse({"family": "null_insert", "page": "p0-2", "key_source": "keyword"})
    with pytest.raises(ValidationError):
        H.parse({"family": "null_insert", "page": "p0-2", "key_source": "sequence",
                 "sequence": "primes", "beam": 100000})  # fmt: skip


def test_screen_includes_filler_mechanism() -> None:
    from lplab import simulate

    assert "vigenere_p8_with_fillers" in simulate.MECHANISMS


def test_curriculum_proposes_null_insert_within_budget() -> None:
    from itertools import islice

    from lplab.planner import curriculum

    found = [h for h in islice(curriculum(("p54-55",)), 600) if h.family == "null_insert"]
    assert found
    assert all(h.work() <= H.MAX_WORK for h in found)


@pytest.mark.parametrize("sign,a,b", [(-1, 1, 0), (1, 28, 28), (1, 3, 7)])
def test_decode_strips_nulls_under_sign_and_affine_variants(sign: int, a: int, b: int) -> None:
    from lplab.ciphers import Affine

    pt = _koan()
    aff = Affine(a, b)
    ct, true_mask = nulls.encrypt(
        pt, _key(pt.size), rate=0.08, sign=sign, affine=aff, rng=np.random.default_rng(9)
    )
    dec, mask = nulls.decode(ct, _key(ct.size), sign=sign, affine=aff)
    assert np.mean(dec[: pt.size] == pt[: dec.size]) > 0.97
    assert np.mean(mask == true_mask) > 0.97


def test_null_insert_family_recovers_planted_key_through_registry(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    # positive control through the normal hypothesis path: plant fillers + key, find both
    pt = _koan()
    ct, true_mask = nulls.encrypt(pt, _key(pt.size), rate=0.08, rng=np.random.default_rng(5))
    fake = corpus.Page.from_text("p54-55", indices_to_runes(ct))
    monkeypatch.setattr(H, "page_view", lambda name, transform="none": fake)
    h = H.NullInsertH(page="p54-55", key_source="keyword", keys=["CICADA", "DIVINITY", "PRIMES"])
    best = H.execute(h, top_k=1)[0]
    assert "key=DIVINITY" in best.detail
    assert best.score.quad > -5.0  # reads as English (random ~ -8.4)
    assert np.mean(best.plaintext[~true_mask] == pt) > 0.97


def test_fillers_alone_do_not_lower_the_doublet_rate() -> None:
    from lplab import simulate

    rows = {r.mechanism: r for r in simulate.screen(trials=4, length=1200, seed=3)}
    assert rows["vigenere_p8_with_fillers"].doublet_rate > 0.02  # vs 0.0066 on the pages
    assert not rows["vigenere_p8_with_fillers"].matches_observed
