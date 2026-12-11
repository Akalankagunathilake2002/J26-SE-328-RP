"""Test the whole document type detector on unseen public documents (TAF task 2).

Runs the detector the service uses (CV structure, certificate model, experience letter model,
meaning) on each page as an uploaded photo would reach it: its OCR text and its image.

  letters   The test split of the hand-labelled internship letters of
            scripts/train_experience_model.py (never used for training), plus every designed
            internship certificate (label C) of the same Roboflow set, which neither model was
            trained on. Repeated photos of one letter are counted once.
  rvl       The RVL-CDIP and RVL-CDIP-N test pages of the certificate dataset (letters, memos,
            forms, invoices, news articles...).

What matters for the scores is the strongest kind of evidence: a certificate or an experience
letter. Real letters and certificates should get it; offer and application letters, project report
pages and office documents should not (a resume should be a CV). "Other" is not a type yet, so the
detector files those documents as a project description or an academic document, which are weaker.

    python -m scripts.evaluate_document_types
"""
import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

from scripts.train_experience_model import DEFAULT_ROOT, _words, DUPLICATE_OVERLAP, letter_rows

STRONG = {"certificate", "experience_letter"}
NAMES = {"E": "experience letters", "C": "internship certificates",
         "O": "offer/application letters", "P": "project report pages"}


def _unique(rows: list[dict]) -> list[dict]:
    kept: list[tuple[dict, set[str]]] = []
    for row in rows:
        words = _words(row["text"])
        if not any(len(words & w) / max(1, len(words | w)) >= DUPLICATE_OVERLAP for _, w in kept):
            kept.append((row, words))
    return [r for r, _ in kept]


def letters(root: Path, seed: int) -> list[dict]:
    test = [r for r in letter_rows(root, seed) if r["split"] == "test"]
    csv.field_size_limit(10 ** 8)
    with (root / "cache" / "mixed_letters_ocr.csv").open(encoding="utf-8", newline="") as f:
        texts = list(csv.DictReader(f))
    with (root / "cache" / "mixed_letters_labels.csv").open(encoding="utf-8", newline="") as f:
        certificates = [{"text": texts[int(r["row"])]["text"], "path": texts[int(r["row"])]["path"],
                         "label": "C"} for r in csv.DictReader(f) if r["label"] == "C"]
    return _unique(test) + _unique(certificates)


def rvl_pages(root: Path) -> list[dict]:
    import hashlib

    csv.field_size_limit(10 ** 8)
    with (root / "cache" / "ocr.csv").open(encoding="utf-8", newline="") as f:
        ocr = {r["key"]: r["value"] for r in csv.DictReader(f)}
    out = []
    with (root / "prepared" / "manifest.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["split"] == "test" and row["source"] in ("rvl-cdip", "rvl-cdip-n"):
                path = root / "prepared" / row["path"]
                key = hashlib.sha1(path.read_bytes()).hexdigest()
                out.append({"path": str(path), "label": row["source_class"], "text": ocr.get(key, "")})
    return out


def _report(title: str, found: dict[str, Counter], wanted) -> tuple[int, int]:
    print(title)
    right = total = 0
    for label, counts in sorted(found.items()):
        ok = sum(n for t, n in counts.items() if wanted(label, t))
        right, total = right + ok, total + sum(counts.values())
        print(f"  {NAMES.get(label, label):<28}{ok:>3}/{sum(counts.values()):<3} right   {dict(counts)}")
    return right, total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    from app.collection.document_type import get_document_type_detector

    detector = get_document_type_detector()
    print(f"Certificate model: {'on' if detector.certificate_model else 'OFF (word rules)'}; "
          f"experience letter model: {'on' if detector.experience_model else 'OFF'}")

    def detect(row):
        return detector.detect(row["text"], Image.open(row["path"])).source_type.value

    found = defaultdict(Counter)
    for row in letters(args.root, args.seed):
        found[row["label"]][detect(row)] += 1
    r1, t1 = _report("\nUnseen internship letters and certificates (E and C should be strong evidence)",
                     found, lambda label, t: (t in STRONG) == (label in ("E", "C")))

    found = defaultdict(Counter)
    for row in rvl_pages(args.root):
        found[row["label"]][detect(row)] += 1
    r2, t2 = _report("\nRVL-CDIP test pages (none should be strong evidence; resumes should be CVs)",
                     found, lambda label, t: t == "cv" if label == "resume" else t not in STRONG)
    print(f"\nAll: {r1 + r2}/{t1 + t2} right ({(r1 + r2) / (t1 + t2):.1%})")


if __name__ == "__main__":
    main()
