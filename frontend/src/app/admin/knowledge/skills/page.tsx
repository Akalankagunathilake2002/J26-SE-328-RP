import { requireAdmin } from "@/lib/auth";
import type { DomainItem } from "@/lib/ssksApi";
import { fetchServerSsksDomains } from "@/lib/ssksServer";
import { SkillsManagerView } from "@/components/admin/knowledge/SkillsManagerView";

export const metadata = {
  title: "Canonical Skills — Shared Knowledge Management",
  description: "Search, filter, create, edit, and retire canonical skills in SSKS.",
};

export default async function AdminKnowledgeSkillsPage() {
  await requireAdmin("/admin/knowledge/skills");

  let domains: DomainItem[] = [];
  try {
    domains = await fetchServerSsksDomains();
  } catch {
    domains = [];
  }

  return <SkillsManagerView initialDomains={domains} />;
}
