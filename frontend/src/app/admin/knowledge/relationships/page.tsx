import { requireAdmin } from "@/lib/auth";
import type { KnowledgeSourceItem } from "@/lib/ssksApi";
import { fetchServerSsksSources } from "@/lib/ssksServer";
import { RelationshipsManagerView } from "@/components/admin/knowledge/RelationshipsManagerView";

export const metadata = {
  title: "Skill Relationships — Shared Knowledge Management",
  description: "Inspect, create, edit, and delete canonical skill relationships in SSKS.",
};

export default async function AdminKnowledgeRelationshipsPage() {
  await requireAdmin("/admin/knowledge/relationships");

  let sources: KnowledgeSourceItem[] = [];
  try {
    sources = await fetchServerSsksSources();
  } catch {
    sources = [];
  }

  return <RelationshipsManagerView initialSources={sources} />;
}
