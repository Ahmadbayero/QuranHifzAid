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
    assert positions[0].payload["next_verse"]
    assert positions[0].payload["next_verse"]["text"]
    assert session.state == SessionState.LOCKED


def test_mismatch_does_not_enter_correction_or_block_asr():
    index = QuranIndex()
    session = InferenceSession(index)
    session.start(2)
    words = []
    for verse in index.verses[:3]:
        words.extend(verse["norm"].split())
    session.accept_hypothesis(2, " ".join(words), final=True)
    events = session.accept_hypothesis(2, "قطار سياره", final=True)
    assert any(event.type == MessageType.SUSPECTED_MISTAKE for event in events)
    assert not any(event.type == MessageType.CORRECTION for event in events)
    assert session.state == SessionState.LOCKED

    events = session.accept_hypothesis(2, "قطار سياره", final=True)
    assert any(event.type == MessageType.CONFIRMED_MISTAKE for event in events)
    correction = next(event for event in events if event.type == MessageType.CORRECTION)
    assert correction.payload["audio_url"]
    assert session.state == SessionState.CORRECTING

    assert session.accept_hypothesis(2, "الحمد لله", final=True) == []
    resumed = session.correction_ended(2)
    assert session.state == SessionState.LOCKED
    assert resumed[0].epoch == 2

    # After correction, tracking resumes at the mistake position.
    # Feeding the correct word should advance normally.
    correction_pos = session.correction_position
    correct_word = index.word_at(correction_pos)
    events = session.accept_hypothesis(2, correct_word, final=True)
    assert any(event.type == MessageType.POSITION for event in events)
    assert session.state == SessionState.LOCKED


def test_session_redetects_when_recitation_jumps_to_new_surah():
    index = QuranIndex()
    session = InferenceSession(index)
    session.start(3)

    initial_events = session.accept_hypothesis(3, "قل هو الله احد", final=True)
    initial_position = next(event for event in initial_events if event.type == MessageType.POSITION)
    assert initial_position.payload["surah"] == 112

    jumped_events = session.accept_hypothesis(3, "والفجر وليال عشر والشفع والوتر", final=True)
    assert not any(event.type == MessageType.POSITION for event in jumped_events)
    assert any(event.type == MessageType.ERROR for event in jumped_events)
    assert jumped_events[-1].payload["detail"] == "session_jump_blocked"
    correction = next(event for event in jumped_events if event.type == MessageType.CORRECTION)
    assert correction.payload["surah"] == 112
    assert session.state == SessionState.CORRECTING

    session.start(4)
    restarted_events = session.accept_hypothesis(4, "والفجر وليال عشر والشفع والوتر", final=True)
    restarted_position = next(event for event in restarted_events if event.type == MessageType.POSITION)
    assert restarted_position.payload["surah"] == 89
    assert session.state == SessionState.LOCKED


def test_skip_across_ayah_triggers_correction():
    index = QuranIndex()
    session = InferenceSession(index)
    session.start(5)

    setup_words = []
    for v in index.verses:
        if v["surah"] == 96 and v["ayah"] in (1, 2):
            setup_words.extend(v["norm"].split())
            if v["ayah"] == 2:
                break
    session.accept_hypothesis(5, " ".join(setup_words), final=True)
    assert session.state == SessionState.LOCKED

    verse4 = next(v for v in index.verses if v["surah"] == 96 and v["ayah"] == 4)
    jump_word = verse4["norm"].split()[0]
    events = session.accept_hypothesis(5, f"{jump_word} علم بالقلم", final=True)
    assert any(e.type == MessageType.SUSPECTED_MISTAKE for e in events)
    assert not any(e.type == MessageType.CORRECTION for e in events)

    events = session.accept_hypothesis(5, "علم بالقلم", final=True)
    assert any(e.type == MessageType.CONFIRMED_MISTAKE for e in events)
    correction = next(e for e in events if e.type == MessageType.CORRECTION)
    assert correction.payload["audio_url"]
    assert session.state == SessionState.CORRECTING

    assert session.accept_hypothesis(5, "اقرا", final=True) == []

    resumed = session.correction_ended(5)
    assert session.state == SessionState.LOCKED
    assert resumed[0].epoch == 5

    # After correction, tracking resumes at the skip position.
    correction_pos = session.correction_position
    correct_word = index.word_at(correction_pos)
    events = session.accept_hypothesis(5, correct_word, final=True)
    assert any(event.type == MessageType.POSITION for event in events)
    assert session.state == SessionState.LOCKED


def test_correction_ended_resumes_tracking_without_epoch_rotation():
    index = QuranIndex()
    session = InferenceSession(index)
    session.start(7)
    session.state = SessionState.CORRECTING
    session.correction_position = 5
    events = session.correction_ended(7)
    assert session.epoch == 7
    assert session.state in (SessionState.LOCKED, SessionState.LISTENING)
    assert events[0].epoch == 7


def test_stabilizer_resets_after_final_utterance():
    """After a final ASR job, the stabilizer resets so the next utterance
    starts fresh — this allows backtracking without dedup issues."""
    index = QuranIndex()
    session = InferenceSession(index)
    session.start(1)
    words = []
    for verse in index.verses[:3]:
        words.extend(verse["norm"].split())
    session.accept_hypothesis(1, " ".join(words), final=True)
    assert session.state == SessionState.LOCKED
    # Stabilizer should be reset after final job
    assert len(session.stabilizer.committed) == 0

    # Next utterance: saying the word at the current tracker position
    # should produce a POSITION event (stabilizer is fresh, no dedup issues)
    current_pos = session.tracker.pos
    correct_word = index.word_at(current_pos)
    events = session.accept_hypothesis(1, correct_word, final=True)
    assert any(e.type == MessageType.POSITION for e in events)


def test_correction_ended_discards_stale_audio():
    """correction_ended should not rotate epoch — stale jobs from during
    correction are skipped by run_transcription, not by epoch mismatch."""
    index = QuranIndex()
    session = InferenceSession(index)
    session.start(2)
    words = []
    for verse in index.verses[:3]:
        words.extend(verse["norm"].split())
    session.accept_hypothesis(2, " ".join(words), final=True)
    events = session.accept_hypothesis(2, "قطار سياره", final=True)
    assert any(event.type == MessageType.SUSPECTED_MISTAKE for event in events)
    session.accept_hypothesis(2, "قطار سياره", final=True)
    assert session.state == SessionState.CORRECTING

    # Audio during CORRECTING state should be ignored
    assert session.accept_hypothesis(2, "الحمد لله", final=True) == []

    # correction_ended resumes tracking at same epoch
    resumed = session.correction_ended(2)
    assert session.epoch == 2
    assert session.state == SessionState.LOCKED
