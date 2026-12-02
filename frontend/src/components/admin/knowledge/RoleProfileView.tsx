"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeft,
  Edit3,
  PowerOff,
  RotateCcw,
  UserCheck,
} from "lucide-react";

import {
  fetchSsksRoleAliases,
  fetchSsksRoleById,
  fetchSsksRoleDomains,
  fetchSsksRoleExternalIds,
  retireSsksRole,
  type DomainItem,
  type KnowledgeSourceItem,
  type RoleAliasItem,
  type RoleExternalIdItem,
  type RoleItem,
} from "@/lib/ssksApi";
import {
  formatDateTimeShort,
  formatKnowledgeError,
  getStatusBadgeClass,
} from "./knowledgeHelpers";
import { KnowledgeWorkspaceNav } from "./KnowledgeWorkspaceNav";
import { EntityDomainsSection } from "./EntityDomainsSection";
import { EntityAliasSection } from "./EntityAliasSection";
import { EntityExternalIdsSection } from "./EntityExternalIdsSection";
import { RoleFormModal } from "./KnowledgeModals";
import { KnowledgeConfirmDialog } from "./KnowledgeConfirmDialog";

type RoleProfileTab = "OVERVIEW" | "DOMAINS_ALIASES" | "EXTERNAL_IDS";

interface RoleProfileViewProps {
  roleId: string;
  initialRole: RoleItem | null;
  initialDomains: DomainItem[];
  allDomains: DomainItem[];
  initialAliases: RoleAliasItem[];
  initialExternalIds: RoleExternalIdItem[];
  sources: KnowledgeSourceItem[];
  backQuery?: string;
  initialError?: string | null;
}

