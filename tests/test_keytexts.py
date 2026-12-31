"""Long running-key texts (KJV, Blake, ...) screened at anchor offsets under the lead model."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from lplab import corpus, keytexts, nulls, skiprule
from lplab.gematria import latin_to_indices


def _synthetic_text() -> tuple[np.ndarray, np.ndarray]:
    """A non-repeating 'book': each solved page once, anchored every 37 runes, so every
    anchor's key stream is distinct and the planted one has to win on merit, not on ties."""
    text = np.concatenate([corpus.load_solution(n).runes for n in corpus.SOLVED])
    anchors = np.arange(0, text.size - 800, 37, dtype=np.int64)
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


def test_empty_verse_does_not_leave_a_duplicate_anchor() -> None:
    _, anchors = keytexts.parse_text("1:1 In the\n1:2 \n1:3 And", style="verses")
    assert anchors.tolist() == [0, 4]


def test_parse_lines_marks_nonempty_line_starts() -> None:
    raw = "Tyger Tyger burning bright\n\nIn the forests of the night\n"
    _, anchors = keytexts.parse_text(raw, style="lines")
    assert len(anchors) == 2


def test_synthetic_anchors_have_distinct_key_streams() -> None:
    text, anchors = _synthetic_text()
    heads = {text[a : a + 120].tobytes() for a in anchors}
    assert len(heads) == anchors.size


@pytest.mark.parametrize("idx,seed", [(7, 1), (20, 4), (40, 6)])
def test_screen_ranks_the_planted_anchor_strictly_first(idx: int, seed: int) -> None:
    text, anchors = _synthetic_text()
    true = int(anchors[idx])
    ct, _ = _plant(text, true, seed=seed)
    ranked = keytexts.screen(ct, text, anchors, prefix=60, beam=16, skip_rule=True)
    assert ranked[0][1] == true
    assert ranked[0][0] > ranked[1][0] + 0.1  # a clear margin, not a tie-break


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
    assert true + 2 * ct.size + 2 <= text.size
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


def test_cli_build_fails_loudly_when_no_known_texts(tmp_path: Path) -> None:
    from lplab import cli

    assert cli.main(["keytexts", "build", "--corpus", str(tmp_path)]) == 1


def test_screen_score_is_not_biased_toward_short_decodes() -> None:
    # regression: a plain mean over kept runes preferred decodes that dropped many runes
    # measured through screen() itself, so the test exercises the ranking the sweep uses
    text, anchors = _synthetic_text()
    ct = corpus.load("p54-55").runes[:60]
    ranked = keytexts.screen(ct, text, anchors[:60], prefix=60, beam=16, skip_rule=True)
    kept = {
        off: nulls.decode(ct, text[off : off + 122], beam=16, skip_rule=True)[0].size
        for _, off in ranked
    }
    scores = [s for s, _ in ranked]
    assert float(np.corrcoef(scores, [kept[o] for _, o in ranked])[0, 1]) > -0.2


def test_screen_skips_anchors_without_enough_key_text_for_the_whole_section() -> None:
    # regression: an anchor near the end of a text passed the prefix screen, then the
    # full decode of the section raised "key text too short"
    text, anchors = _synthetic_text()
    ct = corpus.load("p54-55").runes
    late = np.array([text.size - 2 * ct.size], dtype=np.int64)
    assert keytexts.screen(ct, text, late, prefix=60, beam=8) == []
    for _, off in keytexts.screen(ct, text, anchors[:20], prefix=60, beam=8):
        keytexts.decode_at(ct, text, off, beam=8)  # must not raise


# --- prose texts (Self-Reliance) --------------------------------------------------------


def test_sentence_style_anchors_every_sentence_start() -> None:
    raw = "Trust thyself. Every heart vibrates\nto that iron string! Accept the place?\n\nGreat men"
    _, anchors = keytexts.parse_text(raw, style="sentences")
    starts = [0]
    for sent in ["Trust thyself", "Every heart vibrates to that iron string", "Accept the place"]:
        starts.append(starts[-1] + latin_to_indices(sent).size)
    assert anchors.tolist() == starts


def test_strip_gutenberg_keeps_only_the_book_body() -> None:
    raw = (
        "The Project Gutenberg eBook of Essays\nLicense blah\n"
        "*** START OF THE PROJECT GUTENBERG EBOOK ESSAYS ***\nBody text here.\n"
        "*** END OF THE PROJECT GUTENBERG EBOOK ESSAYS ***\nMore license\n"
    )
    assert keytexts.strip_gutenberg(raw).strip() == "Body text here."


def test_extract_section_takes_the_last_heading_occurrence_up_to_the_next() -> None:
    raw = (
        "CONTENTS\nSELF-RELIANCE\nCOMPENSATION\n\n"
        "SELF-RELIANCE\nTrust thyself.\n\nCOMPENSATION\nEver since"
    )
    body = keytexts.extract_section(raw, "SELF-RELIANCE", "COMPENSATION")
    assert body.strip() == "Trust thyself."


def test_self_reliance_is_a_known_text_with_sentence_anchors() -> None:
    assert keytexts.KEYTEXTS["self-reliance"] == "sentences"


def test_extract_section_raises_when_heading_only_in_contents_or_end_missing() -> None:
    with pytest.raises(ValueError):
        keytexts.extract_section("CONTENTS\nSELF-RELIANCE\nCOMPENSATION", "SELF-RELIANCE",
                                 "COMPENSATION")  # fmt: skip
    with pytest.raises(ValueError):
        keytexts.extract_section("SELF-RELIANCE\nTrust thyself.\n", "SELF-RELIANCE", "COMPENSATION")


def test_prepare_self_reliance_is_the_documented_recipe() -> None:
    raw = (
        "header\n*** START OF THE PROJECT GUTENBERG EBOOK ESSAYS ***\n"
        "CONTENTS\n  II. SELF-RELIANCE\n  III. COMPENSATION\n\n"
        "II.\nSELF-RELIANCE\n\nEpigraph verse here.\n\nSELF-RELIANCE\n\n"
        "I read the other day. The triumph of principles.\n\n\n\nIII.\nCOMPENSATION\nEver\n"
        "*** END OF THE PROJECT GUTENBERG EBOOK ESSAYS ***\nlicense\n"
    )
    body = keytexts.prepare_self_reliance(raw)
    assert body.split()[:2] == ["I", "read"]
    assert body.split()[-1] == "principles."
    assert "Epigraph" not in body and "III" not in body


def test_hypothesis_fingerprint_changes_with_transliteration_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # results cached under the old (fused) spelling must not be reused for the same params
    from lplab import hypotheses as H

    h = H.VigenereKeyH(page="p0-2", keys=["THE PRIMES ARE SACRED"])
    current = h.fingerprint()
    monkeypatch.setattr(H, "TRANSLIT_VERSION", 1)
    assert h.fingerprint() != current
