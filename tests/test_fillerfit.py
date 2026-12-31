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


# --- competing explanation: missing word separators (merged words) -----------------------


def test_merge_model_is_identity_at_zero_and_normalised() -> None:
    base = fillerfit.english_lengths()
    assert fillerfit.merge_dist(base, 0.0) == pytest.approx(base)
    assert fillerfit.merge_dist(base, 0.2).sum() == pytest.approx(1.0)


def test_merge_model_lengthens_words_by_the_expected_factor() -> None:
    base = fillerfit.english_lengths()
    k = np.arange(base.size)
    m = 0.15  # each merged word holds Geometric(1-m) originals: mean 1/(1-m)
    expected = (base * k).sum() / (1 - m)
    assert (fillerfit.merge_dist(base, m) * k).sum() == pytest.approx(expected, rel=0.03)


def test_fit_recovers_a_planted_merge_rate() -> None:
    rng = np.random.default_rng(5)
    base = fillerfit.english_lengths()
    words = rng.choice(base.size, size=8000, p=base)
    merged, cur = [], 0
    for w in words:
        cur += int(w)
        if rng.random() >= 0.15:  # boundary kept
            merged.append(cur)
            cur = 0
    f = fillerfit.fit(merged, base, model="merge")
    assert f.param == pytest.approx(0.15, abs=0.03)
    assert f.lam == 0.0  # merges add no runes, so no fillers


def test_compare_models_ranks_by_likelihood_and_includes_merge() -> None:
    rows = fillerfit.compare_models()
    names = [r.model for r in rows]
    assert {"per_word", "per_gap", "merge"} <= set(names)
    lls = [r.loglik for r in rows]
    assert lls == sorted(lls, reverse=True)


def test_baselines_include_corpus_lp_and_named_texts() -> None:
    names = fillerfit.baseline_names()
    assert "corpus" in names and "lp" in names
    assert any("bible" in n for n in names)
    for n in names:
        b = fillerfit.baseline(n)
        assert b.sum() == pytest.approx(1.0) and b[0] == 0.0


def test_unknown_baseline_is_rejected() -> None:
    with pytest.raises(KeyError):
        fillerfit.baseline("nope")


def test_reports_accept_a_baseline() -> None:
    a = fillerfit.pooled_report("per_word", "lp")
    b = fillerfit.pooled_report("per_word", "corpus")
    assert a.words == b.words and a.lam != b.lam


def test_cli_compare_lists_models_per_baseline(capsys: pytest.CaptureFixture[str]) -> None:
    from lplab import cli

    assert cli.main(["fit-fillers", "--compare"]) == 0
    out = capsys.readouterr().out
    assert "merge" in out and "bible-kjv" in out


def test_fit_refuses_a_baseline_that_cannot_produce_the_data() -> None:
    base = np.zeros(fillerfit.MAX_LEN)
    base[3] = 1.0  # only 3-rune words
    with pytest.raises(ValueError, match="zero probability"):
        fillerfit.fit([2, 3, 3], base, model="per_word")


def test_merge_model_is_selectable_in_the_cli(capsys: pytest.CaptureFixture[str]) -> None:
    from lplab import cli

    assert cli.main(["fit-fillers", "--model", "merge", "--baseline", "lp"]) == 0
    assert "merge" in capsys.readouterr().out


# --- out-of-sample check: choose the baseline on one half, test on the other ----------


def test_split_halves_are_disjoint_and_cover_every_section() -> None:
    a, b = fillerfit.split_sections()
    assert set(a).isdisjoint(b)
    assert sorted(a + b) == sorted(corpus.UNSOLVED)
    assert abs(len(a) - len(b)) <= 1


def test_holdout_selects_on_train_only(monkeypatch: pytest.MonkeyPatch) -> None:
    # the selection step must never see the test sections' word lengths
    seen: list[int] = []
    real_fit = fillerfit.fit

    def spy(lengths: list[int], *args: object, **kwargs: object) -> fillerfit.Fit:
        seen.append(len(lengths))
        return real_fit(lengths, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(fillerfit, "fit", spy)
    train, test = fillerfit.split_sections()
    n_train = sum(len(corpus.load(s).word_lengths()) for s in train)
    fillerfit.select_on(train)
    assert seen and all(n == n_train for n in seen)
    assert test  # unused here on purpose


def test_holdout_report_has_both_directions() -> None:
    rows = fillerfit.holdout_report()
    assert len(rows) == 2
    for r in rows:
        assert set(r.train).isdisjoint(r.test)
        assert r.baseline in fillerfit.baseline_names()
        assert 0.0 <= r.test_gof_pvalue <= 1.0 and 0.0 <= r.test_doublet_pvalue <= 1.0


def test_cli_holdout(capsys: pytest.CaptureFixture[str]) -> None:
    from lplab import cli

    assert cli.main(["fit-fillers", "--holdout"]) == 0
    assert "held-out" in capsys.readouterr().out
