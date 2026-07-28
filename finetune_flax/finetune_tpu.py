import argparse
import json
import math
from dataclasses import dataclass
from functools import partial
from pathlib import Path
import sys

import flax.jax_utils as jax_utils
import jax
import jax.numpy as jnp
import numpy as np
import optax
import soundfile as sf
from scipy.signal import resample_poly
from flax import traverse_util
from flax.training import train_state
from transformers import FlaxWhisperForConditionalGeneration, WhisperProcessor

SOURCE_DIR = Path(__file__).resolve().parent.parent / "src"
if not SOURCE_DIR.is_dir():
    SOURCE_DIR = Path(__file__).resolve().parent
if str(SOURCE_DIR) not in sys.path:
    sys.path.insert(0, str(SOURCE_DIR))

from normalize import normalize

SAMPLE_RATE = 16000
MAX_LABEL_LEN = 448


def load_manifest(path: Path) -> list[dict]:
    if not path.is_file():
        raise FileNotFoundError(f"Manifest not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def load_audio(path: str) -> np.ndarray:
    audio, source_rate = sf.read(path, dtype="float32", always_2d=True)
    audio = np.mean(audio, axis=1)
    if source_rate != SAMPLE_RATE:
        divisor = math.gcd(source_rate, SAMPLE_RATE)
        audio = resample_poly(audio, SAMPLE_RATE // divisor, source_rate // divisor)
    return np.asarray(audio, dtype=np.float32)


@dataclass
class DataCollator:
    processor: WhisperProcessor
    decoder_start_token_id: int

    def __call__(self, entries: list[dict]) -> dict[str, np.ndarray]:
        audios = [load_audio(entry["audio"]) for entry in entries]
        input_features = self.processor.feature_extractor(
            audios,
            sampling_rate=SAMPLE_RATE,
            padding="max_length",
            truncation=True,
            return_tensors="np",
        ).input_features
        label_batch = self.processor.tokenizer.pad(
            [{"input_ids": entry["labels"]} for entry in entries],
            padding="max_length",
            max_length=MAX_LABEL_LEN,
            return_tensors="np",
        )
        labels = np.where(
            np.asarray(label_batch["attention_mask"]) == 1,
            np.asarray(label_batch["input_ids"]),
            -100,
        )
        if np.all(labels[:, 0] == self.processor.tokenizer.bos_token_id):
            labels = labels[:, 1:]
        decoder_input_ids = np.roll(labels, 1, axis=1)
        decoder_input_ids[:, 0] = self.decoder_start_token_id
        decoder_input_ids = np.where(
            decoder_input_ids == -100,
            self.processor.tokenizer.pad_token_id,
            decoder_input_ids,
        )
        return {
            "input_features": np.asarray(input_features, dtype=np.float32),
            "labels": np.asarray(labels, dtype=np.int32),
            "decoder_input_ids": np.asarray(decoder_input_ids, dtype=np.int32),
        }


def tokenize_entries(entries: list[dict], processor: WhisperProcessor) -> list[dict]:
    kept = []
    for entry in entries:
        labels = processor.tokenizer(entry["text"]).input_ids
        if len(labels) <= MAX_LABEL_LEN:
            kept.append({**entry, "labels": labels})
    return kept


def create_schedule(total_steps: int, learning_rate: float) -> optax.Schedule:
    warmup_steps = max(1, int(total_steps * 0.1))
    decay_steps = max(1, total_steps - warmup_steps)
    return optax.join_schedules(
        [
            optax.linear_schedule(0.0, learning_rate, warmup_steps),
            optax.linear_schedule(learning_rate, 0.0, decay_steps),
        ],
        [warmup_steps],
    )


def create_optimizer(
    params, schedule: optax.Schedule, freeze_encoder: bool, optimizer_name: str
) -> optax.GradientTransformation:
    if optimizer_name == "adafactor":
        optimizer = optax.adafactor(
            learning_rate=schedule,
            clipping_threshold=1.0,
            weight_decay_rate=0.01,
        )
    else:
        optimizer = optax.adamw(
            learning_rate=schedule,
            b1=0.9,
            b2=0.98,
            eps=1e-6,
            weight_decay=0.01,
        )
    if not freeze_encoder:
        return optimizer
    labels = traverse_util.unflatten_dict(
        {
            path: "frozen" if "encoder" in path else "trainable"
            for path in traverse_util.flatten_dict(params)
        }
    )
    return optax.multi_transform(
        {"frozen": optax.set_to_zero(), "trainable": optimizer}, labels
    )


def shard_batch_group(
    batch: dict[str, np.ndarray], num_devices: int, grad_accum: int
) -> dict[str, np.ndarray]:
    result = {}
    for name, array in batch.items():
        per_device = array.shape[0] // (num_devices * grad_accum)
        shape = (grad_accum, num_devices, per_device, *array.shape[1:])
        result[name] = array.reshape(shape).transpose(1, 0, 2, *range(3, array.ndim + 2))
    return result


def batch_groups(
    entries: list[dict],
    collator: DataCollator,
    num_devices: int,
    per_device_batch_size: int,
    grad_accum: int,
    seed: int,
):
    rng = np.random.default_rng(seed)
    indices = rng.permutation(len(entries))
    group_size = num_devices * per_device_batch_size * grad_accum
    for start in range(0, len(indices) - group_size + 1, group_size):
        group = [entries[index] for index in indices[start:start + group_size]]
        yield shard_batch_group(collator(group), num_devices, grad_accum)


def word_edit_distance(reference: list[str], hypothesis: list[str]) -> int:
    previous = list(range(len(hypothesis) + 1))
    for i, ref_word in enumerate(reference, 1):
        current = [i] + [0] * len(hypothesis)
        for j, hyp_word in enumerate(hypothesis, 1):
            current[j] = min(
                previous[j], current[j - 1], previous[j - 1] + (ref_word != hyp_word)
            )
        previous = current
    return previous[-1]
 

def evaluate(
    model,
    params,
    entries: list[dict],
    collator: DataCollator,
    eval_batch_size: int,
) -> float:
    errors = 0
    total = 0
    for start in range(0, len(entries), eval_batch_size):
        batch_entries = entries[start:start + eval_batch_size]
        batch = collator(batch_entries)
        output = model.generate(
            input_features=jnp.asarray(batch["input_features"]),
            params=params,
            language="arabic",
            task="transcribe",
            max_length=225,
        )
        predictions = collator.processor.batch_decode(
            np.asarray(output.sequences), skip_special_tokens=True
        )
        for prediction, entry in zip(predictions, batch_entries):
            hypothesis = normalize(prediction).split()
            reference = normalize(entry["text"]).split()
            errors += word_edit_distance(reference, hypothesis)
            total += len(reference)
    return errors / max(total, 1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="openai/whisper-medium")
    parser.add_argument("--data-dir", default=str(Path.cwd() / "data"))
    parser.add_argument("--output", default=str(Path.cwd() / "models" / "whisper-medium-quran"))
    parser.add_argument("--epochs", type=int, default=6)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--grad-accum", type=int, default=1)
    parser.add_argument("--lr", type=float, default=1e-5)
    parser.add_argument("--optimizer", choices=("adafactor", "adamw"), default="adafactor")
    parser.add_argument("--freeze-encoder", action="store_true")
    parser.add_argument("--eval-batch-size", type=int, default=1)
    parser.add_argument("--skip-eval", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--expected-devices", type=int, default=8)
    args = parser.parse_args()

    if args.batch_size < 1 or args.grad_accum < 1 or args.eval_batch_size < 1:
        raise ValueError("batch sizes and gradient accumulation must be positive")
    devices = jax.devices()
    num_devices = len(devices)
    print(f"Devices: {num_devices} ({devices})")
    if args.expected_devices and num_devices != args.expected_devices:
        raise RuntimeError(
            f"Expected {args.expected_devices} TPU devices but found {num_devices}. "
            "Confirm that Kaggle TPU v5e-8 is enabled."
        )
    if not all(device.platform == "tpu" for device in devices):
        raise RuntimeError("This entrypoint requires a Kaggle TPU runtime.")

    data_dir = Path(args.data_dir).resolve()
    train_entries = load_manifest(data_dir / "train_manifest.json")
    validation_entries = load_manifest(data_dir / "val_manifest.json")
    processor = WhisperProcessor.from_pretrained(
        args.model, language="arabic", task="transcribe"
    )
    train_entries = tokenize_entries(train_entries, processor)
    validation_entries = tokenize_entries(validation_entries, processor)
    print(f"train: {len(train_entries)}  val: {len(validation_entries)}")

    model_path = Path(args.model)
    model = FlaxWhisperForConditionalGeneration.from_pretrained(
        args.model,
        from_pt=not (model_path.is_dir() and (model_path / "flax_model.msgpack").is_file()),
        dtype=jnp.bfloat16,
    )
    model.generation_config.language = "arabic"
    model.generation_config.task = "transcribe"
    model.config.forced_decoder_ids = None
    model.config.suppress_tokens = []

    group_size = num_devices * args.batch_size * args.grad_accum
    steps_per_epoch = len(train_entries) // group_size
    if steps_per_epoch == 0:
        raise RuntimeError(
            f"Need at least {group_size} training samples for one optimizer step; "
            f"found {len(train_entries)}."
        )
    total_steps = steps_per_epoch * args.epochs
    print(
        f"Per-device batch: {args.batch_size}  accumulation: {args.grad_accum}  "
        f"global batch: {group_size}  steps per epoch: {steps_per_epoch}"
    )
    collator = DataCollator(processor, model.config.decoder_start_token_id)
    optimizer = create_optimizer(
        model.params,
        create_schedule(total_steps, args.lr),
        args.freeze_encoder,
        args.optimizer,
    )
    state = jax_utils.replicate(
        train_state.TrainState.create(apply_fn=model.__call__, params=model.params, tx=optimizer)
    )

    @partial(jax.pmap, axis_name="devices", donate_argnums=(0,))
    def train_step(replicated_state, microbatches, dropout_keys):
        def loss_fn(params, batch, dropout_key):
            logits = replicated_state.apply_fn(
                input_features=batch["input_features"],
                decoder_input_ids=batch["decoder_input_ids"],
                params=params,
                train=True,
                dropout_rng=dropout_key,
            ).logits
            token_loss = optax.softmax_cross_entropy_with_integer_labels(
                logits, jnp.where(batch["labels"] == -100, 0, batch["labels"])
            )
            token_mask = batch["labels"] != -100
            return jnp.sum(token_loss * token_mask) / jnp.maximum(jnp.sum(token_mask), 1)

        def accumulate(carry, inputs):
            gradient_sum, loss_sum = carry
            batch, dropout_key = inputs
            loss, gradients = jax.value_and_grad(loss_fn)(
                replicated_state.params, batch, dropout_key
            )
            gradients = jax.lax.pmean(gradients, axis_name="devices")
            loss = jax.lax.pmean(loss, axis_name="devices")
            return (
                jax.tree_util.tree_map(lambda total, value: total + value, gradient_sum, gradients),
                loss_sum + loss,
            ), None

        initial_gradients = jax.tree_util.tree_map(jnp.zeros_like, replicated_state.params)
        (gradient_sum, loss_sum), _ = jax.lax.scan(
            accumulate,
            (initial_gradients, jnp.array(0.0, dtype=jnp.float32)),
            (microbatches, dropout_keys),
        )
        gradients = jax.tree_util.tree_map(
            lambda value: value / args.grad_accum, gradient_sum
        )
        return replicated_state.apply_gradients(grads=gradients), loss_sum / args.grad_accum

    rng = jax.random.PRNGKey(args.seed)
    output_dir = Path(args.output).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    for epoch in range(args.epochs):
        epoch_losses = []
        for step, group in enumerate(
            batch_groups(
                train_entries,
                collator,
                num_devices,
                args.batch_size,
                args.grad_accum,
                args.seed + epoch,
            ),
            1,
        ):
            rng, key = jax.random.split(rng)
            dropout_keys = jax.random.split(key, num_devices * args.grad_accum).reshape(
                num_devices, args.grad_accum, 2
            )
            state, loss = train_step(state, group, dropout_keys)
            loss_value = float(jax.device_get(loss[0]))
            epoch_losses.append(loss_value)
            if step == 1 or step % 10 == 0:
                print(f"epoch {epoch + 1}/{args.epochs} step {step}/{steps_per_epoch} loss {loss_value:.4f}")

        host_state = jax_utils.unreplicate(state)
        checkpoint_dir = output_dir / f"checkpoint-{epoch + 1}"
        model.save_pretrained(str(checkpoint_dir), params=host_state.params)
        processor.save_pretrained(str(checkpoint_dir))
        print(f"epoch {epoch + 1} mean loss {np.mean(epoch_losses):.4f}")
        if not args.skip_eval:
            wer = evaluate(
                model,
                host_state.params,
                validation_entries,
                collator,
                args.eval_batch_size,
            )
            print(f"epoch {epoch + 1} validation WER {wer:.4f}")

    host_state = jax_utils.unreplicate(state)
    model.save_pretrained(str(output_dir), params=host_state.params)
    processor.save_pretrained(str(output_dir))
    print(f"Saved fine-tuned Flax model to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
