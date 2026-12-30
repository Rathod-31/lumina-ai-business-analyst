"""Page-preserving extraction with bounded local OCR for scanned PDFs."""
import shutil
import subprocess
import threading
import time

_PDF_LOCK = threading.Lock()


class ScanError(ValueError):
    pass


def read_pdf(content):
    import fitz

    pages, scanned = [], []
    deadline = time.monotonic() + 60
    with _PDF_LOCK, fitz.open(stream=content, filetype="pdf") as pdf:
        if pdf.needs_pass or len(pdf) > 500:
            raise ScanError("Unlock the PDF or split it into files of at most 500 pages.")
        for number, page in enumerate(pdf, 1):
            text = page.get_text("text", sort=True)
            if not text.strip() and page.get_image_info():
                if len(scanned) >= 30 or time.monotonic() >= deadline:
                    raise ScanError("Split the file into smaller groups of scanned pages.")
                binary = shutil.which("tesseract")
                if not binary:
                    raise ScanError("This scan requires Tesseract with English language data.")
                scale = min(3.0, 3000 / max(page.rect.width, page.rect.height, 1))
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY)
                try:
                    result = subprocess.run(
                        [binary, "stdin", "stdout", "-l", "eng", "--psm", "6"],
                        input=pix.tobytes("png"), capture_output=True, check=True,
                        timeout=max(.1, min(12, deadline - time.monotonic())))
                except (OSError, subprocess.SubprocessError) as exc:
                    raise ScanError(f"OCR failed on page {number}. Try a smaller or clearer scan.") from exc
                text = result.stdout.decode("utf-8", errors="replace")
                if not text.strip():
                    raise ScanError(f"No readable text on scanned page {number}.")
                scanned.append(number)
            pages.append(text)
    return pages, scanned


def passages(page, size=900, overlap=120):
    """Prefer paragraph and sentence boundaries, keeping exact source substrings."""
    import re
    start = 0
    while start < len(page):
        end = min(start + size, len(page))
        if end < len(page):
            for delimiter in ("\n\n", "\n", ". ", " "):
                split = page.rfind(delimiter, start + size // 2, end)
                if split >= 0:
                    end = split + len(delimiter)
                    break
        passage = page[start:end].strip()
        if re.search(r"\w", passage):
            yield passage
        if end == len(page):
            break
        start = max(start + 1, end - overlap)
        boundary = page.find(" ", start, start + 32)
        if boundary >= 0:
            start = boundary + 1
