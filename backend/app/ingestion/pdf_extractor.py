"""PDF text extraction powered by PyMuPDF.

Extracts text page by page while preserving 1-based page numbers so every
downstream chunk and future citation maps back to the exact source page.
Handles empty pages and invalid/corrupted PDFs safely.
"""

from pathlib import Path
from typing import Dict, List, Union

import pymupdf  # PyMuPDF


class PDFExtractionError(RuntimeError):
    """Raised safely when a PDF cannot be opened, decrypted, or read."""


def _normalize_whitespace(text: str) -> str:
    """Collapse excessive blank lines and trailing spaces while keeping paragraphs."""
    lines = [" ".join(line.split()) for line in text.splitlines()]
    cleaned_lines: List[str] = []
    previous_blank = False

    for line in lines:
        if not line:
            if not previous_blank:
                cleaned_lines.append("")
            previous_blank = True
        else:
            cleaned_lines.append(line)
            previous_blank = False

    return "\n".join(cleaned_lines).strip()


def extract_pdf_pages(file_path: Union[str, Path]) -> List[Dict[str, object]]:
    """Extract normalized text and counts for every page in a PDF.

    Returns a list of structured page dictionaries:
        [
            {
                "page_number": 1,
                "text": "...",
                "char_count": 420,
                "word_count": 68,
                "is_empty": False,
            },
            ...
        ]
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF file not found: {path}")

    if path.stat().st_size == 0:
        raise PDFExtractionError("PDF file is empty (0 bytes).")

    pages: List[Dict[str, object]] = []
    try:
        with pymupdf.open(path) as document:
            if document.needs_pass:
                raise PDFExtractionError(
                    "PDF is password-protected and cannot be extracted without a password."
                )

            for index, page in enumerate(document):
                raw_text = page.get_text("text") or ""
                cleaned = _normalize_whitespace(raw_text)
                word_count = len(cleaned.split()) if cleaned else 0

                pages.append(
                    {
                        "page_number": index + 1,  # 1-based page number
                        "text": cleaned,
                        "char_count": len(cleaned),
                        "word_count": word_count,
                        "is_empty": word_count == 0,
                    }
                )
    except PDFExtractionError:
        raise
    except (pymupdf.FileDataError, RuntimeError, ValueError) as exc:
        raise PDFExtractionError(
            f"Unable to read PDF file safely (corrupted or invalid format: {type(exc).__name__})."
        ) from exc

    return pages


def extract_pdf_document(file_path: Union[str, Path]) -> Dict[str, object]:
    """Extract all pages plus structured document-level summary statistics."""
    pages = extract_pdf_pages(file_path)
    total_pages = len(pages)
    empty_pages = [int(p["page_number"]) for p in pages if bool(p["is_empty"])]
    extracted_pages = total_pages - len(empty_pages)
    total_characters = sum(int(p["char_count"]) for p in pages)
    total_words = sum(int(p["word_count"]) for p in pages)

    return {
        "total_pages": total_pages,
        "extracted_pages": extracted_pages,
        "empty_pages": empty_pages,
        "total_characters": total_characters,
        "total_words": total_words,
        "pages": pages,
    }


def get_pdf_page_count(file_path: Union[str, Path]) -> int:
    """Quickly read the number of pages in a PDF without extracting full text."""
    path = Path(file_path)
    if not path.exists() or path.stat().st_size == 0:
        raise PDFExtractionError("PDF file is missing or empty.")
    try:
        with pymupdf.open(path) as document:
            return len(document)
    except (pymupdf.FileDataError, RuntimeError, ValueError) as exc:
        raise PDFExtractionError(
            f"Invalid PDF file ({type(exc).__name__})."
        ) from exc
