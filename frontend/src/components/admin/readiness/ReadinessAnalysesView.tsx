"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { AlertCircle, Eye, RotateCcw } from "lucide-react";

import {
  formatAnalysisReference,
  type AnalysisHistoryItem,
  type AnalysisHistoryResponse,
} from "@/lib/readinessApi";
import {
  fetchAdminAnalyses,
  formatReadinessAdminError,
} from "@/lib/readinessAdminApi";
import type { StudentDirectoryEntry } from "@/lib/readinessServer";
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
  studentDirectory?: Record<string, StudentDirectoryEntry>;
  roleOptions?: Array<{ value: string; label: string }>;
}

const STATUS_FILTER_OPTIONS = [
  { value: "", label: "All Statuses" },
  { value: "COMPLETED", label: "Completed" },
  { value: "PROCESSING", label: "Processing" },
  { value: "FAILED", label: "Failed" },
  { value: "PENDING", label: "Pending" },
];

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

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

function formatCareerLevel(level: string | null | undefined): string | null {
  if (!level) return null;
  return level.replace(/_/g, " ");
}

function formatProfileTypeLabel(type: string | null | undefined): string {
  if (!type) return "Role";
  return type.toUpperCase() === "VACANCY" ? "Vacancy" : "Role";
}

export function ReadinessAnalysesView({
  initialResponse,
  initialError = null,
  studentDirectory = {},
  roleOptions = [],
}: ReadinessAnalysesViewProps) {
  const hasSeed = initialResponse !== undefined;
  const roleDatalistId = useId();
  const studentDatalistId = useId();

  const [items, setItems] = useState<AnalysisHistoryItem[]>(initialResponse?.items ?? []);
  const [totalCount, setTotalCount] = useState<number>(initialResponse?.total ?? 0);
  const [statusFilter, setStatusFilter] = useState("");
  const [roleIdInput, setRoleIdInput] = useState("");
  const [userIdInput, setUserIdInput] = useState("");
  const [debouncedRoleId, setDebouncedRoleId] = useState("");
  const [debouncedUserId, setDebouncedUserId] = useState("");
  const [studentValidationNote, setStudentValidationNote] = useState<string | null>(null);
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
      const rawUser = userIdInput.trim();

      let nextValidUser = "";
      if (!rawUser) {
        setStudentValidationNote(null);
      } else if (UUID_RE.test(rawUser)) {
        nextValidUser = rawUser;
        setStudentValidationNote(null);
      } else {
        // Resolve exact match from loaded student directory when an admin types an email/name
        const matched = Object.values(studentDirectory).find(
          (stu) =>
            stu.email.toLowerCase() === rawUser.toLowerCase() ||
            stu.full_name.toLowerCase() === rawUser.toLowerCase(),
        );
        if (matched) {
          nextValidUser = matched.id;
          setStudentValidationNote(null);
        } else {
          setStudentValidationNote(
            "Enter a valid Student ID (UUID) or select a listed student.",
          );
          return;
        }
      }

      setDebouncedRoleId((prev) => {
        if (prev !== nextRole) setPage(1);
        return nextRole;
      });
      setDebouncedUserId((prev) => {
        if (prev !== nextValidUser) setPage(1);
        return nextValidUser;
      });
    }, 280);
    return () => clearTimeout(timer);
  }, [roleIdInput, userIdInput, studentDirectory]);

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
      setErrorInfo(
        formatReadinessAdminError(
          err,
          "Unable to load readiness evaluations from Career Readiness Engine (C03).",
        ),
      );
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
        setErrorInfo(
          formatReadinessAdminError(
            err,
            "Unable to load readiness evaluations from Career Readiness Engine (C03).",
          ),
        );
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
    setStudentValidationNote(null);
    setPage(1);
  };

  const columns: DataTableColumn<AnalysisHistoryItem>[] = [
    {
      key: "reference",
      header: "Reference",
      widthClassName: "w-[130px]",
      cellClassName: "whitespace-nowrap",
      render: (item) => {
        const refCode = formatAnalysisReference(item.analysis_id);
        return (
          <div className="space-y-1">
            <span
              className="block font-mono text-xs font-semibold text-[#141413]"
              title={item.analysis_id}
            >
              {refCode}
            </span>
            <span className="inline-flex rounded border border-[#ddd2ff] bg-[#f7f5ff] px-1.5 py-0.5 text-[10px] font-semibold text-[#4a2fd0]">
              {formatProfileTypeLabel(item.profile_type)}
            </span>
          </div>
        );
      },
    },
    {
      key: "student",
      header: "Student",
      widthClassName: "w-[175px]",
      cellClassName: "max-w-[175px]",
      render: (item) => {
        const studentInfo = studentDirectory[item.user_id];
        const shortId = item.user_id.replace(/-/g, "").slice(0, 8).toUpperCase();
        return (
          <div className="min-w-0 max-w-[165px]">
            <p
              className="truncate text-xs font-semibold text-[#141413]"
              title={studentInfo ? `${studentInfo.full_name} (${item.user_id})` : item.user_id}
            >
              {studentInfo ? studentInfo.full_name : `Student #${shortId}`}
            </p>
            <p
              className="mt-0.5 truncate text-[11px] text-[#6b6979]"
              title={item.user_id}
            >
              {studentInfo?.email || `ID #${shortId}`}
            </p>
          </div>
        );
      },
    },
    {
      key: "role",
      header: "Target Role",
      widthClassName: "w-[195px]",
      cellClassName: "max-w-[195px]",
      render: (item) => {
        const title = item.role_name || item.roleName || item.role_id;
        const levelLabel = formatCareerLevel(item.career_level);
        return (
          <div className="min-w-0 max-w-[185px]">
            <p className="truncate font-semibold text-[#141413]" title={title}>
              {title}
            </p>
            <p className="mt-0.5 truncate text-[11px] text-[#6b6979]">
              {levelLabel ? `${levelLabel} · ${item.role_id}` : item.role_id}
            </p>
          </div>
        );
      },
    },
    {
      key: "score",
      header: "Readiness Score",
      widthClassName: "w-[125px]",
      cellClassName: "whitespace-nowrap",
      render: (item) => {
        const isUnfinished = item.status === "FAILED" || item.status === "PROCESSING" || item.status === "PENDING";
        const scoreVal = isUnfinished && item.readiness_percentage === null ? null : item.readiness_percentage;
        return (
          <div>
            <p
              className={`font-semibold tabular-nums ${
                scoreVal === null ? "text-xs text-[#6b6979]" : "text-sm text-[#141413]"
              }`}
            >
              {formatPct(scoreVal)}
            </p>
            {item.baseline_readiness_percentage !== null &&
              item.baseline_readiness_percentage !== undefined && (
                <p className="text-[11px] text-[#6b6979] tabular-nums">
                  Baseline: {formatPct(item.baseline_readiness_percentage)}
                </p>
              )}
          </div>
        );
      },
    },
    {
      key: "status",
      header: "Status",
      widthClassName: "w-[120px]",
      cellClassName: "whitespace-nowrap",
      render: (item) => <StatusBadge status={item.status} dot />,
    },
    {
      key: "config",
      header: "Config Version",
      widthClassName: "w-[120px]",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <span className="inline-flex rounded-md border border-[#e4dfd5] bg-[#faf8f5] px-2 py-0.5 font-mono text-[11px] font-medium text-[#141413]">
          v{item.scoring_config_version || "1.0"}
        </span>
      ),
    },
    {
      key: "date",
      header: "Analysis Date",
      widthClassName: "w-[135px]",
      cellClassName: "whitespace-nowrap text-xs text-[#5a5663]",
      render: (item) => formatDateTime(item.completed_at ?? item.started_at),
    },
    {
      key: "actions",
      header: "Action",
      align: "right",
      widthClassName: "w-[96px]",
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

  const studentList = Object.values(studentDirectory);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Career Readiness Engine (C03)"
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
        description="Read-only ledger of student evaluations completed by the Career Readiness Engine (C03). Historical scores, profile versions, and configuration snapshots remain immutable."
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

      {studentValidationNote && (
        <p className="text-xs font-medium text-[#8f2631]">{studentValidationNote}</p>
      )}

      <DataTable
        columns={columns}
        rows={items}
        getRowKey={(item) => item.analysis_id}
        isLoading={isLoading}
        loadingMessage="Loading readiness evaluation history..."
        error={errorInfo ? `${errorInfo.title}: ${errorInfo.message}` : null}
        errorTitle="Failed to Load Analysis History"
        onRetry={() => void loadAnalyses()}
        emptyTitle="No readiness analyses match these filters"
        emptyDescription="Clear the status, target role, or student filter to inspect other recorded readiness evaluations."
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
            <div className="min-w-[200px]">
              <input
                type="text"
                list={roleOptions.length > 0 ? roleDatalistId : undefined}
                value={roleIdInput}
                onChange={(e) => setRoleIdInput(e.target.value)}
                placeholder="Filter by target role..."
                aria-label="Filter by target role"
                className="h-10 w-full rounded-[12px] border border-[#ddd7cb] bg-white px-3 text-xs text-[#141413] placeholder:text-[#8a877f] focus:border-[#5b3df5] focus:outline-none focus:ring-4 focus:ring-[#5b3df5]/15"
              />
              {roleOptions.length > 0 && (
                <datalist id={roleDatalistId}>
                  {roleOptions.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </datalist>
              )}
            </div>
            <div className="min-w-[210px]">
              <input
                type="text"
                list={studentList.length > 0 ? studentDatalistId : undefined}
                value={userIdInput}
                onChange={(e) => setUserIdInput(e.target.value)}
                placeholder="Filter by student..."
                aria-label="Filter by student"
                className="h-10 w-full rounded-[12px] border border-[#ddd7cb] bg-white px-3 text-xs text-[#141413] placeholder:text-[#8a877f] focus:border-[#5b3df5] focus:outline-none focus:ring-4 focus:ring-[#5b3df5]/15"
              />
              {studentList.length > 0 && (
                <datalist id={studentDatalistId}>
                  {studentList.map((stu) => (
                    <option key={stu.id} value={stu.id}>
                      {stu.full_name} ({stu.email})
                    </option>
                  ))}
                </datalist>
              )}
            </div>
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
        studentDirectory={studentDirectory}
        onClose={() => setSelectedAnalysis(null)}
      />
    </div>
  );
}
