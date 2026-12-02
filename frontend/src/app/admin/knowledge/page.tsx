import { requireAdmin } from "@/lib/auth";
import type {
  DomainItem,
  KnowledgeSourceItem,
  RoleItem,
  SkillItem,
  SkillRelationshipItem,
} from "@/lib/ssksApi";
import {
  fetchServerSsksDomains,
  fetchServerSsksRelationshipsAll,
  fetchServerSsksRolesAll,
  fetchServerSsksSkillsAll,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { KnowledgeOverviewView } from "@/components/admin/knowledge/KnowledgeOverviewView";

export const metadata = {
  title: "Shared Knowledge Overview — Skillaro Admin",
  description: "Overview metrics and section navigation for the SSKS canonical knowledge base.",
};

export default async function AdminKnowledgePage() {
  await requireAdmin("/admin/knowledge");

  let skills: SkillItem[] | undefined = undefined;
  let roles: RoleItem[] | undefined = undefined;
  let domains: DomainItem[] | undefined = undefined;
  let relationships: SkillRelationshipItem[] | undefined = undefined;
  let sources: KnowledgeSourceItem[] = [];
  let initialError: string | null = null;

  const [skillsRes, rolesRes, domainsRes, relRes, srcRes] = await Promise.allSettled([
    fetchServerSsksSkillsAll(),
    fetchServerSsksRolesAll(),
    fetchServerSsksDomains(),
    fetchServerSsksRelationshipsAll(),
    fetchServerSsksSources(),
  ]);

  if (skillsRes.status === "fulfilled") skills = skillsRes.value;
  if (rolesRes.status === "fulfilled") roles = rolesRes.value;
  if (domainsRes.status === "fulfilled") domains = domainsRes.value;
  if (relRes.status === "fulfilled") relationships = relRes.value;
  if (srcRes.status === "fulfilled") sources = srcRes.value;

  const firstFailure = [skillsRes, rolesRes, domainsRes, relRes].find(
    (res): res is PromiseRejectedResult => res.status === "rejected",
  );
  if (firstFailure) {
    initialError =
      firstFailure.reason instanceof Error
        ? firstFailure.reason.message
        : "Failed to load Shared Knowledge overview data from SSKS.";
  }

  return (
    <KnowledgeOverviewView
      initialSkills={skills}
      initialRoles={roles}
      initialDomains={domains}
      initialRelationships={relationships}
      initialSources={sources}
      initialError={initialError}
    />
  );
}
