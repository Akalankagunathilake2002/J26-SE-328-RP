"""Pure-Python flowing 4-page structured A4 PDF generator for Career Readiness Reports."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.schemas.analysis import AnalysisDetailResponse
from app.schemas.report import AnalysisReportResponse
from app.services.presentation import (
    UNSPECIFIED_QUALIFICATION_LABEL,
    format_completion_status,
    format_duration_months,
    format_duration_years,
    format_experience_type,
    format_skill_proficiency,
    format_student_priority_explanation,
    format_student_skill_explanation,
    humanize_legacy_student_text,
    resolve_qualification_name,
)

PAGE_W = 595.28
PAGE_H = 841.89
MARGIN_L = 38.0
MARGIN_R = 38.0
CONTENT_W = PAGE_W - MARGIN_L - MARGIN_R
HEADER_TOP_Y = PAGE_H - 30.0
CONTENT_TOP_Y = PAGE_H - 60.0
CONTENT_BOTTOM_Y = 50.0

# Approximate Helvetica character widths in 1/1000 em units for accurate wrapping
_NARROW_CHARS = set(" !',.:;`|ijlIfrt()[]{}\"")
_WIDE_CHARS = set("mwMWGOQD@%&#")
_MEDIUM_UPPER = set("ABCDEFHJKLNPRSTUVXYZ")


def _to_winansi_safe(text: Any) -> str:
    if text is None:
        return ""
    s = str(text)
    replacements = {
        "\u2014": " - ",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "-",
        "\u2192": "->",
        "\u2265": ">=",
        "\u2264": "<=",
        "\u00a0": " ",
        "\r\n": " ",
        "\n": " ",
        "\r": " ",
        "\t": " ",
    }
    for src, dst in replacements.items():
        s = s.replace(src, dst)
    out = []
    for ch in s:
        code = ord(ch)
        if 32 <= code <= 126:
            out.append(ch)
        elif ch == "\u20ac":
            out.append("EUR")
        else:
            out.append(" ")
    return " ".join("".join(out).split())


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _char_width_em(ch: str, bold: bool) -> float:
    if ch == " ":
        base = 278.0
    elif ch in _NARROW_CHARS:
        base = 290.0
    elif ch in _WIDE_CHARS:
        base = 820.0
    elif ch in _MEDIUM_UPPER:
        base = 685.0
    elif "0" <= ch <= "9":
        base = 556.0
    else:
        base = 535.0
    return base * (1.07 if bold else 1.0)


def _measure_text(text: str, font_size: float, bold: bool = False) -> float:
    if not text:
        return 0.0
    total_em = sum(_char_width_em(c, bold) for c in text)
    return (total_em / 1000.0) * font_size


def _wrap_text(text: str, max_width: float, font_size: float, bold: bool = False) -> list[str]:
    clean = _to_winansi_safe(text)
    if not clean:
        return []
    words = clean.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if _measure_text(candidate, font_size, bold) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        # Hard-split oversized tokens so text never overflows containers
        if _measure_text(word, font_size, bold) <= max_width:
            current = word
        else:
            chunk = ""
            for ch in word:
                if chunk and _measure_text(chunk + ch, font_size, bold) > max_width:
                    lines.append(chunk)
                    chunk = ch
                else:
                    chunk += ch
            current = chunk
    if current:
        lines.append(current)
    return lines


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


class _PdfCanvas:
    """Builds multi-page PDF 1.4 streams with clean margins, running headers, and page footers."""

    def __init__(self, *, doc_title: str, doc_ref: str, generated_date: str) -> None:
        self.doc_title = _to_winansi_safe(doc_title)
        self.doc_ref = _to_winansi_safe(doc_ref)
        self.generated_date = _to_winansi_safe(generated_date)
        self.pages: list[list[str]] = [[]]
        self.y = CONTENT_TOP_Y
        self._draw_running_header(is_first_page=True)

    @property
    def cur(self) -> list[str]:
        return self.pages[-1]

    def ensure_space(self, needed_height: float) -> bool:
        """Start a new page if needed_height would cross CONTENT_BOTTOM_Y. Returns True if broken."""
        if self.y - needed_height < CONTENT_BOTTOM_Y:
            self.new_page()
            return True
        return False

    def new_page(self) -> None:
        self.pages.append([])
        self.y = CONTENT_TOP_Y
        self._draw_running_header(is_first_page=False)

    def _draw_running_header(self, *, is_first_page: bool) -> None:
        y_line = HEADER_TOP_Y - 12.0
        self.text(MARGIN_L, HEADER_TOP_Y, "SKILLARO", font_size=9.5, bold=True, color="#5b3df5")
        self.text(
            MARGIN_L + 62.0,
            HEADER_TOP_Y,
            "Career Readiness Assessment Report",
            font_size=8.5,
            bold=False,
            color="#5c5a55",
        )
        right_label = (
            f"Ref: {self.doc_ref}"
            if is_first_page
            else f"{self.doc_title}  |  Ref: {self.doc_ref}"
        )
        rw = _measure_text(right_label, 8.0, bold=False)
        self.text(
            max(MARGIN_L + 210.0, PAGE_W - MARGIN_R - rw),
            HEADER_TOP_Y,
            right_label,
            font_size=8.0,
            bold=False,
            color="#5c5a55",
        )
        self.line(MARGIN_L, y_line, PAGE_W - MARGIN_R, y_line, color="#e4dfd5", width=0.75)

    def rect(
        self,
        x: float,
        y_bottom: float,
        w: float,
        h: float,
        *,
        fill: str | None = None,
        stroke: str | None = None,
        line_width: float = 0.75,
        radius: float = 4.0,
    ) -> None:
        r = min(radius, w / 2.0, h / 2.0)
        cmds: list[str] = ["q"]
        if fill:
            fr, fg, fb = _hex_to_rgb(fill)
            cmds.append(f"{fr:.3f} {fg:.3f} {fb:.3f} rg")
        if stroke:
            sr, sg, sb = _hex_to_rgb(stroke)
            cmds.append(f"{sr:.3f} {sg:.3f} {sb:.3f} RG {line_width:.2f} w")

        if r <= 0.1:
            cmds.append(f"{x:.2f} {y_bottom:.2f} {w:.2f} {h:.2f} re")
        else:
            k = 0.5522847498 * r
            x0, y0 = x, y_bottom
            x1, y1 = x + w, y_bottom + h
            cmds.extend(
                [
                    f"{x0 + r:.2f} {y0:.2f} m",
                    f"{x1 - r:.2f} {y0:.2f} l",
                    f"{x1 - r + k:.2f} {y0:.2f} {x1:.2f} {y0 + r - k:.2f} {x1:.2f} {y0 + r:.2f} c",
                    f"{x1:.2f} {y1 - r:.2f} l",
                    f"{x1:.2f} {y1 - r + k:.2f} {x1 - r + k:.2f} {y1:.2f} {x1 - r:.2f} {y1:.2f} c",
                    f"{x0 + r:.2f} {y1:.2f} l",
                    f"{x0 + r - k:.2f} {y1:.2f} {x0:.2f} {y1 - r + k:.2f} {x0:.2f} {y1 - r:.2f} c",
                    f"{x0:.2f} {y0 + r:.2f} l",
                    f"{x0:.2f} {y0 + r - k:.2f} {x0 + r - k:.2f} {y0:.2f} {x0 + r:.2f} {y0:.2f} c",
                    "h",
                ]
            )
        if fill and stroke:
            cmds.append("B")
        elif fill:
            cmds.append("f")
        elif stroke:
            cmds.append("S")
        cmds.append("Q")
        self.cur.append("\n".join(cmds))

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        color: str = "#e4dfd5",
        width: float = 0.75,
    ) -> None:
        r, g, b = _hex_to_rgb(color)
        self.cur.append(
            f"q {r:.3f} {g:.3f} {b:.3f} RG {width:.2f} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S Q"
        )

    def text(
        self,
        x: float,
        y: float,
        content: str,
        *,
        font_size: float = 9.0,
        bold: bool = False,
        color: str = "#141413",
    ) -> None:
        clean = _to_winansi_safe(content)
        if not clean:
            return
        font_key = "/F2" if bold else "/F1"
        r, g, b = _hex_to_rgb(color)
        esc = _pdf_escape(clean)
        self.cur.append(
            f"q BT {font_key} {font_size:.2f} Tf {r:.3f} {g:.3f} {b:.3f} rg 1 0 0 1 {x:.2f} {y:.2f} Tm ({esc}) Tj ET Q"
        )

    def wrapped_text(
        self,
        x: float,
        y_top: float,
        content: str,
        *,
        max_width: float,
        font_size: float = 9.0,
        leading: float | None = None,
        bold: bool = False,
        color: str = "#141413",
    ) -> float:
        """Draw wrapped lines starting at y_top and return final y below the last line."""
        lead = leading or (font_size * 1.38)
        lines = _wrap_text(content, max_width, font_size, bold)
        cy = y_top
        for ln in lines:
            self.text(x, cy, ln, font_size=font_size, bold=bold, color=color)
            cy -= lead
        return cy

    def pill(
        self,
        x: float,
        y_bottom: float,
        label: str,
        *,
        bg: str,
        fg: str,
        border: str | None = None,
        font_size: float = 7.4,
    ) -> float:
        safe = _to_winansi_safe(label)
        tw = _measure_text(safe, font_size, bold=True)
        w = tw + 12.0
        h = font_size + 6.5
        self.rect(x, y_bottom, w, h, fill=bg, stroke=border or bg, radius=h / 2.0)
        self.text(x + 6.0, y_bottom + 4.0, safe, font_size=font_size, bold=True, color=fg)
        return w

    def _stamp_footers(self) -> None:
        total = len(self.pages)
        for idx, page_cmds in enumerate(self.pages, start=1):
            y_rule = 36.0
            r, g, b = _hex_to_rgb("#e4dfd5")
            page_cmds.append(
                f"q {r:.3f} {g:.3f} {b:.3f} RG 0.75 w {MARGIN_L:.2f} {y_rule:.2f} m {PAGE_W - MARGIN_R:.2f} {y_rule:.2f} l S Q"
            )
            tr, tg, tb = _hex_to_rgb("#5c5a55")
            left_footer = _pdf_escape(
                f"Skillaro Career Readiness Report  |  Generated {self.generated_date}"
            )
            right_footer = _pdf_escape(f"Page {idx} of {total}")
            rw = _measure_text(f"Page {idx} of {total}", 8.0, bold=True)
            page_cmds.append(
                f"q BT /F1 8.00 Tf {tr:.3f} {tg:.3f} {tb:.3f} rg 1 0 0 1 {MARGIN_L:.2f} 23.00 Tm ({left_footer}) Tj ET Q"
            )
            page_cmds.append(
                f"q BT /F2 8.00 Tf {tr:.3f} {tg:.3f} {tb:.3f} rg 1 0 0 1 {PAGE_W - MARGIN_R - rw:.2f} 23.00 Tm ({right_footer}) Tj ET Q"
            )

    def build_bytes(self) -> bytes:
        self._stamp_footers()
        objects: list[bytes] = []

        def add_obj(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        catalog_id = add_obj(b"")
        pages_id = add_obj(b"")
        font_reg_id = add_obj(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
        )
        font_bold_id = add_obj(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
        )

        page_ids: list[int] = []
        for cmds in self.pages:
            stream_bytes = "\n".join(cmds).encode("latin-1", errors="replace")
            content_id = add_obj(
                f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
                + stream_bytes
                + b"\nendstream"
            )
            page_id = add_obj(
                f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {PAGE_W:.2f} {PAGE_H:.2f}] "
                f"/Resources << /Font << /F1 {font_reg_id} 0 R /F2 {font_bold_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>".encode("ascii")
            )
            page_ids.append(page_id)

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
        objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")

        chunks: list[bytes] = [b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"]
        offsets: list[int] = []
        pos = len(chunks[0])
        for idx, obj in enumerate(objects, start=1):
            offsets.append(pos)
            entry = f"{idx} 0 obj\n".encode("ascii") + obj + b"\nendobj\n"
            chunks.append(entry)
            pos += len(entry)

        xref_offset = pos
        xref_lines = [f"xref\n0 {len(objects) + 1}\n", "0000000000 65535 f \n"]
        for off in offsets:
            xref_lines.append(f"{off:010d} 00000 n \n")
        trailer = (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        )
        chunks.append("".join(xref_lines).encode("ascii") + trailer.encode("ascii"))
        return b"".join(chunks)


@dataclass
class PdfReportInput:
    analysis_id: str
    role_name: str
    profile_type: str
    career_level: str | None
    student_name: str | None
    generated_date: str
    readiness_score: float | None
    tier: str
    interpretation: str | None
    overall_summary: str
    overall_explanation: str
    overall_is_ai: bool
    overall_next_steps: list[str]
    total_requirements: int
    assessable_requirements: int
    unassessed_count: int
    satisfied_count: int
    partial_count: int
    missing_count: int
    skills: list[dict[str, Any]]
    unassessed_skills: list[dict[str, Any]]
    priorities: list[dict[str, Any]]
    education_assessments: list[dict[str, Any]]
    experience_assessments: list[dict[str, Any]]
    extended_requirements: list[dict[str, Any]]
    education_ai_insight: dict[str, Any] | None
    experience_ai_insight: dict[str, Any] | None


def _format_career_level_label(level: str | None) -> str:
    if not level:
        return "Not specified"
    return level.replace("_", " ").strip().title()


def _format_proficiency_label(level: str | None) -> str:
    return format_skill_proficiency(level) or ""


def _join_natural(names: list[str]) -> str:
    clean = [n.strip() for n in names if n and n.strip()]
    if not clean:
        return ""
    if len(clean) == 1:
        return clean[0]
    if len(clean) == 2:
        return f"{clean[0]} and {clean[1]}"
    return ", ".join(clean[:-1]) + f", and {clean[-1]}"


def _derive_priority_advice(p: dict[str, Any]) -> str:
    name = p.get("skillName") or p.get("name") or "this skill"
    req_prof = _format_proficiency_label(p.get("requiredProficiency"))
    user_prof = _format_proficiency_label(p.get("userProficiency"))
    expl = str(p.get("explanation") or "").lower()

    if req_prof and user_prof and user_prof.lower() != req_prof.lower():
        return f"Build applied practice in {name} to move from {user_prof} toward the expected {req_prof} level."
    if req_prof:
        return f"Complete hands-on projects or coursework demonstrating {req_prof}-level {name}."
    if "related" in expl:
        return f"Practice applying {name} directly alongside related skills and add a worked example."
    if "confidence" in expl or "self-reported" in expl:
        return f"Add a project link, certificate, or coursework record to strengthen your proof in {name}."
    return f"Gain practical experience in {name} through a small project and add it to your profile."


def _education_status_label(status_raw: str) -> str:
    return {
        "MET": "Meets requirement",
        "PARTIAL_OR_IN_PROGRESS": "Partially met / in progress",
        "NOT_MET": "Does not meet",
        "STUDENT_DATA_UNAVAILABLE": "Not recorded",
    }.get(status_raw, status_raw.replace("_", " ").title() or "Reviewed")


def _education_level_comparison_text(qual_match: bool | None) -> str:
    if qual_match is True:
        return "Meets required qualification level"
    if qual_match is False:
        return "Below required qualification level"
    return "Cannot confirm equivalence from available mapping"


def _consolidate_education_assessments(raw_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Consolidate duplicate or multi-condition education rows for the same qualification cleanly."""
    groups: dict[tuple[str, tuple[str, ...]], list[dict[str, Any]]] = {}
    order: list[tuple[str, tuple[str, ...]]] = []

    for item in raw_items:
        req_name = resolve_qualification_name(item.get("requiredQualificationLevel"))
        if req_name == UNSPECIFIED_QUALIFICATION_LABEL:
            req_name = "Education requirement"
        fields = tuple(sorted({f.strip() for f in (item.get("acceptedFields") or []) if f and f.strip()}))
        key = (req_name, fields)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(item)

    consolidated: list[dict[str, Any]] = []
    for key in order:
        req_name, fields = key
        rows = groups[key]
        rep = rows[0]
        source_ids = [
            str(r.get("educationRequirementId"))
            for r in rows
            if r.get("educationRequirementId")
        ]

        # Collect distinct completion conditions while deduplicating identical rows
        seen_conditions: dict[tuple[str, str], dict[str, Any]] = {}
        for r in rows:
            comp_raw = str(r.get("completionRequirement") or "COMPLETED").strip().upper()
            st_raw = str(r.get("assessmentStatus") or "").strip().upper()
            cond_key = (comp_raw, st_raw)
            if cond_key not in seen_conditions:
                seen_conditions[cond_key] = r

        unique_rows = list(seen_conditions.values())
        if len(unique_rows) == 1:
            single = unique_rows[0]
            consolidated.append(
                {
                    **single,
                    "displayTitle": req_name,
                    "acceptedFieldsList": list(fields),
                    "sourceRequirementIds": source_ids,
                    "mergedCount": len(rows),
                    "conditionNotes": [],
                }
            )
            continue

        # Same qualification + fields with distinct completion conditions (e.g. Completed vs In progress)
        cond_notes: list[str] = []
        statuses = [str(r.get("assessmentStatus") or "").upper() for r in unique_rows]
        for r in unique_rows:
            req_comp_lbl = format_completion_status(r.get("completionRequirement")) or "Specified completion"
            st_lbl = _education_status_label(str(r.get("assessmentStatus") or "").upper())
            cond_notes.append(f"{req_comp_lbl}: {st_lbl}")

        if any(s == "MET" for s in statuses) and any(s == "PARTIAL_OR_IN_PROGRESS" for s in statuses):
            agg_status = "PARTIAL_OR_IN_PROGRESS"
            agg_expl = (
                f"This role lists {len(unique_rows)} completion conditions for {req_name} "
                f"({'; '.join(cond_notes)}). Your current qualification satisfies the in-progress option, "
                "while the completed option requires finishing your programme."
            )
        elif all(s == "MET" for s in statuses):
            agg_status = "MET"
            agg_expl = humanize_legacy_student_text(unique_rows[0].get("explanation"))
        else:
            agg_status = unique_rows[0].get("assessmentStatus") or "PARTIAL_OR_IN_PROGRESS"
            agg_expl = f"Multiple completion expectations apply ({'; '.join(cond_notes)}). " + humanize_legacy_student_text(
                unique_rows[0].get("explanation")
            )

        best_rep = next((r for r in unique_rows if r.get("matchedStudentQualification")), unique_rows[0])
        consolidated.append(
            {
                **best_rep,
                "assessmentStatus": agg_status,
                "completionRequirement": " / ".join(
                    dict.fromkeys(
                        format_completion_status(r.get("completionRequirement")) or "Specified"
                        for r in unique_rows
                    )
                ),
                "explanation": agg_expl,
                "displayTitle": req_name,
                "acceptedFieldsList": list(fields),
                "sourceRequirementIds": source_ids,
                "mergedCount": len(rows),
                "conditionNotes": cond_notes,
            }
        )

    return consolidated


