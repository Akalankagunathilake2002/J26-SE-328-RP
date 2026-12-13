"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  Eye,
  Info,
  RotateCcw,
  Search,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";

import {
  formatAnalysisReference,
  type AnalysisHistoryItem,
  type CandidateDiscoveryRun,
} from "@/lib/readinessApi";
import {
  fetchAdminAnalyses,
  fetchAdminCandidateDiscoveryRuns,
  fetchAdminDiscoveryDiagnostics,
  fetchAdminEmbeddingConsumptionDiagnostics,
  formatReadinessAdminError,
  type DiscoveryDiagnosticsResponse,
  type EmbeddingConsumptionDiagnostics,
  type ExcludedEmbeddingSkillItem,
} from "@/lib/readinessAdminApi";
import {
  Button,
  DEFAULT_ADMIN_PAGE_SIZE,
  DataTable,
  EmptyState,
  ErrorState,
  FilterBar,
  PageHeader,
  Pagination,
  SectionHeader,
  SelectFilter,
  StatusBadge,
  buttonClasses,
  type DataTableColumn,
} from "@/components/admin/ui";

export interface DiscoveryRunWithContext extends CandidateDiscoveryRun {
  role_name?: string | null;
  role_id?: string | null;
  career_level?: string | null;
  pairs_below_threshold_count?: number | null;
}

export interface ReadinessDiscoveryViewProps {
  initialRuns?: DiscoveryRunWithContext[];
  recentAnalyses?: AnalysisHistoryItem[];
  initialError?: string | null;
  initialDiagnostics?: DiscoveryDiagnosticsResponse | null;
  initialEmbeddingDiagnostics?: EmbeddingConsumptionDiagnostics | null;
  initialEmbeddingDiagnosticsError?: string | null;
}

const EXCLUSION_REASON_OPTIONS = [
  { value: "", label: "All Exclusion Reasons" },
  { value: "MISSING_EMBEDDING", label: "Missing Embedding" },
  { value: "PENDING", label: "Pending in SSKS" },
  { value: "STALE", label: "Stale in SSKS" },
  { value: "FAILED", label: "Failed in SSKS" },
  { value: "REVISION_MISMATCH", label: "Model Revision Mismatch" },
  { value: "HASH_MISMATCH", label: "Text Hash Mismatch" },
  { value: "DIMENSION_MISMATCH", label: "Dimension Mismatch" },
  { value: "INACTIVE_OR_RETIRED", label: "Inactive / Retired" },
];

const EMBEDDING_SCOPE_OPTIONS = [
  { value: "all", label: "All Canonical Skills" },
  { value: "profiles", label: "Published Profile Skills" },
];

const RUN_STATUS_OPTIONS = [
  { value: "", label: "All Statuses" },
  { value: "COMPLETED", label: "Completed" },
  { value: "PARTIAL", label: "Partial" },
  { value: "FAILED", label: "Failed" },
  { value: "PROCESSING", label: "Processing" },
  { value: "PENDING", label: "Pending" },
];

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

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

function sanitizeDiscoveryErrorSummary(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const upper = trimmed.toUpperCase();
  if (
    upper.includes("HTTP_401") ||
    upper.includes("HTTP_403") ||
    upper.includes("REQUIRE_HR_OR_ADMIN")
  ) {
    return "Proposal submission to Shared Skill Knowledge Service (SSKS) was not authorized by service credentials. Deterministic readiness scoring remained unaffected.";
  }
  if (upper.includes("PARTIAL SUBMISSION FAILURES")) {
    return trimmed.replace(/https?:\/\/\S+|\/(?:readiness|ssks|jobs|auth)\/\S*/g, "[service]");
  }
  if (upper.includes("MAX_RETRIES_EXCEEDED") || upper.includes("TIMEOUT")) {
    return "Shared Skill Knowledge Service (SSKS) did not respond before the configured discovery timeout elapsed.";
  }
  return trimmed.replace(/https?:\/\/\S+|\/(?:readiness|ssks|jobs|auth)\/\S*/g, "[service]");
}

