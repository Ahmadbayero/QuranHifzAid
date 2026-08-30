import random
import time
from dataclasses import dataclass
from typing import Literal

import numpy as np

from normalize import words as normalize_words
from protocol import MessageType, ResumeContext, SessionEvent, SessionMode, SessionSettings, SessionState
from quran_index import QuranIndex
from streaming import HypothesisStabilizer
from r2 import ayah_clips, correction_clip_url, whole_ayah_clip_urls
from tracker import Event, EventType, Tracker, word_similar
from vad import FRAME_SAMPLES, SileroVAD


def _correction_audio_url(surah: int, ayah: int, word_index: int) -> str:
    url = correction_clip_url(surah, ayah, word_index)
    if url:
        return url
    return f"/api/corrections/{surah}/{ayah}/{word_index}"


def _whole_ayah_audio_urls(surah: int, ayah: int) -> list[str]:
    """Every clip of the ayah in playback order — whole-ayah recitation is the
    sequence of its word-window clips, so long ayahs play in full."""
    urls = whole_ayah_clip_urls(surah, ayah)
    if urls:
        return urls
    return [
        f"/api/corrections/{surah}/{ayah}/{clip['word_start_index']}"
        for clip in ayah_clips(surah, ayah)
    ]


@dataclass(frozen=True)
class AudioJob:
    epoch: int
    audio: np.ndarray
    final: bool
    created_at: float


@dataclass
class StreamingConfig:
    sample_rate: int = 16000
    window_seconds: float = 8.0  # Each ASR job looks at up to the last 6 seconds of audio.
    stride_seconds: float = 0.8 # While the user is speaking, the system emits a new partial ASR job about every 0.8 seconds.
    vad_onset: float = 0.5      # Frame speech probability at/above this opens or continues speech.
    vad_offset: float = 0.35    # Frame speech probability below this counts toward closing silence.
    min_speech_seconds_detecting: float = 1.2  # Pre-lock: listen longer so the first ASR job carries several real words.
    min_speech_seconds_tracking: float = 0.25  # Post-lock: low latency for mistake detection.
    final_silence_seconds: float = 0.8  # If the user was speaking and then stays silent this long, the backend treats that as the end of an utterance and emits a final ASR chunk.
    hesitation_seconds: float = 3.5     # Intended threshold for detecting a long pause or hesitation during recitation.
    max_buffer_seconds: float = 15.0     # Hard cap on how much audio is kept in memory.


class AudioWindowBuffer:
    FINAL_AUDIO_PADDING_SECONDS = 0.12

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
            job = AudioJob(epoch, self._window(trim_silence=True), True, time.monotonic())
            self.reset()
            return job
        if self._speech_active and self._speech_samples >= min_partial_speech and self._samples_since_job >= stride:
            if locked or len(self._samples) >= max_samples:
                self._samples_since_job = 0
                return AudioJob(epoch, self._window(), False, time.monotonic())
            # Pre-lock: keep listening until the reciter pauses (final job) so
            # elongated openings like "الٓمٓ" are captured whole before
            # detection runs. The buffer cap above is the safety valve for
            # reciters who never pause.
        return None

    def _window(self, trim_silence: bool = False) -> np.ndarray:
        samples = self._samples
        if trim_silence and self._silence_samples:
            padding = int(self.FINAL_AUDIO_PADDING_SECONDS * self.config.sample_rate)
            trim = max(0, self._silence_samples - padding)
            if trim:
                samples = samples[:-trim]
        window = int(self.config.window_seconds * self.config.sample_rate)
        return samples[-window:].copy()

    def flush(self, epoch: int) -> AudioJob | None:
        min_speech = int(self.config.min_speech_seconds_tracking * self.config.sample_rate)
        if self._speech_samples < min_speech or len(self._samples) == 0:
            self.reset()
            return None
        job = AudioJob(epoch, self._window(trim_silence=True), True, time.monotonic())
        self.reset()
        return job


