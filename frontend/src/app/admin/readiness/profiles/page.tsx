import { requireAdmin } from "@/lib/auth";
import { AdminStageShell } from "@/components/admin/AdminStageShell";

export const metadata = {
  title: "Role Profiles — Readiness Engine — Skillaro Admin",
  description: "Published C03 industry role profiles and snapshot version history.",
};

export default async function AdminReadinessProfilesPage() {
  await requireAdmin("/admin/readiness/profiles");

  return (
    <AdminStageShell
      section="Readiness Engine"
      title="Role Profiles"
      description="Inspect published industry role profiles, career levels, domain classifications, and immutable snapshot version history."
      breadcrumbs={[
        { label: "Control Centre", href: "/admin" },
        { label: "Readiness Engine", href: "/admin/readiness" },
        { label: "Role Profiles" },
      ]}
      stageNote="The Role Profiles catalogue and version history inspector are scaffolded in Stage 1 and will be connected to C03 endpoints in the Readiness Engine stage."
      primaryHref="/admin"
      primaryLabel="Back to Control Centre"
    />
  );
}
