"use client";

import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { BarChart3, Check, ChevronDown, Clock } from "lucide-react";

// Shared student-facing visual system aligned with the Skillaro home page and Jobs portal.
export const STUDENT_CARD =
  "rounded-[20px] border border-[#e4dfd5] bg-white shadow-[0_8px_24px_-16px_rgba(20,20,19,0.14)]";

export const STUDENT_SUBTLE_PANEL =
  "rounded-2xl border border-[#e4dfd5] bg-[#faf8f4]";

export const STUDENT_PRIMARY_BUTTON =
  "inline-flex items-center justify-center gap-2 rounded-full bg-[#5b3df5] px-6 py-3 text-sm font-bold text-white shadow-[0_14px_30px_-14px_rgba(91,61,245,0.9)] transition hover:-translate-y-0.5 hover:bg-[#4a2fd0] active:translate-y-0 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/30 disabled:translate-y-0 disabled:cursor-not-allowed disabled:bg-[#dcd7cc] disabled:text-[#5c5a55] disabled:shadow-none cursor-pointer";

export const STUDENT_SECONDARY_BUTTON =
  "inline-flex items-center justify-center gap-2 rounded-full border border-[#ddd7cb] bg-white px-5 py-2.5 text-sm font-bold text-[#17161d] transition-colors hover:border-[#b9b1a2] hover:bg-[#f4f2ee] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/25 disabled:cursor-not-allowed disabled:opacity-55 cursor-pointer";

export const STUDENT_SELECT =
  "w-full rounded-[14px] border border-[#ddd7cb] bg-white pl-10 pr-4 py-2.5 text-sm font-semibold text-[#141413] transition-colors focus:border-[#5b3df5] focus:outline-none focus:ring-4 focus:ring-[#5b3df5]/15 disabled:cursor-not-allowed disabled:border-[#e6e2da] disabled:bg-[#f1eee8] disabled:text-[#6b6979]";

export interface StudentSelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface StudentSelectProps {
  id: string;
  labelId?: string;
  ariaLabel?: string;
  value: string;
  options: StudentSelectOption[];
  placeholder?: string;
  disabled?: boolean;
  icon?: ReactNode;
  onChange: (value: string) => void;
  compact?: boolean;
  menuAlign?: "left" | "right";
}

