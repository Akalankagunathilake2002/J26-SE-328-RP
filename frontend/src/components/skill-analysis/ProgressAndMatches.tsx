"use client";

import React from "react";
import { TrendingUp, Star, BarChart3, ArrowRight } from "lucide-react";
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

  // Chronological order (oldest -> newest) for the score trend bars
  const chronologicalRuns = [...completedRuns].reverse();

  // Highest scored distinct targets from real completed analyses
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
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      {/* Left Card: Readiness Score History */}
      <div className="bg-white border-2 border-ink rounded-2xl p-5 shadow-[4px_4px_0px_#000] flex flex-col justify-between min-h-[260px]">
        <div className="flex items-center justify-between gap-2 mb-3">
          <div className="flex items-center gap-2">
            <TrendingUp className="size-5 text-ink" />
            <h3 className="font-extrabold text-base text-ink">Readiness Progress</h3>
          </div>
          {chronologicalRuns.length > 0 && (
            <span className="text-[11px] font-bold text-muted">
              Last {chronologicalRuns.length} completed
            </span>
          )}
        </div>

        {loading ? (
          <div className="flex-1 flex items-center justify-center text-xs font-bold text-muted">
            Loading readiness history...
          </div>
        ) : chronologicalRuns.length === 0 ? (
          <div className="flex-1 flex flex-col items-center justify-center text-center py-6 px-4 bg-[#f8fafc] border-2 border-dashed border-ink/20 rounded-xl">
            <BarChart3 className="size-7 text-ink/40 mb-2" />
            <p className="text-sm font-bold text-ink">No completed analyses yet</p>
            <p className="text-xs text-muted mt-1 max-w-[260px]">
              Run your first career role or job advertisement analysis above to track real readiness scores over time.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-6 gap-2.5 items-end h-40 pt-4 px-1">
            {chronologicalRuns.map((run) => {
              const pct = Math.max(4, Math.min(100, Math.round(run.readiness_percentage ?? 0)));
              return (
                <button
                  key={run.analysis_id}
                  type="button"
                  onClick={() => onViewDetails?.(run.analysis_id)}
                  title={`${run.role_name}: ${formatReadinessPercentage(run.readiness_percentage)}`}
                  className="flex flex-col items-center gap-1.5 h-full justify-end group cursor-pointer"
                >
                  <span className="text-[10px] font-black text-ink">
                    {formatReadinessPercentage(run.readiness_percentage)}
                  </span>
                  <div
                    className="w-full bg-sky border-2 border-ink rounded-t-md shadow-[2px_0px_0px_#000] group-hover:bg-lime transition-colors"
                    style={{ height: `${pct}%` }}
                  />
                  <span className="text-[10px] font-bold text-muted truncate max-w-full">
                    {formatAnalysisDate(run.created_at)}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Right Card: Evaluated Targets */}
      <div className="bg-white border-2 border-ink rounded-2xl p-5 shadow-[4px_4px_0px_#000] flex flex-col justify-between min-h-[260px]">
        <div className="flex items-center justify-between gap-2 mb-3">
          <div className="flex items-center gap-2">
            <Star className="size-5 fill-sun text-ink" />
            <h3 className="font-extrabold text-base text-ink">Evaluated Targets</h3>
          </div>
          {topTargets.length > 0 && (
            <span className="text-[11px] font-bold text-muted">
              Highest readiness scores
            </span>
          )}
        </div>

        {loading ? (
          <div className="flex-1 flex items-center justify-center text-xs font-bold text-muted">
            Loading evaluated targets...
          </div>
        ) : topTargets.length === 0 ? (
          <div className="flex-1 flex flex-col items-center justify-center text-center py-6 px-4 bg-[#f8fafc] border-2 border-dashed border-ink/20 rounded-xl">
            <Star className="size-7 text-ink/40 mb-2" />
            <p className="text-sm font-bold text-ink">No evaluated targets yet</p>
            <p className="text-xs text-muted mt-1 max-w-[260px]">
              Completed role and vacancy evaluations will appear here ranked by your actual readiness score.
            </p>
          </div>
        ) : (
          <div className="flex flex-col gap-2.5 my-auto">
            {topTargets.map((target) => (
              <button
                key={target.analysis_id}
                type="button"
                onClick={() => onViewDetails?.(target.analysis_id)}
                className="w-full flex items-center justify-between gap-3 p-3 rounded-xl border-2 border-ink bg-cream hover:bg-lime/40 shadow-[2px_2px_0px_#000] transition-colors text-left cursor-pointer"
              >
                <div className="min-w-0">
                  <p className="text-sm font-extrabold text-ink truncate">
                    {target.role_name}
                  </p>
                  <p className="text-[11px] font-semibold text-muted">
                    {formatCareerLevel(target.career_level)} · {formatAnalysisDate(target.created_at)}
                  </p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="px-2.5 py-1 rounded-lg bg-sun border-2 border-ink text-xs font-black text-ink">
                    {formatReadinessPercentage(target.readiness_percentage)}
                  </span>
                  <ArrowRight className="size-4 text-ink" />
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
