export interface AdminCountBadge {
  count: number;
  capped?: boolean;
}

export interface AdminNavBadgeCounts {
  candidateEntities?: AdminCountBadge | null;
  candidateRelationships?: AdminCountBadge | null;
  companies?: AdminCountBadge | null;
}

export type AdminBadgeKey = keyof AdminNavBadgeCounts;

export type AdminIconName =
  | "dashboard"
  | "knowledgeOverview"
  | "domains"
  | "skills"
  | "embeddings"
  | "roles"
  | "relationships"
  | "candidateEntities"
  | "candidateRelationships"
  | "readinessOverview"
  | "roleProfiles"
  | "vacancyProfiles"
  | "sync"
  | "analysisHistory"
  | "discovery"
  | "settings"
  | "users"
  | "companies";

export interface AdminNavItem {
  href: string;
  label: string;
  description: string;
  icon: AdminIconName;
  exact?: boolean;
  badgeKey?: AdminBadgeKey;
}

export interface AdminNavGroup {
  id: "shared-knowledge" | "candidate-reviews" | "readiness-engine" | "platform";
  label: string;
  description: string;
  items: AdminNavItem[];
}

export const ADMIN_TOP_ITEMS: AdminNavItem[] = [
  {
    href: "/admin",
    label: "Overview",
    description: "Control centre summary and operational shortcuts",
    icon: "dashboard",
    exact: true,
  },
];

export const ADMIN_NAV_GROUPS: AdminNavGroup[] = [
  {
    id: "shared-knowledge",
    label: "Shared Knowledge",
    description: "Canonical taxonomy, roles, and graph links",
    items: [
      {
        href: "/admin/knowledge",
        label: "Overview",
        description: "Domains, taxonomy workspace, and quick inspection",
        icon: "knowledgeOverview",
        exact: true,
      },
      {
        href: "/admin/knowledge/skills",
        label: "Skills",
        description: "Canonical skills, aliases, domains, and external IDs",
        icon: "skills",
      },
      {
        href: "/admin/knowledge/roles",
        label: "Roles",
        description: "Canonical roles, domain mappings, and metadata",
        icon: "roles",
      },
      {
        href: "/admin/knowledge/relationships",
        label: "Relationships",
        description: "Verified semantic relationships between skills",
        icon: "relationships",
      },
      {
        href: "/admin/knowledge/domains",
        label: "Domains",
        description: "Canonical industry domains and lifecycle status",
        icon: "domains",
      },
      {
        href: "/admin/knowledge/embeddings",
        label: "Embeddings",
        description: "Canonical skill embedding sync status, retries, and regeneration",
        icon: "embeddings",
      },
    ],
  },
  {
    id: "candidate-reviews",
    label: "Candidate Reviews",
    description: "Incoming taxonomy and relationship proposals",
    items: [
      {
        href: "/admin/candidates/entities",
        label: "Candidate Entities",
        description: "Review proposed skills and roles from pipeline runs",
        icon: "candidateEntities",
        badgeKey: "candidateEntities",
      },
      {
        href: "/admin/candidates",
        label: "Candidate Relationships",
        description: "Review and verify proposed skill relationships",
        icon: "candidateRelationships",
        exact: true,
        badgeKey: "candidateRelationships",
      },
    ],
  },
  {
    id: "readiness-engine",
    label: "Readiness Engine",
    description: "Industry profiles, synchronisation, analyses, discovery, and settings",
    items: [
      {
        href: "/admin/readiness",
        label: "Overview",
        description: "Career Readiness Engine (C03) service status and catalogue summary",
        icon: "readinessOverview",
        exact: true,
      },
      {
        href: "/admin/readiness/profiles/roles",
        label: "Role Profiles",
        description: "Industry role assessment profiles imported from Job Market Intelligence (C01)",
        icon: "roleProfiles",
      },
      {
        href: "/admin/readiness/profiles/vacancies",
        label: "Vacancy Profiles",
        description: "Employer vacancy assessment profiles imported from Job Market Intelligence (C01)",
        icon: "vacancyProfiles",
      },
      {
        href: "/admin/readiness/sync",
        label: "Synchronisation",
        description: "Import eligible published profiles into the Career Readiness Engine (C03)",
        icon: "sync",
      },
      {
        href: "/admin/readiness/analyses",
        label: "Analysis History",
        description: "Executed student readiness assessments",
        icon: "analysisHistory",
      },
      {
        href: "/admin/readiness/discovery",
        label: "Discovery",
        description: "Candidate discovery activity associated with readiness assessments",
        icon: "discovery",
      },
      {
        href: "/admin/readiness/settings",
        label: "Settings",
        description: "Persistent scoring and candidate discovery configuration",
        icon: "settings",
      },
    ],
  },
  {
    id: "platform",
    label: "Platform",
    description: "Accounts and employer verification",
    items: [
      {
        href: "/admin/users",
        label: "Users",
        description: "Manage accounts, roles, and password resets",
        icon: "users",
      },
      {
        href: "/admin/companies",
        label: "Companies",
        description: "Verify employer accounts publishing job listings",
        icon: "companies",
        badgeKey: "companies",
      },
    ],
  },
];

