"""Build the public dataset for certificate detection (certificate vs not certificate).

The word rules in app/collection/document_type.py call any short document that says "certified
by" or "issued to" a certificate. This script builds the data to train and test a classifier that
learns what a certificate looks like instead. Everything comes from public sources, plus generated
pages; nothing is a student's own document.

Certificates
    roboflow/<name>/      Roboflow Universe certificate sets, downloaded by hand (free account,
                          "COCO JSON", "Download zip to computer") and unzipped one folder each
                          under <root>/raw/roboflow/. The licence is read from the export's README.
    agents-course         Hugging Face agents-course/certificates (Apache 2.0). One design, so
                          at most --hf-certificates are taken and they are used for training only.
    generated-certificate Certificates drawn by this script with course names from the C02 skill
                          dictionary (built from ESCO and O*NET). Training only.
Not certificates
    rvl-cdip              RVL-CDIP, the standard document classification benchmark (16 types:
                          letter, memo, form, resume, report, invoice...): --per-class pages of
                          each type from jordyvl/rvl_cdip_100_examples_per_class (180 MB), a
                          sample of the 40 GB original. Scanned 1990s business documents.
    rvl-cdip-n            RVL-CDIP-N (CC BY 3.0, 545 MB): 1,002 modern born-digital documents
                          in 12 of the same types, collected to test classifiers on documents
                          newer than RVL-CDIP (Larson et al., 2022). Leave out with --no-rvl-n.
    generated-lookalike   Pages drawn by this script that use certificate words but are not
                          certificates (meeting notes, letters, policies, emails). These are the
                          documents the word rules get wrong.
    generated-hard-lookalike  Pages drawn by this script that are laid out like certificates
                          (border, centred lines, a person's name, a date) but are not: award
                          letters, event posters, invitations, report cover pages and student
                          ID cards. Test only, never trained on: they show where the detector
                          could still be fooled.
    generated-hard-lookalike-train  The same five kinds with other issuers and another random
                          stream (--hard-train), split 70/15/15 like the public pages, so the
                          model learns what these documents look like.

Every page is turned to greyscale and its longest side made at most --size pixels, so the model
cannot learn "colour means certificate" (RVL-CDIP is grey, certificates are colour). Duplicates
are dropped: identical pages, the augmented copies a Roboflow export makes of one upload, and the
same certificate uploaded to more than one Roboflow set (the public sets share many images).

Split: 70% train, 15% validation, 15% test, drawn per label. Roboflow certificates that share one
design (the same template with another name on it) form one group, and a group goes wholly to one
split, so the test shows how the model does on certificate designs it never saw. Sources named with
--holdout go wholly to the test set. Single-design and generated certificates are kept for training
only; the hard look-alikes for testing only.

Writes <root>/prepared/images/..., <root>/prepared/manifest.csv and <root>/prepared/sources.csv.
The root is outside the repository: datasets are never committed.

    python -m scripts.prepare_certificate_dataset
    python -m scripts.prepare_certificate_dataset --holdout roboflow/mit_certificates roboflow/caltech_certificates
    python -m scripts.prepare_certificate_dataset --no-download      (only Roboflow and generated pages)
"""
import argparse
import csv
import hashlib
import io
import random
import re
import textwrap
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.config.settings import SERVICE_DIR

DEFAULT_ROOT = SERVICE_DIR.parents[1].parent / "cert-datasets"
SKILLS_FILE = SERVICE_DIR / "data" / "dictionary" / "clean_skills.csv"
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
CERTIFICATE, OTHER = "certificate", "not_certificate"

