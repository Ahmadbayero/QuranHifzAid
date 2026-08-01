import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from inference import InferenceSession
from protocol import MessageType, SessionState
from quran_index import QuranIndex


def _session() -> InferenceSession:
    session = InferenceSession(QuranIndex())
    session.start(1)
    return session


def _lock_at_rahman(session: InferenceSession) -> None:
    events = session.accept_hypothesis(1, "الرحمن", final=True)
    assert any(event.type == MessageType.POSITION for event in events)
    assert session.state == SessionState.LOCKED
    session.accept_hypothesis(1, "علم القران خلق الانسان", final=True)


def test_far_redetect_is_blocked_and_recites_current_ayah():
    session = _session()
    _lock_at_rahman(session)
    pos_before = session.tracker.pos

    events = session.accept_hypothesis(1, "قل هو الله احد", final=True)

    assert any(event.type == MessageType.ERROR and event.payload["detail"] == "session_jump_blocked" for event in events)
    correction = next(event for event in events if event.type == MessageType.CORRECTION)
    assert correction.payload["surah"] == 55
    assert not any(
        event.type == MessageType.POSITION and event.payload["surah"] != 55 for event in events
    )
    assert session.state == SessionState.CORRECTING
    assert session.tracker.pos == pos_before

    resume = session.correction_ended(1)
    assert session.state == SessionState.LOCKED
    assert any(event.type == MessageType.STATE for event in resume)


def test_fresh_lock_outside_window_rolls_back_and_recites_current_ayah():
    session = _session()
    _lock_at_rahman(session)
    pos_before = session.tracker.pos
    # Simulate a LOST alignment: tracker unlocked, session window intact.
    session.tracker.locked = False
    session.tracker.confidence = 0.0

    events = session.accept_hypothesis(1, "قل هو الله احد", final=True)

    assert any(event.type == MessageType.ERROR and event.payload["detail"] == "session_jump_blocked" for event in events)
    correction = next(event for event in events if event.type == MessageType.CORRECTION)
    assert correction.payload["surah"] == 55
    assert not any(event.type == MessageType.POSITION for event in events)
    assert session.tracker.pos == pos_before


def test_nearby_lock_within_window_still_recovers():
    session = _session()
    _lock_at_rahman(session)
    session.tracker.locked = False
    session.tracker.confidence = 0.0

    events = session.accept_hypothesis(1, "الرحمن علم القران خلق الانسان", final=True)

    assert any(event.type == MessageType.POSITION for event in events)
    assert not any(event.type == MessageType.ERROR for event in events)
