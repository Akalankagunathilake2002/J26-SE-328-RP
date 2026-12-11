"""Detect what kind of document a student uploaded (TAF task 2).

The type decides how strong the document's evidence is (a certificate file is among the strongest
kinds), so it is never taken from the student: a CV uploaded as "certificate" would otherwise get
the strongest weight. The service detects it from the content:

1. Structure: a document with at least CV_MIN_SECTIONS standard CV sections (skills, experience,
   education, summary, projects, certifications) is a CV.
2. Certificate: the first page is shown to the trained certificate model
   (app/collection/certificate_model.py): it is a certificate only when the page both looks like
   one (SigLIP image model) and reads like one (OCR + MiniLM text model). PDFs (their first
   page) and JPG/PNG photos have a page image; DOCX and TXT files do not and are never
   certificates.
3. Experience letter: the opening of the text is shown to the trained experience letter model
   (app/collection/experience_model.py): a letter from an organisation confirming an internship,
   a job, volunteering or a society role. Offer and application letters are not experience
   letters: they say what a student will do, not what they did.
4. Meaning (zero-shot): otherwise the opening of the document is embedded with the same sentence-
   transformer as the skill index and compared with short descriptions of a project report and
   an academic document; the closer type wins. No training data is needed. A zero-shot
   experience letter description was tried and got only 26 of 42 public letters right, so step 3
   is trained instead. A CV is only recognised by its structure: in testing, a short project
   report was otherwise judged slightly closer to "CV" than to "project report".

Without the certificate model (switched off, or its files missing) step 2 is the old word rules,
kept as the baseline the model was compared with: a short document with standard certificate
wording ("Certificate of Completion", "This is to certify", "awarded to") or with almost no text
and a date is a certificate, and "certificate" is also a meaning description. On public test data
these rules called 246 of 364 other documents certificates (scripts/train_certificate_model.py),
because reports, letters and posters use the same words.

Portfolio evidence comes only from GitHub links, which can be checked; an uploaded work sample is
a project description. Detection says what kind of document it is, not whether it is genuine:
checking certificates with their issuer is future work.
"""
import re
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image

from app.collection.certificate_model import CertificateModel
from app.collection.experience_model import ExperienceModel
from app.extraction.cleaner import clean_text
from app.extraction.sections import split_sections
from app.schemas.evidence import SourceType
from app.schemas.extraction import SectionType
from app.semantic.encoder import Encoder

CV_SECTIONS = {SectionType.SKILLS, SectionType.EXPERIENCE, SectionType.EDUCATION,
               SectionType.SUMMARY, SectionType.PROJECTS, SectionType.CERTIFICATIONS}
CV_MIN_SECTIONS = 2
OPENING_WORDS = 200
# Certificates are one page; reports and transcripts that quote "certified" are longer.
CERTIFICATE_MAX_WORDS = 250
CERTIFICATE_STRONG = re.compile(
    r"\bcertificate of (?:completion|achievement|participation|appreciation|attendance|"
    r"excellence|merit|recognition|accomplishment)\b|\bproof of completion\b|"
    r"\bthis is to certify\b|\bhereby certif(?:y|ies)\b|\bcertif(?:y|ies) that\b|"
    r"\b(?:awarded|presented|issued) to\b|\bcredential (?:id|url)\b|\bcertificate (?:id|no)\b",
    re.IGNORECASE)
CERTIFICATE_WEAK = re.compile(
    r"\bcongratulations\b|\bsuccessfully (?:completed|completing|passed)\b|"
    r"\bhas (?:completed|passed|participated)\b|\bin recognition of\b|\bcertificate\b|"
    r"\bfor (?:participating|participation|completing)\b",
    re.IGNORECASE)
SPARSE_MAX_WORDS = 40
DATE = re.compile(
    r"\b\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|"
    r"dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b|\b\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|"
    r"mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*,?\s+\d{4}\b",
    re.IGNORECASE)

