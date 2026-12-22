"use client";

import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  BarChart3,
  Briefcase,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  ExternalLink,
  Info,
  Loader2,
  MinusCircle,
  Settings,
  Sparkles,
  X,
} from "lucide-react";

import {
  formatAnalysisDate,
  formatCareerLevel,
  formatReadinessPercentage,
  isMatchedSkillResult,
  isMissingSkillResult,
  isUnassessedSkillResult,
  type DetailedAnalysisResult,
} from "./types";
import {
  STUDENT_CARD,
  STUDENT_MODAL_CARD,
  STUDENT_MODAL_OVERLAY,
  STUDENT_PRIMARY_BUTTON,
  STUDENT_SECONDARY_BUTTON,
  StudentBadge,
  humanizeSkillStatus,
} from "@/components/student/ui";
import {
  humanizeRagProvenance,
  humanizeSkillProficiency,
  humanizeStudentFacingText,
  scopeCoreAssessmentResults,
  summarizeEducationForModal,
  summarizeExperienceForModal,
} from "@/lib/assessmentPresentation";
import {
  downloadCareerReadinessReport,
  viewCareerReadinessReport,
} from "@/lib/reportGenerator";
import {
  ReadinessApiError,
  readinessApi,
  type RagExplanationResponse,
} from "@/lib/readinessApi";
import {
  MAX_PLAN_SKILLS,
  applyPlanLookupResult,
  buildModalStateKey,
  createInitialPlanSelectionState,
  formatPrioritySelectionSummary,
  getDefaultSelectedSkillIds,
  isPlanSelectionModified,
  toggleSelectedSkillId,
  type PlanSelectionState,
} from "@/lib/improvementPlanSelection";
import {
  improvementPlanFor,
  startImprovementPlan,
  type ExistingImprovementPlan,
} from "@/app/actions/improvementPlans";

const emptySubscribe = () => () => {};

type RagContextType =
  | "OVERALL"
  | "VACANCY"
  | "EDUCATION"
  | "EXPERIENCE"
  | "SKILL"
  | "PRIORITY";

interface CareerReadinessResultModalProps {
  isOpen: boolean;
  onClose: () => void;
  data: DetailedAnalysisResult | null;
  studentName?: string;
}

export function CareerReadinessResultModal({
  isOpen,
  onClose,
  data,
  studentName,
}: CareerReadinessResultModalProps) {
  const isClient = useSyncExternalStore(emptySubscribe, () => true, () => false);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }

    if (isOpen) {
      document.body.style.overflow = "hidden";
      window.addEventListener("keydown", handleKeyDown);
    }

    return () => {
      document.body.style.overflow = "unset";
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen || !data || !isClient) {
    return null;
  }

  return createPortal(
    <CareerReadinessResultContent
      data={data}
      studentName={studentName}
      onClose={onClose}
    />,
    document.body,
  );
}

interface RagErrorState {
  message: string;
  errorCode: string | null;
  canGenerate: boolean;
}

export function classifyRagError(err: unknown): RagErrorState {
  if (err instanceof ReadinessApiError) {
    if (err.errorCode === "EXPLANATION_NOT_FOUND") {
      return {
        message: "No saved explanation has been generated yet for this overview.",
        errorCode: "EXPLANATION_NOT_FOUND",
        canGenerate: true,
      };
    }
    return {
      message: err.message,
      errorCode: err.errorCode,
      canGenerate: false,
    };
  }
  return {
    message:
      err instanceof Error
        ? err.message
        : "Unable to retrieve AI explanation right now.",
    errorCode: null,
    canGenerate: false,
  };
}

