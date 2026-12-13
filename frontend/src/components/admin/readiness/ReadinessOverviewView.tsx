"use client";

import Link from "next/link";
import {
  Activity,
  ArrowRight,
  Briefcase,
  Clock,
  Database,
  FileBadge2,
  RefreshCw,
  SlidersHorizontal,
} from "lucide-react";

import type {
  AnalysisHistoryItem,
  CandidateDiscoveryRun,
  IndustryProfileSyncStatusResponse,
  ReadinessHealthResponse,
} from "@/lib/readinessApi";
import type { EmbeddingConsumptionDiagnostics } from "@/lib/readinessAdminApi";
import {
  ErrorState,
  PageHeader,
  SectionHeader,
  StatusBadge,
  buttonClasses,
} from "@/components/admin/ui";

export interface ReadinessOverviewViewProps {
  health: ReadinessHealthResponse | null;
  healthError?: string | null;
  eligibleRoleCount: number | null;
  eligibleVacancyCount: number | null;
  profilesError?: string | null;
  totalAnalysesCount: number | null;
  recentAnalyses: AnalysisHistoryItem[];
  analysesError?: string | null;
  recentDiscoveryRuns: CandidateDiscoveryRun[];
  discoveryError?: string | null;
  syncStatus?: IndustryProfileSyncStatusResponse | null;
  syncStatusError?: string | null;
  embeddingDiagnostics?: EmbeddingConsumptionDiagnostics | null;
  embeddingDiagnosticsError?: string | null;
}

function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Not calculated";
  }
  return `${value.toFixed(1)}%`;
}

