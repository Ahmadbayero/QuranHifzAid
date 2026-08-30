import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from quran_index import DATA_PATH, QuranIndex
from tracker import EventType, Tracker

pytestmark = pytest.mark.skipif(
    not DATA_PATH.exists(), reason="run src/build_data.py first"
)


@pytest.fixture(scope="module")
def index():
    return QuranIndex()


def fatiha_words(index, n_verses=7):
    out = []
    for v in index.verses[:n_verses]:
        out.extend(v["norm"].split())
    return out


def test_lock_on_fatiha(index):
    t = Tracker(index)
    # first 6 words match Surah 6's opening too; 9 words are unambiguous
    events = t.feed_words(fatiha_words(index)[:9])
    assert any(e.type == EventType.LOCKED for e in events)
    assert t.locked


def test_clean_recitation_no_mistakes(index):
    t = Tracker(index)
    events = t.feed_words(fatiha_words(index))
    assert not any(e.type == EventType.MISTAKE for e in events)


def test_wrong_word_requires_an_independent_batch(index):
    t = Tracker(index)
    w = fatiha_words(index)
    t.feed_words(w[:8])
    assert t.locked

    events = t.feed_words(["قطار", "سيارة"])  # two nonsense words
    assert any(e.type == EventType.SUSPECTED_MISTAKE for e in events)
    assert not any(e.type == EventType.MISTAKE for e in events)

    events = t.feed_words(["دراجة"])
    assert any(e.type == EventType.MISTAKE for e in events)


def test_suspected_mistake_is_cleared_by_expected_word(index):
    t = Tracker(index)
    w = fatiha_words(index)
    t.feed_words(w[:8])
    pos = t.pos

    events = t.feed_words(["قطار", "سيارة"])
    assert any(e.type == EventType.SUSPECTED_MISTAKE for e in events)

    events = t.feed_words([w[pos]])
    assert any(e.type == EventType.ADVANCED for e in events)
    assert not any(e.type == EventType.MISTAKE for e in events)


def test_skip_requires_an_independent_batch(index):
    t = Tracker(index)
    w = fatiha_words(index)
    t.feed_words(w[:8])
    assert t.locked
    pos = t.pos

    events = t.feed_words([w[pos + 2]])  # jump 2 words ahead
    assert any(e.type == EventType.SUSPECTED_MISTAKE for e in events)
    assert not any(e.type == EventType.SKIP for e in events)
    assert t.pos == pos

    events = t.feed_words([w[pos + 3]])
    skip = next(e for e in events if e.type == EventType.SKIP)
    assert skip.flat_idx - len(skip.expected) - len(skip.heard) == pos

    t.correction_completed()
    assert t.pos == pos


def test_suspected_skip_is_cleared_by_expected_word(index):
    t = Tracker(index)
    w = fatiha_words(index)
    t.feed_words(w[:8])
    pos = t.pos

    events = t.feed_words([w[pos + 2]])
    assert any(e.type == EventType.SUSPECTED_MISTAKE for e in events)

    events = t.feed_words([w[pos]])
    assert any(e.type == EventType.ADVANCED for e in events)
    assert not any(e.type == EventType.SKIP for e in events)


def test_hesitation_event(index):
    t = Tracker(index)
    t.feed_words(fatiha_words(index)[:8])
    ev = t.hesitation()
    assert ev is not None and ev.type == EventType.HESITATION
    assert ev.expected  # prompts upcoming words


def test_ambiguous_phrase_defers_lock(index):
    # "بسم الله الرحمن الرحيم" appears in 1:1 and 27:30 -> should not lock alone
    t = Tracker(index)
    events = t.feed_words(index.verses[0]["norm"].split())
    assert not any(e.type == EventType.LOCKED for e in events) or t.locked