/** Accessible custom dropdown aligned with Skillaro warm surfaces, keyboard navigation, and unclipped popovers. */
export function StudentSelect({
  id,
  labelId,
  ariaLabel,
  value,
  options,
  placeholder = "Select option...",
  disabled = false,
  icon,
  onChange,
  compact = false,
  menuAlign = "left",
}: StudentSelectProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const generatedId = useId();
  const listboxId = `${id || generatedId}-listbox`;

  const selectedOption = options.find((opt) => opt.value === value && value !== "");
  const isActuallyDisabled = Boolean(disabled);

  // Close menu when component becomes disabled or clicks occur outside
  useEffect(() => {
    if (isActuallyDisabled && isOpen) {
      setIsOpen(false);
    }
  }, [isActuallyDisabled, isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    function handleOutsideClick(event: MouseEvent | TouchEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("touchstart", handleOutsideClick);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("touchstart", handleOutsideClick);
    };
  }, [isOpen]);

  const findEnabledIndex = (start: number, direction: 1 | -1): number => {
    if (options.length === 0) return -1;
    let idx = start;
    for (let step = 0; step < options.length; step++) {
      if (idx < 0) idx = options.length - 1;
      if (idx >= options.length) idx = 0;
      if (!options[idx]?.disabled) return idx;
      idx += direction;
    }
    return -1;
  };

  const openMenu = () => {
    if (isActuallyDisabled) return;
    const selectedIdx = options.findIndex((opt) => opt.value === value && !opt.disabled);
    const initialIdx = selectedIdx >= 0 ? selectedIdx : findEnabledIndex(0, 1);
    setHighlightedIndex(initialIdx);
    setIsOpen(true);
  };

  const selectOption = (opt: StudentSelectOption | undefined) => {
    if (!opt || opt.disabled) return;
    onChange(opt.value);
    setIsOpen(false);
    triggerRef.current?.focus();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (isActuallyDisabled) return;

    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (!isOpen) {
        openMenu();
      } else {
        const nextIdx = findEnabledIndex(highlightedIndex + 1, 1);
        if (nextIdx >= 0) setHighlightedIndex(nextIdx);
      }
      return;
    }

    if (event.key === "ArrowUp") {
      event.preventDefault();
      if (!isOpen) {
        const selectedIdx = options.findIndex((opt) => opt.value === value && !opt.disabled);
        const start = selectedIdx >= 0 ? selectedIdx : options.length - 1;
        setHighlightedIndex(findEnabledIndex(start, -1));
        setIsOpen(true);
      } else {
        const prevIdx = findEnabledIndex(highlightedIndex - 1, -1);
        if (prevIdx >= 0) setHighlightedIndex(prevIdx);
      }
      return;
    }

    if (event.key === "Home" && isOpen) {
      event.preventDefault();
      const first = findEnabledIndex(0, 1);
      if (first >= 0) setHighlightedIndex(first);
      return;
    }

    if (event.key === "End" && isOpen) {
      event.preventDefault();
      const last = findEnabledIndex(options.length - 1, -1);
      if (last >= 0) setHighlightedIndex(last);
      return;
    }

    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      if (!isOpen) {
        openMenu();
      } else if (highlightedIndex >= 0 && options[highlightedIndex]) {
        selectOption(options[highlightedIndex]);
      } else {
        setIsOpen(false);
      }
      return;
    }

    if (event.key === "Escape" && isOpen) {
      event.preventDefault();
      setIsOpen(false);
      triggerRef.current?.focus();
      return;
    }

    if (event.key === "Tab" && isOpen) {
      setIsOpen(false);
    }
  };

  const activeDescendant =
    isOpen && highlightedIndex >= 0 && options[highlightedIndex]
      ? `${listboxId}-opt-${highlightedIndex}`
      : undefined;

  return (
    <div ref={containerRef} className="relative w-full min-w-0">
      <button
        ref={triggerRef}
        type="button"
        id={id}
        disabled={isActuallyDisabled}
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-controls={listboxId}
        aria-labelledby={labelId}
        aria-label={!labelId ? ariaLabel : undefined}
        aria-activedescendant={activeDescendant}
        title={selectedOption ? selectedOption.label : placeholder}
        onClick={() => (isOpen ? setIsOpen(false) : openMenu())}
        onKeyDown={handleKeyDown}
        className={`flex w-full min-w-0 items-center justify-between gap-2.5 rounded-[14px] border text-left transition-all ${
          compact ? "min-h-[40px] px-3.5 py-2 text-xs font-semibold" : "min-h-[46px] px-3.5 py-2.5 text-sm font-semibold"
        } ${
          isActuallyDisabled
            ? "cursor-not-allowed border-[#e6e2da] bg-[#f1eee8] text-[#7a7685]"
            : isOpen
              ? "cursor-pointer border-[#5b3df5] bg-white text-[#141413] ring-4 ring-[#5b3df5]/15"
              : "cursor-pointer border-[#ddd7cb] bg-white text-[#141413] hover:border-[#b9b1a2] hover:bg-[#fcfbf8] focus-visible:border-[#5b3df5] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/15"
        }`}
      >
        <span className="flex min-w-0 flex-1 items-center gap-2.5 overflow-hidden">
          {icon && <span className="shrink-0">{icon}</span>}
          <span
            className={`block min-w-0 flex-1 truncate whitespace-nowrap leading-normal ${
              selectedOption ? "text-[#141413]" : "font-medium text-[#6b6979]"
            }`}
          >
            {selectedOption ? selectedOption.label : placeholder}
          </span>
        </span>
        <ChevronDown
          className={`size-4 shrink-0 transition-transform duration-150 ${
            isActuallyDisabled ? "text-[#9c97a6]" : "text-[#5c5a55]"
          } ${isOpen ? "rotate-180 text-[#5b3df5]" : ""}`}
          aria-hidden="true"
        />
      </button>

      {isOpen && (
        <ul
          id={listboxId}
          role="listbox"
          aria-labelledby={labelId}
          aria-label={!labelId ? ariaLabel : undefined}
          className={`absolute top-full z-40 mt-1.5 max-h-72 w-max min-w-full max-w-[min(420px,calc(100vw-2rem))] overflow-y-auto rounded-[16px] border border-[#ddd7cb] bg-white p-1.5 shadow-[0_18px_40px_-14px_rgba(20,20,19,0.22)] ${
            menuAlign === "right" ? "right-0" : "left-0"
          }`}
        >
          {options.length === 0 ? (
            <li className="px-3 py-2 text-xs font-medium text-[#5c5a55]">No options available</li>
          ) : (
            options.map((opt, idx) => {
              const isSelected = opt.value === value && value !== "";
              const isHighlighted = idx === highlightedIndex;
              return (
                <li
                  key={`${opt.value}-${idx}`}
                  id={`${listboxId}-opt-${idx}`}
                  role="option"
                  aria-selected={isSelected}
                  aria-disabled={opt.disabled || undefined}
                  onMouseMove={() => {
                    if (!opt.disabled) setHighlightedIndex(idx);
                  }}
                  onMouseDown={(event) => {
                    event.preventDefault();
                    selectOption(opt);
                  }}
                  className={`flex items-center justify-between gap-2.5 rounded-[11px] px-3 py-2 text-sm leading-snug transition-colors ${
                    opt.disabled
                      ? "cursor-not-allowed text-[#9c97a6]"
                      : isSelected
                        ? "cursor-pointer bg-[#efe8ff] font-semibold text-[#4a2fd0]"
                        : isHighlighted
                          ? "cursor-pointer bg-[#f4f2ee] font-medium text-[#141413]"
                          : "cursor-pointer font-medium text-[#141413] hover:bg-[#f4f2ee]"
                  }`}
                >
                  <span className="break-words">{opt.label}</span>
                  {isSelected && (
                    <Check className="size-4 shrink-0 text-[#5b3df5]" aria-hidden="true" />
                  )}
                </li>
              );
            })
          )}
        </ul>
      )}
    </div>
  );
}

