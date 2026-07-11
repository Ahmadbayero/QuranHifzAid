"""Offline benchmark: transcribe verse mp3s and check auto-detection accuracy."""
import argparse
import random
import re
from pathlib import Path

from asr import ASR
from normalize import words as norm_words
from quran_index import QuranIndex

AUDIO_DIR = Path(__file__).resolve().parent.parent / "000_versebyverse"
FNAME = re.compile(r"^(\d{3})(\d{3})\.mp3$")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30, help="number of random verses")
    ap.add_argument("--model", default="small")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    index = QuranIndex()
    asr = ASR(args.model)

    files = [f for f in AUDIO_DIR.glob("*.mp3") if FNAME.match(f.name)]
    random.seed(args.seed)
    sample = random.sample(files, min(args.n, len(files)))

    correct = ambiguous = wrong = 0
    for f in sample:
        m = FNAME.match(f.name)
        surah, ayah = int(m.group(1)), int(m.group(2))
        words = norm_words(asr.transcribe_file(str(f)))
        hits = index.search(words[:8] if len(words) >= 8 else words)
        locs = {(index.verse_of(h)["surah"], index.verse_of(h)["ayah"]) for h in hits}
        if (surah, ayah) in locs and len(locs) == 1:
            correct += 1
            status = "OK"
        elif (surah, ayah) in locs:
            ambiguous += 1
            status = f"AMBIG ({len(locs)} candidates)"
        else:
            wrong += 1
            status = f"MISS (got {sorted(locs)[:3]})"
        print(f"{surah}:{ayah:<4} {status:<25} {' '.join(words[:8])}")

    total = correct + ambiguous + wrong
    print(f"\ncorrect: {correct}/{total}  ambiguous: {ambiguous}  wrong: {wrong}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
