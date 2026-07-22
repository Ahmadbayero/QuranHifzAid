"""Offline word-level alignment of canonical ayah text to verse MP3s.

Uses faster-whisper word timestamps on the reference recitation audio to
derive per-word timing. Produces a versioned manifest and optional WAV clips
for correction playback.

Usage:
    python src/align_words.py --surah 1 --ayah 1
    python src/align_words.py --surahs 87,91-95,114
    python src/align_words.py --batch --limit 100
"""
import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from pydub import AudioSegment

from asr import ASR
from normalize import normalize
from quran_index import QuranIndex

ROOT = Path(__file__).resolve().parent.parent
AUDIO_DIR = ROOT / "000_versebyverse_shuraym"
MANIFEST_PATH = ROOT / "data" / "word_timings.json"
CLIP_DIR = ROOT / "corrections"
FNAME = re.compile(r"^(\d{3})(\d{3})\.mp3$")
CLIP_DURATION_S = 5.0
MIN_PROBABILITY = 0.4
SPLIT_AYAH_THRESHOLD_S = 10.0
MANIFEST_VERSION = 2


def load_audio(path: Path) -> tuple[np.ndarray, int]:
    seg = AudioSegment.from_mp3(str(path))
    samples = np.array(seg.get_array_of_samples(), dtype=np.float32)
    if seg.channels > 1:
        samples = samples[::seg.channels]
    samples /= 32768.0
    if seg.frame_rate != 16000:
        seg = seg.set_frame_rate(16000).set_channels(1)
        samples = np.array(seg.get_array_of_samples(), dtype=np.float32) / 32768.0
    return samples, 16000


def align_verse(asr: ASR, index: QuranIndex, surah: int, ayah: int) -> tuple[dict | None, str | None]:
    audio_path = AUDIO_DIR / f"{surah:03d}{ayah:03d}.mp3"
    if not audio_path.exists():
        return None, "missing_audio"

    verse = None
    for v in index.verses:
        if v["surah"] == surah and v["ayah"] == ayah:
            verse = v
            break
    if verse is None:
        return None, "non_canonical"

    canonical_words = verse["norm"].split()
    audio, sr = load_audio(audio_path)
    raw_words = asr.transcribe_with_timestamps(audio)
    if not raw_words:
        return None, "no_asr_words"

    asr_words = [normalize(w["word"]) for w in raw_words]
    asr_words = [w for w in asr_words if w]

    from difflib import SequenceMatcher

    matcher = SequenceMatcher(None, asr_words, canonical_words, autojunk=False)
    timings: list[dict] = []
    opcodes = matcher.get_opcodes()
    asr_idx = 0
    for tag, i1, i2, j1, j2 in opcodes:
        if tag in ("equal", "replace"):
            for k in range(j1, j2):
                src = k - j1 + i1
                if src < len(raw_words) and src < i2:
                    w = raw_words[src]
                    timings.append(
                        {
                            "word": canonical_words[k],
                            "start": w["start"],
                            "end": w["end"],
                            "probability": w.get("probability", 1.0),
                        }
                    )
                else:
                    if timings:
                        timings.append(
                            {
                                "word": canonical_words[k],
                                "start": timings[-1]["end"],
                                "end": timings[-1]["end"] + 0.3,
                                "probability": 0.0,
                            }
                        )
            asr_idx = i2
        elif tag == "insert":
            asr_idx = i2
        elif tag == "delete":
            for k in range(j1, j2):
                if timings:
                    timings.append(
                        {
                            "word": canonical_words[k],
                            "start": timings[-1]["end"],
                            "end": timings[-1]["end"] + 0.2,
                            "probability": 0.0,
                        }
                    )

    if not timings:
        return None, "no_aligned_timings"

    avg_prob = sum(t["probability"] for t in timings) / len(timings)
    return {
        "surah": surah,
        "ayah": ayah,
        "words": timings,
        "avg_probability": avg_prob,
        "reliable": bool(avg_prob >= MIN_PROBABILITY),
    }, None


def clip_word_range(words: list[dict], start_s: float, end_s: float) -> tuple[int, int]:
    covered = [
        i for i, word in enumerate(words)
        if word["end"] > start_s and word["start"] < end_s
    ]
    if covered:
        return covered[0], covered[-1]
    midpoint = (start_s + end_s) / 2.0
    nearest = min(
        range(len(words)),
        key=lambda i: abs(((words[i]["start"] + words[i]["end"]) / 2.0) - midpoint),
    )
    return nearest, nearest


def generate_fallback_entry(index: QuranIndex, surah: int, ayah: int, audio_path: Path) -> dict | None:
    """Create a manifest entry with synthetic timings when ASR alignment fails.

    Distributes words evenly across the audio duration so correction clips
    can still be generated and served.
    """
    verse = None
    for v in index.verses:
        if v["surah"] == surah and v["ayah"] == ayah:
            verse = v
            break
    if verse is None:
        return None
    if not audio_path.exists():
        return None

    canonical_words = verse["norm"].split()
    seg = AudioSegment.from_mp3(str(audio_path))
    duration_s = len(seg) / 1000.0
    n = len(canonical_words)
    if n == 0:
        return None
    per_word = duration_s / n
    timings = [
        {
            "word": canonical_words[i],
            "start": i * per_word,
            "end": (i + 1) * per_word,
            "probability": 0.0,
        }
        for i in range(n)
    ]
    return {
        "surah": surah,
        "ayah": ayah,
        "words": timings,
        "avg_probability": 0.0,
        "reliable": False,
    }


