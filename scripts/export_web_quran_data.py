"""Export static Quran data for the web frontend.

The surah/juz metadata and ayah texts never change, so the frontend bundles
them instead of fetching them from the inference API (which may be cold).

Generates:
  web/src/data/quran-metadata.json  — same shape as GET /api/quran/metadata
  web/src/data/quran-ayahs.json     — { "1": [...], ..., "114": [...] } with
                                      ayah/text/verse_index/start_flat_index
                                      (surah + surah_name are re-attached in
                                      web/src/lib/quran.ts from the metadata)

Run from the repo root:  python3 scripts/export_web_quran_data.py
Re-run whenever data/quran.json changes.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from quran_index import NUM_SURAHS, QuranIndex  # noqa: E402

OUT_DIR = ROOT / "web" / "src" / "data"


def dump(name: str, payload: object) -> Path:
    path = OUT_DIR / name
    path.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return path


def main() -> None:
    index = QuranIndex()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    metadata_path = dump(
        "quran-metadata.json",
        {"surahs": index.surah_summaries(), "juz": index.juz_summaries()},
    )

    ayahs = {
        str(surah): [
            {
                "ayah": a["ayah"],
                "text": a["text"],
                "verse_index": a["verse_index"],
                "start_flat_index": a["start_flat_index"],
            }
            for a in index.surah_ayahs(surah)
        ]
        for surah in range(1, NUM_SURAHS + 1)
    }
    ayahs_path = dump("quran-ayahs.json", ayahs)

    for path in (metadata_path, ayahs_path):
        print(f"wrote {path} ({path.stat().st_size / 1024:.0f} KiB)")


if __name__ == "__main__":
    main()
