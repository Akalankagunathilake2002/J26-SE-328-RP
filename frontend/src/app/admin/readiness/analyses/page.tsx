import { requireAdmin } from "@/lib/auth";
import type { AnalysisHistoryResponse } from "@/lib/readinessApi";
import {
  fetchServerAdminStudentDirectory,
  fetchServerReadinessAnalyses,
  fetchServerReadinessIndustryProfiles,
  type StudentDirectoryEntry,
} from "@/lib/readinessServer";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import { ReadinessAnalysesView } from "@/components/admin/readiness";

export const metadata = {
  title: "Analysis History — Readiness Engine — Skillaro Admin",
  description:
    "Readiness analysis execution history, historical snapshot versions, and deterministic outcome inspection for the Career Readiness Engine (C03).",
};

export default async function AdminReadinessAnalysesPage() {
  await requireAdmin("/admin/readiness/analyses");

  let initialResponse: AnalysisHistoryResponse | undefined;
  let initialError: string | null = null;
  let studentDirectory: Record<string, StudentDirectoryEntry> = {};
  let roleOptions: Array<{ value: string; label: string }> = [];

  const [analysesRes, studentsRes, profilesRes] = await Promise.allSettled([
    fetchServerReadinessAnalyses({
      limit: DEFAULT_ADMIN_PAGE_SIZE,
      offset: 0,
    }),
    fetchServerAdminStudentDirectory(),
    fetchServerReadinessIndustryProfiles({
      status: undefined,
      latest_only: true,
    }),
  ]);

  if (analysesRes.status === "fulfilled") {
    initialResponse = analysesRes.value;
  } else {
    initialError =
      analysesRes.reason instanceof Error
        ? analysesRes.reason.message
        : "Failed to load readiness analysis history from the Career Readiness Engine (C03).";
  }

  if (studentsRes.status === "fulfilled") {
    studentDirectory = studentsRes.value;
  }

  if (profilesRes.status === "fulfilled") {
    const seen = new Set<string>();
    const options: Array<{ value: string; label: string }> = [];
    for (const prof of profilesRes.value) {
      const value = prof.role_id || prof.vacancy_id;
      if (!value || seen.has(value)) continue;
      seen.add(value);
      const name = prof.role_name || prof.primary_observed_title || value;
      options.push({
        value,
        label: prof.career_level ? `${name} (${prof.career_level.replace(/_/g, " ")})` : name,
      });
    }
    options.sort((a, b) => a.label.localeCompare(b.label));
    roleOptions = options;
  }

  return (
    <ReadinessAnalysesView
      initialResponse={initialResponse}
      initialError={initialError}
      studentDirectory={studentDirectory}
      roleOptions={roleOptions}
    />
  );
}
