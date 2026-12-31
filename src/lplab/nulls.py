"""Filler (null) runes: junk inserted into the ciphertext that consumes no key and carries no
plaintext.

Why: the unsolved pages have 15.5% two-rune words against ~23% in English, and one fitted
model is ~0.4 inserted runes per word (see reports/). Most public decoders can't represent a
rune that is simply not there in the plaintext, so this direction is barely tested.

Decoding is a beam search over ciphertext positions. At each rune a hypothesis either
*consumes* it (decrypts with the next key element) or marks it a *null* (no key, no output).
Scores are conditional quadgram gains over uniform text. Each consumed rune's gain is floored
at ``-gain_floor`` and every null costs ``null_penalty`` > ``gain_floor``, so deleting a rune
never pays locally: a null only wins when it realigns the key and the text after it turns
into English. That keeps wrong keys from deleting their way to plausible output.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import cache
from typing import Any

import numpy as np
import numpy.typing as npt

from . import ngram
from .ciphers import IDENTITY, Affine, BoolArray
from .gematria import IndexArray, N

FloatArray = npt.NDArray[np.float32]
_UNIFORM = float(np.log10(1.0 / N))


@cache
def _conditional() -> tuple[FloatArray, FloatArray]:
    """log10 P(d | abc) as a flat 29^4 table, and log10 P(x) for the first runes."""
    m = ngram.load()
    q = m.quad.astype(np.float64).reshape(N, N, N, N)
    tri = np.log10(np.power(10.0, q).sum(axis=3, keepdims=True))
    cond = (q - tri).astype(np.float32).ravel()
    return cond, m.uni.astype(np.float32)


def encrypt(
    pt: IndexArray,
    key: IndexArray,
    *,
    rate: float,
    sign: int = 1,
    affine: Affine = IDENTITY,
    rng: np.random.Generator | None = None,
) -> tuple[IndexArray, BoolArray]:
    """Reference encryptor: before each plaintext rune, insert a random null with prob ``rate``.

    Returns (ciphertext, null mask over ciphertext positions). ``key`` needs >= len(pt) runes.
    """
    rng = rng or np.random.default_rng(0)
    x = affine.inverse().apply(pt).astype(np.int64)
    out: list[int] = []
    mask: list[bool] = []
    for i in range(pt.size):
        if rate > 0 and rng.random() < rate:
            out.append(int(rng.integers(0, N)))
            mask.append(True)
        out.append((int(x[i]) + sign * int(key[i])) % N)
        mask.append(False)
    return np.asarray(out, dtype=np.uint8), np.asarray(mask, dtype=np.bool_)


def decode(
    ct: IndexArray,
    key: IndexArray,
    **kwargs: Any,
) -> tuple[IndexArray, BoolArray]:
    """Beam-search decode. Returns (plaintext without nulls, null mask over ``ct``).

    Keyword options as :func:`decode_scored`.
    """
    pt, mask, _ = decode_scored(ct, key, **kwargs)
    return pt, mask


def decode_scored(
    ct: IndexArray,
    key: IndexArray,
    *,
    sign: int = 1,
    affine: Affine = IDENTITY,
    beam: int = 128,
    null_penalty: float = 2.0,
    gain_floor: float = 1.0,
    skip_rule: bool = False,
    rule_q: float = 1.0,
) -> tuple[IndexArray, BoolArray, float]:
    """Beam-search decode. Returns (plaintext without nulls, null mask over ``ct``, objective).

    The objective is the beam's own score per ciphertext rune: floored quadgram gains over
    uniform text minus ``null_penalty`` per filler. Comparable across keys for the same
    ciphertext, and deleting a rune never raises it locally.

    With ``skip_rule`` the keystream also follows the skip-if-same rule (:mod:`lplab.skiprule`)
    on the *real* ciphertext, with fillers inserted afterwards: a key element is burned exactly
    where using it would have repeated the previous real rune. A rune that equals the previous
    real rune is then a filler, the re-encryption after a skip (the rule checks only the first
    try, so the second may repeat), or, if ``rule_q`` < 1, a rule miss.
    """
    if key.size < (2 if skip_rule else 1) * ct.size + 1:
        raise ValueError("key too short for this ciphertext")
    if not 0.0 < rule_q <= 1.0:
        raise ValueError("rule_q must be in (0, 1]")
    cond, uni = _conditional()
    k = key.astype(np.int64)
    n = ct.size
    miss = float(np.log10(1.0 - rule_q)) if rule_q < 1.0 else -np.inf
    take = float(np.log10(rule_q))
    # beam state: key pointer, last three emitted runes, emitted count (capped at 3),
    # previous real ciphertext rune (N = none yet), score
    J = np.zeros(1, dtype=np.int64)
    Hs = np.zeros((1, 3), dtype=np.int64)
    L = np.zeros(1, dtype=np.int64)
    R = np.full(1, N, dtype=np.int64)
    S = np.zeros(1, dtype=np.float64)
    parents: list[npt.NDArray[np.int64]] = []
    actions: list[npt.NDArray[np.bool_]] = []  # True = null
    emits: list[npt.NDArray[np.int64]] = []

    def gain_for(p: npt.NDArray[np.int64]) -> npt.NDArray[np.float64]:
        q_idx = ((Hs[:, 0] * N + Hs[:, 1]) * N + Hs[:, 2]) * N + p
        logp = np.where(L >= 3, cond[q_idx], uni[p])
        return np.maximum(logp - _UNIFORM, -gain_floor)

    for i in range(n):
        c = int(ct[i])
        idx = np.arange(J.size)
        x = (c - sign * k[J]) % N
        p = (affine.a * x + affine.b) % N
        consume_s = S + gain_for(p)
        blocks_J, blocks_H, blocks_L, blocks_R, blocks_S = (
            [J + 1],
            [],
            [np.minimum(L + 1, 3)],
            [],
            [],
        )
        blocks_H.append(np.column_stack([Hs[:, 1], Hs[:, 2], p]))
        blocks_R.append(np.full(J.size, c))
        if skip_rule:
            # a real rune equal to the previous real rune breaks the rule: filler or a miss
            consume_s = np.where(c == R, consume_s + miss, consume_s)
        blocks_S.append(consume_s)
        par, nul, emt = [idx], [np.zeros(J.size, bool)], [p]
        if skip_rule:
            x2 = (c - sign * k[J + 1]) % N
            ok = ((x2 + sign * k[J]) % N == R) & (R != N)
            if ok.any():
                p2 = (affine.a * x2 + affine.b) % N
                blocks_J.append(J[ok] + 2)
                blocks_H.append(np.column_stack([Hs[ok, 1], Hs[ok, 2], p2[ok]]))
                blocks_L.append(np.minimum(L[ok] + 1, 3))
                blocks_R.append(np.full(int(ok.sum()), c))
                blocks_S.append((S + gain_for(p2) + take)[ok])
                par.append(idx[ok])
                nul.append(np.zeros(int(ok.sum()), bool))
                emt.append(p2[ok])
        # filler: no key, no output, previous real rune unchanged
        blocks_J.append(J)
        blocks_H.append(Hs)
        blocks_L.append(L)
        blocks_R.append(R)
        blocks_S.append(S - null_penalty)
        par.append(idx)
        nul.append(np.ones(J.size, bool))
        emt.append(np.full(J.size, -1))
        cJ, cH, cL = np.concatenate(blocks_J), np.concatenate(blocks_H), np.concatenate(blocks_L)
        cR, cS = np.concatenate(blocks_R), np.concatenate(blocks_S)
        parent, is_null, emit = np.concatenate(par), np.concatenate(nul), np.concatenate(emt)
        live = np.isfinite(cS)
        # dedup identical states (keep the best score), then keep the top ``beam``
        # R only matters under the rule; leaving it out otherwise keeps the plain path unchanged
        r_key = cR if skip_rule else 0
        state = ((((cJ * N + cH[:, 0]) * N + cH[:, 1]) * N + cH[:, 2]) * 4 + cL) * (N + 1) + r_key
        order = np.argsort(-np.where(live, cS, -np.inf), kind="stable")
        order = order[live[order]]
        _, first = np.unique(state[order], return_index=True)
        keep = order[first]
        keep = keep[np.argsort(-cS[keep], kind="stable")][:beam]
        J, Hs, L, R, S = cJ[keep], cH[keep], cL[keep], cR[keep], cS[keep]
        parents.append(parent[keep])
        actions.append(is_null[keep])
        emits.append(emit[keep])
    # backtrack from the best final state
    mask = np.zeros(n, dtype=np.bool_)
    out: list[int] = []
    b = 0  # beams are sorted, so index 0 is the best
    for i in range(n - 1, -1, -1):
        if actions[i][b]:
            mask[i] = True
        else:
            out.append(int(emits[i][b]))
        b = int(parents[i][b])
    objective = float(S[0]) / max(n, 1)
    return np.asarray(out[::-1], dtype=np.uint8), mask, objective


def insert_fillers(
    ct: IndexArray, *, rate: float, rng: np.random.Generator
) -> tuple[IndexArray, BoolArray]:
    """Insert random filler runes *after* encryption (before each rune with prob ``rate``)."""
    out: list[int] = []
    mask: list[bool] = []
    for v in ct.tolist():
        if rng.random() < rate:
            out.append(int(rng.integers(0, N)))
            mask.append(True)
        out.append(int(v))
        mask.append(False)
    return np.asarray(out, dtype=np.uint8), np.asarray(mask, dtype=np.bool_)


def strip_bounds(bounds: Sequence[tuple[int, int]], mask: BoolArray) -> list[tuple[int, int]]:
    """Word bounds over ciphertext positions -> bounds over the plaintext with nulls removed."""
    before = np.concatenate([[0], np.cumsum(~mask)])
    return [(int(before[s]), int(before[e])) for s, e in bounds]


def with_nulls_in_place(ct: IndexArray, pt: IndexArray, mask: BoolArray) -> IndexArray:
    """Full-length array for rendering: plaintext at kept positions, ciphertext at nulls."""
    out = ct.copy()
    out[~mask] = pt
    return out


def pad_words(
    words: Sequence[IndexArray], *, per_word: float, rng: np.random.Generator
) -> list[IndexArray]:
    """Insert Poisson(per_word) random runes at random positions in each word."""
    out = []
    for w in words:
        w2 = w.copy()
        for _ in range(int(rng.poisson(per_word))):
            w2 = np.insert(w2, int(rng.integers(0, w2.size + 1)), int(rng.integers(0, N)))
        out.append(w2.astype(np.uint8))
    return out


def two_rune_share(words: Sequence[IndexArray]) -> float:
    return float(np.mean([w.size == 2 for w in words])) if words else 0.0
