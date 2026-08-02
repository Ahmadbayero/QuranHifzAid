import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from inference import InferenceSession
from protocol import MessageType, SessionState
from quran_index import QuranIndex
from tracker import Tracker, EventType


def _session() -> InferenceSession:
    session = InferenceSession(QuranIndex())
    session.start(1)
    return session


def _lock_at_rahman(session: InferenceSession) -> None:
    events = session.accept_hypothesis(1, "الرحمن", final=True)
    assert any(event.type == MessageType.POSITION for event in events)
    assert session.state == SessionState.LOCKED
    session.accept_hypothesis(1, "علم القران خلق الانسان", final=True)


def _lock_on_first_verses(session: InferenceSession, n: int = 3) -> int:
    """Lock on the first *n* verses and return the tracker position."""
    words = []
    for verse in session.index.verses[:n]:
        words.extend(verse["norm"].split())
    session.accept_hypothesis(1, " ".join(words), final=True)
    assert session.state == SessionState.LOCKED
    return session.tracker.pos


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


# ------------------------------------------------------------------ re-anchor

def test_reanchor_snaps_to_correct_position():
    """Tracker.reanchor should re-lock when heard words match the canonical
    stream within the local search window."""
    index = QuranIndex()
    tracker = Tracker(index)
    # Simulate a tracker that was at pos=10 but lost alignment.
    tracker.pos = 10
    tracker.locked = False
    # Feed the canonical words at positions 8..12.
    heard = index.expected_words(8, 5)
    assert tracker.reanchor(heard, reference_pos=10)
    assert tracker.locked
    assert tracker.pos == 13  # start + n
    assert tracker._unmatched_streak == 0


def test_reanchor_rejects_short_heard():
    """Re-anchor should not fire on fewer than MIN_LOCK_WORDS."""
    index = QuranIndex()
    tracker = Tracker(index)
    tracker.pos = 10
    tracker.locked = False
    heard = index.expected_words(10, 2)
    assert not tracker.reanchor(heard, reference_pos=10)
    assert not tracker.locked


def test_reanchor_rejects_garbled_audio():
    """Re-anchor should fail when heard words don't match anywhere nearby."""
    index = QuranIndex()
    tracker = Tracker(index)
    tracker.pos = 10
    tracker.locked = False
    assert not tracker.reanchor(["xyz", "abc", "qqq"], reference_pos=10)
    assert not tracker.locked


def test_reanchor_silently_recovers_from_struggling_tracker():
    """When the tracker is unlocked and a final ASR job arrives with words
    that match the canonical stream near the last known position, re-anchor
    should silently re-lock without going through the full detect flow."""
    session = _session()
    pos = _lock_on_first_verses(session, n=3)
    # Simulate the tracker losing alignment (e.g. after a LOST event).
    session.tracker.locked = False
    session.tracker.pos = -1
    session.tracker._detect_buf.clear()
    # Feed canonical words near the last known position — should re-anchor.
    nearby_words = session.index.expected_words(pos, 5)
    events = session.accept_hypothesis(1, " ".join(nearby_words), final=True)
    assert session.tracker.locked
    assert session.tracker._unmatched_streak == 0


# -------------------------------------------------------- correction buffering

def test_correction_buf_reanchors_after_correction():
    """Words spoken during CORRECTING should be buffered and used to
    re-anchor when correction_ended is called."""
    session = _session()
    pos = _lock_on_first_verses(session, n=3)
    # Trigger a mistake to enter CORRECTING.
    events = session.accept_hypothesis(1, "قطار سياره", final=True)
    assert session.state == SessionState.CORRECTING
    # Simulate the user reciting the correct words during correction audio.
    correct_words = session.index.expected_words(pos, 4)
    session.accept_hypothesis(1, " ".join(correct_words), final=True)
    assert session._correction_buf  # buffered, not dropped
    # End correction — should re-anchor using the buffer.
    resume = session.correction_ended(1)
    assert session.state == SessionState.LOCKED
    assert session.tracker.locked
    assert session.tracker._unmatched_streak == 0
    assert not session._correction_buf


