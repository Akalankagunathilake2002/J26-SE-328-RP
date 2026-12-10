import { requireAdmin } from "@/lib/auth";
import {
  fetchServerSsksCandidateEntities,
  fetchServerSsksCandidateRelationships,
} from "@/lib/ssksServer";
import { jobsJson, type Company } from "@/lib/jobs";
import { AdminShell } from "@/components/admin/AdminShell";
import type { AdminCountBadge, AdminNavBadgeCounts } from "@/components/admin/navigation";

export const metadata = {
  title: "Admin Control Centre — Skillaro",
  description:
    "Administrative control centre for managing canonical skills, roles, candidate reviews, and readiness operations in Skillaro.",
};

const PENDING_COUNT_CAP = 100;

function toCountBadge(length: number): AdminCountBadge {
  return {
    count: Math.min(length, PENDING_COUNT_CAP),
    capped: length > PENDING_COUNT_CAP,
  };
}

export default async function AdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  // Enforces authenticated session with role 'admin'
  const user = await requireAdmin("/admin");

  const badgeCounts: AdminNavBadgeCounts = {
    candidateEntities: null,
    candidateRelationships: null,
    companies: null,
  };

  // Fetch pending candidate and company counts only from verified backend endpoints
  const [relRes, entRes, companiesRes] = await Promise.allSettled([
    fetchServerSsksCandidateRelationships({ review_status: "PENDING", limit: PENDING_COUNT_CAP + 1 }),
    fetchServerSsksCandidateEntities({ review_status: "PENDING", limit: PENDING_COUNT_CAP + 1 }),
    jobsJson<Company[]>("/admin/companies"),
  ]);

  if (relRes.status === "fulfilled") {
    badgeCounts.candidateRelationships = toCountBadge(relRes.value.length);
  }
  if (entRes.status === "fulfilled") {
    badgeCounts.candidateEntities = toCountBadge(entRes.value.length);
  }
  if (companiesRes.status === "fulfilled") {
    const pendingCompanies = companiesRes.value.filter((c) => c.status === "PENDING").length;
    badgeCounts.companies = { count: pendingCompanies };
  }

  return (
    <AdminShell user={user} badgeCounts={badgeCounts}>
      {children}
    </AdminShell>
  );
}
