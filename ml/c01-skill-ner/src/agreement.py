"""Step 4b (optional): how far two people agree when they label the same ads.

    .venv/bin/python src/agreement.py data/topjobs_test/labelled.json data/topjobs_test/labelled_second.json

A second person labels some of the same tasks (LABELLING.md suggests 20) in their own Label Studio project,
following the same guide, and exports them as JSON. This compares the two exports on the ads both labelled,
the same way the evaluation scores a model: spans trimmed like the service trims them, "exact" = the same
start and end, "partial" = any overlap. Agreement is F1 with either person as the reference (the same both
ways). People rarely agree perfectly on span edges; their agreement is the ceiling to read the lexicon's
and the models' scores against.

Prints the scores and the spans only one person marked, and writes reports/agreement.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.processing.ner_extractor import clean_mention

from common import DATA, REPORTS, write_json
from export_label_studio import text_fingerprint

CharSpan = tuple[int, int]


def read_export(path: Path, fingerprints: dict[str, str]) -> dict[str, tuple[str, set[CharSpan]]]:
    """Ad → (text, labelled spans) for the labelled tasks of one Label Studio JSON export."""
    labelled = {}
    for task in json.loads(path.read_text(encoding="utf-8")):
        data = task["data"]
        if text_fingerprint(data["text"]) != fingerprints.get(data["ad"]):
            raise ValueError(f"{path.name}, {data['ad']}: the labelled text differs from the exported one")
        annotations = [a for a in task.get("annotations", []) if not a.get("was_cancelled")]
        if not annotations:
            continue
        spans = set()
        for result in annotations[-1]["result"]:
            if result.get("type") == "labels":
                mention = clean_mention(data["text"], result["value"]["start"], result["value"]["end"], "SKILL")
                if mention:
                    spans.add((mention.start, mention.end))
        labelled[data["ad"]] = (data["text"], spans)
    return labelled


def agreement(first: dict, second: dict) -> dict:
    overlaps = lambda a, b: a[0] < b[1] and b[0] < a[1]  # noqa: E731
    ads = sorted(set(first) & set(second))
    n_a = n_b = exact = partial_a = partial_b = 0
    only = []
    for ad in ads:
        text, a = first[ad]
        _, b = second[ad]
        n_a, n_b, exact = n_a + len(a), n_b + len(b), exact + len(a & b)
        partial_a += sum(any(overlaps(x, y) for y in b) for x in a)
        partial_b += sum(any(overlaps(y, x) for x in a) for y in b)
        only += [{"ad": ad, "who": "first", "text": text[s:e]} for s, e in sorted(a) if not any(overlaps((s, e), y) for y in b)]
        only += [{"ad": ad, "who": "second", "text": text[s:e]} for s, e in sorted(b) if not any(overlaps((s, e), x) for x in a)]
    f1 = lambda p, r: 2 * p * r / (p + r) if p + r else 0.0  # noqa: E731
    return {
        "ads": len(ads),
        "spans_first": n_a,
        "spans_second": n_b,
        "exact_f1": round(f1(exact / n_b if n_b else 0, exact / n_a if n_a else 0), 4),
        "partial_f1": round(f1(partial_b / n_b if n_b else 0, partial_a / n_a if n_a else 0), 4),
        "marked_by_one_person_only": only,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("first", type=Path, help="the first person's Label Studio JSON export")
    parser.add_argument("second", type=Path, help="the second person's export of some of the same tasks")
    args = parser.parse_args(argv)
    selection = json.loads((DATA / "topjobs_test" / "selection.json").read_text(encoding="utf-8"))
    fingerprints = {a["ad"]: a["text_sha256"] for a in selection["ads"]}
    result = agreement(read_export(args.first, fingerprints), read_export(args.second, fingerprints))
    if not result["ads"]:
        print("error: no ad is labelled in both exports", file=sys.stderr)
        return 1
    print(f"{result['ads']} ads labelled by both: {result['spans_first']} and {result['spans_second']} skill spans")
    print(f"agreement F1: exact {result['exact_f1']:.3f}, partial {result['partial_f1']:.3f}")
    for row in result["marked_by_one_person_only"][:30]:
        print(f"  only {row['who']:<6} {row['ad']}: {row['text']}")
    write_json(REPORTS / "agreement.json", result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
