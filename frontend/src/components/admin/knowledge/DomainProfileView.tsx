"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  Edit3,
  Globe,
  PowerOff,
  RotateCcw,
  Trash2,
  UserCheck,
} from "lucide-react";

import {
  fetchSsksDomainById,
  fetchSsksRolesAll,
  fetchSsksSkillsAll,
  removeSsksRoleDomain,
  removeSsksSkillDomain,
  retireSsksDomain,
  type DomainItem,
  type RoleItem,
  type SkillItem,
} from "@/lib/ssksApi";
import { formatEnumLabel, formatKnowledgeError, getStatusBadgeClass } from "./knowledgeHelpers";
import { KnowledgeWorkspaceNav } from "./KnowledgeWorkspaceNav";
import { DomainFormModal } from "./KnowledgeModals";
import { KnowledgeConfirmDialog } from "./KnowledgeConfirmDialog";

interface DomainProfileViewProps {
  domainId: string;
  initialDomain: DomainItem | null;
  initialSkills: SkillItem[];
  initialRoles: RoleItem[];
  backQuery?: string;
  initialError?: string | null;
}

export function DomainProfileView({
  domainId,
  initialDomain,
  initialSkills,
  initialRoles,
  backQuery = "",
  initialError = null,
}: DomainProfileViewProps) {
  const [domain, setDomain] = useState<DomainItem | null>(initialDomain);
  const [skills, setSkills] = useState<SkillItem[]>(initialSkills);
  const [roles, setRoles] = useState<RoleItem[]>(initialRoles);
  const [errorMsg, setErrorMsg] = useState<string | null>(initialError);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [isEditOpen, setIsEditOpen] = useState(false);
  const [isRetireOpen, setIsRetireOpen] = useState(false);
  const [isRetiring, setIsRetiring] = useState(false);
  const [retireError, setRetireError] = useState<string | null>(null);

  const [unlinkTarget, setUnlinkTarget] = useState<{
    kind: "SKILL" | "ROLE";
    id: string;
    name: string;
  } | null>(null);
  const [isUnlinking, setIsUnlinking] = useState(false);
  const [unlinkError, setUnlinkError] = useState<string | null>(null);

  const backHref = `/admin/knowledge/domains${backQuery}`;

  const refreshProfile = useCallback(async () => {
    setErrorMsg(null);
    try {
      const [d, s, r] = await Promise.all([
        fetchSsksDomainById(domainId),
        fetchSsksSkillsAll({ domain_id: domainId }),
        fetchSsksRolesAll({ domain_id: domainId }),
      ]);
      setDomain(d);
      setSkills(s);
      setRoles(r);
    } catch (err) {
      setErrorMsg(formatKnowledgeError(err, "Failed to reload domain profile.").message);
    }
  }, [domainId]);

  const handleConfirmRetire = async () => {
    if (!domain) return;
    setIsRetiring(true);
    setRetireError(null);
    try {
      await retireSsksDomain(domain.domain_id);
      setIsRetireOpen(false);
      setFeedback(`Retired domain "${domain.name}" (${domain.domain_id}).`);
      await refreshProfile();
    } catch (err) {
      setRetireError(formatKnowledgeError(err, "Failed to retire domain.").message);
    } finally {
      setIsRetiring(false);
    }
  };

  const handleConfirmUnlink = async () => {
    if (!unlinkTarget || !domain) return;
    setIsUnlinking(true);
    setUnlinkError(null);
    try {
      if (unlinkTarget.kind === "SKILL") {
        await removeSsksSkillDomain(unlinkTarget.id, domain.domain_id);
      } else {
        await removeSsksRoleDomain(unlinkTarget.id, domain.domain_id);
      }
      setFeedback(`Unlinked ${unlinkTarget.kind.toLowerCase()} ${unlinkTarget.id} from domain ${domain.domain_id}.`);
      setUnlinkTarget(null);
      await refreshProfile();
    } catch (err) {
      setUnlinkError(formatKnowledgeError(err, "Failed to unlink association.").message);
    } finally {
      setIsUnlinking(false);
    }
  };

  if (errorMsg || !domain) {
    return (
      <div className="space-y-4">
        <KnowledgeWorkspaceNav
          breadcrumbs={[
            { label: "Shared Knowledge", href: "/admin/knowledge" },
            { label: "Domains", href: backHref },
            { label: domainId },
          ]}
        />
        <div className="rounded-2xl border-2 border-ink bg-[#ffbaba]/60 p-6 text-xs text-ink space-y-3">
          <div className="flex items-center gap-2 font-black text-sm">
            <AlertCircle className="size-4 text-red-700" />
            <span>Unable to load domain profile ({domainId})</span>
          </div>
          <p className="font-medium">{errorMsg || "Canonical domain not found."}</p>
          <div className="flex items-center gap-2">
            <Link
              href={backHref}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-3 py-1.5 font-black text-ink"
            >
              <ArrowLeft className="size-3.5" />
              Back to Domains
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
          { label: "Domains", href: backHref },
          { label: `${domain.name} (${domain.domain_id})` },
        ]}
      />

      <div className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="flex size-12 shrink-0 items-center justify-center rounded-xl border-2 border-ink bg-[#D0FFA4]">
              <Globe className="size-6 text-ink" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded border border-ink bg-[#FAF8F5] px-2 py-0.5 font-mono text-xs font-black text-ink">
                  {domain.domain_id}
                </span>
                <span className="rounded border border-ink bg-[#FAF8F5] px-2 py-0.5 font-mono text-xs font-bold text-ink">
                  Code: {domain.code}
                </span>
                <span
                  className={`rounded border px-2 py-0.5 text-[10px] font-black ${getStatusBadgeClass(domain.status)}`}
                >
                  {domain.status}
                </span>
              </div>
              <h1 className="mt-1 text-xl font-black text-ink">{domain.name}</h1>
              <p className="mt-1 text-xs text-muted">
                {domain.description || "No description recorded for this domain."}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href={backHref}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#FAF8F5] px-3 py-1.5 text-xs font-bold text-ink"
            >
              <ArrowLeft className="size-3.5" />
              Back to Domains
            </Link>
            <button
              type="button"
              onClick={() => setIsEditOpen(true)}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#FFE66D] px-3 py-1.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] cursor-pointer"
            >
              <Edit3 className="size-3.5" />
              Edit Domain
            </button>
            {domain.status !== "RETIRED" && (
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
      </div>

      {feedback && (
        <div className="flex items-center justify-between rounded-xl border-2 border-ink bg-[#d0ffa4] px-4 py-2.5 text-xs font-black text-ink">
          <span>{feedback}</span>
          <button type="button" onClick={() => setFeedback(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Associated Skills */}
        <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-3">
          <div className="flex items-center justify-between border-b-2 border-ink/10 pb-2.5">
            <h2 className="flex items-center gap-2 text-sm font-black text-ink">
              <BookOpen className="size-4" />
              Associated Canonical Skills ({skills.length})
            </h2>
            <Link
              href={`/admin/knowledge/skills?domain_id=${encodeURIComponent(domain.domain_id)}`}
              className="text-xs font-bold text-ink underline"
            >
              Open in Skills
            </Link>
          </div>

          {skills.length === 0 ? (
            <p className="rounded-xl border border-dashed border-ink/30 bg-[#FAF8F5] p-4 text-center text-xs text-muted">
              No canonical skills are currently associated with this domain.
            </p>
          ) : (
            <div className="max-h-96 overflow-y-auto divide-y divide-ink/10">
              {skills.map((sk) => (
                <div key={sk.skill_id} className="flex items-center justify-between gap-2 py-2.5 text-xs">
                  <div className="min-w-0">
                    <Link
                      href={`/admin/knowledge/skills/${encodeURIComponent(sk.skill_id)}`}
                      className="block truncate font-black text-ink hover:underline"
                    >
                      {sk.preferred_name}
                    </Link>
                    <p className="font-mono text-[10px] text-muted">
                      {sk.skill_id} · {formatEnumLabel(sk.skill_type)} · {sk.status}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setUnlinkError(null);
                      setUnlinkTarget({ kind: "SKILL", id: sk.skill_id, name: sk.preferred_name });
                    }}
                    className="rounded border border-ink bg-white p-1.5 text-ink hover:bg-[#ffbaba] cursor-pointer shrink-0"
                    title="Unlink skill from domain"
                  >
                    <Trash2 className="size-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Associated Roles */}
        <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-3">
          <div className="flex items-center justify-between border-b-2 border-ink/10 pb-2.5">
            <h2 className="flex items-center gap-2 text-sm font-black text-ink">
              <UserCheck className="size-4" />
              Associated Canonical Roles ({roles.length})
            </h2>
            <Link
              href={`/admin/knowledge/roles?domain_id=${encodeURIComponent(domain.domain_id)}`}
              className="text-xs font-bold text-ink underline"
            >
              Open in Roles
            </Link>
          </div>

          {roles.length === 0 ? (
            <p className="rounded-xl border border-dashed border-ink/30 bg-[#FAF8F5] p-4 text-center text-xs text-muted">
              No canonical roles are currently associated with this domain.
            </p>
          ) : (
            <div className="max-h-96 overflow-y-auto divide-y divide-ink/10">
              {roles.map((rl) => (
                <div key={rl.role_id} className="flex items-center justify-between gap-2 py-2.5 text-xs">
                  <div className="min-w-0">
                    <Link
                      href={`/admin/knowledge/roles/${encodeURIComponent(rl.role_id)}`}
                      className="block truncate font-black text-ink hover:underline"
                    >
                      {rl.preferred_name}
                    </Link>
                    <p className="font-mono text-[10px] text-muted">
                      {rl.role_id} · {rl.status}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setUnlinkError(null);
                      setUnlinkTarget({ kind: "ROLE", id: rl.role_id, name: rl.preferred_name });
                    }}
                    className="rounded border border-ink bg-white p-1.5 text-ink hover:bg-[#ffbaba] cursor-pointer shrink-0"
                    title="Unlink role from domain"
                  >
                    <Trash2 className="size-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {isEditOpen && (
        <DomainFormModal
          mode="edit"
          initialDomain={domain}
          onClose={() => setIsEditOpen(false)}
          onSuccess={(updated) => {
            setIsEditOpen(false);
            setDomain(updated);
            setFeedback(`Updated domain "${updated.name}".`);
            void refreshProfile();
          }}
        />
      )}

      <KnowledgeConfirmDialog
        isOpen={isRetireOpen}
        title="Retire Industry Domain"
        entitySummary={`${domain.domain_id} — ${domain.name} (${domain.code})`}
        description="Retiring transitions this domain to status = RETIRED while preserving existing associations."
        warningNote={`Linked to ${skills.length} skill(s) and ${roles.length} role(s).`}
        confirmLabel="Confirm Retire"
        tone="warning"
        isProcessing={isRetiring}
        error={retireError}
        onCancel={() => setIsRetireOpen(false)}
        onConfirm={() => void handleConfirmRetire()}
      />

      <KnowledgeConfirmDialog
        isOpen={unlinkTarget !== null}
        title="Unlink Entity from Domain"
        entitySummary={
          unlinkTarget ? `${unlinkTarget.id} (${unlinkTarget.name}) <-/-> ${domain.domain_id}` : ""
        }
        description="Removes the domain association without deleting the canonical skill, role, or domain."
        confirmLabel="Unlink Association"
        tone="danger"
        isProcessing={isUnlinking}
        error={unlinkError}
        onCancel={() => setUnlinkTarget(null)}
        onConfirm={() => void handleConfirmUnlink()}
      />
    </div>
  );
}
