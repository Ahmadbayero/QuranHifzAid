"""Position tracking, mistake detection and hesitation handling."""
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import Enum, auto
from quran_index import Candidate, QuranIndex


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
    tentative: bool = False
    force: bool = False


@dataclass
class _TentativeCandidate:
    """One possible surah for a shared opening; advances in lockstep with the
    assumed track until the next verse disambiguates."""
    pos: int
    score: float = 0.0


@dataclass
class _PendingSkip:
    start: int
    target: int
    next_pos: int
    first_batch: int
    skipped: list[str]
    heard: list[str]


class Tracker:
    """Consumes recognized words; emits events (lock-on, mistakes, etc.)."""

    MIN_LOCK_WORDS = 3
    MAX_BUFFER = 20
    SKIP_LOOKAHEAD = 2
    REPEAT_LOOKBEHIND = 8
    MISTAKE_CONFIRM = 2
    LOST_AFTER = 10
    REANCHOR_MIN_WORDS = 4
    REANCHOR_WORDS = 12
    REANCHOR_BACK = 10
    REANCHOR_FORWARD = 80
    REANCHOR_SCORE = 0.75
    REANCHOR_MARGIN = 0.05
    LOCK_SCORE = 0.72          # soft gate: worth remembering as a pending candidate
    LOCK_MARGIN = 0.02
    LOCK_MATCH_ADVANTAGE = 2
    SHORT_LOCK_SCORE = 0.90   # short utterances must match (near-)exactly
    SHORT_LOCK_MARGIN = 0.3   # ... and be unambiguous against the runner-up
    FINAL_LOCK_SCORE = 0.80       # strict gate for locking on a single utterance
    FINAL_LOCK_MARGIN = 0.07
    DISTINCTIVE_NGRAM_MAX = 3  # exact trigram must be this rare corpus-wide
    PENDING_AGREE_WORDS = 3    # pending candidate this close = same position
    PENDING_MAX_MISSES = 2     # utterances without agreement before forgetting
    TENTATIVE_MARGIN = 2.0       # score lead needed to settle on one surah
    TENTATIVE_RESOLVE_WORDS = 6  # settle on the leader after this many words
    TENTATIVE_LOST_AFTER = 8     # give up the tentative lock after this many misses
    BASMALA = ("بسم", "الله", "الرحمن", "الرحيم")

    def __init__(self, index: QuranIndex):
        self.index = index
        self.locked = False
        self.pos = -1
        self.confidence = 0.0
        self._detect_buf: list[str] = []
        self._pending_bad: list[str] = []
        self._pending_bad_batch: int | None = None
        self._pending_skip: _PendingSkip | None = None
        self._feed_batch = 0
        self._unmatched_streak = 0
        self._last_correction_pos = -1
        self._skip_rewind_pos = -1
        self._repeat_passes = 0
        self._in_repetition = False
        self._tentative: list[_TentativeCandidate] | None = None
        self._tentative_words = 0
        self._tentative_unmatched = 0
        self._pending_lock: tuple[int, int, int] | None = None  # (flat_idx, n, detect_version)
        self._pending_misses = 0
        self._detect_version = 0
        self._detect_checked_version = -1
        self._last_detect_found_candidate = False

    # ---------------------------------------------------------------- public
    def feed_words(self, words: list[str]) -> list[Event]:
        events: list[Event] = []
        self._feed_batch += 1
        for w in words:
            if self.locked:
                word_events = self._track_tentative(w) if self._tentative else self._track(w, self._feed_batch)
                events.extend(word_events)
                if any(e.type in (EventType.SKIP, EventType.MISTAKE) for e in word_events):
                    break
            else:
                self._detect_buf.append(w)
                self._detect_version += 1
                if len(self._detect_buf) > self.MAX_BUFFER:
                    self._detect_buf.pop(0)
        if (
            not self.locked
            and self._detect_buf
            and self._detect_version != self._detect_checked_version
        ):
            # Detect once per batch (utterance), with the whole buffer: locking
            # greedily on the first passing 3-word window is what produced
            # wrong-position locks. A later word in the same breath (e.g.
            # "نشرح" for 94:1) may still disambiguate without guessing.
            self._detect_checked_version = self._detect_version
            ev = self._detect_final()
            if ev is None:
                for start in range(len(self._detect_buf)):
                    ev = self._try_tentative_opening(self._detect_buf[start:])
                    if ev:
                        break
            if ev:
                events.append(ev)
        return events

    @property
    def tentative_positions(self) -> list[int] | None:
        """Current candidate positions while a shared-opening lock is pending."""
        if self._tentative is None:
            return None
        return [c.pos for c in self._tentative]

    @property
    def needs_more_context(self) -> bool:
        """True when detection has a lead (a pending candidate or an ambiguous
        match) and more recitation will likely lock; False means nothing in
        the transcription matched anywhere — the user should repeat."""
        return self._pending_lock is not None or self._last_detect_found_candidate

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
        self._clear_pending_discrepancy()
        self._feed_batch = 0
        self._unmatched_streak = 0
        self._last_correction_pos = -1
        self._skip_rewind_pos = -1
        self._repeat_passes = 0
        self._in_repetition = False
        self._tentative = None
        self._tentative_words = 0
        self._tentative_unmatched = 0
        self._pending_lock = None
        self._pending_misses = 0
        self._last_detect_found_candidate = False

    def correction_completed(self) -> None:
        self._clear_pending_discrepancy()
        self._unmatched_streak = 0
        self._repeat_passes = 0
        self._in_repetition = False
        if self._skip_rewind_pos >= 0:
            self.pos = self._skip_rewind_pos
            self._skip_rewind_pos = -1

    def restore(self, locked: bool, pos: int, confidence: float) -> None:
        """Roll back to a prior alignment after a mis-heard lock was vetoed."""
        self.locked = locked
        self.pos = pos
        self.confidence = confidence
        self._detect_buf.clear()
        self._clear_pending_discrepancy()
        self._unmatched_streak = 0
        self._tentative = None
        self._pending_lock = None
        self._pending_misses = 0

    def reanchor(self, heard: list[str], anchor: int, back: int | None = None, forward: int | None = None) -> Event | None:
        """Re-align to the canonical stream near *anchor* using the tail of the
        recently heard words. Local-only recovery: the search region is bounded
        around the anchor, and the best alignment must be clear of the runner-up
        so repeated passages (e.g. the Ar-Rahman refrain) cannot mis-anchor.
        *back*/*forward* override the default search radius for callers that
        know the answer lives in a tighter window (e.g. one ayah)."""
        n = min(len(heard), self.REANCHOR_WORDS)
        if n < self.REANCHOR_MIN_WORDS or anchor < 0:
            return None
        words = heard[-n:]
        start = max(0, anchor - (self.REANCHOR_BACK if back is None else back))
        end = min(len(self.index.flat_words), anchor + (self.REANCHOR_FORWARD if forward is None else forward))
        if end - start < n:
            return None
        scores: list[tuple[int, float]] = []
        for off in range(start, end - n + 1):
            sims = [
                1.0 if heard_w == exp_w else SequenceMatcher(None, heard_w, exp_w).ratio()
                for heard_w, exp_w in zip(words, self.index.flat_words[off : off + n])
            ]
            scores.append((off, sum(sims) / n))
        best_at, best_score = max(scores, key=lambda item: item[1])
        runner_up = max(
            (score for off, score in scores if abs(off - best_at) >= n),
            default=0.0,
        )
        matched = sum(
            1
            for heard_w, exp_w in zip(words, self.index.flat_words[best_at : best_at + n])
            if word_similar(heard_w, exp_w)
        ) if best_at >= 0 else 0
        if (
            best_at < 0
            or best_score < self.REANCHOR_SCORE
            or matched < max(self.REANCHOR_MIN_WORDS, n - 2)
            or best_score - runner_up < self.REANCHOR_MARGIN
        ):
            return None
        self.locked = True
        self.pos = best_at + n
        self.confidence = best_score
        self._detect_buf.clear()
        self._clear_pending_discrepancy()
        self._unmatched_streak = 0
        self._tentative = None
        self._pending_lock = None
        self._pending_misses = 0
        return Event(
            EventType.LOCKED,
            self.pos,
            detail=f"re-anchored at {self.index.location_str(best_at)}",
            confidence=self.confidence,
        )

    # --------------------------------------------------------------- detect
    def _detect_final(self) -> Event | None:
        """Whole-utterance detection, run once per batch. A first lock is only
        shown when the evidence is overwhelming (strict gate); a match that
        merely passes the soft gate is remembered as pending and locked only
        when the next utterance independently agrees — two ASR passes landing
        on the same spot is far stronger than any single-pass threshold."""
        buf = self._detect_buf
        if len(buf) < self.MIN_LOCK_WORDS:
            return self._detect_short()
        # First: do the new words simply continue the pending candidate?
        # Verifying a continuation against a single position is far less
        # ambiguous than a global search, so a soft score is enough.
        continuation = self._pending_continuation()
        if continuation is not None:
            return continuation
        soft: tuple[Candidate, int, float] | None = None
        weak: tuple[Candidate, int, float] | None = None
        for start in range(len(buf) - self.MIN_LOCK_WORDS + 1):
            window = buf[start:]
            ranked = self.index.rank(window, max_candidates=32)
            if not ranked:
                continue
            best = ranked[0]
            runner_up = ranked[1] if len(ranked) > 1 else None
            runner_up_score = runner_up.score if runner_up else 0.0
            runner_up_matches = runner_up.matched_words if runner_up else 0
            margin = best.score - runner_up_score
            strong_match_count = best.matched_words >= max(self.MIN_LOCK_WORDS, len(window) - 2)
            clear_match_advantage = best.matched_words >= runner_up_matches + self.LOCK_MATCH_ADVANTAGE
            # A weak candidate is never shown — it only seeds a pending guess
            # that a later continuation can confirm.
            if weak is None and best.score >= 0.60 and best.matched_words >= max(3, len(window) - 3):
                weak = (best, len(window), margin)
            if best.score < self.LOCK_SCORE and not strong_match_count:
                continue
            if margin < self.LOCK_MARGIN and not clear_match_advantage:
                continue
            # A long exact run is distinctive evidence on its own; fuzzier
            # matches must contain a rare trigram.
            exact_run = best.matched_words == len(window) and len(window) >= 5 and best.score >= 0.9
            strict = (
                best.score >= self.FINAL_LOCK_SCORE
                and strong_match_count
                and (margin >= self.FINAL_LOCK_MARGIN or clear_match_advantage)
                and (exact_run or self._has_distinctive_ngram(best.flat_idx, window))
            )
            if strict:
                return self._lock(best, len(window), margin, via="strict")
            if soft is None:
                soft = (best, len(window), margin)
        if soft is not None:
            self._last_detect_found_candidate = True
            best, n, margin = soft
            if self._pending_lock is not None and self._detect_version > self._pending_lock[2]:
                prev_idx, prev_n, _ = self._pending_lock
                start_agrees = abs(best.flat_idx - prev_idx) <= self.PENDING_AGREE_WORDS
                end_agrees = abs((best.flat_idx + n) - (prev_idx + prev_n)) <= self.PENDING_AGREE_WORDS
                if start_agrees or end_agrees:
                    return self._lock(best, n, margin, confirmed=True, via="agree")
            self._pending_lock = (best.flat_idx, n, self._detect_version)
            self._pending_misses = 0
            return None
        if weak is not None:
            self._last_detect_found_candidate = True
            if self._pending_lock is None:
                best, n, _ = weak
                self._pending_lock = (best.flat_idx, n, self._detect_version)
                self._pending_misses = 0
            return None
        self._last_detect_found_candidate = self._pending_lock is not None
        if self._pending_lock is not None:
            self._pending_misses += 1
            if self._pending_misses >= self.PENDING_MAX_MISSES:
                self._pending_lock = None
                self._last_detect_found_candidate = False
        return None

    def _pending_continuation(self) -> Event | None:
        if self._pending_lock is None:
            return None
        prev_idx, prev_n, stored_version = self._pending_lock
        delta = self._detect_version - stored_version
        if delta < 2 or delta > len(self._detect_buf):
            return None
        new_words = self._detect_buf[-delta:]
        anchor = prev_idx + prev_n
        best_drift: tuple[float, int, int] | None = None
        for drift in (-1, 0, 1):
            start = anchor + drift
            if start < 0 or start + len(new_words) > len(self.index.flat_words):
                continue
            canonical = self.index.flat_words[start : start + len(new_words)]
            sims = [
                1.0 if heard == expected else SequenceMatcher(None, heard, expected).ratio()
                for heard, expected in zip(new_words, canonical)
            ]
            matched = sum(1 for s in sims if s >= 0.72)
            score = sum(sims) / len(sims)
            if score >= 0.68 and matched >= max(2, len(new_words) - 2):
                if best_drift is None or score > best_drift[0]:
                    best_drift = (score, start, matched)
        if best_drift is None:
            return None
        score, start, matched = best_drift
        return self._lock(
            Candidate(prev_idx, score, matched),
            start + len(new_words) - prev_idx,
            margin=0.1,
            confirmed=True,
            via="continuation",
        )

    def _lock(self, best: Candidate, n: int, margin: float, confirmed: bool = False, via: str = "") -> Event:
        self.locked = True
        self.pos = best.flat_idx + n
        self.confidence = min(1.0, best.score * 0.8 + margin * 0.2 + (0.1 if confirmed else 0.0))
        self._detect_buf.clear()
        self._pending_lock = None
        self._pending_misses = 0
        detail = f"locked at {self.index.location_str(best.flat_idx)} [{via}]"
        if confirmed:
            detail += " (confirmed across utterances)"
        return Event(EventType.LOCKED, self.pos, detail=detail, confidence=self.confidence)

    def _has_distinctive_ngram(self, flat_idx: int, window: list[str]) -> bool:
        """True if the matched window contains at least one exact trigram that
        is rare in the Quran — common-phrase chains alone never justify a lock."""
        for i in range(len(window) - 2):
            trigram = tuple(window[i : i + 3])
            canonical = tuple(self.index.flat_words[flat_idx + i : flat_idx + i + 3])
            if trigram == canonical and len(self.index.ngrams.get(trigram, [])) <= self.DISTINCTIVE_NGRAM_MAX:
                return True
        return False

    def _detect_short(self) -> Event | None:
        """Lock on a short utterance only when the match is exact and unambiguous
        (e.g. a unique word like "والفجر" opening 89:1)."""
        buf = self._detect_buf
        if not buf:
            return None
        ranked = self.index.rank(buf, max_candidates=256)
        self._last_detect_found_candidate = bool(ranked)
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
        self._pending_lock = None
        self._pending_misses = 0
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
        return pos.word_idx == 4 and words[:4] == list(self.BASMALA)

    # ------------------------------------------------------------- tentative
    def _try_tentative_opening(self, buf: list[str]) -> Event | None:
        """Special case: several surahs share an identical opening verse
        ("الم" opens 2, 3, 29, 30, 31, 32; "حم" opens 40-46; ...). When the
        heard words match such a shared opening exactly up to the end of
        verse 1, assume the most popular one (lowest surah number, so "الم"
        shows Al-Baqarah) and resolve to the real surah once the next verse
        is heard — see _track_tentative."""
        if not buf:
            return None
        ranked = self.index.rank(buf, max_candidates=64)
        if not ranked:
            return None
        best = ranked[0]
        strong_match = best.matched_words >= max(self.MIN_LOCK_WORDS, len(buf) - 2)
        if best.score < self.LOCK_SCORE and not strong_match:
            return None
        if len(buf) < self.MIN_LOCK_WORDS and (
            best.matched_words != len(buf) or best.score < self.SHORT_LOCK_SCORE
        ):
            return None
        tied = [c for c in ranked if best.score - c.score < self.LOCK_MARGIN]
        openers: list[Candidate] = []
        seen_surahs: set[int] = set()
        for candidate in tied:
            verse = self.index.verse_of(candidate.flat_idx)
            if verse["ayah"] != 1 or verse["surah"] in seen_surahs:
                continue
            words = verse["norm"].split()
            content_offset = 4 if len(words) > 4 and tuple(words[:4]) == self.BASMALA else 0
            end = self.index.position(candidate.flat_idx).word_idx + len(buf)
            # The match must reach the end of verse 1 and cover at least one
            # content word past the basmala — only then is the opening truly
            # indistinguishable from the other candidates'.
            if end != len(words) or end <= content_offset:
                continue
            seen_surahs.add(verse["surah"])
            openers.append(candidate)
        if len(openers) < 2:
            return None
        openers.sort(key=lambda c: self.index.verse_of(c.flat_idx)["surah"])
        chosen = openers[0]
        self.locked = True
        self.pos = chosen.flat_idx + len(buf)
        self.confidence = 0.5
        self._tentative = [_TentativeCandidate(pos=c.flat_idx + len(buf)) for c in openers]
        self._tentative_words = 0
        self._tentative_unmatched = 0
        self._pending_lock = None
        self._pending_misses = 0
        self._detect_buf.clear()
        verse = self.index.verse_of(chosen.flat_idx)
        return Event(
            EventType.LOCKED,
            self.pos - 1,  # display the opening verse just recited
            detail=f"tentative shared opening, assuming {verse['surah_name']}",
            confidence=self.confidence,
            tentative=True,
        )

    def _track_tentative(self, word: str) -> list[Event]:
        """While tentatively locked on a shared opening, score the word against
        every candidate surah (positions advance in lockstep). Once one surah
        pulls ahead, settle on it; if it isn't the assumed one, correct the
        lock before normal tracking continues."""
        assert self._tentative is not None
        matched = False
        for cand in self._tentative:
            if cand.pos < len(self.index) and word_similar(word, self.index.word_at(cand.pos)):
                cand.score += 1.0
                matched = True
            else:
                cand.score -= 0.5
        if not matched:
            # ASR noise or a different passage entirely: don't advance, and
            # give up the tentative lock if nothing matches for a while.
            self._tentative_unmatched += 1
            if self._tentative_unmatched >= self.TENTATIVE_LOST_AFTER:
                lost_at = self.pos
                self.locked = False
                self.pos = -1
                self.confidence = 0.0
                self._tentative = None
                return [Event(EventType.LOST, lost_at, detail="tentative opening lock lost")]
            return []
        self._tentative_unmatched = 0
        for cand in self._tentative:
            cand.pos += 1
        self._tentative_words += 1
        main = self._tentative[0]
        self.pos = main.pos
        self.confidence = min(1.0, self.confidence + 0.02)
        ranked = sorted(self._tentative, key=lambda c: c.score, reverse=True)
        leader, runner_up = ranked[0], ranked[1]
        settled = leader.score >= runner_up.score + self.TENTATIVE_MARGIN
        if settled or self._tentative_words >= self.TENTATIVE_RESOLVE_WORDS:
            if leader is main:
                # The assumed surah pulled ahead: confirmed, keep tracking.
                self._tentative = None
                return [Event(
                    EventType.ADVANCED, self.pos,
                    detail="tentative opening confirmed",
                    confidence=self.confidence,
                )]
            return [self._resolve_tentative(leader)]
        return [Event(
            EventType.ADVANCED, self.pos,
            detail="tentative",
            confidence=self.confidence,
            tentative=True,
        )]

    def _resolve_tentative(self, winner: _TentativeCandidate) -> Event:
        self.pos = winner.pos
        self.confidence = 0.75
        self._tentative = None
        self._tentative_words = 0
        self._tentative_unmatched = 0
        return Event(
            EventType.LOCKED,
            self.pos,
            detail=f"resolved shared opening at {self.index.location_str(winner.pos)}",
            confidence=self.confidence,
            force=True,
        )

    # ---------------------------------------------------------------- track
    def _clear_pending_discrepancy(self) -> None:
        self._pending_bad.clear()
        self._pending_bad_batch = None
        self._pending_skip = None

    def _track(self, word: str, batch: int) -> list[Event]:
        events: list[Event] = []
        if self.pos >= len(self.index):
            return events
        expected = self.index.word_at(self.pos)

        if word_similar(word, expected):
            self._clear_pending_discrepancy()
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

        pending_skip = self._pending_skip
        if pending_skip is not None:
            repeated_candidate = batch != pending_skip.first_batch and word_similar(
                word, self.index.word_at(pending_skip.target)
            )
            continued_candidate = pending_skip.next_pos < len(self.index) and word_similar(
                word, self.index.word_at(pending_skip.next_pos)
            )
            if repeated_candidate or continued_candidate:
                if continued_candidate:
                    pending_skip.heard.append(word)
                    pending_skip.next_pos += 1
                if batch != pending_skip.first_batch:
                    self._skip_rewind_pos = pending_skip.start
                    self.pos = pending_skip.next_pos
                    skipped = pending_skip.skipped
                    heard = pending_skip.heard
                    self._clear_pending_discrepancy()
                    self._unmatched_streak = 0
                    self.confidence = max(0.0, self.confidence - 0.03 * len(skipped))
                    events.append(
                        Event(
                            EventType.SKIP,
                            self.pos,
                            detail=f"skipped {len(skipped)} word(s)",
                            expected=skipped,
                            heard=heard,
                            confidence=self.confidence,
                        )
                    )
                    return events
                return events
            self._pending_skip = None

        repeat_start = max(0, self.pos - self.REPEAT_LOOKBEHIND)
        repeated = self.index.expected_words(repeat_start, self.pos - repeat_start)
        if any(word_similar(word, prior) for prior in repeated):
            self._clear_pending_discrepancy()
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
                self._clear_pending_discrepancy()
                self._pending_skip = _PendingSkip(
                    start=self.pos,
                    target=self.pos + ahead,
                    next_pos=self.pos + ahead + 1,
                    first_batch=batch,
                    skipped=skipped,
                    heard=[word],
                )
                events.append(
                    Event(
                        EventType.SUSPECTED_MISTAKE,
                        self.pos,
                        detail=f"possible skip of {ahead} word(s)",
                        expected=skipped,
                        heard=[word],
                        confidence=self.confidence,
                    )
                )
                return events

        if not self._pending_bad:
            self._pending_bad_batch = batch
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
        independently_confirmed = self._pending_bad_batch is not None and batch != self._pending_bad_batch
        if (
            len(self._pending_bad) >= self.MISTAKE_CONFIRM
            and independently_confirmed
            and self._last_correction_pos != self.pos
        ):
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
            self._clear_pending_discrepancy()
            self._unmatched_streak = 0
            events.append(Event(EventType.LOST, lost_at, detail="alignment confidence lost"))
        return events
