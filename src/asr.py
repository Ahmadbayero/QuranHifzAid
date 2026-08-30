"""faster-whisper wrapper for Arabic Quran transcription."""
import os
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel

from normalize import words as norm_words

SAMPLE_RATE = 16000
MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
TAIL_WORD_PROBABILITY = 0.35
MIN_FILTERED_TRANSCRIPT_WORDS = 2


def _transcript_text(segments) -> str:
    segment_list = list(segments)
    timed_words = [
        word
        for segment in segment_list
        for word in (segment.words or [])
        if word.word.strip()
    ]
    if not timed_words:
        return " ".join(segment.text for segment in segment_list).strip()
    while (
        len(timed_words) > MIN_FILTERED_TRANSCRIPT_WORDS
        and getattr(timed_words[-1], "probability", None) is not None
        and timed_words[-1].probability < TAIL_WORD_PROBABILITY
    ):
        timed_words.pop()
    return " ".join(word.word.strip() for word in timed_words).strip()


def _resolve_model(model_size: str) -> str:
    """Return a local path if it exists, otherwise the size identifier for HF download."""
    for candidate in (MODELS_DIR / f"Systran--faster-whisper-{model_size}",
                      MODELS_DIR / model_size):
        if candidate.exists():
            return str(candidate)
    return model_size


class ASR:
    def __init__(self, model_size: str = "small", device: str | None = None):
        model_path = _resolve_model(model_size)
        if device is None:
            device = os.environ.get("ASR_DEVICE", "auto")
        compute_type = "float16" if device == "cuda" else "int8"
        self.model = WhisperModel(model_path, device=device, compute_type=compute_type)

    def transcribe(self, audio: np.ndarray) -> str:
        """Transcribe a float32 mono 16 kHz numpy array; returns raw Arabic text."""
        segments, _ = self.model.transcribe(
            audio,
            language="ar",
            beam_size=1,
            vad_filter=False,
            condition_on_previous_text=False,
            word_timestamps=True,
            hallucination_silence_threshold=0.5,
        )
        return _transcript_text(segments)

    def transcribe_words(self, audio: np.ndarray) -> list[str]:
        """Transcribe and return normalized word list."""
        return norm_words(self.transcribe(audio))

    def transcribe_file(self, path: str) -> str:
        segments, _ = self.model.transcribe(path, language="ar", beam_size=1)
        return " ".join(s.text for s in segments).strip()

    def transcribe_with_timestamps(self, audio: np.ndarray) -> list[dict]:
        """Transcribe and return word-level timestamps.

        Returns list of {word, start, end, probability}.
        """
        segments, _ = self.model.transcribe(
            audio,
            language="ar",
            beam_size=1,
            vad_filter=False,
            condition_on_previous_text=False,
            word_timestamps=True,
        )
        words = []
        for seg in segments:
            if seg.words:
                for w in seg.words:
                    words.append(
                        {
                            "word": w.word.strip(),
                            "start": w.start,
                            "end": w.end,
                            "probability": w.probability,
                        }
                    )
        return words
