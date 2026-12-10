"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { AlertCircle, ArrowRight, Eye, Info, RotateCcw, Search, Sparkles, X } from "lucide-react";

import type { AnalysisHistoryItem, CandidateDiscoveryRun } from "@/lib/readinessApi";
import {
  fetchAdminAnalyses,
  fetchAdminCandidateDiscoveryRuns,
  formatReadinessAdminError,
} from "@/lib/readinessAdminApi";
import {
  Button,
  DEFAULT_ADMIN_PAGE_SIZE,
  DataTable,
  ErrorState,
  FilterBar,
  PageHeader,
  Pagination,
  SelectFilter,
  StatusBadge,
  buttonClasses,
  type DataTableColumn,
} from "@/components/admin/ui";

export interface DiscoveryRunWithContext extends CandidateDiscoveryRun {
  role_name?: string | null;
  role_id?: string | null;
}

export interface ReadinessDiscoveryViewProps {
  initialRuns?: DiscoveryRunWithContext[];
  recentAnalyses?: AnalysisHistoryItem[];
  initialError?: string | null;
}

const RUN_STATUS_OPTIONS = [
  { value: "", label: "All Run Statuses" },
  { value: "COMPLETED", label: "COMPLETED" },
  { value: "FAILED", label: "FAILED" },
  { value: "PROCESSING", label: "PROCESSING" },
  { value: "PENDING", label: "PENDING" },
];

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

