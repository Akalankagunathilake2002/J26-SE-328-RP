"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { AlertCircle, ArrowRight, Eye, RotateCcw } from "lucide-react";

import {
  fetchSsksCandidateEntitiesPage,
  fetchSsksDomains,
  fetchSsksSources,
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
  type DataTableColumn,
} from "@/components/admin/ui";
import {
  formatResolutionOutcomeLabel,
  formatReviewStatusLabel,
  formatShortDate,
  formatSsksReviewError,
  getNormalizationContext,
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
    type: "success" | "error";
    message: string;
  } | null>(null);
  const [selectedCandidate, setSelectedCandidate] = useState<CandidateEntityItem | null>(null);

  const skipInitialFetchRef = useRef<boolean>(hasSeedData && !initialError);
  const requestSeqRef = useRef(0);

  const domainMap = useMemo(() => new Map(domains.map((d) => [d.domain_id, d.name])), [domains]);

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

    setNotification({ type: "success", message: label });
    void loadCandidates();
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
      render: (cand) => (
        <StatusBadge tone={cand.entity_type === "SKILL" ? "violet" : "blue"} label={cand.entity_type} />
      ),
    },
    {
      key: "domains",
      header: "Proposed Domains",
      render: (cand) => {
        const domainIds =
          cand.proposed_domain_ids && cand.proposed_domain_ids.length > 0
            ? cand.proposed_domain_ids
            : cand.proposed_domain_id
              ? [cand.proposed_domain_id]
              : [];
        if (domainIds.length === 0) {
          return <span className="text-xs text-[#8c8899]">—</span>;
        }
        return (
          <div className="flex max-w-[190px] flex-wrap gap-1">
            {domainIds.map((did) => (
              <span
                key={did}
                className="rounded-md border border-[#e4dfd5] bg-[#faf8f5] px-1.5 py-0.5 text-[11px] font-medium text-[#4a4752]"
              >
                {domainMap.get(did) || did}
              </span>
            ))}
          </div>
        );
      },
    },
    {
      key: "source",
      header: "Source & Provenance",
      render: (cand) => (
        <div className="min-w-[110px]">
          <div className="flex items-center gap-1.5">
            <span className="font-medium text-[#141413]">{cand.source_component || "—"}</span>
            <span className="inline-flex min-w-5 items-center justify-center rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#4a4752]">
              {cand.submission_count}
            </span>
          </div>
          {cand.source_reference && (
            <span
              className="mt-0.5 block max-w-[140px] truncate font-mono text-[11px] text-[#6b6979]"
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
      render: (cand) => (
        <span className="whitespace-nowrap text-xs text-[#4a4752]">
          {formatShortDate(cand.created_at)}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status & Resolution",
      render: (cand) => (
        <div className="space-y-1">
          <StatusBadge
            status={cand.review_status}
            label={formatReviewStatusLabel(cand.review_status)}
            dot
          />
          {cand.resolution_outcome && (
            <div>
              <p className="text-[11px] font-medium text-[#141413]">
                {formatResolutionOutcomeLabel(cand.resolution_outcome)}
              </p>
              {(cand.canonical_id || cand.matched_entity_id) && (
                <p className="font-mono text-[10px] text-[#6b6979]">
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
      key: "actions",
      header: "Action",
      align: "right",
      render: (cand) => (
        <Button
          type="button"
          variant={cand.review_status === "PENDING" ? "primary" : "secondary"}
          size="sm"
          onClick={(e) => {
            e.stopPropagation();
            setSelectedCandidate(cand);
          }}
        >
          <Eye className="size-3.5" aria-hidden="true" />
          {cand.review_status === "PENDING" ? "Review" : "Inspect"}
        </Button>
      ),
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
        title="Candidate Entity Review"
        description="Curate unknown skill and role proposals from C01, C02, and admin staff. Only canonical IDs produced after admin approval enter taxonomy normalization."
        actions={
          <>
            <Link
              href="/admin/candidates"
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#d8d3c8] bg-white px-3 py-2 text-xs font-medium text-[#141413] transition-colors hover:bg-[#faf8f5]"
            >
              Relationship Reviews
              <ArrowRight className="size-3.5 text-[#6b6979]" aria-hidden="true" />
            </Link>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void loadCandidates()}
              disabled={isLoading}
            >
              <RotateCcw className={`size-3.5 ${isLoading ? "animate-spin" : ""}`} aria-hidden="true" />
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
        onClose={() => setSelectedCandidate(null)}
        onResolved={handleResolved}
      />
    </div>
  );
}
