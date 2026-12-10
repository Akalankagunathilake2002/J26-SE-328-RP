"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeftRight,
  ArrowRight,
  CheckCircle2,
  Info,
  Loader2,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";

import {
  SsksApiError,
  reviewCandidateRelationship,
  type CandidateRelationshipItem,
  type SkillRelationshipType,
} from "@/lib/ssksApi";
import { Button, StatusBadge, type StatusTone } from "@/components/admin/ui";

export interface CandidateRefineModalProps {
  isOpen: boolean;
  candidate: CandidateRelationshipItem | null;
  initialMode?: "REFINE_AND_VERIFY" | "REJECT";
  skillsMap: Map<string, string>;
  reviewerId?: string;
  onClose: () => void;
  onSuccess: (updated: CandidateRelationshipItem, action: "APPROVE" | "REJECT") => void;
}

export const SUPPORTED_RELATIONSHIP_TYPES: SkillRelationshipType[] = [
  "EQUIVALENT_TO",
  "BROADER_THAN",
  "NARROWER_THAN",
  "PART_OF",
  "PREREQUISITE_OF",
  "RELATED_TO",
];

// Semantic descriptions for SSKS relationship types
export const RELATIONSHIP_DESCRIPTIONS: Record<SkillRelationshipType, string> = {
  EQUIVALENT_TO:
    "Source and target skills are exact synonyms, alternative brandings, or functionally identical.",
  BROADER_THAN:
    "Source skill is a broader, superset domain or generalization of the target skill.",
  NARROWER_THAN:
    "Source skill is a specialized sub-discipline or narrow specialization of the target skill.",
  PART_OF:
    "Source skill is an integral library, module, or technology component forming the target (e.g., React → PART_OF → MERN Stack).",
  PREREQUISITE_OF:
    "Source skill is foundational knowledge or an essential prerequisite before mastering the target skill.",
  RELATED_TO:
    "Skills share technical ecosystem or complementary usage without strict hierarchical dependency.",
};

// Generates readable English sentence preview for directional verification
export function getRelationshipSentence(
  sourceName: string,
  relType: SkillRelationshipType,
  targetName: string,
): string {
  switch (relType) {
    case "EQUIVALENT_TO":
      return `"${sourceName}" is functionally equivalent to or synonymous with "${targetName}".`;
    case "BROADER_THAN":
      return `"${sourceName}" is a broader concept that encompasses "${targetName}".`;
    case "NARROWER_THAN":
      return `"${sourceName}" is a specialized subfield or narrower concept within "${targetName}".`;
    case "PART_OF":
      return `"${sourceName}" is an integral component or constituent part of "${targetName}".`;
    case "PREREQUISITE_OF":
      return `"${sourceName}" is foundational knowledge required before learning "${targetName}".`;
    case "RELATED_TO":
      return `"${sourceName}" shares complementary domain context with "${targetName}".`;
    default:
      return `"${sourceName}" → ${relType} → "${targetName}"`;
  }
}

export function resolveRelationshipTypeTone(type: string): StatusTone {
  switch (type) {
    case "EQUIVALENT_TO":
      return "blue";
    case "BROADER_THAN":
    case "NARROWER_THAN":
      return "success";
    case "PREREQUISITE_OF":
      return "warning";
    case "PART_OF":
      return "violet";
    default:
      return "neutral";
  }
}

// Restrained SaaS badge surface classes keyed by relationship type
export function getRelationshipBadgeColor(type: string): string {
  switch (type) {
    case "EQUIVALENT_TO":
      return "bg-[#f0f7fc] text-[#1d5e88] border-[#c8e0f0]";
    case "BROADER_THAN":
    case "NARROWER_THAN":
      return "bg-[#eff9f4] text-[#1f6246] border-[#c5e2d3]";
    case "PREREQUISITE_OF":
      return "bg-[#fff8ec] text-[#8d5b10] border-[#f0dbaf]";
    case "PART_OF":
      return "bg-[#f4f1ff] text-[#4527d4] border-[#dcd3fb]";
    default:
      return "bg-[#f4f2ee] text-[#4a4752] border-[#dcd6ca]";
  }
}

