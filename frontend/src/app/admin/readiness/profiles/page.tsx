import { requireAdmin } from "@/lib/auth";
import type { IndustryProfileItem } from "@/lib/readinessApi";
import { fetchServerReadinessIndustryProfiles } from "@/lib/readinessServer";
import type { DomainItem } from "@/lib/ssksApi";
import { fetchServerSsksDomains } from "@/lib/ssksServer";
import { ReadinessProfilesView } from "@/components/admin/readiness";

export const metadata = {
  title: "Role Profiles — Readiness Engine — Skillaro Admin",
  description: "Published C03 industry role profiles and snapshot version history.",
};

export default async function AdminReadinessProfilesPage() {
  await requireAdmin("/admin/readiness/profiles");

  let initialProfiles: IndustryProfileItem[] | undefined;
  let initialDomains: DomainItem[] = [];
  let initialError: string | null = null;

  const [profRes, domRes] = await Promise.allSettled([
    fetchServerReadinessIndustryProfiles({ status: "PUBLISHED", latest_only: true }),
    fetchServerSsksDomains(),
  ]);

  if (profRes.status === "fulfilled") {
    initialProfiles = profRes.value;
  } else {
    initialError =
      profRes.reason instanceof Error
        ? profRes.reason.message
        : "Failed to load C03 industry role profiles.";
  }

  if (domRes.status === "fulfilled") {
    initialDomains = domRes.value;
  }

  return (
    <ReadinessProfilesView
      initialProfiles={initialProfiles}
      initialDomains={initialDomains}
      initialError={initialError}
    />
  );
}
