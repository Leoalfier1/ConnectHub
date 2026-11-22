import re

from app.services.constants import Language

# TODO: Replace this keyword heuristic with fastText/lingua once the detection model is available.

CEBUANO_KEYWORDS = ("unsa", "asa", "pila", "unsaon", "kinahanglan")
FILIPINO_KEYWORDS = ("ano", "paano", "magkano", "saan")
WORD_PATTERN = re.compile(r"[^\W\d_]+", re.UNICODE)


def detect_language(text: str) -> Language:
    words = set(WORD_PATTERN.findall(text.casefold()))
    if words.intersection(CEBUANO_KEYWORDS):
        return "ceb"
    if words.intersection(FILIPINO_KEYWORDS):
        return "fil"
    return "en"
