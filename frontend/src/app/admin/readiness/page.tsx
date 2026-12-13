import { requireAdmin } from "@/lib/auth";
import type {
  AnalysisHistoryItem,
  CandidateDiscoveryRun,
  IndustryProfileSyncStatusResponse,
  ReadinessHealthResponse,
} from "@/lib/readinessApi";
import type { EmbeddingConsumptionDiagnostics } from "@/lib/readinessAdminApi";
import {
  fetchServerCandidateDiscoveryRuns,
  fetchServerEmbeddingConsumptionDiagnostics,
  fetchServerReadinessAnalyses,
  fetchServerReadinessHealth,
  fetchServerReadinessIndustryProfiles,
  fetchServerReadinessSyncStatus,
} from "@/lib/readinessServer";
import { ReadinessOverviewView } from "@/components/admin/readiness";

export const metadata = {
  title: "Overview — Readiness Engine — Skillaro Admin",
  description: "Career Readiness Engine (C03) service status, assessment catalogue counts, and recent activity.",
};

function toErrorMessage(reason: unknown, fallback: string): string {
  return reason instanceof Error ? reason.message : fallback;
}

export default async function AdminReadinessOverviewPage() {
  await requireAdmin("/admin/readiness");

  let health: ReadinessHealthResponse | null = null;
  let healthError: string | null = null;
  let eligibleRoleCount: number | null = null;
  let eligibleVacancyCount: number | null = null;
  let profilesError: string | null = null;
  let totalAnalysesCount: number | null = null;
  let recentAnalyses: AnalysisHistoryItem[] = [];
  let analysesError: string | null = null;
  const recentDiscoveryRuns: CandidateDiscoveryRun[] = [];
  let discoveryError: string | null = null;
  let syncStatus: IndustryProfileSyncStatusResponse | null = null;
  let syncStatusError: string | null = null;
  let embeddingDiagnostics: EmbeddingConsumptionDiagnostics | null = null;
  let embeddingDiagnosticsError: string | null = null;

  const [healthRes, roleProfRes, vacancyProfRes, analysesRes, syncStatusRes, embDiagRes] =
    await Promise.allSettled([
      fetchServerReadinessHealth(),
      fetchServerReadinessIndustryProfiles({
        profile_type: "ROLE",
        status: "PUBLISHED",
        latest_only: true,
      }),
      fetchServerReadinessIndustryProfiles({
        profile_type: "VACANCY",
        status: "PUBLISHED",
        latest_only: true,
      }),
      fetchServerReadinessAnalyses({ limit: 5, offset: 0 }),
      fetchServerReadinessSyncStatus(),
      fetchServerEmbeddingConsumptionDiagnostics({ scope: "all", limit: 5, offset: 0 }),
    ]);

  if (healthRes.status === "fulfilled") {
    health = healthRes.value;
  } else {
    healthError = toErrorMessage(
      healthRes.reason,
      "Unable to reach the Career Readiness Engine (C03).",
    );
  }

  if (roleProfRes.status === "fulfilled") {
    eligibleRoleCount = roleProfRes.value.length;
  } else {
    profilesError = toErrorMessage(
      roleProfRes.reason,
      "Unable to load eligible role profiles.",
    );
  }

  if (vacancyProfRes.status === "fulfilled") {
    eligibleVacancyCount = vacancyProfRes.value.length;
  } else if (!profilesError) {
    profilesError = toErrorMessage(
      vacancyProfRes.reason,
      "Unable to load eligible vacancy profiles.",
    );
  }

  if (syncStatusRes.status === "fulfilled") {
    syncStatus = syncStatusRes.value;
  } else {
    syncStatusError = toErrorMessage(
      syncStatusRes.reason,
      "Last synchronisation status is currently unavailable.",
    );
  }

  if (embDiagRes.status === "fulfilled") {
    embeddingDiagnostics = embDiagRes.value;
  } else {
    embeddingDiagnosticsError = toErrorMessage(
      embDiagRes.reason,
      "C03 embedding consumption diagnostics are currently unavailable.",
    );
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
            "Unable to load recent candidate discovery activity.",
          );
        }
      });
    }
  } else {
    analysesError = toErrorMessage(
      analysesRes.reason,
      "Unable to load recent readiness assessments.",
    );
  }

  return (
    <ReadinessOverviewView
      health={health}
      healthError={healthError}
      eligibleRoleCount={eligibleRoleCount}
      eligibleVacancyCount={eligibleVacancyCount}
      profilesError={profilesError}
      totalAnalysesCount={totalAnalysesCount}
      recentAnalyses={recentAnalyses}
      analysesError={analysesError}
      recentDiscoveryRuns={recentDiscoveryRuns}
      discoveryError={recentDiscoveryRuns.length > 0 ? null : discoveryError}
      syncStatus={syncStatus}
      syncStatusError={syncStatusError}
      embeddingDiagnostics={embeddingDiagnostics}
      embeddingDiagnosticsError={embeddingDiagnosticsError}
    />
  );
}
