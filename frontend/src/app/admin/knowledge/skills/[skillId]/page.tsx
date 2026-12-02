import { requireAdmin } from "@/lib/auth";
import type {
  DomainItem,
  KnowledgeSourceItem,
  SkillAliasItem,
  SkillExternalIdItem,
  SkillItem,
  SkillRelationshipItem,
} from "@/lib/ssksApi";
import {
  SsksServerHttpError,
  fetchServerSsksDomains,
  fetchServerSsksSkillAliases,
  fetchServerSsksSkillById,
  fetchServerSsksSkillDomains,
  fetchServerSsksSkillExternalIds,
  fetchServerSsksSkillRelationships,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { SkillProfileView } from "@/components/admin/knowledge/SkillProfileView";

type Params = Promise<{ skillId: string }>;
type SearchParams = Promise<{ from?: string | string[] }>;

export default async function AdminSkillProfilePage({
  params,
  searchParams,
}: {
  params: Params;
  searchParams?: SearchParams;
}) {
  const { skillId } = await params;
  const decodedId = decodeURIComponent(skillId);
  await requireAdmin(`/admin/knowledge/skills/${encodeURIComponent(decodedId)}`);

  const sp = searchParams ? await searchParams : {};
  const backQuery = typeof sp.from === "string" ? sp.from : "";

  let skill: SkillItem | null = null;
  let assignedDomains: DomainItem[] = [];
  let allDomains: DomainItem[] = [];
  let aliases: SkillAliasItem[] = [];
  let externalIds: SkillExternalIdItem[] = [];
  let outgoing: SkillRelationshipItem[] = [];
  let incoming: SkillRelationshipItem[] = [];
  let sources: KnowledgeSourceItem[] = [];
  const counterpartNames: Record<string, string> = {};
  let initialError: string | null = null;

  try {
    const [sk, doms, allDoms, als, exts, rels, srcs] = await Promise.all([
      fetchServerSsksSkillById(decodedId),
      fetchServerSsksSkillDomains(decodedId),
      fetchServerSsksDomains(),
      fetchServerSsksSkillAliases(decodedId),
      fetchServerSsksSkillExternalIds(decodedId),
      fetchServerSsksSkillRelationships(decodedId),
      fetchServerSsksSources(),
    ]);
    skill = sk;
    assignedDomains = doms;
    allDomains = allDoms;
    aliases = als;
    externalIds = exts;
    outgoing = rels.outgoing;
    incoming = rels.incoming;
    sources = srcs;

    const counterpartIds = Array.from(
      new Set([
        ...outgoing.map((r) => r.target_skill_id),
        ...incoming.map((r) => r.source_skill_id),
      ]),
    );
    const resolved = await Promise.allSettled(
      counterpartIds.map((id) => fetchServerSsksSkillById(id)),
    );
    for (const r of resolved) {
      if (r.status === "fulfilled" && r.value) {
        counterpartNames[r.value.skill_id] = r.value.preferred_name;
      }
    }
  } catch (err) {
    if (err instanceof SsksServerHttpError && err.status === 404) {
      initialError = `Canonical skill "${decodedId}" does not exist in SSKS.`;
    } else {
      initialError = err instanceof Error ? err.message : "Failed to load canonical skill profile.";
    }
  }

  return (
    <SkillProfileView
      skillId={decodedId}
      initialSkill={skill}
      initialDomains={assignedDomains}
      allDomains={allDomains}
      initialAliases={aliases}
      initialExternalIds={externalIds}
      initialOutgoing={outgoing}
      initialIncoming={incoming}
      initialCounterpartNames={counterpartNames}
      sources={sources}
      backQuery={backQuery}
      initialError={initialError}
    />
  );
}
