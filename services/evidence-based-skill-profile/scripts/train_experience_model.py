"""Train the experience letter detector and test it on unseen public documents (TAF task 2).

An experience letter is a letter from an organisation confirming what a student did there: an
internship, a job, volunteering or a society role. It is strong evidence (app/evidence/fusion.py),
so it must not be confused with letters that prove nothing: an offer letter says a student will
start an internship, not that they did it.

Data (outside the repository, under <root>):
  letters     Roboflow certificates-zbdhx (CC BY 4.0): photos of 500 Indian students' internship
              documents, read with OCR (cache/mixed_letters_ocr.csv) and labelled by hand
              (cache/mixed_letters_labels.csv):
                E  experience letter (positive)
                O  offer, appointment or application letter (negative)
                P  a page of a project report (negative)
                C  a designed internship certificate: left out, the certificate model decides it
              The same letter was often photographed more than once: texts that share at least
              DUPLICATE_OVERLAP of their words form one group, and a group stays in one split.
  documents   The pages of the certificate dataset (prepared/manifest.csv) that are not
              certificates, with their OCR text (cache/ocr.csv) and their split: RVL-CDIP letters,
              memos, forms, invoices..., and generated look-alikes (cover letters, meeting notes,
              award letters, invitations). All negative.

The opening TEXT_WORDS words are embedded with MiniLM (the sentence encoder C02 already uses) and
a logistic regression is trained on them (class weights balanced, strength C chosen on the
validation set, then refit on train + validation). Saved to data/experience_probe/, where
app/collection/experience_model.py reads it.

    python -m scripts.train_experience_model
"""
import argparse
import csv
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from app.config.settings import SERVICE_DIR

DEFAULT_ROOT = SERVICE_DIR.parents[1].parent / "cert-datasets"
OUTPUT_DIR = SERVICE_DIR / "data" / "experience_probe"
TEXT_WORDS = 200
DUPLICATE_OVERLAP = 0.5
C_VALUES = [0.01, 0.03, 0.1, 0.3, 1, 3, 10, 30]
LETTER_SPLIT = (0.6, 0.2)          # train, validation; the rest is test


def _words(text: str) -> set[str]:
    return {w for w in text.lower().split() if len(w) > 3}


