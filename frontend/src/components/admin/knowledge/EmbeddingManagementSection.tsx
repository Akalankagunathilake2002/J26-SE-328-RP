"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Eye,
  Play,
  RotateCcw,
  Sparkles,
  X,
} from "lucide-react";

import {
  SsksApiError,
  fetchLatestSsksEmbeddingJob,
  fetchSsksEmbeddingFailuresPage,
  fetchSsksEmbeddingJob,
  retrySsksSingleSkillEmbedding,
  startSsksEmbeddingGenerationJob,
  startSsksRetryFailedEmbeddingsJob,
  type SkillEmbeddingFailureItem,
  type SkillEmbeddingJobItem,
  type SkillEmbeddingLifecycleSummary,
} from "@/lib/ssksApi";
import {
  Button,
  ConfirmationModal,
  DEFAULT_ADMIN_PAGE_SIZE,
  EmptyState,
  ErrorState,
  Pagination,
  SectionHeader,
  StatusBadge,
} from "@/components/admin/ui";

export interface EmbeddingManagementSectionProps {
  summary: SkillEmbeddingLifecycleSummary | null;
  error: string | null;
  onRefreshSummary: () => Promise<void>;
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

function jobStatusTone(status: string | undefined) {
  switch (status?.toUpperCase()) {
    case "COMPLETED":
      return "success" as const;
    case "PARTIAL":
    case "QUEUED":
    case "RUNNING":
      return "warning" as const;
    case "FAILED":
      return "danger" as const;
    default:
      return "neutral" as const;
  }
}

function extractApiErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof SsksApiError) {
    return err.detail || err.message || fallback;
  }
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}

