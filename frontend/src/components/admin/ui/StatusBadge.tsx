import type { ReactNode } from "react";

export type StatusTone = "neutral" | "violet" | "success" | "warning" | "danger" | "blue";

const TONE_CLASSES: Record<StatusTone, string> = {
  neutral: "border-[#ddd7cb] bg-[#ebe9e3] text-[#46433c]",
  violet: "border-[#ddd2ff] bg-[#efe8ff] text-[#3d24b8]",
  success: "border-[#bfe8cb] bg-[#dcf5e3] text-[#14592f]",
  warning: "border-[#f4dc9c] bg-[#ffefc7] text-[#6e4500]",
  danger: "border-[#efc2c2] bg-[#f7e0e0] text-[#842a2a]",
  blue: "border-[#c7d8ff] bg-[#e3ecff] text-[#1e3a8a]",
};

const DOT_CLASSES: Record<StatusTone, string> = {
  neutral: "bg-[#7a766d]",
  violet: "bg-[#5b3df5]",
  success: "bg-[#198754]",
  warning: "bg-[#b7791f]",
  danger: "bg-[#c4231b]",
  blue: "bg-[#1d4ed8]",
};

/** Maps common Skillaro lifecycle, review, and analysis status strings to semantic badge tones. */
export function resolveStatusTone(status?: string | null): StatusTone {
  const normalized = (status ?? "").trim().toUpperCase();
  switch (normalized) {
    case "ACTIVE":
    case "PUBLISHED":
    case "APPROVED":
    case "VERIFIED":
    case "COMPLETED":
    case "MATCHED":
    case "SATISFIED":
    case "MET":
      return "success";
    case "PENDING":
    case "PROCESSING":
    case "DRAFT":
    case "UNVERIFIED":
    case "PARTIAL":
    case "PARTIALLY_COVERED":
    case "SUGGESTED":
      return "warning";
    case "REJECTED":
    case "FAILED":
    case "ERROR":
    case "CONFLICT":
    case "MISSING":
    case "DEFICIENT":
      return "danger";
    case "NEW_CANONICAL":
    case "MAPPED_EXISTING":
    case "EXACT":
    case "EQUIVALENT":
    case "SKILL":
      return "violet";
    case "ROLE":
    case "RELATIONSHIP":
    case "VACANCY":
    case "SERVICE":
      return "blue";
    default:
      return "neutral";
  }
}

export interface StatusBadgeProps {
  label?: ReactNode;
  children?: ReactNode;
  tone?: StatusTone;
  status?: string | null;
  size?: "sm" | "md";
  dot?: boolean;
  icon?: ReactNode;
  className?: string;
}

export function StatusBadge({
  label,
  children,
  tone,
  status,
  size = "sm",
  dot = false,
  icon,
  className = "",
}: StatusBadgeProps) {
  const resolvedTone = tone ?? resolveStatusTone(status);
  const sizeClass = size === "md" ? "px-3 py-1 text-xs" : "px-2.5 py-0.5 text-[11.5px]";
  const content = children ?? label ?? status ?? "Unknown";

  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border font-semibold leading-tight ${TONE_CLASSES[resolvedTone]} ${sizeClass} ${className}`}
    >
      {dot && (
        <span aria-hidden="true" className={`size-1.5 rounded-full ${DOT_CLASSES[resolvedTone]}`} />
      )}
      {icon && <span className="inline-flex shrink-0 items-center">{icon}</span>}
      <span>{content}</span>
    </span>
  );
}