class InferenceSession:
    REDETECT_BACKTRACK_WORDS = 48
    REDETECT_FORWARD_WORDS = 220
    REDETECT_MIN_CONFIDENCE = 0.7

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
        self._recent_heard: list[str] = []
        self._correction_heard: list[str] = []
        self._repeat_correction_pos: int | None = None
        self._repeat_correction_count = 0
        self._repeat_correction_words = 3
        self._detect_hint: str | None = None
        self.settings = SessionSettings()
        self._app_recitation: dict[str, int | str] | None = None
        self._user_ayah_end: int | None = None
        self._quiz_span: dict | None = None
        self._quiz_remaining = 0
        self._last_prompt_verse_index: int | None = None
        self._teacher_ayah_start: int | None = None
        self._teacher_mistake_pending = False

    def start(
        self,
        epoch: int,
        resume_position: int | None = None,
        settings: SessionSettings | None = None,
        resume: ResumeContext | None = None,
    ) -> list[SessionEvent]:
        self.epoch = epoch
        self.sequence = 0
        self._reset_runtime()
        self.settings = resume.settings if resume is not None else (settings or SessionSettings())
        self.settings.validate()
        if resume is not None:
            return self._start_from_resume(resume)
        if resume_position is not None:
            if not 0 <= resume_position < len(self.index):
                raise ValueError(f"resume position {resume_position} is outside the Quran index")
            return self._start_user_at(resume_position, "tracking")
        if self.settings.mode == SessionMode.NORMAL:
            if self.settings.auto_detect:
                return [self._event(MessageType.STATE, {"detail": "listening"})]
            return self._start_user_at(self._settings_flat_position(), "selected_start")
        if self.settings.mode == SessionMode.INTERACTIVE:
            if self.settings.starter == "app":
                return [self._app_recitation_event(self._settings_flat_position(), kind="interactive")]
            return self._start_user_at(self._settings_flat_position(), "selected_start")
        if self.settings.mode == SessionMode.TEACHER:
            # Teacher always leads: recite the ayah, then the user repeats it.
            return [self._app_recitation_event(self._settings_flat_position(), kind="teacher")]
        return self._next_quiz_round()

    def _reset_runtime(self) -> None:
        self.state = SessionState.LISTENING
        self.stabilizer.reset()
        self.tracker.reset()
        self.correction_position = None
        self.last_position = None
        self.furthest_position = None
        self._recent_heard = []
        self._correction_heard = []
        self._repeat_correction_pos = None
        self._repeat_correction_count = 0
        self._detect_hint = None
        self._app_recitation = None
        self._user_ayah_end = None
        self._quiz_span = None
        self._quiz_remaining = 0
        self._last_prompt_verse_index = None
        self._teacher_ayah_start = None
        self._teacher_mistake_pending = False

    def _settings_flat_position(self) -> int:
        if self.settings.start_surah is None or self.settings.start_ayah is None:
            raise ValueError("a starting surah and ayah are required")
        return self.index.flat_index_at(self.settings.start_surah, self.settings.start_ayah)

    def _content_start(self, flat_idx: int) -> int:
        """First content word of the ayah, skipping the basmala prefix the
        index adds to surah openers — users repeat the ayah content, and may
        or may not say the basmala (mirrors Tracker._is_content_start)."""
        pos = self.index.flat_pos[flat_idx]
        if pos.word_idx != 0:
            return flat_idx
        verse = self.index.verses[pos.verse_idx]
        words = verse["norm"].split()
        if verse["ayah"] == 1 and len(words) > 4 and words[:4] == list(Tracker.BASMALA):
            return flat_idx + 4
        return flat_idx

    def _start_user_at(self, flat_idx: int, detail: str) -> list[SessionEvent]:
        if self.settings.mode == SessionMode.TEACHER:
            self._teacher_ayah_start = self.index.ayah_start_flat_idx(flat_idx)
            flat_idx = self._content_start(flat_idx)
        self._lock_tracker_at(flat_idx)
        self._user_ayah_end = self.index.ayah_end_flat_idx(flat_idx)
        return [self._event(MessageType.POSITION, self.index.verse_payload(flat_idx) | {"detail": detail})]

    def _lock_tracker_at(self, flat_idx: int) -> None:
        self.tracker.reset()
        self.tracker.pos = min(max(flat_idx, 0), len(self.index))
        self.tracker.locked = True
        self.tracker.confidence = 0.5
        self.last_position = min(self.tracker.pos, len(self.index) - 1)
        self.furthest_position = self.last_position
        self.state = SessionState.LOCKED

    def _start_from_resume(self, resume: ResumeContext) -> list[SessionEvent]:
        position = resume.position
        if self.settings.mode == SessionMode.NORMAL:
            if position is not None:
                return self._start_user_at(position, "tracking")
            return [self._event(MessageType.STATE, {"detail": "listening"})]
        if position is None or not 0 <= position < len(self.index):
            raise ValueError("interactive, teacher, and quiz sessions require a resume position")
        if self.settings.mode in {SessionMode.INTERACTIVE, SessionMode.TEACHER}:
            if resume.phase == "app":
                return [self._app_recitation_event(position, kind=self._turn_kind())]
            return self._start_user_at(position, "tracking")
        self._prepare_quiz_span()
        if resume.phase == "app":
            self._quiz_remaining = self.settings.passage_ayahs
            self._last_prompt_verse_index = self.index.flat_pos[position].verse_idx
            return [self._app_recitation_event(position, kind="quiz")]
        self._quiz_remaining = max(1, resume.round_progress)
        return self._start_user_at(position, "tracking")

    def _prepare_quiz_span(self) -> dict:
        self._quiz_span = self.index.resolve_span(
            self.settings.range_type, self.settings.range_start, self.settings.range_end
        )
        return self._quiz_span

    def _next_quiz_round(self) -> list[SessionEvent]:
        span = self._prepare_quiz_span()
        prompts = self.index.prompt_locations_span(
            self.settings.range_type,
            self.settings.range_start,
            self.settings.range_end,
            self.settings.passage_ayahs,
        )
        if not prompts:
            raise ValueError("the selected quiz range is too short for the chosen passage length")
        candidates = [p for p in prompts if p["verse_index"] != self._last_prompt_verse_index]
        prompt = random.choice(candidates or prompts)
        self._last_prompt_verse_index = int(prompt["verse_index"])
        self._quiz_remaining = self.settings.passage_ayahs
        event = self._app_recitation_event(int(prompt["flat_index"]), kind="quiz")
        event.payload["range"] = {
            "type": span["type"],
            "start": span["start"],
            "end": span["end"],
        }
        return [event]

    def _turn_kind(self) -> Literal["interactive", "teacher"]:
        return "teacher" if self.settings.mode == SessionMode.TEACHER else "interactive"

    def _app_recitation_event(self, flat_idx: int, kind: Literal["interactive", "quiz", "teacher"]) -> SessionEvent:
        if not 0 <= flat_idx < len(self.index):
            raise ValueError("app recitation position is outside the Quran index")
        # In teacher mode the user repeats the SAME ayah the app just recited;
        # in interactive/quiz mode the user continues at the NEXT ayah.
        next_user_position = self._content_start(flat_idx) if kind == "teacher" else self.index.ayah_end_flat_idx(flat_idx)
        self.state = SessionState.APP_RECITING
        self._app_recitation = {
            "position": flat_idx,
            "next_user_position": next_user_position,
            "kind": kind,
        }
        payload = self.index.verse_payload(flat_idx)
        payload.update(
            {
                "detail": kind,
                "audio_urls": _whole_ayah_audio_urls(payload["surah"], payload["ayah"]),
                "round_progress": self._quiz_remaining if kind == "quiz" else 0,
            }
        )
        return self._event(MessageType.APP_RECITATION, payload)

    def _teacher_replay_event(self, flat_idx: int) -> SessionEvent:
        """Replay the ayah containing *flat_idx* from its start — the teacher
        re-recites so the user can repeat the whole ayah again."""
        return self._app_recitation_event(self.index.ayah_start_flat_idx(flat_idx), kind="teacher")

    def stop(self) -> list[SessionEvent]:
        self.state = SessionState.IDLE
        return [self._event(MessageType.STATE, {"detail": "stopped"})]

    def accept_hypothesis(self, epoch: int, text: str, final: bool = False) -> list[SessionEvent]:
        if epoch != self.epoch or self.state in {SessionState.IDLE, SessionState.APP_RECITING}:
            return []
        normalized = normalize_words(text)
        if self.state == SessionState.CORRECTING:
            # Keep the user's recitation on record while correction audio plays:
            # if they recite through it, we re-anchor on correction_ended.
            self._correction_heard = (self._correction_heard + normalized)[-20:]
            return []
        if self.settings.mode == SessionMode.TEACHER:
            return self._accept_teacher_hypothesis(normalized, final)
        stable = self.stabilizer.update(normalized, final=final)
        if final:
            self.stabilizer.reset()
        if not stable:
            if final:
                redetected, handled = self._attempt_redetect_from_final(normalized)
                if handled:
                    return redetected
            if not self.tracker.locked:
                return self._detecting_events()
            return []
        prev_locked, prev_pos, prev_conf = self.tracker.locked, self.tracker.pos, self.tracker.confidence
        prev_state = self.state
        prev_last = self.last_position
        prev_furthest = self.furthest_position
        self._recent_heard = (self._recent_heard + stable)[-20:]
        tracker_events = self.tracker.feed_words(stable)
        events = self._translate(tracker_events)
        lock_event = next((event for event in tracker_events if event.type == EventType.LOCKED), None)
        if lock_event is not None and prev_furthest is not None and not lock_event.force:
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
        has_correction = any(event.type == MessageType.CORRECTION for event in events)
        has_suspicion = any(event.type == MessageType.SUSPECTED_MISTAKE for event in events)
        if final and not any(event.type == MessageType.POSITION for event in events):
            if has_correction or has_suspicion:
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
        if not events and not self.tracker.locked:
            return self._detecting_events()
        return self._with_mode_progress(events)

    def _detecting_events(self) -> list[SessionEvent]:
        """Pre-lock state with a user-actionable hint: 'repeat' when nothing in
        the transcription matched anywhere, 'more' when we have a lead and just
        need more words before showing a position."""
        hint = "detecting_more" if self.tracker.needs_more_context else "detecting_repeat"
        if self.state == SessionState.DETECTING and self._detect_hint == hint:
            return []
        self.state = SessionState.DETECTING
        self._detect_hint = hint
        return [self._event(MessageType.STATE, {"detail": hint})]

    def _accept_teacher_hypothesis(self, normalized: list[str], final: bool) -> list[SessionEvent]:
        """Teacher-mode user turn: the user repeats the ayah the app recited.

        Runs on the same live machinery as muraja'ah — partials stream, the
        tracker follows word by word, and progress shows immediately. The two
        teacher-specific pieces:
        - when a mismatch flags mid-utterance (often just a basmala/isti'adha
          preamble), the tracker re-aligns WITHIN the target ayah — the same
          bounded re-anchor muraja'ah uses after corrections — instead of the
          global re-detect, which can jump anywhere in the Quran;
        - the pass gate is a strict whole-ayah check evaluated on every
          batch, so a clean repeat advances the moment it completes.
        """
        if self.state != SessionState.LOCKED or self._user_ayah_end is None:
            return []
        stable = self.stabilizer.update(normalized, final=final)
        if final:
            self.stabilizer.reset()
        events: list[SessionEvent] = []
        if stable:
            self._recent_heard = (self._recent_heard + stable)[-20:]
            if not self._teacher_mistake_pending:
                events = self._translate(self.tracker.feed_words(stable))
            if self._teacher_mistake_pending:
                realigned = self._teacher_realign()
                if realigned is not None:
                    events.extend(realigned)
        if self._teacher_recitation_passed(self._recent_heard):
            return self._teacher_advance()
        progressed = self._with_mode_progress(events)
        if self.state != SessionState.LOCKED or any(e.type == MessageType.APP_RECITATION for e in progressed):
            # Ayah completed (the app's next recitation is queued) or the
            # session ended at the end of the Quran.
            self._teacher_mistake_pending = False
            return progressed
        if not final:
            return progressed
        return self._teacher_final_eval(progressed)

    def _teacher_realign(self) -> list[SessionEvent] | None:
        """Re-align the stuck tracker inside the target ayah from what was
        heard so far. Alignments at/past the ayah end are rejected here —
        finishing the ayah may only count via the strict pass gate."""
        if self._teacher_ayah_start is None or self._user_ayah_end is None:
            return None
        heard = self._recent_heard[-Tracker.REANCHOR_WORDS:]
        if len(heard) < Tracker.REANCHOR_MIN_WORDS:
            return None
        prev = (self.tracker.locked, self.tracker.pos, self.tracker.confidence)
        event = self.tracker.reanchor(
            heard,
            self._teacher_ayah_start,
            back=0,
            forward=(self._user_ayah_end - self._teacher_ayah_start) + 2,
        )
        if event is None:
            return None
        if self.tracker.pos >= self._user_ayah_end:
            self.tracker.restore(*prev)
            return None
        self._teacher_mistake_pending = False
        return self._translate([event])

    def _teacher_advance(self) -> list[SessionEvent]:
        """Strict pass: park the tracker at the ayah end and hand over to the
        mode progress, which queues the app's recitation of the next ayah."""
        self._teacher_mistake_pending = False
        self.tracker.reset()
        self.tracker.locked = True
        self.tracker.pos = self._user_ayah_end
        self.tracker.confidence = 0.9
        self.state = SessionState.LOCKED
        payload = self.index.verse_payload(self._user_ayah_end - 1) | {"detail": "teacher_passed"}
        return self._with_mode_progress([self._event(MessageType.POSITION, payload)])

    def _teacher_final_eval(self, events: list[SessionEvent]) -> list[SessionEvent]:
        """Utterance ended without a pass: one last in-ayah re-align (the user
        may resume mid-ayah), otherwise the repeat was wrong — replay the ayah."""
        if self._teacher_ayah_start is None or not self._teacher_mistake_pending:
            return events
        realigned = self._teacher_realign()
        if realigned is not None:
            return events + realigned
        self._teacher_mistake_pending = False
        return [self._teacher_replay_event(self._teacher_ayah_start)]

    def _teacher_recitation_passed(self, heard: list[str]) -> bool:
        """Strict whole-ayah check: the tail of what the user recited must
        cover every word of the target ayah, matched with the tracker
        pipeline's usual fuzzy word tolerance. The basmala prefix the index
        adds to surah openers is optional — either style passes."""
        if self._teacher_ayah_start is None or self._user_ayah_end is None:
            return False
        ayah_words = self.index.flat_words[self._teacher_ayah_start:self._user_ayah_end]
        if not ayah_words:
            return False
        candidates = [ayah_words]
        verse = self.index.verses[self.index.flat_pos[self._teacher_ayah_start].verse_idx]
        if verse["ayah"] == 1 and len(ayah_words) > 4 and ayah_words[:4] == list(Tracker.BASMALA):
            candidates.append(ayah_words[4:])
        for candidate in candidates:
            if len(heard) < len(candidate):
                continue
            tail = heard[-len(candidate):]
            if all(word_similar(heard_word, expected) for heard_word, expected in zip(tail, candidate)):
                return True
        return False

    def hesitation(self) -> list[SessionEvent]:
        return []

    def correction_ended(self, epoch: int) -> list[SessionEvent]:
        if epoch != self.epoch or self.state != SessionState.CORRECTING:
            return []
        self.stabilizer.reset()
        heard = self._correction_heard
        self._correction_heard = []
        anchor_candidates = [p for p in (self.last_position, self.correction_position) if p is not None]
        if heard and anchor_candidates:
            event = self.tracker.reanchor(heard, min(anchor_candidates))
            if event is not None:
                self._repeat_correction_pos = None
                self._repeat_correction_count = 0
                return self._with_mode_progress(self._translate([event]))
        self.tracker.correction_completed()
        if self.correction_position is not None and self._repeat_correction_count >= 2:
            # Escape hatch: the same correction was already issued twice — move
            # on past the corrected words instead of looping on them.
            self.tracker.pos = min(len(self.index), self.correction_position + self._repeat_correction_words)
            self.tracker.locked = True
            self.state = SessionState.LOCKED
            self._repeat_correction_pos = None
            self._repeat_correction_count = 0
            events = self._translate([Event(
                EventType.ADVANCED,
                self.tracker.pos,
                detail="moved past repeated correction",
                confidence=self.tracker.confidence,
            )])
            events.append(self._event(MessageType.STATE, {"detail": "tracking"}))
            return self._with_mode_progress(events)
        self.state = SessionState.LOCKED if self.tracker.locked else SessionState.LISTENING
        return self._with_mode_progress([self._event(MessageType.STATE, {"detail": "tracking"})])

    def app_recitation_ended(self, epoch: int) -> list[SessionEvent]:
        if epoch != self.epoch or self.state != SessionState.APP_RECITING or self._app_recitation is None:
            return []
        active = self._app_recitation
        self._app_recitation = None
        self.stabilizer.reset()
        self._recent_heard = []
        if active.get("kind") == "teacher":
            self._teacher_ayah_start = self.index.ayah_start_flat_idx(int(active["position"]))
            self._teacher_mistake_pending = False
        next_position = int(active["next_user_position"])
        if next_position >= len(self.index):
            self.state = SessionState.IDLE
            return [self._event(MessageType.STATE, {"detail": "quran_end"})]
        self._lock_tracker_at(next_position)
        self._user_ayah_end = self.index.ayah_end_flat_idx(next_position)
        return [
            self._event(MessageType.STATE, {"detail": "user_turn"}),
            self._event(MessageType.POSITION, self.index.verse_payload(next_position) | {"detail": "user_turn"}),
        ]

    def _with_mode_progress(self, events: list[SessionEvent]) -> list[SessionEvent]:
        if (
            self.settings.mode == SessionMode.NORMAL
            or self.state != SessionState.LOCKED
            or self._user_ayah_end is None
            or self.tracker.pos < self._user_ayah_end
            or any(event.type == MessageType.CORRECTION for event in events)
        ):
            return events
        if self.settings.mode in {SessionMode.INTERACTIVE, SessionMode.TEACHER}:
            next_position = self._user_ayah_end
            self._user_ayah_end = None
            if next_position >= len(self.index):
                self.state = SessionState.IDLE
                events.append(self._event(MessageType.STATE, {"detail": "quran_end"}))
                return events
            events.append(self._app_recitation_event(next_position, kind=self._turn_kind()))
            return events
        self._quiz_remaining = max(0, self._quiz_remaining - 1)
        if self._quiz_remaining > 0:
            self._user_ayah_end = self.index.ayah_end_flat_idx(self._user_ayah_end)
            return events
        self._user_ayah_end = None
        events.extend(self._next_quiz_round())
        return events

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
                if self.settings.mode == SessionMode.TEACHER:
                    # Defer to the end-of-utterance verdict: a mid-stream
                    # mismatch is often a basmala/preamble or an ASR glitch,
                    # not a real mistake.
                    self._teacher_mistake_pending = True
                    self._remember_position(event.flat_idx)
                    result.append(self._tracker_event(MessageType.CONFIRMED_MISTAKE, event))
                    break
                self.state = SessionState.CORRECTING
                self.correction_position = event.flat_idx
                self._note_correction(event.flat_idx, len(event.expected))
                self._remember_position(event.flat_idx)
                result.append(self._tracker_event(MessageType.CONFIRMED_MISTAKE, event))
                result.append(self._correction_event(event))
                break
            elif event.type == EventType.SKIP:
                skipped_start = max(0, event.flat_idx - len(event.expected) - len(event.heard))
                if self.settings.mode == SessionMode.TEACHER:
                    self._teacher_mistake_pending = True
                    self._remember_position(skipped_start)
                    result.append(self._tracker_event(MessageType.CONFIRMED_MISTAKE, Event(
                        EventType.MISTAKE,
                        skipped_start,
                        detail=event.detail,
                        expected=event.expected,
                        heard=event.heard,
                        confidence=event.confidence,
                    )))
                    break
                self.state = SessionState.CORRECTING
                self.correction_position = skipped_start
                self._note_correction(skipped_start, len(event.expected))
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
                if self.settings.mode == SessionMode.TEACHER:
                    # Same deferral as mistakes — the final-utterance verdict
                    # decides whether the ayah needs replaying.
                    self._teacher_mistake_pending = True
                    continue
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
                "tentative": event.tentative,
            }
        )
        if self.settings.mode == SessionMode.QUIZ:
            payload["round_progress"] = self._quiz_remaining
        return self._event(message_type, payload)

    def _note_correction(self, flat_idx: int, word_count: int) -> None:
        if flat_idx == self._repeat_correction_pos:
            self._repeat_correction_count += 1
        else:
            self._repeat_correction_pos = flat_idx
            self._repeat_correction_count = 1
        self._repeat_correction_words = max(1, word_count)

    def _remember_position(self, flat_idx: int) -> None:
        bounded = min(max(flat_idx, 0), len(self.index) - 1)
        self.last_position = bounded
        if self.furthest_position is None:
            self.furthest_position = bounded
        else:
            self.furthest_position = max(self.furthest_position, bounded)
        if (
            self._repeat_correction_pos is not None
            and bounded > self._repeat_correction_pos + self._repeat_correction_words
        ):
            # Real progress past the corrected words — the loop is broken.
            self._repeat_correction_pos = None
            self._repeat_correction_count = 0

    def _candidate_within_session_window(self, candidate_pos: int, word_count: int) -> bool:
        if self.settings.mode == SessionMode.QUIZ and self._quiz_span is not None:
            return self._quiz_span["start_flat_index"] <= candidate_pos < self._quiz_span["end_flat_index"]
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
        if not self.tracker.locked and self.last_position is not None:
            # LOST recovery: re-anchor locally near the last known position
            # before considering a global re-detect.
            heard = (self._recent_heard + words)[-Tracker.REANCHOR_WORDS:]
            event = self.tracker.reanchor(heard, self.last_position)
            if event is not None:
                self.stabilizer.reset()
                return self._translate([event]), True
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
            tentative = self.tracker.tentative_positions
            if tentative is None or not any(
                abs(fresh_tracker.pos - pos) <= 12 for pos in tentative
            ):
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
        if self.settings.mode == SessionMode.TEACHER:
            # Teacher mode has no word-window corrections — re-recite the
            # current ayah so the user re-syncs by repeating it.
            return [notice, self._teacher_replay_event(reference)]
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
        return self._event(MessageType.CORRECTION, payload)

    def _event(self, message_type: MessageType, payload: dict) -> SessionEvent:
        self.sequence += 1
        return SessionEvent(message_type, self.epoch, self.sequence, self.state, payload)
