"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeftRight,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  FileText,
  Info,
  Loader2,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";

import {
  SsksApiError,
  analyzeCandidateRelationshipsBatch,
  fetchCandidateRelationshipAnalyses,
  fetchSsksCandidateRelationshipById,
  reviewCandidateRelationship,
  type CandidateAssessmentOutcome,
  type CandidateRelationshipAnalysisItem,
  type CandidateRelationshipItem,
  type KnowledgeSourceItem,
  type SkillRelationshipType,
} from "@/lib/ssksApi";
import { Button, ConfirmationModal, StatusBadge } from "@/components/admin/ui";
import {
  RELATIONSHIP_DESCRIPTIONS,
  SUPPORTED_RELATIONSHIP_TYPES,
  formatRelationshipReviewError,
  formatRelationshipType,
  getRelationshipBadgeColor,
  getRelationshipSentence,
  isValidEvidenceUrl,
  resolveRelationshipTypeTone,
  validateRelationshipApprovalInput,
  validateRelationshipRejectInput,
} from "./CandidateRefineModal";
import {
  CandidateRelationshipAiPanel,
  extractRelationshipEvidenceList,
} from "./CandidateRelationshipAiPanel";
import { formatDateTime } from "./candidateEntityHelpers";

export interface CandidateRelationshipDetailDrawerProps {
  candidate: CandidateRelationshipItem | null;
  skillsMap: Map<string, string>;
  sources?: KnowledgeSourceItem[];
  reviewerId?: string;
  onClose: () => void;
  onSuccess?: (updated: CandidateRelationshipItem, action: "APPROVE" | "REJECT" | "ASSESS") => void;
  onAnalysisComplete?: (analysis: CandidateRelationshipAnalysisItem) => void;
}

/** Unified right-side inspection, refinement, and approval/rejection drawer for one candidate relationship. */
export function CandidateRelationshipDetailDrawer({
  candidate,
  skillsMap,
  sources = [],
  reviewerId = "admin-reviewer",
  onClose,
  onSuccess,
  onAnalysisComplete,
}: CandidateRelationshipDetailDrawerProps) {
  if (!candidate) return null;

  return (
    <CandidateRelationshipDetailDrawerContent
      key={candidate.candidate_relationship_id}
      candidate={candidate}
      skillsMap={skillsMap}
      sources={sources}
      reviewerId={reviewerId}
      onClose={onClose}
      onSuccess={onSuccess}
      onAnalysisComplete={onAnalysisComplete}
    />
  );
}

interface DrawerContentProps {
  candidate: CandidateRelationshipItem;
  skillsMap: Map<string, string>;
  sources: KnowledgeSourceItem[];
  reviewerId: string;
  onClose: () => void;
  onSuccess?: (updated: CandidateRelationshipItem, action: "APPROVE" | "REJECT" | "ASSESS") => void;
  onAnalysisComplete?: (analysis: CandidateRelationshipAnalysisItem) => void;
}

