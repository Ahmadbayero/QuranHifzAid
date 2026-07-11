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


def main() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    uthmani = fetch("quran-uthmani")
    simple = fetch("quran-simple")

    verses = []
    for su, ss in zip(uthmani, simple):
        for au, a_s in zip(su["ayahs"], ss["ayahs"]):
            verses.append(
                {
                    "surah": su["number"],
                    "surah_name": su["name"],
                    "ayah": au["numberInSurah"],
                    "text": au["text"],
                    "norm": normalize(a_s["text"]),
                }
            )

    out = DATA_DIR / "quran.json"
    out.write_text(json.dumps(verses, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(verses)} verses to {out}")


if __name__ == "__main__":
    sys.exit(main())
