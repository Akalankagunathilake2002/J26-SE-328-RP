"use client";

import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  BarChart3,
  Briefcase,
  Layers,
  Lightbulb,
  Loader2,
  Monitor,
  RefreshCw,
  Zap,
} from "lucide-react";

import { CareerReadinessLoadingModal } from "./CareerReadinessLoadingModal";
import { CareerReadinessResultModal } from "./CareerReadinessResultModal";
import {
  ComparisonPreviewModal,
  buildComparisonPreviewSummary,
  type ComparisonPreviewSummary,
} from "./ComparisonPreviewModal";
import {
  ProficiencyQuestionnaireModal,
  extractSkillsNeedingProficiency,
  filterRequirementsForQuestionnaire,
  type ProficiencyQuestionnaireSkill,
  type QuestionnaireResponseSnapshotItem,
} from "./ProficiencyQuestionnaireModal";
import {
  fetchDetailedAnalysisResult,
  formatCareerLevel,
  type DetailedAnalysisResult,
} from "./types";
import {
  profileApi,
  type SkillProfile,
  type SkillProficiencyUpdateItem,
} from "@/lib/profileApi";
import {
  ReadinessApiError,
  readinessApi,
  type IndustryProfileItem,
} from "@/lib/readinessApi";

export interface StartAnalysisPanelProps {
  userId: string;
  studentName?: string;
  onAnalysisSuccess?: (analysisId: string, result: DetailedAnalysisResult) => void;
  onAnalysisFailure?: () => void;
}

interface SubmitFeedbackState {
  title: string;
  message: string;
  variant: "error" | "warning";
  canRetry: boolean;
}

export interface DomainOption {
  domainId: string;
  domainName: string;
}

export interface CanonicalRoleOption {
  roleId: string;
  roleName: string;
}

export interface CareerLevelOption {
  careerLevel: string;
  label: string;
  industryProfileId: string;
}

const CAREER_LEVEL_ORDER: Record<string, number> = {
  INTERN: 1,
  INTERNSHIP: 1,
  TRAINEE: 2,
  JUNIOR: 3,
  ENTRY_LEVEL: 3,
  MID_LEVEL: 4,
  MID: 4,
  SENIOR: 5,
  LEAD: 6,
  PRINCIPAL: 7,
  EXECUTIVE: 8,
};

function eligiblePublishedRoleProfiles(profiles: IndustryProfileItem[]): IndustryProfileItem[] {
  return profiles.filter(
    (p) =>
      p.profile_type === "ROLE" &&
      p.profile_status === "PUBLISHED" &&
      p.is_eligible_for_readiness !== false,
  );
}

/**
 * Extracts distinct domains from eligible published ROLE profiles.
 */
export function extractAvailableDomains(profiles: IndustryProfileItem[]): DomainOption[] {
  const byId = new Map<string, DomainOption>();
  for (const p of eligiblePublishedRoleProfiles(profiles)) {
    const domainId = (p.domain_id || "").trim();
    if (!domainId || byId.has(domainId)) {
      continue;
    }
    byId.set(domainId, {
      domainId,
      domainName: (p.domain_name || p.domain || domainId).trim(),
    });
  }
  return Array.from(byId.values()).sort((a, b) =>
    a.domainName.localeCompare(b.domainName),
  );
}

/**
 * Extracts deduplicated canonical roles belonging to the selected domain.
 */
export function extractRolesForDomain(
  profiles: IndustryProfileItem[],
  domainId: string,
): CanonicalRoleOption[] {
  if (!domainId) {
    return [];
  }
  const byRoleId = new Map<string, CanonicalRoleOption>();
  for (const p of eligiblePublishedRoleProfiles(profiles)) {
    if ((p.domain_id || "").trim() !== domainId) {
      continue;
    }
    const roleId = (p.role_id || "").trim();
    if (!roleId || byRoleId.has(roleId)) {
      continue;
    }
    byRoleId.set(roleId, {
      roleId,
      roleName: (p.role_name || roleId).trim(),
    });
  }
  return Array.from(byRoleId.values()).sort((a, b) =>
    a.roleName.localeCompare(b.roleName),
  );
}

