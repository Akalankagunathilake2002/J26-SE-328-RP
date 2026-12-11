"""Photos (JPG/PNG) and scanned PDFs are read with OCR; a fake OCR keeps the tests fast."""
import io

import pytest
from PIL import Image

from app.extraction import ocr
from app.extraction.reader import OCR_MAX_PAGES, extract_text, first_page_image

CERTIFICATE_TEXT = "Certificate of Completion\nJane Perera\nPython for Data Science"


@pytest.fixture
def read_pages(monkeypatch):
    """Replace OCR: every image reads as CERTIFICATE_TEXT; returns the images it was given."""
    seen = []

    def fake(image):
        seen.append(image)
        return CERTIFICATE_TEXT
    monkeypatch.setattr(ocr, "read_image", fake)
    return seen


def _photo(fmt: str, size=(1200, 900)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, format=fmt)
    return out.getvalue()


def _scanned_pdf(pages: int) -> bytes:
    out = io.BytesIO()
    images = [Image.new("RGB", (842, 595), "white") for _ in range(pages)]
    images[0].save(out, format="PDF", save_all=True, append_images=images[1:])
    return out.getvalue()


def test_a_photo_of_a_document_is_read_with_ocr(read_pages):
    for name, fmt in (("certificate.jpg", "JPEG"), ("certificate.JPEG", "JPEG"), ("certificate.png", "PNG")):
        assert extract_text(_photo(fmt), name) == CERTIFICATE_TEXT
    assert len(read_pages) == 3


def test_a_scanned_pdf_is_read_with_ocr_up_to_a_few_pages(read_pages):
    text = extract_text(_scanned_pdf(OCR_MAX_PAGES + 2), "scan.pdf")
    assert len(read_pages) == OCR_MAX_PAGES
    assert text.count("Jane Perera") == OCR_MAX_PAGES


def test_a_pdf_with_text_is_not_read_with_ocr(read_pages):
    from app.config.settings import SERVICE_DIR

    pdf = (SERVICE_DIR / "data" / "samples" / "sample_python_certificate.pdf").read_bytes()
    assert "Python for Data Science" in extract_text(pdf, "certificate.pdf")
    assert read_pages == []


def test_a_photo_is_its_own_page_image():
    page = first_page_image(_photo("PNG", (900, 1200)), "certificate.png")
    assert page.size == (900, 1200)
    assert first_page_image(b"Skills", "cv.docx") is None
