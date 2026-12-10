import { requireAdmin } from "@/lib/auth";
import type {
  KnowledgeSourceItem,
  PaginatedListResult,
  SkillRelationshipItem,
} from "@/lib/ssksApi";
import {
  fetchServerSsksRelationshipsPage,
  fetchServerSsksSkillById,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import { RelationshipsManagementView } from "@/components/admin/knowledge";

export const metadata = {
  title: "Relationships — Shared Knowledge — Skillaro Admin",
  description: "Manage canonical skill-to-skill ontology relationships in SSKS.",
};

function formatSsrError(reason: unknown): string {
  const raw = reason instanceof Error ? reason.message : String(reason ?? "");
  if (raw.includes("(401)") || raw.includes("(403)")) {
    return "Authentication failed while loading skill relationships. Please log in again and retry.";
  }
  return raw || "Failed to load canonical skill relationships from SSKS.";
}

export default async function AdminKnowledgeRelationshipsPage() {
  await requireAdmin("/admin/knowledge/relationships");

  let initialPage: PaginatedListResult<SkillRelationshipItem> | undefined;
  let initialSources: KnowledgeSourceItem[] = [];
  let initialError: string | null = null;
  const initialSkillNames: Record<string, string> = {};

  const [relsRes, sourcesRes] = await Promise.allSettled([
    fetchServerSsksRelationshipsPage({ limit: DEFAULT_ADMIN_PAGE_SIZE, offset: 0 }),
    fetchServerSsksSources(),
  ]);

  if (relsRes.status === "fulfilled") {
    initialPage = relsRes.value;
    const uniqueSkillIds = Array.from(
      new Set(
        relsRes.value.items.flatMap((rel) => [rel.source_skill_id, rel.target_skill_id]),
      ),
    ).slice(0, 30);

    if (uniqueSkillIds.length > 0) {
      const skillLookups = await Promise.allSettled(
        uniqueSkillIds.map((id) => fetchServerSsksSkillById(id)),
      );
      skillLookups.forEach((res, idx) => {
        if (res.status === "fulfilled" && res.value) {
          initialSkillNames[uniqueSkillIds[idx]] = res.value.preferred_name;
        }
      });
    }
  } else {
    initialError = formatSsrError(relsRes.reason);
  }

  if (sourcesRes.status === "fulfilled") {
    initialSources = sourcesRes.value;
  }

  return (
    <RelationshipsManagementView
      initialPage={initialPage}
      initialSkillNames={initialSkillNames}
      initialSources={initialSources}
      initialError={initialError}
    />
  );
}
