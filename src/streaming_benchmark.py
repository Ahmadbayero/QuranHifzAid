"""Streaming replay benchmark: feed real recitation audio in chunks and measure
time-to-lock, position accuracy, update latency, and real-time factor.

Usage:
    python src/streaming_benchmark.py --n 30 --model quran-ft
"""
import argparse
import json
import re
import time
from pathlib import Path

import numpy as np
from pydub import AudioSegment

from asr import ASR
from inference import InferenceSession, StreamingConfig
from protocol import MessageType
from quran_index import QuranIndex

ROOT = Path(__file__).resolve().parent.parent
AUDIO_DIR = ROOT / "000_versebyverse"
FNAME = re.compile(r"^(\d{3})(\d{3})\.mp3$")
CHUNK_MS = 100
SILENCE_PAD_S = 0.5


def load_audio(path: Path) -> np.ndarray:
    seg = AudioSegment.from_mp3(str(path)).set_channels(1).set_frame_rate(16000)
    samples = np.array(seg.get_array_of_samples(), dtype=np.float32) / 32768.0
    return samples


def run_benchmark(asr: ASR, index: QuranIndex, files: list[Path]) -> dict:
    results = []
    for f in files:
        m = FNAME.match(f.name)
        surah, ayah = int(m.group(1)), int(m.group(2))
        audio = load_audio(f)
        if len(audio) == 0:
            continue

        session = InferenceSession(index)
        session.start(1)
        config = StreamingConfig()
        sr = config.sample_rate
        chunk_samples = int(sr * CHUNK_MS / 1000)
        window_samples = int(config.window_seconds * sr)
        stride_samples = int(config.stride_seconds * sr)
        silence_pad = int(SILENCE_PAD_S * sr)

        audio = np.concatenate([audio, np.zeros(silence_pad, dtype=np.float32)])
        audio_duration = len(audio) / sr

        t0 = time.monotonic()
        time_to_lock = None
        locked_correctly = False
        position_events = 0
        correction_count = 0
        last_transcribe_offset = -stride_samples

        for offset in range(0, len(audio), chunk_samples):
            chunk = audio[offset : offset + chunk_samples]
            end = offset + chunk_samples
            samples_since_transcribe = end - last_transcribe_offset
            is_final = end >= len(audio)

            if not is_final and samples_since_transcribe < stride_samples:
                continue

            window = audio[max(0, end - window_samples) : end]
            text = asr.transcribe(window)
            last_transcribe_offset = end

            events = session.accept_hypothesis(1, text, final=is_final)
            for ev in events:
                if ev.type == MessageType.POSITION and ev.payload.get("surah") is not None:
                    position_events += 1
                    if time_to_lock is None:
                        time_to_lock = time.monotonic() - t0
                        locked_correctly = (
                            ev.payload["surah"] == surah and ev.payload["ayah"] == ayah
                        )
                if ev.type == MessageType.CONFIRMED_MISTAKE:
                    correction_count += 1

        wall_time = time.monotonic() - t0
        rtf = wall_time / max(audio_duration, 0.001)

        results.append(
            {
                "surah": surah,
                "ayah": ayah,
                "audio_duration": audio_duration,
                "wall_time": wall_time,
                "rtf": rtf,
                "time_to_lock": time_to_lock,
                "locked_correctly": locked_correctly,
                "position_events": position_events,
                "corrections": correction_count,
            }
        )
        status = "OK" if locked_correctly else "MISS"
        lock_str = f"{time_to_lock:.2f}s" if time_to_lock is not None else "—"
        print(
            f"{surah}:{ayah:<4} {status:<5} lock={lock_str:<8}  "
            f"rtf={rtf:.2f}  events={position_events}  corrections={correction_count}"
        )

    total = len(results)
    locked = sum(1 for r in results if r["time_to_lock"] is not None)
    correct = sum(1 for r in results if r["locked_correctly"])
    rtfs = [r["rtf"] for r in results]
    lock_times = [r["time_to_lock"] for r in results if r["time_to_lock"] is not None]

    summary = {
        "total": total,
        "locked": locked,
        "correct_lock": correct,
        "lock_rate": locked / max(total, 1),
        "accuracy": correct / max(total, 1),
        "avg_rtf": sum(rtfs) / max(len(rtfs), 1),
        "avg_time_to_lock": sum(lock_times) / max(len(lock_times), 1) if lock_times else None,
        "false_corrections": sum(1 for r in results if r["corrections"] > 0 and r["locked_correctly"]),
    }

    print(f"\n--- Summary ---")
    print(f"Total: {total}  Locked: {locked}  Correct: {correct}")
    print(f"Lock rate: {summary['lock_rate']:.1%}  Accuracy: {summary['accuracy']:.1%}")
    print(f"Avg RTF: {summary['avg_rtf']:.2f}  Avg time-to-lock: {summary['avg_time_to_lock']}")
    print(f"False corrections: {summary['false_corrections']}")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--model", default="quran-ft")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--save", default="", help="save results JSON to this path")
    args = ap.parse_args()

    index = QuranIndex()
    asr = ASR(args.model)

    files = sorted(f for f in AUDIO_DIR.glob("*.mp3") if FNAME.match(f.name))
    import random

    random.seed(args.seed)
    sample = random.sample(files, min(args.n, len(files)))

    summary = run_benchmark(asr, index, sample)

    if args.save:
        Path(args.save).write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"Saved to {args.save}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
