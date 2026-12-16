"use client";

import { useState } from "react";
import Link from "next/link";
import { AlertCircle, XCircle } from "lucide-react";

import { reviewCandidateEntity, type CandidateEntityItem } from "@/lib/ssksApi";
import { Button, ConfirmationModal, StatusBadge } from "@/components/admin/ui";
import {
  buildRejectPayload,
  formatSsksReviewError,
  validateRejectForm,
} from "./candidateEntityHelpers";

export interface CandidateEntityRejectFormProps {
  candidate: CandidateEntityItem;
  initialReviewNote?: string;
  onCancel: () => void;
  onSuccess: (updated: CandidateEntityItem) => void;
}

export function CandidateEntityRejectForm({
  candidate,
  initialReviewNote = "",
  onCancel,
  onSuccess,
}: CandidateEntityRejectFormProps) {
  const [reviewNote, setReviewNote] = useState(initialReviewNote);
  const [confirming, setConfirming] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    requiresRelogin?: boolean;
  } | null>(null);

  const handleReviewBeforeSubmit = () => {
    const err = validateRejectForm(reviewNote);
    if (err) {
      setErrorInfo({ title: "Rejection Reason Required", message: err });
      return;
    }
    setErrorInfo(null);
    setConfirming(true);
  };

  const handleConfirmReject = async () => {
    if (isSubmitting) return;
    const err = validateRejectForm(reviewNote);
    if (err) {
      setErrorInfo({ title: "Rejection Reason Required", message: err });
      setConfirming(false);
      return;
    }

    setIsSubmitting(true);
    setErrorInfo(null);
    try {
      const updated = await reviewCandidateEntity(
        candidate.candidate_entity_id,
        buildRejectPayload(reviewNote),
      );
      setConfirming(false);
      onSuccess(updated);
    } catch (caught) {
      const formatted = formatSsksReviewError(caught);
      setErrorInfo({
        title: formatted.title,
        message: formatted.message,
        requiresRelogin: formatted.requiresRelogin,
      });
      setConfirming(false);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-4 rounded-xl border border-[#f5c7cb] bg-[#fff8f8] p-4 shadow-xs">
      <div className="flex items-start justify-between gap-2 border-b border-[#f0dce0] pb-3">
        <div className="space-y-1">
          <StatusBadge tone="danger" label="Reject Proposal" />
          <h4 className="pt-1 font-editorial text-base font-semibold text-[#141413]">
            Reject Candidate
          </h4>
          <p className="text-xs text-[#6b6979]">
            Rejecting marks this candidate as REJECTED without creating canonical entities or aliases. The candidate and all submission provenance remain preserved in the audit log.
          </p>
        </div>
        <button
          type="button"
          onClick={onCancel}
          disabled={isSubmitting}
          className="text-xs font-medium text-[#6b6979] hover:text-[#141413] underline cursor-pointer disabled:opacity-50"
        >
          Back
        </button>
      </div>

      {errorInfo && (
        <div className="rounded-lg border border-[#f3c5ca] bg-white p-3 text-xs text-[#8f2631]">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 size-4 shrink-0" />
            <div className="space-y-1">
              <p className="font-semibold">{errorInfo.title}</p>
              <p>{errorInfo.message}</p>
              {errorInfo.requiresRelogin && (
                <Link
                  href="/login?next=/admin/candidates/entities"
                  className="inline-block font-semibold underline"
                >
                  Sign in again
                </Link>
              )}
            </div>
          </div>
        </div>
      )}

      <div>
        <label className="block text-xs font-semibold text-[#141413]">
          Rejection Reason <span className="text-[#c82d3d]">*</span>
        </label>
        <textarea
          rows={3}
          value={reviewNote}
          disabled={isSubmitting}
          onChange={(e) => {
            setReviewNote(e.target.value);
            setErrorInfo(null);
            setConfirming(false);
          }}
          placeholder="Explain why this term should not enter the canonical taxonomy (e.g. non-skill modifier, workplace trait, ambiguous noise)..."
          className="mt-1.5 w-full rounded-lg border border-[#d8d3c8] bg-white px-3 py-2 text-xs text-[#141413] placeholder:text-[#8c8899] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
        />
      </div>

      <div className="flex items-center justify-end gap-2 border-t border-[#f0dce0] pt-3">
        <Button type="button" variant="secondary" size="sm" disabled={isSubmitting} onClick={onCancel}>
          Cancel
        </Button>
        <Button
          type="button"
          variant="danger"
          size="sm"
          disabled={isSubmitting}
          onClick={handleReviewBeforeSubmit}
        >
          <XCircle className="size-3.5" aria-hidden="true" />
          Review &amp; Reject
        </Button>
      </div>

      <ConfirmationModal
        open={confirming}
        title="Confirm Candidate Rejection"
        description={`Reject "${candidate.submitted_name}" (${candidate.entity_type}) with reason: "${reviewNote.trim()}"? Submission provenance will be preserved.`}
        confirmLabel="Confirm Rejection"
        cancelLabel="Edit Reason"
        variant="destructive"
        isLoading={isSubmitting}
        disabled={isSubmitting}
        error={errorInfo?.message ?? null}
        onCancel={() => {
          if (!isSubmitting) setConfirming(false);
        }}
        onConfirm={() => void handleConfirmReject()}
      />
    </div>
  );
}