export function ReadinessDiscoveryView({
  initialRuns = [],
  recentAnalyses = [],
  initialError = null,
}: ReadinessDiscoveryViewProps) {
  const [runs, setRuns] = useState<DiscoveryRunWithContext[]>(initialRuns);
  const [analyses, setAnalyses] = useState<AnalysisHistoryItem[]>(recentAnalyses);
  const [statusFilter, setStatusFilter] = useState("");
  const [analysisIdQuery, setAnalysisIdQuery] = useState("");
  const [page, setPage] = useState(1);
  const [isLoading, setIsLoading] = useState(false);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    requiresRelogin?: boolean;
  } | null>(() =>
    initialError
      ? { title: "Failed to Load Discovery Runs", message: initialError }
      : null,
  );
  const [selectedRun, setSelectedRun] = useState<DiscoveryRunWithContext | null>(null);

  const loadRecentDiscoveryRuns = useCallback(async () => {
    setIsLoading(true);
    setErrorInfo(null);
    try {
      const targetId = analysisIdQuery.trim();
      if (targetId) {
        const directRuns = await fetchAdminCandidateDiscoveryRuns(targetId);
        const match = analyses.find((a) => a.analysis_id === targetId);
        setRuns(
          directRuns.map((run) => ({
            ...run,
            role_name: match?.role_name || match?.roleName || null,
            role_id: match?.role_id || null,
          })),
        );
        setPage(1);
        return;
      }

      const history = await fetchAdminAnalyses({ limit: 10, offset: 0 });
      setAnalyses(history.items);

      const perAnalysis = await Promise.allSettled(
        history.items.map((item) => fetchAdminCandidateDiscoveryRuns(item.analysis_id)),
      );

      const collected: DiscoveryRunWithContext[] = [];
      let authErr: unknown = null;
      perAnalysis.forEach((res, idx) => {
        if (res.status === "fulfilled") {
          const item = history.items[idx];
          for (const run of res.value) {
            collected.push({
              ...run,
              role_name: item.role_name || item.roleName || null,
              role_id: item.role_id,
            });
          }
        } else if (!authErr) {
          authErr = res.reason;
        }
      });

      if (collected.length === 0 && authErr) {
        setErrorInfo(
          formatReadinessAdminError(authErr, "Failed to inspect candidate discovery runs."),
        );
      }
      collected.sort(
        (a, b) => new Date(b.started_at).getTime() - new Date(a.started_at).getTime(),
      );
      setRuns(collected);
      setPage(1);
    } catch (err) {
      setRuns([]);
      setErrorInfo(formatReadinessAdminError(err, "Failed to inspect candidate discovery runs."));
    } finally {
      setIsLoading(false);
    }
  }, [analysisIdQuery, analyses]);

  const filteredRuns = useMemo(() => {
    return runs.filter((run) => {
      if (statusFilter && run.status !== statusFilter) return false;
      return true;
    });
  }, [runs, statusFilter]);

  const startIdx = (page - 1) * DEFAULT_ADMIN_PAGE_SIZE;
  const pageRuns = filteredRuns.slice(startIdx, startIdx + DEFAULT_ADMIN_PAGE_SIZE);
  const hasNextPage = startIdx + DEFAULT_ADMIN_PAGE_SIZE < filteredRuns.length;

  const hasActiveFilters = Boolean(statusFilter || analysisIdQuery.trim());

  const handleReset = () => {
    setStatusFilter("");
    setAnalysisIdQuery("");
    setPage(1);
  };

  const totalSubmittedCount = useMemo(
    () => runs.reduce((acc, run) => acc + (run.candidates_submitted_count ?? 0), 0),
    [runs],
  );
  const completedCount = useMemo(
    () => runs.filter((r) => r.status === "COMPLETED").length,
    [runs],
  );
  const failedCount = useMemo(
    () => runs.filter((r) => r.status === "FAILED").length,
    [runs],
  );

  useEffect(() => {
    if (!selectedRun) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setSelectedRun(null);
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [selectedRun]);

  const columns: DataTableColumn<DiscoveryRunWithContext>[] = [
    {
      key: "analysis",
      header: "Analysis & Target Role",
      render: (run) => (
        <div className="min-w-[170px] max-w-[240px]">
          <p className="font-semibold text-[#141413] break-words">
            {run.role_name || run.role_id || "Analysis Run"}
          </p>
          <p className="mt-0.5 font-mono text-[10px] text-[#6b6979] truncate" title={run.analysis_id}>
            Analysis: {run.analysis_id}
          </p>
        </div>
      ),
    },
    {
      key: "model",
      header: "Embedding Model & Threshold",
      render: (run) => (
        <div className="min-w-[160px] max-w-[220px]">
          <p className="truncate font-mono text-[11px] font-medium text-[#141413]" title={run.embedding_model}>
            {run.embedding_model}
          </p>
          <p className="text-[11px] text-[#6b6979]">
            Threshold ≥ {Number(run.similarity_threshold).toFixed(2)} · Max{" "}
            {run.max_submissions ?? "—"}
          </p>
        </div>
      ),
    },
    {
      key: "submitted",
      header: "Candidates Submitted",
      render: (run) => (
        <span className="font-semibold text-[#141413] tabular-nums">
          {run.candidates_submitted_count}
        </span>
      ),
    },
    {
      key: "status",
      header: "Run Status",
      render: (run) => (
        <div className="space-y-1">
          <StatusBadge status={run.status} dot />
          {run.error_summary && (
            <p className="max-w-[200px] truncate text-[11px] text-[#8f2631]" title={run.error_summary}>
              {run.error_summary}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "started",
      header: "Started",
      render: (run) => (
        <span className="whitespace-nowrap text-xs text-[#4a4752]">
          {formatDateTime(run.started_at)}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Action",
      align: "right",
      render: (run) => (
        <Button
          type="button"
          variant="secondary"
          size="sm"
          leftIcon={<Eye className="size-3.5" aria-hidden="true" />}
          onClick={(e) => {
            e.stopPropagation();
            setSelectedRun(run);
          }}
        >
          Inspect
        </Button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Readiness Engine"
        breadcrumbs={[
          { label: "Admin", href: "/admin" },
          { label: "Readiness Engine", href: "/admin/readiness" },
          { label: "Candidate Discovery" },
        ]}
        title={
          <>
            Candidate Discovery <em className="text-[#5b3df5]">Inspection</em>
          </>
        }
        description="Read-only audit visibility into asynchronous C03 embedding discovery runs triggered from completed readiness analyses."
        actions={
          <>
            <Link
              href="/admin/candidates"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>SSKS Review Queue</span>
              <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void loadRecentDiscoveryRuns()}
              disabled={isLoading}
              leftIcon={
                <RotateCcw
                  className={`size-3.5 ${isLoading ? "animate-spin" : ""}`}
                  aria-hidden="true"
                />
              }
            >
              Refresh
            </Button>
          </>
        }
      />

      {/* Governance & Architecture Boundaries Banner */}
      <section className="rounded-[18px] border border-[#ddd2ff] bg-[#f8f6ff] p-4 space-y-2 text-xs text-[#3d24b8] sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="inline-flex items-center gap-1.5 font-semibold">
            <Sparkles className="size-4" aria-hidden="true" />
            Discovery Governance &amp; Backend Scope
          </p>
          <StatusBadge tone="violet" label="Proposals Only · Zero Readiness Credit" />
        </div>
        <p className="text-[#4a4752]">
          Candidate discovery uses cosine similarity over embeddings solely to propose unverified candidate relationships to SSKS (<code className="font-mono text-[11px]">POST /ssks/candidates/relationships</code>). Discovered candidates never award deterministic readiness credit, never bypass SSKS human review, and C03 service-key authentication issues (<code className="font-mono text-[11px]">HTTP 403</code>) remain untouched for Phase 9.
        </p>
        <p className="text-[#4a4752]">
          <strong>API Limitation:</strong> C03 provides per-analysis discovery run logs (<code className="font-mono text-[11px]">GET /readiness/analyses/&#123;analysis_id&#125;/candidate-discovery</code>) without a global runs endpoint or C03-persisted skill-pair payloads. Below lists discovery runs gathered from the latest 10 analyses or any specific analysis UUID entered.
        </p>
      </section>

      {/* Sampled Run Summary Strip */}
      <section className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-[16px] border border-[#e4dfd5] bg-white px-4 py-3 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <span className="text-[11px] font-medium text-[#6b6979] block">Sampled Runs</span>
          <span className="mt-1 font-editorial text-2xl font-semibold text-[#141413] tabular-nums">
            {runs.length}
          </span>
        </div>
        <div className="rounded-[16px] border border-[#bfe8cb] bg-[#f4fbf7] px-4 py-3">
          <span className="text-[11px] font-medium text-[#14592f] block">Completed</span>
          <span className="mt-1 font-editorial text-2xl font-semibold text-[#14592f] tabular-nums">
            {completedCount}
          </span>
        </div>
        <div className="rounded-[16px] border border-[#efc2c2] bg-[#fff8f8] px-4 py-3">
          <span className="text-[11px] font-medium text-[#842a2a] block">Failed</span>
          <span className="mt-1 font-editorial text-2xl font-semibold text-[#842a2a] tabular-nums">
            {failedCount}
          </span>
        </div>
        <div className="rounded-[16px] border border-[#e4dfd5] bg-white px-4 py-3 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <span className="text-[11px] font-medium text-[#6b6979] block">Candidates Submitted</span>
          <span className="mt-1 font-editorial text-2xl font-semibold text-[#141413] tabular-nums">
            {totalSubmittedCount}
          </span>
        </div>
      </section>

      {errorInfo && (
        <ErrorState
          variant="banner"
          title={errorInfo.title}
          message={errorInfo.message}
          action={
            errorInfo.requiresRelogin ? (
              <Link
                href="/login?next=/admin/readiness/discovery"
                className={buttonClasses({ variant: "secondary", size: "sm" })}
              >
                Sign in again
              </Link>
            ) : undefined
          }
        />
      )}

      <DataTable
        columns={columns}
        rows={pageRuns}
        getRowKey={(run) => run.id}
        isLoading={isLoading}
        loadingMessage="Inspecting candidate discovery runs..."
        error={errorInfo ? `${errorInfo.title}: ${errorInfo.message}` : null}
        errorTitle="Failed to Load Discovery Runs"
        onRetry={() => void loadRecentDiscoveryRuns()}
        emptyTitle="No candidate discovery runs recorded in sampled analyses"
        emptyDescription="Enter a specific analysis UUID or trigger Refresh after new readiness analyses execute discovery."
        emptyAction={
          hasActiveFilters ? (
            <Button type="button" variant="secondary" size="sm" onClick={handleReset}>
              Reset filters
            </Button>
          ) : undefined
        }
        onRowClick={(run) => setSelectedRun(run)}
        selectedRowKey={selectedRun?.id ?? null}
        toolbar={
          <FilterBar
            hasActiveFilters={hasActiveFilters}
            onReset={handleReset}
            resetLabel="Reset filters"
          >
            <div className="flex min-w-[260px] flex-1 items-center gap-2">
              <div className="relative flex-1">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-[#8a877f]"
                  aria-hidden="true"
                />
                <input
                  type="text"
                  value={analysisIdQuery}
                  onChange={(e) => setAnalysisIdQuery(e.target.value)}
                  placeholder="Lookup specific Analysis UUID..."
                  aria-label="Analysis UUID"
                  className="h-10 w-full rounded-[12px] border border-[#ddd7cb] bg-white pl-8 pr-3 text-xs text-[#141413] placeholder:text-[#8a877f] focus:border-[#5b3df5] focus:outline-none focus:ring-4 focus:ring-[#5b3df5]/15"
                />
              </div>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => void loadRecentDiscoveryRuns()}
                disabled={isLoading}
              >
                Lookup
              </Button>
            </div>
            <SelectFilter
              value={statusFilter}
              onChange={(val) => {
                setStatusFilter(val);
                setPage(1);
              }}
              options={RUN_STATUS_OPTIONS}
              ariaLabel="Filter by discovery run status"
            />
          </FilterBar>
        }
        footer={
          <Pagination
            page={page}
            pageSize={DEFAULT_ADMIN_PAGE_SIZE}
            totalCount={filteredRuns.length}
            itemCount={pageRuns.length}
            hasNextPage={hasNextPage}
            isLoading={isLoading}
            itemLabel="discovery runs"
            onPageChange={setPage}
          />
        }
      />

      {/* Right-Side Discovery Run Inspection Drawer */}
      {selectedRun && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-[#141413]/45 backdrop-blur-[2px]"
          role="dialog"
          aria-modal="true"
          aria-label={`Discovery run details for ${selectedRun.role_name || selectedRun.role_id || selectedRun.id}`}
          onClick={(e) => {
            if (e.target === e.currentTarget) setSelectedRun(null);
          }}
        >
          <div className="flex h-full w-full max-w-xl flex-col border-l border-[#e4dfd5] bg-[#faf8f5] shadow-2xl">
            <div className="flex items-start justify-between gap-3 border-b border-[#e4dfd5] bg-white px-5 py-4 sm:px-6">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={selectedRun.status} dot />
                  <StatusBadge tone="violet" label="Proposals Only · Zero Credit" />
                </div>
                <h3 className="font-editorial text-xl font-semibold text-[#141413] break-words">
                  {selectedRun.role_name || selectedRun.role_id || "Discovery Run Details"}
                </h3>
                <p className="font-mono text-[11px] text-[#6b6979] break-all">{selectedRun.id}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedRun(null)}
                aria-label="Close discovery run details"
                className="grid size-9 shrink-0 place-items-center rounded-full text-[#6b6979] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413] cursor-pointer"
              >
                <X className="size-4.5" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-4 sm:px-6">
              <section className="rounded-xl border border-[#e4dfd5] bg-white p-4">
                <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
                  <div className="sm:col-span-2">
                    <dt className="font-medium text-[#6b6979]">Analysis ID</dt>
                    <dd className="mt-0.5 font-mono text-[11px] text-[#141413] break-all">
                      {selectedRun.analysis_id}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Embedding Model</dt>
                    <dd className="mt-0.5 font-mono text-[11px] text-[#141413] break-all">
                      {selectedRun.embedding_model}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Similarity Threshold</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413]">
                      {Number(selectedRun.similarity_threshold).toFixed(4)}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Candidates Submitted</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413]">
                      {selectedRun.candidates_submitted_count} (cap: {selectedRun.max_submissions ?? "—"})
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Run Status</dt>
                    <dd className="mt-0.5">
                      <StatusBadge status={selectedRun.status} dot />
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Started At</dt>
                    <dd className="mt-0.5 text-[#141413]">{formatDateTime(selectedRun.started_at)}</dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Completed At</dt>
                    <dd className="mt-0.5 text-[#141413]">{formatDateTime(selectedRun.completed_at)}</dd>
                  </div>
                </dl>
              </section>

              {selectedRun.error_summary && (
                <div className="rounded-xl border border-[#f3c5ca] bg-[#fff5f6] p-4 text-xs text-[#8f2631] space-y-1">
                  <p className="inline-flex items-center gap-1.5 font-semibold">
                    <AlertCircle className="size-3.5 shrink-0" aria-hidden="true" />
                    Recorded Error Summary
                  </p>
                  <p className="font-mono text-[11px] break-words">{selectedRun.error_summary}</p>
                </div>
              )}

              <div className="rounded-xl border border-[#ddd2ff] bg-[#f8f6ff] p-4 text-xs text-[#4a4752] flex items-start gap-2">
                <Info className="size-4 shrink-0 text-[#5b3df5] mt-0.5" aria-hidden="true" />
                <span>
                  Per-pair source/target skills and cosine scores submitted to SSKS are governed in{" "}
                  <Link href="/admin/candidates" className="font-semibold text-[#5b3df5] underline">
                    Candidate Relationships
                  </Link>{" "}
                  after C03 service authentication (Phase 9) delivers them to SSKS. Discovered relationships are proposals only and never contribute readiness credit.
                </span>
              </div>
            </div>

            <div className="flex items-center justify-end border-t border-[#e4dfd5] bg-white px-5 py-3.5 sm:px-6">
              <Button type="button" variant="secondary" size="sm" onClick={() => setSelectedRun(null)}>
                Close
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
