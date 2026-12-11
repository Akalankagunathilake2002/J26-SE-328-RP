"use client";

import { useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import {
  Activity,
  Briefcase,
  Building2,
  ChevronDown,
  Compass,
  ExternalLink,
  FileBadge2,
  GitBranch,
  GitPullRequest,
  History,
  Layers,
  LayoutDashboard,
  Radar,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Users,
  X,
  Boxes,
  type LucideIcon,
} from "lucide-react";

import {
  ADMIN_NAV_GROUPS,
  ADMIN_TOP_ITEMS,
  combineCandidatePendingCount,
  formatBadgeCount,
  isAdminNavItemActive,
  type AdminCountBadge,
  type AdminIconName,
  type AdminNavBadgeCounts,
  type AdminNavGroup,
} from "./navigation";

const ICON_MAP: Record<AdminIconName, LucideIcon> = {
  dashboard: LayoutDashboard,
  knowledgeOverview: Compass,
  domains: Layers,
  skills: Sparkles,
  embeddings: Activity,
  roles: Briefcase,
  relationships: GitBranch,
  candidateEntities: Boxes,
  candidateRelationships: GitPullRequest,
  readinessOverview: Activity,
  roleProfiles: FileBadge2,
  vacancyProfiles: Briefcase,
  sync: RefreshCw,
  analysisHistory: History,
  discovery: Radar,
  settings: SlidersHorizontal,
  users: Users,
  companies: Building2,
};

export interface AdminSidebarProps {
  badgeCounts?: AdminNavBadgeCounts;
  /** Legacy numeric prop preserved for direct callers. */
  pendingCount?: number;
  /** Legacy numeric prop preserved for direct callers. */
  companyPendingCount?: number;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
}

export function AdminSidebar({
  badgeCounts,
  pendingCount,
  companyPendingCount,
  mobileOpen = false,
  onCloseMobile,
}: AdminSidebarProps) {
  const pathname = usePathname() || "/admin";
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({});

  const resolvedBadges: AdminNavBadgeCounts = {
    candidateEntities: badgeCounts?.candidateEntities ?? null,
    candidateRelationships:
      badgeCounts?.candidateRelationships ??
      (typeof pendingCount === "number" ? { count: pendingCount } : null),
    companies:
      badgeCounts?.companies ??
      (typeof companyPendingCount === "number" ? { count: companyPendingCount } : null),
  };

  const combinedCandidateBadge = combineCandidatePendingCount(resolvedBadges);

  const toggleGroup = (groupId: AdminNavGroup["id"]) => {
    setCollapsedGroups((prev) => ({
      ...prev,
      [groupId]: !prev[groupId],
    }));
  };

  const renderBadge = (
    badge: AdminCountBadge | null | undefined,
    tone: "violet" | "amber" = "violet",
  ) => {
    const label = formatBadgeCount(badge);
    if (!label) return null;
    const toneClasses =
      tone === "amber"
        ? "bg-[#ffefc7] text-[#6e4500] border-[#f4dc9c]"
        : "bg-[#efe8ff] text-[#3d24b8] border-[#ddd2ff]";

    return (
      <span
        className={`inline-flex min-w-5.5 items-center justify-center rounded-full border px-1.5 py-0.5 text-[11px] font-bold leading-none ${toneClasses}`}
      >
        {label}
      </span>
    );
  };

  const navContent = (
    <div className="flex h-full flex-col bg-[#faf8f5]">
      {/* Brand header */}
      <div className="flex items-center justify-between gap-2 border-b border-[#efebe3] px-5 py-4">
        <Link
          href="/admin"
          onClick={onCloseMobile}
          className="inline-flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/25"
        >
          <Image
            src="/brand/skillaro-logo.png"
            alt="Skillaro"
            width={116}
            height={36}
            className="h-7 w-auto mix-blend-multiply"
            priority
          />
          <span className="rounded-full border border-[#ddd2ff] bg-[#f7f5ff] px-2 py-0.5 text-[10px] font-bold uppercase tracking-[0.08em] text-[#4a2fd0]">
            Admin
          </span>
        </Link>

        {onCloseMobile && (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
            className="grid size-8 place-items-center rounded-lg text-[#5a5663] hover:bg-[#efebe3] hover:text-[#141413] lg:hidden"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        )}
      </div>

      {/* Scrollable navigation */}
      <nav aria-label="Admin navigation" className="flex-1 space-y-5 overflow-y-auto px-3.5 py-4">
        <ul className="space-y-1">
          {ADMIN_TOP_ITEMS.map((item) => {
            const Icon = ICON_MAP[item.icon];
            const isActive = isAdminNavItemActive(pathname, item);
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  onClick={onCloseMobile}
                  aria-current={isActive ? "page" : undefined}
                  className={`flex items-center justify-between rounded-[12px] px-3 py-2 text-[13.5px] transition-colors ${
                    isActive
                      ? "bg-[#efe8ff] font-semibold text-[#3d24b8] ring-1 ring-[#ddd2ff]"
                      : "font-medium text-[#4a4752] hover:bg-[#efebe3]/70 hover:text-[#141413]"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon
                      className={`size-4 shrink-0 ${isActive ? "text-[#5b3df5]" : "text-[#6b6979]"}`}
                      aria-hidden="true"
                    />
                    <span>{item.label}</span>
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>

        {ADMIN_NAV_GROUPS.map((group) => {
          const isOpen = !collapsedGroups[group.id];
          const groupPanelId = `admin-nav-group-${group.id}`;
          const groupBadge =
            group.id === "candidate-reviews" ? combinedCandidateBadge : null;

          return (
            <div key={group.id} className="space-y-1">
              <button
                type="button"
                aria-expanded={isOpen}
                aria-controls={groupPanelId}
                onClick={() => toggleGroup(group.id)}
                className="flex w-full items-center justify-between rounded-[10px] px-2.5 py-1.5 text-left transition-colors hover:bg-[#efebe3]/60"
              >
                <span className="flex items-center gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-[0.1em] text-[#6b6979]">
                    {group.label}
                  </span>
                  {groupBadge && renderBadge(groupBadge, "violet")}
                </span>
                <ChevronDown
                  className={`size-3.5 text-[#8a877f] transition-transform duration-150 ${
                    isOpen ? "rotate-0" : "-rotate-90"
                  }`}
                  aria-hidden="true"
                />
              </button>

              {isOpen && (
                <ul id={groupPanelId} className="space-y-0.5 pt-0.5">
                  {group.items.map((item) => {
                    const Icon = ICON_MAP[item.icon];
                    const isActive = isAdminNavItemActive(pathname, item);
                    const itemBadge = item.badgeKey ? resolvedBadges[item.badgeKey] : null;
                    const badgeTone = item.badgeKey === "companies" ? "amber" : "violet";

                    return (
                      <li key={item.href}>
                        <Link
                          href={item.href}
                          onClick={onCloseMobile}
                          aria-current={isActive ? "page" : undefined}
                          className={`flex items-center justify-between gap-2 rounded-[12px] px-3 py-2 text-[13.5px] transition-colors ${
                            isActive
                              ? "bg-[#efe8ff] font-semibold text-[#3d24b8] ring-1 ring-[#ddd2ff]"
                              : "font-medium text-[#4a4752] hover:bg-[#efebe3]/70 hover:text-[#141413]"
                          }`}
                        >
                          <span className="flex min-w-0 items-center gap-2.5">
                            <Icon
                              className={`size-4 shrink-0 ${
                                isActive ? "text-[#5b3df5]" : "text-[#6b6979]"
                              }`}
                              aria-hidden="true"
                            />
                            <span className="truncate">{item.label}</span>
                          </span>
                          {renderBadge(itemBadge, badgeTone)}
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          );
        })}
      </nav>

      {/* Footer status & exit action */}
      <div className="mt-auto space-y-2.5 border-t border-[#efebe3] p-3.5">
        <div className="rounded-[14px] border border-[#e4dfd5] bg-white px-3.5 py-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#1d1b24]">
              <Layers className="size-3.5 text-[#5b3df5]" aria-hidden="true" />
              Control Centre
            </span>
            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#14592f]">
              <ShieldCheck className="size-3" aria-hidden="true" />
              Protected
            </span>
          </div>
          <p className="mt-0.5 text-[11px] text-[#6b6979]">
            SSKS &amp; Readiness Operations
          </p>
        </div>

        <Link
          href="/"
          onClick={onCloseMobile}
          className="flex w-full items-center justify-between rounded-[12px] border border-[#ddd7cb] bg-white px-3.5 py-2 text-xs font-semibold text-[#1d1b24] transition-colors hover:border-[#c9b8ff] hover:bg-[#f7f5ff] hover:text-[#4a2fd0]"
        >
          <span>Exit to Skillaro App</span>
          <ExternalLink className="size-3.5 shrink-0" aria-hidden="true" />
        </Link>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden w-[272px] shrink-0 border-r border-[#e4dfd5] bg-[#faf8f5] lg:block lg:h-full">
        {navContent}
      </aside>

      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Admin navigation"
        >
          <div
            className="fixed inset-0 bg-[#141413]/40 backdrop-blur-[1px]"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 h-full w-[284px] max-w-[85vw] border-r border-[#e4dfd5] bg-[#faf8f5] shadow-2xl">
            {navContent}
          </aside>
        </div>
      )}
    </>
  );
}
