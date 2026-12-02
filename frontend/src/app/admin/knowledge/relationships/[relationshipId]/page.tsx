import { requireAdmin } from "@/lib/auth";
import type { KnowledgeSourceItem, SkillItem, SkillRelationshipItem } from "@/lib/ssksApi";
import {
  SsksServerHttpError,
  fetchServerSsksRelationshipById,
  fetchServerSsksSkillById,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { RelationshipDetailView } from "@/components/admin/knowledge/RelationshipDetailView";

type Params = Promise<{ relationshipId: string }>;
type SearchParams = Promise<{ from?: string | string[] }>;

export default async function AdminRelationshipDetailPage({
  params,
  searchParams,
}: {
  params: Params;
  searchParams?: SearchParams;
}) {
  const { relationshipId } = await params;
  const decodedId = decodeURIComponent(relationshipId);
  await requireAdmin(`/admin/knowledge/relationships/${encodeURIComponent(decodedId)}`);

  const sp = searchParams ? await searchParams : {};
  const backQuery = typeof sp.from === "string" ? sp.from : "";

  let rel: SkillRelationshipItem | null = null;
  let sourceSkill: SkillItem | null = null;
  let targetSkill: SkillItem | null = null;
  let sources: KnowledgeSourceItem[] = [];
  let initialError: string | null = null;

  try {
    const [fetchedRel, fetchedSources] = await Promise.all([
      fetchServerSsksRelationshipById(decodedId),
      fetchServerSsksSources(),
    ]);
    rel = fetchedRel;
    sources = fetchedSources;

    if (rel) {
      const [sRes, tRes] = await Promise.allSettled([
        fetchServerSsksSkillById(rel.source_skill_id),
        fetchServerSsksSkillById(rel.target_skill_id),
      ]);
      if (sRes.status === "fulfilled") sourceSkill = sRes.value;
      if (tRes.status === "fulfilled") targetSkill = tRes.value;
    }
  } catch (err) {
    if (err instanceof SsksServerHttpError && err.status === 404) {
      initialError = `Skill relationship "${decodedId}" does not exist in SSKS.`;
    } else {
      initialError = err instanceof Error ? err.message : "Failed to load relationship details.";
    }
  }

  return (
    <RelationshipDetailView
      relationshipId={decodedId}
      initialRelationship={rel}
      initialSourceSkill={sourceSkill}
      initialTargetSkill={targetSkill}
      sources={sources}
      backQuery={backQuery}
      initialError={initialError}
    />
  );
}
