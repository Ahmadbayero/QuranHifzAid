"""First-lock precision eval: simulate ASR noise on random opening utterances
and measure how often the tracker locks correctly, wrongly, or not at all.

A wrong first lock shows the user a place they never recited — the metric we
optimize is precision: correct_locks / (correct_locks + wrong_locks).

Tentative shared-opening locks (e.g. "الم") are provisional by design, so they
are followed up with the next words and judged by where they RESOLVE.

Usage:
    python src/eval_detect.py --n 400 --seed 0
"""
import argparse
import random
import re
from collections import Counter
from dataclasses import dataclass

from quran_index import QuranIndex
from tracker import Tracker, EventType


@dataclass(frozen=True)
class Noise:
    p_sub: float = 0.0   # replace a word with a random vocab word
    p_drop: float = 0.0  # drop a word
    p_dup: float = 0.0   # duplicate a word (elongation/stutter artifact)


LEVELS = {
    "clean": Noise(),
    "light": Noise(p_sub=0.10, p_drop=0.05, p_dup=0.03),
    "medium": Noise(p_sub=0.20, p_drop=0.10, p_dup=0.05),
    "heavy": Noise(p_sub=0.30, p_drop=0.15, p_dup=0.10),
}

VIA = re.compile(r"\[(\w+)\]")


def corrupt(words: list[str], vocab: list[str], noise: Noise, rng: random.Random) -> list[str]:
    out: list[str] = []
    for w in words:
        r = rng.random()
        if r < noise.p_drop:
            continue
        if r < noise.p_drop + noise.p_sub:
            out.append(rng.choice(vocab))
        else:
            out.append(w)
        if out and rng.random() < noise.p_dup:
            out.append(out[-1])
    return out


def lock_path(lock) -> str:
    m = VIA.search(lock.detail)
    return m.group(1) if m else ("tentative" if lock.tentative else "other")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    index = QuranIndex()
    vocab = sorted(index.word_positions.keys())
    rng = random.Random(args.seed)

    # Verses long enough to open a session with, with room for continuation.
    pool = [
        i for i, v in enumerate(index.verses[:-1])
        if len(v["norm"].split()) >= 5
    ]
    sample = rng.sample(pool, min(args.n, len(pool)))

    header = (
        f"{'noise':<8} {'1st-lock':>9} {'1st-prec':>9} {'tent-ok':>8} {'tent-bad':>8} "
        f"{'by-2nd':>7} {'by-3rd':>7} {'none':>6}  wrong-by-path"
    )
    print(header)
    for level, noise in LEVELS.items():
        first_correct: Counter = Counter()
        first_wrong: Counter = Counter()
        tent_ok = tent_bad = 0
        by_second: Counter = Counter()
        by_third: Counter = Counter()
        none = 0
        for verse_idx in sample:
            stream = (
                index.verses[verse_idx]["norm"].split()
                + index.verses[verse_idx + 1]["norm"].split()
            )
            verse1_len = len(index.verses[verse_idx]["norm"].split())
            k = min(verse1_len, rng.randint(4, 10))
            t = Tracker(index)
            target_verses = (verse_idx, verse_idx + 1)

            def current_verse_ok() -> bool:
                return index.position(max(t.pos - 1, 0)).verse_idx in target_verses

            events = t.feed_words(corrupt(stream[:k], vocab, noise, rng))
            lock = next((e for e in events if e.type == EventType.LOCKED), None)
            if lock is not None and lock.tentative:
                # Provisional by design: feed continuation until it settles.
                for offset in (k, k + 6):
                    if not t._tentative:
                        break
                    t.feed_words(corrupt(stream[offset : offset + 6], vocab, noise, rng))
                if t.locked and not t._tentative and current_verse_ok():
                    tent_ok += 1
                else:
                    tent_bad += 1
                continue
            if lock is not None:
                path = lock_path(lock)
                (first_correct if current_verse_ok() else first_wrong)[path] += 1
                continue
            events = t.feed_words(corrupt(stream[k : k + 6], vocab, noise, rng))
            lock = next((e for e in events if e.type == EventType.LOCKED), None)
            if lock is not None and t.locked:
                (by_second if current_verse_ok() else first_wrong)[lock_path(lock)] += 1
                continue
            events = t.feed_words(corrupt(stream[k + 6 : k + 12], vocab, noise, rng))
            lock = next((e for e in events if e.type == EventType.LOCKED), None)
            if lock is not None and t.locked:
                (by_third if current_verse_ok() else first_wrong)[lock_path(lock)] += 1
                continue
            none += 1

        total = len(sample)
        locked1 = sum(first_correct.values()) + sum(first_wrong.values())
        prec = sum(first_correct.values()) / max(locked1, 1)
        print(
            f"{level:<8} {locked1 / total:>8.1%} {prec:>8.1%} "
            f"{tent_ok:>8} {tent_bad:>8} {sum(by_second.values()):>7} {sum(by_third.values()):>7} {none:>6}  "
            f"{dict(first_wrong)}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
