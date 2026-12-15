"""Text clean-up shared by all extractors."""
from __future__ import annotations

import re
import unicodedata


def normalize(text: str) -> str:
    """NFKC folds full-width digits/symbols (１２３ -> 123, ￥ -> ¥, 　 -> space).
    Then repair common OCR look-alikes when they sit next to digits."""
    t = unicodedata.normalize("NFKC", text)
    for _ in range(2):  # twice, so runs like "1O0" are fully repaired
        t = re.sub(r"(?<=[\d,¥])O|O(?=[\d,%])", "0", t)
        t = re.sub(r"(?<=[\d,¥])l|l(?=[\d,%])", "1", t)
    return t
