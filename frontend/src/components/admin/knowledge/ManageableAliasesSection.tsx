"use client";

import { useState, type FormEvent } from "react";
import { CheckCircle2, Pencil, Plus, ShieldAlert, Tag, Trash2 } from "lucide-react";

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
} from "@/lib/ssksApi";
import {
  Button,
  ConfirmationModal,
  EmptyState,
  ErrorState,
  LoadingState,
  StatusBadge,
} from "@/components/admin/ui";
import type { ReadOnlyAliasItem } from "./ReadOnlyMetadataSections";
import {
  VERIFICATION_STATUS_OPTIONS,
  extractSsksErrorMessage,
  validateAliasInput,
  type AliasFormValues,
  type FieldErrors,
} from "./knowledgeHelpers";

export interface ManageableAliasesSectionProps {
  entityKind: "SKILL" | "ROLE";
  entityId: string;
  entityName: string;
  entityStatus: string;
  aliases: ReadOnlyAliasItem[];
  sources: KnowledgeSourceItem[];
  sourcesMap: Map<string, KnowledgeSourceItem>;
  isLoading: boolean;
  error: string | null;
  onRefreshAliases: () => Promise<void> | void;
}

const INPUT_CLASS =
  "w-full rounded-[10px] border border-[#ddd7cb] bg-white px-3 py-1.5 text-sm text-[#1d1b24] outline-none transition-colors focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 disabled:bg-[#faf8f5] disabled:opacity-60";