function CandidateRelationshipDetailDrawerContent({
  candidate,
  skillsMap,
  sources,
  reviewerId,
  onClose,
  onSuccess,
  onAnalysisComplete,
}: DrawerContentProps) {
  const [freshDetail, setFreshDetail] = useState<CandidateRelationshipItem | null>(candidate);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [sourceSkillId, setSourceSkillId] = useState(candidate.source_skill_id);
  const [targetSkillId, setTargetSkillId] = useState(candidate.target_skill_id);
  const [relationshipType, setRelationshipType] = useState<SkillRelationshipType>(
    candidate.proposed_relationship_type,
  );
  const [evidenceDescription, setEvidenceDescription] = useState(
    candidate.evidence_description ?? "",
  );
  const [evidenceUrl, setEvidenceUrl] = useState(candidate.evidence_url ?? "");
  const [reviewNote, setReviewNote] = useState(candidate.review_note ?? "");

  const [urlError, setUrlError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<{
    message: string;
    requiresRelogin: boolean;
  } | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [confirmRejectOpen, setConfirmRejectOpen] = useState(false);
  const [assessOutcome, setAssessOutcome] = useState<"" | "NO_RELATION" | "INSUFFICIENT_EVIDENCE">(
    "",
  );
  const [analysisHistory, setAnalysisHistory] = useState<CandidateRelationshipAnalysisItem[]>([]);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);

  // Track edits so background detail refreshes never clobber unsaved admin changes.
  const hasUnsavedEditsRef = useRef(false);

  const current =
    freshDetail && freshDetail.candidate_relationship_id === candidate.candidate_relationship_id
      ? freshDetail
      : candidate;

  useEffect(() => {
    let active = true;

    const loadDetail = async () => {
      await Promise.resolve();
      if (!active) return;
      setIsLoadingDetail(true);
      setDetailError(null);
      try {
        const fetched = await fetchSsksCandidateRelationshipById(
          candidate.candidate_relationship_id,
        );
        if (!active) return;
        setFreshDetail(fetched);
        if (!hasUnsavedEditsRef.current) {
          setSourceSkillId(fetched.source_skill_id);
          setTargetSkillId(fetched.target_skill_id);
          setRelationshipType(fetched.proposed_relationship_type);
          setEvidenceDescription(fetched.evidence_description ?? "");
          setEvidenceUrl(fetched.evidence_url ?? "");
          setReviewNote(fetched.review_note ?? "");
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
    setIsLoadingHistory(true);
    setAnalysisError(null);
    fetchCandidateRelationshipAnalyses(candidate.candidate_relationship_id, { limit: 20 })
      .then((res) => {
        if (active) setAnalysisHistory(res.items);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setIsLoadingHistory(false);
      });
    return () => {
      active = false;
    };
  }, [candidate.candidate_relationship_id]);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !isSubmitting && !confirmRejectOpen) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isSubmitting, confirmRejectOpen, onClose]);

  const isPending = current.review_status === "PENDING";
  const sourceRecord = sources.find((s) => s.source_id === current.source_id);

  const proposedSourceName = skillsMap.get(current.source_skill_id) || current.source_skill_id;
  const proposedTargetName = skillsMap.get(current.target_skill_id) || current.target_skill_id;
  const editedSourceName = skillsMap.get(sourceSkillId) || sourceSkillId;
  const editedTargetName = skillsMap.get(targetSkillId) || targetSkillId;

  const isSelfReferential =
    Boolean(sourceSkillId) && Boolean(targetSkillId) && sourceSkillId === targetSkillId;

  const handleSwapDirection = () => {
    if (isSubmitting) return;
    hasUnsavedEditsRef.current = true;
    setSourceSkillId(targetSkillId);
    setTargetSkillId(sourceSkillId);
    setSubmitError(null);
  };

  const handleUrlChange = (value: string) => {
    hasUnsavedEditsRef.current = true;
    setEvidenceUrl(value);
    const clean = value.trim();
    if (clean && !isValidEvidenceUrl(clean)) {
      setUrlError("URL must start with http:// or https:// and be a valid web address.");
    } else {
      setUrlError(null);
    }
    setSubmitError(null);
  };

  const handleTriggerAiAnalysis = async () => {
    if (!isPending || isAnalyzing) return;
    setIsAnalyzing(true);
    setAnalysisError(null);
    try {
      const res = await analyzeCandidateRelationshipsBatch([current.candidate_relationship_id]);
      const item = res.results[0];
      if (item?.analysis) {
        setAnalysisHistory((prev) => [
          item.analysis!,
          ...prev.filter((h) => h.analysis_id !== item.analysis!.analysis_id),
        ]);
        onAnalysisComplete?.(item.analysis);
      }
      if (item?.status === "FAILED" || res.quota_exhausted) {
        setAnalysisError(item?.message || "AI relationship analysis failed.");
      }
    } catch (err) {
      setAnalysisError(
        err instanceof SsksApiError
          ? err.detail || err.message
          : err instanceof Error
            ? err.message
            : "Failed to run AI relationship analysis.",
      );
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleUseAiSuggestion = (analysis: CandidateRelationshipAnalysisItem) => {
    hasUnsavedEditsRef.current = true;
    const { evidence } = extractRelationshipEvidenceList(analysis);
    if (
      analysis.assessment_outcome === "PROPOSE_RELATIONSHIP" &&
      analysis.suggested_relationship_type
    ) {
      setRelationshipType(analysis.suggested_relationship_type);
      setAssessOutcome("");
      if (!evidenceDescription.trim() && (analysis.explanation || evidence.length > 0)) {
        setEvidenceDescription(
          [analysis.explanation, ...evidence].filter(Boolean).join(" ").slice(0, 500),
        );
      }
    } else if (
      analysis.assessment_outcome === "NO_RELATION" ||
      analysis.assessment_outcome === "INSUFFICIENT_EVIDENCE"
    ) {
      setAssessOutcome(analysis.assessment_outcome);
      if (!reviewNote.trim() && analysis.explanation) {
        setReviewNote(analysis.explanation.slice(0, 500));
      }
    }
    setSubmitError(null);
  };

  const handleAssessSubmit = async () => {
    if (isSubmitting || !isPending || !assessOutcome) return;
    setIsSubmitting(true);
    setSubmitError(null);
    try {
      const updated = await reviewCandidateRelationship(
        current.candidate_relationship_id,
        {
          action: "ASSESS",
          assessment_outcome: assessOutcome as CandidateAssessmentOutcome,
          review_note: reviewNote.trim() || undefined,
          evidence_description: evidenceDescription.trim() || undefined,
          evidence_url: evidenceUrl.trim() || undefined,
        },
        reviewerId,
      );
      setFreshDetail(updated);
      onSuccess?.(updated, "ASSESS");
      onClose();
    } catch (err) {
      setSubmitError(
        formatRelationshipReviewError(err, "Failed to record relationship assessment."),
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleApproveAndPublish = async () => {
    if (isSubmitting || !isPending) return;
    const validationErr = validateRelationshipApprovalInput({
      sourceSkillId,
      targetSkillId,
      relationshipType,
      evidenceUrl,
    });
    if (validationErr) {
      if (evidenceUrl.trim() && !isValidEvidenceUrl(evidenceUrl)) {
        setUrlError(validationErr);
      } else {
        setSubmitError({ message: validationErr, requiresRelogin: false });
      }
      return;
    }

    setIsSubmitting(true);
    setSubmitError(null);

    try {
      const updated = await reviewCandidateRelationship(
        current.candidate_relationship_id,
        {
          action: "APPROVE",
          source_skill_id: sourceSkillId,
          target_skill_id: targetSkillId,
          relationship_type: relationshipType,
          evidence_description: evidenceDescription.trim() || undefined,
          evidence_url: evidenceUrl.trim() || undefined,
          review_note: reviewNote.trim() || "Verified and approved by administrator",
        },
        reviewerId,
      );
      setFreshDetail(updated);
      onSuccess?.(updated, "APPROVE");
      onClose();
    } catch (err) {
      setSubmitError(
        formatRelationshipReviewError(
          err,
          "Failed to verify and publish candidate relationship.",
        ),
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleRequestReject = () => {
    if (isSubmitting || !isPending) return;
    const rejectErr = validateRelationshipRejectInput(reviewNote);
    if (rejectErr) {
      setSubmitError({ message: rejectErr, requiresRelogin: false });
      return;
    }
    setSubmitError(null);
    setConfirmRejectOpen(true);
  };

  const handleConfirmReject = async () => {
    if (isSubmitting || !isPending) return;
    const rejectErr = validateRelationshipRejectInput(reviewNote);
    if (rejectErr) {
      setConfirmRejectOpen(false);
      setSubmitError({ message: rejectErr, requiresRelogin: false });
      return;
    }

    setIsSubmitting(true);
    setSubmitError(null);
    try {
      const updated = await reviewCandidateRelationship(
        current.candidate_relationship_id,
        {
          action: "REJECT",
          review_note: reviewNote.trim(),
        },
        reviewerId,
      );
      setConfirmRejectOpen(false);
      setFreshDetail(updated);
      onSuccess?.(updated, "REJECT");
      onClose();
    } catch (err) {
      setConfirmRejectOpen(false);
      setSubmitError(
        formatRelationshipReviewError(err, "Failed to reject candidate relationship."),
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <>
      <div
        className="fixed inset-0 z-40 flex justify-end bg-[#141413]/45 backdrop-blur-[2px]"
        role="dialog"
        aria-modal="true"
        aria-label={`Candidate relationship review for ${current.candidate_relationship_id}`}
        onClick={(e) => {
          if (e.target === e.currentTarget && !isSubmitting && !confirmRejectOpen) {
            onClose();
          }
        }}
      >
        <div className="flex h-full w-full max-w-2xl flex-col border-l border-[#e4dfd5] bg-[#faf8f5] shadow-2xl">
          {/* Drawer Header */}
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
                {isLoadingDetail && (
                  <Loader2 className="size-3.5 animate-spin text-[#5b3df5]" aria-hidden="true" />
                )}
              </div>
              <h3 className="font-editorial text-xl font-semibold text-[#141413] break-words">
                {proposedSourceName} → {proposedTargetName}
              </h3>
              <p className="font-mono text-[11px] text-[#6b6979]">
                ID: {current.candidate_relationship_id}
              </p>
            </div>
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              aria-label="Close relationship review drawer"
              className="grid size-9 shrink-0 place-items-center rounded-full text-[#6b6979] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413] cursor-pointer disabled:opacity-45"
            >
              <X className="size-4.5" />
            </button>
          </div>

          {/* Scrollable Content */}
          <div className="flex-1 overflow-y-auto p-5 space-y-5 sm:px-6">
            {detailError && (
              <div className="flex items-center gap-2 rounded-lg border border-[#f2d29b] bg-[#fffbf0] p-3 text-xs font-medium text-[#7b5812]">
                <AlertCircle className="size-4 shrink-0" />
                <span>Could not refresh live details: {detailError}. Showing queued row data.</span>
              </div>
            )}

            {submitError && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-lg border border-[#f3c5ca] bg-[#fff5f6] p-3 text-xs text-[#8f2631]"
              >
                <AlertCircle className="mt-0.5 size-4 shrink-0" />
                <div className="flex-1 space-y-1">
                  <p>
                    <strong className="font-semibold">Review Submission Error:</strong>{" "}
                    {submitError.message}
                  </p>
                  {submitError.requiresRelogin && (
                    <Link
                      href="/login?next=/admin/candidates"
                      className="inline-block font-semibold underline"
                    >
                      Sign in again
                    </Link>
                  )}
                </div>
              </div>
            )}

            {/* Section 1: Proposed Relationship Information */}
            <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-3">
              <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                Proposed Relationship Statement
              </h4>
              <div className="flex flex-col gap-3 rounded-lg border border-[#e4dfd5] bg-[#faf8f5] p-3.5 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-[#6b6979] block">
                    Source Skill
                  </span>
                  <p className="text-sm font-semibold text-[#141413] truncate" title={proposedSourceName}>
                    {proposedSourceName}
                  </p>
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
                  <p className="text-sm font-semibold text-[#141413] truncate" title={proposedTargetName}>
                    {proposedTargetName}
                  </p>
                  <p className="font-mono text-[11px] text-[#6b6979]">{current.target_skill_id}</p>
                </div>
              </div>
              <p className="text-xs italic text-[#4a4752]">
                &ldquo;
                {getRelationshipSentence(
                  proposedSourceName,
                  current.proposed_relationship_type,
                  proposedTargetName,
                )}
                &rdquo;
              </p>
            </section>

            {/* Section 2: Supporting Evidence & Provenance */}
            <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-3">
              <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                <FileText className="size-3.5 text-[#5b3df5]" />
                Supporting Evidence &amp; Provenance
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
                  <dt className="font-medium text-[#6b6979]">Source Attribution</dt>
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

            {/* Advisory AI Relationship Analysis Panel */}
            <CandidateRelationshipAiPanel
              isPending={isPending}
              latestAnalysis={analysisHistory[0] ?? null}
              history={analysisHistory}
              isLoadingHistory={isLoadingHistory}
              isAnalyzing={isAnalyzing}
              analysisError={analysisError}
              onTriggerAnalyze={() => void handleTriggerAiAnalysis()}
              onUseSuggestion={handleUseAiSuggestion}
            />

            {/* Section 3: Review & Refinement Workbench (PENDING only) */}
            {isPending && (
              <section className="rounded-xl border border-[#dcd3fb] bg-white p-4 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#efebe3] pb-3">
                  <div>
                    <h4 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#5b3df5]">
                      <ShieldCheck className="size-3.5" aria-hidden="true" />
                      Refinement &amp; Review Decision
                    </h4>
                    <p className="mt-0.5 text-xs text-[#6b6979]">
                      Adjust direction, ontology relationship type, evidence metadata, or add a review reason before approving or rejecting.
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={handleSwapDirection}
                    disabled={isSubmitting}
                    title="Swap relationship source and target skills"
                    leftIcon={<ArrowLeftRight className="size-3.5" aria-hidden="true" />}
                  >
                    Swap Direction
                  </Button>
                </div>

                {/* Live Direction Preview */}
                <div className="rounded-xl border border-[#e4dfd5] bg-[#faf8f5] p-3.5 space-y-2.5">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_auto_1fr] sm:items-center">
                    <div className="min-w-0">
                      <span className="block text-[10px] font-semibold uppercase tracking-wider text-[#6b6979]">
                        Source Skill
                      </span>
                      <p className="truncate text-xs font-semibold text-[#141413]" title={editedSourceName}>
                        {editedSourceName}
                      </p>
                      <span className="font-mono text-[10px] text-[#6b6979]">{sourceSkillId}</span>
                    </div>

                    <span
                      className={`inline-flex shrink-0 items-center justify-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold ${getRelationshipBadgeColor(
                        relationshipType,
                      )}`}
                    >
                      <span>{formatRelationshipType(relationshipType)}</span>
                      <ArrowRight className="size-3" aria-hidden="true" />
                    </span>

                    <div className="min-w-0 sm:text-right">
                      <span className="block text-[10px] font-semibold uppercase tracking-wider text-[#6b6979]">
                        Target Skill
                      </span>
                      <p className="truncate text-xs font-semibold text-[#141413]" title={editedTargetName}>
                        {editedTargetName}
                      </p>
                      <span className="font-mono text-[10px] text-[#6b6979]">{targetSkillId}</span>
                    </div>
                  </div>

                  {isSelfReferential && (
                    <p className="text-xs font-medium text-[#b42336]">
                      Self-referential relationships are not permitted. Source and target skills must differ.
                    </p>
                  )}

                  <div className="border-t border-[#e4dfd5] pt-2 text-xs italic text-[#4a4752]">
                    &ldquo;
                    {getRelationshipSentence(editedSourceName, relationshipType, editedTargetName)}
                    &rdquo;
                  </div>
                </div>

                {/* Relationship Type Selector */}
                <div className="space-y-1.5">
                  <label
                    htmlFor="drawer-rel-type"
                    className="block text-xs font-semibold text-[#141413]"
                  >
                    Ontology Relationship Type
                  </label>
                  <select
                    id="drawer-rel-type"
                    value={relationshipType}
                    onChange={(e) => {
                      hasUnsavedEditsRef.current = true;
                      setRelationshipType(e.target.value as SkillRelationshipType);
                      setSubmitError(null);
                    }}
                    disabled={isSubmitting}
                    className="w-full rounded-lg border border-[#d8d3c8] bg-white px-3 py-2 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15 cursor-pointer"
                  >
                    {SUPPORTED_RELATIONSHIP_TYPES.map((type) => (
                      <option key={type} value={type}>
                        {formatRelationshipType(type)} ({type})
                      </option>
                    ))}
                  </select>
                  <div className="flex items-start gap-2 rounded-lg border border-[#e4dfd5] bg-[#faf8f5] p-2.5 text-xs text-[#4a4752]">
                    <Info className="mt-0.5 size-3.5 shrink-0 text-[#5b3df5]" aria-hidden="true" />
                    <span>
                      <strong className="text-[#141413]">Semantics:</strong>{" "}
                      {RELATIONSHIP_DESCRIPTIONS[relationshipType]}
                    </span>
                  </div>
                </div>

                {/* Editable Evidence Description */}
                <div className="space-y-1">
                  <label
                    htmlFor="drawer-evidence-desc"
                    className="flex items-center justify-between text-xs font-semibold text-[#141413]"
                  >
                    <span>Evidence Description</span>
                    <span className="text-[11px] font-normal text-[#6b6979]">Updated on Approve</span>
                  </label>
                  <textarea
                    id="drawer-evidence-desc"
                    value={evidenceDescription}
                    onChange={(e) => {
                      hasUnsavedEditsRef.current = true;
                      setEvidenceDescription(e.target.value);
                      setSubmitError(null);
                    }}
                    placeholder="Supporting evidence or documentation excerpt justifying this skill relationship..."
                    rows={2}
                    disabled={isSubmitting}
                    className="w-full rounded-lg border border-[#d8d3c8] bg-white p-2.5 text-xs text-[#141413] placeholder:text-[#8c8899] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
                  />
                </div>

                {/* Supporting URL */}
                <div className="space-y-1">
                  <label
                    htmlFor="drawer-evidence-url"
                    className="flex items-center justify-between text-xs font-semibold text-[#141413]"
                  >
                    <span>Reference URL (Optional)</span>
                    <span className="text-[11px] font-normal text-[#6b6979]">http:// or https://</span>
                  </label>
                  <input
                    id="drawer-evidence-url"
                    type="url"
                    value={evidenceUrl}
                    onChange={(e) => handleUrlChange(e.target.value)}
                    placeholder="https://react.dev/learn or authoritative reference URL"
                    disabled={isSubmitting}
                    className={`w-full rounded-lg border p-2.5 text-xs text-[#141413] placeholder:text-[#8c8899] focus:outline-none focus:ring-2 ${
                      urlError
                        ? "border-[#c82d3d] bg-[#fff5f6] focus:ring-[#c82d3d]/20"
                        : "border-[#d8d3c8] bg-white focus:border-[#5b3df5] focus:ring-[#5b3df5]/15"
                    }`}
                  />
                  {urlError && <p className="text-[11px] font-medium text-[#b42336]">{urlError}</p>}
                </div>

                {/* Optional Non-Positive Assessment Outcome (ASSESS) */}
                <div className="space-y-1">
                  <label
                    htmlFor="drawer-assess-outcome"
                    className="flex items-center justify-between text-xs font-semibold text-[#141413]"
                  >
                    <span>Non-Relationship Assessment (Optional)</span>
                    <span className="text-[11px] font-normal text-[#6b6979]">
                      Marks candidate ASSESSED without canonical edge
                    </span>
                  </label>
                  <select
                    id="drawer-assess-outcome"
                    value={assessOutcome}
                    onChange={(e) => {
                      hasUnsavedEditsRef.current = true;
                      setAssessOutcome(
                        e.target.value as "" | "NO_RELATION" | "INSUFFICIENT_EVIDENCE",
                      );
                      setSubmitError(null);
                    }}
                    disabled={isSubmitting}
                    className="w-full rounded-lg border border-[#d8d3c8] bg-white px-3 py-2 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
                  >
                    <option value="">None (use Approve or Reject)</option>
                    <option value="NO_RELATION">No Relation (NO_RELATION)</option>
                    <option value="INSUFFICIENT_EVIDENCE">
                      Insufficient Evidence (INSUFFICIENT_EVIDENCE)
                    </option>
                  </select>
                </div>

                {/* Review Note / Rejection Reason */}
                <div className="space-y-1">
                  <label
                    htmlFor="drawer-review-note"
                    className="flex items-center justify-between text-xs font-semibold text-[#141413]"
                  >
                    <span>Review Note / Rejection Reason</span>
                    <span className="text-[11px] font-normal text-[#6b6979]">
                      Required when rejecting
                    </span>
                  </label>
                  <textarea
                    id="drawer-review-note"
                    value={reviewNote}
                    onChange={(e) => {
                      hasUnsavedEditsRef.current = true;
                      setReviewNote(e.target.value);
                      setSubmitError(null);
                    }}
                    placeholder="Record approval audit notes, or enter a mandatory reason if rejecting this proposal..."
                    rows={2}
                    disabled={isSubmitting}
                    className="w-full rounded-lg border border-[#d8d3c8] bg-white p-2.5 text-xs text-[#141413] placeholder:text-[#8c8899] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
                  />
                </div>
              </section>
            )}

            {/* Section 4: Review & Canonical Promotion Audit (when reviewed or audit info recorded) */}
            {(!isPending ||
              current.reviewed_at ||
              current.review_note ||
              current.canonical_relationship_id) && (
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
                      {current.review_note || (
                        <span className="italic text-[#8c8899]">None recorded</span>
                      )}
                    </dd>
                  </div>
                </dl>
              </section>
            )}
          </div>

          {/* Drawer Action Footer */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#e4dfd5] bg-white px-5 py-3.5 sm:px-6">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={onClose}
              disabled={isSubmitting}
            >
              Close
            </Button>
            {isPending && (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="dangerOutline"
                  size="sm"
                  disabled={isSubmitting}
                  onClick={handleRequestReject}
                  leftIcon={<XCircle className="size-3.5" aria-hidden="true" />}
                >
                  Reject
                </Button>
                {assessOutcome && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    loading={isSubmitting}
                    disabled={isSubmitting}
                    onClick={() => void handleAssessSubmit()}
                  >
                    Record {assessOutcome === "NO_RELATION" ? "No Relation" : "Insufficient Evidence"}
                  </Button>
                )}
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  loading={isSubmitting}
                  disabled={isSubmitting || Boolean(urlError) || isSelfReferential}
                  onClick={() => void handleApproveAndPublish()}
                  leftIcon={<CheckCircle2 className="size-3.5" aria-hidden="true" />}
                >
                  Approve &amp; Publish
                </Button>
              </div>
            )}
          </div>
        </div>
      </div>

      <ConfirmationModal
        open={confirmRejectOpen}
        variant="destructive"
        title="Reject candidate relationship?"
        description={
          <div className="space-y-2">
            <p>
              This will mark{" "}
              <strong>
                {proposedSourceName} → {formatRelationshipType(current.proposed_relationship_type)}{" "}
                → {proposedTargetName}
              </strong>{" "}
              as <strong>REJECTED</strong> without publishing a canonical relationship.
            </p>
            <p className="rounded-lg border border-[#efebe3] bg-[#faf8f5] p-2 text-xs text-[#4a4752]">
              <strong>Reason:</strong> {reviewNote.trim()}
            </p>
          </div>
        }
        confirmLabel="Confirm Rejection"
        cancelLabel="Cancel"
        isLoading={isSubmitting}
        disabled={isSubmitting}
        onCancel={() => {
          if (!isSubmitting) setConfirmRejectOpen(false);
        }}
        onConfirm={handleConfirmReject}
      />
    </>
  );
}
