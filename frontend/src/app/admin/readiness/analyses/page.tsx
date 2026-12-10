import { requireAdmin } from "@/lib/auth";
import { AdminStageShell } from "@/components/admin/AdminStageShell";

export const metadata = {
  title: "Analysis History — Readiness Engine — Skillaro Admin",
  description: "Readiness analysis execution logs and outcome inspection.",
};

export default async function AdminReadinessAnalysesPage() {
  await requireAdmin("/admin/readiness/analyses");

  return (
    <AdminStageShell
      section="Readiness Engine"
      title="Analysis History"
      description="Inspect readiness analysis runs across students and target roles with server-side pagination and status filtering."
      breadcrumbs={[
        { label: "Control Centre", href: "/admin" },
        { label: "Readiness Engine", href: "/admin/readiness" },
        { label: "Analysis History" },
      ]}
      stageNote="Server-paginated readiness analysis history and breakdown inspection will be implemented in the Readiness Engine stage."
      primaryHref="/admin"
      primaryLabel="Back to Control Centre"
    />
  );
}
