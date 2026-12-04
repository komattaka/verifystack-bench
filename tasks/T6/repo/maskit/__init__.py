"""Mask secrets and personal data in log text."""

from .masker import mask, mask_lines
from .rules import RULES, Rule

__all__ = ["RULES", "Rule", "mask", "mask_lines"]
