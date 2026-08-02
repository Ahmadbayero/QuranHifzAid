import time
from dataclasses import dataclass

import numpy as np

from normalize import words as normalize_words
from protocol import MessageType, SessionEvent, SessionState
from quran_index import QuranIndex
from streaming import HypothesisStabilizer
from r2 import correction_clip_url
from tracker import Event, EventType, Tracker
from vad import FRAME_SAMPLES, SileroVAD


def _correction_audio_url(surah: int, ayah: int, word_index: int) -> str:
    url = correction_clip_url(surah, ayah, word_index)
    if url:
        return url
    return f"/api/corrections/{surah}/{ayah}/{word_index}"


@dataclass(frozen=True)
class AudioJob:
    epoch: int
    audio: np.ndarray
    final: bool
    created_at: float


@dataclass
class StreamingConfig:
    sample_rate: int = 16000
    window_seconds: float = 6.0  # Each ASR job looks at up to the last 6 seconds of audio.
    stride_seconds: float = 0.8 # While the user is speaking, the system emits a new partial ASR job about every 0.8 seconds.
    vad_onset: float = 0.5      # Frame speech probability at/above this opens or continues speech.
    vad_offset: float = 0.35    # Frame speech probability below this counts toward closing silence.
    min_speech_seconds_detecting: float = 1.2  # Pre-lock: listen longer so the first ASR job carries several real words.
    min_speech_seconds_tracking: float = 0.25  # Post-lock: low latency for mistake detection.
    final_silence_seconds: float = 0.8  # If the user was speaking and then stays silent this long, the backend treats that as the end of an utterance and emits a final ASR chunk.
    hesitation_seconds: float = 3.5     # Intended threshold for detecting a long pause or hesitation during recitation.
    max_buffer_seconds: float = 15.0     # Hard cap on how much audio is kept in memory.


class AudioWindowBuffer:
    def __init__(self, config: StreamingConfig):
        self.config = config
        self.vad = SileroVAD(sample_rate=config.sample_rate)
        self._samples = np.empty(0, dtype=np.float32)
        self._samples_since_job = 0
        self._speech_active = False
        self._silence_samples = 0
        self._speech_samples = 0

    @property
    def speech_probability(self) -> float:
        return self.vad.last_probability

    def reset(self) -> None:
        self._samples = np.empty(0, dtype=np.float32)
        self._samples_since_job = 0
        self._speech_active = False
        self._silence_samples = 0
        self._speech_samples = 0
        self.vad.reset()

    def push_pcm16(self, data: bytes, epoch: int, locked: bool = False) -> AudioJob | None:
        if len(data) % 2:
            raise ValueError("PCM16 payload has an odd byte count")
        samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
        if not len(samples):
            return None
        for prob in self.vad.push(samples):
            if prob >= self.config.vad_onset:
                self._speech_active = True
                self._silence_samples = 0
                self._speech_samples += FRAME_SAMPLES
            elif prob >= self.config.vad_offset and self._speech_active:
                # Ambiguous band: recitation often dips here mid-phrase;
                # treat as speech continuation rather than closing silence.
                self._silence_samples = 0
                self._speech_samples += FRAME_SAMPLES
            elif self._speech_active:
                self._silence_samples += FRAME_SAMPLES
        self._samples = np.concatenate((self._samples, samples))
        max_samples = int(self.config.max_buffer_seconds * self.config.sample_rate)
        if len(self._samples) > max_samples:
            self._samples = self._samples[-max_samples:]
        self._samples_since_job += len(samples)
        stride = int(self.config.stride_seconds * self.config.sample_rate)
        final_silence = int(self.config.final_silence_seconds * self.config.sample_rate)
        min_partial_speech = int(
            (self.config.min_speech_seconds_tracking if locked else self.config.min_speech_seconds_detecting)
            * self.config.sample_rate
        )
        min_final_speech = int(self.config.min_speech_seconds_tracking * self.config.sample_rate)
        if self._speech_active and self._silence_samples >= final_silence:
            if self._speech_samples < min_final_speech:
                self.reset()
                return None
            job = AudioJob(epoch, self._window(), True, time.monotonic())
            self.reset()
            return job
        if self._speech_active and self._speech_samples >= min_partial_speech and self._samples_since_job >= stride:
            self._samples_since_job = 0
            return AudioJob(epoch, self._window(), False, time.monotonic())
        return None

    def _window(self) -> np.ndarray:
        window = int(self.config.window_seconds * self.config.sample_rate)
        return self._samples[-window:].copy()

    def flush(self, epoch: int) -> AudioJob | None:
        min_speech = int(self.config.min_speech_seconds_tracking * self.config.sample_rate)
        if self._speech_samples < min_speech or len(self._samples) == 0:
            self.reset()
            return None
        job = AudioJob(epoch, self._window(), True, time.monotonic())
        self.reset()
        return job


