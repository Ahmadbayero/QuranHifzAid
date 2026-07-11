"""Build train/val manifests from multiple reciters' verse-by-verse recitations.

Directory convention (everyayah.com verse-by-verse format):
    <project>/recitations/<Reciter_Name>/SSSAAA.mp3
The legacy `000_versebyverse/` folder is included as its own reciter.

Anti-overfitting measures:
- `reciter` field is stored on every sample so training can be inspected/balanced.
- Validation is split by VERSE (surah:ayah), so a verse never appears in both
  train and val, even when recited by different qaris.
- Optionally hold out entire reciters for validation (--val-reciters) to
  measure generalization to unseen voices.
- --max-per-reciter caps any single reciter so one large collection cannot
  dominate the dataset.
"""
import argparse
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QURAN_JSON = ROOT / "data" / "quran.json"
RECITATIONS_DIR = ROOT / "recitations"
LEGACY_DIR = ROOT / "000_versebyverse"
LEGACY_RECITER = "000_versebyverse"
FNAME = re.compile(r"^(\d{3})(\d{3})\.mp3$")


def load_verse_texts() -> dict[tuple[int, int], str]:
    verses = json.loads(QURAN_JSON.read_text(encoding="utf-8"))
    return {(v["surah"], v["ayah"]): v["text"] for v in verses}


def scan_reciter_dir(directory: Path) -> list[dict]:
    """Collect {audio, surah, ayah} entries from one reciter folder."""
    entries = []
    for f in sorted(directory.glob("*.mp3")):
        m = FNAME.match(f.name)
        if not m:
            continue
        surah, ayah = int(m.group(1)), int(m.group(2))
        if ayah == 0:  # basmalah/audhubillah files in some collections
            continue
        entries.append({"audio": str(f), "surah": surah, "ayah": ayah})
    return entries


def discover_reciters(extra_dirs: list[Path]) -> dict[str, Path]:
    """Map reciter name -> directory."""
    reciters: dict[str, Path] = {}
    if LEGACY_DIR.is_dir():
        reciters[LEGACY_RECITER] = LEGACY_DIR
    if RECITATIONS_DIR.is_dir():
        for d in sorted(RECITATIONS_DIR.iterdir()):
            if d.is_dir():
                reciters[d.name] = d
    for d in extra_dirs:
        reciters[d.name] = d
    return reciters


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--val-frac", type=float, default=0.1,
                    help="fraction of verses held out for validation")
    ap.add_argument("--val-reciters", nargs="*", default=[],
                    help="reciter names whose ENTIRE data goes to validation")
    ap.add_argument("--max-per-reciter", type=int, default=0,
                    help="cap samples per reciter (0 = no cap)")
    ap.add_argument("--extra-dirs", nargs="*", default=[],
                    help="additional reciter directories outside recitations/")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    texts = load_verse_texts()
    reciters = discover_reciters([Path(d).resolve() for d in args.extra_dirs])
    if not reciters:
        print("No reciter directories found. Add folders under recitations/.")
        return 1

    rng = random.Random(args.seed)
    samples: list[dict] = []
    for name, directory in reciters.items():
        entries = scan_reciter_dir(directory)
        if args.max_per_reciter and len(entries) > args.max_per_reciter:
            entries = rng.sample(entries, args.max_per_reciter)
        kept = 0
        for e in entries:
            text = texts.get((e["surah"], e["ayah"]))
            if text is None:
                continue
            samples.append({**e, "text": text, "reciter": name})
            kept += 1
        print(f"{name}: {kept} verses")

    if not samples:
        print("No samples found.")
        return 1

    # split by verse so the same ayah never leaks into both sets
    all_verses = sorted({(s["surah"], s["ayah"]) for s in samples})
    rng.shuffle(all_verses)
    n_val = max(1, int(len(all_verses) * args.val_frac))
    val_verses = set(all_verses[:n_val])

    train, val = [], []
    for s in samples:
        if s["reciter"] in args.val_reciters or (s["surah"], s["ayah"]) in val_verses:
            val.append(s)
        else:
            train.append(s)

    data_dir = ROOT / "data"
    (data_dir / "train_manifest.json").write_text(
        json.dumps(train, ensure_ascii=False, indent=2), encoding="utf-8")
    (data_dir / "val_manifest.json").write_text(
        json.dumps(val, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\ntrain: {len(train)} samples, val: {len(val)} samples")
    print(f"reciters: {len(reciters)}, unique verses: {len(all_verses)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
