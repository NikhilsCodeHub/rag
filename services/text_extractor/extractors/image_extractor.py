from pathlib import Path

import pytesseract
from PIL import Image


class ImageExtractor:
    """Extracts text from JPG/PNG images via Tesseract OCR."""

    def extract(self, path: Path) -> str:
        with Image.open(str(path)) as image:
            return pytesseract.image_to_string(image)