def _build_deterministic_overall_copy(
    *,
    role_name: str,
    profile_type: str,
    score_val: float | None,
    skills_out: list[dict[str, Any]],
    priorities_out: list[dict[str, Any]],
    unassessed_cnt: int,
    extended_cnt: int,
    edu_out: list[dict[str, Any]],
    exp_out: list[dict[str, Any]],
) -> tuple[str, str]:
    """Generate a student-friendly snapshot summary without exposing internal algorithm text."""
    met_names = [s["name"] for s in skills_out if s["bucket"] == "Met"]
    partial_names = [s["name"] for s in skills_out if s["bucket"] == "Partial"]
    miss_names = [s["name"] for s in skills_out if s["bucket"] == "Missing"]
    top_prio_names = [p["skillName"] for p in priorities_out[:3] if p.get("skillName")]

    target_desc = "this advertised job vacancy" if profile_type == "VACANCY" else f"the {role_name} benchmark"
    assessable = len(skills_out)

    if score_val is None:
        summary = f"An overall readiness score is unavailable for {target_desc}."
        expl = (
            "The saved assessment did not contain enough assessable core requirements to calculate a "
            "percentage score. Review the detailed skill breakdown on the following pages."
        )
        return summary, expl

    pct = round(score_val)
    if assessable == 0:
        summary = f"No scored core skill requirements were recorded for {target_desc}."
    elif len(met_names) > 0 and top_prio_names:
        summary = (
            f"Your current readiness is {pct}% across {assessable} scored requirement(s), showing strengths in "
            f"{_join_natural(met_names[:2])} with development focus needed in {_join_natural(top_prio_names[:2])}."
        )
    elif len(met_names) == 0 and top_prio_names:
        summary = (
            f"Your current readiness is {pct}% across {assessable} scored requirement(s) because recorded evidence "
            f"for priority areas such as {_join_natural(top_prio_names[:2])} is not yet present."
        )
    elif len(met_names) == assessable:
        summary = (
            f"Your readiness is {pct}%, with all {assessable} scored skill requirements demonstrated in your profile."
        )
    else:
        summary = f"Your current readiness is {pct}% across {assessable} scored skill requirement(s) for {target_desc}."

    parts: list[str] = []
    if met_names:
        parts.append(f"Your profile demonstrates matching evidence in {_join_natural(met_names[:3])}.")
    elif partial_names:
        parts.append(
            f"Your profile already shows partial coverage in {_join_natural(partial_names[:3])}, "
            "which can be strengthened with deeper practical proof."
        )

    if top_prio_names or miss_names:
        gap_focus = top_prio_names or miss_names[:3]
        parts.append(
            f"The main areas where your profile does not yet show sufficient evidence are {_join_natural(gap_focus)}."
        )

    if edu_out:
        edu_statuses = {str(e.get("assessmentStatus") or "").upper() for e in edu_out}
        if edu_statuses == {"MET"}:
            parts.append("Your academic qualifications meet the target education expectations.")
        elif "PARTIAL_OR_IN_PROGRESS" in edu_statuses:
            parts.append("Your qualification comparison shows partial alignment or ongoing study (detailed on Page 3).")
    if exp_out:
        exp_statuses = {str(e.get("assessmentStatus") or "").upper() for e in exp_out}
        if exp_statuses == {"MET"}:
            parts.append("Your recorded experience satisfies the target duration expectation.")
        elif "PARTIAL" in exp_statuses or "STUDENT_DATA_UNAVAILABLE" in exp_statuses:
            parts.append("Additional practical or professional experience details would clarify experience readiness.")

    if unassessed_cnt > 0:
        parts.append(
            f"{unassessed_cnt} requirement(s) could not be reliably compared and were excluded from scoring."
        )
    if profile_type == "ROLE" and extended_cnt > 0:
        parts.append(
            f"{extended_cnt} additional lower-demand industry skill(s) are listed separately on Page 4 for reference."
        )

    return summary, " ".join(parts)


