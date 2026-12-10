import { requireAdmin } from "@/lib/auth";
import type { ReadinessHealthResponse } from "@/lib/readinessApi";
import {
  fetchServerReadinessHealth,
  fetchServerReadinessIndustryProfiles,
} from "@/lib/readinessServer";
import { ReadinessSyncView } from "@/components/admin/readiness";

export const metadata = {
  title: "Synchronisation — Readiness Engine — Skillaro Admin",
  description: "Manual C01-to-C03 profile synchronisation and operational visibility.",
};

export default async function AdminReadinessSyncPage() {
  await requireAdmin("/admin/readiness/sync");

  let health: ReadinessHealthResponse | null = null;
  let healthError: string | null = null;
  let initialEligibleCount: number | null = null;
  let profilesError: string | null = null;

  // Read-only context fetches only; manual synchronisation must never run on page load.
  const [healthRes, profRes] = await Promise.allSettled([
    fetchServerReadinessHealth(),
    fetchServerReadinessIndustryProfiles({ status: "PUBLISHED", latest_only: true }),
  ]);

  if (healthRes.status === "fulfilled") {
    health = healthRes.value;
  } else {
    healthError =
      healthRes.reason instanceof Error
        ? healthRes.reason.message
        : "Failed to check C03 Readiness Engine health.";
  }

  if (profRes.status === "fulfilled") {
    initialEligibleCount = profRes.value.length;
  } else {
    profilesError =
      profRes.reason instanceof Error
        ? profRes.reason.message
        : "Failed to load current C03 eligible profile count.";
  }

  return (
    <ReadinessSyncView
      health={health}
      healthError={healthError}
      initialEligibleCount={initialEligibleCount}
      profilesError={profilesError}
    />
  );
}
