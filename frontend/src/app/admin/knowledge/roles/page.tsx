import { requireAdmin } from "@/lib/auth";
import { AdminStageShell } from "@/components/admin/AdminStageShell";

export const metadata = {
  title: "Roles — Shared Knowledge — Skillaro Admin",
  description: "Canonical roles, aliases, single-domain associations, and external IDs.",
};

export default async function AdminKnowledgeRolesPage() {
  await requireAdmin("/admin/knowledge/roles");

  return (
    <AdminStageShell
      section="Shared Knowledge"
      title="Canonical Roles"
      description="Manage canonical SSKS career roles, domain assignments, aliases, external source IDs, and retirement status with server-side pagination."
      breadcrumbs={[
        { label: "Control Centre", href: "/admin" },
        { label: "Shared Knowledge", href: "/admin/knowledge" },
        { label: "Roles" },
      ]}
      stageNote="This dedicated server-paginated Roles workspace is scaffolded in Stage 1 and will be connected in the Shared Knowledge stage. The existing knowledge manager remains available below."
      primaryHref="/admin/knowledge"
      primaryLabel="Open Shared Knowledge Overview"
    />
  );
}
