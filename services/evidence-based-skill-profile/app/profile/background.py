"""Find education and work experience in a CV, and keep the student's reviewed records (TAF task 9).

Rules, not a trained model: CV layouts for these sections are regular, and every rule can be
explained. The golden rule is that **an unknown value stays empty**; the student reviews every
record (they are suggestions until confirmed) and can fill in what was not found.

Education (the CV's education section):
- A line naming a qualification starts a record. Its SLQF level comes from the qualification:
  O/L 1, A/L 2, Diploma 3, Higher Diploma/HND 4, Bachelor's 5, Bachelor's with Honours 6,
  Postgraduate Certificate 7, Postgraduate Diploma 8, Master's 9, MPhil 11, PhD 12 (the codes
  C01 and C03 use). Short courses and certificates are not qualifications here: they are
  certificate evidence.
- Field of study: the words after "in" ("BSc in Information Technology"), after a colon
  ("Bachelor of Science : Accounting"), or after "of" when it is not just "Science"/"Arts".
- Institution: the part naming a university, institute, college, school or campus (on the same
  line or the next ones).
- Completion: "present", "reading", "expected", "undergraduate"... or an end date still to come
  mean IN_PROGRESS; an end date already past means COMPLETED; otherwise empty.

Experience (the CV's experience section, and volunteering sections):
- Each line with a date starts a record; a short title line just above it belongs to it, and
  the lines below it are its description.
- Position: the part with a job word (intern, engineer, assistant, president...). Organisation:
  the part with an organisation word (Ltd, PLC, Bank, University, Society...) or the words after
  "at" or "@". When neither is clear, it stays empty.
- Type only when the CV says it: intern/trainee -> INTERNSHIP, volunteer -> VOLUNTEERING,
  freelance, part-time, full-time, contract, apprentice, self-employed. Otherwise empty: a job
  is not assumed to be full time.
- "Present"/"current" -> is_current, with no end date.

Dates: only what is written. A month and year becomes the 1st of that month and a year alone
1 January: conservative, so experience is never longer than written.
"""
import re
from datetime import date

from app.extraction.cleaner import clean_text
from app.extraction.sections import split_sections
from app.schemas.background import EducationEntry, ExperienceEntry
from app.schemas.extraction import SectionType

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_TOKEN = re.compile(
    rf"\b(?P<month>{_MONTH})\s*,?\s*(?P<year>(?:19|20)\d\d)\b"
    r"|\b(?P<num_month>0?[1-9]|1[0-2])\s*[/.\-]\s*(?P<num_year>(?:19|20)\d\d)\b"
    r"|\b(?P<plain_year>(?:19|20)\d\d)\b"
    r"|\b(?P<present>present|current(?:ly)?|now|to date|ongoing|till date|to the date)\b",
    re.IGNORECASE)
IN_PROGRESS_WORDS = re.compile(
    r"\b(?:reading|pursuing|expected|ongoing|in progress|undergraduate|final year|"
    r"(?:first|second|third|fourth|1st|2nd|3rd|4th) year|currently (?:studying|following)|"
    r"present|current)\b", re.IGNORECASE)
COMPLETED_WORDS = re.compile(r"\b(?:completed|graduated|passed out|awarded)\b", re.IGNORECASE)

