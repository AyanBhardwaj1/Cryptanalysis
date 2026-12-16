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


MODELS = {"per_word": (shifted, 3.0), "per_gap": (per_gap, 0.9)}


@dataclass(frozen=True)
class Fit:
    lam: float  # mean fillers per word under the fitted model
    loglik: float
    gof_pvalue: float  # chi-squared goodness of fit of the fitted model (binned 1..12, 13+)
    param: float = 0.0  # the model's own parameter (lambda per word, or r per gap)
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
    k = np.arange(MAX_LEN)
    lam = float((probs * k).sum() - (b * k).sum())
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
    name: str, lengths: list[int], runes: npt.NDArray[np.uint8], model: str = "per_word"
) -> SectionRow:
    f = fit(lengths, model=model)
    per_rune = f.lam * len(lengths) / max(runes.size, 1)
    pred = predicted_doublet_rate(per_rune)
    count = int(np.sum(runes[1:] == runes[:-1]))
    p = float(sps.binomtest(count, runes.size - 1, pred).pvalue)
    return SectionRow(
        name, len(lengths), int(runes.size), f.lam, per_rune, pred,
        count / max(runes.size - 1, 1), count, p, f.gof_pvalue,
    )  # fmt: skip


def section_report(model: str = "per_word") -> list[SectionRow]:
    return [_row(p.name, p.word_lengths(), p.runes, model) for p in corpus.unsolved_pages()]


def pooled_report(model: str = "per_word") -> SectionRow:
    pages = corpus.unsolved_pages()
    lengths = [n for p in pages for n in p.word_lengths()]
    return _row("all", lengths, corpus.all_unsolved_runes(), model)


def lam_doublet_correlation(rows: list[SectionRow]) -> tuple[float, float]:
    """Pearson r (and p) between fitted fillers/rune and observed doublet rate across sections.
    The hypothesis predicts a positive correlation."""
    res = sps.pearsonr([r.fillers_per_rune for r in rows], [r.observed_doublets for r in rows])
    return float(res.statistic), float(res.pvalue)
