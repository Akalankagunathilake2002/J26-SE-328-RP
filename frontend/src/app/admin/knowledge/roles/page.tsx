import { requireAdmin } from "@/lib/auth";
import type { DomainItem } from "@/lib/ssksApi";
import { fetchServerSsksDomains } from "@/lib/ssksServer";
import { RolesManagerView } from "@/components/admin/knowledge/RolesManagerView";

export const metadata = {
  title: "Canonical Roles — Shared Knowledge Management",
  description: "Search, filter, create, edit, and retire canonical roles in SSKS.",
};

export default async function AdminKnowledgeRolesPage() {
  await requireAdmin("/admin/knowledge/roles");

  let domains: DomainItem[] = [];
  try {
    domains = await fetchServerSsksDomains();
  } catch {
    domains = [];
  }

  return <RolesManagerView initialDomains={domains} />;
}