function formatFriendlyDateTime(raw: string | null | undefined): string {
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

export function ReadinessOverviewView({
  health,
  healthError = null,
  eligibleRoleCount,
  eligibleVacancyCount,
  profilesError = null,
  totalAnalysesCount,
  recentAnalyses,
  analysesError = null,
  recentDiscoveryRuns,
  discoveryError = null,
  syncStatus = null,
  syncStatusError = null,
  embeddingDiagnostics = null,
  embeddingDiagnosticsError = null,
}: ReadinessOverviewViewProps) {
  const isHealthy = health?.status?.toLowerCase() === "healthy";
  const completedDiscovery = recentDiscoveryRuns.filter((r) => r.status === "COMPLETED").length;
  const failedDiscovery = recentDiscoveryRuns.filter((r) => r.status === "FAILED").length;
  const lastSyncedAt = syncStatus?.last_successful_sync_at ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Career Readiness Engine (C03)"
        breadcrumbs={[
          { label: "Admin", href: "/admin" },
          { label: "Readiness Engine" },
          { label: "Overview" },
        ]}
        title={
          <>
            Readiness Engine <em className="text-[#5b3df5]">Overview</em>
          </>
        }
        description="Monitor Career Readiness Engine (C03) availability, review active assessment catalogues, and manage synchronisation and scoring settings."
        actions={
          <>
            <Link
              href="/admin/readiness/settings"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <SlidersHorizontal className="size-3.5" aria-hidden="true" />
              <span>Engine Settings</span>
            </Link>
            <Link
              href="/admin/readiness/sync"
              className={buttonClasses({ variant: "primary", size: "sm" })}
            >
              <RefreshCw className="size-3.5" aria-hidden="true" />
              <span>Synchronisation</span>
            </Link>
          </>
        }
      />

      {/* Primary Administrator Control Metrics */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="flex flex-col justify-between rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-[#6b6979]">
                Career Readiness Engine (C03)
              </span>
              <div className="grid size-8 place-items-center rounded-xl border border-[#e4dfd5] bg-[#faf8f5] text-[#5b3df5]">
                <Activity className="size-4" aria-hidden="true" />
              </div>
            </div>
            <div className="mt-3 flex items-center gap-2">
              {health ? (
                <StatusBadge
                  tone={isHealthy ? "success" : "warning"}
                  label={isHealthy ? "Operational" : health.status}
                  dot
                />
              ) : (
                <StatusBadge tone="danger" label="Unavailable" dot />
              )}
            </div>
          </div>
          <p className="mt-3 border-t border-[#efebe3] pt-2.5 text-xs text-[#6b6979]">
            {healthError
              ? healthError
              : "Service is responding normally and ready to evaluate student assessments."}
          </p>
        </div>

        <div className="flex flex-col justify-between rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-[#6b6979]">
                Eligible Role Profiles
              </span>
              <div className="grid size-8 place-items-center rounded-xl border border-[#e4dfd5] bg-[#faf8f5] text-[#5b3df5]">
                <FileBadge2 className="size-4" aria-hidden="true" />
              </div>
            </div>
            <p className="mt-2.5 font-editorial text-3xl font-semibold text-[#141413] tabular-nums">
              {eligibleRoleCount !== null ? eligibleRoleCount : "Unavailable"}
            </p>
          </div>
          <div className="mt-3 flex items-center justify-between gap-2 border-t border-[#efebe3] pt-2.5 text-xs text-[#6b6979]">
            <span className="truncate">
              {profilesError ? profilesError : "Published role benchmarks"}
            </span>
            <Link
              href="/admin/readiness/profiles/roles"
              className="inline-flex shrink-0 items-center gap-1 font-semibold text-[#5b3df5] hover:text-[#4527d4]"
            >
              Browse
              <ArrowRight className="size-3" aria-hidden="true" />
            </Link>
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-[#6b6979]">
                Eligible Vacancy Profiles
              </span>
              <div className="grid size-8 place-items-center rounded-xl border border-[#e4dfd5] bg-[#faf8f5] text-[#5b3df5]">
                <Briefcase className="size-4" aria-hidden="true" />
              </div>
            </div>
            <p className="mt-2.5 font-editorial text-3xl font-semibold text-[#141413] tabular-nums">
              {eligibleVacancyCount !== null ? eligibleVacancyCount : "Unavailable"}
            </p>
          </div>
          <div className="mt-3 flex items-center justify-between gap-2 border-t border-[#efebe3] pt-2.5 text-xs text-[#6b6979]">
            <span className="truncate">
              {profilesError ? profilesError : "Published employer vacancies"}
            </span>
            <Link
              href="/admin/readiness/profiles/vacancies"
              className="inline-flex shrink-0 items-center gap-1 font-semibold text-[#5b3df5] hover:text-[#4527d4]"
            >
              Browse
              <ArrowRight className="size-3" aria-hidden="true" />
            </Link>
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-[#6b6979]">
                Recorded Readiness Analyses
              </span>
              <div className="grid size-8 place-items-center rounded-xl border border-[#e4dfd5] bg-[#faf8f5] text-[#5b3df5]">
                <Database className="size-4" aria-hidden="true" />
              </div>
            </div>
            <p className="mt-2.5 font-editorial text-3xl font-semibold text-[#141413] tabular-nums">
              {totalAnalysesCount !== null ? totalAnalysesCount : "Unavailable"}
            </p>
          </div>
          <div className="mt-3 flex items-center justify-between gap-2 border-t border-[#efebe3] pt-2.5 text-xs text-[#6b6979]">
            <span className="truncate">
              {analysesError ? analysesError : "Completed and in-progress runs"}
            </span>
            <Link
              href="/admin/readiness/analyses"
              className="inline-flex shrink-0 items-center gap-1 font-semibold text-[#5b3df5] hover:text-[#4527d4]"
            >
              History
              <ArrowRight className="size-3" aria-hidden="true" />
            </Link>
          </div>
        </div>
      </section>

      {/* Last Successful Synchronisation & Quick Links */}
      <section className="rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div className="flex items-start gap-3">
            <div className="grid size-10 shrink-0 place-items-center rounded-xl border border-[#ddd2ff] bg-[#f7f5ff] text-[#5b3df5]">
              <Clock className="size-4.5" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold text-[#141413]">
                  Last Successful Synchronisation
                </h2>
                <StatusBadge
                  tone={
                    syncStatusError
                      ? "warning"
                      : lastSyncedAt
                        ? "success"
                        : "neutral"
                  }
                  label={
                    syncStatusError
                      ? "Unavailable"
                      : lastSyncedAt
                        ? formatFriendlyDateTime(lastSyncedAt)
                        : "Not recorded yet"
                  }
                />
              </div>
              <p className="text-xs text-[#5a5663]">
                {syncStatusError
                  ? syncStatusError
                  : lastSyncedAt
                    ? `Catalogue refreshed from Job Market Intelligence (C01)${syncStatus?.last_successful_sync_by ? ` by ${syncStatus.last_successful_sync_by}` : ""}. Detailed multi-run sync logs are not yet persisted.`
                    : "No completed synchronisation timestamp has been recorded yet. Run a manual synchronisation to import eligible published profiles from Job Market Intelligence (C01)."}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Link
              href="/admin/readiness/profiles/roles"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>Role Catalogue</span>
            </Link>
            <Link
              href="/admin/readiness/profiles/vacancies"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>Vacancy Catalogue</span>
            </Link>
            <Link
              href="/admin/readiness/sync"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>Synchronise</span>
            </Link>
            <Link
              href="/admin/readiness/settings"
              className={buttonClasses({ variant: "primary", size: "sm" })}
            >
              <span>Settings</span>
            </Link>
          </div>
        </div>
      </section>

      {/* Recent Readiness Activity & Candidate Discovery Activity */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <section className="lg:col-span-8 rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <SectionHeader
              title="Recent Assessment Activity"
              description="Latest readiness assessments recorded by the Career Readiness Engine (C03)."
            />
            <Link
              href="/admin/readiness/analyses"
              className="inline-flex items-center gap-1 text-xs font-semibold text-[#5b3df5] hover:text-[#4527d4]"
            >
              View all assessments
              <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
          </div>

          {analysesError ? (
            <ErrorState title="Unable to load recent assessments" message={analysesError} />
          ) : recentAnalyses.length === 0 ? (
            <p className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-6 text-center text-xs text-[#6b6979]">
              No readiness assessments have been recorded yet.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-[#efebe3]">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[#efebe3] bg-[#faf8f5] text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                    <th className="px-3.5 py-2.5">Target Role or Vacancy</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Readiness</th>
                    <th className="px-3 py-2.5">Started</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#efebe3]">
                  {recentAnalyses.map((item) => (
                    <tr key={item.analysis_id} className="hover:bg-[#faf8f5]/70">
                      <td className="max-w-[260px] px-3.5 py-2.5">
                        <p
                          className="truncate font-semibold text-[#141413]"
                          title={item.role_name || item.roleName || item.role_id}
                        >
                          {item.role_name || item.roleName || item.role_id}
                        </p>
                        <p className="truncate text-[11px] text-[#6b6979]">
                          {item.profile_type === "VACANCY" ? "Vacancy Profile" : "Role Profile"}
                        </p>
                      </td>
                      <td className="px-3 py-2.5">
                        <StatusBadge status={item.status} dot />
                      </td>
                      <td className="px-3 py-2.5 font-semibold text-[#141413] tabular-nums">
                        {formatPct(item.readiness_percentage)}
                      </td>
                      <td className="px-3 py-2.5 text-[#5a5663] whitespace-nowrap">
                        {formatFriendlyDateTime(item.started_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="lg:col-span-4 rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] space-y-4">
          <div className="flex items-start justify-between gap-2">
            <SectionHeader
              title="Candidate Discovery Activity"
              description="Recent candidate discovery activity associated with readiness assessments."
            />
            <Link
              href="/admin/readiness/discovery"
              className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-[#5b3df5] hover:text-[#4527d4]"
            >
              Inspect
              <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
          </div>

          {discoveryError ? (
            <ErrorState title="Discovery activity unavailable" message={discoveryError} />
          ) : (
            <div className="space-y-3">
              <div className="grid grid-cols-3 gap-2">
                <div className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-3">
                  <span className="text-[11px] text-[#6b6979] block">Recent Runs</span>
                  <span className="mt-1 font-editorial text-xl font-semibold text-[#141413] tabular-nums">
                    {recentDiscoveryRuns.length}
                  </span>
                </div>
                <div className="rounded-xl border border-[#bfe8cb] bg-[#f4fbf7] p-3">
                  <span className="text-[11px] text-[#14592f] block">Completed</span>
                  <span className="mt-1 font-editorial text-xl font-semibold text-[#14592f] tabular-nums">
                    {completedDiscovery}
                  </span>
                </div>
                <div className="rounded-xl border border-[#efc2c2] bg-[#fff8f8] p-3">
                  <span className="text-[11px] text-[#842a2a] block">Failed</span>
                  <span className="mt-1 font-editorial text-xl font-semibold text-[#842a2a] tabular-nums">
                    {failedDiscovery}
                  </span>
                </div>
              </div>

              <p className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-3 text-xs leading-relaxed text-[#5a5663]">
                Candidate discovery proposes unverified skill relationships to the Shared Skill Knowledge Service (SSKS) for administrator review and never alters student readiness scores.
              </p>
            </div>
          )}
        </section>
      </div>

      {/* C03 Embedding Consumption Health (Read-Only) */}
      <section className="rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] space-y-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <SectionHeader
            title="C03 Embedding Consumption Health"
            description="Read-only view of SSKS canonical skill embeddings eligible for C03 candidate discovery. SSKS remains authoritative for embedding generation."
          />
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Link
              href="/admin/knowledge"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>Manage Embeddings in SSKS</span>
            </Link>
            <Link
              href="/admin/readiness/discovery"
              className={buttonClasses({ variant: "primary", size: "sm" })}
            >
              <span>Inspect Discovery Diagnostics</span>
              <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
          </div>
        </div>

        {embeddingDiagnosticsError ? (
          <ErrorState
            title="C03 embedding consumption health unavailable"
            message={embeddingDiagnosticsError}
          />
        ) : embeddingDiagnostics === null ? (
          <p className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-4 text-xs text-[#6b6979]">
            Embedding consumption diagnostics were not provided for this view.
          </p>
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              <div className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="text-[11px] text-[#6b6979] block">Relevant Skills</span>
                <span className="mt-1 font-editorial text-xl font-semibold text-[#141413] tabular-nums">
                  {embeddingDiagnostics.total_relevant_skills}
                </span>
              </div>
              <div className="rounded-xl border border-[#bfe8cb] bg-[#f4fbf7] p-3">
                <span className="text-[11px] text-[#14592f] block">READY (Usable)</span>
                <span className="mt-1 font-editorial text-xl font-semibold text-[#14592f] tabular-nums">
                  {embeddingDiagnostics.ready_compatible_count}
                </span>
              </div>
              <div className="rounded-xl border border-[#f2dec0] bg-[#fffaf2] p-3">
                <span className="text-[11px] text-[#8a5710] block">Excluded</span>
                <span className="mt-1 font-editorial text-xl font-semibold text-[#8a5710] tabular-nums">
                  {embeddingDiagnostics.excluded_from_discovery_count}
                </span>
              </div>
              <div className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="text-[11px] text-[#6b6979] block">Missing / Pending</span>
                <span className="mt-1 font-editorial text-xl font-semibold text-[#141413] tabular-nums">
                  {embeddingDiagnostics.missing_embedding_count + embeddingDiagnostics.pending_count}
                </span>
              </div>
              <div className="rounded-xl border border-[#f2dec0] bg-[#fffaf2] p-3">
                <span className="text-[11px] text-[#8a5710] block">Stale</span>
                <span className="mt-1 font-editorial text-xl font-semibold text-[#8a5710] tabular-nums">
                  {embeddingDiagnostics.stale_count}
                </span>
              </div>
              <div className="rounded-xl border border-[#efc2c2] bg-[#fff8f8] p-3">
                <span className="text-[11px] text-[#842a2a] block">Failed / Mismatch</span>
                <span className="mt-1 font-editorial text-xl font-semibold text-[#842a2a] tabular-nums">
                  {embeddingDiagnostics.failed_count +
                    embeddingDiagnostics.revision_mismatch_count +
                    embeddingDiagnostics.hash_mismatch_count +
                    embeddingDiagnostics.dimension_mismatch_count}
                </span>
              </div>
            </div>
            <p className="text-xs text-[#6b6979]">
              Active model:{" "}
              <span className="font-mono font-medium text-[#141413]">
                {embeddingDiagnostics.embedding_model}
              </span>{" "}
              · Required dimension: {embeddingDiagnostics.expected_dimension}. Missing or incompatible embeddings never fail deterministic readiness scoring.
            </p>
          </div>
        )}
      </section>
    </div>
  );
}