function normalizePath(pathname: string): string {
  if (!pathname) return "/admin";
  return pathname.length > 1 && pathname.endsWith("/") ? pathname.slice(0, -1) : pathname;
}

/** Matches an admin route cleanly without leaking parent paths onto child sections. */
export function isAdminNavItemActive(
  pathname: string,
  item: Pick<AdminNavItem, "href" | "exact">,
): boolean {
  const current = normalizePath(pathname);
  const target = normalizePath(item.href);
  if (item.exact) {
    return current === target;
  }
  return current === target || current.startsWith(`${target}/`);
}

export interface AdminRouteContext {
  sectionLabel: string;
  pageLabel: string;
  description: string;
  groupId: AdminNavGroup["id"] | null;
}

/** Resolves the current header section and page context from the URL pathname. */
export function resolveAdminRouteContext(pathname: string): AdminRouteContext {
  for (const item of ADMIN_TOP_ITEMS) {
    if (isAdminNavItemActive(pathname, item)) {
      return {
        sectionLabel: "Control Centre",
        pageLabel: item.label,
        description: item.description,
        groupId: null,
      };
    }
  }

  for (const group of ADMIN_NAV_GROUPS) {
    for (const item of group.items) {
      if (isAdminNavItemActive(pathname, item)) {
        return {
          sectionLabel: group.label,
          pageLabel: item.label,
          description: item.description,
          groupId: group.id,
        };
      }
    }
  }

  if (normalizePath(pathname) === "/admin/readiness/profiles") {
    return {
      sectionLabel: "Readiness Engine",
      pageLabel: "Profile Catalogues",
      description: "Choose between Role Profiles and Vacancy Profiles imported into the Career Readiness Engine (C03).",
      groupId: "readiness-engine",
    };
  }

  return {
    sectionLabel: "Control Centre",
    pageLabel: "Admin Portal",
    description: "Skillaro knowledge, candidate governance, and readiness operations",
    groupId: null,
  };
}

/** Formats a backend-verified badge count, returning null when unavailable or zero. */
export function formatBadgeCount(badge?: AdminCountBadge | null): string | null {
  if (!badge || !Number.isFinite(badge.count) || badge.count <= 0) {
    return null;
  }
  return badge.capped ? `${badge.count}+` : String(badge.count);
}

/** Combines candidate entity and relationship counts only when at least one reliable value exists. */
export function combineCandidatePendingCount(
  badgeCounts?: AdminNavBadgeCounts,
): AdminCountBadge | null {
  const ent = badgeCounts?.candidateEntities;
  const rel = badgeCounts?.candidateRelationships;
  if (!ent && !rel) return null;

  const count = (ent?.count ?? 0) + (rel?.count ?? 0);
  if (count <= 0) return null;
  return {
    count,
    capped: Boolean(ent?.capped || rel?.capped),
  };
}
