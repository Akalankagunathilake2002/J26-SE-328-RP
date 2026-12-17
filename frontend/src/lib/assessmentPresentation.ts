import { QUALIFICATION_LEVELS } from "./profileApi";

export type PresentationTone = "green" | "amber" | "red" | "grey";

export const UNSPECIFIED_QUALIFICATION_LABEL = "Qualification level not specified";

const SLQF_CODE_PATTERN = /^SL(?:QF|FQ)[_\-\s]?(\d{1,2})$/i;

/**
 * Resolves an authoritative qualification-level code (SLQF_1..12) into its recognised name.
 * Returns a neutral description if missing or unmapped without guessing or exposing raw codes.
 */
export function resolveQualificationName(rawLevel?: string | null): string {
  if (!rawLevel || typeof rawLevel !== "string") {
    return UNSPECIFIED_QUALIFICATION_LABEL;
  }
  const trimmed = rawLevel.trim();
  if (!trimmed) {
    return UNSPECIFIED_QUALIFICATION_LABEL;
  }
  const match = SLQF_CODE_PATTERN.exec(trimmed);
  if (match) {
    const canonicalKey = `SLQF_${Number.parseInt(match[1], 10)}`;
    if (canonicalKey in QUALIFICATION_LEVELS) {
      return QUALIFICATION_LEVELS[canonicalKey];
    }
  }
  if (trimmed.toUpperCase() in QUALIFICATION_LEVELS) {
    return QUALIFICATION_LEVELS[trimmed.toUpperCase()];
  }
  return UNSPECIFIED_QUALIFICATION_LABEL;
}

export function formatCompletionStatusLabel(status?: string | null): string | null {
  if (!status || typeof status !== "string") return null;
  const norm = status.trim().toUpperCase();
  if (norm === "COMPLETED") return "Completed";
  if (norm === "IN_PROGRESS" || norm === "ONGOING") return "In progress";
  if (norm === "NOT_COMPLETED" || norm === "INCOMPLETE") return "Not completed";
  if (norm === "EITHER") return "Completed or in progress";
  return null;
}

export function formatRequiredCompletionCondition(req?: string | null): string | null {
  if (!req || typeof req !== "string") return null;
  const norm = req.trim().toUpperCase();
  if (norm === "COMPLETED") return "Completed qualification required";
  if (norm === "IN_PROGRESS") return "In-progress study accepted";
  if (norm === "EITHER") return "Completed or in-progress study accepted";
  return null;
}

/**
 * Formats integer months into human-readable years and months without altering meaning.
 */
export function formatExperienceDuration(months?: number | null): string | null {
  if (months === null || months === undefined || !Number.isFinite(months) || months < 0) {
    return null;
  }
  const whole = Math.round(months);
  if (whole === 0) {
    return "0 months";
  }
  const years = Math.floor(whole / 12);
  const rem = whole % 12;
  const parts: string[] = [];
  if (years > 0) {
    parts.push(`${years} ${years === 1 ? "year" : "years"}`);
  }
  if (rem > 0) {
    parts.push(`${rem} ${rem === 1 ? "month" : "months"}`);
  }
  return parts.join(" and ");
}

/**
 * Formats decimal/integer year durations into human-readable years and months.
 */
export function formatYearsDuration(years?: number | null): string | null {
  if (years === null || years === undefined || !Number.isFinite(years) || years < 0) {
    return null;
  }
  if (years === 0) {
    return "0 years";
  }
  const asMonths = Math.round(years * 12);
  if (Math.abs(years * 12 - asMonths) < 1e-6) {
    return formatExperienceDuration(asMonths);
  }
  return `${years} ${years === 1 ? "year" : "years"}`;
}

