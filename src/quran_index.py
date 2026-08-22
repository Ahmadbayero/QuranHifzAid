"""Quran word index and n-gram search for auto-detecting the recited passage."""
import json
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "quran.json"
NGRAM = 3

# Canonical start (surah, ayah) of each of the 30 ajza (Hafs/Madinah standard).
# Juz 30 runs to the end of the Quran (114:6).
JUZ_STARTS: dict[int, tuple[int, int]] = {
    1: (1, 1),
    2: (2, 142),
    3: (2, 253),
    4: (3, 93),
    5: (4, 24),
    6: (4, 148),
    7: (5, 82),
    8: (6, 111),
    9: (7, 88),
    10: (8, 41),
    11: (9, 93),
    12: (11, 6),
    13: (12, 53),
    14: (15, 1),
    15: (17, 1),
    16: (18, 75),
    17: (21, 1),
    18: (23, 1),
    19: (25, 21),
    20: (27, 56),
    21: (29, 46),
    22: (33, 31),
    23: (36, 28),
    24: (39, 32),
    25: (41, 47),
    26: (46, 1),
    27: (51, 31),
    28: (58, 1),
    29: (67, 1),
    30: (78, 1),
}
NUM_JUZ = 30
NUM_SURAHS = 114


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
        # flat index of the first word of each verse (parallel to self.verses)
        self.verse_starts: list[int] = []
        # (surah, ayah) -> verse index
        self.location_index: dict[tuple[int, int], int] = {}
        for vi, v in enumerate(self.verses):
            self.verse_starts.append(len(self.flat_words))
            self.location_index[(int(v["surah"]), int(v["ayah"]))] = vi
            for wi, w in enumerate(v["norm"].split()):
                self.flat_words.append(w)
                self.flat_pos.append(Position(vi, wi))
        # surah number -> [first verse index, ayah count, surah name]
        self._surah_spans: dict[int, list[int]] = {}
        for vi, v in enumerate(self.verses):
            surah = int(v["surah"])
            if surah not in self._surah_spans:
                self._surah_spans[surah] = [vi, 0]
            self._surah_spans[surah][1] += 1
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
        if 0 <= verse_idx < len(self.verse_starts):
            return self.verse_starts[verse_idx]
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
            "tracker_words": verse["norm"].split(),
            "flat_index": bounded,
            "next_verse": next_verse,
        }

    # ---------------------------------------------------------------- metadata
    def verse_index_at(self, surah: int, ayah: int) -> int:
        """Return the verse index for a (surah, ayah) location.

        Raises ValueError if the location does not exist in the data.
        """
        verse_idx = self.location_index.get((int(surah), int(ayah)))
        if verse_idx is None:
            raise ValueError(f"Unknown Quran location {surah}:{ayah}")
        return verse_idx

    def flat_index_at(self, surah: int, ayah: int) -> int:
        """Return the flat index of the first word of the ayah at (surah, ayah)."""
        return self.verse_starts[self.verse_index_at(surah, ayah)]

    def location_payload(self, surah: int, ayah: int) -> dict:
        """Exact verse payload plus flat position for a (surah, ayah) location."""
        flat_idx = self.flat_index_at(surah, ayah)
        payload = self.verse_payload(flat_idx)
        payload["verse_index"] = self.flat_pos[flat_idx].verse_idx
        return payload

    def surah_summaries(self) -> list[dict]:
        """Summary of every surah: number, name, ayah count, first flat index."""
        summaries = []
        for surah in sorted(self._surah_spans):
            first_verse_idx, ayah_count = self._surah_spans[surah]
            summaries.append(
                {
                    "number": surah,
                    "name": self.verses[first_verse_idx]["surah_name"],
                    "ayah_count": ayah_count,
                    "start_flat_index": self.verse_starts[first_verse_idx],
                }
            )
        return summaries

    def surah_ayahs(self, surah: int) -> list[dict]:
        """All ayahs of one surah with verse index and verse-start flat index."""
        span = self._surah_spans.get(int(surah))
        if span is None:
            raise ValueError(f"Unknown surah {surah}")
        first_verse_idx, ayah_count = span
        return [
            {
                "surah": v["surah"],
                "surah_name": v["surah_name"],
                "ayah": v["ayah"],
                "text": v["text"],
                "verse_index": vi,
                "start_flat_index": self.verse_starts[vi],
            }
            for vi, v in enumerate(self.verses[first_verse_idx : first_verse_idx + ayah_count], start=first_verse_idx)
        ]

    def juz_bounds(self, juz: int) -> dict:
        """Inclusive start/end (surah, ayah) bounds of one juz (1-30)."""
        juz = int(juz)
        if juz not in JUZ_STARTS:
            raise ValueError(f"Juz must be between 1 and {NUM_JUZ}, got {juz}")
        start = JUZ_STARTS[juz]
        if juz < NUM_JUZ:
            next_start_verse_idx = self.verse_index_at(*JUZ_STARTS[juz + 1])
            end_verse = self.verses[next_start_verse_idx - 1]
        else:
            end_verse = self.verses[-1]
        return {
            "juz": juz,
            "start": {"surah": start[0], "ayah": start[1]},
            "end": {"surah": end_verse["surah"], "ayah": end_verse["ayah"]},
        }

    def juz_summaries(self) -> list[dict]:
        """Inclusive (surah, ayah) bounds for all 30 ajza."""
        return [self.juz_bounds(juz) for juz in range(1, NUM_JUZ + 1)]

    def resolve_range(self, range_type: str, number: int) -> dict:
        """Resolve a 'surah' or 'juz' range to inclusive, ordered bounds.

        Returns start/end locations plus verse and flat indices. The
        end_flat_index is exclusive so words can be sliced directly.
        """
        if range_type == "surah":
            span = self._surah_spans.get(int(number))
            if span is None:
                raise ValueError(f"Unknown surah {number}")
            start_verse_idx, ayah_count = span
            end_verse_idx = start_verse_idx + ayah_count - 1
        elif range_type == "juz":
            bounds = self.juz_bounds(number)
            start_verse_idx = self.verse_index_at(bounds["start"]["surah"], bounds["start"]["ayah"])
            end_verse_idx = self.verse_index_at(bounds["end"]["surah"], bounds["end"]["ayah"])
        else:
            raise ValueError(f"range_type must be 'surah' or 'juz', got {range_type!r}")
        start_verse = self.verses[start_verse_idx]
        end_verse = self.verses[end_verse_idx]
        return {
            "type": range_type,
            "number": int(number),
            "start": {"surah": start_verse["surah"], "ayah": start_verse["ayah"]},
            "end": {"surah": end_verse["surah"], "ayah": end_verse["ayah"]},
            "start_verse_index": start_verse_idx,
            "end_verse_index": end_verse_idx,
            "ayah_count": end_verse_idx - start_verse_idx + 1,
            "start_flat_index": self.verse_starts[start_verse_idx],
            "end_flat_index": (
                self.verse_starts[end_verse_idx + 1]
                if end_verse_idx + 1 < len(self.verses)
                else len(self.flat_words)
            ),
        }

    def prompt_locations(self, range_type: str, number: int, follow_ayahs: int) -> list[dict]:
        """Locations in a single surah/juz usable as quiz prompts."""
        return self.prompt_locations_span(range_type, number, number, follow_ayahs)

    def resolve_span(self, range_type: str, start: int, end: int) -> dict:
        """Resolve an inclusive span of surahs or ajza to verse/word bounds."""
        start_range = self.resolve_range(range_type, start)
        end_range = self.resolve_range(range_type, end)
        if start_range["start_verse_index"] > end_range["end_verse_index"]:
            raise ValueError("range start must not be after range end")
        return {
            "type": range_type,
            "start": start,
            "end": end,
            "start_location": start_range["start"],
            "end_location": end_range["end"],
            "start_verse_index": start_range["start_verse_index"],
            "end_verse_index": end_range["end_verse_index"],
            "ayah_count": end_range["end_verse_index"] - start_range["start_verse_index"] + 1,
            "start_flat_index": start_range["start_flat_index"],
            "end_flat_index": end_range["end_flat_index"],
        }

    def prompt_locations_span(self, range_type: str, start: int, end: int, follow_ayahs: int) -> list[dict]:
        """Locations in a span with enough following ayahs inside that span."""
        if follow_ayahs < 0:
            raise ValueError(f"follow_ayahs must be >= 0, got {follow_ayahs}")
        resolved = self.resolve_span(range_type, start, end)
        last_prompt_verse_idx = resolved["end_verse_index"] - follow_ayahs
        return [
            {
                "surah": v["surah"],
                "surah_name": v["surah_name"],
                "ayah": v["ayah"],
                "verse_index": vi,
                "flat_index": self.verse_starts[vi],
            }
            for vi, v in enumerate(
                self.verses[resolved["start_verse_index"] : last_prompt_verse_idx + 1],
                start=resolved["start_verse_index"],
            )
        ]

    def __len__(self) -> int:
        return len(self.flat_words)
