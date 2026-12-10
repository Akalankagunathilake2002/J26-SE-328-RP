// Server-safe pagination constants and pure calculation utilities.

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
