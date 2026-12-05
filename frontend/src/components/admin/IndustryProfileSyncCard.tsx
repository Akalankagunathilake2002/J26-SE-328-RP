"use client";

import { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  RefreshCw,
} from "lucide-react";

import {
  formatAnalysisDate,
  readinessApi,
  type IndustryProfileSyncSummary,
} from "@/lib/readinessApi";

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
    <div className="rounded-2xl border-2 border-ink bg-[#FCE7F3] p-4.5 sm:p-5 shadow-[4px_4px_0px_#0d0d0d]">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-3">
          <div className="flex size-11 shrink-0 items-center justify-center rounded-xl border-2 border-ink bg-[#F9A8D4] shadow-[2px_2px_0px_#0d0d0d]">
            <RefreshCw className="size-5 text-ink" />
          </div>
          <div>
            <h3 className="text-lg font-black text-ink sm:text-xl">
              Readiness Industry Profile Catalogue
            </h3>
            <p className="mt-1 text-xs sm:text-sm font-medium leading-relaxed text-ink/80">
              Manually ingest newly published C01 role and vacancy profiles into C03 immutable readiness snapshots and refresh selectable catalogue eligibility.
            </p>
          </div>
        </div>

        <div className="shrink-0">
          {!confirming ? (
            <button
              type="button"
              onClick={() => {
                setErrorMessage(null);
                setConfirming(true);
              }}
              disabled={syncing}
              className="inline-flex items-center gap-2 rounded-xl border-2 border-ink bg-white px-4 py-2.5 text-xs sm:text-sm font-black text-ink shadow-[3px_3px_0px_#0d0d0d] transition-all hover:-translate-y-0.5 hover:shadow-[4px_4px_0px_#0d0d0d] disabled:opacity-60"
            >
              <RefreshCw className="size-4" />
              Sync Published Profiles
            </button>
          ) : (
            <div className="flex flex-wrap items-center gap-2 rounded-xl border-2 border-ink bg-white p-2 shadow-[2px_2px_0px_#0d0d0d]">
              <span className="px-1 text-xs font-bold text-ink">
                Run manual sync now?
              </span>
              <button
                type="button"
                onClick={handleConfirmSync}
                disabled={syncing}
                className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#D4F7C5] px-3 py-1.5 text-xs font-black text-ink hover:bg-[#baf2a4] disabled:opacity-60"
              >
                {syncing && <Loader2 className="size-3.5 animate-spin" />}
                {syncing ? "Syncing..." : "Confirm Sync"}
              </button>
              <button
                type="button"
                onClick={() => setConfirming(false)}
                disabled={syncing}
                className="rounded-lg border-2 border-ink bg-[#FAF8F5] px-3 py-1.5 text-xs font-bold text-ink hover:bg-neutral-100 disabled:opacity-60"
              >
                Cancel
              </button>
            </div>
          )}
        </div>
      </div>

      {errorMessage && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2.5 rounded-xl border-2 border-ink bg-[#FEE2E2] p-3 text-xs sm:text-sm font-semibold text-ink"
        >
          <AlertCircle className="mt-0.5 size-4 shrink-0 text-red-700" />
          <div>
            <p className="font-black">Synchronization failed</p>
            <p className="mt-0.5 font-medium text-ink/85">{errorMessage}</p>
          </div>
        </div>
      )}

      {summary && (
        <div className="mt-4 rounded-xl border-2 border-ink bg-white p-3.5 shadow-[2px_2px_0px_#0d0d0d]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 pb-2">
            <div className="inline-flex items-center gap-1.5 text-xs sm:text-sm font-black text-ink">
              <CheckCircle2 className="size-4 text-emerald-700" />
              Synchronization complete
            </div>
            <span className="text-xs font-medium text-ink/70">
              {formatAnalysisDate(summary.synchronized_at)}
              {summary.triggered_by ? ` • by ${summary.triggered_by}` : ""}
            </span>
          </div>

          <dl className="mt-3 grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-4">
            <div className="rounded-lg border border-ink/20 bg-[#FAF8F5] p-2">
              <dt className="font-semibold text-ink/70">Active Catalogue</dt>
              <dd className="mt-0.5 text-base font-black text-ink">
                {summary.active_catalogue_count}
              </dd>
            </div>
            <div className="rounded-lg border border-ink/20 bg-[#D4F7C5]/50 p-2">
              <dt className="font-semibold text-ink/70">New Snapshots</dt>
              <dd className="mt-0.5 text-base font-black text-ink">
                {summary.created_snapshots_count}
              </dd>
            </div>
            <div className="rounded-lg border border-ink/20 bg-[#FAF8F5] p-2">
              <dt className="font-semibold text-ink/70">Already Synced</dt>
              <dd className="mt-0.5 text-base font-black text-ink">
                {summary.already_synchronized_count}
              </dd>
            </div>
            <div className="rounded-lg border border-ink/20 bg-[#FAF8F5] p-2">
              <dt className="font-semibold text-ink/70">Archived / Off</dt>
              <dd className="mt-0.5 text-base font-black text-ink">
                {summary.no_longer_published_count}
              </dd>
            </div>
            <div className="rounded-lg border border-ink/20 bg-[#FAF8F5] p-2">
              <dt className="font-semibold text-ink/70">Newly Discovered</dt>
              <dd className="mt-0.5 text-base font-black text-ink">
                {summary.newly_discovered_count}
              </dd>
            </div>
            <div className="rounded-lg border border-ink/20 bg-[#FAF8F5] p-2">
              <dt className="font-semibold text-ink/70">Excluded</dt>
              <dd className="mt-0.5 text-base font-black text-ink">
                {summary.excluded_count}
              </dd>
            </div>
            <div className="rounded-lg border border-ink/20 bg-[#FEF3C7]/60 p-2">
              <dt className="font-semibold text-ink/70">Conflicts</dt>
              <dd className="mt-0.5 text-base font-black text-ink">
                {summary.conflict_count}
              </dd>
            </div>
            <div className="rounded-lg border border-ink/20 bg-[#FEE2E2]/60 p-2">
              <dt className="font-semibold text-ink/70">Failed</dt>
              <dd className="mt-0.5 text-base font-black text-ink">
                {summary.failed_count}
              </dd>
            </div>
          </dl>

          {issueItems.length > 0 && (
            <div className="mt-3 rounded-lg border border-red-300 bg-red-50 p-2.5 text-xs">
              <p className="font-black text-red-900">
                Profiles requiring attention ({issueItems.length}):
              </p>
              <ul className="mt-1 space-y-1 text-red-900/90">
                {issueItems.map((issue) => (
                  <li key={`${issue.source_profile_id}-${issue.outcome}`}>
                    <span className="font-bold">{issue.primary_observed_title}</span>{" "}
                    ({issue.profile_version}) — {issue.outcome}
                    {issue.reason ? `: ${issue.reason}` : ""}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
