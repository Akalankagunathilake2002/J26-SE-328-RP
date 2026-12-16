"use client";

import { useEffect, useState } from "react";
import {
  AlertCircle,
  GitMerge,
  History,
  Info,
  Loader2,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";

import {
  analyzeCandidateEntitiesBatch,
  fetchCandidateEntityAnalyses,
  fetchSsksCandidateEntityById,
  type CandidateAnalysisItem,
  type CandidateEntityItem,
  type DomainItem,
  type KnowledgeSourceItem,
} from "@/lib/ssksApi";
import { StatusBadge } from "@/components/admin/ui";
import {
  formatDateTime,
  formatResolutionOutcomeLabel,
  formatReviewStatusLabel,
  formatSsksReviewError,
  formatSubmissionMethodLabel,
  getNormalizationContext,
  isCandidateEligibleForAnalysis,
  type AiPrefillState,
} from "./candidateEntityHelpers";
import { CandidateEntityAiPanel } from "./CandidateEntityAiPanel";
import { CandidateEntityApproveNewForm } from "./CandidateEntityApproveNewForm";
import { CandidateEntityMapExistingForm } from "./CandidateEntityMapExistingForm";
import { CandidateEntityRejectForm } from "./CandidateEntityRejectForm";

export type ActiveReviewActionMode = "NONE" | "APPROVE_NEW" | "MAP_EXISTING" | "REJECT";

export interface CandidateEntityDetailPanelProps {
  candidate: CandidateEntityItem | null;
  domains: DomainItem[];
  sources: KnowledgeSourceItem[];
  latestAnalysis?: CandidateAnalysisItem | null;
  onAnalysisUpdated?: (analysis: CandidateAnalysisItem) => void;
  onClose: () => void;
  onResolved: (updated: CandidateEntityItem) => void;
}

export function CandidateEntityDetailPanel({
  candidate,
  domains,
  sources,
  latestAnalysis: initialLatestAnalysis = null,
  onAnalysisUpdated,
  onClose,
  onResolved,
}: CandidateEntityDetailPanelProps) {
  const [freshDetail, setFreshDetail] = useState<CandidateEntityItem | null>(candidate);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [actionMode, setActionMode] = useState<ActiveReviewActionMode>("NONE");
  const [aiPrefill, setAiPrefill] = useState<AiPrefillState | null>(null);
  const [aiPrefillSeq, setAiPrefillSeq] = useState(0);
  const [analysisHistory, setAnalysisHistory] = useState<CandidateAnalysisItem[]>(
    initialLatestAnalysis ? [initialLatestAnalysis] : [],
  );
  const [isLoadingAnalyses, setIsLoadingAnalyses] = useState(false);
  const [isAnalyzingSingle, setIsAnalyzingSingle] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [justResolvedBanner, setJustResolvedBanner] = useState<CandidateEntityItem | null>(null);

  useEffect(() => {
    if (!candidate) return;
    let mounted = true;

    const loadDetail = async () => {
      await Promise.resolve();
      if (!mounted) return;
      setIsLoadingDetail(true);
      setDetailError(null);
      try {
        const [fetched, hist] = await Promise.all([
          fetchSsksCandidateEntityById(candidate.candidate_entity_id),
          fetchCandidateEntityAnalyses(candidate.candidate_entity_id, { limit: 20 }).catch(
            () => null,
          ),
        ]);
        if (mounted) {
          setFreshDetail(fetched);
          if (hist) {
            setAnalysisHistory(hist.items);
            if (hist.items[0] && onAnalysisUpdated) {
              onAnalysisUpdated(hist.items[0]);
            }
          }
        }
      } catch (err) {
        if (mounted) {
          setDetailError(formatSsksReviewError(err).message);
        }
      } finally {
        if (mounted) {
          setIsLoadingDetail(false);
          setIsLoadingAnalyses(false);
        }
      }
    };

    setIsLoadingAnalyses(true);
    setAnalysisError(null);
    setAiPrefill(null);
    setActionMode("NONE");
    void loadDetail();
    return () => {
      mounted = false;
    };
  }, [candidate]);

  useEffect(() => {
    if (!candidate) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [candidate, onClose]);

  if (!candidate) return null;

  const domainMap = new Map(domains.map((d) => [d.domain_id, d.name]));

  const current =
    freshDetail && freshDetail.candidate_entity_id === candidate.candidate_entity_id
      ? freshDetail
      : candidate;
  const isPending = current.review_status === "PENDING";
  const normCtx = getNormalizationContext(current.normalization_context);

  const handleActionSuccess = (updated: CandidateEntityItem) => {
    setFreshDetail(updated);
    setJustResolvedBanner(updated);
    setActionMode("NONE");
    setAiPrefill(null);
    onResolved(updated);
  };

  const activeLatestAnalysis = analysisHistory[0] ?? initialLatestAnalysis ?? null;

  const handleTriggerSingleAnalysis = async () => {
    if (isAnalyzingSingle) return;
    setIsAnalyzingSingle(true);
    setAnalysisError(null);
    try {
      const res = await analyzeCandidateEntitiesBatch([current.candidate_entity_id]);
      const item = res.results[0];
      if (item?.analysis) {
        const created = item.analysis;
        setAnalysisHistory((prev) => [
          created,
          ...prev.filter((existing) => existing.analysis_id !== created.analysis_id),
        ]);
        if (onAnalysisUpdated) {
          onAnalysisUpdated(created);
        }
      }
      if (item && item.status === "FAILED") {
        setAnalysisError(item.message || "AI analysis failed.");
      }
    } catch (err) {
      setAnalysisError(formatSsksReviewError(err).message);
    } finally {
      setIsAnalyzingSingle(false);
    }
  };

  const handleUseAiSuggestion = (prefill: AiPrefillState) => {
    setAiPrefill(prefill);
    setAiPrefillSeq((n) => n + 1);
    setActionMode(prefill.mode);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#141413]/45 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-label={`Candidate entity details for ${current.submitted_name}`}
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="flex h-full w-full max-w-2xl flex-col border-l border-[#e4dfd5] bg-[#faf8f5] shadow-2xl">
        {/* Drawer Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#e4dfd5] bg-white px-5 py-4 sm:px-6">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge tone="violet" label={current.entity_type} />
              <StatusBadge
                status={current.review_status}
                label={formatReviewStatusLabel(current.review_status)}
                dot
              />
              {isLoadingDetail && <Loader2 className="size-3.5 animate-spin text-[#5b3df5]" />}
            </div>
            <h3 className="mt-1.5 font-editorial text-xl font-semibold text-[#141413] break-words sm:text-2xl">
              {current.submitted_name}
            </h3>
            <p className="mt-0.5 font-mono text-[11px] text-[#6b6979]">
              ID: {current.candidate_entity_id} · Normalized: {current.normalized_name}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close candidate details"
            className="grid size-9 shrink-0 place-items-center rounded-full text-[#6b6979] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413] cursor-pointer"
          >
            <X className="size-4.5" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5 sm:px-6">
          {detailError && (
            <div className="rounded-lg border border-[#f2d29b] bg-[#fffbf0] p-3 text-xs font-medium text-[#7b5812] flex items-center gap-2">
              <AlertCircle className="size-4 shrink-0" />
              <span>Could not refresh live details: {detailError}. Showing queued row data.</span>
            </div>
          )}

          {justResolvedBanner && (
            <div
              className={`rounded-xl border p-3.5 text-xs ${
                justResolvedBanner.review_status === "REJECTED"
                  ? "border-[#f3c5ca] bg-[#fff5f6] text-[#8f2631]"
                  : "border-[#cce4d8] bg-[#f4fbf7] text-[#1f6246]"
              }`}
            >
              <p className="font-semibold">
                Candidate Resolved: {formatResolutionOutcomeLabel(justResolvedBanner.resolution_outcome)}
              </p>
              {justResolvedBanner.canonical_id && (
                <p className="mt-1 font-medium">
                  Canonical Target:{" "}
                  {justResolvedBanner.canonical_preferred_name ||
                    justResolvedBanner.resolved_name ||
                    justResolvedBanner.canonical_id}{" "}
                  (<span className="font-mono">{justResolvedBanner.canonical_id}</span>)
                </p>
              )}
              {justResolvedBanner.created_alias_id && (
                <p className="mt-0.5 text-[11px]">
                  Created Alias ID: <span className="font-mono">{justResolvedBanner.created_alias_id}</span>
                </p>
              )}
            </div>
          )}

          {/* Section 1: Candidate Information */}
          <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-3">
            <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
              Candidate Information
            </h4>
            <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
              <div>
                <dt className="font-medium text-[#6b6979]">Submitted Name</dt>
                <dd className="mt-0.5 font-semibold text-[#141413]">{current.submitted_name}</dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Entity Type</dt>
                <dd className="mt-0.5 font-semibold text-[#141413]">{current.entity_type}</dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="font-medium text-[#6b6979]">Description</dt>
                <dd className="mt-0.5 text-[#141413]">
                  {current.description || <span className="italic text-[#8c8899]">No description provided</span>}
                </dd>
              </div>
              {current.entity_type === "SKILL" && (
                <>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Proposed Skill Type</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413]">
                      {current.proposed_skill_type || "Not specified"}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-medium text-[#6b6979]">Proposed Skill Nature</dt>
                    <dd className="mt-0.5 font-semibold text-[#141413]">
                      {current.proposed_skill_nature || "Not specified"}
                    </dd>
                  </div>
                </>
              )}
              <div>
                <dt className="font-medium text-[#6b6979]">Proposed Domains</dt>
                <dd className="mt-0.5 flex flex-wrap gap-1">
                  {current.proposed_domain_ids && current.proposed_domain_ids.length > 0 ? (
                    current.proposed_domain_ids.map((did) => (
                      <span
                        key={did}
                        className="rounded-md border border-[#e4dfd5] bg-[#faf8f5] px-1.5 py-0.5 font-mono text-[11px] font-medium text-[#4a4752]"
                      >
                        {domainMap.get(did) ? `${domainMap.get(did)} (${did})` : did}
                      </span>
                    ))
                  ) : (
                    <span className="italic text-[#8c8899]">None</span>
                  )}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Primary Source &amp; Count</dt>
                <dd className="mt-0.5 font-semibold text-[#141413]">
                  {current.source_component || "Unknown"} · {current.submission_count} submission(s)
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="font-medium text-[#6b6979]">Submission Context</dt>
                <dd className="mt-0.5 text-[#141413]">
                  {current.submission_context || (
                    <span className="italic text-[#8c8899]">No context provided</span>
                  )}
                </dd>
              </div>
            </dl>
          </section>

          {/* Section 2: Normalization Context (Informational Only) */}
          {normCtx && (
            <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-2.5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#141413]">
                    <Info className="size-3.5 text-[#5b3df5]" />
                    Normalization Context (Informational Only)
                  </h4>
                  <p className="mt-0.5 text-[11px] text-[#6b6979]">
                    Suggestions below are heuristic signals from submission time and are <strong>not</strong> authoritative matches or verified aliases.
                  </p>
                </div>
                <StatusBadge tone="warning" label={normCtx.status} />
              </div>

              {normCtx.retired_canonical_match && (
                <div className="rounded-lg border border-[#f2d29b] bg-[#fffbf0] p-2.5 text-xs text-[#7b5812]">
                  <strong>Retired Canonical Notice:</strong> Normalized form matches a retired concept{" "}
                  <strong>{normCtx.retired_canonical_match.preferred_name}</strong> (
                  <span className="font-mono">{normCtx.retired_canonical_match.canonical_id}</span>,{" "}
                  status: {normCtx.retired_canonical_match.status}). Confirm carefully before recreating.
                </div>
              )}

              {normCtx.suggestions && normCtx.suggestions.length > 0 ? (
                <div className="space-y-1.5">
                  <p className="text-[11px] font-medium text-[#6b6979]">
                    Suggested Similar Canonicals (Review Hints Only):
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {normCtx.suggestions.map((s) => (
                      <span
                        key={s.canonical_id}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-1 text-xs"
                      >
                        <span className="font-semibold text-[#141413]">{s.preferred_name}</span>
                        <span className="font-mono text-[11px] text-[#6b6979]">{s.canonical_id}</span>
                        {typeof s.score === "number" && (
                          <StatusBadge tone="violet" label={`${Math.round(s.score)}%`} />
                        )}
                      </span>
                    ))}
                  </div>
                </div>
              ) : (
                <p className="text-xs italic text-[#8c8899]">
                  No fuzzy normalization suggestions were recorded.
                </p>
              )}
            </section>
          )}

          {/* Section 2.5: Advisory AI Recommendation & History */}
          <CandidateEntityAiPanel
            latestAnalysis={activeLatestAnalysis}
            history={analysisHistory}
            isLoadingHistory={isLoadingAnalyses}
            isAnalyzing={isAnalyzingSingle}
            canAnalyze={isCandidateEligibleForAnalysis(current)}
            isPendingCandidate={isPending}
            analysisError={analysisError}
            onTriggerAnalyze={() => void handleTriggerSingleAnalysis()}
            onUseSuggestion={handleUseAiSuggestion}
          />

          {/* Section 3: Resolution Information (for already-resolved candidates — read-only, no actions!) */}
          {!isPending && (
            <section
              className={`rounded-xl border p-4 space-y-2.5 ${
                current.review_status === "APPROVED"
                  ? "border-[#cce4d8] bg-[#f8fcfa]"
                  : "border-[#f3c5ca] bg-[#fff8f8]"
              }`}
            >
              <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#141413]">
                Resolution Audit Summary
              </h4>
              <dl className="grid grid-cols-1 gap-2.5 text-xs sm:grid-cols-2">
                <div>
                  <dt className="font-medium text-[#6b6979]">Review Status</dt>
                  <dd className="mt-0.5 font-semibold text-[#141413]">
                    {formatReviewStatusLabel(current.review_status)}
                  </dd>
                </div>
                <div>
                  <dt className="font-medium text-[#6b6979]">Resolution Outcome</dt>
                  <dd className="mt-0.5 font-semibold text-[#141413]">
                    {formatResolutionOutcomeLabel(current.resolution_outcome)}
                  </dd>
                </div>
                {current.review_status === "APPROVED" && (
                  <>
                    <div>
                      <dt className="font-medium text-[#6b6979]">Canonical ID</dt>
                      <dd className="mt-0.5 font-mono font-semibold text-[#141413]">
                        {current.canonical_id || current.matched_entity_id || "—"}
                      </dd>
                    </div>
                    <div>
                      <dt className="font-medium text-[#6b6979]">Resolved Canonical Name</dt>
                      <dd className="mt-0.5 font-semibold text-[#141413]">
                        {current.canonical_preferred_name || current.resolved_name || "—"}
                      </dd>
                    </div>
                    <div className="sm:col-span-2">
                      <dt className="font-medium text-[#6b6979]">Created Alias ID</dt>
                      <dd className="mt-0.5 font-mono text-[#141413]">
                        {current.created_alias_id || (
                          <span className="font-sans italic text-[#8c8899]">
                            None (no alias created during resolution)
                          </span>
                        )}
                      </dd>
                    </div>
                  </>
                )}
                <div>
                  <dt className="font-medium text-[#6b6979]">Reviewed By (Admin UUID)</dt>
                  <dd className="mt-0.5 font-mono text-[11px] text-[#141413]">
                    {current.reviewed_by || "—"}
                  </dd>
                </div>
                <div>
                  <dt className="font-medium text-[#6b6979]">Reviewed Timestamp</dt>
                  <dd className="mt-0.5 font-medium text-[#141413]">{formatDateTime(current.reviewed_at)}</dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="font-medium text-[#6b6979]">
                    {current.review_status === "REJECTED" ? "Rejection Reason" : "Review Note"}
                  </dt>
                  <dd className="mt-0.5 rounded-lg border border-[#e4dfd5] bg-white p-2.5 text-[#141413]">
                    {current.review_note || <span className="italic text-[#8c8899]">None recorded</span>}
                  </dd>
                </div>
              </dl>
            </section>
          )}

          {/* Section 4: Admin Resolution Controls (Strictly PENDING only!) */}
          {isPending && (
            <section className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#141413]">
                  Administrator Resolution Action
                </h4>
                <span className="text-[11px] text-[#6b6979]">
                  Reviewer identity is derived automatically from your verified admin JWT.
                </span>
              </div>

              {actionMode === "NONE" && (
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                  <button
                    type="button"
                    onClick={() => setActionMode("APPROVE_NEW")}
                    className="flex flex-col items-start gap-1.5 rounded-xl border border-[#cce4d8] bg-[#f4fbf7] p-3.5 text-left transition-colors hover:border-[#85c6a7] hover:bg-[#eaf7f0] cursor-pointer"
                  >
                    <ShieldCheck className="size-4 text-[#1f6246]" />
                    <span className="text-xs font-semibold text-[#141413]">
                      Approve as New Canonical Entity
                    </span>
                    <span className="text-[11px] text-[#5a5663]">
                      Create a new active {current.entity_type === "SKILL" ? "SK-*" : "RL-*"} record.
                    </span>
                  </button>

                  <button
                    type="button"
                    onClick={() => setActionMode("MAP_EXISTING")}
                    className="flex flex-col items-start gap-1.5 rounded-xl border border-[#d6cef7] bg-[#f8f6ff] p-3.5 text-left transition-colors hover:border-[#5b3df5] hover:bg-[#f1edff] cursor-pointer"
                  >
                    <GitMerge className="size-4 text-[#5b3df5]" />
                    <span className="text-xs font-semibold text-[#141413]">
                      Map to Existing Canonical Entity
                    </span>
                    <span className="text-[11px] text-[#5a5663]">
                      Link without creating a duplicate or forced alias.
                    </span>
                  </button>

                  <button
                    type="button"
                    onClick={() => setActionMode("REJECT")}
                    className="flex flex-col items-start gap-1.5 rounded-xl border border-[#f3c5ca] bg-[#fff8f8] p-3.5 text-left transition-colors hover:border-[#d98791] hover:bg-[#feefef] cursor-pointer"
                  >
                    <XCircle className="size-4 text-[#b42336]" />
                    <span className="text-xs font-semibold text-[#141413]">Reject Candidate</span>
                    <span className="text-[11px] text-[#5a5663]">
                      Reject with a reason while preserving provenance.
                    </span>
                  </button>
                </div>
              )}

              {actionMode === "APPROVE_NEW" && (
                <CandidateEntityApproveNewForm
                  key={`approve-${current.candidate_entity_id}-${aiPrefillSeq}`}
                  candidate={current}
                  domains={domains}
                  sources={sources}
                  initialDomainIds={aiPrefill?.mode === "APPROVE_NEW" ? aiPrefill.suggestedDomains : undefined}
                  initialReviewNote={aiPrefill?.mode === "APPROVE_NEW" ? aiPrefill.reviewNote : undefined}
                  onCancel={() => {
                    setActionMode("NONE");
                    setAiPrefill(null);
                  }}
                  onSuccess={handleActionSuccess}
                />
              )}

              {actionMode === "MAP_EXISTING" && (
                <CandidateEntityMapExistingForm
                  key={`map-${current.candidate_entity_id}-${aiPrefillSeq}`}
                  candidate={current}
                  domains={domains}
                  initialTargetId={aiPrefill?.mode === "MAP_EXISTING" ? aiPrefill.suggestedCanonicalId : undefined}
                  initialDomainIds={aiPrefill?.mode === "MAP_EXISTING" ? aiPrefill.suggestedDomains : undefined}
                  initialReviewNote={aiPrefill?.mode === "MAP_EXISTING" ? aiPrefill.reviewNote : undefined}
                  onCancel={() => {
                    setActionMode("NONE");
                    setAiPrefill(null);
                  }}
                  onSuccess={handleActionSuccess}
                />
              )}

              {actionMode === "REJECT" && (
                <CandidateEntityRejectForm
                  key={`reject-${current.candidate_entity_id}-${aiPrefillSeq}`}
                  candidate={current}
                  initialReviewNote={aiPrefill?.mode === "REJECT" ? aiPrefill.reviewNote : undefined}
                  onCancel={() => {
                    setActionMode("NONE");
                    setAiPrefill(null);
                  }}
                  onSuccess={handleActionSuccess}
                />
              )}
            </section>
          )}

          {/* Section 5: Submission Provenance History */}
          <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                <History className="size-3.5 text-[#5b3df5]" />
                Submission Provenance ({current.submissions?.length ?? current.submission_count})
              </h4>
              <span className="text-[11px] font-medium text-[#6b6979]">
                Total count: {current.submission_count}
              </span>
            </div>

            {!current.submissions || current.submissions.length === 0 ? (
              <p className="text-xs italic text-[#8c8899]">
                No child submission provenance rows returned.
              </p>
            ) : (
              <ul className="space-y-2.5">
                {current.submissions.map((sub, index) => {
                  const subNorm = getNormalizationContext(sub.normalization_context);
                  return (
                    <li
                      key={sub.submission_id}
                      className="rounded-lg border border-[#e4dfd5] bg-[#faf8f5] p-3 text-xs space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <StatusBadge tone="neutral" label={`#${index + 1} · ${sub.source_component}`} />
                          <StatusBadge tone="violet" label={formatSubmissionMethodLabel(sub.submission_method)} />
                          {sub.confidence_score !== null && (
                            <StatusBadge tone="neutral" label={`Confidence: ${Math.round(sub.confidence_score * 100)}%`} />
                          )}
                        </div>
                        <span className="text-[11px] text-[#6b6979]">
                          {formatDateTime(sub.created_at)}
                        </span>
                      </div>

                      <div className="grid grid-cols-1 gap-1 sm:grid-cols-2 text-[11px]">
                        <div>
                          <span className="font-medium text-[#6b6979]">Source Reference:</span>{" "}
                          <span className="font-mono text-[#141413]">
                            {sub.source_reference || "—"}
                          </span>
                        </div>
                        {sub.model_name && (
                          <div>
                            <span className="font-medium text-[#6b6979]">Model:</span>{" "}
                            <span className="font-mono text-[#141413]">{sub.model_name}</span>
                          </div>
                        )}
                        {sub.evidence_reference && (
                          <div className="sm:col-span-2">
                            <span className="font-medium text-[#6b6979]">Evidence Reference:</span>{" "}
                            <span className="text-[#141413] break-words">{sub.evidence_reference}</span>
                          </div>
                        )}
                        {sub.submission_context && (
                          <div className="sm:col-span-2">
                            <span className="font-medium text-[#6b6979]">Context:</span>{" "}
                            <span className="text-[#141413]">{sub.submission_context}</span>
                          </div>
                        )}
                        {subNorm && subNorm.suggestions && subNorm.suggestions.length > 0 && (
                          <div className="sm:col-span-2">
                            <span className="font-medium text-[#6b6979]">Suggestions at submission:</span>{" "}
                            <span className="text-[#141413]">
                              {subNorm.suggestions
                                .map((s) => `${s.preferred_name} (${s.canonical_id})`)
                                .join(", ")}
                            </span>
                          </div>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
