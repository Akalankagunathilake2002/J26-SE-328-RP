"use client";

import { useEffect, useState } from "react";
import { AlertCircle, BookOpen, Briefcase, Info, Loader2, X } from "lucide-react";

import type {
  AnalysisDetailResponse,
  AnalysisHistoryItem,
  AnalysisReportResponse,
} from "@/lib/readinessApi";
import {
  fetchAdminAnalysisById,
  fetchAdminAnalysisReport,
  formatReadinessAdminError,
} from "@/lib/readinessAdminApi";
import { Button, StatusBadge } from "@/components/admin/ui";

export interface ReadinessAnalysisDetailDrawerProps {
  analysis: AnalysisHistoryItem | null;
  onClose: () => void;
}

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

export function ReadinessAnalysisDetailDrawer({
  analysis,
  onClose,
}: ReadinessAnalysisDetailDrawerProps) {
  const [detail, setDetail] = useState<AnalysisDetailResponse | null>(null);
  const [report, setReport] = useState<AnalysisReportResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  useEffect(() => {
    if (!analysis) return;
    let active = true;

    const load = async () => {
      await Promise.resolve();
      if (!active) return;
      setIsLoading(true);
      setDetailError(null);
      setDetail(null);
      setReport(null);

      try {
        const fetchedDetail = await fetchAdminAnalysisById(analysis.analysis_id);
        if (!active) return;
        setDetail(fetchedDetail);

        if (fetchedDetail.status === "COMPLETED") {
          try {
            const fetchedReport = await fetchAdminAnalysisReport(analysis.analysis_id);
            if (active) setReport(fetchedReport);
          } catch {
            // Optional deterministic report; detail record remains primary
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
  const roleLabel =
    activeDetail?.role_name ||
    analysis.role_name ||
    analysis.roleName ||
    activeDetail?.role_id ||
    analysis.role_id;
  const status = activeDetail?.status || analysis.status;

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
              <StatusBadge tone="violet" label={activeDetail?.matching_method || analysis.matching_method} />
              <StatusBadge
                tone="neutral"
                label={`Scoring v${activeDetail?.scoring_config_version || analysis.scoring_config_version || "1.0"}`}
              />
              {isLoading && <Loader2 className="size-3.5 animate-spin text-[#5b3df5]" />}
            </div>
            <h3 className="font-editorial text-xl font-semibold text-[#141413] break-words">
              {roleLabel}
            </h3>
            <p className="font-mono text-[11px] text-[#6b6979]">
              Analysis ID: {analysis.analysis_id}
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

        <div className="flex-1 overflow-y-auto p-5 space-y-5 sm:px-6">
          {detailError && (
            <div className="flex items-center gap-2 rounded-lg border border-[#efc2c2] bg-[#fff5f5] p-3 text-xs font-medium text-[#842a2a]">
              <AlertCircle className="size-4 shrink-0" />
              <span>{detailError}</span>
            </div>
          )}

          {/* Read-only Summary Banner */}
          <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                Historical Snapshot &amp; Deterministic Outcome
              </h4>
              <span className="inline-flex items-center gap-1 text-[11px] text-[#6b6979]">
                <Info className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                Read-only historical record (never recalculated)
              </span>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="text-[11px] text-[#6b6979] block">Skill Readiness Score</span>
                <span className="mt-1 font-editorial text-2xl font-semibold text-[#141413] tabular-nums">
                  {formatPct(activeDetail?.readiness_percentage ?? analysis.readiness_percentage)}
                </span>
              </div>
              <div className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="text-[11px] text-[#6b6979] block">Exact Baseline Comparison</span>
                <span className="mt-1 font-editorial text-2xl font-semibold text-[#4a4752] tabular-nums">
                  {formatPct(
                    activeDetail?.baseline_readiness_percentage ??
                      analysis.baseline_readiness_percentage,
                  )}
                </span>
              </div>
              <div className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="text-[11px] text-[#6b6979] block">Total Demand Weight</span>
                <span className="mt-1 font-editorial text-2xl font-semibold text-[#141413] tabular-nums">
                  {activeDetail?.total_demand_weight !== null &&
                  activeDetail?.total_demand_weight !== undefined
                    ? activeDetail.total_demand_weight.toFixed(4)
                    : "—"}
                </span>
              </div>
            </div>

            {(activeDetail?.failure_code || activeDetail?.failure_message) && (
              <div className="rounded-lg border border-[#efc2c2] bg-[#fff5f5] p-3 text-xs text-[#842a2a]">
                <strong className="font-semibold">
                  {activeDetail.failure_code || "Failure"}:
                </strong>{" "}
                {activeDetail.failure_message || "No additional failure diagnostic recorded."}
              </div>
            )}

            <dl className="grid grid-cols-1 gap-2.5 pt-1 text-xs sm:grid-cols-2">
              <div>
                <dt className="font-medium text-[#6b6979]">User ID</dt>
                <dd className="mt-0.5 font-mono text-[11px] text-[#141413] break-all">
                  {activeDetail?.user_id || analysis.user_id}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Student Skill Profile Snapshot</dt>
                <dd className="mt-0.5 font-mono text-[11px] text-[#141413] break-all">
                  {activeDetail?.user_skill_profile_id || analysis.user_skill_profile_id}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Industry Profile Snapshot</dt>
                <dd className="mt-0.5 font-mono text-[11px] text-[#141413] break-all">
                  {activeDetail?.industry_profile_id || analysis.industry_profile_id}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">SSKS Provenance Version</dt>
                <dd className="mt-0.5 font-mono text-[11px] text-[#141413] break-all">
                  {activeDetail?.ssks_knowledge_version || analysis.ssks_knowledge_version || "—"}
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

            {report?.readinessSummary?.summaryText && (
              <p className="rounded-lg border border-[#ddd2ff] bg-[#f8f6ff] p-3 text-xs text-[#3d24b8]">
                {report.readinessSummary.summaryText}
              </p>
            )}
          </section>

          {/* Skill Breakdown */}
          {activeDetail && (
            <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                  Skill-Level Assessment ({activeDetail.skill_results.length})
                </h4>
                <span className="text-[11px] text-[#6b6979]">
                  Missing priority gaps: {activeDetail.priority_skills.length}
                </span>
              </div>

              {activeDetail.skill_results.length === 0 ? (
                <p className="text-xs italic text-[#8c8899]">
                  No skill assessment rows persisted for this analysis.
                </p>
              ) : (
                <div className="overflow-x-auto rounded-lg border border-[#efebe3]">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-[#efebe3] bg-[#faf8f5] text-[10px] font-semibold uppercase tracking-wider text-[#6b6979]">
                        <th className="px-3 py-2">Required Skill</th>
                        <th className="px-3 py-2">Matched Skill</th>
                        <th className="px-3 py-2">Status</th>
                        <th className="px-3 py-2">Proficiency (Req / Stu)</th>
                        <th className="px-3 py-2">Confidence</th>
                        <th className="px-3 py-2 text-right">Weight / Contrib</th>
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
                              {sr.matched_skill_name || <span className="italic text-[#8c8899]">None</span>}
                            </p>
                            <p className="font-mono text-[10px] text-[#6b6979]">
                              {sr.match_type}
                              {sr.relationship_type ? ` · ${sr.relationship_type}` : ""}
                            </p>
                          </td>
                          <td className="px-3 py-2">
                            <StatusBadge status={sr.result_status} />
                          </td>
                          <td className="px-3 py-2 text-[11px] text-[#4a4752]">
                            {sr.required_proficiency_level || "NULL"} /{" "}
                            {sr.user_proficiency_level || "NULL"}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-[#4a4752]">
                            {formatRatio(sr.evidence_confidence)}
                          </td>
                          <td className="px-3 py-2 text-right font-mono text-[11px] text-[#141413]">
                            {sr.industry_weight.toFixed(2)} /{" "}
                            {sr.weighted_contribution !== null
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
              <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                    <BookOpen className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                    Education ({activeDetail.education_results?.length ?? 0})
                  </h4>
                  <StatusBadge tone="neutral" label="Excluded from score" />
                </div>
                {!activeDetail.education_results || activeDetail.education_results.length === 0 ? (
                  <p className="text-xs italic text-[#8c8899]">
                    No education requirements on this snapshot.
                  </p>
                ) : (
                  <ul className="space-y-2 text-xs">
                    {activeDetail.education_results.map((ed) => (
                      <li
                        key={ed.id}
                        className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-2.5 space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[#141413]">
                            {ed.required_qualification_level || "Qualification Requirement"}
                          </span>
                          <StatusBadge status={ed.assessment_status} />
                        </div>
                        {ed.assessment_notes && (
                          <p className="text-[11px] text-[#5a5663]">{ed.assessment_notes}</p>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                    <Briefcase className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
                    Experience ({activeDetail.experience_results?.length ?? 0})
                  </h4>
                  <StatusBadge tone="neutral" label="Excluded from score" />
                </div>
                {!activeDetail.experience_results || activeDetail.experience_results.length === 0 ? (
                  <p className="text-xs italic text-[#8c8899]">
                    No experience requirements on this snapshot.
                  </p>
                ) : (
                  <ul className="space-y-2 text-xs">
                    {activeDetail.experience_results.map((ex) => (
                      <li
                        key={ex.id}
                        className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-2.5 space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[#141413]">
                            {ex.minimum_years !== null && ex.minimum_years !== undefined
                              ? `${ex.minimum_years} yrs min`
                              : "Experience Requirement"}
                            {ex.qualifying_months !== null && ex.required_months !== null
                              ? ` (${ex.qualifying_months}/${ex.required_months} mos)`
                              : ""}
                          </span>
                          <StatusBadge status={ex.assessment_status} />
                        </div>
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
