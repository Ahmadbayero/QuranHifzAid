"""Download a small multi-reciter subset of tarteel-ai/everyayah for fine-tuning.

The dataset is grouped by reciter (not shuffled), so we scan only the tiny
`reciter` parquet column to locate the chosen qaris, then download just their
row groups — no need to fetch the full 117 GB.

Usage:
    python src/build_subset.py --list-reciters
    python src/build_subset.py --reciters abdulsamad husary minshawy --per-reciter 1000

Writes audio to data/subset/<reciter>/*.wav and train/val manifests to data/.
"""
import argparse
import json
import random
import time
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from huggingface_hub import HfFileSystem

from normalize import normalize

ROOT = Path(__file__).resolve().parent.parent
SUBSET_DIR = ROOT / "data" / "subset"
DATA_DIR = ROOT / "data"
REPO_GLOB = "datasets/tarteel-ai/everyayah/data/train-*.parquet"
MAX_SHARD_RETRIES = 10


def shard_files(fs: HfFileSystem) -> list[str]:
    files = sorted(fs.glob(REPO_GLOB))
    if not files:
        raise RuntimeError(f"No parquet shards found for {REPO_GLOB}")
    return files


def scan_reciters(fs: HfFileSystem, files: list[str]) -> dict[str, int]:
    """Read only the `reciter` column of every shard (cheap) -> counts."""
    counts: dict[str, int] = defaultdict(int)
    for path in files:
        with fs.open(path) as f:
            table = pq.ParquetFile(f).read(columns=["reciter"])
        for r in table.column("reciter").to_pylist():
            counts[r] += 1
        print(f"scanned {path.rsplit('/', 1)[-1]}")
    return dict(counts)


def download_reciters(
    fs: HfFileSystem, files: list[str], wanted: set[str], per_reciter: int, seed: int
) -> list[dict]:
    """Download audio rows for wanted reciters, up to per_reciter each."""
    # File names are the per-reciter stream index, and the stream is
    # deterministic (sorted shards, sequential row groups/rows), so re-running
    # skips rows already on disk and appends nothing twice.
    samples: list[dict] = []
    idx: dict[str, int] = defaultdict(int)  # rows seen per reciter, all runs
    for path in files:
        if all(idx[r] >= per_reciter for r in wanted):
            break
        rg = 0
        for attempt in range(MAX_SHARD_RETRIES + 1):
            try:
                with fs.open(path) as f:
                    pf = pq.ParquetFile(f)
                    while rg < pf.num_row_groups:
                        reciters = pf.read_row_group(rg, columns=["reciter"]) \
                            .column("reciter").to_pylist()
                        hits = {r for r in reciters
                                if r in wanted and idx[r] < per_reciter}
                        if hits:
                            # Cheap pass first: metadata columns only. The
                            # audio-heavy full read happens only if some row's
                            # wav is missing on disk.
                            meta = pf.read_row_group(rg, columns=["reciter", "text"])
                            missing: list[tuple[int, Path]] = []
                            for i in range(meta.num_rows):
                                reciter = meta.column("reciter")[i].as_py()
                                if reciter not in wanted:
                                    continue
                                n = idx[reciter]
                                idx[reciter] += 1
                                if n >= per_reciter:
                                    continue
                                text = meta.column("text")[i].as_py()
                                out_dir = SUBSET_DIR / reciter
                                out_dir.mkdir(parents=True, exist_ok=True)
                                out = out_dir / f"{n:06d}.wav"
                                samples.append(
                                    {"audio": str(out.relative_to(ROOT)),
                                     "text": text, "reciter": reciter}
                                )
                                if not out.exists():
                                    missing.append((i, out))
                            if missing:
                                table = pf.read_row_group(rg)  # audio included
                                audio_col = table.column("audio")
                                for i, out in missing:
                                    tmp = out.with_suffix(".tmp")
                                    tmp.write_bytes(audio_col[i].as_py()["bytes"])
                                    tmp.rename(out)
                            done = sum(min(idx[r], per_reciter) for r in wanted)
                            print(f"\r{done} files downloaded", end="", flush=True)
                        rg += 1
                break
            except Exception as e:
                if attempt == MAX_SHARD_RETRIES:
                    raise
                wait = min(60, 5 * 2 ** attempt)
                print(f"\n{path.rsplit('/', 1)[-1]} failed "
                      f"({type(e).__name__}: {e}); "
                      f"retrying from row group {rg} in {wait}s")
                time.sleep(wait)
    print()
    for r in sorted(wanted):
        got = min(idx[r], per_reciter)
        print(f"{r}: {got} files" + (" (exhausted)" if got < per_reciter else ""))
    return samples

def write_manifests(samples: list[dict], val_frac: float, seed: int) -> None:
    """Split by unique verse text so no verse leaks between train and val."""
    rng = random.Random(seed)
    verse_keys = sorted({normalize(s["text"]) for s in samples})
    rng.shuffle(verse_keys)
    val_keys = set(verse_keys[: max(1, int(len(verse_keys) * val_frac))])
    train = [s for s in samples if normalize(s["text"]) not in val_keys]
    val = [s for s in samples if normalize(s["text"]) in val_keys]
    (DATA_DIR / "train_manifest.json").write_text(
        json.dumps(train, ensure_ascii=False, indent=2), encoding="utf-8")
    (DATA_DIR / "val_manifest.json").write_text(
        json.dumps(val, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"train: {len(train)}  val: {len(val)}  unique verses: {len(verse_keys)}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list-reciters", action="store_true",
                    help="scan and print reciter names/counts, then exit")
    ap.add_argument("--reciters", nargs="*", default=[],
                    help="reciter names to download (see --list-reciters)")
    ap.add_argument("--per-reciter", type=int, default=1000,
                    help="max verses per reciter")
    ap.add_argument("--val-frac", type=float, default=0.1)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    fs = HfFileSystem()
    files = shard_files(fs)
    print(f"{len(files)} train shards found")

    if args.list_reciters:
        counts = scan_reciters(fs, files)
        for name, n in sorted(counts.items()):
            print(f"{name:<30} {n}")
        return 0

    if not args.reciters:
        print("Specify --reciters (use --list-reciters to see options).")
        return 1

    samples = download_reciters(
        fs, files, set(args.reciters), args.per_reciter, args.seed
    )
    if not samples:
        print("Nothing downloaded — check reciter names.")
        return 1
    write_manifests(samples, args.val_frac, args.seed)
    print("Manifests written. Next: python src/finetune.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
