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
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-ink/60 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="comparison-preview-title"
    >
      <div className="bg-white border-2 border-ink rounded-2xl shadow-[6px_6px_0px_#000] w-full max-w-3xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="bg-cream border-b-2 border-ink px-5 py-4 flex items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <span
                className={`text-[11px] font-black uppercase px-2 py-0.5 rounded-full border border-ink inline-flex items-center gap-1 ${
                  isVacancy ? "bg-sun text-ink" : "bg-lime text-ink"
                }`}
              >
                {isVacancy ? <Building2 className="size-3" /> : <Briefcase className="size-3" />}
                {isVacancy ? "Vacancy Analysis" : "Career Role Analysis"}
              </span>
              {summary.profileVersion && (
                <span className="text-[11px] font-bold text-muted">
                  Profile {summary.profileVersion}
                </span>
              )}
            </div>
            <h2 id="comparison-preview-title" className="font-black text-lg text-ink mt-1">
              Comparison Preview: {summary.targetTitle}
              {summary.careerLevelLabel ? ` — ${summary.careerLevelLabel}` : ""}
            </h2>
            {summary.domainLabel && (
              <p className="text-xs font-semibold text-muted mt-0.5">
                Domain: {summary.domainLabel}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close comparison preview"
            className="p-1.5 rounded-lg border-2 border-ink bg-white hover:bg-sand transition-colors cursor-pointer disabled:opacity-50"
          >
            <X className="size-4 text-ink" />
          </button>
        </div>

        {/* Body */}
        <div className="p-5 space-y-4 overflow-y-auto">
          {/* Policy explanation */}
          <div className="bg-[#f0f9ff] border-2 border-ink rounded-xl p-3.5 flex items-start gap-2.5 text-xs font-semibold text-ink">
            <Info className="size-4 text-blue-700 shrink-0 mt-0.5" />
            <p>
              {isVacancy
                ? "This analysis evaluates all requirements supplied by this vacancy, preserving Required and Preferred weightings."
                : "Your readiness score is based on the selected high-demand core skills. Other industry skills remain visible as additional requirements, but they do not dilute your primary score."}
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Student Side */}
            <div className="border-2 border-ink rounded-xl p-4 bg-cream/40 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-black text-sm text-ink flex items-center gap-1.5">
                  <UserCheck className="size-4" />
                  Your Student Profile
                </h3>
                {summary.studentProfileVersion && (
                  <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-white border border-ink">
                    {summary.studentProfileVersion}
                  </span>
                )}
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="bg-white border border-ink/40 rounded-lg p-2.5">
                  <p className="text-muted font-bold">Saved Skills</p>
                  <p className="text-lg font-black text-ink">{summary.studentSkillCount}</p>
                  <p className="text-[11px] text-muted">
                    {summary.evidenceCount} evidence item{summary.evidenceCount === 1 ? "" : "s"}
                  </p>
                </div>
                <div className="bg-white border border-ink/40 rounded-lg p-2.5">
                  <p className="text-muted font-bold">Proficiency Provenance</p>
                  <p className="text-[11px] font-bold text-ink mt-1">
                    {summary.independentlyVerifiedSkillCount} verified ·{" "}
                    {summary.selfReportedSkillCount} self-reported
                  </p>
                  <p className="text-[11px] text-muted">
                    {summary.unassessedSkillCount} not assessed
                  </p>
                </div>
              </div>

              <div className="space-y-1.5 text-xs">
                <div className="flex items-center justify-between bg-white border border-ink/30 rounded-lg px-3 py-2">
                  <span className="font-bold text-ink flex items-center gap-1.5">
                    <GraduationCap className="size-3.5" />
                    Academic Qualifications
                  </span>
                  <span className="font-bold text-muted">
                    {summary.studentEducationCount > 0
                      ? `${summary.studentEducationCount} recorded`
                      : "None recorded"}
                  </span>
                </div>
                {savedProfile?.education && savedProfile.education.length > 0 && (
                  <ul className="pl-2 space-y-0.5 text-[11px] text-muted">
                    {savedProfile.education.slice(0, 3).map((ed, i) => (
                      <li key={i}>
                        • {ed.qualification_level || "Qualification"}
                        {ed.field_of_study ? ` (${ed.field_of_study})` : ""} —{" "}
                        {ed.completion_status || "Status unspecified"}
                      </li>
                    ))}
                  </ul>
                )}

                <div className="flex items-center justify-between bg-white border border-ink/30 rounded-lg px-3 py-2">
                  <span className="font-bold text-ink flex items-center gap-1.5">
                    <FileText className="size-3.5" />
                    Experience Records
                  </span>
                  <span className="font-bold text-muted">
                    {summary.studentExperienceCount > 0
                      ? `${summary.studentExperienceCount} recorded`
                      : "None recorded"}
                  </span>
                </div>
              </div>
            </div>

            {/* Target Side */}
            <div className="border-2 border-ink rounded-xl p-4 bg-cream/40 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-black text-sm text-ink flex items-center gap-1.5">
                  <Layers className="size-4" />
                  {isVacancy ? "Vacancy Requirements" : "Role Requirements"}
                </h3>
                <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-white border border-ink">
                  {summary.coreRequirements.length} scored
                </span>
              </div>

              {isVacancy ? (
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="bg-white border border-ink/40 rounded-lg p-2.5">
                    <p className="text-muted font-bold">Required Skills</p>
                    <p className="text-lg font-black text-ink">{summary.requiredCount}</p>
                  </div>
                  <div className="bg-white border border-ink/40 rounded-lg p-2.5">
                    <p className="text-muted font-bold">Preferred Skills</p>
                    <p className="text-lg font-black text-ink">{summary.preferredCount}</p>
                  </div>
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="bg-white border border-ink/40 rounded-lg p-2.5">
                    <p className="text-muted font-bold">Core Skills (Scored)</p>
                    <p className="text-lg font-black text-ink">{summary.coreRequirements.length}</p>
                  </div>
                  <div className="bg-white border border-ink/40 rounded-lg p-2.5">
                    <p className="text-muted font-bold">Extended (Reference)</p>
                    <p className="text-lg font-black text-ink">
                      {summary.extendedRequirements.length}
                    </p>
                  </div>
                </div>
              )}

              <div className="space-y-1.5 text-xs">
                <div className="flex items-center justify-between bg-white border border-ink/30 rounded-lg px-3 py-2">
                  <span className="font-bold text-ink">Education Requirements</span>
                  <span className="font-bold text-muted">
                    {summary.educationRequirementCount > 0
                      ? `${summary.educationRequirementCount} specified`
                      : "None specified"}
                  </span>
                </div>
                <div className="flex items-center justify-between bg-white border border-ink/30 rounded-lg px-3 py-2">
                  <span className="font-bold text-ink">Experience Requirements</span>
                  <span className="font-bold text-muted">
                    {summary.experienceRequirementCount > 0
                      ? `${summary.experienceRequirementCount} specified`
                      : "None specified"}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* Core / Vacancy Requirement Chips */}
          <div className="border-2 border-ink rounded-xl p-4 space-y-2">
            <h4 className="font-black text-xs uppercase tracking-wider text-ink flex items-center gap-1.5">
              <ShieldCheck className="size-4" />
              {isVacancy
                ? `All Vacancy Requirements Assessed (${summary.coreRequirements.length})`
                : `Core Skills Included in Readiness Score (${summary.coreRequirements.length})`}
            </h4>
            <div className="flex flex-wrap gap-1.5">
              {summary.coreRequirements.map((req) => (
                <span
                  key={req.id}
                  className="text-xs font-bold px-2.5 py-1 rounded-lg border border-ink bg-lime/30 text-ink inline-flex items-center gap-1.5"
                >
                  <span>{req.standard_name}</span>
                  {isVacancy && req.importance && (
                    <span className="text-[10px] font-black uppercase px-1.5 py-0.2 rounded bg-white border border-ink/40">
                      {req.importance}
                    </span>
                  )}
                </span>
              ))}
            </div>
          </div>

          {/* Extended Requirements (ROLE only) */}
          {!isVacancy && summary.extendedRequirements.length > 0 && (
            <div className="border-2 border-ink/40 rounded-xl p-3.5 bg-cream/30">
              <button
                type="button"
                onClick={() => setShowExtended((prev) => !prev)}
                className="w-full flex items-center justify-between text-xs font-extrabold text-ink cursor-pointer"
              >
                <span>
                  Additional Industry Skills ({summary.extendedRequirements.length} extended — not
                  scored)
                </span>
                {showExtended ? (
                  <ChevronUp className="size-4" />
                ) : (
                  <ChevronDown className="size-4" />
                )}
              </button>
              {showExtended && (
                <div className="flex flex-wrap gap-1.5 mt-2.5">
                  {summary.extendedRequirements.map((req) => (
                    <span
                      key={req.id}
                      className="text-xs font-semibold px-2 py-0.5 rounded-md border border-ink/30 bg-white text-muted"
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
        <div className="bg-cream border-t-2 border-ink px-5 py-3.5 flex items-center justify-between gap-3 flex-wrap">
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            className="px-4 py-2 rounded-xl border-2 border-ink bg-white hover:bg-sand text-xs font-bold text-ink cursor-pointer disabled:opacity-50"
          >
            Back
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={onConfirm}
            className="px-5 py-2.5 rounded-xl border-2 border-ink bg-sun hover:bg-butter shadow-[2px_2px_0px_#000] text-xs sm:text-sm font-black text-ink flex items-center gap-2 cursor-pointer disabled:opacity-60"
          >
            {submitting ? (
              <>
                <Loader2 className="size-4 animate-spin" />
                <span>Starting Analysis...</span>
              </>
            ) : (
              <>
                <Zap className="size-4 fill-ink" />
                <span>Confirm &amp; Analyse Readiness</span>
                <CheckCircle2 className="size-4" />
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
