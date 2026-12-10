import { requireAdmin } from "@/lib/auth";
import type {
  IndustryProfileSyncStatusResponse,
  ReadinessHealthResponse,
} from "@/lib/readinessApi";
import {
  fetchServerReadinessHealth,
  fetchServerReadinessIndustryProfiles,
  fetchServerReadinessSyncStatus,
} from "@/lib/readinessServer";
import { ReadinessSyncView } from "@/components/admin/readiness";

export const metadata = {
  title: "Synchronisation — Readiness Engine — Skillaro Admin",
  description:
    "Controlled profile synchronisation from Job Market Intelligence (C01) into the Career Readiness Engine (C03).",
};

export default async function AdminReadinessSyncPage() {
  await requireAdmin("/admin/readiness/sync");

  let health: ReadinessHealthResponse | null = null;
  let healthError: string | null = null;
  let initialEligibleCount: number | null = null;
  let profilesError: string | null = null;
  let syncStatus: IndustryProfileSyncStatusResponse | null = null;
  let syncStatusError: string | null = null;

  // Read-only context fetches only; manual synchronisation must never run on page load.
  const [healthRes, profRes, statusRes] = await Promise.allSettled([
    fetchServerReadinessHealth(),
    fetchServerReadinessIndustryProfiles({ status: "PUBLISHED", latest_only: true }),
    fetchServerReadinessSyncStatus(),
  ]);

  if (healthRes.status === "fulfilled") {
    health = healthRes.value;
  } else {
    healthError =
      healthRes.reason instanceof Error
        ? healthRes.reason.message
        : "Unable to verify Career Readiness Engine (C03) status.";
  }

  if (profRes.status === "fulfilled") {
    initialEligibleCount = profRes.value.length;
  } else {
    profilesError =
      profRes.reason instanceof Error
        ? profRes.reason.message
        : "Unable to load eligible profile count.";
  }

  if (statusRes.status === "fulfilled") {
    syncStatus = statusRes.value;
  } else {
    syncStatusError =
      statusRes.reason instanceof Error
        ? statusRes.reason.message
        : "Unable to load last synchronisation timestamp.";
  }

  return (
    <ReadinessSyncView
      health={health}
      healthError={healthError}
      initialEligibleCount={initialEligibleCount}
      profilesError={profilesError}
      syncStatus={syncStatus}
      syncStatusError={syncStatusError}
    />
  );
}
