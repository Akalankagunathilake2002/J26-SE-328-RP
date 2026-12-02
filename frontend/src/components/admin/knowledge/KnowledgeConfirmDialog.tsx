"use client";

import { AlertTriangle, Loader2, X } from "lucide-react";

interface KnowledgeConfirmDialogProps {
  isOpen: boolean;
  title: string;
  entitySummary: string;
  description: string;
  warningNote?: string | null;
  confirmLabel: string;
  tone?: "danger" | "warning";
  isProcessing?: boolean;
  error?: string | null;
  onCancel: () => void;
  onConfirm: () => void;
}

export function KnowledgeConfirmDialog({
  isOpen,
  title,
  entitySummary,
  description,
  warningNote,
  confirmLabel,
  tone = "warning",
  isProcessing = false,
  error = null,
  onCancel,
  onConfirm,
}: KnowledgeConfirmDialogProps) {
  if (!isOpen) return null;

  const confirmClass =
    tone === "danger"
      ? "bg-[#ffbaba] hover:bg-[#ff9e9e] text-ink"
      : "bg-[#FFE66D] hover:bg-[#ffd633] text-ink";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
    >
      <div className="w-full max-w-md rounded-2xl border-2 border-ink bg-[#FAF8F5] p-5 shadow-[6px_6px_0px_#0d0d0d]">
        <div className="flex items-start justify-between gap-2 border-b-2 border-ink/15 pb-3">
          <div className="flex items-center gap-2">
            <AlertTriangle className="size-5 shrink-0 text-amber-700" />
            <h3 id="confirm-dialog-title" className="text-base font-black text-ink">
              {title}
            </h3>
          </div>
          <button
            type="button"
            disabled={isProcessing}
            onClick={onCancel}
            className="rounded-lg p-1 text-muted hover:bg-black/5 hover:text-ink cursor-pointer"
            aria-label="Close confirmation dialog"
          >
            <X className="size-4" />
          </button>
        </div>

        <div className="mt-4 space-y-3 text-xs">
          <div className="rounded-lg border-2 border-ink bg-white px-3 py-2 font-bold text-ink">
            {entitySummary}
          </div>
          <p className="font-medium leading-relaxed text-ink/90">{description}</p>

          {warningNote && (
            <div className="rounded-lg border-2 border-ink bg-[#FEF3C7] p-3 font-medium text-ink">
              {warningNote}
            </div>
          )}

          {error && (
            <div className="rounded-lg border-2 border-ink bg-[#ffbaba] p-3 font-bold text-ink">
              {error}
            </div>
          )}
        </div>

        <div className="mt-5 flex items-center justify-end gap-2 border-t-2 border-ink/15 pt-3">
          <button
            type="button"
            disabled={isProcessing}
            onClick={onCancel}
            className="rounded-lg border-2 border-ink bg-white px-3.5 py-2 text-xs font-bold text-ink hover:bg-[#fff9f2] cursor-pointer disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={isProcessing}
            onClick={onConfirm}
            className={`inline-flex items-center gap-1.5 rounded-lg border-2 border-ink px-4 py-2 text-xs font-black shadow-[2px_2px_0px_#0d0d0d] cursor-pointer disabled:opacity-50 ${confirmClass}`}
          >
            {isProcessing && <Loader2 className="size-3.5 animate-spin" />}
            <span>{confirmLabel}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