def _build_pdf_input(
    detail: AnalysisDetailResponse,
    report: AnalysisReportResponse,
    *,
    student_name: str | None = None,
    saved_rag_insights: list[dict[str, Any]] | None = None,
) -> PdfReportInput:
    summary = report.readinessSummary
    score_val = (
        summary.readinessScore
        if summary
        else (float(detail.readiness_percentage) if detail.readiness_percentage is not None else None)
    )
    gen_dt = report.generatedAt or detail.completed_at or detail.started_at
    if isinstance(gen_dt, datetime):
        gen_str = gen_dt.strftime("%d %b %Y")
    else:
        gen_str = datetime.now().strftime("%d %b %Y")

    extended_reqs = list(
        getattr(report, "extendedRequirements", None) or getattr(detail, "extended_requirements", None) or []
    )
    extended_ids = {str(e.get("requirementId")) for e in extended_reqs if e.get("requirementId")}

    skill_rows_by_req = {
        str(sr.industry_requirement_id): sr
        for sr in (getattr(detail, "skill_results", None) or [])
    }

    skills_out: list[dict[str, Any]] = []
    unassessed_out: list[dict[str, Any]] = []
    for se in report.skillExplanations:
        if se.industryRequirementId and str(se.industryRequirementId) in extended_ids:
            continue
        norm_st = (se.resultStatus or "").upper()
        sat = se.satisfaction
        if norm_st == "UNASSESSED":
            unassessed_out.append(
                {
                    "name": se.skillName,
                    "reason": "Could not be reliably compared with available information",
                }
            )
            continue
        if norm_st == "MISSING":
            bucket = "Missing"
        elif norm_st in ("MATCHED", "SATISFIED", "COVERED", "MET"):
            bucket = "Partial" if (sat is not None and sat < 0.999) else "Met"
        elif norm_st in ("PARTIALLY_COVERED", "PARTIAL", "DEFICIENT"):
            bucket = "Partial" if se.matchType not in ("NONE", None) else "Missing"
        else:
            bucket = "Missing"

        sr_row = skill_rows_by_req.get(str(se.industryRequirementId or ""))
        stu_expl, _ = format_student_skill_explanation(
            skill_name=se.skillName,
            result_status=se.resultStatus,
            match_type=se.matchType,
            matched_skill_name=se.matchedSkillName,
            required_proficiency=se.requiredProficiency,
            user_proficiency=se.userProficiency,
            proficiency_source=getattr(sr_row, "proficiency_source", None)
            if sr_row is not None
            else ("SELF_REPORTED" if "self-reported" in (se.explanation or "").lower() else None),
            evidence_confidence=se.evidenceConfidence,
            profile_type=detail.profile_type,
        )
        # Missing skills follow natural non-presumptuous wording on Page 2
        if bucket == "Missing":
            req_p = _format_proficiency_label(se.requiredProficiency)
            if req_p:
                stu_expl = (
                    f"Your current profile does not yet provide evidence of this skill (target expectation: {req_p})."
                )
            else:
                stu_expl = "Your current profile does not yet provide evidence of this skill."

        skills_out.append(
            {
                "name": se.skillName,
                "matchedName": se.matchedSkillName,
                "requiredProficiency": _format_proficiency_label(se.requiredProficiency),
                "userProficiency": _format_proficiency_label(se.userProficiency),
                "bucket": bucket,
                "explanation": stu_expl,
            }
        )

    satisfied_cnt = sum(1 for s in skills_out if s["bucket"] == "Met")
    partial_cnt = sum(1 for s in skills_out if s["bucket"] == "Partial")
    missing_cnt = sum(1 for s in skills_out if s["bucket"] == "Missing")
    assessable_cnt = len(skills_out)
    unassessed_cnt = len(unassessed_out)
    total_reqs = assessable_cnt + unassessed_cnt

    skill_expl_by_name = {se.skillName: se for se in report.skillExplanations}
    priorities_out: list[dict[str, Any]] = []
    seen_prio_names: set[str] = set()
    for p in sorted(report.priorityExplanations, key=lambda x: x.priorityRank):
        key = (p.skillName or "").strip().lower()
        if not key or key in seen_prio_names:
            continue
        seen_prio_names.add(key)
        se_match = skill_expl_by_name.get(p.skillName)
        p_expl = format_student_priority_explanation(
            rank=p.priorityRank,
            skill_name=p.skillName,
            result_status=se_match.resultStatus if se_match else "MISSING",
            match_type=se_match.matchType if se_match else "NONE",
            matched_skill_name=se_match.matchedSkillName if se_match else None,
            required_proficiency=p.requiredProficiency,
            user_proficiency=p.userProficiency,
            proficiency_source="SELF_REPORTED"
            if se_match and "self-reported" in (se_match.explanation or "").lower()
            else None,
            evidence_confidence=se_match.evidenceConfidence if se_match else None,
            profile_type=detail.profile_type,
            demand_weight=p.demandWeight,
        )
        priorities_out.append(
            {
                "rank": p.priorityRank,
                "skillName": p.skillName,
                "requiredProficiency": _format_proficiency_label(p.requiredProficiency),
                "userProficiency": _format_proficiency_label(p.userProficiency),
                "demandWeight": p.demandWeight,
                "explanation": p_expl,
                "advice": _derive_priority_advice(p.model_dump()),
            }
        )

    raw_edu = [
        {
            **ea.model_dump(),
            "explanation": humanize_legacy_student_text(ea.explanation),
        }
        for ea in report.educationAssessments
    ]
    edu_out = _consolidate_education_assessments(raw_edu)

    exp_out = [
        {
            **xa.model_dump(),
            "explanation": humanize_legacy_student_text(xa.explanation),
        }
        for xa in report.experienceAssessments
    ]

    # Prefer a saved, validated AI overall explanation; never label deterministic prose as AI
    rag_items = list(saved_rag_insights or [])
    overall_ai = next(
        (
            r
            for r in rag_items
            if str(r.get("label") or "") in ("Overall Assessment", "Vacancy Assessment")
            and not bool(r.get("is_fallback"))
            and (str(r.get("summary") or "").strip() or str(r.get("explanation") or "").strip())
        ),
        None,
    )
    edu_ai = next(
        (
            r
            for r in rag_items
            if str(r.get("label") or "") == "Education Context" and not bool(r.get("is_fallback"))
        ),
        None,
    )
    exp_ai = next(
        (
            r
            for r in rag_items
            if str(r.get("label") or "") == "Experience Context" and not bool(r.get("is_fallback"))
        ),
        None,
    )

    role_name = report.roleName or detail.role_name or "Target Role"
    profile_type = (detail.profile_type or "ROLE").upper()
    det_summary, det_expl = _build_deterministic_overall_copy(
        role_name=role_name,
        profile_type=profile_type,
        score_val=score_val,
        skills_out=skills_out,
        priorities_out=priorities_out,
        unassessed_cnt=unassessed_cnt,
        extended_cnt=len(extended_reqs),
        edu_out=edu_out,
        exp_out=exp_out,
    )

    if overall_ai is not None:
        overall_summary = humanize_legacy_student_text(str(overall_ai.get("summary") or "")) or det_summary
        overall_explanation = humanize_legacy_student_text(str(overall_ai.get("explanation") or "")) or det_expl
        overall_is_ai = True
        overall_steps = [
            humanize_legacy_student_text(str(s))
            for s in (overall_ai.get("practical_next_steps") or [])
            if str(s).strip()
        ]
    else:
        overall_summary = det_summary
        overall_explanation = det_expl
        overall_is_ai = False
        overall_steps = [p["advice"] for p in priorities_out[:3] if p.get("advice")]

    return PdfReportInput(
        analysis_id=str(detail.analysis_id),
        role_name=role_name,
        profile_type=profile_type,
        career_level=detail.career_level,
        student_name=student_name,
        generated_date=gen_str,
        readiness_score=score_val,
        tier=summary.tier if summary else "Readiness Assessment",
        interpretation=humanize_legacy_student_text(summary.interpretation)
        if summary and summary.interpretation
        else None,
        overall_summary=overall_summary,
        overall_explanation=overall_explanation,
        overall_is_ai=overall_is_ai,
        overall_next_steps=overall_steps,
        total_requirements=total_reqs,
        assessable_requirements=assessable_cnt,
        unassessed_count=unassessed_cnt,
        satisfied_count=satisfied_cnt,
        partial_count=partial_cnt,
        missing_count=missing_cnt,
        skills=skills_out,
        unassessed_skills=unassessed_out,
        priorities=priorities_out,
        education_assessments=edu_out,
        experience_assessments=exp_out,
        extended_requirements=extended_reqs,
        education_ai_insight=edu_ai,
        experience_ai_insight=exp_ai,
    )