HF_CERTIFICATES = "agents-course/certificates"
RVL_CDIP = "jordyvl/rvl_cdip_100_examples_per_class"
RVL_CDIP_N = "jordyvl/RVL-CDIP-N"
# Class names in label order, from each dataset card (the parquet files hold only the numbers).
CLASSES = {
    RVL_CDIP: ["letter", "form", "email", "handwritten", "advertisement", "scientific report",
               "scientific publication", "specification", "file folder", "news article", "budget",
               "invoice", "presentation", "questionnaire", "resume", "memo"],
    RVL_CDIP_N: ["budget", "email", "form", "handwritten", "invoice", "letter", "memo",
                 "news article", "questionnaire", "resume", "scientific publication",
                 "specification"],
}
# Public sets with no licence on their dataset card are left out on purpose.
SKIPPED = {"mcp-course/certificates": "no licence", "Ayushman2006/certificate_type_1": "no licence"}
# Roboflow folders under raw/roboflow/ that are not used, and why.
SKIPPED_ROBOFLOW = {
    "mixed_internship_letters": "certificates-zbdhx mixes internship and offer letters with "
                                "certificates, so labelling it all 'certificate' would be wrong",
}
# Two Roboflow images are compared on a 32 x 32 greyscale copy (correlation of the pixels).
# Checked by eye on these sets: at 0.99 and above they are the same certificate; from 0.90 they
# are the same design with another name or date on it.
SAME_IMAGE, SAME_DESIGN = 0.99, 0.90
TRAIN_ONLY = {"agents-course", "generated-certificate"}
TEST_ONLY = {"generated-hard-lookalike"}
HARD_KINDS = ["award letter", "event poster", "invitation", "report cover", "student ID card"]

FONTS = ["georgia.ttf", "times.ttf", "cambria.ttc", "BOOKOS.TTF", "arial.ttf", "calibri.ttf",
         "DejaVuSerif.ttf", "DejaVuSans.ttf"]
FIRST = ["Nimal", "Kavindi", "Tharushi", "Ashan", "Dilini", "Kasun", "Sanduni", "Ravindu", "Amaya",
         "Ishara", "Maya", "Daniel", "Priya", "Omar", "Elena", "Lucas", "Aisha", "Chen", "Sofia"]
LAST = ["Perera", "Fernando", "Silva", "Jayasinghe", "Wickramasinghe", "Bandara", "Herath", "Khan",
        "Garcia", "Nguyen", "Smith", "Rossi", "Mendis", "Rajapaksa", "Kumar", "Dissanayake"]
ISSUERS = ["Northfield Institute of Technology", "Open Learning Academy", "Coastline University",
           "Bright Path Training Centre", "National Skills Council", "TechBridge Online",
           "Lakeside College", "Global Data School"]
# The hard look-alikes get issuers of their own: shared names would let a model learn "this
# issuer means certificate" from the generated certificates instead of what the page says.
HARD_ISSUERS = ["Riverside State University", "Hillcrest Engineering Faculty", "Summit Business School",
                "Greenwood Polytechnic", "Harbour City Tech Society", "Eastvale Students' Union"]
# Issuers of the hard look-alikes the model trains on: none is shared with the test ones above.
HARD_TRAIN_ISSUERS = ["Westbrook University", "Kingsport Institute of Science", "Maplewood School of Design",
                      "Ridgeview Community College", "Orchard Valley Computing Club", "Pinecrest Faculty of Arts"]
TITLES = ["Certificate of Completion", "Certificate of Achievement", "Certificate of Participation",
          "Certificate of Excellence", "Proof of Completion", "Certificate of Merit"]
LOOKALIKES = [
    "Lab meeting notes\n\nAttendees: {n1}, {n2}\n\nThe {c} dataset was certified by the supervisor "
    "and issued to the team on {d}. Next steps: clean the data, finish the {c} chapter and send "
    "the draft for review. The supervisor asked for a certificate of ethics approval before the "
    "survey starts.",
    "Dear Hiring Manager,\n\nI am applying for the internship in {c}. I have completed my second "
    "year and I hold a certificate in {c2}. In recognition of my results I was awarded a "
    "scholarship. I would welcome the chance to discuss my application.\n\nYours sincerely,\n{n1}",
    "Equipment policy\n\nAll lifting equipment must be certified by an approved inspector every "
    "twelve months. A certificate of inspection is issued to the site manager, who keeps it on "
    "file. Equipment without a valid certificate must not be used. Contact {n1} for questions.",
    "From: {n1}\nTo: {n2}\nSubject: Vendor documents\n\nHi, the vendor has issued to us the "
    "warranty and the certificate of conformity for the new servers. Congratulations on closing "
    "the {c} project on {d}. Please file both documents.\n\nThanks",
    "Project report: {c}\n\n1. Introduction\nThis report describes the {c} system built by the "
    "team. The design was certified by the module leader. 2. Method\nWe collected data, trained "
    "a model for {c2} and tested it. Successfully completed tasks are listed in section 4.",
    "Minutes of the student society meeting, {d}\n\nThe treasurer reported that certificates of "
    "participation will be awarded to volunteers. {n1} has completed the event plan. The "
    "president thanked {n2} for participating. The next meeting is in two weeks.",
    "Invoice No. {id}\n\nBilled to: {n1}\nDescription: exam voucher for {c}, certificate fee\n"
    "Amount due: 45.00 USD\nDate: {d}\nPayment is due within 30 days. This invoice is issued to the "
    "named customer only.",
]


