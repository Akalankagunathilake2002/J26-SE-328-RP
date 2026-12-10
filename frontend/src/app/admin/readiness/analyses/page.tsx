import { requireAdmin } from "@/lib/auth";
import type { AnalysisHistoryResponse } from "@/lib/readinessApi";
import { fetchServerReadinessAnalyses } from "@/lib/readinessServer";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import { ReadinessAnalysesView } from "@/components/admin/readiness";

export const metadata = {
  title: "Analysis History — Readiness Engine — Skillaro Admin",
  description: "Readiness analysis execution logs and outcome inspection.",
};

export default async function AdminReadinessAnalysesPage() {
  await requireAdmin("/admin/readiness/analyses");

  let initialResponse: AnalysisHistoryResponse | undefined;
  let initialError: string | null = null;

  try {
    initialResponse = await fetchServerReadinessAnalyses({
      limit: DEFAULT_ADMIN_PAGE_SIZE,
      offset: 0,
    });
  } catch (err) {
    initialError =
      err instanceof Error ? err.message : "Failed to load C03 readiness analysis history.";
  }

  return (
    <ReadinessAnalysesView
      initialResponse={initialResponse}
      initialError={initialError}
    />
  );
}
