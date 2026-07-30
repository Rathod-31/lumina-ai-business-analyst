"""Document loaders (Phase 3.1 / 3.2).

- PDFLoader: resilient chain PyMuPDF -> pdfplumber -> pypdf (first that works).
- WebLoader: BeautifulSoup (lxml parser, html.parser fallback).
- CSVLoader: stdlib csv -> text table.
- SQLLoader: runs a read-only query via a DatabaseConnector and serialises rows.

Each returns a rag.types.Document. Heavy PDF libs are imported lazily so the
module loads even if only one backend is installed.
"""
from __future__ import annotations

import csv as _csv
import io
from pathlib import Path
from typing import Any, Dict, List, Optional

from rag.types import Document


class PDFLoader:
    """Try multiple PDF backends in order; return text from the first success."""

    def __init__(self, order: Optional[List[str]] = None) -> None:
        self.order = order or ["pymupdf", "pdfplumber", "pypdf"]

    def _via_pymupdf(self, path: str) -> str:
        import fitz  # PyMuPDF
        doc = fitz.open(path)
        return "\n".join(page.get_text() for page in doc)

    def _via_pdfplumber(self, path: str) -> str:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return "\n".join((p.extract_text() or "") for p in pdf.pages)

    def _via_pypdf(self, path: str) -> str:
        from pypdf import PdfReader
        reader = PdfReader(path)
        return "\n".join((p.extract_text() or "") for p in reader.pages)

    def load(self, path: str) -> Document:
        errors: Dict[str, str] = {}
        backends = {"pymupdf": self._via_pymupdf,
                    "pdfplumber": self._via_pdfplumber,
                    "pypdf": self._via_pypdf}
        for name in self.order:
            try:
                text = backends[name](path)
                if text and text.strip():
                    return Document(content=text, source=path, source_type="pdf",
                                    metadata={"backend": name})
            except Exception as e:  # noqa: BLE001
                errors[name] = str(e)
        raise RuntimeError(f"All PDF backends failed for {path}: {errors}")


class WebLoader:
    def load(self, path_or_html: str, is_html: bool = False) -> Document:
        if is_html:
            html = path_or_html
            source = "<inline-html>"
        else:
            html = Path(path_or_html).read_text(encoding="utf-8")
            source = path_or_html
        try:
            from bs4 import BeautifulSoup
            try:
                soup = BeautifulSoup(html, "lxml")
            except Exception:
                soup = BeautifulSoup(html, "html.parser")
            for tag in soup(["script", "style"]):
                tag.decompose()
            text = " ".join(soup.get_text(separator=" ").split())
        except Exception:
            # last-resort crude strip
            import re
            text = re.sub(r"<[^>]+>", " ", html)
            text = " ".join(text.split())
        return Document(content=text, source=source, source_type="web")


class CSVLoader:
    def load(self, path: str) -> Document:
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(_csv.reader(f))
        buf = io.StringIO()
        for r in rows:
            buf.write(" | ".join(r) + "\n")
        return Document(content=buf.getvalue(), source=path, source_type="csv",
                        metadata={"rows": len(rows)})


class SQLLoader:
    """Serialise the result of a read-only query into a Document."""

    def __init__(self, connector: Any) -> None:
        self.connector = connector  # a DatabaseConnector

    def load(self, sql: str, params: Optional[Dict[str, Any]] = None) -> Document:
        rows = self.connector.execute(sql, params or {})
        lines = [" | ".join(f"{k}={v}" for k, v in row.items()) for row in rows]
        return Document(content="\n".join(lines), source=f"sql:{sql[:60]}",
                        source_type="sql", metadata={"rowcount": len(rows)})