DESCRIPTIONS: dict[SourceType, list[str]] = {
    SourceType.CERTIFICATE: [
        "A certificate stating that a person has successfully completed a course or passed an "
        "exam.",
        "Certificate of completion or professional certification awarded to a named person, "
        "with an issuer and a date.",
    ],
    SourceType.PROJECT_DESCRIPTION: [
        "A project report describing how a software system or business project was designed, "
        "implemented and tested.",
        "Project documentation or internship report explaining the work done, the methods used "
        "and the results.",
        "Final year project report for a degree: abstract, system design, implementation, "
        "testing and conclusion of the system the student built.",
        "A business plan, HR case study, marketing plan or field and farm report written by a "
        "student: the problem, the analysis, the recommendations and the results.",
    ],
    SourceType.ACADEMIC_DOCUMENT: [
        "An academic transcript listing university modules, credits, grades and the GPA.",
        "A course syllabus or module outline describing learning outcomes, topics and "
        "assessments.",
    ],
}


@dataclass(frozen=True)
class DetectedType:
    source_type: SourceType
    confidence: float          # cosine similarity of the chosen type, 1.0 for the CV rule, the
                               # lower of the two certificate model probabilities, or the
                               # experience letter model probability
    method: str                # "structure", "model", "meaning"; without the model "wording" or "layout"


class DocumentTypeDetector:
    def __init__(self, encoder: Encoder, certificate_model: CertificateModel | None = None,
                 experience_model: ExperienceModel | None = None):
        self.encoder = encoder
        self.certificate_model = certificate_model
        self.experience_model = experience_model
        # With the model, meaning only chooses between the other types: a certificate is decided
        # by the model alone.
        self.types = [t for t in DESCRIPTIONS
                      if not (certificate_model and t == SourceType.CERTIFICATE)]
        vectors = encoder.encode([d for t in self.types for d in DESCRIPTIONS[t]])
        self._vectors = vectors
        self._owner = [t for t in self.types for _ in DESCRIPTIONS[t]]

    def detect(self, raw_text: str, page: Image.Image | None = None) -> DetectedType:
        """The type of a document from its text and, for a PDF, an image of its first page."""
        text = clean_text(raw_text)
        cv_sections = {s.type for s in split_sections(text)} & CV_SECTIONS
        if len(cv_sections) >= CV_MIN_SECTIONS:
            return DetectedType(SourceType.CV, 1.0, "structure")
        if self.certificate_model:
            if page is not None:
                check = self.certificate_model.check(page)
                if check.is_certificate:
                    return DetectedType(SourceType.CERTIFICATE, min(check.look, check.read), "model")
        elif _certificate_wording(text):
            return DetectedType(SourceType.CERTIFICATE, 1.0, "wording")
        elif len(text.split()) <= SPARSE_MAX_WORDS and DATE.search(text):
            return DetectedType(SourceType.CERTIFICATE, 1.0, "layout")
        if self.experience_model:
            letter = self.experience_model.check(raw_text)
            if letter.is_letter:
                return DetectedType(SourceType.EXPERIENCE_LETTER, letter.probability, "model")
        opening = " ".join(text.split()[:OPENING_WORDS]) or "empty document"
        scores = self._vectors @ self.encoder.encode([opening])[0]
        best: dict[SourceType, float] = {}
        for owner, score in zip(self._owner, scores):
            best[owner] = max(best.get(owner, -1.0), float(score))
        chosen = max(best, key=best.get)
        return DetectedType(chosen, round(best[chosen], 3), "meaning")


def _certificate_wording(text: str) -> bool:
    if len(text.split()) > CERTIFICATE_MAX_WORDS:
        return False
    return bool(CERTIFICATE_STRONG.search(text)) or len(CERTIFICATE_WEAK.findall(text)) >= 2


@lru_cache
def get_document_type_detector() -> DocumentTypeDetector:
    from app.collection.certificate_model import get_certificate_model
    from app.collection.experience_model import get_experience_model
    from app.semantic.encoder import get_encoder

    return DocumentTypeDetector(get_encoder(), get_certificate_model(), get_experience_model())
