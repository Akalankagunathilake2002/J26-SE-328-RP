"use client";

import { useCallback, useState } from "react";
import { RefreshCw, RotateCcw, Search, ShieldAlert } from "lucide-react";

import {
  fetchSsksEmbeddingStatusesPage,
  fetchSsksEmbeddingSummary,
  regenerateFailedSsksEmbeddings,
  regenerateSsksSkillEmbedding,
  type PaginatedListResult,
  type SkillEmbeddingLifecycleSummary,
  type SkillEmbeddingStatusItem,
} from "@/lib/ssksApi";
import {
  Button,
  DataTable,
  DEFAULT_ADMIN_PAGE_SIZE,
  ErrorState,
  FilterBar,
  PageHeader,
  Pagination,
  SelectFilter,
  StatusBadge,
  type DataTableColumn,
} from "@/components/admin/ui";

export interface EmbeddingsManagementViewProps {
  initialSummary?: SkillEmbeddingLifecycleSummary | null;
  initialPage?: PaginatedListResult<SkillEmbeddingStatusItem>;
  initialError?: string | null;
}

const SYNC_STATUS_OPTIONS = [
  { value: "", label: "All Statuses" },
  { value: "READY", label: "Ready" },
  { value: "PENDING", label: "Pending" },
  { value: "STALE", label: "Stale" },
  { value: "FAILED", label: "Failed" },
  { value: "NOT_REQUIRED", label: "Not Required" },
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

function statusToneForSync(syncStatus: string) {
  switch (syncStatus.toUpperCase()) {
    case "READY":
      return "success" as const;
    case "PENDING":
    case "STALE":
      return "warning" as const;
    case "FAILED":
      return "danger" as const;
    default:
      return "neutral" as const;
  }
}

export function EmbeddingsManagementView({
  initialSummary = null,
  initialPage,
  initialError = null,
}: EmbeddingsManagementViewProps) {
  const [summary, setSummary] = useState<SkillEmbeddingLifecycleSummary | null>(initialSummary);
  const [items, setItems] = useState<SkillEmbeddingStatusItem[]>(initialPage?.items ?? []);
  const [totalCount, setTotalCount] = useState<number | null>(initialPage?.totalCount ?? null);
  const [hasNextPage, setHasNextPage] = useState<boolean>(initialPage?.hasNextPage ?? false);
  const [statusFilter, setStatusFilter] = useState("");
  const [skillIdQuery, setSkillIdQuery] = useState("");
  const [page, setPage] = useState(1);
  const [isLoading, setIsLoading] = useState(false);
  const [actionBusyKey, setActionBusyKey] = useState<string | null>(null);
  const [confirmTarget, setConfirmTarget] = useState<"failed" | string | null>(null);
  const [feedback, setFeedback] = useState<{ tone: "success" | "error"; message: string } | null>(
    null,
  );
  const [error, setError] = useState<string | null>(initialError);

  const loadData = useCallback(
    async (nextPage: number, nextStatus: string, nextSkillId: string) => {
      setIsLoading(true);
      setError(null);
      try {
        const [sumRes, pageRes] = await Promise.all([
          fetchSsksEmbeddingSummary(),
          fetchSsksEmbeddingStatusesPage({
            limit: DEFAULT_ADMIN_PAGE_SIZE,
            offset: (nextPage - 1) * DEFAULT_ADMIN_PAGE_SIZE,
            sync_status: nextStatus || undefined,
            skill_id: nextSkillId.trim() || undefined,
          }),
        ]);
        setSummary(sumRes);
        setItems(pageRes.items);
        setTotalCount(pageRes.totalCount);
        setHasNextPage(pageRes.hasNextPage);
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load SSKS embedding lifecycle status.",
        );
      } finally {
        setIsLoading(false);
      }
    },
    [],
  );

  const handleRegenerateSkill = async (skillId: string) => {
    setActionBusyKey(skillId);
    setFeedback(null);
    try {
      const updated = await regenerateSsksSkillEmbedding(skillId);
      setConfirmTarget(null);
      setFeedback({
        tone: "success",
        message: `Skill ${updated.skill_id} requeued (${updated.sync_status}) for embedding generation.`,
      });
      await loadData(page, statusFilter, skillIdQuery);
    } catch (err) {
      setFeedback({
        tone: "error",
        message: err instanceof Error ? err.message : `Failed to requeue ${skillId}.`,
      });
    } finally {
      setActionBusyKey(null);
    }
  };

  const handleRegenerateFailed = async () => {
    setActionBusyKey("failed");
    setFeedback(null);
    try {
      const result = await regenerateFailedSsksEmbeddings();
      setConfirmTarget(null);
      setFeedback({
        tone: "success",
        message: `Requeued ${result.requeued_count} failed skill embedding(s) for worker processing.`,
      });
      await loadData(page, statusFilter, skillIdQuery);
    } catch (err) {
      setFeedback({
        tone: "error",
        message: err instanceof Error ? err.message : "Failed to requeue failed embeddings.",
      });
    } finally {
      setActionBusyKey(null);
    }
  };

  const columns: DataTableColumn<SkillEmbeddingStatusItem>[] = [
    {
      key: "skill",
      header: "Canonical Skill",
      widthClassName: "w-[150px]",
      render: (row) => (
        <span className="font-mono text-xs font-semibold text-[#141413]">{row.skill_id}</span>
      ),
    },
    {
      key: "status",
      header: "Sync Status",
      widthClassName: "w-[150px]",
      render: (row) => (
        <StatusBadge
          tone={statusToneForSync(row.sync_status)}
          label={row.sync_status}
          dot
        />
      ),
    },
    {
      key: "retries",
      header: "Retries & Failure",
      widthClassName: "w-[260px]",
      cellClassName: "max-w-[260px]",
      render: (row) => (
        <div className="space-y-0.5 text-xs">
          <p className="text-[#141413] tabular-nums">
            Retries: <span className="font-semibold">{row.retry_count}</span>
            {row.next_retry_at ? ` · Next ${formatDateTime(row.next_retry_at)}` : ""}
          </p>
          {row.last_error && (
            <p className="truncate text-[11px] text-[#8f2631]" title={row.last_error}>
              {row.last_error}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "timestamps",
      header: "Requested / Synced",
      widthClassName: "w-[190px]",
      render: (row) => (
        <div className="space-y-0.5 text-[11px] text-[#5a5663]">
          <p>Req: {formatDateTime(row.requested_at)}</p>
          <p>Sync: {formatDateTime(row.synced_at)}</p>
        </div>
      ),
    },
    {
      key: "actions",
      header: "Action",
      align: "right",
      widthClassName: "w-[180px]",
      render: (row) => {
        if (row.sync_status === "NOT_REQUIRED") {
          return <span className="text-[11px] text-[#6b6979]">Retired</span>;
        }
        if (confirmTarget === row.skill_id) {
          return (
            <div className="inline-flex items-center gap-1.5">
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={actionBusyKey === row.skill_id}
                onClick={() => void handleRegenerateSkill(row.skill_id)}
              >
                Confirm
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setConfirmTarget(null)}
              >
                Cancel
              </Button>
            </div>
          );
        }
        return (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            leftIcon={<RefreshCw className="size-3.5" aria-hidden="true" />}
            onClick={() => setConfirmTarget(row.skill_id)}
          >
            Regenerate
          </Button>
        );
      },
    },
  ];

  const hasActiveFilters = Boolean(statusFilter || skillIdQuery.trim());

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Shared Skill Knowledge Service (SSKS)"
        breadcrumbs={[
          { label: "Admin", href: "/admin" },
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Embeddings" },
        ]}
        title={
          <>
            Embedding <em className="text-[#5b3df5]">Lifecycle</em>
          </>
        }
        description="Monitor canonical skill embedding generation, stale invalidation, retry schedules, and manual regeneration."
        actions={
          <>
            {summary && summary.failed_count > 0 && (
              confirmTarget === "failed" ? (
                <div className="inline-flex items-center gap-2">
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    disabled={actionBusyKey === "failed"}
                    onClick={() => void handleRegenerateFailed()}
                  >
                    Confirm Requeue ({summary.failed_count})
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => setConfirmTarget(null)}
                  >
                    Cancel
                  </Button>
                </div>
              ) : (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  leftIcon={<ShieldAlert className="size-3.5" aria-hidden="true" />}
                  onClick={() => setConfirmTarget("failed")}
                >
                  Regenerate Failed ({summary.failed_count})
                </Button>
              )
            )}
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={isLoading}
              leftIcon={
                <RotateCcw
                  className={`size-3.5 ${isLoading ? "animate-spin" : ""}`}
                  aria-hidden="true"
                />
              }
              onClick={() => void loadData(page, statusFilter, skillIdQuery)}
            >
              Refresh
            </Button>
          </>
        }
      />

      {summary && (
        <>
          <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <div className="rounded-[16px] border border-[#e4dfd5] bg-white px-4 py-3">
              <span className="block text-[11px] font-medium text-[#6b6979]">Active Skills</span>
              <span className="mt-1 font-editorial text-2xl font-semibold text-[#141413] tabular-nums">
                {summary.total_active_skills}
              </span>
            </div>
            <div className="rounded-[16px] border border-[#bfe8cb] bg-[#f4fbf7] px-4 py-3">
              <span className="block text-[11px] font-medium text-[#14592f]">Ready</span>
              <span className="mt-1 font-editorial text-2xl font-semibold text-[#14592f] tabular-nums">
                {summary.ready_count}
              </span>
            </div>
            <div className="rounded-[16px] border border-[#f4dc9c] bg-[#fffaf0] px-4 py-3">
              <span className="block text-[11px] font-medium text-[#6e4500]">Pending</span>
              <span className="mt-1 font-editorial text-2xl font-semibold text-[#6e4500] tabular-nums">
                {summary.pending_count}
              </span>
            </div>
            <div className="rounded-[16px] border border-[#f4dc9c] bg-[#fffaf0] px-4 py-3">
              <span className="block text-[11px] font-medium text-[#6e4500]">Stale</span>
              <span className="mt-1 font-editorial text-2xl font-semibold text-[#6e4500] tabular-nums">
                {summary.stale_count}
              </span>
            </div>
            <div className="rounded-[16px] border border-[#efc2c2] bg-[#fff8f8] px-4 py-3">
              <span className="block text-[11px] font-medium text-[#842a2a]">Failed</span>
              <span className="mt-1 font-editorial text-2xl font-semibold text-[#842a2a] tabular-nums">
                {summary.failed_count}
              </span>
            </div>
            <div className="rounded-[16px] border border-[#e4dfd5] bg-white px-4 py-3">
              <span className="block text-[11px] font-medium text-[#6b6979]">Not Required</span>
              <span className="mt-1 font-editorial text-2xl font-semibold text-[#4a4752] tabular-nums">
                {summary.not_required_count}
              </span>
            </div>
          </section>

          <section className="rounded-[16px] border border-[#e4dfd5] bg-white px-4 py-3 text-xs text-[#4a4752] flex flex-wrap items-center justify-between gap-3">
            <div>
              <span className="font-semibold text-[#141413]">Active Model:</span>{" "}
              <span className="font-mono">{summary.embedding_model}</span> ·{" "}
              <span className="font-mono">rev {summary.model_revision.slice(0, 12)}</span> ·{" "}
              <span>{summary.embedding_dimension}-d</span>
              {summary.missing_status_count > 0 && (
                <span className="ml-2 font-semibold text-[#8f2631]">
                  · {summary.missing_status_count} active skill(s) missing status row
                </span>
              )}
            </div>
            <div className="text-[11px] text-[#6b6979]">
              Last Synced: {formatDateTime(summary.last_synced_at)} · Last Failure:{" "}
              {formatDateTime(summary.last_failure_at)}
            </div>
          </section>
        </>
      )}

      {feedback && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs font-medium ${
            feedback.tone === "success"
              ? "border-[#bfe8cb] bg-[#f4fbf7] text-[#14592f]"
              : "border-[#efc2c2] bg-[#fff8f8] text-[#842a2a]"
          }`}
        >
          {feedback.message}
        </div>
      )}

      {error && (
        <ErrorState
          variant="banner"
          title="Embedding Lifecycle Unavailable"
          message={error}
        />
      )}

      <DataTable
        columns={columns}
        rows={items}
        getRowKey={(row) => `${row.skill_id}:${row.embedding_model}`}
        isLoading={isLoading}
        loadingMessage="Loading skill embedding statuses..."
        error={error}
        errorTitle="Failed to Load Embedding Statuses"
        onRetry={() => void loadData(page, statusFilter, skillIdQuery)}
        emptyTitle="No embedding status records match this filter"
        emptyDescription="Adjust the status filter or search by canonical Skill ID."
        toolbar={
          <FilterBar
            hasActiveFilters={hasActiveFilters}
            onReset={() => {
              setStatusFilter("");
              setSkillIdQuery("");
              setPage(1);
              void loadData(1, "", "");
            }}
            resetLabel="Reset filters"
          >
            <SelectFilter
              value={statusFilter}
              onChange={(val) => {
                setStatusFilter(val);
                setPage(1);
                void loadData(1, val, skillIdQuery);
              }}
              options={SYNC_STATUS_OPTIONS}
              ariaLabel="Filter by embedding sync status"
            />
            <div className="flex min-w-[220px] flex-1 items-center gap-2">
              <div className="relative flex-1">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-[#8a877f]"
                  aria-hidden="true"
                />
                <input
                  type="text"
                  value={skillIdQuery}
                  onChange={(e) => setSkillIdQuery(e.target.value)}
                  placeholder="Filter by Skill ID (e.g. SK-000100)..."
                  aria-label="Skill ID"
                  className="h-10 w-full rounded-[12px] border border-[#ddd7cb] bg-white pl-8 pr-3 text-xs text-[#141413] placeholder:text-[#8a877f] focus:border-[#5b3df5] focus:outline-none focus:ring-4 focus:ring-[#5b3df5]/15"
                />
              </div>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => {
                  setPage(1);
                  void loadData(1, statusFilter, skillIdQuery);
                }}
              >
                Lookup
              </Button>
            </div>
          </FilterBar>
        }
        footer={
          <Pagination
            page={page}
            pageSize={DEFAULT_ADMIN_PAGE_SIZE}
            totalCount={totalCount}
            itemCount={items.length}
            hasNextPage={hasNextPage}
            isLoading={isLoading}
            itemLabel="embedding statuses"
            onPageChange={(next) => {
              setPage(next);
              void loadData(next, statusFilter, skillIdQuery);
            }}
          />
        }
      />
    </div>
  );
}
