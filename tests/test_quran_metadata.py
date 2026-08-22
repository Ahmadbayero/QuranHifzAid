import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from quran_index import JUZ_STARTS, NUM_JUZ, NUM_SURAHS, QuranIndex


@pytest.fixture(scope="module")
def index() -> QuranIndex:
    # Loads only data/quran.json — no ASR/audio dependencies.
    return QuranIndex()


# ------------------------------------------------------------------ surahs
def test_surah_summaries_cover_all_114(index):
    summaries = index.surah_summaries()
    assert len(summaries) == NUM_SURAHS
    assert [s["number"] for s in summaries] == list(range(1, NUM_SURAHS + 1))
    for summary in summaries:
        assert summary["name"]
        assert summary["ayah_count"] > 0
        assert summary["start_flat_index"] >= 0
    # canonical ayah counts
    by_number = {s["number"]: s for s in summaries}
    assert by_number[1]["ayah_count"] == 7
    assert by_number[2]["ayah_count"] == 286
    assert by_number[9]["ayah_count"] == 129
    assert by_number[112]["ayah_count"] == 4
    assert by_number[114]["ayah_count"] == 6


def test_surah_start_flat_indices_are_ordered_and_partition_words(index):
    summaries = index.surah_summaries()
    starts = [s["start_flat_index"] for s in summaries]
    assert starts == sorted(starts)
    assert starts[0] == 0
    # each surah's words end where the next surah begins
    for current, nxt in zip(summaries, summaries[1:]):
        end = index.verse_starts[
            index.verse_index_at(nxt["number"], 1)
        ]
        assert end == nxt["start_flat_index"] > current["start_flat_index"]


def test_surah_ayahs_have_verse_start_flat_indices(index):
    ayahs = index.surah_ayahs(1)
    assert len(ayahs) == 7
    assert [a["ayah"] for a in ayahs] == list(range(1, 8))
    assert ayahs[0]["start_flat_index"] == 0
    assert ayahs[0]["verse_index"] == 0
    starts = [a["start_flat_index"] for a in ayahs]
    assert starts == sorted(starts)
    for entry in ayahs:
        verse = index.verses[entry["verse_index"]]
        assert verse["ayah"] == entry["ayah"]
        first_word = verse["norm"].split()[0]
        assert index.flat_words[entry["start_flat_index"]] == first_word


def test_surah_ayahs_invalid_surah(index):
    with pytest.raises(ValueError, match="Unknown surah"):
        index.surah_ayahs(0)
    with pytest.raises(ValueError, match="Unknown surah"):
        index.surah_ayahs(115)


# ------------------------------------------------------------------ juz
def test_juz_summaries_cover_all_30_contiguously(index):
    summaries = index.juz_summaries()
    assert len(summaries) == NUM_JUZ
    assert summaries[0]["start"] == {"surah": 1, "ayah": 1}
    assert summaries[-1]["end"] == {"surah": 114, "ayah": 6}
    for current, nxt in zip(summaries, summaries[1:]):
        current_end_idx = index.verse_index_at(
            current["end"]["surah"], current["end"]["ayah"]
        )
        next_start_idx = index.verse_index_at(
            nxt["start"]["surah"], nxt["start"]["ayah"]
        )
        # inclusive, contiguous, ordered ranges
        assert next_start_idx == current_end_idx + 1


def test_juz_bounds_match_canonical_starts(index):
    for juz, (surah, ayah) in JUZ_STARTS.items():
        bounds = index.juz_bounds(juz)
        assert bounds["juz"] == juz
        assert bounds["start"] == {"surah": surah, "ayah": ayah}


def test_partial_juz_boundaries(index):
    # Juz 2 starts mid-surah at 2:142, so juz 1 ends at 2:141.
    assert index.juz_bounds(1)["end"] == {"surah": 2, "ayah": 141}
    assert index.juz_bounds(2)["start"] == {"surah": 2, "ayah": 142}
    # Juz 12 starts mid-surah at 11:6; juz 11 ends at 11:5.
    assert index.juz_bounds(11)["end"] == {"surah": 11, "ayah": 5}
    assert index.juz_bounds(12)["start"] == {"surah": 11, "ayah": 6}
    # Juz 30 runs from 78:1 to the end of the Quran.
    juz30 = index.juz_bounds(30)
    assert juz30["start"] == {"surah": 78, "ayah": 1}
    assert juz30["end"] == {"surah": 114, "ayah": 6}


def test_juz_bounds_invalid(index):
    with pytest.raises(ValueError, match="Juz must be between"):
        index.juz_bounds(0)
    with pytest.raises(ValueError, match="Juz must be between"):
        index.juz_bounds(31)


# ------------------------------------------------------------------ locations
def test_flat_index_lookup_exact(index):
    assert index.verse_index_at(1, 1) == 0
    assert index.flat_index_at(1, 1) == 0
    last_verse_idx = len(index.verses) - 1
    assert index.verse_index_at(114, 6) == last_verse_idx
    assert index.flat_index_at(114, 6) == index.verse_starts[last_verse_idx]
    # flat index of a mid-quran location matches the verse's first word
    flat = index.flat_index_at(2, 142)
    verse = index.verses[index.verse_index_at(2, 142)]
    assert index.flat_words[flat] == verse["norm"].split()[0]
    assert index.flat_pos[flat].word_idx == 0


