import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from inference import InferenceSession
from protocol import MessageType, SessionState
from quran_index import QuranIndex
from streaming import HypothesisStabilizer


def test_stabilizer_emits_overlapping_words_once():
    stabilizer = HypothesisStabilizer(confirmations=2)
    assert stabilizer.update(["بسم", "الله"]) == []
    assert stabilizer.update(["بسم", "الله", "الرحمن"]) == ["بسم", "الله"]
    assert stabilizer.update(["بسم", "الله", "الرحمن", "الرحيم"]) == ["الرحمن"]
    assert stabilizer.update(["بسم", "الله", "الرحمن", "الرحيم", "الحمد"]) == ["الرحيم"]
    assert stabilizer.update(["الرحمن", "الرحيم", "الحمد", "لله"], final=True) == ["الحمد", "لله"]
    assert stabilizer.committed == ("بسم", "الله", "الرحمن", "الرحيم", "الحمد", "لله")


def test_stale_epoch_is_ignored():
    session = InferenceSession(QuranIndex())
    session.start(4)
    assert session.accept_hypothesis(3, "الحمد لله رب العالمين", final=True) == []


def test_session_uses_canonical_payload_after_lock():
    index = QuranIndex()
    session = InferenceSession(index)
    session.start(1)
    words = []
    for verse in index.verses[:3]:
        words.extend(verse["norm"].split())
    events = session.accept_hypothesis(1, " ".join(words), final=True)
    positions = [event for event in events if event.type == MessageType.POSITION]
    assert positions
    assert positions[0].payload["text"]
    assert session.state == SessionState.LOCKED


def test_mistake_does_not_block_tracking():
    index = QuranIndex()
    session = InferenceSession(index)
    session.start(2)
    words = []
    for verse in index.verses[:3]:
        words.extend(verse["norm"].split())
    session.accept_hypothesis(2, " ".join(words), final=True)
    events = session.accept_hypothesis(2, "قطار سياره", final=True)
    assert sum(event.type == MessageType.CONFIRMED_MISTAKE for event in events) == 0
    assert sum(event.type == MessageType.CORRECTION for event in events) == 0
    assert session.state != SessionState.CORRECTING
    assert session.accept_hypothesis(2, "خطا جديد", final=True) != [] or session.state in {
        SessionState.LOCKED,
        SessionState.LOST,
    }


def test_correction_completion_rotates_epoch():
    index = QuranIndex()
    session = InferenceSession(index)
    session.start(7)
    session.state = SessionState.CORRECTING
    events = session.correction_ended(7)
    assert session.epoch == 8
    assert session.state == SessionState.LOCKED
    assert events[0].epoch == 8
