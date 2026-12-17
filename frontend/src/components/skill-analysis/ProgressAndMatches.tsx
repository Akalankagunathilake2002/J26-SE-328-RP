"use client";

import { useMemo, useState } from "react";
import { AlertCircle, ArrowRight, BarChart3, Briefcase, Star, TrendingUp } from "lucide-react";

import { STUDENT_CARD, StudentBadge } from "@/components/student/ui";
import { buildComparableProgressSeries } from "@/lib/assessmentPresentation";
import {
  formatAnalysisDate,
  formatCareerLevel,
  formatReadinessPercentage,
  type AnalysisHistoryItem,
} from "./types";

interface ProgressAndMatchesProps {
  items: AnalysisHistoryItem[];
  loading: boolean;
  onViewDetails?: (analysisId: string) => void;
}

export function ProgressAndMatches({
  items,
  loading,
  onViewDetails,
}: ProgressAndMatchesProps) {
  const [selectedTargetKey, setSelectedTargetKey] = useState<string>("");

  const progressSeries = useMemo(
    () => buildComparableProgressSeries(items, selectedTargetKey || undefined),
    [items, selectedTargetKey],
  );

  // Separate top completed ROLE runs from completed VACANCY checks
  const topRoles = useMemo(() => {
    const completedRoles = items.filter((item) => {
      if (item.status !== "COMPLETED") return false;
      const pType = (item.profile_type || "").trim().toUpperCase();
      if (pType === "VACANCY") return false;
      if (pType && pType !== "ROLE") return false;
      return typeof item.readiness_percentage === "number" && Number.isFinite(item.readiness_percentage);
    });

    return Array.from(
      completedRoles
        .reduce((map, item) => {
          const key = `${item.role_id || item.industry_profile_id}::${(item.career_level || "").toUpperCase()}`;
          const existing = map.get(key);
          if (
            !existing ||
            (item.readiness_percentage ?? -1) > (existing.readiness_percentage ?? -1)
          ) {
            map.set(key, item);
          }
          return map;
        }, new Map<string, AnalysisHistoryItem>())
        .values(),
    )
      .sort((a, b) => (b.readiness_percentage ?? 0) - (a.readiness_percentage ?? 0))
      .slice(0, 3);
  }, [items]);

  const recentVacancies = useMemo(() => {
    return items
      .filter(
        (item) =>
          item.status === "COMPLETED" &&
          (item.profile_type || "").trim().toUpperCase() === "VACANCY" &&
          typeof item.readiness_percentage === "number" &&
          Number.isFinite(item.readiness_percentage),
      )
      .slice(0, 3);
  }, [items]);

  const granularityLabel =
    progressSeries.granularity === "MONTHLY"
      ? "Monthly summary"
      : progressSeries.granularity === "WEEKLY"
        ? "Weekly summary"
        : "Assessment dates";

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
      {/* Left Card: Comparable Role Progress Over Time */}
      <div className={`${STUDENT_CARD} flex min-h-[280px] flex-col justify-between p-5`}>
        <div className="mb-3 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <TrendingUp className="size-4 text-[#141413]" aria-hidden="true" />
              <h3 className="font-editorial text-lg font-semibold text-[#141413]">
                Role Readiness Progress
              </h3>
            </div>
            {progressSeries.selectedTarget && (
              <StudentBadge tone="grey">{granularityLabel}</StudentBadge>
            )}
          </div>

          {progressSeries.availableTargets.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#e4dfd5] bg-[#faf8f4] px-3 py-2">
              <div className="min-w-0 text-xs">
                <span className="font-medium text-[#5f5f5f]">Tracking: </span>
                <span className="font-semibold text-[#141413]">
                  {progressSeries.selectedTarget?.roleName} ·{" "}
                  {progressSeries.selectedTarget?.careerLevelLabel}
                </span>
              </div>
              <select
                aria-label="Select comparable career role and level"
                value={progressSeries.selectedTarget?.targetKey || ""}
                onChange={(e) => setSelectedTargetKey(e.target.value)}
                className="max-w-full cursor-pointer rounded-lg border border-[#d9d3c6] bg-white px-2.5 py-1 text-xs font-semibold text-[#141413] focus:border-[#5b3df5] focus:outline-none"
              >
                {progressSeries.availableTargets.map((opt) => (
                  <option key={opt.targetKey} value={opt.targetKey}>
                    {opt.roleName} — {opt.careerLevelLabel} ({opt.count})
                  </option>
                ))}
              </select>
            </div>
          )}

          {progressSeries.hasMixedScoringPolicies && (
            <div className="flex items-start gap-2 rounded-xl border border-[#f2d48f] bg-[#ffefc7]/45 px-3 py-2 text-[11px] font-medium text-[#6e4500]">
              <AlertCircle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              <span>
                Historical runs span multiple scoring configurations (
                {progressSeries.scoringPolicyVersions.join(", ")}); compare across versions with caution.
              </span>
            </div>
          )}
        </div>

        {loading ? (
          <div className="flex flex-1 items-center justify-center text-xs font-medium text-[#5f5f5f]">
            Loading role progression...
          </div>
        ) : progressSeries.points.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center rounded-2xl border border-dashed border-[#d9d3c6] bg-[#faf8f4] px-4 py-6 text-center">
            <BarChart3 className="mb-2 size-6 text-[#8b867d]" aria-hidden="true" />
            <p className="text-sm font-semibold text-[#141413]">No completed role analyses yet</p>
            <p className="mt-1 max-w-[280px] text-xs text-[#5f5f5f]">
              Complete a career role analysis above to track your progress over time for that role and seniority level.
            </p>
          </div>
        ) : (
          <div className="flex flex-1 flex-col justify-end">
            <div
              className="grid h-36 items-end gap-2.5 px-1 pt-3"
              style={{
                gridTemplateColumns: `repeat(${Math.max(progressSeries.points.length, 1)}, minmax(0, 1fr))`,
              }}
            >
              {progressSeries.points.map((pt) => {
                const pct = Math.max(8, Math.min(100, Math.round(pt.score)));
                return (
                  <button
                    key={pt.key}
                    type="button"
                    disabled={!pt.analysisId}
                    onClick={() => pt.analysisId && onViewDetails?.(pt.analysisId)}
                    title={`${pt.fullDateLabel}: ${pt.score}%`}
                    className={`group flex h-full flex-col items-center justify-end gap-1.5 ${
                      pt.analysisId ? "cursor-pointer" : "cursor-default"
                    }`}
                  >
                    <span className="text-[11px] font-semibold text-[#141413]">
                      {pt.score}%
                    </span>
                    <div
                      className="w-full max-w-[52px] rounded-t-xl bg-[#17161d] transition-colors group-hover:bg-[#5b3df5]"
                      style={{ height: `${pct}%` }}
                    />
                    <span className="max-w-full truncate text-[10px] font-medium text-[#5f5f5f]">
                      {pt.label}
                    </span>
                  </button>
                );
              })}
            </div>
            {progressSeries.rawRunCount === 1 && (
              <p className="mt-2.5 text-center text-[11px] text-[#5f5f5f]">
                1 completed run recorded for this role and level. Run another analysis later to compare progress over time.
              </p>
            )}
          </div>
        )}
      </div>

      {/* Right Card: Separate Best Career Roles & Recent Vacancy Checks */}
      <div className={`${STUDENT_CARD} flex min-h-[280px] flex-col justify-between gap-4 p-5`}>
        <div>
          <div className="mb-2.5 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Star className="size-4 text-[#8a5a00]" aria-hidden="true" />
              <h3 className="font-editorial text-lg font-semibold text-[#141413]">
                Best Career Role Matches
              </h3>
            </div>
            {topRoles.length > 0 && (
              <span className="text-xs font-medium text-[#5f5f5f]">ROLE benchmarks</span>
            )}
          </div>

          {loading ? (
            <div className="py-6 text-center text-xs font-medium text-[#5f5f5f]">
              Loading career role matches...
            </div>
          ) : topRoles.length === 0 ? (
            <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-[#d9d3c6] bg-[#faf8f4] px-4 py-5 text-center">
              <Star className="mb-1.5 size-5 text-[#8b867d]" aria-hidden="true" />
              <p className="text-sm font-semibold text-[#141413]">No evaluated targets yet</p>
              <p className="mt-1 max-w-[260px] text-xs text-[#5f5f5f]">
                Completed career role analyses appear here ranked by role readiness score.
              </p>
            </div>
          ) : (
            <div className="flex flex-col gap-2">
              {topRoles.map((target) => (
                <button
                  key={target.analysis_id}
                  type="button"
                  onClick={() => onViewDetails?.(target.analysis_id)}
                  className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-xl border border-[#e6e2da] bg-[#f8f6f2] p-2.5 text-left transition-colors hover:border-[#b7e4c4] hover:bg-[#f2fbf5]"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-[#141413]">
                      {target.role_name}
                    </p>
                    <p className="text-xs text-[#5c5a55]">
                      {formatCareerLevel(target.career_level)} · {formatAnalysisDate(target.createdAt)}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <span className="rounded-full bg-[#d5f5e3] px-2.5 py-0.5 text-xs font-bold text-[#145a36]">
                      {formatReadinessPercentage(target.readiness_percentage)}
                    </span>
                    <ArrowRight className="size-4 text-[#5c5a55]" aria-hidden="true" />
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Separate Vacancy Activity Sub-list */}
        <div className="border-t border-[#e4dfd5] pt-3">
          <div className="mb-2 flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <Briefcase className="size-3.5 text-[#1e3a8a]" aria-hidden="true" />
              <h4 className="text-xs font-semibold uppercase tracking-wider text-[#1e3a8a]">
                Recent Vacancy Checks
              </h4>
            </div>
            <a
              href="/jobs"
              className="inline-flex items-center gap-1 rounded-full border border-[#ddd7cb] bg-white px-2.5 py-1 text-[11px] font-bold text-[#17161d] transition-colors hover:border-[#b9b1a2] hover:bg-[#f4f2ee]"
            >
              <span>Explore Jobs</span>
              <ArrowRight className="size-3" aria-hidden="true" />
            </a>
          </div>

          {recentVacancies.length === 0 ? (
            <p className="text-xs text-[#5f5f5f]">
              No vacancy readiness checks completed yet. Use Analyse My Readiness on any job listing.
            </p>
          ) : (
            <div className="flex flex-col gap-1.5">
              {recentVacancies.map((vac) => (
                <button
                  key={vac.analysis_id}
                  type="button"
                  onClick={() => onViewDetails?.(vac.analysis_id)}
                  className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-xl border border-[#e4dfd5] bg-[#f6f9ff]/60 px-3 py-2 text-left text-xs transition-colors hover:border-[#c4d6fc] hover:bg-[#f0f5ff]"
                >
                  <span className="truncate font-semibold text-[#141413]">
                    {vac.role_name}
                  </span>
                  <StudentBadge tone="blue">
                    {formatReadinessPercentage(vac.readiness_percentage)}
                  </StudentBadge>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
