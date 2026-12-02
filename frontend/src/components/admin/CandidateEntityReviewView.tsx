"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Eye,
  Filter,
  Loader2,
  RotateCcw,
  Search,
  XCircle,
} from "lucide-react";

import {
  fetchSsksCandidateEntities,
  fetchSsksDomains,
  fetchSsksSources,
  type CandidateEntityItem,
  type CandidateEntityType,
  type CandidateResolutionOutcome,
  type CandidateReviewStatus,
  type DomainItem,
  type KnowledgeSourceItem,
} from "@/lib/ssksApi";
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
  initialCandidates?: CandidateEntityItem[];
  initialDomains?: DomainItem[];
  initialSources?: KnowledgeSourceItem[];
  initialError?: string | null;
  onPendingCountChange?: (count: number) => void;
}

const PAGE_SIZE = 25;

export function CandidateEntityReviewView({
  initialCandidates,
  initialDomains,
  initialSources,
  initialError = null,
  onPendingCountChange,
}: CandidateEntityReviewViewProps) {
  const [statusTab, setStatusTab] = useState<StatusSectionFilter>("PENDING");
  const [entityTypeFilter, setEntityTypeFilter] = useState<"" | CandidateEntityType>("");
  const [outcomeFilter, setOutcomeFilter] = useState<"" | CandidateResolutionOutcome>("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [reviewedAfter, setReviewedAfter] = useState("");
  const [page, setPage] = useState(1);

  const [candidates, setCandidates] = useState<CandidateEntityItem[]>(initialCandidates ?? []);
  const [domains, setDomains] = useState<DomainItem[]>(initialDomains ?? []);
  const [sources, setSources] = useState<KnowledgeSourceItem[]>(initialSources ?? []);
  const [isLoading, setIsLoading] = useState<boolean>(!initialCandidates && !initialError);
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

  // Debounce search text before hitting the SSKS filter query endpoint.
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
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

    return fetchSsksCandidateEntities({
      limit: PAGE_SIZE,
      offset: (page - 1) * PAGE_SIZE,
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
    entityTypeFilter,
    outcomeFilter,
    sourceFilter,
    debouncedSearch,
    reviewedAfter,
  ]);

  const loadCandidates = useCallback(async () => {
    setIsLoading(true);
    setErrorInfo(null);
    try {
      const rows = await fetchQueue();
      setCandidates(rows);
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
        onPendingCountChange(rows.length);
      }
    } catch (caught) {
      const formatted = formatSsksReviewError(caught);
      setCandidates([]);
      setErrorInfo({
        title: formatted.title,
        message: formatted.message,
        requiresRelogin: formatted.requiresRelogin,
      });
    } finally {
      setIsLoading(false);
    }
  }, [
    fetchQueue,
    statusTab,
    page,
    entityTypeFilter,
    outcomeFilter,
    sourceFilter,
    debouncedSearch,
    reviewedAfter,
    onPendingCountChange,
  ]);

  useEffect(() => {
    let active = true;
    const run = async () => {
      await Promise.resolve();
      if (!active) return;
      setIsLoading(true);
      setErrorInfo(null);
      try {
        const rows = await fetchQueue();
        if (!active) return;
        setCandidates(rows);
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
          onPendingCountChange(rows.length);
        }
      } catch (caught) {
        if (!active) return;
        const formatted = formatSsksReviewError(caught);
        setCandidates([]);
        setErrorInfo({
          title: formatted.title,
          message: formatted.message,
          requiresRelogin: formatted.requiresRelogin,
        });
      } finally {
        if (active) setIsLoading(false);
      }
    };
    void run();
    return () => {
      active = false;
    };
  }, [
    fetchQueue,
    statusTab,
    page,
    entityTypeFilter,
    outcomeFilter,
    sourceFilter,
    debouncedSearch,
    reviewedAfter,
    onPendingCountChange,
  ]);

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

  const hasNextPage = candidates.length === PAGE_SIZE;

  const renderStatusPill = (status: CandidateReviewStatus) => {
    switch (status) {
      case "APPROVED":
        return (
          <span className="inline-flex items-center gap-1 rounded-full border border-ink bg-[#d0ffa4] px-2 py-0.5 text-[10px] font-black uppercase text-ink whitespace-nowrap">
            <CheckCircle2 className="size-3" />
            APPROVED
          </span>
        );
      case "REJECTED":
        return (
          <span className="inline-flex items-center gap-1 rounded-full border border-ink bg-[#ffbaba] px-2 py-0.5 text-[10px] font-black uppercase text-ink whitespace-nowrap">
            <XCircle className="size-3" />
            REJECTED
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center gap-1 rounded-full border border-ink bg-[#ffde4d] px-2 py-0.5 text-[10px] font-black uppercase text-ink whitespace-nowrap">
            <Clock className="size-3" />
            PENDING
          </span>
        );
    }
  };

  return (
    <div className="space-y-4">
      {/* Header & Section Controls */}
      <div className="hard-shadow rounded-xl border-2 border-ink bg-white p-4 sm:p-5 space-y-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-lg font-black text-ink sm:text-xl">
              Candidate Entity Review
            </h2>
            <p className="text-xs text-muted">
              Curate unknown skill and role proposals from C01, C02, and admin staff. Only canonical IDs produced after admin approval enter taxonomy normalization.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadCandidates()}
            disabled={isLoading}
            className="hard-shadow-sm inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg border-2 border-ink bg-[#fff9f2] px-3.5 py-2 text-xs font-bold text-ink hover:bg-[#ffefdc] disabled:opacity-50 cursor-pointer sm:self-auto"
          >
            <RotateCcw className={`size-3.5 ${isLoading ? "animate-spin" : ""}`} />
            Refresh Queue
          </button>
        </div>

        {/* Pending / Approved / Rejected Section Tabs */}
        <div className="flex flex-wrap items-center gap-2 border-b border-ink/15 pb-3">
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
                className={`rounded-lg border-2 px-3 py-1.5 text-xs font-black transition-all cursor-pointer ${
                  active
                    ? "border-ink bg-[#FFE66D] text-ink hard-shadow-sm"
                    : "border-ink/20 bg-[#FAF8F5] text-muted hover:border-ink hover:text-ink"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {/* Dense Filter Bar */}
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-12">
          <div className="relative lg:col-span-4">
            <Search className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => {
                setSearchInput(e.target.value);
                setPage(1);
              }}
              placeholder="Search name, canonical ID, or UUID..."
              aria-label="Search candidate entities"
              className="w-full rounded-lg border-2 border-ink bg-[#fff9f2] py-1.5 pl-8 pr-3 text-xs font-medium text-ink focus:outline-none"
            />
          </div>

          <div className="lg:col-span-2">
            <select
              value={entityTypeFilter}
              onChange={(e) => {
                setEntityTypeFilter(e.target.value as "" | CandidateEntityType);
                setPage(1);
              }}
              aria-label="Filter by entity type"
              className="w-full rounded-lg border-2 border-ink bg-white px-2.5 py-1.5 text-xs font-bold text-ink focus:outline-none cursor-pointer"
            >
              <option value="">All Types</option>
              <option value="SKILL">SKILL</option>
              <option value="ROLE">ROLE</option>
            </select>
          </div>

          <div className="lg:col-span-2">
            <select
              value={outcomeFilter}
              onChange={(e) => {
                setOutcomeFilter(e.target.value as "" | CandidateResolutionOutcome);
                setPage(1);
              }}
              aria-label="Filter by resolution outcome"
              className="w-full rounded-lg border-2 border-ink bg-white px-2.5 py-1.5 text-xs font-bold text-ink focus:outline-none cursor-pointer"
            >
              <option value="">All Resolutions</option>
              <option value="NEW_CANONICAL">New Canonical</option>
              <option value="MAPPED_EXISTING">Mapped Existing</option>
              <option value="REJECTED">Rejected</option>
            </select>
          </div>

          <div className="lg:col-span-2">
            <input
              type="text"
              value={sourceFilter}
              onChange={(e) => {
                setSourceFilter(e.target.value);
                setPage(1);
              }}
              placeholder="Source (C01, C02...)"
              aria-label="Filter by source component"
              className="w-full rounded-lg border-2 border-ink bg-white px-2.5 py-1.5 text-xs font-medium text-ink focus:outline-none"
            />
          </div>

          <div className="lg:col-span-2 flex items-center gap-1.5">
            <input
              type="date"
              value={reviewedAfter}
              onChange={(e) => {
                setReviewedAfter(e.target.value);
                setPage(1);
              }}
              title="Reviewed after date"
              aria-label="Reviewed after date"
              className="w-full rounded-lg border-2 border-ink bg-white px-2 py-1.5 text-xs font-medium text-ink focus:outline-none"
            />
            <button
              type="button"
              onClick={handleResetFilters}
              title="Reset filters"
              className="shrink-0 rounded-lg border-2 border-ink bg-[#fff9f2] px-2.5 py-1.5 text-xs font-bold text-ink hover:bg-[#ffefdc] cursor-pointer"
            >
              <Filter className="size-3.5" />
            </button>
          </div>
        </div>

        {notification && (
          <div
            className={`flex items-center justify-between gap-2 rounded-lg border-2 border-ink p-3 text-xs font-bold ${
              notification.type === "success" ? "bg-[#d0ffa4] text-ink" : "bg-[#ffbaba] text-ink"
            }`}
          >
            <span>{notification.message}</span>
            <button
              type="button"
              onClick={() => setNotification(null)}
              className="underline font-black cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        )}

        {errorInfo && (
          <div className="rounded-lg border-2 border-ink bg-[#ffbaba] p-3 text-xs text-ink">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-start gap-2">
                <AlertCircle className="mt-0.5 size-4 shrink-0" />
                <div>
                  <p className="font-black">{errorInfo.title}</p>
                  <p className="font-medium">{errorInfo.message}</p>
                  {errorInfo.requiresRelogin && (
                    <Link
                      href="/login?next=/admin/candidates/entities"
                      className="mt-1 inline-block font-black underline"
                    >
                      Sign in again
                    </Link>
                  )}
                </div>
              </div>
              <button
                type="button"
                onClick={() => void loadCandidates()}
                className="rounded border border-ink bg-white px-2.5 py-1 font-bold text-ink cursor-pointer"
              >
                Retry
              </button>
            </div>
          </div>
        )}
      </div>

      {/* High-Density Queue Table */}
      <div className="hard-shadow overflow-hidden rounded-xl border-2 border-ink bg-white">
        {isLoading ? (
          <div className="flex items-center justify-center gap-2 p-10 text-xs font-bold text-muted">
            <Loader2 className="size-4 animate-spin text-ink" />
            <span>Loading candidate entities...</span>
          </div>
        ) : errorInfo ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-sm font-black text-ink">{errorInfo.title}</p>
            <p className="text-xs text-muted">{errorInfo.message}</p>
            <button
              type="button"
              onClick={() => void loadCandidates()}
              className="mt-2 inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#fff9f2] px-3 py-1.5 text-xs font-bold text-ink hover:bg-[#ffefdc] cursor-pointer"
            >
              <RotateCcw className="size-3.5" />
              Retry
            </button>
          </div>
        ) : candidates.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-sm font-black text-ink">
              No {statusTab === "ALL" ? "" : statusTab.toLowerCase()} candidate entities found
            </p>
            <p className="text-xs text-muted">
              Try clearing your search or changing filters to view candidates from other sources or states.
            </p>
            {(entityTypeFilter || outcomeFilter || sourceFilter || debouncedSearch || reviewedAfter) && (
              <button
                type="button"
                onClick={handleResetFilters}
                className="mt-2 inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#fff9f2] px-3 py-1.5 text-xs font-bold text-ink hover:bg-[#ffefdc] cursor-pointer"
              >
                Clear All Filters
              </button>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b-2 border-ink bg-[#FAF8F5] text-[11px] font-black uppercase tracking-wider text-muted">
                  <th className="px-4 py-3">Submitted Name</th>
                  <th className="px-3 py-3">Entity Type</th>
                  <th className="px-3 py-3">Source</th>
                  <th className="px-3 py-3 text-center">Submissions</th>
                  <th className="px-3 py-3">Submitted Date</th>
                  <th className="px-3 py-3">Status</th>
                  <th className="px-3 py-3">Resolution</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink/10">
                {candidates.map((cand) => {
                  const normCtx = getNormalizationContext(cand.normalization_context);
                  const hasSuggestions =
                    Boolean(normCtx?.suggestions && normCtx.suggestions.length > 0);
                  const hasRetiredNotice = Boolean(normCtx?.retired_canonical_match);

                  return (
                    <tr
                      key={cand.candidate_entity_id}
                      className="hover:bg-[#fff9f2] transition-colors"
                    >
                      <td className="px-4 py-2.5 align-top">
                        <div className="font-black text-ink">{cand.submitted_name}</div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10px] text-muted">
                          {cand.proposed_skill_type && (
                            <span className="rounded bg-[#FAF8F5] px-1.5 py-0.5 border border-ink/15 font-bold">
                              {cand.proposed_skill_type}
                            </span>
                          )}
                          {hasSuggestions && (
                            <span
                              className="rounded bg-[#ffde4d]/60 px-1.5 py-0.5 border border-ink/20 font-bold text-ink"
                              title="Non-authoritative normalization hints recorded"
                            >
                              {normCtx?.suggestions?.length} hint(s)
                            </span>
                          )}
                          {hasRetiredNotice && (
                            <span className="rounded bg-[#ffefdc] px-1.5 py-0.5 border border-ink/20 font-bold text-ink">
                              Retired match context
                            </span>
                          )}
                        </div>
                      </td>

                      <td className="px-3 py-2.5 align-top">
                        <span className="inline-block rounded border border-ink bg-[#edddfc] px-2 py-0.5 text-[10px] font-black text-ink">
                          {cand.entity_type}
                        </span>
                      </td>

                      <td className="px-3 py-2.5 align-top">
                        <span className="font-bold text-ink">
                          {cand.source_component || "—"}
                        </span>
                        {cand.source_reference && (
                          <span
                            className="block max-w-[130px] truncate font-mono text-[10px] text-muted"
                            title={cand.source_reference}
                          >
                            {cand.source_reference}
                          </span>
                        )}
                      </td>

                      <td className="px-3 py-2.5 text-center align-top">
                        <span className="inline-flex min-w-6 items-center justify-center rounded-full border border-ink/30 bg-[#FAF8F5] px-1.5 py-0.5 font-mono text-[11px] font-black text-ink">
                          {cand.submission_count}
                        </span>
                      </td>

                      <td className="px-3 py-2.5 align-top whitespace-nowrap text-ink">
                        {formatShortDate(cand.created_at)}
                      </td>

                      <td className="px-3 py-2.5 align-top">
                        {renderStatusPill(cand.review_status)}
                      </td>

                      <td className="px-3 py-2.5 align-top">
                        {cand.resolution_outcome ? (
                          <div>
                            <span className="font-bold text-ink block">
                              {formatResolutionOutcomeLabel(cand.resolution_outcome)}
                            </span>
                            {(cand.canonical_id || cand.matched_entity_id) && (
                              <span className="font-mono text-[10px] text-muted">
                                {cand.canonical_id || cand.matched_entity_id}
                                {cand.canonical_preferred_name
                                  ? ` · ${cand.canonical_preferred_name}`
                                  : ""}
                              </span>
                            )}
                          </div>
                        ) : (
                          <span className="text-muted">
                            {formatReviewStatusLabel(cand.review_status)}
                          </span>
                        )}
                      </td>

                      <td className="px-4 py-2.5 text-right align-top">
                        <button
                          type="button"
                          onClick={() => setSelectedCandidate(cand)}
                          className={`hard-shadow-sm inline-flex items-center gap-1 rounded-lg border-2 border-ink px-2.5 py-1 text-[11px] font-black text-ink cursor-pointer ${
                            cand.review_status === "PENDING"
                              ? "bg-[#FFE66D] hover:bg-[#ffde4d]"
                              : "bg-white hover:bg-[#fff9f2]"
                          }`}
                        >
                          <Eye className="size-3" />
                          {cand.review_status === "PENDING" ? "Review" : "Inspect"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Footer */}
        <div className="flex items-center justify-between border-t-2 border-ink bg-[#FAF8F5] px-4 py-3 text-xs">
          <span className="font-semibold text-muted">
            Page {page} · Showing {candidates.length} item(s)
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1 || isLoading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="hard-shadow-sm inline-flex items-center gap-1 rounded border-2 border-ink bg-white px-2.5 py-1 font-bold text-ink hover:bg-[#fff9f2] disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
            >
              <ChevronLeft className="size-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={!hasNextPage || isLoading}
              onClick={() => setPage((p) => p + 1)}
              className="hard-shadow-sm inline-flex items-center gap-1 rounded border-2 border-ink bg-white px-2.5 py-1 font-bold text-ink hover:bg-[#fff9f2] disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
            >
              Next
              <ChevronRight className="size-3.5" />
            </button>
          </div>
        </div>
      </div>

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
