import { requireAdmin } from "@/lib/auth";
import { AdminStageShell } from "@/components/admin/AdminStageShell";

export const metadata = {
  title: "Relationships — Shared Knowledge — Skillaro Admin",
  description: "Verified semantic relationships across canonical skills.",
};

export default async function AdminKnowledgeRelationshipsPage() {
  await requireAdmin("/admin/knowledge/relationships");

  return (
    <AdminStageShell
      section="Shared Knowledge"
      title="Skill Relationships"
      description="Inspect and manage verified semantic links across canonical skills, including equivalence, hierarchy, and prerequisite relationships."
      breadcrumbs={[
        { label: "Control Centre", href: "/admin" },
        { label: "Shared Knowledge", href: "/admin/knowledge" },
        { label: "Relationships" },
      ]}
      stageNote="This dedicated Relationships workspace is scaffolded in Stage 1 and will be connected in the upcoming Shared Knowledge stage. The existing knowledge manager remains available below."
      primaryHref="/admin/knowledge"
      primaryLabel="Open Shared Knowledge Overview"
    />
  );
}
