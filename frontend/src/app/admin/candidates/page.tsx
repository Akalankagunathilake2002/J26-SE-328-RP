import { requireAdmin } from "@/lib/auth";
import type {
  CandidateRelationshipItem,
  KnowledgeSourceItem,
  PaginatedListResult,
} from "@/lib/ssksApi";
import {
  fetchServerSsksCandidateRelationshipsPage,
  fetchServerSsksSkillById,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import { AdminCandidatesView } from "@/components/admin/AdminCandidatesView";

export const metadata = {
  title: "Candidate Relationship Reviews — Skillaro Admin",
  description: "Review, refine, approve, and reject proposed canonical skill relationships.",
};

function formatSsrError(reason: unknown): string {
  const raw = reason instanceof Error ? reason.message : String(reason ?? "");
  if (raw.includes("(401)")) {
    return "SSKS SSR request failed (401): authentication required. Please log in again.";
  }
  if (raw.includes("(403)")) {
    return "SSKS SSR request failed (403): permission denied to inspect candidate relationships.";
  }
  return raw || "Failed to load candidate relationships from SSKS.";
}

export default async function AdminCandidatesPage() {
  const user = await requireAdmin("/admin/candidates");

  let initialPage: PaginatedListResult<CandidateRelationshipItem> | undefined = undefined;
  let initialSources: KnowledgeSourceItem[] = [];
  let initialError: string | null = null;
  const initialSkillNames: Record<string, string> = {};

  const [relRes, srcRes] = await Promise.allSettled([
    fetchServerSsksCandidateRelationshipsPage({
      review_status: "PENDING",
      limit: DEFAULT_ADMIN_PAGE_SIZE,
      offset: 0,
    }),
    fetchServerSsksSources(),
  ]);

  if (relRes.status === "fulfilled") {
    initialPage = relRes.value;
    const uniqueSkillIds = Array.from(
      new Set(
        relRes.value.items.flatMap((rel) => [rel.source_skill_id, rel.target_skill_id]),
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
    initialError = formatSsrError(relRes.reason);
  }

  if (srcRes.status === "fulfilled") {
    initialSources = srcRes.value;
  }

  return (
    <AdminCandidatesView
      initialPage={initialPage}
      initialSkillNames={initialSkillNames}
      initialSources={initialSources}
      initialError={initialError}
      reviewerId={user.id || user.email || "admin-reviewer"}
    />
  );
}
