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
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from huggingface_hub import HfFileSystem

from normalize import normalize

ROOT = Path(__file__).resolve().parent.parent
SUBSET_DIR = ROOT / "data" / "subset"
DATA_DIR = ROOT / "data"
REPO_GLOB = "datasets/tarteel-ai/everyayah/data/train-*.parquet"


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
    quota = {r: per_reciter for r in wanted}
    samples: list[dict] = []
    counters: dict[str, int] = defaultdict(int)
    for path in files:
        if not any(quota[r] > 0 for r in wanted):
            break
        with fs.open(path) as f:
            pf = pq.ParquetFile(f)
            for rg in range(pf.num_row_groups):
                reciters = pf.read_row_group(rg, columns=["reciter"]) \
                    .column("reciter").to_pylist()
                hits = {r for r in reciters if r in wanted and quota[r] > 0}
                if not hits:
                    continue
                table = pf.read_row_group(rg)  # full row group, audio included
                for i in range(table.num_rows):
                    reciter = table.column("reciter")[i].as_py()
                    if reciter not in wanted or quota[reciter] <= 0:
                        continue
                    audio = table.column("audio")[i].as_py()  # {bytes, path}
                    text = table.column("text")[i].as_py()
                    out_dir = SUBSET_DIR / reciter
                    out_dir.mkdir(parents=True, exist_ok=True)
                    out = out_dir / f"{counters[reciter]:06d}.wav"
                    out.write_bytes(audio["bytes"])
                    counters[reciter] += 1
                    quota[reciter] -= 1
                    samples.append(
                        {"audio": str(out), "text": text, "reciter": reciter}
                    )
                done = sum(counters.values())
                print(f"\r{done} files downloaded", end="", flush=True)
    print()
    for r in wanted:
        print(f"{r}: {counters[r]} files" + (" (exhausted)" if quota[r] > 0 else ""))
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
