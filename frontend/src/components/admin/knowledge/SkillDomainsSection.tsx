"use client";

import { useState, type FormEvent } from "react";
import { Layers, Plus, Trash2 } from "lucide-react";

import {
  associateSkillDomain,
  removeSsksSkillDomain,
  type DomainItem,
} from "@/lib/ssksApi";
import {
  Button,
  ConfirmationModal,
  EmptyState,
  ErrorState,
  LoadingState,
  StatusBadge,
} from "@/components/admin/ui";
import { extractSsksErrorMessage } from "./knowledgeHelpers";

export interface SkillDomainsSectionProps {
  skillId: string;
  skillName: string;
  associatedDomains: DomainItem[];
  allDomains: DomainItem[];
  isLoading: boolean;
  error: string | null;
  onRefreshDomains: () => Promise<void> | void;
}

export function SkillDomainsSection({
  skillId,
  skillName,
  associatedDomains,
  allDomains,
  isLoading,
  error,
  onRefreshDomains,
}: SkillDomainsSectionProps) {
  const associatedIds = new Set(associatedDomains.map((d) => d.domain_id));
  // Prevent duplicates and restrict new associations to ACTIVE domains.
  const eligibleDomains = allDomains.filter(
    (d) => d.status === "ACTIVE" && !associatedIds.has(d.domain_id),
  );

  const [selectedDomainId, setSelectedDomainId] = useState("");
  const [isAssociating, setIsAssociating] = useState(false);
  const [removeTarget, setRemoveTarget] = useState<DomainItem | null>(null);
  const [isRemoving, setIsRemoving] = useState(false);
  const [removeError, setRemoveError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; message: string } | null>(
    null,
  );

  const handleAddAssociation = async (event: FormEvent) => {
    event.preventDefault();
    if (!selectedDomainId || isAssociating) return;
    setFeedback(null);
    setIsAssociating(true);
    try {
      await associateSkillDomain(skillId, selectedDomainId);
      const added = allDomains.find((d) => d.domain_id === selectedDomainId);
      setSelectedDomainId("");
      setFeedback({
        type: "success",
        message: `Associated domain "${added?.name ?? selectedDomainId}" with ${skillName}.`,
      });
      await onRefreshDomains();
    } catch (err) {
      setFeedback({
        type: "error",
        message: extractSsksErrorMessage(err, "Failed to associate domain."),
      });
    } finally {
      setIsAssociating(false);
    }
  };

  const handleConfirmRemove = async () => {
    if (!removeTarget || isRemoving) return;
    setIsRemoving(true);
    setRemoveError(null);
    try {
      await removeSsksSkillDomain(skillId, removeTarget.domain_id);
      const removedName = removeTarget.name;
      setRemoveTarget(null);
      setFeedback({
        type: "success",
        message: `Removed domain "${removedName}" from ${skillName}.`,
      });
      await onRefreshDomains();
    } catch (err) {
      setRemoveError(extractSsksErrorMessage(err, "Failed to remove domain association."));
    } finally {
      setIsRemoving(false);
    }
  };

  return (
    <section className="rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Layers className="size-4 text-[#5b3df5]" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-[#141413]">Associated Domains</h3>
        </div>
        {!isLoading && !error && (
          <span className="rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-0.5 text-xs font-semibold text-[#5a5663]">
            {associatedDomains.length}
          </span>
        )}
      </div>

      {feedback && (
        <div
          role={feedback.type === "error" ? "alert" : "status"}
          className={`mt-3 rounded-[12px] border px-3.5 py-2.5 text-xs font-medium ${
            feedback.type === "success"
              ? "border-[#bfe8cb] bg-[#dcf5e3]/75 text-[#14592f]"
              : "border-[#efc2c2] bg-[#fff5f5] text-[#842a2a]"
          }`}
        >
          {feedback.message}
        </div>
      )}

      {/* Assign eligible active domain */}
      <form
        onSubmit={(e) => {
          void handleAddAssociation(e);
        }}
        className="mt-3 flex flex-wrap items-center gap-2"
      >
        <select
          aria-label="Select domain to associate with skill"
          value={selectedDomainId}
          disabled={isAssociating || isLoading || eligibleDomains.length === 0}
          onChange={(e) => setSelectedDomainId(e.target.value)}
          className="min-h-9 min-w-[200px] flex-1 rounded-[10px] border border-[#ddd7cb] bg-white px-3 text-xs font-medium text-[#1d1b24] outline-none focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 disabled:bg-[#faf8f5] disabled:opacity-60"
        >
          <option value="">
            {eligibleDomains.length === 0
              ? "All active domains already associated"
              : "Assign an active domain…"}
          </option>
          {eligibleDomains.map((dom) => (
            <option key={dom.domain_id} value={dom.domain_id}>
              {dom.name} ({dom.code})
            </option>
          ))}
        </select>

        <Button
          type="submit"
          variant="subtle"
          size="sm"
          loading={isAssociating}
          disabled={!selectedDomainId || isAssociating || isLoading}
          leftIcon={<Plus className="size-3.5" aria-hidden="true" />}
        >
          Add Domain
        </Button>
      </form>

      <div className="mt-3">
        {isLoading ? (
          <LoadingState variant="inline" message="Loading associated domains…" />
        ) : error ? (
          <ErrorState variant="banner" title="Could not load domains" message={error} />
        ) : associatedDomains.length === 0 ? (
          <EmptyState
            compact
            title="No domains associated"
            description="Select an active domain above to classify this skill."
            className="border-dashed bg-[#faf8f5]/60"
          />
        ) : (
          <ul className="divide-y divide-[#efebe3] rounded-[12px] border border-[#efebe3]">
            {associatedDomains.map((dom) => (
              <li
                key={dom.domain_id}
                className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-sm"
              >
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="font-semibold text-[#1d1b24]">{dom.name}</span>
                  <span className="rounded border border-[#e4dfd5] bg-[#faf8f5] px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#6b6979]">
                    {dom.code}
                  </span>
                  <StatusBadge status={dom.status} />
                </div>

                <Button
                  variant="dangerOutline"
                  size="sm"
                  aria-label={`Remove domain ${dom.name}`}
                  onClick={() => {
                    setRemoveError(null);
                    setRemoveTarget(dom);
                  }}
                  leftIcon={<Trash2 className="size-3.5" aria-hidden="true" />}
                >
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <ConfirmationModal
        open={Boolean(removeTarget)}
        variant="destructive"
        title={removeTarget ? `Remove "${removeTarget.name}" from skill?` : "Remove domain?"}
        description={
          removeTarget
            ? `This removes the association between ${skillName} (${skillId}) and domain ${removeTarget.name} (${removeTarget.code}). Neither the skill nor the domain is deleted.`
            : ""
        }
        confirmLabel="Remove association"
        cancelLabel="Cancel"
        isLoading={isRemoving}
        disabled={isRemoving}
        error={removeError}
        onCancel={() => {
          if (!isRemoving) {
            setRemoveError(null);
            setRemoveTarget(null);
          }
        }}
        onConfirm={handleConfirmRemove}
      />
    </section>
  );
}
