import { requireAdmin } from "@/lib/auth";
import type {
  DomainItem,
  KnowledgeSourceItem,
  PaginatedListResult,
  SkillItem,
} from "@/lib/ssksApi";
import {
  fetchServerSsksDomains,
  fetchServerSsksSkillsPage,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import { SkillsManagementView } from "@/components/admin/knowledge";

export const metadata = {
  title: "Skills — Shared Knowledge — Skillaro Admin",
  description: "Manage canonical SSKS skills, classifications, details, and retirement status.",
};

function formatSsrError(reason: unknown): string {
  const raw = reason instanceof Error ? reason.message : String(reason ?? "");
  if (raw.includes("(401)") || raw.includes("(403)")) {
    return "Authentication failed while loading canonical skills. Please log in again and retry.";
  }
  return raw || "Failed to load canonical skills from SSKS.";
}

export default async function AdminKnowledgeSkillsPage() {
  await requireAdmin("/admin/knowledge/skills");

  let initialPage: PaginatedListResult<SkillItem> | undefined;
  let initialDomains: DomainItem[] = [];
  let initialSources: KnowledgeSourceItem[] = [];
  let initialError: string | null = null;

  const [skillsRes, domainsRes, sourcesRes] = await Promise.allSettled([
    fetchServerSsksSkillsPage({ limit: DEFAULT_ADMIN_PAGE_SIZE, offset: 0 }),
    fetchServerSsksDomains(),
    fetchServerSsksSources(),
  ]);

  if (skillsRes.status === "fulfilled") {
    initialPage = skillsRes.value;
  } else {
    initialError = formatSsrError(skillsRes.reason);
  }

  if (domainsRes.status === "fulfilled") {
    initialDomains = domainsRes.value;
  }
  if (sourcesRes.status === "fulfilled") {
    initialSources = sourcesRes.value;
  }

  return (
    <SkillsManagementView
      initialPage={initialPage}
      initialDomains={initialDomains}
      initialSources={initialSources}
      initialError={initialError}
    />
  );
}