export function formatExperienceTypeLabel(rawType?: string | null): string {
  if (!rawType || typeof rawType !== "string") {
    return "Work experience";
  }
  const norm = rawType.trim().toUpperCase();
  const labels: Record<string, string> = {
    FULL_TIME_EMPLOYMENT: "Full-time employment",
    PART_TIME_EMPLOYMENT: "Part-time employment",
    INTERNSHIP: "Internship",
    APPRENTICESHIP: "Apprenticeship",
    FREELANCE: "Freelance",
    SELF_EMPLOYMENT: "Self-employment",
    VOLUNTEERING: "Volunteering",
    CONTRACT: "Contract",
    ACADEMIC_PROJECT: "Academic project",
  };
  return labels[norm] || rawType.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export interface EducationInputItem {
  id?: string;
  requiredQualificationLevel?: string | null;
  isMandatory?: boolean | null;
  acceptedFields?: string[];
  completionRequirement?: string | null;
  studentQualificationLevel?: string | null;
  studentFieldOfStudy?: string | null;
  studentCompletionStatus?: string | null;
  assessmentStatus: string;
  qualificationMatch?: boolean | null;
  fieldMatch?: boolean | null;
  completionMatch?: boolean | null;
  notes?: string | null;
}

export interface EducationModalSummary {
  statusLabel: string;
  tone: PresentationTone;
  summarySentence: string;
  requirementCount: number;
}

function buildStudentQualificationSubject(item?: EducationInputItem): string {
  if (!item) return "Your recorded qualification";
  const levelName = resolveQualificationName(item.studentQualificationLevel);
  const field = item.studentFieldOfStudy?.trim();
  if (levelName !== UNSPECIFIED_QUALIFICATION_LABEL && field) {
    return `Your ${levelName} in ${field}`;
  }
  if (levelName !== UNSPECIFIED_QUALIFICATION_LABEL) {
    return `Your ${levelName}`;
  }
  if (field) {
    return `Your qualification in ${field}`;
  }
  return "Your recorded qualification";
}

function hasRawInternalTokens(text?: string | null): boolean {
  if (!text) return false;
  return /\bSL(?:QF|FQ)[_\-\s]?\d+\b|\bPARTIAL_OR_IN_PROGRESS\b|\bSTUDENT_DATA_UNAVAILABLE\b|\bRELEVANCE_UNCLEAR\b|\bMandatory flag is unspecified\b/i.test(
    text,
  );
}

/**
 * Produces a concise, non-repetitive education summary for the student result modal.
 */
export function summarizeEducationForModal(
  educationResults: EducationInputItem[] | undefined | null,
): EducationModalSummary {
  const items = educationResults || [];
  if (items.length === 0) {
    return {
      statusLabel: "No requirement specified",
      tone: "grey",
      summarySentence: "No education requirement was specified for this target.",
      requirementCount: 0,
    };
  }

  const normalizedStatuses = items.map((i) => (i.assessmentStatus || "").trim().toUpperCase());
  const allMet = normalizedStatuses.every((s) => s === "MET");
  const allUnavailable = normalizedStatuses.every((s) => s === "STUDENT_DATA_UNAVAILABLE");
  const allNotMet = normalizedStatuses.every((s) => s === "NOT_MET");

  const primaryStudentItem =
    items.find((i) => i.studentQualificationLevel || i.studentFieldOfStudy || i.studentCompletionStatus) ||
    items[0];
  const subject = buildStudentQualificationSubject(primaryStudentItem);

  if (allMet) {
    return {
      statusLabel: "Meets requirement",
      tone: "green",
      summarySentence: `${subject} meets the education ${items.length === 1 ? "requirement" : "requirements"} for this target.`,
      requirementCount: items.length,
    };
  }

  if (allUnavailable) {
    const reqNames = Array.from(
      new Set(
        items
          .map((i) => resolveQualificationName(i.requiredQualificationLevel))
          .filter((n) => n !== UNSPECIFIED_QUALIFICATION_LABEL),
      ),
    );
    const reqClause =
      reqNames.length === 1
        ? `This target asks for a ${reqNames[0]}.`
        : "This target specifies academic qualification requirements.";
    return {
      statusLabel: "Insufficient information",
      tone: "grey",
      summarySentence: `${reqClause} No academic qualification has been recorded in your profile to compare against it.`,
      requirementCount: items.length,
    };
  }

  const inProgressItems = items.filter(
    (i) =>
      (i.studentCompletionStatus || "").trim().toUpperCase() === "IN_PROGRESS" &&
      (i.assessmentStatus || "").trim().toUpperCase() === "PARTIAL_OR_IN_PROGRESS",
  );

  if (inProgressItems.length > 0) {
    const reqsExpectingCompleted = items.filter(
      (i) => (i.completionRequirement || "COMPLETED").trim().toUpperCase() === "COMPLETED",
    ).length;
    const metCount = normalizedStatuses.filter((s) => s === "MET").length;

    let secondSentence = "";
    if (reqsExpectingCompleted === items.length && items.length === 1) {
      secondSentence = "This requirement expects a completed qualification.";
    } else if (reqsExpectingCompleted === items.length) {
      secondSentence = "Requirements for this role expect a completed qualification.";
    } else if (reqsExpectingCompleted > 0 || metCount > 0) {
      secondSentence = "Some requirements for this role expect a completed qualification.";
    } else {
      secondSentence = "Completion status is still pending verification against target expectations.";
    }

    return {
      statusLabel: "In progress",
      tone: "amber",
      summarySentence: `${subject} is still in progress. ${secondSentence}`,
      requirementCount: items.length,
    };
  }

  if (allNotMet) {
    return {
      statusLabel: "Does not meet requirement",
      tone: "red",
      summarySentence: `${subject} does not currently meet the education ${items.length === 1 ? "requirement" : "requirements"} for this target.`,
      requirementCount: items.length,
    };
  }

  const hasInsufficientEquivalence = items.some(
    (i) =>
      i.qualificationMatch === null &&
      (i.assessmentStatus || "").trim().toUpperCase() === "PARTIAL_OR_IN_PROGRESS",
  );
  if (hasInsufficientEquivalence) {
    return {
      statusLabel: "Insufficient information",
      tone: "grey",
      summarySentence: `${subject} could not be automatically matched against all target qualification requirements.`,
      requirementCount: items.length,
    };
  }

  return {
    statusLabel: "Partially meets requirement",
    tone: "amber",
    summarySentence: `${subject} partially meets the education requirements for this target, though some field or qualification conditions differ.`,
    requirementCount: items.length,
  };
}

export interface PresentedEducationReportItem {
  requiredQualificationName: string;
  requiredCompletionLabel: string | null;
  mandatoryLabel: "Mandatory" | "Preferred" | null;
  acceptedFieldsText: string | null;
  studentSummary: string;
  outcomeLabel: string;
  outcomeTone: PresentationTone;
  explanation: string;
}

/**
 * Formats a single distinct education requirement for the detailed downloadable report.
 */
export function presentEducationRequirementForReport(
  edu: EducationInputItem,
): PresentedEducationReportItem {
  const requiredQualificationName = resolveQualificationName(edu.requiredQualificationLevel);
  const requiredCompletionLabel = formatRequiredCompletionCondition(edu.completionRequirement);
  const mandatoryLabel =
    edu.isMandatory === true ? "Mandatory" : edu.isMandatory === false ? "Preferred" : null;
  const accepted = (edu.acceptedFields || []).map((f) => f.trim()).filter(Boolean);
  const acceptedFieldsText = accepted.length > 0 ? accepted.join(", ") : null;

  const normStatus = (edu.assessmentStatus || "").trim().toUpperCase();
  const stuLevelName = resolveQualificationName(edu.studentQualificationLevel);
  const stuField = edu.studentFieldOfStudy?.trim();
  const stuCompletion = formatCompletionStatusLabel(edu.studentCompletionStatus);

  let studentSummary = "No academic qualification recorded";
  if (
    normStatus !== "STUDENT_DATA_UNAVAILABLE" &&
    (stuLevelName !== UNSPECIFIED_QUALIFICATION_LABEL || stuField || stuCompletion)
  ) {
    const base =
      stuLevelName !== UNSPECIFIED_QUALIFICATION_LABEL
        ? stuField
          ? `${stuLevelName} in ${stuField}`
          : stuLevelName
        : stuField || "Recorded qualification";
    studentSummary = stuCompletion ? `${base} (${stuCompletion})` : base;
  }

  let outcomeLabel = "Insufficient information";
  let outcomeTone: PresentationTone = "grey";
  const stuCompUpper = (edu.studentCompletionStatus || "").trim().toUpperCase();
  const reqCompUpper = (edu.completionRequirement || "COMPLETED").trim().toUpperCase();

  if (normStatus === "MET") {
    outcomeLabel = "Meets requirement";
    outcomeTone = "green";
  } else if (normStatus === "NOT_MET") {
    outcomeLabel = "Does not meet requirement";
    outcomeTone = "red";
  } else if (normStatus === "PARTIAL_OR_IN_PROGRESS") {
    if (edu.qualificationMatch === null) {
      outcomeLabel = "Insufficient information";
      outcomeTone = "grey";
    } else if (stuCompUpper === "IN_PROGRESS" && reqCompUpper === "COMPLETED") {
      outcomeLabel = "In progress";
      outcomeTone = "amber";
    } else {
      outcomeLabel = "Partially meets requirement";
      outcomeTone = "amber";
    }
  }

  let explanation = "";
  const safeExternalNote =
    edu.notes && !hasRawInternalTokens(edu.notes) ? edu.notes.trim() : "";

  if (safeExternalNote) {
    explanation = safeExternalNote;
  } else if (normStatus === "STUDENT_DATA_UNAVAILABLE") {
    explanation =
      requiredQualificationName !== UNSPECIFIED_QUALIFICATION_LABEL
        ? `Target asks for a ${requiredQualificationName}, and no academic qualification is recorded in your profile.`
        : "No academic qualification is recorded in your profile for this requirement.";
  } else if (normStatus === "MET") {
    explanation =
      requiredQualificationName !== UNSPECIFIED_QUALIFICATION_LABEL
        ? `Your qualification satisfies the ${requiredQualificationName} requirement.`
        : "Your qualification satisfies this education requirement.";
  } else if (normStatus === "PARTIAL_OR_IN_PROGRESS") {
    if (edu.qualificationMatch === null) {
      explanation =
        "No verified equivalence rule matches your recorded qualification level to this requirement.";
    } else {
      const unmetReasons: string[] = [];
      if (stuCompUpper === "IN_PROGRESS" && reqCompUpper === "COMPLETED") {
        unmetReasons.push("your qualification is still in progress while completion is required");
      } else if (edu.completionMatch === false) {
        unmetReasons.push("completion status does not match the required status");
      }
      if (edu.fieldMatch === false && acceptedFieldsText) {
        unmetReasons.push(`field of study differs from accepted fields (${acceptedFieldsText})`);
      } else if (edu.fieldMatch === null && acceptedFieldsText) {
        unmetReasons.push(`field of study could not be confirmed against ${acceptedFieldsText}`);
      }
      explanation =
        unmetReasons.length > 0
          ? `Meets the qualification level, but ${unmetReasons.join("; ")}.`
          : "Partially meets this education requirement.";
    }
  } else if (edu.qualificationMatch === false && requiredQualificationName !== UNSPECIFIED_QUALIFICATION_LABEL) {
    explanation = `Your recorded qualification level is below the required ${requiredQualificationName}.`;
  } else if (stuCompUpper === "NOT_COMPLETED") {
    explanation = "Your qualification is recorded as not completed.";
  } else if (edu.fieldMatch === false && acceptedFieldsText) {
    explanation = `Your field of study does not match the accepted fields (${acceptedFieldsText}).`;
  } else {
    explanation = "Does not meet this education requirement.";
  }

  return {
    requiredQualificationName,
    requiredCompletionLabel,
    mandatoryLabel,
    acceptedFieldsText,
    studentSummary,
    outcomeLabel,
    outcomeTone,
    explanation,
  };
}

export interface ExperienceEvidenceInput {
  id?: string;
  position?: string | null;
  experienceType?: string | null;
  countedMonths: number;
  isExcluded: boolean;
  exclusionReason?: string | null;
}

export interface ExperienceInputItem {
  id?: string;
  minimumYears?: number | null;
  requiredMonths?: number | null;
  qualifyingMonths?: number | null;
  relevantExperienceRequired?: boolean | null;
  acceptedExperienceTypes?: string[];
  assessmentStatus: string;
  notes?: string | null;
  evidence?: ExperienceEvidenceInput[];
}

export interface ExperienceModalSummary {
  statusLabel: string;
  tone: PresentationTone;
  summarySentence: string;
  requirementCount: number;
}

function resolveRequiredDurationLabel(exp: ExperienceInputItem): string | null {
  return formatExperienceDuration(exp.requiredMonths) || formatYearsDuration(exp.minimumYears);
}

/**
 * Produces an accurate one-sentence natural-language summary for the experience modal section.
 */
export function summarizeExperienceForModal(
  experienceResults: ExperienceInputItem[] | undefined | null,
): ExperienceModalSummary {
  const items = experienceResults || [];
  if (items.length === 0) {
    return {
      statusLabel: "No requirement specified",
      tone: "grey",
      summarySentence: "No experience requirement was specified for this target.",
      requirementCount: 0,
    };
  }

  // Pick highest-severity / representative assessment while avoiding contradictory claims
  const primary =
    items.find((i) => (i.assessmentStatus || "").toUpperCase() === "PARTIAL") ||
    items.find((i) => (i.assessmentStatus || "").toUpperCase() === "MET") ||
    items.find((i) => (i.assessmentStatus || "").toUpperCase() === "STUDENT_DATA_UNAVAILABLE") ||
    items[0];

  const normStatus = (primary.assessmentStatus || "").trim().toUpperCase();
  const reqDuration = resolveRequiredDurationLabel(primary);
  const qualDuration = formatExperienceDuration(primary.qualifyingMonths);
  const hasEvidence = (primary.evidence?.length ?? 0) > 0;
  const noteLower = (primary.notes || "").toLowerCase();
  const isRelevanceUnclear =
    noteLower.includes("relevance") ||
    noteLower.includes("could not be verified") ||
    hasEvidence;

  if (normStatus === "MET") {
    if (reqDuration && qualDuration) {
      const relWord = primary.relevantExperienceRequired ? "relevant experience" : "recorded experience";
      return {
        statusLabel: "Meets requirement",
        tone: "green",
        summarySentence: `You have ${qualDuration} of ${relWord} meeting the ${reqDuration} requested for this role.`,
        requirementCount: items.length,
      };
    }
    if (qualDuration) {
      return {
        statusLabel: "Meets requirement",
        tone: "green",
        summarySentence: `You have ${qualDuration} of recorded experience meeting this role's requirement.`,
        requirementCount: items.length,
      };
    }
    return {
      statusLabel: "Meets requirement",
      tone: "green",
      summarySentence: "Your recorded experience meets the requirement for this role.",
      requirementCount: items.length,
    };
  }

  if (normStatus === "PARTIAL") {
    if (qualDuration && reqDuration) {
      return {
        statusLabel: "Partially meets requirement",
        tone: "amber",
        summarySentence: `You have ${qualDuration} of experience counted towards the ${reqDuration} requested for this role.`,
        requirementCount: items.length,
      };
    }
    if (qualDuration) {
      return {
        statusLabel: "Partially meets requirement",
        tone: "amber",
        summarySentence: `You have ${qualDuration} of experience counted towards this role's requirement.`,
        requirementCount: items.length,
      };
    }
    return {
      statusLabel: "Partially meets requirement",
      tone: "amber",
      summarySentence: "Your recorded experience partially meets this role's requirement.",
      requirementCount: items.length,
    };
  }

  if (normStatus === "STUDENT_DATA_UNAVAILABLE") {
    if (isRelevanceUnclear && hasEvidence) {
      if (qualDuration && (primary.qualifyingMonths ?? 0) > 0 && reqDuration) {
        return {
          statusLabel: "Relevance unclear",
          tone: "amber",
          summarySentence: `You have ${qualDuration} of recorded experience; this role asks for at least ${reqDuration}.`,
          requirementCount: items.length,
        };
      }
      return {
        statusLabel: "Insufficient information",
        tone: "grey",
        summarySentence:
          "Your recorded experience is not sufficient to confirm whether you meet this role's experience requirement.",
        requirementCount: items.length,
      };
    }

    return {
      statusLabel: "No recorded experience",
      tone: "grey",
      summarySentence: reqDuration
        ? `No professional experience has been recorded in your profile; this role asks for at least ${reqDuration}.`
        : "No professional experience has been recorded in your profile.",
      requirementCount: items.length,
    };
  }

  // NOT_MET
  return {
    statusLabel: "Experience gap identified",
    tone: "red",
    summarySentence: reqDuration
      ? `No qualifying experience was confirmed towards the ${reqDuration} requested for this role.`
      : "Your recorded experience does not meet the experience requirement for this role.",
    requirementCount: items.length,
  };
}

export interface PresentedExperienceReportItem {
  minimumDurationLabel: string;
  recordedDurationLabel: string;
  relevanceLabel: string | null;
  outcomeLabel: string;
  outcomeTone: PresentationTone;
  explanation: string;
  evidenceItems: Array<{
    title: string;
    typeLabel: string;
    durationText: string;
    isExcluded: boolean;
  }>;
}

/**
 * Formats a detailed experience requirement breakdown for the downloadable report.
 */
export function presentExperienceRequirementForReport(
  exp: ExperienceInputItem,
): PresentedExperienceReportItem {
  const reqDuration = resolveRequiredDurationLabel(exp);
  const qualDuration = formatExperienceDuration(exp.qualifyingMonths);
  const normStatus = (exp.assessmentStatus || "").trim().toUpperCase();
  const hasEvidence = (exp.evidence?.length ?? 0) > 0;
  const noteLower = (exp.notes || "").toLowerCase();

  const minimumDurationLabel = reqDuration
    ? `At least ${reqDuration} required`
    : "No minimum duration specified";

  let recordedDurationLabel = "No qualifying experience recorded";
  if (normStatus === "STUDENT_DATA_UNAVAILABLE" && !hasEvidence) {
    recordedDurationLabel = "No professional experience recorded";
  } else if (normStatus === "STUDENT_DATA_UNAVAILABLE" || exp.qualifyingMonths === null || exp.qualifyingMonths === undefined) {
    recordedDurationLabel = "Duration or relevance could not be confirmed";
  } else if (qualDuration) {
    recordedDurationLabel = `${qualDuration} counted`;
  }

  const relevanceLabel =
    exp.relevantExperienceRequired === true
      ? "Relevant role required"
      : exp.relevantExperienceRequired === false
        ? "General experience accepted"
        : null;

  let outcomeLabel = "Insufficient information";
  let outcomeTone: PresentationTone = "grey";
  if (normStatus === "MET") {
    outcomeLabel = "Meets requirement";
    outcomeTone = "green";
  } else if (normStatus === "PARTIAL") {
    outcomeLabel = "Partially meets requirement";
    outcomeTone = "amber";
  } else if (normStatus === "NOT_MET") {
    outcomeLabel = "Does not meet requirement";
    outcomeTone = "red";
  } else if (normStatus === "STUDENT_DATA_UNAVAILABLE") {
    if (hasEvidence && noteLower.includes("relevance")) {
      outcomeLabel = "Relevance unclear";
      outcomeTone = "amber";
    } else if (!hasEvidence) {
      outcomeLabel = "No recorded experience";
      outcomeTone = "grey";
    } else {
      outcomeLabel = "Insufficient information";
      outcomeTone = "grey";
    }
  }

  let explanation = "";
  const safeExternalNote =
    exp.notes &&
    !hasRawInternalTokens(exp.notes) &&
    !/minimum\s+\d+\s+month\(s\)/i.test(exp.notes) &&
    !/qualifying\s+month\(s\)/i.test(exp.notes)
      ? exp.notes.trim()
      : "";

  if (safeExternalNote) {
    explanation = safeExternalNote;
  } else if (normStatus === "MET") {
    explanation =
      reqDuration && qualDuration
        ? `You have ${qualDuration} of qualifying experience, satisfying the ${reqDuration} requirement.`
        : "Your recorded experience satisfies this requirement.";
  } else if (normStatus === "PARTIAL") {
    explanation =
      reqDuration && qualDuration
        ? `You have ${qualDuration} of experience counted towards the ${reqDuration} requested for this role.`
        : "Your recorded experience partially meets this requirement.";
  } else if (normStatus === "STUDENT_DATA_UNAVAILABLE") {
    if (hasEvidence) {
      explanation =
        "Your recorded experience did not include sufficient role relevance or verified date details to confirm alignment with this requirement.";
    } else {
      explanation = reqDuration
        ? `No professional experience is currently recorded in your profile to compare against the ${reqDuration} requirement.`
        : "No professional experience is currently recorded in your profile.";
    }
  } else {
    explanation = reqDuration
      ? `No qualifying experience was verified towards the ${reqDuration} requested for this role.`
      : "Your recorded experience did not match the criteria for this requirement.";
  }

  const evidenceItems = (exp.evidence || []).map((ev) => {
    const cleanReason =
      ev.exclusionReason && !hasRawInternalTokens(ev.exclusionReason)
        ? ev.exclusionReason.trim()
        : null;
    const countedText = formatExperienceDuration(ev.countedMonths) || "0 months";
    return {
      title: ev.position?.trim() || "Recorded position",
      typeLabel: formatExperienceTypeLabel(ev.experienceType),
      durationText: ev.isExcluded
        ? cleanReason
          ? `Excluded — ${cleanReason}`
          : "Excluded from qualifying total"
        : `${countedText} counted`,
      isExcluded: ev.isExcluded,
    };
  });

  return {
    minimumDurationLabel,
    recordedDurationLabel,
    relevanceLabel,
    outcomeLabel,
    outcomeTone,
    explanation,
    evidenceItems,
  };
}

export interface ReadinessCountBreakdown {
  requirementsReviewed: number;
  includedInReadinessAssessment: number;
  notScored: number;
  extendedReferenceCount: number;
}

export function computeReadinessCountBreakdown(input: {
  totalRequirements?: number | null;
  assessableRequirements?: number | null;
  unassessedCount?: number | null;
  extendedCount?: number | null;
}): ReadinessCountBreakdown {
  const reviewed = Math.max(0, Number(input.totalRequirements ?? 0));
  const notScored = Math.max(0, Number(input.unassessedCount ?? 0));
  const included =
    input.assessableRequirements !== null && input.assessableRequirements !== undefined
      ? Math.max(0, Number(input.assessableRequirements))
      : Math.max(0, reviewed - notScored);
  const extendedReferenceCount = Math.max(0, Number(input.extendedCount ?? 0));

  return {
    requirementsReviewed: reviewed,
    includedInReadinessAssessment: included,
    notScored,
    extendedReferenceCount,
  };
}

export interface CoreScopedSkillInput {
  id: string;
  industryRequirementId?: string;
  requiredSkillName: string;
  matchType: string;
  resultStatus: string;
  satisfaction?: number;
  coverageCredit?: number;
  gap?: number;
}

export interface CoreAssessmentScopeSummary<TSkill extends CoreScopedSkillInput> {
  coreSkills: TSkill[];
  coreRequirementsSelected: number;
  coreIncludedInScore: number;
  coreUnassessedCount: number;
  coreMatchedCount: number;
  corePartiallyMatchedCount: number;
  coreMissingCount: number;
  extendedCount: number;
  excludedUnmappedCount: number;
  totalProfileRequirements: number;
}

function isSkillUnassessed(skill: CoreScopedSkillInput): boolean {
  const status = (skill.resultStatus || "").toUpperCase();
  const match = (skill.matchType || "").toUpperCase();
  return status === "UNASSESSED" || match === "UNASSESSED";
}

function isSkillMatched(skill: CoreScopedSkillInput): boolean {
  if (isSkillUnassessed(skill)) return false;
  const status = (skill.resultStatus || "").toUpperCase();
  return status === "MATCHED" || status === "PARTIALLY_COVERED" || status === "SATISFIED";
}

function isSkillMissingOrDeficient(skill: CoreScopedSkillInput): boolean {
  if (isSkillUnassessed(skill)) return false;
  const status = (skill.resultStatus || "").toUpperCase();
  return status === "MISSING" || status === "DEFICIENT";
}

/**
 * Separates selected core requirements from extended ROLE and excluded/unmapped requirements
 * using the persisted Phase 2 selectionDiagnostics snapshot without altering readiness scores.
 */
export function scopeCoreAssessmentResults<TSkill extends CoreScopedSkillInput>(input: {
  profileType?: "ROLE" | "VACANCY" | null;
  skills: TSkill[];
  selectionDiagnostics?: Record<string, unknown> | null;
  extendedRequirements?: Array<{
    requirementId?: string;
    skillId?: string | null;
    standardName?: string;
  }>;
  totalRequirementsFallback?: number;
  unassessedCountFallback?: number;
}): CoreAssessmentScopeSummary<TSkill> {
  const { profileType, skills, selectionDiagnostics, extendedRequirements = [] } = input;
  const diag = selectionDiagnostics && typeof selectionDiagnostics === "object" ? selectionDiagnostics : null;

  const decisionsRaw = Array.isArray(diag?.requirementDecisions)
    ? (diag.requirementDecisions as Array<Record<string, unknown>>)
    : [];

  const coreIds = new Set<string>();
  const extendedIds = new Set<string>();
  const excludedIds = new Set<string>();
  const coreNames = new Set<string>();
  const extendedNames = new Set<string>();
  const excludedNames = new Set<string>();

  for (const d of decisionsRaw) {
    const scope = typeof d.scope === "string" ? d.scope.trim().toUpperCase() : "";
    const reqId = typeof d.requirementId === "string" ? d.requirementId.trim() : "";
    const name = typeof d.standardName === "string" ? d.standardName.trim().toLowerCase() : "";
    if (scope === "CORE") {
      if (reqId) coreIds.add(reqId);
      if (name) coreNames.add(name);
    } else if (scope === "EXTENDED") {
      if (reqId) extendedIds.add(reqId);
      if (name) extendedNames.add(name);
    } else if (scope === "EXCLUDED") {
      if (reqId) excludedIds.add(reqId);
      if (name) excludedNames.add(name);
    }
  }

  for (const ext of extendedRequirements) {
    if (ext.requirementId) extendedIds.add(ext.requirementId.trim());
    if (ext.standardName) extendedNames.add(ext.standardName.trim().toLowerCase());
  }

  let coreSkills: TSkill[];
  if (profileType === "VACANCY") {
    coreSkills = skills;
  } else if (coreIds.size > 0) {
    coreSkills = skills.filter((s) => {
      const reqId = (s.industryRequirementId || "").trim();
      const idVal = (s.id || "").trim();
      const nameVal = (s.requiredSkillName || "").trim().toLowerCase();
      if (reqId && coreIds.has(reqId)) return true;
      if (idVal && coreIds.has(idVal)) return true;
      if (!reqId && nameVal && coreNames.has(nameVal)) return true;
      if (
        (reqId && (extendedIds.has(reqId) || excludedIds.has(reqId))) ||
        (idVal && (extendedIds.has(idVal) || excludedIds.has(idVal)))
      ) {
        return false;
      }
      return false;
    });
  } else if (extendedIds.size > 0 || extendedNames.size > 0 || excludedIds.size > 0 || excludedNames.size > 0) {
    coreSkills = skills.filter((s) => {
      const reqId = (s.industryRequirementId || "").trim();
      const idVal = (s.id || "").trim();
      const nameVal = (s.requiredSkillName || "").trim().toLowerCase();
      if (reqId && (extendedIds.has(reqId) || excludedIds.has(reqId))) return false;
      if (idVal && (extendedIds.has(idVal) || excludedIds.has(idVal))) return false;
      if (nameVal && (extendedNames.has(nameVal) || excludedNames.has(nameVal))) return false;
      return true;
    });
  } else {
    // Legacy snapshots without Phase 2 diagnostics: keep non-unassessed skills as scored core items
    coreSkills = skills.filter((s) => !isSkillUnassessed(s));
  }

  // Reconcile core vs non-core counts cleanly using diagnostics first, falling back to coreSkills
  const coreUnassessedCount = coreSkills.filter(isSkillUnassessed).length;
  const diagCoreCount =
    typeof diag?.selectedCoreCount === "number" && Number.isFinite(diag.selectedCoreCount)
      ? Math.max(0, diag.selectedCoreCount)
      : null;

  const coreRequirementsSelected =
    profileType !== "VACANCY" && diagCoreCount !== null
      ? Math.max(diagCoreCount, coreSkills.length)
      : coreSkills.length > 0
        ? coreSkills.length
        : Math.max(0, Number(input.totalRequirementsFallback ?? 0) - Number(input.unassessedCountFallback ?? 0));

  const coreIncludedInScore = Math.max(0, coreRequirementsSelected - coreUnassessedCount);

  const coreMatchedCount = coreSkills.filter(isSkillMatched).length;
  const corePartiallyMatchedCount = coreSkills.filter((s) => {
    if (!isSkillMatched(s)) return false;
    const sat = s.satisfaction;
    const gap = s.gap;
    const status = (s.resultStatus || "").toUpperCase();
    return (
      status === "PARTIALLY_COVERED" ||
      (typeof sat === "number" && sat < 0.999) ||
      (typeof gap === "number" && gap > 1e-6)
    );
  }).length;
  const coreMissingCount = coreSkills.filter(isSkillMissingOrDeficient).length;

  const extendedCount =
    profileType === "VACANCY"
      ? 0
      : typeof diag?.extendedRequirementCount === "number" && Number.isFinite(diag.extendedRequirementCount)
        ? Math.max(0, diag.extendedRequirementCount)
        : extendedRequirements.length;

  const excludedUnmappedCount =
    typeof diag?.excludedInvalidCount === "number" && Number.isFinite(diag.excludedInvalidCount)
      ? Math.max(0, diag.excludedInvalidCount)
      : Math.max(
          0,
          Number(input.unassessedCountFallback ?? 0) - coreUnassessedCount - extendedCount,
        );

  const totalProfileRequirements =
    typeof diag?.originalRequirementCount === "number" && Number.isFinite(diag.originalRequirementCount)
      ? Math.max(0, diag.originalRequirementCount)
      : coreRequirementsSelected + extendedCount + excludedUnmappedCount;

  return {
    coreSkills,
    coreRequirementsSelected,
    coreIncludedInScore,
    coreUnassessedCount,
    coreMatchedCount,
    corePartiallyMatchedCount,
    coreMissingCount,
    extendedCount,
    excludedUnmappedCount,
    totalProfileRequirements,
  };
}

export interface ComparableHistoryRecord {
  analysis_id?: string;
  analysisId?: string;
  role_id?: string;
  roleId?: string;
  role_name?: string | null;
  roleName?: string | null;
  profile_type?: string | null;
  career_level?: string | null;
  scoring_config_version?: string | null;
  readiness_percentage?: number | null;
  readinessScore?: number | null;
  status: string;
  started_at?: string;
  createdAt?: string;
  created_at?: string;
  completed_at?: string | null;
  completedAt?: string | null;
}

export interface ComparableTargetOption {
  targetKey: string;
  roleId: string;
  roleName: string;
  careerLevel: string;
  careerLevelLabel: string;
  count: number;
  latestTimestamp: string;
}

export type ProgressGranularity = "INDIVIDUAL" | "WEEKLY" | "MONTHLY";

export interface ComparableProgressPoint {
  key: string;
  label: string;
  fullDateLabel: string;
  score: number;
  runCount: number;
  analysisId: string | null;
  scoringConfigVersions: string[];
}

export interface ComparableProgressSeries {
  availableTargets: ComparableTargetOption[];
  selectedTarget: ComparableTargetOption | null;
  granularity: ProgressGranularity;
  points: ComparableProgressPoint[];
  hasMixedScoringPolicies: boolean;
  scoringPolicyVersions: string[];
  rawRunCount: number;
}

function formatShortCareerLevel(level: string): string {
  const map: Record<string, string> = {
    INTERN: "Intern",
    INTERNSHIP: "Intern",
    TRAINEE: "Trainee",
    JUNIOR: "Junior",
    ENTRY_LEVEL: "Entry Level",
    MID_LEVEL: "Mid Level",
    MID: "Mid Level",
    SENIOR: "Senior",
    LEAD: "Lead",
    PRINCIPAL: "Principal",
    EXECUTIVE: "Executive",
  };
  const norm = level.trim().toUpperCase();
  return map[norm] || level;
}

function extractNumericScore(item: ComparableHistoryRecord): number | null {
  const raw = item.readiness_percentage ?? item.readinessScore;
  if (raw === null || raw === undefined) return null;
  const num = Number(raw);
  return Number.isFinite(num) ? num : null;
}

function extractTimestampIso(item: ComparableHistoryRecord): string {
  return item.completed_at || item.completedAt || item.started_at || item.createdAt || item.created_at || "";
}

function formatMonthDay(ms: number): string {
  const d = new Date(ms);
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${months[d.getUTCMonth()]} ${d.getUTCDate()}`;
}

function formatMonthYear(ms: number): string {
  const d = new Date(ms);
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${months[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

function formatFullDateTime(ms: number): string {
  const d = new Date(ms);
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  return `${d.getUTCDate()} ${months[d.getUTCMonth()]} ${d.getUTCFullYear()} ${hh}:${mm} UTC`;
}

/**
 * Builds a comparable readiness progression series strictly scoped to completed ROLE analyses
 * matching the same canonical role_id and career_level, with adaptive time aggregation.
 */
export function buildComparableProgressSeries(
  items: ComparableHistoryRecord[],
  selectedTargetKey?: string,
): ComparableProgressSeries {
  const completedRoleRuns = (items || []).filter((item) => {
    if (item.status !== "COMPLETED") return false;
    const profileType = (item.profile_type || "").trim().toUpperCase();
    // Strictly exclude VACANCY analyses from ROLE progress tracking
    if (profileType === "VACANCY") return false;
    if (profileType && profileType !== "ROLE") return false;
    const score = extractNumericScore(item);
    const roleId = (item.role_id || item.roleId || "").trim();
    const level = (item.career_level || "").trim().toUpperCase();
    return score !== null && Boolean(roleId) && Boolean(level);
  });

  const targetMap = new Map<
    string,
    {
      option: ComparableTargetOption;
      runs: Array<{ item: ComparableHistoryRecord; ms: number; score: number; id: string }>;
    }
  >();

  for (const item of completedRoleRuns) {
    const roleId = (item.role_id || item.roleId || "").trim();
    const level = (item.career_level || "").trim().toUpperCase();
    const key = `${roleId}::${level}`;
    const ts = extractTimestampIso(item);
    const ms = ts ? Date.parse(ts) : 0;
    const safeMs = Number.isFinite(ms) ? ms : 0;
    const score = extractNumericScore(item) as number;
    const id = (item.analysis_id || item.analysisId || "").trim();
    const roleName = (item.role_name || item.roleName || roleId).trim();

    let entry = targetMap.get(key);
    if (!entry) {
      entry = {
        option: {
          targetKey: key,
          roleId,
          roleName,
          careerLevel: level,
          careerLevelLabel: formatShortCareerLevel(level),
          count: 0,
          latestTimestamp: ts,
        },
        runs: [],
      };
      targetMap.set(key, entry);
    }
    entry.runs.push({ item, ms: safeMs, score, id });
    entry.option.count += 1;
    if (ts && (!entry.option.latestTimestamp || safeMs > Date.parse(entry.option.latestTimestamp))) {
      entry.option.latestTimestamp = ts;
      entry.option.roleName = roleName;
    }
  }

  const availableTargets = Array.from(targetMap.values())
    .map((v) => v.option)
    .sort((a, b) => {
      if (b.count !== a.count) return b.count - a.count;
      return Date.parse(b.latestTimestamp || "0") - Date.parse(a.latestTimestamp || "0");
    });

  const chosenKey =
    selectedTargetKey && targetMap.has(selectedTargetKey)
      ? selectedTargetKey
      : availableTargets[0]?.targetKey ?? "";

  if (!chosenKey || !targetMap.has(chosenKey)) {
    return {
      availableTargets,
      selectedTarget: null,
      granularity: "INDIVIDUAL",
      points: [],
      hasMixedScoringPolicies: false,
      scoringPolicyVersions: [],
      rawRunCount: 0,
    };
  }

  const chosen = targetMap.get(chosenKey)!;
  const sortedRuns = [...chosen.runs].sort((a, b) => {
    if (a.ms !== b.ms) return a.ms - b.ms;
    return a.id.localeCompare(b.id);
  });

  const allVersions = Array.from(
    new Set(
      sortedRuns
        .map((r) => (r.item.scoring_config_version || "").trim())
        .filter(Boolean),
    ),
  );
  const hasMixedScoringPolicies = allVersions.length > 1;

  const spanDays =
    sortedRuns.length >= 2
      ? Math.max(0, (sortedRuns[sortedRuns.length - 1].ms - sortedRuns[0].ms) / 86_400_000)
      : 0;

  let granularity: ProgressGranularity = "INDIVIDUAL";
  if (sortedRuns.length > 6 && spanDays > 90) {
    granularity = "MONTHLY";
  } else if (sortedRuns.length > 6 && spanDays > 14) {
    granularity = "WEEKLY";
  }

  const points: ComparableProgressPoint[] = [];

  if (granularity === "INDIVIDUAL") {
    // Disambiguate multiple runs on the same calendar date with a run suffix
    const dayTotals = new Map<string, number>();
    for (const r of sortedRuns) {
      const day = formatMonthDay(r.ms);
      dayTotals.set(day, (dayTotals.get(day) ?? 0) + 1);
    }
    const daySeen = new Map<string, number>();
    for (const r of sortedRuns) {
      const day = formatMonthDay(r.ms);
      const seen = (daySeen.get(day) ?? 0) + 1;
      daySeen.set(day, seen);
      const totalSameDay = dayTotals.get(day) ?? 1;
      const ver = (r.item.scoring_config_version || "").trim();
      points.push({
        key: r.id || `${day}-${seen}`,
        label: totalSameDay > 1 ? `${day} (#${seen})` : day,
        fullDateLabel: formatFullDateTime(r.ms),
        score: Math.round(r.score),
        runCount: 1,
        analysisId: r.id || null,
        scoringConfigVersions: ver ? [ver] : [],
      });
    }
  } else if (granularity === "WEEKLY") {
    const weekBuckets = new Map<
      string,
      { label: string; startMs: number; scores: number[]; versions: Set<string>; singleId: string | null }
    >();
    for (const r of sortedRuns) {
      const d = new Date(r.ms);
      const dayOfWeek = (d.getUTCDay() + 6) % 7; // Monday = 0
      const weekStart = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() - dayOfWeek);
      const weekKey = String(weekStart);
      let bucket = weekBuckets.get(weekKey);
      if (!bucket) {
        bucket = {
          label: `Wk ${formatMonthDay(weekStart)}`,
          startMs: weekStart,
          scores: [],
          versions: new Set<string>(),
          singleId: r.id || null,
        };
        weekBuckets.set(weekKey, bucket);
      } else {
        bucket.singleId = null;
      }
      bucket.scores.push(r.score);
      const ver = (r.item.scoring_config_version || "").trim();
      if (ver) bucket.versions.add(ver);
    }
    for (const [k, b] of weekBuckets.entries()) {
      const avg = Math.round(b.scores.reduce((s, v) => s + v, 0) / b.scores.length);
      points.push({
        key: k,
        label: b.label,
        fullDateLabel: `Week of ${formatMonthDay(b.startMs)} (${b.scores.length} run${b.scores.length === 1 ? "" : "s"})`,
        score: avg,
        runCount: b.scores.length,
        analysisId: b.scores.length === 1 ? b.singleId : null,
        scoringConfigVersions: Array.from(b.versions),
      });
    }
  } else {
    const monthBuckets = new Map<
      string,
      { label: string; scores: number[]; versions: Set<string>; singleId: string | null }
    >();
    for (const r of sortedRuns) {
      const d = new Date(r.ms);
      const monthKey = `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
      let bucket = monthBuckets.get(monthKey);
      if (!bucket) {
        bucket = {
          label: formatMonthYear(r.ms),
          scores: [],
          versions: new Set<string>(),
          singleId: r.id || null,
        };
        monthBuckets.set(monthKey, bucket);
      } else {
        bucket.singleId = null;
      }
      bucket.scores.push(r.score);
      const ver = (r.item.scoring_config_version || "").trim();
      if (ver) bucket.versions.add(ver);
    }
    for (const [k, b] of monthBuckets.entries()) {
      const avg = Math.round(b.scores.reduce((s, v) => s + v, 0) / b.scores.length);
      points.push({
        key: k,
        label: b.label,
        fullDateLabel: `${b.label} (${b.scores.length} run${b.scores.length === 1 ? "" : "s"})`,
        score: avg,
        runCount: b.scores.length,
        analysisId: b.scores.length === 1 ? b.singleId : null,
        scoringConfigVersions: Array.from(b.versions),
      });
    }
  }

  return {
    availableTargets,
    selectedTarget: chosen.option,
    granularity,
    points,
    hasMixedScoringPolicies,
    scoringPolicyVersions: allVersions,
    rawRunCount: sortedRuns.length,
  };
}

const SKILL_PROFICIENCY_LABELS: Record<string, string> = {
  BEGINNER: "Beginner",
  BASIC: "Beginner",
  INTERMEDIATE: "Intermediate",
  PROFICIENT: "Proficient",
  ADVANCED: "Advanced",
  EXPERT: "Expert",
};

/**
 * Converts internal skill proficiency enums into ordinary readable labels and hides unset markers.
 */
export function humanizeSkillProficiency(level?: string | null): string | null {
  if (!level || typeof level !== "string") return null;
  const norm = level.trim().toUpperCase();
  if (!norm || ["NONE", "NOT_ASSESSED", "UNSPECIFIED", "NULL"].includes(norm)) {
    return null;
  }
  return SKILL_PROFICIENCY_LABELS[norm] || norm.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

/**
 * Converts internal RAG evidence provenance tags into plain student-friendly descriptions.
 */
export function humanizeRagProvenance(provenance?: string | null): string {
  if (!provenance || typeof provenance !== "string") {
    return "From your completed assessment";
  }
  const trimmed = provenance.trim();
  if (!trimmed) return "From your completed assessment";
  const norm = trimmed.toUpperCase();
  if (norm === "SELF_REPORTED") return "Based on your self-reported experience";
  if (["ASSESSMENT", "VERIFIED_PROJECT", "PROJECT", "CERTIFICATE", "GITHUB", "VERIFIED"].includes(norm)) {
    return "Supported by your submitted profile evidence";
  }
  if (norm === "INFERRED") return "Inferred from related profile evidence";
  if (norm === "DETERMINISTIC_SNAPSHOT") return "From your completed assessment";
  if (norm === "C01_JOB_AD_EXCERPT") return "From target role requirements";
  if (norm === "DETERMINISTIC_PRIORITY_RANKING") return "From prioritized skill recommendations";
  if (norm === "DETERMINISTIC_EDUCATION_COMPARISON") return "From your education comparison";
  if (norm === "DETERMINISTIC_EXPERIENCE_COMPARISON") return "From your experience comparison";
  if (norm === "PHASE2_ROLE_CORE_SELECTION") return "Additional industry requirement (not scored)";
  // If already a natural-language sentence from the backend fallback or validator, return cleanly
  if (trimmed.includes(" ") && !/^[A-Z0-9_]+$/.test(trimmed)) {
    return trimmed;
  }
  return trimmed.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

/**
 * Sanitizes historical snapshot prose so internal taxonomy terms, enums, or UUIDs are not exposed to students.
 */
export function humanizeStudentFacingText(text?: string | null): string {
  if (!text) return "";
  return String(text)
    .replace(/\(Required:\s*UNSPECIFIED[^)]*\)/gi, "")
    .replace(/\bSL(?:QF|FQ)[_\-\s]?(\d{1,2})\b/gi, (m) => resolveQualificationName(m))
    .replace(/\s*['"]?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}['"]?/gi, "")
    .replace(/\bDETERMINISTIC_SNAPSHOT\b/g, "your saved assessment")
    .replace(/\bSELF_REPORTED\b/g, "self-reported experience")
    .replace(/\bSTUDENT_DATA_UNAVAILABLE\b/g, "information not available in your profile")
    .replace(/\bPARTIAL_OR_IN_PROGRESS\b/g, "partially met or still in progress")
    .replace(/\bRELEVANCE_UNCLEAR\b/g, "relevance unclear from available details")
    .replace(/\bUNASSESSED\b/g, "not included due to limited information")
    .replace(/\bUNSPECIFIED\b/g, "not specified")
    .replace(/\bEXACT canonical identity\b/gi, "an exact match")
    .replace(/\bcanonical taxonomy mapping\b/gi, "matching skill information")
    .replace(/,?\s*leaving a (?:full )?capability gap of [\d.]+\b/gi, "")
    .replace(/\s{2,}/g, " ")
    .trim();
}