export function CareerReadinessResultContent({
  data,
  studentName,
  onClose,
}: {
  data: DetailedAnalysisResult;
  studentName?: string;
  onClose: () => void;
}) {
  const router = useRouter();
  const isVacancy = data.profileType === "VACANCY";
  const defaultRagType: RagContextType = isVacancy ? "VACANCY" : "OVERALL";
  const canPlan = data.status === "COMPLETED" && data.prioritySkills.length > 0;
  const currentKey = buildModalStateKey({
    analysisId: data.analysisId,
    roleName: data.roleName,
    status: data.status,
    prioritySkills: data.prioritySkills,
  });

  const [activeDataKey, setActiveDataKey] = useState<string>("");
  const [showAllMatched, setShowAllMatched] = useState(false);
  const [showAllMissing, setShowAllMissing] = useState(false);
  const [showAllPriorities, setShowAllPriorities] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
  const [isViewingReport, setIsViewingReport] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [lastReportDisposition, setLastReportDisposition] = useState<"inline" | "attachment" | null>(null);

  const [ragExplanation, setRagExplanation] = useState<RagExplanationResponse | null>(null);
  const [ragLoading, setRagLoading] = useState(false);
  const [ragError, setRagError] = useState<RagErrorState | null>(null);
  const [ragContextType, setRagContextType] = useState<RagContextType>(defaultRagType);
  const [ragTargetId, setRagTargetId] = useState<string | undefined>(undefined);
  const [ragTargetLabel, setRagTargetLabel] = useState<string | null>(null);
  const [ragDetailsExpanded, setRagDetailsExpanded] = useState(false);
  const [selectionState, setSelectionState] = useState<PlanSelectionState>(() =>
    createInitialPlanSelectionState(currentKey, data.prioritySkills, canPlan),
  );
  const [existingPlan, setExistingPlan] = useState<ExistingImprovementPlan | null>(null);
  const [isCheckingPlan, setIsCheckingPlan] = useState<boolean>(canPlan);
  const [isStartingPlan, setIsStartingPlan] = useState(false);
  const [planError, setPlanError] = useState<string | null>(null);

  if (currentKey !== activeDataKey) {
    setActiveDataKey(currentKey);
    setShowAllMatched(false);
    setShowAllMissing(false);
    setShowAllPriorities(false);
    setDownloadError(null);
    setLastReportDisposition(null);
    setRagExplanation(null);
    setRagError(null);
    setRagContextType(defaultRagType);
    setRagTargetId(undefined);
    setRagTargetLabel(null);
    setRagDetailsExpanded(false);
    setSelectionState(
      createInitialPlanSelectionState(currentKey, data.prioritySkills, canPlan),
    );
    setExistingPlan(null);
    setIsCheckingPlan(canPlan);
    setIsStartingPlan(false);
    setPlanError(null);
  }

  const selectedSkillIds = selectionState.selectedIds;
  const hasModifiedSelection = isPlanSelectionModified(selectionState);

  // Non-blocking check for an existing C04 improvement plan for this analysis
  useEffect(() => {
    if (!data?.analysisId || data.status !== "COMPLETED" || data.prioritySkills.length === 0) {
      return;
    }
    let cancelled = false;
    const requestKey = currentKey;
    const requestPrioritySkills = data.prioritySkills;
    improvementPlanFor(data.analysisId)
      .then((plan) => {
        if (cancelled) return;
        setExistingPlan(plan);
        setSelectionState((prev) =>
          applyPlanLookupResult(
            prev,
            requestKey,
            plan?.selectedSkillIds ?? null,
            requestPrioritySkills,
          ),
        );
      })
      .catch(() => {
        if (!cancelled) {
          setExistingPlan(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsCheckingPlan(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [data?.analysisId, data?.status, data?.prioritySkills, currentKey]);

  // Non-blocking check for any previously saved overview explanation when opening a completed analysis
  useEffect(() => {
    if (!data?.analysisId || data.status !== "COMPLETED") {
      return;
    }
    let cancelled = false;
    readinessApi
      .getStudentRagExplanation(data.analysisId, {
        explanation_type: defaultRagType,
        saved_only: true,
      })
      .then((resp) => {
        if (cancelled) return;
        setRagExplanation(resp);
        setRagError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        setRagExplanation(null);
        setRagError(classifyRagError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [data?.analysisId, data?.status, defaultRagType]);

  const handleLoadRagExplanation = useCallback(
    async (
      nextType: RagContextType = defaultRagType,
      usePostGenerate = false,
      targetId?: string,
      targetLabel?: string,
      regenerate = false,
    ) => {
      if (!data?.analysisId || data.status !== "COMPLETED" || ragLoading) return;
      setRagContextType(nextType);
      setRagTargetId(targetId);
      setRagTargetLabel(targetLabel || null);
      setRagLoading(true);
      setRagError(null);
      try {
        const resp = usePostGenerate
          ? await readinessApi.generateStudentRagExplanation(data.analysisId, {
              explanation_type: nextType,
              target_id: targetId,
              regenerate,
            })
          : await readinessApi.getStudentRagExplanation(data.analysisId, {
              explanation_type: nextType,
              target_id: targetId,
            });
        setRagExplanation(resp);
      } catch (err) {
        setRagExplanation(null);
        setRagError(classifyRagError(err));
      } finally {
        setRagLoading(false);
      }
    },
    [data?.analysisId, data?.status, defaultRagType, ragLoading],
  );

  // Scope modal counts & skill lists strictly to selected CORE requirements (never extended/excluded)
  const coreScope = useMemo(
    () =>
      scopeCoreAssessmentResults({
        profileType: data.profileType,
        skills: data.skills || [],
        selectionDiagnostics: data.selectionDiagnostics,
        extendedRequirements: data.extendedRequirements,
        totalRequirementsFallback: data.totalRequirements,
        unassessedCountFallback: data.unassessedCount,
      }),
    [data],
  );

  const { matchedList, missingList, unassessedCoreList } = useMemo(() => {
    const matched = coreScope.coreSkills.filter((s) => isMatchedSkillResult(s));
    const missing = coreScope.coreSkills.filter((s) => isMissingSkillResult(s));
    const unassessed = coreScope.coreSkills.filter((s) => isUnassessedSkillResult(s));
    return {
      matchedList: matched,
      missingList: missing,
      unassessedCoreList: unassessed,
    };
  }, [coreScope.coreSkills]);

  const hasConfidenceImpact = useMemo(() => {
    if (!data || data.readinessScore === null) return false;
    const score = Math.round(data.readinessScore);
    if (score >= 100) return false;
    const hasPartialEvidence = coreScope.coreSkills.some(
      (s) =>
        s.evidenceConfidence === undefined ||
        s.evidenceConfidence === null ||
        s.evidenceConfidence < 0.999,
    );
    return Boolean(hasPartialEvidence || (coreScope.coreMissingCount === 0 && score < 100));
  }, [data, coreScope]);

  const handleViewReport = async () => {
    if (isViewingReport || isDownloading || !data?.analysisId) return;
    setIsViewingReport(true);
    setDownloadError(null);
    setLastReportDisposition("inline");
    try {
      await viewCareerReadinessReport(data.analysisId, data.roleName, studentName);
    } catch (err) {
      setDownloadError(
        err instanceof Error ? err.message : "Failed to open PDF report. Please try again.",
      );
    } finally {
      setIsViewingReport(false);
    }
  };

  const handleDownload = async () => {
    if (isDownloading || isViewingReport || !data?.analysisId) return;
    setIsDownloading(true);
    setDownloadError(null);
    setLastReportDisposition("attachment");
    try {
      await downloadCareerReadinessReport(data.analysisId, data.roleName, studentName);
    } catch (err) {
      setDownloadError(
        err instanceof Error ? err.message : "Failed to generate PDF report. Please try again.",
      );
    } finally {
      setIsDownloading(false);
    }
  };

  const handleStartImprovementPlan = async () => {
    if (
      isStartingPlan ||
      !data?.analysisId ||
      data.status !== "COMPLETED" ||
      selectedSkillIds.length === 0
    ) {
      return;
    }
    setIsStartingPlan(true);
    setPlanError(null);

    // Avoid silently overwriting an existing plan's saved skills unless the user changed selection
    if (existingPlan && !hasModifiedSelection) {
      onClose();
      router.push(`/edu-assistant?plan=${encodeURIComponent(existingPlan.planId)}`);
      return;
    }

    try {
      const res = await startImprovementPlan(
        data.analysisId,
        selectedSkillIds.slice(0, MAX_PLAN_SKILLS),
      );
      if (res.planId) {
        onClose();
        router.push(`/edu-assistant?plan=${encodeURIComponent(res.planId)}`);
        return;
      }
      setPlanError(res.error || "Unable to start improvement plan right now. Please try again.");
      setIsStartingPlan(false);
    } catch (err) {
      setPlanError(
        err instanceof Error
          ? err.message
          : "Unable to start improvement plan right now. Please try again.",
      );
      setIsStartingPlan(false);
    }
  };

  const radius = 58;
  const circumference = 2 * Math.PI * radius;
  const roundedScore =
    data.readinessScore !== null && Number.isFinite(data.readinessScore)
      ? Math.round(data.readinessScore)
      : null;
  const scoreDisplay = formatReadinessPercentage(roundedScore, "N/A");
  const strokeDashoffset =
    roundedScore !== null
      ? circumference - (circumference * Math.min(100, Math.max(0, roundedScore))) / 100
      : circumference;

  const tierLabel = data.tier ? data.tier.replace(/^★\s*/, "").trim() : "MODERATE";

  const visibleMatched = showAllMatched ? matchedList : matchedList.slice(0, 4);
  const visibleMissing = showAllMissing ? missingList : missingList.slice(0, 4);
  const visiblePriorities = showAllPriorities ? data.prioritySkills : data.prioritySkills.slice(0, 4);

  const educationSummary = summarizeEducationForModal(data.educationResults);
  const experienceSummary = summarizeExperienceForModal(data.experienceResults);

  const isTargetExplanation = ragContextType === "SKILL" || ragContextType === "PRIORITY";

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="career-readiness-result-title"
      className={STUDENT_MODAL_OVERLAY}
      onClick={onClose}
    >
      <div
        className={`${STUDENT_MODAL_CARD} relative flex max-h-[90vh] max-w-4xl flex-col`}
        onClick={(e) => e.stopPropagation()}
      >
        {/* 1. Result Header and Target Information */}
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[#e4dfd5] bg-[#faf8f4] px-5 py-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#efe8ff] text-[#4a2fd0]">
              <BarChart3 className="size-5" aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2
                  id="career-readiness-result-title"
                  className="font-display text-lg font-semibold text-[#141413] sm:text-xl"
                >
                  Career Readiness Result
                </h2>
                {data.profileType && (
                  <StudentBadge tone={isVacancy ? "blue" : "purple"}>
                    {isVacancy ? "Vacancy" : "Career Role"}
                  </StudentBadge>
                )}
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-[#5f5f5f]">
                <Briefcase className="size-3.5 shrink-0" aria-hidden="true" />
                <span className="font-medium text-[#141413]">
                  {data.roleName}{" "}
                  {data.careerLevel ? `· ${formatCareerLevel(data.careerLevel)}` : ""}
                </span>
                {data.analysisDate && <span>· {formatAnalysisDate(data.analysisDate)}</span>}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="shrink-0 cursor-pointer rounded-xl border border-[#d9d3c6] bg-white p-2 text-[#5f5f5f] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413]"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>

        {/* Scrollable Compact Modal Body */}
        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-5 sm:p-6">
          {/* 2. Readiness Overview */}
          <div className="grid grid-cols-1 items-stretch gap-4 md:grid-cols-[220px_1fr]">
            <div className={`${STUDENT_CARD} flex flex-col items-center justify-center p-4 text-center`}>
              <div className="relative flex size-32 items-center justify-center sm:size-36">
                <svg className="size-full -rotate-90" viewBox="0 0 140 140" aria-hidden="true">
                  <circle cx="70" cy="70" r={radius} fill="none" stroke="#ebe9e3" strokeWidth="11" />
                  <circle
                    cx="70"
                    cy="70"
                    r={radius}
                    fill="none"
                    stroke="#5b3df5"
                    strokeWidth="11"
                    strokeDasharray={circumference}
                    strokeDashoffset={strokeDashoffset}
                    strokeLinecap="round"
                    className="transition-all duration-700 ease-out"
                  />
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className="font-display text-3xl font-semibold leading-none text-[#141413] sm:text-4xl">
                    {scoreDisplay}
                  </span>
                  <span className="mt-1.5 text-[10px] font-semibold uppercase tracking-wider text-[#5f5f5f]">
                    Skill Readiness
                  </span>
                </div>
              </div>

              <StudentBadge tone="purple" className="mt-2.5">
                {tierLabel}
              </StudentBadge>

              {data.baselineReadinessScore !== null && data.baselineReadinessScore !== undefined && (
                <span className="mt-1.5 text-[11px] font-medium text-[#5f5f5f]">
                  Baseline: {data.baselineReadinessScore}%
                </span>
              )}
            </div>

            <div className="flex flex-col justify-between gap-3">
              <div className="rounded-2xl border border-[#d8c7ff] bg-[#faf8ff] p-3.5">
                <div className="mb-1 flex items-center gap-2">
                  <Info className="size-4 shrink-0 text-[#5b3df5]" aria-hidden="true" />
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[#4a2fd0]">
                    Readiness Overview
                  </h3>
                </div>
                <p className="text-sm leading-relaxed text-[#141413]">
                  {humanizeStudentFacingText(data.explanation)}
                </p>
              </div>

              <div className="grid grid-cols-3 gap-2.5">
                <div className="flex items-center gap-2 rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] p-3">
                  <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-[#efe8ff] text-[#4a2fd0]">
                    <Settings className="size-4" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <span className="block truncate text-[11px] font-medium text-[#5f5f5f]">
                      {isVacancy ? "Vacancy requirements" : "Core requirements"}
                    </span>
                    <span className="text-sm font-semibold text-[#141413]">
                      {coreScope.coreRequirementsSelected}
                    </span>
                    <span className="block truncate text-[10px] text-[#5f5f5f]">
                      {coreScope.coreUnassessedCount > 0
                        ? `Scored: ${coreScope.coreIncludedInScore} · Unassessed: ${coreScope.coreUnassessedCount}`
                        : `Included in score: ${coreScope.coreIncludedInScore}`}
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-2 rounded-2xl border border-[#b7e4c4] bg-[#f4fbf6] p-3">
                  <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-[#dcf5e3] text-[#14592f]">
                    <CheckCircle2 className="size-4" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <span className="block truncate text-[11px] font-medium text-[#5f5f5f]">
                      {coreScope.corePartiallyMatchedCount > 0 &&
                      coreScope.corePartiallyMatchedCount === coreScope.coreMatchedCount
                        ? "Partially matched"
                        : "Matched"}
                    </span>
                    <span className="text-sm font-semibold text-[#141413]">
                      {coreScope.coreMatchedCount}
                    </span>
                    {coreScope.corePartiallyMatchedCount > 0 &&
                      coreScope.corePartiallyMatchedCount < coreScope.coreMatchedCount && (
                        <span className="block truncate text-[10px] text-[#14592f]">
                          {coreScope.corePartiallyMatchedCount} partial
                        </span>
                      )}
                  </div>
                </div>

                <div className="flex items-center gap-2 rounded-2xl border border-[#f2d48f] bg-[#fffbf0] p-3">
                  <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-[#ffefc7] text-[#6e4500]">
                    <AlertTriangle className="size-4" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <span className="block truncate text-[11px] font-medium text-[#5f5f5f]">
                      Missing
                    </span>
                    <span className="text-sm font-semibold text-[#141413]">
                      {coreScope.coreMissingCount}
                    </span>
                  </div>
                </div>
              </div>

              {!isVacancy && (coreScope.extendedCount > 0 || coreScope.excludedUnmappedCount > 0) && (
                <p className="text-[11px] text-[#5f5f5f]">
                  {coreScope.extendedCount > 0
                    ? `${coreScope.extendedCount} additional lower-demand industry skill(s) `
                    : ""}
                  {coreScope.extendedCount > 0 && coreScope.excludedUnmappedCount > 0 ? "and " : ""}
                  {coreScope.excludedUnmappedCount > 0
                    ? `${coreScope.excludedUnmappedCount} unmapped/excluded requirement(s) `
                    : ""}
                  were not included in your primary score. Download the PDF report to view the complete list.
                </p>
              )}

              {/* Compact Evidence-Grounded Explanation embedded inside the Readiness Overview region */}
              {data.status === "COMPLETED" && (
                <div className="space-y-2 rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Sparkles className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                      <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#141413]">
                        Evidence-Grounded Explanation
                        {ragTargetLabel ? ` · ${ragTargetLabel}` : ""}
                      </h4>
                      {ragExplanation && (
                        <StudentBadge tone={ragExplanation.is_fallback ? "grey" : "purple"}>
                          {ragExplanation.is_fallback ? "Deterministic Fallback" : "AI Grounded"}
                        </StudentBadge>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      {isTargetExplanation && (
                        <button
                          type="button"
                          disabled={ragLoading}
                          onClick={() => handleLoadRagExplanation(defaultRagType, false)}
                          className="cursor-pointer rounded-full border border-[#d9d3c6] bg-white px-2.5 py-0.5 text-[11px] font-semibold text-[#5f5f5f] hover:bg-[#f4f2ee] hover:text-[#141413]"
                        >
                          Back to Overview
                        </button>
                      )}
                      <button
                        type="button"
                        disabled={ragLoading}
                        onClick={() =>
                          handleLoadRagExplanation(
                            ragContextType,
                            true,
                            ragTargetId,
                            ragTargetLabel || undefined,
                            Boolean(ragExplanation),
                          )
                        }
                        className="cursor-pointer rounded-full border border-[#d8c7ff] bg-[#efe8ff] px-3 py-1 text-[11px] font-semibold text-[#4a2fd0] hover:bg-[#e5d9ff] disabled:opacity-50"
                      >
                        {ragExplanation
                          ? ragExplanation.is_fallback
                            ? "Retry AI Explanation"
                            : "Regenerate AI Explanation"
                          : "Generate Detailed AI Explanation"}
                      </button>
                    </div>
                  </div>

                  {ragLoading && (
                    <div className="flex items-center gap-2 text-xs font-medium text-[#5f5f5f]">
                      <Loader2 className="size-3.5 animate-spin text-[#5b3df5]" aria-hidden="true" />
                      <span>Generating grounded explanation from saved snapshot...</span>
                    </div>
                  )}

                  {!ragLoading && !ragExplanation && (!ragError || ragError.canGenerate) && (
                    <p className="text-[11px] leading-relaxed text-[#5f5f5f]">
                      The summary above reflects your skills, education, and experience from this snapshot. Request a detailed AI explanation anytime without changing your score.
                    </p>
                  )}

                  {ragError && !ragLoading && !ragError.canGenerate && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#eabebe] bg-[#fdf2f2] px-3 py-2 text-xs text-[#842a2a]">
                      <div className="flex items-start gap-2">
                        <AlertCircle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                        <span>{ragError.message}</span>
                      </div>
                      <button
                        type="button"
                        disabled={ragLoading}
                        onClick={() =>
                          handleLoadRagExplanation(
                            ragContextType,
                            false,
                            ragTargetId,
                            ragTargetLabel || undefined,
                          )
                        }
                        className="cursor-pointer rounded-lg border border-[#d9d3c6] bg-white px-2.5 py-0.5 text-[11px] font-semibold text-[#141413] hover:bg-[#f4f2ee]"
                      >
                        Retry
                      </button>
                    </div>
                  )}

                  {ragExplanation && !ragLoading && (
                    <div className="space-y-1.5 text-xs">
                      <p className="font-semibold text-[#141413]">
                        {humanizeStudentFacingText(ragExplanation.summary)}
                      </p>
                      <p className="leading-relaxed text-[#46433c]">
                        {humanizeStudentFacingText(ragExplanation.explanation)}
                      </p>

                      {(ragExplanation.supporting_evidence.length > 0 ||
                        ragExplanation.practical_next_steps.length > 0 ||
                        ragExplanation.evidence_limitations.length > 0) && (
                        <div>
                          <button
                            type="button"
                            onClick={() => setRagDetailsExpanded((prev) => !prev)}
                            className="inline-flex cursor-pointer items-center gap-1 text-[11px] font-semibold text-[#4a2fd0] hover:underline"
                          >
                            <span>
                              {ragDetailsExpanded
                                ? "Hide evidence & next steps"
                                : "View evidence & next steps"}
                            </span>
                            {ragDetailsExpanded ? (
                              <ChevronUp className="size-3.5" aria-hidden="true" />
                            ) : (
                              <ChevronDown className="size-3.5" aria-hidden="true" />
                            )}
                          </button>

                          {ragDetailsExpanded && (
                            <div className="mt-2 space-y-2">
                              {ragExplanation.supporting_evidence.length > 0 && (
                                <div className="space-y-1 rounded-xl border border-[#e4dfd5] bg-white p-2.5">
                                  <p className="text-[10px] font-semibold uppercase tracking-wider text-[#5f5f5f]">
                                    Supporting Evidence
                                  </p>
                                  <ul className="space-y-0.5 text-[11px] text-[#46433c]">
                                    {ragExplanation.supporting_evidence.slice(0, 4).map((ev, i) => (
                                      <li key={`${ev.source_id}-${i}`}>
                                        • <span className="font-semibold">{humanizeRagProvenance(ev.provenance)}:</span>{" "}
                                        {humanizeStudentFacingText(ev.fact)}
                                      </li>
                                    ))}
                                  </ul>
                                </div>
                              )}
                              {ragExplanation.practical_next_steps.length > 0 && (
                                <div className="space-y-1 rounded-xl border border-[#d8c7ff] bg-[#faf8ff] p-2.5">
                                  <p className="text-[10px] font-semibold uppercase tracking-wider text-[#4a2fd0]">
                                    Suggested Next Steps
                                  </p>
                                  <ul className="space-y-0.5 text-[11px] text-[#46433c]">
                                    {ragExplanation.practical_next_steps.map((step, i) => (
                                      <li key={i}>• {step}</li>
                                    ))}
                                  </ul>
                                </div>
                              )}
                              {ragExplanation.evidence_limitations.length > 0 && (
                                <p className="text-[11px] text-[#5f5f5f]">
                                  Limitations: {ragExplanation.evidence_limitations.join(" ")}
                                </p>
                              )}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Unassessed core requirement notice if any selected core skill remained unassessed */}
          {(coreScope.coreUnassessedCount > 0 || unassessedCoreList.length > 0) && (
            <div className="rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] px-4 py-2.5 text-xs font-medium text-[#5f5f5f]">
              Not included in score ({coreScope.coreUnassessedCount || unassessedCoreList.length}): We couldn&apos;t reliably compare these requirements with the information currently available, so they were excluded from your readiness score and are not counted as missing skills.
            </div>
          )}

          {/* 4-6. Core Skill Results: Matched / Missing & Deficient / Learning Priorities */}
          <div className="grid grid-cols-1 items-stretch gap-3.5 md:grid-cols-3">
            {/* Matched Skills */}
            <div className={`${STUDENT_CARD} flex flex-col justify-between p-4`}>
              <div>
                <div className="mb-1 flex items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-[#141413]">
                    Matched Skills
                  </h4>
                  <StudentBadge tone="green">{matchedList.length}</StudentBadge>
                </div>
                <p className="mb-3 text-xs text-[#5f5f5f]">
                  Core skills covered by your profile:
                </p>

                <div className="flex flex-col gap-2">
                  {visibleMatched.length === 0 ? (
                    <span className="text-xs text-[#5f5f5f]">No matched skills recorded.</span>
                  ) : (
                    visibleMatched.map((skill) => {
                      const hasRelatedSource =
                        skill.matchedSkillName &&
                        skill.matchedSkillName.toLowerCase() !==
                          skill.requiredSkillName.toLowerCase();
                      const explainTarget = skill.industryRequirementId || skill.id;
                      const userProfLabel = humanizeSkillProficiency(skill.userProficiency);
                      const reqProfLabel = humanizeSkillProficiency(skill.requiredProficiency);
                      return (
                        <div
                          key={skill.id}
                          className="rounded-xl border border-[#efebe3] bg-[#faf8f4] p-2.5 text-xs"
                        >
                          <div className="flex items-center justify-between gap-1.5">
                            <div className="flex min-w-0 items-center gap-1.5 font-semibold text-[#141413]">
                              <CheckCircle2
                                className="size-3.5 shrink-0 text-[#14592f]"
                                aria-hidden="true"
                              />
                              <span className="truncate">{skill.requiredSkillName}</span>
                            </div>
                            {data.status === "COMPLETED" && (
                              <button
                                type="button"
                                onClick={() =>
                                  handleLoadRagExplanation(
                                    "SKILL",
                                    false,
                                    explainTarget,
                                    skill.requiredSkillName,
                                  )
                                }
                                className="shrink-0 cursor-pointer text-[11px] font-semibold text-[#4a2fd0] hover:underline"
                              >
                                Explain
                              </button>
                            )}
                          </div>
                          {hasRelatedSource && (
                            <p className="mt-0.5 pl-5 text-[11px] text-[#5f5f5f]">
                              Matched via {skill.matchedSkillName}
                            </p>
                          )}
                          {(userProfLabel ||
                            reqProfLabel ||
                            typeof skill.evidenceConfidence === "number") && (
                            <div className="mt-1 flex flex-wrap gap-x-2 pl-5 text-[11px] text-[#5f5f5f]">
                              {userProfLabel && <span>You: {userProfLabel}</span>}
                              {reqProfLabel && <span>Target: {reqProfLabel}</span>}
                              {typeof skill.evidenceConfidence === "number" && (
                                <span>
                                  Confidence: {Math.round(skill.evidenceConfidence * 100)}%
                                </span>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })
                  )}
                </div>
              </div>

              {matchedList.length > 4 && (
                <button
                  type="button"
                  onClick={() => setShowAllMatched((prev) => !prev)}
                  className="mt-3 cursor-pointer text-left text-xs font-semibold text-[#4a2fd0] hover:underline"
                >
                  {showAllMatched ? "Show less" : `Show all (${matchedList.length})`}
                </button>
              )}
            </div>

            {/* Missing & Deficient Skills */}
            <div className={`${STUDENT_CARD} flex flex-col justify-between p-4`}>
              <div>
                <div className="mb-1 flex items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-[#141413]">
                    Missing &amp; Deficient Skills
                  </h4>
                  <StudentBadge tone="amber">{missingList.length}</StudentBadge>
                </div>
                <p className="mb-3 text-xs text-[#5f5f5f]">Core skills requiring development:</p>

                <div className="flex flex-col gap-2">
                  {visibleMissing.length === 0 ? (
                    <span className="text-xs font-semibold text-[#14592f]">
                      All scored core skills are covered.
                    </span>
                  ) : (
                    visibleMissing.map((skill) => {
                      const statusInfo = humanizeSkillStatus(skill.resultStatus);
                      const explainTarget = skill.industryRequirementId || skill.id;
                      const reqProfLabel = humanizeSkillProficiency(skill.requiredProficiency);
                      return (
                        <div
                          key={skill.id}
                          className="rounded-xl border border-[#efebe3] bg-[#faf8f4] p-2.5 text-xs"
                        >
                          <div className="flex items-center justify-between gap-1.5">
                            <div className="flex min-w-0 items-center gap-1.5 font-semibold text-[#141413]">
                              <MinusCircle
                                className="size-3.5 shrink-0 text-[#a65a0b]"
                                aria-hidden="true"
                              />
                              <span className="truncate" title={skill.requiredSkillName}>
                                {skill.requiredSkillName}
                              </span>
                            </div>
                            <StudentBadge tone={statusInfo.tone} className="text-[10px]">
                              {statusInfo.label}
                            </StudentBadge>
                          </div>
                          <div className="mt-1 flex items-center justify-between pl-5 text-[11px] text-[#5f5f5f]">
                            <span>
                              {reqProfLabel ? `Target: ${reqProfLabel}` : "Core skill"}
                            </span>
                            {data.status === "COMPLETED" && (
                              <button
                                type="button"
                                onClick={() =>
                                  handleLoadRagExplanation(
                                    "SKILL",
                                    false,
                                    explainTarget,
                                    skill.requiredSkillName,
                                  )
                                }
                                className="cursor-pointer font-semibold text-[#4a2fd0] hover:underline"
                              >
                                Explain
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>

              {missingList.length > 4 && (
                <button
                  type="button"
                  onClick={() => setShowAllMissing((prev) => !prev)}
                  className="mt-3 cursor-pointer text-left text-xs font-semibold text-[#4a2fd0] hover:underline"
                >
                  {showAllMissing ? "Show less" : `Show all (${missingList.length})`}
                </button>
              )}
            </div>

            {/* Learning Priorities */}
            <div className={`${STUDENT_CARD} flex flex-col justify-between p-4`}>
              <div>
                <div className="mb-1 flex items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-[#141413]">
                    Learning Priorities
                  </h4>
                  <StudentBadge tone="purple">
                    {data.prioritySkills.length > 0 ? "Top" : "None"}
                  </StudentBadge>
                </div>
                <p className="mb-3 text-xs text-[#5f5f5f]">
                  {data.prioritySkills.length > 0
                    ? "Choose up to 20 skills to include in your improvement plan."
                    : "Priority recommendations:"}
                </p>

                {data.prioritySkills.length > 0 && (
                  <div className="mb-2.5 space-y-1 rounded-xl border border-[#efebe3] bg-[#faf8f4] px-2.5 py-2 text-[11px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-[#141413]">
                        {formatPrioritySelectionSummary(
                          visiblePriorities.length,
                          data.prioritySkills.length,
                          selectedSkillIds.length,
                        )}
                      </span>
                      <div className="flex items-center gap-2.5">
                        <button
                          type="button"
                          disabled={data.status !== "COMPLETED" || isStartingPlan}
                          onClick={() => {
                            setSelectionState((prev) => ({
                              ...prev,
                              selectedIds: getDefaultSelectedSkillIds(data.prioritySkills),
                              userEdited: true,
                            }));
                          }}
                          className="cursor-pointer font-semibold text-[#4a2fd0] hover:underline disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {data.prioritySkills.length > MAX_PLAN_SKILLS
                            ? `Select top ${MAX_PLAN_SKILLS}`
                            : "Select all"}
                        </button>
                        <button
                          type="button"
                          disabled={
                            data.status !== "COMPLETED" ||
                            isStartingPlan ||
                            selectedSkillIds.length === 0
                          }
                          onClick={() => {
                            setSelectionState((prev) => ({
                              ...prev,
                              selectedIds: [],
                              userEdited: true,
                            }));
                          }}
                          className="cursor-pointer font-semibold text-[#5f5f5f] hover:text-[#141413] hover:underline disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          Clear
                        </button>
                      </div>
                    </div>
                    <p className="text-[10px] text-[#5f5f5f]">
                      {selectedSkillIds.length} of{" "}
                      {Math.min(data.prioritySkills.length, MAX_PLAN_SKILLS)} selectable skills chosen.
                      {selectedSkillIds.length >= MAX_PLAN_SKILLS ||
                      data.prioritySkills.length > MAX_PLAN_SKILLS
                        ? ` Maximum ${MAX_PLAN_SKILLS} skills per improvement plan.`
                        : ""}
                    </p>
                    {canPlan && selectedSkillIds.length === 0 && (
                      <p role="status" className="text-[11px] font-medium text-[#842a2a]">
                        Select at least one skill to start or update your improvement plan.
                      </p>
                    )}
                  </div>
                )}

                <div className="flex flex-col gap-2">
                  {visiblePriorities.length === 0 ? (
                    <div className="rounded-xl border border-[#d8c7ff] bg-[#faf8ff] p-3 text-xs text-[#3d24b8]">
                      <div className="flex items-center gap-1.5 font-semibold">
                        <Info className="size-3.5 shrink-0" aria-hidden="true" />
                        <span>No Priority Skills Identified</span>
                      </div>
                      <p className="mt-1 leading-relaxed text-[#5f5f5f]">
                        {roundedScore !== null && roundedScore < 100 && hasConfidenceImpact
                          ? "Readiness is influenced by evidence confidence across your skills. Strengthening verification through coursework, projects, or assessments will help raise your score."
                          : "No explicit priority skills were identified for this target."}
                      </p>
                    </div>
                  ) : (
                    visiblePriorities.map((item) => {
                      const isSelected = selectedSkillIds.includes(item.skillId);
                      const isCheckboxDisabled =
                        data.status !== "COMPLETED" ||
                        isStartingPlan ||
                        (!isSelected && selectedSkillIds.length >= MAX_PLAN_SKILLS);
                      return (
                        <div
                          key={item.skillId}
                          className="flex items-center justify-between gap-2 rounded-xl border border-[#efebe3] bg-[#faf8f4] p-2.5 text-xs"
                        >
                          <div className="flex min-w-0 items-center gap-2">
                            <input
                              type="checkbox"
                              checked={isSelected}
                              disabled={isCheckboxDisabled}
                              onChange={() => {
                                setSelectionState((prev) => ({
                                  ...prev,
                                  selectedIds: toggleSelectedSkillId(prev.selectedIds, item.skillId),
                                  userEdited: true,
                                }));
                              }}
                              aria-label={`Select ${item.skillName} for improvement plan`}
                              className="size-3.5 shrink-0 cursor-pointer accent-[#4a2fd0] disabled:cursor-not-allowed disabled:opacity-50"
                            />
                            <span className="grid size-5 shrink-0 place-items-center rounded-full bg-[#efe8ff] text-[11px] font-semibold text-[#4a2fd0]">
                              {item.priorityRank}
                            </span>
                            <span
                              className="truncate font-semibold text-[#141413]"
                              title={item.skillName}
                            >
                              {item.skillName}
                            </span>
                          </div>
                          <div className="flex shrink-0 items-center gap-2">
                            {humanizeSkillProficiency(item.requiredProficiency) && (
                              <span className="text-[10px] font-medium text-[#5f5f5f]">
                                {humanizeSkillProficiency(item.requiredProficiency)}
                              </span>
                            )}
                            {data.status === "COMPLETED" && (
                              <button
                                type="button"
                                onClick={() =>
                                  handleLoadRagExplanation(
                                    "PRIORITY",
                                    false,
                                    item.skillId,
                                    item.skillName,
                                  )
                                }
                                className="cursor-pointer text-[11px] font-semibold text-[#4a2fd0] hover:underline"
                              >
                                Explain
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>

              {data.prioritySkills.length > 4 && (
                <button
                  type="button"
                  onClick={() => setShowAllPriorities((prev) => !prev)}
                  className="mt-3 cursor-pointer text-left text-xs font-semibold text-[#4a2fd0] hover:underline"
                >
                  {showAllPriorities
                    ? "Show less"
                    : `Show all (${data.prioritySkills.length})`}
                </button>
              )}

              {canPlan && (isCheckingPlan || existingPlan) && (
                <div className="mt-3 space-y-0.5 border-t border-[#efebe3] pt-2.5 text-[11px] text-[#5f5f5f]">
                  {isCheckingPlan && !existingPlan && <p>Checking for a saved plan…</p>}
                  {existingPlan && (
                    <>
                      <p className="font-semibold text-[#3d24b8]">
                        Saved plan: {existingPlan.skillsCompleted}/{existingPlan.skills} skills completed
                      </p>
                      <p>
                        {hasModifiedSelection
                          ? "Selection changed — clicking Continue Improvement Plan will update your saved plan."
                          : "Showing your saved plan's selected skills. Changing checkboxes above updates it."}
                      </p>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* 7-8. Short Education & Experience Summaries */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className={`${STUDENT_CARD} p-4`}>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-[#141413]">
                  Education Assessment
                </h4>
                <StudentBadge tone={educationSummary.tone}>
                  {educationSummary.statusLabel}
                </StudentBadge>
              </div>
              <p className="text-sm leading-relaxed text-[#141413]">
                {educationSummary.summarySentence}
              </p>
            </div>

            <div className={`${STUDENT_CARD} p-4`}>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-[#141413]">
                  Experience Assessment
                </h4>
                <StudentBadge tone={experienceSummary.tone}>
                  {experienceSummary.statusLabel}
                </StudentBadge>
              </div>
              <p className="text-sm leading-relaxed text-[#141413]">
                {experienceSummary.summarySentence}
              </p>
            </div>
          </div>

          {data.questionnaireSummary && (data.questionnaireSummary.responseCount || 0) > 0 && (
            <div className="rounded-2xl border border-[#f2d48f] bg-[#ffefc7]/40 px-4 py-2.5 text-xs font-medium text-[#6e4500]">
              Includes {data.questionnaireSummary.responseCount} self-reported practical-exposure questionnaire response(s). Self-reported answers are distinguished from independently verified evidence.
            </div>
          )}

          {downloadError && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#eabebe] bg-[#fdf2f2] p-3 text-xs font-medium text-[#842a2a]">
              <span>{downloadError}</span>
              {lastReportDisposition && (
                <button
                  type="button"
                  disabled={isViewingReport || isDownloading}
                  onClick={() =>
                    lastReportDisposition === "inline" ? handleViewReport() : handleDownload()
                  }
                  className="cursor-pointer rounded-lg border border-[#d9d3c6] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#141413] hover:bg-[#f4f2ee] disabled:opacity-50"
                >
                  Retry
                </button>
              )}
            </div>
          )}
        </div>

        {/* 9. View, Download PDF, Improvement Plan & Close Actions */}
        <div className="shrink-0 space-y-2.5 border-t border-[#e4dfd5] bg-[#faf8f4] px-5 py-3.5 sm:px-6">
          {planError && (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#eabebe] bg-[#fdf2f2] p-2.5 text-xs font-medium text-[#842a2a]"
            >
              <span>{planError}</span>
              <button
                type="button"
                disabled={isStartingPlan || selectedSkillIds.length === 0}
                onClick={handleStartImprovementPlan}
                className="cursor-pointer rounded-lg border border-[#d9d3c6] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#141413] hover:bg-[#f4f2ee] disabled:opacity-50"
              >
                Retry
              </button>
            </div>
          )}

          {canPlan && selectedSkillIds.length === 0 && (
            <p role="status" className="text-xs font-medium text-[#842a2a]">
              Select at least one skill to start or update your improvement plan.
            </p>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                disabled={isViewingReport || isDownloading || data.status !== "COMPLETED"}
                onClick={handleViewReport}
                className={STUDENT_SECONDARY_BUTTON}
                title={
                  data.status === "COMPLETED"
                    ? "Open PDF report inline in a new browser tab"
                    : "PDF report is only available for completed analyses"
                }
              >
                {isViewingReport ? (
                  <>
                    <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    <span>Opening PDF...</span>
                  </>
                ) : (
                  <>
                    <ExternalLink className="size-4" aria-hidden="true" />
                    <span>View Report</span>
                  </>
                )}
              </button>

              <button
                type="button"
                disabled={isDownloading || isViewingReport || data.status !== "COMPLETED"}
                onClick={handleDownload}
                className={STUDENT_PRIMARY_BUTTON}
                title={
                  data.status === "COMPLETED"
                    ? "Download complete Career Readiness PDF report"
                    : "PDF report is only available for completed analyses"
                }
              >
                {isDownloading ? (
                  <>
                    <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    <span>Downloading PDF...</span>
                  </>
                ) : (
                  <>
                    <Download className="size-4" aria-hidden="true" />
                    <span>Download PDF</span>
                  </>
                )}
              </button>

              {canPlan && (
                <button
                  type="button"
                  disabled={
                    isStartingPlan ||
                    selectedSkillIds.length === 0 ||
                    data.status !== "COMPLETED"
                  }
                  onClick={handleStartImprovementPlan}
                  title={
                    selectedSkillIds.length === 0
                      ? "Select at least one skill to start or update your improvement plan."
                      : existingPlan
                        ? "Continue or update your C04 improvement plan"
                        : "Start a personalized C04 improvement plan with the selected skills"
                  }
                  className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-full border border-[#4a2fd0] bg-[#efe8ff] px-5 py-2.5 text-sm font-bold text-[#3d24b8] transition-colors hover:bg-[#e5daff] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/25 disabled:cursor-not-allowed disabled:opacity-55"
                >
                  {isStartingPlan ? (
                    <>
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                      <span>{existingPlan ? "Opening plan..." : "Starting plan..."}</span>
                    </>
                  ) : (
                    <>
                      <span>
                        {existingPlan ? "Continue Improvement Plan" : "Start Improvement Plan"}
                      </span>
                      <ArrowRight className="size-4" aria-hidden="true" />
                    </>
                  )}
                </button>
              )}
            </div>

            <button type="button" onClick={onClose} className={STUDENT_SECONDARY_BUTTON}>
              Close
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
