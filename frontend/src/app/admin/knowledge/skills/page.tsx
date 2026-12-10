import { requireAdmin } from "@/lib/auth";
import { AdminStageShell } from "@/components/admin/AdminStageShell";

export const metadata = {
  title: "Skills — Shared Knowledge — Skillaro Admin",
  description: "Canonical skills, aliases, domain mappings, and external IDs.",
};

export default async function AdminKnowledgeSkillsPage() {
  await requireAdmin("/admin/knowledge/skills");

  return (
    <AdminStageShell
      section="Shared Knowledge"
      title="Canonical Skills"
      description="Browse, filter, inspect, edit, and retire canonical SSKS skills with server-side pagination, aliases, domain associations, and external identifiers."
      breadcrumbs={[
        { label: "Control Centre", href: "/admin" },
        { label: "Shared Knowledge", href: "/admin/knowledge" },
        { label: "Skills" },
      ]}
      stageNote="This dedicated server-paginated Skills workspace is scaffolded in Stage 1 and will be connected in the Shared Knowledge stage. The existing knowledge manager remains available below."
      primaryHref="/admin/knowledge"
      primaryLabel="Open Shared Knowledge Overview"
    />
  );
}
