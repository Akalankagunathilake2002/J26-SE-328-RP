"use client";

import { useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  FileText,
  Loader2,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";

import {
  SsksApiError,
  fetchSsksCandidateRelationshipById,
  type CandidateRelationshipItem,
  type KnowledgeSourceItem,
} from "@/lib/ssksApi";
import { Button, StatusBadge } from "@/components/admin/ui";
import {
  formatRelationshipType,
  getRelationshipSentence,
  resolveRelationshipTypeTone,
} from "./CandidateRefineModal";
import { formatDateTime } from "./candidateEntityHelpers";

export interface CandidateRelationshipDetailDrawerProps {
  candidate: CandidateRelationshipItem | null;
  skillsMap: Map<string, string>;
  sources?: KnowledgeSourceItem[];
  onClose: () => void;
  onOpenRefine: (candidate: CandidateRelationshipItem) => void;
  onOpenReject: (candidate: CandidateRelationshipItem) => void;
}

/** Slide-over evidence and audit inspection drawer for one proposed skill relationship. */
export function CandidateRelationshipDetailDrawer({
  candidate,
  skillsMap,
  sources = [],
  onClose,
  onOpenRefine,
  onOpenReject,
}: CandidateRelationshipDetailDrawerProps) {
  const [freshDetail, setFreshDetail] = useState<CandidateRelationshipItem | null>(candidate);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  useEffect(() => {
    if (!candidate) return;
    let active = true;

    const loadDetail = async () => {
      await Promise.resolve();
      if (!active) return;
      setIsLoadingDetail(true);
      setDetailError(null);
      try {
        const fetched = await fetchSsksCandidateRelationshipById(candidate.candidate_relationship_id);
        if (active) {
          setFreshDetail(fetched);
        }
      } catch (err) {
        if (!active) return;
        const msg =
          err instanceof SsksApiError
            ? err.detail || err.message
            : err instanceof Error
              ? err.message
              : "Failed to load live details.";
        setDetailError(msg);
      } finally {
        if (active) {
          setIsLoadingDetail(false);
        }
      }
    };

    void loadDetail();
    return () => {
      active = false;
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

  const current =
    freshDetail && freshDetail.candidate_relationship_id === candidate.candidate_relationship_id
      ? freshDetail
      : candidate;
  const sourceName = skillsMap.get(current.source_skill_id) || current.source_skill_id;
  const targetName = skillsMap.get(current.target_skill_id) || current.target_skill_id;
  const sourceRecord = sources.find((s) => s.source_id === current.source_id);
  const isPending = current.review_status === "PENDING";

  return (
    <div
      className="fixed inset-0 z-40 flex justify-end bg-[#141413]/45 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-label={`Candidate relationship details for ${current.candidate_relationship_id}`}
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="flex h-full w-full max-w-2xl flex-col border-l border-[#e4dfd5] bg-[#faf8f5] shadow-2xl">
        {/* Drawer header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#e4dfd5] bg-white px-5 py-4 sm:px-6">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge tone="violet" label="CANDIDATE RELATIONSHIP" />
              <StatusBadge status={current.review_status} dot />
              {current.confidence_score !== null && (
                <StatusBadge
                  tone="neutral"
                  label={`Confidence: ${Math.round(current.confidence_score * 100)}%`}
                />
              )}
              {isLoadingDetail && <Loader2 className="size-3.5 animate-spin text-[#5b3df5]" />}
            </div>
            <h3 className="font-editorial text-xl font-semibold text-[#141413] break-words">
              {sourceName} → {targetName}
            </h3>
            <p className="font-mono text-[11px] text-[#6b6979]">
              ID: {current.candidate_relationship_id}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close relationship details"
            className="grid size-9 shrink-0 place-items-center rounded-full text-[#6b6979] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413] cursor-pointer"
          >
            <X className="size-4.5" />
          </button>
        </div>

        {/* Scrollable body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5 sm:px-6">
          {detailError && (
            <div className="flex items-center gap-2 rounded-lg border border-[#f2d29b] bg-[#fffbf0] p-3 text-xs font-medium text-[#7b5812]">
              <AlertCircle className="size-4 shrink-0" />
              <span>Could not refresh live details: {detailError}. Showing queued row data.</span>
            </div>
          )}

          {/* Proposed directional link */}
          <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-3">
            <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
              Proposed Relationship Statement
            </h4>
            <div className="flex flex-col gap-3 rounded-lg border border-[#e4dfd5] bg-[#faf8f5] p-3.5 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-[#6b6979] block">
                  Source Skill
                </span>
                <p className="text-sm font-semibold text-[#141413] truncate">{sourceName}</p>
                <p className="font-mono text-[11px] text-[#6b6979]">{current.source_skill_id}</p>
              </div>

              <div className="flex shrink-0 items-center justify-center">
                <StatusBadge
                  tone={resolveRelationshipTypeTone(current.proposed_relationship_type)}
                  label={formatRelationshipType(current.proposed_relationship_type)}
                />
                <ArrowRight className="ml-1.5 size-3.5 text-[#6b6979]" aria-hidden="true" />
              </div>

              <div className="min-w-0 sm:text-right">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-[#6b6979] block">
                  Target Skill
                </span>
                <p className="text-sm font-semibold text-[#141413] truncate">{targetName}</p>
                <p className="font-mono text-[11px] text-[#6b6979]">{current.target_skill_id}</p>
              </div>
            </div>
            <p className="text-xs italic text-[#4a4752]">
              &ldquo;
              {getRelationshipSentence(
                sourceName,
                current.proposed_relationship_type,
                targetName,
              )}
              &rdquo;
            </p>
          </section>

          {/* Supporting Evidence & Provenance */}
          <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-3">
            <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
              <FileText className="size-3.5 text-[#5b3df5]" />
              Supporting Evidence &amp; Source
            </h4>
            <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
              <div className="sm:col-span-2">
                <dt className="font-medium text-[#6b6979]">Evidence Excerpt / Justification</dt>
                <dd className="mt-1 rounded-lg border border-[#e4dfd5] bg-[#faf8f5] p-3 text-[#141413] whitespace-pre-wrap">
                  {current.evidence_description || (
                    <span className="italic text-[#8c8899]">
                      No evidence description recorded on this proposal.
                    </span>
                  )}
                </dd>
              </div>

              <div>
                <dt className="font-medium text-[#6b6979]">Evidence Source</dt>
                <dd className="mt-0.5 font-medium text-[#141413]">
                  {sourceRecord
                    ? `${sourceRecord.source_code} (${sourceRecord.source_name})`
                    : current.source_id || (
                        <span className="italic text-[#8c8899]">Unspecified</span>
                      )}
                </dd>
              </div>

              <div>
                <dt className="font-medium text-[#6b6979]">Submitted Timestamp</dt>
                <dd className="mt-0.5 font-medium text-[#141413]">
                  {formatDateTime(current.created_at)}
                </dd>
              </div>

              <div className="sm:col-span-2">
                <dt className="font-medium text-[#6b6979]">Supporting Reference URL</dt>
                <dd className="mt-0.5">
                  {current.evidence_url ? (
                    <a
                      href={current.evidence_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-mono text-xs text-[#5b3df5] underline hover:text-[#4527d4] break-all"
                    >
                      {current.evidence_url}
                      <ExternalLink className="size-3 shrink-0" />
                    </a>
                  ) : (
                    <span className="italic text-[#8c8899]">None provided</span>
                  )}
                </dd>
              </div>
            </dl>
          </section>

          {/* Review Metadata (when reviewed or audit info recorded) */}
          {(!isPending || current.reviewed_at || current.review_note || current.canonical_relationship_id) && (
            <section
              className={`rounded-xl border p-4 space-y-3 ${
                current.review_status === "APPROVED"
                  ? "border-[#cce4d8] bg-[#f8fcfa]"
                  : current.review_status === "REJECTED"
                    ? "border-[#f3c5ca] bg-[#fff8f8]"
                    : "border-[#e4dfd5] bg-white"
              }`}
            >
              <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#141413]">
                {current.review_status === "APPROVED" ? (
                  <CheckCircle2 className="size-3.5 text-[#1f6246]" />
                ) : (
                  <XCircle className="size-3.5 text-[#b42336]" />
                )}
                Review &amp; Canonical Promotion Audit
              </h4>
              <dl className="grid grid-cols-1 gap-2.5 text-xs sm:grid-cols-2">
                <div>
                  <dt className="font-medium text-[#6b6979]">Review Status</dt>
                  <dd className="mt-0.5 font-semibold text-[#141413]">{current.review_status}</dd>
                </div>
                <div>
                  <dt className="font-medium text-[#6b6979]">Reviewed Timestamp</dt>
                  <dd className="mt-0.5 font-medium text-[#141413]">
                    {formatDateTime(current.reviewed_at)}
                  </dd>
                </div>
                <div>
                  <dt className="font-medium text-[#6b6979]">Reviewed By</dt>
                  <dd className="mt-0.5 font-mono text-[11px] text-[#141413]">
                    {current.reviewed_by || "—"}
                  </dd>
                </div>
                <div>
                  <dt className="font-medium text-[#6b6979]">Canonical Relationship ID</dt>
                  <dd className="mt-0.5 font-mono text-[11px] font-semibold text-[#141413]">
                    {current.canonical_relationship_id || "—"}
                  </dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="font-medium text-[#6b6979]">Review Note</dt>
                  <dd className="mt-0.5 rounded-lg border border-[#e4dfd5] bg-white p-2.5 text-[#141413]">
                    {current.review_note || <span className="italic text-[#8c8899]">None recorded</span>}
                  </dd>
                </div>
              </dl>
            </section>
          )}
        </div>

        {/* Drawer action footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#e4dfd5] bg-white px-5 py-3.5 sm:px-6">
          <Button type="button" variant="secondary" size="sm" onClick={onClose}>
            Close
          </Button>
          {isPending && (
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="danger"
                size="sm"
                onClick={() => onOpenReject(current)}
              >
                <XCircle className="size-3.5" aria-hidden="true" />
                Reject
              </Button>
              <Button
                type="button"
                variant="primary"
                size="sm"
                onClick={() => onOpenRefine(current)}
              >
                <ShieldCheck className="size-3.5" aria-hidden="true" />
                Refine &amp; Verify
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
