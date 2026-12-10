"use client";

import type { ReactNode } from "react";

import { EmptyState } from "./EmptyState";
import { ErrorState } from "./ErrorState";
import { LoadingState } from "./LoadingState";

export interface DataTableColumn<T> {
  key: string;
  header: ReactNode;
  render: (row: T) => ReactNode;
  align?: "left" | "center" | "right";
  widthClassName?: string;
  headerClassName?: string;
  cellClassName?: string;
}

export interface DataTableProps<T> {
  columns: DataTableColumn<T>[];
  rows: T[];
  getRowKey: (row: T, index: number) => string;
  isLoading?: boolean;
  loadingMessage?: string;
  loadingRows?: number;
  error?: string | null;
  errorTitle?: string;
  onRetry?: () => void;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyAction?: ReactNode;
  toolbar?: ReactNode;
  footer?: ReactNode;
  onRowClick?: (row: T) => void;
  selectedRowKey?: string | null;
  caption?: string;
  className?: string;
}

const ALIGN_CLASSES: Record<"left" | "center" | "right", string> = {
  left: "text-left",
  center: "text-center",
  right: "text-right",
};

export function DataTable<T>({
  columns,
  rows,
  getRowKey,
  isLoading = false,
  loadingMessage = "Loading records…",
  loadingRows = 5,
  error = null,
  errorTitle = "Failed to load records",
  onRetry,
  emptyTitle = "No records found",
  emptyDescription = "Try adjusting your search or filter criteria.",
  emptyAction,
  toolbar,
  footer,
  onRowClick,
  selectedRowKey,
  caption,
  className = "",
}: DataTableProps<T>) {
  return (
    <section
      className={`overflow-hidden rounded-[18px] border border-[#e4dfd5] bg-white shadow-[0_1px_3px_rgba(40,30,10,0.04)] ${className}`}
    >
      {toolbar}

      {isLoading ? (
        <LoadingState variant="table" message={loadingMessage} rows={loadingRows} />
      ) : error ? (
        <div className="p-5">
          <ErrorState
            title={errorTitle}
            message={error}
            onRetry={onRetry}
          />
        </div>
      ) : rows.length === 0 ? (
        <div className="p-5">
          <EmptyState
            compact
            title={emptyTitle}
            description={emptyDescription}
            action={emptyAction}
            className="border-0 bg-transparent shadow-none"
          />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-sm">
            {caption && <caption className="sr-only">{caption}</caption>}
            <thead>
              <tr className="border-b border-[#efebe3] bg-[#faf8f5]">
                {columns.map((col) => (
                  <th
                    key={col.key}
                    scope="col"
                    className={`px-4 py-3 text-[11.5px] font-bold uppercase tracking-[0.07em] text-[#6b6979] whitespace-nowrap sm:px-5 ${
                      ALIGN_CLASSES[col.align ?? "left"]
                    } ${col.widthClassName ?? ""} ${col.headerClassName ?? ""}`}
                  >
                    {col.header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#efebe3]">
              {rows.map((row, idx) => {
                const rowKey = getRowKey(row, idx);
                const isSelected = selectedRowKey !== undefined && selectedRowKey === rowKey;
                return (
                  <tr
                    key={rowKey}
                    onClick={onRowClick ? () => onRowClick(row) : undefined}
                    className={`transition-colors ${
                      onRowClick ? "cursor-pointer" : ""
                    } ${
                      isSelected
                        ? "bg-[#f7f5ff]"
                        : "hover:bg-[#faf8f5]/85"
                    }`}
                  >
                    {columns.map((col) => (
                      <td
                        key={col.key}
                        className={`px-4 py-3.5 align-middle text-[#1d1b24] sm:px-5 ${
                          ALIGN_CLASSES[col.align ?? "left"]
                        } ${col.cellClassName ?? ""}`}
                      >
                        {col.render(row)}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {footer}
    </section>
  );
}
