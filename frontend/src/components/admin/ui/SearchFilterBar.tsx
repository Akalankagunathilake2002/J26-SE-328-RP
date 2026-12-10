"use client";

import type { ReactNode } from "react";
import { RotateCcw, Search, X } from "lucide-react";

import { Button } from "./Button";

export interface SearchInputProps {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  ariaLabel?: string;
  disabled?: boolean;
  className?: string;
}

export function SearchInput({
  value,
  onChange,
  placeholder = "Search…",
  ariaLabel = "Search",
  disabled = false,
  className = "",
}: SearchInputProps) {
  return (
    <div className={`relative min-w-0 flex-1 ${className}`}>
      <Search
        className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-[#8a877f]"
        aria-hidden="true"
      />
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={ariaLabel}
        disabled={disabled}
        className="min-h-10 w-full rounded-[12px] border border-[#ddd7cb] bg-white py-2 pl-9 pr-9 text-sm text-[#1d1b24] placeholder:text-[#8a877f] outline-none transition-colors focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 disabled:cursor-not-allowed disabled:bg-[#faf8f5] disabled:opacity-60"
      />
      {value && !disabled && (
        <button
          type="button"
          onClick={() => onChange("")}
          aria-label="Clear search"
          className="absolute right-2.5 top-1/2 grid size-6 -translate-y-1/2 place-items-center rounded-full text-[#6b6979] hover:bg-[#f4f2ee] hover:text-[#141413]"
        >
          <X className="size-3.5" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

export interface SelectFilterOption {
  value: string;
  label: string;
}

export interface SelectFilterProps {
  value: string;
  onChange: (value: string) => void;
  options: SelectFilterOption[];
  ariaLabel: string;
  disabled?: boolean;
  className?: string;
}

export function SelectFilter({
  value,
  onChange,
  options,
  ariaLabel,
  disabled = false,
  className = "",
}: SelectFilterProps) {
  return (
    <select
      aria-label={ariaLabel}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value)}
      className={`min-h-10 rounded-[12px] border border-[#ddd7cb] bg-white px-3 text-sm font-medium text-[#1d1b24] outline-none transition-colors focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 disabled:cursor-not-allowed disabled:bg-[#faf8f5] disabled:opacity-60 ${className}`}
    >
      {options.map((opt) => (
        <option key={opt.value} value={opt.value}>
          {opt.label}
        </option>
      ))}
    </select>
  );
}

export interface FilterBarProps {
  searchValue?: string;
  onSearchChange?: (value: string) => void;
  searchPlaceholder?: string;
  searchAriaLabel?: string;
  hasActiveFilters?: boolean;
  onReset?: () => void;
  resetLabel?: string;
  disabled?: boolean;
  children?: ReactNode;
  className?: string;
}

export function FilterBar({
  searchValue,
  onSearchChange,
  searchPlaceholder = "Search…",
  searchAriaLabel = "Search records",
  hasActiveFilters = false,
  onReset,
  resetLabel = "Reset",
  disabled = false,
  children,
  className = "",
}: FilterBarProps) {
  return (
    <div
      className={`flex flex-col gap-2.5 border-b border-[#efebe3] bg-[#faf8f5]/80 px-4 py-3.5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:px-5 ${className}`}
    >
      <div className="flex min-w-0 flex-1 flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center">
        {onSearchChange !== undefined && (
          <SearchInput
            value={searchValue ?? ""}
            onChange={onSearchChange}
            placeholder={searchPlaceholder}
            ariaLabel={searchAriaLabel}
            disabled={disabled}
            className="sm:max-w-sm"
          />
        )}
        {children}
      </div>

      {hasActiveFilters && onReset && (
        <Button
          variant="ghost"
          size="sm"
          onClick={onReset}
          disabled={disabled}
          leftIcon={<RotateCcw className="size-3.5" aria-hidden="true" />}
        >
          {resetLabel}
        </Button>
      )}
    </div>
  );
}
