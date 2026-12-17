"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowRight, Clock } from "lucide-react";

import { CareerReadinessResultModal } from "./CareerReadinessResultModal";
import { HeroSection } from "./HeroSection";
import { OverviewCards } from "./OverviewCards";
import { ProgressAndMatches } from "./ProgressAndMatches";
import { StartAnalysisPanel } from "./StartAnalysisPanel";
import {
  deriveOverviewStats,
  fetchDetailedAnalysisResult,
  type DetailedAnalysisResult,
} from "./types";
import { STUDENT_SECONDARY_BUTTON } from "@/components/student/ui";
import { readinessApi, type AnalysisHistoryItem } from "@/lib/readinessApi";

interface SkillAnalysisDashboardProps {
  userId: string;
  firstName: string;
  studentName?: string;
}

// Coordinator for initiating ROLE analyses, displaying compact readiness context, and opening the single result modal
export function SkillAnalysisDashboard({
  userId,
  firstName,
  studentName,
}: SkillAnalysisDashboardProps) {
  const [historyItems, setHistoryItems] = useState<AnalysisHistoryItem[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [completedCount, setCompletedCount] = useState<number | undefined>(undefined);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [activeResult, setActiveResult] = useState<DetailedAnalysisResult | null>(null);
  const [isResultModalOpen, setIsResultModalOpen] = useState(false);

  const fetchHistory = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const [allResponse, completedResponse] = await Promise.all([
        readinessApi.listStudentAnalyses({ limit: 100, offset: 0 }),
        readinessApi.listStudentAnalyses({ status: "COMPLETED", limit: 1, offset: 0 }),
      ]);
      const items = allResponse.items || [];
      setHistoryItems(items);
      setTotalCount(allResponse.total ?? items.length);
      setCompletedCount(completedResponse.total);
    } catch (err) {
      setHistoryError(
        err instanceof Error ? err.message : "Failed to load past analysis history.",
      );
    } finally {
      setHistoryLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    let ignore = false;
    Promise.all([
      readinessApi.listStudentAnalyses({ limit: 100, offset: 0 }),
      readinessApi.listStudentAnalyses({ status: "COMPLETED", limit: 1, offset: 0 }),
    ])
      .then(([allResponse, completedResponse]) => {
        if (ignore) return;
        const items = allResponse.items || [];
        setHistoryItems(items);
        setTotalCount(allResponse.total ?? items.length);
        setCompletedCount(completedResponse.total);
        setHistoryLoading(false);
      })
      .catch((err) => {
        if (ignore) return;
        setHistoryError(
          err instanceof Error ? err.message : "Failed to load past analysis history.",
        );
        setHistoryLoading(false);
      });

    return () => {
      ignore = true;
    };
  }, [userId]);

  const overviewStats = useMemo(() => {
    return deriveOverviewStats(historyItems, totalCount, completedCount);
  }, [historyItems, totalCount, completedCount]);

  const syncAnalysisIdQueryParam = useCallback((analysisId: string | null) => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (analysisId) {
      url.searchParams.set("analysisId", analysisId);
    } else {
      url.searchParams.delete("analysisId");
    }
    window.history.replaceState(null, "", url.toString());
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const urlAnalysisId = new URLSearchParams(window.location.search).get("analysisId");
    if (!urlAnalysisId) return;
    let ignore = false;
    fetchDetailedAnalysisResult(urlAnalysisId, { useStudentProxy: true })
      .then((result) => {
        if (ignore) return;
        setActiveResult(result);
        setIsResultModalOpen(true);
      })
      .catch((err) => {
        if (ignore) return;
        setHistoryError(
          err instanceof Error ? err.message : "Failed to load persisted analysis result.",
        );
      });
    return () => {
      ignore = true;
    };
  }, []);

  const handleAnalysisSuccess = (analysisId: string, result: DetailedAnalysisResult) => {
    fetchHistory();
    setActiveResult(result);
    setIsResultModalOpen(true);
    syncAnalysisIdQueryParam(analysisId);
  };

  const handleViewResult = async (analysisId: string) => {
    try {
      const result = await fetchDetailedAnalysisResult(analysisId, {
        useStudentProxy: true,
      });
      setActiveResult(result);
      setIsResultModalOpen(true);
      syncAnalysisIdQueryParam(analysisId);
    } catch (err) {
      setHistoryError(
        err instanceof Error ? err.message : "Failed to load detailed analysis report.",
      );
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <HeroSection firstName={firstName} activeTab="analysis" />

      <StartAnalysisPanel
        userId={userId}
        studentName={studentName}
        onAnalysisSuccess={handleAnalysisSuccess}
        onAnalysisFailure={fetchHistory}
      />

      {historyError && (
        <div
          role="alert"
          className="rounded-2xl border border-[#eabebe] bg-[#fdf2f2] px-4 py-3 text-sm font-medium text-[#842a2a]"
        >
          {historyError}
        </div>
      )}

      <OverviewCards stats={overviewStats} loading={historyLoading} />

      <ProgressAndMatches
        items={historyItems}
        loading={historyLoading}
        onViewDetails={handleViewResult}
      />

      <section className="flex flex-col items-start justify-between gap-4 rounded-[20px] border border-[#e6e2da] bg-[#f8f6f2] p-5 sm:flex-row sm:items-center">
        <div className="flex items-start gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#17161d] text-[#d0ffa4]">
            <Clock className="size-5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-editorial text-base font-semibold text-[#141413]">
              Saved Analysis History &amp; Reports
            </h2>
            <p className="mt-0.5 text-sm text-[#5c5a55]">
              Review past role and vacancy assessments, filter by status, or download immutable PDF reports.
            </p>
          </div>
        </div>

        <a href="/skill-analysis/history" className={STUDENT_SECONDARY_BUTTON}>
          <span>View Analysis History</span>
          <ArrowRight className="size-4" aria-hidden="true" />
        </a>
      </section>

      <CareerReadinessResultModal
        isOpen={isResultModalOpen}
        onClose={() => {
          setIsResultModalOpen(false);
          syncAnalysisIdQueryParam(null);
        }}
        data={activeResult}
        studentName={studentName}
      />
    </div>
  );
}