/**
 * Extracts available career levels for a canonical role within a domain.
 */
export function extractCareerLevelsForRole(
  profiles: IndustryProfileItem[],
  domainId: string,
  roleId: string,
): CareerLevelOption[] {
  if (!domainId || !roleId) {
    return [];
  }
  const byLevel = new Map<string, CareerLevelOption>();
  for (const p of eligiblePublishedRoleProfiles(profiles)) {
    if ((p.domain_id || "").trim() !== domainId) {
      continue;
    }
    if ((p.role_id || "").trim() !== roleId) {
      continue;
    }
    const level = (p.career_level || "").trim().toUpperCase();
    if (!level || byLevel.has(level)) {
      continue;
    }
    byLevel.set(level, {
      careerLevel: level,
      label: formatCareerLevel(level),
      industryProfileId: p.industry_profile_id,
    });
  }
  return Array.from(byLevel.values()).sort((a, b) => {
    const rankA = CAREER_LEVEL_ORDER[a.careerLevel] ?? 99;
    const rankB = CAREER_LEVEL_ORDER[b.careerLevel] ?? 99;
    return rankA !== rankB ? rankA - rankB : a.label.localeCompare(b.label);
  });
}

/**
 * Resolves the exact eligible published ROLE profile for Domain + Role + Career Level.
 */
export function resolveRoleProfile(
  profiles: IndustryProfileItem[],
  domainId: string,
  roleId: string,
  careerLevel: string,
): IndustryProfileItem | null {
  if (!domainId || !roleId || !careerLevel) {
    return null;
  }
  const normLevel = careerLevel.trim().toUpperCase();
  return (
    eligiblePublishedRoleProfiles(profiles).find(
      (p) =>
        (p.domain_id || "").trim() === domainId &&
        (p.role_id || "").trim() === roleId &&
        (p.career_level || "").trim().toUpperCase() === normLevel,
    ) ?? null
  );
}

