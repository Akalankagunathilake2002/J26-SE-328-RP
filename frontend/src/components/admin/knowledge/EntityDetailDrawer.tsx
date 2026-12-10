"use client";

import { useEffect, useId, type ReactNode } from "react";
import { Archive, Pencil, X } from "lucide-react";

import { Button, StatusBadge } from "@/components/admin/ui";

export interface EntityDetailDrawerProps {
  open: boolean;
  entityBadge: string;
  canonicalId: string;
  title: string;
  status: string;
  isEditing: boolean;
  isBusy?: boolean;
  canRetire?: boolean;
  onToggleEdit: () => void;
  onRequestRetire: () => void;
  onClose: () => void;
  feedback?: { type: "success" | "error"; message: string } | null;
  children: ReactNode;
}

export function EntityDetailDrawer({
  open,
  entityBadge,
  canonicalId,
  title,
  status,
  isEditing,
  isBusy = false,
  canRetire = true,
  onToggleEdit,
  onRequestRetire,
  onClose,
  feedback = null,
  children,
}: EntityDetailDrawerProps) {
  const titleId = useId();
  const isRetired = status.toUpperCase() === "RETIRED";

  useEffect(() => {
    if (!open) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !isBusy) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, isBusy, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#141413]/45 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onClick={(e) => {
        if (e.target === e.currentTarget && !isBusy) {
          onClose();
        }
      }}
    >
      <div className="flex h-full w-full max-w-2xl flex-col border-l border-[#e4dfd5] bg-[#faf8f5] shadow-2xl">
        {/* Drawer header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#e4dfd5] bg-white px-5 py-4 sm:px-6">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge tone="violet" label={entityBadge} />
              <span className="rounded-md border border-[#ddd7cb] bg-[#faf8f5] px-2 py-0.5 font-mono text-xs font-semibold text-[#4a4752]">
                {canonicalId}
              </span>
              <StatusBadge status={status} dot />
            </div>

            <h2
              id={titleId}
              className="font-editorial text-2xl font-semibold leading-snug text-[#141413] break-words"
            >
              {title}
            </h2>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={isBusy}
            aria-label="Close detail drawer"
            className="grid size-9 shrink-0 place-items-center rounded-full text-[#6b6979] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413] disabled:pointer-events-none disabled:opacity-45"
          >
            <X className="size-4.5" aria-hidden="true" />
          </button>
        </div>

        {/* Action bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#efebe3] bg-[#faf8f5] px-5 py-3 sm:px-6">
          <span className="text-xs font-medium text-[#5a5663]">
            {isEditing
              ? "Editing permitted metadata fields (canonical ID is immutable)"
              : "Inspect metadata, provenance, and associations"}
          </span>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant={isEditing ? "subtle" : "secondary"}
              size="sm"
              disabled={isBusy}
              onClick={onToggleEdit}
              leftIcon={<Pencil className="size-3.5" aria-hidden="true" />}
            >
              {isEditing ? "View Details" : "Edit"}
            </Button>

            {canRetire && (
              <Button
                variant="dangerOutline"
                size="sm"
                disabled={isBusy || isRetired}
                title={isRetired ? "Already retired" : "Safely retire this canonical entity"}
                onClick={onRequestRetire}
                leftIcon={<Archive className="size-3.5" aria-hidden="true" />}
              >
                {isRetired ? "Retired" : "Retire"}
              </Button>
            )}
          </div>
        </div>

        {/* Scrollable body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5 sm:px-6">
          {feedback && (
            <div
              role={feedback.type === "error" ? "alert" : "status"}
              className={`rounded-[14px] border px-4 py-3 text-sm font-medium ${
                feedback.type === "success"
                  ? "border-[#bfe8cb] bg-[#dcf5e3]/70 text-[#14592f]"
                  : "border-[#efc2c2] bg-[#fff5f5] text-[#842a2a]"
              }`}
            >
              {feedback.message}
            </div>
          )}

          {children}
        </div>
      </div>
    </div>
  );
}
