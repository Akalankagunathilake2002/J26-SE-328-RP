"""Decide whether an uploaded document is an experience letter (TAF task 2).

An experience letter is a letter from an organisation confirming what a student did there: an
internship, a job, volunteering or a society role. It is strong evidence for skills used at work
(app/evidence/fusion.py), and many students, IT or not, have one before they have a certificate.

The opening TEXT_WORDS words of the document (its text layer, or OCR for a photo or a scan) are
turned into a vector by the MiniLM sentence-transformer C02 already uses, and a logistic regression
says whether it reads like an experience letter. Trained and tested by
scripts/train_experience_model.py on public data: hand-labelled photos of real internship letters
(Roboflow certificates-zbdhx) against offer and application letters, project report pages,
RVL-CDIP documents and generated look-alikes. On 413 unseen test documents it found 29 of 34
experience letters and called 4 other documents (all offer or application letters) experience
letters; the zero-shot meaning step it replaced got 26 of 42 letters right.

The classifier is only weights (data/experience_probe/text_probe.npz, a few KB): numpy applies them.
"""
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.collection.certificate_model import _Probe
from app.semantic.encoder import Encoder

logger = logging.getLogger(__name__)

TEXT_WORDS = 200          # opening words read, as in scripts/train_experience_model.py
PROBE_FILE = "text_probe.npz"


@dataclass(frozen=True)
class ExperienceCheck:
    is_letter: bool
    probability: float


class ExperienceModel:
    def __init__(self, probe_dir: Path, encoder: Encoder):
        self.probe = _Probe(probe_dir / PROBE_FILE)
        self.encoder = encoder

    def check(self, text: str) -> ExperienceCheck:
        opening = " ".join(text.split()[:TEXT_WORDS]) or "empty page"
        probability = self.probe.probability(self.encoder.encode([opening])[0])
        return ExperienceCheck(probability >= 0.5, round(probability, 3))


@lru_cache
def get_experience_model() -> ExperienceModel | None:
    """The trained model, or None (no experience letters are detected) when switched off or missing."""
    from app.config.settings import get_settings
    from app.semantic.encoder import get_encoder

    settings = get_settings()
    if settings.experience_detector != "model":
        return None
    if not (settings.experience_model_dir / PROBE_FILE).exists():
        logger.warning("Experience letter model %s not found in %s: experience letters will not be "
                       "detected. Run scripts/train_experience_model.py.", PROBE_FILE,
                       settings.experience_model_dir)
        return None
    return ExperienceModel(settings.experience_model_dir, get_encoder())
