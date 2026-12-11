"""The certificate model (Look + Read) with fake image and OCR models and hand-made classifiers."""
import io

import numpy as np
from PIL import Image

from app.collection.certificate_model import PAGE_SIZE, CertificateModel, get_certificate_model
from app.collection.document_type import DocumentTypeDetector
from app.extraction.reader import first_page_image
from app.schemas.evidence import SourceType
from tests.fakes import WordEncoder

# The fake image model sees a white page as "certificate-like" and a black one as not.
LOOKS_LIKE, LOOKS_UNLIKE = np.eye(4)[0], np.eye(4)[1]
CERTIFICATE_WORDS = "certificate of completion awarded"


def _probes(folder):
    np.savez(folder / "image_probe.npz", coef=(LOOKS_LIKE * 10)[None], intercept=np.array([-5.0]))
    words = WordEncoder().encode([CERTIFICATE_WORDS])[0]
    np.savez(folder / "text_probe.npz", coef=(words * 20)[None], intercept=np.array([-5.0]))
    return folder


class Fakes:
    def __init__(self, text: str):
        self.text, self.read_pages, self.seen = text, 0, []

    def vision(self, page: Image.Image) -> np.ndarray:
        self.seen.append(page)
        return LOOKS_LIKE if page.getpixel((0, 0)) > 128 else LOOKS_UNLIKE

    def ocr(self, png: bytes) -> str:
        self.read_pages += 1
        return self.text


def _model(tmp_path, text):
    fakes = Fakes(text)
    model = CertificateModel(_probes(tmp_path), "fake", WordEncoder(), ocr=fakes.ocr, vision=fakes.vision)
    return model, fakes


WHITE, BLACK = Image.new("RGB", (2400, 1700), "white"), Image.new("RGB", (2400, 1700), "black")


def test_a_page_is_a_certificate_only_when_it_looks_and_reads_like_one(tmp_path):
    model, _ = _model(tmp_path, CERTIFICATE_WORDS)
    check = model.check(WHITE)
    assert check.is_certificate and check.look > 0.9 and check.read > 0.9

    model, _ = _model(tmp_path, "meeting minutes budget agenda")
    check = model.check(WHITE)          # looks like one, but does not read like one
    assert not check.is_certificate and check.read < 0.5


def test_a_page_that_does_not_look_like_one_is_never_read(tmp_path):
    model, fakes = _model(tmp_path, CERTIFICATE_WORDS)
    check = model.check(BLACK)          # reads like one, but does not look like one
    assert not check.is_certificate and check.read is None and fakes.read_pages == 0


def test_the_page_is_prepared_as_in_training(tmp_path):
    model, fakes = _model(tmp_path, CERTIFICATE_WORDS)
    model.check(WHITE)
    page = fakes.seen[0]
    assert page.mode == "L" and max(page.size) == PAGE_SIZE


def test_the_detector_uses_the_model_and_only_it_finds_certificates(tmp_path):
    model, _ = _model(tmp_path, CERTIFICATE_WORDS)
    detector = DocumentTypeDetector(WordEncoder(), model)
    found = detector.detect("Jane Perera\nData Analysis\n2025", WHITE)
    assert (found.source_type, found.method) == (SourceType.CERTIFICATE, "model")
    # Certificate wording without a certificate page is not enough (the old rules said yes).
    wording = "Certificate of Completion. This is to certify that Jane completed a course."
    assert detector.detect(wording).source_type != SourceType.CERTIFICATE
    assert detector.detect(wording, BLACK).source_type != SourceType.CERTIFICATE
    # A CV is still recognised by its sections first.
    assert detector.detect("Skills\nPython\nExperience\nBuilt an API.", WHITE).method == "structure"


def test_the_model_is_off_without_its_files_or_when_switched_off(tmp_path, monkeypatch):
    from app.config.settings import get_settings

    for value, folder in (("model", tmp_path / "missing"), ("rules", _probes(tmp_path))):
        monkeypatch.setenv("CERTIFICATE_DETECTOR", value)
        monkeypatch.setenv("CERTIFICATE_MODEL_DIR", str(folder))
        get_settings.cache_clear()
        get_certificate_model.cache_clear()
        assert get_certificate_model() is None
    get_settings.cache_clear()
    get_certificate_model.cache_clear()


def test_the_first_page_of_a_pdf_is_shown_to_the_model():
    pdf = io.BytesIO()
    Image.new("RGB", (842, 595), "white").save(pdf, format="PDF")
    page = first_page_image(pdf.getvalue(), "certificate.pdf")
    assert page is not None and page.size[0] > page.size[1]
    assert first_page_image(b"Python", "notes.txt") is None


def test_the_committed_classifiers_fit_the_models():
    from app.config.settings import SERVICE_DIR

    folder = SERVICE_DIR / "data" / "certificate_probes"
    image, text = np.load(folder / "image_probe.npz"), np.load(folder / "text_probe.npz")
    assert image["coef"].shape == (1, 768)        # SigLIP base image vectors
    assert text["coef"].shape == (1, 384)         # MiniLM sentence vectors
