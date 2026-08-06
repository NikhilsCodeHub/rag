from pathlib import Path

import fitz


class PdfExtractor:
    """Extracts text from PDFs page-by-page using PyMuPDF."""

    def extract(self, path: Path) -> str:
        # Join the text of every page so downstream chunking sees one document.
        pages: list[str] = []
        with fitz.open(str(path)) as document:
            for page in document:
                pages.append(page.get_text())
        return "\n".join(pages)