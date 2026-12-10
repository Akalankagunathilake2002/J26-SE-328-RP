import { requireAdmin } from "@/lib/auth";
import { AdminStageShell } from "@/components/admin/AdminStageShell";

export const metadata = {
  title: "Synchronisation — Readiness Engine — Skillaro Admin",
  description: "Manual C01-to-C03 profile synchronisation and audit history.",
};

export default async function AdminReadinessSyncPage() {
  await requireAdmin("/admin/readiness/sync");

  return (
    <AdminStageShell
      section="Readiness Engine"
      title="Profile Synchronisation"
      description="Trigger manual C01-to-C03 published profile ingestion and inspect historical synchronisation run outcomes."
      breadcrumbs={[
        { label: "Control Centre", href: "/admin" },
        { label: "Readiness Engine", href: "/admin/readiness" },
        { label: "Synchronisation" },
      ]}
      stageNote="Dedicated sync history and controls will be consolidated here in the Readiness Engine stage. You can trigger manual synchronisation directly from the Control Centre overview today."
      primaryHref="/admin"
      primaryLabel="Go to Control Centre Overview"
    />
  );
}
