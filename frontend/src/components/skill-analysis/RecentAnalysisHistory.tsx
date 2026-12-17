"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Briefcase,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  Loader2,
  RefreshCw,
  Search,
} from "lucide-react";

import { CareerReadinessResultModal } from "./CareerReadinessResultModal";
import {
  fetchDetailedAnalysisResult,
  formatAnalysisDate,
  formatCareerLevel,
  type DetailedAnalysisResult,
} from "./types";
import {
  STUDENT_PRIMARY_BUTTON,
  STUDENT_SECONDARY_BUTTON,
  StudentBadge,
  StudentSelect,
} from "@/components/student/ui";
import {
  extractHistoryReadinessPercentage,
  readinessApi,
  type AnalysisHistoryItem,
} from "@/lib/readinessApi";
import { downloadCareerReadinessReport } from "@/lib/reportGenerator";

const PAGE_SIZE = 10;

interface RecentAnalysisHistoryProps {
  userId?: string;
  items?: AnalysisHistoryItem[];
  total?: number;
  loading?: boolean;
  error?: string | null;
  studentName?: string;
  onRefresh?: () => void;
  onViewDetails?: (analysisId: string) => void;
}

export function RecentAnalysisHistory({
  userId,
  items: propItems,
  total: propTotal,
  loading: propLoading,
  error: propError,
  studentName,
  onRefresh,
  onViewDetails,
}: RecentAnalysisHistoryProps = {}) {
  const [internalItems, setInternalItems] = useState<AnalysisHistoryItem[]>([]);
  const [internalTotal, setInternalTotal] = useState(0);
  const [internalLoading, setInternalLoading] = useState(false);
  const [internalError, setInternalError] = useState<string | null>(null);
  const [pageIndex, setPageIndex] = useState(0);

  const [searchQuery, setSearchQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState<"ALL" | "ROLE" | "VACANCY">("ALL");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "COMPLETED" | "FAILED" | "PENDING">("ALL");

  const [selectedResult, setSelectedResult] = useState<DetailedAnalysisResult | null>(null);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [loadingRowId, setLoadingRowId] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  const isControlled = propItems !== undefined;
  const items = isControlled ? propItems : internalItems;
  const totalCount = isControlled ? (propTotal ?? propItems.length) : internalTotal;
  const loading = isControlled ? Boolean(propLoading) : internalLoading;
  const error = isControlled ? propError : internalError;

  const fetchStandaloneHistory = useCallback(
    async (page: number, status: string) => {
      if (!userId || isControlled) return;
      setInternalLoading(true);
      setInternalError(null);
      try {
        const res = await readinessApi.listStudentAnalyses({
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
          status: status === "ALL" ? undefined : status,
        });
        setInternalItems(res.items || []);
        setInternalTotal(res.total ?? (res.items || []).length);
      } catch (err) {
        setInternalError(
          err instanceof Error ? err.message : "Failed to load analysis history.",
        );
      } finally {
        setInternalLoading(false);
      }
    },
    [userId, isControlled],
  );

  useEffect(() => {
    if (isControlled || !userId) return;
    fetchStandaloneHistory(pageIndex, statusFilter);
  }, [userId, isControlled, pageIndex, statusFilter, fetchStandaloneHistory]);

  const handleRefresh = () => {
    if (onRefresh) {
      onRefresh();
    } else {
      fetchStandaloneHistory(pageIndex, statusFilter);
    }
  };

  const filteredItems = useMemo(() => {
    const needle = searchQuery.trim().toLowerCase();
    return items.filter((item) => {
      if (typeFilter !== "ALL" && (item.profile_type || "ROLE") !== typeFilter) {
        return false;
      }
      if (statusFilter !== "ALL" && item.status !== statusFilter) {
        return false;
      }
      if (!needle) return true;
      const roleName = (item.role_name || item.roleName || "").toLowerCase();
      const level = formatCareerLevel(item.career_level).toLowerCase();
      return roleName.includes(needle) || level.includes(needle);
    });
  }, [items, searchQuery, typeFilter, statusFilter]);

  const handleView = async (item: AnalysisHistoryItem) => {
    const analysisId = item.analysis_id || item.analysisId;
    if (!analysisId) return;

    if (onViewDetails) {
      onViewDetails(analysisId);
      return;
    }

    setLoadingRowId(analysisId);
    try {
      const result = await fetchDetailedAnalysisResult(analysisId, {
        useStudentProxy: true,
      });
      setSelectedResult(result);
      setIsModalOpen(true);
    } catch (err) {
      setDownloadError(
        err instanceof Error ? err.message : "Failed to load analysis details.",
      );
    } finally {
      setLoadingRowId(null);
    }
  };

  const handleDownloadReport = async (analysisId: string, roleName?: string) => {
    if (downloadingId) return;
    setDownloadingId(analysisId);
    setDownloadError(null);
    try {
      await downloadCareerReadinessReport(analysisId, roleName, studentName);
    } catch (err) {
      setDownloadError(
        err instanceof Error ? err.message : "Failed to download PDF report. Please try again.",
      );
    } finally {
      setDownloadingId(null);
    }
  };

  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));

  return (
    <>
      <section className="rounded-[24px] border border-[#e6e2da] bg-white shadow-[0_24px_52px_-32px_rgba(40,30,10,0.45)]">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-t-[23px] border-b border-[#e6e2da] bg-[#f8f6f2] px-5 py-4 sm:px-7">
          <div className="flex items-center gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#17161d] text-[#d0ffa4]">
              <Clock className="size-4.5" aria-hidden="true" />
            </span>
            <div>
              <h2 className="font-editorial text-[21px] font-semibold leading-[1.15] tracking-[-0.01em] text-[#141413]">
                Saved Analysis History
              </h2>
              <p className="mt-0.5 text-xs text-[#5c5a55] sm:text-sm">
                Reopen immutable snapshots or download readiness PDF reports
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleRefresh}
            disabled={loading}
            className={`${STUDENT_SECONDARY_BUTTON} px-4 py-2 text-xs`}
            title="Refresh history records"
          >
            <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            <span>Refresh</span>
          </button>
        </div>

        {/* Search & Filter Controls */}
        <div className="flex flex-col gap-3 border-b border-[#e6e2da] bg-white px-5 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-7">
          <div className="relative min-w-0 flex-1 sm:max-w-md">
            <Search
              className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-[#5c5a55]"
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by role, vacancy, or level..."
              aria-label="Search analysis history"
              className="min-h-[40px] w-full rounded-[14px] border border-[#ddd7cb] bg-[#faf8f4] py-2 pl-10 pr-3.5 text-sm font-medium text-[#141413] placeholder:text-[#8b867d] focus:border-[#5b3df5] focus:bg-white focus:outline-none focus:ring-4 focus:ring-[#5b3df5]/15"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="w-[172px]">
              <StudentSelect
                id="history-type-filter"
                ariaLabel="Filter by analysis type"
                value={typeFilter}
                compact
                onChange={(val) => setTypeFilter(val as "ALL" | "ROLE" | "VACANCY")}
                options={[
                  { value: "ALL", label: "All types" },
                  { value: "ROLE", label: "Role analyses" },
                  { value: "VACANCY", label: "Vacancy analyses" },
                ]}
              />
            </div>

            <div className="w-[164px]">
              <StudentSelect
                id="history-status-filter"
                ariaLabel="Filter by analysis status"
                value={statusFilter}
                compact
                menuAlign="right"
                onChange={(val) => {
                  setPageIndex(0);
                  setStatusFilter(val as "ALL" | "COMPLETED" | "FAILED" | "PENDING");
                }}
                options={[
                  { value: "ALL", label: "All statuses" },
                  { value: "COMPLETED", label: "Completed" },
                  { value: "FAILED", label: "Failed" },
                  { value: "PENDING", label: "Pending" },
                ]}
              />
            </div>
          </div>
        </div>

        {error && (
          <div className="flex items-center justify-between gap-3 border-b border-[#eabebe] bg-[#fdf2f2] px-5 py-3 text-xs font-medium text-[#842a2a] sm:text-sm">
            <div className="flex items-center gap-2">
              <AlertCircle className="size-4 shrink-0 text-[#c62828]" aria-hidden="true" />
              <span>{error}</span>
            </div>
            <button
              type="button"
              onClick={handleRefresh}
              className="shrink-0 cursor-pointer text-xs font-semibold underline"
            >
              Retry
            </button>
          </div>
        )}

        {downloadError && (
          <div className="flex items-center justify-between gap-3 border-b border-[#eabebe] bg-[#fdf2f2] px-5 py-3 text-xs font-medium text-[#842a2a] sm:text-sm">
            <div className="flex items-center gap-2">
              <AlertCircle className="size-4 shrink-0 text-[#c62828]" aria-hidden="true" />
              <span>{downloadError}</span>
            </div>
            <button
              type="button"
              onClick={() => setDownloadError(null)}
              className="shrink-0 cursor-pointer text-xs font-semibold underline"
            >
              Dismiss
            </button>
          </div>
        )}

        <div>
          <table className="w-full border-collapse text-left">
            <thead className="hidden md:table-header-group">
              <tr className="border-b border-[#e6e2da] bg-[#faf8f4] text-[11px] font-bold uppercase tracking-[0.06em] text-[#5c5a55]">
                <th scope="col" className="px-5 py-3.5 text-left sm:pl-7">
                  Target Role / Vacancy
                </th>
                <th scope="col" className="w-[23%] px-4 py-3.5 text-center">
                  Readiness / Status
                </th>
                <th scope="col" className="w-[16%] px-4 py-3.5 text-center">
                  Date
                </th>
                <th scope="col" className="w-[22%] px-5 py-3.5 text-right sm:pr-7">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="block divide-y divide-[#efebe3] text-sm md:table-row-group">
              {loading && filteredItems.length === 0 ? (
                [1, 2, 3].map((idx) => (
                  <tr key={`skeleton-${idx}`} className="block animate-pulse p-4 md:table-row md:p-0">
                    <td className="block md:table-cell md:px-5 md:py-4">
                      <div className="flex items-center gap-3">
                        <div className="size-9 rounded-xl bg-[#ebe9e3]" />
                        <div className="space-y-1.5">
                          <div className="h-4 w-36 rounded bg-[#ebe9e3]" />
                          <div className="h-3 w-24 rounded bg-[#ebe9e3]" />
                        </div>
                      </div>
                    </td>
                    <td className="block pt-2.5 md:table-cell md:px-4 md:py-3 md:text-center">
                      <div className="h-3 w-32 rounded-full bg-[#ebe9e3] md:mx-auto" />
                    </td>
                    <td className="block pt-2 md:table-cell md:px-4 md:py-3 md:text-center">
                      <div className="h-3 w-24 rounded bg-[#ebe9e3] md:mx-auto" />
                    </td>
                    <td className="block pt-2.5 md:table-cell md:px-5 md:py-3 md:text-right">
                      <div className="h-8 w-32 rounded-xl bg-[#ebe9e3] md:ml-auto" />
                    </td>
                  </tr>
                ))
              ) : filteredItems.length === 0 ? (
                <tr className="block md:table-row">
                  <td colSpan={4} className="block px-5 py-12 text-center md:table-cell">
                    <Briefcase className="mx-auto mb-2.5 size-8 text-[#8b867d]" aria-hidden="true" />
                    <p className="text-sm font-semibold text-[#141413]">No matching analyses found</p>
                    <p className="mx-auto mt-1 max-w-sm text-xs text-[#5f5f5f]">
                      Run a career role analysis from Skill Analysis or a vacancy check from Jobs to build your history.
                    </p>
                  </td>
                </tr>
              ) : (
                filteredItems.map((item) => {
                  const analysisId = item.analysis_id || item.analysisId;
                  const roleName = item.role_name || item.roleName || "Target Role";
                  const careerLevel = formatCareerLevel(item.career_level);
                  const score = extractHistoryReadinessPercentage(item);
                  const isCompleted = item.status === "COMPLETED";
                  const isFailed = item.status === "FAILED";
                  const isInProgress = item.status === "PENDING" || item.status === "PROCESSING";
                  const isRowLoading = loadingRowId === analysisId;
                  const isRowDownloading = downloadingId === analysisId;

                  return (
                    <tr
                      key={analysisId}
                      className="block p-3.5 transition-colors hover:bg-[#faf8f4] md:table-row md:p-0"
                    >
                      <td className="block text-left md:table-cell md:py-2.5 md:pl-7 md:pr-4">
                        <div className="flex items-center gap-2.5">
                          <span
                            className={`grid size-8 shrink-0 place-items-center rounded-xl border ${
                              item.profile_type === "VACANCY"
                                ? "border-[#c4d6fc] bg-[#e3ecff]/60 text-[#1e3a8a]"
                                : "border-[#e6e2da] bg-[#f8f6f2] text-[#17161d]"
                            }`}
                          >
                            <Briefcase className="size-3.5" aria-hidden="true" />
                          </span>
                          <div className="flex min-w-0 flex-col">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="truncate text-[14.5px] font-semibold text-[#141413]">
                                {roleName}
                              </span>
                              {item.profile_type && (
                                <StudentBadge
                                  tone={item.profile_type === "VACANCY" ? "blue" : "purple"}
                                >
                                  {item.profile_type === "VACANCY" ? "Vacancy" : "Role"}
                                </StudentBadge>
                              )}
                            </div>
                            <span className="text-[11.5px] font-medium text-[#5c5a55]">
                              {careerLevel}
                            </span>
                          </div>
                        </div>
                      </td>

                      <td className="block pt-2.5 md:table-cell md:px-4 md:py-2.5 md:text-center">
                        {isFailed ? (
                          <div
                            className="inline-flex flex-col items-center"
                            title={item.failure_message || "Analysis failed"}
                          >
                            <StudentBadge tone="red">
                              {item.failure_code === "NO_ASSESSABLE_REQUIREMENTS"
                                ? "Unassessable"
                                : "Failed"}
                            </StudentBadge>
                          </div>
                        ) : isInProgress ? (
                          <StudentBadge tone="amber">
                            {item.status === "PROCESSING" ? "Processing" : "Pending"}
                          </StudentBadge>
                        ) : score === null ? (
                          <span className="text-xs font-medium text-[#5c5a55]">Unavailable</span>
                        ) : (
                          <div className="flex max-w-[180px] items-center gap-2.5 md:mx-auto md:justify-center">
                            <div className="h-2 flex-1 overflow-hidden rounded-full bg-[#ebe9e3]">
                              <div
                                className="h-full rounded-full bg-[#5b3df5] transition-all duration-500"
                                style={{
                                  width: `${Math.min(100, Math.max(0, Math.round(score)))}%`,
                                }}
                              />
                            </div>
                            <span className="w-10 text-right text-sm font-bold tabular-nums text-[#141413]">
                              {Math.round(score)}%
                            </span>
                          </div>
                        )}
                      </td>

                      <td className="block pt-1.5 text-xs font-medium text-[#5c5a55] md:table-cell md:whitespace-nowrap md:px-4 md:py-2.5 md:text-center">
                        {formatAnalysisDate(item.started_at || item.createdAt)}
                      </td>

                      <td className="block pt-2.5 md:table-cell md:whitespace-nowrap md:py-2.5 md:pl-4 md:pr-7 md:text-right">
                        <div className="flex flex-nowrap items-center gap-2 whitespace-nowrap md:inline-flex md:justify-end">
                          <button
                            type="button"
                            disabled={isRowLoading || isRowDownloading}
                            onClick={() => handleView(item)}
                            className={`${STUDENT_PRIMARY_BUTTON} shrink-0 whitespace-nowrap px-3.5 py-1.5 text-xs shadow-none`}
                            title="Open saved analysis snapshot"
                          >
                            {isRowLoading ? (
                              <>
                                <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                                <span>Loading...</span>
                              </>
                            ) : (
                              <span>View</span>
                            )}
                          </button>
                          <button
                            type="button"
                            disabled={!isCompleted || isRowDownloading || isRowLoading}
                            onClick={() => handleDownloadReport(analysisId, roleName)}
                            className={`${STUDENT_SECONDARY_BUTTON} shrink-0 whitespace-nowrap px-3 py-1.5 text-xs`}
                            title={
                              isCompleted
                                ? "Download Career Readiness PDF report"
                                : "PDF report is only available for completed analyses"
                            }
                          >
                            {isRowDownloading ? (
                              <>
                                <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                                <span>Generating...</span>
                              </>
                            ) : (
                              <>
                                <Download className="size-3" aria-hidden="true" />
                                <span>Download PDF</span>
                              </>
                            )}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination footer for standalone history route */}
        {!isControlled && totalCount > PAGE_SIZE && (
          <div className="flex items-center justify-between rounded-b-[23px] border-t border-[#e6e2da] bg-[#f8f6f2] px-5 py-3.5 text-xs font-medium text-[#5c5a55] sm:px-7">
            <span>
              Page {pageIndex + 1} of {totalPages} ({totalCount} total)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={pageIndex === 0 || loading}
                onClick={() => setPageIndex((p) => Math.max(0, p - 1))}
                className={`${STUDENT_SECONDARY_BUTTON} px-3 py-1.5 text-xs`}
              >
                <ChevronLeft className="size-3.5" aria-hidden="true" />
                <span>Previous</span>
              </button>
              <button
                type="button"
                disabled={pageIndex + 1 >= totalPages || loading}
                onClick={() => setPageIndex((p) => p + 1)}
                className={`${STUDENT_SECONDARY_BUTTON} px-3 py-1.5 text-xs`}
              >
                <span>Next</span>
                <ChevronRight className="size-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        )}
      </section>

      <CareerReadinessResultModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        data={selectedResult}
        studentName={studentName}
      />
    </>
  );
}
