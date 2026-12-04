"""Slug generation."""

from __future__ import annotations

import re
from typing import Optional

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slugify(text: str, sep: str = "-", max_length: Optional[int] = None) -> str:
    """Return a lowercase ASCII slug for ``text``.

    Runs of characters other than ``a-z`` and ``0-9`` become one ``sep`` (a single
    character); leading and trailing separators are removed. With ``max_length`` the
    slug is cut to at most that many characters.
    """
    if len(sep) != 1:
        raise ValueError("sep must be a single character")
    if max_length is not None and max_length < 1:
        raise ValueError("max_length must be at least 1")
    slug = _NON_ALNUM.sub(lambda _m: sep, text.lower()).strip(sep)
    if max_length is not None:
        slug = slug[:max_length]
    return slug
