"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { GitBranch, Layers } from "lucide-react";

import {
  fetchSsksRoleAliases,
  fetchSsksRoleById,
  fetchSsksRoleExternalIds,
  updateSsksRole,
  type DomainItem,
  type KnowledgeSourceItem,
  type RoleAliasItem,
  type RoleExternalIdItem,
  type RoleItem,
} from "@/lib/ssksApi";
import { Button, ErrorState, StatusBadge } from "@/components/admin/ui";
import { EntityDetailDrawer } from "./EntityDetailDrawer";
import { ManageableAliasesSection } from "./ManageableAliasesSection";
import {
  ExternalIdsReadOnlySection,
  MetadataFactsCard,
} from "./ReadOnlyMetadataSections";
import {
  ENTITY_STATUS_OPTIONS,
  buildRoleUpdatePayload,
  extractSsksErrorMessage,
  formatTimestamp,
  validateRoleEditInput,
  type FieldErrors,
  type RoleEditValues,
} from "./knowledgeHelpers";

export interface RoleDetailDrawerProps {
  role: RoleItem | null;
  initialEditMode?: boolean;
  domains: DomainItem[];
  domainsMap: Map<string, DomainItem>;
  sources?: KnowledgeSourceItem[];
  sourcesMap: Map<string, KnowledgeSourceItem>;
  onClose: () => void;
  onUpdated: (updated: RoleItem) => void;
  onRequestRetire: (role: RoleItem) => void;
}

const INPUT_CLASS =
  "w-full rounded-[12px] border border-[#ddd7cb] bg-white px-3.5 py-2 text-sm text-[#1d1b24] outline-none transition-colors focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 disabled:bg-[#faf8f5] disabled:opacity-60";

