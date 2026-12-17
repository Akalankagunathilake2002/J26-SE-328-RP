import { BarChart3, FileText, Star, Target, TrendingUp } from "lucide-react";

import { STUDENT_CARD } from "@/components/student/ui";
import type { OverviewMetrics } from "./types";

interface OverviewCardsProps {
  stats?: OverviewMetrics;
  loading?: boolean;
}

const defaultStats: OverviewMetrics = {
  overallReadiness: null,
  readinessTrend: "No analyses yet",
  analysesCompleted: 0,
  analysesTrend: "Start your first analysis",
  topMatchingRole: "No roles evaluated",
  matchPercentage: null,
  rolesExplored: 0,
  rolesTrend: "Information Technology — IT",
};

export function OverviewCards({ stats = defaultStats, loading = false }: OverviewCardsProps) {
  return (
    <section className={`${STUDENT_CARD} p-5 sm:p-6`}>
      <div className="mb-4 flex items-center gap-2.5">
        <span className="grid size-8 place-items-center rounded-xl bg-[#efe8ff] text-[#4a2fd0]">
          <BarChart3 className="size-4" aria-hidden="true" />
        </span>
        <div>
          <h2 className="font-display text-lg font-semibold text-[#141413]">Readiness Overview</h2>
          <p className="text-xs text-[#5f5f5f]">
            Summary metrics across your completed analyses
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
        <div className="flex min-h-[132px] flex-col justify-between rounded-2xl border border-[#e4dfd5] bg-[#faf8ff] p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-[#5f5f5f]">Overall Readiness</span>
            <span className="grid size-7 place-items-center rounded-lg bg-[#efe8ff] text-[#4a2fd0]">
              <Star className="size-3.5" aria-hidden="true" />
            </span>
          </div>
          <div className="my-2">
            {loading ? (
              <div className="h-9 w-20 animate-pulse rounded-lg bg-[#e4dfd5]" />
            ) : (
              <span className="font-display text-3xl font-semibold text-[#141413]">
                {stats.overallReadiness !== null ? `${stats.overallReadiness}%` : "—"}
              </span>
            )}
          </div>
          <div className="flex items-center gap-1.5 text-xs font-medium text-[#14592f]">
            <TrendingUp className="size-3.5 shrink-0" aria-hidden="true" />
            <span className="truncate">{stats.readinessTrend}</span>
          </div>
        </div>

        <div className="flex min-h-[132px] flex-col justify-between rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-[#5f5f5f]">Analyses Completed</span>
            <span className="grid size-7 place-items-center rounded-lg bg-[#ebe9e3] text-[#46433c]">
              <FileText className="size-3.5" aria-hidden="true" />
            </span>
          </div>
          <div className="my-2">
            {loading ? (
              <div className="h-9 w-16 animate-pulse rounded-lg bg-[#e4dfd5]" />
            ) : (
              <span className="font-display text-3xl font-semibold text-[#141413]">
                {stats.analysesCompleted}
              </span>
            )}
          </div>
          <div className="flex items-center gap-1.5 text-xs font-medium text-[#5f5f5f]">
            <TrendingUp className="size-3.5 shrink-0 text-[#5b3df5]" aria-hidden="true" />
            <span className="truncate">{stats.analysesTrend}</span>
          </div>
        </div>

        <div className="flex min-h-[132px] flex-col justify-between rounded-2xl border border-[#e4dfd5] bg-[#f7fbf2] p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-[#5f5f5f]">Top Matching Role</span>
            <span className="grid size-7 place-items-center rounded-lg bg-[#d0ffa4] text-[#1f3a00]">
              <Star className="size-3.5" aria-hidden="true" />
            </span>
          </div>
          <div className="my-1.5">
            {loading ? (
              <div className="h-6 w-28 animate-pulse rounded-lg bg-[#e4dfd5]" />
            ) : (
              <p className="truncate whitespace-pre-line text-base font-semibold leading-tight text-[#141413]">
                {stats.topMatchingRole}
              </p>
            )}
          </div>
          <div>
            <span className="inline-flex items-center rounded-full bg-[#efe8ff] px-2.5 py-0.5 text-[11px] font-semibold text-[#4a2fd0]">
              {stats.matchPercentage !== null ? `${stats.matchPercentage}% match` : "No scored match"}
            </span>
          </div>
        </div>

        <div className="flex min-h-[132px] flex-col justify-between rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-[#5f5f5f]">Targets Explored</span>
            <span className="grid size-7 place-items-center rounded-lg bg-[#ebe9e3] text-[#46433c]">
              <Target className="size-3.5" aria-hidden="true" />
            </span>
          </div>
          <div className="my-2">
            {loading ? (
              <div className="h-9 w-16 animate-pulse rounded-lg bg-[#e4dfd5]" />
            ) : (
              <span className="font-display text-3xl font-semibold text-[#141413]">
                {stats.rolesExplored}
              </span>
            )}
          </div>
          <div className="truncate text-xs font-medium text-[#5f5f5f]">
            <span>{stats.rolesTrend}</span>
          </div>
        </div>
      </div>
    </section>
  );
}
