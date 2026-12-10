"use client";

import type { ReactNode } from "react";
import { AlertCircle, RotateCcw } from "lucide-react";

import { Button } from "./Button";

export interface ErrorStateProps {
  title?: string;
  message: string;
  details?: string;
  onRetry?: () => void;
  retryLabel?: string;
  action?: ReactNode;
  variant?: "card" | "banner";
  className?: string;
}

export function ErrorState({
  title = "Unable to load data",
  message,
  details,
  onRetry,
  retryLabel = "Try again",
  action,
  variant = "card",
  className = "",
}: ErrorStateProps) {
  if (variant === "banner") {
    return (
      <div
        role="alert"
        className={`flex flex-wrap items-start justify-between gap-3 rounded-[14px] border border-[#efc2c2] bg-[#fff5f5] px-4 py-3 text-sm text-[#842a2a] ${className}`}
      >
        <div className="flex min-w-0 flex-1 items-start gap-2.5">
          <AlertCircle className="mt-0.5 size-4 shrink-0 text-[#c4231b]" aria-hidden="true" />
          <div className="min-w-0">
            <p className="font-semibold text-[#6e1b1b]">{title}</p>
            <p className="mt-0.5 text-[13px] leading-relaxed text-[#842a2a]">{message}</p>
            {details && (
              <p className="mt-1 font-mono text-xs text-[#842a2a]/80">{details}</p>
            )}
          </div>
        </div>
        {(onRetry || action) && (
          <div className="flex shrink-0 items-center gap-2">
            {onRetry && (
              <Button
                variant="dangerOutline"
                size="sm"
                onClick={onRetry}
                leftIcon={<RotateCcw className="size-3.5" aria-hidden="true" />}
              >
                {retryLabel}
              </Button>
            )}
            {action}
          </div>
        )}
      </div>
    );
  }

  return (
    <div
      role="alert"
      className={`flex flex-col items-center justify-center rounded-[18px] border border-[#efc2c2] bg-[#fff8f8] px-6 py-10 text-center shadow-[0_1px_3px_rgba(40,30,10,0.04)] ${className}`}
    >
      <div className="grid size-11 place-items-center rounded-2xl border border-[#efc2c2] bg-[#fde8e8] text-[#c4231b]">
        <AlertCircle className="size-5" aria-hidden="true" />
      </div>
      <h3 className="mt-3.5 text-base font-semibold text-[#6e1b1b]">{title}</h3>
      <p className="mt-1 max-w-lg text-sm leading-relaxed text-[#842a2a]">{message}</p>
      {details && (
        <p className="mt-2 max-w-lg rounded-lg bg-white/80 px-3 py-1.5 font-mono text-xs text-[#842a2a]">
          {details}
        </p>
      )}
      {(onRetry || action) && (
        <div className="mt-4 flex flex-wrap justify-center gap-2.5">
          {onRetry && (
            <Button
              variant="dangerOutline"
              size="sm"
              onClick={onRetry}
              leftIcon={<RotateCcw className="size-3.5" aria-hidden="true" />}
            >
              {retryLabel}
            </Button>
          )}
          {action}
        </div>
      )}
    </div>
  );
}
