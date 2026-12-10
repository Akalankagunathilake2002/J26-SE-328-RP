"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "./Button";

export const DEFAULT_ADMIN_PAGE_SIZE = 10;

export interface PaginationInput {
  page: number;
  pageSize?: number;
  totalCount?: number | null;
  itemCount?: number;
  hasNextPage?: boolean;
}

export interface PaginationMeta {
  page: number;
  pageSize: number;
  offset: number;
  totalCount: number | null;
  totalPages: number | null;
  rangeStart: number;
  rangeEnd: number;
  hasPreviousPage: boolean;
  hasNextPage: boolean;
}

/** Computes server-side pagination bounds supporting both X-Total-Count and offset-only APIs. */
export function computePaginationMeta({
  page,
  pageSize = DEFAULT_ADMIN_PAGE_SIZE,
  totalCount = null,
  itemCount,
  hasNextPage,
}: PaginationInput): PaginationMeta {
  const safePageSize = Math.max(1, Math.floor(pageSize));
  const safePage = Math.max(1, Math.floor(page));
  const offset = (safePage - 1) * safePageSize;
  const hasKnownTotal = typeof totalCount === "number" && Number.isFinite(totalCount) && totalCount >= 0;

  if (hasKnownTotal) {
    const safeTotal = Math.floor(totalCount);
    const totalPages = Math.max(1, Math.ceil(safeTotal / safePageSize));
    const boundedPage = Math.min(safePage, totalPages);
    const boundedOffset = (boundedPage - 1) * safePageSize;
    const effectiveCount =
      itemCount !== undefined ? Math.max(0, itemCount) : Math.max(0, Math.min(safePageSize, safeTotal - boundedOffset));
    const rangeStart = safeTotal === 0 || effectiveCount === 0 ? 0 : boundedOffset + 1;
    const rangeEnd = safeTotal === 0 || effectiveCount === 0 ? 0 : boundedOffset + effectiveCount;

    return {
      page: boundedPage,
      pageSize: safePageSize,
      offset: boundedOffset,
      totalCount: safeTotal,
      totalPages,
      rangeStart,
      rangeEnd,
      hasPreviousPage: boundedPage > 1,
      hasNextPage: boundedPage < totalPages,
    };
  }

  const effectiveCount = Math.max(0, itemCount ?? 0);
  const rangeStart = effectiveCount === 0 ? 0 : offset + 1;
  const rangeEnd = effectiveCount === 0 ? 0 : offset + effectiveCount;
  const derivedNext =
    hasNextPage !== undefined ? hasNextPage : effectiveCount >= safePageSize;

  return {
    page: safePage,
    pageSize: safePageSize,
    offset,
    totalCount: null,
    totalPages: null,
    rangeStart,
    rangeEnd,
    hasPreviousPage: safePage > 1,
    hasNextPage: derivedNext,
  };
}

export interface PaginationProps extends PaginationInput {
  onPageChange: (nextPage: number) => void;
  onPageSizeChange?: (nextPageSize: number) => void;
  pageSizeOptions?: number[];
  isLoading?: boolean;
  itemLabel?: string;
  className?: string;
}

export function Pagination({
  page,
  pageSize = DEFAULT_ADMIN_PAGE_SIZE,
  totalCount = null,
  itemCount,
  hasNextPage,
  onPageChange,
  onPageSizeChange,
  pageSizeOptions = [10, 25, 50],
  isLoading = false,
  itemLabel = "records",
  className = "",
}: PaginationProps) {
  const meta = computePaginationMeta({ page, pageSize, totalCount, itemCount, hasNextPage });

  const summaryText =
    meta.totalCount !== null
      ? meta.totalCount === 0
        ? `0 ${itemLabel}`
        : `Showing ${meta.rangeStart}–${meta.rangeEnd} of ${meta.totalCount} ${itemLabel}`
      : meta.rangeStart === 0
        ? `0 ${itemLabel} on page ${meta.page}`
        : `Showing ${meta.rangeStart}–${meta.rangeEnd} ${itemLabel}`;

  return (
    <nav
      aria-label="Pagination"
      className={`flex flex-wrap items-center justify-between gap-3 border-t border-[#efebe3] bg-[#faf8f5] px-4 py-3 text-xs sm:px-5 sm:text-sm ${className}`}
    >
      <div className="flex flex-wrap items-center gap-3 text-[#5a5663]">
        <span className="font-medium">{summaryText}</span>
        {onPageSizeChange && (
          <label className="inline-flex items-center gap-1.5 text-xs font-medium text-[#5a5663]">
            <span>Rows:</span>
            <select
              aria-label="Rows per page"
              value={meta.pageSize}
              disabled={isLoading}
              onChange={(e) => onPageSizeChange(Number(e.target.value))}
              className="min-h-8 rounded-[8px] border border-[#ddd7cb] bg-white px-2 text-xs font-semibold text-[#1d1b24] outline-none focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 disabled:opacity-55"
            >
              {pageSizeOptions.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      <div className="flex items-center gap-2">
        <span className="px-1 text-xs font-medium text-[#5a5663]">
          {meta.totalPages !== null ? `Page ${meta.page} of ${meta.totalPages}` : `Page ${meta.page}`}
        </span>
        <Button
          variant="secondary"
          size="sm"
          disabled={!meta.hasPreviousPage || isLoading}
          onClick={() => onPageChange(meta.page - 1)}
          leftIcon={<ChevronLeft className="size-3.5" aria-hidden="true" />}
        >
          Previous
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={!meta.hasNextPage || isLoading}
          onClick={() => onPageChange(meta.page + 1)}
          rightIcon={<ChevronRight className="size-3.5" aria-hidden="true" />}
        >
          Next
        </Button>
      </div>
    </nav>
  );
}
