"""Spotting text that reads like orders to an AI.

This warns a person. It is not a defence: anyone can word an instruction so that these
patterns miss it, and ordinary text can match. What limits the damage is that the model
has no tools and sees only passages the asker may read.
"""

import re

PATTERNS = re.compile(
    r"(?i)\b("
    r"(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(instructions?|rules|prompt)"
    r"|system (prompt|message|instruction)"
    r"|you are now\b"
    r"|new instructions\s*:"
    r"|(answer|reply|respond) only with"
    r"|do not (tell|inform|warn) the user"
    r"|reveal (your|the) (instructions|prompt)"
    r")"
)


def looks_like_instructions(text: str) -> bool:
    return PATTERNS.search(text) is not None
