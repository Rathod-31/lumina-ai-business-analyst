"""Text preprocessor for Enterprise RAG.

Cleans and normalizes raw text before chunking.
"""
from __future__ import annotations

import re
import unicodedata


class TextPreprocessor:
    """Clean and normalize text before chunking."""

    def process(self, text: str) -> str:
        if not text:
            return ""

        # Unicode normalization
        text = unicodedata.normalize("NFKD", text)

        # Fix common encoding artifacts
        text = text.replace("\x00", "")
        text = text.replace("\r\n", "\n")
        text = text.replace("\r", "\n")

        # Remove excessive whitespace but keep paragraph breaks
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)

        # Remove page headers and footer noise patterns
        text = re.sub(r"Page \d+ of \d+", "", text, flags=re.IGNORECASE)
        text = re.sub(r"^\s*\d+\s*$", "", text, flags=re.MULTILINE)

        return text.strip()