FILLER = [
    "The team reviewed progress on {c} and agreed the remaining tasks. {n1} will update the plan "
    "and share it before the next review on {d}.",
    "Budget and timeline remain unchanged. Any changes to the scope of the {c} work must be "
    "approved in writing by the project lead before they are started.",
    "Please read the attached documents before the meeting. Questions about {c2} can be sent to "
    "{n2}, who will collect them and reply to everyone.",
    "Section {id}: requirements. The system shall store records securely, keep an audit log and "
    "allow staff to export reports in common formats.",
    "Results so far are encouraging, but more data is needed. The next phase will repeat the "
    "{c2} tests with a larger group and compare the outcomes.",
]


def _font(size: int, rng: random.Random):
    for name in rng.sample(FONTS, len(FONTS)):
        for folder in ("C:/Windows/Fonts", "/usr/share/fonts/truetype/dejavu", ""):
            try:
                return ImageFont.truetype(str(Path(folder) / name) if folder else name, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _title(name: str) -> str:
    """"advise on tax planning" -> "Advise on Tax Planning"; "SQL" and "Node.js" stay as written."""
    small = {"and", "or", "of", "on", "in", "for", "to", "the", "a", "with"}
    words = name.split()
    return " ".join(w if (w.lower() in small and i) or not w.islower() else w.capitalize()
                    for i, w in enumerate(words))


def _course_names() -> list[str]:
    with SKILLS_FILE.open(encoding="utf-8", newline="") as f:
        names = [_title(r["name"]) for r in csv.DictReader(f) if 2 <= len(r["name"].split()) <= 5]
    return names or ["Data Analysis", "Project Management"]


def _context(rng: random.Random, courses: list[str]) -> dict[str, str]:
    day = date(2021, 1, 1) + timedelta(days=rng.randrange(1800))
    return {"n1": f"{rng.choice(FIRST)} {rng.choice(LAST)}", "n2": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            "c": rng.choice(courses), "c2": rng.choice(courses), "d": day.strftime(rng.choice(["%d %B %Y", "%m-%d-%Y", "%B %d, %Y"])),
            "id": "".join(rng.choices("ABCDEFGHJKMNPQRSTUVWXYZ23456789", k=10))}


def _centred(draw, y, text, font, width):
    left, _, right, bottom = draw.textbbox((0, 0), text, font=font)
    draw.text(((width - (right - left)) / 2, y), text, fill=0, font=font)
    return y + bottom + 18


def generated_certificate(rng: random.Random, courses: list[str]) -> Image.Image:
    w, h = (1400, 1000) if rng.random() < 0.8 else (1000, 1400)
    img = Image.new("L", (w, h), rng.randint(235, 255))
    draw = ImageDraw.Draw(img)
    for i in range(rng.randint(1, 3)):                       # border lines
        m = 30 + i * 18
        draw.rectangle([m, m, w - m, h - m], outline=rng.randint(40, 140), width=rng.randint(2, 8))
    ctx = _context(rng, courses)
    y = h * rng.uniform(0.12, 0.2)
    y = _centred(draw, y, rng.choice(ISSUERS), _font(30, rng), w)
    y = _centred(draw, y + 20, rng.choice(TITLES).upper() if rng.random() < 0.5 else rng.choice(TITLES), _font(rng.randint(52, 72), rng), w)
    y = _centred(draw, y + 10, rng.choice(["This is to certify that", "This certificate is presented to", "Awarded to", "Congratulations"]), _font(28, rng), w)
    y = _centred(draw, y + 10, ctx["n1"], _font(rng.randint(56, 80), rng), w)
    y = _centred(draw, y + 10, rng.choice(["has successfully completed", "for completing the course", "for successfully passing"]), _font(28, rng), w)
    y = _centred(draw, y, ctx["c"], _font(40, rng), w)
    if rng.random() < 0.5:                                    # a seal
        cx, cy, r = rng.choice([w * 0.18, w * 0.82]), h * 0.8, rng.randint(50, 80)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=60, width=5)
        draw.ellipse([cx - r + 12, cy - r + 12, cx + r - 12, cy + r - 12], outline=90, width=2)
    small = _font(22, rng)
    draw.line([w * 0.55, h * 0.82, w * 0.8, h * 0.82], fill=40, width=2)
    draw.text((w * 0.55, h * 0.83), "Director", fill=0, font=small)
    draw.text((w * 0.1, h - 90), f"Date: {ctx['d']}    Credential ID: {ctx['id']}", fill=0, font=small)
    return img


