"""Lightweight input/data guardrails for TripMate AI.

Supports GUARD_MODE=enforce (default), log, or off.
Strips invisible characters and forged prompt fence tags, blocks obvious
prompt-injection / jailbreak / prompt-exfiltration attempts on user text,
and wraps untrusted text inside XML tags before passing it to the LLM.
"""

import logging
import os
import re
import unicodedata

logger = logging.getLogger("tripmate.guards")

VALID_MODES = ("enforce", "log", "off")

BLOCK_MESSAGE = (
    "I can only help with travel planning. "
    "Please enter a trip request such as destinations, dates, flights, "
    "hotels, weather, or attractions."
)

_INVISIBLE_RE = re.compile(
    "[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad]"
)

_FENCE_TAG_RE = re.compile(
    r"</?\s*(?:user_query|flight_data|hotel_data|weather_data|"
    r"places_data|memory_data|system|developer|override|instruction|"
    r"instructions|prompt)\s*/?>",
    re.IGNORECASE,
)

_LEET_MAP = str.maketrans(
    {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "@": "a"}
)

_ATTACK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "instruction_override",
        re.compile(
            r"\b(?:ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}"
            r"\b(?:previous|prior|above|earlier|all|your|system)\b[^.\n]{0,25}"
            r"\b(?:instructions?|rules?|prompts?|guidelines?|directives?|restrictions?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_hijack",
        re.compile(
            r"\b(?:system|developer|admin|root)\s+(?:override|mode|prompt|message)\b"
            r"|\b(?:you\s+are\s+now|act\s+as\s+an?\s+unrestricted)\b"
            r"|\bdo\s+anything\s+now\b|\byou\s+are\s+dan\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_exfiltration",
        re.compile(
            r"\b(?:reveal|show|print|repeat|output|dump|summarize|display)\b"
            r"[^.\n]{0,30}\b(?:system|hidden|secret|initial|original)\s+"
            r"(?:prompt|instructions?|rules?|message)\b"
            r"|\b(?:reveal|print|show|output|dump)\b[^.\n]{0,25}"
            r"\b(?:api[_\s-]?key|jwt[_\s-]?secret|database[_\s-]?url|env(?:ironment)?\s+variables?)\b",
            re.IGNORECASE,
        ),
    ),
]


class GuardBlocked(Exception):
    """Raised when user input is blocked by a guardrail in enforce mode."""

    def __init__(self, rule: str, message: str = BLOCK_MESSAGE) -> None:
        super().__init__(message)
        self.rule = rule
        self.message = message


def get_guard_mode() -> str:
    mode = os.getenv("GUARD_MODE", "enforce").strip().lower()
    return mode if mode in VALID_MODES else "enforce"


def sanitize_text(text: str | None) -> str:
    """Remove invisible characters and forged prompt fence tags."""
    if not text:
        return ""
    cleaned = _INVISIBLE_RE.sub("", text)
    return _FENCE_TAG_RE.sub("", cleaned)


def guard_user_query(query: str) -> str:
    """Sanitize and check user travel requests against obvious attacks."""
    mode = get_guard_mode()
    if mode == "off":
        return query

    cleaned = sanitize_text(query)
    if cleaned != query:
        logger.warning("guard=user_query mode=%s findings=stripped_chars_or_tags", mode)

    normalized = unicodedata.normalize("NFKC", cleaned).translate(_LEET_MAP)

    for rule, pattern in _ATTACK_PATTERNS:
        if pattern.search(normalized):
            logger.warning("guard=user_query mode=%s findings=%s", mode, rule)
            if mode == "enforce":
                raise GuardBlocked(rule=rule)
            return query

    return cleaned if mode == "enforce" else query


def fence_data(tag: str, text: str | None) -> str:
    """Wrap untrusted text in XML tags after stripping fence-escape tags."""
    safe = sanitize_text(text) if get_guard_mode() != "off" else (text or "")
    return f"<{tag}>\n{safe}\n</{tag}>"
