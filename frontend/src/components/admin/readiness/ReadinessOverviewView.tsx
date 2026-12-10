"use client";

import Link from "next/link";
import { Activity, ArrowRight, CheckCircle2, Database, Layers, RefreshCw, ShieldAlert } from "lucide-react";

import type {
  AnalysisHistoryItem,
  CandidateDiscoveryRun,
  ReadinessHealthResponse,
} from "@/lib/readinessApi";
import { ACTIVE_SCORING_CONFIGURATION } from "@/lib/readinessAdminApi";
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
  eligibleLatestCount: number | null;
  publishedVersionsCount: number | null;
  profilesError?: string | null;
  totalAnalysesCount: number | null;
  recentAnalyses: AnalysisHistoryItem[];
  analysesError?: string | null;
  recentDiscoveryRuns: CandidateDiscoveryRun[];
  discoveryError?: string | null;
}

function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Not calculated";
  }
  return `${value.toFixed(1)}%`;
}

function formatUtcTimestamp(raw: string | null | undefined): string {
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
  eligibleLatestCount,
  publishedVersionsCount,
  profilesError = null,
  totalAnalysesCount,
  recentAnalyses,
  analysesError = null,
  recentDiscoveryRuns,
  discoveryError = null,
}: ReadinessOverviewViewProps) {
  const isHealthy = health?.status?.toLowerCase() === "healthy";
  const completedDiscovery = recentDiscoveryRuns.filter((r) => r.status === "COMPLETED").length;
  const failedDiscovery = recentDiscoveryRuns.filter((r) => r.status === "FAILED").length;

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[
          { label: "Admin", href: "/admin" },
          { label: "Readiness Engine" },
          { label: "Overview" },
        ]}
        title="Readiness Engine Overview"
        description="Operational status, synchronised profile counts, recent assessment runs, and deterministic scoring configuration for the C03 Career Readiness Engine."
        actions={
          <>
            <Link
              href="/admin/readiness/profiles"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <Layers className="size-3.5" aria-hidden="true" />
              <span>Role Profiles</span>
            </Link>
            <Link
              href="/admin/readiness/sync"
              className={buttonClasses({ variant: "primary", size: "sm" })}
            >
              <RefreshCw className="size-3.5" aria-hidden="true" />
              <span>Manual Synchronisation</span>
            </Link>
          </>
        }
      />

      {/* Live Backend KPI Cards */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-[18px] border border-[#e4dfd5] bg-white p-4 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#6b6979]">Service Health</span>
            <Activity className="size-4 text-[#5b3df5]" aria-hidden="true" />
          </div>
          <div className="mt-2.5 flex items-center gap-2">
            {health ? (
              <StatusBadge
                tone={isHealthy ? "success" : "warning"}
                label={health.status.toUpperCase()}
                dot
              />
            ) : (
              <StatusBadge tone="danger" label="Unavailable" dot />
            )}
          </div>
          <p className="mt-2 text-xs text-[#6b6979]">
            {healthError ? healthError : `Service: ${health?.service ?? "readiness-engine"}`}
          </p>
        </div>

        <div className="rounded-[18px] border border-[#e4dfd5] bg-white p-4 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#6b6979]">Eligible Published Profiles</span>
            <Layers className="size-4 text-[#5b3df5]" aria-hidden="true" />
          </div>
          <p className="mt-2 font-editorial text-3xl font-semibold text-[#141413] tabular-nums">
            {eligibleLatestCount !== null ? eligibleLatestCount : "Unavailable"}
          </p>
          <p className="mt-1.5 text-xs text-[#6b6979]">
            {profilesError
              ? profilesError
              : publishedVersionsCount !== null
                ? `${publishedVersionsCount} total published snapshot version(s)`
                : "Latest published C01-synced role & vacancy targets"}
          </p>
        </div>

        <div className="rounded-[18px] border border-[#e4dfd5] bg-white p-4 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#6b6979]">Recorded Readiness Analyses</span>
            <Database className="size-4 text-[#5b3df5]" aria-hidden="true" />
          </div>
          <p className="mt-2 font-editorial text-3xl font-semibold text-[#141413] tabular-nums">
            {totalAnalysesCount !== null ? totalAnalysesCount : "Unavailable"}
          </p>
          <p className="mt-1.5 text-xs text-[#6b6979]">
            {analysesError ? analysesError : "Persisted runs across readiness.analyses"}
          </p>
        </div>

        <div className="rounded-[18px] border border-[#e4dfd5] bg-white p-4 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#6b6979]">Synchronisation History</span>
            <RefreshCw className="size-4 text-[#8c8899]" aria-hidden="true" />
          </div>
          <div className="mt-2.5">
            <StatusBadge tone="neutral" label="Not persisted in C03" />
          </div>
          <p className="mt-2 text-xs text-[#6b6979]">
            C03 returns transient run summaries on manual sync; historical run logs are not stored in DB.
          </p>
        </div>
      </section>

      {/* Recent Analyses & Candidate Discovery Activity */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <section className="lg:col-span-8 rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <SectionHeader
              title="Recent Analysis Activity"
              description="Latest readiness evaluations returned by GET /readiness/analyses."
            />
            <Link
              href="/admin/readiness/analyses"
              className="inline-flex items-center gap-1 text-xs font-semibold text-[#5b3df5] hover:text-[#4527d4]"
            >
              View all analyses
              <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
          </div>

          {analysesError ? (
            <ErrorState title="Unable to load recent analyses" message={analysesError} />
          ) : recentAnalyses.length === 0 ? (
            <p className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-6 text-center text-xs text-[#6b6979]">
              No readiness analyses have been recorded yet.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-[#efebe3]">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[#efebe3] bg-[#faf8f5] text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                    <th className="px-3.5 py-2.5">Target Role</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Readiness</th>
                    <th className="px-3 py-2.5">Started</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#efebe3]">
                  {recentAnalyses.map((item) => (
                    <tr key={item.analysis_id} className="hover:bg-[#faf8f5]/70">
                      <td className="px-3.5 py-2.5">
                        <p className="font-semibold text-[#141413]">
                          {item.role_name || item.roleName || item.role_id}
                        </p>
                        <p className="font-mono text-[10px] text-[#6b6979]">{item.analysis_id}</p>
                      </td>
                      <td className="px-3 py-2.5">
                        <StatusBadge status={item.status} dot />
                      </td>
                      <td className="px-3 py-2.5 font-semibold text-[#141413] tabular-nums">
                        {formatPct(item.readiness_percentage)}
                      </td>
                      <td className="px-3 py-2.5 text-[#5a5663] whitespace-nowrap">
                        {formatUtcTimestamp(item.started_at)}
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
              description="Queried across recent analyses via per-analysis endpoints."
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
            <ErrorState title="Discovery telemetry unavailable" message={discoveryError} />
          ) : (
            <div className="space-y-3">
              <div className="grid grid-cols-3 gap-2">
                <div className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-3">
                  <span className="text-[11px] text-[#6b6979] block">Runs (sample)</span>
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

              <div className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-3 text-xs text-[#5a5663] space-y-1">
                <p className="font-semibold text-[#141413]">Inspection Scope</p>
                <p>
                  C03 exposes discovery audit logs per analysis (<code className="font-mono text-[11px]">GET /readiness/analyses/&#123;id&#125;/candidate-discovery</code>) rather than a global list endpoint.
                </p>
                <p>
                  Discovery embeddings never award readiness credit or alter deterministic scoring.
                </p>
              </div>
            </div>
          )}
        </section>
      </div>

      {/* Read-Only Active Scoring Configuration */}
      <section className="rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] space-y-4 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#efebe3] pb-4">
          <SectionHeader
            title="Active C03 Scoring Configuration (Read-Only)"
            description="Transparent reference matching the deterministic rules in services/readiness-engine/app/algorithms."
          />
          <div className="flex flex-wrap items-center gap-1.5">
            <StatusBadge tone="violet" label={`Formula v${ACTIVE_SCORING_CONFIGURATION.formulaVersion}`} />
            <StatusBadge tone="blue" label={ACTIVE_SCORING_CONFIGURATION.defaultMatchingMethod} />
            <StatusBadge tone="neutral" label={`Baseline: ${ACTIVE_SCORING_CONFIGURATION.baselineComparisonMethod}`} />
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="space-y-3 rounded-xl border border-[#efebe3] bg-[#faf8f5] p-4 text-xs">
            <div>
              <p className="font-semibold text-[#141413]">Skill Readiness Formula</p>
              <p className="mt-1 font-mono text-[11px] text-[#4a4752]">
                {ACTIVE_SCORING_CONFIGURATION.formulaSummary}
              </p>
            </div>
            <div>
              <p className="font-semibold text-[#141413]">Path A — Proficiency Alignment</p>
              <p className="mt-0.5 text-[#5a5663]">{ACTIVE_SCORING_CONFIGURATION.pathARule}</p>
            </div>
            <div>
              <p className="font-semibold text-[#141413]">Path B — NULL-Proficiency Coverage Mode</p>
              <p className="mt-0.5 text-[#5a5663]">{ACTIVE_SCORING_CONFIGURATION.pathBRule}</p>
            </div>
            <div>
              <p className="font-semibold text-[#141413]">Evidence Confidence Factor</p>
              <p className="mt-0.5 text-[#5a5663]">{ACTIVE_SCORING_CONFIGURATION.evidenceConfidenceRule}</p>
            </div>
          </div>

          <div className="space-y-3">
            <div className="rounded-xl border border-[#efebe3] bg-white overflow-hidden">
              <div className="border-b border-[#efebe3] bg-[#faf8f5] px-3.5 py-2 text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                Relationship-Aware Coverage Credits
              </div>
              <dl className="divide-y divide-[#efebe3] text-xs">
                {ACTIVE_SCORING_CONFIGURATION.relationshipCreditPolicy.map((row) => (
                  <div key={row.label} className="flex items-center justify-between gap-2 px-3.5 py-2">
                    <dt className="text-[#4a4752]">{row.label}</dt>
                    <dd className="font-mono font-semibold text-[#141413]">{row.credit}</dd>
                  </div>
                ))}
              </dl>
            </div>

            <div className="rounded-xl border border-[#ddd2ff] bg-[#f8f6ff] p-3.5 space-y-1.5 text-xs">
              <p className="inline-flex items-center gap-1.5 font-semibold text-[#3d24b8]">
                <ShieldAlert className="size-3.5" aria-hidden="true" />
                Enforced Scoring Boundaries
              </p>
              <ul className="space-y-1 text-[#4a4752]">
                {ACTIVE_SCORING_CONFIGURATION.invariants.map((rule) => (
                  <li key={rule} className="flex items-start gap-1.5">
                    <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-[#5b3df5]" aria-hidden="true" />
                    <span>{rule}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
