import { requireAdmin } from "@/lib/auth";
import type {
  AnalysisHistoryItem,
  CandidateDiscoveryRun,
  ReadinessHealthResponse,
} from "@/lib/readinessApi";
import {
  fetchServerCandidateDiscoveryRuns,
  fetchServerReadinessAnalyses,
  fetchServerReadinessHealth,
  fetchServerReadinessIndustryProfiles,
} from "@/lib/readinessServer";
import { ReadinessOverviewView } from "@/components/admin/readiness";

export const metadata = {
  title: "Overview — Readiness Engine — Skillaro Admin",
  description: "Readiness Engine health, scoring configuration, and operational overview.",
};

function toErrorMessage(reason: unknown, fallback: string): string {
  return reason instanceof Error ? reason.message : fallback;
}

export default async function AdminReadinessOverviewPage() {
  await requireAdmin("/admin/readiness");

  let health: ReadinessHealthResponse | null = null;
  let healthError: string | null = null;
  let eligibleLatestCount: number | null = null;
  let publishedVersionsCount: number | null = null;
  let profilesError: string | null = null;
  let totalAnalysesCount: number | null = null;
  let recentAnalyses: AnalysisHistoryItem[] = [];
  let analysesError: string | null = null;
  const recentDiscoveryRuns: CandidateDiscoveryRun[] = [];
  let discoveryError: string | null = null;

  const [healthRes, latestProfRes, allPublishedRes, analysesRes] = await Promise.allSettled([
    fetchServerReadinessHealth(),
    fetchServerReadinessIndustryProfiles({ status: "PUBLISHED", latest_only: true }),
    fetchServerReadinessIndustryProfiles({ status: "PUBLISHED", latest_only: false }),
    fetchServerReadinessAnalyses({ limit: 5, offset: 0 }),
  ]);

  if (healthRes.status === "fulfilled") {
    health = healthRes.value;
  } else {
    healthError = toErrorMessage(healthRes.reason, "Failed to check C03 service health.");
  }

  if (latestProfRes.status === "fulfilled") {
    eligibleLatestCount = latestProfRes.value.length;
  } else {
    profilesError = toErrorMessage(latestProfRes.reason, "Failed to load C03 role profiles.");
  }

  if (allPublishedRes.status === "fulfilled") {
    publishedVersionsCount = allPublishedRes.value.length;
  }

  if (analysesRes.status === "fulfilled") {
    totalAnalysesCount = analysesRes.value.total;
    recentAnalyses = analysesRes.value.items;

    if (recentAnalyses.length > 0) {
      const discoveryResults = await Promise.allSettled(
        recentAnalyses.map((item) => fetchServerCandidateDiscoveryRuns(item.analysis_id)),
      );
      discoveryResults.forEach((res) => {
        if (res.status === "fulfilled") {
          recentDiscoveryRuns.push(...res.value);
        } else if (!discoveryError) {
          discoveryError = toErrorMessage(
            res.reason,
            "Failed to inspect candidate discovery runs.",
          );
        }
      });
    }
  } else {
    analysesError = toErrorMessage(analysesRes.reason, "Failed to load C03 analysis history.");
  }

  return (
    <ReadinessOverviewView
      health={health}
      healthError={healthError}
      eligibleLatestCount={eligibleLatestCount}
      publishedVersionsCount={publishedVersionsCount}
      profilesError={profilesError}
      totalAnalysesCount={totalAnalysesCount}
      recentAnalyses={recentAnalyses}
      analysesError={analysesError}
      recentDiscoveryRuns={recentDiscoveryRuns}
      discoveryError={recentDiscoveryRuns.length > 0 ? null : discoveryError}
    />
  );
}
