"""Does the filler hypothesis hold up section by section?

Lead hypothesis (docs/decisions.md, 2026-12-15): a strict skip-if-same keystream, then filler
runes inserted at ~Poisson(lambda) per word *after* encryption. That one model predicts two
things that are measured independently:

1. **Word lengths.** Observed length = English length + Poisson(lambda) fillers. Fitting
   lambda by maximum likelihood to a section's word-length histogram needs no decryption.
2. **Doublets.** A strict rule leaves only a small base rate of doublets (re-encryptions
   after a skip). Each filler sits next to two runes and matches each 1 time in 29. So the
   fitted lambda predicts the section's doublet rate.

If the doublet counts disagree with the rates predicted from word lengths, the hypothesis is
in trouble. ``section_report`` runs that test for every unsolved section.
"""

from __future__ import annotations

import gzip
from dataclasses import dataclass
from functools import cache

import numpy as np
import numpy.typing as npt
from scipy import optimize
from scipy import stats as sps

from . import corpus, skiprule
from . import stats as lstats
from .gematria import N
from .scoring import VOCAB_PATH

MAX_LEN = 40
FloatVec = npt.NDArray[np.float64]


@cache
def english_lengths() -> FloatVec:
    """Token word-length distribution (in runes) of the rune-spelled English vocabulary."""
    counts = np.zeros(MAX_LEN, dtype=np.float64)
    with gzip.open(VOCAB_PATH, "rt", encoding="utf-8") as fh:
        for line in fh:
            word, n = line.rstrip("\n").split("\t")
            counts[min(len(word), MAX_LEN - 1)] += int(n)
    out: FloatVec = counts / counts.sum()
    return out


def shifted(base: FloatVec, lam: float) -> FloatVec:
    """Distribution of length + K, K ~ Poisson(lam), truncated (and renormalised) at MAX_LEN."""
    if lam <= 0:
        return base.copy()
    pk = sps.poisson.pmf(np.arange(MAX_LEN), lam)
    out = np.convolve(base, pk)[:MAX_LEN]
    result: FloatVec = out / out.sum()
    return result


def per_gap(base: FloatVec, r: float) -> FloatVec:
    """Each of a word's L+1 gaps independently gets a filler with probability r, so longer
    words collect more fillers (fits the pages' long-word excess better than per-word)."""
    if r <= 0:
        return base.copy()
    out = np.zeros(MAX_LEN, dtype=np.float64)
    for length in range(1, MAX_LEN):
        k = np.arange(0, min(length + 2, MAX_LEN - length))
        out[length + k] += base[length] * sps.binom.pmf(k, length + 1, r)
    result: FloatVec = out / out.sum()
    return result


def merge_dist(base: FloatVec, m: float) -> FloatVec:
    """Competing explanation: each word separator is dropped with probability m, so an
    observed word is the concatenation of Geometric(1-m) English words. Adds no runes, so it
    leaves doublets alone, unlike fillers."""
    if m <= 0:
        return base.copy()
    out = np.zeros(MAX_LEN, dtype=np.float64)
    power = base.copy()
    weight = 1.0 - m
    for _ in range(MAX_LEN):
        out += weight * power
        weight *= m
        if weight < 1e-12:
            break
        power = np.convolve(power, base)[:MAX_LEN]
    result: FloatVec = out / out.sum()
    return result


MODELS = {"per_word": (shifted, 3.0), "per_gap": (per_gap, 0.9), "merge": (merge_dist, 0.9)}
ADDS_RUNES = {"per_word": True, "per_gap": True, "merge": False}

BASELINE_PATH = VOCAB_PATH.with_name("length_baselines.json")


@cache
def _named_baselines() -> dict[str, list[float]]:
    import json

    if not BASELINE_PATH.exists():
        return {}
    data: dict[str, list[float]] = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    return data


@cache
def _lp_lengths() -> FloatVec:
    lens = [e - s for n in corpus.SOLVED for s, e in corpus.load(n).word_bounds()]
    counts = np.bincount(np.clip(lens, 0, MAX_LEN - 1), minlength=MAX_LEN).astype(np.float64)
    out: FloatVec = counts / counts.sum()
    return out


def baseline_names() -> list[str]:
    return ["corpus", "lp", *sorted(_named_baselines())]


def baseline(name: str) -> FloatVec:
    """English word-length distribution: 'corpus' (vocabulary), 'lp' (solved LP plaintext),
    or one public-domain text built by scripts/build_length_baselines.py."""
    if name == "corpus":
        return english_lengths()
    if name == "lp":
        return _lp_lengths()
    named = _named_baselines()
    if name not in named:
        raise KeyError(f"unknown baseline {name!r}; known: {baseline_names()}")
    arr = np.asarray(named[name], dtype=np.float64)
    out: FloatVec = arr / arr.sum()
    return out


