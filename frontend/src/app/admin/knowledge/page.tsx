import { requireAdmin } from "@/lib/auth";
import {
  fetchServerSsksCandidateEntitiesPage,
  fetchServerSsksCandidateRelationshipsPage,
  fetchServerSsksDomains,
  fetchServerSsksEmbeddingSummary,
  fetchServerSsksRelationshipsAll,
  fetchServerSsksRolesAll,
  fetchServerSsksSkillsAll,
} from "@/lib/ssksServer";
import {
  SharedKnowledgeView,
  type KnowledgeMetricValue,
  type SharedKnowledgeMetrics,
} from "@/components/admin/SharedKnowledgeView";

export const metadata = {
  title: "Shared Knowledge — Skillaro Admin",
  description:
    "Overview of canonical domains, roles, skills, verified relationships, and pending taxonomy reviews in SSKS.",
};

function formatOverviewError(reason: unknown, fallback: string): string {
  const msg = reason instanceof Error ? reason.message : String(reason ?? "");
  if (msg.includes("(401)") || msg.includes("(403)")) {
    return "Authentication failed while loading SSKS overview data. Please log in again and retry.";
  }
  return msg || fallback;
}

function unavailableMetric(reason: unknown, fallback: string): KnowledgeMetricValue {
  return {
    count: null,
    error: formatOverviewError(reason, fallback),
  };
}

export default async function AdminKnowledgePage() {
  await requireAdmin("/admin/knowledge");

  const [domainsRes, rolesRes, skillsRes, relsRes, candEntRes, candRelRes, embRes] =
    await Promise.allSettled([
      fetchServerSsksDomains(),
      fetchServerSsksRolesAll(),
      fetchServerSsksSkillsAll(),
      fetchServerSsksRelationshipsAll(),
      fetchServerSsksCandidateEntitiesPage({ review_status: "PENDING", limit: 100, offset: 0 }),
      fetchServerSsksCandidateRelationshipsPage({ review_status: "PENDING", limit: 100, offset: 0 }),
      fetchServerSsksEmbeddingSummary(),
    ]);

  const initialMetrics: SharedKnowledgeMetrics = {
    domains:
      domainsRes.status === "fulfilled"
        ? {
            count: domainsRes.value.length,
            secondaryLabel: `${domainsRes.value.filter((d) => d.status === "ACTIVE").length} active domain(s)`,
          }
        : unavailableMetric(domainsRes.reason, "Failed to load domains."),
    roles:
      rolesRes.status === "fulfilled"
        ? {
            count: rolesRes.value.length,
            secondaryLabel: `${rolesRes.value.filter((r) => r.status === "ACTIVE").length} active role(s)`,
          }
        : unavailableMetric(rolesRes.reason, "Failed to load canonical roles."),
    skills:
      skillsRes.status === "fulfilled"
        ? {
            count: skillsRes.value.length,
            secondaryLabel: `${skillsRes.value.filter((s) => s.status === "ACTIVE").length} active skill(s)`,
          }
        : unavailableMetric(skillsRes.reason, "Failed to load canonical skills."),
    relationships:
      relsRes.status === "fulfilled"
        ? {
            count: relsRes.value.filter((r) => r.verification_status === "VERIFIED").length,
            secondaryLabel: `${relsRes.value.length} total recorded link(s)`,
          }
        : unavailableMetric(relsRes.reason, "Failed to load skill relationships."),
    pendingCandidateEntities:
      candEntRes.status === "fulfilled"
        ? {
            count:
              candEntRes.value.totalCount !== null
                ? candEntRes.value.totalCount
                : candEntRes.value.items.length,
            capped: candEntRes.value.totalCount === null && candEntRes.value.hasNextPage,
            secondaryLabel: "Awaiting admin entity triage",
          }
        : unavailableMetric(candEntRes.reason, "Failed to load pending candidate entities."),
    pendingCandidateRelationships:
      candRelRes.status === "fulfilled"
        ? {
            count:
              candRelRes.value.totalCount !== null
                ? candRelRes.value.totalCount
                : candRelRes.value.items.length,
            capped: candRelRes.value.totalCount === null && candRelRes.value.hasNextPage,
            secondaryLabel: "Awaiting ontology verification",
          }
        : unavailableMetric(
            candRelRes.reason,
            "Failed to load pending candidate relationships.",
          ),
  };

  const initialEmbeddingSummary = embRes.status === "fulfilled" ? embRes.value : null;
  const initialEmbeddingError =
    embRes.status === "rejected"
      ? formatOverviewError(embRes.reason, "Failed to load embedding lifecycle summary.")
      : null;

  return (
    <SharedKnowledgeView
      initialMetrics={initialMetrics}
      initialEmbeddingSummary={initialEmbeddingSummary}
      initialEmbeddingError={initialEmbeddingError}
    />
  );
}
