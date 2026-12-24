# nlp/text_preprocessing.py
# Shared text cleaning for all NLP components.

import re
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# Stop-words that add noise to error-message classification
_STOP_WORDS = frozenset({
    "the", "a", "an", "in", "on", "at", "to", "for", "of", "and", "or",
    "but", "is", "are", "was", "be", "been", "has", "have", "had",
    "it", "its", "this", "that", "with", "from", "by", "not", "as",
    "i", "you", "he", "she", "we", "they",
})


def normalise(text: str) -> str:
    """
    Lowercase, mask hex addresses and numbers, strip punctuation noise,
    collapse whitespace.  Preserves technical terms (e.g. NullPointerException).
    """
    if not text or not text.strip():
        return ""
    t = text.lower()
    t = re.sub(r'0x[0-9a-f]+', '0xHEX', t)   # hex addresses
    t = re.sub(r'\b\d+\b', 'NUM', t)           # bare integers
    t = re.sub(r'[^\w\s]', ' ', t)             # punctuation → space
    t = re.sub(r'\s+', ' ', t).strip()
    return t


def tokenise(text: str, remove_stopwords: bool = True) -> list[str]:
    """Split normalised text into tokens, optionally removing stop-words."""
    norm = normalise(text)
    if not norm:
        return []
    tokens = norm.split()
    if remove_stopwords:
        tokens = [t for t in tokens if t not in _STOP_WORDS and len(t) > 1]
    return tokens


def preprocess_batch(texts: list[str]) -> list[str]:
    """Normalise a list of texts — suitable for TF-IDF fit."""
    return [normalise(t) for t in texts]