@dataclass(frozen=True)
class Fit:
    lam: float  # mean fillers per word under the fitted model
    loglik: float
    gof_pvalue: float  # chi-squared goodness of fit of the fitted model (binned 1..12, 13+)
    param: float = 0.0  # the model's own parameter (lambda per word, r per gap, or merge rate m)
    model: str = "per_word"


def _binned(probs: FloatVec, lengths: npt.NDArray[np.int64]) -> tuple[FloatVec, FloatVec]:
    edges = list(range(1, 13))
    obs = np.array([np.sum(lengths == k) for k in edges] + [np.sum(lengths >= 13)], float)
    exp = np.array([probs[k] for k in edges] + [probs[13:].sum()], float)
    exp = exp / exp.sum() * obs.sum()
    return obs, exp


def fit(lengths: list[int], base: FloatVec | None = None, model: str = "per_word") -> Fit:
    """Maximum-likelihood filler rate for a list of word lengths under ``model``."""
    if model not in MODELS:
        raise ValueError(f"unknown model {model!r}; known: {sorted(MODELS)}")
    dist, hi = MODELS[model]
    b = english_lengths() if base is None else base
    lens = np.clip(np.asarray(lengths, dtype=np.int64), 0, MAX_LEN - 1)

    def nll(x: float) -> float:
        p = dist(b, x)
        return float(-np.log(np.maximum(p[lens], 1e-300)).sum())

    res = optimize.minimize_scalar(nll, bounds=(0.0, hi), method="bounded")
    param = float(res.x) if res.x > 1e-3 else 0.0
    probs = dist(b, param)
    if np.any(probs[lens] < 1e-12):
        # the 1e-300 floor would silently dominate the likelihood; refuse instead
        bad = sorted({int(x) for x in lens[probs[lens] < 1e-12]})
        raise ValueError(f"baseline gives ~zero probability to observed word lengths {bad}")
    k = np.arange(MAX_LEN)
    # mean fillers per word; merged words add no runes
    lam = float((probs * k).sum() - (b * k).sum()) if ADDS_RUNES[model] else 0.0
    obs, exp = _binned(probs, lens)
    gof = float(sps.chisquare(obs, exp, ddof=1).pvalue)
    return Fit(lam=max(lam, 0.0), loglik=-float(res.fun), gof_pvalue=gof, param=param, model=model)


@cache
def base_doublet_rate(trials: int = 12, seed: int = 3301) -> float:
    """Doublets left by a strict skip rule alone (re-encryption after a skip), on LP English."""
    rng = np.random.default_rng(seed)
    pt = np.concatenate([corpus.load_solution(n).runes for n in corpus.SOLVED])
    rates = [
        lstats.doublet_rate(
            skiprule.encrypt(pt, rng.integers(0, N, 2 * pt.size + 2).astype(np.uint8), q=1.0)
        )
        for _ in range(trials)
    ]
    return float(np.mean(rates))


def predicted_doublet_rate(filler_fraction: float) -> float:
    """Doublet rate when a fraction f of runes are fillers: real-real pairs keep the strict
    rule's base rate, pairs touching a filler match 1 time in 29."""
    f = min(max(filler_fraction, 0.0), 1.0)
    real_pairs = (1.0 - f) ** 2
    return real_pairs * base_doublet_rate() + (1.0 - real_pairs) / N


def required_match_rate(filler_fraction: float, observed_rate: float) -> float:
    """How often a filler would have to equal its neighbour to produce ``observed_rate``
    (inverts :func:`predicted_doublet_rate`; uniform random fillers give 1/29)."""
    f = min(max(filler_fraction, 1e-9), 1.0)
    real_pairs = (1.0 - f) ** 2
    return (observed_rate - real_pairs * base_doublet_rate()) / (1.0 - real_pairs)


@dataclass(frozen=True)
class SectionRow:
    section: str
    words: int
    runes: int
    lam: float
    fillers_per_rune: float
    predicted_doublets: float
    observed_doublets: float
    doublet_count: int
    doublet_pvalue: float  # two-sided binomial: observed count vs predicted rate
    gof_pvalue: float


