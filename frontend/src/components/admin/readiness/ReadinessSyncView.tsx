"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { AlertTriangle, CheckCircle2, Clock, Info, RefreshCw, XCircle } from "lucide-react";

import {
  formatAnalysisDate,
  ReadinessApiError,
  type IndustryProfileSyncStatusResponse,
  type IndustryProfileSyncSummary,
  type ReadinessHealthResponse,
} from "@/lib/readinessApi";
import {
  fetchAdminReadinessHealth,
  formatReadinessAdminError,
  triggerAdminProfileSync,
} from "@/lib/readinessAdminApi";
import {
  Button,
  ConfirmationModal,
  DEFAULT_ADMIN_PAGE_SIZE,
  DataTable,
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

export interface ReadinessSyncViewProps {
  health: ReadinessHealthResponse | null;
  healthError?: string | null;
  initialEligibleCount: number | null;
  profilesError?: string | null;
  syncStatus?: IndustryProfileSyncStatusResponse | null;
  syncStatusError?: string | null;
}

interface SyncErrorState {
  category:
    | "SERVICE_UNAVAILABLE"
    | "ENDPOINT_UNAVAILABLE"
    | "OPERATION_FAILED"
    | "AUTH_REQUIRED";
  title: string;
  message: string;
  requiresRelogin?: boolean;
}

const OUTCOME_FILTER_OPTIONS = [
  { value: "", label: "All Outcomes" },
  { value: "CREATED", label: "Created Snapshot" },
  { value: "ALREADY_SYNCHRONIZED", label: "Already Synchronised" },
  { value: "NO_LONGER_PUBLISHED", label: "No Longer Published" },
  { value: "EXCLUDED", label: "Excluded" },
  { value: "CONFLICT", label: "Conflict" },
  { value: "FAILED", label: "Failed" },
];

export function ReadinessSyncView({
  health: initialHealth,
  healthError: initialHealthError = null,
  initialEligibleCount,
  profilesError = null,
  syncStatus = null,
  syncStatusError = null,
}: ReadinessSyncViewProps) {
  const [liveHealth, setLiveHealth] = useState<ReadinessHealthResponse | null>(initialHealth);
  const [liveHealthError, setLiveHealthError] = useState<string | null>(initialHealthError);
  const [lastSyncAt, setLastSyncAt] = useState<string | null>(
    syncStatus?.last_successful_sync_at ?? null,
  );
  const [lastSyncBy, setLastSyncBy] = useState<string | null>(
    syncStatus?.last_successful_sync_by ?? null,
  );
  const [syncStatusWarning, setSyncStatusWarning] = useState<string | null>(null);

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [summary, setSummary] = useState<IndustryProfileSyncSummary | null>(null);
  const [errorInfo, setErrorInfo] = useState<SyncErrorState | null>(null);
  const [outcomeFilter, setOutcomeFilter] = useState("");
  const [page, setPage] = useState(1);

  const classifySyncFailure = async (err: unknown): Promise<SyncErrorState> => {
    const formatted = formatReadinessAdminError(
      err,
      "Synchronisation could not be completed.",
    );

    if (formatted.requiresRelogin || formatted.isForbidden) {
      return {
        category: "AUTH_REQUIRED",
        title: formatted.title,
        message: formatted.message,
        requiresRelogin: formatted.requiresRelogin,
      };
    }

    const statusCode =
      err instanceof ReadinessApiError ? err.statusCode : formatted.statusCode;

    // Distinguish whole-service outage from an unavailable sync endpoint (e.g. auth dependency 503)
    let serviceReachable = false;
    try {
      const checkedHealth = await fetchAdminReadinessHealth();
      serviceReachable = checkedHealth.status === "healthy";
      setLiveHealth(checkedHealth);
      setLiveHealthError(null);
    } catch {
      serviceReachable = false;
      setLiveHealth(null);
      setLiveHealthError("Career Readiness Engine (C03) health check failed.");
    }

    if (!serviceReachable) {
      return {
        category: "SERVICE_UNAVAILABLE",
        title: "Readiness Service Unavailable",
        message:
          "The Career Readiness Engine (C03) service is currently unreachable. Please check service availability before retrying.",
      };
    }

    if (
      statusCode === 503 ||
      statusCode === 502 ||
      statusCode === 504 ||
      statusCode === 404 ||
      statusCode === 405
    ) {
      return {
        category: "ENDPOINT_UNAVAILABLE",
        title: "Synchronisation Endpoint Unavailable",
        message: `${formatted.message} The Career Readiness Engine (C03) service itself is online, so the issue is isolated to the profile synchronisation handler or its upstream verification dependencies.`,
      };
    }

    return {
      category: "OPERATION_FAILED",
      title: "Synchronisation Operation Failed",
      message: formatted.message,
    };
  };

  const handleConfirmSync = async () => {
    if (syncing) return;
    setSyncing(true);
    setErrorInfo(null);
    try {
      const result = await triggerAdminProfileSync();
      setSummary(result);
      setPage(1);
      setConfirmOpen(false);

      const cleanSuccess =
        result.sync_succeeded !== false &&
        result.failed_count === 0 &&
        result.conflict_count === 0;
      if (cleanSuccess && result.sync_status_updated !== false) {
        setLastSyncAt(result.synchronized_at);
        setLastSyncBy(result.triggered_by);
        setSyncStatusWarning(null);
      } else if (cleanSuccess && result.sync_status_updated === false) {
        setSyncStatusWarning(
          "Synchronisation completed cleanly, but the last successful synchronisation timestamp could not be saved because checkpoint storage is not initialized (migration 005 pending).",
        );
      } else {
        setSyncStatusWarning(null);
      }
    } catch (err) {
      const classified = await classifySyncFailure(err);
      setErrorInfo(classified);
      setConfirmOpen(false);
    } finally {
      setSyncing(false);
    }
  };

  const filteredItems = useMemo(() => {
    const items = summary?.items ?? [];
    if (!outcomeFilter) return items;
    return items.filter((item) => item.outcome === outcomeFilter);
  }, [summary, outcomeFilter]);

  const startIdx = (page - 1) * DEFAULT_ADMIN_PAGE_SIZE;
  const pageItems = filteredItems.slice(startIdx, startIdx + DEFAULT_ADMIN_PAGE_SIZE);
  const hasNextPage = startIdx + DEFAULT_ADMIN_PAGE_SIZE < filteredItems.length;

  const displayedEligibleCount =
    summary !== null ? summary.active_catalogue_count : initialEligibleCount;

  const summaryOutcomeState: "SUCCESS" | "PARTIAL" | "FAILED" | null = useMemo(() => {
    if (!summary) return null;
    if (
      summary.failed_count > 0 &&
      summary.created_snapshots_count === 0 &&
      summary.already_synchronized_count === 0
    ) {
      return "FAILED";
    }
    if (
      summary.failed_count > 0 ||
      summary.conflict_count > 0 ||
      summary.sync_succeeded === false
    ) {
      return "PARTIAL";
    }
    return "SUCCESS";
  }, [summary]);

  const outcomeColumns: DataTableColumn<IndustryProfileSyncSummary["items"][number]>[] = [
    {
      key: "profile",
      header: "Source Profile",
      cellClassName: "max-w-[240px]",
      render: (item) => (
        <div className="min-w-0 max-w-[230px]">
          <p className="truncate font-semibold text-[#141413]" title={item.primary_observed_title}>
            {item.primary_observed_title}
          </p>
          <p
            className="mt-0.5 truncate font-mono text-[11px] text-[#6b6979]"
            title={item.role_id || item.vacancy_id || item.source_profile_id}
          >
            {item.role_id || item.vacancy_id || item.source_profile_id}
          </p>
        </div>
      ),
    },
    {
      key: "type_version",
      header: "Type & Version",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <div className="inline-flex items-center gap-1.5 whitespace-nowrap">
          <StatusBadge tone="violet" label={item.profile_type} />
          <span className="font-mono text-xs text-[#4a4752]">
            {/^v/i.test(item.profile_version) ? item.profile_version : `v${item.profile_version}`}
          </span>
        </div>
      ),
    },
    {
      key: "status",
      header: "Upstream Status",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <div className="inline-flex items-center gap-1.5 whitespace-nowrap">
          <StatusBadge status={item.profile_status} dot />
          <StatusBadge status={item.mapping_status} />
        </div>
      ),
    },
    {
      key: "outcome",
      header: "Sync Outcome",
      cellClassName: "max-w-[230px]",
      render: (item) => (
        <div className="space-y-1">
          <StatusBadge
            tone={
              item.outcome === "CREATED"
                ? "success"
                : item.outcome === "CONFLICT" || item.outcome === "FAILED"
                  ? "danger"
                  : item.outcome === "EXCLUDED" || item.outcome === "NO_LONGER_PUBLISHED"
                    ? "warning"
                    : "neutral"
            }
            label={item.outcome}
          />
          {item.reason && (
            <p className="truncate text-[11px] text-[#5a5663]" title={item.reason}>
              {item.reason}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "snapshot",
      header: "Snapshot Reference",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <span className="font-mono text-[11px] text-[#4a4752]">
          {item.snapshot_id || "—"}
        </span>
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
          { label: "Synchronisation" },
        ]}
        title={
          <>
            Profile <em className="text-[#5b3df5]">Synchronisation</em>
          </>
        }
        description="Import newly published role and vacancy profiles from Job Market Intelligence (C01) into immutable Career Readiness Engine (C03) assessment snapshots without altering upstream data or past analyses."
        actions={
          <>
            <Link
              href="/admin/readiness/profiles/roles"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>Role Profiles</span>
            </Link>
            <Link
              href="/admin/readiness/profiles/vacancies"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>Vacancy Profiles</span>
            </Link>
          </>
        }
      />

      {/* Availability, Persisted Timestamp & Explicit Trigger Card */}
      <section className="space-y-4 rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                tone={liveHealth?.status === "healthy" ? "success" : "danger"}
                label={
                  liveHealth?.status === "healthy"
                    ? "Career Readiness Engine Online"
                    : "Readiness Service Unavailable"
                }
                dot
              />
              <StatusBadge
                tone="violet"
                label={
                  displayedEligibleCount !== null
                    ? `${displayedEligibleCount} Eligible Profile(s)`
                    : "Catalogue Count Unavailable"
                }
              />
            </div>
            <SectionHeader
              title="Manual Profile Synchronisation"
              description="Synchronisation only runs when an administrator explicitly confirms this action. Opening or refreshing this page never triggers ingestion."
            />
            {(liveHealthError || profilesError || syncStatusError) && (
              <p className="text-xs text-[#8f2631]">
                {liveHealthError || profilesError || syncStatusError}
              </p>
            )}
          </div>

          <Button
            type="button"
            variant="primary"
            size="md"
            disabled={syncing}
            loading={syncing}
            onClick={() => {
              setErrorInfo(null);
              setConfirmOpen(true);
            }}
            leftIcon={<RefreshCw className="size-4" aria-hidden="true" />}
          >
            {syncing ? "Synchronising..." : "Sync Published Profiles"}
          </Button>
        </div>

        <div className="flex flex-col gap-2 rounded-xl border border-[#efebe3] bg-[#faf8f5] px-4 py-3 text-xs text-[#4a4752]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Clock className="size-4 text-[#5b3df5]" aria-hidden="true" />
              <span>
                <strong className="font-semibold text-[#141413]">
                  Last Successful Synchronisation:
                </strong>{" "}
                {lastSyncAt
                  ? `${formatAnalysisDate(lastSyncAt)}${lastSyncBy ? ` (triggered by ${lastSyncBy})` : ""}`
                  : syncStatusError
                    ? `Unavailable (${syncStatusError})`
                    : "No clean synchronisation recorded yet"}
              </span>
            </div>
            <span className="text-[11px] text-[#6b6979]">
              Updated automatically only when a run completes without failures or conflicts.
            </span>
          </div>
          {summary && summaryOutcomeState !== "SUCCESS" && (
            <div className="flex flex-wrap items-center gap-2 border-t border-[#e4dfd5] pt-2 text-[11px] text-[#5a5663]">
              <StatusBadge
                tone={summaryOutcomeState === "FAILED" ? "danger" : "warning"}
                label={summaryOutcomeState === "FAILED" ? "Latest Run Failed" : "Latest Run Partial"}
              />
              <span>
                <strong className="font-semibold text-[#141413]">Latest Run:</strong>{" "}
                {formatAnalysisDate(summary.synchronized_at)}
                {summary.triggered_by ? ` (triggered by ${summary.triggered_by})` : ""}
                {` — ${summary.failed_count} failed, ${summary.conflict_count} conflict(s)`}
              </span>
            </div>
          )}
        </div>

        {errorInfo && (
          <ErrorState
            variant="banner"
            title={errorInfo.title}
            message={errorInfo.message}
            action={
              <div className="flex flex-wrap items-center gap-2">
                {errorInfo.requiresRelogin && (
                  <Link
                    href="/login?next=/admin/readiness/sync"
                    className={buttonClasses({ variant: "secondary", size: "sm" })}
                  >
                    Sign in again
                  </Link>
                )}
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    setErrorInfo(null);
                    setConfirmOpen(true);
                  }}
                >
                  Retry Synchronisation
                </Button>
              </div>
            }
          />
        )}

        {!summary && !errorInfo && (
          <div className="rounded-xl border border-[#efebe3] bg-[#faf8f5] px-4 py-3 text-xs text-[#5a5663]">
            Click <strong className="font-semibold text-[#141413]">Sync Published Profiles</strong>{" "}
            and confirm in the dialog to import new or updated profiles and review per-profile
            results.
          </div>
        )}
      </section>

      {/* Latest Run Result Summary & Top-Level Per-Profile Outcome Table */}
      {summary && (
        <div className="space-y-4">
          <section className="space-y-4 rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
            {summaryOutcomeState === "FAILED" && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#f3c5ca] bg-[#fff5f6] px-4 py-3">
                <div className="flex items-center gap-2 text-xs font-medium text-[#8f2631]">
                  <XCircle className="size-4 shrink-0" aria-hidden="true" />
                  <span>
                    <strong>Synchronisation Operation Failed:</strong> All attempted profiles
                    failed at {formatAnalysisDate(summary.synchronized_at)}. Last successful
                    synchronisation timestamp was not updated.
                  </span>
                </div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => setConfirmOpen(true)}
                >
                  Retry Synchronisation
                </Button>
              </div>
            )}

            {summaryOutcomeState === "PARTIAL" && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#f0d8a8] bg-[#fffaf0] px-4 py-3">
                <div className="flex items-center gap-2 text-xs font-medium text-[#7c510a]">
                  <AlertTriangle className="size-4 shrink-0" aria-hidden="true" />
                  <span>
                    <strong>Partial Synchronisation:</strong> Completed at{" "}
                    {formatAnalysisDate(summary.synchronized_at)} with {summary.conflict_count}{" "}
                    conflict(s) and {summary.failed_count} failure(s). Last successful
                    synchronisation timestamp was preserved from the previous clean run.
                  </span>
                </div>
                <StatusBadge
                  tone="warning"
                  label={`Active Catalogue: ${summary.active_catalogue_count}`}
                />
              </div>
            )}

            {summaryOutcomeState === "SUCCESS" && (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#cce4d8] bg-[#f4fbf7] px-4 py-3">
                  <div className="flex items-center gap-2 text-xs font-medium text-[#1f6246]">
                    <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
                    <span>
                      <strong>Synchronisation Completed Successfully:</strong> Finished at{" "}
                      <strong className="font-semibold">
                        {formatAnalysisDate(summary.synchronized_at)}
                      </strong>
                      {summary.triggered_by ? ` by ${summary.triggered_by}` : ""}.
                    </span>
                  </div>
                  <StatusBadge
                    tone="success"
                    label={`Active Catalogue: ${summary.active_catalogue_count}`}
                  />
                </div>
                {syncStatusWarning && (
                  <div className="flex items-center gap-2 rounded-xl border border-[#f0d8a8] bg-[#fffaf0] px-4 py-2.5 text-xs font-medium text-[#7c510a]">
                    <AlertTriangle className="size-4 shrink-0" aria-hidden="true" />
                    <span>{syncStatusWarning}</span>
                  </div>
                )}
              </div>
            )}

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                { label: "Newly Discovered", value: summary.newly_discovered_count },
                { label: "Created Snapshots", value: summary.created_snapshots_count },
                { label: "Already Synced", value: summary.already_synchronized_count },
                { label: "No Longer Published", value: summary.no_longer_published_count },
                { label: "Excluded", value: summary.excluded_count },
                { label: "Conflicts", value: summary.conflict_count },
                { label: "Failed", value: summary.failed_count },
              ].map((stat) => (
                <div
                  key={stat.label}
                  className="rounded-xl border border-[#efebe3] bg-[#faf8f5] px-3.5 py-2.5"
                >
                  <span className="block text-[11px] font-medium text-[#6b6979]">{stat.label}</span>
                  <span className="mt-1 font-editorial text-xl font-semibold tabular-nums text-[#141413]">
                    {stat.value}
                  </span>
                </div>
              ))}
            </div>
          </section>

          <DataTable
            columns={outcomeColumns}
            rows={pageItems}
            getRowKey={(item) => `${item.source_profile_id}-${item.profile_version}-${item.outcome}`}
            emptyTitle="No sync item outcomes match this filter"
            emptyDescription="Adjust the outcome filter to view all processed profiles from this run."
            toolbar={
              <FilterBar
                hasActiveFilters={Boolean(outcomeFilter)}
                onReset={() => {
                  setOutcomeFilter("");
                  setPage(1);
                }}
              >
                <SelectFilter
                  value={outcomeFilter}
                  onChange={(val) => {
                    setOutcomeFilter(val);
                    setPage(1);
                  }}
                  options={OUTCOME_FILTER_OPTIONS}
                  ariaLabel="Filter sync outcomes"
                />
              </FilterBar>
            }
            footer={
              <Pagination
                page={page}
                pageSize={DEFAULT_ADMIN_PAGE_SIZE}
                totalCount={filteredItems.length}
                itemCount={pageItems.length}
                hasNextPage={hasNextPage}
                itemLabel="processed profiles"
                onPageChange={setPage}
              />
            }
          />
        </div>
      )}

      {/* Business-friendly note about persisted checkpoint vs run log history */}
      <section className="space-y-2 rounded-[18px] border border-[#e4dfd5] bg-[#faf8f5] p-5 text-xs text-[#4a4752]">
        <div className="flex items-center gap-2 font-semibold text-[#141413]">
          <Info className="size-4 text-[#5b3df5]" aria-hidden="true" />
          <span>Synchronisation Timestamp &amp; Run Logs</span>
        </div>
        <p>
          The Career Readiness Engine (C03) persists the timestamp of the most recent successful
          synchronisation checkpoint, whereas per-profile outcome logs shown above apply to the
          synchronisation run performed in this browser session.
        </p>
      </section>

      <ConfirmationModal
        open={confirmOpen}
        title="Confirm Profile Synchronisation"
        description="Import newly published and eligible role and vacancy profiles from Job Market Intelligence (C01) into immutable Career Readiness Engine (C03) snapshots? Upstream profiles and historical assessments will not be modified."
        confirmLabel="Confirm & Synchronise"
        cancelLabel="Cancel"
        isLoading={syncing}
        disabled={syncing}
        onCancel={() => {
          if (!syncing) setConfirmOpen(false);
        }}
        onConfirm={() => void handleConfirmSync()}
      />
    </div>
  );
}
