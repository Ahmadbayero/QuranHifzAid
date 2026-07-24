"""Quran word index and n-gram search for auto-detecting the recited passage."""
import json
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "quran.json"
NGRAM = 3


@dataclass(frozen=True)
class Position:
    """A word position in the Quran: verse index + word index within verse."""

    verse_idx: int  # index into the verses list
    word_idx: int   # index of the word within the verse


@dataclass(frozen=True)
class Candidate:
    flat_idx: int
    score: float
    matched_words: int


class QuranIndex:
    def __init__(self, data_path: Path = DATA_PATH):
        self.verses: list[dict] = json.loads(data_path.read_text(encoding="utf-8"))
        # flat word list with positions
        self.flat_words: list[str] = []
        self.flat_pos: list[Position] = []
        for vi, v in enumerate(self.verses):
            for wi, w in enumerate(v["norm"].split()):
                self.flat_words.append(w)
                self.flat_pos.append(Position(vi, wi))
        # n-gram -> list of flat indices where the n-gram starts
        self.ngrams: dict[tuple[str, ...], list[int]] = defaultdict(list)
        self.word_positions: dict[str, list[int]] = defaultdict(list)
        for i, word in enumerate(self.flat_words):
            self.word_positions[word].append(i)
        for i in range(len(self.flat_words) - NGRAM + 1):
            self.ngrams[tuple(self.flat_words[i : i + NGRAM])].append(i)

    # ------------------------------------------------------------------ search
    def search(self, words: list[str], max_candidates: int = 50) -> list[int]:
        """Return flat indices where `words` plausibly starts.

        Uses the first n-gram as seed, then verifies the rest of the words.
        Returns [] if fewer than NGRAM words supplied or no match.
        """
        if len(words) < NGRAM:
            return []
        # Slide the seed n-gram over the start of the query so one bad ASR
        # word at the beginning doesn't kill the lookup.
        for offset in range(len(words) - NGRAM + 1):
            seed = tuple(words[offset : offset + NGRAM])
            candidates = self.ngrams.get(seed, [])
            if not candidates:
                continue
            verified = []
            for hit in candidates:
                start = hit - offset
                if start < 0:
                    continue
                tail = self.flat_words[start : start + len(words)]
                mismatches = sum(1 for a, b in zip(words, tail) if a != b)
                if mismatches <= max(0, len(words) // 5):  # tolerate ~20% ASR noise
                    verified.append(start)
                if len(verified) >= max_candidates:
                    break
            if verified:
                return verified
        return []

    def rank(self, words: list[str], max_candidates: int = 8) -> list[Candidate]:
        if not words:
            return []
        starts: set[int] = set()
        for offset, word in enumerate(words):
            for hit in self.word_positions.get(word, []):
                start = hit - offset
                if 0 <= start < len(self.flat_words):
                    starts.add(start)
        if not starts:
            return []
        ranked: list[Candidate] = []
        for start in starts:
            canonical = self.flat_words[start : start + len(words)]
            if len(canonical) != len(words):
                continue
            similarities = [
                1.0 if heard == expected else SequenceMatcher(None, heard, expected).ratio()
                for heard, expected in zip(words, canonical)
            ]
            matched = sum(score >= 0.72 for score in similarities)
            score = sum(similarities) / len(similarities)
            ranked.append(Candidate(start, score, matched))
        ranked.sort(key=lambda candidate: (candidate.score, candidate.matched_words), reverse=True)
        return ranked[:max_candidates]

    # ------------------------------------------------------------------ access
    def word_at(self, flat_idx: int) -> str:
        return self.flat_words[flat_idx]

    def position(self, flat_idx: int) -> Position:
        return self.flat_pos[flat_idx]

    def verse_of(self, flat_idx: int) -> dict:
        return self.verses[self.flat_pos[flat_idx].verse_idx]

    def location_str(self, flat_idx: int) -> str:
        v = self.verse_of(flat_idx)
        p = self.flat_pos[flat_idx]
        return f"{v['surah_name']} ({v['surah']}:{v['ayah']}) word {p.word_idx + 1}"

    def expected_words(self, flat_idx: int, n: int) -> list[str]:
        return self.flat_words[flat_idx : flat_idx + n]

    def ayah_start_flat_idx(self, flat_idx: int) -> int:
        """Return the flat index of the first word in the ayah containing *flat_idx*."""
        pos = self.flat_pos[flat_idx]
        return flat_idx - pos.word_idx

    def ayah_end_flat_idx(self, flat_idx: int) -> int:
        """Return the flat index just past the last word in the ayah containing *flat_idx*."""
        pos = self.flat_pos[flat_idx]
        verse_idx = pos.verse_idx
        if verse_idx + 1 < len(self.verses):
            return self.ayah_start_flat_idx_for_verse(verse_idx + 1)
        return len(self.flat_words)

    def ayah_start_flat_idx_for_verse(self, verse_idx: int) -> int:
        """Return the flat index of the first word in verse *verse_idx*."""
        for i, p in enumerate(self.flat_pos):
            if p.verse_idx == verse_idx:
                return i
        return 0

    def verse_payload(self, flat_idx: int) -> dict:
        bounded = min(max(flat_idx, 0), len(self.flat_words) - 1)
        position = self.position(bounded)
        verse = self.verses[position.verse_idx]
        next_verse = None
        if position.verse_idx + 1 < len(self.verses):
            following = self.verses[position.verse_idx + 1]
            next_verse = {
                "surah": following["surah"],
                "surah_name": following["surah_name"],
                "ayah": following["ayah"],
                "text": following["text"],
            }
        return {
            "surah": verse["surah"],
            "surah_name": verse["surah_name"],
            "ayah": verse["ayah"],
            "text": verse["text"],
            "word_index": position.word_idx,
            "flat_index": bounded,
            "next_verse": next_verse,
        }

    def __len__(self) -> int:
        return len(self.flat_words)