export function RoleEditForm({
  role,
  domains,
  onCancel,
  onSaved,
}: {
  role: RoleItem;
  domains: DomainItem[];
  onCancel: () => void;
  onSaved: (updated: RoleItem, message: string) => void;
}) {
  const [values, setValues] = useState<RoleEditValues>({
    preferred_name: role.preferred_name,
    description: role.description ?? "",
    domain_id: role.domain_id ?? "",
    status: role.status,
  });
  const [fieldErrors, setFieldErrors] = useState<FieldErrors<"preferred_name" | "status">>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [infoNote, setInfoNote] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // SSKS enforces one domain per role and requires newly assigned domains to be ACTIVE.
  const activeDomains = domains.filter((d) => d.status === "ACTIVE");
  const currentInactiveDomain =
    role.domain_id && !activeDomains.some((d) => d.domain_id === role.domain_id)
      ? domains.find((d) => d.domain_id === role.domain_id)
      : undefined;

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    setSubmitError(null);
    setInfoNote(null);

    const errors = validateRoleEditInput(values);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    const payload = buildRoleUpdatePayload(role, values);
    if (Object.keys(payload).length === 0) {
      setInfoNote("No changes detected. Modify a field before saving.");
      return;
    }

    setIsSubmitting(true);
    try {
      const updated = await updateSsksRole(role.role_id, payload);
      onSaved(updated, `Updated canonical role "${updated.preferred_name}".`);
    } catch (err) {
      setSubmitError(extractSsksErrorMessage(err, "Failed to update role."));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <form
      onSubmit={(e) => {
        void handleSubmit(e);
      }}
      className="space-y-4 rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5"
      noValidate
    >
      <div>
        <h3 className="text-sm font-semibold text-[#141413]">Edit Role Metadata</h3>
        <p className="mt-0.5 text-xs text-[#5a5663]">
          Canonical Role ID is immutable. Each role may belong to at most one active domain.
        </p>
      </div>

      {submitError && (
        <ErrorState variant="banner" title="Update failed" message={submitError} />
      )}

      {infoNote && (
        <div
          role="status"
          className="rounded-[12px] border border-[#ddd2ff] bg-[#f7f5ff] px-3.5 py-2.5 text-xs font-medium text-[#3d24b8]"
        >
          {infoNote}
        </div>
      )}

      <div>
        <label className="block text-xs font-semibold text-[#1d1b24]">Canonical Role ID</label>
        <input
          type="text"
          value={role.role_id}
          disabled
          readOnly
          className={`${INPUT_CLASS} mt-1.5 font-mono text-xs`}
        />
      </div>

      <div>
        <label htmlFor="edit-role-name" className="block text-xs font-semibold text-[#1d1b24]">
          Preferred Name <span className="text-[#c4231b]">*</span>
        </label>
        <input
          id="edit-role-name"
          type="text"
          value={values.preferred_name}
          disabled={isSubmitting}
          maxLength={255}
          required
          onChange={(e) => {
            setValues((prev) => ({ ...prev, preferred_name: e.target.value }));
            if (fieldErrors.preferred_name) {
              setFieldErrors((prev) => ({ ...prev, preferred_name: undefined }));
            }
          }}
          className={`${INPUT_CLASS} mt-1.5`}
        />
        {fieldErrors.preferred_name && (
          <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
            {fieldErrors.preferred_name}
          </p>
        )}
      </div>

      <div>
        <label htmlFor="edit-role-description" className="block text-xs font-semibold text-[#1d1b24]">
          Description
        </label>
        <textarea
          id="edit-role-description"
          rows={3}
          value={values.description}
          disabled={isSubmitting}
          onChange={(e) => setValues((prev) => ({ ...prev, description: e.target.value }))}
          placeholder="Concise canonical role description..."
          className={`${INPUT_CLASS} mt-1.5`}
        />
      </div>

      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
        <div>
          <label htmlFor="edit-role-domain" className="block text-xs font-semibold text-[#1d1b24]">
            Assigned Domain (Single)
          </label>
          <select
            id="edit-role-domain"
            value={values.domain_id}
            disabled={isSubmitting}
            onChange={(e) => setValues((prev) => ({ ...prev, domain_id: e.target.value }))}
            className={`${INPUT_CLASS} mt-1.5`}
          >
            <option value="">Unassigned (No domain)</option>
            {currentInactiveDomain && (
              <option value={currentInactiveDomain.domain_id}>
                {currentInactiveDomain.name} ({currentInactiveDomain.code}) — {currentInactiveDomain.status}
              </option>
            )}
            {activeDomains.map((dom) => (
              <option key={dom.domain_id} value={dom.domain_id}>
                {dom.name} ({dom.code})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="edit-role-status" className="block text-xs font-semibold text-[#1d1b24]">
            Status <span className="text-[#c4231b]">*</span>
          </label>
          <select
            id="edit-role-status"
            value={values.status}
            disabled={isSubmitting}
            onChange={(e) => setValues((prev) => ({ ...prev, status: e.target.value }))}
            className={`${INPUT_CLASS} mt-1.5`}
          >
            {ENTITY_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          {fieldErrors.status && (
            <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
              {fieldErrors.status}
            </p>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2.5 border-t border-[#efebe3] pt-4">
        <Button variant="secondary" size="md" onClick={onCancel} disabled={isSubmitting}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" size="md" loading={isSubmitting}>
          {isSubmitting ? "Saving changes…" : "Save changes"}
        </Button>
      </div>
    </form>
  );
}

function RoleDetailDrawerInner({
  role,
  initialEditMode,
  domains,
  domainsMap,
  sources,
  sourcesMap,
  onClose,
  onUpdated,
  onRequestRetire,
}: {
  role: RoleItem;
  initialEditMode: boolean;
  domains: DomainItem[];
  domainsMap: Map<string, DomainItem>;
  sources: KnowledgeSourceItem[];
  sourcesMap: Map<string, KnowledgeSourceItem>;
  onClose: () => void;
  onUpdated: (updated: RoleItem) => void;
  onRequestRetire: (role: RoleItem) => void;
}) {
  const [currentRole, setCurrentRole] = useState<RoleItem>(role);
  const [isEditing, setIsEditing] = useState<boolean>(initialEditMode);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; message: string } | null>(
    null,
  );

  const [isLoadingMeta, setIsLoadingMeta] = useState(true);
  const [aliases, setAliases] = useState<RoleAliasItem[]>([]);
  const [aliasesError, setAliasesError] = useState<string | null>(null);
  const [externalIds, setExternalIds] = useState<RoleExternalIdItem[]>([]);
  const [externalIdsError, setExternalIdsError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const roleId = role.role_id;

    const loadAll = async () => {
      await Promise.resolve();
      if (!active) return;

      setIsLoadingMeta(true);
      setAliasesError(null);
      setExternalIdsError(null);

      const [roleRes, aliasRes, extRes] = await Promise.allSettled([
        fetchSsksRoleById(roleId),
        fetchSsksRoleAliases(roleId, { limit: 100 }),
        fetchSsksRoleExternalIds(roleId, { limit: 100 }),
      ]);

      if (!active) return;

      if (roleRes.status === "fulfilled") {
        setCurrentRole(roleRes.value);
      }

      if (aliasRes.status === "fulfilled") {
        setAliases(aliasRes.value);
      } else {
        setAliasesError(extractSsksErrorMessage(aliasRes.reason, "Failed to load aliases."));
      }

      if (extRes.status === "fulfilled") {
        setExternalIds(extRes.value);
      } else {
        setExternalIdsError(
          extractSsksErrorMessage(extRes.reason, "Failed to load external identifiers."),
        );
      }

      setIsLoadingMeta(false);
    };

    void loadAll();
    return () => {
      active = false;
    };
  }, [role.role_id]);

  const refreshAliases = useCallback(async () => {
    try {
      const updatedAliases = await fetchSsksRoleAliases(currentRole.role_id, { limit: 100 });
      setAliases(updatedAliases);
      setAliasesError(null);
    } catch (err) {
      setAliasesError(extractSsksErrorMessage(err, "Failed to refresh aliases."));
    }
  }, [currentRole.role_id]);

  const assignedDomain = currentRole.domain_id
    ? domainsMap.get(currentRole.domain_id)
    : undefined;

  return (
    <EntityDetailDrawer
      open
      entityBadge="ROLE"
      canonicalId={currentRole.role_id}
      title={currentRole.preferred_name}
      status={currentRole.status}
      isEditing={isEditing}
      onToggleEdit={() => {
        setFeedback(null);
        setIsEditing((prev) => !prev);
      }}
      onRequestRetire={() => onRequestRetire(currentRole)}
      onClose={onClose}
      feedback={feedback}
    >
      {isEditing ? (
        <RoleEditForm
          key={`${currentRole.role_id}-${currentRole.updated_at}`}
          role={currentRole}
          domains={domains}
          onCancel={() => setIsEditing(false)}
          onSaved={(updated, message) => {
            setCurrentRole(updated);
            setIsEditing(false);
            setFeedback({ type: "success", message });
            onUpdated(updated);
          }}
        />
      ) : (
        <>
          <MetadataFactsCard
            title="Canonical Role Details"
            description={currentRole.description}
            facts={[
              { label: "Role ID", value: currentRole.role_id, mono: true },
              { label: "Status", value: <StatusBadge status={currentRole.status} dot /> },
              {
                label: "Assigned Domain",
                value: assignedDomain
                  ? `${assignedDomain.name} (${assignedDomain.code})`
                  : currentRole.domain_id ?? "Unassigned",
              },
              {
                label: "Domain Constraint",
                value: "Single domain per role",
              },
              { label: "Created", value: formatTimestamp(currentRole.created_at) },
              { label: "Last Updated", value: formatTimestamp(currentRole.updated_at) },
            ]}
          />

          {/* Single Associated Domain card */}
          <section className="rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Layers className="size-4 text-[#5b3df5]" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-[#141413]">Associated Domain</h3>
              </div>
              <StatusBadge tone="neutral" label="Single-domain rule" />
            </div>

            <div className="mt-3">
              {assignedDomain ? (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-[12px] border border-[#efebe3] bg-[#faf8f5] px-3.5 py-2.5 text-sm">
                  <div>
                    <p className="font-semibold text-[#1d1b24]">{assignedDomain.name}</p>
                    <p className="font-mono text-xs text-[#6b6979]">
                      {assignedDomain.domain_id} · Code {assignedDomain.code}
                    </p>
                  </div>
                  <StatusBadge status={assignedDomain.status} />
                </div>
              ) : currentRole.domain_id ? (
                <div className="rounded-[12px] border border-[#efebe3] bg-[#faf8f5] px-3.5 py-2.5 font-mono text-xs text-[#1d1b24]">
                  {currentRole.domain_id}
                </div>
              ) : (
                <p className="rounded-[12px] border border-dashed border-[#ddd7cb] bg-[#faf8f5]/60 px-3.5 py-3 text-xs text-[#5a5663]">
                  No domain is currently assigned to this role. Use Edit to assign an active domain.
                </p>
              )}
            </div>
          </section>

          <ManageableAliasesSection
            entityKind="ROLE"
            entityId={currentRole.role_id}
            entityName={currentRole.preferred_name}
            entityStatus={currentRole.status}
            aliases={aliases}
            sources={sources}
            sourcesMap={sourcesMap}
            isLoading={isLoadingMeta}
            error={aliasesError}
            onRefreshAliases={refreshAliases}
          />

          <ExternalIdsReadOnlySection
            externalIds={externalIds}
            sourcesMap={sourcesMap}
            isLoading={isLoadingMeta}
            error={externalIdsError}
          />

          <section className="rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5">
            <div className="flex items-center gap-2">
              <GitBranch className="size-4 text-[#5b3df5]" aria-hidden="true" />
              <h3 className="text-sm font-semibold text-[#141413]">Role Relationships</h3>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-[#5a5663]">
              SSKS models canonical relationships between skills only. No role-to-skill or role-to-role relationship endpoints are exposed by the SSKS service.
            </p>
          </section>
        </>
      )}
    </EntityDetailDrawer>
  );
}

export function RoleDetailDrawer({
  role,
  initialEditMode = false,
  domains,
  domainsMap,
  sources = [],
  sourcesMap,
  onClose,
  onUpdated,
  onRequestRetire,
}: RoleDetailDrawerProps) {
  if (!role) return null;

  return (
    <RoleDetailDrawerInner
      key={`${role.role_id}-${role.updated_at}-${initialEditMode ? "edit" : "view"}`}
      role={role}
      initialEditMode={initialEditMode}
      domains={domains}
      domainsMap={domainsMap}
      sources={sources}
      sourcesMap={sourcesMap}
      onClose={onClose}
      onUpdated={onUpdated}
      onRequestRetire={onRequestRetire}
    />
  );
}
