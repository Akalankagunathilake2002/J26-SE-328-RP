"use client";

import { useCallback, useEffect, useId, useMemo, useState, type FormEvent } from "react";
import { Archive, Eye, Pencil, Plus, RotateCcw, X } from "lucide-react";

import {
  createSsksDomain,
  fetchSsksDomains,
  retireSsksDomain,
  updateSsksDomain,
  type DomainItem,
  type EntityStatus,
} from "@/lib/ssksApi";
import {
  Button,
  ConfirmationModal,
  DEFAULT_ADMIN_PAGE_SIZE,
  DataTable,
  ErrorState,
  FilterBar,
  PageHeader,
  Pagination,
  SelectFilter,
  StatusBadge,
  type DataTableColumn,
} from "@/components/admin/ui";
import { EntityDetailDrawer } from "./EntityDetailDrawer";
import { MetadataFactsCard } from "./ReadOnlyMetadataSections";
import {
  ENTITY_STATUS_OPTIONS,
  buildDomainUpdatePayload,
  extractSsksErrorMessage,
  validateDomainInput,
  type DomainFormValues,
  type FieldErrors,
} from "./knowledgeHelpers";

export interface DomainsManagementViewProps {
  initialDomains?: DomainItem[];
  initialError?: string | null;
}

const INPUT_CLASS =
  "w-full rounded-[12px] border border-[#ddd7cb] bg-white px-3.5 py-2 text-sm text-[#1d1b24] outline-none transition-colors focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 disabled:bg-[#faf8f5] disabled:opacity-60";

