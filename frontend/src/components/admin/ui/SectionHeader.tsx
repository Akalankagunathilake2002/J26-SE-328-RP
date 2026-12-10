import type { ReactNode } from "react";

export interface SectionHeaderProps {
  title: ReactNode;
  description?: ReactNode;
  count?: number | string;
  actions?: ReactNode;
  className?: string;
}

export function SectionHeader({
  title,
  description,
  count,
  actions,
  className = "",
}: SectionHeaderProps) {
  return (
    <div className={`flex flex-wrap items-start justify-between gap-3 ${className}`}>
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2.5">
          <h2 className="font-editorial text-xl font-semibold leading-snug tracking-[-0.01em] text-[#141413]">
            {title}
          </h2>
          {count !== undefined && (
            <span className="inline-flex items-center rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-0.5 text-xs font-semibold text-[#5a5663]">
              {count}
            </span>
          )}
        </div>
        {description && (
          <p className="text-sm leading-relaxed text-[#5a5663]">{description}</p>
        )}
      </div>

      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