def _draw_section_header(
    pdf: _PdfCanvas,
    title: str,
    subtitle: str,
    *,
    min_follow_h: float = 44.0,
) -> None:
    pdf.ensure_space(24.0 + min_follow_h)
    pdf.text(MARGIN_L, pdf.y, title.upper(), font_size=9.8, bold=True, color="#141413")
    if subtitle:
        sw = _measure_text(subtitle, 8.0, bold=False)
        pdf.text(PAGE_W - MARGIN_R - sw, pdf.y, subtitle, font_size=8.0, bold=False, color="#5c5a55")
    pdf.line(MARGIN_L, pdf.y - 5.0, PAGE_W - MARGIN_R, pdf.y - 5.0, color="#d8d3c8", width=0.8)
    pdf.y -= 18.0


def _draw_page_kicker(pdf: _PdfCanvas, section_tag: str, page_title: str) -> None:
    pdf.pill(MARGIN_L, pdf.y - 12.0, section_tag, bg="#efe8ff", fg="#4a2fd0", font_size=7.2)
    pdf.text(MARGIN_L, pdf.y - 30.0, page_title, font_size=14.0, bold=True, color="#141413")
    pdf.line(MARGIN_L, pdf.y - 38.0, PAGE_W - MARGIN_R, pdf.y - 38.0, color="#e4dfd5", width=0.9)
    pdf.y -= 52.0


