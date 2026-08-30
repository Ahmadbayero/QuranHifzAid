import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from asr import _transcript_text
from inference import AudioWindowBuffer, InferenceSession, StreamingConfig
from protocol import MessageType, SessionState
from quran_index import QuranIndex
from tracker import Tracker
from vad import FRAME_SAMPLES


def _verse_words(index: QuranIndex, surah: int, ayah: int) -> list[str]:
    verse = next(v for v in index.verses if v["surah"] == surah and v["ayah"] == ayah)
    return verse["norm"].split()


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


def test_lost_recovers_by_local_reanchor():
    session = _session()
    _lock_at_rahman(session)
    session.tracker.locked = False
    session.tracker.confidence = 0.0

    ahead = " ".join(
        word for ayah in (3, 4, 5) for word in _verse_words(session.index, 55, ayah)
    )
    events = session.accept_hypothesis(1, ahead, final=True)

    position = next((event for event in events if event.type == MessageType.POSITION), None)
    assert position is not None
    assert position.payload["surah"] == 55
    assert position.payload["ayah"] >= 4
    assert session.state == SessionState.LOCKED
    assert not any(event.type == MessageType.ERROR for event in events)


def test_recitation_during_correction_reanchors_on_end():
    session = _session()
    _lock_at_rahman(session)
    pos_before = session.tracker.pos

    suspected = session.accept_hypothesis(1, "قل قل", final=True)
    assert session.state == SessionState.LOCKED
    assert any(event.type == MessageType.SUSPECTED_MISTAKE for event in suspected)

    mistake = session.accept_hypothesis(1, "قل قل", final=True)
    assert session.state == SessionState.CORRECTING
    assert any(event.type == MessageType.CORRECTION for event in mistake)

    # User keeps reciting through the correction audio: no events, but recorded.
    ahead = " ".join(
        word for ayah in (3, 4, 5) for word in _verse_words(session.index, 55, ayah)
    )
    during = session.accept_hypothesis(1, ahead, final=True)
    assert during == []

    resumed = session.correction_ended(1)
    position = next((event for event in resumed if event.type == MessageType.POSITION), None)
    assert position is not None
    assert position.payload["surah"] == 55
    assert session.tracker.pos > pos_before
    assert session.state == SessionState.LOCKED


def _trigger_correction(session: InferenceSession) -> int:
    suspected = session.accept_hypothesis(1, "قل قل", final=True)
    assert any(event.type == MessageType.SUSPECTED_MISTAKE for event in suspected)
    events = session.accept_hypothesis(1, "قل قل", final=True)
    assert session.state == SessionState.CORRECTING
    assert any(event.type == MessageType.CORRECTION for event in events)
    return session.correction_position


def test_same_correction_twice_moves_past_the_words():
    session = _session()
    _lock_at_rahman(session)

    pos = _trigger_correction(session)
    session.correction_ended(1)
    assert session.state == SessionState.LOCKED

    # Simulate the tracker re-flagging the same spot (an interim match resets
    # its guard, as in the correction-loop logs).
    session.tracker._last_correction_pos = -1
    assert _trigger_correction(session) == pos

    resumed = session.correction_ended(1)
    position = next((event for event in resumed if event.type == MessageType.POSITION), None)
    assert position is not None
    assert position.payload["detail"] == "moved past repeated correction"
    assert session.tracker.pos == pos + 3
    assert session.state == SessionState.LOCKED
    assert not any(event.type == MessageType.CORRECTION for event in resumed)

    # The escape hatch resets: a fresh correction at a new position works.
    session.tracker._last_correction_pos = -1
    _trigger_correction(session)
    assert session._repeat_correction_count == 1


def test_correction_at_new_position_resets_repeat_counter():
    session = _session()
    _lock_at_rahman(session)
    _trigger_correction(session)
    session.correction_ended(1)

    # Progress past the corrected words clears the counter.
    session._remember_position(session.correction_position + 10)
    assert session._repeat_correction_count == 0

    session.tracker._last_correction_pos = -1
    _trigger_correction(session)
    assert session._repeat_correction_count == 1


def test_reanchor_rejects_repeated_refrain_and_garbage():
    index = QuranIndex()
    anchor_verse = _verse_words(index, 55, 10)
    tracker = Tracker(index)
    anchor = index.ayah_start_flat_idx_for_verse(
        next(i for i, v in enumerate(index.verses) if v["surah"] == 55 and v["ayah"] == 10)
    )

    refrain = "فباي الاء ربكما تكذبان فباي الاء ربكما تكذبان".split()
    assert tracker.reanchor(refrain, anchor) is None
    assert not tracker.locked

    garbage = "xyzzy plugh foobar bazz quux corge".split()
    assert tracker.reanchor(garbage, anchor) is None
    assert not tracker.locked

    near = _verse_words(index, 55, 10) + _verse_words(index, 55, 11)
    event = tracker.reanchor(anchor_verse + near[len(anchor_verse):], anchor)
    assert event is not None
    assert tracker.locked


def test_tentative_opening_shows_baqarah_then_resolves_without_jump_block():
    session = _session()
    events = session.accept_hypothesis(1, "بسم الله الرحمن الرحيم الم", final=True)
    position = next(event for event in events if event.type == MessageType.POSITION)
    assert position.payload["surah"] == 2
    assert position.payload["ayah"] == 1
    assert position.payload["tentative"]
    assert session.state == SessionState.LOCKED

    events = session.accept_hypothesis(1, "غلبت الروم", final=True)  # 30:2
    assert not any(event.type == MessageType.ERROR for event in events)
    positions = [event for event in events if event.type == MessageType.POSITION]
    assert positions[-1].payload["surah"] == 30
    assert session.state == SessionState.LOCKED