export function ReadinessDiscoveryView({
  initialRuns = [],
  recentAnalyses = [],
  initialError = null,
  initialDiagnostics = null,
  initialEmbeddingDiagnostics = null,
  initialEmbeddingDiagnosticsError = null,
}: ReadinessDiscoveryViewProps) {
  const [runs, setRuns] = useState<DiscoveryRunWithContext[]>(initialRuns);
  const [diagnostics, setDiagnostics] = useState<DiscoveryDiagnosticsResponse | null>(
    initialDiagnostics,
  );
  const [analyses, setAnalyses] = useState<AnalysisHistoryItem[]>(recentAnalyses);
  const [statusFilter, setStatusFilter] = useState("");
  const [selectedAnalysisOption, setSelectedAnalysisOption] = useState("");
  const [analysisIdQuery, setAnalysisIdQuery] = useState("");
  const [lookupValidationError, setLookupValidationError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [isLoading, setIsLoading] = useState(false);

  // C03 Embedding Consumption Diagnostics state
  const [embDiag, setEmbDiag] = useState<EmbeddingConsumptionDiagnostics | null>(
    initialEmbeddingDiagnostics,
  );
  const [embDiagError, setEmbDiagError] = useState<string | null>(
    initialEmbeddingDiagnosticsError,
  );
  const [embScope, setEmbScope] = useState<"all" | "profiles">("all");
  const [embReason, setEmbReason] = useState("");
  const [embPage, setEmbPage] = useState(1);
  const [embLoading, setEmbLoading] = useState(false);

  const loadEmbeddingDiagnostics = useCallback(
    async (nextScope: "all" | "profiles", nextReason: string, nextPage: number) => {
      setEmbLoading(true);
      setEmbDiagError(null);
      try {
        const res = await fetchAdminEmbeddingConsumptionDiagnostics({
          scope: nextScope,
          reason: nextReason || undefined,
          limit: DEFAULT_ADMIN_PAGE_SIZE,
          offset: (nextPage - 1) * DEFAULT_ADMIN_PAGE_SIZE,
        });
        setEmbDiag(res);
      } catch (err) {
        setEmbDiagError(
          formatReadinessAdminError(
            err,
            "Unable to load C03 embedding consumption diagnostics.",
          ).message,
        );
      } finally {
        setEmbLoading(false);
      }
    },
    [],
  );
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    requiresRelogin?: boolean;
  } | null>(() =>
    initialError
      ? { title: "Failed to Load Discovery Activity", message: initialError }
      : null,
  );
  const [selectedRun, setSelectedRun] = useState<DiscoveryRunWithContext | null>(null);

  const loadDiscoveryForAnalysis = useCallback(
    async (targetAnalysisId: string) => {
      setIsLoading(true);
      setErrorInfo(null);
      setLookupValidationError(null);
      try {
        const directRuns = await fetchAdminCandidateDiscoveryRuns(targetAnalysisId);
        const match = analyses.find((a) => a.analysis_id === targetAnalysisId);
        setRuns(
          directRuns.map((run) => ({
            ...run,
            role_name: match?.role_name || match?.roleName || null,
            role_id: match?.role_id || null,
            career_level: match?.career_level || null,
          })),
        );
        setPage(1);
      } catch (err) {
        setRuns([]);
        setErrorInfo(
          formatReadinessAdminError(
            err,
            "Unable to load candidate discovery telemetry for this analysis.",
          ),
        );
      } finally {
        setIsLoading(false);
      }
    },
    [analyses],
  );

  const loadRecentDiscoveryRuns = useCallback(async () => {
    const manualId = analysisIdQuery.trim();
    const targetId = manualId || selectedAnalysisOption;

    if (targetId) {
      if (!UUID_RE.test(targetId)) {
        setLookupValidationError(
          "Enter a valid Analysis ID (UUID) or choose a recent readiness analysis.",
        );
        return;
      }
      await loadDiscoveryForAnalysis(targetId);
      return;
    }

    setLookupValidationError(null);
    setIsLoading(true);
    setErrorInfo(null);
    try {
      const [diagRes, historyRes] = await Promise.allSettled([
        fetchAdminDiscoveryDiagnostics({
          status: statusFilter || undefined,
          limit: DEFAULT_ADMIN_PAGE_SIZE,
          offset: 0,
        }),
        fetchAdminAnalyses({ limit: DEFAULT_ADMIN_PAGE_SIZE, offset: 0 }),
      ]);
      void loadEmbeddingDiagnostics(embScope, embReason, embPage);

      if (historyRes.status === "fulfilled") {
        setAnalyses(historyRes.value.items);
      }

      if (diagRes.status === "fulfilled") {
        setDiagnostics(diagRes.value);
        setRuns(diagRes.value.items);
        setPage(1);
        return;
      }

      const history = historyRes.status === "fulfilled" ? historyRes.value : null;
      if (!history || history.items.length === 0) {
        setRuns([]);
        setPage(1);
        if (diagRes.status === "rejected") {
          setErrorInfo(
            formatReadinessAdminError(
              diagRes.reason,
              "Unable to retrieve candidate discovery activity from Career Readiness Engine (C03).",
            ),
          );
        }
        return;
      }

      const perAnalysis = await Promise.allSettled(
        history.items.map((item) => fetchAdminCandidateDiscoveryRuns(item.analysis_id)),
      );

      const collected: DiscoveryRunWithContext[] = [];
      let failedLookups = 0;
      let firstError: unknown = null;
      perAnalysis.forEach((res, idx) => {
        if (res.status === "fulfilled") {
          const item = history.items[idx];
          for (const run of res.value) {
            collected.push({
              ...run,
              role_name: item.role_name || item.roleName || null,
              role_id: item.role_id,
              career_level: item.career_level,
            });
          }
        } else {
          failedLookups += 1;
          if (!firstError) firstError = res.reason;
        }
      });

      if (collected.length === 0 && failedLookups === history.items.length && firstError) {
        setErrorInfo(
          formatReadinessAdminError(
            firstError,
            "Unable to retrieve candidate discovery activity from Career Readiness Engine (C03).",
          ),
        );
      }

      collected.sort(
        (a, b) => new Date(b.started_at).getTime() - new Date(a.started_at).getTime(),
      );
      setRuns(collected);
      setPage(1);
    } catch (err) {
      setRuns([]);
      setErrorInfo(
        formatReadinessAdminError(
          err,
          "Unable to load readiness analyses for discovery inspection.",
        ),
      );
    } finally {
      setIsLoading(false);
    }
  }, [analysisIdQuery, selectedAnalysisOption, loadDiscoveryForAnalysis]);

  const filteredRuns = useMemo(() => {
    return runs.filter((run) => {
      if (statusFilter && run.status !== statusFilter) return false;
      return true;
    });
  }, [runs, statusFilter]);

  const startIdx = (page - 1) * DEFAULT_ADMIN_PAGE_SIZE;
  const pageRuns = filteredRuns.slice(startIdx, startIdx + DEFAULT_ADMIN_PAGE_SIZE);
  const hasNextPage = startIdx + DEFAULT_ADMIN_PAGE_SIZE < filteredRuns.length;

  const hasActiveFilters = Boolean(
    statusFilter || analysisIdQuery.trim() || selectedAnalysisOption,
  );

  const handleReset = () => {
    setStatusFilter("");
    setAnalysisIdQuery("");
    setSelectedAnalysisOption("");
    setLookupValidationError(null);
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
  const partialCount = useMemo(
    () => runs.filter((r) => r.status === "PARTIAL").length,
    [runs],
  );
  const failedCount = useMemo(
    () => runs.filter((r) => r.status === "FAILED").length,
    [runs],
  );

  const recentAnalysisOptions = useMemo(() => {
    return [
      { value: "", label: "Recent Readiness Analyses (Top 10)" },
      ...analyses.map((a) => ({
        value: a.analysis_id,
        label: `${formatAnalysisReference(a.analysis_id)} · ${a.role_name || a.roleName || a.role_id}`,
      })),
    ];
  }, [analyses]);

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
      widthClassName: "w-[225px]",
      cellClassName: "max-w-[225px]",
      render: (run) => {
        const refCode = formatAnalysisReference(run.analysis_id);
        return (
          <div className="min-w-0 max-w-[215px]">
            <p className="truncate font-semibold text-[#141413]" title={run.role_name || run.role_id || refCode}>
              {run.role_name || run.role_id || "Readiness Assessment"}
            </p>
            <p className="mt-0.5 truncate font-mono text-[11px] text-[#6b6979]" title={run.analysis_id}>
              Ref {refCode}
              {run.career_level ? ` · ${run.career_level.replace(/_/g, " ")}` : ""}
            </p>
          </div>
        );
      },
    },
    {
      key: "model",
      header: "Recorded Run Parameters",
      widthClassName: "w-[215px]",
      cellClassName: "max-w-[215px]",
      render: (run) => (
        <div className="min-w-0 max-w-[205px]">
          <p
            className="truncate font-mono text-[11px] font-medium text-[#141413]"
            title={run.embedding_model}
          >
            {run.embedding_model}
          </p>
          <p className="text-[11px] text-[#6b6979]">
            Threshold ≥ {Number(run.similarity_threshold).toFixed(2)} · Limit{" "}
            {run.max_submissions ?? "—"}
          </p>
        </div>
      ),
    },
    {
      key: "submitted",
      header: "Submissions",
      widthClassName: "w-[115px]",
      cellClassName: "whitespace-nowrap",
      render: (run) => (
        <span className="font-semibold text-[#141413] tabular-nums">
          {run.candidates_submitted_count}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      widthClassName: "w-[215px]",
      cellClassName: "max-w-[215px]",
      render: (run) => {
        const safeSummary = sanitizeDiscoveryErrorSummary(run.error_summary);
        return (
          <div className="space-y-1">
            <StatusBadge status={run.status} dot />
            {safeSummary && (
              <p className="truncate text-[11px] text-[#8f2631]" title={safeSummary}>
                {safeSummary}
              </p>
            )}
          </div>
        );
      },
    },
    {
      key: "started",
      header: "Executed",
      widthClassName: "w-[135px]",
      cellClassName: "whitespace-nowrap text-xs text-[#4a4752]",
      render: (run) => formatDateTime(run.completed_at ?? run.started_at),
    },
    {
      key: "actions",
      header: "Action",
      align: "right",
      widthClassName: "w-[96px]",
      cellClassName: "whitespace-nowrap",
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

  const selectedRunSafeError = selectedRun
    ? sanitizeDiscoveryErrorSummary(selectedRun.error_summary)
    : null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Career Readiness Engine (C03)"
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
        description="Inspect embedding-based skill relationship discovery activity recorded per readiness evaluation. Discovered links are proposals only and require separate human verification."
        actions={
          <>
            <Link
              href="/admin/candidates"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>Candidate Relationship Reviews</span>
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

      {/* Governance & Architecture Boundaries */}
      <section className="space-y-2.5 rounded-[18px] border border-[#ddd2ff] bg-[#f8f6ff] p-4 text-xs text-[#3d24b8] sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="inline-flex items-center gap-1.5 font-semibold">
            <ShieldCheck className="size-4" aria-hidden="true" />
            Proposal Governance &amp; Per-Analysis Telemetry Scope
          </p>
          <StatusBadge tone="violet" label="Proposals Only · Zero Readiness Credit" />
        </div>
        <p className="leading-relaxed text-[#4a4752]">
          When enabled for a completed assessment, Candidate Discovery identifies possible links
          between unmatched student and target role skills. Discovered relationships are{" "}
          <strong className="font-semibold text-[#141413]">proposals only</strong> — they do not
          automatically become verified relationships and provide{" "}
          <strong className="font-semibold text-[#141413]">zero readiness scoring credit</strong>{" "}
          until reviewed and approved under{" "}
          <Link href="/admin/candidates" className="font-semibold text-[#5b3df5] underline">
            Candidate Relationship Reviews
          </Link>
          .
        </p>
        <p className="leading-relaxed text-[#4a4752]">
          <strong className="font-semibold text-[#141413]">Telemetry Scope:</strong> Discovery
          executions are stored only per individual readiness analysis rather than in a global log,
          and each run records aggregate submission counts alongside the exact historical threshold,
          model, and submission cap active at run time.
        </p>
      </section>

      {/* Sampled Run Summary Strip */}
      <section className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <div className="rounded-[16px] border border-[#e4dfd5] bg-white px-4 py-3 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <span className="block text-[11px] font-medium text-[#6b6979]">
            Loaded Runs ({selectedAnalysisOption || analysisIdQuery.trim() ? "Selected" : "Recent"})
          </span>
          <span className="mt-1 font-editorial text-2xl font-semibold text-[#141413] tabular-nums">
            {runs.length}
          </span>
        </div>
        <div className="rounded-[16px] border border-[#bfe8cb] bg-[#f4fbf7] px-4 py-3">
          <span className="block text-[11px] font-medium text-[#14592f]">Completed</span>
          <span className="mt-1 font-editorial text-2xl font-semibold text-[#14592f] tabular-nums">
            {completedCount}
          </span>
        </div>
        <div className="rounded-[16px] border border-[#f4dc9c] bg-[#fffaf0] px-4 py-3">
          <span className="block text-[11px] font-medium text-[#6e4500]">Partial</span>
          <span className="mt-1 font-editorial text-2xl font-semibold text-[#6e4500] tabular-nums">
            {partialCount}
          </span>
        </div>
        <div className="rounded-[16px] border border-[#efc2c2] bg-[#fff8f8] px-4 py-3">
          <span className="block text-[11px] font-medium text-[#842a2a]">Failed</span>
          <span className="mt-1 font-editorial text-2xl font-semibold text-[#842a2a] tabular-nums">
            {failedCount}
          </span>
        </div>
        <div className="rounded-[16px] border border-[#e4dfd5] bg-white px-4 py-3 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
          <span className="block text-[11px] font-medium text-[#6b6979]">
            Candidates Submitted
          </span>
          <span className="mt-1 font-editorial text-2xl font-semibold text-[#141413] tabular-nums">
            {totalSubmittedCount}
          </span>
        </div>
      </section>

      {diagnostics && (
        <section
          aria-label="Aggregated discovery telemetry"
          className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6"
        >
          <div className="rounded-[14px] border border-[#e4dfd5] bg-white px-4 py-3">
            <span className="block text-[11px] text-[#6b6979]">Pairs Evaluated</span>
            <span className="mt-1 font-editorial text-xl font-semibold text-[#141413] tabular-nums">
              {diagnostics.summary.total_pairs_evaluated}
            </span>
          </div>
          <div className="rounded-[14px] border border-[#e4dfd5] bg-white px-4 py-3">
            <span className="block text-[11px] text-[#6b6979]">Above Threshold</span>
            <span className="mt-1 font-editorial text-xl font-semibold text-[#141413] tabular-nums">
              {diagnostics.summary.total_pairs_above_threshold}
            </span>
          </div>
          <div className="rounded-[14px] border border-[#e4dfd5] bg-white px-4 py-3">
            <span className="block text-[11px] text-[#6b6979]">Filtered (&lt; Threshold)</span>
            <span className="mt-1 font-editorial text-xl font-semibold text-[#5a5663] tabular-nums">
              {diagnostics.summary.total_pairs_below_threshold}
            </span>
          </div>
          <div className="rounded-[14px] border border-[#e4dfd5] bg-white px-4 py-3">
            <span className="block text-[11px] text-[#6b6979]">Duplicates Suppressed</span>
            <span className="mt-1 font-editorial text-xl font-semibold text-[#141413] tabular-nums">
              {diagnostics.summary.total_duplicates_suppressed}
            </span>
          </div>
          <div className="rounded-[14px] border border-[#f2dec0] bg-[#fffaf2] px-4 py-3">
            <span className="block text-[11px] text-[#8a5710]">Missing Embeddings</span>
            <span className="mt-1 font-editorial text-xl font-semibold text-[#8a5710] tabular-nums">
              {diagnostics.summary.total_missing_embeddings}
            </span>
          </div>
          <div className="rounded-[14px] border border-[#f2dec0] bg-[#fffaf2] px-4 py-3">
            <span className="block text-[11px] text-[#8a5710]">Unready Embeddings</span>
            <span className="mt-1 font-editorial text-xl font-semibold text-[#8a5710] tabular-nums">
              {diagnostics.summary.total_unready_embeddings}
            </span>
          </div>
        </section>
      )}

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

      {lookupValidationError && (
        <p className="text-xs font-medium text-[#8f2631]">{lookupValidationError}</p>
      )}

      <DataTable
        columns={columns}
        rows={pageRuns}
        getRowKey={(run) => run.id}
        isLoading={isLoading}
        loadingMessage="Inspecting candidate discovery activity..."
        error={errorInfo ? `${errorInfo.title}: ${errorInfo.message}` : null}
        errorTitle="Failed to Load Discovery Activity"
        onRetry={() => void loadRecentDiscoveryRuns()}
        emptyTitle="No candidate discovery activity recorded for this selection"
        emptyDescription="Select another recent readiness analysis, enter a specific Analysis ID, or refresh after new readiness evaluations complete."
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
            <SelectFilter
              value={selectedAnalysisOption}
              onChange={(val) => {
                setSelectedAnalysisOption(val);
                setAnalysisIdQuery("");
                setLookupValidationError(null);
                if (val) {
                  void loadDiscoveryForAnalysis(val);
                }
              }}
              options={recentAnalysisOptions}
              ariaLabel="Select readiness analysis"
            />
            <div className="flex min-w-[240px] flex-1 items-center gap-2">
              <div className="relative flex-1">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-[#8a877f]"
                  aria-hidden="true"
                />
                <input
                  type="text"
                  value={analysisIdQuery}
                  onChange={(e) => {
                    setAnalysisIdQuery(e.target.value);
                    setLookupValidationError(null);
                  }}
                  placeholder="Lookup by Analysis UUID..."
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
          aria-label={`Discovery activity details for ${selectedRun.role_name || selectedRun.role_id || formatAnalysisReference(selectedRun.analysis_id)}`}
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
                <p className="text-xs text-[#6b6979]">
                  Analysis Reference:{" "}
                  <span className="font-mono font-semibold text-[#141413]">
                    {formatAnalysisReference(selectedRun.analysis_id)}
                  </span>
                </p>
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

            <div className="flex-1 space-y-4 overflow-y-auto p-5 sm:px-6">
              <section className="space-y-3 rounded-xl border border-[#e4dfd5] bg-white p-4">
                <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                  Recorded Run Configuration &amp; Execution Telemetry
                </h4>
                <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
                  <div className="sm:col-span-2">
                    <dt className="font-medium text-[#6b6979]">Associated Analysis Reference</dt>
                    <dd className="mt-0.5 font-mono text-[11px] text-[#141413] break-all">
                      {formatAnalysisReference(selectedRun.analysis_id)} ({selectedRun.analysis_id})
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Embedding Model Used</dt>
                    <dd className="mt-0.5 font-mono text-[11px] text-[#141413] break-all">
                      {selectedRun.embedding_model}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Similarity Threshold Used</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413]">
                      {Number(selectedRun.similarity_threshold).toFixed(4)}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Maximum Submissions Allowed</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413]">
                      {selectedRun.max_submissions ?? "Not recorded"}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Candidates Submitted</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413]">
                      {selectedRun.candidates_submitted_count}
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

              <section className="space-y-3 rounded-xl border border-[#e4dfd5] bg-white p-4">
                <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                  Skill &amp; Pair Diagnostic Counters
                </h4>
                <dl className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                  <div>
                    <dt className="font-medium text-[#6b6979]">Requested Skills</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413] tabular-nums">
                      {selectedRun.skills_requested_count ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Missing Embeddings</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413] tabular-nums">
                      {selectedRun.skills_missing_embedding_count ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Unready Embeddings</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413] tabular-nums">
                      {selectedRun.skills_unready_embedding_count ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Evaluated Pairs</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413] tabular-nums">
                      {selectedRun.pairs_evaluated_count ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Above Threshold</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413] tabular-nums">
                      {selectedRun.pairs_above_threshold_count ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Filtered (&lt; Threshold)</dt>
                    <dd className="mt-0.5 font-semibold text-[#5a5663] tabular-nums">
                      {selectedRun.pairs_below_threshold_count ??
                        Math.max(
                          0,
                          (selectedRun.pairs_evaluated_count ?? 0) -
                            (selectedRun.pairs_above_threshold_count ?? 0),
                        )}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Already Existed (409)</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413] tabular-nums">
                      {selectedRun.already_exists_count ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Failed Submissions</dt>
                    <dd className="mt-0.5 font-semibold text-[#8f2631] tabular-nums">
                      {selectedRun.failed_submissions_count ?? 0}
                    </dd>
                  </div>
                </dl>
              </section>

              {selectedRunSafeError && (
                <div className="space-y-1 rounded-xl border border-[#f3c5ca] bg-[#fff5f6] p-4 text-xs text-[#8f2631]">
                  <p className="inline-flex items-center gap-1.5 font-semibold">
                    <AlertCircle className="size-3.5 shrink-0" aria-hidden="true" />
                    Recorded Run Outcome Diagnostic
                  </p>
                  <p className="leading-relaxed">{selectedRunSafeError}</p>
                </div>
              )}

              <section className="space-y-2 rounded-xl border border-[#ddd2ff] bg-[#f8f6ff] p-4 text-xs text-[#4a4752]">
                <p className="inline-flex items-center gap-1.5 font-semibold text-[#3d24b8]">
                  <Sparkles className="size-3.5" aria-hidden="true" />
                  Candidate Proposal Details &amp; Human Review
                </p>
                <p className="leading-relaxed">
                  The Career Readiness Engine (C03) persists aggregate execution telemetry above
                  (counts, model, historical threshold, and status) and does not duplicate individual
                  skill-pair proposal rows locally. Submitted proposals are governed exclusively by
                  human reviewers in{" "}
                  <Link href="/admin/candidates" className="font-semibold text-[#5b3df5] underline">
                    Candidate Relationship Reviews
                  </Link>{" "}
                  before any scoring credit is permitted.
                </p>
              </section>

              <div className="flex items-start gap-2 rounded-xl border border-[#e4dfd5] bg-white p-3.5 text-[11px] text-[#6b6979]">
                <Info className="mt-0.5 size-3.5 shrink-0 text-[#5b3df5]" aria-hidden="true" />
                <span>
                  Values shown above reflect the exact threshold and submission limit recorded on
                  this run, independent of subsequent updates to Readiness Engine Settings.
                </span>
              </div>
            </div>

            <div className="flex items-center justify-between border-t border-[#e4dfd5] bg-white px-5 py-3.5 sm:px-6">
              <Link
                href={`/admin/candidates?source_reference=${encodeURIComponent(selectedRun.analysis_id)}`}
                className={buttonClasses({ variant: "secondary", size: "sm" })}
              >
                <span>Open Relationship Reviews</span>
                <ArrowRight className="size-3.5" aria-hidden="true" />
              </Link>
              <Button type="button" variant="secondary" size="sm" onClick={() => setSelectedRun(null)}>
                Close
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* C03 Embedding Consumption Health & Excluded Skills */}
      <section className="space-y-4 rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <SectionHeader
            title="C03 Embedding Consumption & Excluded Skills"
            description="Inspect which canonical skills C03 can consume for semantic candidate discovery and why incompatible or unready skills are excluded."
          />
          <Link
            href="/admin/knowledge"
            className={buttonClasses({ variant: "secondary", size: "sm" })}
          >
            <span>Manage Embeddings in SSKS</span>
            <ArrowRight className="size-3.5" aria-hidden="true" />
          </Link>
        </div>

        {embDiagError ? (
          <ErrorState
            title="C03 embedding consumption diagnostics unavailable"
            message={embDiagError}
            onRetry={() => void loadEmbeddingDiagnostics(embScope, embReason, embPage)}
          />
        ) : embDiag === null ? (
          <p className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-4 text-xs text-[#6b6979]">
            Embedding consumption diagnostics were not loaded.
          </p>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
              <div className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="block text-[11px] text-[#6b6979]">Relevant</span>
                <span className="mt-1 font-editorial text-lg font-semibold text-[#141413] tabular-nums">
                  {embDiag.total_relevant_skills}
                </span>
              </div>
              <div className="rounded-xl border border-[#bfe8cb] bg-[#f4fbf7] p-3">
                <span className="block text-[11px] text-[#14592f]">READY</span>
                <span className="mt-1 font-editorial text-lg font-semibold text-[#14592f] tabular-nums">
                  {embDiag.ready_compatible_count}
                </span>
              </div>
              <div className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="block text-[11px] text-[#6b6979]">Missing</span>
                <span className="mt-1 font-editorial text-lg font-semibold text-[#141413] tabular-nums">
                  {embDiag.missing_embedding_count}
                </span>
              </div>
              <div className="rounded-xl border border-[#f2dec0] bg-[#fffaf2] p-3">
                <span className="block text-[11px] text-[#8a5710]">Pending</span>
                <span className="mt-1 font-editorial text-lg font-semibold text-[#8a5710] tabular-nums">
                  {embDiag.pending_count}
                </span>
              </div>
              <div className="rounded-xl border border-[#f2dec0] bg-[#fffaf2] p-3">
                <span className="block text-[11px] text-[#8a5710]">Stale</span>
                <span className="mt-1 font-editorial text-lg font-semibold text-[#8a5710] tabular-nums">
                  {embDiag.stale_count}
                </span>
              </div>
              <div className="rounded-xl border border-[#efc2c2] bg-[#fff8f8] p-3">
                <span className="block text-[11px] text-[#842a2a]">Failed</span>
                <span className="mt-1 font-editorial text-lg font-semibold text-[#842a2a] tabular-nums">
                  {embDiag.failed_count}
                </span>
              </div>
              <div className="rounded-xl border border-[#efc2c2] bg-[#fff8f8] p-3">
                <span className="block text-[11px] text-[#842a2a]">Rev / Hash</span>
                <span className="mt-1 font-editorial text-lg font-semibold text-[#842a2a] tabular-nums">
                  {embDiag.revision_mismatch_count + embDiag.hash_mismatch_count}
                </span>
              </div>
              <div className="rounded-xl border border-[#efebe3] bg-[#faf8f5] p-3">
                <span className="block text-[11px] text-[#6b6979]">Dim / Inactive</span>
                <span className="mt-1 font-editorial text-lg font-semibold text-[#141413] tabular-nums">
                  {embDiag.dimension_mismatch_count + embDiag.inactive_or_retired_count}
                </span>
              </div>
            </div>

            <FilterBar>
              <SelectFilter
                value={embScope}
                onChange={(val) => {
                  const nextScope = val === "profiles" ? "profiles" : "all";
                  setEmbScope(nextScope);
                  setEmbPage(1);
                  void loadEmbeddingDiagnostics(nextScope, embReason, 1);
                }}
                options={EMBEDDING_SCOPE_OPTIONS}
                ariaLabel="Filter embedding consumption scope"
              />
              <SelectFilter
                value={embReason}
                onChange={(val) => {
                  setEmbReason(val);
                  setEmbPage(1);
                  void loadEmbeddingDiagnostics(embScope, val, 1);
                }}
                options={EXCLUSION_REASON_OPTIONS}
                ariaLabel="Filter by exclusion reason"
              />
            </FilterBar>

            {embDiag.excluded_skills.length === 0 ? (
              <EmptyState
                title="No excluded skills in this view"
                description="All skills matching the selected scope and filter have READY, 384-dimensional, hash-compatible embeddings."
              />
            ) : (
              <DataTable<ExcludedEmbeddingSkillItem>
                columns={[
                  {
                    key: "skill",
                    header: "Canonical Skill",
                    widthClassName: "w-[220px]",
                    render: (row) => (
                      <div>
                        <p className="font-semibold text-[#141413]">{row.preferred_name}</p>
                        <p className="font-mono text-[11px] text-[#6b6979]">{row.skill_id}</p>
                      </div>
                    ),
                  },
                  {
                    key: "reason",
                    header: "Exclusion Reason",
                    widthClassName: "w-[170px]",
                    render: (row) => (
                      <StatusBadge
                        tone={
                          row.exclusion_reason === "FAILED" ||
                          row.exclusion_reason === "DIMENSION_MISMATCH"
                            ? "danger"
                            : "warning"
                        }
                        label={row.exclusion_reason}
                        dot
                      />
                    ),
                  },
                  {
                    key: "sync",
                    header: "SSKS Status",
                    widthClassName: "w-[120px]",
                    render: (row) => (
                      <span className="font-mono text-xs text-[#4a4752]">
                        {row.sync_status ?? "MISSING"}
                      </span>
                    ),
                  },
                  {
                    key: "detail",
                    header: "Diagnostic Explanation",
                    render: (row) => (
                      <span className="text-xs text-[#4a4752]">{row.exclusion_detail}</span>
                    ),
                  },
                ]}
                rows={embDiag.excluded_skills}
                getRowKey={(row) => row.skill_id}
                isLoading={embLoading}
              />
            )}

            {embDiag.excluded_total > DEFAULT_ADMIN_PAGE_SIZE && (
              <Pagination
                page={embPage}
                pageSize={DEFAULT_ADMIN_PAGE_SIZE}
                totalCount={embDiag.excluded_total}
                itemCount={embDiag.excluded_skills.length}
                hasNextPage={embPage * DEFAULT_ADMIN_PAGE_SIZE < embDiag.excluded_total}
                isLoading={embLoading}
                itemLabel="excluded skills"
                onPageChange={(next) => {
                  setEmbPage(next);
                  void loadEmbeddingDiagnostics(embScope, embReason, next);
                }}
              />
            )}
          </div>
        )}
      </section>
    </div>
  );
}
