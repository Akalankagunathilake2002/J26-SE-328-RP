"use client";

import { useEffect, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  Briefcase,
  Clock,
  FileText,
  History,
  Info,
  Loader2,
  SlidersHorizontal,
  X,
} from "lucide-react";

import Link from "next/link";
import {
  formatAnalysisReference,
  type AnalysisDetailResponse,
  type AnalysisHistoryItem,
  type AnalysisReportResponse,
  type CandidateDiscoveryRun,
  type ScoringConfigSnapshotItem,
} from "@/lib/readinessApi";
import {
  fetchAdminAnalysisById,
  fetchAdminAnalysisReport,
  fetchAdminCandidateDiscoveryRuns,
  fetchAdminReadinessConfigSnapshot,
  formatReadinessAdminError,
} from "@/lib/readinessAdminApi";
import type { StudentDirectoryEntry } from "@/lib/readinessServer";
import { Button, StatusBadge } from "@/components/admin/ui";

export interface ReadinessAnalysisDetailDrawerProps {
  analysis: AnalysisHistoryItem | null;
  studentDirectory?: Record<string, StudentDirectoryEntry>;
  onClose: () => void;
}

const SETTING_LABELS: Record<string, string> = {
  EXACT_MATCH_CREDIT: "Exact Match Credit",
  EQUIVALENT_RELATIONSHIP_CREDIT: "Equivalent Relationship Credit",
  NARROWER_THAN_CREDIT: "Narrower Than Credit",
  BROADER_THAN_CREDIT: "Broader Than Credit",
  PART_OF_TARGET_CREDIT: "Part-Of Composite Credit",
  PART_OF_SOURCE_CREDIT: "Part-Of Component Credit",
  CANDIDATE_SIMILARITY_THRESHOLD: "Embedding Similarity Threshold",
  CANDIDATE_MAX_SUBMISSIONS_PER_RUN: "Maximum Candidate Submissions",
  CANDIDATE_DISCOVERY_TIMEOUT_SECONDS: "Discovery Request Timeout (s)",
  CANDIDATE_DISCOVERY_MAX_RETRIES: "Discovery Maximum Retries",
};

function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Not calculated";
  }
  return `${value.toFixed(1)}%`;
}

function formatRatio(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "NULL";
  }
  return value.toFixed(2);
}

