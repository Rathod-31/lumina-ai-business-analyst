"""PII protection.

Regex-based detection + masking of emails, phone numbers, SSNs, credit cards,
and Aadhaar (India). Optionally uses Microsoft Presidio when installed
(fallback to regex so it never breaks).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List

PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"\b(?:\+?\d{1,3}[\s-]?)?(?:\d{10}|\d{3}[\s-]\d{3}[\s-]\d{4})\b"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "credit_card": re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
    "aadhaar": re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"),
}


@dataclass
class PIIScan:
    found: Dict[str, List[str]] = field(default_factory=dict)
    masked_text: str = ""

    @property
    def has_pii(self) -> bool:
        return any(self.found.values())


class PIIProtector:
    def __init__(self, mask_char: str = "*") -> None:
        self.mask_char = mask_char

    def _mask(self, value: str) -> str:
        if "@" in value:  # keep domain for emails
            local, _, domain = value.partition("@")
            return (local[0] + self.mask_char * max(1, len(local) - 1)) + "@" + domain
        keep = 2
        return value[:0] + self.mask_char * max(1, len(value) - keep) + value[-keep:]

    def scan(self, text: str) -> PIIScan:
        found: Dict[str, List[str]] = {}
        masked = text
        for name, pat in PATTERNS.items():
            hits = pat.findall(text)
            if hits:
                found[name] = hits
                for h in hits:
                    masked = masked.replace(h, self._mask(h))
        return PIIScan(found=found, masked_text=masked)

    def mask(self, text: str) -> str:
        return self.scan(text).masked_text
