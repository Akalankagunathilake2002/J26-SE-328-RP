"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AlertCircle, ArrowRight, Eye, RotateCcw, Sparkles } from "lucide-react";

import {
  analyzeCandidateEntitiesBatch,
  fetchLatestCandidateEntityAnalysis,
  fetchSsksCandidateEntitiesPage,
  fetchSsksDomains,
  fetchSsksSettings,
  fetchSsksSources,
  type CandidateAnalysisItem,
  type CandidateEntityItem,
  type CandidateEntityType,
  type CandidateResolutionOutcome,
  type CandidateReviewStatus,
  type DomainItem,
  type KnowledgeSourceItem,
  type PaginatedListResult,
} from "@/lib/ssksApi";
import {
  Button,
  DEFAULT_ADMIN_PAGE_SIZE,
  DataTable,
  FilterBar,
  PageHeader,
  Pagination,
  SearchInput,
  SelectFilter,
  StatusBadge,
  buttonClasses,
  type DataTableColumn,
} from "@/components/admin/ui";
import {
  MAX_AI_BATCH_SIZE,
  buildBatchAnalysisSummaryMessage,
  extractEntityAnalysisMaxBatchSize,
  formatAiAnalysisStatusLabel,
  formatAiOutcomeLabel,
  formatResolutionOutcomeLabel,
  formatReviewStatusLabel,
  formatShortDate,
  formatSsksReviewError,
  getNormalizationContext,
  isCandidateEligibleForAnalysis,
} from "./candidateEntityHelpers";
import { CandidateEntityDetailPanel } from "./CandidateEntityDetailPanel";

export type StatusSectionFilter = "PENDING" | "APPROVED" | "REJECTED" | "ALL";

export interface CandidateEntityReviewViewProps {
  initialPage?: PaginatedListResult<CandidateEntityItem>;
  initialCandidates?: CandidateEntityItem[];
  initialDomains?: DomainItem[];
  initialSources?: KnowledgeSourceItem[];
  initialError?: string | null;
  onPendingCountChange?: (count: number) => void;
}

const ENTITY_TYPE_FILTER_OPTIONS = [
  { value: "", label: "All Types" },
  { value: "SKILL", label: "SKILL" },
  { value: "ROLE", label: "ROLE" },
];

const OUTCOME_FILTER_OPTIONS = [
  { value: "", label: "All Resolutions" },
  { value: "NEW_CANONICAL", label: "New Canonical" },
  { value: "MAPPED_EXISTING", label: "Mapped Existing" },
  { value: "REJECTED", label: "Rejected" },
];

