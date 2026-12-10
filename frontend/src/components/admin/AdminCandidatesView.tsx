"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Eye,
  FileText,
  RotateCcw,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import {
  SsksApiError,
  fetchSsksCandidateRelationshipsPage,
  fetchSsksSkillById,
  fetchSsksSources,
  type CandidateRelationshipItem,
  type CandidateReviewStatus,
  type KnowledgeSourceItem,
  type PaginatedListResult,
  type SkillItem,
} from "@/lib/ssksApi";
import {
  Button,
  DEFAULT_ADMIN_PAGE_SIZE,
  DataTable,
  FilterBar,
  PageHeader,
  Pagination,
  SelectFilter,
  StatusBadge,
  type DataTableColumn,
} from "@/components/admin/ui";
import { AsyncSkillCombobox } from "@/components/admin/knowledge/AsyncSkillCombobox";
import {
  CandidateRefineModal,
  formatRelationshipType,
  getRelationshipBadgeColor,
  resolveRelationshipTypeTone,
} from "./CandidateRefineModal";
import { CandidateRelationshipDetailDrawer } from "./CandidateRelationshipDetailDrawer";
import { formatShortDate } from "./candidateEntityHelpers";

export { formatRelationshipType, getRelationshipBadgeColor };

export type RelationshipStatusTab = "PENDING" | "APPROVED" | "REJECTED" | "ALL";

export interface AdminCandidatesViewProps {
  initialPage?: PaginatedListResult<CandidateRelationshipItem>;
  initialCandidates?: CandidateRelationshipItem[];
  initialSkillNames?: Record<string, string>;
  initialSkills?: SkillItem[];
  initialSources?: KnowledgeSourceItem[];
  initialError?: string | null;
  reviewerId?: string;
}

const RELATIONSHIP_TYPE_FILTER_OPTIONS = [
  { value: "", label: "All Relationship Types" },
  { value: "EQUIVALENT_TO", label: "Equivalent To" },
  { value: "BROADER_THAN", label: "Broader Than" },
  { value: "NARROWER_THAN", label: "Narrower Than" },
  { value: "PART_OF", label: "Part Of" },
  { value: "PREREQUISITE_OF", label: "Prerequisite Of" },
  { value: "RELATED_TO", label: "Related To" },
];

function formatRelationshipLoadError(err: unknown): {
  title: string;
  message: string;
  requiresRelogin: boolean;
} {
  if (err instanceof SsksApiError) {
    if (err.status === 401) {
      return {
        title: "Authentication Required",
        message: err.detail || "Your session has expired. Sign in again to continue.",
        requiresRelogin: true,
      };
    }
    if (err.status === 403) {
      return {
        title: "Permission Denied",
        message:
          err.detail ||
          "Your signed-in account does not have permission to review candidate relationships.",
        requiresRelogin: false,
      };
    }
    return {
      title: `Failed to Load Candidate Relationships (HTTP ${err.status || "Error"})`,
      message: err.detail || err.message,
      requiresRelogin: false,
    };
  }
  return {
    title: "Failed to Load Candidate Relationships",
    message: err instanceof Error ? err.message : "Unable to load candidate relationships from SSKS.",
    requiresRelogin: false,
  };
}

