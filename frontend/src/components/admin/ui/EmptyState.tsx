import type { ReactNode } from "react";
import { Inbox } from "lucide-react";

export interface EmptyStateProps {
  title: string;
  description?: ReactNode;
  icon?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
  className?: string;
}

export function EmptyState({
  title,
  description,
  icon,
  action,
  compact = false,
  className = "",
}: EmptyStateProps) {
  return (
    <div
      className={`flex flex-col items-center justify-center rounded-[18px] border border-[#e4dfd5] bg-white px-6 text-center shadow-[0_1px_3px_rgba(40,30,10,0.04)] ${
        compact ? "py-8" : "py-12"
      } ${className}`}
    >
      <div className="grid size-11 place-items-center rounded-2xl border border-[#e4dfd5] bg-[#faf8f5] text-[#5b3df5]">
        {icon ?? <Inbox className="size-5" aria-hidden="true" />}
      </div>
      <h3 className="mt-3.5 text-base font-semibold text-[#1d1b24]">{title}</h3>
      {description && (
        <p className="mt-1 max-w-md text-sm leading-relaxed text-[#5a5663]">{description}</p>
      )}
      {action && <div className="mt-4 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}
