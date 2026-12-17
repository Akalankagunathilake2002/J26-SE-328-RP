"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Briefcase,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  ExternalLink,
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
  STUDENT_CARD,
  STUDENT_PRIMARY_BUTTON,
  STUDENT_SECONDARY_BUTTON,
  StudentBadge,
} from "@/components/student/ui";
import {
  extractHistoryReadinessPercentage,
  readinessApi,
  type AnalysisHistoryItem,
} from "@/lib/readinessApi";
import {
  downloadCareerReadinessReport,
  viewCareerReadinessReport,
} from "@/lib/reportGenerator";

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

  const handleViewReport = async (analysisId: string, roleName?: string) => {
    if (downloadingId) return;
    setDownloadingId(analysisId);
    setDownloadError(null);
    try {
      await viewCareerReadinessReport(analysisId, roleName, studentName);
    } catch (err) {
      setDownloadError(
        err instanceof Error ? err.message : "Failed to open PDF report. Please try again.",
      );
    } finally {
      setDownloadingId(null);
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
      <section className={`${STUDENT_CARD} overflow-hidden`}>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#e4dfd5] bg-[#faf8f4] px-5 py-4">
          <div className="flex items-center gap-2.5">
            <span className="grid size-9 place-items-center rounded-xl bg-[#efe8ff] text-[#4a2fd0]">
              <Clock className="size-4" aria-hidden="true" />
            </span>
            <div>
              <h2 className="font-display text-lg font-semibold text-[#141413]">
                Saved Analysis History
              </h2>
              <p className="text-xs text-[#5f5f5f]">
                Reopen immutable snapshots or download two-page readiness reports
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleRefresh}
            disabled={loading}
            className={`${STUDENT_SECONDARY_BUTTON} px-3.5 py-2 text-xs`}
            title="Refresh history records"
          >
            <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            <span>Refresh</span>
          </button>
        </div>

        {/* Search & Filter Controls */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#e4dfd5] bg-white px-5 py-3.5">
          <div className="relative min-w-[220px] flex-1 max-w-sm">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-[#5f5f5f]"
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by role, vacancy, or level..."
              aria-label="Search analysis history"
              className="w-full rounded-xl border border-[#d9d3c6] bg-[#faf8f4] py-2 pl-9 pr-3 text-sm text-[#141413] placeholder:text-[#8b867d] focus:border-[#5b3df5] focus:bg-white focus:outline-none focus:ring-4 focus:ring-[#5b3df5]/15"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter by analysis type"
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value as "ALL" | "ROLE" | "VACANCY")}
              className="rounded-xl border border-[#d9d3c6] bg-white px-3 py-2 text-xs font-semibold text-[#141413] focus:border-[#5b3df5] focus:outline-none"
            >
              <option value="ALL">All types</option>
              <option value="ROLE">Role analyses</option>
              <option value="VACANCY">Vacancy analyses</option>
            </select>

            <select
              aria-label="Filter by analysis status"
              value={statusFilter}
              onChange={(e) => {
                setPageIndex(0);
                setStatusFilter(e.target.value as "ALL" | "COMPLETED" | "FAILED" | "PENDING");
              }}
              className="rounded-xl border border-[#d9d3c6] bg-white px-3 py-2 text-xs font-semibold text-[#141413] focus:border-[#5b3df5] focus:outline-none"
            >
              <option value="ALL">All statuses</option>
              <option value="COMPLETED">Completed</option>
              <option value="FAILED">Failed</option>
              <option value="PENDING">Pending</option>
            </select>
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

        <div className="overflow-x-auto">
          <table className="w-full min-w-[740px] border-collapse text-left">
            <thead>
              <tr className="border-b border-[#e4dfd5] bg-[#faf8f4] text-[11px] font-semibold uppercase tracking-wider text-[#5f5f5f]">
                <th scope="col" className="w-[36%] min-w-[210px] px-5 py-3.5 text-left">
                  Target Role / Vacancy
                </th>
                <th scope="col" className="w-[26%] min-w-[170px] px-4 py-3.5 text-center">
                  Readiness / Status
                </th>
                <th scope="col" className="w-[16%] min-w-[120px] px-4 py-3.5 text-center">
                  Date
                </th>
                <th scope="col" className="w-[22%] min-w-[190px] px-5 py-3.5 text-center">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#efebe3] text-sm">
              {loading && filteredItems.length === 0 ? (
                [1, 2, 3].map((idx) => (
                  <tr key={`skeleton-${idx}`} className="animate-pulse">
                    <td className="px-5 py-4">
                      <div className="flex items-center gap-3">
                        <div className="size-9 rounded-xl bg-[#ebe9e3]" />
                        <div className="space-y-1.5">
                          <div className="h-4 w-36 rounded bg-[#ebe9e3]" />
                          <div className="h-3 w-24 rounded bg-[#ebe9e3]" />
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-4 text-center">
                      <div className="mx-auto h-3 w-32 rounded-full bg-[#ebe9e3]" />
                    </td>
                    <td className="px-4 py-4 text-center">
                      <div className="mx-auto h-3 w-24 rounded bg-[#ebe9e3]" />
                    </td>
                    <td className="px-5 py-4 text-center">
                      <div className="mx-auto h-8 w-32 rounded-xl bg-[#ebe9e3]" />
                    </td>
                  </tr>
                ))
              ) : filteredItems.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-5 py-12 text-center">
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
                    <tr key={analysisId} className="transition-colors hover:bg-[#faf8f4]">
                      <td className="px-5 py-4 text-left">
                        <div className="flex items-center gap-3">
                          <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-[#efe8ff] text-[#4a2fd0]">
                            <Briefcase className="size-4" aria-hidden="true" />
                          </span>
                          <div className="flex min-w-0 flex-col">
                            <div className="flex items-center gap-2">
                              <span className="truncate text-sm font-semibold text-[#141413]">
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
                            <span className="mt-0.5 text-xs text-[#5f5f5f]">{careerLevel}</span>
                          </div>
                        </div>
                      </td>

                      <td className="px-4 py-4 text-center">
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
                          <span className="text-xs font-medium text-[#5f5f5f]">Unavailable</span>
                        ) : (
                          <div className="mx-auto flex max-w-[180px] items-center justify-center gap-2.5">
                            <div className="h-2 flex-1 overflow-hidden rounded-full bg-[#ebe9e3]">
                              <div
                                className="h-full rounded-full bg-[#5b3df5] transition-all duration-500"
                                style={{
                                  width: `${Math.min(100, Math.max(0, Math.round(score)))}%`,
                                }}
                              />
                            </div>
                            <span className="w-10 text-right text-xs font-semibold tabular-nums text-[#4a2fd0] sm:text-sm">
                              {Math.round(score)}%
                            </span>
                          </div>
                        )}
                      </td>

                      <td className="whitespace-nowrap px-4 py-4 text-center text-xs text-[#5f5f5f]">
                        {formatAnalysisDate(item.started_at || item.createdAt)}
                      </td>

                      <td className="whitespace-nowrap px-5 py-4 text-center">
                        <div className="inline-flex items-center justify-center gap-2">
                          <button
                            type="button"
                            disabled={isRowLoading || isRowDownloading}
                            onClick={() => handleView(item)}
                            className={`${STUDENT_PRIMARY_BUTTON} px-3.5 py-1.5 text-xs shadow-none`}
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
                            disabled={!isCompleted || isRowDownloading}
                            onClick={() => handleViewReport(analysisId, roleName)}
                            className={`${STUDENT_SECONDARY_BUTTON} px-3 py-1.5 text-xs`}
                            title={
                              isCompleted
                                ? "View Career Readiness PDF report in new tab"
                                : "PDF report is only available for completed analyses"
                            }
                          >
                            <ExternalLink className="size-3" aria-hidden="true" />
                            <span>View Report</span>
                          </button>
                          <button
                            type="button"
                            disabled={!isCompleted || isRowDownloading}
                            onClick={() => handleDownloadReport(analysisId, roleName)}
                            className={`${STUDENT_SECONDARY_BUTTON} px-3 py-1.5 text-xs`}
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
          <div className="flex items-center justify-between border-t border-[#e4dfd5] bg-[#faf8f4] px-5 py-3 text-xs text-[#5f5f5f]">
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