export function AdminCandidatesView({
  initialPage,
  initialCandidates,
  initialSkillNames = {},
  initialSkills,
  initialSources = [],
  initialError = null,
  reviewerId = "admin-reviewer",
}: AdminCandidatesViewProps) {
  const seedItems = initialPage?.items ?? initialCandidates ?? [];
  const hasSeedData = Boolean(initialPage || initialCandidates !== undefined);

  const [statusTab, setStatusTab] = useState<RelationshipStatusTab>("PENDING");
  const [sourceSkillFilter, setSourceSkillFilter] = useState("");
  const [sourceSkillLabel, setSourceSkillLabel] = useState("");
  const [targetSkillFilter, setTargetSkillFilter] = useState("");
  const [targetSkillLabel, setTargetSkillLabel] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_ADMIN_PAGE_SIZE);

  const [candidates, setCandidates] = useState<CandidateRelationshipItem[]>(seedItems);
  const [totalCount, setTotalCount] = useState<number | null>(initialPage?.totalCount ?? null);
  const [hasNextPage, setHasNextPage] = useState<boolean>(initialPage?.hasNextPage ?? false);
  const [isLoading, setIsLoading] = useState<boolean>(!hasSeedData && !initialError);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    requiresRelogin?: boolean;
  } | null>(() =>
    initialError
      ? {
          title: "Failed to Load Candidate Relationships",
          message: initialError,
        }
      : null,
  );

  const [sources, setSources] = useState<KnowledgeSourceItem[]>(initialSources);
  const [skillNames, setSkillNames] = useState<Record<string, string>>(() => {
    const merged: Record<string, string> = { ...initialSkillNames };
    for (const skill of initialSkills ?? []) {
      merged[skill.skill_id] = skill.preferred_name;
    }
    return merged;
  });

  const [inspectCandidate, setInspectCandidate] = useState<CandidateRelationshipItem | null>(null);
  const [activeCandidate, setActiveCandidate] = useState<CandidateRelationshipItem | null>(null);
  const [modalMode, setModalMode] = useState<"REFINE_AND_VERIFY" | "REJECT">("REFINE_AND_VERIFY");
  const [notification, setNotification] = useState<{
    type: "success" | "error";
    message: string;
  } | null>(null);

  const skillNamesRef = useRef(skillNames);
  const skipInitialFetchRef = useRef<boolean>(hasSeedData && !initialError);
  const requestSeqRef = useRef(0);

  useEffect(() => {
    skillNamesRef.current = skillNames;
  }, [skillNames]);

  const skillsMap = useMemo(() => new Map(Object.entries(skillNames)), [skillNames]);
  const sourcesMap = useMemo(() => new Map(sources.map((s) => [s.source_id, s])), [sources]);

  // Lazy-load knowledge sources if not provided by SSR.
  useEffect(() => {
    if (initialSources.length > 0) return;
    let active = true;
    fetchSsksSources({ limit: 100 })
      .then((res) => {
        if (active) setSources(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [initialSources]);

  // Targeted lookup of preferred names only for canonical skill IDs visible on the current page.
  useEffect(() => {
    const missingIds = Array.from(
      new Set(
        candidates.flatMap((rel) => [
          rel.source_skill_id,
          rel.target_skill_id,
          ...(rel.canonical_relationship
            ? [
                rel.canonical_relationship.source_skill_id,
                rel.canonical_relationship.target_skill_id,
              ]
            : []),
        ]),
      ),
    ).filter((id) => id && !skillNamesRef.current[id]);

    if (missingIds.length === 0) return;

    let active = true;
    const resolveMissing = async () => {
      const results = await Promise.allSettled(
        missingIds.slice(0, 30).map((id) => fetchSsksSkillById(id)),
      );
      if (!active) return;
      const additions: Record<string, string> = {};
      results.forEach((res, idx) => {
        if (res.status === "fulfilled") {
          additions[missingIds[idx]] = res.value.preferred_name;
        }
      });
      if (Object.keys(additions).length > 0) {
        setSkillNames((prev) => ({ ...prev, ...additions }));
      }
    };

    void resolveMissing();
    return () => {
      active = false;
    };
  }, [candidates]);

  const fetchQueue = useCallback(async () => {
    const reviewStatus: CandidateReviewStatus | undefined =
      statusTab === "ALL" ? undefined : statusTab;

    return fetchSsksCandidateRelationshipsPage({
      limit: pageSize,
      offset: (page - 1) * pageSize,
      review_status: reviewStatus,
      source_skill_id: sourceSkillFilter || undefined,
      target_skill_id: targetSkillFilter || undefined,
      relationship_type: typeFilter || undefined,
    });
  }, [statusTab, page, pageSize, sourceSkillFilter, targetSkillFilter, typeFilter]);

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
    } catch (err) {
      if (seq !== requestSeqRef.current) return;
      const formatted = formatRelationshipLoadError(err);
      setCandidates([]);
      setTotalCount(null);
      setHasNextPage(false);
      setErrorInfo(formatted);
    } finally {
      if (seq === requestSeqRef.current) {
        setIsLoading(false);
      }
    }
  }, [fetchQueue]);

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
      } catch (err) {
        if (!active || seq !== requestSeqRef.current) return;
        const formatted = formatRelationshipLoadError(err);
        setCandidates([]);
        setTotalCount(null);
        setHasNextPage(false);
        setErrorInfo(formatted);
      } finally {
        if (active && seq === requestSeqRef.current) {
          setIsLoading(false);
        }
      }
    };

    void run();
    return () => {
      active = false;
    };
  }, [fetchQueue]);

  const handleResetFilters = () => {
    setSourceSkillFilter("");
    setSourceSkillLabel("");
    setTargetSkillFilter("");
    setTargetSkillLabel("");
    setTypeFilter("");
    setPage(1);
  };

  const handleModalSuccess = (updated: CandidateRelationshipItem, action: "APPROVE" | "REJECT") => {
    const srcName = skillNames[updated.source_skill_id] || updated.source_skill_id;
    const tgtName = skillNames[updated.target_skill_id] || updated.target_skill_id;

    if (action === "APPROVE") {
      setNotification({
        type: "success",
        message: `Candidate relationship between "${srcName}" and "${tgtName}" was successfully verified, promoted to canonical, and published into active knowledge.`,
      });
    } else {
      setNotification({
        type: "success",
        message: `Candidate relationship between "${srcName}" and "${tgtName}" was rejected.`,
      });
    }

    if (inspectCandidate?.candidate_relationship_id === updated.candidate_relationship_id) {
      setInspectCandidate(updated);
    }
    void loadCandidates();
  };

  const hasActiveFilters = Boolean(sourceSkillFilter || targetSkillFilter || typeFilter);
  const isUnfilteredPending = statusTab === "PENDING" && !hasActiveFilters;
  const pendingIndicatorLabel =
    isUnfilteredPending && !errorInfo
      ? totalCount !== null
        ? `${totalCount}`
        : hasNextPage
          ? `${candidates.length}+`
          : `${candidates.length}`
      : null;

  const renderSkillCell = (skillId: string) => {
    const name = skillNames[skillId];
    return (
      <div className="min-w-[140px] max-w-[210px]">
        <p className="truncate font-semibold text-[#141413]" title={name || skillId}>
          {name || skillId}
        </p>
        <p className="mt-0.5 font-mono text-[11px] text-[#6b6979]">{skillId}</p>
      </div>
    );
  };

  const columns: DataTableColumn<CandidateRelationshipItem>[] = [
    {
      key: "source",
      header: "Source Skill",
      render: (cand) => renderSkillCell(cand.source_skill_id),
    },
    {
      key: "relationship",
      header: "Proposed Relationship",
      render: (cand) => (
        <div className="space-y-1">
          <div className="flex items-center gap-1.5">
            <StatusBadge
              tone={resolveRelationshipTypeTone(cand.proposed_relationship_type)}
              label={formatRelationshipType(cand.proposed_relationship_type)}
            />
            <ArrowRight className="size-3.5 text-[#8c8899]" aria-hidden="true" />
          </div>
          {cand.confidence_score !== null && (
            <p className="text-[11px] text-[#6b6979]">
              Confidence: {Math.round(cand.confidence_score * 100)}%
            </p>
          )}
        </div>
      ),
    },
    {
      key: "target",
      header: "Target Skill",
      render: (cand) => renderSkillCell(cand.target_skill_id),
    },
    {
      key: "evidence",
      header: "Evidence & Source",
      render: (cand) => {
        const src = cand.source_id ? sourcesMap.get(cand.source_id) : undefined;
        return (
          <div className="min-w-[140px] max-w-[220px] space-y-1">
            {cand.evidence_description ? (
              <p
                className="line-clamp-2 text-xs text-[#4a4752]"
                title={cand.evidence_description}
              >
                {cand.evidence_description}
              </p>
            ) : (
              <span className="inline-flex items-center gap-1 text-[11px] italic text-[#8c8899]">
                <FileText className="size-3" aria-hidden="true" />
                No evidence excerpt
              </span>
            )}
            <p className="font-mono text-[10px] text-[#6b6979] truncate">
              {src ? `${src.source_code}` : cand.source_id || "No source"}
            </p>
          </div>
        );
      },
    },
    {
      key: "submitted",
      header: "Created",
      render: (cand) => (
        <span className="whitespace-nowrap text-xs text-[#4a4752]">
          {formatShortDate(cand.created_at)}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (cand) => (
        <div className="space-y-1">
          <StatusBadge status={cand.review_status} dot />
          {cand.canonical_relationship_id && (
            <p className="font-mono text-[10px] text-[#6b6979] truncate max-w-[120px]">
              {cand.canonical_relationship_id}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (cand) => (
        <div
          className="flex flex-wrap items-center justify-end gap-1.5"
          onClick={(e) => e.stopPropagation()}
        >
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setInspectCandidate(cand)}
          >
            <Eye className="size-3.5" aria-hidden="true" />
            Inspect
          </Button>
          {cand.review_status === "PENDING" && (
            <>
              <Button
                type="button"
                variant="primary"
                size="sm"
                onClick={() => {
                  setActiveCandidate(cand);
                  setModalMode("REFINE_AND_VERIFY");
                }}
              >
                <ShieldCheck className="size-3.5" aria-hidden="true" />
                Refine &amp; Verify
              </Button>
              <Button
                type="button"
                variant="danger"
                size="sm"
                onClick={() => {
                  setActiveCandidate(cand);
                  setModalMode("REJECT");
                }}
              >
                <XCircle className="size-3.5" aria-hidden="true" />
                Reject
              </Button>
            </>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[
          { label: "Admin", href: "/admin" },
          { label: "Candidate Reviews" },
          { label: "Candidate Relationships" },
        ]}
        title="Refine & Verify Candidate Relationships"
        description="Inspect supporting evidence, adjust relationship direction and ontology type, and publish verified relationships to SSKS."
        actions={
          <>
            <Link
              href="/admin/candidates/entities"
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#d8d3c8] bg-white px-3 py-2 text-xs font-medium text-[#141413] transition-colors hover:bg-[#faf8f5]"
            >
              Entity Reviews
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
          <div className="flex items-center gap-2">
            <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
            <span>{notification.message}</span>
          </div>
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
            href="/login?next=/admin/candidates"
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
            { id: "ALL", label: "All Relationships" },
          ] as const
        ).map((tab) => {
          const active = statusTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => {
                setStatusTab(tab.id);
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

      {/* Server-Side Paginated Candidate Relationships Table */}
      <DataTable
        columns={columns}
        rows={candidates}
        getRowKey={(cand) => cand.candidate_relationship_id}
        isLoading={isLoading}
        loadingMessage="Loading candidate relationships..."
        error={errorInfo ? `${errorInfo.title}: ${errorInfo.message}` : null}
        errorTitle="Failed to Load Candidate Relationships"
        onRetry={() => void loadCandidates()}
        emptyTitle={`No ${statusTab === "ALL" ? "" : statusTab.toLowerCase()} candidate relationships found`}
        emptyDescription="Select a source skill, target skill, or relationship type filter, or switch queue status tabs."
        emptyAction={
          hasActiveFilters ? (
            <Button type="button" variant="secondary" size="sm" onClick={handleResetFilters}>
              Clear All Filters
            </Button>
          ) : undefined
        }
        onRowClick={(cand) => setInspectCandidate(cand)}
        selectedRowKey={inspectCandidate?.candidate_relationship_id ?? null}
        toolbar={
          <FilterBar
            hasActiveFilters={hasActiveFilters}
            onReset={handleResetFilters}
            resetLabel="Reset filters"
          >
            <AsyncSkillCombobox
              value={sourceSkillFilter}
              selectedLabel={sourceSkillLabel}
              onChange={(skill) => {
                setSourceSkillFilter(skill?.skill_id ?? "");
                setSourceSkillLabel(skill?.preferred_name ?? "");
                if (skill) {
                  setSkillNames((prev) => ({
                    ...prev,
                    [skill.skill_id]: skill.preferred_name,
                  }));
                }
                setPage(1);
              }}
              placeholder="Filter by source skill…"
              ariaLabel="Filter by source skill"
              className="min-w-[200px]"
            />
            <AsyncSkillCombobox
              value={targetSkillFilter}
              selectedLabel={targetSkillLabel}
              onChange={(skill) => {
                setTargetSkillFilter(skill?.skill_id ?? "");
                setTargetSkillLabel(skill?.preferred_name ?? "");
                if (skill) {
                  setSkillNames((prev) => ({
                    ...prev,
                    [skill.skill_id]: skill.preferred_name,
                  }));
                }
                setPage(1);
              }}
              placeholder="Filter by target skill…"
              ariaLabel="Filter by target skill"
              className="min-w-[200px]"
            />
            <SelectFilter
              value={typeFilter}
              onChange={(val) => {
                setTypeFilter(val);
                setPage(1);
              }}
              options={RELATIONSHIP_TYPE_FILTER_OPTIONS}
              ariaLabel="Filter by proposed relationship type"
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
            itemLabel="candidate relationships"
            onPageChange={setPage}
            onPageSizeChange={(nextSize) => {
              setPageSize(nextSize);
              setPage(1);
            }}
          />
        }
      />

      {/* Evidence & Audit Inspection Drawer */}
      <CandidateRelationshipDetailDrawer
        candidate={inspectCandidate}
        skillsMap={skillsMap}
        sources={sources}
        onClose={() => setInspectCandidate(null)}
        onOpenRefine={(cand) => {
          setInspectCandidate(null);
          setActiveCandidate(cand);
          setModalMode("REFINE_AND_VERIFY");
        }}
        onOpenReject={(cand) => {
          setInspectCandidate(null);
          setActiveCandidate(cand);
          setModalMode("REJECT");
        }}
      />

      {/* Refine & Verify / Reject Modal */}
      <CandidateRefineModal
        isOpen={Boolean(activeCandidate)}
        candidate={activeCandidate}
        initialMode={modalMode}
        skillsMap={skillsMap}
        reviewerId={reviewerId}
        onClose={() => setActiveCandidate(null)}
        onSuccess={handleModalSuccess}
      />
    </div>
  );
}
