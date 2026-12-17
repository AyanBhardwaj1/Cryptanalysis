"""Falsification test of the lead hypothesis: fillers fitted from word lengths must predict
each section's doublet rate."""

from __future__ import annotations

import numpy as np
import pytest

from lplab import corpus, fillerfit, nulls, skiprule, stats
from lplab.gematria import N


def test_shifted_distribution_is_normalised_and_identity_at_zero() -> None:
    base = fillerfit.english_lengths()
    assert base.sum() == pytest.approx(1.0)
    assert fillerfit.shifted(base, 0.0) == pytest.approx(base)
    assert fillerfit.shifted(base, 0.5).sum() == pytest.approx(1.0, abs=1e-6)


def test_padded_words_are_longer_on_average_by_lambda() -> None:
    base = fillerfit.english_lengths()
    k = np.arange(base.size)
    assert (fillerfit.shifted(base, 0.4) * k).sum() == pytest.approx(
        (base * k).sum() + 0.4, abs=0.02
    )


def test_fit_recovers_a_planted_filler_rate() -> None:
    rng = np.random.default_rng(0)
    base = fillerfit.english_lengths()
    true = rng.choice(base.size, size=4000, p=base)
    padded = true + rng.poisson(0.4, size=true.size)
    fit = fillerfit.fit(padded.tolist(), base)
    assert fit.lam == pytest.approx(0.4, abs=0.05)


def test_fit_finds_no_fillers_in_plain_english() -> None:
    rng = np.random.default_rng(1)
    base = fillerfit.english_lengths()
    fit = fillerfit.fit(rng.choice(base.size, size=4000, p=base).tolist(), base)
    assert fit.lam < 0.05


def test_predicted_doublet_rate_matches_simulation() -> None:
    # strict skip rule + Poisson fillers per word, simulated on LP English
    rng = np.random.default_rng(2)
    words = [
        corpus.load_solution(n).runes[s:e]
        for n in corpus.SOLVED
        for s, e in corpus.load(n).word_bounds()
    ]
    pt = np.concatenate(words)
    rates, per_rune = [], []
    for _ in range(25):
        ct = skiprule.encrypt(pt, rng.integers(0, N, 2 * pt.size + 2).astype(np.uint8), q=1.0)
        segs, pos = [], 0
        for w in words:
            segs.append(ct[pos : pos + w.size])
            pos += w.size
        padded = nulls.pad_words(segs, per_word=0.4, rng=rng)
        stream = np.concatenate(padded)
        rates.append(stats.doublet_rate(stream))
        per_rune.append((stream.size - pt.size) / stream.size)
    predicted = fillerfit.predicted_doublet_rate(float(np.mean(per_rune)))
    assert predicted == pytest.approx(float(np.mean(rates)), abs=0.0015)


def test_section_report_covers_every_unsolved_section() -> None:
    rows = fillerfit.section_report()
    assert [r.section for r in rows] == list(corpus.UNSOLVED)
    for r in rows:
        assert 0.0 <= r.lam < 3.0
        assert 0.0 < r.predicted_doublets < 0.05
        assert 0.0 <= r.doublet_pvalue <= 1.0


def test_pooled_fit_is_reported() -> None:
    pooled = fillerfit.pooled_report()
    assert pooled.words == sum(len(p.word_lengths()) for p in corpus.unsolved_pages())
    assert 0.0 < pooled.lam < 2.0


def test_per_gap_model_is_normalised_and_recovers_a_planted_rate() -> None:
    base = fillerfit.english_lengths()
    assert fillerfit.per_gap(base, 0.1).sum() == pytest.approx(1.0)
    rng = np.random.default_rng(3)
    true = rng.choice(base.size, size=5000, p=base)
    padded = true + rng.binomial(true + 1, 0.12)
    f = fillerfit.fit(padded.tolist(), base, model="per_gap")
    assert f.param == pytest.approx(0.12, abs=0.02)
    assert f.lam > 0.3  # reported as mean fillers per word


def test_unknown_model_is_rejected() -> None:
    with pytest.raises(ValueError):
        fillerfit.fit([3, 4, 5], model="nope")


def test_correlation_and_cli_report(capsys: pytest.CaptureFixture[str]) -> None:
    from lplab import cli

    r, p = fillerfit.lam_doublet_correlation(fillerfit.section_report())
    assert -1.0 <= r <= 1.0 and 0.0 <= p <= 1.0
    assert cli.main(["fit-fillers", "--model", "per_word"]) == 0
    out = capsys.readouterr().out
    assert "p54-55" in out and "correlation" in out


def test_per_gap_predicted_doublet_rate_matches_simulation() -> None:
    # the headline figure uses the per-gap model, so check its formula against simulation too
    rng = np.random.default_rng(4)
    words = [
        corpus.load_solution(n).runes[s:e]
        for n in corpus.SOLVED
        for s, e in corpus.load(n).word_bounds()
    ]
    pt = np.concatenate(words)
    rates, fracs = [], []
    for _ in range(25):
        ct = skiprule.encrypt(pt, rng.integers(0, N, 2 * pt.size + 2).astype(np.uint8), q=1.0)
        out, pos = [], 0
        for w in words:
            seg = list(ct[pos : pos + w.size])
            pos += w.size
            for gap in range(len(seg), -1, -1):  # each of the L+1 gaps, right to left
                if rng.random() < 0.12:
                    seg.insert(gap, int(rng.integers(0, N)))
            out.extend(seg)
        stream = np.asarray(out, dtype=np.uint8)
        rates.append(stats.doublet_rate(stream))
        fracs.append((stream.size - pt.size) / stream.size)
    predicted = fillerfit.predicted_doublet_rate(float(np.mean(fracs)))
    # the formula slightly under-predicts (clustered gaps), which only strengthens the overshoot
    assert predicted == pytest.approx(float(np.mean(rates)), abs=0.002)
    assert predicted <= float(np.mean(rates)) + 0.0005


def test_required_match_rate_inverts_the_prediction() -> None:
    f = 0.12
    assert fillerfit.required_match_rate(f, fillerfit.predicted_doublet_rate(f)) == pytest.approx(
        1 / N
    )
