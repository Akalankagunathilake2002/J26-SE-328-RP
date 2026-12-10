"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Loader2 } from "lucide-react";

export type ButtonVariant =
  | "primary"
  | "secondary"
  | "subtle"
  | "ghost"
  | "danger"
  | "dangerOutline";

export type ButtonSize = "sm" | "md" | "lg";

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-[#5b3df5] text-white border border-transparent shadow-[0_8px_20px_-10px_rgba(91,61,245,0.75)] hover:bg-[#4a2fd0] focus-visible:ring-[#5b3df5]/30",
  secondary:
    "border border-[#ddd7cb] bg-white text-[#1d1b24] hover:border-[#b9b1a2] hover:bg-[#faf8f5] focus-visible:ring-[#5b3df5]/20",
  subtle:
    "border border-[#ddd2ff] bg-[#f7f5ff] text-[#4a2fd0] hover:bg-[#efe8ff] focus-visible:ring-[#5b3df5]/20",
  ghost:
    "border border-transparent bg-transparent text-[#5a5663] hover:bg-[#efebe3]/75 hover:text-[#141413] focus-visible:ring-[#5b3df5]/20",
  danger:
    "border border-transparent bg-[#c4231b] text-white shadow-[0_8px_18px_-10px_rgba(196,35,27,0.65)] hover:bg-[#a61b14] focus-visible:ring-[#c4231b]/30",
  dangerOutline:
    "border border-[#efc2c2] bg-[#fff5f5] text-[#9b1c1c] hover:bg-[#fde8e8] focus-visible:ring-[#c4231b]/25",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "min-h-8 gap-1.5 rounded-[10px] px-3 text-xs",
  md: "min-h-10 gap-2 rounded-[12px] px-4 text-sm",
  lg: "min-h-11 gap-2 rounded-[12px] px-5 text-sm",
};

/** Returns Tailwind classes for admin buttons or button-styled links. */
export function buttonClasses({
  variant = "secondary",
  size = "md",
  className = "",
}: {
  variant?: ButtonVariant;
  size?: ButtonSize;
  className?: string;
} = {}): string {
  return [
    "inline-flex items-center justify-center font-semibold whitespace-nowrap transition-colors",
    "focus-visible:outline-none focus-visible:ring-4",
    "disabled:pointer-events-none disabled:opacity-55",
    VARIANT_CLASSES[variant],
    SIZE_CLASSES[size],
    className,
  ]
    .filter(Boolean)
    .join(" ");
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
}

export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  leftIcon,
  rightIcon,
  disabled,
  type = "button",
  className = "",
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={buttonClasses({ variant, size, className })}
      {...props}
    >
      {loading ? (
        <Loader2 className="size-4 shrink-0 animate-spin" aria-hidden="true" />
      ) : (
        leftIcon && <span className="inline-flex shrink-0 items-center">{leftIcon}</span>
      )}
      <span>{children}</span>
      {!loading && rightIcon && (
        <span className="inline-flex shrink-0 items-center">{rightIcon}</span>
      )}
    </button>
  );
}
