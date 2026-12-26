"""Language detection and opening language selection (LANG-1 to LANG-4)."""

import re

SUPPORTED_LANGUAGES = ("en", "hi", "hinglish", "ta")

_TAMIL_UNICODE_RE = re.compile(r"[\u0B80-\u0BFF]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

_HINGLISH_WORDS = {
    "hai",
    "hain",
    "nahi",
    "nhi",
    "na",
    "kal",
    "parso",
    "aaj",
    "karo",
    "kardo",
    "karna",
    "chahiye",
    "haan",
    "ha",
    "bhejo",
    "bhejna",
    "bhej",
    "mera",
    "meri",
    "mere",
    "subah",
    "dopahar",
    "shaam",
    "ghar",
    "paas",
    "galat",
    "sahi",
    "theek",
    "thik",
    "kya",
    "kyu",
    "kyun",
    "bhai",
    "yaar",
    "mat",
    "band",
    "pata",
    "ruk",
    "abhi",
    "paisa",
    "paise",
    "wapas",
    "chhoot",
    "koi",
    "aur",
    "din",
    "ko",
    "se",
    "pe",
    "mein",
    "par",
    "lekin",
    "samne",
    "peeche",
}

_ROMAN_TAMIL_WORDS = {
    "naalai",
    "nalai",
    "kaalai",
    "kalai",
    "maalai",
    "malai",
    "madhiyam",
    "madiyam",
    "venum",
    "vendam",
    "illai",
    "illa",
    "sari",
    "seri",
    "annupunga",
    "anuppunga",
    "kudukka",
    "podunga",
    "arugil",
    "ethiril",
    "veedu",
    "mugavari",
    "thavarana",
    "aam",
}

_NEUTRAL_SHORT_RE = re.compile(
    r"^(?:ok|okay|yes|no|stop|hi|hello|hey|thanks|thank you|[\d\s\-+.,!?]+)$",
    re.IGNORECASE,
)


def choose_opening_language(preferred_language: str | None) -> tuple[str, bool]:
    """Return (language, bilingual_hinglish_repeat) per LANG-2."""
    if preferred_language in SUPPORTED_LANGUAGES:
        return preferred_language, False
    return "en", True


def is_neutral_short_message(text: str) -> bool:
    """Return True if message is too short/neutral to switch conversation language."""
    stripped = text.strip()
    if not stripped:
        return True
    if _TAMIL_UNICODE_RE.search(stripped) or _DEVANAGARI_RE.search(stripped):
        return False
    if _NEUTRAL_SHORT_RE.match(stripped):
        return True
    # Purely numeric (including spaces)
    digits_only = re.sub(r"[\s\-+]", "", stripped)
    return digits_only.isdigit()


def detect_language(text: str, current_lang: str = "en") -> str:
    """Detect message language (ta, hi, hinglish, en) per LANG-3 & LANG-4."""
    if is_neutral_short_message(text):
        return current_lang if current_lang in SUPPORTED_LANGUAGES else "en"

    if _TAMIL_UNICODE_RE.search(text):
        return "ta"
    if _DEVANAGARI_RE.search(text):
        return "hi"

    tokens = set(re.findall(r"[a-zA-Z]+", text.lower()))
    if tokens & _ROMAN_TAMIL_WORDS:
        return "ta"
    if tokens & _HINGLISH_WORDS:
        return "hinglish"
    return "en"
