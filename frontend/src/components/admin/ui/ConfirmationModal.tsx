"use client";

import { useEffect, useId, type ReactNode } from "react";
import { AlertTriangle, HelpCircle, X } from "lucide-react";

import { Button } from "./Button";

export interface ConfirmationModalProps {
  open: boolean;
  title: string;
  description: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: "default" | "destructive";
  isLoading?: boolean;
  disabled?: boolean;
  error?: string | null;
  onConfirm: () => void | Promise<void>;
  onCancel: () => void;
}

export function ConfirmationModal({
  open,
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  variant = "default",
  isLoading = false,
  disabled = false,
  error = null,
  onConfirm,
  onCancel,
}: ConfirmationModalProps) {
  const titleId = useId();
  const descriptionId = useId();
  const isDestructive = variant === "destructive";

  useEffect(() => {
    if (!open) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !isLoading) {
        onCancel();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, isLoading, onCancel]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#141413]/45 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      onClick={(e) => {
        if (e.target === e.currentTarget && !isLoading) {
          onCancel();
        }
      }}
    >
      <div className="w-full max-w-md overflow-hidden rounded-[20px] border border-[#e4dfd5] bg-white shadow-[0_24px_54px_-24px_rgba(20,20,19,0.45)]">
        <div className="p-6">
          <div className="flex items-start gap-3.5">
            <div
              className={`grid size-10 shrink-0 place-items-center rounded-xl border ${
                isDestructive
                  ? "border-[#efc2c2] bg-[#fde8e8] text-[#c4231b]"
                  : "border-[#ddd2ff] bg-[#f7f5ff] text-[#5b3df5]"
              }`}
            >
              {isDestructive ? (
                <AlertTriangle className="size-5" aria-hidden="true" />
              ) : (
                <HelpCircle className="size-5" aria-hidden="true" />
              )}
            </div>

            <div className="min-w-0 flex-1">
              <h2
                id={titleId}
                className="font-editorial text-xl font-semibold leading-snug text-[#141413]"
              >
                {title}
              </h2>
              <div
                id={descriptionId}
                className="mt-1.5 text-sm leading-relaxed text-[#5a5663]"
              >
                {description}
              </div>
            </div>

            <button
              type="button"
              onClick={onCancel}
              disabled={isLoading}
              aria-label="Close confirmation dialog"
              className="grid size-8 shrink-0 place-items-center rounded-full text-[#6b6979] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413] disabled:pointer-events-none disabled:opacity-45"
            >
              <X className="size-4" aria-hidden="true" />
            </button>
          </div>

          {error && (
            <div
              role="alert"
              className="mt-4 rounded-[12px] border border-[#efc2c2] bg-[#fff5f5] px-3.5 py-2.5 text-xs font-medium text-[#842a2a]"
            >
              {error}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2.5 border-t border-[#efebe3] bg-[#faf8f5] px-6 py-3.5">
          <Button
            variant="secondary"
            size="md"
            onClick={onCancel}
            disabled={isLoading}
          >
            {cancelLabel}
          </Button>
          <Button
            variant={isDestructive ? "danger" : "primary"}
            size="md"
            loading={isLoading}
            disabled={disabled || isLoading}
            onClick={() => {
              void onConfirm();
            }}
          >
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}
