from __future__ import annotations

import re
import unicodedata


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text)
    for _ in range(2):
        t = re.sub(r"(?<=[\d,¥])O|O(?=[\d,%])", "0", t)
        t = re.sub(r"(?<=[\d,¥])l|l(?=[\d,%])", "1", t)
    return t