def _border(draw, w, h, rng):
    for i in range(rng.randint(1, 2)):
        m = 30 + i * 18
        draw.rectangle([m, m, w - m, h - m], outline=rng.randint(40, 140), width=rng.randint(2, 6))


def generated_hard_lookalike(kind: str, rng: random.Random, courses: list[str],
                             issuers: list[str] = HARD_ISSUERS) -> Image.Image:
    """A page laid out like a certificate that is not one."""
    ctx, issuer = _context(rng, courses), rng.choice(issuers)
    if kind == "student ID card":
        w, h = 1000, 630
        img = Image.new("L", (w, h), rng.randint(225, 250))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, w, 110], fill=rng.randint(60, 120))
        draw.text((40, 35), issuer, fill=255, font=_font(36, rng))
        draw.rectangle([50, 160, 300, 460], outline=60, width=4)          # photo box
        y = 170
        for line, size in [("STUDENT IDENTITY CARD", 34), (ctx["n1"], 44), (f"Student ID: {ctx['id']}", 28),
                           (f"Programme: BSc in {ctx['c']}", 26), (f"Valid until: {ctx['d']}", 26)]:
            draw.text((350, y), line, fill=0, font=_font(size, rng))
            y += size + 30
        draw.rectangle([350, 520, 900, 580], fill=0)                        # barcode strip
        return img
    landscape = kind == "event poster" and rng.random() < 0.5
    w, h = (1400, 1000) if landscape else (1000, 1400)
    img = Image.new("L", (w, h), rng.randint(235, 255))
    draw = ImageDraw.Draw(img)
    if kind != "award letter":
        _border(draw, w, h, rng)
    if kind == "award letter":
        draw.ellipse([80, 70, 180, 170], outline=60, width=5)               # letterhead logo
        draw.text((210, 95), issuer, fill=0, font=_font(36, rng))
        draw.line([80, 200, w - 80, 200], fill=60, width=3)
        body = (f"{ctx['d']}\n\nDear {ctx['n1']},\n\nWe are pleased to inform you that you have been "
                f"selected for the {rng.choice(['Dean', 'Excellence', 'Merit'])} Award for your work in "
                f"{ctx['c']}. The award will be presented at the annual ceremony. Your certificate "
                f"will be issued to you on the day.\n\nCongratulations on this achievement.\n\n"
                f"Yours sincerely,\n\n\n{ctx['n2']}\nHead of Department")
        y = 250
        for para in body.split("\n"):
            for line in textwrap.wrap(para, 62) or [""]:
                draw.text((90, y), line, fill=0, font=_font(26, rng))
                y += 40
        draw.line([90, y - 110, 400, y - 110], fill=40, width=2)            # signature line
        return img
    lines = {
        "event poster": [(issuer, 30), (rng.choice(["HACKATHON", "TECH SUMMIT", "CAREER FAIR", "CODE SPRINT"])
                         + f" {ctx['d'][-4:]}", 84), (f"Theme: {ctx['c']}", 38), (f"Date: {ctx['d']}", 32),
                         ("Venue: Main Auditorium, 9.00 am", 32), ("Register now - certificates for all participants", 28),
                         (f"Contact: {ctx['n1']}", 26)],
        "invitation": [(issuer, 30), ("You are cordially invited to the", 32),
                       (rng.choice(["Graduation Ceremony", "Annual Awards Night", "Convocation"]), 66),
                       (f"honouring the achievements of {ctx['n1']}", 30), (f"on {ctx['d']}", 32),
                       ("at the Main Hall, 4.00 pm", 30), ("RSVP by email", 26)],
        "report cover": [(issuer, 34), ("FINAL YEAR PROJECT REPORT", 52), (ctx["c"], 44), ("Submitted by", 28),
                         (ctx["n1"], 48), (f"Student ID: {ctx['id']}", 26),
                         ("in partial fulfilment of the requirements for the degree of", 26),
                         ("Bachelor of Science (Honours)", 30), (ctx["d"], 28)],
    }[kind]
    y = h * rng.uniform(0.1, 0.18)
    for text, size in lines:
        y = _centred(draw, y + 20, text, _font(size, rng), w)
    if rng.random() < 0.5:                                                  # a logo or seal
        cx, cy, r = w / 2, h * 0.85, rng.randint(45, 70)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=60, width=5)
    return img


