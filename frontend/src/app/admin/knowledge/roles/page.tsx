import { requireAdmin } from "@/lib/auth";
import type {
  DomainItem,
  KnowledgeSourceItem,
  PaginatedListResult,
  RoleItem,
} from "@/lib/ssksApi";
import {
  fetchServerSsksDomains,
  fetchServerSsksRolesPage,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import { RolesManagementView } from "@/components/admin/knowledge";

export const metadata = {
  title: "Roles — Shared Knowledge — Skillaro Admin",
  description: "Manage canonical SSKS career roles, single-domain assignments, and retirement status.",
};

function formatSsrError(reason: unknown): string {
  const raw = reason instanceof Error ? reason.message : String(reason ?? "");
  if (raw.includes("(401)") || raw.includes("(403)")) {
    return "Authentication failed while loading canonical roles. Please log in again and retry.";
  }
  return raw || "Failed to load canonical roles from SSKS.";
}

export default async function AdminKnowledgeRolesPage() {
  await requireAdmin("/admin/knowledge/roles");

  let initialPage: PaginatedListResult<RoleItem> | undefined;
  let initialDomains: DomainItem[] = [];
  let initialSources: KnowledgeSourceItem[] = [];
  let initialError: string | null = null;

  const [rolesRes, domainsRes, sourcesRes] = await Promise.allSettled([
    fetchServerSsksRolesPage({ limit: DEFAULT_ADMIN_PAGE_SIZE, offset: 0 }),
    fetchServerSsksDomains(),
    fetchServerSsksSources(),
  ]);

  if (rolesRes.status === "fulfilled") {
    initialPage = rolesRes.value;
  } else {
    initialError = formatSsrError(rolesRes.reason);
  }

  if (domainsRes.status === "fulfilled") {
    initialDomains = domainsRes.value;
  }
  if (sourcesRes.status === "fulfilled") {
    initialSources = sourcesRes.value;
  }

  return (
    <RolesManagementView
      initialPage={initialPage}
      initialDomains={initialDomains}
      initialSources={initialSources}
      initialError={initialError}
    />
  );
}
