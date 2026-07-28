"""Convert a Flax Whisper checkpoint to PyTorch format for CTranslate2 export.

Usage:
    python src/convert_flax_to_pt.py --input models/whisper-quran-ft-flax
    python src/export_finetuned.py --input models/whisper-quran-ft-flax-pt
"""
import argparse
from pathlib import Path

from transformers import WhisperForConditionalGeneration, WhisperProcessor


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="Flax checkpoint directory")
    ap.add_argument("--output", default=None, help="Output PyTorch directory")
    args = ap.parse_args()

    flax_dir = Path(args.input)
    out_dir = Path(args.output) if args.output else flax_dir.parent / (flax_dir.name + "-pt")
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading Flax model from {flax_dir}...")
    model = WhisperForConditionalGeneration.from_pretrained(
        str(flax_dir), from_flax=True
    )
    model.generation_config.language = "arabic"
    model.generation_config.task = "transcribe"
    model.config.forced_decoder_ids = None

    print(f"Saving PyTorch model to {out_dir}...")
    model.save_pretrained(str(out_dir))

    processor = WhisperProcessor.from_pretrained(
        str(flax_dir), language="arabic", task="transcribe"
    )
    processor.save_pretrained(str(out_dir))

    print(f"Done. Now run:")
    print(f"  python src/export_finetuned.py --input {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
