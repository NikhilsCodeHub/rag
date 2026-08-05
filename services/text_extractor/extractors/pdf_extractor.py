from pathlib import Path

import fitz


class PdfExtractor:
    """Extracts text from PDFs page-by-page using PyMuPDF."""

    def extract(self, path: Path) -> str:
        pages: list[str] = []
        with fitz.open(str(path)) as document:
            for page in document:
                pages.append(page.get_text())
        return "\n".join(pages)