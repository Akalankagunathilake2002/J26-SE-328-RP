"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { CareerReadinessResultModal } from "./CareerReadinessResultModal";
import { HeroSection } from "./HeroSection";
import { OverviewCards } from "./OverviewCards";
import { ProgressAndMatches } from "./ProgressAndMatches";
import { RecentAnalysisHistory } from "./RecentAnalysisHistory";
import { StartAnalysisPanel } from "./StartAnalysisPanel";
import {
  deriveOverviewStats,
  fetchDetailedAnalysisResult,
  type DetailedAnalysisResult,
} from "./types";
import { readinessApi, type AnalysisHistoryItem } from "@/lib/readinessApi";

interface SkillAnalysisDashboardProps {
  userId: string;
  firstName: string;
  studentName?: string;
}

// Master coordinator connecting target role selection, history, overview, and result modals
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

  // Fetch bounded analysis history plus authoritative COMPLETED count for overview metrics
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

  // Derive overview cards metrics dynamically from real history records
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

  // Reopen persisted result when refreshing with ?analysisId=<uuid>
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

  // Called when a new analysis completes successfully from the StartAnalysisPanel
  const handleAnalysisSuccess = (analysisId: string, result: DetailedAnalysisResult) => {
    // Refresh history and overview statistics
    fetchHistory();
    // Open detailed results modal and persist selection in URL for browser refresh
    setActiveResult(result);
    setIsResultModalOpen(true);
    syncAnalysisIdQueryParam(analysisId);
  };

  // Open detailed report modal for any historical analysis record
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
      <div>
        <HeroSection firstName={firstName} />
        <StartAnalysisPanel
          userId={userId}
          studentName={studentName}
          onAnalysisSuccess={handleAnalysisSuccess}
          onAnalysisFailure={fetchHistory}
        />
      </div>

      <OverviewCards stats={overviewStats} loading={historyLoading} />

      <ProgressAndMatches
        items={historyItems}
        loading={historyLoading}
        onViewDetails={handleViewResult}
      />

      <RecentAnalysisHistory
        userId={userId}
        items={historyItems}
        total={totalCount}
        loading={historyLoading}
        error={historyError}
        studentName={studentName}
        onRefresh={fetchHistory}
        onViewDetails={handleViewResult}
      />

      {/* Shared Results Modal */}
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
