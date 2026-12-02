"use client";

import { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  GitMerge,
  History,
  Info,
  Loader2,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";

import {
  fetchSsksCandidateEntityById,
  type CandidateEntityItem,
  type DomainItem,
  type KnowledgeSourceItem,
} from "@/lib/ssksApi";
import {
  formatDateTime,
  formatResolutionOutcomeLabel,
  formatReviewStatusLabel,
  formatSsksReviewError,
  formatSubmissionMethodLabel,
  getNormalizationContext,
} from "./candidateEntityHelpers";
import { CandidateEntityApproveNewForm } from "./CandidateEntityApproveNewForm";
import { CandidateEntityMapExistingForm } from "./CandidateEntityMapExistingForm";
import { CandidateEntityRejectForm } from "./CandidateEntityRejectForm";

export type ActiveReviewActionMode = "NONE" | "APPROVE_NEW" | "MAP_EXISTING" | "REJECT";

export interface CandidateEntityDetailPanelProps {
  candidate: CandidateEntityItem | null;
  domains: DomainItem[];
  sources: KnowledgeSourceItem[];
  onClose: () => void;
  onResolved: (updated: CandidateEntityItem) => void;
}

export function CandidateEntityDetailPanel({
  candidate,
  domains,
  sources,
  onClose,
  onResolved,
}: CandidateEntityDetailPanelProps) {
  const [freshDetail, setFreshDetail] = useState<CandidateEntityItem | null>(candidate);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [actionMode, setActionMode] = useState<ActiveReviewActionMode>("NONE");
  const [justResolvedBanner, setJustResolvedBanner] = useState<CandidateEntityItem | null>(null);

  useEffect(() => {
    if (!candidate) return;
    let mounted = true;

    const loadDetail = async () => {
      setIsLoadingDetail(true);
      setDetailError(null);
      try {
        const fetched = await fetchSsksCandidateEntityById(candidate.candidate_entity_id);
        if (mounted) {
          setFreshDetail(fetched);
        }
      } catch (err) {
        if (mounted) {
          setDetailError(formatSsksReviewError(err).message);
        }
      } finally {
        if (mounted) {
          setIsLoadingDetail(false);
        }
      }
    };

    void loadDetail();
    return () => {
      mounted = false;
    };
  }, [candidate]);

  if (!candidate) return null;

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
    onResolved(updated);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-ink/50 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-label={`Candidate entity details for ${current.submitted_name}`}
    >
      <div className="flex h-full w-full max-w-2xl flex-col border-l-2 border-ink bg-[#FAF8F5] shadow-2xl">
        {/* Drawer Header */}
        <div className="flex items-start justify-between gap-3 border-b-2 border-ink bg-white px-5 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded border border-ink bg-[#edddfc] px-2 py-0.5 text-[10px] font-black uppercase text-ink">
                {current.entity_type}
              </span>
              {current.review_status === "PENDING" && (
                <span className="inline-flex items-center gap-1 rounded-full border border-ink bg-[#ffde4d] px-2.5 py-0.5 text-[10px] font-black uppercase text-ink">
                  <Clock className="size-3" />
                  {formatReviewStatusLabel(current.review_status)}
                </span>
              )}
              {current.review_status === "APPROVED" && (
                <span className="inline-flex items-center gap-1 rounded-full border border-ink bg-[#d0ffa4] px-2.5 py-0.5 text-[10px] font-black uppercase text-ink">
                  <CheckCircle2 className="size-3" />
                  {formatReviewStatusLabel(current.review_status)}
                </span>
              )}
              {current.review_status === "REJECTED" && (
                <span className="inline-flex items-center gap-1 rounded-full border border-ink bg-[#ffbaba] px-2.5 py-0.5 text-[10px] font-black uppercase text-ink">
                  <XCircle className="size-3" />
                  {formatReviewStatusLabel(current.review_status)}
                </span>
              )}
              {isLoadingDetail && <Loader2 className="size-3.5 animate-spin text-muted" />}
            </div>
            <h3 className="mt-1.5 text-lg font-black text-ink break-words sm:text-xl">
              {current.submitted_name}
            </h3>
            <p className="font-mono text-[11px] text-muted">
              ID: {current.candidate_entity_id} · Normalized: {current.normalized_name}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close candidate details"
            className="rounded-lg border-2 border-ink bg-white p-1.5 text-ink hover:bg-[#ffefdc] cursor-pointer"
          >
            <X className="size-4" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {detailError && (
            <div className="rounded-lg border-2 border-ink bg-[#ffde4d]/40 p-3 text-xs font-bold text-ink flex items-center gap-2">
              <AlertCircle className="size-4 shrink-0" />
              <span>Could not refresh live details: {detailError}. Showing queued row data.</span>
            </div>
          )}

          {justResolvedBanner && (
            <div
              className={`rounded-xl border-2 border-ink p-3.5 text-xs text-ink ${
                justResolvedBanner.review_status === "REJECTED" ? "bg-[#ffbaba]" : "bg-[#d0ffa4]"
              }`}
            >
              <p className="font-black">
                Candidate Resolved: {formatResolutionOutcomeLabel(justResolvedBanner.resolution_outcome)}
              </p>
              {justResolvedBanner.canonical_id && (
                <p className="mt-1 font-bold">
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
          <section className="rounded-xl border-2 border-ink bg-white p-4 space-y-3 hard-shadow-sm">
            <h4 className="text-xs font-black uppercase tracking-wider text-muted">
              Candidate Information
            </h4>
            <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
              <div>
                <dt className="font-bold text-muted">Submitted Name</dt>
                <dd className="mt-0.5 font-black text-ink">{current.submitted_name}</dd>
              </div>
              <div>
                <dt className="font-bold text-muted">Entity Type</dt>
                <dd className="mt-0.5 font-bold text-ink">{current.entity_type}</dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="font-bold text-muted">Description</dt>
                <dd className="mt-0.5 text-ink">
                  {current.description || <span className="italic text-muted">No description provided</span>}
                </dd>
              </div>
              {current.entity_type === "SKILL" && (
                <>
                  <div>
                    <dt className="font-bold text-muted">Proposed Skill Type</dt>
                    <dd className="mt-0.5 font-bold text-ink">
                      {current.proposed_skill_type || "Not specified"}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-bold text-muted">Proposed Skill Nature</dt>
                    <dd className="mt-0.5 font-bold text-ink">
                      {current.proposed_skill_nature || "Not specified"}
                    </dd>
                  </div>
                </>
              )}
              <div>
                <dt className="font-bold text-muted">Proposed Domains</dt>
                <dd className="mt-0.5 flex flex-wrap gap-1">
                  {current.proposed_domain_ids && current.proposed_domain_ids.length > 0 ? (
                    current.proposed_domain_ids.map((did) => (
                      <span
                        key={did}
                        className="rounded border border-ink/30 bg-[#fff9f2] px-1.5 py-0.5 font-mono text-[11px] font-bold text-ink"
                      >
                        {did}
                      </span>
                    ))
                  ) : (
                    <span className="italic text-muted">None</span>
                  )}
                </dd>
              </div>
              <div>
                <dt className="font-bold text-muted">Primary Source &amp; Count</dt>
                <dd className="mt-0.5 font-bold text-ink">
                  {current.source_component || "Unknown"} · {current.submission_count} submission(s)
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="font-bold text-muted">Submission Context</dt>
                <dd className="mt-0.5 text-ink">
                  {current.submission_context || (
                    <span className="italic text-muted">No context provided</span>
                  )}
                </dd>
              </div>
            </dl>
          </section>

          {/* Section 2: Normalization Context (Informational Only) */}
          {normCtx && (
            <section className="rounded-xl border-2 border-ink bg-[#fff9f2] p-4 space-y-2.5 hard-shadow-sm">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h4 className="inline-flex items-center gap-1.5 text-xs font-black uppercase tracking-wider text-ink">
                    <Info className="size-3.5" />
                    Normalization Context (Informational Only)
                  </h4>
                  <p className="mt-0.5 text-[11px] text-muted">
                    Suggestions below are heuristic signals from submission time and are <strong>not</strong> authoritative matches or verified aliases.
                  </p>
                </div>
                <span className="rounded border border-ink bg-[#ffde4d] px-2 py-0.5 text-[10px] font-black text-ink">
                  {normCtx.status}
                </span>
              </div>

              {normCtx.retired_canonical_match && (
                <div className="rounded-lg border border-ink bg-[#ffefdc] p-2.5 text-xs text-ink">
                  <strong>Retired Canonical Notice:</strong> Normalized form matches a retired concept{" "}
                  <strong>{normCtx.retired_canonical_match.preferred_name}</strong> (
                  <span className="font-mono">{normCtx.retired_canonical_match.canonical_id}</span>,{" "}
                  status: {normCtx.retired_canonical_match.status}). Confirm carefully before recreating.
                </div>
              )}

              {normCtx.suggestions && normCtx.suggestions.length > 0 ? (
                <div className="space-y-1">
                  <p className="text-[11px] font-bold text-muted">
                    Suggested Similar Canonicals (Review Hints Only):
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {normCtx.suggestions.map((s) => (
                      <span
                        key={s.canonical_id}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-ink/30 bg-white px-2.5 py-1 text-xs"
                      >
                        <span className="font-bold text-ink">{s.preferred_name}</span>
                        <span className="font-mono text-[11px] text-muted">{s.canonical_id}</span>
                        {typeof s.score === "number" && (
                          <span className="rounded bg-[#edddfc] px-1 text-[10px] font-bold text-ink">
                            {Math.round(s.score)}%
                          </span>
                        )}
                      </span>
                    ))}
                  </div>
                </div>
              ) : (
                <p className="text-xs italic text-muted">
                  No fuzzy normalization suggestions were recorded.
                </p>
              )}
            </section>
          )}

          {/* Section 3: Resolution Information (for already-resolved candidates — read-only, no actions!) */}
          {!isPending && (
            <section
              className={`rounded-xl border-2 border-ink p-4 space-y-2.5 hard-shadow-sm ${
                current.review_status === "APPROVED" ? "bg-[#f3ffe8]" : "bg-[#fff2f2]"
              }`}
            >
              <h4 className="text-xs font-black uppercase tracking-wider text-ink">
                Resolution Audit Summary
              </h4>
              <dl className="grid grid-cols-1 gap-2.5 text-xs sm:grid-cols-2">
                <div>
                  <dt className="font-bold text-muted">Review Status</dt>
                  <dd className="mt-0.5 font-black text-ink">
                    {formatReviewStatusLabel(current.review_status)}
                  </dd>
                </div>
                <div>
                  <dt className="font-bold text-muted">Resolution Outcome</dt>
                  <dd className="mt-0.5 font-black text-ink">
                    {formatResolutionOutcomeLabel(current.resolution_outcome)}
                  </dd>
                </div>
                {current.review_status === "APPROVED" && (
                  <>
                    <div>
                      <dt className="font-bold text-muted">Canonical ID</dt>
                      <dd className="mt-0.5 font-mono font-black text-ink">
                        {current.canonical_id || current.matched_entity_id || "—"}
                      </dd>
                    </div>
                    <div>
                      <dt className="font-bold text-muted">Resolved Canonical Name</dt>
                      <dd className="mt-0.5 font-black text-ink">
                        {current.canonical_preferred_name || current.resolved_name || "—"}
                      </dd>
                    </div>
                    <div className="sm:col-span-2">
                      <dt className="font-bold text-muted">Created Alias ID</dt>
                      <dd className="mt-0.5 font-mono text-ink">
                        {current.created_alias_id || (
                          <span className="font-sans italic text-muted">
                            None (no alias created during resolution)
                          </span>
                        )}
                      </dd>
                    </div>
                  </>
                )}
                <div>
                  <dt className="font-bold text-muted">Reviewed By (Admin UUID)</dt>
                  <dd className="mt-0.5 font-mono text-[11px] text-ink">
                    {current.reviewed_by || "—"}
                  </dd>
                </div>
                <div>
                  <dt className="font-bold text-muted">Reviewed Timestamp</dt>
                  <dd className="mt-0.5 font-bold text-ink">{formatDateTime(current.reviewed_at)}</dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="font-bold text-muted">
                    {current.review_status === "REJECTED" ? "Rejection Reason" : "Review Note"}
                  </dt>
                  <dd className="mt-0.5 rounded-lg border border-ink/20 bg-white p-2.5 text-ink">
                    {current.review_note || <span className="italic text-muted">None recorded</span>}
                  </dd>
                </div>
              </dl>
            </section>
          )}

          {/* Section 4: Admin Resolution Controls (Strictly PENDING only!) */}
          {isPending && (
            <section className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="text-xs font-black uppercase tracking-wider text-ink">
                  Administrator Resolution Action
                </h4>
                <span className="text-[11px] font-medium text-muted">
                  Reviewer identity is derived automatically from your verified admin JWT.
                </span>
              </div>

              {actionMode === "NONE" && (
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                  <button
                    type="button"
                    onClick={() => setActionMode("APPROVE_NEW")}
                    className="hard-shadow-sm flex flex-col items-start gap-1 rounded-xl border-2 border-ink bg-[#d0ffa4] p-3 text-left transition-transform hover:-translate-y-0.5 cursor-pointer"
                  >
                    <ShieldCheck className="size-4 text-ink" />
                    <span className="text-xs font-black text-ink">
                      Approve as New Canonical Entity
                    </span>
                    <span className="text-[11px] text-ink/80">
                      Create a new active {current.entity_type === "SKILL" ? "SK-*" : "RL-*"} record.
                    </span>
                  </button>

                  <button
                    type="button"
                    onClick={() => setActionMode("MAP_EXISTING")}
                    className="hard-shadow-sm flex flex-col items-start gap-1 rounded-xl border-2 border-ink bg-[#7df9ff] p-3 text-left transition-transform hover:-translate-y-0.5 cursor-pointer"
                  >
                    <GitMerge className="size-4 text-ink" />
                    <span className="text-xs font-black text-ink">
                      Map to Existing Canonical Entity
                    </span>
                    <span className="text-[11px] text-ink/80">
                      Link without creating a duplicate or forced alias.
                    </span>
                  </button>

                  <button
                    type="button"
                    onClick={() => setActionMode("REJECT")}
                    className="hard-shadow-sm flex flex-col items-start gap-1 rounded-xl border-2 border-ink bg-[#ffbaba] p-3 text-left transition-transform hover:-translate-y-0.5 cursor-pointer"
                  >
                    <XCircle className="size-4 text-ink" />
                    <span className="text-xs font-black text-ink">Reject Candidate</span>
                    <span className="text-[11px] text-ink/80">
                      Reject with a reason while preserving provenance.
                    </span>
                  </button>
                </div>
              )}

              {actionMode === "APPROVE_NEW" && (
                <CandidateEntityApproveNewForm
                  key={`approve-${current.candidate_entity_id}`}
                  candidate={current}
                  domains={domains}
                  sources={sources}
                  onCancel={() => setActionMode("NONE")}
                  onSuccess={handleActionSuccess}
                />
              )}

              {actionMode === "MAP_EXISTING" && (
                <CandidateEntityMapExistingForm
                  key={`map-${current.candidate_entity_id}`}
                  candidate={current}
                  domains={domains}
                  onCancel={() => setActionMode("NONE")}
                  onSuccess={handleActionSuccess}
                />
              )}

              {actionMode === "REJECT" && (
                <CandidateEntityRejectForm
                  key={`reject-${current.candidate_entity_id}`}
                  candidate={current}
                  onCancel={() => setActionMode("NONE")}
                  onSuccess={handleActionSuccess}
                />
              )}
            </section>
          )}

          {/* Section 5: Submission Provenance History */}
          <section className="rounded-xl border-2 border-ink bg-white p-4 space-y-3 hard-shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <h4 className="inline-flex items-center gap-1.5 text-xs font-black uppercase tracking-wider text-muted">
                <History className="size-3.5 text-ink" />
                Submission Provenance ({current.submissions?.length ?? current.submission_count})
              </h4>
              <span className="text-[11px] font-bold text-muted">
                Total count: {current.submission_count}
              </span>
            </div>

            {!current.submissions || current.submissions.length === 0 ? (
              <p className="text-xs italic text-muted">
                No child submission provenance rows returned.
              </p>
            ) : (
              <ul className="space-y-2.5">
                {current.submissions.map((sub, index) => {
                  const subNorm = getNormalizationContext(sub.normalization_context);
                  return (
                    <li
                      key={sub.submission_id}
                      className="rounded-lg border border-ink/25 bg-[#FAF8F5] p-3 text-xs space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="rounded border border-ink bg-white px-2 py-0.5 text-[10px] font-black text-ink">
                            #{index + 1} · {sub.source_component}
                          </span>
                          <span className="rounded border border-ink/20 bg-[#edddfc] px-2 py-0.5 text-[10px] font-bold text-ink">
                            {formatSubmissionMethodLabel(sub.submission_method)}
                          </span>
                          {sub.confidence_score !== null && (
                            <span className="rounded border border-ink/20 bg-white px-2 py-0.5 text-[10px] font-bold text-ink">
                              Confidence: {Math.round(sub.confidence_score * 100)}%
                            </span>
                          )}
                        </div>
                        <span className="text-[11px] font-medium text-muted">
                          {formatDateTime(sub.created_at)}
                        </span>
                      </div>

                      <div className="grid grid-cols-1 gap-1 sm:grid-cols-2 text-[11px]">
                        <div>
                          <span className="font-bold text-muted">Source Reference:</span>{" "}
                          <span className="font-mono text-ink">
                            {sub.source_reference || "—"}
                          </span>
                        </div>
                        {sub.model_name && (
                          <div>
                            <span className="font-bold text-muted">Model:</span>{" "}
                            <span className="font-mono text-ink">{sub.model_name}</span>
                          </div>
                        )}
                        {sub.evidence_reference && (
                          <div className="sm:col-span-2">
                            <span className="font-bold text-muted">Evidence Reference:</span>{" "}
                            <span className="text-ink break-words">{sub.evidence_reference}</span>
                          </div>
                        )}
                        {sub.submission_context && (
                          <div className="sm:col-span-2">
                            <span className="font-bold text-muted">Context:</span>{" "}
                            <span className="text-ink">{sub.submission_context}</span>
                          </div>
                        )}
                        {subNorm && subNorm.suggestions && subNorm.suggestions.length > 0 && (
                          <div className="sm:col-span-2">
                            <span className="font-bold text-muted">Suggestions at submission:</span>{" "}
                            <span className="text-ink">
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