function CreateDomainModal({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (domain: DomainItem) => void;
}) {
  const titleId = useId();
  const [values, setValues] = useState<DomainFormValues>({
    name: "",
    code: "",
    description: "",
    status: "ACTIVE",
  });
  const [fieldErrors, setFieldErrors] = useState<
    FieldErrors<"name" | "code" | "description" | "status">
  >({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (!open) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !isSubmitting) onClose();
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, isSubmitting, onClose]);

  if (!open) return null;

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;
    setSubmitError(null);

    const errors = validateDomainInput(values);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    setIsSubmitting(true);
    try {
      const created = await createSsksDomain({
        name: values.name.trim(),
        code: values.code.trim().toUpperCase(),
        description: values.description.trim(),
        status: values.status,
      });
      setValues({ name: "", code: "", description: "", status: "ACTIVE" });
      onCreated(created);
    } catch (err) {
      setSubmitError(extractSsksErrorMessage(err, "Failed to create domain."));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#141413]/45 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onClick={(e) => {
        if (e.target === e.currentTarget && !isSubmitting) onClose();
      }}
    >
      <div className="w-full max-w-lg overflow-hidden rounded-[20px] border border-[#e4dfd5] bg-white shadow-[0_24px_54px_-24px_rgba(20,20,19,0.45)]">
        <div className="flex items-start justify-between gap-3 border-b border-[#efebe3] px-6 py-4">
          <div>
            <h2 id={titleId} className="font-editorial text-xl font-semibold text-[#141413]">
              Create Canonical Domain
            </h2>
            <p className="mt-0.5 text-xs text-[#5a5663]">
              Governed occupational domains are distinct from employer industry sectors and require a clear scope description.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label="Close modal"
            className="grid size-8 place-items-center rounded-full text-[#6b6979] hover:bg-[#f4f2ee] hover:text-[#141413]"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>

        <form
          onSubmit={(e) => {
            void handleSubmit(e);
          }}
          className="space-y-4 p-6"
          noValidate
        >
          {submitError && (
            <ErrorState variant="banner" title="Creation failed" message={submitError} />
          )}

          <div>
            <label htmlFor="dom-create-name" className="block text-xs font-semibold text-[#1d1b24]">
              Domain Name <span className="text-[#c4231b]">*</span>
            </label>
            <input
              id="dom-create-name"
              type="text"
              value={values.name}
              disabled={isSubmitting}
              maxLength={255}
              placeholder="e.g. Engineering & Manufacturing"
              onChange={(e) => {
                setValues((prev) => ({ ...prev, name: e.target.value }));
                if (fieldErrors.name) setFieldErrors((prev) => ({ ...prev, name: undefined }));
              }}
              className={`${INPUT_CLASS} mt-1.5`}
            />
            {fieldErrors.name && (
              <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
                {fieldErrors.name}
              </p>
            )}
          </div>

          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <div>
              <label htmlFor="dom-create-code" className="block text-xs font-semibold text-[#1d1b24]">
                Domain Code <span className="text-[#c4231b]">*</span>
              </label>
              <input
                id="dom-create-code"
                type="text"
                value={values.code}
                disabled={isSubmitting}
                maxLength={50}
                placeholder="e.g. ENG"
                onChange={(e) => {
                  setValues((prev) => ({ ...prev, code: e.target.value }));
                  if (fieldErrors.code) setFieldErrors((prev) => ({ ...prev, code: undefined }));
                }}
                className={`${INPUT_CLASS} mt-1.5 font-mono uppercase`}
              />
              {fieldErrors.code && (
                <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
                  {fieldErrors.code}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="dom-create-status" className="block text-xs font-semibold text-[#1d1b24]">
                Initial Status
              </label>
              <select
                id="dom-create-status"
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
            </div>
          </div>

          <div>
            <label htmlFor="dom-create-desc" className="block text-xs font-semibold text-[#1d1b24]">
              Description <span className="text-[#c4231b]">*</span>
            </label>
            <textarea
              id="dom-create-desc"
              rows={3}
              value={values.description}
              disabled={isSubmitting}
              placeholder="Functional scope and occupational coverage of this domain (at least 10 characters)…"
              onChange={(e) => {
                setValues((prev) => ({ ...prev, description: e.target.value }));
                if (fieldErrors.description) {
                  setFieldErrors((prev) => ({ ...prev, description: undefined }));
                }
              }}
              className={`${INPUT_CLASS} mt-1.5`}
            />
            {fieldErrors.description && (
              <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
                {fieldErrors.description}
              </p>
            )}
          </div>

          <div className="flex justify-end gap-2.5 border-t border-[#efebe3] pt-4">
            <Button variant="secondary" size="md" onClick={onClose} disabled={isSubmitting}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="md" loading={isSubmitting}>
              {isSubmitting ? "Creating…" : "Create Domain"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

function DomainEditForm({
  domain,
  onCancel,
  onSaved,
}: {
  domain: DomainItem;
  onCancel: () => void;
  onSaved: (updated: DomainItem, message: string) => void;
}) {
  const [values, setValues] = useState<DomainFormValues>({
    name: domain.name,
    code: domain.code,
    description: domain.description ?? "",
    status: domain.status,
  });
  const [fieldErrors, setFieldErrors] = useState<
    FieldErrors<"name" | "code" | "description" | "status">
  >({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [infoNote, setInfoNote] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;
    setSubmitError(null);
    setInfoNote(null);

    const errors = validateDomainInput(values);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    const payload = buildDomainUpdatePayload(domain, {
      ...values,
      code: values.code.trim().toUpperCase(),
    });
    if (Object.keys(payload).length === 0) {
      setInfoNote("No changes detected. Modify a field before saving.");
      return;
    }

    setIsSubmitting(true);
    try {
      const updated = await updateSsksDomain(domain.domain_id, payload);
      onSaved(updated, `Updated canonical domain "${updated.name}".`);
    } catch (err) {
      setSubmitError(extractSsksErrorMessage(err, "Failed to update domain."));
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
        <h3 className="text-sm font-semibold text-[#141413]">Edit Domain Metadata</h3>
        <p className="mt-0.5 text-xs text-[#5a5663]">
          Canonical Domain ID is immutable. Note that roles may only be assigned to ACTIVE domains.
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
        <label className="block text-xs font-semibold text-[#1d1b24]">Domain ID</label>
        <input
          type="text"
          value={domain.domain_id}
          disabled
          readOnly
          className={`${INPUT_CLASS} mt-1.5 font-mono text-xs`}
        />
      </div>

      <div>
        <label htmlFor="dom-edit-name" className="block text-xs font-semibold text-[#1d1b24]">
          Domain Name <span className="text-[#c4231b]">*</span>
        </label>
        <input
          id="dom-edit-name"
          type="text"
          value={values.name}
          disabled={isSubmitting}
          maxLength={255}
          onChange={(e) => {
            setValues((prev) => ({ ...prev, name: e.target.value }));
            if (fieldErrors.name) setFieldErrors((prev) => ({ ...prev, name: undefined }));
          }}
          className={`${INPUT_CLASS} mt-1.5`}
        />
        {fieldErrors.name && (
          <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
            {fieldErrors.name}
          </p>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
        <div>
          <label htmlFor="dom-edit-code" className="block text-xs font-semibold text-[#1d1b24]">
            Code <span className="text-[#c4231b]">*</span>
          </label>
          <input
            id="dom-edit-code"
            type="text"
            value={values.code}
            disabled={isSubmitting}
            maxLength={50}
            onChange={(e) => {
              setValues((prev) => ({ ...prev, code: e.target.value }));
              if (fieldErrors.code) setFieldErrors((prev) => ({ ...prev, code: undefined }));
            }}
            className={`${INPUT_CLASS} mt-1.5 font-mono uppercase`}
          />
          {fieldErrors.code && (
            <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
              {fieldErrors.code}
            </p>
          )}
        </div>

        <div>
          <label htmlFor="dom-edit-status" className="block text-xs font-semibold text-[#1d1b24]">
            Status <span className="text-[#c4231b]">*</span>
          </label>
          <select
            id="dom-edit-status"
            value={values.status}
            disabled={isSubmitting}
            onChange={(e) =>
              setValues((prev) => ({ ...prev, status: e.target.value as EntityStatus }))
            }
            className={`${INPUT_CLASS} mt-1.5`}
          >
            {ENTITY_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div>
        <label htmlFor="dom-edit-desc" className="block text-xs font-semibold text-[#1d1b24]">
          Description <span className="text-[#c4231b]">*</span>
        </label>
        <textarea
          id="dom-edit-desc"
          rows={3}
          value={values.description}
          disabled={isSubmitting}
          onChange={(e) => {
            setValues((prev) => ({ ...prev, description: e.target.value }));
            if (fieldErrors.description) {
              setFieldErrors((prev) => ({ ...prev, description: undefined }));
            }
          }}
          className={`${INPUT_CLASS} mt-1.5`}
        />
        {fieldErrors.description && (
          <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
            {fieldErrors.description}
          </p>
        )}
      </div>

      <div className="flex justify-end gap-2.5 border-t border-[#efebe3] pt-4">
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

export function DomainsManagementView({
  initialDomains = [],
  initialError = null,
}: DomainsManagementViewProps) {
  const [domains, setDomains] = useState<DomainItem[]>(initialDomains);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [isLoading, setIsLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(initialError);

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [selectedDomain, setSelectedDomain] = useState<DomainItem | null>(null);
  const [drawerEditMode, setDrawerEditMode] = useState(false);
  const [drawerFeedback, setDrawerFeedback] = useState<{
    type: "success" | "error";
    message: string;
  } | null>(null);

  const [retireTarget, setRetireTarget] = useState<DomainItem | null>(null);
  const [isRetiring, setIsRetiring] = useState(false);
  const [retireError, setRetireError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ type: "success" | "error"; message: string } | null>(null);

  const refreshDomains = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const list = await fetchSsksDomains();
      setDomains(list);
    } catch (err) {
      setLoadError(extractSsksErrorMessage(err, "Failed to load domains from SSKS."));
    } finally {
      setIsLoading(false);
    }
  }, []);

  const filteredDomains = useMemo(() => {
    const q = search.trim().toLowerCase();
    return domains.filter((d) => {
      if (statusFilter && d.status !== statusFilter) return false;
      if (!q) return true;
      return (
        d.name.toLowerCase().includes(q) ||
        d.code.toLowerCase().includes(q) ||
        d.domain_id.toLowerCase().includes(q) ||
        Boolean(d.description && d.description.toLowerCase().includes(q))
      );
    });
  }, [domains, search, statusFilter]);

  const pageSize = DEFAULT_ADMIN_PAGE_SIZE;
  const totalPages = Math.max(1, Math.ceil(filteredDomains.length / pageSize));
  const boundedPage = Math.min(page, totalPages);
  const pageRows = filteredDomains.slice((boundedPage - 1) * pageSize, boundedPage * pageSize);

  const hasActiveFilters = Boolean(search || statusFilter);

  const handleConfirmRetire = async () => {
    if (!retireTarget || isRetiring) return;
    setIsRetiring(true);
    setRetireError(null);
    try {
      const retired = await retireSsksDomain(retireTarget.domain_id);
      setDomains((prev) => prev.map((d) => (d.domain_id === retired.domain_id ? retired : d)));
      if (selectedDomain?.domain_id === retired.domain_id) {
        setSelectedDomain(retired);
        setDrawerEditMode(false);
      }
      setBanner({
        type: "success",
        message: `Retired canonical domain "${retired.name}" (${retired.domain_id}).`,
      });
      setRetireTarget(null);
    } catch (err) {
      setRetireError(extractSsksErrorMessage(err, "Failed to retire domain."));
    } finally {
      setIsRetiring(false);
    }
  };

  const columns: DataTableColumn<DomainItem>[] = [
    {
      key: "name",
      header: "Domain",
      render: (dom) => (
        <div className="min-w-[180px] max-w-md">
          <p className="font-semibold text-[#141413]">{dom.name}</p>
          <p className="mt-0.5 truncate text-xs text-[#6b6979]">
            {dom.description?.trim() || "No description recorded"}
          </p>
        </div>
      ),
    },
    {
      key: "domain_id",
      header: "Domain ID",
      render: (dom) => (
        <span className="inline-flex rounded-md border border-[#e4dfd5] bg-[#faf8f5] px-2 py-0.5 font-mono text-xs font-semibold text-[#4a4752]">
          {dom.domain_id}
        </span>
      ),
    },
    {
      key: "code",
      header: "Code",
      render: (dom) => (
        <span className="font-mono text-xs font-semibold text-[#1d1b24]">{dom.code}</span>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (dom) => <StatusBadge status={dom.status} dot />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (dom) => {
        const isRetired = dom.status.toUpperCase() === "RETIRED";
        return (
          <div
            className="inline-flex items-center justify-end gap-1.5"
            onClick={(e) => e.stopPropagation()}
          >
            <Button
              variant="ghost"
              size="sm"
              aria-label={`View details for ${dom.name}`}
              onClick={() => {
                setDrawerFeedback(null);
                setDrawerEditMode(false);
                setSelectedDomain(dom);
              }}
              leftIcon={<Eye className="size-3.5" aria-hidden="true" />}
            >
              Details
            </Button>
            <Button
              variant="secondary"
              size="sm"
              aria-label={`Edit ${dom.name}`}
              onClick={() => {
                setDrawerFeedback(null);
                setDrawerEditMode(true);
                setSelectedDomain(dom);
              }}
              leftIcon={<Pencil className="size-3.5" aria-hidden="true" />}
            >
              Edit
            </Button>
            <Button
              variant="dangerOutline"
              size="sm"
              disabled={isRetired}
              aria-label={`Retire ${dom.name}`}
              onClick={() => {
                setRetireError(null);
                setRetireTarget(dom);
              }}
              leftIcon={<Archive className="size-3.5" aria-hidden="true" />}
            >
              {isRetired ? "Retired" : "Retire"}
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Shared Knowledge"
        title={
          <>
            Canonical <em className="text-[#5b3df5]">Domains</em>
          </>
        }
        description="Manage canonical industry domains used to classify skills and enforce single-domain assignments on roles."
        breadcrumbs={[
          { label: "Control Centre", href: "/admin" },
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Domains" },
        ]}
        actions={
          <>
            <Button
              variant="secondary"
              size="md"
              disabled={isLoading}
              onClick={() => {
                void refreshDomains();
              }}
              leftIcon={<RotateCcw className="size-4" aria-hidden="true" />}
            >
              Refresh
            </Button>
            <Button
              variant="primary"
              size="md"
              onClick={() => setIsCreateOpen(true)}
              leftIcon={<Plus className="size-4" aria-hidden="true" />}
            >
              New Domain
            </Button>
          </>
        }
      />

      {banner && (
        <div
          role={banner.type === "error" ? "alert" : "status"}
          className={`flex items-center justify-between gap-3 rounded-[14px] border px-4 py-3 text-sm font-medium ${
            banner.type === "success"
              ? "border-[#bfe8cb] bg-[#dcf5e3]/75 text-[#14592f]"
              : "border-[#efc2c2] bg-[#fff5f5] text-[#842a2a]"
          }`}
        >
          <span>{banner.message}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="text-xs font-semibold underline underline-offset-2"
          >
            Dismiss
          </button>
        </div>
      )}

      <DataTable
        columns={columns}
        rows={pageRows}
        getRowKey={(d) => d.domain_id}
        selectedRowKey={selectedDomain?.domain_id ?? null}
        onRowClick={(dom) => {
          setDrawerFeedback(null);
          setDrawerEditMode(false);
          setSelectedDomain(dom);
        }}
        isLoading={isLoading}
        loadingMessage="Loading canonical domains…"
        error={loadError}
        errorTitle="Unable to load canonical domains"
        onRetry={() => {
          void refreshDomains();
        }}
        emptyTitle={hasActiveFilters ? "No matching domains found" : "No canonical domains found"}
        emptyDescription={
          hasActiveFilters
            ? "No domains match the active search or status filter."
            : "Create a canonical domain to organise skills and roles."
        }
        emptyAction={
          hasActiveFilters ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                setSearch("");
                setStatusFilter("");
                setPage(1);
              }}
            >
              Clear filters
            </Button>
          ) : undefined
        }
        caption="Canonical domains catalogue"
        toolbar={
          <FilterBar
            searchValue={search}
            onSearchChange={(val) => {
              setSearch(val);
              setPage(1);
            }}
            searchPlaceholder="Search by domain name, code, or ID…"
            searchAriaLabel="Search canonical domains"
            hasActiveFilters={hasActiveFilters}
            onReset={() => {
              setSearch("");
              setStatusFilter("");
              setPage(1);
            }}
          >
            <SelectFilter
              ariaLabel="Filter by domain status"
              value={statusFilter}
              onChange={(val) => {
                setStatusFilter(val);
                setPage(1);
              }}
              options={[
                { value: "", label: "All statuses" },
                ...ENTITY_STATUS_OPTIONS,
              ]}
            />
          </FilterBar>
        }
        footer={
          !loadError && (
            <Pagination
              page={boundedPage}
              pageSize={pageSize}
              totalCount={filteredDomains.length}
              itemCount={pageRows.length}
              isLoading={isLoading}
              itemLabel="domains"
              onPageChange={setPage}
            />
          )
        }
      />

      <CreateDomainModal
        open={isCreateOpen}
        onClose={() => setIsCreateOpen(false)}
        onCreated={(created) => {
          setDomains((prev) => [...prev, created]);
          setIsCreateOpen(false);
          setBanner({
            type: "success",
            message: `Created canonical domain "${created.name}" (${created.domain_id}).`,
          });
        }}
      />

      {selectedDomain && (
        <EntityDetailDrawer
          open
          entityBadge="DOMAIN"
          canonicalId={selectedDomain.domain_id}
          title={selectedDomain.name}
          status={selectedDomain.status}
          isEditing={drawerEditMode}
          onToggleEdit={() => {
            setDrawerFeedback(null);
            setDrawerEditMode((prev) => !prev);
          }}
          onRequestRetire={() => {
            setRetireError(null);
            setRetireTarget(selectedDomain);
          }}
          onClose={() => setSelectedDomain(null)}
          feedback={drawerFeedback}
        >
          {drawerEditMode ? (
            <DomainEditForm
              key={`${selectedDomain.domain_id}-${selectedDomain.name}-${selectedDomain.status}`}
              domain={selectedDomain}
              onCancel={() => setDrawerEditMode(false)}
              onSaved={(updated, message) => {
                setSelectedDomain(updated);
                setDomains((prev) =>
                  prev.map((d) => (d.domain_id === updated.domain_id ? updated : d)),
                );
                setDrawerEditMode(false);
                setDrawerFeedback({ type: "success", message });
              }}
            />
          ) : (
            <MetadataFactsCard
              title="Canonical Domain Details"
              description={selectedDomain.description}
              facts={[
                { label: "Domain ID", value: selectedDomain.domain_id, mono: true },
                { label: "Code", value: selectedDomain.code, mono: true },
                { label: "Status", value: <StatusBadge status={selectedDomain.status} dot /> },
                { label: "Scope", value: "Skill multi-domain & Role single-domain" },
              ]}
            />
          )}
        </EntityDetailDrawer>
      )}

      <ConfirmationModal
        open={Boolean(retireTarget)}
        variant="destructive"
        title={retireTarget ? `Retire "${retireTarget.name}"?` : "Retire domain?"}
        description={
          retireTarget ? (
            <div className="space-y-2">
              <p>
                This will mark canonical domain{" "}
                <span className="font-mono font-semibold text-[#1d1b24]">
                  {retireTarget.domain_id}
                </span>{" "}
                as <strong>RETIRED</strong>.
              </p>
              <p>
                Retired domains can no longer be newly assigned to skills or roles, while existing historical references remain preserved.
              </p>
            </div>
          ) : (
            ""
          )
        }
        confirmLabel="Retire domain"
        cancelLabel="Cancel"
        isLoading={isRetiring}
        disabled={isRetiring}
        error={retireError}
        onCancel={() => {
          if (!isRetiring) {
            setRetireError(null);
            setRetireTarget(null);
          }
        }}
        onConfirm={handleConfirmRetire}
      />
    </div>
  );
}