export const STUDENT_MODAL_OVERLAY =
  "fixed inset-0 z-50 flex items-center justify-center bg-[#141413]/55 p-3 sm:p-5 backdrop-blur-[2px]";

export const STUDENT_MODAL_CARD =
  "w-full rounded-[24px] border border-[#e4dfd5] bg-[#fcfbf8] shadow-[0_24px_60px_-20px_rgba(20,20,19,0.32)] overflow-hidden";

const badgeTones = {
  green: "bg-[#dcf5e3] text-[#14592f] border-[#b7e4c4]",
  amber: "bg-[#ffefc7] text-[#6e4500] border-[#f2d48f]",
  red: "bg-[#f7e0e0] text-[#842a2a] border-[#eabebe]",
  blue: "bg-[#e3ecff] text-[#1e3a8a] border-[#c4d6fc]",
  purple: "bg-[#efe8ff] text-[#4a2fd0] border-[#d8c7ff]",
  grey: "bg-[#ebe9e3] text-[#46433c] border-[#d8d3c8]",
  lime: "bg-[#d0ffa4] text-[#1f3a00] border-[#aee875]",
} as const;

export type StudentBadgeTone = keyof typeof badgeTones;

export function StudentBadge({
  tone,
  children,
  className = "",
}: {
  tone: StudentBadgeTone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold ${badgeTones[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function StudentAnalysisSubNav({
  activeTab,
}: {
  activeTab: "analysis" | "history";
}) {
  const linkBase =
    "inline-flex min-h-10 items-center gap-2 rounded-full border px-4 text-sm font-bold transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/30";
  const activeStyle = "border-[#17161d] bg-[#17161d] text-white";
  const inactiveStyle =
    "border-[#ddd7cb] bg-white text-[#3b3845] hover:border-[#b9b1a2] hover:text-[#141413]";

  return (
    <nav
      aria-label="Skill analysis sections"
      className="flex flex-wrap items-center gap-2"
    >
      <a
        href="/skill-analysis"
        aria-current={activeTab === "analysis" ? "page" : undefined}
        className={`${linkBase} ${activeTab === "analysis" ? activeStyle : inactiveStyle}`}
      >
        <BarChart3 className="size-4" aria-hidden="true" />
        <span>Role Analysis</span>
      </a>
      <a
        href="/skill-analysis/history"
        aria-current={activeTab === "history" ? "page" : undefined}
        className={`${linkBase} ${activeTab === "history" ? activeStyle : inactiveStyle}`}
      >
        <Clock className="size-4" aria-hidden="true" />
        <span>Analysis History</span>
      </a>
    </nav>
  );
}

function sanitizeQualificationDetails(text?: string | null): string | null {
  if (!text) return null;
  // Remove internal SLQF rank/code tokens so students see plain qualification language.
  const cleaned = text
    .replace(/\bSLQF[_\s-]*(?:level|rank)?\s*\d+\b/gi, "qualification level")
    .replace(/\bSLQF\s+rank\s*\d*\b/gi, "qualification level")
    .replace(/\bSLQF\b/gi, "qualification framework")
    .replace(/\s{2,}/g, " ")
    .trim();
  return cleaned || null;
}

export interface HumanizedOutcome {
  label: string;
  description: string;
  tone: StudentBadgeTone;
}

export function humanizeEducationOutcome(
  outcome?: string | null,
  detail?: string | null,
): HumanizedOutcome {
  const normalized = (outcome || "").trim().toUpperCase();
  const safeDetail = sanitizeQualificationDetails(detail);

  if (normalized === "MET") {
    return {
      label: "Meets requirement",
      description:
        safeDetail ||
        "Your recorded academic qualification satisfies this target's education criteria.",
      tone: "green",
    };
  }
  if (normalized === "PARTIAL_OR_IN_PROGRESS" || normalized === "IN_PROGRESS") {
    return {
      label: "In progress",
      description:
        safeDetail ||
        "Your current qualification is still in progress. It has not been assessed as completed.",
      tone: "amber",
    };
  }
  if (normalized === "PARTIAL" || normalized === "PARTIALLY_MET") {
    return {
      label: "Partially meets requirement",
      description:
        safeDetail ||
        "Your academic background partially aligns with the target qualification requirements.",
      tone: "amber",
    };
  }
  if (normalized === "NOT_MET") {
    return {
      label: "Does not meet requirement",
      description:
        safeDetail ||
        "Your recorded qualification does not currently satisfy the target education requirement.",
      tone: "red",
    };
  }
  if (normalized === "NO_REQUIREMENT" || normalized === "NOT_REQUIRED") {
    return {
      label: "No requirement specified",
      description:
        safeDetail || "This target profile does not specify a formal education requirement.",
      tone: "grey",
    };
  }
  if (
    normalized === "INSUFFICIENT_INFORMATION" ||
    normalized === "STUDENT_DATA_UNAVAILABLE" ||
    normalized === "NOT_ASSESSED" ||
    normalized === "UNSUPPORTED_EQUIVALENCE"
  ) {
    return {
      label: "Insufficient information",
      description:
        safeDetail ||
        "There is not enough verified qualification detail in your profile to complete a reliable comparison.",
      tone: "grey",
    };
  }

  return {
    label: "Insufficient information",
    description:
      safeDetail ||
      "Education comparison details were not available for this target profile.",
    tone: "grey",
  };
}

export function humanizeExperienceOutcome(
  outcome?: string | null,
  detail?: string | null,
): HumanizedOutcome {
  const normalized = (outcome || "").trim().toUpperCase();
  const safeDetail = detail?.trim() || null;

  if (normalized === "MET") {
    return {
      label: "Meets requirement",
      description:
        safeDetail ||
        "Your recorded experience aligns with the target's practical experience expectations.",
      tone: "green",
    };
  }
  if (normalized === "PARTIAL" || normalized === "PARTIALLY_RELEVANT" || normalized === "PARTIALLY_MET") {
    return {
      label: "Partially meets requirement",
      description:
        safeDetail ||
        "Your experience shows partial relevance, though duration or scope may not fully match.",
      tone: "amber",
    };
  }
  if (normalized === "UNCLEAR_RELEVANCE") {
    return {
      label: "Relevance unclear",
      description:
        safeDetail ||
        "You have recorded experience, but its direct relevance to this target could not be confirmed.",
      tone: "amber",
    };
  }
  if (normalized === "NO_RECORDED_EXPERIENCE" || normalized === "NOT_MET") {
    return {
      label: "Experience gap identified",
      description:
        safeDetail ||
        "No matching practical or professional experience was found for this requirement.",
      tone: "red",
    };
  }
  if (normalized === "NO_REQUIREMENT" || normalized === "NOT_REQUIRED") {
    return {
      label: "No requirement specified",
      description:
        safeDetail || "This target profile does not specify a formal experience requirement.",
      tone: "grey",
    };
  }

  return {
    label: "Insufficient information",
    description:
      safeDetail ||
      "There is not enough experience detail available to assess this requirement reliably.",
    tone: "grey",
  };
}

export function humanizeSkillStatus(status?: string | null): {
  label: string;
  tone: StudentBadgeTone;
} {
  const normalized = (status || "").trim().toUpperCase();
  switch (normalized) {
    case "MATCHED":
      return { label: "Matched", tone: "green" };
    case "DEFICIENT":
      return { label: "Needs depth", tone: "amber" };
    case "PARTIAL":
      return { label: "Partial match", tone: "amber" };
    case "MISSING":
      return { label: "Missing", tone: "red" };
    case "UNASSESSED":
      return { label: "Not assessed", tone: "grey" };
    default:
      return { label: "Recorded", tone: "grey" };
  }
}