// Human-readable labels for SSKS relationship types
export function formatRelationshipType(type: string): string {
  const map: Record<string, string> = {
    EQUIVALENT_TO: "Equivalent To",
    BROADER_THAN: "Broader Than",
    NARROWER_THAN: "Narrower Than",
    PART_OF: "Part Of",
    PREREQUISITE_OF: "Prerequisite Of",
    RELATED_TO: "Related To",
  };
  return map[type] || type.replace(/_/g, " ");
}

export function isValidEvidenceUrl(url: string): boolean {
  if (!url || !url.trim()) return true;
  try {
    const parsed = new URL(url.trim());
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export function formatRelationshipReviewError(
  err: unknown,
  fallback: string,
): {
  message: string;
  requiresRelogin: boolean;
} {
  if (err instanceof SsksApiError) {
    if (err.status === 401) {
      return {
        message: "Authentication required (HTTP 401). Your session may have expired.",
        requiresRelogin: true,
      };
    }
    if (err.status === 403) {
      return {
        message:
          err.detail ||
          "Permission denied (HTTP 403). Verify that your signed-in account has reviewer permissions.",
        requiresRelogin: false,
      };
    }
    if (err.status === 409) {
      return {
        message: err.detail || "Conflict (HTTP 409): This relationship has already been reviewed or exists.",
        requiresRelogin: false,
      };
    }
    return {
      message: err.detail || err.message || fallback,
      requiresRelogin: false,
    };
  }
  return {
    message: err instanceof Error ? err.message : fallback,
    requiresRelogin: false,
  };
}

export function validateRelationshipApprovalInput(input: {
  sourceSkillId: string;
  targetSkillId: string;
  relationshipType: SkillRelationshipType;
  evidenceUrl: string;
}): string | null {
  if (!input.sourceSkillId || !input.targetSkillId) {
    return "Both source and target canonical skills are required.";
  }
  if (input.sourceSkillId === input.targetSkillId) {
    return "Source skill and target skill must be different canonical skills.";
  }
  if (!SUPPORTED_RELATIONSHIP_TYPES.includes(input.relationshipType)) {
    return "Select a supported canonical ontology relationship type.";
  }
  if (input.evidenceUrl.trim() && !isValidEvidenceUrl(input.evidenceUrl)) {
    return "URL must start with http:// or https:// and be a valid web address.";
  }
  return null;
}

export function validateRelationshipRejectInput(reviewNote: string): string | null {
  if (!reviewNote.trim()) {
    return "A rejection reason is required before rejecting this candidate relationship.";
  }
  return null;
}

export function CandidateRefineModal({
  isOpen,
  candidate,
  initialMode = "REFINE_AND_VERIFY",
  skillsMap,
  reviewerId = "admin-reviewer",
  onClose,
  onSuccess,
}: CandidateRefineModalProps) {
  if (!isOpen || !candidate) {
    return null;
  }

  return (
    <CandidateRefineModalContent
      key={`${candidate.candidate_relationship_id}:${initialMode}`}
      candidate={candidate}
      initialMode={initialMode}
      skillsMap={skillsMap}
      reviewerId={reviewerId}
      onClose={onClose}
      onSuccess={onSuccess}
    />
  );
}

interface CandidateRefineModalContentProps {
  candidate: CandidateRelationshipItem;
  initialMode: "REFINE_AND_VERIFY" | "REJECT";
  skillsMap: Map<string, string>;
  reviewerId: string;
  onClose: () => void;
  onSuccess: (updated: CandidateRelationshipItem, action: "APPROVE" | "REJECT") => void;
}

function CandidateRefineModalContent({
  candidate,
  initialMode,
  skillsMap,
  reviewerId,
  onClose,
  onSuccess,
}: CandidateRefineModalContentProps) {
  const [currentMode, setCurrentMode] = useState<"REFINE_AND_VERIFY" | "REJECT">(initialMode);
  const [sourceSkillId, setSourceSkillId] = useState(candidate.source_skill_id);
  const [targetSkillId, setTargetSkillId] = useState(candidate.target_skill_id);
  const [relationshipType, setRelationshipType] = useState<SkillRelationshipType>(
    candidate.proposed_relationship_type,
  );
  const [evidenceDescription, setEvidenceDescription] = useState(
    candidate.evidence_description || "",
  );
  const [evidenceUrl, setEvidenceUrl] = useState(candidate.evidence_url || "");
  const [reviewNote, setReviewNote] = useState(
    candidate.review_note ||
      (initialMode === "REFINE_AND_VERIFY"
        ? "Verified and approved by administrator"
        : "Rejected during taxonomy candidate review"),
  );
  const [urlError, setUrlError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<{
    message: string;
    requiresRelogin: boolean;
  } | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !isSubmitting) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isSubmitting, onClose]);

  const isSelfReferential =
    Boolean(sourceSkillId) && Boolean(targetSkillId) && sourceSkillId === targetSkillId;

  const handleSwapDirection = () => {
    const temp = sourceSkillId;
    setSourceSkillId(targetSkillId);
    setTargetSkillId(temp);
    setSubmitError(null);
  };

  const handleUrlChange = (value: string) => {
    setEvidenceUrl(value);
    const clean = value.trim();
    if (clean && !isValidEvidenceUrl(clean)) {
      setUrlError("URL must start with http:// or https:// and be a valid web address.");
    } else {
      setUrlError(null);
    }
    setSubmitError(null);
  };

  const handleSubmitApproval = async () => {
    if (isSubmitting) return;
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
        candidate.candidate_relationship_id,
        {
          action: "APPROVE",
          source_skill_id: sourceSkillId,
          target_skill_id: targetSkillId,
          relationship_type: relationshipType,
          evidence_description: evidenceDescription.trim() || undefined,
          evidence_url: evidenceUrl.trim() || undefined,
          review_note: reviewNote.trim() || undefined,
        },
        reviewerId,
      );

      onSuccess(updated, "APPROVE");
      onClose();
    } catch (err: unknown) {
      setSubmitError(
        formatRelationshipReviewError(err, "Failed to verify and publish candidate relationship."),
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmitRejection = async () => {
    if (isSubmitting) return;
    const rejectErr = validateRelationshipRejectInput(reviewNote);
    if (rejectErr) {
      setSubmitError({ message: rejectErr, requiresRelogin: false });
      return;
    }
    setIsSubmitting(true);
    setSubmitError(null);

    try {
      const updated = await reviewCandidateRelationship(
        candidate.candidate_relationship_id,
        {
          action: "REJECT",
          review_note: reviewNote.trim() || undefined,
        },
        reviewerId,
      );

      onSuccess(updated, "REJECT");
      onClose();
    } catch (err: unknown) {
      setSubmitError(
        formatRelationshipReviewError(err, "Failed to reject candidate relationship."),
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#141413]/45 p-4 backdrop-blur-[2px] overflow-y-auto"
      role="dialog"
      aria-modal="true"
      onClick={(e) => {
        if (e.target === e.currentTarget && !isSubmitting) {
          onClose();
        }
      }}
    >
      {currentMode === "REFINE_AND_VERIFY" ? (
        <div className="w-full max-w-2xl rounded-2xl border border-[#e4dfd5] bg-white p-6 my-8 max-h-[90vh] flex flex-col shadow-xl">
          {/* Modal Header */}
          <div className="flex items-start justify-between gap-4 border-b border-[#e4dfd5] pb-4">
            <div className="flex items-start gap-3">
              <div className="grid size-9 shrink-0 place-items-center rounded-xl border border-[#dcd3fb] bg-[#f4f1ff] text-[#5b3df5]">
                <ShieldCheck className="size-4.5" />
              </div>
              <div>
                <h2 className="font-editorial text-lg font-semibold text-[#141413]">
                  Refine &amp; Verify Workbench
                </h2>
                <p className="text-xs text-[#6b6979]">
                  Verify candidate relationship, adjust direction and ontology type, record evidence, and publish.
                </p>
              </div>
            </div>

            <div className="flex items-start gap-2">
              <div className="flex flex-col items-end gap-1">
                <span className="rounded-md border border-[#e4dfd5] bg-[#faf8f5] px-2 py-0.5 font-mono text-[11px] font-medium text-[#4a4752]">
                  {candidate.candidate_relationship_id}
                </span>
                {candidate.confidence_score !== null && (
                  <StatusBadge
                    tone="neutral"
                    label={`Confidence: ${Math.round(candidate.confidence_score * 100)}%`}
                  />
                )}
              </div>
              <button
                type="button"
                onClick={onClose}
                disabled={isSubmitting}
                aria-label="Close modal"
                className="grid size-8 place-items-center rounded-full text-[#6b6979] hover:bg-[#f4f2ee] hover:text-[#141413] cursor-pointer disabled:opacity-45"
              >
                <X className="size-4" />
              </button>
            </div>
          </div>

          {/* Scrollable Form Body */}
          <div className="flex-1 overflow-y-auto py-4 space-y-5 pr-1">
            {submitError && (
              <div className="rounded-lg border border-[#f3c5ca] bg-[#fff5f6] p-3 text-xs text-[#8f2631] flex items-start gap-2">
                <AlertCircle className="size-4 shrink-0 mt-0.5" />
                <div className="flex-1 space-y-1">
                  <p>
                    <strong className="font-semibold">Submission Error:</strong>{" "}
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

            {/* 1. Skill Hierarchy & Direction Control */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                  Skill Relationship Direction
                </label>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={handleSwapDirection}
                  disabled={isSubmitting}
                  title="Swap relationship source and target"
                >
                  <ArrowLeftRight className="size-3.5" aria-hidden="true" />
                  <span>Swap direction</span>
                </Button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                <div className="rounded-xl border border-[#e4dfd5] bg-[#faf8f5] p-3">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-[#6b6979] block">
                    Source Skill (Subject)
                  </span>
                  <span className="text-sm font-semibold text-[#141413] block truncate mt-0.5">
                    {skillsMap.get(sourceSkillId) || `Unknown (${sourceSkillId})`}
                  </span>
                  <span className="font-mono text-[11px] text-[#6b6979] block mt-0.5">
                    {sourceSkillId}
                  </span>
                </div>

                <div className="rounded-xl border border-[#e4dfd5] bg-[#faf8f5] p-3">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-[#6b6979] block">
                    Target Skill (Object)
                  </span>
                  <span className="text-sm font-semibold text-[#141413] block truncate mt-0.5">
                    {skillsMap.get(targetSkillId) || `Unknown (${targetSkillId})`}
                  </span>
                  <span className="font-mono text-[11px] text-[#6b6979] block mt-0.5">
                    {targetSkillId}
                  </span>
                </div>
              </div>
              {isSelfReferential && (
                <p className="text-xs font-medium text-[#b42336]">
                  Self-referential relationships are not permitted. Select distinct source and target skills.
                </p>
              )}
            </div>

            {/* 2. Relationship Type Selector */}
            <div className="space-y-1.5">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979] block">
                Ontology Relationship Type
              </label>
              <select
                value={relationshipType}
                onChange={(e) => {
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
                <Info className="size-3.5 text-[#5b3df5] shrink-0 mt-0.5" />
                <span>
                  <strong className="text-[#141413]">Semantics:</strong>{" "}
                  {RELATIONSHIP_DESCRIPTIONS[relationshipType]}
                </span>
              </div>
            </div>

            {/* 3. Live Directional Preview */}
            <div className="space-y-1.5">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979] block">
                Live Verification Preview
              </label>
              <div className="rounded-xl border border-[#e4dfd5] bg-[#faf8f5] p-3.5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <span className="text-xs font-semibold text-[#141413] block truncate">
                      {skillsMap.get(sourceSkillId) || sourceSkillId}
                    </span>
                    <span className="font-mono text-[10px] text-[#6b6979]">{sourceSkillId}</span>
                  </div>

                  <span
                    className={`shrink-0 inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold ${getRelationshipBadgeColor(
                      relationshipType,
                    )}`}
                  >
                    <span>{formatRelationshipType(relationshipType)}</span>
                    <ArrowRight className="size-3" />
                  </span>

                  <div className="min-w-0 text-right">
                    <span className="text-xs font-semibold text-[#141413] block truncate">
                      {skillsMap.get(targetSkillId) || targetSkillId}
                    </span>
                    <span className="font-mono text-[10px] text-[#6b6979]">{targetSkillId}</span>
                  </div>
                </div>

                <div className="border-t border-[#e4dfd5] pt-2 text-xs text-[#4a4752] italic">
                  &ldquo;
                  {getRelationshipSentence(
                    skillsMap.get(sourceSkillId) || sourceSkillId,
                    relationshipType,
                    skillsMap.get(targetSkillId) || targetSkillId,
                  )}
                  &rdquo;
                </div>
              </div>
            </div>

            {/* 4. Evidence Description */}
            <div className="space-y-1">
              <label className="text-xs font-semibold text-[#141413] flex items-center justify-between">
                <span>Evidence Description / Justification</span>
                <span className="text-[11px] font-normal text-[#6b6979]">Authoritative Proof</span>
              </label>
              <textarea
                value={evidenceDescription}
                onChange={(e) => {
                  setEvidenceDescription(e.target.value);
                  setSubmitError(null);
                }}
                placeholder="e.g. Reviewed against authoritative documentation describing the components of the MERN stack."
                rows={2}
                disabled={isSubmitting}
                className="w-full rounded-lg border border-[#d8d3c8] bg-white p-2.5 text-xs text-[#141413] placeholder:text-[#8c8899] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
              />
            </div>

            {/* 5. Evidence URL */}
            <div className="space-y-1">
              <label className="text-xs font-semibold text-[#141413] flex items-center justify-between">
                <span>Supporting Documentation URL (Optional)</span>
                <span className="text-[11px] font-normal text-[#6b6979]">http:// or https://</span>
              </label>
              <input
                type="url"
                value={evidenceUrl}
                onChange={(e) => handleUrlChange(e.target.value)}
                placeholder="https://react.dev/learn or official documentation reference"
                disabled={isSubmitting}
                className={`w-full rounded-lg border p-2.5 text-xs text-[#141413] placeholder:text-[#8c8899] focus:outline-none focus:ring-2 ${
                  urlError
                    ? "border-[#c82d3d] bg-[#fff5f6] focus:ring-[#c82d3d]/20"
                    : "border-[#d8d3c8] bg-white focus:border-[#5b3df5] focus:ring-[#5b3df5]/15"
                }`}
              />
              {urlError && (
                <p className="text-[11px] font-medium text-[#b42336] mt-0.5">{urlError}</p>
              )}
            </div>

            {/* 6. Administrative Review Note */}
            <div className="space-y-1">
              <label className="text-xs font-semibold text-[#141413] flex items-center justify-between">
                <span>Administrative Audit Note</span>
                <span className="text-[11px] font-normal text-[#6b6979]">Review Log</span>
              </label>
              <textarea
                value={reviewNote}
                onChange={(e) => {
                  setReviewNote(e.target.value);
                  setSubmitError(null);
                }}
                placeholder="e.g. Relationship type and direction verified during admin workbench review."
                rows={2}
                disabled={isSubmitting}
                className="w-full rounded-lg border border-[#d8d3c8] bg-white p-2.5 text-xs text-[#141413] placeholder:text-[#8c8899] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
              />
            </div>
          </div>

          {/* Modal Actions Footer */}
          <div className="border-t border-[#e4dfd5] pt-4 flex flex-col sm:flex-row items-center justify-between gap-3">
            <Button
              type="button"
              variant="danger"
              size="sm"
              onClick={() => setCurrentMode("REJECT")}
              disabled={isSubmitting}
              className="w-full sm:w-auto"
            >
              Reject Candidate Instead
            </Button>

            <div className="flex items-center gap-2 w-full sm:w-auto justify-end">
              <Button type="button" variant="secondary" size="sm" onClick={onClose} disabled={isSubmitting}>
                Cancel
              </Button>
              <Button
                type="button"
                variant="primary"
                size="sm"
                onClick={handleSubmitApproval}
                disabled={isSubmitting || Boolean(urlError) || isSelfReferential}
              >
                {isSubmitting ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <CheckCircle2 className="size-3.5" />
                )}
                Approve &amp; Publish
              </Button>
            </div>
          </div>
        </div>
      ) : (
        /* MODE 2: REJECT CONFIRMATION MODAL */
        <div className="w-full max-w-md rounded-2xl border border-[#e4dfd5] bg-white p-6 shadow-xl">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="grid size-9 shrink-0 place-items-center rounded-xl border border-[#f3c5ca] bg-[#fff5f6] text-[#b42336]">
                <XCircle className="size-4.5" />
              </div>
              <div>
                <h3 className="font-editorial text-lg font-semibold text-[#141413]">
                  Reject Candidate Relationship
                </h3>
                <span className="font-mono text-[11px] text-[#6b6979]">
                  {candidate.candidate_relationship_id}
                </span>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              aria-label="Close modal"
              className="grid size-8 place-items-center rounded-full text-[#6b6979] hover:bg-[#f4f2ee] hover:text-[#141413] cursor-pointer disabled:opacity-45"
            >
              <X className="size-4" />
            </button>
          </div>

          {submitError && (
            <div className="mt-3 rounded-lg border border-[#f3c5ca] bg-[#fff5f6] p-2.5 text-xs text-[#8f2631] space-y-1">
              <p>{submitError.message}</p>
              {submitError.requiresRelogin && (
                <Link
                  href="/login?next=/admin/candidates"
                  className="inline-block font-semibold underline"
                >
                  Sign in again
                </Link>
              )}
            </div>
          )}

          {/* Candidate relationship preview */}
          <div className="mt-4 p-3 rounded-xl border border-[#e4dfd5] bg-[#faf8f5] flex items-center justify-between gap-2">
            <div className="min-w-0">
              <span className="text-xs font-semibold text-[#141413] block truncate">
                {skillsMap.get(candidate.source_skill_id) || candidate.source_skill_id}
              </span>
              <span className="font-mono text-[10px] text-[#6b6979]">
                {candidate.source_skill_id}
              </span>
            </div>
            <span
              className={`shrink-0 inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-semibold ${getRelationshipBadgeColor(
                candidate.proposed_relationship_type,
              )}`}
            >
              {formatRelationshipType(candidate.proposed_relationship_type)}
              <ArrowRight className="size-3" />
            </span>
            <div className="min-w-0 text-right">
              <span className="text-xs font-semibold text-[#141413] block truncate">
                {skillsMap.get(candidate.target_skill_id) || candidate.target_skill_id}
              </span>
              <span className="font-mono text-[10px] text-[#6b6979]">
                {candidate.target_skill_id}
              </span>
            </div>
          </div>

          <p className="mt-3 text-xs text-[#6b6979]">
            Rejecting will mark this candidate as rejected and discard it from canonical ontology inclusion. No canonical relationship will be published.
          </p>

          <div className="mt-4">
            <label className="block text-xs font-semibold text-[#141413]">
              Rejection Audit Note
            </label>
            <textarea
              value={reviewNote}
              onChange={(e) => {
                setReviewNote(e.target.value);
                setSubmitError(null);
              }}
              placeholder="Reason for rejecting this candidate relationship..."
              rows={3}
              disabled={isSubmitting}
              className="mt-1.5 w-full rounded-lg border border-[#d8d3c8] bg-white p-2.5 text-xs text-[#141413] placeholder:text-[#8c8899] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
            />
          </div>

          <div className="mt-5 flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => setCurrentMode("REFINE_AND_VERIFY")}
              disabled={isSubmitting}
              className="text-xs font-medium text-[#6b6979] underline hover:text-[#141413] cursor-pointer disabled:opacity-45"
            >
              Back to Refine
            </button>

            <div className="flex items-center gap-2">
              <Button type="button" variant="secondary" size="sm" onClick={onClose} disabled={isSubmitting}>
                Cancel
              </Button>
              <Button
                type="button"
                variant="danger"
                size="sm"
                onClick={handleSubmitRejection}
                disabled={isSubmitting}
              >
                {isSubmitting ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <XCircle className="size-3.5" />
                )}
                Confirm Rejection
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
