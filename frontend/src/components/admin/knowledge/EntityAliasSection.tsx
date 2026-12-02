"use client";

import { useState } from "react";
import { Check, Edit3, Loader2, Plus, ShieldCheck, Tag, Trash2, X } from "lucide-react";

import {
  createSsksRoleAlias,
  createSsksSkillAlias,
  deleteSsksRoleAlias,
  deleteSsksSkillAlias,
  updateSsksRoleAlias,
  updateSsksSkillAlias,
  verifySsksRoleAlias,
  verifySsksSkillAlias,
  type AliasVerificationStatus,
  type KnowledgeSourceItem,
  type RoleAliasItem,
  type SkillAliasItem,
} from "@/lib/ssksApi";
import { formatKnowledgeError, getVerificationBadgeClass } from "./knowledgeHelpers";
import { KnowledgeConfirmDialog } from "./KnowledgeConfirmDialog";

type AliasRow = SkillAliasItem | RoleAliasItem;

interface EntityAliasSectionProps {
  entityKind: "SKILL" | "ROLE";
  entityId: string;
  entityName: string;
  aliases: AliasRow[];
  sources: KnowledgeSourceItem[];
  onUpdated: () => Promise<void> | void;
}

export function EntityAliasSection({
  entityKind,
  entityId,
  entityName,
  aliases,
  sources,
  onUpdated,
}: EntityAliasSectionProps) {
  const sourceMap = new Map(sources.map((s) => [s.source_id, `${s.source_code} — ${s.source_name}`]));

  const [newAliasText, setNewAliasText] = useState("");
  const [newVerification, setNewVerification] = useState<AliasVerificationStatus>("VERIFIED");
  const [newSourceId, setNewSourceId] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [editSourceId, setEditSourceId] = useState("");
  const [isSavingEdit, setIsSavingEdit] = useState(false);
  const [busyAliasId, setBusyAliasId] = useState<string | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<AliasRow | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const handleCreateAlias = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = newAliasText.trim();
    if (!cleaned) {
      setFormError("Alias text is required.");
      return;
    }
    if (cleaned.length > 255) {
      setFormError("Alias text must be 255 characters or fewer.");
      return;
    }

    setIsCreating(true);
    setFormError(null);
    setFeedback(null);
    try {
      const payload = {
        alias_text: cleaned,
        verification_status: newVerification,
        source_id: newSourceId || null,
      };
      if (entityKind === "SKILL") {
        await createSsksSkillAlias(entityId, payload);
      } else {
        await createSsksRoleAlias(entityId, payload);
      }
      setNewAliasText("");
      setNewSourceId("");
      setFeedback(`Added alias "${cleaned}".`);
      await onUpdated();
    } catch (err) {
      setFormError(formatKnowledgeError(err, "Failed to add alias.").message);
    } finally {
      setIsCreating(false);
    }
  };

  const handleSaveEdit = async (alias: AliasRow) => {
    const cleaned = editText.trim();
    if (!cleaned) {
      setFormError("Alias text cannot be empty.");
      return;
    }
    setIsSavingEdit(true);
    setFormError(null);
    setFeedback(null);
    try {
      const payload = { alias_text: cleaned, source_id: editSourceId || null };
      if (entityKind === "SKILL") {
        await updateSsksSkillAlias(alias.alias_id, payload);
      } else {
        await updateSsksRoleAlias(alias.alias_id, payload);
      }
      setEditingId(null);
      setFeedback(`Updated alias "${cleaned}".`);
      await onUpdated();
    } catch (err) {
      setFormError(formatKnowledgeError(err, "Failed to update alias.").message);
    } finally {
      setIsSavingEdit(false);
    }
  };

  const handleToggleVerify = async (alias: AliasRow) => {
    const nextStatus: AliasVerificationStatus =
      alias.verification_status === "VERIFIED" ? "UNVERIFIED" : "VERIFIED";
    setBusyAliasId(alias.alias_id);
    setFormError(null);
    setFeedback(null);
    try {
      if (entityKind === "SKILL") {
        await verifySsksSkillAlias(alias.alias_id, nextStatus);
      } else {
        await verifySsksRoleAlias(alias.alias_id, nextStatus);
      }
      setFeedback(`Updated verification status for "${alias.alias_text}" to ${nextStatus}.`);
      await onUpdated();
    } catch (err) {
      setFormError(formatKnowledgeError(err, "Failed to update verification status.").message);
    } finally {
      setBusyAliasId(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setIsDeleting(true);
    setDeleteError(null);
    try {
      if (entityKind === "SKILL") {
        await deleteSsksSkillAlias(deleteTarget.alias_id);
      } else {
        await deleteSsksRoleAlias(deleteTarget.alias_id);
      }
      setFeedback(`Deleted alias "${deleteTarget.alias_text}".`);
      setDeleteTarget(null);
      await onUpdated();
    } catch (err) {
      setDeleteError(formatKnowledgeError(err, "Failed to delete alias.").message);
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-4">
      <div className="border-b-2 border-ink/10 pb-3">
        <h3 className="flex items-center gap-2 text-sm font-black text-ink">
          <Tag className="size-4" />
          Aliases ({aliases.length})
        </h3>
        <p className="text-xs text-muted">
          Only <span className="font-bold text-ink">VERIFIED</span> aliases are indexed for live normalization matching.
        </p>
      </div>

      {/* Add Alias Form */}
      <form onSubmit={handleCreateAlias} className="grid grid-cols-1 gap-2 rounded-xl border-2 border-ink bg-[#FAF8F5] p-3 sm:grid-cols-12">
        <div className="sm:col-span-5">
          <label className="block text-[10px] font-black uppercase text-muted">Alias Text *</label>
          <input
            type="text"
            value={newAliasText}
            disabled={isCreating}
            onChange={(e) => {
              setNewAliasText(e.target.value);
              setFormError(null);
            }}
            placeholder={`e.g. Alternative name for ${entityName}`}
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-1.5 text-xs font-medium text-ink focus:outline-none"
          />
        </div>
        <div className="sm:col-span-3">
          <label className="block text-[10px] font-black uppercase text-muted">Verification</label>
          <select
            value={newVerification}
            disabled={isCreating}
            onChange={(e) => setNewVerification(e.target.value as AliasVerificationStatus)}
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2 py-1.5 text-xs font-bold text-ink focus:outline-none"
          >
            <option value="VERIFIED">VERIFIED</option>
            <option value="UNVERIFIED">UNVERIFIED</option>
          </select>
        </div>
        <div className="sm:col-span-2">
          <label className="block text-[10px] font-black uppercase text-muted">Source</label>
          <select
            value={newSourceId}
            disabled={isCreating}
            onChange={(e) => setNewSourceId(e.target.value)}
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2 py-1.5 text-xs font-medium text-ink focus:outline-none"
          >
            <option value="">None</option>
            {sources.map((s) => (
              <option key={s.source_id} value={s.source_id}>
                {s.source_code}
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-end sm:col-span-2">
          <button
            type="submit"
            disabled={isCreating}
            className="inline-flex w-full items-center justify-center gap-1 rounded-lg border-2 border-ink bg-[#FFE66D] px-3 py-1.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] hover:bg-[#ffd633] disabled:opacity-50 cursor-pointer"
          >
            {isCreating ? <Loader2 className="size-3.5 animate-spin" /> : <Plus className="size-3.5" />}
            Add Alias
          </button>
        </div>
      </form>

      {formError && (
        <div className="rounded-lg border-2 border-ink bg-[#ffbaba] p-2.5 text-xs font-bold text-ink">
          {formError}
        </div>
      )}
      {feedback && (
        <div className="rounded-lg border-2 border-ink bg-[#d0ffa4] p-2.5 text-xs font-bold text-ink">
          {feedback}
        </div>
      )}

      {aliases.length === 0 ? (
        <p className="rounded-xl border border-dashed border-ink/30 bg-[#FAF8F5] p-4 text-center text-xs font-medium text-muted">
          No aliases registered for {entityName} yet.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b-2 border-ink bg-[#FAF8F5] text-[10px] font-black uppercase tracking-wider text-muted">
                <th className="px-3 py-2">Alias</th>
                <th className="px-3 py-2">Normalized</th>
                <th className="px-3 py-2">Source</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ink/10">
              {aliases.map((alias) => {
                const isEditing = editingId === alias.alias_id;
                const isBusy = busyAliasId === alias.alias_id;
                return (
                  <tr key={alias.alias_id} className="hover:bg-[#FAF8F5]">
                    <td className="px-3 py-2.5 font-bold text-ink">
                      {isEditing ? (
                        <input
                          type="text"
                          value={editText}
                          disabled={isSavingEdit}
                          onChange={(e) => setEditText(e.target.value)}
                          className="w-full rounded border-2 border-ink bg-white px-2 py-1 text-xs font-bold text-ink"
                        />
                      ) : (
                        alias.alias_text
                      )}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-muted">
                      {alias.normalized_alias}
                    </td>
                    <td className="px-3 py-2.5 text-muted">
                      {isEditing ? (
                        <select
                          value={editSourceId}
                          disabled={isSavingEdit}
                          onChange={(e) => setEditSourceId(e.target.value)}
                          className="rounded border-2 border-ink bg-white px-2 py-1 text-xs text-ink"
                        >
                          <option value="">None</option>
                          {sources.map((s) => (
                            <option key={s.source_id} value={s.source_id}>
                              {s.source_code}
                            </option>
                          ))}
                        </select>
                      ) : alias.source_id ? (
                        sourceMap.get(alias.source_id) || alias.source_id.slice(0, 8)
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={`inline-block rounded border px-2 py-0.5 text-[10px] font-black ${getVerificationBadgeClass(alias.verification_status)}`}
                      >
                        {alias.verification_status}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        {isEditing ? (
                          <>
                            <button
                              type="button"
                              disabled={isSavingEdit}
                              onClick={() => void handleSaveEdit(alias)}
                              className="inline-flex items-center gap-1 rounded border border-ink bg-[#d0ffa4] px-2 py-1 text-[11px] font-black text-ink cursor-pointer"
                            >
                              {isSavingEdit ? <Loader2 className="size-3 animate-spin" /> : <Check className="size-3" />}
                              Save
                            </button>
                            <button
                              type="button"
                              disabled={isSavingEdit}
                              onClick={() => setEditingId(null)}
                              className="inline-flex items-center rounded border border-ink bg-white p-1 text-ink cursor-pointer"
                            >
                              <X className="size-3" />
                            </button>
                          </>
                        ) : (
                          <>
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleToggleVerify(alias)}
                              className="inline-flex items-center gap-1 rounded border border-ink bg-white px-2 py-1 text-[11px] font-bold text-ink hover:bg-[#7df9ff]/40 cursor-pointer"
                              title="Toggle verification status"
                            >
                              {isBusy ? <Loader2 className="size-3 animate-spin" /> : <ShieldCheck className="size-3" />}
                              {alias.verification_status === "VERIFIED" ? "Unverify" : "Verify"}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingId(alias.alias_id);
                                setEditText(alias.alias_text);
                                setEditSourceId(alias.source_id ?? "");
                                setFormError(null);
                              }}
                              className="rounded border border-ink bg-white p-1 text-ink hover:bg-[#fff9f2] cursor-pointer"
                              title="Edit alias"
                            >
                              <Edit3 className="size-3" />
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setDeleteError(null);
                                setDeleteTarget(alias);
                              }}
                              className="rounded border border-ink bg-white p-1 text-ink hover:bg-[#ffbaba] cursor-pointer"
                              title="Delete alias"
                            >
                              <Trash2 className="size-3" />
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <KnowledgeConfirmDialog
        isOpen={deleteTarget !== null}
        title="Delete Canonical Alias"
        entitySummary={deleteTarget ? `${deleteTarget.alias_text} (${entityId})` : ""}
        description="Deleting this alias permanently removes it from the SSKS taxonomy. If you only want to stop matching it during normalization, toggle its status to UNVERIFIED instead."
        confirmLabel="Delete Alias"
        tone="danger"
        isProcessing={isDeleting}
        error={deleteError}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void handleConfirmDelete()}
      />
    </section>
  );
}
