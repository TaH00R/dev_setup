"""Neutralize untrusted native text before it reaches a terminal."""

import re

# C0/C1 controls plus bidirectional overrides that can visually reorder a review.
_UNSAFE = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]"
)


def plain(value: object) -> str:
    return _UNSAFE.sub("", str(value))