class InferenceSession:
    REDETECT_BACKTRACK_WORDS = 48
    REDETECT_FORWARD_WORDS = 220
    REDETECT_MIN_CONFIDENCE = 0.8

    def __init__(self, index: QuranIndex, epoch: int = 0):
        self.index = index
        self.epoch = epoch
        self.sequence = 0
        self.state = SessionState.IDLE
        self.tracker = Tracker(index)
        self.stabilizer = HypothesisStabilizer()
        self.correction_position: int | None = None
        self.last_position: int | None = None
        self.furthest_position: int | None = None
        self._correction_buf: list[str] = []

    def start(self, epoch: int, resume_position: int | None = None) -> list[SessionEvent]:
        self.epoch = epoch
        self.sequence = 0
        self.state = SessionState.LISTENING
        self.stabilizer.reset()
        self.correction_position = None
        if resume_position is not None and 0 <= resume_position < len(self.index):
            self.tracker.reset()
            self.tracker.pos = resume_position
            self.tracker.locked = True
            self.tracker.confidence = 0.5
            self.last_position = resume_position
            self.furthest_position = resume_position
            return [self._event(MessageType.STATE, {"detail": "listening"})]
        self.tracker.reset()
        self.last_position = None
        self.furthest_position = None
        self._correction_buf.clear()
        return [self._event(MessageType.STATE, {"detail": "listening"})]

    def stop(self) -> list[SessionEvent]:
        self.state = SessionState.IDLE
        return [self._event(MessageType.STATE, {"detail": "stopped"})]

    def accept_hypothesis(self, epoch: int, text: str, final: bool = False) -> list[SessionEvent]:
        if epoch != self.epoch or self.state == SessionState.IDLE:
            return []
        normalized = normalize_words(text)
        if self.state == SessionState.CORRECTING:
            if normalized:
                self._correction_buf.extend(normalized)
            return []
        stable = self.stabilizer.update(normalized, final=final)
        if final:
            self.stabilizer.reset()
        if not stable:
            if final:
                if not self.tracker.locked and self.last_position is not None:
                    if self.tracker.reanchor(normalized, self.last_position):
                        self.state = SessionState.LOCKED
                        self._remember_position(self.tracker.pos)
                        return [self._tracker_event(MessageType.POSITION, Event(
                            EventType.LOCKED, self.tracker.pos,
                            detail="re-anchored", confidence=self.tracker.confidence,
                        ))]
                redetected, handled = self._attempt_redetect_from_final(normalized)
                if handled:
                    return redetected
            if not self.tracker.locked:
                if self.state != SessionState.DETECTING:
                    self.state = SessionState.DETECTING
                    return [self._event(MessageType.STATE, {"detail": "detecting"})]
            return []
        prev_locked, prev_pos, prev_conf = self.tracker.locked, self.tracker.pos, self.tracker.confidence
        prev_state = self.state
        prev_last = self.last_position
        prev_furthest = self.furthest_position
        tracker_events = self.tracker.feed_words(stable)
        events = self._translate(tracker_events)
        lock_event = next((event for event in tracker_events if event.type == EventType.LOCKED), None)
        if lock_event is not None and prev_furthest is not None:
            # A fresh lock far outside the session window is almost always a
            # mis-hearing, not a real jump: roll back and recite the current ayah.
            new_pos = self.tracker.pos
            self.last_position = prev_last
            self.furthest_position = prev_furthest
            if not self._candidate_within_session_window(new_pos, len(stable)):
                self.tracker.restore(prev_locked, prev_pos, prev_conf)
                self.state = prev_state
                return self._jump_blocked_events()
            self._remember_position(new_pos)
        if final and self.tracker.locked and self.tracker.unmatched_streak >= 3 \
                and not any(e.type == MessageType.CONFIRMED_MISTAKE for e in events) \
                and not any(e.type == MessageType.CORRECTION for e in events):
            if self.tracker.reanchor(stable, prev_pos):
                self.state = SessionState.LOCKED
                self._remember_position(self.tracker.pos)
                return [self._tracker_event(MessageType.POSITION, Event(
                    EventType.ADVANCED, self.tracker.pos,
                    detail="re-anchored", confidence=self.tracker.confidence,
                ))]
        has_correction = any(event.type == MessageType.CORRECTION for event in events)
        if final and not any(event.type == MessageType.POSITION for event in events):
            if has_correction:
                # Mistake was flagged — only override with redetect if the
                # fresh tracker is confident enough (real jump, not nonsense).
                redetected, handled = self._attempt_redetect_from_final(
                    normalized, min_confidence=self.REDETECT_MIN_CONFIDENCE
                )
                if handled:
                    return redetected
            else:
                if not self.tracker.locked and self.last_position is not None:
                    if self.tracker.reanchor(normalized, self.last_position):
                        self.state = SessionState.LOCKED
                        self._remember_position(self.tracker.pos)
                        return [self._tracker_event(MessageType.POSITION, Event(
                            EventType.LOCKED, self.tracker.pos,
                            detail="re-anchored", confidence=self.tracker.confidence,
                        ))]
                redetected, handled = self._attempt_redetect_from_final(normalized)
                if handled:
                    return redetected
        if not events and not self.tracker.locked and self.state != SessionState.DETECTING:
            self.state = SessionState.DETECTING
            return [self._event(MessageType.STATE, {"detail": "detecting"})]
        return events

    def hesitation(self) -> list[SessionEvent]:
        return []

    def correction_ended(self, epoch: int) -> list[SessionEvent]:
        if epoch != self.epoch or self.state != SessionState.CORRECTING:
            return []
        self.stabilizer.reset()
        self.tracker.correction_completed()
        buf = self._correction_buf
        self._correction_buf = []
        ref = self.tracker.pos if self.tracker.pos >= 0 else (self.last_position or 0)
        if buf and self.tracker.reanchor(buf, ref):
            self.state = SessionState.LOCKED
            self._remember_position(self.tracker.pos)
            return [
                self._event(MessageType.STATE, {"detail": "tracking"}),
                self._tracker_event(MessageType.POSITION, Event(
                    EventType.ADVANCED, self.tracker.pos,
                    detail="re-anchored after correction",
                    confidence=self.tracker.confidence,
                )),
            ]
        self.state = SessionState.LOCKED if self.tracker.locked else SessionState.LISTENING
        return [self._event(MessageType.STATE, {"detail": "tracking"})]

    def _translate(self, events: list[Event]) -> list[SessionEvent]:
        result: list[SessionEvent] = []
        for event in events:
            if event.type == EventType.LOCKED:
                self.state = SessionState.LOCKED
                self._remember_position(event.flat_idx)
                result.append(self._tracker_event(MessageType.POSITION, event))
            elif event.type == EventType.ADVANCED:
                self._remember_position(event.flat_idx)
                result.append(self._tracker_event(MessageType.POSITION, event))
            elif event.type == EventType.SUSPECTED_MISTAKE:
                self._remember_position(event.flat_idx)
                result.append(self._tracker_event(MessageType.SUSPECTED_MISTAKE, event))
            elif event.type == EventType.MISTAKE:
                self.state = SessionState.CORRECTING
                self.correction_position = event.flat_idx
                self._remember_position(event.flat_idx)
                result.append(self._tracker_event(MessageType.CONFIRMED_MISTAKE, event))
                result.append(self._correction_event(event))
                break
            elif event.type == EventType.SKIP:
                skipped_start = max(0, event.flat_idx - len(event.expected) - len(event.heard))
                self.state = SessionState.CORRECTING
                self.correction_position = skipped_start
                self._remember_position(skipped_start)
                result.append(self._tracker_event(MessageType.CONFIRMED_MISTAKE, Event(
                    EventType.MISTAKE,
                    skipped_start,
                    detail=event.detail,
                    expected=event.expected,
                    heard=event.heard,
                    confidence=event.confidence,
                )))
                result.append(self._correction_event(event, flat_idx=skipped_start, word_count=len(event.expected)))
                break
            elif event.type == EventType.REPETITION:
                continue
            elif event.type == EventType.LOST:
                self.state = SessionState.LOST
                self._remember_position(event.flat_idx)
                result.append(self._tracker_event(MessageType.STATE, event))
        return result

    def _tracker_event(self, message_type: MessageType, event: Event) -> SessionEvent:
        position = min(max(event.flat_idx, 0), len(self.index) - 1)
        payload = self.index.verse_payload(position)
        payload.update(
            {
                "detail": event.detail,
                "expected": event.expected,
                "heard": event.heard,
                "confidence": event.confidence,
            }
        )
        return self._event(message_type, payload)

    def _remember_position(self, flat_idx: int) -> None:
        bounded = min(max(flat_idx, 0), len(self.index) - 1)
        self.last_position = bounded
        if self.furthest_position is None:
            self.furthest_position = bounded
        else:
            self.furthest_position = max(self.furthest_position, bounded)

    def _candidate_within_session_window(self, candidate_pos: int, word_count: int) -> bool:
        if self.furthest_position is None:
            return True
        reference = self.last_position if self.last_position is not None else self.furthest_position
        lower_bound = max(0, reference - self.REDETECT_BACKTRACK_WORDS)
        forward_window = max(self.REDETECT_FORWARD_WORDS, word_count * 18)
        upper_bound = min(len(self.index) - 1, self.furthest_position + forward_window)
        return lower_bound <= candidate_pos <= upper_bound

    def _attempt_redetect_from_final(self, words: list[str], min_confidence: float = 0.0) -> tuple[list[SessionEvent], bool]:
        if not words:
            return [], False
        fresh_tracker = Tracker(self.index)
        tracker_events = fresh_tracker.feed_words(words)
        if not fresh_tracker.locked:
            return [], False
        if fresh_tracker.confidence < min_confidence:
            return [], False
        if self.tracker.locked and fresh_tracker.pos == self.tracker.pos:
            return [], False
        # If a correction was flagged and the fresh tracker locks very close
        # to the current position, it's a skip/mistake — keep the correction.
        if min_confidence > 0 and self.tracker.locked:
            distance = abs(fresh_tracker.pos - self.tracker.pos)
            if distance < 20:
                return [], False
        if not self._candidate_within_session_window(fresh_tracker.pos, len(words)):
            return self._jump_blocked_events(), True
        self.tracker = fresh_tracker
        self.stabilizer.reset()
        return self._translate(tracker_events), True

    def _jump_blocked_events(self) -> list[SessionEvent]:
        """A lock/redetect far outside the session window is almost always a
        mis-hearing, not a real jump. Keep the current position, surface the
        session-jump notice, and recite the current ayah so the user re-syncs."""
        notice = self._event(MessageType.ERROR, {"detail": "session_jump_blocked"})
        reference = self.last_position if self.last_position is not None else self.tracker.pos
        if reference is None or reference < 0:
            self.state = SessionState.LOST
            return [self._event(MessageType.STATE, {"detail": "session_jump_blocked"}), notice]
        ayah_start = self.index.ayah_start_flat_idx(reference)
        ayah_end = self.index.ayah_end_flat_idx(reference)
        self.state = SessionState.CORRECTING
        self.correction_position = ayah_start
        event = Event(EventType.MISTAKE, ayah_start, detail="session_jump_blocked", confidence=self.tracker.confidence)
        return [
            self._tracker_event(MessageType.CONFIRMED_MISTAKE, event),
            notice,
            self._correction_event(event, flat_idx=ayah_start, word_count=ayah_end - ayah_start),
        ]

    def _correction_event(self, event: Event, flat_idx: int | None = None, word_count: int | None = None) -> SessionEvent:
        correction_idx = event.flat_idx if flat_idx is None else flat_idx
        payload = self.index.verse_payload(correction_idx)
        payload.update(
            {
                "expected": event.expected,
                "heard": event.heard,
                "detail": event.detail,
                "audio_url": _correction_audio_url(payload['surah'], payload['ayah'], payload['word_index']),
            }
        )
        self._set_correction_clip_end(payload['surah'], payload['ayah'], payload['word_index'], correction_idx)
        return self._event(MessageType.CORRECTION, payload)

    def _set_correction_clip_end(self, surah: int, ayah: int, word_index: int, correction_idx: int) -> None:
        """Tell the tracker how far the correction clip extends so the escape
        hatch skips only the clip's words, not the whole ayah."""
        from r2 import correction_clip_word_range
        rng = correction_clip_word_range(surah, ayah, word_index)
        if rng is not None:
            ayah_start = self.index.ayah_start_flat_idx(correction_idx)
            self.tracker._correction_clip_end = ayah_start + rng[1] + 1  # +1 to land past the last word
        else:
            self.tracker._correction_clip_end = self.index.ayah_end_flat_idx(correction_idx)

    def _event(self, message_type: MessageType, payload: dict) -> SessionEvent:
        self.sequence += 1
        return SessionEvent(message_type, self.epoch, self.sequence, self.state, payload)
