"""Train the certificate detector ("Look + Read") and compare it with the current word rules.

Reads the dataset built by scripts/prepare_certificate_dataset.py (manifest.csv: path, label,
source, split). Each page is looked at and read:

Look   SigLIP, Google's pretrained image-text model, turns the page image into a vector.
Read   RapidOCR reads the page's text; MiniLM, the sentence encoder C02 already uses, turns the
       opening of the text into a vector. GLiNER, which C02 also uses, finds the four parts every
       certificate has: a person, an issuer (organisation), a date, and an achievement word
       (completed, awarded, certify...).

A small logistic regression ("linear probe") is trained on each vector, with its strength C chosen
on the validation pages, so the test pages stay unseen until the final scores. Both models train
on generated pages on both sides (generated certificates and generated hard look-alikes), so
"drawn by the script" cannot itself mean "certificate" or "not a certificate": the model has to
learn what the page shows. The test look-alikes use other issuers and are never trained on.

Detectors compared on the same test pages:
  0. the current word rules (app/collection/document_type.py), on the OCR text: the baseline
  1. zero-shot SigLIP (no training)          2. image model (Look)
  3. text model (Read)                       4. Look + Read: both must say certificate
  5. Look + Read + four parts                6. zero-shot Look + Read + four parts
For each: precision, recall and F1 of the certificate class, and the accuracy per source.

Embeddings, OCR text and GLiNER parts are cached under <root>/cache by file content, so a rebuilt
dataset only processes changed pages. The two classifiers are saved to data/certificate_probes/,
where the service reads them (app/collection/certificate_model.py).

    python -m scripts.train_certificate_model
    python -m scripts.train_certificate_model --workers 6 --no-word-rules
"""
import argparse
import csv
import hashlib
import json
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from app.config.settings import SERVICE_DIR

DEFAULT_ROOT = SERVICE_DIR.parents[1].parent / "cert-datasets"
IMAGE_MODEL = "google/siglip-base-patch16-224"
# The service reads the two classifiers from here (app/collection/certificate_model.py). They are
# only weights, a few KB, and are committed: the Docker build cannot retrain them (no datasets).
OUTPUT_DIR = SERVICE_DIR / "data" / "certificate_probes"
CERTIFICATE = "certificate"
IMAGE_EXCLUDE: set[str] = set()       # sources the image model does not train on
TEXT_WORDS = 200
PROMPTS = {
    True: ["a certificate of completion awarded to a person",
           "a certificate of achievement with a border, a seal and signatures",
           "a diploma or course certificate"],
    False: ["a scanned business letter", "a page of a report or a scientific paper",
            "a form, an invoice or a memo", "a resume or a page of text"],
}
C_VALUES = [0.01, 0.03, 0.1, 0.3, 1, 3, 10]
ACHIEVEMENT = re.compile(r"\b(?:complet\w*|achiev\w*|certif\w*|award\w*|passed|graduat\w*|diploma|"
                         r"accomplish\w*|excellence|merit|recogni\w*|qualif\w*)\b", re.I)
DATE = re.compile(r"\b(?:19|20)\d{2}\b")


# ---------- data and caches ----------