def _row(
    name: str,
    lengths: list[int],
    runes: npt.NDArray[np.uint8],
    model: str = "per_word",
    base_name: str = "corpus",
) -> SectionRow:
    f = fit(lengths, baseline(base_name), model=model)
    per_rune = f.lam * len(lengths) / max(runes.size, 1)
    pred = predicted_doublet_rate(per_rune)
    count = int(np.sum(runes[1:] == runes[:-1]))
    p = float(sps.binomtest(count, runes.size - 1, pred).pvalue)
    return SectionRow(
        name, len(lengths), int(runes.size), f.lam, per_rune, pred,
        count / max(runes.size - 1, 1), count, p, f.gof_pvalue,
    )  # fmt: skip


def section_report(model: str = "per_word", base_name: str = "corpus") -> list[SectionRow]:
    return [
        _row(p.name, p.word_lengths(), p.runes, model, base_name) for p in corpus.unsolved_pages()
    ]


def pooled_report(model: str = "per_word", base_name: str = "corpus") -> SectionRow:
    pages = corpus.unsolved_pages()
    lengths = [n for p in pages for n in p.word_lengths()]
    return _row("all", lengths, corpus.all_unsolved_runes(), model, base_name)


def lam_doublet_correlation(rows: list[SectionRow]) -> tuple[float, float]:
    """Pearson r (and p) between fitted fillers/rune and observed doublet rate across sections.
    The hypothesis predicts a positive correlation."""
    x = [r.fillers_per_rune for r in rows]
    if np.ptp(x) == 0:  # e.g. the merge model adds no runes: correlation undefined
        return float("nan"), float("nan")
    res = sps.pearsonr(x, [r.observed_doublets for r in rows])
    return float(res.statistic), float(res.pvalue)


def compare_models(lengths: list[int] | None = None, base_name: str = "corpus") -> list[Fit]:
    """Fit every length model to the pooled unsolved word lengths; best likelihood first."""
    lens = lengths or [n for p in corpus.unsolved_pages() for n in p.word_lengths()]
    b = baseline(base_name)
    fits = [fit(lens, b, model=m) for m in MODELS]
    return sorted(fits, key=lambda f: f.loglik, reverse=True)


# --- out-of-sample check --------------------------------------------------------------------


def split_sections() -> tuple[list[str], list[str]]:
    """Alternate sections in book order into two halves (interleaved, so both span the book)."""
    names = list(corpus.UNSOLVED)
    return names[0::2], names[1::2]


def _lengths_of(sections: list[str]) -> list[int]:
    return [n for s in sections for n in corpus.load(s).word_lengths()]


def select_on(sections: list[str]) -> tuple[str, Fit]:
    """Best (baseline, model) by likelihood on these sections' word lengths only."""
    lens = _lengths_of(sections)
    best: tuple[str, Fit] | None = None
    for name in baseline_names():
        for f in compare_models(lens, base_name=name):
            if best is None or f.loglik > best[1].loglik:
                best = (name, f)
    assert best is not None
    return best


@dataclass(frozen=True)
class HoldoutRow:
    train: list[str]
    test: list[str]
    baseline: str
    model: str
    param: float
    fillers_per_word: float
    test_gof_pvalue: float  # fixed train parameters on test word lengths (no refit)
    test_predicted_doublets: float
    test_observed_doublets: float
    test_doublet_pvalue: float


def _holdout(train: list[str], test: list[str]) -> HoldoutRow:
    name, f = select_on(train)
    dist, _ = MODELS[f.model]
    probs = dist(baseline(name), f.param)
    lens = np.clip(np.asarray(_lengths_of(test), dtype=np.int64), 0, MAX_LEN - 1)
    if np.any(probs[lens] < 1e-12):
        raise ValueError("selected baseline gives ~zero probability to held-out word lengths")
    obs, exp = _binned(probs, lens)
    gof = float(sps.chisquare(obs, exp).pvalue)  # nothing fitted on the test half
    pages = [corpus.load(s) for s in test]
    runes = sum(p.runes.size for p in pages)
    pairs = sum(p.runes.size - 1 for p in pages)  # doublets counted within sections only
    count = sum(int(np.sum(p.runes[1:] == p.runes[:-1])) for p in pages)
    per_rune = f.lam * lens.size / max(runes, 1)
    pred = predicted_doublet_rate(per_rune)
    p_dbl = float(sps.binomtest(count, pairs, pred).pvalue)
    return HoldoutRow(train, test, name, f.model, f.param, f.lam, gof, pred, count / pairs, p_dbl)


def holdout_report() -> list[HoldoutRow]:
    """Select on each half, test on the other: both directions."""
    a, b = split_sections()
    return [_holdout(a, b), _holdout(b, a)]
