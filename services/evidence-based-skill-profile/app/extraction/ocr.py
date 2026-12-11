"""Read the text in an image with RapidOCR: photos of documents, and scanned PDFs (TAF task 3).

RapidOCR runs the PaddleOCR text detection and recognition models on ONNX Runtime, on the CPU.
Its models come inside the package, so nothing is downloaded at run time. A page takes about 2-3
seconds. The certificate model (app/collection/certificate_model.py) uses the same reader.
"""
import io
from functools import lru_cache

from PIL import Image

# Photos from a phone can be 4000 pixels wide; text stays readable at this size and OCR is faster.
OCR_MAX_SIDE = 2000


@lru_cache
def _engine():
    from rapidocr import RapidOCR

    return RapidOCR()


def read_png(png: bytes) -> str:
    """The text lines found in a PNG image, top to bottom."""
    return "\n".join(_engine()(png).txts or ())


def read_image(image: Image.Image) -> str:
    page = image.convert("RGB")
    page.thumbnail((OCR_MAX_SIDE, OCR_MAX_SIDE))
    png = io.BytesIO()
    page.save(png, format="PNG")
    return read_png(png.getvalue())
