"use client";

import { useState } from "react";
import Link from "next/link";
import { Globe, Loader2, Plus, Trash2 } from "lucide-react";

import {
  associateRoleDomain,
  associateSkillDomain,
  removeSsksRoleDomain,
  removeSsksSkillDomain,
  type DomainItem,
} from "@/lib/ssksApi";
import { formatKnowledgeError, getStatusBadgeClass } from "./knowledgeHelpers";
import { KnowledgeConfirmDialog } from "./KnowledgeConfirmDialog";

interface EntityDomainsSectionProps {
  entityKind: "SKILL" | "ROLE";
  entityId: string;
  entityName: string;
  assignedDomains: DomainItem[];
  allDomains: DomainItem[];
  onUpdated: () => Promise<void> | void;
}

export function EntityDomainsSection({
  entityKind,
  entityId,
  entityName,
  assignedDomains,
  allDomains,
  onUpdated,
}: EntityDomainsSectionProps) {
  const [selectedDomainId, setSelectedDomainId] = useState("");
  const [isLinking, setIsLinking] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [unlinkTarget, setUnlinkTarget] = useState<DomainItem | null>(null);
  const [isUnlinking, setIsUnlinking] = useState(false);
  const [unlinkError, setUnlinkError] = useState<string | null>(null);

  const assignedIds = new Set(assignedDomains.map((d) => d.domain_id));
  const availableDomains = allDomains.filter((d) => !assignedIds.has(d.domain_id) && d.status === "ACTIVE");

  const handleLinkDomain = async () => {
    if (!selectedDomainId) return;
    setIsLinking(true);
    setActionError(null);
    try {
      if (entityKind === "SKILL") {
        await associateSkillDomain(entityId, selectedDomainId);
      } else {
        await associateRoleDomain(entityId, selectedDomainId);
      }
      setSelectedDomainId("");
      await onUpdated();
    } catch (err) {
      setActionError(formatKnowledgeError(err, "Failed to associate domain.").message);
    } finally {
      setIsLinking(false);
    }
  };

  const handleConfirmUnlink = async () => {
    if (!unlinkTarget) return;
    setIsUnlinking(true);
    setUnlinkError(null);
    try {
      if (entityKind === "SKILL") {
        await removeSsksSkillDomain(entityId, unlinkTarget.domain_id);
      } else {
        await removeSsksRoleDomain(entityId, unlinkTarget.domain_id);
      }
      setUnlinkTarget(null);
      await onUpdated();
    } catch (err) {
      setUnlinkError(formatKnowledgeError(err, "Failed to remove domain association.").message);
    } finally {
      setIsUnlinking(false);
    }
  };

  return (
    <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b-2 border-ink/10 pb-3">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-black text-ink">
            <Globe className="size-4" />
            Associated Domains ({assignedDomains.length})
          </h3>
          <p className="text-xs text-muted">
            Link or unlink active domains associated with this canonical {entityKind.toLowerCase()}.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedDomainId}
            disabled={isLinking || availableDomains.length === 0}
            onChange={(e) => {
              setSelectedDomainId(e.target.value);
              setActionError(null);
            }}
            className="rounded-lg border-2 border-ink bg-[#FAF8F5] px-2.5 py-1.5 text-xs font-bold text-ink focus:outline-none disabled:opacity-50"
          >
            <option value="">
              {availableDomains.length === 0 ? "All active domains linked" : "Select active domain..."}
            </option>
            {availableDomains.map((d) => (
              <option key={d.domain_id} value={d.domain_id}>
                {d.name} ({d.code})
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={isLinking || !selectedDomainId}
            onClick={() => void handleLinkDomain()}
            className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-[#D0FFA4] px-3 py-1.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] hover:bg-[#beff80] disabled:opacity-50 cursor-pointer"
          >
            {isLinking ? <Loader2 className="size-3.5 animate-spin" /> : <Plus className="size-3.5" />}
            Add Domain
          </button>
        </div>
      </div>

      {actionError && (
        <div className="rounded-lg border-2 border-ink bg-[#ffbaba] p-2.5 text-xs font-bold text-ink">
          {actionError}
        </div>
      )}

      {assignedDomains.length === 0 ? (
        <p className="rounded-xl border border-dashed border-ink/30 bg-[#FAF8F5] p-4 text-center text-xs font-medium text-muted">
          No domains are currently associated with this {entityKind.toLowerCase()}.
        </p>
      ) : (
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          {assignedDomains.map((domain) => (
            <div
              key={domain.domain_id}
              className="flex items-center justify-between gap-2 rounded-xl border-2 border-ink bg-[#FAF8F5] p-3"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <Link
                    href={`/admin/knowledge/domains/${encodeURIComponent(domain.domain_id)}`}
                    className="truncate text-xs font-black text-ink hover:underline"
                  >
                    {domain.name}
                  </Link>
                  <span
                    className={`rounded border px-1.5 py-0.5 text-[10px] font-black ${getStatusBadgeClass(domain.status)}`}
                  >
                    {domain.status}
                  </span>
                </div>
                <p className="mt-0.5 font-mono text-[11px] text-muted">
                  {domain.domain_id} · Code: {domain.code}
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setUnlinkError(null);
                  setUnlinkTarget(domain);
                }}
                className="rounded-lg border border-ink bg-white p-1.5 text-ink hover:bg-[#ffbaba] cursor-pointer"
                title={`Remove ${domain.name}`}
              >
                <Trash2 className="size-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}

      <KnowledgeConfirmDialog
        isOpen={unlinkTarget !== null}
        title="Remove Domain Association"
        entitySummary={
          unlinkTarget ? `${entityId} (${entityName}) <-/-> ${unlinkTarget.domain_id} (${unlinkTarget.name})` : ""
        }
        description="Removing this association only unlinks the domain from this canonical entity. Neither the domain nor the canonical record itself is deleted."
        confirmLabel="Remove Association"
        tone="danger"
        isProcessing={isUnlinking}
        error={unlinkError}
        onCancel={() => setUnlinkTarget(null)}
        onConfirm={() => void handleConfirmUnlink()}
      />
    </section>
  );
}
