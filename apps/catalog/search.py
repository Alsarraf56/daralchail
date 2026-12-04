"""Arabic/English search normalisation and synonyms (STO-01)."""
import re

_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")  # harakat + tatweel
_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه", "گ": "ك", "چ": "ج",
                      "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9"})

# Editable synonym groups: any word in a group also matches the group's canonical (first) term.
SYNONYMS = [
    ["محارم", "كلينكس", "مناديل", "tissue", "tissues"],
    ["صابون", "soap"],
    ["شامبو", "shampoo"],
    ["حفاظات", "حفاضات", "بامبرز", "diaper", "diapers", "nappies"],
    ["منظف", "cleaner", "detergent"],
    ["مطهر", "ديتول", "disinfectant"],
    ["معجون", "toothpaste"],
    ["اكياس", "كياس", "bags", "bag"],
    ["زباله", "قمامه", "garbage", "trash", "rubbish"],
    ["مسحوق", "تايد", "powder"],
]


def normalize(text):
    text = _DIACRITICS.sub("", (text or "").lower()).translate(_MAP)
    return re.sub(r"\s+", " ", text).strip()


_SYN_INDEX = {}
for group in SYNONYMS:
    norm = [normalize(g) for g in group]
    for g in norm:
        _SYN_INDEX[g] = norm


def expand(token):
    token = normalize(token)
    return _SYN_INDEX.get(token, [token])
