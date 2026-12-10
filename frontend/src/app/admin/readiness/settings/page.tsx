import { requireAdmin } from "@/lib/auth";
import type { EngineSettingsListResponse } from "@/lib/readinessApi";
import { fetchServerReadinessSettings } from "@/lib/readinessServer";
import { ReadinessSettingsView } from "@/components/admin/readiness";

export const metadata = {
  title: "Settings — Readiness Engine — Skillaro Admin",
  description:
    "Persistent scoring coverage and candidate discovery configuration for the Career Readiness Engine (C03).",
};

export default async function AdminReadinessSettingsPage() {
  await requireAdmin("/admin/readiness/settings");

  let initialSettingsResponse: EngineSettingsListResponse | undefined;
  let initialError: string | null = null;

  try {
    initialSettingsResponse = await fetchServerReadinessSettings();
  } catch (err) {
    initialError =
      err instanceof Error
        ? err.message
        : "Failed to load configuration settings for the Career Readiness Engine (C03).";
  }

  return (
    <ReadinessSettingsView
      initialSettingsResponse={initialSettingsResponse}
      initialError={initialError}
    />
  );
}
