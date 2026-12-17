"""Pure-Python flowing multi-page A4 PDF generator for Career Readiness Reports."""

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
        "\u2014": "--",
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
        # Hard-split oversized single tokens so text never clips or overflows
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
    """Builds multi-page PDF 1.4 streams with automatic flowing pagination."""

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
        # Subtle running header across every page for consistent framing
        y_line = HEADER_TOP_Y - 12.0
        self.text(MARGIN_L, HEADER_TOP_Y, "SKILLARO", font_size=9.5, bold=True, color="#5b3df5")
        self.text(
            MARGIN_L + 62.0,
            HEADER_TOP_Y,
            "Career Readiness Assessment",
            font_size=8.5,
            bold=False,
            color="#5c5a55",
        )
        right_label = f"Ref: {self.doc_ref}" if is_first_page else f"{self.doc_title}  |  Ref: {self.doc_ref}"
        rw = _measure_text(right_label, 8.0, bold=False)
        self.text(
            max(MARGIN_L + 190.0, PAGE_W - MARGIN_R - rw),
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

    def line(self, x1: float, y1: float, x2: float, y2: float, *, color: str = "#e4dfd5", width: float = 0.75) -> None:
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
        """Draws wrapped lines starting at y_top and returns final y below last line."""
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
        font_size: float = 7.5,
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
                f"Skillaro Academic-to-Industry Skill Bridge  -  Generated {self.generated_date}"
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

        catalog_id = add_obj(b"")  # placeholder 1
        pages_id = add_obj(b"")    # placeholder 2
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
    summary_text: str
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
    saved_rag_insights: list[dict[str, Any]]


def _format_career_level_label(level: str | None) -> str:
    if not level:
        return "Not specified"
    return level.replace("_", " ").strip().title()


def _format_proficiency_label(level: str | None) -> str:
    return format_skill_proficiency(level) or ""


def _derive_priority_advice(p: dict[str, Any]) -> str:
    name = p.get("skillName") or p.get("name") or "this skill"
    req_prof = _format_proficiency_label(p.get("requiredProficiency"))
    user_prof = _format_proficiency_label(p.get("userProficiency"))
    expl = str(p.get("explanation") or "").lower()

    if req_prof and user_prof:
        if user_prof.lower() != req_prof.lower():
            return f"Next step: Advance {name} from {user_prof} to {req_prof} through applied project work and documented proof."
        return f"Next step: Back up your {req_prof} {name} skills with a completed project, coursework, or assessment."
    if req_prof:
        return f"Next step: Build applied projects or coursework demonstrating {req_prof}-level {name}."
    if "related" in expl:
        return f"Next step: Practice applying {name} directly (beyond related skills) and add a sample project to your profile."
    if "confidence" in expl or "self-reported" in expl:
        return f"Next step: Add a project link, certificate, or assessment result for {name} to strengthen your supporting proof."
    return f"Next step: Gain hands-on practice in {name} and record verifiable project or coursework evidence in your profile."


def _build_pdf_input(
    detail: AnalysisDetailResponse,
    report: AnalysisReportResponse,
    *,
    student_name: str | None = None,
    saved_rag_insights: list[dict[str, Any]] | None = None,
) -> PdfReportInput:
    summary = report.readinessSummary
    score_val = summary.readinessScore if summary else (float(detail.readiness_percentage) if detail.readiness_percentage is not None else None)
    gen_dt = report.generatedAt or detail.completed_at or detail.started_at
    if isinstance(gen_dt, datetime):
        gen_str = gen_dt.strftime("%d %b %Y")
    else:
        gen_str = datetime.now().strftime("%d %b %Y")

    extended_reqs = list(getattr(report, "extendedRequirements", None) or getattr(detail, "extended_requirements", None) or [])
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
            unassessed_out.append({"name": se.skillName})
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
            proficiency_source=getattr(sr_row, "proficiency_source", None) if sr_row is not None else (
                "SELF_REPORTED" if "self-reported" in (se.explanation or "").lower() else None
            ),
            evidence_confidence=se.evidenceConfidence,
            profile_type=detail.profile_type,
        )
        skills_out.append(
            {
                "name": se.skillName,
                "matchedName": se.matchedSkillName,
                "requiredProficiency": _format_proficiency_label(se.requiredProficiency),
                "userProficiency": _format_proficiency_label(se.userProficiency),
                "bucket": bucket,
                "explanation": stu_expl,
                "contribution": humanize_legacy_student_text(se.contributionExplanation),
            }
        )

    total_reqs = summary.totalRequirements if summary else (len(skills_out) + len(unassessed_out))
    unassessed_cnt = summary.unassessedCount if summary else len(unassessed_out)
    assessable_cnt = summary.assessableRequirements if summary else len(skills_out)
    satisfied_cnt = sum(1 for s in skills_out if s["bucket"] == "Met")
    partial_cnt = sum(1 for s in skills_out if s["bucket"] == "Partial")
    missing_cnt = sum(1 for s in skills_out if s["bucket"] == "Missing")

    skill_expl_by_name = {se.skillName: se for se in report.skillExplanations}
    priorities_out = []
    for p in sorted(report.priorityExplanations, key=lambda x: x.priorityRank):
        se_match = skill_expl_by_name.get(p.skillName)
        p_expl = format_student_priority_explanation(
            rank=p.priorityRank,
            skill_name=p.skillName,
            result_status=se_match.resultStatus if se_match else "MISSING",
            match_type=se_match.matchType if se_match else "NONE",
            matched_skill_name=se_match.matchedSkillName if se_match else None,
            required_proficiency=p.requiredProficiency,
            user_proficiency=p.userProficiency,
            proficiency_source="SELF_REPORTED" if se_match and "self-reported" in (se_match.explanation or "").lower() else None,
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

    edu_out = [
        {
            **ea.model_dump(),
            "explanation": humanize_legacy_student_text(ea.explanation),
        }
        for ea in report.educationAssessments
    ]
    exp_out = [
        {
            **xa.model_dump(),
            "explanation": humanize_legacy_student_text(xa.explanation),
        }
        for xa in report.experienceAssessments
    ]

    return PdfReportInput(
        analysis_id=str(detail.analysis_id),
        role_name=report.roleName or detail.role_name or "Target Role",
        profile_type=(detail.profile_type or "ROLE").upper(),
        career_level=detail.career_level,
        student_name=student_name,
        generated_date=gen_str,
        readiness_score=score_val,
        tier=summary.tier if summary else "Readiness Assessment",
        interpretation=humanize_legacy_student_text(summary.interpretation) if summary and summary.interpretation else None,
        summary_text=(
            humanize_legacy_student_text(summary.summaryText)
            if summary
            else f"Reviewed {total_reqs} requirement(s); {assessable_cnt} included in your readiness score."
        ),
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
        saved_rag_insights=list(saved_rag_insights or []),
    )


def _draw_section_header(pdf: _PdfCanvas, title: str, subtitle: str, *, min_follow_h: float = 42.0) -> None:
    pdf.ensure_space(24.0 + min_follow_h)
    pdf.text(MARGIN_L, pdf.y, title.upper(), font_size=9.5, bold=True, color="#141413")
    if subtitle:
        sw = _measure_text(subtitle, 8.0, bold=False)
        pdf.text(PAGE_W - MARGIN_R - sw, pdf.y, subtitle, font_size=8.0, bold=False, color="#5c5a55")
    pdf.line(MARGIN_L, pdf.y - 5.0, PAGE_W - MARGIN_R, pdf.y - 5.0, color="#d8d3c8", width=0.8)
    pdf.y -= 18.0


def generate_career_readiness_pdf(
    detail: AnalysisDetailResponse,
    report: AnalysisReportResponse,
    *,
    student_name: str | None = None,
    saved_rag_insights: list[dict[str, Any]] | None = None,
) -> bytes:
    """Render a deterministic, flowing multi-page A4 PDF report for a completed analysis."""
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

    # 1. Target Title & Metadata Banner
    title_lines = _wrap_text(data.role_name, CONTENT_W - 120.0, 17.0, bold=True)
    banner_h = 26.0 + max(1, len(title_lines)) * 21.0 + 36.0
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
    meta_str = f"Level: {_format_career_level_label(data.career_level)}"
    if data.student_name:
        meta_str += f"   |   Candidate: {data.student_name}"
    meta_str += f"   |   Assessed: {data.generated_date}"
    pdf.text(MARGIN_L + 14.0, top_y - banner_h + 12.0, meta_str, font_size=8.3, color="#d8d3c8")
    pdf.y = top_y - banner_h - 14.0

    # 2. Readiness Overview Card
    score_str = f"{round(data.readiness_score)}%" if data.readiness_score is not None else "N/A"
    summary_lines = _wrap_text(data.summary_text, CONTENT_W - 155.0, 8.8)
    interp_lines = _wrap_text(data.interpretation or "", CONTENT_W - 155.0, 8.3) if data.interpretation else []
    ov_h = max(92.0, 32.0 + len(summary_lines) * 12.5 + len(interp_lines) * 11.5 + 28.0)
    pdf.ensure_space(ov_h + 10.0)
    ov_top = pdf.y
    pdf.rect(MARGIN_L, ov_top - ov_h, CONTENT_W, ov_h, fill="#f8f6f2", stroke="#e4dfd5", radius=8.0)

    # Left score box
    score_box_w = 112.0
    pdf.rect(MARGIN_L + 10.0, ov_top - ov_h + 10.0, score_box_w, ov_h - 20.0, fill="#ffffff", stroke="#d8c7ff", radius=7.0)
    sw = _measure_text(score_str, 24.0, bold=True)
    pdf.text(MARGIN_L + 10.0 + (score_box_w - sw) / 2.0, ov_top - 38.0, score_str, font_size=24.0, bold=True, color="#5b3df5")
    tier_lines = _wrap_text(data.tier, score_box_w - 10.0, 8.0, bold=True)
    ty = ov_top - 56.0
    for tline in tier_lines[:2]:
        tw = _measure_text(tline, 8.0, bold=True)
        pdf.text(MARGIN_L + 10.0 + (score_box_w - tw) / 2.0, ty, tline, font_size=8.0, bold=True, color="#4a2fd0")
        ty -= 10.5

    # Right summary + count breakdown
    rx = MARGIN_L + score_box_w + 22.0
    ry = pdf.wrapped_text(rx, ov_top - 22.0, data.summary_text, max_width=CONTENT_W - score_box_w - 34.0, font_size=8.8, leading=12.5, bold=True, color="#141413")
    if data.interpretation:
        ry = pdf.wrapped_text(rx, ry - 2.0, data.interpretation, max_width=CONTENT_W - score_box_w - 34.0, font_size=8.3, leading=11.5, color="#5c5a55")

    counts_line = (
        f"Reviewed: {data.total_requirements}   |   "
        f"Included in score: {data.assessable_requirements}   |   "
        f"Not scored: {data.unassessed_count}   |   "
        f"Matched: {data.satisfied_count}   Partial: {data.partial_count}   Not yet demonstrated: {data.missing_count}"
    )
    pdf.text(rx, ov_top - ov_h + 13.0, counts_line, font_size=7.4, bold=True, color="#46433c")
    pdf.y = ov_top - ov_h - 14.0

    # 3. Skill Assessment Breakdown (Assessed requirements only; unassessed & extended live separately)
    _draw_section_header(
        pdf,
        "Skill Assessment Breakdown",
        f"{len(data.skills)} scored requirement(s)",
        min_follow_h=46.0,
    )
    for sk in data.skills:
        name = sk["name"]
        bucket = sk["bucket"]
        badge_map = {
            "Met": ("Matched", "#dcf5e3", "#14592f"),
            "Partial": ("Partial", "#ffefc7", "#6e4500"),
            "Missing": ("Not yet demonstrated", "#f7e0e0", "#842a2a"),
        }
        badge_label, bg, fg = badge_map.get(bucket, (bucket, "#ebe9e3", "#46433c"))
        expl_text = sk.get("explanation") or ""
        expl_lines = _wrap_text(expl_text, CONTENT_W - 22.0, 8.2)
        card_h = 26.0 + len(expl_lines) * 11.2 + 6.0
        pdf.ensure_space(card_h + 6.0)
        cy = pdf.y
        pdf.rect(MARGIN_L, cy - card_h, CONTENT_W, card_h, fill="#ffffff", stroke="#e4dfd5", radius=6.0)
        pdf.text(MARGIN_L + 10.0, cy - 15.0, name, font_size=9.3, bold=True, color="#141413")
        pw = _measure_text(badge_label, 7.5, bold=True) + 12.0
        pdf.pill(PAGE_W - MARGIN_R - pw - 10.0, cy - 18.0, badge_label, bg=bg, fg=fg, font_size=7.5)
        pdf.wrapped_text(
            MARGIN_L + 10.0,
            cy - 28.5,
            expl_text,
            max_width=CONTENT_W - 22.0,
            font_size=8.2,
            leading=11.2,
            color="#46433c",
        )
        pdf.y = cy - card_h - 6.0

    pdf.y -= 6.0

    # 4. Recommended Improvement Priorities (2-column grid rows flow cleanly across pages!)
    _draw_section_header(
        pdf,
        "Recommended Learning Priorities",
        f"{len(data.priorities)} action item(s)" if data.priorities else "None required",
        min_follow_h=44.0,
    )
    if not data.priorities:
        msg = "No improvement priorities were flagged; all assessed requirements satisfy the benchmark."
        lines = _wrap_text(msg, CONTENT_W - 24.0, 8.5)
        box_h = 16.0 + len(lines) * 12.0
        pdf.ensure_space(box_h + 8.0)
        pdf.rect(MARGIN_L, pdf.y - box_h, CONTENT_W, box_h, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
        pdf.wrapped_text(MARGIN_L + 12.0, pdf.y - 14.0, msg, max_width=CONTENT_W - 24.0, font_size=8.5, color="#5c5a55")
        pdf.y -= box_h + 10.0
    else:
        col_gap = 10.0
        col_w = (CONTENT_W - col_gap) / 2.0
        for idx in range(0, len(data.priorities), 2):
            row_items = data.priorities[idx : idx + 2]
            item_heights: list[float] = []
            for itm in row_items:
                why_lines = _wrap_text(itm.get("explanation") or "", col_w - 20.0, 7.9)
                adv_lines = _wrap_text(itm.get("advice") or "", col_w - 20.0, 8.1)
                h = 24.0 + len(why_lines) * 10.5 + (6.0 if why_lines else 0.0) + len(adv_lines) * 11.0 + 8.0
                item_heights.append(max(h, 48.0))
            row_h = max(item_heights)
            pdf.ensure_space(row_h + 8.0)
            ry = pdf.y
            for col_i, itm in enumerate(row_items):
                cx = MARGIN_L + col_i * (col_w + col_gap)
                pdf.rect(cx, ry - row_h, col_w, row_h, fill="#ffffff", stroke="#e4dfd5", radius=6.0)
                pdf.pill(cx + 8.0, ry - 18.0, f"#{itm['rank']}", bg="#efe8ff", fg="#4a2fd0", font_size=7.4)
                pdf.text(cx + 36.0, ry - 14.5, str(itm["skillName"]), font_size=9.1, bold=True, color="#141413")
                ny = ry - 28.0
                if itm.get("explanation"):
                    ny = pdf.wrapped_text(cx + 10.0, ny, itm["explanation"], max_width=col_w - 20.0, font_size=7.9, leading=10.5, color="#5c5a55")
                    ny -= 3.0
                pdf.wrapped_text(cx + 10.0, ny, itm.get("advice") or "", max_width=col_w - 20.0, font_size=8.1, leading=11.0, bold=False, color="#141413")
            pdf.y = ry - row_h - 8.0

    # 5. Education Assessment
    _draw_section_header(
        pdf,
        "Education & Qualification Comparison",
        "Evaluated separately from skill score",
        min_follow_h=44.0,
    )
    if not data.education_assessments:
        msg = "No academic qualification requirements were specified for this target."
        pdf.ensure_space(34.0)
        pdf.rect(MARGIN_L, pdf.y - 28.0, CONTENT_W, 28.0, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
        pdf.text(MARGIN_L + 12.0, pdf.y - 17.0, msg, font_size=8.4, color="#5c5a55")
        pdf.y -= 36.0
    else:
        for edu in data.education_assessments:
            req_name = resolve_qualification_name(edu.get("requiredQualificationLevel"))
            if req_name == UNSPECIFIED_QUALIFICATION_LABEL:
                req_name = "Education requirement"
            req_comp = format_completion_status(edu.get("completionRequirement"))
            fields = [f.strip() for f in (edu.get("acceptedFields") or []) if f and f.strip()]
            stu_name = resolve_qualification_name(edu.get("matchedStudentQualification"))
            stu_comp = format_completion_status(edu.get("matchedStudentCompletionStatus"))
            stu_field = edu.get("matchedStudentField")
            status_raw = str(edu.get("assessmentStatus") or "").upper()
            status_label = {
                "MET": "Meets requirement",
                "PARTIAL_OR_IN_PROGRESS": "In progress / partial",
                "NOT_MET": "Does not meet",
                "STUDENT_DATA_UNAVAILABLE": "Not recorded",
            }.get(status_raw, status_raw.replace("_", " ").title())
            meta_parts = [f"Target: {req_name}" + (f" ({req_comp})" if req_comp else "")]
            if fields:
                meta_parts.append(f"Fields: {', '.join(fields)}")
            if stu_name != UNSPECIFIED_QUALIFICATION_LABEL or stu_field:
                stu_desc = stu_name if stu_name != UNSPECIFIED_QUALIFICATION_LABEL else "Recorded qualification"
                if stu_field:
                    stu_desc += f" in {stu_field}"
                if stu_comp:
                    stu_desc += f" ({stu_comp})"
                meta_parts.append(f"Your profile: {stu_desc}")
            meta_line = "  |  ".join(meta_parts)
            expl_lines = _wrap_text(edu.get("explanation") or "", CONTENT_W - 22.0, 8.2)
            meta_lines = _wrap_text(meta_line, CONTENT_W - 22.0, 7.8)
            card_h = 26.0 + len(meta_lines) * 10.5 + len(expl_lines) * 11.2 + 8.0
            pdf.ensure_space(card_h + 6.0)
            cy = pdf.y
            pdf.rect(MARGIN_L, cy - card_h, CONTENT_W, card_h, fill="#ffffff", stroke="#e4dfd5", radius=6.0)
            pdf.text(MARGIN_L + 10.0, cy - 15.0, req_name, font_size=9.1, bold=True, color="#141413")
            pw = _measure_text(status_label, 7.3, bold=True) + 12.0
            pill_bg = "#dcf5e3" if status_raw == "MET" else "#ffefc7" if "PARTIAL" in status_raw else "#f7e0e0" if status_raw == "NOT_MET" else "#ebe9e3"
            pill_fg = "#14592f" if status_raw == "MET" else "#6e4500" if "PARTIAL" in status_raw else "#842a2a" if status_raw == "NOT_MET" else "#46433c"
            pdf.pill(PAGE_W - MARGIN_R - pw - 10.0, cy - 18.0, status_label, bg=pill_bg, fg=pill_fg, font_size=7.3)
            ny = pdf.wrapped_text(MARGIN_L + 10.0, cy - 28.0, meta_line, max_width=CONTENT_W - 22.0, font_size=7.8, leading=10.5, color="#5c5a55")
            pdf.wrapped_text(MARGIN_L + 10.0, ny - 2.0, edu.get("explanation") or "", max_width=CONTENT_W - 22.0, font_size=8.2, leading=11.2, color="#141413")
            pdf.y = cy - card_h - 6.0

    # 6. Experience Assessment
    _draw_section_header(
        pdf,
        "Experience Assessment",
        "Evaluated separately from skill score",
        min_follow_h=44.0,
    )
    if not data.experience_assessments:
        msg = "No experience requirements were specified for this target."
        pdf.ensure_space(34.0)
        pdf.rect(MARGIN_L, pdf.y - 28.0, CONTENT_W, 28.0, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
        pdf.text(MARGIN_L + 12.0, pdf.y - 17.0, msg, font_size=8.4, color="#5c5a55")
        pdf.y -= 36.0
    else:
        for exp in data.experience_assessments:
            req_dur = format_duration_months(exp.get("requiredMonths")) or format_duration_years(exp.get("minimumYears")) or "No fixed duration stated"
            qual_dur = format_duration_months(exp.get("qualifyingMonths")) or "None recorded"
            ev_list = exp.get("evidence") or []
            ev_strings = []
            for ev in ev_list:
                pos = ev.get("position") or "Role record"
                etype = format_experience_type(ev.get("experienceType"))
                cdur = format_duration_months(ev.get("countedMonths")) or "0 months"
                tag = "Excluded" if ev.get("isExcluded") else f"Counted: {cdur}"
                ev_strings.append(f"{pos} ({etype}) - {tag}")
            status_raw = str(exp.get("assessmentStatus") or "").upper()
            status_label = {
                "MET": "Meets requirement",
                "PARTIAL": "Partially meets",
                "NOT_MET": "Experience gap",
                "RELEVANCE_UNCLEAR": "Relevance unclear",
                "NO_RECORDED_EXPERIENCE": "No experience recorded",
                "STUDENT_DATA_UNAVAILABLE": "Not available",
            }.get(status_raw, status_raw.replace("_", " ").title())
            meta_line = f"Target: {req_dur}   |   Qualifying experience counted: {qual_dur}"
            expl_lines = _wrap_text(exp.get("explanation") or "", CONTENT_W - 22.0, 8.2)
            ev_text = "Records reviewed: " + "; ".join(ev_strings) if ev_strings else ""
            ev_lines = _wrap_text(ev_text, CONTENT_W - 22.0, 7.8) if ev_text else []
            card_h = 28.0 + 12.0 + len(expl_lines) * 11.2 + len(ev_lines) * 10.5 + 8.0
            pdf.ensure_space(card_h + 6.0)
            cy = pdf.y
            pdf.rect(MARGIN_L, cy - card_h, CONTENT_W, card_h, fill="#ffffff", stroke="#e4dfd5", radius=6.0)
            pdf.text(MARGIN_L + 10.0, cy - 15.0, "Professional & Practical Experience", font_size=9.1, bold=True, color="#141413")
            pw = _measure_text(status_label, 7.3, bold=True) + 12.0
            pill_bg = "#dcf5e3" if status_raw == "MET" else "#ffefc7" if status_raw in ("PARTIAL", "RELEVANCE_UNCLEAR") else "#f7e0e0"
            pill_fg = "#14592f" if status_raw == "MET" else "#6e4500" if status_raw in ("PARTIAL", "RELEVANCE_UNCLEAR") else "#842a2a"
            pdf.pill(PAGE_W - MARGIN_R - pw - 10.0, cy - 18.0, status_label, bg=pill_bg, fg=pill_fg, font_size=7.3)
            pdf.text(MARGIN_L + 10.0, cy - 29.0, meta_line, font_size=7.8, color="#5c5a55")
            ny = pdf.wrapped_text(MARGIN_L + 10.0, cy - 41.0, exp.get("explanation") or "", max_width=CONTENT_W - 22.0, font_size=8.2, leading=11.2, color="#141413")
            if ev_text:
                pdf.wrapped_text(MARGIN_L + 10.0, ny - 2.0, ev_text, max_width=CONTENT_W - 22.0, font_size=7.8, leading=10.5, color="#5c5a55")
            pdf.y = cy - card_h - 6.0

    # 7. Saved Optional AI Explanation Insights (only if user previously generated them)
    if data.saved_rag_insights:
        _draw_section_header(
            pdf,
            "Saved AI Evidence Insights",
            f"{len(data.saved_rag_insights)} persisted section(s)",
            min_follow_h=44.0,
        )
        for item in data.saved_rag_insights:
            ctx_label = str(item.get("label") or "Assessment Overview")
            summary = str(item.get("summary") or "")
            expl = str(item.get("explanation") or "")
            steps = [str(s) for s in (item.get("practical_next_steps") or []) if s]
            sum_lines = _wrap_text(summary, CONTENT_W - 22.0, 8.4, bold=True)
            ex_lines = _wrap_text(expl, CONTENT_W - 22.0, 8.0)
            st_text = ("Suggested next steps (AI guidance): " + "; ".join(steps)) if steps else ""
            st_lines = _wrap_text(st_text, CONTENT_W - 22.0, 7.8) if st_text else []
            card_h = 26.0 + len(sum_lines) * 11.5 + len(ex_lines) * 11.0 + len(st_lines) * 10.5 + 8.0
            pdf.ensure_space(card_h + 6.0)
            cy = pdf.y
            pdf.rect(MARGIN_L, cy - card_h, CONTENT_W, card_h, fill="#faf8ff", stroke="#d8c7ff", radius=6.0)
            pdf.text(MARGIN_L + 10.0, cy - 15.0, ctx_label, font_size=9.0, bold=True, color="#4a2fd0")
            badge_txt = "Deterministic Evidence Summary" if item.get("is_fallback") else "AI Grounded"
            pw = _measure_text(badge_txt, 7.2, bold=True) + 12.0
            pdf.pill(PAGE_W - MARGIN_R - pw - 10.0, cy - 18.0, badge_txt, bg="#efe8ff", fg="#4a2fd0", font_size=7.2)
            ny = pdf.wrapped_text(MARGIN_L + 10.0, cy - 28.0, summary, max_width=CONTENT_W - 22.0, font_size=8.4, leading=11.5, bold=True, color="#141413")
            ny = pdf.wrapped_text(MARGIN_L + 10.0, ny - 2.0, expl, max_width=CONTENT_W - 22.0, font_size=8.0, leading=11.0, color="#46433c")
            if st_text:
                pdf.wrapped_text(MARGIN_L + 10.0, ny - 2.0, st_text, max_width=CONTENT_W - 22.0, font_size=7.8, leading=10.5, color="#4a2fd0")
            pdf.y = cy - card_h - 6.0

    # 8. Supplementary Unassessed Requirements (not scored, not skill gaps)
    if data.unassessed_skills or data.unassessed_count > 0:
        un_names = [str(u.get("name") or "") for u in data.unassessed_skills if u.get("name")]
        note_text = (
            "We couldn't reliably compare these requirements with the information currently available, "
            "so they were excluded from your readiness score and are not counted as missing skills."
        )
        list_line = ("Requirements not scored: " + ", ".join(un_names)) if un_names else (
            f"{data.unassessed_count} requirement(s) could not be assessed reliably and were excluded from your score."
        )
        note_lines = _wrap_text(note_text, CONTENT_W - 22.0, 8.0)
        list_lines = _wrap_text(list_line, CONTENT_W - 22.0, 7.9)
        _draw_section_header(
            pdf,
            "Requirements Not Included in Score",
            f"{data.unassessed_count} not scored",
            min_follow_h=28.0 + (len(note_lines) + len(list_lines)) * 10.8,
        )
        box_h = 16.0 + len(note_lines) * 10.8 + len(list_lines) * 10.5 + 4.0
        pdf.ensure_space(box_h + 6.0)
        pdf.rect(MARGIN_L, pdf.y - box_h, CONTENT_W, box_h, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
        ny = pdf.wrapped_text(MARGIN_L + 11.0, pdf.y - 12.0, note_text, max_width=CONTENT_W - 22.0, font_size=8.0, leading=10.8, color="#46433c")
        pdf.wrapped_text(MARGIN_L + 11.0, ny - 2.0, list_line, max_width=CONTENT_W - 22.0, font_size=7.9, leading=10.5, bold=True, color="#141413")
        pdf.y -= box_h + 8.0

    # 9. Extended ROLE Requirements (if any; clearly supplementary)
    if data.extended_requirements:
        names = [str(e.get("standardName") or e.get("skillId") or "") for e in data.extended_requirements if e.get("standardName") or e.get("skillId")]
        if names:
            ext_line = ", ".join(names)
            ext_lines = _wrap_text(ext_line, CONTENT_W - 22.0, 8.0)
            _draw_section_header(
                pdf,
                "Additional Industry Skills (Not Included in Readiness Score)",
                f"{len(names)} additional skill(s)",
                min_follow_h=24.0 + len(ext_lines) * 10.8,
            )
            box_h = 14.0 + len(ext_lines) * 10.8
            pdf.ensure_space(box_h + 6.0)
            pdf.rect(MARGIN_L, pdf.y - box_h, CONTENT_W, box_h, fill="#f8f6f2", stroke="#e4dfd5", radius=6.0)
            pdf.wrapped_text(MARGIN_L + 11.0, pdf.y - 12.0, ext_line, max_width=CONTENT_W - 22.0, font_size=8.0, leading=10.8, color="#46433c")
            pdf.y -= box_h + 8.0

    # 10. Methodology & Advisory Disclaimer
    adv_text = (
        "Methodology & Advisory Note: Your skill readiness score measures alignment between your recorded skill profile "
        "and the core skills expected for this target (or all advertised skills for a vacancy). Requirements without enough matching "
        "information to compare reliably, as well as additional lower-frequency industry skills, are excluded from your score. "
        "Education and practical experience are assessed separately and are intended as learning guidance rather than a hiring decision."
    )
    adv_lines = _wrap_text(adv_text, CONTENT_W - 20.0, 7.6)
    adv_h = 12.0 + len(adv_lines) * 10.2
    pdf.ensure_space(adv_h + 6.0)
    pdf.rect(MARGIN_L, pdf.y - adv_h, CONTENT_W, adv_h, fill="#f8f6f2", stroke="#e4dfd5", radius=5.0)
    pdf.wrapped_text(MARGIN_L + 10.0, pdf.y - 11.0, adv_text, max_width=CONTENT_W - 20.0, font_size=7.6, leading=10.2, color="#5c5a55")
    pdf.y -= adv_h

    return pdf.build_bytes()