def _render_page1_summary(pdf: _PdfCanvas, data: PdfReportInput) -> None:
    # Target Header Banner
    title_lines = _wrap_text(data.role_name, CONTENT_W - 40.0, 17.0, bold=True)
    banner_h = 28.0 + max(1, len(title_lines)) * 21.0 + 36.0
    pdf.ensure_space(banner_h)
    top_y = pdf.y
    pdf.rect(MARGIN_L, top_y - banner_h, CONTENT_W, banner_h, fill="#17161d", stroke="#17161d", radius=10.0)
    pdf.pill(
        MARGIN_L + 14.0,
        top_y - 24.0,
        "Vacancy-Specific Analysis" if data.profile_type == "VACANCY" else "Industry Career Role Analysis",
        bg="#d0ffa4",
        fg="#17161d",
        font_size=7.2,
    )
    cy = top_y - 44.0
    for ln in title_lines:
        pdf.text(MARGIN_L + 14.0, cy, ln, font_size=17.0, bold=True, color="#ffffff")
        cy -= 20.0
    meta_parts = [f"Career Level: {_format_career_level_label(data.career_level)}"]
    if data.student_name:
        meta_parts.append(f"Candidate: {data.student_name}")
    meta_parts.append(f"Assessment Date: {data.generated_date}")
    pdf.text(MARGIN_L + 14.0, top_y - banner_h + 12.0, "   |   ".join(meta_parts), font_size=8.3, color="#d8d3c8")
    pdf.y = top_y - banner_h - 14.0

    # Score Hero + Reconciled Metric Tiles
    score_str = f"{round(data.readiness_score)}%" if data.readiness_score is not None else "N/A"
    interp_text = data.interpretation or (
        f"Evaluated against {data.assessable_requirements} core requirement(s) for this target."
    )
    interp_lines = _wrap_text(interp_text, CONTENT_W - 154.0, 8.6)
    hero_h = max(106.0, 44.0 + len(interp_lines) * 12.0 + 44.0)
    pdf.ensure_space(hero_h + 10.0)
    ov_top = pdf.y
    pdf.rect(MARGIN_L, ov_top - hero_h, CONTENT_W, hero_h, fill="#f8f6f2", stroke="#e4dfd5", radius=8.0)

    score_box_w = 114.0
    pdf.rect(MARGIN_L + 10.0, ov_top - hero_h + 10.0, score_box_w, hero_h - 20.0, fill="#ffffff", stroke="#d8c7ff", radius=7.0)
    sw = _measure_text(score_str, 24.0, bold=True)
    pdf.text(MARGIN_L + 10.0 + (score_box_w - sw) / 2.0, ov_top - 38.0, score_str, font_size=24.0, bold=True, color="#5b3df5")
    lbl_sw = _measure_text("SKILL READINESS", 6.8, bold=True)
    pdf.text(MARGIN_L + 10.0 + (score_box_w - lbl_sw) / 2.0, ov_top - 50.0, "SKILL READINESS", font_size=6.8, bold=True, color="#5c5a55")
    tier_lines = _wrap_text(data.tier, score_box_w - 10.0, 7.8, bold=True)
    ty = ov_top - 66.0
    for tline in tier_lines[:2]:
        tw = _measure_text(tline, 7.8, bold=True)
        pdf.text(MARGIN_L + 10.0 + (score_box_w - tw) / 2.0, ty, tline, font_size=7.8, bold=True, color="#4a2fd0")
        ty -= 10.5

    rx = MARGIN_L + score_box_w + 22.0
    rw = CONTENT_W - score_box_w - 34.0
    pdf.text(rx, ov_top - 22.0, "Score Interpretation", font_size=9.2, bold=True, color="#141413")
    pdf.wrapped_text(rx, ov_top - 36.0, interp_text, max_width=rw, font_size=8.6, leading=12.0, color="#46433c")

    # 4 compact metric pills along bottom of right column
    tile_gap = 7.0
    tile_w = (rw - tile_gap * 3) / 4.0
    tile_y = ov_top - hero_h + 12.0
    tile_specs = [
        (str(data.assessable_requirements), "Core Scored", "#ffffff", "#d8c7ff", "#4a2fd0"),
        (str(data.satisfied_count), "Demonstrated", "#f4fbf6", "#b7e4c4", "#14592f"),
        (str(data.partial_count), "Partial", "#fffbf0", "#f2d48f", "#6e4500"),
        (str(data.missing_count), "Not Yet Shown", "#fdf2f2", "#eabebe", "#842a2a"),
    ]
    for idx, (val_str, cap_str, tbg, tstroke, tfg) in enumerate(tile_specs):
        tx = rx + idx * (tile_w + tile_gap)
        pdf.rect(tx, tile_y, tile_w, 34.0, fill=tbg, stroke=tstroke, radius=5.0)
        pdf.text(tx + 8.0, tile_y + 18.0, val_str, font_size=12.0, bold=True, color=tfg)
        pdf.text(tx + 8.0, tile_y + 6.5, cap_str, font_size=6.8, bold=True, color="#5c5a55")

    pdf.y = ov_top - hero_h - 14.0

    # Overall Assessment Explanation (AI-grounded when saved, deterministic snapshot otherwise)
    _draw_section_header(
        pdf,
        "Overall Readiness Assessment",
        "AI-grounded insight" if data.overall_is_ai else "Saved snapshot summary",
        min_follow_h=60.0,
    )
    sum_lines = _wrap_text(data.overall_summary, CONTENT_W - 24.0, 9.0, bold=True)
    exp_lines = _wrap_text(data.overall_explanation, CONTENT_W - 24.0, 8.5)
    badge_txt = "AI-Grounded Summary" if data.overall_is_ai else "Assessment Summary"
    card_h = 30.0 + len(sum_lines) * 12.2 + len(exp_lines) * 11.6 + 10.0
    pdf.ensure_space(card_h + 8.0)
    cy = pdf.y
    pdf.rect(
        MARGIN_L,
        cy - card_h,
        CONTENT_W,
        card_h,
        fill="#faf8ff" if data.overall_is_ai else "#ffffff",
        stroke="#d8c7ff" if data.overall_is_ai else "#e4dfd5",
        radius=7.0,
    )
    pdf.pill(
        MARGIN_L + 12.0,
        cy - 20.0,
        badge_txt,
        bg="#efe8ff" if data.overall_is_ai else "#f4f2ee",
        fg="#4a2fd0" if data.overall_is_ai else "#46433c",
        font_size=7.2,
    )
    ny = pdf.wrapped_text(
        MARGIN_L + 12.0,
        cy - 34.0,
        data.overall_summary,
        max_width=CONTENT_W - 24.0,
        font_size=9.0,
        leading=12.2,
        bold=True,
        color="#141413",
    )
    pdf.wrapped_text(
        MARGIN_L + 12.0,
        ny - 3.0,
        data.overall_explanation,
        max_width=CONTENT_W - 24.0,
        font_size=8.5,
        leading=11.6,
        color="#46433c",
    )
    pdf.y = cy - card_h - 14.0

    # Key Strengths & Top Development Areas Side-by-Side
    strength_items = [s["name"] for s in data.skills if s["bucket"] == "Met"][:5]
    if not strength_items:
        strength_items = [f"{s['name']} (partial)" for s in data.skills if s["bucket"] == "Partial"][:5]
    dev_items = [p["skillName"] for p in data.priorities[:5]]
    if not dev_items:
        dev_items = [s["name"] for s in data.skills if s["bucket"] == "Missing"][:5]

    col_gap = 12.0
    col_w = (CONTENT_W - col_gap) / 2.0
    str_lines = (
        [f"- {name}" for name in strength_items]
        if strength_items
        else ["No matched skills were recorded in this snapshot yet."]
    )
    dev_lines = (
        [f"- {name}" for name in dev_items]
        if dev_items
        else ["All scored requirements currently meet the benchmark."]
    )
    wrapped_str = [ln for item in str_lines for ln in _wrap_text(item, col_w - 22.0, 8.3)]
    wrapped_dev = [ln for item in dev_lines for ln in _wrap_text(item, col_w - 22.0, 8.3)]
    panel_h = max(84.0, 32.0 + max(len(wrapped_str), len(wrapped_dev)) * 12.0 + 10.0)

    pdf.ensure_space(panel_h + 12.0)
    py = pdf.y
    # Strengths Card
    pdf.rect(MARGIN_L, py - panel_h, col_w, panel_h, fill="#f4fbf6", stroke="#b7e4c4", radius=7.0)
    pdf.text(MARGIN_L + 11.0, py - 17.0, "KEY STRENGTHS", font_size=8.5, bold=True, color="#14592f")
    ly = py - 33.0
    for ln in wrapped_str:
        pdf.text(MARGIN_L + 11.0, ly, ln, font_size=8.3, color="#141413")
        ly -= 12.0

    # Development Areas Card
    dx = MARGIN_L + col_w + col_gap
    pdf.rect(dx, py - panel_h, col_w, panel_h, fill="#fffbf0", stroke="#f2d48f", radius=7.0)
    pdf.text(dx + 11.0, py - 17.0, "MOST IMPORTANT DEVELOPMENT AREAS", font_size=8.5, bold=True, color="#6e4500")
    ry = py - 33.0
    for ln in wrapped_dev:
        pdf.text(dx + 11.0, ry, ln, font_size=8.3, color="#141413")
        ry -= 12.0

    pdf.y = py - panel_h - 10.0


