"use client";

import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import {
  AlertTriangle,
  BarChart3,
  Briefcase,
  CheckCircle2,
  Download,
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
  humanizeEducationOutcome,
  humanizeExperienceOutcome,
  humanizeSkillStatus,
} from "@/components/student/ui";
import { downloadCareerReadinessReport } from "@/lib/reportGenerator";
import { readinessApi, type RagExplanationResponse } from "@/lib/readinessApi";

const emptySubscribe = () => () => {};

type RagContextType =
  | "OVERALL"
  | "VACANCY"
  | "EDUCATION"
  | "EXPERIENCE"
  | "SKILL"
  | "PRIORITY"
  | "EXTENDED_ROLE";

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

function formatCompletionStatusLabel(status?: string | null): string | null {
  if (!status) return null;
  const upper = status.trim().toUpperCase();
  if (upper === "COMPLETED") return "Completed";
  if (upper === "IN_PROGRESS" || upper === "ONGOING") return "In progress";
  if (upper === "INCOMPLETE" || upper === "NOT_COMPLETED") return "Not completed";
  return status;
}

function formatStudentQualificationLabel(
  level?: string | null,
  field?: string | null,
  completion?: string | null,
): string {
  const safeLevel =
    level && !/^SLQF[_\s-]*\d+$/i.test(level.trim()) ? level.trim() : null;
  const parts = [
    safeLevel,
    field?.trim() || null,
    formatCompletionStatusLabel(completion),
  ].filter(Boolean);
  return parts.length > 0 ? parts.join(" · ") : "No matching student qualification recorded";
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
  const [activeDataKey, setActiveDataKey] = useState<string>("");
  const [showAllMatched, setShowAllMatched] = useState(false);
  const [showAllMissing, setShowAllMissing] = useState(false);
  const [showAllPriorities, setShowAllPriorities] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [ragExplanation, setRagExplanation] = useState<RagExplanationResponse | null>(null);
  const [ragLoading, setRagLoading] = useState(false);
  const [ragError, setRagError] = useState<string | null>(null);
  const [ragContextType, setRagContextType] = useState<RagContextType>("OVERALL");
  const [ragTargetLabel, setRagTargetLabel] = useState<string | null>(null);

  const currentKey = `${data.analysisId}-${data.roleName}`;
  if (currentKey !== activeDataKey) {
    setActiveDataKey(currentKey);
    setShowAllMatched(false);
    setShowAllMissing(false);
    setShowAllPriorities(false);
    setDownloadError(null);
    setRagExplanation(null);
    setRagError(null);
    setRagContextType("OVERALL");
    setRagTargetLabel(null);
  }

  const handleLoadRagExplanation = async (
    nextType: RagContextType = ragContextType,
    regenerate = false,
    targetId?: string,
    targetLabel?: string,
  ) => {
    if (!data?.analysisId || data.status !== "COMPLETED" || ragLoading) return;
    setRagContextType(nextType);
    setRagTargetLabel(targetLabel || null);
    setRagLoading(true);
    setRagError(null);
    try {
      const resp = regenerate
        ? await readinessApi.generateStudentRagExplanation(data.analysisId, {
            explanation_type: nextType,
            target_id: targetId,
            regenerate: true,
          })
        : await readinessApi.getStudentRagExplanation(data.analysisId, {
            explanation_type: nextType,
            target_id: targetId,
          });
      setRagExplanation(resp);
    } catch (err) {
      setRagError(
        err instanceof Error
          ? err.message
          : "AI explanation is currently unavailable. Deterministic results above remain valid.",
      );
    } finally {
      setRagLoading(false);
    }
  };

  const { matchedList, missingList, unassessedList } = useMemo(() => {
    if (!data?.skills) {
      return { matchedList: [], missingList: [], unassessedList: [] };
    }
    const matched = data.skills.filter((s) => isMatchedSkillResult(s));
    const missing = data.skills.filter((s) => isMissingSkillResult(s));
    const unassessed = data.skills.filter((s) => isUnassessedSkillResult(s));
    return { matchedList: matched, missingList: missing, unassessedList: unassessed };
  }, [data]);

  const hasConfidenceImpact = useMemo(() => {
    if (!data || data.readinessScore === null) return false;
    const score = Math.round(data.readinessScore);
    if (score >= 100) return false;
    const hasPartialEvidence = data.skills?.some(
      (s) =>
        s.evidenceConfidence === undefined ||
        s.evidenceConfidence === null ||
        s.evidenceConfidence < 0.999,
    );
    return Boolean(hasPartialEvidence || (data.missingCount === 0 && score < 100));
  }, [data]);

  const handleDownload = async () => {
    if (isDownloading || !data?.analysisId) return;
    setIsDownloading(true);
    setDownloadError(null);
    try {
      await downloadCareerReadinessReport(data.analysisId, data.roleName, studentName);
    } catch (err) {
      setDownloadError(
        err instanceof Error ? err.message : "Failed to generate report. Please try again.",
      );
    } finally {
      setIsDownloading(false);
    }
  };

  const radius = 44;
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

  const isVacancy = data.profileType === "VACANCY";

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
        {/* Header */}
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[#e4dfd5] bg-[#faf8f4] px-5 py-4 sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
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
                  {data.careerLevel ? `— ${formatCareerLevel(data.careerLevel)}` : ""}
                </span>
                {data.analysisDate && (
                  <span>· {formatAnalysisDate(data.analysisDate)}</span>
                )}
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

        {/* Scrollable Body */}
        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-5 sm:p-6">
          {/* Readiness Overview */}
          <div className="grid grid-cols-1 items-stretch gap-4 md:grid-cols-[210px_1fr]">
            <div className={`${STUDENT_CARD} flex flex-col items-center justify-center p-5 text-center`}>
              <div className="relative flex size-28 items-center justify-center sm:size-32">
                <svg className="size-full -rotate-90" viewBox="0 0 110 110">
                  <circle cx="55" cy="55" r={radius} fill="none" stroke="#ebe9e3" strokeWidth="9" />
                  <circle
                    cx="55"
                    cy="55"
                    r={radius}
                    fill="none"
                    stroke="#5b3df5"
                    strokeWidth="9"
                    strokeDasharray={circumference}
                    strokeDashoffset={strokeDashoffset}
                    strokeLinecap="round"
                    className="transition-all duration-700 ease-out"
                  />
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className="font-display text-3xl font-semibold leading-none text-[#141413]">
                    {scoreDisplay}
                  </span>
                  <span className="mt-1 text-[10px] font-semibold uppercase tracking-wider text-[#5f5f5f]">
                    Skill Readiness
                  </span>
                </div>
              </div>

              <StudentBadge tone="purple" className="mt-3">
                {tierLabel}
              </StudentBadge>

              {data.baselineReadinessScore !== null && data.baselineReadinessScore !== undefined && (
                <span className="mt-2 text-[11px] font-medium text-[#5f5f5f]">
                  Baseline: {data.baselineReadinessScore}% (exact matches)
                </span>
              )}
            </div>

            <div className="flex flex-col gap-3">
              <div className="rounded-2xl border border-[#d8c7ff] bg-[#faf8ff] p-4">
                <div className="mb-1.5 flex items-center gap-2">
                  <Info className="size-4 shrink-0 text-[#5b3df5]" aria-hidden="true" />
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[#4a2fd0]">
                    Readiness Overview
                  </h3>
                </div>
                <p className="text-sm leading-relaxed text-[#141413]">{data.explanation}</p>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div className="flex items-center gap-2.5 rounded-2xl border border-[#b7e4c4] bg-[#f4fbf6] p-3">
                  <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-[#dcf5e3] text-[#14592f]">
                    <CheckCircle2 className="size-4" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <span className="block truncate text-[11px] font-medium text-[#5f5f5f]">
                      Matched
                    </span>
                    <span className="text-sm font-semibold text-[#141413]">
                      {data.matchedCount ?? matchedList.length} Skills
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-2.5 rounded-2xl border border-[#f2d48f] bg-[#fffbf0] p-3">
                  <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-[#ffefc7] text-[#6e4500]">
                    <AlertTriangle className="size-4" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <span className="block truncate text-[11px] font-medium text-[#5f5f5f]">
                      Skill Gaps
                    </span>
                    <span className="text-sm font-semibold text-[#141413]">
                      {data.missingCount} Missing
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-2.5 rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] p-3">
                  <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-[#efe8ff] text-[#4a2fd0]">
                    <Settings className="size-4" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <span className="block truncate text-[11px] font-medium text-[#5f5f5f]">
                      Assessed
                    </span>
                    <span className="text-sm font-semibold text-[#141413]">
                      {data.totalRequirements} Total
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Skill Analysis: Matched / Missing & Deficient / Learning Priorities */}
          <div className="grid grid-cols-1 items-stretch gap-3.5 md:grid-cols-3">
            {/* Matched Skills */}
            <div className={`${STUDENT_CARD} flex flex-col justify-between p-4`}>
              <div>
                <div className="mb-1 flex items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-[#141413]">
                    Matched Skills
                  </h4>
                  <StudentBadge tone="green">
                    {data.matchedCount ?? matchedList.length}
                  </StudentBadge>
                </div>
                <p className="mb-3 text-xs text-[#5f5f5f]">
                  Requirements covered by your profile:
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
                                    skill.id,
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
                          {(skill.userProficiency ||
                            skill.requiredProficiency ||
                            typeof skill.evidenceConfidence === "number") && (
                            <div className="mt-1 flex flex-wrap gap-x-2 pl-5 text-[11px] text-[#5f5f5f]">
                              {skill.userProficiency && <span>You: {skill.userProficiency}</span>}
                              {skill.requiredProficiency && (
                                <span>Req: {skill.requiredProficiency}</span>
                              )}
                              {typeof skill.evidenceConfidence === "number" && (
                                <span>Conf: {Math.round(skill.evidenceConfidence * 100)}%</span>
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
                    Missing &amp; Gap Skills
                  </h4>
                  <StudentBadge tone="amber">{data.missingCount}</StudentBadge>
                </div>
                <p className="mb-3 text-xs text-[#5f5f5f]">Skills requiring development:</p>

                <div className="flex flex-col gap-2">
                  {visibleMissing.length === 0 ? (
                    <span className="text-xs font-semibold text-[#14592f]">
                      All scored skills are covered.
                    </span>
                  ) : (
                    visibleMissing.map((skill) => {
                      const statusInfo = humanizeSkillStatus(skill.resultStatus);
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
                              {skill.requiredProficiency
                                ? `Target: ${skill.requiredProficiency}`
                                : "Required skill"}
                            </span>
                            {data.status === "COMPLETED" && (
                              <button
                                type="button"
                                onClick={() =>
                                  handleLoadRagExplanation(
                                    "SKILL",
                                    false,
                                    skill.id,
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

            {/* Priority to Improve */}
            <div className={`${STUDENT_CARD} flex flex-col justify-between p-4`}>
              <div>
                <div className="mb-1 flex items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-[#141413]">
                    Priority to Improve
                  </h4>
                  <StudentBadge tone="purple">
                    {data.prioritySkills.length > 0 ? "Top" : "None"}
                  </StudentBadge>
                </div>
                <p className="mb-3 text-xs text-[#5f5f5f]">
                  {data.prioritySkills.length > 0
                    ? "Highest-impact areas to focus on:"
                    : "Priority recommendations:"}
                </p>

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
                    visiblePriorities.map((item) => (
                      <div
                        key={item.skillId}
                        className="flex items-center justify-between gap-2 rounded-xl border border-[#efebe3] bg-[#faf8f4] p-2.5 text-xs"
                      >
                        <div className="flex min-w-0 items-center gap-2">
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
                          {item.requiredProficiency && (
                            <span className="text-[10px] font-medium uppercase text-[#5f5f5f]">
                              {item.requiredProficiency}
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
                    ))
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
            </div>
          </div>

          {/* Separate Non-Skill Dimensions: Education & Experience */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {/* Education Assessment */}
            <div className={`${STUDENT_CARD} p-4`}>
              <div className="mb-2.5 flex items-center justify-between gap-2">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-[#141413]">
                  Education Assessment
                </h4>
                <span className="text-[11px] font-medium text-[#5f5f5f]">
                  Evaluated separately
                </span>
              </div>
              {(data.educationResults?.length ?? 0) === 0 ? (
                <p className="text-xs text-[#5f5f5f]">
                  No education requirements specified for this target.
                </p>
              ) : (
                <div className="flex flex-col gap-2.5">
                  {data.educationResults?.map((edu) => {
                    const humanized = humanizeEducationOutcome(
                      edu.assessmentStatus,
                      edu.notes,
                    );
                    const reqLevelLabel =
                      edu.requiredQualificationLevel &&
                      !/^SLQF[_\s-]*\d+$/i.test(edu.requiredQualificationLevel.trim())
                        ? edu.requiredQualificationLevel
                        : "Target Qualification Requirement";
                    return (
                      <div
                        key={edu.id}
                        className="space-y-1.5 rounded-xl border border-[#efebe3] bg-[#faf8f4] p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-[#141413]">
                            {reqLevelLabel}
                          </span>
                          <div className="flex items-center gap-1.5">
                            <StudentBadge tone="grey">
                              {edu.isMandatory === true
                                ? "Mandatory"
                                : edu.isMandatory === false
                                  ? "Preferred"
                                  : "Unspecified"}
                            </StudentBadge>
                            <StudentBadge tone={humanized.tone}>
                              {humanized.label}
                            </StudentBadge>
                          </div>
                        </div>
                        {(edu.acceptedFields.length > 0 || edu.completionRequirement) && (
                          <p className="text-[11px] text-[#5f5f5f]">
                            {edu.acceptedFields.length > 0
                              ? `Accepted fields: ${edu.acceptedFields.join(", ")}`
                              : ""}
                            {edu.acceptedFields.length > 0 && edu.completionRequirement
                              ? " · "
                              : ""}
                            {edu.completionRequirement
                              ? `Required status: ${formatCompletionStatusLabel(edu.completionRequirement)}`
                              : ""}
                          </p>
                        )}
                        <p className="text-[11px] font-medium text-[#141413]">
                          Your qualification:{" "}
                          {formatStudentQualificationLabel(
                            edu.studentQualificationLevel,
                            edu.studentFieldOfStudy,
                            edu.studentCompletionStatus,
                          )}
                        </p>
                        <p className="text-[11px] leading-relaxed text-[#5f5f5f]">
                          {humanized.description}
                        </p>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Experience Assessment */}
            <div className={`${STUDENT_CARD} p-4`}>
              <div className="mb-2.5 flex items-center justify-between gap-2">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-[#141413]">
                  Experience Assessment
                </h4>
                <span className="text-[11px] font-medium text-[#5f5f5f]">
                  Evaluated separately
                </span>
              </div>
              {(data.experienceResults?.length ?? 0) === 0 ? (
                <p className="text-xs text-[#5f5f5f]">
                  No experience requirements specified for this target.
                </p>
              ) : (
                <div className="flex flex-col gap-2.5">
                  {data.experienceResults?.map((exp) => {
                    const humanized = humanizeExperienceOutcome(
                      exp.assessmentStatus,
                      exp.notes,
                    );
                    return (
                      <div
                        key={exp.id}
                        className="space-y-1.5 rounded-xl border border-[#efebe3] bg-[#faf8f4] p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-[#141413]">
                            {exp.requiredMonths !== null
                              ? `Min ${exp.requiredMonths} mo required`
                              : exp.minimumYears !== null
                                ? `Min ${exp.minimumYears} yr required`
                                : "Experience Requirement"}
                            {exp.qualifyingMonths !== null
                              ? ` · ${exp.qualifyingMonths} mo qualifying`
                              : ""}
                          </span>
                          <div className="flex items-center gap-1.5">
                            <StudentBadge tone="grey">
                              {exp.relevantExperienceRequired === true
                                ? "Relevant Role Required"
                                : exp.relevantExperienceRequired === false
                                  ? "General Experience"
                                  : "Relevance Unspecified"}
                            </StudentBadge>
                            <StudentBadge tone={humanized.tone}>
                              {humanized.label}
                            </StudentBadge>
                          </div>
                        </div>
                        {exp.evidence && exp.evidence.length > 0 && (
                          <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-[#5f5f5f]">
                            {exp.evidence.map((ev) => (
                              <li key={ev.id}>
                                <span className="font-medium text-[#141413]">
                                  {ev.position || ev.experienceType || "Experience record"}
                                </span>
                                {ev.isExcluded
                                  ? ` — Excluded (${ev.exclusionReason || "not counted"})`
                                  : ` — ${ev.countedMonths} mo counted`}
                              </li>
                            ))}
                          </ul>
                        )}
                        <p className="text-[11px] leading-relaxed text-[#5f5f5f]">
                          {humanized.description}
                        </p>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* Extended Industry Requirements (ROLE only, never included in score) */}
          {!isVacancy &&
            data.extendedRequirements &&
            data.extendedRequirements.length > 0 && (
              <div className="rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] p-4">
                <p className="text-xs font-semibold text-[#141413]">
                  Additional Industry Skills — Not Included in Readiness Score (
                  {data.extendedRequirements.length})
                </p>
                <p className="mt-0.5 text-xs text-[#5f5f5f]">
                  These lower-demand industry skills are shown for reference and do not affect your primary readiness score.
                </p>
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {data.extendedRequirements.map((ext, idx) => {
                    const label = ext.standardName || ext.skillId || "Extended Skill";
                    const targetId = ext.requirementId || ext.skillId;
                    return (
                      <button
                        key={targetId || idx}
                        type="button"
                        onClick={() => {
                          if (data.status === "COMPLETED" && targetId) {
                            handleLoadRagExplanation("EXTENDED_ROLE", false, targetId, label);
                          }
                        }}
                        className="cursor-pointer rounded-full border border-[#d9d3c6] bg-white px-2.5 py-0.5 text-xs font-medium text-[#46433c] transition-colors hover:border-[#5b3df5] hover:text-[#4a2fd0]"
                        title="Click for context on this additional industry skill"
                      >
                        {label}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

          {/* Self-Reported Questionnaire Provenance Notice */}
          {data.questionnaireSummary && (data.questionnaireSummary.responseCount || 0) > 0 && (
            <div className="rounded-2xl border border-[#f2d48f] bg-[#ffefc7]/40 px-4 py-3 text-xs font-medium text-[#6e4500]">
              Includes {data.questionnaireSummary.responseCount} self-reported practical-exposure questionnaire response(s). Self-reported answers are distinguished from independently verified evidence.
            </div>
          )}

          {/* Unassessed Requirements Notice */}
          {(data.unassessedCount > 0 || unassessedList.length > 0) && (
            <div className="rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] px-4 py-3 text-xs font-medium text-[#5f5f5f]">
              {data.unassessedCount || unassessedList.length} requirement(s) marked not assessed due to missing canonical skill mapping and excluded from readiness scoring rather than counted as skill gaps.
            </div>
          )}

          {/* Progressive Evidence-Grounded AI Explanation */}
          {data.status === "COMPLETED" && (
            <div className={`${STUDENT_CARD} space-y-3 p-4`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Sparkles className="size-4 text-[#5b3df5]" aria-hidden="true" />
                  <span className="text-xs font-semibold uppercase tracking-wider text-[#141413]">
                    Evidence-Grounded Explanation
                    {ragTargetLabel ? ` · ${ragTargetLabel}` : ""}
                  </span>
                  {ragExplanation && (
                    <StudentBadge tone={ragExplanation.is_fallback ? "grey" : "purple"}>
                      {ragExplanation.is_fallback ? "Deterministic Fallback" : "AI Grounded"}
                    </StudentBadge>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  {(
                    [
                      {
                        type: isVacancy ? ("VACANCY" as const) : ("OVERALL" as const),
                        label: isVacancy ? "Vacancy" : "Overall",
                      },
                      { type: "EDUCATION" as const, label: "Education" },
                      { type: "EXPERIENCE" as const, label: "Experience" },
                    ] as const
                  ).map((ctx) => (
                    <button
                      key={ctx.type}
                      type="button"
                      disabled={ragLoading}
                      onClick={() => handleLoadRagExplanation(ctx.type, false)}
                      className={`cursor-pointer rounded-full border px-3 py-1 text-xs font-semibold transition-colors disabled:opacity-50 ${
                        ragContextType === ctx.type && ragExplanation
                          ? "border-[#5b3df5] bg-[#efe8ff] text-[#4a2fd0]"
                          : "border-[#d9d3c6] bg-white text-[#5f5f5f] hover:bg-[#faf8f4] hover:text-[#141413]"
                      }`}
                    >
                      {ctx.label}
                    </button>
                  ))}
                </div>
              </div>

              {!ragExplanation && !ragLoading && !ragError && (
                <p className="text-xs text-[#5f5f5f]">
                  Select Overall{isVacancy ? "/Vacancy" : ""}, Education, Experience, or click{" "}
                  <span className="font-semibold text-[#4a2fd0]">Explain</span> on any skill above to view an evidence-grounded explanation from this saved snapshot.
                </p>
              )}

              {ragLoading && (
                <div className="flex items-center gap-2 text-xs font-medium text-[#5f5f5f]">
                  <Loader2 className="size-3.5 animate-spin text-[#5b3df5]" aria-hidden="true" />
                  <span>Retrieving snapshot evidence and generating explanation...</span>
                </div>
              )}

              {ragError && (
                <div className="rounded-xl border border-[#eabebe] bg-[#fdf2f2] p-3 text-xs font-medium text-[#842a2a]">
                  {ragError}
                </div>
              )}

              {ragExplanation && !ragLoading && (
                <div className="space-y-2.5 text-xs">
                  <p className="font-semibold text-[#141413]">{ragExplanation.summary}</p>
                  <p className="leading-relaxed text-[#46433c]">{ragExplanation.explanation}</p>
                  {ragExplanation.supporting_evidence.length > 0 && (
                    <div className="space-y-1 rounded-xl border border-[#e4dfd5] bg-[#faf8f4] p-3">
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-[#5f5f5f]">
                        Retrieved Evidence &amp; Provenance
                      </p>
                      <ul className="space-y-1 text-xs text-[#46433c]">
                        {ragExplanation.supporting_evidence.slice(0, 4).map((ev, i) => (
                          <li key={`${ev.source_id}-${i}`}>
                            • <span className="font-semibold">[{ev.provenance}]</span> {ev.fact}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {ragExplanation.practical_next_steps.length > 0 && (
                    <div className="space-y-1 rounded-xl border border-[#d8c7ff] bg-[#faf8ff] p-3">
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-[#4a2fd0]">
                        Suggested Next Steps (AI Recommendations)
                      </p>
                      <ul className="space-y-1 text-xs text-[#46433c]">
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

          {downloadError && (
            <div className="rounded-xl border border-[#eabebe] bg-[#fdf2f2] p-3 text-xs font-medium text-[#842a2a]">
              {downloadError}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex shrink-0 items-center justify-between gap-3 border-t border-[#e4dfd5] bg-[#faf8f4] px-5 py-3.5 sm:px-6">
          <button
            type="button"
            disabled={isDownloading || data.status !== "COMPLETED"}
            onClick={handleDownload}
            className={STUDENT_PRIMARY_BUTTON}
            title={
              data.status === "COMPLETED"
                ? "Download printable two-page Career Readiness Report"
                : "Report download is only available for completed analyses"
            }
          >
            {isDownloading ? (
              <>
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                <span>Generating Report...</span>
              </>
            ) : (
              <>
                <Download className="size-4" aria-hidden="true" />
                <span>Download Report</span>
              </>
            )}
          </button>

          <button type="button" onClick={onClose} className={STUDENT_SECONDARY_BUTTON}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
