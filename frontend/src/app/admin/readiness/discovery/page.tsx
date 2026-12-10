import { requireAdmin } from "@/lib/auth";
import type { AnalysisHistoryItem } from "@/lib/readinessApi";
import {
  fetchServerCandidateDiscoveryRuns,
  fetchServerReadinessAnalyses,
} from "@/lib/readinessServer";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import {
  ReadinessDiscoveryView,
  type DiscoveryRunWithContext,
} from "@/components/admin/readiness";

export const metadata = {
  title: "Discovery — Readiness Engine — Skillaro Admin",
  description: "Candidate discovery run audit logs and threshold configuration.",
};

export default async function AdminReadinessDiscoveryPage() {
  await requireAdmin("/admin/readiness/discovery");

  let recentAnalyses: AnalysisHistoryItem[] = [];
  const initialRuns: DiscoveryRunWithContext[] = [];
  let initialError: string | null = null;

  try {
    const history = await fetchServerReadinessAnalyses({
      limit: DEFAULT_ADMIN_PAGE_SIZE,
      offset: 0,
    });
    recentAnalyses = history.items;

    if (recentAnalyses.length > 0) {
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
            });
          }
        }
      });
      initialRuns.sort(
        (a, b) => new Date(b.started_at).getTime() - new Date(a.started_at).getTime(),
      );
    }
  } catch (err) {
    initialError =
      err instanceof Error ? err.message : "Failed to inspect candidate discovery runs.";
  }

  return (
    <ReadinessDiscoveryView
      initialRuns={initialRuns}
      recentAnalyses={recentAnalyses}
      initialError={initialError}
    />
  );
}
