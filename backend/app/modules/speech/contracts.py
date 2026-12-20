from __future__ import annotations

from typing import Any, NotRequired, TypedDict

ACUTE = "\u0301"


class PronunciationRule(TypedDict):
    """ElevenLabs pronunciation dictionary alias rule."""

    type: str
    string_to_replace: str
    alias: str
    case_sensitive: NotRequired[bool]
    word_boundaries: NotRequired[bool]


RuleDict = dict[str, Any]