# Qualification -> SLQF level; the first pattern that matches wins, so the order matters.
QUALIFICATIONS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bph\.?\s?d\b|\bdoctor(?:ate| of)\b|\bd\.?phil\b", re.I), "SLQF_12"),
    (re.compile(r"\bm\.?\s?phil\b|\bmaster of philosophy\b", re.I), "SLQF_11"),
    (re.compile(r"\b(?:post\s?-?graduate|pg)\s*diploma\b|\bpgd\b", re.I), "SLQF_8"),
    (re.compile(r"\b(?:post\s?-?graduate|pg)\s*certificate\b", re.I), "SLQF_7"),
    (re.compile(r"\bmaster(?:'?s)?\b|\bm\.?\s?sc\b|\bm\.?\s?eng\b|\bmba\b|\bm\.?\s?a\b(?!\w)|"
                r"\bm\.?\s?com\b|\bm\.?\s?tech\b|\bmed\b", re.I), "SLQF_9"),
    (re.compile(r"\bbachelor(?:'?s)?\b|\bb\.?\s?sc\b|\bb\.?\s?eng\b|\bb\.?\s?tech\b|\bbba\b|"
                r"\bb\.?\s?com\b|\bb\.?\s?a\b(?!\w)|\bbit\b|\bbs\b|\bllb\b|\bmbbs\b|\bb\.?\s?ed\b",
                re.I), "BACHELOR"),
    (re.compile(r"\bhigher (?:national )?diploma\b|\bhnd\b|\bhndit\b", re.I), "SLQF_4"),
    (re.compile(r"\bdiploma\b", re.I), "SLQF_3"),
    (re.compile(r"\b(?:g\.?\s?c\.?\s?e\.?\s*)?(?:a\s?/\s?l|advanced level)\b", re.I), "SLQF_2"),
    (re.compile(r"\b(?:g\.?\s?c\.?\s?e\.?\s*)?(?:o\s?/\s?l|ordinary level)\b", re.I), "SLQF_1"),
]
HONOURS = re.compile(r"\bhons?\b|\bhonou?rs\b|\bspecial degree\b", re.I)
GENERIC_FIELDS = {"science", "sciences", "arts", "the arts", "engineering technology"}
INSTITUTION_WORDS = re.compile(
    r"\b(?:university|universiti|institute|institution|college|school|campus|academy|"
    r"polytechnic|faculty|sliit|nsbm|iit|nibm|esoft|apiit|kdu|uom|ucsc)\b", re.I)

JOB_WORDS = re.compile(
    r"\b(?:intern|internship|trainee|engineer|developer|programmer|manager|assistant|analyst|"
    r"officer|executive|consultant|designer|accountant|teacher|lecturer|instructor|tutor|"
    r"volunteer|president|vice president|secretary|treasurer|coordinator|co-ordinator|lead|"
    r"leader|head|associate|specialist|administrator|technician|director|supervisor|clerk|"
    r"representative|agent|cashier|editor|writer|researcher|scientist|architect|tester|"
    r"nurse|operator|owner|founder|freelancer|member|captain|ambassador|mentor|advisor|"
    r"adviser|auditor|banker|marketer|recruiter|planner|controller|chef|sales)\b", re.I)
ORGANISATION_WORDS = re.compile(
    r"\b(?:ltd|limited|pvt|plc|inc|llc|llp|co\.|company|corporation|corp|group|bank|"
    r"university|institute|college|school|campus|foundation|society|club|association|union|"
    r"council|hospital|ministry|department|authority|board|agency|organi[sz]ation|"
    r"technologies|technology|solutions|systems|labs|software|consulting|consultants|"
    r"holdings|industries|enterprises|services|international|lanka|ngo|trust|"
    r"red cross|rotaract|leo club|ieee|aiesec)\b", re.I)
TYPE_WORDS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bintern(?:ship)?\b|\btrainee\b|\bindustrial training\b|\bplacement\b", re.I),
     "INTERNSHIP"),
    (re.compile(r"\bvolunteer(?:ing|ed)?\b", re.I), "VOLUNTEERING"),
    (re.compile(r"\bapprentice(?:ship)?\b", re.I), "APPRENTICESHIP"),
    (re.compile(r"\bfreelanc(?:e|er|ing)\b", re.I), "FREELANCE"),
    (re.compile(r"\bself[- ]employed\b|\bfounder\b|\bowner\b", re.I), "SELF_EMPLOYMENT"),
    (re.compile(r"\bpart[- ]time\b", re.I), "PART_TIME_EMPLOYMENT"),
    (re.compile(r"\bfull[- ]time\b|\bpermanent\b", re.I), "FULL_TIME_EMPLOYMENT"),
    (re.compile(r"\bcontract(?:or|ual)?\b", re.I), "CONTRACT"),
]
VOLUNTEER_HEADING = re.compile(r"volunteer", re.I)
BULLET = re.compile(r"^\s*(?:[-*•●▪◦·]|\d+[.)])\s+")
SEPARATORS = re.compile(r"\s*(?:\||•|·|\s[-–—]\s|,|;|\(|\)|\bat\b|@)\s*", re.I)
RANGE_LEFTOVER = re.compile(r"(?:^|\s)(?:from|since|to|until|till|[-–—])(?=\s|$)", re.I)
HEADER_MAX_WORDS = 12
DESCRIPTION_MAX_CHARS = 1000


