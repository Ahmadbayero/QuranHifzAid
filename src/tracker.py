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

    MIN_LOCK_WORDS = 3
    MAX_BUFFER = 14
    SKIP_LOOKAHEAD = 2
    REPEAT_LOOKBEHIND = 8
    MISTAKE_CONFIRM = 2
    LOST_AFTER = 10
    LOCK_SCORE = 0.72
    LOCK_MARGIN = 0.02
    LOCK_MATCH_ADVANTAGE = 2
    SHORT_LOCK_SCORE = 0.90   # short utterances must match (near-)exactly
    SHORT_LOCK_MARGIN = 0.3   # ... and be unambiguous against the runner-up
    REANCHOR_SCORE = 0.75    # minimum alignment score to accept a re-anchor
    REANCHOR_BACKTRACK = 10  # how far behind the reference to search
    REANCHOR_FORWARD = 80    # how far ahead of the reference to search
    MAX_CORRECTIONS_PER_POS = 3  # after this many corrections at the same spot, skip past the ayah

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
        self._repeat_passes = 0
        self._in_repetition = False
        self._correction_count = 0
        self._correction_count_pos = -1
        self._correction_clip_end = -1  # flat_idx past the last word in the correction clip

    # ---------------------------------------------------------------- public
    def feed_words(self, words: list[str]) -> list[Event]:
        events: list[Event] = []
        for w in words:
            if self.locked:
                word_events = self._track(w)
                events.extend(word_events)
                if any(e.type in (EventType.SKIP, EventType.MISTAKE) for e in word_events):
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
        self._repeat_passes = 0
        self._in_repetition = False
        self._correction_count = 0
        self._correction_count_pos = -1
        self._correction_clip_end = -1

    def correction_completed(self) -> None:
        self._pending_bad.clear()
        self._unmatched_streak = 0
        self._repeat_passes = 0
        self._in_repetition = False
        self._last_correction_pos = -1  # allow MISTAKE to re-fire (counted)
        if self._skip_rewind_pos >= 0:
            self.pos = self._skip_rewind_pos
            self._skip_rewind_pos = -1

    def restore(self, locked: bool, pos: int, confidence: float) -> None:
        """Roll back to a prior alignment after a mis-heard lock was vetoed."""
        self.locked = locked
        self.pos = pos
        self.confidence = confidence
        self._detect_buf.clear()
        self._pending_bad.clear()
        self._unmatched_streak = 0

    @property
    def unmatched_streak(self) -> int:
        return self._unmatched_streak

    def reanchor(self, heard: list[str], reference_pos: int) -> bool:
        """Try to re-align to the canonical stream using recently heard words.
        Searches a local window around *reference_pos* for the best fuzzy
        alignment.  If the score meets ``REANCHOR_SCORE``, snaps ``self.pos``
        to the end of the matched block, re-locks, and clears all error state.
        Returns ``True`` on success."""
        if not heard or reference_pos < 0 or len(heard) < self.MIN_LOCK_WORDS:
            return False
        heard = heard[-self.MAX_BUFFER:]
        n = len(heard)
        search_start = max(0, reference_pos - self.REANCHOR_BACKTRACK)
        search_end = min(len(self.index) - 1, reference_pos + self.REANCHOR_FORWARD)
        best_score = 0.0
        best_pos = -1
        for start in range(search_start, search_end + 1):
            canonical = self.index.expected_words(start, n)
            if len(canonical) != n:
                continue
            score = sum(
                1.0 if h == e else SequenceMatcher(None, h, e).ratio()
                for h, e in zip(heard, canonical)
            ) / n
            if score > best_score:
                best_score = score
                best_pos = start + n
        if best_score >= self.REANCHOR_SCORE and best_pos >= 0:
            self.locked = True
            self.pos = best_pos
            self.confidence = best_score
            self._pending_bad.clear()
            self._unmatched_streak = 0
            self._detect_buf.clear()
            self._skip_rewind_pos = -1
            self._repeat_passes = 0
            self._in_repetition = False
            self._correction_count = 0
            self._correction_count_pos = -1
            self._correction_clip_end = -1
            return True
        return False

    # --------------------------------------------------------------- detect
    def _detect(self, word: str) -> Event | None:
        self._detect_buf.append(word)
        if len(self._detect_buf) > self.MAX_BUFFER:
            self._detect_buf.pop(0)
        if len(self._detect_buf) < self.MIN_LOCK_WORDS:
            return self._detect_short()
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

    def _detect_short(self) -> Event | None:
        """Lock on a short utterance only when the match is exact and unambiguous
        (e.g. a unique word like "والفجر" opening 89:1)."""
        buf = self._detect_buf
        if not buf:
            return None
        ranked = self.index.rank(buf, max_candidates=256)
        if not ranked:
            return None
        best = ranked[0]
        if best.matched_words != len(buf) or best.score < self.SHORT_LOCK_SCORE:
            return None
        ambiguous = [c for c in ranked if best.score - c.score < self.SHORT_LOCK_MARGIN]
        if len(ambiguous) > 1:
            # Tied positions: at session start the reciter begins at a verse
            # boundary. A single content-start candidate disambiguates (content
            # start skips the basmala prefix on surah openers, so 55:1 counts);
            # if several remain, the unique surah opener wins the tie
            # ("الرحمن" -> 55:1 over 1:3; "الحاقة" -> 69:1).
            starts = [c for c in ambiguous if self._is_content_start(c.flat_idx)]
            if len(starts) > 1:
                openers = [c for c in starts if self.index.verse_of(c.flat_idx)["ayah"] == 1]
                starts = openers
            if len(starts) != 1:
                return None
            best = starts[0]
        self.locked = True
        self.pos = best.flat_idx + len(buf)
        self.confidence = best.score
        self._detect_buf.clear()
        return Event(
            EventType.LOCKED,
            self.pos,
            detail=f"locked at {self.index.location_str(best.flat_idx)} (short match)",
            confidence=self.confidence,
        )

    def _is_content_start(self, flat_idx: int) -> bool:
        """True if flat_idx begins a verse's content, treating the basmala prefix
        the index adds to surah openers as not part of the verse."""
        pos = self.index.position(flat_idx)
        if pos.word_idx == 0:
            return True
        verse = self.index.verses[pos.verse_idx]
        if verse["ayah"] != 1:
            return False
        words = verse["norm"].split()
        return pos.word_idx == 4 and words[:4] == ["بسم", "الله", "الرحمن", "الرحيم"]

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
            if self._in_repetition:
                self._repeat_passes += 1
                self._in_repetition = False
                if self._repeat_passes >= 2:
                    self._repeat_passes = 0
                    events.append(Event(
                        EventType.MISTAKE,
                        self.pos,
                        detail=f"third repetition at {self.index.location_str(self.pos)}",
                        expected=self.index.expected_words(self.pos, 3),
                        heard=[word],
                        confidence=self.confidence,
                    ))
                    return events
            else:
                self._repeat_passes = 0
            self.pos += 1
            self.confidence = min(1.0, self.confidence + 0.02)
            events.append(Event(EventType.ADVANCED, self.pos, confidence=self.confidence))
            return events

        repeat_start = max(0, self.pos - self.REPEAT_LOOKBEHIND)
        repeated = self.index.expected_words(repeat_start, self.pos - repeat_start)
        if any(word_similar(word, prior) for prior in repeated):
            self._pending_bad.clear()
            self._unmatched_streak = 0
            self._in_repetition = True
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
            if self._correction_count_pos == self.pos:
                self._correction_count += 1
            else:
                self._correction_count = 1
                self._correction_count_pos = self.pos
            if self._correction_count >= self.MAX_CORRECTIONS_PER_POS:
                skip_to = self._correction_clip_end if self._correction_clip_end > self.pos else self.index.ayah_end_flat_idx(self.pos)
                skipped = skip_to - self.pos
                self.pos = skip_to
                self._pending_bad.clear()
                self._unmatched_streak = 0
                self._correction_count = 0
                self._correction_count_pos = -1
                self._last_correction_pos = -1
                self.confidence = max(0.0, self.confidence - 0.03 * skipped)
                events.append(Event(
                    EventType.ADVANCED,
                    self.pos,
                    detail=f"skipped after {self.MAX_CORRECTIONS_PER_POS} corrections at {self.index.location_str(self.pos - skipped)}",
                    confidence=self.confidence,
                ))
                return events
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
