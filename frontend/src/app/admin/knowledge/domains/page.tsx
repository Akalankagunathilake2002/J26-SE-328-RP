import { requireAdmin } from "@/lib/auth";
import type { DomainItem } from "@/lib/ssksApi";
import { fetchServerSsksDomains } from "@/lib/ssksServer";
import { DomainsManagerView } from "@/components/admin/knowledge/DomainsManagerView";

export const metadata = {
  title: "Canonical Domains — Shared Knowledge Management",
  description: "Manage industry domains and inspect skill/role coverage in SSKS.",
};

export default async function AdminKnowledgeDomainsPage() {
  await requireAdmin("/admin/knowledge/domains");

  let domains: DomainItem[] | undefined = undefined;
  try {
    domains = await fetchServerSsksDomains();
  } catch {
    domains = undefined;
  }

  return <DomainsManagerView initialDomains={domains} />;
}
