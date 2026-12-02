"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  Edit3,
  GitBranch,
  Plus,
  PowerOff,
  RotateCcw,
} from "lucide-react";

import {
  fetchSsksRelationships,
  fetchSsksSkillAliases,
  fetchSsksSkillById,
  fetchSsksSkillDomains,
  fetchSsksSkillExternalIds,
  retireSsksSkill,
  type DomainItem,
  type KnowledgeSourceItem,
  type SkillAliasItem,
  type SkillExternalIdItem,
  type SkillItem,
  type SkillRelationshipItem,
} from "@/lib/ssksApi";
import {
  formatDateTimeShort,
  formatEnumLabel,
  formatKnowledgeError,
  getRelationshipTypeBadgeClass,
  getStatusBadgeClass,
  getVerificationBadgeClass,
} from "./knowledgeHelpers";
import { KnowledgeWorkspaceNav } from "./KnowledgeWorkspaceNav";
import { EntityDomainsSection } from "./EntityDomainsSection";
import { EntityAliasSection } from "./EntityAliasSection";
import { EntityExternalIdsSection } from "./EntityExternalIdsSection";
import { RelationshipFormModal, SkillFormModal } from "./KnowledgeModals";
import { KnowledgeConfirmDialog } from "./KnowledgeConfirmDialog";

type ProfileTab = "OVERVIEW" | "DOMAINS_ALIASES" | "RELATIONSHIPS" | "EXTERNAL_IDS";

interface SkillProfileViewProps {
  skillId: string;
  initialSkill: SkillItem | null;
  initialDomains: DomainItem[];
  allDomains: DomainItem[];
  initialAliases: SkillAliasItem[];
  initialExternalIds: SkillExternalIdItem[];
  initialOutgoing: SkillRelationshipItem[];
  initialIncoming: SkillRelationshipItem[];
  initialCounterpartNames: Record<string, string>;
  sources: KnowledgeSourceItem[];
  backQuery?: string;
  initialError?: string | null;
}

