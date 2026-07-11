"""Convert the fine-tuned HF Whisper model to CTranslate2 for faster-whisper.

Usage:
    python src/export_finetuned.py
    python src/benchmark.py --n 10 --model quran-ft
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FT_DIR = ROOT / "models" / "whisper-quran-ft"
OUT_DIR = ROOT / "models" / "quran-ft"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=str(FT_DIR))
    ap.add_argument("--output", default=str(OUT_DIR))
    ap.add_argument("--quantization", default="int8")
    ap.add_argument("--base-model", default="openai/whisper-small",
                    help="base checkpoint used to restore missing processor files")
    args = ap.parse_args()

    if not Path(args.input).exists():
        print(f"Fine-tuned model not found at {args.input}. Run finetune.py first.")
        return 1

    if not (Path(args.input) / "preprocessor_config.json").exists():
        print(f"preprocessor_config.json missing; restoring from {args.base_model}")
        from transformers import WhisperProcessor

        WhisperProcessor.from_pretrained(
            args.base_model, language="arabic", task="transcribe"
        ).save_pretrained(args.input)

    cmd = [
        sys.executable, "-m", "ctranslate2.converters.transformers",
        "--model", args.input,
        "--output_dir", args.output,
        "--quantization", args.quantization,
        "--copy_files", "tokenizer_config.json", "preprocessor_config.json",
        "--force",
    ]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)
    print(f"\nExported to {args.output}")
    print(f"Use it with: python src/benchmark.py --model {Path(args.output).name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
