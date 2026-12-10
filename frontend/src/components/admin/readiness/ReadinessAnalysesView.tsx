"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AlertCircle, Eye, RotateCcw } from "lucide-react";

import type { AnalysisHistoryItem, AnalysisHistoryResponse } from "@/lib/readinessApi";
import {
  fetchAdminAnalyses,
  formatReadinessAdminError,
} from "@/lib/readinessAdminApi";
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
import { ReadinessAnalysisDetailDrawer } from "./ReadinessAnalysisDetailDrawer";

export interface ReadinessAnalysesViewProps {
  initialResponse?: AnalysisHistoryResponse;
  initialError?: string | null;
}

const STATUS_FILTER_OPTIONS = [
  { value: "", label: "All Statuses" },
  { value: "COMPLETED", label: "COMPLETED" },
  { value: "FAILED", label: "FAILED" },
  { value: "PROCESSING", label: "PROCESSING" },
  { value: "PENDING", label: "PENDING" },
];

function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Not calculated";
  }
  return `${value.toFixed(1)}%`;
}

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

export function ReadinessAnalysesView({
  initialResponse,
  initialError = null,
}: ReadinessAnalysesViewProps) {
  const hasSeed = initialResponse !== undefined;

  const [items, setItems] = useState<AnalysisHistoryItem[]>(initialResponse?.items ?? []);
  const [totalCount, setTotalCount] = useState<number>(initialResponse?.total ?? 0);
  const [statusFilter, setStatusFilter] = useState("");
  const [roleIdInput, setRoleIdInput] = useState("");
  const [userIdInput, setUserIdInput] = useState("");
  const [debouncedRoleId, setDebouncedRoleId] = useState("");
  const [debouncedUserId, setDebouncedUserId] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_ADMIN_PAGE_SIZE);
  const [isLoading, setIsLoading] = useState<boolean>(!hasSeed && !initialError);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    requiresRelogin?: boolean;
  } | null>(() =>
    initialError
      ? { title: "Failed to Load Analysis History", message: initialError }
      : null,
  );
  const [selectedAnalysis, setSelectedAnalysis] = useState<AnalysisHistoryItem | null>(null);

  const skipInitialFetchRef = useRef<boolean>(hasSeed && !initialError);
  const requestSeqRef = useRef(0);

  useEffect(() => {
    const timer = setTimeout(() => {
      const nextRole = roleIdInput.trim();
      const nextUser = userIdInput.trim();
      setDebouncedRoleId((prev) => {
        if (prev !== nextRole) setPage(1);
        return nextRole;
      });
      setDebouncedUserId((prev) => {
        if (prev !== nextUser) setPage(1);
        return nextUser;
      });
    }, 280);
    return () => clearTimeout(timer);
  }, [roleIdInput, userIdInput]);

  const loadAnalyses = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    setIsLoading(true);
    setErrorInfo(null);
    try {
      const res = await fetchAdminAnalyses({
        limit: pageSize,
        offset: (page - 1) * pageSize,
        status: statusFilter || undefined,
        role_id: debouncedRoleId || undefined,
        user_id: debouncedUserId || undefined,
      });
      if (seq !== requestSeqRef.current) return;
      setItems(res.items);
      setTotalCount(res.total);
    } catch (err) {
      if (seq !== requestSeqRef.current) return;
      setItems([]);
      setTotalCount(0);
      setErrorInfo(formatReadinessAdminError(err, "Failed to load readiness analyses."));
    } finally {
      if (seq === requestSeqRef.current) setIsLoading(false);
    }
  }, [page, pageSize, statusFilter, debouncedRoleId, debouncedUserId]);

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
        const res = await fetchAdminAnalyses({
          limit: pageSize,
          offset: (page - 1) * pageSize,
          status: statusFilter || undefined,
          role_id: debouncedRoleId || undefined,
          user_id: debouncedUserId || undefined,
        });
        if (!active || seq !== requestSeqRef.current) return;
        setItems(res.items);
        setTotalCount(res.total);
      } catch (err) {
        if (!active || seq !== requestSeqRef.current) return;
        setItems([]);
        setTotalCount(0);
        setErrorInfo(formatReadinessAdminError(err, "Failed to load readiness analyses."));
      } finally {
        if (active && seq === requestSeqRef.current) setIsLoading(false);
      }
    };

    void run();
    return () => {
      active = false;
    };
  }, [page, pageSize, statusFilter, debouncedRoleId, debouncedUserId]);

  const hasActiveFilters = Boolean(statusFilter || roleIdInput || userIdInput);
  const hasNextPage = (page - 1) * pageSize + items.length < totalCount;

  const handleResetFilters = () => {
    setStatusFilter("");
    setRoleIdInput("");
    setUserIdInput("");
    setDebouncedRoleId("");
    setDebouncedUserId("");
    setPage(1);
  };

  const columns: DataTableColumn<AnalysisHistoryItem>[] = [
    {
      key: "role",
      header: "Target Role & Analysis",
      widthClassName: "w-[225px]",
      cellClassName: "max-w-[225px]",
      render: (item) => {
        const title = item.role_name || item.roleName || item.role_id;
        return (
          <div className="min-w-0 max-w-[215px]">
            <p className="truncate font-semibold text-[#141413]" title={title}>
              {title}
            </p>
            <p
              className="mt-0.5 truncate font-mono text-[10px] text-[#6b6979]"
              title={`${item.role_id} · ${item.analysis_id}`}
            >
              {item.role_id} · {item.analysis_id}
            </p>
          </div>
        );
      },
    },
    {
      key: "student",
      header: "Student & Snapshot",
      cellClassName: "max-w-[175px]",
      render: (item) => (
        <div className="min-w-0 max-w-[165px]">
          <p className="truncate font-mono text-[11px] text-[#141413]" title={item.user_id}>
            User: {item.user_id}
          </p>
          <p
            className="truncate font-mono text-[10px] text-[#6b6979]"
            title={item.user_skill_profile_id}
          >
            Profile: {item.user_skill_profile_id}
          </p>
        </div>
      ),
    },
    {
      key: "score",
      header: "Readiness Score",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <div>
          <p className="font-semibold text-[#141413] tabular-nums">
            {formatPct(item.readiness_percentage)}
          </p>
          {item.baseline_readiness_percentage !== null && (
            <p className="text-[11px] text-[#6b6979] tabular-nums">
              Baseline: {formatPct(item.baseline_readiness_percentage)}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "versions",
      header: "Method & Config",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <div className="space-y-0.5 text-[11px]">
          <p className="font-medium text-[#141413]">{item.matching_method}</p>
          <p className="font-mono text-[10px] text-[#6b6979]">
            Config v{item.scoring_config_version || "1.0"}
          </p>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status & Started",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <div className="space-y-1">
          <StatusBadge status={item.status} dot />
          <p className="text-[11px] text-[#5a5663]">{formatDateTime(item.started_at)}</p>
        </div>
      ),
    },
    {
      key: "actions",
      header: "Action",
      align: "right",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <Button
          type="button"
          variant="secondary"
          size="sm"
          leftIcon={<Eye className="size-3.5" aria-hidden="true" />}
          onClick={(e) => {
            e.stopPropagation();
            setSelectedAnalysis(item);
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
          { label: "Analysis History" },
        ]}
        title={
          <>
            Readiness Analysis <em className="text-[#5b3df5]">History</em>
          </>
        }
        description="Read-only historical execution log of C03 student readiness evaluations, pinned snapshot versions, and deterministic scoring outputs."
        actions={
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => void loadAnalyses()}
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
        }
      />

      {errorInfo?.requiresRelogin && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#f3c5ca] bg-[#fff5f6] px-4 py-3 text-xs text-[#8f2631]">
          <div className="flex items-center gap-2">
            <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
            <span>
              <strong className="font-semibold">{errorInfo.title}:</strong> {errorInfo.message}
            </span>
          </div>
          <Link href="/login?next=/admin/readiness/analyses" className="font-semibold underline">
            Sign in again
          </Link>
        </div>
      )}

      <DataTable
        columns={columns}
        rows={items}
        getRowKey={(item) => item.analysis_id}
        isLoading={isLoading}
        loadingMessage="Loading readiness analysis history..."
        error={errorInfo ? `${errorInfo.title}: ${errorInfo.message}` : null}
        errorTitle="Failed to Load Analysis History"
        onRetry={() => void loadAnalyses()}
        emptyTitle="No readiness analyses match these filters"
        emptyDescription="Try clearing the role ID, student UUID, or status filter to inspect other historical runs."
        emptyAction={
          hasActiveFilters ? (
            <Button type="button" variant="secondary" size="sm" onClick={handleResetFilters}>
              Reset filters
            </Button>
          ) : undefined
        }
        onRowClick={(item) => setSelectedAnalysis(item)}
        selectedRowKey={selectedAnalysis?.analysis_id ?? null}
        toolbar={
          <FilterBar
            hasActiveFilters={hasActiveFilters}
            onReset={handleResetFilters}
            resetLabel="Reset filters"
          >
            <SelectFilter
              value={statusFilter}
              onChange={(val) => {
                setStatusFilter(val);
                setPage(1);
              }}
              options={STATUS_FILTER_OPTIONS}
              ariaLabel="Filter by analysis status"
            />
            <input
              type="text"
              value={roleIdInput}
              onChange={(e) => setRoleIdInput(e.target.value)}
              placeholder="Role ID (e.g. RL-000003 or UUID)..."
              aria-label="Filter by role ID"
              className="h-10 rounded-[12px] border border-[#ddd7cb] bg-white px-3 text-xs text-[#141413] placeholder:text-[#8a877f] focus:border-[#5b3df5] focus:outline-none focus:ring-4 focus:ring-[#5b3df5]/15"
            />
            <input
              type="text"
              value={userIdInput}
              onChange={(e) => setUserIdInput(e.target.value)}
              placeholder="Student User UUID (optional)..."
              aria-label="Filter by student user UUID"
              className="h-10 rounded-[12px] border border-[#ddd7cb] bg-white px-3 text-xs text-[#141413] placeholder:text-[#8a877f] focus:border-[#5b3df5] focus:outline-none focus:ring-4 focus:ring-[#5b3df5]/15"
            />
          </FilterBar>
        }
        footer={
          <Pagination
            page={page}
            pageSize={pageSize}
            totalCount={totalCount}
            itemCount={items.length}
            hasNextPage={hasNextPage}
            isLoading={isLoading}
            itemLabel="analyses"
            onPageChange={setPage}
            onPageSizeChange={(nextSize) => {
              setPageSize(nextSize);
              setPage(1);
            }}
          />
        }
      />

      <ReadinessAnalysisDetailDrawer
        analysis={selectedAnalysis}
        onClose={() => setSelectedAnalysis(null)}
      />
    </div>
  );
}
