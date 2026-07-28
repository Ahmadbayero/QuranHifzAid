"""Fine-tune Whisper on TPU v5e-8 using JAX/Flax.

Reads data/train_manifest.json and data/val_manifest.json.
Each entry: {audio, text, surah, ayah, reciter}.

Usage:
    python src/finetune_flax.py --model openai/whisper-medium --epochs 3

Requires: pip install -r requirements-flax.txt
Designed for TPU v5e-8 (8 chips, bf16 native).
"""
import argparse
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path

import flax.jax_utils as jax_utils
import jax
import jax.numpy as jnp
import librosa
import numpy as np
import optax
from flax import traverse_util
from flax.training import train_state
from flax.training.common_utils import shard
from transformers import (
    FlaxWhisperForConditionalGeneration,
    WhisperProcessor,
)

from normalize import normalize

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "models" / "whisper-quran-ft-flax"
SAMPLE_RATE = 16000
MAX_LABEL_LEN = 448


def load_manifest(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_audio(path: str) -> np.ndarray:
    audio, _ = librosa.load(path, sr=SAMPLE_RATE)
    if len(audio) < SAMPLE_RATE:
        audio = np.pad(audio, (0, SAMPLE_RATE - len(audio)))
    elif len(audio) > SAMPLE_RATE * 30:
        audio = audio[: SAMPLE_RATE * 30]
    return audio.astype(np.float32)


@dataclass
class DataCollator:
    processor: WhisperProcessor
    batch_size: int

    def __call__(self, raw_batch: list[dict]) -> dict:
        audios = [load_audio(e["audio"]) for e in raw_batch]
        features = self.processor.feature_extractor(
            audios, sampling_rate=SAMPLE_RATE
        ).input_features

        label_ids = [self.processor.tokenizer(e["text"]).input_ids for e in raw_batch]
        label_ids = [ids[:MAX_LABEL_LEN] for ids in label_ids]
        labels_batch = self.processor.tokenizer.pad(
            [{"input_ids": ids} for ids in label_ids],
            return_tensors="np",
        )
        labels = np.array(labels_batch["input_ids"])
        attn = np.array(labels_batch["attention_mask"])
        labels = np.where(attn == 1, labels, -100)

        if (labels[:, 0] == self.processor.tokenizer.bos_token_id).all():
            labels = labels[:, 1:]

        return {
            "input_features": np.array(features, dtype=np.float32),
            "labels": labels,
            "decoder_input_ids": np.array(
                [self._make_decoder_input(l) for l in labels]
            ),
        }

    def _make_decoder_input(self, labels: np.ndarray) -> np.ndarray:
        pad_id = self.processor.tokenizer.pad_token_id
        shifted = np.roll(labels, 1)
        shifted[0] = pad_id
        shifted = np.where(shifted == -100, pad_id, shifted)
        return shifted


def create_learning_rate_fn(
    num_train_steps: int, base_lr: float, warmup_ratio: float
) -> optax.Schedule:
    warmup_steps = max(1, int(num_train_steps * warmup_ratio))
    schedule = optax.join_schedules(
        [
            optax.linear_schedule(0.0, base_lr, warmup_steps),
            optax.linear_schedule(base_lr, 0.0, num_train_steps - warmup_steps),
        ],
        [warmup_steps],
    )
    return schedule


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="openai/whisper-medium")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch-size", type=int, default=8,
                    help="per-device batch size (effective = this * num_devices)")
    ap.add_argument("--grad-accum", type=int, default=1)
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--freeze-encoder", action="store_true")
    ap.add_argument("--output", default=str(OUT_DIR))
    args = ap.parse_args()

    num_devices = jax.device_count()
    print(f"Devices: {num_devices}  ({jax.devices()})")
    effective_bs = args.batch_size * num_devices
    print(f"Effective batch size: {effective_bs}")

    processor = WhisperProcessor.from_pretrained(
        args.model, language="arabic", task="transcribe"
    )
    model = FlaxWhisperForConditionalGeneration.from_pretrained(
        args.model, dtype=jnp.bfloat16
    )
    model.config.forced_decoder_ids = None
    model.config.suppress_tokens = []

    if args.freeze_encoder:
        params = model.params
        flat = traverse_util.flatten_dict(params)
        frozen = {
            k: v for k in flat if k[0] == "encoder" or "encoder" in k[0]
        }
        for k in frozen:
            flat[k] = jax.lax.stop_gradient(flat[k])
        params = traverse_util.unflatten_dict(flat)
        model.params = params

    train_entries = load_manifest(DATA_DIR / "train_manifest.json")
    val_entries = load_manifest(DATA_DIR / "val_manifest.json")
    print(f"train: {len(train_entries)}  val: {len(val_entries)}")

    collator = DataCollator(processor, args.batch_size)

    def data_generator(entries: list[dict], shuffle: bool = True):
        rng = np.random.default_rng(42)
        while True:
            idxs = np.arange(len(entries))
            if shuffle:
                rng.shuffle(idxs)
            for i in range(0, len(idxs), args.batch_size):
                batch = [entries[j] for j in idxs[i:i + args.batch_size]]
                if len(batch) < args.batch_size:
                    continue
                yield collator(batch)

    train_gen = data_generator(train_entries, shuffle=True)

    steps_per_epoch = len(train_entries) // effective_bs
    total_steps = steps_per_epoch * args.epochs
    print(f"Steps per epoch: {steps_per_epoch}  Total steps: {total_steps}")

    lr_fn = create_learning_rate_fn(total_steps, args.lr, 0.1)
    optimizer = optax.adamw(
        learning_rate=lr_fn,
        b1=0.9, b2=0.98, eps=1e-6,
        weight_decay=0.01,
    )

    params = model.params
    tx = optax.chain(
        optax.clip_by_global_norm(1.0),
        optimizer,
    )

    state = train_state.TrainState.create(
        apply_fn=model.__call__,
        params=params,
        tx=tx,
    )

    def loss_fn(params, batch, dropout_rng):
        labels = batch["labels"]
        decoder_input_ids = batch["decoder_input_ids"]

        logits = state.apply_fn(
            params,
            input_features=batch["input_features"],
            decoder_input_ids=decoder_input_ids,
            train=True,
            rngs={"dropout": dropout_rng},
        ).logits

        pad_id = processor.tokenizer.pad_token_id
        label_mask = labels != -100
        labels = jnp.where(labels == -100, pad_id, labels)

        xent = optax.softmax_cross_entropy_with_integer_labels(
            logits, labels
        )
        loss = (xent * label_mask).sum() / label_mask.sum()
        return loss

    grad_fn = jax.value_and_grad(loss_fn)

    @jax_utils.prefetch_to_device(jax.devices(), 2)
    def prefetch_iter(gen):
        for batch in gen:
            yield shard(batch)

    pmap_grad_fn = jax.pmap(grad_fn, axis_name="batch", donate_argnums=(0,))

    rng = jax.random.PRNGKey(0)
    dropout_rng = jax.random.PRNGKey(1)

    print("Starting training...")
    for epoch in range(args.epochs):
        for step in range(steps_per_epoch):
            batch = next(train_gen)
            batch = shard(batch)
            dropout_rng, dr = jax.random.split(dropout_rng)
            dr = jax.random.split(dr, num_devices)

            loss, grads = pmap_grad_fn(state.params, batch, dr)
            loss_val = float(loss.mean())
            state = state.apply_gradients(grads=grads)

            if step % 10 == 0:
                lr_current = float(lr_fn(state.step))
                print(
                    f"epoch {epoch+1}/{args.epochs}  "
                    f"step {step}/{steps_per_epoch}  "
                    f"loss {loss_val:.4f}  lr {lr_current:.2e}"
                )

        # Save checkpoint per epoch
        ckpt_dir = Path(args.output) / f"checkpoint-{epoch+1}"
        ckpt_dir.mkdir(parents=True, exist_ok=True)
        model.save_pretrained(
            str(ckpt_dir),
            params=jax_utils.unreplicate(state.params),
        )
        processor.save_pretrained(str(ckpt_dir))
        print(f"Saved checkpoint to {ckpt_dir}")

    # Save final
    final_dir = Path(args.output)
    final_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(
        str(final_dir),
        params=jax_utils.unreplicate(state.params),
    )
    processor.save_pretrained(str(final_dir))
    print(f"Saved final model to {final_dir}")

    # Evaluate WER on val set
    print("Evaluating WER on validation set...")
    wer = evaluate_wer(model, state.params, val_entries, processor, collator)
    print(f"Validation WER: {wer:.4f}")

    print("Next: convert to PyTorch checkpoint for CTranslate2 export:")
    print(f"  python src/convert_flax_to_pt.py --input {final_dir}")
    return 0


def word_edit_distance(ref: list[str], hyp: list[str]) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        curr = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + (r != h))
        prev = curr
    return prev[-1]


def evaluate_wer(model, params, val_entries, processor, collator, batch_size=8):
    import jax
    from flax.training.common_utils import shard

    num_devices = jax.device_count()
    errors = 0
    total = 0

    for i in range(0, len(val_entries), batch_size):
        batch_entries = val_entries[i:i + batch_size]
        if len(batch_entries) < batch_size:
            continue
        batch = collator(batch_entries)
        batch = shard(batch)

        pred_ids = model.generate(
            params,
            batch["input_features"],
            num_beams=1,
            max_length=225,
            language="arabic",
            task="transcribe",
        )
        pred_ids = jax.device_get(pred_ids.reshape(-1, pred_ids.shape[-1]))
        preds = processor.batch_decode(pred_ids, skip_special_tokens=True)

        for pred, entry in zip(preds, batch_entries):
            p_words = normalize(pred).split()
            r_words = normalize(entry["text"]).split()
            errors += word_edit_distance(r_words, p_words)
            total += len(r_words)

    return errors / max(total, 1)


if __name__ == "__main__":
    raise SystemExit(main())
