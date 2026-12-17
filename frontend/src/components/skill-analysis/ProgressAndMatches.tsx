"use client";

import { ArrowRight, BarChart3, Star, TrendingUp } from "lucide-react";

import { STUDENT_CARD } from "@/components/student/ui";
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
  const completedRuns = items
    .filter(
      (item) =>
        item.status === "COMPLETED" &&
        typeof item.readiness_percentage === "number" &&
        Number.isFinite(item.readiness_percentage),
    )
    .slice(0, 6);

  const chronologicalRuns = [...completedRuns].reverse();

  const topTargets = Array.from(
    completedRuns.reduce((map, item) => {
      const key = item.role_name || item.industry_profile_id;
      const existing = map.get(key);
      if (
        !existing ||
        (item.readiness_percentage ?? -1) > (existing.readiness_percentage ?? -1)
      ) {
        map.set(key, item);
      }
      return map;
    }, new Map<string, AnalysisHistoryItem>()).values(),
  )
    .sort((a, b) => (b.readiness_percentage ?? 0) - (a.readiness_percentage ?? 0))
    .slice(0, 4);

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
      <div className={`${STUDENT_CARD} flex min-h-[250px] flex-col justify-between p-5`}>
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <TrendingUp className="size-4 text-[#5b3df5]" aria-hidden="true" />
            <h3 className="font-display text-base font-semibold text-[#141413]">
              Readiness Progress
            </h3>
          </div>
          {chronologicalRuns.length > 0 && (
            <span className="text-xs font-medium text-[#5f5f5f]">
              Last {chronologicalRuns.length} completed
            </span>
          )}
        </div>

        {loading ? (
          <div className="flex flex-1 items-center justify-center text-xs font-medium text-[#5f5f5f]">
            Loading readiness history...
          </div>
        ) : chronologicalRuns.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center rounded-2xl border border-dashed border-[#d9d3c6] bg-[#faf8f4] px-4 py-6 text-center">
            <BarChart3 className="mb-2 size-6 text-[#8b867d]" aria-hidden="true" />
            <p className="text-sm font-semibold text-[#141413]">No completed analyses yet</p>
            <p className="mt-1 max-w-[260px] text-xs text-[#5f5f5f]">
              Complete a role or vacancy readiness check to track your progress over time.
            </p>
          </div>
        ) : (
          <div className="grid h-40 grid-cols-6 items-end gap-2.5 px-1 pt-4">
            {chronologicalRuns.map((run) => {
              const pct = Math.max(6, Math.min(100, Math.round(run.readiness_percentage ?? 0)));
              return (
                <button
                  key={run.analysis_id}
                  type="button"
                  onClick={() => onViewDetails?.(run.analysis_id)}
                  title={`${run.role_name}: ${formatReadinessPercentage(run.readiness_percentage)}`}
                  className="group flex h-full cursor-pointer flex-col items-center justify-end gap-1.5"
                >
                  <span className="text-[11px] font-semibold text-[#141413]">
                    {formatReadinessPercentage(run.readiness_percentage)}
                  </span>
                  <div
                    className="w-full rounded-t-lg bg-[#5b3df5]/80 transition-colors group-hover:bg-[#4a2fd0]"
                    style={{ height: `${pct}%` }}
                  />
                  <span className="max-w-full truncate text-[10px] font-medium text-[#5f5f5f]">
                    {formatAnalysisDate(run.createdAt)}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      <div className={`${STUDENT_CARD} flex min-h-[250px] flex-col justify-between p-5`}>
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Star className="size-4 text-[#5b3df5]" aria-hidden="true" />
            <h3 className="font-display text-base font-semibold text-[#141413]">
              Top Evaluated Targets
            </h3>
          </div>
          {topTargets.length > 0 && (
            <span className="text-xs font-medium text-[#5f5f5f]">
              Highest readiness scores
            </span>
          )}
        </div>

        {loading ? (
          <div className="flex flex-1 items-center justify-center text-xs font-medium text-[#5f5f5f]">
            Loading evaluated targets...
          </div>
        ) : topTargets.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center rounded-2xl border border-dashed border-[#d9d3c6] bg-[#faf8f4] px-4 py-6 text-center">
            <Star className="mb-2 size-6 text-[#8b867d]" aria-hidden="true" />
            <p className="text-sm font-semibold text-[#141413]">No evaluated targets yet</p>
            <p className="mt-1 max-w-[260px] text-xs text-[#5f5f5f]">
              Completed role and vacancy evaluations appear here ranked by readiness score.
            </p>
          </div>
        ) : (
          <div className="my-auto flex flex-col gap-2.5">
            {topTargets.map((target) => (
              <button
                key={target.analysis_id}
                type="button"
                onClick={() => onViewDetails?.(target.analysis_id)}
                className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-xl border border-[#e4dfd5] bg-[#faf8f4] p-3 text-left transition-colors hover:border-[#c8bfee] hover:bg-[#f6f3ff]"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-[#141413]">
                    {target.role_name}
                  </p>
                  <p className="text-xs text-[#5f5f5f]">
                    {formatCareerLevel(target.career_level)} · {formatAnalysisDate(target.createdAt)}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <span className="rounded-full bg-[#efe8ff] px-2.5 py-0.5 text-xs font-semibold text-[#4a2fd0]">
                    {formatReadinessPercentage(target.readiness_percentage)}
                  </span>
                  <ArrowRight className="size-4 text-[#5f5f5f]" aria-hidden="true" />
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
