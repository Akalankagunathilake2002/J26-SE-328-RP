"use client";

import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, BarChart3, Briefcase, CheckCircle2, Download, Info, Loader2, MinusCircle, Settings, X } from "lucide-react";

import {
  formatAnalysisDate,
  formatReadinessPercentage,
  isMatchedSkillResult,
  isMissingSkillResult,
  isUnassessedSkillResult,
  type DetailedAnalysisResult,
} from "./types";
import { downloadCareerReadinessReport } from "@/lib/reportGenerator";
import { readinessApi, type RagExplanationResponse } from "@/lib/readinessApi";

const emptySubscribe = () => () => { };

interface CareerReadinessResultModalProps {
  isOpen: boolean;
  onClose: () => void;
  data: DetailedAnalysisResult | null;
  studentName?: string;
}

// Modal presenting qualitative readiness breakdown, circular score, and learning priorities
export function CareerReadinessResultModal({
  isOpen,
  onClose,
  data,
  studentName,
}: CareerReadinessResultModalProps) {
  const isClient = useSyncExternalStore(emptySubscribe, () => true, () => false);

  // Close modal when Escape key is pressed and lock body scroll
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
    document.body
  );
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
  const [ragContextType, setRagContextType] = useState<"OVERALL" | "EDUCATION" | "EXPERIENCE">(
    "OVERALL",
  );

  const currentKey = `${data.analysisId}-${data.roleName}`;
  if (currentKey !== activeDataKey) {
    setActiveDataKey(currentKey);
    setShowAllMatched(false);
    setShowAllMissing(false);
    setShowAllPriorities(false);
    setDownloadError(null);
    setRagExplanation(null);
    setRagError(null);
  }

  const handleLoadRagExplanation = async (
    nextType: "OVERALL" | "EDUCATION" | "EXPERIENCE" = ragContextType,
    regenerate = false,
  ) => {
    if (!data?.analysisId || data.status !== "COMPLETED" || ragLoading) return;
    setRagContextType(nextType);
    setRagLoading(true);
    setRagError(null);
    try {
      const resp = regenerate
        ? await readinessApi.generateStudentRagExplanation(data.analysisId, {
            explanation_type: nextType,
            regenerate: true,
          })
        : await readinessApi.getStudentRagExplanation(data.analysisId, {
            explanation_type: nextType,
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

  // Filter skills into matched, missing, and unassessed lists without collapsing unassessed into missing
  const { matchedList, missingList, unassessedList } = useMemo(() => {
    if (!data?.skills) {
      return { matchedList: [], missingList: [], unassessedList: [] };
    }
    const matched = data.skills.filter((s) => isMatchedSkillResult(s));
    const missing = data.skills.filter((s) => isMissingSkillResult(s));
    const unassessed = data.skills.filter((s) => isUnassessedSkillResult(s));
    return { matchedList: matched, missingList: missing, unassessedList: unassessed };
  }, [data]);

  // Determine if evidence confidence affects readiness below 100%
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

  // Triggers two-page print-ready report download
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

  // Circular donut score dimensions and calculations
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

  // Determine qualitative tier label and star badge
  const tierBadge = data.tier
    ? data.tier.startsWith("★")
      ? data.tier
      : `★ ${data.tier.toUpperCase()}`
    : "★ MODERATE";

  // Display first 4 items by default
  const visibleMatched = showAllMatched ? matchedList : matchedList.slice(0, 4);
  const visibleMissing = showAllMissing ? missingList : missingList.slice(0, 4);
  const visiblePriorities = showAllPriorities ? data.prioritySkills : data.prioritySkills.slice(0, 4);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="career-readiness-result-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-4 md:p-6 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200"
      onClick={onClose}
    >
      {/* Modal Dialog Window */}
      <div
        className="relative w-full max-w-4xl max-h-[90vh] bg-page border-2 sm:border-[2.5px] border-ink rounded-3xl shadow-[8px_8px_0px_#000] overflow-hidden flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Lavender Neobrutalist Header Bar */}
        <div className="bg-[#edddfc] border-b-2 sm:border-b-[2.5px] border-ink px-4 sm:px-6 py-2.5 sm:py-3 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5 sm:gap-3">
            <span className="size-8 sm:size-9 rounded-xl bg-[#67e8f9] border-2 border-ink flex items-center justify-center shadow-[2px_2px_0px_#000] shrink-0">
              <BarChart3 className="size-4.5 sm:size-5 text-ink stroke-[2.5]" />
            </span>
            <div className="flex flex-col">
              <h2
                id="career-readiness-result-title"
                className="font-black text-sm sm:text-base tracking-wide text-ink uppercase leading-tight"
              >
                Career Readiness Result
              </h2>
              <div className="flex items-center gap-1.5 flex-wrap text-[11px] sm:text-xs text-ink/75 font-semibold mt-0.5">
                <Briefcase className="size-3 shrink-0 text-ink/70" />
                <span>
                  {data.roleName} {data.careerLevel ? `— ${data.careerLevel}` : ""}
                </span>
                {data.profileType && (
                  <span className="px-1.5 py-0.5 rounded border border-ink bg-white text-[9px] font-black uppercase text-ink">
                    {data.profileType === "VACANCY" ? "Job Ad" : "Career Role"}
                  </span>
                )}
                {data.analysisDate && (
                  <span className="text-[10px] text-ink/60 font-bold">
                    · {formatAnalysisDate(data.analysisDate)}
                  </span>
                )}
              </div>
            </div>
          </div>

          {/* Close Icon Button */}
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="size-8 sm:size-9 rounded-xl bg-white hover:bg-red-100 text-ink border-2 border-ink flex items-center justify-center shadow-[2px_2px_0px_#000] transition-all hover:translate-x-[1px] hover:translate-y-[1px] hover:shadow-[1px_1px_0px_#000] active:translate-x-[2px] active:translate-y-[2px] active:shadow-none cursor-pointer shrink-0"
          >
            <X className="size-4 sm:size-4.5 text-ink stroke-[2.5]" />
          </button>
        </div>

        {/* Scrollable Modal Content */}
        <div className="p-3.5 sm:p-5 flex-1 min-h-0 overflow-y-auto flex flex-col gap-3 sm:gap-4">
          {/* Top Section: Score Donut Card + Why This Score & Stats */}
          <div className="grid grid-cols-1 md:grid-cols-[200px_1fr] gap-3 sm:gap-4 items-stretch">
            {/* Donut Score Card */}
            <div className="bg-white border-2 border-ink rounded-2xl p-4 shadow-[3px_3px_0px_#000] flex flex-col items-center justify-center text-center">
              {/* Circular SVG Donut Gauge */}
              <div className="relative size-28 sm:size-32 flex items-center justify-center">
                <svg className="size-full -rotate-90" viewBox="0 0 110 110">
                  <circle cx="55" cy="55" r={radius} fill="none" stroke="#e2e8f0" strokeWidth="9" />
                  <circle
                    cx="55"
                    cy="55"
                    r={radius}
                    fill="none"
                    stroke="#006ee9"
                    strokeWidth="9"
                    strokeDasharray={circumference}
                    strokeDashoffset={strokeDashoffset}
                    strokeLinecap="round"
                    className="transition-all duration-700 ease-out"
                  />
                </svg>
                {/* Center Score Label */}
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className="font-black text-2xl sm:text-3xl text-ink leading-none">
                    {scoreDisplay}
                  </span>
                  <span className="text-[9px] sm:text-[10px] font-extrabold tracking-widest text-muted uppercase mt-0.5 text-center leading-tight">
                    Skill Readiness
                  </span>
                </div>
              </div>

              {/* Qualitative Status Badge */}
              <span className="bg-lime border-2 border-ink rounded-full px-3 py-0.5 text-[10px] sm:text-[11px] font-black text-ink shadow-[1px_1px_0px_#000] mt-2">
                {tierBadge}
              </span>

              {/* Baseline Readiness Score Indicator */}
              {data.baselineReadinessScore !== null && data.baselineReadinessScore !== undefined && (
                <span className="text-[10px] sm:text-[11px] font-bold text-muted mt-1.5">
                  Baseline: {data.baselineReadinessScore}% (exact matches)
                </span>
              )}
            </div>

            {/* Why This Score Card & 3 Summary Badges */}
            <div className="flex flex-col gap-3">
              {/* Why This Score Card */}
              <div className="bg-[#dbeafe] border-2 border-ink rounded-2xl p-3.5 shadow-[3px_3px_0px_#000]">
                <div className="flex items-center gap-1.5 mb-1.5">
                  <span className="size-4.5 rounded-full bg-[#3b82f6] border border-ink text-white flex items-center justify-center shrink-0">
                    <Info className="size-2.5 stroke-[3]" />
                  </span>
                  <h3 className="font-black text-[11px] sm:text-xs text-ink tracking-wider uppercase">
                    Why this score?
                  </h3>
                </div>
                <p className="text-xs sm:text-[13px] text-ink/85 font-medium leading-relaxed">
                  {data.explanation}
                </p>
              </div>

              {/* 3 Summary Badges */}
              <div className="grid grid-cols-3 gap-2.5">
                {/* Matched Summary */}
                <div className="bg-[#d9f99d] border-2 border-ink rounded-xl p-2.5 shadow-[2px_2px_0px_#000] flex items-center gap-2 sm:gap-2.5">
                  <span className="size-7 sm:size-7.5 rounded-lg bg-white border-2 border-ink flex items-center justify-center shrink-0 shadow-[1px_1px_0px_#000]">
                    <CheckCircle2 className="size-3.5 sm:size-4 text-ink" />
                  </span>
                  <div className="flex flex-col min-w-0">
                    <span className="text-[9px] sm:text-[10px] font-extrabold uppercase tracking-wider text-ink/70 truncate">
                      Matched Skills
                    </span>
                    <span className="text-xs sm:text-sm font-black text-ink leading-tight truncate">
                      {data.matchedCount ?? matchedList.length} Skills
                    </span>
                  </div>
                </div>

                {/* Missing Summary */}
                <div className="bg-[#fef08a] border-2 border-ink rounded-xl p-2.5 shadow-[2px_2px_0px_#000] flex items-center gap-2 sm:gap-2.5">
                  <span className="size-7 sm:size-7.5 rounded-lg bg-white border-2 border-ink flex items-center justify-center shrink-0 shadow-[1px_1px_0px_#000]">
                    <AlertTriangle className="size-3.5 sm:size-4 text-ink" />
                  </span>
                  <div className="flex flex-col min-w-0">
                    <span className="text-[9px] sm:text-[10px] font-extrabold uppercase tracking-wider text-ink/70 truncate">
                      Skill Gaps
                    </span>
                    <span className="text-xs sm:text-sm font-black text-ink leading-tight truncate">
                      {data.missingCount} Missing
                    </span>
                  </div>
                </div>

                {/* Analyzed Total Summary */}
                <div className="bg-[#f5d0fe] border-2 border-ink rounded-xl p-2.5 shadow-[2px_2px_0px_#000] flex items-center gap-2.5">
                  <span className="size-7 sm:size-7.5 rounded-lg bg-white border-2 border-ink flex items-center justify-center shrink-0 shadow-[1px_1px_0px_#000]">
                    <Settings className="size-3.5 sm:size-4 text-ink" />
                  </span>
                  <div className="flex flex-col min-w-0">
                    <span className="text-[9px] sm:text-[10px] font-extrabold uppercase tracking-wider text-ink/70 truncate">
                      Assessed
                    </span>
                    <span className="text-xs sm:text-sm font-black text-ink leading-tight truncate">
                      {data.totalRequirements} Total
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Bottom Section: 3 Skill Detail Columns */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-stretch">
            {/* Column 1: Matched Skills */}
            <div className="bg-white border-2 border-ink rounded-2xl p-3.5 shadow-[3px_3px_0px_#000] flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-1.5 mb-1">
                  <div className="flex items-center gap-1.5">
                    <span className="size-2 rounded-full bg-emerald-500 border border-ink" />
                    <h4 className="font-black text-[11px] sm:text-xs tracking-wide text-ink uppercase">
                      Matched Skills
                    </h4>
                  </div>
                  <span className="bg-[#d9f99d] border-2 border-ink rounded px-1.5 py-0.5 text-[10px] font-black text-ink shadow-[1px_1px_0px_#000]">
                    {data.matchedCount ?? matchedList.length}
                  </span>
                </div>
                <p className="text-[10px] sm:text-[11px] text-muted font-medium mb-2.5">
                  Requirements matched in your profile:
                </p>

                {/* Skill List */}
                <div className="flex flex-col gap-1.5">
                  {visibleMatched.length === 0 ? (
                    <span className="text-xs text-muted">No matched skills recorded.</span>
                  ) : (
                    visibleMatched.map((skill) => {
                      const hasRelatedSource =
                        skill.matchedSkillName &&
                        skill.matchedSkillName.toLowerCase() !== skill.requiredSkillName.toLowerCase();
                      const provenanceLabel = hasRelatedSource
                        ? `${skill.matchedViaAlias ? "alias" : skill.relationshipType?.toLowerCase() || "related"}: ${skill.matchedSkillName}`
                        : null;
                      return (
                        <div
                          key={skill.id}
                          className="flex flex-col gap-0.5 text-xs font-bold text-ink"
                          title={
                            provenanceLabel
                              ? `${skill.requiredSkillName} (${provenanceLabel})`
                              : skill.requiredSkillName
                          }
                        >
                          <div className="flex items-center justify-between gap-1.5">
                            <div className="flex items-center gap-1.5 min-w-0">
                              <CheckCircle2 className="size-3.5 text-emerald-600 fill-emerald-100 shrink-0" />
                              <span className="truncate">{skill.requiredSkillName}</span>
                            </div>
                            {hasRelatedSource && (
                              <span className="text-[10px] font-semibold text-muted shrink-0 truncate max-w-[95px]">
                                via {skill.matchedSkillName}
                              </span>
                            )}
                          </div>
                          {(skill.userProficiency ||
                            skill.requiredProficiency ||
                            typeof skill.evidenceConfidence === "number") && (
                            <div className="pl-5 text-[10px] font-medium text-muted flex flex-wrap gap-x-2">
                              {skill.userProficiency && <span>You: {skill.userProficiency}</span>}
                              {skill.requiredProficiency && <span>Req: {skill.requiredProficiency}</span>}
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

              {/* Show more / Show less toggle */}
              {matchedList.length > 4 && (
                <button
                  type="button"
                  onClick={() => setShowAllMatched((prev) => !prev)}
                  className="text-[11px] text-muted hover:text-ink font-bold cursor-pointer mt-2.5 text-left transition-colors"
                >
                  {showAllMatched ? "Show less" : "Show more"}
                </button>
              )}
            </div>

            {/* Column 2: Missing Skills */}
            <div className="bg-white border-2 border-ink rounded-2xl p-3.5 shadow-[3px_3px_0px_#000] flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-1.5 mb-1">
                  <div className="flex items-center gap-1.5">
                    <span className="size-2 rounded-full bg-amber-400 border border-ink" />
                    <h4 className="font-black text-[11px] sm:text-xs tracking-wide text-ink uppercase">
                      Missing Skills
                    </h4>
                  </div>
                  <span className="bg-[#fef08a] border-2 border-ink rounded px-1.5 py-0.5 text-[10px] font-black text-ink shadow-[1px_1px_0px_#000]">
                    {data.missingCount}
                  </span>
                </div>
                <p className="text-[10px] sm:text-[11px] text-muted font-medium mb-2.5">
                  Skills requiring improvement:
                </p>

                {/* Missing Skill List */}
                <div className="flex flex-col gap-1.5">
                  {visibleMissing.length === 0 ? (
                    <span className="text-xs text-emerald-700 font-bold">All required skills are covered!</span>
                  ) : (
                    visibleMissing.map((skill) => (
                      <div
                        key={skill.id}
                        className="flex items-center justify-between gap-1.5 text-xs font-bold text-ink"
                      >
                        <div className="flex items-center gap-1.5 min-w-0">
                          <MinusCircle className="size-3.5 text-amber-500 fill-amber-100 shrink-0" />
                          <span className="truncate" title={skill.requiredSkillName}>
                            {skill.requiredSkillName}
                          </span>
                        </div>
                        {skill.requiredProficiency && (
                          <span className="text-[10px] font-semibold text-muted shrink-0">
                            Req: {skill.requiredProficiency}
                          </span>
                        )}
                      </div>
                    ))
                  )}
                </div>
              </div>

              {/* Show more / Show less toggle */}
              {missingList.length > 4 && (
                <button
                  type="button"
                  onClick={() => setShowAllMissing((prev) => !prev)}
                  className="text-[11px] text-muted hover:text-ink font-bold cursor-pointer mt-2.5 text-left transition-colors"
                >
                  {showAllMissing ? "Show less" : "Show more"}
                </button>
              )}
            </div>

            {/* Column 3: Priority To Improve */}
            <div className="bg-white border-2 border-ink rounded-2xl p-3.5 shadow-[3px_3px_0px_#000] flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-1.5 mb-1">
                  <div className="flex items-center gap-1.5">
                    <span className="size-2 rounded-full bg-purple-400 border border-ink" />
                    <h4 className="font-black text-[11px] sm:text-xs tracking-wide text-ink uppercase">
                      Priority to Improve
                    </h4>
                  </div>
                  <span className="bg-[#edddfc] border-2 border-ink rounded px-1.5 py-0.5 text-[10px] font-black text-ink shadow-[1px_1px_0px_#000]">
                    {data.prioritySkills.length > 0 ? "TOP" : "NONE"}
                  </span>
                </div>
                <p className="text-[10px] sm:text-[11px] text-muted font-medium mb-2.5">
                  {data.prioritySkills.length > 0 ? "Focus on these to boost score:" : "Priority recommendations:"}
                </p>

                {/* Ranked Priority List or Empty State */}
                <div className="flex flex-col gap-1.5">
                  {visiblePriorities.length === 0 ? (
                    <div className="p-2.5 rounded-xl bg-purple-50 border border-purple-200 text-xs text-purple-900 flex flex-col gap-1">
                      <div className="font-extrabold text-[11px] text-purple-900 flex items-center gap-1.5">
                        <Info className="size-3.5 text-purple-700 shrink-0" />
                        <span>No Priority Skills Identified</span>
                      </div>
                      <p className="text-[10.5px] text-purple-800/90 leading-relaxed font-normal">
                        {roundedScore !== null && roundedScore < 100 && hasConfidenceImpact
                          ? "No explicit priority skills were identified. Readiness is influenced by evidence confidence across your skills—strengthening verification through coursework, projects, or assessments will help increase your score."
                          : "No explicit priority skills were identified for this role."}
                      </p>
                    </div>
                  ) : (
                    visiblePriorities.map((item) => (
                      <div
                        key={item.skillId}
                        className="flex items-center justify-between gap-2 text-xs font-bold text-ink"
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="size-5 rounded bg-[#f5d0fe] border-2 border-ink text-[10px] font-black text-ink flex items-center justify-center shadow-[1px_1px_0px_#000] shrink-0">
                            {item.priorityRank}
                          </span>
                          <span className="truncate" title={item.skillName}>{item.skillName}</span>
                        </div>
                        {item.requiredProficiency && (
                          <span className="text-[10px] font-bold uppercase text-muted shrink-0">
                            {item.requiredProficiency}
                          </span>
                        )}
                      </div>
                    ))
                  )}
                </div>
              </div>

              {/* Show more / Show less toggle */}
              {data.prioritySkills.length > 4 && (
                <button
                  type="button"
                  onClick={() => setShowAllPriorities((prev) => !prev)}
                  className="text-[11px] text-muted hover:text-ink font-bold cursor-pointer mt-2.5 text-left transition-colors"
                >
                  {showAllPriorities ? "Show less" : "Show more"}
                </button>
              )}
            </div>
          </div>

          {/* Separate Non-Skill Dimensions: Education & Experience (excluded from Skill Readiness %) */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 sm:gap-4">
            <div className="bg-white border-2 border-ink rounded-2xl p-3.5 shadow-[3px_3px_0px_#000]">
              <h4 className="font-black text-[11px] sm:text-xs tracking-wide text-ink uppercase mb-2">
                Education Comparison (Separate)
              </h4>
              {(data.educationResults?.length ?? 0) === 0 ? (
                <p className="text-xs font-medium text-muted">
                  No education requirements specified for this target.
                </p>
              ) : (
                <div className="flex flex-col gap-2">
                  {data.educationResults?.map((edu) => (
                    <div
                      key={edu.id}
                      className="rounded-xl border border-ink/20 bg-slate-50 p-2.5 text-xs text-ink space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2 font-bold flex-wrap">
                        <span>{edu.requiredQualificationLevel || "Education Requirement"}</span>
                        <div className="flex items-center gap-1.5">
                          <span className="rounded border border-ink/30 px-1.5 py-0.5 text-[10px] bg-white text-ink/80">
                            {edu.isMandatory === true
                              ? "Mandatory"
                              : edu.isMandatory === false
                                ? "Preferred"
                                : "Mandatory: Unspecified"}
                          </span>
                          <span className="rounded border border-ink px-1.5 py-0.5 text-[10px] bg-white">
                            {edu.assessmentStatus}
                          </span>
                        </div>
                      </div>
                      {(edu.acceptedFields.length > 0 || edu.completionRequirement) && (
                        <p className="text-[11px] text-ink/80">
                          {edu.acceptedFields.length > 0
                            ? `Fields: ${edu.acceptedFields.join(", ")}`
                            : ""}
                          {edu.acceptedFields.length > 0 && edu.completionRequirement ? " · " : ""}
                          {edu.completionRequirement
                            ? `Required status: ${edu.completionRequirement}`
                            : ""}
                        </p>
                      )}
                      <p className="text-[11px] font-semibold text-ink/90">
                        Student qualification:{" "}
                        {edu.studentQualificationLevel ||
                        edu.studentFieldOfStudy ||
                        edu.studentCompletionStatus
                          ? [
                              edu.studentQualificationLevel,
                              edu.studentFieldOfStudy,
                              edu.studentCompletionStatus,
                            ]
                              .filter(Boolean)
                              .join(" · ")
                          : "No matching student qualification recorded"}
                      </p>
                      {edu.notes && (
                        <p className="text-[11px] text-muted leading-snug">{edu.notes}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-white border-2 border-ink rounded-2xl p-3.5 shadow-[3px_3px_0px_#000]">
              <h4 className="font-black text-[11px] sm:text-xs tracking-wide text-ink uppercase mb-2">
                Experience Comparison (Separate)
              </h4>
              {(data.experienceResults?.length ?? 0) === 0 ? (
                <p className="text-xs font-medium text-muted">
                  No experience requirements specified for this target.
                </p>
              ) : (
                <div className="flex flex-col gap-2">
                  {data.experienceResults?.map((exp) => (
                    <div
                      key={exp.id}
                      className="rounded-xl border border-ink/20 bg-slate-50 p-2.5 text-xs text-ink space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2 font-bold flex-wrap">
                        <span>
                          {exp.requiredMonths !== null
                            ? `Min ${exp.requiredMonths} mo required`
                            : exp.minimumYears !== null
                              ? `Min ${exp.minimumYears} yr required`
                              : "Experience Requirement"}
                          {exp.qualifyingMonths !== null
                            ? ` • ${exp.qualifyingMonths} mo qualifying`
                            : ""}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <span className="rounded border border-ink/30 px-1.5 py-0.5 text-[10px] bg-white text-ink/80">
                            {exp.relevantExperienceRequired === true
                              ? "Relevant Role Required"
                              : exp.relevantExperienceRequired === false
                                ? "General Experience"
                                : "Relevance: Unspecified"}
                          </span>
                          <span className="rounded border border-ink px-1.5 py-0.5 text-[10px] bg-white">
                            {exp.assessmentStatus}
                          </span>
                        </div>
                      </div>
                      {exp.evidence && exp.evidence.length > 0 && (
                        <ul className="space-y-0.5 pl-3 list-disc text-[11px] text-ink/85">
                          {exp.evidence.map((ev) => (
                            <li key={ev.id}>
                              <span className="font-semibold">
                                {ev.position || ev.experienceType || "Experience record"}
                              </span>
                              {ev.isExcluded
                                ? ` — Excluded (${ev.exclusionReason || "not counted"})`
                                : ` — ${ev.countedMonths} mo counted`}
                            </li>
                          ))}
                        </ul>
                      )}
                      {exp.notes && (
                        <p className="text-[11px] text-muted leading-snug">{exp.notes}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Extended Industry Requirements (ROLE supplementary, not scored) */}
          {data.profileType !== "VACANCY" &&
            data.extendedRequirements &&
            data.extendedRequirements.length > 0 && (
              <div className="p-3 bg-cream/60 border border-ink/40 rounded-xl space-y-1.5">
                <p className="text-xs font-extrabold text-ink">
                  Additional Industry Skills ({data.extendedRequirements.length} Extended — Not Scored)
                </p>
                <p className="text-[11px] font-medium text-muted">
                  These lower-demand industry skills are shown for reference and do not dilute your primary readiness score.
                </p>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {data.extendedRequirements.map((ext, idx) => (
                    <span
                      key={ext.requirementId || ext.skillId || idx}
                      className="text-[11px] font-semibold px-2 py-0.5 rounded-md border border-ink/30 bg-white text-ink/80"
                    >
                      {ext.standardName || ext.skillId || "Extended Skill"}
                    </span>
                  ))}
                </div>
              </div>
            )}

          {/* Self-Reported Questionnaire Provenance Notice */}
          {data.questionnaireSummary && (data.questionnaireSummary.responseCount || 0) > 0 && (
            <div className="p-2.5 bg-[#fffbeb] border border-ink/30 rounded-xl text-[11px] font-semibold text-ink/85">
              Includes {data.questionnaireSummary.responseCount} self-reported practical-exposure questionnaire response(s). Self-reported answers are not independently verified assessments.
            </div>
          )}

          {/* Unassessed Requirements Notice (excluded from scoring, not treated as missing) */}
          {(data.unassessedCount > 0 || unassessedList.length > 0) && (
            <div className="p-2.5 bg-slate-50 border border-ink/30 rounded-xl text-[11px] font-semibold text-ink/80">
              {data.unassessedCount || unassessedList.length} requirement(s) marked unassessed (missing canonical skill mapping) and excluded from readiness scoring rather than counted as skill gaps.
            </div>
          )}

          {/* Progressive Evidence-Grounded AI Explanation (non-blocking) */}
          {data.status === "COMPLETED" && (
            <div className="p-3.5 bg-white border-2 border-ink rounded-xl space-y-2.5 shadow-[2px_2px_0px_#000]">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-black text-ink">
                    Evidence-Grounded Explanation
                  </span>
                  {ragExplanation && (
                    <span
                      className={`text-[10px] font-black uppercase px-2 py-0.5 rounded-full border border-ink ${
                        ragExplanation.is_fallback ? "bg-sand" : "bg-lime"
                      }`}
                    >
                      {ragExplanation.is_fallback ? "Deterministic Fallback" : "AI Grounded"}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-1.5">
                  {(["OVERALL", "EDUCATION", "EXPERIENCE"] as const).map((ctx) => (
                    <button
                      key={ctx}
                      type="button"
                      disabled={ragLoading}
                      onClick={() => handleLoadRagExplanation(ctx, false)}
                      className={`text-[10px] font-extrabold px-2 py-1 rounded-md border border-ink cursor-pointer disabled:opacity-50 ${
                        ragContextType === ctx && ragExplanation
                          ? "bg-sun text-ink"
                          : "bg-cream hover:bg-sand text-ink"
                      }`}
                    >
                      {ctx === "OVERALL" ? "Overall" : ctx === "EDUCATION" ? "Education" : "Experience"}
                    </button>
                  ))}
                </div>
              </div>

              {ragLoading && (
                <div className="flex items-center gap-2 text-xs font-semibold text-muted">
                  <Loader2 className="size-3.5 animate-spin text-ink" />
                  <span>Retrieving snapshot evidence and generating explanation...</span>
                </div>
              )}

              {ragError && (
                <div className="p-2 bg-red-50 border border-red-200 rounded-lg text-[11px] font-semibold text-red-700">
                  {ragError}
                </div>
              )}

              {ragExplanation && !ragLoading && (
                <div className="space-y-2 text-xs">
                  <p className="font-bold text-ink">{ragExplanation.summary}</p>
                  <p className="text-ink/85 leading-relaxed">{ragExplanation.explanation}</p>
                  {ragExplanation.supporting_evidence.length > 0 && (
                    <div className="bg-cream/60 border border-ink/30 rounded-lg p-2 space-y-1">
                      <p className="text-[10px] font-black uppercase text-ink/70">
                        Retrieved Evidence &amp; Provenance
                      </p>
                      <ul className="space-y-0.5 text-[11px] text-ink/85">
                        {ragExplanation.supporting_evidence.slice(0, 4).map((ev, i) => (
                          <li key={`${ev.source_id}-${i}`}>
                            • <span className="font-bold">[{ev.provenance}]</span> {ev.fact}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {ragExplanation.practical_next_steps.length > 0 && (
                    <div className="bg-[#f0f9ff] border border-ink/30 rounded-lg p-2 space-y-1">
                      <p className="text-[10px] font-black uppercase text-blue-900">
                        Suggested Next Steps (AI Recommendations)
                      </p>
                      <ul className="space-y-0.5 text-[11px] text-ink/85">
                        {ragExplanation.practical_next_steps.map((step, i) => (
                          <li key={i}>• {step}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {ragExplanation.evidence_limitations.length > 0 && (
                    <p className="text-[11px] text-muted">
                      Limitations: {ragExplanation.evidence_limitations.join(" ")}
                    </p>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Download Error Alert if any */}
          {downloadError && (
            <div className="p-2.5 bg-red-50 border border-red-200 rounded-xl text-xs font-bold text-red-700">
              {downloadError}
            </div>
          )}
        </div>

        {/* Modal Footer Action Buttons (pinned at bottom, non-overlapping) */}
        <div className="border-t-2 sm:border-t-[2.5px] border-ink bg-white/90 backdrop-blur-xs px-4 sm:px-6 py-2.5 sm:py-3 flex items-center justify-between gap-3 shrink-0">
          {/* Active Download Report Action */}
          <button
            type="button"
            disabled={isDownloading || data.status !== "COMPLETED"}
            onClick={handleDownload}
            className="bg-lime hover:bg-[#bef264] text-ink border-2 border-ink rounded-xl px-4 py-2 shadow-[2px_2px_0px_#000] font-black text-xs flex items-center gap-1.5 hover:-translate-y-0.5 active:translate-y-0 transition-all cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed select-none"
            title={
              data.status === "COMPLETED"
                ? "Download printable two-page Career Readiness Report"
                : "Report download is only available for completed analyses"
            }
          >
            {isDownloading ? (
              <>
                <Loader2 className="size-3.5 animate-spin text-ink" />
                <span>GENERATING REPORT...</span>
              </>
            ) : (
              <>
                <Download className="size-3.5 text-ink" />
                <span>DOWNLOAD REPORT</span>
              </>
            )}
          </button>

          {/* Close Button */}
          <button
            type="button"
            onClick={onClose}
            className="bg-white hover:bg-gray-100 text-ink border-2 border-ink rounded-xl px-4 py-2 shadow-[2px_2px_0px_#000] font-bold text-xs hover:-translate-y-0.5 active:translate-y-0 transition-all cursor-pointer"
          >
            CLOSE
          </button>
        </div>
      </div>
    </div>
  );
}