def _render_skill_group(
    pdf: _PdfCanvas,
    title: str,
    skills: list[dict[str, Any]],
    *,
    empty_msg: str,
    badge_label: str,
    badge_bg: str,
    badge_fg: str,
) -> None:
    _draw_section_header(
        pdf,
        title,
        f"{len(skills)} skill(s)",
        min_follow_h=44.0,
    )
    if not skills:
        lines = _wrap_text(empty_msg, CONTENT_W - 24.0, 8.3)
        bh = 16.0 + len(lines) * 11.5
        pdf.ensure_space(bh + 8.0)
        pdf.rect(MARGIN_L, pdf.y - bh, CONTENT_W, bh, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
        pdf.wrapped_text(MARGIN_L + 12.0, pdf.y - 13.0, empty_msg, max_width=CONTENT_W - 24.0, font_size=8.3, color="#5c5a55")
        pdf.y -= bh + 10.0
        return

    for sk in skills:
        name = sk["name"]
        meta_bits: list[str] = []
        if sk.get("userProficiency"):
            meta_bits.append(f"Recorded level: {sk['userProficiency']}")
        if sk.get("requiredProficiency"):
            meta_bits.append(f"Target expectation: {sk['requiredProficiency']}")
        if sk.get("matchedName") and sk["matchedName"].strip().lower() != name.strip().lower():
            meta_bits.append(f"Matched profile skill: {sk['matchedName']}")
        meta_line = "   |   ".join(meta_bits)

        expl_lines = _wrap_text(sk.get("explanation") or "", CONTENT_W - 22.0, 8.2)
        meta_lines = _wrap_text(meta_line, CONTENT_W - 22.0, 7.6) if meta_line else []
        card_h = (
            26.0
            + (len(meta_lines) * 10.2 + 2.0 if meta_lines else 0.0)
            + len(expl_lines) * 11.2
            + 8.0
        )
        pdf.ensure_space(card_h + 6.0)
        cy = pdf.y
        pdf.rect(MARGIN_L, cy - card_h, CONTENT_W, card_h, fill="#ffffff", stroke="#e4dfd5", radius=6.0)
        pdf.text(MARGIN_L + 10.0, cy - 15.0, name, font_size=9.2, bold=True, color="#141413")
        pw = _measure_text(badge_label, 7.3, bold=True) + 12.0
        pdf.pill(PAGE_W - MARGIN_R - pw - 10.0, cy - 18.0, badge_label, bg=badge_bg, fg=badge_fg, font_size=7.3)
        ny = cy - 28.0
        if meta_line:
            ny = pdf.wrapped_text(
                MARGIN_L + 10.0,
                ny,
                meta_line,
                max_width=CONTENT_W - 22.0,
                font_size=7.6,
                leading=10.2,
                color="#5c5a55",
            )
            ny -= 2.0
        pdf.wrapped_text(
            MARGIN_L + 10.0,
            ny,
            sk.get("explanation") or "",
            max_width=CONTENT_W - 22.0,
            font_size=8.2,
            leading=11.2,
            color="#46433c",
        )
        pdf.y = cy - card_h - 6.0

    pdf.y -= 6.0


def _render_page2_skills(pdf: _PdfCanvas, data: PdfReportInput) -> None:
    pdf.new_page()
    _draw_page_kicker(pdf, "Skill Assessment", "Core Skill Breakdown & Learning Priorities")

    met_skills = [s for s in data.skills if s["bucket"] == "Met"]
    partial_skills = [s for s in data.skills if s["bucket"] == "Partial"]
    missing_skills = [s for s in data.skills if s["bucket"] == "Missing"]

    _render_skill_group(
        pdf,
        "Demonstrated Skills",
        met_skills,
        empty_msg="No fully demonstrated core skills were recorded in this snapshot.",
        badge_label="Demonstrated",
        badge_bg="#dcf5e3",
        badge_fg="#14592f",
    )
    _render_skill_group(
        pdf,
        "Partially Demonstrated Skills",
        partial_skills,
        empty_msg="No partially demonstrated core skills were flagged.",
        badge_label="Partially demonstrated",
        badge_bg="#ffefc7",
        badge_fg="#6e4500",
    )
    _render_skill_group(
        pdf,
        "Skills Not Yet Demonstrated",
        missing_skills,
        empty_msg="All scored core requirements are currently covered in your profile.",
        badge_label="Not yet demonstrated",
        badge_bg="#f7e0e0",
        badge_fg="#842a2a",
    )

    if data.priorities:
        _draw_section_header(
            pdf,
            "Priority Learning Recommendations",
            f"Top {len(data.priorities)} area(s)",
            min_follow_h=44.0,
        )
        col_gap = 10.0
        col_w = (CONTENT_W - col_gap) / 2.0
        for idx in range(0, len(data.priorities), 2):
            row_items = data.priorities[idx : idx + 2]
            item_heights: list[float] = []
            for itm in row_items:
                why_lines = _wrap_text(itm.get("explanation") or "", col_w - 20.0, 7.8)
                adv_lines = _wrap_text(itm.get("advice") or "", col_w - 20.0, 8.0)
                h = 24.0 + len(why_lines) * 10.4 + (4.0 if why_lines else 0.0) + len(adv_lines) * 10.8 + 8.0
                item_heights.append(max(h, 48.0))
            row_h = max(item_heights)
            pdf.ensure_space(row_h + 8.0)
            ry = pdf.y
            for col_i, itm in enumerate(row_items):
                cx = MARGIN_L + col_i * (col_w + col_gap)
                pdf.rect(cx, ry - row_h, col_w, row_h, fill="#ffffff", stroke="#e4dfd5", radius=6.0)
                pdf.pill(cx + 8.0, ry - 18.0, f"#{itm['rank']}", bg="#efe8ff", fg="#4a2fd0", font_size=7.4)
                pdf.text(cx + 36.0, ry - 14.5, str(itm["skillName"]), font_size=9.0, bold=True, color="#141413")
                ny = ry - 28.0
                if itm.get("explanation"):
                    ny = pdf.wrapped_text(
                        cx + 10.0,
                        ny,
                        itm["explanation"],
                        max_width=col_w - 20.0,
                        font_size=7.8,
                        leading=10.4,
                        color="#5c5a55",
                    )
                    ny -= 3.0
                pdf.wrapped_text(
                    cx + 10.0,
                    ny,
                    itm.get("advice") or "",
                    max_width=col_w - 20.0,
                    font_size=8.0,
                    leading=10.8,
                    color="#141413",
                )
            pdf.y = ry - row_h - 8.0


def _render_page3_education_and_experience(pdf: _PdfCanvas, data: PdfReportInput) -> None:
    pdf.new_page()
    _draw_page_kicker(pdf, "Background Assessment", "Education & Professional Experience")

    # Section A: Education & Qualifications
    _draw_section_header(
        pdf,
        "Education & Qualifications",
        "Assessed separately from skill readiness score",
        min_follow_h=48.0,
    )
    if not data.education_assessments:
        msg = "No academic qualification requirements were specified for this target."
        pdf.ensure_space(34.0)
        pdf.rect(MARGIN_L, pdf.y - 28.0, CONTENT_W, 28.0, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
        pdf.text(MARGIN_L + 12.0, pdf.y - 17.0, msg, font_size=8.4, color="#5c5a55")
        pdf.y -= 38.0
    else:
        for edu in data.education_assessments:
            req_name = edu.get("displayTitle") or resolve_qualification_name(edu.get("requiredQualificationLevel"))
            if req_name == UNSPECIFIED_QUALIFICATION_LABEL:
                req_name = "Education requirement"
            req_comp = edu.get("completionRequirement")
            req_comp_lbl = (
                req_comp
                if isinstance(req_comp, str) and " / " in req_comp
                else (format_completion_status(req_comp) or "Not specified")
            )
            fields = edu.get("acceptedFieldsList") or [
                f.strip() for f in (edu.get("acceptedFields") or []) if f and f.strip()
            ]
            stu_name = resolve_qualification_name(edu.get("matchedStudentQualification"))
            stu_comp = format_completion_status(edu.get("matchedStudentCompletionStatus"))
            stu_field = edu.get("matchedStudentField")
            status_raw = str(edu.get("assessmentStatus") or "").upper()
            status_label = _education_status_label(status_raw)
            level_comp_txt = _education_level_comparison_text(edu.get("qualificationMatch"))

            if status_raw == "STUDENT_DATA_UNAVAILABLE":
                cand_summary = "No academic qualification recorded in your profile"
                comp_summary = f"Target condition: {req_comp_lbl}"
            else:
                cand_base = stu_name if stu_name != UNSPECIFIED_QUALIFICATION_LABEL else "Recorded qualification"
                if stu_field:
                    cand_base += f" in {stu_field}"
                cand_summary = cand_base
                comp_summary = (
                    f"Candidate: {stu_comp or 'Not specified'}  |  Target condition: {req_comp_lbl}"
                )

            field_rows = [
                f"Target qualification: {req_name}" + (f" (Accepted fields: {', '.join(fields)})" if fields else ""),
                f"Candidate qualification: {cand_summary}",
                f"Qualification-level comparison: {level_comp_txt}",
                f"Completion status: {comp_summary}",
            ]
            expl_text = edu.get("explanation") or ""
            wrapped_meta = [ln for row in field_rows for ln in _wrap_text(row, CONTENT_W - 24.0, 7.9)]
            expl_lines = _wrap_text(expl_text, CONTENT_W - 24.0, 8.3)
            card_h = 28.0 + len(wrapped_meta) * 10.6 + 6.0 + len(expl_lines) * 11.4 + 10.0

            pdf.ensure_space(card_h + 8.0)
            cy = pdf.y
            pdf.rect(MARGIN_L, cy - card_h, CONTENT_W, card_h, fill="#ffffff", stroke="#e4dfd5", radius=7.0)
            pdf.text(MARGIN_L + 11.0, cy - 16.0, req_name, font_size=9.4, bold=True, color="#141413")
            pw = _measure_text(status_label, 7.3, bold=True) + 12.0
            pill_bg = (
                "#dcf5e3"
                if status_raw == "MET"
                else "#ffefc7"
                if "PARTIAL" in status_raw
                else "#f7e0e0"
                if status_raw == "NOT_MET"
                else "#ebe9e3"
            )
            pill_fg = (
                "#14592f"
                if status_raw == "MET"
                else "#6e4500"
                if "PARTIAL" in status_raw
                else "#842a2a"
                if status_raw == "NOT_MET"
                else "#46433c"
            )
            pdf.pill(PAGE_W - MARGIN_R - pw - 11.0, cy - 19.0, status_label, bg=pill_bg, fg=pill_fg, font_size=7.3)

            ny = cy - 30.0
            for ln in wrapped_meta:
                pdf.text(MARGIN_L + 11.0, ny, ln, font_size=7.9, color="#5c5a55")
                ny -= 10.6
            pdf.wrapped_text(
                MARGIN_L + 11.0,
                ny - 4.0,
                expl_text,
                max_width=CONTENT_W - 24.0,
                font_size=8.3,
                leading=11.4,
                color="#141413",
            )
            pdf.y = cy - card_h - 8.0

    if data.education_ai_insight:
        ai_txt = humanize_legacy_student_text(str(data.education_ai_insight.get("explanation") or ""))
        if ai_txt:
            ai_lines = _wrap_text(ai_txt, CONTENT_W - 24.0, 8.0)
            ah = 26.0 + len(ai_lines) * 10.8
            pdf.ensure_space(ah + 8.0)
            pdf.rect(MARGIN_L, pdf.y - ah, CONTENT_W, ah, fill="#faf8ff", stroke="#d8c7ff", radius=6.0)
            pdf.text(MARGIN_L + 11.0, pdf.y - 14.0, "Saved AI Education Note", font_size=8.0, bold=True, color="#4a2fd0")
            pdf.wrapped_text(MARGIN_L + 11.0, pdf.y - 25.0, ai_txt, max_width=CONTENT_W - 24.0, font_size=8.0, leading=10.8, color="#46433c")
            pdf.y -= ah + 10.0

    pdf.y -= 6.0

    # Section B: Experience
    _draw_section_header(
        pdf,
        "Experience",
        "Assessed separately from skill readiness score",
        min_follow_h=48.0,
    )
    if not data.experience_assessments:
        msg = "No experience requirements were specified for this target."
        pdf.ensure_space(34.0)
        pdf.rect(MARGIN_L, pdf.y - 28.0, CONTENT_W, 28.0, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
        pdf.text(MARGIN_L + 12.0, pdf.y - 17.0, msg, font_size=8.4, color="#5c5a55")
        pdf.y -= 38.0
    else:
        for exp in data.experience_assessments:
            req_dur = (
                format_duration_months(exp.get("requiredMonths"))
                or format_duration_years(exp.get("minimumYears"))
                or "No fixed duration specified"
            )
            qual_dur = format_duration_months(exp.get("qualifyingMonths")) or "0 months recorded"
            ev_list = exp.get("evidence") or []
            ev_rows: list[str] = []
            for ev in ev_list:
                pos = ev.get("position") or "Recorded role"
                etype = format_experience_type(ev.get("experienceType"))
                cdur = format_duration_months(ev.get("countedMonths")) or "0 months"
                if ev.get("isExcluded"):
                    excl_note = humanize_legacy_student_text(ev.get("exclusionReason"))
                    ev_rows.append(
                        f"- {pos} ({etype}): Not counted ({excl_note})"
                        if excl_note
                        else f"- {pos} ({etype}): Not counted toward professional experience"
                    )
                else:
                    ev_rows.append(f"- {pos} ({etype}): {cdur} counted")

            status_raw = str(exp.get("assessmentStatus") or "").upper()
            status_label = {
                "MET": "Meets requirement",
                "PARTIAL": "Partially meets",
                "NOT_MET": "Experience gap",
                "RELEVANCE_UNCLEAR": "Relevance unclear",
                "NO_RECORDED_EXPERIENCE": "No experience recorded",
                "STUDENT_DATA_UNAVAILABLE": "Not available",
            }.get(status_raw, status_raw.replace("_", " ").title() or "Reviewed")

            meta_rows = [
                f"Target experience requirement: {req_dur}",
                f"Qualifying experience counted: {qual_dur}",
            ]
            expl_text = exp.get("explanation") or ""
            wrapped_meta = [ln for r in meta_rows for ln in _wrap_text(r, CONTENT_W - 24.0, 8.0)]
            wrapped_ev = (
                [ln for r in ev_rows for ln in _wrap_text(r, CONTENT_W - 24.0, 7.8)]
                if ev_rows
                else _wrap_text("Relevant experience records: None recorded in your snapshot.", CONTENT_W - 24.0, 7.8)
            )
            expl_lines = _wrap_text(expl_text, CONTENT_W - 24.0, 8.3)
            card_h = (
                28.0
                + len(wrapped_meta) * 10.8
                + 14.0
                + len(wrapped_ev) * 10.5
                + 6.0
                + len(expl_lines) * 11.4
                + 10.0
            )
            pdf.ensure_space(card_h + 8.0)
            cy = pdf.y
            pdf.rect(MARGIN_L, cy - card_h, CONTENT_W, card_h, fill="#ffffff", stroke="#e4dfd5", radius=7.0)
            pdf.text(MARGIN_L + 11.0, cy - 16.0, "Professional & Practical Experience", font_size=9.3, bold=True, color="#141413")
            pw = _measure_text(status_label, 7.3, bold=True) + 12.0
            pill_bg = (
                "#dcf5e3"
                if status_raw == "MET"
                else "#ffefc7"
                if status_raw in ("PARTIAL", "RELEVANCE_UNCLEAR")
                else "#f7e0e0"
            )
            pill_fg = (
                "#14592f"
                if status_raw == "MET"
                else "#6e4500"
                if status_raw in ("PARTIAL", "RELEVANCE_UNCLEAR")
                else "#842a2a"
            )
            pdf.pill(PAGE_W - MARGIN_R - pw - 11.0, cy - 19.0, status_label, bg=pill_bg, fg=pill_fg, font_size=7.3)

            ny = cy - 30.0
            for ln in wrapped_meta:
                pdf.text(MARGIN_L + 11.0, ny, ln, font_size=8.0, color="#5c5a55")
                ny -= 10.8
            ny -= 2.0
            pdf.text(MARGIN_L + 11.0, ny, "Relevant Experience Records Considered:", font_size=7.9, bold=True, color="#141413")
            ny -= 11.0
            for ln in wrapped_ev:
                pdf.text(MARGIN_L + 11.0, ny, ln, font_size=7.8, color="#5c5a55")
                ny -= 10.5
            pdf.wrapped_text(
                MARGIN_L + 11.0,
                ny - 4.0,
                expl_text,
                max_width=CONTENT_W - 24.0,
                font_size=8.3,
                leading=11.4,
                color="#141413",
            )
            pdf.y = cy - card_h - 8.0


def _render_name_list_block(
    pdf: _PdfCanvas,
    items: list[str],
    *,
    intro_text: str,
    fill: str = "#f8f6f2",
) -> None:
    intro_lines = _wrap_text(intro_text, CONTENT_W - 24.0, 8.2)
    intro_h = 16.0 + len(intro_lines) * 11.0
    pdf.ensure_space(intro_h + 6.0)
    pdf.rect(MARGIN_L, pdf.y - intro_h, CONTENT_W, intro_h, fill=fill, stroke="#e4dfd5", radius=6.0)
    pdf.wrapped_text(MARGIN_L + 12.0, pdf.y - 12.5, intro_text, max_width=CONTENT_W - 24.0, font_size=8.2, leading=11.0, color="#46433c")
    pdf.y -= intro_h + 6.0

    if not items:
        return

    # Flow items in two clean columns per row so long lists paginate seamlessly without crowding Page 4
    col_gap = 12.0
    col_w = (CONTENT_W - col_gap - 24.0) / 2.0
    row_lines: list[tuple[list[str], list[str]]] = []
    for idx in range(0, len(items), 2):
        left_w = _wrap_text(f"- {items[idx]}", col_w, 8.1)
        right_w = _wrap_text(f"- {items[idx + 1]}", col_w, 8.1) if idx + 1 < len(items) else []
        row_lines.append((left_w, right_w))

    for l_lines, r_lines in row_lines:
        rh = max(len(l_lines), len(r_lines), 1) * 11.2 + 4.0
        pdf.ensure_space(rh + 4.0)
        ry = pdf.y
        cy = ry
        for ln in l_lines:
            pdf.text(MARGIN_L + 10.0, cy - 9.0, ln, font_size=8.1, color="#141413")
            cy -= 11.2
        cy = ry
        for ln in r_lines:
            pdf.text(MARGIN_L + 14.0 + col_w + col_gap, cy - 9.0, ln, font_size=8.1, color="#141413")
            cy -= 11.2
        pdf.y = ry - rh


def _render_page4_additional_info(pdf: _PdfCanvas, data: PdfReportInput) -> None:
    pdf.new_page()
    _draw_page_kicker(pdf, "Additional Information", "Scope Reconciliation, Excluded Requirements & Advisory Note")

    # 1. Explicit 3-category scope reconciliation cards
    extended_cnt = len(data.extended_requirements)
    _draw_section_header(
        pdf,
        "Requirement Scope Summary",
        "All snapshot categories accounted for",
        min_follow_h=64.0,
    )
    box_gap = 8.0
    box_w = (CONTENT_W - box_gap * 2) / 3.0
    boxes = [
        (
            "1. Included in Score",
            str(data.assessable_requirements),
            f"{data.satisfied_count} demonstrated, {data.partial_count} partial, {data.missing_count} not yet shown.",
            "#faf8ff",
            "#d8c7ff",
            "#4a2fd0",
        ),
        (
            "2. Excluded (Not Assessable)",
            str(data.unassessed_count),
            "Reliable comparison was not possible; not counted as missing.",
            "#f8f6f2",
            "#e4dfd5",
            "#46433c",
        ),
        (
            "3. Additional Industry Skills",
            str(extended_cnt),
            "Lower-demand role skills kept for reference only; not scored."
            if data.profile_type == "ROLE"
            else "Not applicable to vacancy analysis (all posted skills scored).",
            "#f8f6f2",
            "#e4dfd5",
            "#46433c",
        ),
    ]
    bh = 74.0
    pdf.ensure_space(bh + 12.0)
    by = pdf.y
    for i, (btitle, bval, bdesc, bfill, bstroke, bfg) in enumerate(boxes):
        bx = MARGIN_L + i * (box_w + box_gap)
        pdf.rect(bx, by - bh, box_w, bh, fill=bfill, stroke=bstroke, radius=6.0)
        pdf.text(bx + 9.0, by - 14.0, btitle, font_size=7.6, bold=True, color="#141413")
        pdf.text(bx + 9.0, by - 31.0, bval, font_size=15.0, bold=True, color=bfg)
        pdf.wrapped_text(bx + 9.0, by - 44.0, bdesc, max_width=box_w - 18.0, font_size=7.2, leading=9.8, color="#5c5a55")
    pdf.y = by - bh - 14.0

    # 2. Requirements Excluded Because Reliable Comparison Was Not Possible
    un_names = [str(u.get("name") or "") for u in data.unassessed_skills if u.get("name")]
    _draw_section_header(
        pdf,
        "Requirements Not Included in Score",
        f"{data.unassessed_count} could not be assessed",
        min_follow_h=44.0,
    )
    if data.unassessed_count == 0 and not un_names:
        empty_note = "All core requirements for this target had sufficient details to be included in your score."
        pdf.ensure_space(34.0)
        pdf.rect(MARGIN_L, pdf.y - 28.0, CONTENT_W, 28.0, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
        pdf.text(MARGIN_L + 12.0, pdf.y - 17.0, empty_note, font_size=8.2, color="#5c5a55")
        pdf.y -= 36.0
    else:
        un_intro = (
            "These requirements were excluded from your readiness score because reliable comparison information "
            "was unavailable. They are not counted as missing skills:"
        )
        if not un_names and data.unassessed_count > 0:
            un_intro += f" ({data.unassessed_count} requirement(s) did not preserve individual titles in this historical snapshot.)"
        _render_name_list_block(pdf, un_names, intro_text=un_intro)
        pdf.y -= 10.0

    # 3. Additional Lower-Demand Industry Skills (Extended Policy)
    ext_names = [
        str(e.get("standardName") or e.get("skillId") or "")
        for e in data.extended_requirements
        if e.get("standardName") or e.get("skillId")
    ]
    _draw_section_header(
        pdf,
        "Additional Industry Skills (Not Included in Readiness Score)",
        f"{len(ext_names)} additional skill(s)",
        min_follow_h=44.0,
    )
    if not ext_names:
        ext_empty = (
            "All posted requirements for this job vacancy were included directly in your readiness score."
            if data.profile_type == "VACANCY"
            else "No lower-demand extended industry skills were outside the primary core set for this role."
        )
        pdf.ensure_space(34.0)
        pdf.rect(MARGIN_L, pdf.y - 28.0, CONTENT_W, 28.0, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
        pdf.text(MARGIN_L + 12.0, pdf.y - 17.0, ext_empty, font_size=8.2, color="#5c5a55")
        pdf.y -= 36.0
    else:
        ext_intro = (
            "For career role benchmarks, Skillaro scores the highest-demand core skills so lower-frequency skills do not "
            "dilute your readiness score. The following additional skills appear in the broader industry profile:"
        )
        _render_name_list_block(pdf, ext_names, intro_text=ext_intro)
        pdf.y -= 10.0

    # 4. Methodology & Advisory Note
    adv_text = (
        "Methodology & Advisory Note: Your skill readiness score reflects how closely your recorded skills and supporting "
        "evidence match the high-demand core requirements of this career role (or every posted requirement for a vacancy). "
        "Requirements that could not be compared reliably and lower-demand additional industry skills are kept separate and "
        "excluded from scoring. Education and experience assessments are evaluated independently for learning guidance rather "
        "than as an automated hiring decision."
    )
    adv_lines = _wrap_text(adv_text, CONTENT_W - 24.0, 7.8)
    adv_h = 16.0 + len(adv_lines) * 10.6
    pdf.ensure_space(adv_h + 8.0)
    pdf.rect(MARGIN_L, pdf.y - adv_h, CONTENT_W, adv_h, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
    pdf.wrapped_text(MARGIN_L + 12.0, pdf.y - 13.0, adv_text, max_width=CONTENT_W - 24.0, font_size=7.8, leading=10.6, color="#5c5a55")
    pdf.y -= adv_h


def generate_career_readiness_pdf(
    detail: AnalysisDetailResponse,
    report: AnalysisReportResponse,
    *,
    student_name: str | None = None,
    saved_rag_insights: list[dict[str, Any]] | None = None,
) -> bytes:
    """Render a deterministic, 4-page structured A4 PDF report for a completed analysis."""
    data = _build_pdf_input(
        detail,
        report,
        student_name=student_name,
        saved_rag_insights=saved_rag_insights,
    )
    pdf = _PdfCanvas(
        doc_title=data.role_name,
        doc_ref=data.analysis_id[:8].upper(),
        generated_date=data.generated_date,
    )

    _render_page1_summary(pdf, data)
    _render_page2_skills(pdf, data)
    _render_page3_education_and_experience(pdf, data)
    _render_page4_additional_info(pdf, data)

    return pdf.build_bytes()