export function RoleProfileView({
  roleId,
  initialRole,
  initialDomains,
  allDomains,
  initialAliases,
  initialExternalIds,
  sources,
  backQuery = "",
  initialError = null,
}: RoleProfileViewProps) {
  const [role, setRole] = useState<RoleItem | null>(initialRole);
  const [assignedDomains, setAssignedDomains] = useState<DomainItem[]>(initialDomains);
  const [aliases, setAliases] = useState<RoleAliasItem[]>(initialAliases);
  const [externalIds, setExternalIds] = useState<RoleExternalIdItem[]>(initialExternalIds);
  const [activeTab, setActiveTab] = useState<RoleProfileTab>("OVERVIEW");
  const [errorMsg, setErrorMsg] = useState<string | null>(initialError);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [isEditOpen, setIsEditOpen] = useState(false);
  const [isRetireOpen, setIsRetireOpen] = useState(false);
  const [isRetiring, setIsRetiring] = useState(false);
  const [retireError, setRetireError] = useState<string | null>(null);

  const refreshProfile = useCallback(async () => {
    setErrorMsg(null);
    try {
      const [rl, doms, als, exts] = await Promise.all([
        fetchSsksRoleById(roleId),
        fetchSsksRoleDomains(roleId),
        fetchSsksRoleAliases(roleId),
        fetchSsksRoleExternalIds(roleId),
      ]);
      setRole(rl);
      setAssignedDomains(doms);
      setAliases(als);
      setExternalIds(exts);
    } catch (err) {
      setErrorMsg(formatKnowledgeError(err, "Failed to reload role profile.").message);
    }
  }, [roleId]);

  const handleConfirmRetire = async () => {
    if (!role) return;
    setIsRetiring(true);
    setRetireError(null);
    try {
      await retireSsksRole(role.role_id);
      setIsRetireOpen(false);
      setFeedback(`Retired canonical role "${role.preferred_name}" (${role.role_id}).`);
      await refreshProfile();
    } catch (err) {
      setRetireError(formatKnowledgeError(err, "Failed to retire role.").message);
    } finally {
      setIsRetiring(false);
    }
  };

  const backHref = `/admin/knowledge/roles${backQuery}`;

  if (errorMsg || !role) {
    return (
      <div className="space-y-4">
        <KnowledgeWorkspaceNav
          breadcrumbs={[
            { label: "Shared Knowledge", href: "/admin/knowledge" },
            { label: "Roles", href: backHref },
            { label: roleId },
          ]}
        />
        <div className="rounded-2xl border-2 border-ink bg-[#ffbaba]/60 p-6 text-xs text-ink space-y-3">
          <div className="flex items-center gap-2 font-black text-sm">
            <AlertCircle className="size-4 text-red-700" />
            <span>Unable to load role profile ({roleId})</span>
          </div>
          <p className="font-medium">{errorMsg || "Canonical role not found."}</p>
          <div className="flex items-center gap-2">
            <Link
              href={backHref}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-3 py-1.5 font-black text-ink"
            >
              <ArrowLeft className="size-3.5" />
              Back to Roles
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

  return (
    <div className="space-y-5">
      <KnowledgeWorkspaceNav
        breadcrumbs={[
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Roles", href: backHref },
          { label: `${role.preferred_name} (${role.role_id})` },
        ]}
      />

      <div className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="flex size-12 shrink-0 items-center justify-center rounded-xl border-2 border-ink bg-[#FFE66D]">
              <UserCheck className="size-6 text-ink" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded border border-ink bg-[#FAF8F5] px-2 py-0.5 font-mono text-xs font-black text-ink">
                  {role.role_id}
                </span>
                <span
                  className={`rounded border px-2 py-0.5 text-[10px] font-black ${getStatusBadgeClass(role.status)}`}
                >
                  {role.status}
                </span>
              </div>
              <h1 className="mt-1 text-xl font-black text-ink">{role.preferred_name}</h1>
              <p className="mt-1 text-xs text-muted">Canonical Role Profile</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href={backHref}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#FAF8F5] px-3 py-1.5 text-xs font-bold text-ink hover:bg-white"
            >
              <ArrowLeft className="size-3.5" />
              Back to Roles
            </Link>
            <button
              type="button"
              onClick={() => setIsEditOpen(true)}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#FFE66D] px-3 py-1.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] cursor-pointer"
            >
              <Edit3 className="size-3.5" />
              Edit Role
            </button>
            {role.status !== "RETIRED" && (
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

        <div className="flex flex-wrap gap-2 border-t-2 border-ink/10 pt-3">
          {[
            { id: "OVERVIEW", label: "Overview & Metadata" },
            {
              id: "DOMAINS_ALIASES",
              label: `Domains (${assignedDomains.length}) & Aliases (${aliases.length})`,
            },
            { id: "EXTERNAL_IDS", label: `External IDs (${externalIds.length})` },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setActiveTab(t.id as RoleProfileTab)}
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

      {activeTab === "OVERVIEW" && (
        <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-4">
          <h2 className="text-sm font-black text-ink border-b-2 border-ink/10 pb-2">
            Canonical Metadata & Description
          </h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 text-xs">
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Role ID</span>
              <span className="mt-1 block font-mono font-bold text-ink">{role.role_id}</span>
            </div>
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Lifecycle Status</span>
              <span className="mt-1 block font-bold text-ink">{role.status}</span>
            </div>
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Summary Counts</span>
              <span className="mt-1 block font-bold text-ink">
                {assignedDomains.length} domains · {aliases.length} aliases · {externalIds.length} ext IDs
              </span>
            </div>
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Created At</span>
              <span className="mt-1 block font-bold text-ink">{formatDateTimeShort(role.created_at)}</span>
            </div>
            <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3">
              <span className="block text-[10px] font-black uppercase text-muted">Updated At</span>
              <span className="mt-1 block font-bold text-ink">{formatDateTimeShort(role.updated_at)}</span>
            </div>
          </div>
          <div className="rounded-xl border border-ink/20 bg-[#FAF8F5] p-3.5 text-xs">
            <span className="block text-[10px] font-black uppercase text-muted">Description</span>
            <p className="mt-1 leading-relaxed text-ink">
              {role.description || "No description has been recorded for this canonical role."}
            </p>
          </div>
        </section>
      )}

      {activeTab === "DOMAINS_ALIASES" && (
        <div className="space-y-5">
          <EntityDomainsSection
            entityKind="ROLE"
            entityId={role.role_id}
            entityName={role.preferred_name}
            assignedDomains={assignedDomains}
            allDomains={allDomains}
            onUpdated={refreshProfile}
          />
          <EntityAliasSection
            entityKind="ROLE"
            entityId={role.role_id}
            entityName={role.preferred_name}
            aliases={aliases}
            sources={sources}
            onUpdated={refreshProfile}
          />
        </div>
      )}

      {activeTab === "EXTERNAL_IDS" && (
        <EntityExternalIdsSection externalIds={externalIds} sources={sources} />
      )}

      {isEditOpen && (
        <RoleFormModal
          mode="edit"
          initialRole={role}
          domains={allDomains}
          onClose={() => setIsEditOpen(false)}
          onSuccess={(updated) => {
            setIsEditOpen(false);
            setRole(updated);
            setFeedback(`Updated canonical role "${updated.preferred_name}".`);
            void refreshProfile();
          }}
        />
      )}

      <KnowledgeConfirmDialog
        isOpen={isRetireOpen}
        title="Retire Canonical Role"
        entitySummary={`${role.role_id} — ${role.preferred_name}`}
        description="Retiring transitions this role to status = RETIRED while preserving all existing aliases and domain associations."
        warningNote={`Currently associated with ${aliases.length} alias(es) and ${assignedDomains.length} domain(s). Soft retirement prevents unsafe hard deletion.`}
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
