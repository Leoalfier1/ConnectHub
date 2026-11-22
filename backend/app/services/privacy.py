import re

EMAIL_PATTERN = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
LONG_DIGITS_PATTERN = re.compile(r"\d{9,}")
PASSWORD_PATTERN = re.compile(r"\bpasswords?\b", re.IGNORECASE)


def contains_personal_details(question: str) -> bool:
    return any(
        pattern.search(question)
        for pattern in (EMAIL_PATTERN, LONG_DIGITS_PATTERN, PASSWORD_PATTERN)
    )