def generated_lookalike(rng: random.Random, courses: list[str]) -> Image.Image:
    w, h = 1000, 1400
    img = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(img)
    ctx = _context(rng, courses)
    text = rng.choice(LOOKALIKES).format(**ctx)
    # Real documents fill the page; without this, "mostly empty" alone would give them away.
    text += "".join("\n" + rng.choice(FILLER).format(**_context(rng, courses))
                    for _ in range(rng.randint(2, 6)))
    title_font, body_font = _font(34, rng), _font(rng.randint(22, 26), rng)
    y = 90
    for i, para in enumerate(text.split("\n")):
        lines = textwrap.wrap(para, 70) or [""]
        for line in lines:
            draw.text((90, y), line, fill=0, font=title_font if i == 0 else body_font)
            y += 48 if i == 0 else 36
        y += 10
    return img


def _roboflow_original(path: Path) -> str:
    """Roboflow names every copy of one upload "<original>_<ext>.rf.<hash>.<ext>"."""
    return re.split(r"_(?:jpe?g|png|webp|bmp)\.rf\.", path.name, flags=re.I)[0].lower()


def _signature(img: Image.Image):
    """A 32 x 32 greyscale copy, centred and scaled to length 1, for comparing two images."""
    import numpy as np

    v = np.asarray(img.convert("L").resize((32, 32), Image.BILINEAR), dtype=np.float32).ravel()
    v -= v.mean()
    return v / (np.linalg.norm(v) + 1e-6)


class Writer:
    def __init__(self, out: Path, size: int):
        self.out, self.size = out, size
        self.rows: list[dict] = []
        self.seen: set[str] = set()
        self.duplicates = Counter()
        self.signatures: dict[int, object] = {}       # row number -> signature (Roboflow images)

    def add(self, img: Image.Image, label: str, source: str, source_class: str = "",
            key: str | None = None, compare: bool = False) -> None:
        """Save one page; a page whose key (default: its pixels) was seen before is skipped.

        With compare, the page is also skipped when it is the same image as an earlier compared
        page (another Roboflow set holding the same upload)."""
        img = img.convert("L")
        img.thumbnail((self.size, self.size))
        key = key or hashlib.sha1(img.tobytes()).hexdigest()
        if key in self.seen:
            self.duplicates[source] += 1
            return
        signature = None
        if compare:
            signature = _signature(img)
            if any(float(signature @ other) >= SAME_IMAGE for other in self.signatures.values()):
                self.duplicates[source] += 1
                return
        self.seen.add(key)
        if signature is not None:
            self.signatures[len(self.rows)] = signature
        name = re.sub(r"[^a-z0-9]+", "-", source.lower()).strip("-")
        rel = Path("images") / name / f"{len(self.rows):06d}.png"
        (self.out / rel).parent.mkdir(parents=True, exist_ok=True)
        img.save(self.out / rel)
        self.rows.append({"path": rel.as_posix(), "label": label, "source": source,
                          "source_class": source_class, "group": str(len(self.rows))})

    def group_designs(self) -> None:
        """Give compared pages of one design the same group (linked through any pair >= SAME_DESIGN)."""
        import numpy as np

        if not self.signatures:
            return
        index = list(self.signatures)
        similar = np.stack([self.signatures[i] for i in index])
        similar = similar @ similar.T
        parent = list(range(len(index)))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for a, b in zip(*np.nonzero(np.triu(similar >= SAME_DESIGN, 1))):
            parent[find(int(a))] = find(int(b))
        for n, row in enumerate(index):
            self.rows[row]["group"] = f"design-{index[find(n)]}"


def _roboflow_licence(folder: Path) -> str:
    for readme in folder.rglob("README*.txt"):
        match = re.search(r"licen[cs]e:\s*(.+)", readme.read_text(encoding="utf-8", errors="ignore"), re.I)
        if match:
            return match.group(1).strip()
    return "unknown (check the dataset page)"


