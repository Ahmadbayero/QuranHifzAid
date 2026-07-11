import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from normalize import normalize, words


def test_strips_diacritics():
    assert normalize("بِسْمِ اللَّهِ") == "بسم الله"


def test_folds_alef_variants():
    assert normalize("أَحَد") == normalize("احد")
    assert normalize("إِيَّاكَ")[0] == "ا"


def test_taa_marbuta():
    assert normalize("الصلاة") == normalize("الصلاه")


def test_words():
    assert words("بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ") == [
        "بسم",
        "الله",
        "الرحمن",
        "الرحيم",
    ]


def test_strips_non_arabic():
    assert words("١٢٣ بسم abc الله!") == ["بسم", "الله"]
