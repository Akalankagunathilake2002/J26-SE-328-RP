import { requireAdmin } from "@/lib/auth";
import type {
  CandidateEntityItem,
  CandidateRelationshipItem,
  DomainItem,
  KnowledgeSourceItem,
  SkillItem,
} from "@/lib/ssksApi";
import {
  fetchServerSsksCandidateEntities,
  fetchServerSsksCandidateRelationships,
  fetchServerSsksDomains,
  fetchServerSsksSkillsBatch,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { AdminCandidatesView } from "@/components/admin/AdminCandidatesView";

export const metadata = {
  title: "Candidate Management — Skillaro Admin",
  description: "Review, approve, and reject proposed skill relationships and entity submissions.",
};

type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;

export default async function AdminCandidatesPage({
  searchParams,
}: {
  searchParams?: SearchParams;
}) {
  const user = await requireAdmin("/admin/candidates");
  const params = searchParams ? await searchParams : {};
  const tabParam = Array.isArray(params.tab) ? params.tab[0] : params.tab;
  const initialTab = tabParam === "entities" ? "ENTITIES" : "RELATIONSHIPS";

  let candidates: CandidateRelationshipItem[] = [];
  let skills: SkillItem[] = [];
  let entityCandidates: CandidateEntityItem[] | undefined = undefined;
  let entityCandidatesError: string | null = null;
  let domains: DomainItem[] = [];
  let sources: KnowledgeSourceItem[] = [];

  const [relRes, skillsRes, entRes, domRes, srcRes] = await Promise.allSettled([
    fetchServerSsksCandidateRelationships({ limit: 500 }),
    fetchServerSsksSkillsBatch(500),
    fetchServerSsksCandidateEntities({ review_status: "PENDING", limit: 25, offset: 0 }),
    fetchServerSsksDomains("ACTIVE"),
    fetchServerSsksSources(),
  ]);

  if (relRes.status === "fulfilled") candidates = relRes.value;
  if (skillsRes.status === "fulfilled") skills = skillsRes.value;
  if (entRes.status === "fulfilled") {
    entityCandidates = entRes.value;
  } else {
    entityCandidatesError =
      entRes.reason instanceof Error
        ? entRes.reason.message
        : "Failed to load candidate entities from SSKS.";
  }
  if (domRes.status === "fulfilled") domains = domRes.value;
  if (srcRes.status === "fulfilled") sources = srcRes.value;

  return (
    <AdminCandidatesView
      initialCandidates={candidates}
      initialSkills={skills}
      initialEntityCandidates={entityCandidates}
      initialEntityCandidatesError={entityCandidatesError}
      initialDomains={domains}
      initialSources={sources}
      initialTab={initialTab}
      reviewerId={user.id || user.email || "admin-reviewer"}
    />
  );
}