def _load(root: Path) -> list[dict]:
    with (root / "prepared" / "manifest.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row["key"] = hashlib.sha1((root / "prepared" / row["path"]).read_bytes()).hexdigest()
    return rows


def _cached_vectors(name: str, root: Path, rows: list[dict], compute) -> np.ndarray:
    """Vectors per page, computed only for pages (by content) not in the cache yet."""
    cache = root / "cache" / f"{name}.npz"
    known = {}
    if cache.exists():
        saved = np.load(cache)
        known = dict(zip(saved["keys"], saved["vectors"]))
    missing = [r for r in rows if r["key"] not in known]
    if missing:
        for row, vector in zip(missing, compute(missing)):
            known[row["key"]] = vector
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.savez(cache, keys=np.array(list(known)), vectors=np.stack(list(known.values())))
    else:
        print(f"  {name}: all {len(rows)} pages cached")
    return np.stack([known[r["key"]] for r in rows])


SAVE_EVERY = 200


def _in_steps(name: str, root: Path, rows: list[dict], compute) -> dict[str, str]:
    """Like _cached_table, but saves after every SAVE_EVERY pages, so a stopped run resumes."""
    for start in range(0, len(rows), SAVE_EVERY):
        _cached_table(name, root, rows[start:start + SAVE_EVERY], compute)
    return _cached_table(name, root, rows, compute)


def _cached_table(name: str, root: Path, rows: list[dict], compute) -> dict[str, str]:
    """One text value per page (OCR text, parts), cached by content like the vectors."""
    cache = root / "cache" / f"{name}.csv"
    known = {}
    if cache.exists():
        with cache.open(encoding="utf-8", newline="") as f:
            known = {r["key"]: r["value"] for r in csv.DictReader(f)}
    missing = [r for r in rows if r["key"] not in known]
    if missing:
        known.update(zip((r["key"] for r in missing), compute(missing)))
        cache.parent.mkdir(parents=True, exist_ok=True)
        with cache.open("w", encoding="utf-8", newline="") as f:
            out = csv.DictWriter(f, fieldnames=["key", "value"])
            out.writeheader()
            out.writerows({"key": k, "value": v} for k, v in known.items())
    return {r["key"]: known[r["key"]] for r in rows}


# ---------- Look: SigLIP ----------

def _features(output):
    """transformers returns a tensor or, in newer versions, an output object."""
    return output if hasattr(output, "norm") else output.pooler_output


def image_vectors(root: Path, rows: list[dict]) -> np.ndarray:
    def compute(missing):
        import torch
        from PIL import Image
        from transformers import AutoModel, AutoProcessor

        processor = AutoProcessor.from_pretrained(IMAGE_MODEL)
        model = AutoModel.from_pretrained(IMAGE_MODEL).eval()
        out = []
        with torch.no_grad():
            for start in range(0, len(missing), 16):
                images = [Image.open(root / "prepared" / r["path"]).convert("RGB") for r in missing[start:start + 16]]
                features = _features(model.get_image_features(**processor(images=images, return_tensors="pt")))
                out.extend(torch.nn.functional.normalize(features, dim=-1).numpy())
                print(f"\r  image vectors {min(start + 16, len(missing))}/{len(missing)}", end="", flush=True)
        print()
        return out
    return _cached_vectors("siglip", root, rows, compute)


def prompt_vectors() -> dict[bool, np.ndarray]:
    import torch
    from transformers import AutoModel, AutoProcessor

    processor = AutoProcessor.from_pretrained(IMAGE_MODEL)
    model = AutoModel.from_pretrained(IMAGE_MODEL).eval()
    with torch.no_grad():
        return {label: torch.nn.functional.normalize(_features(model.get_text_features(
            **processor(text=texts, padding="max_length", return_tensors="pt"))), dim=-1).numpy()
            for label, texts in PROMPTS.items()}


# ---------- Read: OCR, MiniLM, GLiNER ----------

_OCR = None


def _ocr_page(path: str) -> str:
    global _OCR
    if _OCR is None:
        from rapidocr import RapidOCR
        _OCR = RapidOCR()
    return "\n".join(_OCR(path).txts or ())


def ocr_texts(root: Path, rows: list[dict], workers: int) -> dict[str, str]:
    def compute(missing):
        paths = [str(root / "prepared" / r["path"]) for r in missing]
        out = []
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for i, text in enumerate(pool.map(_ocr_page, paths, chunksize=4), 1):
                out.append(text)
                print(f"\r  OCR {i}/{len(paths)} pages", end="", flush=True)
        print()
        return out
    return _in_steps("ocr", root, rows, compute)


def _opening(text: str) -> str:
    return " ".join(text.split()[:TEXT_WORDS]) or "empty page"


def text_vectors(root: Path, rows: list[dict], texts: dict[str, str]) -> np.ndarray:
    def compute(missing):
        from app.semantic.encoder import get_encoder

        return list(get_encoder().encode([_opening(texts[r["key"]]) for r in missing]))
    return _cached_vectors("minilm", root, rows, compute)


def four_parts(root: Path, rows: list[dict], texts: dict[str, str]) -> np.ndarray:
    """True where the page has a person, an issuer, a date and an achievement word."""
    def compute(missing):
        from gliner import GLiNER

        from app.config.settings import get_settings

        model = GLiNER.from_pretrained(get_settings().gliner_model)
        out = []
        for i, row in enumerate(missing, 1):
            text = " ".join(texts[row["key"]].split()[:300])
            found = {e["label"] for e in model.predict_entities(text, ["person", "organization", "date"], threshold=0.4)}
            if DATE.search(text):
                found.add("date")
            if ACHIEVEMENT.search(text):
                found.add("achievement")
            out.append(" ".join(sorted(found)))
            print(f"\r  four parts {i}/{len(missing)} pages", end="", flush=True)
        print()
        return out
    parts = _in_steps("parts", root, rows, compute)
    return np.array([{"person", "organization", "date", "achievement"} <= set(parts[r["key"]].split()) for r in rows])


# ---------- training and reports ----------

def train_probe(vectors, gold, split, use):
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import f1_score

    train = split["train"] & use
    def fit(c, mask):
        return LogisticRegression(C=c, max_iter=3000, class_weight="balanced").fit(vectors[mask], gold[mask])
    best = max(C_VALUES, key=lambda c: f1_score(gold[split["val"]], fit(c, train).predict(vectors[split["val"]])))
    return fit(best, (split["train"] | split["val"]) & use), best


def report(name, rows, gold, predicted) -> dict:
    from sklearn.metrics import confusion_matrix, precision_recall_fscore_support

    p, r, f, _ = precision_recall_fscore_support(gold, predicted, average="binary", zero_division=0)
    tn, fp, fn, tp = confusion_matrix(gold, predicted, labels=[False, True]).ravel()
    print(f"\n{name}\n  certificate precision {p:.1%}  recall {r:.1%}  F1 {f:.3f}   accuracy {(gold == predicted).mean():.1%}")
    print(f"  certificates found {tp}, missed {fn}; other pages called certificates {fp}, correct {tn}")
    by_source = defaultdict(list)
    for row, g, pr in zip(rows, gold, predicted):
        by_source[row["source"]].append(g == pr)
    for source, hits in sorted(by_source.items()):
        print(f"    {source:<34}{sum(hits):>4}/{len(hits):<4} correct ({np.mean(hits):.0%})")
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4),
            "accuracy": round(float((gold == predicted).mean()), 4), "false_certificates": int(fp), "missed": int(fn)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--workers", type=int, default=4, help="parallel OCR processes")
    parser.add_argument("--no-word-rules", action="store_true", help="skip the word-rule baseline")
    args = parser.parse_args()

    rows = _load(args.root)
    gold = np.array([r["label"] == CERTIFICATE for r in rows])
    split = {s: np.array([r["split"] == s for r in rows]) for s in ("train", "val", "test")}
    for s, mask in split.items():
        print(f"{s:<5} {mask.sum():>5} pages, {gold[mask].sum():>4} certificates")

    print("\nLook")
    images = image_vectors(args.root, rows)
    print("Read")
    texts = ocr_texts(args.root, rows, args.workers)
    text_vecs = text_vectors(args.root, rows, texts)
    evaluated = split["val"] | split["test"]
    parts = np.zeros(len(rows), bool)
    parts[evaluated] = four_parts(args.root, [r for r, m in zip(rows, evaluated) if m], texts)

    image_use = np.array([r["source"] not in IMAGE_EXCLUDE for r in rows])
    image_probe, image_c = train_probe(images, gold, split, image_use)
    text_probe, text_c = train_probe(text_vecs, gold, split, np.ones(len(rows), bool))
    print(f"\nChosen C: image {image_c}, text {text_c} (on the validation pages)")

    prompts = prompt_vectors()
    zero_shot = (images @ prompts[True].T).max(axis=1) > (images @ prompts[False].T).max(axis=1)
    look, read = image_probe.predict(images), text_probe.predict(text_vecs)

    t = split["test"]
    test_rows = [r for r, m in zip(rows, t) if m]
    results = {}
    if not args.no_word_rules:
        from app.collection.document_type import DocumentTypeDetector
        from app.schemas.evidence import SourceType
        from app.semantic.encoder import get_encoder

        detector = DocumentTypeDetector(get_encoder())     # no certificate model: the word rules
        words = np.array([detector.detect(texts[r["key"]]).source_type == SourceType.CERTIFICATE for r in test_rows])
        results["word_rules"] = report("0. Current word rules (baseline)", test_rows, gold[t], words)
    results["zero_shot"] = report("1. Zero-shot SigLIP", test_rows, gold[t], zero_shot[t])
    results["look"] = report("2. Look: image model", test_rows, gold[t], look[t])
    results["read"] = report("3. Read: text model", test_rows, gold[t], read[t])
    results["look_read"] = report("4. Look + Read", test_rows, gold[t], (look & read)[t])
    results["look_read_parts"] = report("5. Look + Read + four parts", test_rows, gold[t], (look & read & parts)[t])
    results["zero_shot_read_parts"] = report("6. Zero-shot Look + Read + four parts", test_rows, gold[t],
                                             (zero_shot & read & parts)[t])

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    np.savez(OUTPUT_DIR / "image_probe.npz", coef=image_probe.coef_, intercept=image_probe.intercept_)
    np.savez(OUTPUT_DIR / "text_probe.npz", coef=text_probe.coef_, intercept=text_probe.intercept_)
    (OUTPUT_DIR / "info.json").write_text(json.dumps(
        {"image_model": IMAGE_MODEL, "image_C": image_c, "text_C": text_c, "text_words": TEXT_WORDS,
         "pages": {s: int(m.sum()) for s, m in split.items()}, "results": results}, indent=2), encoding="utf-8")
    print(f"\nSaved the classifiers to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
