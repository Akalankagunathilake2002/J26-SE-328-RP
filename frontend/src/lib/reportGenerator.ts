import {
  computeReadinessCountBreakdown,
  presentEducationRequirementForReport,
  presentExperienceRequirementForReport,
} from "./assessmentPresentation";
import {
  readinessApi,
  formatAnalysisDate,
  formatCareerLevel,
  formatReadinessPercentage,
  isUnassessedSkillResult,
  normalizeUnitScoreToPercentage,
  type AnalysisDetailResponse,
  type AnalysisReportResponse,
  type RagExplanationResponse,
  type SkillResultDetailItem,
} from "./readinessApi";

export interface ReportGenerationData {
  analysisId: string;
  roleName: string;
  careerLevel?: string;
  domainName?: string;
  studentName?: string;
  generatedDate: string;
  readinessScore: number | null;
  tier: string;
  interpretation?: string;
  summaryText: string;
  totalRequirements: number;
  assessableRequirements?: number;
  satisfiedCount: number;
  partialCount: number;
  missingCount: number;
  unassessedCount?: number;
  ragInsights?: {
    overall?: RagExplanationResponse | null;
    education?: RagExplanationResponse | null;
    experience?: RagExplanationResponse | null;
  };
  skills: {
    name: string;
    matchedName?: string;
    requiredProficiency: string | null;
    status: "Met" | "Partial" | "Missing" | "Unassessed";
    explanation?: string;
  }[];
  priorities: {
    rank: number;
    name: string;
    gap?: number;
    priorityScore?: number;
    explanation?: string;
    requiredProficiency?: string | null;
    userProficiency?: string | null;
  }[];
  educationAssessments?: {
    requiredQualificationLevel: string | null;
    acceptedFields?: string[];
    completionRequirement?: string | null;
    isMandatory: boolean | null;
    matchedStudentQualification?: string | null;
    matchedStudentField?: string | null;
    matchedStudentCompletionStatus?: string | null;
    assessmentStatus: string;
    qualificationMatch?: boolean | null;
    fieldMatch?: boolean | null;
    completionMatch?: boolean | null;
    notes?: string;
  }[];
  experienceAssessments?: {
    minimumYears?: number | null;
    requiredMonths: number | null;
    qualifyingMonths: number | null;
    relevantExperienceRequired: boolean | null;
    acceptedExperienceTypes?: string[];
    assessmentStatus: string;
    notes?: string;
    evidence?: {
      position?: string | null;
      experienceType?: string | null;
      countedMonths: number;
      isExcluded: boolean;
      exclusionReason?: string | null;
    }[];
  }[];
  extendedRequirements?: Array<{
    requirementId?: string;
    skillId?: string | null;
    standardName?: string | null;
    demandWeight?: number | null;
    reason?: string | null;
  }>;
}

// Maps backend result statuses and satisfaction to Met, Partial, Missing, or Unassessed.
function normalizeReportStatus(
  status?: string,
  matchType?: string,
  satisfaction?: number | null,
): "Met" | "Partial" | "Missing" | "Unassessed" {
  if (isUnassessedSkillResult({ resultStatus: status, matchType })) {
    return "Unassessed";
  }
  const norm = (status || "").toUpperCase();
  if (norm === "MISSING") {
    return "Missing";
  }
  if (
    norm === "MATCHED" ||
    norm === "SATISFIED" ||
    norm === "COVERED" ||
    norm === "MET"
  ) {
    if (satisfaction !== undefined && satisfaction !== null && Number.isFinite(satisfaction) && satisfaction < 0.999) {
      return "Partial";
    }
    return "Met";
  }
  if (
    norm === "PARTIALLY_COVERED" ||
    norm === "PARTIAL" ||
    norm === "PARTIALLY_MET" ||
    matchType === "PARTIAL_RELATIONSHIP" ||
    matchType === "RELATIONSHIP"
  ) {
    return "Partial";
  }
  if (norm === "DEFICIENT") {
    return matchType && matchType !== "NONE" ? "Partial" : "Missing";
  }
  if (matchType === "EXACT" || matchType === "EQUIVALENT") {
    if (satisfaction !== undefined && satisfaction !== null && Number.isFinite(satisfaction) && satisfaction < 0.999) {
      return "Partial";
    }
    return "Met";
  }
  return "Missing";
}