export function ManageableAliasesSection({
  entityKind,
  entityId,
  entityName,
  entityStatus,
  aliases,
  sources,
  sourcesMap,
  isLoading,
  error,
  onRefreshAliases,
}: ManageableAliasesSectionProps) {
  const isRetired = entityStatus.toUpperCase() === "RETIRED";

  const [isAddOpen, setIsAddOpen] = useState(false);
  const [addValues, setAddValues] = useState<AliasFormValues>({
    alias_text: "",
    verification_status: "UNVERIFIED",
    source_id: "",
  });
  const [addFieldErrors, setAddFieldErrors] = useState<
    FieldErrors<"alias_text" | "verification_status">
  >({});
  const [isCreating, setIsCreating] = useState(false);

  const [editingAliasId, setEditingAliasId] = useState<string | null>(null);
  const [editValues, setEditValues] = useState<AliasFormValues>({
    alias_text: "",
    verification_status: "UNVERIFIED",
    source_id: "",
  });
  const [editFieldErrors, setEditFieldErrors] = useState<
    FieldErrors<"alias_text" | "verification_status">
  >({});
  const [isSavingEdit, setIsSavingEdit] = useState(false);
  const [verifyingId, setVerifyingId] = useState<string | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<ReadOnlyAliasItem | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const [mutationFeedback, setMutationFeedback] = useState<{
    type: "success" | "error";
    message: string;
  } | null>(null);

  const handleCreate = async (event: FormEvent) => {
    event.preventDefault();
    if (isCreating || isRetired) return;
    setMutationFeedback(null);

    const errors = validateAliasInput(addValues);
    setAddFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    setIsCreating(true);
    try {
      const payload = {
        alias_text: addValues.alias_text.trim(),
        verification_status: addValues.verification_status as AliasVerificationStatus,
        source_id: addValues.source_id.trim() || null,
      };
      if (entityKind === "SKILL") {
        await createSsksSkillAlias(entityId, payload);
      } else {
        await createSsksRoleAlias(entityId, payload);
      }
      setAddValues({ alias_text: "", verification_status: "UNVERIFIED", source_id: "" });
      setIsAddOpen(false);
      setMutationFeedback({
        type: "success",
        message: `Added alias "${payload.alias_text}" to ${entityName}.`,
      });
      await onRefreshAliases();
    } catch (err) {
      setMutationFeedback({
        type: "error",
        message: extractSsksErrorMessage(err, "Failed to create alias."),
      });
    } finally {
      setIsCreating(false);
    }
  };

  const beginEdit = (alias: ReadOnlyAliasItem) => {
    setMutationFeedback(null);
    setEditFieldErrors({});
    setEditingAliasId(alias.alias_id);
    setEditValues({
      alias_text: alias.alias_text,
      verification_status: alias.verification_status,
      source_id: alias.source_id ?? "",
    });
  };

  const handleSaveEdit = async (event: FormEvent) => {
    event.preventDefault();
    if (!editingAliasId || isSavingEdit) return;
    setMutationFeedback(null);

    const errors = validateAliasInput(editValues);
    setEditFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    setIsSavingEdit(true);
    try {
      const payload = {
        alias_text: editValues.alias_text.trim(),
        verification_status: editValues.verification_status as AliasVerificationStatus,
        source_id: editValues.source_id.trim() || null,
      };
      if (entityKind === "SKILL") {
        await updateSsksSkillAlias(editingAliasId, payload);
      } else {
        await updateSsksRoleAlias(editingAliasId, payload);
      }
      setEditingAliasId(null);
      setMutationFeedback({
        type: "success",
        message: `Updated alias "${payload.alias_text}".`,
      });
      await onRefreshAliases();
    } catch (err) {
      setMutationFeedback({
        type: "error",
        message: extractSsksErrorMessage(err, "Failed to update alias."),
      });
    } finally {
      setIsSavingEdit(false);
    }
  };

  const handleToggleVerify = async (alias: ReadOnlyAliasItem) => {
    if (verifyingId) return;
    setMutationFeedback(null);
    const nextStatus: AliasVerificationStatus =
      alias.verification_status === "VERIFIED" ? "UNVERIFIED" : "VERIFIED";
    setVerifyingId(alias.alias_id);
    try {
      if (entityKind === "SKILL") {
        await verifySsksSkillAlias(alias.alias_id, nextStatus);
      } else {
        await verifySsksRoleAlias(alias.alias_id, nextStatus);
      }
      setMutationFeedback({
        type: "success",
        message: `Marked alias "${alias.alias_text}" as ${nextStatus}.`,
      });
      await onRefreshAliases();
    } catch (err) {
      setMutationFeedback({
        type: "error",
        message: extractSsksErrorMessage(err, "Failed to update alias verification."),
      });
    } finally {
      setVerifyingId(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget || isDeleting) return;
    setIsDeleting(true);
    setDeleteError(null);
    try {
      if (entityKind === "SKILL") {
        await deleteSsksSkillAlias(deleteTarget.alias_id);
      } else {
        await deleteSsksRoleAlias(deleteTarget.alias_id);
      }
      const deletedLabel = deleteTarget.alias_text;
      if (editingAliasId === deleteTarget.alias_id) {
        setEditingAliasId(null);
      }
      setDeleteTarget(null);
      setMutationFeedback({
        type: "success",
        message: `Deleted alias "${deletedLabel}".`,
      });
      await onRefreshAliases();
    } catch (err) {
      setDeleteError(extractSsksErrorMessage(err, "Failed to delete alias."));
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <section className="rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Tag className="size-4 text-[#5b3df5]" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-[#141413]">Aliases</h3>
          {!isLoading && !error && (
            <span className="rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-0.5 text-xs font-semibold text-[#5a5663]">
              {aliases.length}
            </span>
          )}
        </div>

        <Button
          variant="subtle"
          size="sm"
          disabled={isRetired || isLoading}
          title={
            isRetired
              ? "Cannot add aliases to a retired canonical entity"
              : "Add a new alias"
          }
          onClick={() => {
            setMutationFeedback(null);
            setAddFieldErrors({});
            setIsAddOpen((prev) => !prev);
          }}
          leftIcon={<Plus className="size-3.5" aria-hidden="true" />}
        >
          {isAddOpen ? "Close" : "Add Alias"}
        </Button>
      </div>

      {isRetired && (
        <div className="mt-2.5 flex items-center gap-2 rounded-[10px] border border-[#f4dc9c] bg-[#ffefc7]/50 px-3 py-2 text-xs text-[#6e4500]">
          <ShieldAlert className="size-3.5 shrink-0" aria-hidden="true" />
          <span>
            This {entityKind.toLowerCase()} is retired. New aliases cannot be assigned to retired canonical entities.
          </span>
        </div>
      )}

      {mutationFeedback && (
        <div
          role={mutationFeedback.type === "error" ? "alert" : "status"}
          className={`mt-3 rounded-[12px] border px-3.5 py-2.5 text-xs font-medium ${
            mutationFeedback.type === "success"
              ? "border-[#bfe8cb] bg-[#dcf5e3]/75 text-[#14592f]"
              : "border-[#efc2c2] bg-[#fff5f5] text-[#842a2a]"
          }`}
        >
          {mutationFeedback.message}
        </div>
      )}

      {isAddOpen && !isRetired && (
        <form
          onSubmit={(e) => {
            void handleCreate(e);
          }}
          className="mt-3 space-y-3 rounded-[14px] border border-[#ddd2ff] bg-[#f7f5ff]/70 p-3.5"
          noValidate
        >
          <p className="text-xs font-semibold text-[#3d24b8]">
            Associate new alias with {entityName} ({entityId})
          </p>

          <div>
            <label htmlFor={`add-alias-text-${entityId}`} className="block text-xs font-semibold text-[#1d1b24]">
              Alias Text <span className="text-[#c4231b]">*</span>
            </label>
            <input
              id={`add-alias-text-${entityId}`}
              type="text"
              value={addValues.alias_text}
              disabled={isCreating}
              maxLength={255}
              placeholder="e.g. React.js"
              onChange={(e) => {
                setAddValues((prev) => ({ ...prev, alias_text: e.target.value }));
                if (addFieldErrors.alias_text) {
                  setAddFieldErrors((prev) => ({ ...prev, alias_text: undefined }));
                }
              }}
              className={`${INPUT_CLASS} mt-1`}
            />
            {addFieldErrors.alias_text && (
              <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
                {addFieldErrors.alias_text}
              </p>
            )}
          </div>

          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            <div>
              <label htmlFor={`add-alias-status-${entityId}`} className="block text-xs font-semibold text-[#1d1b24]">
                Verification Status
              </label>
              <select
                id={`add-alias-status-${entityId}`}
                value={addValues.verification_status}
                disabled={isCreating}
                onChange={(e) =>
                  setAddValues((prev) => ({ ...prev, verification_status: e.target.value }))
                }
                className={`${INPUT_CLASS} mt-1`}
              >
                {VERIFICATION_STATUS_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor={`add-alias-source-${entityId}`} className="block text-xs font-semibold text-[#1d1b24]">
                Knowledge Source
              </label>
              <select
                id={`add-alias-source-${entityId}`}
                value={addValues.source_id}
                disabled={isCreating}
                onChange={(e) =>
                  setAddValues((prev) => ({ ...prev, source_id: e.target.value }))
                }
                className={`${INPUT_CLASS} mt-1`}
              >
                <option value="">No source specified</option>
                {sources.map((src) => (
                  <option key={src.source_id} value={src.source_id}>
                    {src.source_name} ({src.source_code})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex justify-end gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={isCreating}
              onClick={() => setIsAddOpen(false)}
            >
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" loading={isCreating}>
              {isCreating ? "Adding…" : "Save Alias"}
            </Button>
          </div>
        </form>
      )}

      <div className="mt-3">
        {isLoading ? (
          <LoadingState variant="inline" message="Loading aliases…" />
        ) : error ? (
          <ErrorState variant="banner" title="Could not load aliases" message={error} />
        ) : aliases.length === 0 ? (
          <EmptyState
            compact
            title="No aliases attached"
            description="Add an alias above to map alternative surface forms to this canonical entity."
            className="border-dashed bg-[#faf8f5]/60"
          />
        ) : (
          <ul className="divide-y divide-[#efebe3] rounded-[12px] border border-[#efebe3]">
            {aliases.map((alias) => {
              const source = alias.source_id ? sourcesMap.get(alias.source_id) : undefined;
              const isRowEditing = editingAliasId === alias.alias_id;

              if (isRowEditing) {
                return (
                  <li key={alias.alias_id} className="bg-[#faf8f5] p-3.5">
                    <form
                      onSubmit={(e) => {
                        void handleSaveEdit(e);
                      }}
                      className="space-y-2.5"
                      noValidate
                    >
                      <div>
                        <label className="block text-xs font-semibold text-[#1d1b24]">
                          Alias Text <span className="text-[#c4231b]">*</span>
                        </label>
                        <input
                          type="text"
                          value={editValues.alias_text}
                          disabled={isSavingEdit}
                          maxLength={255}
                          onChange={(e) => {
                            setEditValues((prev) => ({ ...prev, alias_text: e.target.value }));
                            if (editFieldErrors.alias_text) {
                              setEditFieldErrors((prev) => ({ ...prev, alias_text: undefined }));
                            }
                          }}
                          className={`${INPUT_CLASS} mt-1`}
                        />
                        {editFieldErrors.alias_text && (
                          <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
                            {editFieldErrors.alias_text}
                          </p>
                        )}
                      </div>

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <select
                          aria-label="Edit alias verification status"
                          value={editValues.verification_status}
                          disabled={isSavingEdit}
                          onChange={(e) =>
                            setEditValues((prev) => ({
                              ...prev,
                              verification_status: e.target.value,
                            }))
                          }
                          className={INPUT_CLASS}
                        >
                          {VERIFICATION_STATUS_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>

                        <select
                          aria-label="Edit alias knowledge source"
                          value={editValues.source_id}
                          disabled={isSavingEdit}
                          onChange={(e) =>
                            setEditValues((prev) => ({ ...prev, source_id: e.target.value }))
                          }
                          className={INPUT_CLASS}
                        >
                          <option value="">No source specified</option>
                          {sources.map((src) => (
                            <option key={src.source_id} value={src.source_id}>
                              {src.source_name} ({src.source_code})
                            </option>
                          ))}
                        </select>
                      </div>

                      <div className="flex justify-end gap-2">
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={isSavingEdit}
                          onClick={() => setEditingAliasId(null)}
                        >
                          Cancel
                        </Button>
                        <Button type="submit" variant="primary" size="sm" loading={isSavingEdit}>
                          {isSavingEdit ? "Saving…" : "Save"}
                        </Button>
                      </div>
                    </form>
                  </li>
                );
              }

              return (
                <li
                  key={alias.alias_id}
                  className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-sm"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="font-semibold text-[#1d1b24]">{alias.alias_text}</p>
                      <StatusBadge status={alias.verification_status} />
                    </div>
                    <p className="mt-0.5 text-xs text-[#6b6979]">
                      Normalized: <span className="font-mono">{alias.normalized_alias}</span>
                      {source ? ` · Source: ${source.source_name}` : ""}
                    </p>
                  </div>

                  <div className="flex shrink-0 items-center gap-1">
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={verifyingId === alias.alias_id}
                      loading={verifyingId === alias.alias_id}
                      onClick={() => {
                        void handleToggleVerify(alias);
                      }}
                      title={
                        alias.verification_status === "VERIFIED"
                          ? "Mark alias unverified"
                          : "Verify alias"
                      }
                      leftIcon={<CheckCircle2 className="size-3.5" aria-hidden="true" />}
                    >
                      {alias.verification_status === "VERIFIED" ? "Unverify" : "Verify"}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Edit alias ${alias.alias_text}`}
                      onClick={() => beginEdit(alias)}
                      leftIcon={<Pencil className="size-3.5" aria-hidden="true" />}
                    >
                      Edit
                    </Button>
                    <Button
                      variant="dangerOutline"
                      size="sm"
                      aria-label={`Delete alias ${alias.alias_text}`}
                      onClick={() => {
                        setDeleteError(null);
                        setDeleteTarget(alias);
                      }}
                      leftIcon={<Trash2 className="size-3.5" aria-hidden="true" />}
                    >
                      Delete
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <ConfirmationModal
        open={Boolean(deleteTarget)}
        variant="destructive"
        title={deleteTarget ? `Delete alias "${deleteTarget.alias_text}"?` : "Delete alias?"}
        description={
          deleteTarget
            ? `This removes alias "${deleteTarget.alias_text}" from ${entityName} (${entityId}). The canonical ${entityKind.toLowerCase()} itself will not be affected.`
            : ""
        }
        confirmLabel="Delete alias"
        cancelLabel="Cancel"
        isLoading={isDeleting}
        disabled={isDeleting}
        error={deleteError}
        onCancel={() => {
          if (!isDeleting) {
            setDeleteError(null);
            setDeleteTarget(null);
          }
        }}
        onConfirm={handleConfirmDelete}
      />
    </section>
  );
}
