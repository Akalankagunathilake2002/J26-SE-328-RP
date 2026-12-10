import { requireAdmin } from "@/lib/auth";
import { AdminStageShell } from "@/components/admin/AdminStageShell";

export const metadata = {
  title: "Discovery — Readiness Engine — Skillaro Admin",
  description: "Candidate discovery run audit logs and threshold configuration.",
};

export default async function AdminReadinessDiscoveryPage() {
  await requireAdmin("/admin/readiness/discovery");

  return (
    <AdminStageShell
      section="Readiness Engine"
      title="Candidate Discovery"
      description="Inspect candidate discovery runs triggered from readiness analyses, including embedding model, similarity threshold, and submission counts."
      breadcrumbs={[
        { label: "Control Centre", href: "/admin" },
        { label: "Readiness Engine", href: "/admin/readiness" },
        { label: "Discovery" },
      ]}
      stageNote="Candidate discovery inspection will be implemented in the Readiness Engine stage without modifying C03 candidate discovery authentication."
      primaryHref="/admin"
      primaryLabel="Back to Control Centre"
    />
  );
}
