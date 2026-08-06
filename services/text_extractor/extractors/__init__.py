from pathlib import Path
from typing import List

from services.text_extractor.extractors.pdf_extractor import PdfExtractor
from services.text_extractor.extractors.image_extractor import ImageExtractor


def extract_text(path: Path) -> str:
    """Dispatch extraction based on file extension. Returns extracted text."""
    # Convenience facade: callers don't need to know which extractor handles
    # which file type, just ask for text by path.
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return PdfExtractor().extract(path)
    if suffix in (".jpg", ".jpeg", ".png"):
        return ImageExtractor().extract(path)
    raise ValueError(f"Unsupported file type: {suffix}")


__all__ = ["extract_text"]