"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Eye,
  RotateCcw,
  Sparkles,
} from "lucide-react";

import {
  SsksApiError,
  analyzeCandidateRelationshipsBatch,
  fetchLatestCandidateRelationshipAnalysis,
  fetchSsksCandidateRelationshipsPage,
  fetchSsksSettings,
  fetchSsksSkillById,
  fetchSsksSources,
  type CandidateRelationshipAnalysisItem,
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
  buttonClasses,
  type DataTableColumn,
} from "@/components/admin/ui";
import { AsyncSkillCombobox } from "@/components/admin/knowledge/AsyncSkillCombobox";
import {
  formatRelationshipType,
  getRelationshipBadgeColor,
  resolveRelationshipTypeTone,
} from "./CandidateRefineModal";
import { CandidateRelationshipDetailDrawer } from "./CandidateRelationshipDetailDrawer";
import {
  MAX_AI_BATCH_SIZE,
  extractRelationshipAnalysisMaxBatchSize,
  formatShortDate,
} from "./candidateEntityHelpers";
import { formatRelationshipAiOutcomeLabel } from "./CandidateRelationshipAiPanel";

export { formatRelationshipType, getRelationshipBadgeColor };

export type RelationshipStatusTab = "PENDING" | "APPROVED" | "REJECTED" | "ASSESSED" | "ALL";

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

  const [selectedForAnalysis, setSelectedForAnalysis] = useState<string[]>([]);
  const [maxBatchSize, setMaxBatchSize] = useState<number>(MAX_AI_BATCH_SIZE);
  const [analysesByCandidateId, setAnalysesByCandidateId] = useState<
    Record<string, CandidateRelationshipAnalysisItem | null>
  >({});
  const [isAnalyzingBatch, setIsAnalyzingBatch] = useState(false);
  const [analyzingSingleId, setAnalyzingSingleId] = useState<string | null>(null);
  const [inspectCandidate, setInspectCandidate] = useState<CandidateRelationshipItem | null>(null);
  const [notification, setNotification] = useState<{
    type: "success" | "error" | "warning";
    message: string;
  } | null>(null);

  const skillNamesRef = useRef(skillNames);
  const skipInitialFetchRef = useRef<boolean>(hasSeedData && !initialError);
  const requestSeqRef = useRef(0);

  useEffect(() => {
    skillNamesRef.current = skillNames;
  }, [skillNames]);

  const skillsMap = useMemo(() => new Map(Object.entries(skillNames)), [skillNames]);

  // Lazy-load knowledge sources and configured relationship AI batch limit.
  useEffect(() => {
    let active = true;
    if (initialSources.length === 0) {
      fetchSsksSources({ limit: 100 })
        .then((res) => {
          if (active) setSources(res);
        })
        .catch(() => {});
    }
    fetchSsksSettings()
      .then((res) => {
        if (!active) return;
        const nextLimit = extractRelationshipAnalysisMaxBatchSize(res);
        setMaxBatchSize(nextLimit);
        setSelectedForAnalysis((prev) => (prev.length > nextLimit ? prev.slice(0, nextLimit) : prev));
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [initialSources]);

  // Lazy-load latest AI relationship analysis for visible queue rows.
  useEffect(() => {
    const missingIds = candidates
      .map((c) => c.candidate_relationship_id)
      .filter((id) => !(id in analysesByCandidateId));
    if (missingIds.length === 0) return;

    let active = true;
    Promise.allSettled(
      missingIds.slice(0, 25).map(async (id) => ({
        id,
        analysis: await fetchLatestCandidateRelationshipAnalysis(id),
      })),
    ).then((settled) => {
      if (!active) return;
      const additions: Record<string, CandidateRelationshipAnalysisItem | null> = {};
      for (const entry of settled) {
        if (entry.status === "fulfilled") {
          additions[entry.value.id] = entry.value.analysis;
        }
      }
      if (Object.keys(additions).length > 0) {
        setAnalysesByCandidateId((prev) => ({ ...prev, ...additions }));
      }
    });
    return () => {
      active = false;
    };
  }, [candidates, analysesByCandidateId]);

  const toggleCandidateForAnalysis = (candidateId: string) => {
    setSelectedForAnalysis((prev) => {
      if (prev.includes(candidateId)) return prev.filter((id) => id !== candidateId);
      if (prev.length >= maxBatchSize) return prev;
      return [...prev, candidateId];
    });
  };

  const runAiAnalysis = async (candidateIds: string[], opts?: { isSingle?: boolean }) => {
    const isSingle = Boolean(opts?.isSingle);
    if (candidateIds.length === 0 || isAnalyzingBatch) return;
    setIsAnalyzingBatch(true);
    if (isSingle) setAnalyzingSingleId(candidateIds[0]);
    try {
      const res = await analyzeCandidateRelationshipsBatch(candidateIds.slice(0, maxBatchSize));
      setAnalysesByCandidateId((prev) => {
        const next = { ...prev };
        for (const item of res.results) {
          if (item.analysis) {
            next[item.candidate_relationship_id] = item.analysis;
          }
        }
        return next;
      });
      if (!isSingle) setSelectedForAnalysis([]);
      const summaryParts = [
        `${res.completed_count} analysed`,
        ...(res.reused_count > 0 ? [`${res.reused_count} reused`] : []),
        ...(res.failed_count > 0 ? [`${res.failed_count} failed`] : []),
        ...(res.skipped_count > 0 ? [`${res.skipped_count} skipped`] : []),
      ];
      setNotification({
        type: res.quota_exhausted || res.failed_count > 0 ? "warning" : "success",
        message: res.quota_exhausted
          ? `AI relationship analysis stopped due to Gemini quota (${summaryParts.join(", ")}).`
          : `AI relationship analysis finished: ${summaryParts.join(", ")}.`,
      });
    } catch (caught) {
      const status = (caught as { status?: number } | null)?.status;
      if (status === 422) {
        fetchSsksSettings()
          .then((settingsRes) => {
            const nextLimit = extractRelationshipAnalysisMaxBatchSize(settingsRes);
            setMaxBatchSize(nextLimit);
            setSelectedForAnalysis((prev) =>
              prev.length > nextLimit ? prev.slice(0, nextLimit) : prev,
            );
          })
          .catch(() => {});
      }
      const formatted = formatRelationshipLoadError(caught);
      setNotification({
        type: "error",
        message: `${formatted.title}: ${formatted.message}`,
      });
    } finally {
      setIsAnalyzingBatch(false);
      setAnalyzingSingleId(null);
    }
  };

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
    const reviewStatus = statusTab === "ALL" ? undefined : statusTab;

    return fetchSsksCandidateRelationshipsPage({
      limit: pageSize,
      offset: (page - 1) * pageSize,
      review_status: reviewStatus as CandidateReviewStatus | undefined,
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

  const handleDrawerSuccess = (
    updated: CandidateRelationshipItem,
    action: "APPROVE" | "REJECT" | "ASSESS",
  ) => {
    const srcName = skillNames[updated.source_skill_id] || updated.source_skill_id;
    const tgtName = skillNames[updated.target_skill_id] || updated.target_skill_id;

    if (action === "APPROVE") {
      setNotification({
        type: "success",
        message: `Candidate relationship between "${srcName}" and "${tgtName}" was successfully verified, promoted to canonical, and published into active knowledge.`,
      });
    } else if (action === "ASSESS") {
      setNotification({
        type: "success",
        message: `Candidate relationship between "${srcName}" and "${tgtName}" was assessed (${updated.assessment_outcome ?? "ASSESSED"}).`,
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
      <div className="min-w-[125px] max-w-[185px]">
        <p className="truncate font-semibold text-[#141413]" title={name || skillId}>
          {name || skillId}
        </p>
        <p className="mt-0.5 truncate font-mono text-[11px] text-[#6b6979]" title={skillId}>
          {skillId}
        </p>
      </div>
    );
  };

  const columns: DataTableColumn<CandidateRelationshipItem>[] = [
    {
      key: "select_ai",
      header: `AI (${selectedForAnalysis.length}/${maxBatchSize})`,
      cellClassName: "w-14 text-center",
      render: (cand) => {
        const eligible = cand.review_status === "PENDING";
        const checked = selectedForAnalysis.includes(cand.candidate_relationship_id);
        const disabled =
          !eligible ||
          isAnalyzingBatch ||
          (!checked && selectedForAnalysis.length >= maxBatchSize);
        return (
          <input
            type="checkbox"
            checked={checked}
            disabled={disabled}
            aria-label={`Select relationship ${cand.source_skill_id} to ${cand.target_skill_id} for AI analysis`}
            title={
              !eligible
                ? "Only PENDING relationships can be analysed"
                : !checked && selectedForAnalysis.length >= maxBatchSize
                  ? `Maximum ${maxBatchSize} relationships per batch`
                  : "Select for AI analysis"
            }
            onClick={(e) => e.stopPropagation()}
            onChange={() => toggleCandidateForAnalysis(cand.candidate_relationship_id)}
            className="size-4 rounded border-[#d8d3c8] text-[#5b3df5] focus:ring-[#5b3df5] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
          />
        );
      },
    },
    {
      key: "source",
      header: "Source Skill",
      cellClassName: "max-w-[195px]",
      render: (cand) => renderSkillCell(cand.source_skill_id),
    },
    {
      key: "relationship",
      header: "Proposed Relationship",
      cellClassName: "whitespace-nowrap",
      render: (cand) => (
        <div className="space-y-1">
          <div className="flex items-center gap-1.5 whitespace-nowrap">
            <StatusBadge
              tone={resolveRelationshipTypeTone(cand.proposed_relationship_type)}
              label={formatRelationshipType(cand.proposed_relationship_type)}
            />
            <ArrowRight className="size-3.5 shrink-0 text-[#8c8899]" aria-hidden="true" />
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
      cellClassName: "max-w-[195px]",
      render: (cand) => renderSkillCell(cand.target_skill_id),
    },
    {
      key: "submitted",
      header: "Created",
      cellClassName: "whitespace-nowrap",
      render: (cand) => (
        <span className="whitespace-nowrap text-xs text-[#4a4752]">
          {formatShortDate(cand.created_at)}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      cellClassName: "whitespace-nowrap",
      render: (cand) => (
        <div className="space-y-1">
          <StatusBadge status={cand.review_status} dot />
          {cand.canonical_relationship_id && (
            <p
              className="max-w-[125px] truncate font-mono text-[10px] text-[#6b6979]"
              title={cand.canonical_relationship_id}
            >
              {cand.canonical_relationship_id}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "ai_status",
      header: "AI Advisory",
      cellClassName: "whitespace-nowrap",
      render: (cand) => {
        const analysis = analysesByCandidateId[cand.candidate_relationship_id];
        if (!analysis) {
          return <StatusBadge label="Not Analysed" tone="neutral" />;
        }
        if (analysis.analysis_status === "FAILED") {
          return <StatusBadge label="Analysis Failed" tone="danger" />;
        }
        if (analysis.analysis_status === "PENDING") {
          return <StatusBadge label="Pending" tone="warning" />;
        }
        return (
          <div className="space-y-0.5">
            <StatusBadge
              label={formatRelationshipAiOutcomeLabel(analysis.assessment_outcome)}
              tone={
                analysis.assessment_outcome === "PROPOSE_RELATIONSHIP"
                  ? "violet"
                  : analysis.assessment_outcome === "NO_RELATION"
                    ? "warning"
                    : "neutral"
              }
            />
            {analysis.suggested_relationship_type && (
              <p className="font-mono text-[10px] text-[#4a2fd0]">
                {analysis.suggested_relationship_type}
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
      render: (cand) => (
        <div className="inline-flex items-center justify-end gap-1.5">
          {cand.review_status === "PENDING" && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={isAnalyzingBatch}
              loading={analyzingSingleId === cand.candidate_relationship_id}
              onClick={(e) => {
                e.stopPropagation();
                void runAiAnalysis([cand.candidate_relationship_id], { isSingle: true });
              }}
              leftIcon={
                analyzingSingleId === cand.candidate_relationship_id ? undefined : (
                  <Sparkles className="size-3.5" aria-hidden="true" />
                )
              }
            >
              Analyse
            </Button>
          )}
          <Button
            type="button"
            variant={cand.review_status === "PENDING" ? "primary" : "secondary"}
            size="sm"
            leftIcon={<Eye className="size-3.5" aria-hidden="true" />}
            onClick={(e) => {
              e.stopPropagation();
              setInspectCandidate(cand);
            }}
          >
            {cand.review_status === "PENDING" ? "Review" : "Inspect"}
          </Button>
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
        title={
          <>
            Candidate <em className="text-[#5b3df5]">Relationship Review</em>
          </>
        }
        description="Inspect supporting evidence, adjust relationship direction and ontology type, and publish verified relationships to SSKS."
        actions={
          <>
            <Link
              href="/admin/candidates/entities"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>Entity Reviews</span>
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
                : `Analyse Pending Relationships (${selectedForAnalysis.length}/${maxBatchSize})`}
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
            { id: "ASSESSED", label: "Assessed" },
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

      {/* Unified Evidence, Refinement & Review Drawer */}
      <CandidateRelationshipDetailDrawer
        candidate={inspectCandidate}
        skillsMap={skillsMap}
        sources={sources}
        reviewerId={reviewerId}
        onClose={() => setInspectCandidate(null)}
        onSuccess={handleDrawerSuccess}
        onAnalysisComplete={(analysis) => {
          setAnalysesByCandidateId((prev) => ({
            ...prev,
            [analysis.candidate_relationship_id]: analysis,
          }));
        }}
      />
    </div>
  );
}
