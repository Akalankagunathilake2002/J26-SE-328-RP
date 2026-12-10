import { Loader2 } from "lucide-react";

export interface LoadingStateProps {
  variant?: "card" | "table" | "inline";
  message?: string;
  rows?: number;
  className?: string;
}

export function LoadingState({
  variant = "card",
  message = "Loading data…",
  rows = 5,
  className = "",
}: LoadingStateProps) {
  if (variant === "inline") {
    return (
      <div
        role="status"
        aria-live="polite"
        className={`inline-flex items-center gap-2 text-sm font-medium text-[#5a5663] ${className}`}
      >
        <Loader2 className="size-4 animate-spin text-[#5b3df5]" aria-hidden="true" />
        <span>{message}</span>
      </div>
    );
  }

  if (variant === "table") {
    return (
      <div
        role="status"
        aria-live="polite"
        className={`divide-y divide-[#efebe3] bg-white ${className}`}
      >
        <div className="flex items-center justify-between bg-[#faf8f5] px-5 py-3">
          <span className="inline-flex items-center gap-2 text-xs font-semibold text-[#5a5663]">
            <Loader2 className="size-3.5 animate-spin text-[#5b3df5]" aria-hidden="true" />
            {message}
          </span>
        </div>
        {Array.from({ length: rows }).map((_, idx) => (
          <div key={idx} className="flex items-center gap-4 px-5 py-3.5">
            <div className="h-4 w-24 animate-pulse rounded-md bg-[#efebe3]" />
            <div className="h-4 flex-1 animate-pulse rounded-md bg-[#f4f2ee]" />
            <div className="hidden h-4 w-28 animate-pulse rounded-md bg-[#efebe3] sm:block" />
            <div className="h-6 w-20 animate-pulse rounded-full bg-[#f4f2ee]" />
          </div>
        ))}
      </div>
    );
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className={`flex flex-col items-center justify-center rounded-[18px] border border-[#e4dfd5] bg-white px-6 py-12 text-center shadow-[0_1px_3px_rgba(40,30,10,0.04)] ${className}`}
    >
      <div className="grid size-11 place-items-center rounded-2xl bg-[#f7f5ff] text-[#5b3df5]">
        <Loader2 className="size-5 animate-spin" aria-hidden="true" />
      </div>
      <p className="mt-3 text-sm font-semibold text-[#1d1b24]">{message}</p>
    </div>
  );
}