def test_location_payload(index):
    payload = index.location_payload(18, 75)
    assert payload["surah"] == 18
    assert payload["ayah"] == 75
    assert payload["word_index"] == 0
    assert payload["tracker_words"] == index.verses[payload["verse_index"]]["norm"].split()
    assert payload["flat_index"] == index.flat_index_at(18, 75)
    assert payload["verse_index"] == index.verse_index_at(18, 75)
    assert payload["text"] == index.verses[payload["verse_index"]]["text"]
    assert payload["next_verse"]["ayah"] == 76


def test_invalid_locations_raise(index):
    with pytest.raises(ValueError, match="Unknown Quran location 1:8"):
        index.verse_index_at(1, 8)  # surah 1 has only 7 ayahs
    with pytest.raises(ValueError, match="Unknown Quran location 115:1"):
        index.verse_index_at(115, 1)
    with pytest.raises(ValueError, match="Unknown Quran location"):
        index.flat_index_at(2, 0)


# ------------------------------------------------------------------ ranges
def test_resolve_surah_range(index):
    r = index.resolve_range("surah", 1)
    assert r["type"] == "surah"
    assert r["start"] == {"surah": 1, "ayah": 1}
    assert r["end"] == {"surah": 1, "ayah": 7}
    assert r["start_verse_index"] == 0
    assert r["end_verse_index"] == 6
    assert r["ayah_count"] == 7
    assert r["start_flat_index"] == 0
    assert r["end_flat_index"] > r["start_flat_index"]

    r114 = index.resolve_range("surah", 114)
    assert r114["end_flat_index"] == len(index.flat_words)


def test_resolve_juz_range_contiguous_and_ordered(index):
    previous_end = -1
    for juz in range(1, NUM_JUZ + 1):
        r = index.resolve_range("juz", juz)
        assert r["start_verse_index"] == previous_end + 1  # contiguous
        assert r["end_verse_index"] >= r["start_verse_index"]  # ordered
        assert r["start_flat_index"] == index.verse_starts[r["start_verse_index"]]
        assert r["ayah_count"] == r["end_verse_index"] - r["start_verse_index"] + 1
        previous_end = r["end_verse_index"]
    assert previous_end == len(index.verses) - 1  # covers whole Quran


def test_resolve_range_juz1_partial_surah(index):
    r = index.resolve_range("juz", 1)
    assert r["start"] == {"surah": 1, "ayah": 1}
    assert r["end"] == {"surah": 2, "ayah": 141}
    assert r["ayah_count"] == 7 + 141


def test_resolve_range_invalid(index):
    with pytest.raises(ValueError, match="range_type"):
        index.resolve_range("page", 1)
    with pytest.raises(ValueError, match="Unknown surah"):
        index.resolve_range("surah", 200)
    with pytest.raises(ValueError, match="Juz must be between"):
        index.resolve_range("juz", 42)


# ------------------------------------------------------------------ prompts
def test_prompt_locations_leave_following_ayahs_in_range(index):
    prompts = index.prompt_locations("surah", 1, follow_ayahs=2)
    # surah 1 has 7 ayahs: prompts are ayahs 1..5 (each leaves 2 after it)
    assert [p["ayah"] for p in prompts] == [1, 2, 3, 4, 5]
    resolved = index.resolve_range("surah", 1)
    for p in prompts:
        assert p["verse_index"] + 2 <= resolved["end_verse_index"]
        assert p["flat_index"] == index.verse_starts[p["verse_index"]]


def test_prompt_locations_edge_cases(index):
    # exactly room for the prompt + followers
    only_one = index.prompt_locations("surah", 1, follow_ayahs=6)
    assert len(only_one) == 1
    assert only_one[0]["ayah"] == 1
    # no room at all
    assert index.prompt_locations("surah", 1, follow_ayahs=7) == []
    # zero followers -> every ayah in range is eligible
    all_ayahs = index.prompt_locations("surah", 112, follow_ayahs=0)
    assert len(all_ayahs) == 4


def test_prompt_locations_juz_partial_range(index):
    # juz 30 starts at 78:1; first prompt must be inside the juz
    prompts = index.prompt_locations("juz", 30, follow_ayahs=3)
    assert prompts[0]["surah"] == 78
    assert prompts[0]["ayah"] == 1
    resolved = index.resolve_range("juz", 30)
    last = prompts[-1]
    assert last["verse_index"] + 3 == resolved["end_verse_index"]
    assert last["surah"] == 114
    assert last["ayah"] == 3  # 114:3 leaves ayahs 4, 5, 6


def test_prompt_locations_invalid(index):
    with pytest.raises(ValueError, match="follow_ayahs"):
        index.prompt_locations("surah", 1, follow_ayahs=-1)
    with pytest.raises(ValueError, match="range_type"):
        index.prompt_locations("hizb", 1, follow_ayahs=1)
