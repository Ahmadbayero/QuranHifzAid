"""Download Quran text and build data/quran.json (display + normalized forms)."""
import json
import sys
from pathlib import Path

import requests

from normalize import normalize

API = "https://api.alquran.cloud/v1/quran/{edition}"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def fetch(edition: str) -> list[dict]:
    print(f"Downloading {edition} ...")
    r = requests.get(API.format(edition=edition), timeout=120)
    r.raise_for_status()
    return r.json()["data"]["surahs"]

BISMILLAH_NORM = "بسم الله الرحمن الرحيم"

def main() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    uthmani = fetch("quran-uthmani")
    simple = fetch("quran-simple")

    verses = []
    for su, ss in zip(uthmani, simple):
        for i, (au, a_s) in enumerate(zip(su["ayahs"], ss["ayahs"])):
            text_uth = au["text"]
            text_sim = a_s["text"]
            norm_sim = normalize(text_sim)
            # Strip Bismillah header from first ayah of surahs 2-114 (except Surah 9)
            if i == 0 and su["number"] not in (1, 9):
                if text_sim.startswith(BISMILLAH_NORM):
                    text_sim = norm_sim[len(BISMILLAH_NORM):].strip()
                # Also strip from uthmani text (with diacritics, the prefix varies slightly)
                # Use normalized comparison
                if normalize(text_uth).startswith(BISMILLAH_NORM):
                    # Remove roughly the first 4 words from uthmani text
                    text_uth = " ".join(text_uth.split()[4:])
            verses.append(
                {
                    "surah": su["number"],
                    "surah_name": su["name"],
                    "ayah": au["numberInSurah"],
                    "text": text_uth,
                    "norm": normalize(text_sim),
                }
            )

    out = DATA_DIR / "quran.json"
    out.write_text(json.dumps(verses, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(verses)} verses to {out}")


if __name__ == "__main__":
    sys.exit(main())
