import { requireAdmin } from "@/lib/auth";
import type {
  DomainItem,
  RoleItem,
  SkillItem,
  SkillRelationshipItem,
} from "@/lib/ssksApi";
import {
  fetchServerSsksDomains,
  fetchServerSsksRelationshipsAll,
  fetchServerSsksRolesAll,
  fetchServerSsksSkillsAll,
} from "@/lib/ssksServer";
import { SharedKnowledgeView, type KnowledgeTab } from "@/components/admin/SharedKnowledgeView";

export const metadata = {
  title: "Shared Knowledge Management — Skillaro Admin",
  description: "Manage domains, roles, skills, and semantic relationships in the SSKS knowledge base.",
};

function formatSsrError(section: string, reason: unknown): string {
  const raw = reason instanceof Error ? reason.message : String(reason ?? "");
  if (raw.includes("(401)") || raw.includes("(403)")) {
    return `Authentication failed while loading ${section}. Please log in again and retry.`;
  }
  return raw || `Failed to load ${section} from SSKS. Please retry.`;
}

export default async function AdminKnowledgePage() {
  await requireAdmin("/admin/knowledge");

  let domains: DomainItem[] = [];
  let roles: RoleItem[] = [];
  let skills: SkillItem[] = [];
  let relationships: SkillRelationshipItem[] = [];
  const initialErrors: Partial<Record<KnowledgeTab, string>> = {};

  const [domainsRes, rolesRes, skillsRes, relsRes] = await Promise.allSettled([
    fetchServerSsksDomains(),
    fetchServerSsksRolesAll(),
    fetchServerSsksSkillsAll(),
    fetchServerSsksRelationshipsAll(),
  ]);

  if (domainsRes.status === "fulfilled") {
    domains = domainsRes.value;
  } else {
    console.error("Failed to load SSKS domains:", domainsRes.reason);
    initialErrors.DOMAINS = formatSsrError("domains", domainsRes.reason);
  }

  if (rolesRes.status === "fulfilled") {
    roles = rolesRes.value;
  } else {
    console.error("Failed to load SSKS roles:", rolesRes.reason);
    initialErrors.ROLES = formatSsrError("roles", rolesRes.reason);
  }

  if (skillsRes.status === "fulfilled") {
    skills = skillsRes.value;
  } else {
    console.error("Failed to load SSKS skills:", skillsRes.reason);
    initialErrors.SKILLS = formatSsrError("skills", skillsRes.reason);
  }

  if (relsRes.status === "fulfilled") {
    relationships = relsRes.value;
  } else {
    console.error("Failed to load SSKS relationships:", relsRes.reason);
    initialErrors.RELATIONSHIPS = formatSsrError("relationships", relsRes.reason);
  }

  return (
    <SharedKnowledgeView
      initialDomains={domains}
      initialRoles={roles}
      initialSkills={skills}
      initialRelationships={relationships}
      initialErrors={initialErrors}
    />
  );
}
