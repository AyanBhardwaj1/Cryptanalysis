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


# --- skip-if-same rule + fillers inserted after encryption --------------------------------

from lplab import skiprule  # noqa: E402


def _skip_then_fill(q: float, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pt = _koan()
    key = np.resize(latin_to_indices("DIVINITY"), 3 * pt.size)
    rng = np.random.default_rng(seed)
    ct, mask = nulls.insert_fillers(skiprule.encrypt(pt, key, q=q, rng=rng), rate=0.08, rng=rng)
    return ct, mask, key


@pytest.mark.parametrize("q", [1.0, 0.81])
def test_combined_decoder_recovers_skip_rule_plus_fillers(q: float) -> None:
    pt = _koan()
    ct, true_mask, key = _skip_then_fill(q, seed=2)
    dec, mask = nulls.decode(ct, key, skip_rule=True, rule_q=q)
    assert dec.size == pt.size
    assert np.mean(dec == pt) > 0.99
    assert np.mean(mask == true_mask) > 0.98


def test_fillers_only_decoder_cannot_read_skip_rule_plus_fillers() -> None:
    pt = _koan()
    ct, _, key = _skip_then_fill(1.0, seed=2)
    dec, _ = nulls.decode(ct, key)
    k = min(dec.size, pt.size)
    assert np.mean(dec[:k] == pt[:k]) < 0.5


def test_decoder_reads_doublets_created_by_the_re_encryption_after_a_skip() -> None:
    # the rule checks only the first try, so the rune emitted after a skip may repeat the
    # previous one; those doublets are real ciphertext, not fillers
    pt = _koan()
    for seed in range(200):  # q=1 is deterministic, so vary the (random) key per seed
        rng = np.random.default_rng(seed)
        key = rng.integers(0, 29, 3 * pt.size).astype(np.uint8)
        ct = skiprule.encrypt(pt, key, q=1.0, rng=rng)
        if np.any(ct[1:] == ct[:-1]):
            break
    else:  # pragma: no cover - the property is common; guard against a silent no-op test
        pytest.fail("no post-skip doublet found")
    dec, mask = nulls.decode(ct, key, skip_rule=True)
    assert not mask.any()
    assert np.array_equal(dec, pt)


def test_plain_decode_ignores_previous_rune_state() -> None:
    # without the rule, the previous-rune register must not split beam states
    pt = _koan()
    ct, _ = nulls.encrypt(pt, _key(pt.size), rate=0.08, rng=np.random.default_rng(11))
    a = nulls.decode(ct, _key(ct.size), beam=16)
    b = nulls.decode(ct, _key(ct.size), beam=16, skip_rule=False)
    assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])


def test_skip_rule_decoder_rejects_bad_rule_q_and_short_keys() -> None:
    ct, _, key = _skip_then_fill(1.0, seed=2)
    with pytest.raises(ValueError):
        nulls.decode(ct, key, skip_rule=True, rule_q=0.0)
    with pytest.raises(ValueError):
        nulls.decode(ct, key[: ct.size], skip_rule=True)


def test_strict_skip_then_fillers_matches_both_page_statistics() -> None:
    # one model, two anomalies: ~0.66% doublets and ~15.5% two-rune words
    from lplab import simulate

    rows = {r.mechanism: r for r in simulate.screen(trials=8, length=1500, seed=4)}
    assert rows["vigenere_skip_q1_then_fillers"].matches_observed
    words = [
        corpus.load_solution(n).runes[s:e]
        for n in corpus.SOLVED
        for s, e in corpus.load(n).word_bounds()
    ]
    padded = nulls.pad_words(words, per_word=0.4, rng=np.random.default_rng(1))
    assert 0.13 < nulls.two_rune_share(padded) < 0.19


def test_null_insert_hypothesis_accepts_skip_rule_option() -> None:
    h = H.parse({"family": "null_insert", "page": "p54-55", "key_source": "keyword",
                 "keys": ["DIVINITY"], "skip_rule": True, "rule_q": 0.81})  # fmt: skip
    assert h.skip_rule and h.rule_q == 0.81
    cands = H.execute(h, top_k=1)
    assert "skip-rule" in cands[0].detail
    with pytest.raises(ValidationError):
        H.parse({"family": "null_insert", "page": "p54-55", "key_source": "keyword",
                 "keys": ["DIVINITY"], "rule_q": 0.0})  # fmt: skip
