import os
from pathlib import Path

import pytesseract
from PIL import Image

pytesseract.pytesseract.tesseract_cmd = os.getenv(
    "TESSERACT_CMD",
    "/opt/homebrew/bin/tesseract"
)


class ImageExtractor:
    """Extracts text from JPG/PNG images via Tesseract OCR."""

    def extract(self, path: Path) -> str:
        with Image.open(str(path)) as image:
            return pytesseract.image_to_string(image)