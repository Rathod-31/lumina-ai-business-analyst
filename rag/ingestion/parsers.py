"""Multi-format document parser with fallbacks for Enterprise RAG.

Extracts clean text and metadata from PDF, TXT, CSV, MD, DOCX, JSON, and HTML.
"""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Any, Dict, List, Optional


class DocumentParser:
    """Multi-format document parser with fallbacks.
    
    Extracts clean text + metadata from any supported format.
    """

    SUPPORTED_FORMATS = [".pdf", ".txt", ".csv", ".md", ".docx", ".json", ".html", ".htm"]

    def _get_extension(self, filename: str) -> str:
        if "." in filename:
            return "." + filename.rsplit(".", 1)[-1].lower()
        return ".txt"

    def parse(self, content: bytes, filename: str) -> Dict[str, Any]:
        """Returns:
        {
            'text': 'full extracted text',
            'metadata': {
                'source': filename,
                'format': 'pdf',
                'pages': 5,
                'char_count': 12345,
                'title': 'extracted title if any'
            }
        }
        """
        ext = self._get_extension(filename)

        parsers = {
            ".pdf":  [self._parse_pdf_pypdf, self._parse_pdf_fitz, self._parse_pdf_pdfminer, self._parse_pdf_raw],
            ".txt":  [self._parse_text],
            ".md":   [self._parse_text],
            ".csv":  [self._parse_csv, self._parse_text],
            ".docx": [self._parse_docx, self._parse_text],
            ".json": [self._parse_json, self._parse_text],
            ".html": [self._parse_html, self._parse_text],
            ".htm":  [self._parse_html, self._parse_text],
        }

        for parser_fn in parsers.get(ext, [self._parse_text]):
            try:
                result = parser_fn(content, filename)
                if result and isinstance(result, dict) and len(result.get("text", "").strip()) > 10:
                    print(f"[parser] {filename}: {len(result['text'])} chars extracted via {parser_fn.__name__}")
                    return result
            except Exception as e:
                print(f"[parser] {parser_fn.__name__} failed for {filename}: {e}")
                continue

        return self._parse_text(content, filename)

    def _parse_pdf_pypdf(self, content: bytes, filename: str) -> Dict[str, Any]:
        """Primary PDF parser using pypdf."""
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(content))
        text_pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n\n".join(tp for tp in text_pages if tp.strip())
        return {
            "text": text,
            "metadata": {
                "source": filename,
                "format": "pdf",
                "pages": len(reader.pages),
                "char_count": len(text),
            },
        }

    def _parse_pdf_fitz(self, content: bytes, filename: str) -> Dict[str, Any]:
        """PyMuPDF / fitz fallback."""
        import fitz
        doc = fitz.open(stream=content, filetype="pdf")
        pages = [p.get_text() for p in doc if p.get_text().strip()]
        text = "\n\n".join(pages)
        return {
            "text": text,
            "metadata": {
                "source": filename,
                "format": "pdf",
                "pages": len(doc),
                "char_count": len(text),
            },
        }

    def _parse_pdf_pdfminer(self, content: bytes, filename: str) -> Dict[str, Any]:
        """pdfminer fallback."""
        from pdfminer.high_level import extract_text
        text = extract_text(io.BytesIO(content))
        return {
            "text": text,
            "metadata": {
                "source": filename,
                "format": "pdf",
                "char_count": len(text),
            },
        }

    def _parse_pdf_raw(self, content: bytes, filename: str) -> Dict[str, Any]:
        """Last resort raw decode."""
        text = content.decode("utf-8", errors="ignore")
        text = "".join(c for c in text if c.isprintable() or c in "\n\t")
        return {
            "text": text,
            "metadata": {
                "source": filename,
                "format": "pdf_raw",
                "char_count": len(text),
            },
        }

    def _parse_text(self, content: bytes, filename: str) -> Dict[str, Any]:
        """Plain text / markdown parser."""
        text = content.decode("utf-8", errors="ignore")
        return {
            "text": text,
            "metadata": {
                "source": filename,
                "format": "text",
                "char_count": len(text),
            },
        }

    def _parse_csv(self, content: bytes, filename: str) -> Dict[str, Any]:
        """CSV parser — converts tabular data into structured human-readable text."""
        text_content = content.decode("utf-8", errors="ignore")
        reader = csv.reader(io.StringIO(text_content))
        rows = list(reader)
        if not rows:
            return {"text": "", "metadata": {"source": filename, "format": "csv", "char_count": 0}}

        headers = rows[0]
        text_parts = [
            f"CSV file: {filename}",
            f"Columns: {', '.join(headers)}",
            f"Total rows: {len(rows) - 1}",
            "",
        ]

        for row in rows[1:200]:  # up to 200 rows for search indexing
            row_text = " | ".join(
                f"{headers[i]}: {row[i]}" for i in range(min(len(headers), len(row)))
            )
            text_parts.append(row_text)

        full_text = "\n".join(text_parts)
        return {
            "text": full_text,
            "metadata": {
                "source": filename,
                "format": "csv",
                "rows": len(rows) - 1,
                "columns": len(headers),
                "char_count": len(full_text),
            },
        }

    def _parse_docx(self, content: bytes, filename: str) -> Dict[str, Any]:
        """DOCX parser using python-docx."""
        from docx import Document
        doc = Document(io.BytesIO(content))
        text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        return {
            "text": text,
            "metadata": {
                "source": filename,
                "format": "docx",
                "char_count": len(text),
            },
        }

    def _parse_json(self, content: bytes, filename: str) -> Dict[str, Any]:
        """JSON parser — formats json cleanly."""
        data = json.loads(content.decode("utf-8", errors="ignore"))
        text = json.dumps(data, indent=2)
        return {
            "text": text,
            "metadata": {
                "source": filename,
                "format": "json",
                "char_count": len(text),
            },
        }

    def _parse_html(self, content: bytes, filename: str) -> Dict[str, Any]:
        """HTML parser — strips scripts, styles, and tags."""
        text = content.decode("utf-8", errors="ignore")
        text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        return {
            "text": text,
            "metadata": {
                "source": filename,
                "format": "html",
                "char_count": len(text),
            },
        }
