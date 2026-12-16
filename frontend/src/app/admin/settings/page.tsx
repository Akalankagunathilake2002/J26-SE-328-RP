import { requireAdmin } from "@/lib/auth";
import type { EngineSettingsListResponse } from "@/lib/readinessApi";
import { fetchServerReadinessSettings } from "@/lib/readinessServer";
import type { SsksSystemSettingsListResponse } from "@/lib/ssksApi";
import { fetchServerSsksSettings } from "@/lib/ssksServer";
import {
  SystemSettingsView,
  type SystemSettingsSectionKey,
} from "@/components/admin/SystemSettingsView";

export const metadata = {
  title: "System Settings — Skillaro Admin",
  description:
    "Centralised administration for Readiness Engine (C03) and SSKS AI candidate analysis settings.",
};

function resolveInitialSection(raw?: string): SystemSettingsSectionKey {
  if (
    raw === "readiness" ||
    raw === "ai-provider" ||
    raw === "entity-analysis" ||
    raw === "relationship-analysis"
  ) {
    return raw;
  }
  return "readiness";
}

export default async function AdminSystemSettingsPage({
  searchParams,
}: {
  searchParams?: Promise<{ section?: string }>;
}) {
  await requireAdmin("/admin/settings");
  const resolvedParams = searchParams ? await searchParams : undefined;
  const initialSection = resolveInitialSection(resolvedParams?.section);

  const [readinessResult, ssksResult] = await Promise.allSettled([
    fetchServerReadinessSettings(),
    fetchServerSsksSettings(),
  ]);

  let initialReadinessResponse: EngineSettingsListResponse | undefined;
  let initialReadinessError: string | null = null;
  if (readinessResult.status === "fulfilled") {
    initialReadinessResponse = readinessResult.value;
  } else {
    initialReadinessError =
      readinessResult.reason instanceof Error
        ? readinessResult.reason.message
        : "Failed to load Readiness Engine (C03) settings.";
  }

  let initialSsksResponse: SsksSystemSettingsListResponse | null = null;
  let initialSsksError: string | null = null;
  if (ssksResult.status === "fulfilled") {
    initialSsksResponse = ssksResult.value;
  } else {
    initialSsksError =
      ssksResult.reason instanceof Error
        ? ssksResult.reason.message
        : "Failed to load SSKS system settings.";
  }

  return (
    <SystemSettingsView
      initialSection={initialSection}
      initialReadinessResponse={initialReadinessResponse}
      initialReadinessError={initialReadinessError}
      initialSsksResponse={initialSsksResponse}
      initialSsksError={initialSsksError}
    />
  );
}
