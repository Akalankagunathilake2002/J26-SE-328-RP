import { requireAdmin } from "@/lib/auth";
import type { AnalysisHistoryItem } from "@/lib/readinessApi";
import type {
  DiscoveryDiagnosticsResponse,
  EmbeddingConsumptionDiagnostics,
} from "@/lib/readinessAdminApi";
import {
  fetchServerCandidateDiscoveryRuns,
  fetchServerDiscoveryDiagnostics,
  fetchServerEmbeddingConsumptionDiagnostics,
  fetchServerReadinessAnalyses,
} from "@/lib/readinessServer";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import {
  ReadinessDiscoveryView,
  type DiscoveryRunWithContext,
} from "@/components/admin/readiness";

export const metadata = {
  title: "Discovery — Readiness Engine — Skillaro Admin",
  description:
    "Candidate discovery activity inspection and proposal governance for the Career Readiness Engine (C03).",
};

export default async function AdminReadinessDiscoveryPage() {
  await requireAdmin("/admin/readiness/discovery");

  let recentAnalyses: AnalysisHistoryItem[] = [];
  const initialRuns: DiscoveryRunWithContext[] = [];
  let initialError: string | null = null;
  let initialDiagnostics: DiscoveryDiagnosticsResponse | null = null;
  let initialEmbeddingDiagnostics: EmbeddingConsumptionDiagnostics | null = null;
  let initialEmbeddingDiagnosticsError: string | null = null;

  const [diagRes, embDiagRes, historyRes] = await Promise.allSettled([
    fetchServerDiscoveryDiagnostics({ limit: DEFAULT_ADMIN_PAGE_SIZE, offset: 0 }),
    fetchServerEmbeddingConsumptionDiagnostics({
      scope: "all",
      limit: DEFAULT_ADMIN_PAGE_SIZE,
      offset: 0,
    }),
    fetchServerReadinessAnalyses({
      limit: DEFAULT_ADMIN_PAGE_SIZE,
      offset: 0,
    }),
  ]);

  if (embDiagRes.status === "fulfilled") {
    initialEmbeddingDiagnostics = embDiagRes.value;
  } else {
    initialEmbeddingDiagnosticsError =
      embDiagRes.reason instanceof Error
        ? embDiagRes.reason.message
        : "Unable to load C03 embedding consumption diagnostics.";
  }

  if (historyRes.status === "fulfilled") {
    recentAnalyses = historyRes.value.items;
  }

  if (diagRes.status === "fulfilled" && diagRes.value) {
    initialDiagnostics = diagRes.value;
    initialRuns.push(...diagRes.value.items);
  } else if (recentAnalyses.length > 0) {
    try {
      const discoveryResults = await Promise.allSettled(
        recentAnalyses.map((item) => fetchServerCandidateDiscoveryRuns(item.analysis_id)),
      );
      discoveryResults.forEach((res, idx) => {
        if (res.status === "fulfilled") {
          const item = recentAnalyses[idx];
          for (const run of res.value) {
            initialRuns.push({
              ...run,
              role_name: item.role_name || item.roleName || null,
              role_id: item.role_id,
              career_level: item.career_level,
            });
          }
        }
      });
      initialRuns.sort(
        (a, b) => new Date(b.started_at).getTime() - new Date(a.started_at).getTime(),
      );
    } catch (err) {
      initialError =
        err instanceof Error
          ? err.message
          : "Failed to inspect candidate discovery activity from Career Readiness Engine (C03).";
    }
  } else {
    if (diagRes.status === "rejected") {
      initialError =
        diagRes.reason instanceof Error
          ? diagRes.reason.message
          : "Failed to inspect candidate discovery activity from Career Readiness Engine (C03).";
    }
  }

  return (
    <ReadinessDiscoveryView
      initialRuns={initialRuns}
      recentAnalyses={recentAnalyses}
      initialError={initialError}
      initialDiagnostics={initialDiagnostics}
      initialEmbeddingDiagnostics={initialEmbeddingDiagnostics}
      initialEmbeddingDiagnosticsError={initialEmbeddingDiagnosticsError}
    />
  );
}
