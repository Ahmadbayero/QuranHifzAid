"""Arabic text normalization so ASR output matches canonical Quran text."""
import re
import unicodedata

# Diacritics / tashkeel / Quranic annotation marks to strip
_DIACRITICS = re.compile(
    r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06DC\u06DF-\u06E8\u06EA-\u06ED\u08D4-\u08FF]"
)
_TATWEEL = "\u0640"

# Character folding map
_FOLD = {
    "\u0622": "\u0627",  # alef madda -> alef
    "\u0623": "\u0627",  # alef hamza above -> alef
    "\u0625": "\u0627",  # alef hamza below -> alef
    "\u0671": "\u0627",  # alef wasla -> alef
    "\u0649": "\u064A",  # alef maqsura -> yaa
    "\u0629": "\u0647",  # taa marbuta -> haa
    "\u06CC": "\u064A",  # farsi yeh -> yaa
    "\u0624": "\u0648",  # waw hamza -> waw
    "\u0626": "\u064A",  # yeh hamza -> yaa
}


def normalize(text: str) -> str:
    """Normalize Arabic text: strip diacritics, fold letter variants."""
    text = unicodedata.normalize("NFC", text)
    text = _DIACRITICS.sub("", text)
    text = text.replace(_TATWEEL, "")
    for src, dst in _FOLD.items():
        text = text.replace(src, dst)
    # keep only Arabic letters and spaces
    text = re.sub(r"[^\u0621-\u064A\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def words(text: str) -> list[str]:
    """Normalized word list."""
    n = normalize(text)
    return n.split() if n else []
