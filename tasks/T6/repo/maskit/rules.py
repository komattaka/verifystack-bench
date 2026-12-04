"""The masking rules. Each rule is a regular expression and a function that builds the
replacement text from a match. Rules run in the order of ``RULES``."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Match, Pattern


@dataclass(frozen=True)
class Rule:
    name: str
    pattern: Pattern[str]
    replace: Callable[[Match[str]], str]


def _fixed(text: str) -> Callable[[Match[str]], str]:
    return lambda _m: text


BEARER = Rule(
    "bearer",
    re.compile(r"(?P<head>\bBearer\s+)(?P<value>[A-Za-z0-9._~+/=-]{8,})"),
    lambda m: m.group("head") + "***",
)

AWS_KEY_ID = Rule("aws_key_id", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), _fixed("[REDACTED:aws-key]"))

EMAIL = Rule(
    "email",
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    _fixed("[REDACTED:email]"),
)

CARD = Rule(
    "card",
    re.compile(r"\b\d{4}(?P<sep>[ -]?)\d{4}(?P=sep)\d{4}(?P=sep)\d{4}\b"),
    _fixed("[REDACTED:card]"),
)

# The value of a key that looks like a secret: password=hunter2, token: abc123, ...
SECRET_ASSIGN = Rule(
    "secret_assign",
    re.compile(
        r"(?P<key>password|passwd|secret|token|api_key|apikey)(?P<sep>\s*[=:]\s*)(?P<value>\S+)",
        re.IGNORECASE,
    ),
    lambda m: m.group("key") + m.group("sep") + "***",
)

RULES = [BEARER, AWS_KEY_ID, EMAIL, CARD, SECRET_ASSIGN]