export function SkillProfileView({
  skillId,
  initialSkill,
  initialDomains,
  allDomains,
  initialAliases,
  initialExternalIds,
  initialOutgoing,
  initialIncoming,
  initialCounterpartNames,
  sources,
  backQuery = "",
  initialError = null,
}: SkillProfileViewProps) {
  const [skill, setSkill] = useState<SkillItem | null>(initialSkill);
  const [assignedDomains, setAssignedDomains] = useState<DomainItem[]>(initialDomains);
  const [aliases, setAliases] = useState<SkillAliasItem[]>(initialAliases);
  const [externalIds, setExternalIds] = useState<SkillExternalIdItem[]>(initialExternalIds);
  const [outgoing, setOutgoing] = useState<SkillRelationshipItem[]>(initialOutgoing);
  const [incoming, setIncoming] = useState<SkillRelationshipItem[]>(initialIncoming);
  const [counterpartNames, setCounterpartNames] = useState<Record<string, string>>(
    initialCounterpartNames,
  );
  const [activeTab, setActiveTab] = useState<ProfileTab>("OVERVIEW");
  const [errorMsg, setErrorMsg] = useState<string | null>(initialError);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [isEditOpen, setIsEditOpen] = useState(false);
  const [isAddRelOpen, setIsAddRelOpen] = useState(false);
  const [isRetireOpen, setIsRetireOpen] = useState(false);
  const [isRetiring, setIsRetiring] = useState(false);
  const [retireError, setRetireError] = useState<string | null>(null);

  const refreshProfile = useCallback(async () => {
    setErrorMsg(null);
    try {
      const [sk, doms, als, exts, outRels, inRels] = await Promise.all([
        fetchSsksSkillById(skillId),
        fetchSsksSkillDomains(skillId),
        fetchSsksSkillAliases(skillId),
        fetchSsksSkillExternalIds(skillId),
        fetchSsksRelationships({ source_skill_id: skillId, limit: 500 }),
        fetchSsksRelationships({ target_skill_id: skillId, limit: 500 }),
      ]);
      setSkill(sk);
      setAssignedDomains(doms);
      setAliases(als);
      setExternalIds(exts);
      setOutgoing(outRels);
      setIncoming(inRels);

      // Resolve any new counterpart skill preferred names lazily.
      const missingIds = Array.from(
        new Set([
          ...outRels.map((r) => r.target_skill_id),
          ...inRels.map((r) => r.source_skill_id),
        ]),
      ).filter((id) => !counterpartNames[id]);
      if (missingIds.length > 0) {
        const fetched = await Promise.allSettled(missingIds.map((id) => fetchSsksSkillById(id)));
        const nextNames = { ...counterpartNames };
        for (const res of fetched) {
          if (res.status === "fulfilled") {
            nextNames[res.value.skill_id] = res.value.preferred_name;
          }
        }
        setCounterpartNames(nextNames);
      }
    } catch (err) {
      setErrorMsg(formatKnowledgeError(err, "Failed to reload skill profile.").message);
    }
  }, [skillId, counterpartNames]);

  const handleConfirmRetire = async () => {
    if (!skill) return;
    setIsRetiring(true);
    setRetireError(null);
    try {
      await retireSsksSkill(skill.skill_id);
      setIsRetireOpen(false);
      setFeedback(`Retired canonical skill "${skill.preferred_name}" (${skill.skill_id}).`);
      await refreshProfile();
    } catch (err) {
      setRetireError(formatKnowledgeError(err, "Failed to retire skill.").message);
    } finally {
      setIsRetiring(false);
    }
  };

  const backHref = `/admin/knowledge/skills${backQuery}`;

  if (errorMsg || !skill) {
    return (
      <div className="space-y-4">
        <KnowledgeWorkspaceNav
          breadcrumbs={[
            { label: "Shared Knowledge", href: "/admin/knowledge" },
            { label: "Skills", href: backHref },
            { label: skillId },
          ]}
        />
        <div className="rounded-2xl border-2 border-ink bg-[#ffbaba]/60 p-6 text-xs text-ink space-y-3">
          <div className="flex items-center gap-2 font-black text-sm">
            <AlertCircle className="size-4 text-red-700" />
            <span>Unable to load skill profile ({skillId})</span>
          </div>
          <p className="font-medium">{errorMsg || "Canonical skill not found."}</p>
          <div className="flex items-center gap-2">
            <Link
              href={backHref}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-3 py-1.5 font-black text-ink"
            >
              <ArrowLeft className="size-3.5" />
              Back to Skills
            </Link>
            <button
              type="button"
              onClick={() => void refreshProfile()}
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

  const totalRelationships = outgoing.length + incoming.length;

  return (
    <div className="space-y-5">
      <KnowledgeWorkspaceNav
        breadcrumbs={[
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Skills", href: backHref },
          { label: `${skill.preferred_name} (${skill.skill_id})` },
        ]}
      />

      {/* Profile Header */}
      <div className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="flex size-12 shrink-0 items-center justify-center rounded-xl border-2 border-ink bg-[#7DF9FF]">
              <BookOpen className="size-6 text-ink" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded border border-ink bg-[#FAF8F5] px-2 py-0.5 font-mono text-xs font-black text-ink">
                  {skill.skill_id}
                </span>
                <span
                  className={`rounded border px-2 py-0.5 text-[10px] font-black ${getStatusBadgeClass(skill.status)}`}
                >
                  {skill.status}
                </span>
              </div>
              <h1 className="mt-1 text-xl font-black text-ink">{skill.preferred_name}</h1>
              <p className="mt-1 text-xs text-muted">
                {formatEnumLabel(skill.skill_type)} · {formatEnumLabel(skill.skill_nature)}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href={backHref}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#FAF8F5] px-3 py-1.5 text-xs font-bold text-ink hover:bg-white"
            >
              <ArrowLeft className="size-3.5" />
              Back to Skills
            </Link>
            <button
              type="button"
              onClick={() => setIsEditOpen(true)}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#FFE66D] px-3 py-1.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] cursor-pointer"
            >
              <Edit3 className="size-3.5" />
              Edit Skill
            </button>
            {skill.status !== "RETIRED" && (
              <button
                type="button"
                onClick={() => {
                  setRetireError(null);
                  setIsRetireOpen(true);
                }}
                className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#ffbaba] px-3 py-1.5 text-xs font-black text-ink cursor-pointer"
              >
                <PowerOff className="size-3.5" />
                Retire
              </button>
            )}
          </div>
        </div>

        {/* Profile Section Tabs */}
        <div className="flex flex-wrap gap-2 border-t-2 border-ink/10 pt-3">
          {[
            { id: "OVERVIEW", label: "Overview & Metadata" },
            {
              id: "DOMAINS_ALIASES",
              label: `Domains (${assignedDomains.length}) & Aliases (${aliases.length})`,
            },
            { id: "RELATIONSHIPS", label: `Relationships (${totalRelationships})` },
            { id: "EXTERNAL_IDS", label: `External IDs (${externalIds.length})` },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setActiveTab(t.id as ProfileTab)}
              className={`rounded-lg border-2 px-3 py-1.5 text-xs font-black cursor-pointer ${
                activeTab === t.id
                  ? "border-ink bg-[#FFE66D] text-ink shadow-[2px_2px_0px_#0d0d0d]"
                  : "border-transparent bg-[#FAF8F5] text-muted hover:border-ink/30 hover:text-ink"
              }`}
            >
              {t.label}
            </button>
          ))}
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

      {/* Tab 1: Overview */}
      {activeTab === "OVERVIEW" && (
        <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-4">
          <h2 className="text-sm font-black text-ink border-b-2 border-ink/10 pb-2">
            Canonical Metadata & Description
          </h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 text-xs">
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Skill ID</span>
              <span className="mt-1 block font-mono font-bold text-ink">{skill.skill_id}</span>
            </div>
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Skill Type</span>
              <span className="mt-1 block font-bold text-ink">{formatEnumLabel(skill.skill_type)}</span>
            </div>
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Skill Nature</span>
              <span className="mt-1 block font-bold text-ink">{formatEnumLabel(skill.skill_nature)}</span>
            </div>
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Created At</span>
              <span className="mt-1 block font-bold text-ink">{formatDateTimeShort(skill.created_at)}</span>
            </div>
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Updated At</span>
              <span className="mt-1 block font-bold text-ink">{formatDateTimeShort(skill.updated_at)}</span>
            </div>
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Summary Counts</span>
              <span className="mt-1 block font-bold text-ink">
                {assignedDomains.length} domains · {aliases.length} aliases · {totalRelationships} links · {externalIds.length} ext IDs
              </span>
            </div>
          </div>

          <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3.5 text-xs">
            <span className="block text-[10px] font-black uppercase text-muted">Description</span>
            <p className="mt-1 leading-relaxed text-ink">
              {skill.description || "No description has been recorded for this canonical skill."}
            </p>
          </div>
        </section>
      )}

      {/* Tab 2: Domains & Aliases */}
      {activeTab === "DOMAINS_ALIASES" && (
        <div className="space-y-5">
          <EntityDomainsSection
            entityKind="SKILL"
            entityId={skill.skill_id}
            entityName={skill.preferred_name}
            assignedDomains={assignedDomains}
            allDomains={allDomains}
            onUpdated={refreshProfile}
          />
          <EntityAliasSection
            entityKind="SKILL"
            entityId={skill.skill_id}
            entityName={skill.preferred_name}
            aliases={aliases}
            sources={sources}
            onUpdated={refreshProfile}
          />
        </div>
      )}

      {/* Tab 3: Incoming & Outgoing Relationships */}
      {activeTab === "RELATIONSHIPS" && (
        <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b-2 border-ink/10 pb-3">
            <div>
              <h2 className="flex items-center gap-2 text-sm font-black text-ink">
                <GitBranch className="size-4" />
                Skill Graph Relationships ({totalRelationships})
              </h2>
              <p className="text-xs text-muted">
                Directed semantic edges where {skill.preferred_name} appears as source or target.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setIsAddRelOpen(true)}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#FFB4D6] px-3 py-1.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] cursor-pointer"
            >
              <Plus className="size-3.5" />
              Add Outgoing Relationship
            </button>
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            {/* Outgoing */}
            <div className="space-y-2">
              <h3 className="text-xs font-black uppercase tracking-wider text-muted">
                Outgoing ({outgoing.length}) — {skill.preferred_name} → Target
              </h3>
              {outgoing.length === 0 ? (
                <p className="rounded-xl border border-dashed border-ink/30 bg-[#FAF8F5] p-4 text-center text-xs text-muted">
                  No outgoing relationships.
                </p>
              ) : (
                <div className="space-y-2">
                  {outgoing.map((rel) => (
                    <div
                      key={rel.relationship_id}
                      className="rounded-xl border-2 border-ink bg-[#FAF8F5] p-3 text-xs space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`rounded border border-ink px-2 py-0.5 text-[10px] font-black ${getRelationshipTypeBadgeClass(rel.relationship_type)}`}
                        >
                          {rel.relationship_type}
                        </span>
                        <span
                          className={`rounded border px-1.5 py-0.5 text-[10px] font-black ${getVerificationBadgeClass(rel.verification_status)}`}
                        >
                          {rel.verification_status}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <Link
                          href={`/admin/knowledge/skills/${encodeURIComponent(rel.target_skill_id)}`}
                          className="font-black text-ink hover:underline"
                        >
                          → {counterpartNames[rel.target_skill_id] || rel.target_skill_id}{" "}
                          <span className="font-mono text-[11px] font-normal text-muted">
                            ({rel.target_skill_id})
                          </span>
                        </Link>
                        <Link
                          href={`/admin/knowledge/relationships/${encodeURIComponent(rel.relationship_id)}`}
                          className="text-[11px] font-bold text-ink underline shrink-0"
                        >
                          Inspect
                        </Link>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Incoming */}
            <div className="space-y-2">
              <h3 className="text-xs font-black uppercase tracking-wider text-muted">
                Incoming ({incoming.length}) — Source → {skill.preferred_name}
              </h3>
              {incoming.length === 0 ? (
                <p className="rounded-xl border border-dashed border-ink/30 bg-[#FAF8F5] p-4 text-center text-xs text-muted">
                  No incoming relationships.
                </p>
              ) : (
                <div className="space-y-2">
                  {incoming.map((rel) => (
                    <div
                      key={rel.relationship_id}
                      className="rounded-xl border-2 border-ink bg-[#FAF8F5] p-3 text-xs space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`rounded border border-ink px-2 py-0.5 text-[10px] font-black ${getRelationshipTypeBadgeClass(rel.relationship_type)}`}
                        >
                          {rel.relationship_type}
                        </span>
                        <span
                          className={`rounded border px-1.5 py-0.5 text-[10px] font-black ${getVerificationBadgeClass(rel.verification_status)}`}
                        >
                          {rel.verification_status}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <Link
                          href={`/admin/knowledge/skills/${encodeURIComponent(rel.source_skill_id)}`}
                          className="font-black text-ink hover:underline"
                        >
                          {counterpartNames[rel.source_skill_id] || rel.source_skill_id} →{" "}
                          <span className="font-mono text-[11px] font-normal text-muted">
                            ({rel.source_skill_id})
                          </span>
                        </Link>
                        <Link
                          href={`/admin/knowledge/relationships/${encodeURIComponent(rel.relationship_id)}`}
                          className="text-[11px] font-bold text-ink underline shrink-0"
                        >
                          Inspect
                        </Link>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </section>
      )}

      {/* Tab 4: External Identifiers */}
      {activeTab === "EXTERNAL_IDS" && (
        <EntityExternalIdsSection externalIds={externalIds} sources={sources} />
      )}

      {isEditOpen && (
        <SkillFormModal
          mode="edit"
          initialSkill={skill}
          domains={allDomains}
          onClose={() => setIsEditOpen(false)}
          onSuccess={(updated) => {
            setIsEditOpen(false);
            setSkill(updated);
            setFeedback(`Updated canonical skill "${updated.preferred_name}".`);
            void refreshProfile();
          }}
        />
      )}

      {isAddRelOpen && (
        <RelationshipFormModal
          mode="create"
          initialSourceSkillId={skill.skill_id}
          initialSourceName={skill.preferred_name}
          sources={sources}
          onClose={() => setIsAddRelOpen(false)}
          onSuccess={() => {
            setIsAddRelOpen(false);
            setFeedback("Created new canonical skill relationship.");
            void refreshProfile();
          }}
        />
      )}

      <KnowledgeConfirmDialog
        isOpen={isRetireOpen}
        title="Retire Canonical Skill"
        entitySummary={`${skill.skill_id} — ${skill.preferred_name}`}
        description="Retiring transitions this skill to status = RETIRED while preserving all historical references."
        warningNote={`Currently linked to ${totalRelationships} relationship(s), ${aliases.length} alias(es), and ${assignedDomains.length} domain(s). Soft retirement prevents unsafe hard deletion.`}
        confirmLabel="Confirm Retire"
        tone="warning"
        isProcessing={isRetiring}
        error={retireError}
        onCancel={() => setIsRetireOpen(false)}
        onConfirm={() => void handleConfirmRetire()}
      />
    </div>
  );
}