export function EmbeddingManagementSection({
  summary,
  error,
  onRefreshSummary,
}: EmbeddingManagementSectionProps) {
  const [activeJob, setActiveJob] = useState<SkillEmbeddingJobItem | null>(
    summary?.latest_job ?? null,
  );
  const [confirmMode, setConfirmMode] = useState<"PENDING_STALE" | "RETRY_FAILED" | null>(null);
  const [isStartingJob, setIsStartingJob] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ tone: "success" | "error"; message: string } | null>(
    null,
  );

  // Modals
  const [progressModalOpen, setProgressModalOpen] = useState(false);
  const [failureModalOpen, setFailureModalOpen] = useState(false);

  // Failure details modal state
  const [failureItems, setFailureItems] = useState<SkillEmbeddingFailureItem[]>([]);
  const [failureTotal, setFailureTotal] = useState<number | null>(null);
  const [failureHasNext, setFailureHasNext] = useState(false);
  const [failurePage, setFailurePage] = useState(1);
  const [failureLoading, setFailureLoading] = useState(false);
  const [failureError, setFailureError] = useState<string | null>(null);
  const [retryingSkillId, setRetryingSkillId] = useState<string | null>(null);

  useEffect(() => {
    if (summary?.latest_job) {
      setActiveJob(summary.latest_job);
    }
  }, [summary?.latest_job]);

  const isJobRunning =
    activeJob?.status === "QUEUED" || activeJob?.status === "RUNNING";

  // Poll persisted job progress while a job is QUEUED or RUNNING.
  useEffect(() => {
    if (!activeJob || !isJobRunning) return;
    let cancelled = false;
    const timer = setInterval(async () => {
      try {
        const updated = await fetchSsksEmbeddingJob(activeJob.job_id);
        if (cancelled) return;
        setActiveJob(updated);
        if (updated.status !== "QUEUED" && updated.status !== "RUNNING") {
          await onRefreshSummary();
        }
      } catch {
        // Ignore transient poll failures; next tick or manual refresh will recover.
      }
    }, 1500);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [activeJob, isJobRunning, onRefreshSummary]);

  const loadFailures = useCallback(async (pageNum: number) => {
    setFailureLoading(true);
    setFailureError(null);
    try {
      const res = await fetchSsksEmbeddingFailuresPage({
        limit: DEFAULT_ADMIN_PAGE_SIZE,
        offset: (pageNum - 1) * DEFAULT_ADMIN_PAGE_SIZE,
      });
      setFailureItems(res.items);
      setFailureTotal(res.totalCount);
      setFailureHasNext(res.hasNextPage);
    } catch (err) {
      setFailureError(extractApiErrorMessage(err, "Failed to load failed embedding records."));
    } finally {
      setFailureLoading(false);
    }
  }, []);

  const openFailureModal = () => {
    setFailurePage(1);
    setFailureModalOpen(true);
    void loadFailures(1);
  };

  const openProgressModal = async () => {
    setProgressModalOpen(true);
    try {
      const latest = await fetchLatestSsksEmbeddingJob();
      if (latest) {
        setActiveJob(latest);
      }
    } catch {
      // Retain existing state if fetch fails.
    }
  };

  const handleConfirmStartJob = async () => {
    if (!confirmMode) return;
    setIsStartingJob(true);
    setStartError(null);
    setFeedback(null);
    try {
      const job =
        confirmMode === "PENDING_STALE"
          ? await startSsksEmbeddingGenerationJob()
          : await startSsksRetryFailedEmbeddingsJob();
      setActiveJob(job);
      setConfirmMode(null);
      setProgressModalOpen(true);
      await onRefreshSummary();
    } catch (err) {
      setStartError(extractApiErrorMessage(err, "Failed to start embedding generation job."));
    } finally {
      setIsStartingJob(false);
    }
  };

  const handleRetrySingleSkill = async (skillId: string) => {
    setRetryingSkillId(skillId);
    setFeedback(null);
    try {
      const job = await retrySsksSingleSkillEmbedding(skillId);
      setActiveJob(job);
      setFeedback({
        tone: "success",
        message: `Retry job started for skill ${skillId}.`,
      });
      setFailureModalOpen(false);
      setProgressModalOpen(true);
      await onRefreshSummary();
    } catch (err) {
      setFailureError(extractApiErrorMessage(err, `Failed to retry ${skillId}.`));
    } finally {
      setRetryingSkillId(null);
    }
  };

  const pendingEligible =
    summary !== null
      ? summary.pending_count + summary.stale_count + summary.missing_status_count
      : 0;
  const failedEligible = summary?.failed_count ?? 0;
  const readinessPct =
    summary && summary.total_active_skills > 0
      ? Math.min(100, Math.round((summary.ready_count / summary.total_active_skills) * 100))
      : null;

  return (
    <section aria-label="Skill embeddings lifecycle" className="space-y-3">
      <SectionHeader
        title="Skill Embeddings & Semantic Readiness"
        description="Manually trigger SentenceTransformer batch generation for canonical active skills and inspect failure records."
      />

      {error ? (
        <ErrorState
          title="Embedding lifecycle summary unavailable"
          message={error}
          onRetry={() => void onRefreshSummary()}
        />
      ) : summary === null ? (
        <div className="rounded-[18px] border border-[#e4dfd5] bg-white p-5 text-sm text-[#6b6979]">
          Loading embedding lifecycle summary...
        </div>
      ) : (
        <div className="rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] space-y-5">
          {/* Header row: model metadata + batch status + actions */}
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex items-start gap-3">
              <div className="grid size-10 shrink-0 place-items-center rounded-[12px] border border-[#dcd3fb] bg-[#f4f1ff] text-[#5b3df5]">
                <Sparkles className="size-5" aria-hidden="true" />
              </div>
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="font-editorial text-lg font-semibold text-[#141413]">
                    Canonical Vector Index
                  </h3>
                  <StatusBadge
                    tone={jobStatusTone(activeJob?.status)}
                    label={activeJob ? `Batch: ${activeJob.status}` : "Batch: Idle"}
                    dot
                  />
                </div>
                <p className="text-xs text-[#5a5663]">
                  Model: <span className="font-mono font-medium text-[#141413]">{summary.embedding_model}</span>{" "}
                  · Revision:{" "}
                  <span className="font-mono">{summary.model_revision.slice(0, 12)}</span> · Dimension:{" "}
                  <span className="font-semibold tabular-nums">{summary.embedding_dimension}</span>
                </p>
                <p className="text-xs text-[#6b6979]">
                  Last generation attempt:{" "}
                  <span className="font-medium text-[#141413]">
                    {formatDateTime(
                      activeJob?.started_at ?? activeJob?.created_at ?? summary.last_synced_at,
                    )}
                  </span>
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={isJobRunning || pendingEligible === 0}
                leftIcon={<Play className="size-3.5" aria-hidden="true" />}
                onClick={() => {
                  setStartError(null);
                  setConfirmMode("PENDING_STALE");
                }}
              >
                Generate Pending / Stale
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={isJobRunning || failedEligible === 0}
                leftIcon={<RotateCcw className="size-3.5" aria-hidden="true" />}
                onClick={() => {
                  setStartError(null);
                  setConfirmMode("RETRY_FAILED");
                }}
              >
                Retry Failed ({failedEligible})
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                leftIcon={<Eye className="size-3.5" aria-hidden="true" />}
                onClick={() => void openProgressModal()}
              >
                View Generation Details
              </Button>
              {failedEligible > 0 && (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  leftIcon={<AlertTriangle className="size-3.5 text-[#c4231b]" aria-hidden="true" />}
                  onClick={openFailureModal}
                >
                  Inspect Failures ({failedEligible})
                </Button>
              )}
            </div>
          </div>

          {feedback && (
            <div
              role="status"
              className={`rounded-[12px] border px-3.5 py-2.5 text-xs font-medium ${
                feedback.tone === "success"
                  ? "border-[#bfe3cd] bg-[#f2fbf5] text-[#1f6a3c]"
                  : "border-[#efc2c2] bg-[#fff5f5] text-[#842a2a]"
              }`}
            >
              {feedback.message}
            </div>
          )}

          {/* Readiness progress bar */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-[#4a4752]">
                Active Skill Readiness ({summary.ready_count.toLocaleString()} /{" "}
                {summary.total_active_skills.toLocaleString()} READY)
              </span>
              <span className="font-semibold tabular-nums text-[#141413]">
                {readinessPct !== null ? `${readinessPct}%` : "No active skills"}
              </span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#efebe3]">
              <div
                className="h-full rounded-full bg-[#5b3df5] transition-all duration-300"
                style={{ width: `${readinessPct ?? 0}%` }}
              />
            </div>
          </div>

          {/* Lifecycle counts grid */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <div className="rounded-[12px] border border-[#efebe3] bg-[#faf8f5] p-3">
              <p className="text-[11px] font-medium text-[#6b6979]">Active Skills</p>
              <p className="mt-1 text-lg font-semibold tabular-nums text-[#141413]">
                {summary.total_active_skills.toLocaleString()}
              </p>
            </div>
            <div className="rounded-[12px] border border-[#cde8d6] bg-[#f4fbf6] p-3">
              <p className="text-[11px] font-medium text-[#1f6a3c]">READY</p>
              <p className="mt-1 text-lg font-semibold tabular-nums text-[#1f6a3c]">
                {summary.ready_count.toLocaleString()}
              </p>
            </div>
            <div className="rounded-[12px] border border-[#f2dec0] bg-[#fffaf2] p-3">
              <p className="text-[11px] font-medium text-[#8a5710]">PENDING</p>
              <p className="mt-1 text-lg font-semibold tabular-nums text-[#8a5710]">
                {(summary.pending_count + summary.missing_status_count).toLocaleString()}
              </p>
            </div>
            <div className="rounded-[12px] border border-[#f2dec0] bg-[#fffaf2] p-3">
              <p className="text-[11px] font-medium text-[#8a5710]">STALE</p>
              <p className="mt-1 text-lg font-semibold tabular-nums text-[#8a5710]">
                {summary.stale_count.toLocaleString()}
              </p>
            </div>
            <div className="rounded-[12px] border border-[#efc2c2] bg-[#fff5f5] p-3">
              <p className="text-[11px] font-medium text-[#842a2a]">FAILED</p>
              <p className="mt-1 text-lg font-semibold tabular-nums text-[#842a2a]">
                {summary.failed_count.toLocaleString()}
              </p>
            </div>
            <div className="rounded-[12px] border border-[#efebe3] bg-[#faf8f5] p-3">
              <p className="text-[11px] font-medium text-[#6b6979]">NOT_REQUIRED</p>
              <p className="mt-1 text-lg font-semibold tabular-nums text-[#4a4752]">
                {summary.not_required_count.toLocaleString()}
              </p>
            </div>
          </div>

          {pendingEligible === 0 && failedEligible === 0 && !isJobRunning && (
            <p className="flex items-center gap-1.5 text-xs text-[#1f6a3c]">
              <CheckCircle2 className="size-3.5 shrink-0" aria-hidden="true" />
              All eligible active skills are up to date. No pending, stale, or failed embeddings require generation.
            </p>
          )}
        </div>
      )}

      {/* Confirmation Modal */}
      <ConfirmationModal
        open={confirmMode !== null}
        title={
          confirmMode === "RETRY_FAILED"
            ? "Retry Failed Skill Embeddings"
            : "Generate Pending & Stale Embeddings"
        }
        description={
          summary ? (
            <div className="space-y-2.5 text-xs text-[#4a4752]">
              <p>
                {confirmMode === "RETRY_FAILED"
                  ? "This will reset all eligible FAILED active skill records and run a background batch using SentenceTransformer."
                  : "This will compute 384-dimensional normalized embeddings in the background for all eligible PENDING and STALE active skills."}
              </p>
              <div className="rounded-[12px] border border-[#efebe3] bg-[#faf8f5] p-3 space-y-1">
                {confirmMode === "PENDING_STALE" ? (
                  <>
                    <p>
                      PENDING skills:{" "}
                      <span className="font-semibold text-[#141413]">
                        {summary.pending_count + summary.missing_status_count}
                      </span>
                    </p>
                    <p>
                      STALE skills:{" "}
                      <span className="font-semibold text-[#141413]">{summary.stale_count}</span>
                    </p>
                  </>
                ) : (
                  <p>
                    FAILED skills to retry:{" "}
                    <span className="font-semibold text-[#842a2a]">{summary.failed_count}</span>
                  </p>
                )}
                <p>
                  Model: <span className="font-mono text-[#141413]">{summary.embedding_model}</span>
                </p>
                <p>
                  Revision: <span className="font-mono text-[#141413]">{summary.model_revision}</span>
                </p>
              </div>
            </div>
          ) : (
            "Confirm embedding generation batch."
          )
        }
        confirmLabel={confirmMode === "RETRY_FAILED" ? "Start Retry Batch" : "Start Generation"}
        isLoading={isStartingJob}
        error={startError}
        onConfirm={() => void handleConfirmStartJob()}
        onCancel={() => {
          if (!isStartingJob) setConfirmMode(null);
        }}
      />

      {/* Generation Progress Modal */}
      {progressModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#141413]/45 p-4 backdrop-blur-[2px]"
          role="dialog"
          aria-modal="true"
          aria-label="Embedding generation progress"
          onClick={(e) => {
            if (e.target === e.currentTarget) setProgressModalOpen(false);
          }}
        >
          <div className="w-full max-w-lg overflow-hidden rounded-[20px] border border-[#e4dfd5] bg-white shadow-[0_24px_54px_-24px_rgba(20,20,19,0.45)]">
            <div className="flex items-start justify-between border-b border-[#efebe3] p-5">
              <div className="flex items-center gap-2.5">
                <div className="grid size-9 place-items-center rounded-xl border border-[#ddd2ff] bg-[#f7f5ff] text-[#5b3df5]">
                  <Activity className="size-4" aria-hidden="true" />
                </div>
                <div>
                  <h2 className="font-editorial text-lg font-semibold text-[#141413]">
                    Embedding Generation Details
                  </h2>
                  <p className="text-xs text-[#6b6979]">
                    Persisted batch execution status and progress
                  </p>
                </div>
              </div>
              <button
                type="button"
                aria-label="Close progress modal"
                onClick={() => setProgressModalOpen(false)}
                className="grid size-8 place-items-center rounded-full text-[#6b6979] hover:bg-[#f4f2ee] hover:text-[#141413]"
              >
                <X className="size-4" aria-hidden="true" />
              </button>
            </div>

            <div className="p-5 space-y-4">
              {!activeJob ? (
                <EmptyState
                  title="No generation jobs recorded yet"
                  description="Trigger Generate Pending / Stale to start your first embedding batch."
                />
              ) : (
                <>
                  <div className="flex items-center justify-between">
                    <StatusBadge
                      tone={jobStatusTone(activeJob.status)}
                      label={activeJob.status}
                      dot
                      size="md"
                    />
                    <span className="font-mono text-xs text-[#6b6979]">
                      {activeJob.trigger_type} · {activeJob.progress_percent}%
                    </span>
                  </div>

                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#efebe3]">
                    <div
                      className="h-full rounded-full bg-[#5b3df5] transition-all duration-300"
                      style={{ width: `${activeJob.progress_percent}%` }}
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 text-xs">
                    <div className="rounded-[10px] border border-[#efebe3] bg-[#faf8f5] p-2.5">
                      <span className="text-[#6b6979]">Total Eligible</span>
                      <p className="mt-0.5 text-base font-semibold tabular-nums text-[#141413]">
                        {activeJob.total_eligible}
                      </p>
                    </div>
                    <div className="rounded-[10px] border border-[#efebe3] bg-[#faf8f5] p-2.5">
                      <span className="text-[#6b6979]">Processed</span>
                      <p className="mt-0.5 text-base font-semibold tabular-nums text-[#141413]">
                        {activeJob.processed_count}
                      </p>
                    </div>
                    <div className="rounded-[10px] border border-[#efebe3] bg-[#faf8f5] p-2.5">
                      <span className="text-[#6b6979]">Remaining</span>
                      <p className="mt-0.5 text-base font-semibold tabular-nums text-[#141413]">
                        {activeJob.remaining_count}
                      </p>
                    </div>
                    <div className="rounded-[10px] border border-[#cde8d6] bg-[#f4fbf6] p-2.5">
                      <span className="text-[#1f6a3c]">Successful</span>
                      <p className="mt-0.5 text-base font-semibold tabular-nums text-[#1f6a3c]">
                        {activeJob.success_count}
                      </p>
                    </div>
                    <div className="rounded-[10px] border border-[#efc2c2] bg-[#fff5f5] p-2.5">
                      <span className="text-[#842a2a]">Failed</span>
                      <p className="mt-0.5 text-base font-semibold tabular-nums text-[#842a2a]">
                        {activeJob.failed_count}
                      </p>
                    </div>
                    <div className="rounded-[10px] border border-[#efebe3] bg-[#faf8f5] p-2.5">
                      <span className="text-[#6b6979]">Batch Size</span>
                      <p className="mt-0.5 text-base font-semibold tabular-nums text-[#141413]">
                        {activeJob.batch_size}
                      </p>
                    </div>
                  </div>

                  <div className="rounded-[12px] border border-[#efebe3] bg-[#faf8f5] p-3 text-xs text-[#5a5663] space-y-1">
                    <p>
                      Started: <span className="font-medium text-[#141413]">{formatDateTime(activeJob.started_at ?? activeJob.created_at)}</span>
                    </p>
                    <p>
                      Completed: <span className="font-medium text-[#141413]">{formatDateTime(activeJob.completed_at)}</span>
                    </p>
                  </div>

                  {activeJob.error_summary && (
                    <div
                      role="alert"
                      className="flex items-start gap-2 rounded-[12px] border border-[#efc2c2] bg-[#fff5f5] p-3 text-xs text-[#842a2a]"
                    >
                      <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                      <span>{activeJob.error_summary}</span>
                    </div>
                  )}
                </>
              )}
            </div>

            <div className="flex items-center justify-between border-t border-[#efebe3] bg-[#faf8f5] px-5 py-3.5">
              {activeJob && activeJob.failed_count > 0 ? (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    setProgressModalOpen(false);
                    openFailureModal();
                  }}
                >
                  Inspect Failures
                </Button>
              ) : (
                <span />
              )}
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setProgressModalOpen(false)}
              >
                Close
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Failure Details Modal */}
      {failureModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#141413]/45 p-4 backdrop-blur-[2px]"
          role="dialog"
          aria-modal="true"
          aria-label="Failed embedding records"
          onClick={(e) => {
            if (e.target === e.currentTarget) setFailureModalOpen(false);
          }}
        >
          <div className="flex max-h-[85vh] w-full max-w-3xl flex-col overflow-hidden rounded-[20px] border border-[#e4dfd5] bg-white shadow-[0_24px_54px_-24px_rgba(20,20,19,0.45)]">
            <div className="flex items-start justify-between border-b border-[#efebe3] p-5">
              <div>
                <h2 className="font-editorial text-lg font-semibold text-[#141413]">
                  Failed Skill Embedding Records
                </h2>
                <p className="text-xs text-[#6b6979]">
                  Inspect sanitized error summaries and retry individual failed skills.
                </p>
              </div>
              <button
                type="button"
                aria-label="Close failure details modal"
                onClick={() => setFailureModalOpen(false)}
                className="grid size-8 place-items-center rounded-full text-[#6b6979] hover:bg-[#f4f2ee] hover:text-[#141413]"
              >
                <X className="size-4" aria-hidden="true" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              {failureLoading ? (
                <p className="text-sm text-[#6b6979]">Loading failed records...</p>
              ) : failureError ? (
                <ErrorState
                  title="Failed to load failure details"
                  message={failureError}
                  onRetry={() => void loadFailures(failurePage)}
                />
              ) : failureItems.length === 0 ? (
                <EmptyState
                  title="No failed skill embeddings"
                  description="All active skills have either succeeded or are queued for generation."
                />
              ) : (
                <div className="space-y-3">
                  {failureItems.map((item) => (
                    <div
                      key={item.skill_id}
                      className="rounded-[14px] border border-[#e4dfd5] bg-[#faf8f5] p-4 space-y-2"
                    >
                      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-sm font-semibold text-[#141413]">
                              {item.skill_name}
                            </span>
                            <span className="font-mono text-xs text-[#6b6979]">
                              {item.skill_id}
                            </span>
                            <StatusBadge tone="danger" label={item.sync_status} dot />
                          </div>
                          <p className="mt-0.5 text-[11px] text-[#6b6979]">
                            Model: <span className="font-mono">{item.embedding_model}</span> · Revision:{" "}
                            <span className="font-mono">{item.model_revision.slice(0, 12)}</span> · Attempts:{" "}
                            <span className="font-semibold tabular-nums">{item.retry_count}</span> · Last attempt:{" "}
                            {formatDateTime(item.requested_at)}
                          </p>
                        </div>

                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={isJobRunning || retryingSkillId === item.skill_id}
                          leftIcon={<RotateCcw className="size-3.5" aria-hidden="true" />}
                          onClick={() => void handleRetrySingleSkill(item.skill_id)}
                        >
                          {retryingSkillId === item.skill_id ? "Retrying..." : "Retry"}
                        </Button>
                      </div>

                      {item.last_error && (
                        <p className="rounded-[10px] border border-[#efc2c2] bg-[#fff5f5] px-3 py-2 text-xs text-[#842a2a]">
                          {item.last_error}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {failureTotal !== null && failureTotal > DEFAULT_ADMIN_PAGE_SIZE && (
                <Pagination
                  page={failurePage}
                  pageSize={DEFAULT_ADMIN_PAGE_SIZE}
                  totalCount={failureTotal}
                  hasNextPage={failureHasNext}
                  onPageChange={(next) => {
                    setFailurePage(next);
                    void loadFailures(next);
                  }}
                />
              )}
            </div>

            <div className="flex items-center justify-end border-t border-[#efebe3] bg-[#faf8f5] px-5 py-3.5">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setFailureModalOpen(false)}
              >
                Close
              </Button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