// Escapes special HTML characters to prevent layout breakage or script injection.
function escapeHtml(str?: string | null): string {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

// Derives a short, student-friendly learning suggestion without numeric scores.
function getPracticalAdvice(priority: {
  name: string;
  gap?: number;
  explanation?: string;
  requiredProficiency?: string | null;
  userProficiency?: string | null;
}): string {
  const req = priority.requiredProficiency?.trim();
  const user = priority.userProficiency?.trim();
  const isRealLevel = (v?: string | null) =>
    Boolean(v && !["NONE", "UNSPECIFIED", "NOT_ASSESSED", "NULL"].includes(v.trim().toUpperCase()));

  if (isRealLevel(req)) {
    const formattedReq = req!.charAt(0).toUpperCase() + req!.slice(1).toLowerCase();
    if (isRealLevel(user)) {
      const formattedUser = user!.charAt(0).toUpperCase() + user!.slice(1).toLowerCase();
      return `Bridge ${priority.name} from ${formattedUser} to ${formattedReq} by completing an applied project and adding verifiable proof.`;
    }
    return `Build hands-on project or assessment evidence in ${priority.name} targeting the ${formattedReq} benchmark for this role.`;
  }

  if (priority.explanation) {
    const clean = priority.explanation
      .replace(/Ranked\s*#\d+\s*learning\s*priority\s*\([^)]*\)\.?/gi, "")
      .replace(/Ranked\s*#\d+\s*learning\s*priority\s*(with\s*score\s*[\d.]+)?\.?/gi, "")
      .replace(/\s*\(Required:\s*UNSPECIFIED[^)]*\)/gi, "")
      .replace(/Driven\s*by\s*a\s*capability\s*gap\s*of\s*[\d.]+/gi, "")
      .replace(/\s*and\s*an\s*industry\s*demand\s*weight\s*of\s*[\d.]+\.?/gi, "")
      .replace(/\bUNSPECIFIED\b/gi, "not specified")
      .trim();

    if (clean.length > 15 && clean.length < 210) {
      return clean.charAt(0).toUpperCase() + clean.slice(1);
    }
  }

  return `Record applied project work, coursework, or practical exercises demonstrating ${priority.name} to close this readiness gap.`;
}

// Generates self-contained HTML for a concise, one-page A4 Career Readiness Report.
export function generateCareerReadinessReportHtml(data: ReportGenerationData): string {
  const roundedScore =
    data.readinessScore !== null && data.readinessScore !== undefined && Number.isFinite(data.readinessScore)
      ? Math.round(data.readinessScore)
      : null;
  const scorePercent = roundedScore !== null ? Math.min(100, Math.max(0, roundedScore)) : 0;
  const scoreDisplay = formatReadinessPercentage(roundedScore, "N/A");
  const sanitizedRole = data.roleName.replace(/[^\w\s-]/g, "").trim();
  const dateFormatted = data.generatedDate;
  const shortId = data.analysisId.slice(0, 8).toUpperCase();

  const matchedSkills = data.skills.filter((s) => s.status === "Met" || s.status === "Partial");
  const missingSkills = data.skills.filter((s) => s.status === "Missing");
  const unassessedSkills = data.skills.filter((s) => s.status === "Unassessed");
  const resolvedUnassessedCount = data.unassessedCount ?? unassessedSkills.length;
  const countBreakdown = computeReadinessCountBreakdown({
    totalRequirements: data.totalRequirements,
    assessableRequirements: data.assessableRequirements,
    unassessedCount: resolvedUnassessedCount,
  });
  const educationAssessments = data.educationAssessments || [];
  const experienceAssessments = data.experienceAssessments || [];
  const extendedRequirements = data.extendedRequirements || [];
  const prioritiesToDisplay = data.priorities || [];
  const ragEntries = [
    data.ragInsights?.overall ? { label: "Overall Assessment", item: data.ragInsights.overall } : null,
    data.ragInsights?.education ? { label: "Education Context", item: data.ragInsights.education } : null,
    data.ragInsights?.experience ? { label: "Experience Context", item: data.ragInsights.experience } : null,
  ].filter((entry): entry is { label: string; item: RagExplanationResponse } => Boolean(entry));

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Career Readiness Assessment — ${sanitizedRole}</title>
  <style>
    @page {
      size: A4 portrait;
      margin: 8mm 10mm;
    }
    *, *::before, *::after {
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }
    html, body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      color: #0f172a;
      background: #f8fafc;
      line-height: 1.35;
      font-size: 11px;
      -webkit-font-smoothing: antialiased;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }

    /* Action bar for browser preview */
    .preview-toolbar {
      position: sticky;
      top: 0;
      z-index: 100;
      background: #0f172a;
      color: #f8fafc;
      padding: 9px 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
    }
    .preview-toolbar-title {
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.02em;
    }
    .preview-toolbar-actions {
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .btn {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 12px;
      border-radius: 5px;
      font-size: 11px;
      font-weight: 700;
      cursor: pointer;
      text-decoration: none;
      border: 1px solid transparent;
      transition: background 0.15s ease;
    }
    .btn-primary {
      background: #4f46e5;
      color: #ffffff;
      border-color: #4338ca;
    }
    .btn-primary:hover {
      background: #4338ca;
    }
    .btn-secondary {
      background: #ffffff;
      color: #1e293b;
      border-color: #cbd5e1;
    }
    .btn-secondary:hover {
      background: #f1f5f9;
    }

    .report-container {
      display: flex;
      flex-direction: column;
      align-items: center;
      padding: 14px 0 20px;
    }

    /* Flowing A4 document sheet without rigid fixed height or page-break lock */
    .report-page {
      width: 210mm;
      background: #ffffff;
      padding: 9mm 11mm;
      border: 1px solid #cbd5e1;
      box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
      display: flex;
      flex-direction: column;
      gap: 6px;
      box-sizing: border-box;
    }

    /* Report header and branding */
    .report-header {
      border-bottom: 1.5px solid #e2e8f0;
      padding-bottom: 6px;
      margin-bottom: 7px;
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
    }
    .header-brand .brand-name {
      font-size: 13.5px;
      font-weight: 900;
      letter-spacing: 0.05em;
      color: #4f46e5;
      text-transform: uppercase;
    }
    .header-brand .brand-tagline {
      font-size: 9px;
      color: #64748b;
      font-weight: 500;
      margin-top: 1px;
    }
    .header-doc {
      text-align: right;
    }
    .header-doc .doc-title {
      font-size: 13.5px;
      font-weight: 800;
      color: #0f172a;
      letter-spacing: -0.01em;
    }
    .header-doc .doc-ref {
      font-size: 9px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-weight: 600;
      color: #64748b;
      margin-top: 1px;
    }

    /* Metadata strip */
    .meta-strip {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 8px;
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 6px;
      padding: 5px 10px;
      margin-bottom: 7px;
    }
    .meta-col {
      display: flex;
      flex-direction: column;
      min-width: 0;
    }
    .meta-caption {
      font-size: 8px;
      font-weight: 700;
      color: #64748b;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }
    .meta-data {
      font-size: 10.5px;
      font-weight: 700;
      color: #0f172a;
      margin-top: 1px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    /* Readiness score & 3 summary boxes */
    .overview-grid {
      display: grid;
      grid-template-columns: 190px 1fr;
      gap: 8px;
      margin-bottom: 7px;
      align-items: stretch;
    }

    /* Prominent score card */
    .score-card {
      border: 1.5px solid #e2e8f0;
      border-radius: 7px;
      background: #ffffff;
      padding: 8px 10px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 4px;
    }
    .score-headline {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 6px;
    }
    .score-number {
      font-size: 28px;
      font-weight: 900;
      color: #4f46e5;
      line-height: 1;
      letter-spacing: -0.03em;
    }
    .tier-badge {
      display: inline-block;
      padding: 2px 6px;
      border-radius: 4px;
      font-size: 9px;
      font-weight: 800;
      background: #eef2ff;
      color: #4338ca;
      border: 1px solid #c7d2fe;
      white-space: nowrap;
    }
    .score-track {
      width: 100%;
      height: 5px;
      background: #e2e8f0;
      border-radius: 3px;
      overflow: hidden;
    }
    .score-fill {
      height: 100%;
      background: #4f46e5;
      border-radius: 3px;
    }
    .score-label {
      font-size: 8.5px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: #64748b;
    }

    /* 3 colored summary boxes */
    .summary-boxes-row {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 7px;
    }
    .summary-box {
      border-radius: 7px;
      padding: 7px 9px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 2px;
    }
    .box-matched {
      background: #f0fdf4;
      border: 1.5px solid #86efac;
    }
    .box-gaps {
      background: #fefce8;
      border: 1.5px solid #fde047;
    }
    .box-assessed {
      background: #faf5ff;
      border: 1.5px solid #e9d5ff;
    }
    .box-top-row {
      display: flex;
      align-items: center;
      gap: 5px;
    }
    .box-icon {
      width: 15px;
      height: 15px;
      border-radius: 4px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
    }
    .box-matched .box-icon { background: #dcfce7; color: #166534; }
    .box-gaps .box-icon { background: #fef9c3; color: #854d0e; }
    .box-assessed .box-icon { background: #f3e8ff; color: #6b21a8; }
    .box-title {
      font-size: 8px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      white-space: nowrap;
    }
    .box-matched .box-title { color: #15803d; }
    .box-gaps .box-title { color: #a16207; }
    .box-assessed .box-title { color: #7e22ce; }
    .box-val {
      font-size: 14px;
      font-weight: 900;
      line-height: 1.1;
      margin-top: 1px;
    }
    .box-matched .box-val { color: #166534; }
    .box-gaps .box-val { color: #854d0e; }
    .box-assessed .box-val { color: #6b21a8; }
    .box-desc {
      font-size: 8px;
      font-weight: 600;
      color: #64748b;
      margin-top: 1px;
    }

    /* Skills lists grid: matched vs missing */
    .skills-section {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
      margin-bottom: 7px;
    }
    .skills-card {
      border: 1.5px solid #e2e8f0;
      border-radius: 7px;
      background: #ffffff;
      padding: 7px 10px;
      display: flex;
      flex-direction: column;
    }
    .skills-card-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding-bottom: 5px;
      margin-bottom: 5px;
      border-bottom: 1px solid #f1f5f9;
    }
    .skills-card-title {
      font-size: 9.5px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: #0f172a;
      display: flex;
      align-items: center;
      gap: 5px;
    }
    .dot-indicator {
      width: 5px;
      height: 5px;
      border-radius: 50%;
      flex-shrink: 0;
    }
    .dot-green { background: #16a34a; }
    .dot-yellow { background: #ca8a04; }
    .skills-count-badge {
      font-size: 8.5px;
      font-weight: 800;
      padding: 1px 5px;
      border-radius: 9999px;
    }
    .badge-count-green { background: #dcfce7; color: #15803d; }
    .badge-count-yellow { background: #fef9c3; color: #854d0e; }

    .skills-list {
      display: flex;
      flex-direction: column;
      gap: 3px;
    }
    .skills-list.multi-col {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 2px 8px;
    }
    .skill-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 5px;
      font-size: 9.5px;
      padding: 1px 0;
      border-bottom: 1px dashed #f1f5f9;
    }
    .skill-row:last-child {
      border-bottom: none;
    }
    .skill-name-text {
      font-weight: 600;
      color: #1e293b;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .status-badge {
      font-size: 7.5px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.03em;
      padding: 1px 4px;
      border-radius: 3px;
      flex-shrink: 0;
    }
    .badge-met {
      background: #f0fdf4;
      color: #15803d;
      border: 1px solid #bbf7d0;
    }
    .badge-partial {
      background: #fefce8;
      color: #854d0e;
      border: 1px solid #fef08a;
    }
    .badge-missing {
      background: #fef2f2;
      color: #991b1b;
      border: 1px solid #fecaca;
    }
    .empty-note {
      font-size: 9px;
      color: #64748b;
      font-style: italic;
      padding: 4px 0;
    }

    /* Recommended improvement areas */
    .recommendations-section {
      margin-bottom: 7px;
    }
    .section-title-bar {
      font-size: 9.5px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: #475569;
      border-bottom: 1px solid #e2e8f0;
      padding-bottom: 3px;
      margin-bottom: 5px;
      display: flex;
      justify-content: space-between;
      align-items: baseline;
    }
    .section-title-sub {
      font-size: 8px;
      color: #94a3b8;
      font-weight: 500;
      text-transform: none;
    }
    .priorities-row {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 5px 8px;
    }
    .priorities-row.single-col {
      grid-template-columns: 1fr;
    }
    .priority-item-card {
      border: 1.5px solid #e2e8f0;
      border-radius: 6px;
      background: #ffffff;
      padding: 5px 8px;
      display: flex;
      flex-direction: column;
      gap: 2px;
    }
    .priority-header-line {
      display: flex;
      align-items: center;
      gap: 5px;
    }
    .priority-num-badge {
      font-size: 9px;
      font-weight: 800;
      width: 17px;
      height: 17px;
      background: #ede9fe;
      color: #5b21b6;
      border: 1px solid #ddd6fe;
      border-radius: 4px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
    }
    .priority-skill-heading {
      font-size: 10.5px;
      font-weight: 800;
      color: #0f172a;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .priority-advice-body {
      font-size: 9px;
      color: #475569;
      line-height: 1.3;
      margin: 0;
    }
    .empty-priorities-card {
      background: #f8fafc;
      border: 1px dashed #cbd5e1;
      border-radius: 6px;
      padding: 7px 10px;
      font-size: 9px;
      color: #64748b;
      line-height: 1.35;
    }

    /* Unassessed notice and separate Education & Experience informational cards */
    .unassessed-notice {
      background: #f8fafc;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
      padding: 5px 9px;
      font-size: 8.5px;
      color: #334155;
      margin-bottom: 7px;
      line-height: 1.35;
    }
    .credentials-section {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
      margin-bottom: 7px;
    }
    .credentials-section.single-col {
      grid-template-columns: 1fr;
    }
    .credential-card {
      border: 1.5px solid #e2e8f0;
      border-radius: 7px;
      background: #ffffff;
      padding: 6px 9px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .credential-item {
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 5px;
      padding: 4px 7px;
      font-size: 8.5px;
      color: #334155;
      line-height: 1.3;
    }
    .credential-item-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      font-weight: 700;
      color: #0f172a;
      margin-bottom: 2px;
    }
    .credential-badges {
      display: flex;
      align-items: center;
      gap: 4px;
      flex-wrap: wrap;
    }
    .cred-badge {
      font-size: 7px;
      font-weight: 800;
      text-transform: uppercase;
      padding: 1px 4px;
      border-radius: 3px;
      border: 1px solid #cbd5e1;
      background: #ffffff;
      color: #334155;
      white-space: nowrap;
    }
    .cred-badge-met {
      background: #f0fdf4;
      color: #15803d;
      border-color: #bbf7d0;
    }
    .cred-badge-partial {
      background: #fefce8;
      color: #854d0e;
      border-color: #fef08a;
    }
    .cred-badge-notmet {
      background: #fef2f2;
      color: #991b1b;
      border-color: #fecaca;
    }
    .cred-badge-unavail {
      background: #f1f5f9;
      color: #475569;
      border-color: #cbd5e1;
    }
    .evidence-sublist {
      margin-top: 3px;
      padding-left: 8px;
      border-left: 2px solid #cbd5e1;
      font-size: 8px;
      color: #475569;
      display: flex;
      flex-direction: column;
      gap: 1.5px;
    }

    /* Disclaimer & footer */
    .bottom-wrapper {
      margin-top: auto;
    }
    .disclaimer-box {
      font-size: 8px;
      color: #64748b;
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 5px;
      padding: 5px 8px;
      line-height: 1.3;
      margin-bottom: 4px;
    }
    .page-footer {
      border-top: 1px solid #e2e8f0;
      padding-top: 4px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 8px;
      color: #94a3b8;
    }

    /* Print stylesheet ensuring single page without page break */
    @media print {
      body {
        background: #ffffff !important;
        padding: 0 !important;
        margin: 0 !important;
      }
      .no-print {
        display: none !important;
      }
      .report-container {
        padding: 0 !important;
        margin: 0 !important;
      }
      .report-page {
        border: none !important;
        box-shadow: none !important;
        width: 100% !important;
        max-width: 100% !important;
        min-height: auto !important;
        max-height: none !important;
        padding: 0 !important;
        margin: 0 !important;
        page-break-after: avoid;
        break-after: avoid;
        page-break-inside: avoid;
        break-inside: avoid;
      }
    }
  </style>
</head>
<body>

  <!-- Screen-only action toolbar -->
  <div class="preview-toolbar no-print">
    <div class="preview-toolbar-title">
      Skillaro Career Readiness Assessment &nbsp;•&nbsp; One-Page Assessment Report
    </div>
    <div class="preview-toolbar-actions">
      <button onclick="window.print()" class="btn btn-primary">
        Save as PDF / Print
      </button>
      <button onclick="window.close()" class="btn btn-secondary">
        Close
      </button>
    </div>
  </div>

  <div class="report-container">
    <div class="report-page">
      <div>
        <!-- Branding & Document Title -->
        <div class="report-header">
          <div class="header-brand">
            <div class="brand-name">SKILLARO</div>
            <div class="brand-tagline">Academic-to-Industry Skill Bridge</div>
          </div>
          <div class="header-doc">
            <h1 class="doc-title">Career Readiness Report</h1>
            <div class="doc-ref">REF: ${shortId}</div>
          </div>
        </div>

        <!-- Metadata Strip -->
        <div class="meta-strip">
          <div class="meta-col">
            <span class="meta-caption">Target Role</span>
            <span class="meta-data" title="${escapeHtml(data.roleName)}">${escapeHtml(data.roleName)}</span>
          </div>
          <div class="meta-col">
            <span class="meta-caption">Career Level</span>
            <span class="meta-data">${escapeHtml(data.careerLevel || "Entry Level")}</span>
          </div>
          <div class="meta-col">
            <span class="meta-caption">Candidate</span>
            <span class="meta-data">${escapeHtml(data.studentName || "Candidate Evaluation")}</span>
          </div>
          <div class="meta-col">
            <span class="meta-caption">Assessment Date</span>
            <span class="meta-data">${escapeHtml(dateFormatted)}</span>
          </div>
        </div>

        <!-- Readiness Score Card & 3 Summary Badges -->
        <div class="overview-grid">
          <!-- Readiness Score -->
          <div class="score-card">
            <div class="score-headline">
              <span class="score-number">${scoreDisplay}</span>
              <span class="tier-badge">${escapeHtml(data.tier)}</span>
            </div>
            <div class="score-track">
              <div class="score-fill" style="width: ${scorePercent}%;"></div>
            </div>
            <span class="score-label">Readiness Score</span>
          </div>

          <!-- 3 Colored Summary Boxes -->
          <div class="summary-boxes-row">
            <!-- Matched Skills -->
            <div class="summary-box box-matched">
              <div class="box-top-row">
                <span class="box-icon">
                  <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>
                </span>
                <span class="box-title">Matched Skills</span>
              </div>
              <div class="box-val">${matchedSkills.length} Skills</div>
              <div class="box-desc">${data.satisfiedCount} Met${data.partialCount > 0 ? `, ${data.partialCount} Partial` : ""}</div>
            </div>

            <!-- Skill Gaps -->
            <div class="summary-box box-gaps">
              <div class="box-top-row">
                <span class="box-icon">
                  <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>
                </span>
                <span class="box-title">Skill Gaps</span>
              </div>
              <div class="box-val">${data.missingCount} Missing</div>
              <div class="box-desc">To develop</div>
            </div>

            <!-- Requirements Reviewed & Scored Breakdown -->
            <div class="summary-box box-assessed">
              <div class="box-top-row">
                <span class="box-icon">
                  <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
                </span>
                <span class="box-title">Requirements reviewed</span>
              </div>
              <div class="box-val">${countBreakdown.requirementsReviewed}</div>
              <div class="box-desc">Included in readiness assessment: ${countBreakdown.includedInReadinessAssessment} · Not scored: ${countBreakdown.notScored}</div>
            </div>
          </div>
        </div>

        <!-- Matched Skills & Missing Skills -->
        <div class="skills-section">
          <!-- Column 1: Matched Skills -->
          <div class="skills-card">
            <div class="skills-card-header">
              <span class="skills-card-title">
                <span class="dot-indicator dot-green"></span>
                <span>Matched Skills</span>
              </span>
              <span class="skills-count-badge badge-count-green">${matchedSkills.length}</span>
            </div>
            <div class="skills-list ${matchedSkills.length > 4 ? 'multi-col' : ''}">
              ${matchedSkills.length === 0 ? `
                <div class="empty-note">No matched skills recorded.</div>
              ` : matchedSkills.map((s) => `
                <div class="skill-row">
                  <span class="skill-name-text" title="${escapeHtml(s.name)}">${escapeHtml(s.name)}</span>
                  ${s.status === "Partial" ? `<span class="status-badge badge-partial">Partial</span>` : `<span class="status-badge badge-met">Met</span>`}
                </div>
              `).join("")}
            </div>
          </div>

          <!-- Column 2: Missing Skills -->
          <div class="skills-card">
            <div class="skills-card-header">
              <span class="skills-card-title">
                <span class="dot-indicator dot-yellow"></span>
                <span>Skill Gaps</span>
              </span>
              <span class="skills-count-badge badge-count-yellow">${missingSkills.length}</span>
            </div>
            <div class="skills-list ${missingSkills.length > 4 ? 'multi-col' : ''}">
              ${missingSkills.length === 0 ? `
                <div class="empty-note" style="color: #15803d; font-style: normal; font-weight: 600;">No skill gaps identified.</div>
              ` : missingSkills.map((s) => `
                <div class="skill-row">
                  <span class="skill-name-text" title="${escapeHtml(s.name)}">${escapeHtml(s.name)}</span>
                  <span class="status-badge badge-missing">Missing</span>
                </div>
              `).join("")}
            </div>
          </div>
        </div>

        ${countBreakdown.notScored > 0 ? `
          <div class="unassessed-notice">
            <strong>Not scored (${countBreakdown.notScored}):</strong>
            ${countBreakdown.notScored} of ${countBreakdown.requirementsReviewed} reviewed requirement(s) could not be mapped to a canonical skill and were excluded from the readiness percentage rather than counted as missing skill gaps.
          </div>
        ` : ""}

        ${(educationAssessments.length > 0 || experienceAssessments.length > 0) ? `
          <div class="credentials-section ${educationAssessments.length === 0 || experienceAssessments.length === 0 ? 'single-col' : ''}">
            ${educationAssessments.length > 0 ? `
              <div class="credential-card">
                <div class="skills-card-header">
                  <span class="skills-card-title">
                    <span>Education Assessment (Informational)</span>
                  </span>
                  <span class="skills-count-badge">${educationAssessments.length}</span>
                </div>
                ${educationAssessments.map((edu) => {
                  const presented = presentEducationRequirementForReport({
                    requiredQualificationLevel: edu.requiredQualificationLevel,
                    acceptedFields: edu.acceptedFields,
                    completionRequirement: edu.completionRequirement,
                    isMandatory: edu.isMandatory,
                    studentQualificationLevel: edu.matchedStudentQualification,
                    studentFieldOfStudy: edu.matchedStudentField,
                    studentCompletionStatus: edu.matchedStudentCompletionStatus,
                    assessmentStatus: edu.assessmentStatus,
                    qualificationMatch: edu.qualificationMatch,
                    fieldMatch: edu.fieldMatch,
                    completionMatch: edu.completionMatch,
                    notes: edu.notes,
                  });
                  const statusClass = presented.outcomeTone === "green"
                    ? "cred-badge-met"
                    : presented.outcomeTone === "amber"
                      ? "cred-badge-partial"
                      : presented.outcomeTone === "red"
                        ? "cred-badge-notmet"
                        : "cred-badge-unavail";
                  return `
                    <div class="credential-item">
                      <div class="credential-item-top">
                        <span>${escapeHtml(presented.requiredQualificationName)}${presented.requiredCompletionLabel ? ` · ${escapeHtml(presented.requiredCompletionLabel)}` : ""}</span>
                        <span class="credential-badges">
                          ${presented.mandatoryLabel ? `<span class="cred-badge">${escapeHtml(presented.mandatoryLabel)}</span>` : ""}
                          <span class="cred-badge ${statusClass}">${escapeHtml(presented.outcomeLabel)}</span>
                        </span>
                      </div>
                      ${presented.acceptedFieldsText ? `<div>Accepted fields: ${escapeHtml(presented.acceptedFieldsText)}</div>` : ""}
                      <div>Your qualification: ${escapeHtml(presented.studentSummary)}</div>
                      <div>${escapeHtml(presented.explanation)}</div>
                    </div>
                  `;
                }).join("")}
              </div>
            ` : ""}

            ${experienceAssessments.length > 0 ? `
              <div class="credential-card">
                <div class="skills-card-header">
                  <span class="skills-card-title">
                    <span>Experience Assessment (Informational)</span>
                  </span>
                  <span class="skills-count-badge">${experienceAssessments.length}</span>
                </div>
                ${experienceAssessments.map((exp) => {
                  const presented = presentExperienceRequirementForReport(exp);
                  const statusClass = presented.outcomeTone === "green"
                    ? "cred-badge-met"
                    : presented.outcomeTone === "amber"
                      ? "cred-badge-partial"
                      : presented.outcomeTone === "red"
                        ? "cred-badge-notmet"
                        : "cred-badge-unavail";
                  return `
                    <div class="credential-item">
                      <div class="credential-item-top">
                        <span>${escapeHtml(presented.minimumDurationLabel)} · ${escapeHtml(presented.recordedDurationLabel)}</span>
                        <span class="credential-badges">
                          ${presented.relevanceLabel ? `<span class="cred-badge">${escapeHtml(presented.relevanceLabel)}</span>` : ""}
                          <span class="cred-badge ${statusClass}">${escapeHtml(presented.outcomeLabel)}</span>
                        </span>
                      </div>
                      <div>${escapeHtml(presented.explanation)}</div>
                      ${presented.evidenceItems.length > 0 ? `
                        <div class="evidence-sublist">
                          ${presented.evidenceItems.map((ev) => `
                            <div>
                              ${escapeHtml(ev.title)} (${escapeHtml(ev.typeLabel)}): ${escapeHtml(ev.durationText)}
                            </div>
                          `).join("")}
                        </div>
                      ` : ""}
                    </div>
                  `;
                }).join("")}
              </div>
            ` : ""}
          </div>
        ` : ""}

        ${extendedRequirements.length > 0 ? `
          <div class="credential-card" style="margin-bottom: 7px;">
            <div class="skills-card-header">
              <span class="skills-card-title">
                <span>Additional Industry Skills — Not Included in Readiness Score</span>
              </span>
              <span class="skills-count-badge">${extendedRequirements.length}</span>
            </div>
            <div class="credential-item">
              <div style="margin-bottom: 3px;">Lower-demand industry skills retained as supplementary reference (excluded from primary readiness scoring):</div>
              <div style="font-weight: 600; color: #334155;">
                ${extendedRequirements.map((ext) => escapeHtml(ext.standardName || ext.skillId || "Skill")).join(" · ")}
              </div>
            </div>
          </div>
        ` : ""}

        ${ragEntries.length > 0 ? `
          <div class="credential-card" style="margin-bottom: 7px;">
            <div class="skills-card-header">
              <span class="skills-card-title">
                <span>Contextual Assessment Insights</span>
              </span>
              <span class="skills-count-badge">${ragEntries.length}</span>
            </div>
            ${ragEntries.map(({ label, item }) => `
              <div class="credential-item">
                <div class="credential-item-top">
                  <span>${escapeHtml(label)}</span>
                  <span class="cred-badge">${item.is_fallback ? "Deterministic Evidence Summary" : "AI Grounded"}</span>
                </div>
                <div style="font-weight: 600; color: #0f172a;">${escapeHtml(item.summary)}</div>
                <div>${escapeHtml(item.explanation)}</div>
              </div>
            `).join("")}
          </div>
        ` : ""}

        <!-- Recommended Improvement Areas -->
        <div class="recommendations-section">
          <div class="section-title-bar">
            <span>Recommended Improvement Areas</span>
            <span class="section-title-sub">Targeted priorities for career readiness</span>
          </div>

          ${prioritiesToDisplay.length === 0 ? `
            <div class="empty-priorities-card">
              No explicit improvement priorities were identified for this assessment. All assessed requirements meet the target threshold or no specific skill gaps were returned.
            </div>
          ` : `
            <div class="priorities-row ${prioritiesToDisplay.length === 1 ? 'single-col' : ''}">
              ${prioritiesToDisplay.map((p, idx) => {
                const advice = getPracticalAdvice(p);
                return `
                  <div class="priority-item-card">
                    <div class="priority-header-line">
                      <span class="priority-num-badge">${idx + 1}</span>
                      <span class="priority-skill-heading" title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</span>
                    </div>
                    <p class="priority-advice-body">${escapeHtml(advice)}</p>
                  </div>
                `;
              }).join("")}
            </div>
          `}
        </div>
      </div>

      <!-- Assessment Disclaimer and Footer -->
      <div class="bottom-wrapper">
        <div class="disclaimer-box">
          <strong>Advisory Note:</strong> This assessment evaluates deterministic alignment between candidate skill evidence and verified industry role expectations to guide targeted learning, rather than a prediction or guarantee of hiring.
        </div>
        <div class="page-footer">
          <span>Skillaro Academic-to-Industry Skill Bridge &nbsp;•&nbsp; Assessment ID: ${shortId}</span>
          <span>Generated: ${escapeHtml(dateFormatted)}</span>
        </div>
      </div>
    </div>
  </div>

  <script>
    window.addEventListener('load', function() {
      setTimeout(function() {
        if (!window.location.search.includes('noprint')) {
          window.print();
        }
      }, 400);
    });
  </script>
</body>
</html>`;
}

// Fetches live analysis report details and triggers the print-friendly 1-page report download.
// Builds HTML preview string from saved analysis details without invoking Gemini.
export async function buildCareerReadinessReportHtml(
  analysisId: string,
  roleNameHint?: string,
  studentName?: string,
): Promise<string> {
  // Concurrently fetch analysis detail and explanation report via authenticated student proxy
  const [detailResult, reportResult] = await Promise.allSettled([
    readinessApi.getStudentAnalysisById(analysisId),
    readinessApi.getStudentAnalysisReport(analysisId),
  ]);

  const detail: AnalysisDetailResponse | null =
    detailResult.status === "fulfilled" ? detailResult.value : null;
  const report: AnalysisReportResponse | null =
    reportResult.status === "fulfilled" ? reportResult.value : null;

  if (!detail && !report) {
    throw new Error("Unable to retrieve report details from the readiness engine.");
  }
  if (detail && detail.status !== "COMPLETED" && !report) {
    throw new Error(
      detail.failure_message ||
        `Report download is unavailable while analysis status is ${detail.status}.`,
    );
  }

  const roleName =
    report?.roleName || detail?.role_name || roleNameHint || "Target Role";
  const careerLevel = formatCareerLevel(detail?.career_level);
  const c04ScorePct =
    detail?.c04_payload && typeof detail.c04_payload.readinessScore === "number"
      ? normalizeUnitScoreToPercentage(detail.c04_payload.readinessScore)
      : null;
  const rawScore =
    report?.readinessSummary?.readinessScore ??
    detail?.readiness_percentage ??
    c04ScorePct ??
    null;
  const readinessScore =
    rawScore !== null && rawScore !== undefined && Number.isFinite(Number(rawScore))
      ? Number(rawScore)
      : null;
  const tier =
    report?.readinessSummary?.tier ||
    (readinessScore === null
      ? "Unavailable"
      : readinessScore >= 80
        ? "High Readiness"
        : readinessScore >= 60
          ? "Moderate Readiness"
          : readinessScore >= 40
            ? "Developing Readiness"
            : "Low Readiness");

  const detailSkills: SkillResultDetailItem[] = detail?.skill_results || [];

  const missingCount =
    report !== null
      ? (report.readinessSummary?.missingCount ?? 0)
      : detailSkills.filter(
          (s) =>
            !isUnassessedSkillResult({ resultStatus: s.result_status, matchType: s.match_type }) &&
            s.result_status === "MISSING",
        ).length;

  const satisfiedCount =
    report?.readinessSummary?.satisfiedCount ??
    detailSkills.filter(
      (s) =>
        !isUnassessedSkillResult({ resultStatus: s.result_status, matchType: s.match_type }) &&
        s.result_status !== "MISSING" &&
        (s.readiness_satisfaction !== null && s.readiness_satisfaction !== undefined
          ? s.readiness_satisfaction >= 0.999
          : s.result_status === "MATCHED" || s.result_status === "SATISFIED"),
    ).length;

  const partialCount =
    report?.readinessSummary?.partialCount ??
    detailSkills.filter(
      (s) =>
        !isUnassessedSkillResult({ resultStatus: s.result_status, matchType: s.match_type }) &&
        s.result_status !== "MISSING" &&
        !(s.readiness_satisfaction !== null && s.readiness_satisfaction !== undefined
          ? s.readiness_satisfaction >= 0.999
          : s.result_status === "MATCHED" || s.result_status === "SATISFIED"),
    ).length;

  const unassessedCount =
    report?.readinessSummary?.unassessedCount ??
    detailSkills.filter((s) =>
      isUnassessedSkillResult({ resultStatus: s.result_status, matchType: s.match_type }),
    ).length;

  const totalRequirements =
    report?.readinessSummary?.totalRequirements ??
    (detailSkills.length || satisfiedCount + partialCount + missingCount + unassessedCount);

  // Map skill items from report explanations or analysis detail
  const skills: ReportGenerationData["skills"] = [];
  if (report?.skillExplanations && report.skillExplanations.length > 0) {
    for (const s of report.skillExplanations) {
      skills.push({
        name: s.skillName,
        matchedName: s.matchedSkillName || undefined,
        requiredProficiency: s.requiredProficiency ?? null,
        status: normalizeReportStatus(s.resultStatus, s.matchType, s.satisfaction),
        explanation: s.explanation || s.contributionExplanation,
      });
    }
  } else if (detail?.skill_results) {
    for (const sr of detail.skill_results) {
      const coverage = sr.capability_coverage ?? sr.coverage_coefficient ?? 0;
      skills.push({
        name: sr.required_skill_name,
        matchedName: sr.matched_skill_name || undefined,
        requiredProficiency: sr.required_proficiency_level ?? null,
        status: normalizeReportStatus(
          sr.result_status,
          sr.match_type,
          sr.readiness_satisfaction,
        ),
        explanation: `Demonstrated coverage ${(coverage * 100).toFixed(0)}%.`,
      });
    }
  }

  // Collect all returned priority skills from explanation report or analysis details
  const priorities: ReportGenerationData["priorities"] = [];
  const rawPriorities: Array<{
    skillId?: string;
    skillName?: string;
    name?: string;
    priorityRank?: number;
    rank?: number;
    learningPriority?: number;
    priorityScore?: number;
    gap?: number;
    explanation?: string;
    requiredProficiencyLevel?: string | null;
    requiredProficiency?: string | null;
    userProficiency?: string | null;
  }> =
    (report?.priorityExplanations && report.priorityExplanations.length > 0)
      ? report.priorityExplanations
      : (detail?.priority_skills && detail.priority_skills.length > 0)
        ? detail.priority_skills
        : Array.isArray((detail as unknown as { prioritySkills?: unknown[] })?.prioritySkills) &&
          (detail as unknown as { prioritySkills: unknown[] }).prioritySkills.length > 0
          ? ((detail as unknown as { prioritySkills: unknown[] }).prioritySkills as typeof rawPriorities)
          : Array.isArray((detail?.c04_payload as { prioritySkills?: unknown[] })?.prioritySkills) &&
            (detail?.c04_payload as { prioritySkills: unknown[] }).prioritySkills.length > 0
            ? ((detail?.c04_payload as { prioritySkills: unknown[] }).prioritySkills as typeof rawPriorities)
            : [];

  for (const item of rawPriorities) {
    const name = item.skillName || item.name;
    if (!name) continue;

    const rankVal = item.priorityRank ?? item.rank;
    const rank = rankVal !== undefined && rankVal !== null && !isNaN(Number(rankVal)) ? Number(rankVal) : priorities.length + 1;
    const gapVal = item.gap !== undefined && item.gap !== null && !isNaN(Number(item.gap)) ? Number(item.gap) : undefined;
    const scoreVal =
      item.learningPriority !== undefined && item.learningPriority !== null && !isNaN(Number(item.learningPriority))
        ? Number(item.learningPriority)
        : item.priorityScore !== undefined && item.priorityScore !== null && !isNaN(Number(item.priorityScore))
          ? Number(item.priorityScore)
          : undefined;

    const peMatch = report?.priorityExplanations?.find(
      (pe) => (item.skillId && pe.skillId === item.skillId) || pe.skillName.toLowerCase() === name.toLowerCase(),
    );

    const explanation = item.explanation || peMatch?.explanation || undefined;
    const requiredProficiency =
      item.requiredProficiencyLevel ?? item.requiredProficiency ?? peMatch?.requiredProficiency ?? null;
    const userProficiency = item.userProficiency ?? peMatch?.userProficiency ?? null;

    priorities.push({
      rank,
      name,
      gap: gapVal,
      priorityScore: scoreVal,
      explanation,
      requiredProficiency,
      userProficiency,
    });
  }

  // Sort priorities in ascending rank order (rank 1 first, rank 2 second, etc.)
  priorities.sort((a, b) => {
    if (a.rank !== undefined && b.rank !== undefined && a.rank !== b.rank) {
      return a.rank - b.rank;
    }
    if (a.priorityScore !== undefined && b.priorityScore !== undefined && a.priorityScore !== b.priorityScore) {
      return b.priorityScore - a.priorityScore;
    }
    return 0;
  });

  const educationAssessments: ReportGenerationData["educationAssessments"] =
    (detail?.education_results && detail.education_results.length > 0)
      ? detail.education_results.map((er) => {
          const eduRep = report?.educationAssessments?.find(
            (ea) => ea.educationRequirementId === er.education_requirement_id,
          );
          return {
            requiredQualificationLevel:
              er.required_qualification_level ?? eduRep?.requiredQualificationLevel ?? null,
            acceptedFields: er.accepted_fields ?? eduRep?.acceptedFields ?? [],
            completionRequirement:
              er.completion_requirement ?? eduRep?.completionRequirement ?? null,
            isMandatory: er.is_mandatory ?? eduRep?.isMandatory ?? null,
            matchedStudentQualification:
              er.student_qualification_level ?? eduRep?.matchedStudentQualification ?? null,
            matchedStudentField:
              er.student_field_of_study ?? eduRep?.matchedStudentField ?? null,
            matchedStudentCompletionStatus:
              er.student_completion_status ?? eduRep?.matchedStudentCompletionStatus ?? null,
            assessmentStatus:
              er.assessment_status || eduRep?.assessmentStatus || "STUDENT_DATA_UNAVAILABLE",
            qualificationMatch: er.qualification_match ?? eduRep?.qualificationMatch ?? null,
            fieldMatch: er.field_match ?? eduRep?.fieldMatch ?? null,
            completionMatch: er.completion_match ?? eduRep?.completionMatch ?? null,
            notes: er.assessment_notes || eduRep?.explanation || "",
          };
        })
      : (report?.educationAssessments || []).map((ea) => ({
          requiredQualificationLevel: ea.requiredQualificationLevel ?? null,
          acceptedFields: ea.acceptedFields ?? [],
          completionRequirement: ea.completionRequirement ?? null,
          isMandatory: ea.isMandatory ?? null,
          matchedStudentQualification: ea.matchedStudentQualification ?? null,
          matchedStudentField: ea.matchedStudentField ?? null,
          matchedStudentCompletionStatus: ea.matchedStudentCompletionStatus ?? null,
          assessmentStatus: ea.assessmentStatus,
          qualificationMatch: ea.qualificationMatch ?? null,
          fieldMatch: ea.fieldMatch ?? null,
          completionMatch: ea.completionMatch ?? null,
          notes: ea.explanation,
        }));

  const experienceAssessments: ReportGenerationData["experienceAssessments"] =
    (detail?.experience_results && detail.experience_results.length > 0)
      ? detail.experience_results.map((xr) => {
          const expRep = report?.experienceAssessments?.find(
            (xa) => xa.experienceRequirementId === xr.experience_requirement_id,
          );
          const evRows =
            xr.evidence && xr.evidence.length > 0
              ? xr.evidence.map((ev) => ({
                  position: ev.position ?? null,
                  experienceType: ev.experience_type ?? null,
                  countedMonths: ev.counted_months,
                  isExcluded: ev.is_excluded,
                  exclusionReason: ev.exclusion_reason ?? null,
                }))
              : (expRep?.evidence || []).map((ev) => ({
                  position: ev.position ?? null,
                  experienceType: ev.experienceType ?? null,
                  countedMonths: ev.countedMonths,
                  isExcluded: ev.isExcluded,
                  exclusionReason: ev.exclusionReason ?? null,
                }));
          return {
            minimumYears: xr.minimum_years ?? expRep?.minimumYears ?? null,
            requiredMonths: xr.required_months ?? expRep?.requiredMonths ?? null,
            qualifyingMonths: xr.qualifying_months ?? expRep?.qualifyingMonths ?? null,
            relevantExperienceRequired:
              xr.relevant_experience_required ?? expRep?.relevantExperienceRequired ?? null,
            acceptedExperienceTypes:
              xr.accepted_experience_types ?? expRep?.acceptedExperienceTypes ?? [],
            assessmentStatus:
              xr.assessment_status || expRep?.assessmentStatus || "STUDENT_DATA_UNAVAILABLE",
            notes: xr.assessment_notes || expRep?.explanation || "",
            evidence: evRows,
          };
        })
      : (report?.experienceAssessments || []).map((xa) => ({
          minimumYears: xa.minimumYears ?? null,
          requiredMonths: xa.requiredMonths ?? null,
          qualifyingMonths: xa.qualifyingMonths ?? null,
          relevantExperienceRequired: xa.relevantExperienceRequired ?? null,
          acceptedExperienceTypes: xa.acceptedExperienceTypes ?? [],
          assessmentStatus: xa.assessmentStatus,
          notes: xa.explanation,
          evidence: (xa.evidence || []).map((ev) => ({
            position: ev.position ?? null,
            experienceType: ev.experienceType ?? null,
            countedMonths: ev.countedMonths,
            isExcluded: ev.isExcluded,
            exclusionReason: ev.exclusionReason ?? null,
          })),
        }));

  const generatedDate = formatAnalysisDate(report?.generatedAt || detail?.completed_at || detail?.started_at);
  const assessableRequirements = Math.max(0, totalRequirements - unassessedCount);

  // Only load already-saved RAG insights; never trigger Gemini automatically on report view/download
  let ragInsights: ReportGenerationData["ragInsights"];
  if (!detail || detail.status === "COMPLETED") {
    const overallType = detail?.profile_type === "VACANCY" ? "VACANCY" : "OVERALL";
    const [ovrRes, eduRes, expRes] = await Promise.allSettled([
      readinessApi.getStudentRagExplanation(analysisId, { explanation_type: overallType, saved_only: true }),
      readinessApi.getStudentRagExplanation(analysisId, { explanation_type: "EDUCATION", saved_only: true }),
      readinessApi.getStudentRagExplanation(analysisId, { explanation_type: "EXPERIENCE", saved_only: true }),
    ]);
    const validRag = (res: PromiseSettledResult<RagExplanationResponse>): RagExplanationResponse | null =>
      res.status === "fulfilled" &&
      res.value &&
      typeof res.value.summary === "string" &&
      typeof res.value.explanation === "string"
        ? res.value
        : null;
    const overall = validRag(ovrRes);
    const education = validRag(eduRes);
    const experience = validRag(expRes);
    if (overall || education || experience) {
      ragInsights = { overall, education, experience };
    }
  }

  const extendedRequirements =
    ((detail as unknown as Record<string, unknown> | null)?.extended_requirements as ReportGenerationData["extendedRequirements"]) ??
    ((report as unknown as Record<string, unknown> | null)?.extendedRequirements as ReportGenerationData["extendedRequirements"]) ??
    [];

  const reportData: ReportGenerationData = {
    analysisId,
    roleName,
    careerLevel,
    domainName: "Information Technology",
    studentName,
    generatedDate,
    readinessScore,
    tier,
    interpretation: report?.readinessSummary?.interpretation,
    summaryText:
      report?.readinessSummary?.summaryText ||
      `Reviewed ${totalRequirements} requirement(s) for role '${roleName}' (${assessableRequirements} included in readiness assessment${unassessedCount > 0 ? `, ${unassessedCount} not scored` : ""}). ${satisfiedCount} fully satisfied, ${partialCount} partial, and ${missingCount} missing.`,
    totalRequirements,
    assessableRequirements,
    satisfiedCount,
    partialCount,
    missingCount,
    unassessedCount,
    ragInsights,
    skills,
    priorities,
    educationAssessments,
    experienceAssessments,
    extendedRequirements,
  };

  return generateCareerReadinessReportHtml(reportData);
}

export type ReportPdfDisposition = "inline" | "attachment";

export function buildPdfFallbackFilename(analysisId: string, roleNameHint?: string): string {
  const sanitizedRole = (roleNameHint || "Target_Role")
    .replace(/[^\w\s-]/g, "")
    .trim()
    .replace(/\s+/g, "_");
  return `Skillaro_Career_Readiness_Report_${sanitizedRole || "Target_Role"}_${analysisId.slice(0, 8)}.pdf`;
}

export function getStudentReportPdfUrl(
  analysisId: string,
  disposition: ReportPdfDisposition,
  studentName?: string,
): string {
  const query = new URLSearchParams({ disposition });
  if (studentName && studentName.trim()) {
    query.set("student_name", studentName.trim());
  }
  return `/api/readiness/student/analyses/${encodeURIComponent(analysisId)}/report/pdf?${query.toString()}`;
}

function extractFilenameFromHeader(headerValue: string | null, fallbackName: string): string {
  if (!headerValue) return fallbackName;
  const match = headerValue.match(/filename\*?=(?:UTF-8''|")?([^";\r\n]+)"?/i);
  if (!match || !match[1]) return fallbackName;
  return match[1].trim();
}

export async function fetchCareerReadinessPdfBlob(
  analysisId: string,
  disposition: ReportPdfDisposition,
  roleNameHint?: string,
  studentName?: string,
): Promise<{ blob: Blob; filename: string }> {
  const url = getStudentReportPdfUrl(analysisId, disposition, studentName);
  const res = await fetch(url, {
    method: "GET",
    credentials: "same-origin",
  });

  if (!res.ok) {
    let message = `Unable to generate PDF report (HTTP ${res.status}).`;
    try {
      const payload = await res.json();
      if (typeof payload?.detail === "string" && payload.detail.trim()) {
        message = payload.detail;
      } else if (typeof payload?.detail?.message === "string" && payload.detail.message.trim()) {
        message = payload.detail.message;
      } else if (typeof payload?.message === "string" && payload.message.trim()) {
        message = payload.message;
      }
    } catch {
      // Ignore non-JSON error body
    }
    throw new Error(message);
  }

  const contentType = (res.headers.get("content-type") || "").toLowerCase();
  if (contentType && !contentType.includes("application/pdf")) {
    throw new Error("Expected a PDF document from the report service, but received another format.");
  }

  const rawBlob = await res.blob();
  const pdfBlob =
    rawBlob.type === "application/pdf"
      ? rawBlob
      : new Blob([rawBlob], { type: "application/pdf" });
  const fallbackName = buildPdfFallbackFilename(analysisId, roleNameHint);
  const filename = extractFilenameFromHeader(res.headers.get("content-disposition"), fallbackName);

  return { blob: pdfBlob, filename };
}

/** Opens the genuine Career Readiness PDF inline in a new browser tab. */
export async function viewCareerReadinessReport(
  analysisId: string,
  roleNameHint?: string,
  studentName?: string,
): Promise<void> {
  const previewTab = typeof window !== "undefined" ? window.open("", "_blank") : null;
  try {
    const { blob } = await fetchCareerReadinessPdfBlob(
      analysisId,
      "inline",
      roleNameHint,
      studentName,
    );
    const blobUrl = URL.createObjectURL(blob);
    if (previewTab && "location" in previewTab && previewTab.location) {
      previewTab.location.href = blobUrl;
      previewTab.focus?.();
    } else if (typeof window !== "undefined") {
      window.open(blobUrl, "_blank");
    }
    if (typeof setTimeout === "function") {
      setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
    }
  } catch (err) {
    if (previewTab && typeof previewTab.close === "function") {
      previewTab.close();
    }
    throw err;
  }
}

/** Downloads the genuine Career Readiness PDF file directly. */
export async function downloadCareerReadinessReport(
  analysisId: string,
  roleNameHint?: string,
  studentName?: string,
): Promise<void> {
  const { blob, filename } = await fetchCareerReadinessPdfBlob(
    analysisId,
    "attachment",
    roleNameHint,
    studentName,
  );
  const blobUrl = URL.createObjectURL(blob);

  if (typeof document !== "undefined" && document.body) {
    const link = document.createElement("a");
    link.href = blobUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    if (typeof setTimeout === "function") {
      setTimeout(() => URL.revokeObjectURL(blobUrl), 10_000);
    }
    return;
  }

  if (typeof window !== "undefined") {
    window.open(blobUrl, "_blank");
  }
}
