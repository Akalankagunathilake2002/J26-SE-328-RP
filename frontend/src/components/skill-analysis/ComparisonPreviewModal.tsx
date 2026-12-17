"use client";

import React, { useState } from "react";
import {
  Briefcase,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileText,
  GraduationCap,
  Info,
  Layers,
  Loader2,
  ShieldCheck,
  UserCheck,
  X,
  Zap,
} from "lucide-react";
import {
  STUDENT_MODAL_CARD,
  STUDENT_MODAL_OVERLAY,
  STUDENT_PRIMARY_BUTTON,
  STUDENT_SECONDARY_BUTTON,
  StudentBadge,
} from "@/components/student/ui";
import {
  formatCompletionStatusLabel,
  resolveQualificationName,
  UNSPECIFIED_QUALIFICATION_LABEL,
} from "@/lib/assessmentPresentation";
import type { LatestProficiencyResponse, SkillProfile } from "@/lib/profileApi";
import {
  formatCareerLevel,
  type IndustryProfileDetailResponse,
  type IndustryProfileRequirementItem,
} from "@/lib/readinessApi";

export interface ComparisonPreviewSummary {
  profileType: "ROLE" | "VACANCY";
  targetTitle: string;
  domainLabel: string | null;
  careerLevelLabel: string | null;
  profileVersion: string | null;
  coreRequirements: IndustryProfileRequirementItem[];
  extendedRequirements: IndustryProfileRequirementItem[];
  excludedCount: number;
  requiredCount: number;
  preferredCount: number;
  educationRequirementCount: number;
  experienceRequirementCount: number;
  studentProfileVersion: string | null;
  studentSkillCount: number;
  selfReportedSkillCount: number;
  independentlyVerifiedSkillCount: number;
  unassessedSkillCount: number;
  evidenceCount: number;
  studentEducationCount: number;
  studentExperienceCount: number;
}

/**
 * Derives a factual pre-analysis comparison summary strictly from backend target
 * metadata (selection_preview / core_requirement_ids) and the student's saved C02 profile.
 */
export function buildComparisonPreviewSummary(
  targetDetail: IndustryProfileDetailResponse,
  savedProfile: SkillProfile | null,
  latestProficiency: LatestProficiencyResponse | null,
): ComparisonPreviewSummary {
  const profileType: "ROLE" | "VACANCY" =
    targetDetail.profile_type === "VACANCY" ? "VACANCY" : "ROLE";
  const allReqs = targetDetail.requirements || [];

  let coreRequirements = allReqs;
  let extendedRequirements: IndustryProfileRequirementItem[] = [];
  let excludedCount = 0;

  if (profileType === "ROLE") {
    const coreSet = new Set(targetDetail.core_requirement_ids || []);
    const extSet = new Set(targetDetail.selection_preview?.extended_requirement_ids || []);
    const excSet = new Set(targetDetail.selection_preview?.excluded_requirement_ids || []);

    if (coreSet.size > 0) {
      coreRequirements = allReqs.filter((r) => coreSet.has(r.id));
      extendedRequirements =
        extSet.size > 0
          ? allReqs.filter((r) => extSet.has(r.id))
          : allReqs.filter((r) => !coreSet.has(r.id) && !excSet.has(r.id));
      excludedCount =
        targetDetail.selection_preview?.excluded_invalid_count ?? excSet.size;
    }
  }

  const requiredCount = allReqs.filter(
    (r) => String(r.importance || "").toUpperCase() === "REQUIRED",
  ).length;
  const preferredCount = allReqs.filter(
    (r) => String(r.importance || "").toUpperCase() === "PREFERRED",
  ).length;

  const studentSkills = savedProfile?.skills || [];
  const authMap = new Map(
    (latestProficiency?.skills || []).map((s) => [s.skill_id, s]),
  );

  let selfReportedSkillCount = 0;
  let independentlyVerifiedSkillCount = 0;
  let unassessedSkillCount = 0;
  let evidenceCount = 0;

  for (const sk of studentSkills) {
    evidenceCount += sk.evidence?.length || 0;
    const auth = sk.skill_id ? authMap.get(sk.skill_id) : undefined;
    const level = auth?.proficiency_level ?? sk.proficiency_level ?? null;
    const source = (auth?.proficiency_source ?? sk.proficiency_source ?? "").toUpperCase();

    if (!level || source === "NOT_ASSESSED") {
      unassessedSkillCount += 1;
    } else if (source === "SELF_REPORTED") {
      selfReportedSkillCount += 1;
    } else {
      independentlyVerifiedSkillCount += 1;
    }
  }

  return {
    profileType,
    targetTitle: targetDetail.role_name || "Target Profile",
    domainLabel: targetDetail.domain_name || targetDetail.domain_id || null,
    careerLevelLabel:
      profileType === "ROLE" && targetDetail.career_level
        ? formatCareerLevel(targetDetail.career_level)
        : null,
    profileVersion: targetDetail.profile_version || null,
    coreRequirements,
    extendedRequirements,
    excludedCount,
    requiredCount,
    preferredCount,
    educationRequirementCount: targetDetail.education_requirements?.length || 0,
    experienceRequirementCount: targetDetail.experience_requirements?.length || 0,
    studentProfileVersion: latestProficiency?.profile_version || null,
    studentSkillCount: studentSkills.length,
    selfReportedSkillCount,
    independentlyVerifiedSkillCount,
    unassessedSkillCount,
    evidenceCount,
    studentEducationCount: savedProfile?.education?.length || 0,
    studentExperienceCount: savedProfile?.experience?.length || 0,
  };
}