def _groups(texts: list[str]) -> list[int]:
    """Group number per text: texts linked through any pair with enough shared words."""
    words = [_words(t) for t in texts]
    parent = list(range(len(texts)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(texts)):
        for j in range(i):
            union = len(words[i] | words[j])
            if union and len(words[i] & words[j]) / union >= DUPLICATE_OVERLAP:
                parent[find(i)] = find(j)
    return [find(i) for i in range(len(texts))]


def letter_rows(root: Path, seed: int) -> list[dict]:
    csv.field_size_limit(10 ** 8)
    with (root / "cache" / "mixed_letters_ocr.csv").open(encoding="utf-8", newline="") as f:
        texts = list(csv.DictReader(f))
    with (root / "cache" / "mixed_letters_labels.csv").open(encoding="utf-8", newline="") as f:
        labels = {int(r["row"]): r["label"] for r in csv.DictReader(f)}
    rows = [{"text": texts[i]["text"], "path": texts[i]["path"], "label": label,
             "source": f"letters/{label}"}
            for i, label in sorted(labels.items()) if label in ("E", "O", "P")]
    for row, group in zip(rows, _groups([r["text"] for r in rows])):
        row["group"] = group
    # Split whole groups, per label, so a letter and its second photo never land on both sides.
    rng = random.Random(seed)
    by_label = defaultdict(list)
    for group in {r["group"]: r["label"] for r in rows}.items():
        by_label[group[1]].append(group[0])
    split_of = {}
    for groups in by_label.values():
        rng.shuffle(groups)
        n = len(groups)
        for k, g in enumerate(groups):
            split_of[g] = ("train" if k < LETTER_SPLIT[0] * n else
                           "val" if k < sum(LETTER_SPLIT) * n else "test")
    for row in rows:
        row["split"] = split_of[row["group"]]
        row["positive"] = row["label"] == "E"
    return rows


def document_rows(root: Path) -> list[dict]:
    csv.field_size_limit(10 ** 8)
    with (root / "cache" / "ocr.csv").open(encoding="utf-8", newline="") as f:
        ocr = {r["key"]: r["value"] for r in csv.DictReader(f)}
    rows = []
    with (root / "prepared" / "manifest.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["label"] == "certificate":
                continue
            key = hashlib.sha1((root / "prepared" / row["path"]).read_bytes()).hexdigest()
            if key in ocr:
                rows.append({"text": ocr[key], "source": row["source"], "split": row["split"],
                             "positive": False})
    return rows


def _opening(text: str) -> str:
    return " ".join(text.split()[:TEXT_WORDS]) or "empty page"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support

    from app.semantic.encoder import get_encoder

    rows = letter_rows(args.root, args.seed) + document_rows(args.root)
    print(f"{'split':<6}{'experience letters':>20}{'other documents':>17}")
    for s in ("train", "val", "test"):
        part = [r for r in rows if r["split"] == s]
        print(f"{s:<6}{sum(r['positive'] for r in part):>20}{sum(not r['positive'] for r in part):>17}")
    letters = [r for r in rows if r["source"].startswith("letters/")]
    print(f"Letters: {len(letters)} labelled photos in {len({r['group'] for r in letters})} distinct documents")

    vectors = get_encoder().encode([_opening(r["text"]) for r in rows])
    gold = np.array([r["positive"] for r in rows])
    split = {s: np.array([r["split"] == s for r in rows]) for s in ("train", "val", "test")}

    def fit(c, mask):
        return LogisticRegression(C=c, max_iter=3000, class_weight="balanced").fit(vectors[mask], gold[mask])
    best = max(C_VALUES, key=lambda c: f1_score(gold[split["val"]], fit(c, split["train"]).predict(vectors[split["val"]])))
    model = fit(best, split["train"] | split["val"])
    t = split["test"]
    predicted = model.predict(vectors)
    p, r, f, _ = precision_recall_fscore_support(gold[t], predicted[t], average="binary", zero_division=0)
    tn, fp, fn, tp = confusion_matrix(gold[t], predicted[t], labels=[False, True]).ravel()
    print(f"\nChosen C: {best} (on the validation set)")
    print(f"Test: experience letter precision {p:.1%}  recall {r:.1%}  F1 {f:.3f}   accuracy {(gold[t] == predicted[t]).mean():.1%}")
    print(f"  experience letters found {tp}, missed {fn}; other documents called experience letters {fp}, correct {tn}")
    by_source = defaultdict(list)
    for row, g, pr in zip(rows, gold, predicted):
        if row["split"] == "test":
            by_source[row["source"]].append(g == pr)
    names = {"letters/E": "experience letters", "letters/O": "offer/application letters",
             "letters/P": "project report pages"}
    for source, hits in sorted(by_source.items()):
        print(f"    {names.get(source, source):<34}{sum(hits):>4}/{len(hits):<4} correct ({np.mean(hits):.0%})")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    np.savez(OUTPUT_DIR / "text_probe.npz", coef=model.coef_, intercept=model.intercept_)
    counts = Counter((r["split"], bool(r["positive"])) for r in rows)
    (OUTPUT_DIR / "info.json").write_text(json.dumps({
        "text_model": "sentence-transformers/all-MiniLM-L6-v2 (C02 encoder)", "C": best,
        "text_words": TEXT_WORDS,
        "pages": {s: {"experience_letters": counts[(s, True)], "other": counts[(s, False)]}
                  for s in ("train", "val", "test")},
        "test": {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4),
                 "accuracy": round(float((gold[t] == predicted[t]).mean()), 4),
                 "false_letters": int(fp), "missed": int(fn)}}, indent=2), encoding="utf-8")
    print(f"\nSaved the classifier to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
