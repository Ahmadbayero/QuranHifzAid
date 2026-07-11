"""Live recitation loop: listen -> transcribe -> track -> correct aloud."""
import argparse
import queue
import sys
import time

import numpy as np
import sounddevice as sd
import webrtcvad

from asr import ASR, SAMPLE_RATE
from playback import play_verse
from quran_index import QuranIndex
from tracker import EventType, Tracker

FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000
SILENCE_END_MS = 700          # silence that ends an utterance
HESITATION_S = 4.0            # silence that counts as being stuck
MAX_UTTERANCE_S = 10.0


class Listener:
    def __init__(self, vad_level: int = 2):
        self.vad = webrtcvad.Vad(vad_level)
        self.q: queue.Queue[bytes] = queue.Queue()
        self.stream = sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            blocksize=FRAME_SAMPLES,
            channels=1,
            dtype="int16",
            callback=self._callback,
        )

    def _callback(self, indata, frames, t, status):
        if status:
            print(f"[audio] {status}", file=sys.stderr)
        self.q.put(bytes(indata))

    def __enter__(self):
        self.stream.start()
        return self

    def __exit__(self, *exc):
        self.stream.stop()
        self.stream.close()

    def drain(self) -> None:
        while not self.q.empty():
            self.q.get_nowait()

    def next_utterance(self) -> tuple[np.ndarray | None, float]:
        """Block until an utterance ends.

        Returns (audio float32 array or None, trailing_silence_seconds).
        audio is None when silence exceeded HESITATION_S with no speech.
        """
        frames: list[bytes] = []
        in_speech = False
        silence_ms = 0
        start = time.monotonic()
        while True:
            frame = self.q.get()
            speech = self.vad.is_speech(frame, SAMPLE_RATE)
            if speech:
                in_speech = True
                silence_ms = 0
                frames.append(frame)
            else:
                silence_ms += FRAME_MS
                if in_speech:
                    frames.append(frame)
                    if silence_ms >= SILENCE_END_MS:
                        break
                elif silence_ms / 1000 >= HESITATION_S:
                    return None, silence_ms / 1000
            if in_speech and time.monotonic() - start > MAX_UTTERANCE_S:
                break
        pcm = np.frombuffer(b"".join(frames), dtype=np.int16)
        return pcm.astype(np.float32) / 32768.0, silence_ms / 1000


def correct(index: QuranIndex, flat_idx: int, listener: Listener) -> None:
    """Play the correct ayah for the given position, suppressing the mic."""
    verse = index.verse_of(flat_idx)
    print(f"  -> playing correction: {verse['surah']}:{verse['ayah']}")
    if not play_verse(verse["surah"], verse["ayah"]):
        print(f"  !! missing audio file for {verse['surah']}:{verse['ayah']}")
    listener.drain()  # discard audio captured during playback


def main() -> int:
    ap = argparse.ArgumentParser(description="Quran hifz live listener")
    ap.add_argument("--model", default="small", help="whisper model size")
    args = ap.parse_args()

    print("Loading Quran index ...")
    index = QuranIndex()
    print(f"Loading whisper-{args.model} ...")
    asr = ASR(args.model)
    tracker = Tracker(index)

    print("Listening. Start reciting from anywhere. Ctrl+C to stop.")
    hesitated = False
    with Listener() as listener:
        try:
            while True:
                audio, silence = listener.next_utterance()
                if audio is None:
                    if tracker.locked and not hesitated:
                        ev = tracker.hesitation()
                        if ev:
                            print(f"[hesitation] {ev.detail}")
                            correct(index, ev.flat_idx, listener)
                            hesitated = True
                    continue
                hesitated = False
                words = asr.transcribe_words(audio)
                if not words:
                    continue
                print(f"heard: {' '.join(words)}")
                for ev in tracker.feed_words(words):
                    if ev.type == EventType.LOCKED:
                        print(f"[locked] {ev.detail}")
                    elif ev.type == EventType.MISTAKE:
                        print(f"[mistake] {ev.detail} | heard: {' '.join(ev.heard)}")
                        correct(index, ev.flat_idx, listener)
                    elif ev.type == EventType.SKIP:
                        print(f"[skip] {ev.detail}: {' '.join(ev.expected)}")
                        correct(index, ev.flat_idx - 1, listener)
        except KeyboardInterrupt:
            print("\nStopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
