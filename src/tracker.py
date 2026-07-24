"""Position tracking, mistake detection and hesitation handling."""
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import Enum, auto

from quran_index import QuranIndex


def word_similar(a: str, b: str, threshold: float = 0.72) -> bool:
    """Fuzzy word match to tolerate ASR noise."""
    if a == b:
        return True
    return SequenceMatcher(None, a, b).ratio() >= threshold


class EventType(Enum):
    LOCKED = auto()
    ADVANCED = auto()
    SUSPECTED_MISTAKE = auto()
    MISTAKE = auto()
    SKIP = auto()
    REPETITION = auto()
    HESITATION = auto()
    LOST = auto()
    VERIFIED = auto()


@dataclass
class Event:
    type: EventType
    flat_idx: int
    detail: str = ""
    expected: list[str] = field(default_factory=list)
    heard: list[str] = field(default_factory=list)
    confidence: float = 0.0


class Tracker:
    """Consumes recognized words; emits events (lock-on, mistakes, etc.)."""

    MIN_LOCK_WORDS = 1
    MAX_BUFFER = 14
    SKIP_LOOKAHEAD = 2
    REPEAT_LOOKBEHIND = 8
    MISTAKE_CONFIRM = 1
    LOST_AFTER = 6
    LOCK_SCORE = 0.72
    LOCK_MARGIN = 0.02
    LOCK_MATCH_ADVANTAGE = 2

    def __init__(self, index: QuranIndex):
        self.index = index
        self.locked = False
        self.pos = -1
        self.confidence = 0.0
        self._detect_buf: list[str] = []
        self._pending_bad: list[str] = []
        self._unmatched_streak = 0
        self._last_correction_pos = -1
        self._skip_rewind_pos = -1
        self._verifying = False
        self._verify_target_pos = -1

    # ---------------------------------------------------------------- public
    def feed_words(self, words: list[str]) -> list[Event]:
        events: list[Event] = []
        for w in words:
            if self.locked:
                word_events = self._track(w)
                events.extend(word_events)
                if not self._verifying and any(e.type in (EventType.SKIP, EventType.MISTAKE) for e in word_events):
                    break
                if self._verifying and any(e.type == EventType.VERIFIED for e in word_events):
                    break
            else:
                ev = self._detect(w)
                if ev:
                    events.append(ev)
        return events

    def hesitation(self) -> Event | None:
        """Call when VAD reports a long mid-recitation silence."""
        if not self.locked:
            return None
        return Event(
            EventType.HESITATION,
            self.pos,
            detail=f"stuck before: {self.index.location_str(self.pos)}",
            expected=self.index.expected_words(self.pos, 3),
        )

    def reset(self) -> None:
        self.locked = False
        self.pos = -1
        self.confidence = 0.0
        self._detect_buf.clear()
        self._pending_bad.clear()
        self._unmatched_streak = 0
        self._last_correction_pos = -1
        self._skip_rewind_pos = -1
        self._verifying = False
        self._verify_target_pos = -1

    def correction_completed(self) -> None:
        self._pending_bad.clear()
        self._unmatched_streak = 0
        if self._skip_rewind_pos >= 0:
            self.pos = self._skip_rewind_pos
            self._skip_rewind_pos = -1

    def start_verifying(self, start_pos: int, target_pos: int) -> None:
        """Set up tracker for correction verification.

        *start_pos* is where to begin tracking (e.g. previous ayah start).
        *target_pos* is the flat index just past the mistake word — once the
        tracker reaches this position the correction is verified.
        """
        self.locked = True
        self.pos = start_pos
        self.confidence = 0.5
        self._detect_buf.clear()
        self._pending_bad.clear()
        self._unmatched_streak = 0
        self._last_correction_pos = -1
        self._skip_rewind_pos = -1
        self._verifying = True
        self._verify_target_pos = target_pos

    # --------------------------------------------------------------- detect
    def _detect(self, word: str) -> Event | None:
        self._detect_buf.append(word)
        if len(self._detect_buf) > self.MAX_BUFFER:
            self._detect_buf.pop(0)
        if len(self._detect_buf) < self.MIN_LOCK_WORDS:
            return None
        for start in range(len(self._detect_buf) - self.MIN_LOCK_WORDS + 1):
            buf = self._detect_buf[start:]
            ranked = self.index.rank(buf, max_candidates=3)
            if not ranked:
                continue
            best = ranked[0]
            runner_up = ranked[1] if len(ranked) > 1 else None
            runner_up_score = runner_up.score if runner_up else 0.0
            runner_up_matches = runner_up.matched_words if runner_up else 0
            margin = best.score - runner_up_score
            strong_match_count = best.matched_words >= max(self.MIN_LOCK_WORDS, len(buf) - 2)
            clear_match_advantage = best.matched_words >= runner_up_matches + self.LOCK_MATCH_ADVANTAGE
            if best.score < self.LOCK_SCORE and not strong_match_count:
                continue
            if margin < self.LOCK_MARGIN and not clear_match_advantage:
                continue
            self.locked = True
            self.pos = best.flat_idx + len(buf)
            self.confidence = min(1.0, best.score * 0.8 + margin * 0.2)
            self._detect_buf.clear()
            return Event(
                EventType.LOCKED,
                self.pos,
                detail=f"locked at {self.index.location_str(best.flat_idx)}",
                confidence=self.confidence,
            )
        return None

    # ---------------------------------------------------------------- track
    def _track(self, word: str) -> list[Event]:
        events: list[Event] = []
        if self.pos >= len(self.index):
            return events
        expected = self.index.word_at(self.pos)

        if word_similar(word, expected):
            self._pending_bad.clear()
            self._unmatched_streak = 0
            self._last_correction_pos = -1
            self.pos += 1
            self.confidence = min(1.0, self.confidence + 0.02)
            events.append(Event(EventType.ADVANCED, self.pos, confidence=self.confidence))
            if self._verifying and self.pos > self._verify_target_pos:
                self._verifying = False
                events.append(Event(EventType.VERIFIED, self.pos, detail="correction verified", confidence=self.confidence))
            return events

        repeat_start = max(0, self.pos - self.REPEAT_LOOKBEHIND)
        repeated = self.index.expected_words(repeat_start, self.pos - repeat_start)
        if any(word_similar(word, prior) for prior in repeated):
            self._pending_bad.clear()
            self._unmatched_streak = 0
            events.append(
                Event(
                    EventType.REPETITION,
                    self.pos,
                    detail="repeated a recently completed word",
                    expected=[expected],
                    heard=[word],
                    confidence=self.confidence,
                )
            )
            return events

        for ahead in range(1, self.SKIP_LOOKAHEAD + 1):
            if self.pos + ahead < len(self.index) and word_similar(
                word, self.index.word_at(self.pos + ahead)
            ):
                skipped = self.index.expected_words(self.pos, ahead)
                self._skip_rewind_pos = self.pos
                self.pos += ahead + 1
                self._pending_bad.clear()
                self._unmatched_streak = 0
                self.confidence = max(0.0, self.confidence - 0.03 * ahead)
                events.append(
                    Event(
                        EventType.SKIP,
                        self.pos,
                        detail=f"skipped {ahead} word(s)",
                        expected=skipped,
                        heard=[word],
                        confidence=self.confidence,
                    )
                )
                return events

        if self._verifying:
            self._pending_bad.append(word)
            self._unmatched_streak += 1
            self.confidence = max(0.0, self.confidence - 0.02)
            return events
        self._pending_bad.append(word)
        self._unmatched_streak += 1
        self.confidence = max(0.0, self.confidence - 0.04)
        if len(self._pending_bad) == 1:
            events.append(
                Event(
                    EventType.SUSPECTED_MISTAKE,
                    self.pos,
                    detail=f"possible mismatch at {self.index.location_str(self.pos)}",
                    expected=self.index.expected_words(self.pos, 3),
                    heard=list(self._pending_bad),
                    confidence=self.confidence,
                )
            )
        if len(self._pending_bad) >= self.MISTAKE_CONFIRM and self._last_correction_pos != self.pos:
            self._last_correction_pos = self.pos
            events.append(
                Event(
                    EventType.MISTAKE,
                    self.pos,
                    detail=f"expected '{expected}' at {self.index.location_str(self.pos)}",
                    expected=self.index.expected_words(self.pos, 3),
                    heard=list(self._pending_bad),
                    confidence=self.confidence,
                )
            )
        if self._verifying and self._unmatched_streak >= self.LOST_AFTER:
            self._pending_bad.clear()
            self._unmatched_streak = 0
            self.confidence = max(0.0, self.confidence - 0.05)
            return events
        if self._unmatched_streak >= self.LOST_AFTER:
            lost_at = self.pos
            recent = list(self._pending_bad[-self.MAX_BUFFER :])
            self.locked = False
            self.confidence = 0.0
            self.pos = -1
            self._detect_buf = recent
            self._pending_bad.clear()
            self._unmatched_streak = 0
            events.append(Event(EventType.LOST, lost_at, detail="alignment confidence lost"))
        return events
