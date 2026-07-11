"""Offline word-level alignment of canonical ayah text to verse MP3s.

Uses faster-whisper word timestamps on the reference recitation audio to
derive per-word timing. Produces a versioned manifest and optional WAV clips
for correction playback.

Usage:
    python src/align_words.py --surah 1 --ayah 1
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
from normalize import normalize, words as norm_words
from quran_index import QuranIndex

ROOT = Path(__file__).resolve().parent.parent
AUDIO_DIR = ROOT / "000_versebyverse"
MANIFEST_PATH = ROOT / "data" / "word_timings.json"
CLIP_DIR = ROOT / "corrections"
FNAME = re.compile(r"^(\d{3})(\d{3})\.mp3$")
CLIP_PAD_MS = 200
MIN_PROBABILITY = 0.4
MANIFEST_VERSION = 1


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


def align_verse(asr: ASR, index: QuranIndex, surah: int, ayah: int) -> dict | None:
    audio_path = AUDIO_DIR / f"{surah:03d}{ayah:03d}.mp3"
    if not audio_path.exists():
        return None

    verse = None
    for v in index.verses:
        if v["surah"] == surah and v["ayah"] == ayah:
            verse = v
            break
    if verse is None:
        return None

    canonical_words = verse["norm"].split()
    audio, sr = load_audio(audio_path)
    raw_words = asr.transcribe_with_timestamps(audio)
    if not raw_words:
        return None

    asr_words = [norm_words(w["word"]) for w in raw_words]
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
        return None

    avg_prob = sum(t["probability"] for t in timings) / len(timings)
    return {
        "surah": surah,
        "ayah": ayah,
        "words": timings,
        "avg_probability": avg_prob,
        "reliable": avg_prob >= MIN_PROBABILITY,
    }


def generate_clips(entry: dict, audio_path: Path) -> int:
    if not entry["reliable"]:
        return 0
    seg = AudioSegment.from_mp3(str(audio_path))
    surah = entry["surah"]
    ayah = entry["ayah"]
    count = 0
    for i, w in enumerate(entry["words"]):
        if w["probability"] < MIN_PROBABILITY:
            continue
        start_ms = max(0, int(w["start"] * 1000) - CLIP_PAD_MS)
        end_ms = min(len(seg), int(w["end"] * 1000) + CLIP_PAD_MS)
        clip = seg[start_ms:end_ms]
        clip_path = CLIP_DIR / f"{surah:03d}{ayah:03d}_{i:03d}.wav"
        clip_path.parent.mkdir(parents=True, exist_ok=True)
        clip.export(str(clip_path), format="wav")
        count += 1
    return count


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--surah", type=int)
    ap.add_argument("--ayah", type=int)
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

    if args.batch:
        files = sorted(f for f in AUDIO_DIR.glob("*.mp3") if FNAME.match(f.name))
        if args.limit:
            files = files[: args.limit]
    elif args.surah and args.ayah:
        files = [AUDIO_DIR / f"{args.surah:03d}{args.ayah:03d}.mp3"]
    else:
        ap.error("specify --surah and --ayah, or --batch")

    aligned = skipped = 0
    for f in files:
        m = FNAME.match(f.name)
        surah, ayah = int(m.group(1)), int(m.group(2))
        key = f"{surah}:{ayah}"
        entry = align_verse(asr, index, surah, ayah)
        if entry is None:
            skipped += 1
            continue
        entries[key] = entry
        aligned += 1
        status = "OK" if entry["reliable"] else "LOW-CONF"
        print(f"{key:<10} {status:<10} {len(entry['words'])} words  prob={entry['avg_probability']:.2f}")
        if args.generate_clips and entry["reliable"]:
            clips = generate_clips(entry, f)
            print(f"  -> {clips} clips")

    manifest = {"version": MANIFEST_VERSION, "entries": entries}
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nAligned: {aligned}  Skipped: {skipped}  Total manifest entries: {len(entries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
