"""Multi-strategy Smart Chunker for Enterprise RAG.

Splits text on meaning and section boundaries rather than arbitrary character counts.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


class SmartChunker:
    """Multi-strategy chunker with semantic awareness.
    
    Splits on MEANING boundaries, not character count.
    """

    def __init__(self, max_chunk_size: int = 800, overlap: int = 150):
        self.max_size = max_chunk_size
        self.overlap = overlap

    def chunk(self, text: str, metadata: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Returns list of:
        {
            'text': 'chunk content',
            'metadata': {
                'source': 'filename',
                'chunk_index': 0,
                'total_chunks': 10,
                'section': 'Introduction',
                'start_char': 0,
                'end_char': 800
            }
        }
        """
        if not text or len(text.strip()) < 10:
            return []

        base_meta = dict(metadata or {})

        # Strategy 1: Section-based splitting
        chunks = self._split_by_sections(text, base_meta)

        # Strategy 2: Paragraph splitting for large sections
        final_chunks = []
        for chunk_item in chunks:
            if len(chunk_item["text"]) > self.max_size:
                sub_chunks = self._split_by_paragraphs(chunk_item["text"], chunk_item["metadata"])
                final_chunks.extend(sub_chunks)
            else:
                final_chunks.append(chunk_item)

        # Strategy 3: Sentence splitting fallback with overlap if still oversized
        result = []
        for chunk_item in final_chunks:
            if len(chunk_item["text"]) > self.max_size:
                sub = self._recursive_split(chunk_item["text"], chunk_item["metadata"])
                result.extend(sub)
            else:
                if len(chunk_item["text"].strip()) > 15:
                    result.append(chunk_item)

        # Attach chunk_index and total_chunks
        for i, c in enumerate(result):
            c["metadata"]["chunk_index"] = i
            c["metadata"]["total_chunks"] = len(result)

        return result

    def _split_by_sections(self, text: str, base_meta: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Split on headers, numbered sections, and horizontal rules."""
        section_pattern = re.compile(
            r"(?:^|\n)"
            r"(?:"
            r"#{1,3}\s+.+|"                  # Markdown headers (# Header)
            r"\d+\.\s+[A-Z].+|"              # Numbered sections (1. Introduction)
            r"[A-Z][A-Z\s]{4,}(?:\n|$)|"     # ALL CAPS headers
            r"─{3,}|"                        # Horizontal rules
            r"={3,}|"                        # Equal sign dividers
            r"-{3,}"                         # Dashed dividers
            r")",
            re.MULTILINE,
        )

        splits = section_pattern.split(text)
        headers = section_pattern.findall(text)

        if len(splits) <= 1:
            return [{"text": text, "metadata": dict(base_meta)}]

        chunks = []
        for i, split in enumerate(splits):
            if split.strip():
                section_title = headers[i - 1].strip() if i > 0 and i - 1 < len(headers) else ""
                clean_sec = re.sub(r"^[#=\-─\s]+", "", section_title).strip()
                meta = dict(base_meta)
                if clean_sec:
                    meta["section"] = clean_sec[:100]
                chunks.append({"text": split.strip(), "metadata": meta})

        return chunks if chunks else [{"text": text, "metadata": dict(base_meta)}]

    def _split_by_paragraphs(self, text: str, base_meta: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Split on paragraph double-newlines."""
        paragraphs = text.split("\n\n")
        chunks = []
        current_chunk = ""

        for para in paragraphs:
            para = para.strip()
            if not para:
                continue

            if len(current_chunk) + len(para) + 2 <= self.max_size:
                current_chunk += ("\n\n" if current_chunk else "") + para
            else:
                if current_chunk:
                    chunks.append({"text": current_chunk, "metadata": dict(base_meta)})
                current_chunk = para

        if current_chunk.strip():
            chunks.append({"text": current_chunk, "metadata": dict(base_meta)})

        return chunks

    def _recursive_split(self, text: str, base_meta: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Sentence splitting fallback with overlapping window."""
        sentences = re.split(r"(?<=[.!?])\s+", text)
        chunks = []
        current = ""

        for sent in sentences:
            if len(current) + len(sent) + 1 <= self.max_size:
                current += (" " if current else "") + sent
            else:
                if current:
                    chunks.append({"text": current, "metadata": dict(base_meta)})
                overlap_text = current[-self.overlap :] if current else ""
                current = (overlap_text + " " + sent).strip()

        if current.strip():
            chunks.append({"text": current, "metadata": dict(base_meta)})

        return chunks
