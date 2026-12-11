"""The experience letter model with a fake encoder and a hand-made classifier."""
import numpy as np

from app.collection.document_type import DocumentTypeDetector
from app.collection.experience_model import TEXT_WORDS, ExperienceModel, get_experience_model
from app.schemas.evidence import SourceType
from tests.fakes import WordEncoder

LETTER_WORDS = "completed internship with us during"
LETTER = ("To whom it may concern. This is to confirm that Nimal Silva completed an internship "
          "with us during June to December 2025 in the finance department.")
OFFER = "We are pleased to offer you the post of trainee. Your salary will be paid monthly."


def _model(tmp_path):
    words = WordEncoder().encode([LETTER_WORDS])[0]
    np.savez(tmp_path / "text_probe.npz", coef=(words * 20)[None], intercept=np.array([-5.0]))
    return ExperienceModel(tmp_path, WordEncoder())


def test_a_letter_confirming_an_internship_is_an_experience_letter(tmp_path):
    model = _model(tmp_path)
    assert model.check(LETTER).is_letter
    assert not model.check(OFFER).is_letter
    assert 0 <= model.check(OFFER).probability < 0.5


def test_only_the_opening_is_read(tmp_path):
    model = _model(tmp_path)
    assert not model.check("budget " * TEXT_WORDS + LETTER).is_letter


def test_the_detector_uses_the_model_after_the_cv_and_certificate_steps(tmp_path):
    detector = DocumentTypeDetector(WordEncoder(), experience_model=_model(tmp_path))
    found = detector.detect(LETTER)
    assert (found.source_type, found.method) == (SourceType.EXPERIENCE_LETTER, "model")
    assert detector.detect(OFFER).source_type != SourceType.EXPERIENCE_LETTER
    cv = "Skills\nPython\nExperience\n" + LETTER
    assert detector.detect(cv).source_type == SourceType.CV


def test_without_the_model_no_letter_is_detected(tmp_path):
    assert DocumentTypeDetector(WordEncoder()).detect(LETTER).source_type != SourceType.EXPERIENCE_LETTER


def test_the_model_is_off_when_switched_off_or_missing(monkeypatch, tmp_path):
    from app.config.settings import get_settings

    get_settings.cache_clear()
    get_experience_model.cache_clear()
    assert get_experience_model() is None          # tests switch it off (conftest.py)
    monkeypatch.setenv("EXPERIENCE_DETECTOR", "model")
    monkeypatch.setenv("EXPERIENCE_MODEL_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_experience_model.cache_clear()
    assert get_experience_model() is None          # no classifier file there
    get_settings.cache_clear()
    get_experience_model.cache_clear()
