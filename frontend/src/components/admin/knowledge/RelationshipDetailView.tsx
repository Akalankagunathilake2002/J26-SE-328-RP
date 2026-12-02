"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Edit3,
  ExternalLink,
  GitBranch,
  RotateCcw,
  Trash2,
} from "lucide-react";

import {
  deleteSsksRelationship,
  fetchSsksRelationshipById,
  fetchSsksSkillById,
  type KnowledgeSourceItem,
  type SkillItem,
  type SkillRelationshipItem,
} from "@/lib/ssksApi";
import {
  formatDateTimeShort,
  formatKnowledgeError,
  getRelationshipTypeBadgeClass,
  getVerificationBadgeClass,
} from "./knowledgeHelpers";
import { KnowledgeWorkspaceNav } from "./KnowledgeWorkspaceNav";
import { RelationshipFormModal } from "./KnowledgeModals";
import { KnowledgeConfirmDialog } from "./KnowledgeConfirmDialog";

interface RelationshipDetailViewProps {
  relationshipId: string;
  initialRelationship: SkillRelationshipItem | null;
  initialSourceSkill: SkillItem | null;
  initialTargetSkill: SkillItem | null;
  sources: KnowledgeSourceItem[];
  backQuery?: string;
  initialError?: string | null;
}

export function RelationshipDetailView({
  relationshipId,
  initialRelationship,
  initialSourceSkill,
  initialTargetSkill,
  sources,
  backQuery = "",
  initialError = null,
}: RelationshipDetailViewProps) {
  const router = useRouter();
  const [rel, setRel] = useState<SkillRelationshipItem | null>(initialRelationship);
  const [sourceSkill, setSourceSkill] = useState<SkillItem | null>(initialSourceSkill);
  const [targetSkill, setTargetSkill] = useState<SkillItem | null>(initialTargetSkill);
  const [errorMsg, setErrorMsg] = useState<string | null>(initialError);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [isEditOpen, setIsEditOpen] = useState(false);
  const [isDeleteOpen, setIsDeleteOpen] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const backHref = `/admin/knowledge/relationships${backQuery}`;
  const sourceMap = new Map(sources.map((s) => [s.source_id, `${s.source_code} — ${s.source_name}`]));

  const refreshDetail = useCallback(async () => {
    setErrorMsg(null);
    try {
      const r = await fetchSsksRelationshipById(relationshipId);
      setRel(r);
      const [sRes, tRes] = await Promise.allSettled([
        fetchSsksSkillById(r.source_skill_id),
        fetchSsksSkillById(r.target_skill_id),
      ]);
      if (sRes.status === "fulfilled") setSourceSkill(sRes.value);
      if (tRes.status === "fulfilled") setTargetSkill(tRes.value);
    } catch (err) {
      setErrorMsg(formatKnowledgeError(err, "Failed to reload relationship details.").message);
    }
  }, [relationshipId]);

  const handleConfirmDelete = async () => {
    if (!rel) return;
    setIsDeleting(true);
    setDeleteError(null);
    try {
      await deleteSsksRelationship(rel.relationship_id);
      router.push(backHref);
      router.refresh();
    } catch (err) {
      setDeleteError(formatKnowledgeError(err, "Failed to delete relationship.").message);
      setIsDeleting(false);
    }
  };

  if (errorMsg || !rel) {
    return (
      <div className="space-y-4">
        <KnowledgeWorkspaceNav
          breadcrumbs={[
            { label: "Shared Knowledge", href: "/admin/knowledge" },
            { label: "Relationships", href: backHref },
            { label: relationshipId.slice(0, 8) },
          ]}
        />
        <div className="rounded-2xl border-2 border-ink bg-[#ffbaba]/60 p-6 text-xs text-ink space-y-3">
          <div className="flex items-center gap-2 font-black text-sm">
            <AlertCircle className="size-4 text-red-700" />
            <span>Unable to load relationship ({relationshipId})</span>
          </div>
          <p className="font-medium">{errorMsg || "Relationship record not found."}</p>
          <div className="flex items-center gap-2">
            <Link
              href={backHref}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-3 py-1.5 font-black text-ink"
            >
              <ArrowLeft className="size-3.5" />
              Back to Relationships
            </Link>
            <button
              type="button"
              onClick={() => void refreshDetail()}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-3 py-1.5 font-black text-ink cursor-pointer"
            >
              <RotateCcw className="size-3.5" />
              Retry
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <KnowledgeWorkspaceNav
        breadcrumbs={[
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Relationships", href: backHref },
          { label: `${rel.source_skill_id} -> ${rel.target_skill_id}` },
        ]}
      />

      <div className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="flex size-12 shrink-0 items-center justify-center rounded-xl border-2 border-ink bg-[#FFB4D6]">
              <GitBranch className="size-6 text-ink" />
            </div>
            <div>
              <span className="rounded border border-ink bg-[#FAF8F5] px-2 py-0.5 font-mono text-xs font-bold text-ink">
                {rel.relationship_id}
              </span>
              <div className="mt-2 flex flex-wrap items-center gap-2 text-sm font-black text-ink">
                <span>{sourceSkill?.preferred_name || rel.source_skill_id}</span>
                <span
                  className={`inline-flex items-center gap-1 rounded border border-ink px-2 py-0.5 text-[11px] font-black ${getRelationshipTypeBadgeClass(rel.relationship_type)}`}
                >
                  <ArrowRight className="size-3" />
                  {rel.relationship_type}
                </span>
                <span>{targetSkill?.preferred_name || rel.target_skill_id}</span>
                <span
                  className={`rounded border px-2 py-0.5 text-[10px] font-black ${getVerificationBadgeClass(rel.verification_status)}`}
                >
                  {rel.verification_status}
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href={backHref}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#FAF8F5] px-3 py-1.5 text-xs font-bold text-ink"
            >
              <ArrowLeft className="size-3.5" />
              Back
            </Link>
            <button
              type="button"
              onClick={() => setIsEditOpen(true)}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#FFE66D] px-3 py-1.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] cursor-pointer"
            >
              <Edit3 className="size-3.5" />
              Edit
            </button>
            <button
              type="button"
              onClick={() => {
                setDeleteError(null);
                setIsDeleteOpen(true);
              }}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#ffbaba] px-3 py-1.5 text-xs font-black text-ink cursor-pointer"
            >
              <Trash2 className="size-3.5" />
              Delete
            </button>
          </div>
        </div>
      </div>

      {feedback && (
        <div className="flex items-center justify-between rounded-xl border-2 border-ink bg-[#d0ffa4] px-4 py-2.5 text-xs font-black text-ink">
          <span>{feedback}</span>
          <button type="button" onClick={() => setFeedback(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      {/* Endpoints + Evidence Details */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-2xl border-2 border-ink bg-white p-4 shadow-[4px_4px_0px_#0d0d0d] space-y-1 text-xs">
          <span className="text-[10px] font-black uppercase text-muted">Source Skill</span>
          <Link
            href={`/admin/knowledge/skills/${encodeURIComponent(rel.source_skill_id)}`}
            className="block text-base font-black text-ink hover:underline"
          >
            {sourceSkill?.preferred_name || rel.source_skill_id}
          </Link>
          <p className="font-mono text-muted">{rel.source_skill_id}</p>
        </div>

        <div className="rounded-2xl border-2 border-ink bg-white p-4 shadow-[4px_4px_0px_#0d0d0d] space-y-1 text-xs">
          <span className="text-[10px] font-black uppercase text-muted">Target Skill</span>
          <Link
            href={`/admin/knowledge/skills/${encodeURIComponent(rel.target_skill_id)}`}
            className="block text-base font-black text-ink hover:underline"
          >
            {targetSkill?.preferred_name || rel.target_skill_id}
          </Link>
          <p className="font-mono text-muted">{rel.target_skill_id}</p>
        </div>
      </div>

      <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-4 text-xs">
        <h2 className="text-sm font-black text-ink border-b-2 border-ink/10 pb-2">
          Provenance, Evidence & Audit Metadata
        </h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
            <span className="block text-[10px] font-black uppercase text-muted">Knowledge Source</span>
            <span className="mt-1 block font-bold text-ink">
              {rel.source_id ? sourceMap.get(rel.source_id) || rel.source_id : "None"}
            </span>
          </div>
          <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
            <span className="block text-[10px] font-black uppercase text-muted">Reviewed By</span>
            <span className="mt-1 block font-mono font-bold text-ink">
              {rel.reviewed_by || "—"}
            </span>
          </div>
          <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
            <span className="block text-[10px] font-black uppercase text-muted">Created At</span>
            <span className="mt-1 block font-bold text-ink">{formatDateTimeShort(rel.created_at)}</span>
          </div>
          <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
            <span className="block text-[10px] font-black uppercase text-muted">Updated At</span>
            <span className="mt-1 block font-bold text-ink">{formatDateTimeShort(rel.updated_at)}</span>
          </div>
        </div>

        <div className="space-y-3">
          <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
            <span className="block text-[10px] font-black uppercase text-muted">Evidence Note</span>
            <p className="mt-1 text-ink">{rel.evidence_note || "—"}</p>
          </div>
          <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
            <span className="block text-[10px] font-black uppercase text-muted">
              Evidence Description
            </span>
            <p className="mt-1 text-ink">{rel.evidence_description || "—"}</p>
          </div>
          <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
            <span className="block text-[10px] font-black uppercase text-muted">Evidence URL</span>
            {rel.evidence_url ? (
              <a
                href={rel.evidence_url}
                target="_blank"
                rel="noopener noreferrer"
                className="mt-1 inline-flex items-center gap-1 font-bold text-ink underline break-all"
              >
                {rel.evidence_url}
                <ExternalLink className="size-3" />
              </a>
            ) : (
              <p className="mt-1 text-ink">—</p>
            )}
          </div>
        </div>
      </section>

      {isEditOpen && (
        <RelationshipFormModal
          mode="edit"
          initialRelationship={rel}
          sources={sources}
          onClose={() => setIsEditOpen(false)}
          onSuccess={(updated) => {
            setIsEditOpen(false);
            setRel(updated);
            setFeedback("Updated relationship details.");
            void refreshDetail();
          }}
        />
      )}

      <KnowledgeConfirmDialog
        isOpen={isDeleteOpen}
        title="Delete Skill Relationship"
        entitySummary={`${rel.source_skill_id} -> [${rel.relationship_type}] -> ${rel.target_skill_id}`}
        description="Deleting permanently removes this canonical edge from SSKS."
        confirmLabel="Delete Relationship"
        tone="danger"
        isProcessing={isDeleting}
        error={deleteError}
        onCancel={() => setIsDeleteOpen(false)}
        onConfirm={() => void handleConfirmDelete()}
      />
    </div>
  );
}
