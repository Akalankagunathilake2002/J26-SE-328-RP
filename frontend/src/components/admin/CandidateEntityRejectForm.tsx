"use client";

import { useState } from "react";
import Link from "next/link";
import { AlertCircle, Loader2, XCircle } from "lucide-react";

import { reviewCandidateEntity, type CandidateEntityItem } from "@/lib/ssksApi";
import {
  buildRejectPayload,
  formatSsksReviewError,
  validateRejectForm,
} from "./candidateEntityHelpers";

export interface CandidateEntityRejectFormProps {
  candidate: CandidateEntityItem;
  onCancel: () => void;
  onSuccess: (updated: CandidateEntityItem) => void;
}

export function CandidateEntityRejectForm({
  candidate,
  onCancel,
  onSuccess,
}: CandidateEntityRejectFormProps) {
  const [reviewNote, setReviewNote] = useState("");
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
    <div className="space-y-4 rounded-xl border-2 border-ink bg-[#fff5f5] p-4 hard-shadow-sm">
      <div className="flex items-start justify-between gap-2 border-b border-ink/15 pb-3">
        <div>
          <span className="inline-flex items-center gap-1 rounded-md border border-ink bg-[#ffbaba] px-2 py-0.5 text-[10px] font-black uppercase text-ink">
            <XCircle className="size-3" />
            Reject Proposal
          </span>
          <h4 className="mt-1.5 text-sm font-black text-ink">Reject Candidate</h4>
          <p className="text-xs text-muted">
            Rejecting marks this candidate as REJECTED without creating canonical entities or aliases. The candidate and all submission provenance remain preserved in the audit log.
          </p>
        </div>
        <button
          type="button"
          onClick={onCancel}
          disabled={isSubmitting}
          className="text-xs font-bold text-muted underline hover:text-ink cursor-pointer"
        >
          Back
        </button>
      </div>

      {errorInfo && (
        <div className="rounded-lg border-2 border-ink bg-[#ffbaba] p-3 text-xs text-ink">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 size-4 shrink-0" />
            <div className="space-y-1">
              <p className="font-black">{errorInfo.title}</p>
              <p className="font-medium">{errorInfo.message}</p>
              {errorInfo.requiresRelogin && (
                <Link
                  href="/login?next=/admin/candidates/entities"
                  className="inline-block font-black underline"
                >
                  Sign in again
                </Link>
              )}
            </div>
          </div>
        </div>
      )}

      <div>
        <label className="block text-xs font-black text-ink">
          Rejection Reason <span className="text-red-600">*</span>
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
          className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs text-ink focus:outline-none"
        />
      </div>

      {confirming ? (
        <div className="rounded-xl border-2 border-ink bg-[#ffefdc] p-3.5 space-y-2 text-xs">
          <p className="font-black text-ink uppercase tracking-wide text-[11px]">
            Confirm Candidate Rejection
          </p>
          <p className="text-ink">
            <strong>Candidate:</strong> {candidate.submitted_name} ({candidate.entity_type})
          </p>
          <p className="text-ink">
            <strong>Reason:</strong> {reviewNote.trim()}
          </p>
          <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => setConfirming(false)}
              className="rounded-lg border-2 border-ink bg-white px-3 py-1.5 text-xs font-bold text-ink cursor-pointer"
            >
              Edit Reason
            </button>
            <button
              type="button"
              disabled={isSubmitting}
              onClick={handleConfirmReject}
              className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#ffbaba] px-4 py-1.5 text-xs font-black text-ink hover:bg-[#fa9c9c] disabled:opacity-50 cursor-pointer"
            >
              {isSubmitting ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <XCircle className="size-3.5" />
              )}
              Confirm Rejection
            </button>
          </div>
        </div>
      ) : (
        <div className="flex items-center justify-end gap-2 border-t border-ink/15 pt-3">
          <button
            type="button"
            disabled={isSubmitting}
            onClick={onCancel}
            className="rounded-lg border-2 border-ink bg-white px-3.5 py-2 text-xs font-bold text-ink cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={isSubmitting}
            onClick={handleReviewBeforeSubmit}
            className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#ffbaba] px-4 py-2 text-xs font-black text-ink hover:bg-[#fa9c9c] disabled:opacity-50 cursor-pointer"
          >
            <XCircle className="size-3.5" />
            Review &amp; Reject
          </button>
        </div>
      )}
    </div>
  );
}