def _dates(line: str, today: date) -> tuple[list[date | None], bool]:
    """The dates written on a line (None for "present") and whether "present" was written."""
    found, present = [], False
    for m in DATE_TOKEN.finditer(line):
        if m["present"]:
            present = True
            found.append(None)
        elif m["year"]:
            found.append(date(int(m["year"]), MONTHS[m["month"][:3].lower()], 1))
        elif m["num_year"]:
            found.append(date(int(m["num_year"]), int(m["num_month"]), 1))
        else:
            found.append(date(int(m["plain_year"]), 1, 1))
    return found[:2], present


PRIVATE = re.compile(r"\((pvt|private)\)", re.I)


def _without_dates(line: str, separator: str = " ") -> str:
    """The line without its dates; with separator "|" the text before and after a date stays apart."""
    text = PRIVATE.sub(r"\1", line)
    text = DATE_TOKEN.sub(separator, text)
    text = RANGE_LEFTOVER.sub(" ", text)
    return " ".join(text.split()).strip(" ,;:|-–—()")


def _parts(text: str) -> list[str]:
    return [p.strip(" .:") for p in SEPARATORS.split(text) if p and p.strip(" .:")]


def _qualification(text: str) -> str | None:
    for pattern, level in QUALIFICATIONS:
        if pattern.search(text):
            if level == "BACHELOR":
                return "SLQF_6" if HONOURS.search(text) else "SLQF_5"
            return level
    return None


ABBREVIATED_DEGREE = r"\b(?:b|m)\.?\s?(?:sc|eng|tech|com|a)\.?\s+(?!in\b|of\b)([a-z][\w&/ ]+)"


def _field_of_study(text: str) -> str | None:
    text = _without_dates(text)
    institution = _institution(text)
    if institution:
        text = text.replace(institution, " ")      # "University of Moratuwa" is not a field
    text = HONOURS.sub(" ", text)
    for pattern in (r"\bin\s+(.+)", r":\s*(.+)", r"\bof\s+(.+)", ABBREVIATED_DEGREE):
        m = re.search(pattern, text, re.I)
        if m:
            field = re.split(r"\s*(?:,|\||\(|\)|;|\s[-–—]\s|\bat\b|\bfrom\b|\bmodules?\b)\s*",
                             m[1], maxsplit=1, flags=re.I)[0].strip(" .:")
            if INSTITUTION_WORDS.search(field) or not field:
                continue
            if field.lower() in GENERIC_FIELDS:
                continue
            if pattern == r"\bof\s+(.+)":
                # "Bachelor of Science in X" was handled by "in"; "Bachelor of Business X" is X.
                field = re.sub(r"^(?:science|arts)\s+", "", field, flags=re.I)
            if not field:
                continue
            return field[:200] if len(field.split()) <= 8 else None
    return None


def _institution(text: str) -> str | None:
    for part in _parts(_without_dates(text)):
        if INSTITUTION_WORDS.search(part) and not _qualification(part):
            return part[:200]
    return None


def _completion(text: str, end: date | None, present: bool, today: date) -> str | None:
    if present or IN_PROGRESS_WORDS.search(text) or (end and end > today):
        return "IN_PROGRESS"
    if end or COMPLETED_WORDS.search(text):
        return "COMPLETED"
    return None


def education_from_text(text: str, today: date | None = None, document: str | None = None
                        ) -> list[EducationEntry]:
    today = today or date.today()
    lines = [line.strip() for section in split_sections(clean_text(text))
             if section.type == SectionType.EDUCATION
             for line in section.text.split("\n") if line.strip()]
    blocks: list[list[str]] = []
    waiting: list[str] = []          # an institution line before its qualification line
    for line in lines:
        if _qualification(line):
            blocks.append(waiting + [line])
            waiting = []
        elif blocks and (not waiting) and len(blocks[-1]) < 4 and not (
                INSTITUTION_WORDS.search(line) and _institution(" ".join(blocks[-1]))):
            blocks[-1].append(line)
        elif INSTITUTION_WORDS.search(line):
            waiting = [line]
    records = []
    for block in blocks:
        text_ = " | ".join(block)
        qualification_line = next(line for line in block if _qualification(line))
        dates, present = [], False
        for line in block:
            found, said_present = _dates(line, today)
            dates, present = dates or found, present or said_present
        start = end = None
        if len(dates) >= 2:
            start, end = dates[0], dates[1]
        elif len(dates) == 1:
            end = dates[0]           # one year on a qualification is when it ends
        if start and end and start > end:
            start = None
        records.append(EducationEntry(
            source="cv", confirmed=False, document=document,
            qualification_level=_qualification(qualification_line),
            field_of_study=_field_of_study(qualification_line),
            institution=_institution(text_),
            completion_status=_completion(text_, end, present, today),
            start_date=start, end_date=end))
    return records


