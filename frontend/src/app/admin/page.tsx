import Link from "next/link";
import {
  Activity,
  ArrowRight,
  Building2,
  GitPullRequest,
  Layers,
  ShieldCheck,
  Users,
} from "lucide-react";

import { requireAdmin } from "@/lib/auth";
import { IndustryProfileSyncCard } from "@/components/admin/IndustryProfileSyncCard";
import { PageHeader, SectionHeader, StatusBadge, buttonClasses } from "@/components/admin/ui";

export const metadata = {
  title: "Admin Control Centre — Skillaro",
  description: "Skillaro administration control centre entry point.",
};

const WORKSPACES = [
  {
    title: "Shared Knowledge",
    description:
      "Govern canonical domains, career roles, skills taxonomy, aliases, and verified semantic relationships.",
    href: "/admin/knowledge",
    actionLabel: "Open Knowledge Workspace",
    icon: Layers,
    badge: "SSKS",
    tone: "violet" as const,
    secondaryLinks: [
      { label: "Skills", href: "/admin/knowledge/skills" },
      { label: "Roles", href: "/admin/knowledge/roles" },
      { label: "Relationships", href: "/admin/knowledge/relationships" },
      { label: "Domains", href: "/admin/knowledge/domains" },
    ],
  },
  {
    title: "Candidate Reviews",
    description:
      "Inspect incoming skill and role proposals with full provenance, or verify candidate graph relationships.",
    href: "/admin/candidates/entities",
    actionLabel: "Review Candidate Entities",
    icon: GitPullRequest,
    badge: "Governance",
    tone: "warning" as const,
    secondaryLinks: [
      { label: "Candidate Entities", href: "/admin/candidates/entities" },
      { label: "Candidate Relationships", href: "/admin/candidates" },
    ],
  },
  {
    title: "Readiness Engine",
    description:
      "Oversee Career Readiness Engine (C03) profile catalogues, run synchronisations, and manage persistent configuration.",
    href: "/admin/readiness",
    actionLabel: "Open Readiness Console",
    icon: Activity,
    badge: "C03",
    tone: "blue" as const,
    secondaryLinks: [
      { label: "Role Profiles", href: "/admin/readiness/profiles/roles" },
      { label: "Vacancy Profiles", href: "/admin/readiness/profiles/vacancies" },
      { label: "Synchronisation", href: "/admin/readiness/sync" },
      { label: "Settings", href: "/admin/readiness/settings" },
    ],
  },
];

export default async function AdminDashboardPage() {
  await requireAdmin("/admin");

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Administration Console"
        title={
          <>
            Skillaro <em className="text-[#5b3df5]">Control Centre</em>
          </>
        }
        description="Manage canonical skill knowledge, review taxonomy candidate proposals, oversee readiness operations, and administer platform access."
        actions={
          <Link
            href="/admin/candidates/entities"
            className={buttonClasses({ variant: "primary", size: "md" })}
          >
            <span>Open Candidate Queue</span>
            <ArrowRight className="size-4" aria-hidden="true" />
          </Link>
        }
      />

      {/* Core Control Centre Modules */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {WORKSPACES.map((space) => {
          const Icon = space.icon;
          return (
            <div
              key={space.title}
              className="flex flex-col justify-between rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] transition-colors hover:border-[#c9b8ff]"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="grid size-10 place-items-center rounded-xl border border-[#ddd2ff] bg-[#f7f5ff] text-[#5b3df5]">
                    <Icon className="size-5" aria-hidden="true" />
                  </div>
                  <StatusBadge tone={space.tone} label={space.badge} />
                </div>

                <h2 className="mt-4 font-editorial text-xl font-semibold text-[#141413]">
                  {space.title}
                </h2>
                <p className="mt-1.5 text-sm leading-relaxed text-[#5a5663]">
                  {space.description}
                </p>

                <div className="mt-4 flex flex-wrap gap-1.5">
                  {space.secondaryLinks.map((sub) => (
                    <Link
                      key={sub.href}
                      href={sub.href}
                      className="rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-1 text-xs font-medium text-[#4a4752] transition-colors hover:border-[#c9b8ff] hover:bg-[#f7f5ff] hover:text-[#4a2fd0]"
                    >
                      {sub.label}
                    </Link>
                  ))}
                </div>
              </div>

              <div className="mt-5 border-t border-[#efebe3] pt-4">
                <Link
                  href={space.href}
                  className={buttonClasses({
                    variant: "secondary",
                    size: "md",
                    className: "w-full justify-between",
                  })}
                >
                  <span>{space.actionLabel}</span>
                  <ArrowRight className="size-4 text-[#5b3df5]" aria-hidden="true" />
                </Link>
              </div>
            </div>
          );
        })}
      </section>

      {/* Platform Administration Quick Links */}
      <section className="rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] sm:p-6">
        <SectionHeader
          title="Platform Administration"
          description="Manage Skillaro user accounts, role assignments, and employer verification."
        />
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Link
            href="/admin/users"
            className="group flex items-center justify-between rounded-[14px] border border-[#e4dfd5] bg-[#faf8f5] p-4 transition-colors hover:border-[#c9b8ff] hover:bg-[#f7f5ff]"
          >
            <div className="flex items-center gap-3">
              <div className="grid size-9 place-items-center rounded-xl border border-[#e4dfd5] bg-white text-[#5b3df5]">
                <Users className="size-4" aria-hidden="true" />
              </div>
              <div>
                <p className="text-sm font-semibold text-[#141413]">Users &amp; Roles</p>
                <p className="text-xs text-[#5a5663]">Accounts, role access, and password resets</p>
              </div>
            </div>
            <ArrowRight className="size-4 text-[#8a877f] transition-transform group-hover:translate-x-0.5 group-hover:text-[#5b3df5]" aria-hidden="true" />
          </Link>

          <Link
            href="/admin/companies"
            className="group flex items-center justify-between rounded-[14px] border border-[#e4dfd5] bg-[#faf8f5] p-4 transition-colors hover:border-[#c9b8ff] hover:bg-[#f7f5ff]"
          >
            <div className="flex items-center gap-3">
              <div className="grid size-9 place-items-center rounded-xl border border-[#e4dfd5] bg-white text-[#5b3df5]">
                <Building2 className="size-4" aria-hidden="true" />
              </div>
              <div>
                <p className="text-sm font-semibold text-[#141413]">Company Verification</p>
                <p className="text-xs text-[#5a5663]">Verify employer profiles before job posts go live</p>
              </div>
            </div>
            <ArrowRight className="size-4 text-[#8a877f] transition-transform group-hover:translate-x-0.5 group-hover:text-[#5b3df5]" aria-hidden="true" />
          </Link>
        </div>

        <div className="mt-4 flex items-center gap-2 text-xs text-[#6b6979]">
          <ShieldCheck className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
          <span>All administrative actions require an active admin session.</span>
        </div>
      </section>

      <IndustryProfileSyncCard />
    </div>
  );
}
