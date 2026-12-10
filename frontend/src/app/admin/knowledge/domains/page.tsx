import { requireAdmin } from "@/lib/auth";
import type { DomainItem } from "@/lib/ssksApi";
import { fetchServerSsksDomains } from "@/lib/ssksServer";
import { DomainsManagementView } from "@/components/admin/knowledge";

export const metadata = {
  title: "Domains — Shared Knowledge — Skillaro Admin",
  description: "Manage canonical industry domains in the SSKS knowledge base.",
};

function formatSsrError(reason: unknown): string {
  const raw = reason instanceof Error ? reason.message : String(reason ?? "");
  if (raw.includes("(401)") || raw.includes("(403)")) {
    return "Authentication failed while loading canonical domains. Please log in again and retry.";
  }
  return raw || "Failed to load canonical domains from SSKS.";
}

export default async function AdminKnowledgeDomainsPage() {
  await requireAdmin("/admin/knowledge/domains");

  let initialDomains: DomainItem[] = [];
  let initialError: string | null = null;

  try {
    initialDomains = await fetchServerSsksDomains();
  } catch (err) {
    initialError = formatSsrError(err);
  }

  return (
    <DomainsManagementView
      initialDomains={initialDomains}
      initialError={initialError}
    />
  );
}
