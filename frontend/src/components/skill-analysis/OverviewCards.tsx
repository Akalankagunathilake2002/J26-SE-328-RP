import { BarChart3, Briefcase, FileText, Star, TrendingUp } from "lucide-react";

import { STUDENT_CARD } from "@/components/student/ui";
import type { OverviewMetrics } from "./types";

interface OverviewCardsProps {
  stats?: OverviewMetrics;
  loading?: boolean;
}

const defaultStats: OverviewMetrics = {
  overallReadiness: null,
  readinessTrend: "No role analyses yet",
  analysesCompleted: 0,
  analysesTrend: "Start a career role analysis",
  topMatchingRole: "No roles evaluated",
  topMatchingRoleLevel: null,
  matchPercentage: null,
  rolesExplored: 0,
  rolesTrend: "Career roles explored",
  vacancyAnalysesCount: 0,
  vacancyCompletedCount: 0,
  topVacancyTitle: null,
  topVacancyScore: null,
};

export function OverviewCards({ stats = defaultStats, loading = false }: OverviewCardsProps) {
  const vacancyCount = stats.vacancyAnalysesCount ?? 0;
  const vacancyCompleted = stats.vacancyCompletedCount ?? 0;

  return (
    <section className={`${STUDENT_CARD} p-5 sm:p-6`}>
      <div className="mb-4 flex items-center gap-2.5">
        <span className="grid size-8 place-items-center rounded-xl bg-[#17161d] text-[#d0ffa4]">
          <BarChart3 className="size-4" aria-hidden="true" />
        </span>
        <div>
          <h2 className="font-editorial text-lg font-semibold text-[#141413]">Readiness Overview</h2>
          <p className="text-xs text-[#5c5a55]">
            Career role benchmarks shown separately from vacancy-specific checks
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
        <div className="flex min-h-[132px] flex-col justify-between rounded-2xl border border-[#e6e2da] bg-[#fcfbf9] p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-bold text-[#5c5a55]">Role Readiness Avg</span>
            <span className="grid size-7 place-items-center rounded-lg bg-[#efe8ff] text-[#5b3df5]">
              <TrendingUp className="size-3.5" aria-hidden="true" />
            </span>
          </div>
          <div className="my-2">
            {loading ? (
              <div className="h-9 w-20 animate-pulse rounded-lg bg-[#e4dfd5]" />
            ) : (
              <span className="font-editorial text-3xl font-semibold text-[#5b3df5]">
                {stats.overallReadiness !== null ? `${stats.overallReadiness}%` : "—"}
              </span>
            )}
          </div>
          <div className="flex items-center gap-1.5 text-xs font-semibold text-[#145a36]">
            <span className="truncate">{stats.readinessTrend}</span>
          </div>
        </div>

        <div className="flex min-h-[132px] flex-col justify-between rounded-2xl border border-[#e6e2da] bg-[#f8f6f2] p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-bold text-[#5c5a55]">Completed Role Analyses</span>
            <span className="grid size-7 place-items-center rounded-lg bg-[#fff0bf] text-[#8a5a00]">
              <FileText className="size-3.5" aria-hidden="true" />
            </span>
          </div>
          <div className="my-2">
            {loading ? (
              <div className="h-9 w-16 animate-pulse rounded-lg bg-[#e4dfd5]" />
            ) : (
              <span className="font-editorial text-3xl font-semibold text-[#141413]">
                {stats.analysesCompleted}
              </span>
            )}
          </div>
          <div className="truncate text-xs font-medium text-[#5c5a55]">
            <span>{stats.analysesTrend}</span>
          </div>
        </div>

        <div className="flex min-h-[132px] flex-col justify-between rounded-2xl border border-[#b7e4c4] bg-[#f3fbf5] p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-bold text-[#145a36]">Top Matching Role</span>
            <span className="grid size-7 place-items-center rounded-lg bg-[#d0ffa4] text-[#1f3a00]">
              <Star className="size-3.5" aria-hidden="true" />
            </span>
          </div>
          <div className="my-1.5">
            {loading ? (
              <div className="h-6 w-28 animate-pulse rounded-lg bg-[#e4dfd5]" />
            ) : (
              <>
                <p className="truncate whitespace-pre-line text-base font-bold leading-tight text-[#141413]">
                  {stats.topMatchingRole}
                </p>
                {stats.topMatchingRoleLevel && (
                  <p className="mt-0.5 truncate text-[11px] font-medium text-[#5c5a55]">
                    {stats.topMatchingRoleLevel}
                  </p>
                )}
              </>
            )}
          </div>
          <div>
            <span className="inline-flex items-center rounded-full bg-[#d5f5e3] px-2.5 py-0.5 text-[11px] font-bold text-[#145a36]">
              {stats.matchPercentage !== null ? `${stats.matchPercentage}% role match` : "No completed roles"}
            </span>
          </div>
        </div>

        <div className="flex min-h-[132px] flex-col justify-between rounded-2xl border border-[#c4d6fc] bg-[#f3f7ff] p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-bold text-[#0b4a80]">Vacancy Activity</span>
            <span className="grid size-7 place-items-center rounded-lg bg-[#dbeeff] text-[#0b4a80]">
              <Briefcase className="size-3.5" aria-hidden="true" />
            </span>
          </div>
          <div className="my-1.5">
            {loading ? (
              <div className="h-9 w-16 animate-pulse rounded-lg bg-[#e4dfd5]" />
            ) : (
              <>
                <span className="font-editorial text-3xl font-semibold text-[#0b4a80]">
                  {vacancyCount}
                </span>
                <span className="ml-1.5 text-xs font-semibold text-[#5c5a55]">
                  {vacancyCount === 1 ? "vacancy" : "vacancies"}
                </span>
              </>
            )}
          </div>
          <div className="truncate text-xs font-semibold text-[#0b4a80]">
            {stats.topVacancyTitle && stats.topVacancyScore !== null
              ? `Best job check: ${stats.topVacancyTitle} (${stats.topVacancyScore}%)`
              : vacancyCompleted > 0
                ? `${vacancyCompleted} completed`
                : "Analyse vacancies on Jobs page"}
          </div>
        </div>
      </div>
    </section>
  );
}