function formatDateTime(raw: string | null | undefined): string {
  if (!raw) return "—";
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  return parsed.toLocaleString("en-GB", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatNullableBool(val: boolean | null | undefined): string {
  if (val === null || val === undefined) return "Not specified (NULL)";
  return val ? "Yes" : "No";
}

function formatSafeFailureMessage(
  failureCode: string | null | undefined,
  failureMessage: string | null | undefined,
): string {
  if (failureCode === "NO_ASSESSABLE_REQUIREMENTS") {
    return "No assessable canonical skill requirements were available on the role snapshot, so readiness could not be calculated.";
  }
  if (!failureMessage) {
    return "The evaluation did not complete. No readiness score was generated.";
  }
  // Avoid displaying raw internal URL paths in administrator diagnostics
  return failureMessage.replace(/https?:\/\/\S+|\/(?:readiness|ssks|jobs|auth)\/\S*/g, "[service]");
}

export function ReadinessAnalysisDetailDrawer({
  analysis,
  studentDirectory = {},
  onClose,
}: ReadinessAnalysisDetailDrawerProps) {
  const [detail, setDetail] = useState<AnalysisDetailResponse | null>(null);
  const [report, setReport] = useState<AnalysisReportResponse | null>(null);
  const [discoveryRuns, setDiscoveryRuns] = useState<CandidateDiscoveryRun[]>([]);
  const [configSnapshot, setConfigSnapshot] = useState<ScoringConfigSnapshotItem | null>(null);
  const [snapshotLookupState, setSnapshotLookupState] = useState<
    "IDLE" | "FOUND" | "UNAVAILABLE" | "ERROR"
  >("IDLE");
  const [isLoading, setIsLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    const load = async () => {
      await Promise.resolve();
      if (!active) return;

      if (!analysis) {
        setDetail(null);
        setReport(null);
        setDiscoveryRuns([]);
        setConfigSnapshot(null);
        setSnapshotLookupState("IDLE");
        setDetailError(null);
        return;
      }

      setIsLoading(true);
      setDetailError(null);
      setDetail(null);
      setReport(null);
      setDiscoveryRuns([]);
      setConfigSnapshot(null);
      setSnapshotLookupState("IDLE");

      try {
        const fetchedDetail = await fetchAdminAnalysisById(analysis.analysis_id);
        if (!active) return;
        setDetail(fetchedDetail);

        try {
          const runs = await fetchAdminCandidateDiscoveryRuns(analysis.analysis_id);
          if (active) setDiscoveryRuns(runs);
        } catch {
          // Non-fatal: discovery telemetry is optional per analysis.
        }

        const version =
          fetchedDetail.scoring_config_version || analysis.scoring_config_version;
        if (version) {
          try {
            const snap = await fetchAdminReadinessConfigSnapshot(version);
            if (!active) return;
            if (snap) {
              setConfigSnapshot(snap);
              setSnapshotLookupState("FOUND");
            } else {
              setSnapshotLookupState("UNAVAILABLE");
            }
          } catch {
            if (active) setSnapshotLookupState("ERROR");
          }
        } else {
          setSnapshotLookupState("UNAVAILABLE");
        }

        if (fetchedDetail.status === "COMPLETED") {
          try {
            const fetchedReport = await fetchAdminAnalysisReport(analysis.analysis_id);
            if (active) setReport(fetchedReport);
          } catch {
            // Advisory narrative report is optional; deterministic results remain primary
          }
        }
      } catch (err) {
        if (!active) return;
        setDetailError(
          formatReadinessAdminError(err, "Failed to load historical analysis details.").message,
        );
      } finally {
        if (active) setIsLoading(false);
      }
    };

    void load();
    return () => {
      active = false;
    };
  }, [analysis]);

  useEffect(() => {
    if (!analysis) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [analysis, onClose]);

  if (!analysis) return null;

  const activeDetail = detail && detail.analysis_id === analysis.analysis_id ? detail : null;
  const refCode = formatAnalysisReference(analysis.analysis_id);
  const roleLabel =
    activeDetail?.role_name ||
    analysis.role_name ||
    analysis.roleName ||
    activeDetail?.role_id ||
    analysis.role_id;
  const status = activeDetail?.status || analysis.status;
  const effectiveUserId = activeDetail?.user_id || analysis.user_id;
  const studentInfo = studentDirectory[effectiveUserId];
  const shortStudentRef = effectiveUserId.replace(/-/g, "").slice(0, 8).toUpperCase();
  const effectiveConfigVersion =
    activeDetail?.scoring_config_version || analysis.scoring_config_version || "1.0";
  const effectiveProfileType =
    (activeDetail?.profile_type || analysis.profile_type || "ROLE").toUpperCase() === "VACANCY"
      ? "Vacancy"
      : "Role";

  const isFailed = status === "FAILED";
  const isInProgress = status === "PROCESSING" || status === "PENDING";

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#141413]/45 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-label={`Readiness analysis details for ${roleLabel}`}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="flex h-full w-full max-w-3xl flex-col border-l border-[#e4dfd5] bg-[#faf8f5] shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-[#e4dfd5] bg-white px-5 py-4 sm:px-6">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={status} dot />
              <StatusBadge tone="violet" label={effectiveProfileType} />
              <StatusBadge tone="neutral" label={`Config v${effectiveConfigVersion}`} />
              {isLoading && <Loader2 className="size-3.5 animate-spin text-[#5b3df5]" />}
            </div>
            <h3 className="font-editorial text-xl font-semibold text-[#141413] break-words">
              {roleLabel}
            </h3>
            <p className="text-xs text-[#6b6979]">
              Reference: <span className="font-mono font-semibold text-[#141413]">{refCode}</span>
              {activeDetail?.career_level || analysis.career_level
                ? ` · ${(activeDetail?.career_level || analysis.career_level || "").replace(/_/g, " ")}`
                : ""}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close analysis detail drawer"
            className="grid size-9 shrink-0 place-items-center rounded-full text-[#6b6979] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413] cursor-pointer"
          >
            <X className="size-4.5" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-5 sm:px-6">
          {detailError && (
            <div className="flex items-center gap-2 rounded-lg border border-[#efc2c2] bg-[#fff5f5] p-3 text-xs font-medium text-[#842a2a]">
              <AlertCircle className="size-4 shrink-0" />
              <span>{detailError}</span>
            </div>
          )}

          {isFailed && (
            <div className="flex items-start gap-2.5 rounded-xl border border-[#efc2c2] bg-[#fff5f5] p-4 text-xs text-[#842a2a]">
              <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <div className="space-y-1">
                <p className="font-semibold">
                  Evaluation Failed
                  {activeDetail?.failure_code ? ` (${activeDetail.failure_code})` : ""}
                </p>
                <p className="leading-relaxed">
                  {formatSafeFailureMessage(
                    activeDetail?.failure_code ?? analysis.failure_code,
                    activeDetail?.failure_message ?? analysis.failure_message,
                  )}
                </p>
              </div>
            </div>
          )}

          {isInProgress && (
            <div className="flex items-start gap-2.5 rounded-xl border border-[#f4dc9c] bg-[#fff9e6] p-4 text-xs text-[#6e4500]">
              <Clock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-semibold">Evaluation In Progress ({status})</p>
                <p className="mt-0.5 leading-relaxed">
                  This readiness analysis has not completed yet. No final readiness score is
                  recorded until processing finishes.
                </p>
              </div>
            </div>
          )}

          {/* Overview & Deterministic Scores */}
          <section className="space-y-3 rounded-xl border border-[#e4dfd5] bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                Overview &amp; Deterministic Outcome
              </h4>
              <span className="inline-flex items-center gap-1 text-[11px] text-[#6b6979]">
                <Info className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                Read-only historical record (never recalculated)
              </span>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="block text-[11px] text-[#6b6979]">Skill Readiness Score</span>
                <span className="mt-1 font-editorial text-2xl font-semibold text-[#141413] tabular-nums">
                  {formatPct(activeDetail?.readiness_percentage ?? analysis.readiness_percentage)}
                </span>
              </div>
              <div className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="block text-[11px] text-[#6b6979]">Exact Match Baseline</span>
                <span className="mt-1 font-editorial text-2xl font-semibold text-[#4a4752] tabular-nums">
                  {formatPct(
                    activeDetail?.baseline_readiness_percentage ??
                      analysis.baseline_readiness_percentage,
                  )}
                </span>
              </div>
              <div className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="block text-[11px] text-[#6b6979]">Total Demand Weight</span>
                <span className="mt-1 font-editorial text-2xl font-semibold text-[#141413] tabular-nums">
                  {activeDetail?.total_demand_weight !== null &&
                  activeDetail?.total_demand_weight !== undefined
                    ? activeDetail.total_demand_weight.toFixed(4)
                    : "—"}
                </span>
              </div>
            </div>

            <dl className="grid grid-cols-1 gap-2.5 pt-1 text-xs sm:grid-cols-2">
              <div>
                <dt className="font-medium text-[#6b6979]">Student</dt>
                <dd className="mt-0.5 text-[#141413]">
                  {studentInfo ? (
                    <>
                      <span className="font-semibold">{studentInfo.full_name}</span>
                      {studentInfo.email ? ` (${studentInfo.email})` : ""}
                    </>
                  ) : (
                    `Student #${shortStudentRef}`
                  )}
                  <span className="block font-mono text-[10px] text-[#6b6979] break-all">
                    ID: {effectiveUserId}
                  </span>
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Matching Approach</dt>
                <dd className="mt-0.5 font-medium text-[#141413]">
                  {(activeDetail?.matching_method || analysis.matching_method) ===
                  "EXACT_BASELINE"
                    ? "Exact Skill Match Baseline"
                    : "Relationship-Aware Matching"}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Started At</dt>
                <dd className="mt-0.5 text-[#141413]">
                  {formatDateTime(activeDetail?.started_at || analysis.started_at)}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Completed At</dt>
                <dd className="mt-0.5 text-[#141413]">
                  {formatDateTime(activeDetail?.completed_at || analysis.completed_at)}
                </dd>
              </div>
            </dl>
          </section>

          {/* Historical References & Immutable Configuration Snapshot */}
          <section className="space-y-3 rounded-xl border border-[#e4dfd5] bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                <History className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                Historical Snapshot &amp; Configuration References
              </h4>
              <span className="rounded-md bg-[#faf8f5] px-2 py-0.5 font-mono text-[11px] font-medium text-[#141413]">
                Config v{effectiveConfigVersion}
              </span>
            </div>

            <dl className="grid grid-cols-1 gap-2.5 text-xs sm:grid-cols-2">
              <div className="rounded-lg bg-[#faf8f5] px-3 py-2">
                <dt className="font-medium text-[#6b6979]">
                  Student Skill Profile (C02) Snapshot
                </dt>
                <dd className="mt-0.5 text-[#141413]">
                  {activeDetail?.user_profile_version
                    ? `Version ${activeDetail.user_profile_version}`
                    : "Version recorded on snapshot"}
                  <span className="block font-mono text-[10px] text-[#6b6979] break-all">
                    {activeDetail?.user_skill_profile_id || analysis.user_skill_profile_id}
                  </span>
                </dd>
              </div>
              <div className="rounded-lg bg-[#faf8f5] px-3 py-2">
                <dt className="font-medium text-[#6b6979]">
                  Industry Profile (C01) Snapshot
                </dt>
                <dd className="mt-0.5 text-[#141413]">
                  {activeDetail?.industry_profile_version
                    ? `Version ${activeDetail.industry_profile_version}`
                    : "Version recorded on snapshot"}
                  <span className="block font-mono text-[10px] text-[#6b6979] break-all">
                    {activeDetail?.industry_profile_id || analysis.industry_profile_id}
                  </span>
                </dd>
              </div>
              <div className="rounded-lg bg-[#faf8f5] px-3 py-2 sm:col-span-2">
                <dt className="font-medium text-[#6b6979]">
                  Shared Skill Knowledge Service (SSKS) Provenance
                </dt>
                <dd className="mt-0.5 font-mono text-[11px] text-[#141413] break-all">
                  {activeDetail?.ssks_knowledge_version || analysis.ssks_knowledge_version || "—"}
                </dd>
              </div>
            </dl>

            <div className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#141413]">
                  <SlidersHorizontal className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                  Historical Configuration Snapshot (v{effectiveConfigVersion})
                </span>
                {snapshotLookupState === "FOUND" && configSnapshot && (
                  <span className="text-[11px] text-[#6b6979]">
                    Recorded {formatDateTime(configSnapshot.created_at)}
                  </span>
                )}
              </div>

              {snapshotLookupState === "FOUND" && configSnapshot ? (
                <div className="mt-2.5 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                  {Object.entries(configSnapshot.config_payload).map(([key, val]) => (
                    <div
                      key={key}
                      className="flex items-center justify-between gap-2 rounded border border-[#e4dfd5] bg-white px-2.5 py-1.5 text-[11px]"
                    >
                      <span className="truncate text-[#4a4752]" title={key}>
                        {SETTING_LABELS[key] || key}
                      </span>
                      <span className="font-mono font-semibold text-[#141413]">
                        {String(val)}
                      </span>
                    </div>
                  ))}
                </div>
              ) : snapshotLookupState === "UNAVAILABLE" ? (
                <p className="mt-1.5 text-[11px] text-[#6b6979]">
                  No immutable parameter snapshot is stored in the Career Readiness Engine (C03) for
                  configuration version <span className="font-mono">v{effectiveConfigVersion}</span>.
                  Live current settings are not substituted for unavailable historical records.
                </p>
              ) : snapshotLookupState === "ERROR" ? (
                <p className="mt-1.5 text-[11px] text-[#8f2631]">
                  Historical configuration snapshot details could not be loaded. Live settings are
                  not substituted.
                </p>
              ) : (
                <p className="mt-1.5 text-[11px] text-[#6b6979]">
                  Loading recorded configuration snapshot...
                </p>
              )}
            </div>
          </section>

          {/* Skill Assessment */}
          {activeDetail && (
            <section className="space-y-3 rounded-xl border border-[#e4dfd5] bg-white p-4">
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                  Skill-Level Assessment ({activeDetail.skill_results.length})
                </h4>
                <span className="text-[11px] text-[#6b6979]">
                  Priority skill gaps: {activeDetail.priority_skills.length}
                </span>
              </div>

              {activeDetail.skill_results.length === 0 ? (
                <p className="text-xs italic text-[#8c8899]">
                  No skill assessment outcomes recorded for this evaluation.
                </p>
              ) : (
                <div className="overflow-x-auto rounded-lg border border-[#efebe3]">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-[#efebe3] bg-[#faf8f5] text-[10px] font-semibold uppercase tracking-wider text-[#6b6979]">
                        <th className="px-3 py-2">Required Skill</th>
                        <th className="px-3 py-2">Matched Student Skill &amp; Relationship</th>
                        <th className="px-3 py-2">Outcome</th>
                        <th className="px-3 py-2">Proficiency (Req / Stu)</th>
                        <th className="px-3 py-2">Confidence</th>
                        <th className="px-3 py-2 text-right">Cov / Weight / Contrib</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#efebe3]">
                      {activeDetail.skill_results.map((sr) => (
                        <tr key={sr.id}>
                          <td className="px-3 py-2 font-medium text-[#141413]">
                            {sr.required_skill_name}
                          </td>
                          <td className="px-3 py-2">
                            <p className="text-[#141413]">
                              {sr.matched_skill_name || (
                                <span className="italic text-[#8c8899]">No match</span>
                              )}
                            </p>
                            <p className="font-mono text-[10px] text-[#6b6979]">
                              {sr.match_type}
                              {sr.relationship_type ? ` · ${sr.relationship_type}` : ""}
                              {sr.relationship_direction ? ` (${sr.relationship_direction})` : ""}
                              {sr.relationship_coefficient !== null &&
                              sr.relationship_coefficient !== undefined
                                ? ` · coef ${sr.relationship_coefficient.toFixed(2)}`
                                : ""}
                            </p>
                          </td>
                          <td className="px-3 py-2">
                            <StatusBadge status={sr.result_status} />
                          </td>
                          <td className="px-3 py-2 text-[11px] text-[#4a4752]">
                            {sr.required_proficiency_level || "Not specified (NULL)"} /{" "}
                            {sr.user_proficiency_level ||
                              (sr.proficiency_source === "NOT_ASSESSED"
                                ? "Not assessed"
                                : "Not specified (NULL)")}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-[#4a4752]">
                            {formatRatio(sr.evidence_confidence)}
                          </td>
                          <td className="px-3 py-2 text-right font-mono text-[11px] text-[#141413]">
                            {sr.coverage_coefficient !== null &&
                            sr.coverage_coefficient !== undefined
                              ? sr.coverage_coefficient.toFixed(2)
                              : "—"}{" "}
                            / {sr.industry_weight.toFixed(2)} /{" "}
                            {sr.weighted_contribution !== null &&
                            sr.weighted_contribution !== undefined
                              ? sr.weighted_contribution.toFixed(3)
                              : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {/* Separate Education & Experience Assessments */}
          {activeDetail && (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <section className="space-y-2.5 rounded-xl border border-[#e4dfd5] bg-white p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                    <BookOpen className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                    Education ({activeDetail.education_results?.length ?? 0})
                  </h4>
                  <StatusBadge tone="neutral" label="Not in skill score" />
                </div>
                <p className="text-[11px] leading-relaxed text-[#6b6979]">
                  Evaluated separately; education does not contribute to the skill readiness
                  percentage.
                </p>
                {!activeDetail.education_results || activeDetail.education_results.length === 0 ? (
                  <p className="text-xs italic text-[#8c8899]">
                    No education requirements recorded on this role snapshot.
                  </p>
                ) : (
                  <ul className="space-y-2 text-xs">
                    {activeDetail.education_results.map((ed) => (
                      <li
                        key={ed.id}
                        className="space-y-1.5 rounded-lg border border-[#efebe3] bg-[#faf8f5] p-2.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[#141413]">
                            {ed.required_qualification_level || "Qualification Requirement"}
                          </span>
                          <StatusBadge status={ed.assessment_status} />
                        </div>
                        {ed.accepted_fields && ed.accepted_fields.length > 0 && (
                          <p className="text-[11px] text-[#5a5663]">
                            Accepted fields: {ed.accepted_fields.join(", ")}
                          </p>
                        )}
                        <p className="text-[11px] text-[#5a5663]">
                          Mandatory: {formatNullableBool(ed.is_mandatory)} · Student qualification:{" "}
                          {ed.student_qualification_level
                            ? `${ed.student_qualification_level}${
                                ed.student_field_of_study ? ` (${ed.student_field_of_study})` : ""
                              }`
                            : "None recorded"}
                        </p>
                        {ed.assessment_notes && (
                          <p className="text-[11px] text-[#5a5663]">{ed.assessment_notes}</p>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="space-y-2.5 rounded-xl border border-[#e4dfd5] bg-white p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                    <Briefcase className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                    Experience ({activeDetail.experience_results?.length ?? 0})
                  </h4>
                  <StatusBadge tone="neutral" label="Not in skill score" />
                </div>
                <p className="text-[11px] leading-relaxed text-[#6b6979]">
                  Evaluated separately; experience does not contribute to the skill readiness
                  percentage.
                </p>
                {!activeDetail.experience_results ||
                activeDetail.experience_results.length === 0 ? (
                  <p className="text-xs italic text-[#8c8899]">
                    No experience requirements recorded on this role snapshot.
                  </p>
                ) : (
                  <ul className="space-y-2 text-xs">
                    {activeDetail.experience_results.map((ex) => (
                      <li
                        key={ex.id}
                        className="space-y-1.5 rounded-lg border border-[#efebe3] bg-[#faf8f5] p-2.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[#141413]">
                            {ex.minimum_years !== null && ex.minimum_years !== undefined
                              ? `${ex.minimum_years} yrs minimum`
                              : "Experience Requirement"}
                            {ex.qualifying_months !== null &&
                            ex.qualifying_months !== undefined &&
                            ex.required_months !== null &&
                            ex.required_months !== undefined
                              ? ` (${ex.qualifying_months}/${ex.required_months} mos)`
                              : ""}
                          </span>
                          <StatusBadge status={ex.assessment_status} />
                        </div>
                        {ex.accepted_experience_types && ex.accepted_experience_types.length > 0 && (
                          <p className="text-[11px] text-[#5a5663]">
                            Accepted types: {ex.accepted_experience_types.join(", ")}
                          </p>
                        )}
                        {ex.evidence && ex.evidence.length > 0 && (
                          <p className="text-[11px] text-[#5a5663]">
                            Student records reviewed: {ex.evidence.length} (
                            {ex.evidence.filter((ev) => !ev.is_excluded).length} counted)
                          </p>
                        )}
                        {ex.assessment_notes && (
                          <p className="text-[11px] text-[#5a5663]">{ex.assessment_notes}</p>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          )}

          {/* Per-Analysis Candidate Discovery Telemetry */}
          {discoveryRuns.length > 0 && (
            <section className="space-y-2.5 rounded-xl border border-[#e4dfd5] bg-white p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                  Candidate Discovery Telemetry
                </h4>
                <Link
                  href={`/admin/candidates?source_reference=${encodeURIComponent(analysis.analysis_id)}`}
                  className="text-[11px] font-semibold text-[#5b3df5] hover:underline"
                >
                  Review Proposals
                </Link>
              </div>
              {discoveryRuns.map((run) => (
                <div
                  key={run.id}
                  className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-3 text-xs space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <StatusBadge status={run.status} dot />
                    <span className="font-mono text-[11px] text-[#6b6979]">
                      {run.embedding_model}
                    </span>
                  </div>
                  <p className="text-[11px] text-[#4a4752] tabular-nums">
                    Skills requested: <strong>{run.skills_requested_count ?? 0}</strong> · Missing:{" "}
                    <strong>{run.skills_missing_embedding_count ?? 0}</strong> · Unready:{" "}
                    <strong>{run.skills_unready_embedding_count ?? 0}</strong>
                  </p>
                  <p className="text-[11px] text-[#4a4752] tabular-nums">
                    Pairs evaluated: <strong>{run.pairs_evaluated_count ?? 0}</strong> · Above
                    threshold: <strong>{run.pairs_above_threshold_count ?? 0}</strong> · Submitted:{" "}
                    <strong>{run.candidates_submitted_count}</strong> · Duplicates suppressed:{" "}
                    <strong>{run.already_exists_count ?? 0}</strong>
                  </p>
                </div>
              ))}
            </section>
          )}

          {/* Distinct Explanation Report Section (Completed Analyses Only) */}
          {status === "COMPLETED" && (
            <section className="space-y-2 rounded-xl border border-[#ddd2ff] bg-[#f8f6ff] p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#3d24b8]">
                  <FileText className="size-3.5" aria-hidden="true" />
                  Explanation Report
                </h4>
                <StatusBadge tone="violet" label="Does Not Modify Score" />
              </div>
              <p className="text-[11px] text-[#4a4752]">
                Generated narrative explanations describe the deterministic results above and never
                recalculate readiness scores or matching decisions.
              </p>
              {report?.readinessSummary?.summaryText ? (
                <p className="rounded-lg border border-[#ddd2ff] bg-white p-3 text-xs leading-relaxed text-[#141413]">
                  {report.readinessSummary.summaryText}
                </p>
              ) : (
                <p className="text-xs italic text-[#6b6979]">
                  {isLoading
                    ? "Loading explanation report..."
                    : "No narrative summary available for this completed evaluation."}
                </p>
              )}
            </section>
          )}
        </div>

        <div className="flex items-center justify-end border-t border-[#e4dfd5] bg-white px-5 py-3.5 sm:px-6">
          <Button type="button" variant="secondary" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    </div>
  );
}
