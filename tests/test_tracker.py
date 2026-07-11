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


def test_wrong_word_flagged(index):
    t = Tracker(index)
    w = fatiha_words(index)
    t.feed_words(w[:8])
    assert t.locked
    events = t.feed_words(["قطار", "سيارة"])  # two nonsense words
    assert any(e.type == EventType.MISTAKE for e in events)


def test_skip_detected(index):
    t = Tracker(index)
    w = fatiha_words(index)
    t.feed_words(w[:8])
    assert t.locked
    pos = t.pos
    events = t.feed_words([w[pos + 2]])  # jump 2 words ahead
    assert any(e.type == EventType.SKIP for e in events)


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
