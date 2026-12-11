"""Decide whether an uploaded page is a certificate: Look + Read (TAF task 2).

Trained and tested by scripts/train_certificate_model.py on public datasets (Roboflow certificate
sets, RVL-CDIP, RVL-CDIP-N; see scripts/prepare_certificate_dataset.py). On 403 unseen test pages
it called no other document a certificate and found 37 of 39 real certificates of designs it had
never seen; the old word rules called 246 other documents certificates.

Look   SigLIP (google/siglip-base-patch16-224) turns the page image into a vector; a logistic
       regression trained on it says whether the page looks like a certificate.
Read   RapidOCR reads the page; the MiniLM sentence-transformer C02 already uses turns the opening
       of the text into a vector; a second logistic regression says whether it reads like one.

The page is a certificate only when both say so. Read runs only after Look says yes, so other
documents cost one image pass and no OCR. The page is prepared exactly as in training: greyscale,
longest side at most PAGE_SIZE pixels. A PDF's first page and a JPG or PNG photo are both checked.

The two classifiers are only weights (data/certificate_probes/*.npz, a few KB): numpy applies them,
so scikit-learn is not needed at run time.
"""
import io
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from app.semantic.encoder import Encoder

logger = logging.getLogger(__name__)

PAGE_SIZE = 1000          # longest side, as in scripts/prepare_certificate_dataset.py
TEXT_WORDS = 200          # opening words read, as in scripts/train_certificate_model.py
PROBE_FILES = ("image_probe.npz", "text_probe.npz")


@dataclass(frozen=True)
class CertificateCheck:
    is_certificate: bool
    look: float               # probability from the image model
    read: float | None        # probability from the text model; None when Look already said no


class _Probe:
    """A trained logistic regression: probability = sigmoid(w . x + b)."""

    def __init__(self, path: Path):
        saved = np.load(path)
        self.weights = saved["coef"].ravel()
        self.bias = float(saved["intercept"].ravel()[0])

    def probability(self, vector: np.ndarray) -> float:
        return float(1.0 / (1.0 + np.exp(-(vector @ self.weights + self.bias))))


def prepare_page(image: Image.Image) -> Image.Image:
    page = image.convert("L")
    page.thumbnail((PAGE_SIZE, PAGE_SIZE))
    return page


class CertificateModel:
    def __init__(self, probe_dir: Path, image_model: str, encoder: Encoder, ocr=None, vision=None):
        self.image_probe = _Probe(probe_dir / "image_probe.npz")
        self.text_probe = _Probe(probe_dir / "text_probe.npz")
        self.image_model = image_model
        self.encoder = encoder
        self._ocr = ocr          # callable: PNG bytes -> text (tests pass a fake)
        self._vision = vision    # callable: page image -> unit vector (tests pass a fake)

    def check(self, image: Image.Image) -> CertificateCheck:
        page = prepare_page(image)
        look = self.image_probe.probability(self._embed_image(page))
        if look < 0.5:
            return CertificateCheck(False, round(look, 3), None)
        opening = " ".join(self._read(page).split()[:TEXT_WORDS]) or "empty page"
        read = self.text_probe.probability(self.encoder.encode([opening])[0])
        return CertificateCheck(read >= 0.5, round(look, 3), round(read, 3))

    def _embed_image(self, page: Image.Image) -> np.ndarray:
        if self._vision is None:
            self._vision = _siglip(self.image_model)
        return self._vision(page)

    def _read(self, page: Image.Image) -> str:
        if self._ocr is None:
            from app.extraction.ocr import read_png
            self._ocr = read_png
        png = io.BytesIO()
        page.save(png, format="PNG")      # training read the prepared PNG files
        return self._ocr(png.getvalue())


def _siglip(name: str):
    import torch
    from transformers import AutoModel, SiglipImageProcessor

    # The PIL image processor, as in training (the default "fast" one needs torchvision).
    processor = SiglipImageProcessor.from_pretrained(name)
    model = AutoModel.from_pretrained(name).eval()

    def embed(page: Image.Image) -> np.ndarray:
        with torch.no_grad():
            output = model.get_image_features(**processor(images=[page.convert("RGB")], return_tensors="pt"))
            features = output if hasattr(output, "norm") else output.pooler_output
            return torch.nn.functional.normalize(features, dim=-1)[0].numpy()
    return embed



@lru_cache
def get_certificate_model() -> CertificateModel | None:
    """The trained model, or None (the old word rules are then used) when switched off or missing."""
    from app.config.settings import get_settings
    from app.semantic.encoder import get_encoder

    settings = get_settings()
    if settings.certificate_detector != "model":
        return None
    missing = [f for f in PROBE_FILES if not (settings.certificate_model_dir / f).exists()]
    if missing:
        logger.warning("Certificate model files %s not found in %s: using the word rules. "
                       "Run scripts/train_certificate_model.py.", missing, settings.certificate_model_dir)
        return None
    return CertificateModel(settings.certificate_model_dir, settings.certificate_image_model, get_encoder())