def test_correction_buf_empty_falls_back_gracefully():
    """If no words were buffered during correction, correction_ended should
    still resume tracking without crashing."""
    session = _session()
    _lock_on_first_verses(session, n=3)
    events = session.accept_hypothesis(1, "قطار سياره", final=True)
    assert session.state == SessionState.CORRECTING
    assert not session._correction_buf
    resume = session.correction_ended(1)
    assert session.state in (SessionState.LOCKED, SessionState.LISTENING)
    assert any(event.type == MessageType.STATE for event in resume)


# --------------------------------------------------------- LOST_AFTER raised

def test_lost_after_is_10():
    """LOST_AFTER should be 10 to give more tolerance before going LOST."""
    assert Tracker.LOST_AFTER == 10


def test_minor_mishearing_does_not_trigger_lost():
    """A few unmatched words should not cause a LOST event with LOST_AFTER=10.
    Tested at the tracker level to bypass MISTAKE_CONFIRM's early CORRECTING."""
    index = QuranIndex()
    tracker = Tracker(index)
    # Manually lock the tracker at a known position.
    tracker.locked = True
    tracker.pos = 20
    tracker.confidence = 0.9
    # Feed 5 bad words — under LOST_AFTER=10, should not go LOST.
    for w in ["قطار", "سياره", "قطار", "سياره", "قطار"]:
        events = tracker.feed_words([w])
        assert not any(e.type == EventType.LOST for e in events)
    assert tracker.locked  # still locked, just struggling
    assert tracker.unmatched_streak == 5


# -------------------------------------------------- correction loop escape

def test_correction_loop_escape_after_3():
    """After 3 corrections at the same position, the tracker should skip
    past the ayah instead of firing another MISTAKE."""
    index = QuranIndex()
    tracker = Tracker(index)
    tracker.locked = True
    tracker.pos = 20
    tracker.confidence = 0.9
    ayah_end = index.ayah_end_flat_idx(20)

    for correction_round in range(3):
        # Feed 2 bad words to trigger MISTAKE_CONFIRM.
        events = tracker.feed_words(["قطار", "سياره"])
        if correction_round < 2:
            # First 2 rounds: MISTAKE fires.
            assert any(e.type == EventType.MISTAKE for e in events)
            # Simulate correction_ended: reset state but keep position.
            tracker.correction_completed()
        else:
            # 3rd round: should skip past the ayah, not fire MISTAKE.
            assert not any(e.type == EventType.MISTAKE for e in events)
            assert any(e.type == EventType.ADVANCED for e in events)
            assert tracker.pos == ayah_end
            assert tracker._correction_count == 0


def test_correction_count_resets_on_advance():
    """After a successful advance past a corrected position, the correction
    count should reset so future mistakes at new positions work normally."""
    index = QuranIndex()
    tracker = Tracker(index)
    tracker.locked = True
    tracker.pos = 20
    tracker.confidence = 0.9
    # Trigger 2 corrections at pos 20.
    for _ in range(2):
        tracker.feed_words(["قطار", "سياره"])
        tracker.correction_completed()
    # 3rd correction: skip past ayah.
    events = tracker.feed_words(["قطار", "سياره"])
    assert any(e.type == EventType.ADVANCED for e in events)
    assert tracker._correction_count == 0
    # Now feed the correct word at the new position — should advance normally.
    new_pos = tracker.pos
    correct_word = index.word_at(new_pos)
    events = tracker.feed_words([correct_word])
    assert any(e.type == EventType.ADVANCED for e in events)
    assert tracker.pos == new_pos + 1


def test_correction_count_resets_on_different_position():
    """Correction count should reset when a MISTAKE fires at a different position."""
    index = QuranIndex()
    tracker = Tracker(index)
    tracker.locked = True
    tracker.pos = 20
    tracker.confidence = 0.9
    # 1st correction at pos 20.
    tracker.feed_words(["قطار", "سياره"])
    tracker.correction_completed()
    assert tracker._correction_count == 1
    # Advance to a new position by feeding correct words.
    correct_word = index.word_at(20)
    tracker.feed_words([correct_word])
    # Now trigger a MISTAKE at the new position.
    tracker.feed_words(["قطار", "سياره"])
    assert tracker._correction_count == 1  # reset to 1 for the new position
