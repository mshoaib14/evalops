"""Text normalisation shared by the deterministic metrics."""

import re

_WHITESPACE = re.compile(r"\s+")
_PUNCTUATION = re.compile(r"[^\w\s]")


def normalize(text: str, *, punctuation: bool = True) -> str:
    text = text.casefold().strip()
    if punctuation:
        text = _PUNCTUATION.sub(" ", text)
    return _WHITESPACE.sub(" ", text).strip()


def contains(haystack: str, needle: str) -> bool:
    return normalize(needle) in normalize(haystack)
