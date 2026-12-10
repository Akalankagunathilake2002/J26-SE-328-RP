import Link from "next/link";
import { ArrowRight, Briefcase, Compass, RefreshCw } from "lucide-react";

import { requireAdmin } from "@/lib/auth";
import { fetchServerReadinessIndustryProfiles } from "@/lib/readinessServer";
import { PageHeader, buttonClasses } from "@/components/admin/ui";

export const metadata = {
  title: "Profile Catalogues — Readiness Engine — Skillaro Admin",
  description:
    "Choose between Role Profiles and Vacancy Profiles imported into the Career Readiness Engine (C03).",
};

export default async function AdminReadinessProfilesPage() {
  await requireAdmin("/admin/readiness/profiles");

  const [rolesRes, vacanciesRes] = await Promise.allSettled([
    fetchServerReadinessIndustryProfiles({
      profile_type: "ROLE",
      status: "PUBLISHED",
      latest_only: true,
    }),
    fetchServerReadinessIndustryProfiles({
      profile_type: "VACANCY",
      status: "PUBLISHED",
      latest_only: true,
    }),
  ]);

  const roleCount = rolesRes.status === "fulfilled" ? rolesRes.value.length : null;
  const vacancyCount = vacanciesRes.status === "fulfilled" ? vacanciesRes.value.length : null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Readiness Engine"
        breadcrumbs={[
          { label: "Admin", href: "/admin" },
          { label: "Readiness Engine", href: "/admin/readiness" },
          { label: "Profile Catalogues" },
        ]}
        title={
          <>
            Industry Profile <em className="text-[#5b3df5]">Catalogues</em>
          </>
        }
        description="Industry role profiles and company vacancy profiles are managed separately. Select a catalogue below to inspect latest published versions, requirements, and historical snapshots."
        actions={
          <Link
            href="/admin/readiness/sync"
            className={buttonClasses({ variant: "secondary", size: "sm" })}
          >
            <RefreshCw className="size-3.5" aria-hidden="true" />
            <span>Synchronise Profiles</span>
          </Link>
        }
      />

      <div className="grid gap-5 md:grid-cols-2">
        <Link
          href="/admin/readiness/profiles/roles"
          className="group rounded-2xl border border-[#e4dfd5] bg-white p-6 transition hover:border-[#5b3df5]/45 hover:shadow-sm"
        >
          <div className="flex items-start justify-between gap-4">
            <div className="flex size-11 items-center justify-center rounded-xl bg-[#ede8fd] text-[#5b3df5]">
              <Compass className="size-5" aria-hidden="true" />
            </div>
            <span className="rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-3 py-1 text-xs font-semibold text-[#17141f]">
              {roleCount === null ? "Status unavailable" : `${roleCount} eligible`}
            </span>
          </div>
          <h2 className="mt-4 font-[family-name:var(--font-fraunces)] text-xl font-bold text-[#17141f]">
            Role Profiles
          </h2>
          <p className="mt-1.5 text-sm leading-relaxed text-[#6f687a]">
            Aggregated industry role benchmarks authored in Job Market Intelligence (C01) and
            imported as immutable assessment snapshots for the Career Readiness Engine (C03).
          </p>
          <span className="mt-4 inline-flex items-center gap-1.5 text-xs font-semibold text-[#5b3df5] group-hover:underline">
            Open Role Profile Catalogue
            <ArrowRight className="size-3.5" aria-hidden="true" />
          </span>
        </Link>

        <Link
          href="/admin/readiness/profiles/vacancies"
          className="group rounded-2xl border border-[#e4dfd5] bg-white p-6 transition hover:border-[#5b3df5]/45 hover:shadow-sm"
        >
          <div className="flex items-start justify-between gap-4">
            <div className="flex size-11 items-center justify-center rounded-xl bg-[#ede8fd] text-[#5b3df5]">
              <Briefcase className="size-5" aria-hidden="true" />
            </div>
            <span className="rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-3 py-1 text-xs font-semibold text-[#17141f]">
              {vacancyCount === null ? "Status unavailable" : `${vacancyCount} eligible`}
            </span>
          </div>
          <h2 className="mt-4 font-[family-name:var(--font-fraunces)] text-xl font-bold text-[#17141f]">
            Vacancy Profiles
          </h2>
          <p className="mt-1.5 text-sm leading-relaxed text-[#6f687a]">
            Company-specific vacancy profiles published through Job Market Intelligence (C01) for
            targeted readiness assessments and candidate discovery.
          </p>
          <span className="mt-4 inline-flex items-center gap-1.5 text-xs font-semibold text-[#5b3df5] group-hover:underline">
            Open Vacancy Profile Catalogue
            <ArrowRight className="size-3.5" aria-hidden="true" />
          </span>
        </Link>
      </div>
    </div>
  );
}