def test_detecting_hint_repeat_when_nothing_matches():
    session = _session()
    events = session.accept_hypothesis(1, "قطار سيارة طائرة باخرة", final=True)
    hint = next(event for event in events if event.type == MessageType.STATE)
    assert hint.state == SessionState.DETECTING
    assert hint.payload["detail"] == "detecting_repeat"


def test_detecting_hint_more_when_candidate_pending():
    session = _session()
    # High-scoring but ambiguous opener (Fatiha 1:2 appears in several surahs):
    # a lead exists, so the user should be asked for more words, not to repeat.
    events = session.accept_hypothesis(1, "الحمد لله رب العالمين", final=True)
    hint = next(event for event in events if event.type == MessageType.STATE)
    assert hint.state == SessionState.DETECTING
    assert hint.payload["detail"] == "detecting_more"


def test_detecting_hint_not_repeated_and_transitions():
    session = _session()
    first = session.accept_hypothesis(1, "قطار سيارة طائرة باخرة", final=True)
    assert any(event.type == MessageType.STATE for event in first)
    second = session.accept_hypothesis(1, "حاسوب ثلاجة مروحة", final=True)
    assert not any(event.type == MessageType.STATE for event in second)  # same hint: silent
    third = session.accept_hypothesis(1, "الحمد لله رب العالمين", final=True)
    hints = [event for event in third if event.type == MessageType.STATE]
    assert hints and hints[0].payload["detail"] == "detecting_more"  # repeat -> more


class _FakeVAD:
    def __init__(self, prob: float):
        self.prob = prob
        self.last_probability = prob

    def push(self, samples: np.ndarray) -> list[float]:
        return [self.prob] * (len(samples) // FRAME_SAMPLES)

    def reset(self) -> None:
        pass


def _pcm16(seconds: float) -> bytes:
    return np.zeros(int(16000 * seconds), dtype="<i2").tobytes()


def _asr_segment(words: list[tuple[str, float | None]]):
    return SimpleNamespace(
        text=" ".join(word for word, _ in words),
        words=[SimpleNamespace(word=word, probability=probability) for word, probability in words],
    )


def test_live_asr_removes_only_low_confidence_tail_words():
    segment = _asr_segment([
        ("الحمد", 0.95),
        ("لله", 0.91),
        ("رب", 0.12),
        ("العالمين", 0.08),
    ])
    assert _transcript_text([segment]) == "الحمد لله"


def test_live_asr_preserves_short_and_middle_low_confidence_words():
    short = _asr_segment([("قل", 0.92), ("احد", 0.08)])
    middle = _asr_segment([("الحمد", 0.95), ("لله", 0.08), ("العالمين", 0.9)])
    unknown = _asr_segment([("الحمد", 0.95), ("لله", 0.91), ("العالمين", None)])
    assert _transcript_text([short]) == "قل احد"
    assert _transcript_text([middle]) == "الحمد لله العالمين"
    assert _transcript_text([unknown]) == "الحمد لله العالمين"


def test_final_audio_job_trims_vad_closing_silence():
    buffer = AudioWindowBuffer(StreamingConfig())
    vad = _FakeVAD(0.9)
    buffer.vad = vad
    buffer.push_pcm16(_pcm16(0.32), 1, locked=True)
    buffer.push_pcm16(_pcm16(0.32), 1, locked=True)

    vad.prob = 0.0
    buffer.push_pcm16(_pcm16(0.32), 1, locked=True)
    buffer.push_pcm16(_pcm16(0.32), 1, locked=True)
    job = buffer.push_pcm16(_pcm16(0.32), 1, locked=True)

    assert job is not None and job.final
    expected_samples = int((0.64 + buffer.FINAL_AUDIO_PADDING_SECONDS) * 16000)
    assert len(job.audio) == expected_samples


def test_pre_lock_defers_detection_until_utterance_end():
    buffer = AudioWindowBuffer(StreamingConfig())
    vad = _FakeVAD(0.9)
    buffer.vad = vad
    speech = _pcm16(0.5)

    # Continuous speech pre-lock: no partial ASR jobs fire mid-utterance.
    for _ in range(6):
        assert buffer.push_pcm16(speech, 1, locked=False) is None

    # Once the reciter pauses, a final job carries the whole opening.
    vad.prob = 0.0
    job = None
    for _ in range(4):
        job = buffer.push_pcm16(_pcm16(0.4), 1, locked=False) or job
    assert job is not None and job.final


def test_post_lock_partial_jobs_still_flow():
    buffer = AudioWindowBuffer(StreamingConfig())
    buffer.vad = _FakeVAD(0.9)
    speech = _pcm16(0.5)
    jobs = [buffer.push_pcm16(speech, 1, locked=True) for _ in range(6)]
    assert any(job is not None and not job.final for job in jobs)


def test_pre_lock_safety_valve_at_buffer_cap():
    buffer = AudioWindowBuffer(StreamingConfig())
    buffer.vad = _FakeVAD(0.9)
    speech = _pcm16(0.5)
    # A reciter who never pauses still gets detected once the buffer is full.
    jobs = [buffer.push_pcm16(speech, 1, locked=False) for _ in range(40)]
    assert any(job is not None and not job.final for job in jobs)