def _position_and_organisation(header: str) -> tuple[str | None, str | None]:
    text = _without_dates(header, " | ")
    at = re.search(r"\s(?:at|@)\s+(.+)$", text, re.I)
    parts = _parts(text)
    position = next((p for p in parts if JOB_WORDS.search(p) and not ORGANISATION_WORDS.search(p)),
                    None) or next((p for p in parts if JOB_WORDS.search(p)), None)
    organisation = None
    if at:
        organisation = _parts(at[1])[0] if _parts(at[1]) else None
    if not organisation:
        organisation = next((p for p in parts if ORGANISATION_WORDS.search(p) and p != position),
                            None)
    if not organisation and position and len(parts) == 2:
        organisation = parts[1] if parts[0] == position else parts[0]
    return (position[:200] if position else None), (organisation[:200] if organisation else None)


def _experience_type(text: str) -> str | None:
    for pattern, kind in TYPE_WORDS:
        if pattern.search(text):
            return kind
    return None


def _is_header(line: str) -> bool:
    return (not BULLET.match(line) and len(line.split()) <= HEADER_MAX_WORDS
            and not line.rstrip().endswith("."))


def experience_from_text(text: str, today: date | None = None, document: str | None = None
                         ) -> list[ExperienceEntry]:
    today = today or date.today()
    records = []
    for section in split_sections(clean_text(text)):
        volunteering = section.type == SectionType.OTHER and VOLUNTEER_HEADING.search(section.heading)
        if section.type != SectionType.EXPERIENCE and not volunteering:
            continue
        lines = [line.strip() for line in section.text.split("\n") if line.strip()]
        dated = [i for i, line in enumerate(lines) if _dates(line, today)[0]]
        starts = []
        for i in dated:
            if i - 1 >= 0 and (i - 1) not in dated and _is_header(lines[i - 1]) and \
                    (not starts or i - 1 > starts[-1][1]):
                starts.append((i - 1, i))
            else:
                starts.append((i, i))
        for k, (first, date_line) in enumerate(starts):
            last = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
            header = " | ".join(lines[first:date_line + 1])
            body = [BULLET.sub("", line) for line in lines[date_line + 1:last]]
            dates, present = _dates(lines[date_line], today)
            start = dates[0] if dates else None
            end = dates[1] if len(dates) > 1 else None
            if start and end and start > end:
                start, end = None, None
            position, organisation = _position_and_organisation(header)
            kind = _experience_type(header) or ("VOLUNTEERING" if volunteering else None)
            description = " ".join(body)[:DESCRIPTION_MAX_CHARS] or None
            records.append(ExperienceEntry(
                source="cv", confirmed=False, document=document,
                position=position, organisation=organisation, experience_type=kind,
                start_date=start, end_date=None if present else end,
                is_current=True if present else (False if end else None),
                description=description))
    return records


def _norm(value) -> str:
    return " ".join(str(value or "").lower().split())


def _same(a, b, fields: tuple[str, ...]) -> bool:
    """The same record when at least two of its main details are known on both and agree, so a
    record the student corrected in one detail is still recognised."""
    agree = sum(1 for f in fields
                if _norm(getattr(a, f)) and _norm(getattr(a, f)) == _norm(getattr(b, f)))
    known = sum(1 for f in fields if _norm(getattr(a, f)) and _norm(getattr(b, f)))
    return agree >= min(2, known) and agree > 0


EDUCATION_DETAILS = ("qualification_level", "field_of_study", "institution", "end_date")
EXPERIENCE_DETAILS = ("position", "organisation", "start_date")


def merge_records(kept: list, found: list, details: tuple[str, ...]) -> list:
    """The records kept, plus the found ones that are not already among them (the same record
    twice: the kept one wins, so a student's correction is not replaced by the CV's version)."""
    kept = list(kept)
    for record in found:
        if not any(_same(record, other, details) for other in kept):
            kept.append(record)
    return kept


def merge_education(kept: list[EducationEntry], found: list[EducationEntry]) -> list[EducationEntry]:
    return merge_records(kept, found, EDUCATION_DETAILS)


def merge_experience(kept: list[ExperienceEntry], found: list[ExperienceEntry]
                     ) -> list[ExperienceEntry]:
    return merge_records(kept, found, EXPERIENCE_DETAILS)
