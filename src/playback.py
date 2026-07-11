"""Play correction audio from the verse-by-verse mp3 library."""
from pathlib import Path

import simpleaudio
from pydub import AudioSegment

AUDIO_DIR = Path(__file__).resolve().parent.parent / "000_versebyverse"


def verse_file(surah: int, ayah: int) -> Path:
    return AUDIO_DIR / f"{surah:03d}{ayah:03d}.mp3"


def play_verse(surah: int, ayah: int, blocking: bool = True) -> bool:
    """Play the recitation mp3 for a verse. Returns False if file missing."""
    path = verse_file(surah, ayah)
    if not path.exists():
        return False
    seg = AudioSegment.from_mp3(path)
    play_obj = simpleaudio.play_buffer(
        seg.raw_data,
        num_channels=seg.channels,
        bytes_per_sample=seg.sample_width,
        sample_rate=seg.frame_rate,
    )
    if blocking:
        play_obj.wait_done()
    return True
