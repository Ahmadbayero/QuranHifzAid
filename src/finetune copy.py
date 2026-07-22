"""Fine-tune Whisper on multi-reciter Quran recitations.

Reads data/train_manifest.json and data/val_manifest.json produced by
prepare_dataset.py. Each entry: {audio, text, surah, ayah, reciter}.

Usage:
    python src/finetune.py --model openai/whisper-small --epochs 3

Requires: pip install -r requirements-finetune.txt
Trains with MPS on Apple Silicon if available, else CPU/CUDA.
"""
import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import torch
from datasets import Audio, Dataset
from transformers import (
    Seq2SeqTrainer,
    Seq2SeqTrainingArguments,
    WhisperForConditionalGeneration,
    WhisperProcessor,
)

from normalize import normalize

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "models" / "whisper-quran-ft"
SAMPLE_RATE = 16000


def load_manifest(path: Path) -> Dataset:
    entries = json.loads(path.read_text(encoding="utf-8"))
    ds = Dataset.from_list(entries)
    return ds.cast_column("audio", Audio(sampling_rate=SAMPLE_RATE))


@dataclass
class Collator:
    processor: WhisperProcessor

    def __call__(self, features: list[dict]) -> dict:
        input_features = [{"input_features": f["input_features"]} for f in features]
        batch = self.processor.feature_extractor.pad(input_features, return_tensors="pt")
        label_features = [{"input_ids": f["labels"]} for f in features]
        labels_batch = self.processor.tokenizer.pad(label_features, return_tensors="pt")
        labels = labels_batch["input_ids"].masked_fill(
            labels_batch.attention_mask.ne(1), -100
        )
        if (labels[:, 0] == self.processor.tokenizer.bos_token_id).all().cpu().item():
            labels = labels[:, 1:]
        batch["labels"] = labels
        return batch


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="openai/whisper-small")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--freeze-encoder", action="store_true",
                    help="train decoder only (faster, less catastrophic forgetting)")
    ap.add_argument("--output", default=str(OUT_DIR))
    args = ap.parse_args()

    processor = WhisperProcessor.from_pretrained(
        args.model, language="arabic", task="transcribe"
    )
    model = WhisperForConditionalGeneration.from_pretrained(args.model)
    model.generation_config.language = "arabic"
    model.generation_config.task = "transcribe"
    model.config.forced_decoder_ids = None
    if args.freeze_encoder:
        model.freeze_encoder()

    def prepare(batch: dict) -> dict:
        audio = batch["audio"]
        batch["input_features"] = processor.feature_extractor(
            audio["array"], sampling_rate=audio["sampling_rate"]
        ).input_features[0]
        batch["labels"] = processor.tokenizer(batch["text"]).input_ids
        return batch

    train_ds = load_manifest(DATA_DIR / "train_manifest.json")
    val_ds = load_manifest(DATA_DIR / "val_manifest.json")
    print(f"train: {len(train_ds)}  val: {len(val_ds)}")
    remove = [c for c in train_ds.column_names if c not in ("input_features", "labels")]
    train_ds = train_ds.map(prepare, remove_columns=remove)
    val_ds = val_ds.map(prepare, remove_columns=remove)

    def compute_metrics(pred) -> dict:
        import evaluate

        wer_metric = evaluate.load("wer")
        label_ids = pred.label_ids
        label_ids[label_ids == -100] = processor.tokenizer.pad_token_id
        preds = processor.batch_decode(pred.predictions, skip_special_tokens=True)
        refs = processor.batch_decode(label_ids, skip_special_tokens=True)
        preds = [normalize(p) for p in preds]
        refs = [normalize(r) for r in refs]
        return {"wer": wer_metric.compute(predictions=preds, references=refs)}

    use_mps = torch.backends.mps.is_available()
    training_args = Seq2SeqTrainingArguments(
        output_dir=args.output,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        learning_rate=args.lr,
        warmup_ratio=0.1,
        num_train_epochs=args.epochs,
        fp16=torch.cuda.is_available(),
        use_mps_device=use_mps,
        eval_strategy="epoch",
        save_strategy="epoch",
        save_total_limit=2,
        load_best_model_at_end=True,
        metric_for_best_model="wer",
        greater_is_better=False,
        predict_with_generate=True,
        generation_max_length=225,
        logging_steps=25,
        report_to="none",
    )

    trainer = Seq2SeqTrainer(
        model=model,
        args=training_args,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        data_collator=Collator(processor),
        compute_metrics=compute_metrics,
        processing_class=processor,
    )
    trainer.train()
    trainer.save_model(args.output)
    processor.save_pretrained(args.output)
    print(f"Saved fine-tuned model to {args.output}")
    print("Next: python src/export_finetuned.py to convert for faster-whisper.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())