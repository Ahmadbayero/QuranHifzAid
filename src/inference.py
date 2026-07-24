import time
from dataclasses import dataclass

import numpy as np

from normalize import words as normalize_words
from protocol import MessageType, SessionEvent, SessionState
from quran_index import QuranIndex
from streaming import HypothesisStabilizer
from r2 import correction_clip_url
from tracker import Event, EventType, Tracker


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
    stride_seconds: float = 0.88 # While the user is speaking, the system emits a new partial ASR job about every 0.8 seconds.
    speech_rms: float = 0.045 # RMS loudness threshold used to decide whether incoming audio counts as speech.
    min_speech_seconds: float = 0.55    # Minimum accumulated speech before the backend will create an ASR job.
    final_silence_seconds: float = 0.7  # If the user was speaking and then stays silent for 0.55 seconds, the backend treats that as the end of an utterance and emits a final ASR chunk.
    hesitation_seconds: float = 3.5     # Intended threshold for detecting a long pause or hesitation during recitation.
    max_buffer_seconds: float = 8.0     # Hard cap on how much audio is kept in memory.


class AudioWindowBuffer:
    def __init__(self, config: StreamingConfig):
        self.config = config
        self._samples = np.empty(0, dtype=np.float32)
        self._samples_since_job = 0
        self._speech_active = False
        self._silence_samples = 0
        self._speech_samples = 0

    def reset(self) -> None:
        self._samples = np.empty(0, dtype=np.float32)
        self._samples_since_job = 0
        self._speech_active = False
        self._silence_samples = 0
        self._speech_samples = 0

    def push_pcm16(self, data: bytes, epoch: int) -> AudioJob | None:
        if len(data) % 2:
            raise ValueError("PCM16 payload has an odd byte count")
        samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
        if not len(samples):
            return None
        rms = float(np.sqrt(np.mean(np.square(samples))))
        speech = rms >= self.config.speech_rms
        if speech:
            self._speech_active = True
            self._silence_samples = 0
            self._speech_samples += len(samples)
        elif self._speech_active:
            self._silence_samples += len(samples)
        self._samples = np.concatenate((self._samples, samples))
        max_samples = int(self.config.max_buffer_seconds * self.config.sample_rate)
        if len(self._samples) > max_samples:
            self._samples = self._samples[-max_samples:]
        self._samples_since_job += len(samples)
        stride = int(self.config.stride_seconds * self.config.sample_rate)
        final_silence = int(self.config.final_silence_seconds * self.config.sample_rate)
        min_speech = int(self.config.min_speech_seconds * self.config.sample_rate)
        if self._speech_active and self._silence_samples >= final_silence:
            if self._speech_samples < min_speech:
                self.reset()
                return None
            job = AudioJob(epoch, self._window(), True, time.monotonic())
            self.reset()
            return job
        if self._speech_active and self._speech_samples >= min_speech and self._samples_since_job >= stride:
            self._samples_since_job = 0
            return AudioJob(epoch, self._window(), False, time.monotonic())
        return None

    def _window(self) -> np.ndarray:
        window = int(self.config.window_seconds * self.config.sample_rate)
        return self._samples[-window:].copy()

    def flush(self, epoch: int) -> AudioJob | None:
        min_speech = int(self.config.min_speech_seconds * self.config.sample_rate)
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

    def start(self, epoch: int) -> list[SessionEvent]:
        self.epoch = epoch
        self.sequence = 0
        self.state = SessionState.LISTENING
        self.tracker.reset()
        self.stabilizer.reset()
        self.correction_position = None
        self.last_position = None
        self.furthest_position = None
        return [self._event(MessageType.STATE, {"detail": "listening"})]

    def stop(self) -> list[SessionEvent]:
        self.state = SessionState.IDLE
        return [self._event(MessageType.STATE, {"detail": "stopped"})]

    def accept_hypothesis(self, epoch: int, text: str, final: bool = False) -> list[SessionEvent]:
        if epoch != self.epoch or self.state in {SessionState.IDLE, SessionState.CORRECTING}:
            return []
        normalized = normalize_words(text)
        stable = self.stabilizer.update(normalized, final=final)
        if not stable:
            if final and self.state == SessionState.VERIFYING:
                return self._handle_verifying_final(normalized)
            if final:
                redetected, handled = self._attempt_redetect_from_final(normalized)
                if handled:
                    return redetected
            if not self.tracker.locked and self.state != SessionState.VERIFYING:
                if self.state != SessionState.DETECTING:
                    self.state = SessionState.DETECTING
                    return [self._event(MessageType.STATE, {"detail": "detecting"})]
            return []
        if self.state == SessionState.VERIFYING:
            return self._handle_verifying(stable, final=final)
        events = self._translate(self.tracker.feed_words(stable))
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
        self.epoch += 1
        self.stabilizer.reset()
        self.tracker.correction_completed()
        self.state = SessionState.VERIFYING
        self._enter_verifying()
        return [self._event(MessageType.STATE, {"detail": "verifying"})]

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
            elif event.type == EventType.VERIFIED:
                self.state = SessionState.LOCKED
                self.correction_position = None
                self._remember_position(event.flat_idx)
                result.append(self._tracker_event(MessageType.CORRECTION_VERIFIED, event))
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

    def _enter_verifying(self) -> None:
        """Set up the session for correction verification.

        The user may start from the previous ayah, the start of the corrected
        ayah, or any random word within it — as long as they reach and correctly
        recite past the mistake word.

        The tracker is NOT locked yet — it will be located on the first
        hypothesis via :meth:`_handle_verifying`.
        """
        if self.correction_position is None:
            return
        # Reset tracker so _handle_verifying can locate the user
        self.tracker.reset()

    def _handle_verifying(self, words: list[str], final: bool = False) -> list[SessionEvent]:
        """Handle ASR hypotheses during VERIFYING state.

        If the tracker is already verifying, just feed words.
        If not yet located, try to find where the user is within the allowed
        window (previous ayah start → corrected ayah end), then start
        verifying from that position.
        """
        if self.tracker._verifying:
            events = self._translate(self.tracker.feed_words(words))
            return events
        # Not yet located — try to find the user within the allowed window
        if not words:
            return []
        ranked = self.index.rank(words, max_candidates=5)
        if not ranked:
            return []
        correction_pos = self.correction_position or 0
        ayah_start = self.index.ayah_start_flat_idx(correction_pos)
        verse_idx = self.index.flat_pos[ayah_start].verse_idx
        window_start = self.index.ayah_start_flat_idx_for_verse(verse_idx - 1) if verse_idx > 0 else ayah_start
        ayah_end = self.index.ayah_end_flat_idx(correction_pos)
        target_pos = correction_pos + 1
        for candidate in ranked:
            if window_start <= candidate.flat_idx <= ayah_end:
                start_pos = candidate.flat_idx + len(words)
                self.tracker.start_verifying(start_pos, target_pos)
                if start_pos > target_pos:
                    self.tracker._verifying = False
                    verified_event = Event(EventType.VERIFIED, start_pos, detail="correction verified", confidence=self.tracker.confidence)
                    return self._translate([verified_event])
                return []
        return []

    def _handle_verifying_final(self, words: list[str]) -> list[SessionEvent]:
        """Handle final ASR during VERIFYING when stabilizer has no stable words."""
        return self._handle_verifying(words, final=True)

    def _attempt_redetect_from_final(self, words: list[str], min_confidence: float = 0.0) -> tuple[list[SessionEvent], bool]:
        if len(words) < Tracker.MIN_LOCK_WORDS:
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
            self.state = SessionState.LOST
            return [
                self._event(MessageType.STATE, {"detail": "session_jump_blocked"}),
                self._event(MessageType.ERROR, {"detail": "session_jump_blocked"}),
            ], True
        self.tracker = fresh_tracker
        self.stabilizer.reset()
        return self._translate(tracker_events), True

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
        return self._event(MessageType.CORRECTION, payload)

    def _event(self, message_type: MessageType, payload: dict) -> SessionEvent:
        self.sequence += 1
        return SessionEvent(message_type, self.epoch, self.sequence, self.state, payload)
