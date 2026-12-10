"use client";

import { useState } from "react";
import { CheckCircle2, RefreshCw } from "lucide-react";

import {
  formatAnalysisDate,
  readinessApi,
  type IndustryProfileSyncSummary,
} from "@/lib/readinessApi";
import { Button, ErrorState, SectionHeader, StatusBadge } from "@/components/admin/ui";

// Manual admin control for synchronizing published C01 industry profiles into C03 snapshots
export function IndustryProfileSyncCard() {
  const [confirming, setConfirming] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [summary, setSummary] = useState<IndustryProfileSyncSummary | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleConfirmSync = async () => {
    if (syncing) return;
    setSyncing(true);
    setErrorMessage(null);
    try {
      const result = await readinessApi.syncIndustryProfiles();
      setSummary(result);
      setConfirming(false);
    } catch (err) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Failed to synchronize published industry profiles.",
      );
      setConfirming(false);
    } finally {
      setSyncing(false);
    }
  };

  const issueItems =
    summary?.items.filter(
      (item) => item.outcome === "CONFLICT" || item.outcome === "FAILED",
    ) ?? [];

  return (
    <section className="rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] sm:p-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-3.5">
          <div className="grid size-10 shrink-0 place-items-center rounded-xl border border-[#ddd2ff] bg-[#f7f5ff] text-[#5b3df5]">
            <RefreshCw className="size-4.5" aria-hidden="true" />
          </div>
          <SectionHeader
            title="Industry Profile Synchronisation"
            description="Import newly published, eligible role and vacancy profiles from Job Market Intelligence (C01) into the Career Readiness Engine (C03) assessment catalogue."
          />
        </div>

        <div className="shrink-0">
          {!confirming ? (
            <Button
              variant="secondary"
              size="md"
              disabled={syncing}
              onClick={() => {
                setErrorMessage(null);
                setConfirming(true);
              }}
              leftIcon={<RefreshCw className="size-4" aria-hidden="true" />}
            >
              Sync Published Profiles
            </Button>
          ) : (
            <div className="flex flex-wrap items-center gap-2 rounded-[14px] border border-[#ddd2ff] bg-[#f7f5ff] px-3 py-2">
              <span className="px-1 text-xs font-semibold text-[#1d1b24]">
                Run manual sync now?
              </span>
              <Button
                variant="primary"
                size="sm"
                loading={syncing}
                disabled={syncing}
                onClick={handleConfirmSync}
              >
                {syncing ? "Syncing..." : "Confirm Sync"}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={syncing}
                onClick={() => setConfirming(false)}
              >
                Cancel
              </Button>
            </div>
          )}
        </div>
      </div>

      {errorMessage && (
        <ErrorState
          variant="banner"
          title="Synchronization failed"
          message={errorMessage}
          className="mt-4"
        />
      )}

      {summary && (
        <div className="mt-4 rounded-[14px] border border-[#e4dfd5] bg-[#faf8f5] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#efebe3] pb-2.5">
            <div className="inline-flex items-center gap-2 text-sm font-semibold text-[#141413]">
              <CheckCircle2 className="size-4 text-[#14592f]" aria-hidden="true" />
              <span>Synchronization complete</span>
              <StatusBadge tone="success" label="Completed" />
            </div>
            <span className="text-xs font-medium text-[#5a5663]">
              {formatAnalysisDate(summary.synchronized_at)}
              {summary.triggered_by ? ` • by ${summary.triggered_by}` : ""}
            </span>
          </div>

          <dl className="mt-3 grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-4">
            <div className="rounded-[12px] border border-[#e4dfd5] bg-white p-2.5">
              <dt className="font-medium text-[#5a5663]">Active Catalogue</dt>
              <dd className="mt-0.5 text-base font-bold text-[#141413]">
                {summary.active_catalogue_count}
              </dd>
            </div>
            <div className="rounded-[12px] border border-[#bfe8cb] bg-[#dcf5e3]/55 p-2.5">
              <dt className="font-medium text-[#14592f]">New Snapshots</dt>
              <dd className="mt-0.5 text-base font-bold text-[#14592f]">
                {summary.created_snapshots_count}
              </dd>
            </div>
            <div className="rounded-[12px] border border-[#e4dfd5] bg-white p-2.5">
              <dt className="font-medium text-[#5a5663]">Already Synced</dt>
              <dd className="mt-0.5 text-base font-bold text-[#141413]">
                {summary.already_synchronized_count}
              </dd>
            </div>
            <div className="rounded-[12px] border border-[#e4dfd5] bg-white p-2.5">
              <dt className="font-medium text-[#5a5663]">Archived / Off</dt>
              <dd className="mt-0.5 text-base font-bold text-[#141413]">
                {summary.no_longer_published_count}
              </dd>
            </div>
            <div className="rounded-[12px] border border-[#e4dfd5] bg-white p-2.5">
              <dt className="font-medium text-[#5a5663]">Newly Discovered</dt>
              <dd className="mt-0.5 text-base font-bold text-[#141413]">
                {summary.newly_discovered_count}
              </dd>
            </div>
            <div className="rounded-[12px] border border-[#e4dfd5] bg-white p-2.5">
              <dt className="font-medium text-[#5a5663]">Excluded</dt>
              <dd className="mt-0.5 text-base font-bold text-[#141413]">
                {summary.excluded_count}
              </dd>
            </div>
            <div className="rounded-[12px] border border-[#f4dc9c] bg-[#ffefc7]/60 p-2.5">
              <dt className="font-medium text-[#6e4500]">Conflicts</dt>
              <dd className="mt-0.5 text-base font-bold text-[#6e4500]">
                {summary.conflict_count}
              </dd>
            </div>
            <div className="rounded-[12px] border border-[#efc2c2] bg-[#f7e0e0]/60 p-2.5">
              <dt className="font-medium text-[#842a2a]">Failed</dt>
              <dd className="mt-0.5 text-base font-bold text-[#842a2a]">
                {summary.failed_count}
              </dd>
            </div>
          </dl>

          {issueItems.length > 0 && (
            <div className="mt-3 rounded-[12px] border border-[#efc2c2] bg-[#fff5f5] p-3 text-xs text-[#842a2a]">
              <p className="font-semibold text-[#6e1b1b]">
                Profiles requiring attention ({issueItems.length}):
              </p>
              <ul className="mt-1.5 space-y-1">
                {issueItems.map((issue) => (
                  <li key={`${issue.source_profile_id}-${issue.outcome}`}>
                    <span className="font-semibold">{issue.primary_observed_title}</span>{" "}
                    ({issue.profile_version}) — {issue.outcome}
                    {issue.reason ? `: ${issue.reason}` : ""}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