interface ComparisonPreviewModalProps {
  isOpen: boolean;
  summary: ComparisonPreviewSummary | null;
  savedProfile: SkillProfile | null;
  submitting: boolean;
  onClose: () => void;
  onConfirm: () => void;
}

export function ComparisonPreviewModal({
  isOpen,
  summary,
  savedProfile,
  submitting,
  onClose,
  onConfirm,
}: ComparisonPreviewModalProps) {
  const [showExtended, setShowExtended] = useState(false);

  if (!isOpen || !summary) {
    return null;
  }

  const isVacancy = summary.profileType === "VACANCY";

  return (
    <div
      className={STUDENT_MODAL_OVERLAY}
      role="dialog"
      aria-modal="true"
      aria-labelledby="comparison-preview-title"
    >
      <div className={`${STUDENT_MODAL_CARD} flex max-h-[90vh] max-w-3xl flex-col`}>
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#e4dfd5] bg-[#faf8f4] px-6 py-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <StudentBadge tone={isVacancy ? "blue" : "purple"}>
                {isVacancy ? (
                  <Building2 className="size-3" aria-hidden="true" />
                ) : (
                  <Briefcase className="size-3" aria-hidden="true" />
                )}
                <span>{isVacancy ? "Vacancy Analysis" : "Career Role Analysis"}</span>
              </StudentBadge>
              {summary.profileVersion && (
                <span className="text-xs font-medium text-[#5f5f5f]">
                  Profile {summary.profileVersion}
                </span>
              )}
            </div>
            <h2
              id="comparison-preview-title"
              className="mt-1.5 font-display text-lg font-semibold text-[#141413] sm:text-xl"
            >
              Comparison Preview: {summary.targetTitle}
              {summary.careerLevelLabel ? ` — ${summary.careerLevelLabel}` : ""}
            </h2>
            {summary.domainLabel && (
              <p className="mt-0.5 text-xs font-medium text-[#5f5f5f]">
                Domain: {summary.domainLabel}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close comparison preview"
            className="cursor-pointer rounded-xl border border-[#d9d3c6] bg-white p-2 text-[#5f5f5f] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413] disabled:opacity-50"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>

        {/* Body */}
        <div className="space-y-4 overflow-y-auto p-6">
          {/* Policy explanation */}
          <div className="flex items-start gap-2.5 rounded-2xl border border-[#d8c7ff] bg-[#faf8ff] p-3.5 text-xs font-medium text-[#141413]">
            <Info className="mt-0.5 size-4 shrink-0 text-[#5b3df5]" aria-hidden="true" />
            <p>
              {isVacancy
                ? "This analysis evaluates all requirements supplied by this vacancy, preserving Required and Preferred weightings."
                : "Your readiness score is based on the selected high-demand core skills. Other industry skills remain visible as additional requirements, but they do not dilute your primary score."}
            </p>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {/* Student Side */}
            <div className="space-y-3 rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] p-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="flex items-center gap-1.5 text-sm font-semibold text-[#141413]">
                  <UserCheck className="size-4 text-[#5b3df5]" aria-hidden="true" />
                  <span>Your Student Profile</span>
                </h3>
                {summary.studentProfileVersion && (
                  <span className="rounded-full border border-[#d9d3c6] bg-white px-2.5 py-0.5 text-[11px] font-semibold text-[#5f5f5f]">
                    {summary.studentProfileVersion}
                  </span>
                )}
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="rounded-xl border border-[#e4dfd5] bg-white p-3">
                  <p className="font-medium text-[#5f5f5f]">Saved Skills</p>
                  <p className="mt-0.5 font-display text-xl font-semibold text-[#141413]">
                    {summary.studentSkillCount}
                  </p>
                  <p className="text-[11px] text-[#5f5f5f]">
                    {summary.evidenceCount} evidence item{summary.evidenceCount === 1 ? "" : "s"}
                  </p>
                </div>
                <div className="rounded-xl border border-[#e4dfd5] bg-white p-3">
                  <p className="font-medium text-[#5f5f5f]">Proficiency Provenance</p>
                  <p className="mt-1 text-[11px] font-semibold text-[#141413]">
                    {summary.independentlyVerifiedSkillCount} verified ·{" "}
                    {summary.selfReportedSkillCount} self-reported
                  </p>
                  <p className="text-[11px] text-[#5f5f5f]">
                    {summary.unassessedSkillCount} not assessed
                  </p>
                </div>
              </div>

              <div className="space-y-1.5 text-xs">
                <div className="flex items-center justify-between rounded-xl border border-[#e4dfd5] bg-white px-3 py-2">
                  <span className="flex items-center gap-1.5 font-semibold text-[#141413]">
                    <GraduationCap className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                    Academic Qualifications
                  </span>
                  <span className="font-medium text-[#5f5f5f]">
                    {summary.studentEducationCount > 0
                      ? `${summary.studentEducationCount} recorded`
                      : "None recorded"}
                  </span>
                </div>
                {savedProfile?.education && savedProfile.education.length > 0 && (
                  <ul className="space-y-0.5 pl-2 text-[11px] text-[#5f5f5f]">
                    {savedProfile.education.slice(0, 3).map((ed, i) => {
                      const qualName = resolveQualificationName(ed.qualification_level);
                      const statusLabel =
                        formatCompletionStatusLabel(ed.completion_status) || "Status unspecified";
                      const titlePart =
                        qualName !== UNSPECIFIED_QUALIFICATION_LABEL
                          ? ed.field_of_study
                            ? `${qualName} (${ed.field_of_study})`
                            : qualName
                          : ed.field_of_study || "Academic qualification";
                      return (
                        <li key={i}>
                          • {titlePart} — {statusLabel}
                        </li>
                      );
                    })}
                  </ul>
                )}

                <div className="flex items-center justify-between rounded-xl border border-[#e4dfd5] bg-white px-3 py-2">
                  <span className="flex items-center gap-1.5 font-semibold text-[#141413]">
                    <FileText className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                    Experience Records
                  </span>
                  <span className="font-medium text-[#5f5f5f]">
                    {summary.studentExperienceCount > 0
                      ? `${summary.studentExperienceCount} recorded`
                      : "None recorded"}
                  </span>
                </div>
              </div>
            </div>

            {/* Target Side */}
            <div className="space-y-3 rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] p-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="flex items-center gap-1.5 text-sm font-semibold text-[#141413]">
                  <Layers className="size-4 text-[#5b3df5]" aria-hidden="true" />
                  <span>{isVacancy ? "Vacancy Requirements" : "Role Requirements"}</span>
                </h3>
                <StudentBadge tone="purple">{summary.coreRequirements.length} scored</StudentBadge>
              </div>

              {isVacancy ? (
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded-xl border border-[#e4dfd5] bg-white p-3">
                    <p className="font-medium text-[#5f5f5f]">Required Skills</p>
                    <p className="mt-0.5 font-display text-xl font-semibold text-[#141413]">
                      {summary.requiredCount}
                    </p>
                  </div>
                  <div className="rounded-xl border border-[#e4dfd5] bg-white p-3">
                    <p className="font-medium text-[#5f5f5f]">Preferred Skills</p>
                    <p className="mt-0.5 font-display text-xl font-semibold text-[#141413]">
                      {summary.preferredCount}
                    </p>
                  </div>
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded-xl border border-[#e4dfd5] bg-white p-3">
                    <p className="font-medium text-[#5f5f5f]">Core Skills (Scored)</p>
                    <p className="mt-0.5 font-display text-xl font-semibold text-[#141413]">
                      {summary.coreRequirements.length}
                    </p>
                  </div>
                  <div className="rounded-xl border border-[#e4dfd5] bg-white p-3">
                    <p className="font-medium text-[#5f5f5f]">Extended (Reference)</p>
                    <p className="mt-0.5 font-display text-xl font-semibold text-[#141413]">
                      {summary.extendedRequirements.length}
                    </p>
                  </div>
                </div>
              )}

              <div className="space-y-1.5 text-xs">
                <div className="flex items-center justify-between rounded-xl border border-[#e4dfd5] bg-white px-3 py-2">
                  <span className="font-semibold text-[#141413]">Education Requirements</span>
                  <span className="font-medium text-[#5f5f5f]">
                    {summary.educationRequirementCount > 0
                      ? `${summary.educationRequirementCount} specified`
                      : "None specified"}
                  </span>
                </div>
                <div className="flex items-center justify-between rounded-xl border border-[#e4dfd5] bg-white px-3 py-2">
                  <span className="font-semibold text-[#141413]">Experience Requirements</span>
                  <span className="font-medium text-[#5f5f5f]">
                    {summary.experienceRequirementCount > 0
                      ? `${summary.experienceRequirementCount} specified`
                      : "None specified"}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* Core / Vacancy Requirement Chips */}
          <div className="space-y-2.5 rounded-2xl border border-[#e4dfd5] bg-white p-4">
            <h4 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#5f5f5f]">
              <ShieldCheck className="size-4 text-[#5b3df5]" aria-hidden="true" />
              {isVacancy
                ? `All Vacancy Requirements Assessed (${summary.coreRequirements.length})`
                : `Core Skills Included in Readiness Score (${summary.coreRequirements.length})`}
            </h4>
            <div className="flex flex-wrap gap-1.5">
              {summary.coreRequirements.map((req) => (
                <span
                  key={req.id}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#d8c7ff] bg-[#efe8ff]/70 px-3 py-1 text-xs font-semibold text-[#3d24b8]"
                >
                  <span>{req.standard_name}</span>
                  {isVacancy && req.importance && (
                    <span className="rounded-full bg-white px-1.5 py-0.2 text-[10px] font-semibold uppercase text-[#46433c]">
                      {req.importance}
                    </span>
                  )}
                </span>
              ))}
            </div>
          </div>

          {/* Extended Requirements (ROLE only) */}
          {!isVacancy && summary.extendedRequirements.length > 0 && (
            <div className="rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] p-4">
              <button
                type="button"
                onClick={() => setShowExtended((prev) => !prev)}
                className="flex w-full cursor-pointer items-center justify-between text-xs font-semibold text-[#141413]"
              >
                <span>
                  Additional Industry Skills ({summary.extendedRequirements.length} extended — not
                  scored)
                </span>
                {showExtended ? (
                  <ChevronUp className="size-4 text-[#5f5f5f]" />
                ) : (
                  <ChevronDown className="size-4 text-[#5f5f5f]" />
                )}
              </button>
              {showExtended && (
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {summary.extendedRequirements.map((req) => (
                    <span
                      key={req.id}
                      className="rounded-full border border-[#d9d3c6] bg-white px-2.5 py-0.5 text-xs font-medium text-[#5f5f5f]"
                    >
                      {req.standard_name}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#e4dfd5] bg-[#faf8f4] px-6 py-4">
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            className={STUDENT_SECONDARY_BUTTON}
          >
            Back
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={onConfirm}
            className={STUDENT_PRIMARY_BUTTON}
          >
            {submitting ? (
              <>
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                <span>Starting Analysis...</span>
              </>
            ) : (
              <>
                <Zap className="size-4" aria-hidden="true" />
                <span>Confirm &amp; Analyse Readiness</span>
                <CheckCircle2 className="size-4" aria-hidden="true" />
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
