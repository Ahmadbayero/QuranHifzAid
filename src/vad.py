"""Silero VAD (ONNX) streaming wrapper: per-32ms-frame speech probabilities."""
from pathlib import Path

import numpy as np
import onnxruntime as ort

MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "silero_vad.onnx"
FRAME_SAMPLES = 512   # 32 ms at 16 kHz
CONTEXT_SAMPLES = 64  # rolling context the v5 model expects prepended to each frame


class SileroVAD:
    """Stateful streaming VAD. Feed float32 mono 16 kHz samples via push();
    get one speech probability per complete 32 ms frame."""

    def __init__(self, model_path: Path = MODEL_PATH, sample_rate: int = 16000):
        if sample_rate != 16000:
            raise ValueError("SileroVAD only supports 16 kHz audio")
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        self._session = ort.InferenceSession(
            str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self._sr = np.array(sample_rate, dtype=np.int64)
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, CONTEXT_SAMPLES), dtype=np.float32)
        self._pending = np.empty(0, dtype=np.float32)
        self.last_probability = 0.0

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, CONTEXT_SAMPLES), dtype=np.float32)
        self._pending = np.empty(0, dtype=np.float32)
        self.last_probability = 0.0

    def push(self, samples: np.ndarray) -> list[float]:
        """Feed samples; returns speech probabilities for each complete frame."""
        if not len(samples):
            return []
        self._pending = np.concatenate((self._pending, samples))
        n_frames = len(self._pending) // FRAME_SAMPLES
        probs: list[float] = []
        for i in range(n_frames):
            frame = self._pending[i * FRAME_SAMPLES : (i + 1) * FRAME_SAMPLES][None, :]
            inp = np.concatenate((self._context, frame), axis=1)
            out, self._state = self._session.run(
                None, {"input": inp, "state": self._state, "sr": self._sr}
            )
            probs.append(float(out[0][0]))
            self._context = inp[..., -CONTEXT_SAMPLES:]
        self._pending = self._pending[n_frames * FRAME_SAMPLES :]
        if probs:
            self.last_probability = probs[-1]
        return probs
