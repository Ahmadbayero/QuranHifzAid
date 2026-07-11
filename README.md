# Quran Hifz Aid (Python prototype)

Listens to live Quran recitation, auto-detects the passage, flags word-level
mistakes and hesitations, and plays back the correct recitation from the
verse-by-verse mp3 library in `000_versebyverse/`.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python src/build_data.py          # downloads Quran text -> data/quran.json
```

`pydub` needs ffmpeg for mp3 decoding: `brew install ffmpeg`.

## Run

```bash
python src/recite.py              # live listening loop
python src/benchmark.py --n 50    # offline ASR/detection accuracy on the mp3 library
pytest tests/                     # unit tests
```

## How it works

mic -> VAD chunking -> faster-whisper (small) -> Arabic normalization ->
n-gram verse search (auto-detect) -> word-level tracking -> mistake /
hesitation detection -> plays the correct ayah aloud.