def generate_clips(entry: dict, audio_path: Path) -> list[dict]:
    words = entry["words"]
    if not words:
        return []
    seg = AudioSegment.from_mp3(str(audio_path))
    surah = entry["surah"]
    ayah = entry["ayah"]
    ayah_duration_s = len(seg) / 1000.0
    clip_windows: list[tuple[int, int]] = []
    if ayah_duration_s <= SPLIT_AYAH_THRESHOLD_S:
        clip_windows.append((0, len(seg)))
    else:
        clip_ms = int(CLIP_DURATION_S * 1000)
        for start_ms in range(0, len(seg), clip_ms):
            end_ms = min(len(seg), start_ms + clip_ms)
            if end_ms - start_ms < clip_ms and clip_windows:
                clip_windows[-1] = (clip_windows[-1][0], end_ms)
            else:
                clip_windows.append((start_ms, end_ms))
    clips: list[dict] = []
    for clip_index, (start_ms, end_ms) in enumerate(clip_windows):
        start_s = start_ms / 1000.0
        end_s = end_ms / 1000.0
        word_start_idx, word_end_idx = clip_word_range(words, start_s, end_s)
        clip_filename = f"{surah:03d}{ayah:03d}_{clip_index:03d}.wav"
        clip_path = CLIP_DIR / clip_filename
        clip_path.parent.mkdir(parents=True, exist_ok=True)
        seg[start_ms:end_ms].export(str(clip_path), format="wav")
        clips.append(
            {
                "clip_index": clip_index,
                "file": clip_filename,
                "start": start_s,
                "end": end_s,
                "word_start_index": word_start_idx,
                "word_end_index": word_end_idx,
            }
        )
    return clips


def parse_surahs(spec: str) -> list[int]:
    """Parse a surah spec like '87,91-95,114' into a sorted list of ints."""
    result: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            lo, hi = part.split("-", 1)
            result.extend(range(int(lo), int(hi) + 1))
        else:
            result.append(int(part))
    return sorted(set(result))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--surah", type=int)
    ap.add_argument("--ayah", type=int)
    ap.add_argument("--surahs", type=str, help="comma/range list e.g. 87,91-95,114")
    ap.add_argument("--batch", action="store_true", help="align all available verses")
    ap.add_argument("--limit", type=int, default=0, help="max verses in batch mode")
    ap.add_argument("--model", default="quran-ft")
    ap.add_argument("--generate-clips", action="store_true", default=True)
    args = ap.parse_args()

    asr = ASR(args.model)
    index = QuranIndex()

    existing: dict = {}
    if MANIFEST_PATH.exists():
        existing = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        if existing.get("version") != MANIFEST_VERSION:
            existing = {}

    entries = existing.get("entries", {})

    valid_verses: set[tuple[int, int]] = {(v["surah"], v["ayah"]) for v in index.verses}

    if args.batch:
        files = sorted(f for f in AUDIO_DIR.glob("*.mp3") if FNAME.match(f.name))
        if args.limit:
            files = files[: args.limit]
    elif args.surahs:
        surah_list = parse_surahs(args.surahs)
        files = []
        for s in surah_list:
            files.extend(sorted(AUDIO_DIR.glob(f"{s:03d}*.mp3")))
        if args.limit:
            files = files[: args.limit]
    elif args.surah and args.ayah:
        files = [AUDIO_DIR / f"{args.surah:03d}{args.ayah:03d}.mp3"]
    elif args.surah:
        files = sorted(AUDIO_DIR.glob(f"{args.surah:03d}*.mp3"))
        if args.limit:
            files = files[: args.limit]
    else:
        ap.error("specify --surah [--ayah], --surahs, or --batch")

    aligned = skipped = ignored = fallback = 0
    for f in files:
        m = FNAME.match(f.name)
        if not m:
            continue
        surah, ayah = int(m.group(1)), int(m.group(2))
        key = f"{surah}:{ayah}"

        if (surah, ayah) not in valid_verses:
            ignored += 1
            print(f"{key:<10} IGNORED    non-canonical track")
            continue

        entry, reason = align_verse(asr, index, surah, ayah)
        if entry is None:
            print(f"{key:<10} SKIP       reason={reason}")
            fb = generate_fallback_entry(index, surah, ayah, f)
            if fb is not None:
                clips = generate_clips(fb, f) if args.generate_clips else []
                fb["clips"] = clips
                entries[key] = fb
                fallback += 1
                print(f"  -> fallback entry ({len(fb['words'])} words, {len(clips)} clips)")
            else:
                skipped += 1
            continue

        clips = generate_clips(entry, f) if args.generate_clips else []
        entry["clips"] = clips
        entries[key] = entry
        aligned += 1
        status = "OK" if entry["reliable"] else "LOW-CONF"
        print(f"{key:<10} {status:<10} {len(entry['words'])} words  prob={entry['avg_probability']:.2f}")
        if args.generate_clips:
            print(f"  -> {len(clips)} clips")

    manifest = {"version": MANIFEST_VERSION, "entries": entries}
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nAligned: {aligned}  Fallback: {fallback}  Skipped: {skipped}  Ignored: {ignored}  Total manifest entries: {len(entries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
