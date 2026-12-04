"""Apply the masking rules to text."""

from __future__ import annotations

from typing import Iterable, Iterator, List, Optional

from .rules import RULES, Rule


def mask(text: str, rules: Optional[List[Rule]] = None) -> str:
    """Return ``text`` with everything the rules recognize as a secret masked."""
    for rule in RULES if rules is None else rules:
        text = rule.pattern.sub(rule.replace, text)
    return text


def mask_lines(lines: Iterable[str]) -> Iterator[str]:
    """Mask a stream of lines, keeping their line endings."""
    for line in lines:
        yield mask(line)
