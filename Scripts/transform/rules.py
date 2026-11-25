"""Pure-Python transformation rules shared by profiling (step 10), Silver (step 13) and CI tests (step 18).

Keep this module free of Spark / cloud dependencies so it can be unit-tested anywhere.
"""
from __future__ import annotations

import math
import re
import unicodedata

_PUNCT = re.compile(r"[^\w\s]", flags=re.UNICODE)
_UNDERSCORE = re.compile(r"_+")
_WS = re.compile(r"\s+")


def normalize_headline(text: object) -> str:
    """Normalize a headline for syndicated-duplicate detection.

    Lowercase, Unicode NFKC, punctuation stripped, whitespace collapsed.
    None / NaN / blank -> "" (callers should treat "" as 'no headline', not as a duplicate key).
    """
    if text is None or (isinstance(text, float) and math.isnan(text)):
        return ""
    t = unicodedata.normalize("NFKC", str(text)).lower()
    t = _PUNCT.sub("", t)
    t = _UNDERSCORE.sub(" ", t)
    return _WS.sub(" ", t).strip()
