import { requireAdmin } from "@/lib/auth";
import { AdminStageShell } from "@/components/admin/AdminStageShell";

export const metadata = {
  title: "Overview — Readiness Engine — Skillaro Admin",
  description: "Readiness Engine health, scoring configuration, and operational overview.",
};

export default async function AdminReadinessOverviewPage() {
  await requireAdmin("/admin/readiness");

  return (
    <AdminStageShell
      section="Readiness Engine"
      title="Readiness Overview"
      description="Monitor C03 Readiness Engine service health, active scoring configuration, profile catalogue readiness, and operational history."
      breadcrumbs={[
        { label: "Control Centre", href: "/admin" },
        { label: "Readiness Engine" },
        { label: "Overview" },
      ]}
      stageNote="The Readiness Engine overview, scoring configuration visibility, and operational metrics will be wired in the Readiness Engine stage. Manual profile synchronisation remains available on the Control Centre overview."
      primaryHref="/admin"
      primaryLabel="Back to Control Centre"
    />
  );
}