export function CandidateEntityReviewView({
  initialPage,
  initialCandidates,
  initialDomains,
  initialSources,
  initialError = null,
  onPendingCountChange,
}: CandidateEntityReviewViewProps) {
  const seedItems = initialPage?.items ?? initialCandidates ?? [];
  const hasSeedData = Boolean(initialPage || initialCandidates !== undefined);

  const [statusTab, setStatusTab] = useState<StatusSectionFilter>("PENDING");
  const [entityTypeFilter, setEntityTypeFilter] = useState<"" | CandidateEntityType>("");
  const [outcomeFilter, setOutcomeFilter] = useState<"" | CandidateResolutionOutcome>("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [reviewedAfter, setReviewedAfter] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_ADMIN_PAGE_SIZE);

  const [candidates, setCandidates] = useState<CandidateEntityItem[]>(seedItems);
  const [totalCount, setTotalCount] = useState<number | null>(initialPage?.totalCount ?? null);
  const [hasNextPage, setHasNextPage] = useState<boolean>(initialPage?.hasNextPage ?? false);
  const [domains, setDomains] = useState<DomainItem[]>(initialDomains ?? []);
  const [sources, setSources] = useState<KnowledgeSourceItem[]>(initialSources ?? []);
  const [isLoading, setIsLoading] = useState<boolean>(!hasSeedData && !initialError);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    requiresRelogin?: boolean;
  } | null>(() =>
    initialError
      ? {
          title: "Failed to Load Candidate Entities",
          message: initialError,
        }
      : null,
  );
  const [notification, setNotification] = useState<{
    type: "success" | "error" | "warning";
    message: string;
  } | null>(null);
  const [selectedCandidate, setSelectedCandidate] = useState<CandidateEntityItem | null>(null);
  const [selectedForAnalysis, setSelectedForAnalysis] = useState<string[]>([]);
  const [maxBatchSize, setMaxBatchSize] = useState<number>(MAX_AI_BATCH_SIZE);
  const [analysesByCandidateId, setAnalysesByCandidateId] = useState<
    Record<string, CandidateAnalysisItem | null>
  >({});
  const [isAnalyzingBatch, setIsAnalyzingBatch] = useState(false);
  const [analyzingSingleId, setAnalyzingSingleId] = useState<string | null>(null);

  const skipInitialFetchRef = useRef<boolean>(hasSeedData && !initialError);
  const requestSeqRef = useRef(0);

  // Domain display lives inside CandidateEntityDetailPanel via domains prop rather than a queue column.
  // Debounce search text before hitting the SSKS filter query endpoint.
  useEffect(() => {
    const timer = setTimeout(() => {
      const next = searchInput.trim();
      setDebouncedSearch((prev) => {
        if (prev !== next) {
          setPage(1);
        }
        return next;
      });
    }, 250);
    return () => clearTimeout(timer);
  }, [searchInput]);

  // Lazy-load active domains and knowledge sources if not provided by SSR.
  useEffect(() => {
    let active = true;
    if (!initialDomains || initialDomains.length === 0) {
      fetchSsksDomains({ status: "ACTIVE" })
        .then((res) => {
          if (active) setDomains(res);
        })
        .catch(() => {});
    }
    if (!initialSources || initialSources.length === 0) {
      fetchSsksSources({ limit: 100 })
        .then((res) => {
          if (active) setSources(res);
        })
        .catch(() => {});
    }
    fetchSsksSettings()
      .then((res) => {
        if (!active) return;
        const nextLimit = extractEntityAnalysisMaxBatchSize(res);
        setMaxBatchSize(nextLimit);
        setSelectedForAnalysis((prev) => (prev.length > nextLimit ? prev.slice(0, nextLimit) : prev));
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [initialDomains, initialSources]);

  const fetchQueue = useCallback(async () => {
    const reviewStatus: CandidateReviewStatus | undefined =
      statusTab === "ALL" ? undefined : statusTab;
    const reviewedAfterIso = reviewedAfter
      ? new Date(`${reviewedAfter}T00:00:00Z`).toISOString()
      : undefined;

    return fetchSsksCandidateEntitiesPage({
      limit: pageSize,
      offset: (page - 1) * pageSize,
      review_status: reviewStatus,
      entity_type: entityTypeFilter || undefined,
      resolution_outcome: outcomeFilter || undefined,
      source_component: sourceFilter.trim() || undefined,
      search: debouncedSearch || undefined,
      reviewed_after: reviewedAfterIso,
    });
  }, [
    statusTab,
    page,
    pageSize,
    entityTypeFilter,
    outcomeFilter,
    sourceFilter,
    debouncedSearch,
    reviewedAfter,
  ]);

  const reportPendingIfUnfiltered = useCallback(
    (res: PaginatedListResult<CandidateEntityItem>) => {
      if (
        statusTab === "PENDING" &&
        page === 1 &&
        !entityTypeFilter &&
        !outcomeFilter &&
        !sourceFilter &&
        !debouncedSearch &&
        !reviewedAfter &&
        onPendingCountChange
      ) {
        onPendingCountChange(res.totalCount ?? res.items.length);
      }
    },
    [
      statusTab,
      page,
      entityTypeFilter,
      outcomeFilter,
      sourceFilter,
      debouncedSearch,
      reviewedAfter,
      onPendingCountChange,
    ],
  );

  const loadCandidates = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    setIsLoading(true);
    setErrorInfo(null);
    try {
      const res = await fetchQueue();
      if (seq !== requestSeqRef.current) return;
      setCandidates(res.items);
      setTotalCount(res.totalCount);
      setHasNextPage(res.hasNextPage);
      reportPendingIfUnfiltered(res);
    } catch (caught) {
      if (seq !== requestSeqRef.current) return;
      const formatted = formatSsksReviewError(caught);
      setCandidates([]);
      setTotalCount(null);
      setHasNextPage(false);
      setErrorInfo({
        title: formatted.title,
        message: formatted.message,
        requiresRelogin: formatted.requiresRelogin,
      });
    } finally {
      if (seq === requestSeqRef.current) {
        setIsLoading(false);
      }
    }
  }, [fetchQueue, reportPendingIfUnfiltered]);

  useEffect(() => {
    if (skipInitialFetchRef.current) {
      skipInitialFetchRef.current = false;
      return;
    }

    let active = true;
    const seq = ++requestSeqRef.current;
    const run = async () => {
      await Promise.resolve();
      if (!active || seq !== requestSeqRef.current) return;
      setIsLoading(true);
      setErrorInfo(null);
      try {
        const res = await fetchQueue();
        if (!active || seq !== requestSeqRef.current) return;
        setCandidates(res.items);
        setTotalCount(res.totalCount);
        setHasNextPage(res.hasNextPage);
        reportPendingIfUnfiltered(res);
      } catch (caught) {
        if (!active || seq !== requestSeqRef.current) return;
        const formatted = formatSsksReviewError(caught);
        setCandidates([]);
        setTotalCount(null);
        setHasNextPage(false);
        setErrorInfo({
          title: formatted.title,
          message: formatted.message,
          requiresRelogin: formatted.requiresRelogin,
        });
      } finally {
        if (active && seq === requestSeqRef.current) setIsLoading(false);
      }
    };
    void run();
    return () => {
      active = false;
    };
  }, [fetchQueue, reportPendingIfUnfiltered]);

  const handleResetFilters = () => {
    setEntityTypeFilter("");
    setOutcomeFilter("");
    setSourceFilter("");
    setSearchInput("");
    setDebouncedSearch("");
    setReviewedAfter("");
    setPage(1);
  };

  const handleResolved = (updated: CandidateEntityItem) => {
    const label =
      updated.resolution_outcome === "NEW_CANONICAL"
        ? `Created canonical entity ${updated.canonical_id} (${updated.canonical_preferred_name || updated.resolved_name}) for "${updated.submitted_name}".`
        : updated.resolution_outcome === "MAPPED_EXISTING"
          ? `Mapped "${updated.submitted_name}" to existing canonical ${updated.canonical_id} (${updated.canonical_preferred_name || updated.resolved_name}).`
          : `Rejected candidate "${updated.submitted_name}".`;

    setSelectedForAnalysis((prev) => prev.filter((id) => id !== updated.candidate_entity_id));
    setNotification({ type: "success", message: label });
    void loadCandidates();
  };

  // Lazy-load latest AI analysis status for visible candidates so the queue shows advisory indicators.
  useEffect(() => {
    if (candidates.length === 0) return;
    let active = true;
    const missingIds = candidates
      .map((c) => c.candidate_entity_id)
      .filter((id) => !(id in analysesByCandidateId));
    if (missingIds.length === 0) return;

    const loadVisibleAnalyses = async () => {
      const entries = await Promise.all(
        missingIds.map(async (id) => {
          try {
            const latest = await fetchLatestCandidateEntityAnalysis(id);
            return [id, latest] as const;
          } catch {
            return [id, null] as const;
          }
        }),
      );
      if (!active) return;
      setAnalysesByCandidateId((prev) => {
        const next = { ...prev };
        for (const [id, latest] of entries) {
          next[id] = latest;
        }
        return next;
      });
    };

    void loadVisibleAnalyses();
    return () => {
      active = false;
    };
  }, [candidates, analysesByCandidateId]);

  const toggleCandidateForAnalysis = (candidateId: string) => {
    setSelectedForAnalysis((prev) => {
      if (prev.includes(candidateId)) {
        return prev.filter((id) => id !== candidateId);
      }
      if (prev.length >= maxBatchSize) {
        return prev;
      }
      return [...prev, candidateId];
    });
  };

  const runAiAnalysis = async (candidateIds: string[], opts?: { isSingle?: boolean }) => {
    const isSingle = Boolean(opts?.isSingle);
    if (candidateIds.length === 0 || isAnalyzingBatch) return;
    setIsAnalyzingBatch(true);
    if (isSingle) setAnalyzingSingleId(candidateIds[0]);
    try {
      const res = await analyzeCandidateEntitiesBatch(candidateIds.slice(0, maxBatchSize));
      setAnalysesByCandidateId((prev) => {
        const next = { ...prev };
        for (const item of res.results) {
          if (item.analysis) {
            next[item.candidate_entity_id] = item.analysis;
          }
        }
        return next;
      });
      if (!isSingle) {
        setSelectedForAnalysis([]);
      }
      setNotification({
        type: res.quota_exhausted || res.failed_count > 0 ? "warning" : "success",
        message: buildBatchAnalysisSummaryMessage(res),
      });
    } catch (caught) {
      // Refresh the configured batch limit if the setting changed after page load.
      const status = (caught as { status?: number } | null)?.status;
      if (status === 422) {
        fetchSsksSettings()
          .then((settingsRes) => {
            const nextLimit = extractEntityAnalysisMaxBatchSize(settingsRes);
            setMaxBatchSize(nextLimit);
            setSelectedForAnalysis((prev) =>
              prev.length > nextLimit ? prev.slice(0, nextLimit) : prev,
            );
          })
          .catch(() => {});
      }
      const formatted = formatSsksReviewError(caught);
      setNotification({
        type: "error",
        message: `${formatted.title}: ${formatted.message}`,
      });
    } finally {
      setIsAnalyzingBatch(false);
      setAnalyzingSingleId(null);
    }
  };

  const isUnfilteredPending =
    statusTab === "PENDING" &&
    !entityTypeFilter &&
    !outcomeFilter &&
    !sourceFilter &&
    !debouncedSearch &&
    !reviewedAfter;

  const pendingIndicatorLabel =
    isUnfilteredPending && !errorInfo
      ? totalCount !== null
        ? `${totalCount}`
        : hasNextPage
          ? `${candidates.length}+`
          : `${candidates.length}`
      : null;

  const hasActiveFilters = Boolean(
    entityTypeFilter || outcomeFilter || sourceFilter || debouncedSearch || reviewedAfter || searchInput,
  );

  const columns: DataTableColumn<CandidateEntityItem>[] = [
    {
      key: "select_ai",
      header: `AI (${selectedForAnalysis.length}/${maxBatchSize})`,
      cellClassName: "w-14 text-center",
      render: (cand) => {
        const eligible = isCandidateEligibleForAnalysis(cand);
        const checked = selectedForAnalysis.includes(cand.candidate_entity_id);
        const disabled =
          !eligible ||
          isAnalyzingBatch ||
          (!checked && selectedForAnalysis.length >= maxBatchSize);
        return (
          <input
            type="checkbox"
            checked={checked}
            disabled={disabled}
            aria-label={`Select ${cand.submitted_name} for AI analysis`}
            title={
              !eligible
                ? "Only non-quarantined PENDING candidates can be analysed"
                : !checked && selectedForAnalysis.length >= maxBatchSize
                  ? `Maximum ${maxBatchSize} candidates per batch`
                  : "Select for AI analysis"
            }
            onClick={(e) => e.stopPropagation()}
            onChange={() => toggleCandidateForAnalysis(cand.candidate_entity_id)}
            className="size-4 rounded border-[#d8d3c8] text-[#5b3df5] focus:ring-[#5b3df5] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
          />
        );
      },
    },
    {
      key: "submitted_name",
      header: "Proposed Entity",
      render: (cand) => {
        const normCtx = getNormalizationContext(cand.normalization_context);
        const hasSuggestions = Boolean(normCtx?.suggestions && normCtx.suggestions.length > 0);
        const hasRetiredNotice = Boolean(normCtx?.retired_canonical_match);
        return (
          <div className="min-w-[180px] max-w-[260px]">
            <p className="font-semibold text-[#141413] break-words">{cand.submitted_name}</p>
            <p className="mt-0.5 font-mono text-[11px] text-[#6b6979] truncate" title={cand.candidate_entity_id}>
              {cand.candidate_entity_id}
            </p>
            <div className="mt-1 flex flex-wrap items-center gap-1">
              {cand.proposed_skill_type && (
                <StatusBadge tone="neutral" label={cand.proposed_skill_type} />
              )}
              {hasSuggestions && (
                <StatusBadge tone="warning" label={`${normCtx?.suggestions?.length} hint(s)`} />
              )}
              {hasRetiredNotice && <StatusBadge tone="warning" label="Retired match context" />}
            </div>
          </div>
        );
      },
    },
    {
      key: "entity_type",
      header: "Type",
      cellClassName: "whitespace-nowrap",
      render: (cand) => (
        <StatusBadge tone={cand.entity_type === "SKILL" ? "violet" : "blue"} label={cand.entity_type} />
      ),
    },
    {
      key: "source",
      header: "Source & Provenance",
      cellClassName: "max-w-[175px]",
      render: (cand) => (
        <div className="min-w-[110px] max-w-[165px]">
          <div className="flex items-center gap-1.5">
            <span className="truncate font-medium text-[#141413]">
              {cand.source_component || "—"}
            </span>
            <span className="inline-flex shrink-0 min-w-5 items-center justify-center rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#4a4752]">
              {cand.submission_count}
            </span>
          </div>
          {cand.source_reference && (
            <span
              className="mt-0.5 block max-w-[155px] truncate font-mono text-[11px] text-[#6b6979]"
              title={cand.source_reference}
            >
              {cand.source_reference}
            </span>
          )}
        </div>
      ),
    },
    {
      key: "submitted_at",
      header: "Submitted",
      cellClassName: "whitespace-nowrap",
      render: (cand) => (
        <span className="whitespace-nowrap text-xs text-[#4a4752]">
          {formatShortDate(cand.created_at)}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status & Resolution",
      cellClassName: "max-w-[190px]",
      render: (cand) => (
        <div className="min-w-[125px] max-w-[180px] space-y-1">
          <StatusBadge
            status={cand.review_status}
            label={formatReviewStatusLabel(cand.review_status)}
            dot
          />
          {cand.resolution_outcome && (
            <div>
              <p className="truncate text-[11px] font-medium text-[#141413]">
                {formatResolutionOutcomeLabel(cand.resolution_outcome)}
              </p>
              {(cand.canonical_id || cand.matched_entity_id) && (
                <p
                  className="truncate font-mono text-[10px] text-[#6b6979]"
                  title={`${cand.canonical_id || cand.matched_entity_id}${cand.canonical_preferred_name ? ` · ${cand.canonical_preferred_name}` : ""}`}
                >
                  {cand.canonical_id || cand.matched_entity_id}
                  {cand.canonical_preferred_name ? ` · ${cand.canonical_preferred_name}` : ""}
                </p>
              )}
            </div>
          )}
        </div>
      ),
    },
    {
      key: "ai_analysis",
      header: "AI Advisory",
      cellClassName: "max-w-[175px]",
      render: (cand) => {
        const latest = analysesByCandidateId[cand.candidate_entity_id];
        const statusLabel = formatAiAnalysisStatusLabel(latest);
        const tone =
          statusLabel === "Analysed"
            ? "success"
            : statusLabel === "Analysis Failed"
              ? "danger"
              : statusLabel === "Analysis Pending"
                ? "warning"
                : "neutral";
        return (
          <div className="space-y-1">
            <StatusBadge tone={tone} label={statusLabel} />
            {latest?.analysis_status === "COMPLETED" && latest.recommended_outcome && (
              <p className="text-[11px] font-medium text-[#4527d4]">
                {formatAiOutcomeLabel(latest.recommended_outcome)}
              </p>
            )}
          </div>
        );
      },
    },
    {
      key: "actions",
      header: "Action",
      align: "right",
      cellClassName: "whitespace-nowrap",
      render: (cand) => {
        const eligible = isCandidateEligibleForAnalysis(cand);
        const isSingleRunning = analyzingSingleId === cand.candidate_entity_id;
        return (
          <div className="inline-flex items-center gap-1.5">
            {eligible && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={isAnalyzingBatch}
                leftIcon={
                  <Sparkles
                    className={`size-3.5 ${isSingleRunning ? "animate-pulse text-[#5b3df5]" : ""}`}
                    aria-hidden="true"
                  />
                }
                onClick={(e) => {
                  e.stopPropagation();
                  void runAiAnalysis([cand.candidate_entity_id], { isSingle: true });
                }}
              >
                {isSingleRunning ? "Analysing..." : "Analyse"}
              </Button>
            )}
            <Button
              type="button"
              variant={cand.review_status === "PENDING" ? "primary" : "secondary"}
              size="sm"
              leftIcon={<Eye className="size-3.5" aria-hidden="true" />}
              onClick={(e) => {
                e.stopPropagation();
                setSelectedCandidate(cand);
              }}
            >
              {cand.review_status === "PENDING" ? "Review" : "Inspect"}
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[
          { label: "Admin", href: "/admin" },
          { label: "Candidate Reviews" },
          { label: "Candidate Entities" },
        ]}
        title={
          <>
            Candidate <em className="text-[#5b3df5]">Entity Review</em>
          </>
        }
        description="Curate unknown skill and role proposals from C01, C02, and admin staff. Only canonical IDs produced after admin approval enter taxonomy normalization."
        actions={
          <>
            <Link
              href="/admin/candidates"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>Relationship Reviews</span>
              <ArrowRight className="size-3.5 text-[#6b6979]" aria-hidden="true" />
            </Link>
            <Button
              type="button"
              variant="primary"
              size="sm"
              onClick={() => void runAiAnalysis(selectedForAnalysis)}
              disabled={selectedForAnalysis.length === 0 || isAnalyzingBatch}
              leftIcon={<Sparkles className="size-3.5" aria-hidden="true" />}
            >
              {isAnalyzingBatch
                ? "Analysing..."
                : `Analyse Pending Candidates (${selectedForAnalysis.length}/${maxBatchSize})`}
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void loadCandidates()}
              disabled={isLoading}
              leftIcon={
                <RotateCcw
                  className={`size-3.5 ${isLoading ? "animate-spin" : ""}`}
                  aria-hidden="true"
                />
              }
            >
              Refresh Queue
            </Button>
          </>
        }
      />

      {notification && (
        <div
          className={`flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-xs font-medium ${
            notification.type === "success"
              ? "border-[#cce4d8] bg-[#f4fbf7] text-[#1f6246]"
              : notification.type === "warning"
                ? "border-[#f2d29b] bg-[#fffbf0] text-[#7b5812]"
                : "border-[#f3c5ca] bg-[#fff5f6] text-[#8f2631]"
          }`}
        >
          <span>{notification.message}</span>
          <button
            type="button"
            onClick={() => setNotification(null)}
            className="font-semibold underline cursor-pointer shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {errorInfo?.requiresRelogin && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#f3c5ca] bg-[#fff5f6] px-4 py-3 text-xs text-[#8f2631]">
          <div className="flex items-center gap-2">
            <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
            <span>
              <strong className="font-semibold">{errorInfo.title}:</strong> {errorInfo.message}
            </span>
          </div>
          <Link
            href="/login?next=/admin/candidates/entities"
            className="font-semibold underline hover:text-[#141413]"
          >
            Sign in again
          </Link>
        </div>
      )}

      {/* Status Section Tabs */}
      <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-[#e4dfd5] bg-[#faf8f5] p-1.5">
        {(
          [
            { id: "PENDING", label: "Pending" },
            { id: "APPROVED", label: "Approved" },
            { id: "REJECTED", label: "Rejected" },
            { id: "ALL", label: "All Candidates" },
          ] as const
        ).map((tab) => {
          const active = statusTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => {
                setStatusTab(tab.id);
                if (tab.id === "PENDING") setOutcomeFilter("");
                setPage(1);
              }}
              className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors cursor-pointer ${
                active
                  ? "bg-white text-[#141413] font-semibold shadow-xs border border-[#e4dfd5]"
                  : "text-[#6b6979] hover:text-[#141413] hover:bg-white/60 border border-transparent"
              }`}
            >
              <span>{tab.label}</span>
              {tab.id === "PENDING" && pendingIndicatorLabel !== null && (
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums ${
                    active ? "bg-[#f4f1ff] text-[#4527d4]" : "bg-[#efebe3] text-[#4a4752]"
                  }`}
                >
                  {pendingIndicatorLabel}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Paginated Candidate Entities Table */}
      <DataTable
        columns={columns}
        rows={candidates}
        getRowKey={(cand) => cand.candidate_entity_id}
        isLoading={isLoading}
        loadingMessage="Loading candidate entities..."
        error={errorInfo ? `${errorInfo.title}: ${errorInfo.message}` : null}
        errorTitle="Failed to Load Candidate Entities"
        onRetry={() => void loadCandidates()}
        emptyTitle={`No ${statusTab === "ALL" ? "" : statusTab.toLowerCase()} candidate entities found`}
        emptyDescription="Try clearing your search or changing filters to view candidates from other sources or states."
        emptyAction={
          hasActiveFilters ? (
            <Button type="button" variant="secondary" size="sm" onClick={handleResetFilters}>
              Clear All Filters
            </Button>
          ) : undefined
        }
        onRowClick={(cand) => setSelectedCandidate(cand)}
        selectedRowKey={selectedCandidate?.candidate_entity_id ?? null}
        toolbar={
          <FilterBar
            hasActiveFilters={hasActiveFilters}
            onReset={handleResetFilters}
            resetLabel="Reset filters"
          >
            <SearchInput
              value={searchInput}
              onChange={(val) => setSearchInput(val)}
              placeholder="Search name, canonical ID, or UUID..."
              ariaLabel="Search candidate entities"
            />
            <SelectFilter
              value={entityTypeFilter}
              onChange={(val) => {
                setEntityTypeFilter(val as "" | CandidateEntityType);
                setPage(1);
              }}
              options={ENTITY_TYPE_FILTER_OPTIONS}
              ariaLabel="Filter by entity type"
            />
            <SelectFilter
              value={outcomeFilter}
              onChange={(val) => {
                setOutcomeFilter(val as "" | CandidateResolutionOutcome);
                setPage(1);
              }}
              options={OUTCOME_FILTER_OPTIONS}
              ariaLabel="Filter by resolution outcome"
            />
            <input
              type="text"
              value={sourceFilter}
              onChange={(e) => {
                setSourceFilter(e.target.value);
                setPage(1);
              }}
              placeholder="Source (C01, C02...)"
              aria-label="Filter by source component"
              className="h-9 rounded-lg border border-[#d8d3c8] bg-white px-3 text-xs text-[#141413] placeholder:text-[#8c8899] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
            />
            <input
              type="date"
              value={reviewedAfter}
              onChange={(e) => {
                setReviewedAfter(e.target.value);
                setPage(1);
              }}
              title="Reviewed after date"
              aria-label="Reviewed after date"
              className="h-9 rounded-lg border border-[#d8d3c8] bg-white px-2.5 text-xs text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
            />
          </FilterBar>
        }
        footer={
          <Pagination
            page={page}
            pageSize={pageSize}
            totalCount={totalCount}
            itemCount={candidates.length}
            hasNextPage={hasNextPage}
            isLoading={isLoading}
            itemLabel="candidate entities"
            onPageChange={setPage}
            onPageSizeChange={(nextSize) => {
              setPageSize(nextSize);
              setPage(1);
            }}
          />
        }
      />

      {/* Slide-over Candidate Detail & Resolution Drawer */}
      <CandidateEntityDetailPanel
        candidate={selectedCandidate}
        domains={domains}
        sources={sources}
        latestAnalysis={
          selectedCandidate ? analysesByCandidateId[selectedCandidate.candidate_entity_id] ?? null : null
        }
        onAnalysisUpdated={(analysis) =>
          setAnalysesByCandidateId((prev) => ({
            ...prev,
            [analysis.candidate_entity_id]: analysis,
          }))
        }
        onClose={() => setSelectedCandidate(null)}
        onResolved={handleResolved}
      />
    </div>
  );
}