def add_roboflow(writer: Writer, root: Path, licences: dict) -> None:
    base = root / "raw" / "roboflow"
    folders = sorted(p for p in base.iterdir() if p.is_dir()) if base.exists() else []
    if not folders:
        print(f"  no Roboflow sets in {base} (download them by hand first)")
    for folder in folders:
        if folder.name in SKIPPED_ROBOFLOW:
            print(f"  left out roboflow/{folder.name}: {SKIPPED_ROBOFLOW[folder.name]}")
            continue
        source = f"roboflow/{folder.name}"
        licences[source] = _roboflow_licence(folder)
        files = sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_TYPES)
        for path in files:
            try:
                writer.add(Image.open(path), CERTIFICATE, source,
                           key=f"{source}/{_roboflow_original(path)}", compare=True)
            except OSError as e:
                print(f"  skipped {path.name}: {e}")
        print(f"  {source}: {len(files)} images, licence {licences[source]}")
    writer.group_designs()


def add_hf_certificates(writer: Writer, count: int, seed: int, licences: dict) -> None:
    from huggingface_hub import HfApi, hf_hub_download

    files = [f for f in HfApi().list_repo_files(HF_CERTIFICATES, repo_type="dataset") if f.endswith(".png")]
    for name in random.Random(seed).sample(files, min(count, len(files))):
        path = hf_hub_download(HF_CERTIFICATES, name, repo_type="dataset")
        writer.add(Image.open(path), CERTIFICATE, "agents-course")
    licences["agents-course"] = "Apache 2.0"
    print(f"  agents-course: {min(count, len(files))} of {len(files)} images")


def _parquet_pages(repo: str):
    """Yield (image bytes, class name) for every page of a Hugging Face parquet dataset."""
    import pyarrow.parquet as pq
    from huggingface_hub import HfApi, hf_hub_download

    for name in sorted(f for f in HfApi().list_repo_files(repo, repo_type="dataset") if f.endswith(".parquet")):
        table = pq.read_table(hf_hub_download(repo, name, repo_type="dataset"))
        for image, label in zip(table.column("image").to_pylist(), table.column("label").to_pylist()):
            yield image["bytes"], CLASSES[repo][label]


def add_rvl(writer: Writer, repo: str, source: str, per_class: int, licence: str, licences: dict) -> None:
    taken = Counter()
    for data, cls in _parquet_pages(repo):
        if taken[cls] < per_class:
            writer.add(Image.open(io.BytesIO(data)), OTHER, source, cls)
            taken[cls] += 1
    licences[source] = licence
    print(f"  {source}: {sum(taken.values())} pages in {len(taken)} document types")


def add_generated(writer: Writer, count: int, seed: int, licences: dict) -> None:
    rng, courses = random.Random(seed), _course_names()
    for _ in range(count):
        writer.add(generated_certificate(rng, courses), CERTIFICATE, "generated-certificate")
        writer.add(generated_lookalike(rng, courses), OTHER, "generated-lookalike")
    licences["generated-certificate"] = licences["generated-lookalike"] = "made by this script"
    print(f"  generated: {count} certificates and {count} look-alike pages")


def add_hard(writer: Writer, count: int, seed: int, licences: dict) -> None:
    rng, courses = random.Random(seed + 1), _course_names()      # its own stream: other pages stay the same
    for i in range(count):
        kind = HARD_KINDS[i % len(HARD_KINDS)]
        writer.add(generated_hard_lookalike(kind, rng, courses), OTHER, "generated-hard-lookalike", kind)
    licences["generated-hard-lookalike"] = "made by this script"
    print(f"  generated: {count} hard look-alike pages ({', '.join(HARD_KINDS)})")


def add_hard_train(writer: Writer, count: int, seed: int, licences: dict) -> None:
    """Hard look-alikes to learn from, with other issuers and another random stream than the test ones."""
    rng, courses = random.Random(seed + 2), _course_names()
    for i in range(count):
        kind = HARD_KINDS[i % len(HARD_KINDS)]
        writer.add(generated_hard_lookalike(kind, rng, courses, HARD_TRAIN_ISSUERS), OTHER,
                   "generated-hard-lookalike-train", kind)
    licences["generated-hard-lookalike-train"] = "made by this script"
    print(f"  generated: {count} hard look-alike pages to train on (other issuers than the test ones)")


