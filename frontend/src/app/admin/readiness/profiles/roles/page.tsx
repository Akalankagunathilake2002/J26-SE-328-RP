import { requireAdmin } from "@/lib/auth";
import type { IndustryProfileItem } from "@/lib/readinessApi";
import { fetchServerReadinessIndustryProfiles } from "@/lib/readinessServer";
import type { DomainItem } from "@/lib/ssksApi";
import { fetchServerSsksDomains } from "@/lib/ssksServer";
import { ReadinessProfilesView } from "@/components/admin/readiness";

export const metadata = {
  title: "Role Profiles — Readiness Engine — Skillaro Admin",
  description:
    "Published industry role profiles synchronised for Career Readiness Engine (C03) assessments.",
};

export default async function AdminReadinessRoleProfilesPage() {
  await requireAdmin("/admin/readiness/profiles/roles");

  let initialProfiles: IndustryProfileItem[] | undefined;
  let initialDomains: DomainItem[] = [];
  let initialError: string | null = null;

  const [profRes, domRes] = await Promise.allSettled([
    fetchServerReadinessIndustryProfiles({
      profile_type: "ROLE",
      status: "PUBLISHED",
      latest_only: true,
    }),
    fetchServerSsksDomains(),
  ]);

  if (profRes.status === "fulfilled") {
    initialProfiles = profRes.value;
  } else {
    initialError =
      profRes.reason instanceof Error
        ? profRes.reason.message
        : "Failed to load industry role profiles from the Career Readiness Engine (C03).";
  }

  if (domRes.status === "fulfilled") {
    initialDomains = domRes.value;
  }

  return (
    <ReadinessProfilesView
      profileType="ROLE"
      initialProfiles={initialProfiles}
      initialDomains={initialDomains}
      initialError={initialError}
    />
  );
}