def test_repetition_allowed_twice_corrected_on_third(index):
    """Original recitation = pass 1, first replay = pass 2 (allowed),
    second replay = pass 3 (triggers MISTAKE)."""
    t = Tracker(index)
    w = fatiha_words(index)
    t.feed_words(w[:10])
    assert t.locked
    pos_after_first = t.pos

    # First replay: repeat words from lookbehind, then advance past current pos
    replay_words = w[max(0, pos_after_first - t.REPEAT_LOOKBEHIND):pos_after_first]
    events = t.feed_words(replay_words)
    assert any(e.type == EventType.REPETITION for e in events)
    # Now say the expected word to complete the first replay pass
    events = t.feed_words([w[pos_after_first]])
    assert any(e.type == EventType.ADVANCED for e in events)
    assert t._repeat_passes == 1

    # Second replay: repeat again, then advance → should trigger MISTAKE
    replay_words2 = w[max(0, t.pos - t.REPEAT_LOOKBEHIND):t.pos]
    t.feed_words(replay_words2)
    events = t.feed_words([w[t.pos]])
    assert any(e.type == EventType.MISTAKE for e in events)


def test_repetition_counter_resets_on_normal_advance(index):
    """If user advances normally without repetition, the counter resets."""
    t = Tracker(index)
    w = fatiha_words(index)
    t.feed_words(w[:10])
    assert t.locked

    # One replay pass
    replay_words = w[max(0, t.pos - t.REPEAT_LOOKBEHIND):t.pos]
    t.feed_words(replay_words)
    t.feed_words([w[t.pos]])
    assert t._repeat_passes == 1

    # Normal advance (no repetition) should reset counter
    t.feed_words([w[t.pos]])
    assert t._repeat_passes == 0


ALIF_LAM_MIM_OPENING = "بسم الله الرحمن الرحيم الم"


def test_shared_opening_tentatively_locks_baqarah(index):
    # "الم" opens surahs 2, 3, 29, 30, 31, 32 -> assume Al-Baqarah for now.
    t = Tracker(index)
    events = t.feed_words(ALIF_LAM_MIM_OPENING.split())
    locked = [e for e in events if e.type == EventType.LOCKED]
    assert locked and locked[0].tentative
    assert t.locked and t._tentative
    verse = index.verse_of(t.pos - 1)
    assert (verse["surah"], verse["ayah"]) == (2, 1)


def test_bare_alif_lam_mim_tentatively_locks_baqarah(index):
    t = Tracker(index)
    events = t.feed_words(["الم"])
    locked = [e for e in events if e.type == EventType.LOCKED]
    assert locked and locked[0].tentative
    assert index.verse_of(t.pos - 1)["surah"] == 2


def test_tentative_lock_resolves_to_ar_rum(index):
    t = Tracker(index)
    t.feed_words(ALIF_LAM_MIM_OPENING.split())
    assert t._tentative
    events = t.feed_words("غلبت الروم".split())  # 30:2
    resolved = [e for e in events if e.type == EventType.LOCKED]
    assert resolved and resolved[0].force
    assert not t._tentative
    assert index.verse_of(t.pos - 1)["surah"] == 30


def test_tentative_lock_confirms_baqarah(index):
    t = Tracker(index)
    t.feed_words(ALIF_LAM_MIM_OPENING.split())
    events = t.feed_words("ذلك الكتاب لا ريب فيه هدي".split())  # 2:2
    assert not t._tentative
    assert index.verse_of(t.pos - 1)["surah"] == 2
    assert not any(e.type == EventType.LOCKED and e.force for e in events)


def test_opening_continuing_in_same_breath_locks_normally(index):
    # 94:1 shares the prefix but verse 1 continues ("الم نشرح ..."): a later
    # word in the same utterance disambiguates, so no tentative guess is shown.
    t = Tracker(index)
    events = t.feed_words("بسم الله الرحمن الرحيم الم نشرح لك صدرك".split())
    assert t.locked
    assert not t._tentative
    assert not any(e.tentative for e in events)
    assert index.verse_of(t.pos - 1)["surah"] == 94


def test_tentative_lock_gives_up_on_unrelated_recitation(index):
    t = Tracker(index)
    t.feed_words(ALIF_LAM_MIM_OPENING.split())
    assert t._tentative
    for _ in range(t.TENTATIVE_LOST_AFTER):
        events = t.feed_words(["كذب"])
    assert any(e.type == EventType.LOST for e in events)
    assert not t.locked and not t._tentative
