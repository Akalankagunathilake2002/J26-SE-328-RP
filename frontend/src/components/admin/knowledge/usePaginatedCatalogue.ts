"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { PaginatedListResult } from "@/lib/ssksApi";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import { extractSsksErrorMessage } from "./knowledgeHelpers";

export interface UsePaginatedCatalogueOptions<TItem, TFilters> {
  initialPage?: PaginatedListResult<TItem>;
  initialError?: string | null;
  initialFilters: TFilters;
  pageSize?: number;
  fetcher: (params: {
    limit: number;
    offset: number;
    search?: string;
    filters: TFilters;
  }) => Promise<PaginatedListResult<TItem>>;
  errorFallback: string;
}

export function usePaginatedCatalogue<TItem, TFilters>({
  initialPage,
  initialError = null,
  initialFilters,
  pageSize: defaultPageSize = DEFAULT_ADMIN_PAGE_SIZE,
  fetcher,
  errorFallback,
}: UsePaginatedCatalogueOptions<TItem, TFilters>) {
  const [items, setItems] = useState<TItem[]>(initialPage?.items ?? []);
  const [totalCount, setTotalCount] = useState<number | null>(initialPage?.totalCount ?? null);
  const [hasNextPage, setHasNextPage] = useState<boolean>(initialPage?.hasNextPage ?? false);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(defaultPageSize);
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [filters, setFilters] = useState<TFilters>(initialFilters);
  const [isLoading, setIsLoading] = useState<boolean>(!initialPage && !initialError);
  const [error, setError] = useState<string | null>(initialError);
  const [refreshTick, setRefreshTick] = useState(0);

  const requestSeqRef = useRef(0);
  const skipInitialFetchRef = useRef<boolean>(Boolean(initialPage) && !initialError);
  const fetcherRef = useRef(fetcher);

  useEffect(() => {
    fetcherRef.current = fetcher;
  }, [fetcher]);

  // Debounce free-text search while resetting pagination back to page 1.
  useEffect(() => {
    const timer = setTimeout(() => {
      const next = searchInput.trim();
      setDebouncedSearch((prev) => {
        if (prev !== next) {
          setPage(1);
        }
        return next;
      });
    }, 250);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const filtersKey = JSON.stringify(filters);

  useEffect(() => {
    if (skipInitialFetchRef.current) {
      skipInitialFetchRef.current = false;
      return;
    }

    let active = true;
    const seq = ++requestSeqRef.current;

    const run = async () => {
      await Promise.resolve();
      if (!active || seq !== requestSeqRef.current) return;
      setIsLoading(true);
      setError(null);
      try {
        const result = await fetcherRef.current({
          limit: pageSize,
          offset: (page - 1) * pageSize,
          search: debouncedSearch || undefined,
          filters: JSON.parse(filtersKey) as TFilters,
        });
        if (!active || seq !== requestSeqRef.current) return;
        setItems(result.items);
        setTotalCount(result.totalCount);
        setHasNextPage(result.hasNextPage);
      } catch (err) {
        if (!active || seq !== requestSeqRef.current) return;
        setItems([]);
        setTotalCount(null);
        setHasNextPage(false);
        setError(extractSsksErrorMessage(err, errorFallback));
      } finally {
        if (active && seq === requestSeqRef.current) {
          setIsLoading(false);
        }
      }
    };

    void run();
    return () => {
      active = false;
    };
  }, [page, pageSize, debouncedSearch, filtersKey, refreshTick, errorFallback]);

  const updateFilter = useCallback(<K extends keyof TFilters>(key: K, value: TFilters[K]) => {
    setFilters((prev) => ({ ...prev, [key]: value }));
    setPage(1);
  }, []);

  const resetAllFilters = useCallback(() => {
    setSearchInput("");
    setDebouncedSearch("");
    setFilters(initialFilters);
    setPage(1);
  }, [initialFilters]);

  const handlePageSizeChange = useCallback((nextSize: number) => {
    setPageSize(nextSize);
    setPage(1);
  }, []);

  const refresh = useCallback(() => {
    skipInitialFetchRef.current = false;
    setRefreshTick((t) => t + 1);
  }, []);

  const updateItemInPlace = useCallback(
    (predicate: (item: TItem) => boolean, updated: TItem) => {
      setItems((prev) => prev.map((item) => (predicate(item) ? updated : item)));
    },
    [],
  );

  return {
    items,
    totalCount,
    hasNextPage,
    page,
    pageSize,
    searchInput,
    debouncedSearch,
    filters,
    isLoading,
    error,
    setPage,
    setSearchInput,
    updateFilter,
    resetAllFilters,
    handlePageSizeChange,
    refresh,
    updateItemInPlace,
  };
}