def assign_splits(rows: list[dict], holdout: set[str], seed: int) -> None:
    """70/15/15 per label, a whole group at a time (a group is one design, or one page)."""
    rng = random.Random(seed)
    groups = defaultdict(list)
    for row in rows:
        groups[row["group"]].append(row)
    pools = defaultdict(list)
    for members in groups.values():
        sources = {row["source"] for row in members}
        if sources & (holdout | TEST_ONLY):
            split = "test"
        elif sources <= TRAIN_ONLY:
            split = "train"
        else:
            pools[members[0]["label"]].append(members)
            continue
        for row in members:
            row["split"] = split
    for pool in pools.values():
        rng.shuffle(pool)
        total, done = sum(len(m) for m in pool), 0
        for members in pool:
            split = "train" if done < 0.7 * total else "val" if done < 0.85 * total else "test"
            for row in members:
                row["split"] = split
            done += len(members)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="dataset folder, outside the repository")
    parser.add_argument("--holdout", nargs="*", default=[], help="sources used only for testing, e.g. roboflow/mit_certificates")
    parser.add_argument("--per-class", type=int, default=50, help="RVL-CDIP pages per document type")
    parser.add_argument("--per-class-n", type=int, default=40, help="RVL-CDIP-N pages per document type")
    parser.add_argument("--no-rvl-n", action="store_true", help="leave out RVL-CDIP-N (545 MB download)")
    parser.add_argument("--hf-certificates", type=int, default=300)
    parser.add_argument("--generated", type=int, default=200)
    parser.add_argument("--hard", type=int, default=100, help="hard look-alike pages, test only")
    parser.add_argument("--hard-train", type=int, default=300,
                        help="hard look-alike pages to train and validate on (0 to leave out)")
    parser.add_argument("--size", type=int, default=1000, help="longest side in pixels")
    parser.add_argument("--no-download", action="store_true", help="skip the Hugging Face downloads")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    out = args.root / "prepared"
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty: delete it first to rebuild the dataset")
    writer, licences = Writer(out, args.size), {}
    print(f"Building the dataset in {out}")
    for name, reason in SKIPPED.items():
        print(f"  left out {name}: {reason}")
    add_roboflow(writer, args.root, licences)
    if not args.no_download:
        add_hf_certificates(writer, args.hf_certificates, args.seed, licences)
        add_rvl(writer, RVL_CDIP, "rvl-cdip", args.per_class,
                "research use (IIT-CDIP / Legacy Tobacco Document Library terms)", licences)
        if not args.no_rvl_n:
            add_rvl(writer, RVL_CDIP_N, "rvl-cdip-n", args.per_class_n, "CC BY 3.0", licences)
    add_generated(writer, args.generated, args.seed, licences)
    add_hard(writer, args.hard, args.seed, licences)
    if args.hard_train:
        add_hard_train(writer, args.hard_train, args.seed, licences)

    unknown = set(args.holdout) - {r["source"] for r in writer.rows}
    if unknown:
        print(f"  warning: --holdout names no images: {sorted(unknown)}")
    assign_splits(writer.rows, set(args.holdout), args.seed)

    with (out / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
        manifest = csv.DictWriter(f, fieldnames=["path", "label", "source", "source_class", "group", "split"])
        manifest.writeheader()
        manifest.writerows(writer.rows)
    counts = Counter((r["source"], r["label"], r["split"]) for r in writer.rows)
    with (out / "sources.csv").open("w", encoding="utf-8", newline="") as f:
        out_csv = csv.writer(f)
        out_csv.writerow(["source", "label", "licence", "train", "val", "test", "duplicates_dropped"])
        print(f"\n{'source':<36}{'label':<17}{'train':>6}{'val':>6}{'test':>6}  licence")
        for source, label in sorted({(r["source"], r["label"]) for r in writer.rows}):
            split = [counts[(source, label, s)] for s in ("train", "val", "test")]
            out_csv.writerow([source, label, licences.get(source, ""), *split, writer.duplicates[source]])
            print(f"{source:<36}{label:<17}{split[0]:>6}{split[1]:>6}{split[2]:>6}  {licences.get(source, '')}")
    total = Counter((r["label"], r["split"]) for r in writer.rows)
    for label in (CERTIFICATE, OTHER):
        print(f"{'TOTAL':<36}{label:<17}" + "".join(f"{total[(label, s)]:>6}" for s in ("train", "val", "test")))
    designs = len({r["group"] for r in writer.rows if r["group"].startswith("design-")})
    print(f"\nRoboflow certificate designs: {designs} (each kept in one split)")
    print(f"Duplicates dropped: {sum(writer.duplicates.values())}. Manifest: {out / 'manifest.csv'}")


if __name__ == "__main__":
    main()
