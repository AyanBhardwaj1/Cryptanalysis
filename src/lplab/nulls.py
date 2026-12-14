"""Filler (null) runes: junk inserted into the ciphertext that consumes no key and carries no
plaintext.

Why: the unsolved pages have 15.5% two-rune words against ~23% in English, and one fitted
model is ~0.4 inserted runes per word (see reports/). Most public decoders can't represent a
rune that is simply not there in the plaintext, so this direction is barely tested.

Decoding is a beam search over ciphertext positions. At each rune a hypothesis either
*consumes* it (decrypts with the next key element) or marks it a *null* (no key, no output).
Scores are conditional quadgram gains over uniform text. Each consumed rune's gain is floored
at ``-gain_floor`` and every null costs ``null_penalty`` > ``gain_floor``, so deleting a rune
never pays by itself: a null only wins when it realigns the key and the text after it turns
into English. That keeps wrong keys from deleting their way to plausible output.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import cache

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
    *,
    sign: int = 1,
    affine: Affine = IDENTITY,
    beam: int = 128,
    null_penalty: float = 2.0,
    gain_floor: float = 1.0,
) -> tuple[IndexArray, BoolArray]:
    """Beam-search decode. Returns (plaintext without nulls, null mask over ``ct``)."""
    if key.size < ct.size + 1:
        raise ValueError("key must be at least len(ct) + 1 runes")
    cond, uni = _conditional()
    k = key.astype(np.int64)
    n = ct.size
    # beam state: key pointer, last three emitted runes, number emitted (capped at 3), score
    J = np.zeros(1, dtype=np.int64)
    Hs = np.zeros((1, 3), dtype=np.int64)
    L = np.zeros(1, dtype=np.int64)
    S = np.zeros(1, dtype=np.float64)
    parents: list[npt.NDArray[np.int64]] = []
    actions: list[npt.NDArray[np.bool_]] = []  # True = null
    emits: list[npt.NDArray[np.int64]] = []
    for i in range(n):
        x = (int(ct[i]) - sign * k[J]) % N
        p = (affine.a * x + affine.b) % N
        q_idx = ((Hs[:, 0] * N + Hs[:, 1]) * N + Hs[:, 2]) * N + p
        logp = np.where(L >= 3, cond[q_idx], uni[p])
        gain = np.maximum(logp - _UNIFORM, -gain_floor)
        # consume candidates, then null candidates
        cJ = np.concatenate([J + 1, J])
        cH = np.concatenate([np.column_stack([Hs[:, 1], Hs[:, 2], p]), Hs])
        cL = np.concatenate([np.minimum(L + 1, 3), L])
        cS = np.concatenate([S + gain, S - null_penalty])
        parent = np.concatenate([np.arange(J.size), np.arange(J.size)])
        is_null = np.concatenate([np.zeros(J.size, bool), np.ones(J.size, bool)])
        emit = np.concatenate([p, np.full(J.size, -1)])
        # dedup identical states (keep the best score), then keep the top ``beam``
        state = (((cJ * N + cH[:, 0]) * N + cH[:, 1]) * N + cH[:, 2]) * 4 + cL
        order = np.argsort(-cS, kind="stable")
        _, first = np.unique(state[order], return_index=True)
        keep = order[first]
        keep = keep[np.argsort(-cS[keep], kind="stable")][:beam]
        J, Hs, L, S = cJ[keep], cH[keep], cL[keep], cS[keep]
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
    return np.asarray(out[::-1], dtype=np.uint8), mask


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
