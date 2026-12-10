"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { CheckCircle2, Info, RefreshCw } from "lucide-react";

import {
  formatAnalysisDate,
  type IndustryProfileSyncSummary,
  type ReadinessHealthResponse,
} from "@/lib/readinessApi";
import {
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
  health,
  healthError = null,
  initialEligibleCount,
  profilesError = null,
}: ReadinessSyncViewProps) {
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [summary, setSummary] = useState<IndustryProfileSyncSummary | null>(null);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    requiresRelogin?: boolean;
  } | null>(null);
  const [outcomeFilter, setOutcomeFilter] = useState("");
  const [page, setPage] = useState(1);

  const handleConfirmSync = async () => {
    if (syncing) return;
    setSyncing(true);
    setErrorInfo(null);
    try {
      const result = await triggerAdminProfileSync();
      setSummary(result);
      setPage(1);
      setConfirmOpen(false);
    } catch (err) {
      setErrorInfo(
        formatReadinessAdminError(err, "Failed to synchronize published industry profiles."),
      );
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
          <span className="font-mono text-xs text-[#4a4752]">v{item.profile_version}</span>
        </div>
      ),
    },
    {
      key: "status",
      header: "Upstream State",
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
      header: "C03 Snapshot ID",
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
            Manual Profile <em className="text-[#5b3df5]">Synchronisation</em>
          </>
        }
        description="Explicitly ingest currently published eligible C01 industry profiles into immutable C03 snapshots without mutating upstream data or historical runs."
        actions={
          <Link
            href="/admin/readiness/profiles"
            className={buttonClasses({ variant: "secondary", size: "sm" })}
          >
            <span>Inspect Role Catalogue</span>
          </Link>
        }
      />

      {/* Availability & Explicit Trigger Card */}
      <section className="rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] sm:p-6 space-y-4">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                tone={health?.status === "healthy" ? "success" : "warning"}
                label={health?.status === "healthy" ? "C03 Sync Endpoint Ready" : "Health Check Unavailable"}
                dot
              />
              <StatusBadge
                tone="violet"
                label={
                  displayedEligibleCount !== null
                    ? `${displayedEligibleCount} Eligible Published Profile(s)`
                    : "Catalogue Count Unavailable"
                }
              />
            </div>
            <SectionHeader
              title="Trigger Controlled C01 → C03 Synchronisation"
              description="Synchronisation only executes when an administrator explicitly confirms this action. Opening or refreshing this page never triggers ingestion."
            />
            {(healthError || profilesError) && (
              <p className="text-xs text-[#8f2631]">
                {healthError || profilesError}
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

        {errorInfo && (
          <ErrorState
            variant="banner"
            title={errorInfo.title}
            message={errorInfo.message}
            action={
              errorInfo.requiresRelogin ? (
                <Link
                  href="/login?next=/admin/readiness/sync"
                  className={buttonClasses({ variant: "secondary", size: "sm" })}
                >
                  Sign in again
                </Link>
              ) : undefined
            }
          />
        )}

        {!summary && !errorInfo && (
          <div className="rounded-xl border border-[#efebe3] bg-[#faf8f5] px-4 py-3 text-xs text-[#5a5663]">
            No synchronisation run has been triggered in this browser session yet. Click{" "}
            <strong className="font-semibold text-[#141413]">Sync Published Profiles</strong> and
            confirm in the dialog to inspect per-profile outcomes.
          </div>
        )}
      </section>

      {/* Latest Run Result Summary & Top-Level Per-Profile Outcome Table */}
      {summary && (
        <div className="space-y-4">
          <section className="rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#cce4d8] bg-[#f4fbf7] px-4 py-3">
              <div className="flex items-center gap-2 text-xs font-medium text-[#1f6246]">
                <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
                <span>
                  Manual synchronisation completed at{" "}
                  <strong className="font-semibold">{formatAnalysisDate(summary.synchronized_at)}</strong>
                  {summary.triggered_by ? ` by ${summary.triggered_by}` : ""}.
                </span>
              </div>
              <StatusBadge
                tone={summary.failed_count > 0 || summary.conflict_count > 0 ? "warning" : "success"}
                label={`Active Catalogue: ${summary.active_catalogue_count}`}
              />
            </div>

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
                  <span className="text-[11px] font-medium text-[#6b6979] block">{stat.label}</span>
                  <span className="mt-1 font-editorial text-xl font-semibold text-[#141413] tabular-nums">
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

      {/* Transparent Backend Limitation Notice for Sync History */}
      <section className="rounded-[18px] border border-[#e4dfd5] bg-[#faf8f5] p-5 space-y-2 text-xs text-[#4a4752]">
        <div className="flex items-center gap-2 font-semibold text-[#141413]">
          <Info className="size-4 text-[#5b3df5]" aria-hidden="true" />
          <span>Synchronisation History Not Persisted in Backend</span>
        </div>
        <p>
          C03 exposes <code className="font-mono text-[11px]">POST /readiness/industry-profiles/sync</code> returning the immediate <code className="font-mono text-[11px]">IndustryProfileSyncSummary</code> payload above, but does not yet persist historical synchronisation execution logs or provide a <code className="font-mono text-[11px]">GET</code> sync history endpoint.
        </p>
        <p>
          To avoid fabricating persistent audit state, cross-session synchronisation history will appear only after C03 adds a persisted sync-run table and read endpoint.
        </p>
      </section>

      <ConfirmationModal
        open={confirmOpen}
        title="Confirm Manual Profile Synchronisation"
        description="Trigger POST /readiness/industry-profiles/sync to ingest newly published, eligible C01 industry profiles into immutable C03 snapshots? Upstream C01 and SSKS records will not be modified."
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
