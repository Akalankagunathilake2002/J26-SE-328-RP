"""Read uploaded documents into plain text (TAF task 3).

Students upload PDF, DOCX, JPG or PNG files:
- PDF: the text layer with pdfplumber. A scanned PDF has no text layer (each page is a picture),
  so when the whole PDF has fewer than SCANNED_MAX_WORDS words its first OCR_MAX_PAGES pages are
  read with OCR (app/extraction/ocr.py).
- DOCX: paragraphs and tables with python-docx.
- JPG / PNG: a photo or screenshot of a document, read with OCR.
TXT files are also read, for the scripts and tests (the upload page does not offer them).
"""
import io
from pathlib import Path

import pdfplumber
from docx import Document
from PIL import Image, ImageOps

from app.extraction import ocr

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"} | IMAGE_EXTENSIONS
SCANNED_MAX_WORDS = 20
OCR_MAX_PAGES = 5
OCR_RESOLUTION = 200      # dots per inch when a PDF page is turned into an image for OCR


class DocumentError(ValueError):
    """The document cannot be read."""


def _read_pdf(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        if len(text.split()) >= SCANNED_MAX_WORDS:
            return text
        scanned = "\n".join(ocr.read_image(page.to_image(resolution=OCR_RESOLUTION).original)
                            for page in pdf.pages[:OCR_MAX_PAGES])
    return scanned if len(scanned.split()) > len(text.split()) else text


def _open_image(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    return ImageOps.exif_transpose(image)     # phone photos store their rotation separately


def _read_docx(data: bytes) -> str:
    document = Document(io.BytesIO(data))
    lines = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(lines)


def _read_txt(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def extract_text(data: bytes, filename: str) -> str:
    """Return the raw text of an uploaded document; the extension picks the reader."""
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise DocumentError(f"Unsupported file type {extension!r}; use PDF, DOCX, JPG or PNG")
    try:
        if extension == ".pdf":
            return _read_pdf(data)
        if extension == ".docx":
            return _read_docx(data)
        if extension in IMAGE_EXTENSIONS:
            return ocr.read_image(_open_image(data))
        return _read_txt(data)
    except DocumentError:
        raise
    except Exception as error:
        raise DocumentError(f"Could not read {filename}: {error}") from error


def first_page_image(data: bytes, filename: str, resolution: int = 150):
    """An image of the first page (for the certificate model): a PDF's first page or the photo
    itself. None for DOCX and TXT files, which have no page image."""
    extension = Path(filename).suffix.lower()
    try:
        if extension in IMAGE_EXTENSIONS:
            return _open_image(data)
        if extension != ".pdf":
            return None
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if not pdf.pages:
                return None
            return pdf.pages[0].to_image(resolution=resolution).original.copy()
    except Exception as error:
        raise DocumentError(f"Could not read {filename}: {error}") from error


def read_file(path: Path) -> str:
    return extract_text(path.read_bytes(), path.name)