// Guided ROLE selection, comparison preview, questionnaire, and analysis trigger panel
export function StartAnalysisPanel({
  userId,
  studentName,
  onAnalysisSuccess,
  onAnalysisFailure,
}: StartAnalysisPanelProps) {
  const [profiles, setProfiles] = useState<IndustryProfileItem[]>([]);
  const [rolesLoading, setRolesLoading] = useState(true);
  const [rolesError, setRolesError] = useState<string | null>(null);

  const [selectedDomainId, setSelectedDomainId] = useState<string>("");
  const [selectedCanonicalRoleId, setSelectedCanonicalRoleId] = useState<string>("");
  const [selectedCareerLevel, setSelectedCareerLevel] = useState<string>("");

  const [isPreparing, setIsPreparing] = useState(false);
  const [isQuestionnaireOpen, setIsQuestionnaireOpen] = useState(false);
  const [questionnaireSkills, setQuestionnaireSkills] = useState<ProficiencyQuestionnaireSkill[]>([]);
  const [questionnaireSubmitting, setQuestionnaireSubmitting] = useState(false);
  const [questionnaireError, setQuestionnaireError] = useState<string | null>(null);

  const [isPreviewOpen, setIsPreviewOpen] = useState(false);
  const [previewSummary, setPreviewSummary] = useState<ComparisonPreviewSummary | null>(null);
  const [previewSavedProfile, setPreviewSavedProfile] = useState<SkillProfile | null>(null);
  const [pendingProfileIdOverride, setPendingProfileIdOverride] = useState<string | undefined>(
    undefined,
  );
  const [pendingQuestionnaireSnapshot, setPendingQuestionnaireSnapshot] = useState<
    QuestionnaireResponseSnapshotItem[] | undefined
  >(undefined);

  const [pendingAnalysisId, setPendingAnalysisId] = useState<string | null>(null);
  const [isLoadingModalOpen, setIsLoadingModalOpen] = useState(false);
  const [isApiDone, setIsApiDone] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<DetailedAnalysisResult | null>(null);
  const [isResultModalOpen, setIsResultModalOpen] = useState(false);
  const [submitFeedback, setSubmitFeedback] = useState<SubmitFeedbackState | null>(null);

  const availableDomains = useMemo(() => extractAvailableDomains(profiles), [profiles]);
  const availableRoles = useMemo(
    () => extractRolesForDomain(profiles, selectedDomainId),
    [profiles, selectedDomainId],
  );
  const availableCareerLevels = useMemo(
    () => extractCareerLevelsForRole(profiles, selectedDomainId, selectedCanonicalRoleId),
    [profiles, selectedDomainId, selectedCanonicalRoleId],
  );
  const resolvedProfile = useMemo(
    () =>
      resolveRoleProfile(
        profiles,
        selectedDomainId,
        selectedCanonicalRoleId,
        selectedCareerLevel,
      ),
    [profiles, selectedDomainId, selectedCanonicalRoleId, selectedCareerLevel],
  );

  const applyInitialSelection = (items: IndustryProfileItem[]) => {
    const domains = extractAvailableDomains(items);
    const firstDomain = domains[0]?.domainId ?? "";
    const rolesInDomain = extractRolesForDomain(items, firstDomain);
    const firstRole = rolesInDomain[0]?.roleId ?? "";
    const levels = extractCareerLevelsForRole(items, firstDomain, firstRole);
    const firstLevel = levels[0]?.careerLevel ?? "";
    setSelectedDomainId(firstDomain);
    setSelectedCanonicalRoleId(firstRole);
    setSelectedCareerLevel(firstLevel);
  };

  useEffect(() => {
    let ignore = false;
    readinessApi
      .getIndustryProfiles({ profile_type: "ROLE", status: "PUBLISHED" })
      .then((items) => {
        if (ignore) return;
        setProfiles(items);
        applyInitialSelection(items);
        setRolesLoading(false);
      })
      .catch((err) => {
        if (ignore) return;
        setRolesError(
          err instanceof Error ? err.message : "Failed to load target industry profiles.",
        );
        setRolesLoading(false);
      });

    return () => {
      ignore = true;
    };
  }, []);

  const reloadRoles = async () => {
    setRolesLoading(true);
    setRolesError(null);
    try {
      const items = await readinessApi.getIndustryProfiles({
        profile_type: "ROLE",
        status: "PUBLISHED",
      });
      setProfiles(items);
      if (
        !resolveRoleProfile(
          items,
          selectedDomainId,
          selectedCanonicalRoleId,
          selectedCareerLevel,
        )
      ) {
        applyInitialSelection(items);
      }
    } catch (err) {
      setRolesError(
        err instanceof Error ? err.message : "Failed to load target industry profiles.",
      );
    } finally {
      setRolesLoading(false);
    }
  };

  const handleDomainChange = (nextDomainId: string) => {
    setSelectedDomainId(nextDomainId);
    setSelectedCanonicalRoleId("");
    setSelectedCareerLevel("");
    setPendingAnalysisId(null);
    setSubmitFeedback(null);
  };

  const handleRoleChange = (nextRoleId: string) => {
    setSelectedCanonicalRoleId(nextRoleId);
    setSelectedCareerLevel("");
    setPendingAnalysisId(null);
    setSubmitFeedback(null);
  };

  const handleCareerLevelChange = (nextLevel: string) => {
    setSelectedCareerLevel(nextLevel);
    setPendingAnalysisId(null);
    setSubmitFeedback(null);
  };

  const launchAnalysis = async () => {
    if (!resolvedProfile) {
      return;
    }

    setIsPreviewOpen(false);
    setSubmitFeedback(null);
    setIsApiDone(false);
    setAnalysisResult(null);
    setIsLoadingModalOpen(true);

    try {
      let analysisId = pendingAnalysisId;
      if (!analysisId) {
        const response = await readinessApi.createStudentAnalysis({
          user_id: userId,
          industry_profile_id: resolvedProfile.industry_profile_id,
          role_id: resolvedProfile.role_id || undefined,
          career_level: resolvedProfile.career_level || undefined,
          domain_id: resolvedProfile.domain_id || undefined,
          target_type: "ROLE",
          ...(pendingProfileIdOverride
            ? { user_skill_profile_id: pendingProfileIdOverride }
            : {}),
          ...(pendingQuestionnaireSnapshot && pendingQuestionnaireSnapshot.length > 0
            ? {
                questionnaire_responses:
                  pendingQuestionnaireSnapshot as unknown as Array<Record<string, unknown>>,
              }
            : {}),
        });
        analysisId = response.analysisId;
        if (!analysisId) {
          throw new Error("Readiness engine did not return a valid analysis ID.");
        }
        setPendingAnalysisId(analysisId);
      }

      const fullResult = await fetchDetailedAnalysisResult(analysisId, {
        useStudentProxy: true,
      });
      setAnalysisResult(fullResult);
      setPendingAnalysisId(null);
      setIsApiDone(true);
    } catch (err) {
      setIsLoadingModalOpen(false);
      setIsApiDone(false);
      onAnalysisFailure?.();

      if (err instanceof ReadinessApiError) {
        const isInputIssue =
          err.statusCode === 422 ||
          err.errorCode === "NO_ASSESSABLE_REQUIREMENTS" ||
          err.errorCode === "ZERO_DEMAND_WEIGHT";
        setSubmitFeedback({
          variant: isInputIssue ? "warning" : "error",
          title: isInputIssue
            ? "Insufficient Assessable Requirements"
            : err.statusCode === 401
              ? "Session Expired"
              : "Analysis Failed",
          message: err.message,
          canRetry: !isInputIssue && err.statusCode !== 401,
        });
      } else {
        setSubmitFeedback({
          variant: "error",
          title: "Analysis Error",
          message:
            err instanceof Error
              ? err.message
              : "An unexpected error occurred while running the readiness analysis.",
          canRetry: true,
        });
      }
    }
  };

  const handlePrepareAnalysis = async () => {
    if (!resolvedProfile || isPreparing || isLoadingModalOpen) {
      return;
    }

    setSubmitFeedback(null);
    setQuestionnaireError(null);
    setPendingAnalysisId(null);
    setIsPreparing(true);

    try {
      const [savedProfile, latestProficiency, targetDetail] = await Promise.all([
        profileApi.getAuthenticatedSavedProfile(),
        profileApi.getAuthenticatedProficiency(),
        readinessApi.getIndustryProfile(resolvedProfile.industry_profile_id),
      ]);

      setPreviewSavedProfile(savedProfile);
      const effectiveProfileId = latestProficiency?.profile_id;
      setPendingProfileIdOverride(effectiveProfileId);

      const scopedRequirements = filterRequirementsForQuestionnaire(
        targetDetail.requirements || [],
        "ROLE",
        targetDetail.core_requirement_ids,
      );
      const needingInput = extractSkillsNeedingProficiency(
        scopedRequirements,
        savedProfile?.skills || [],
        latestProficiency?.skills || [],
      );

      const summary = buildComparisonPreviewSummary(
        targetDetail,
        savedProfile,
        latestProficiency,
      );
      setPreviewSummary(summary);

      if (needingInput.length > 0) {
        setQuestionnaireSkills(needingInput);
        setIsQuestionnaireOpen(true);
        return;
      }

      setPendingQuestionnaireSnapshot(undefined);
      setIsPreviewOpen(true);
    } catch (err) {
      setSubmitFeedback({
        variant: "error",
        title: "Unable to Prepare Analysis",
        message:
          err instanceof Error
            ? err.message
            : "Could not load your saved skill profile or target requirements.",
        canRetry: true,
      });
    } finally {
      setIsPreparing(false);
    }
  };

  const handlePersistProficiencyAndPreview = async (
    items: SkillProficiencyUpdateItem[],
    snapshot?: QuestionnaireResponseSnapshotItem[],
  ) => {
    setQuestionnaireSubmitting(true);
    setQuestionnaireError(null);
    try {
      const updated = await profileApi.saveProficiency(items);
      setPendingProfileIdOverride(updated.profile_id);
      setPendingQuestionnaireSnapshot(snapshot);
      setIsQuestionnaireOpen(false);
      // Refresh preview proficiency provenance with updated C02 response
      const targetDetail = await readinessApi.getIndustryProfile(
        resolvedProfile!.industry_profile_id,
      );
      setPreviewSummary(
        buildComparisonPreviewSummary(targetDetail, previewSavedProfile, {
          user_id: updated.user_id,
          profile_id: updated.profile_id,
          profile_version: updated.profile_version,
          skills: updated.skills,
        }),
      );
      setIsPreviewOpen(true);
    } catch (err) {
      setQuestionnaireError(
        err instanceof Error
          ? err.message
          : "Failed to save your proficiency responses to your profile.",
      );
    } finally {
      setQuestionnaireSubmitting(false);
    }
  };

  const handleLoadingComplete = () => {
    setIsLoadingModalOpen(false);
    if (analysisResult) {
      if (onAnalysisSuccess) {
        onAnalysisSuccess(analysisResult.analysisId, analysisResult);
      } else {
        setIsResultModalOpen(true);
      }
    }
  };

  return (
    <div className="bg-white border-2 border-ink rounded-2xl p-5 sm:p-6 shadow-[4px_4px_0px_#000]">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 flex-wrap mb-4">
        <div className="flex items-center gap-2">
          <BarChart3 className="size-5 text-ink" />
          <h2 className="font-extrabold text-lg sm:text-xl text-ink">
            Start Career Role Analysis
          </h2>
        </div>
        <a
          href="/jobs"
          className="text-xs font-bold text-ink underline hover:text-indigo-700"
        >
          Looking for a specific vacancy? Analyse from Jobs →
        </a>
      </div>

      {/* Submission feedback banner with safe Retry */}
      {submitFeedback && (
        <div
          className={`mb-4 rounded-xl p-3.5 flex items-start justify-between gap-3 border-2 ${
            submitFeedback.variant === "warning"
              ? "bg-amber-50 border-amber-500 text-amber-900 shadow-[2px_2px_0px_#d97706]"
              : "bg-red-50 border-red-500 text-red-800 shadow-[2px_2px_0px_#ef4444]"
          }`}
        >
          <div className="flex items-start gap-2.5 text-xs sm:text-sm font-semibold">
            <AlertCircle
              className={`size-5 shrink-0 mt-0.5 ${
                submitFeedback.variant === "warning" ? "text-amber-600" : "text-red-600"
              }`}
            />
            <div>
              <p className="font-bold">{submitFeedback.title}</p>
              <p className="mt-0.5">{submitFeedback.message}</p>
            </div>
          </div>
          {submitFeedback.canRetry && (
            <button
              type="button"
              onClick={pendingAnalysisId ? launchAnalysis : handlePrepareAnalysis}
              className="px-3 py-1.5 rounded-lg border-2 border-ink bg-white hover:bg-cream text-xs font-black text-ink shrink-0 cursor-pointer"
            >
              Retry
            </button>
          )}
        </div>
      )}

      {/* Guided 3-step ROLE selection: Domain -> Canonical Role -> Career Level */}
      {rolesLoading ? (
        <div className="w-full bg-white border-2 border-ink rounded-xl px-4 py-3 flex items-center gap-2.5 text-muted text-sm font-semibold shadow-[2px_2px_0px_#000]">
          <Loader2 className="size-4 animate-spin text-ink" />
          <span>Loading available domains and career roles...</span>
        </div>
      ) : rolesError ? (
        <div className="w-full bg-red-50 border-2 border-red-400 rounded-xl px-3 py-2.5 flex items-center justify-between gap-2 shadow-[2px_2px_0px_#ef4444]">
          <span className="text-xs font-bold text-red-700">{rolesError}</span>
          <button
            type="button"
            onClick={reloadRoles}
            className="text-xs font-black text-ink underline flex items-center gap-1 shrink-0 cursor-pointer"
          >
            <RefreshCw className="size-3" />
            Retry
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {/* Step 1: Domain */}
          <div>
            <label
              htmlFor="role-domain-select"
              className="block text-xs font-bold uppercase tracking-wider text-ink mb-1.5"
            >
              1. Domain
            </label>
            <div className="relative flex items-center">
              <Monitor className="size-4 text-ink/70 absolute left-3 pointer-events-none" />
              <select
                id="role-domain-select"
                value={selectedDomainId}
                onChange={(e) => handleDomainChange(e.target.value)}
                className="w-full bg-white border-2 border-ink rounded-xl pl-9 pr-3 py-3 text-sm font-bold text-ink shadow-[2px_2px_0px_#000] cursor-pointer"
              >
                <option value="">Select domain...</option>
                {availableDomains.map((d) => (
                  <option key={d.domainId} value={d.domainId}>
                    {d.domainName}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Step 2: Canonical Role */}
          <div>
            <label
              htmlFor="role-canonical-select"
              className="block text-xs font-bold uppercase tracking-wider text-ink mb-1.5"
            >
              2. Career Role
            </label>
            <div className="relative flex items-center">
              <Briefcase className="size-4 text-ink/70 absolute left-3 pointer-events-none" />
              <select
                id="role-canonical-select"
                value={selectedCanonicalRoleId}
                disabled={!selectedDomainId || availableRoles.length === 0}
                onChange={(e) => handleRoleChange(e.target.value)}
                className="w-full bg-white border-2 border-ink rounded-xl pl-9 pr-3 py-3 text-sm font-bold text-ink shadow-[2px_2px_0px_#000] cursor-pointer disabled:bg-gray-100 disabled:cursor-not-allowed"
              >
                <option value="">
                  {!selectedDomainId
                    ? "Select domain first..."
                    : availableRoles.length === 0
                      ? "No roles available"
                      : "Select role..."}
                </option>
                {availableRoles.map((r) => (
                  <option key={r.roleId} value={r.roleId}>
                    {r.roleName}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Step 3: Career Level */}
          <div>
            <label
              htmlFor="role-career-level-select"
              className="block text-xs font-bold uppercase tracking-wider text-ink mb-1.5"
            >
              3. Career Level
            </label>
            <div className="relative flex items-center">
              <Layers className="size-4 text-ink/70 absolute left-3 pointer-events-none" />
              <select
                id="role-career-level-select"
                value={selectedCareerLevel}
                disabled={!selectedCanonicalRoleId || availableCareerLevels.length === 0}
                onChange={(e) => handleCareerLevelChange(e.target.value)}
                className="w-full bg-white border-2 border-ink rounded-xl pl-9 pr-3 py-3 text-sm font-bold text-ink shadow-[2px_2px_0px_#000] cursor-pointer disabled:bg-gray-100 disabled:cursor-not-allowed"
              >
                <option value="">
                  {!selectedCanonicalRoleId
                    ? "Select role first..."
                    : availableCareerLevels.length === 0
                      ? "No levels available"
                      : "Select career level..."}
                </option>
                {availableCareerLevels.map((lvl) => (
                  <option key={lvl.careerLevel} value={lvl.careerLevel}>
                    {lvl.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>
      )}

      {/* Full-width Preview & Analyze Button */}
      <button
        type="button"
        disabled={
          isLoadingModalOpen || isPreparing || rolesLoading || !resolvedProfile
        }
        onClick={handlePrepareAnalysis}
        className={`mt-4 w-full bg-sun hover:bg-butter border-2 border-ink shadow-[3px_3px_0px_#000] rounded-xl py-3.5 px-6 font-black text-base sm:text-lg text-ink flex items-center justify-center gap-2.5 transition-all ${
          isLoadingModalOpen || isPreparing || rolesLoading || !resolvedProfile
            ? "opacity-60 cursor-not-allowed"
            : "cursor-pointer hover:translate-x-[1px] hover:translate-y-[1px] hover:shadow-[2px_2px_0px_#000] active:translate-x-[3px] active:translate-y-[3px] active:shadow-none"
        }`}
      >
        <Zap
          className={`size-5 fill-ink text-ink ${
            isLoadingModalOpen || isPreparing ? "animate-pulse" : ""
          }`}
        />
        <span>
          {isPreparing
            ? "Preparing Comparison Preview..."
            : isLoadingModalOpen
              ? "Analyzing Readiness..."
              : "Preview & Analyze Readiness"}
        </span>
      </button>

      {/* Instructions Panel */}
      <div className="mt-5 bg-lime border-2 border-ink rounded-xl p-5 sm:p-6 relative overflow-hidden shadow-[2px_2px_0px_#000]">
        <div className="flex items-center gap-2.5 mb-4">
          <span className="size-8 rounded-full bg-white border-2 border-ink flex items-center justify-center shadow-[1px_1px_0px_#000] shrink-0">
            <Lightbulb className="size-4 text-ink fill-sun" />
          </span>
          <h3 className="font-extrabold text-base sm:text-lg text-ink">How your analysis works</h3>
        </div>

        <div className="flex flex-col gap-3.5 w-full">
          <div className="flex items-start gap-3">
            <span className="size-7 rounded-full bg-[#edddfc] border-2 border-ink font-black text-xs flex items-center justify-center shadow-[1px_1px_0px_#000] shrink-0 mt-0.5">
              1
            </span>
            <div>
              <p className="font-bold text-xs sm:text-sm text-ink leading-tight">
                Select Domain, Role, and Career Level
              </p>
              <p className="text-[11px] sm:text-xs text-ink/80 mt-0.5 leading-relaxed">
                Resolves the exact published industry profile for your chosen role and seniority.
              </p>
            </div>
          </div>

          <div className="flex items-start gap-3">
            <span className="size-7 rounded-full bg-[#edddfc] border-2 border-ink font-black text-xs flex items-center justify-center shadow-[1px_1px_0px_#000] shrink-0 mt-0.5">
              2
            </span>
            <div>
              <p className="font-bold text-xs sm:text-sm text-ink leading-tight">
                Answer experience-oriented proficiency questions &amp; review preview
              </p>
              <p className="text-[11px] sm:text-xs text-ink/80 mt-0.5 leading-relaxed">
                Only core skills needing input are asked, and you can inspect exact comparison inputs before starting.
              </p>
            </div>
          </div>

          <div className="flex items-start gap-3">
            <span className="size-7 rounded-full bg-[#edddfc] border-2 border-ink font-black text-xs flex items-center justify-center shadow-[1px_1px_0px_#000] shrink-0 mt-0.5">
              3
            </span>
            <div>
              <p className="font-bold text-xs sm:text-sm text-ink leading-tight">
                Receive deterministic readiness, core gaps, and extended skill insights
              </p>
              <p className="text-[11px] sm:text-xs text-ink/80 mt-0.5 leading-relaxed">
                Core high-demand skills drive your primary score; extended skills remain visible without diluting it.
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Proficiency Questionnaire Modal */}
      <ProficiencyQuestionnaireModal
        isOpen={isQuestionnaireOpen}
        targetLabel={
          resolvedProfile
            ? `${resolvedProfile.role_name} — ${formatCareerLevel(resolvedProfile.career_level)}`
            : "Selected Role"
        }
        targetType="ROLE"
        skills={questionnaireSkills}
        submitting={questionnaireSubmitting}
        errorMessage={questionnaireError}
        onClose={() => {
          if (!questionnaireSubmitting) {
            setIsQuestionnaireOpen(false);
          }
        }}
        onSubmit={handlePersistProficiencyAndPreview}
        onSkipAll={handlePersistProficiencyAndPreview}
      />

      {/* Pre-Analysis Comparison Preview Modal */}
      <ComparisonPreviewModal
        isOpen={isPreviewOpen}
        summary={previewSummary}
        savedProfile={previewSavedProfile}
        submitting={isLoadingModalOpen}
        onClose={() => setIsPreviewOpen(false)}
        onConfirm={launchAnalysis}
      />

      {/* Career Readiness Loading Modal */}
      <CareerReadinessLoadingModal
        isOpen={isLoadingModalOpen}
        isCompleted={isApiDone}
        onClose={() => setIsLoadingModalOpen(false)}
        onComplete={handleLoadingComplete}
      />

      {/* Career Readiness Results Modal */}
      <CareerReadinessResultModal
        isOpen={isResultModalOpen}
        onClose={() => setIsResultModalOpen(false)}
        data={analysisResult}
        studentName={studentName}
      />
    </div>
  );
}
