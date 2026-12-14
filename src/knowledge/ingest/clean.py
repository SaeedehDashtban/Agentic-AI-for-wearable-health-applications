"""Cleaning: normalize text so boilerplate does not dilute embeddings or waste prompt tokens.

Applied to every format after loading (knowledge-base.md §4, "clean"). Headings and tables are kept:
the chunker needs headings, and tables are content.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿"))
PAGE_NUMBER_RE = re.compile(r"^\s*(page\s+)?\d{1,4}(\s*(of|/)\s*\d{1,4})?\s*$", re.I)


def normalize(text: str) -> str:
    """Unicode NFKC (e.g. 'ﬁ' -> 'fi'), no zero-width characters, Unix newlines, tidy spacing."""
    text = unicodedata.normalize("NFKC", text).translate(ZERO_WIDTH)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    lines = [re.sub(r"[ \t]+", " ", line).rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def drop_page_furniture(pages: list[str], min_share: float = 0.5) -> list[str]:
    """Remove running headers/footers and page numbers from PDF pages.

    A line counts as a running header or footer when the same text appears among the first or last
    two lines of at least ``min_share`` of the pages (only checked when there are >= 3 pages).
    """
    split = [[ln.strip() for ln in p.split("\n") if ln.strip()] for p in pages]
    furniture: set[str] = set()
    if len(split) >= 3:
        edge_lines = Counter(ln for lines in split for ln in set(lines[:2] + lines[-2:]))
        furniture = {ln for ln, n in edge_lines.items() if n / len(split) >= min_share}
    cleaned = []
    for lines in split:
        cleaned.append("\n".join(ln for ln in lines
                                 if ln not in furniture and not PAGE_NUMBER_RE.match(ln)))
    return cleaned
