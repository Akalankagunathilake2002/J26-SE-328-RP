"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, Eye, Pencil, Plus, RotateCcw, Trash2 } from "lucide-react";

import {
  deleteSsksRelationship,
  fetchSsksRelationshipsPage,
  fetchSsksSkillById,
  type KnowledgeSourceItem,
  type PaginatedListResult,
  type SkillItem,
  type SkillRelationshipItem,
} from "@/lib/ssksApi";
import {
  Button,
  ConfirmationModal,
  DataTable,
  FilterBar,
  PageHeader,
  Pagination,
  SelectFilter,
  StatusBadge,
  type DataTableColumn,
} from "@/components/admin/ui";
import { AsyncSkillCombobox } from "./AsyncSkillCombobox";
import { RelationshipDetailDrawer } from "./RelationshipDetailDrawer";
import { RelationshipFormModal } from "./RelationshipFormModal";
import {
  SKILL_RELATIONSHIP_TYPE_OPTIONS,
  VERIFICATION_STATUS_OPTIONS,
  buildSourcesMap,
  extractSsksErrorMessage,
  formatRelationshipTypeLabel,
} from "./knowledgeHelpers";
import { usePaginatedCatalogue } from "./usePaginatedCatalogue";

interface RelationshipFilters {
  source_skill_id: string;
  target_skill_id: string;
  relationship_type: string;
  verification_status: string;
}

const INITIAL_FILTERS: RelationshipFilters = {
  source_skill_id: "",
  target_skill_id: "",
  relationship_type: "",
  verification_status: "",
};

export interface RelationshipsManagementViewProps {
  initialPage?: PaginatedListResult<SkillRelationshipItem>;
  initialSkillNames?: Record<string, string>;
  initialSources?: KnowledgeSourceItem[];
  initialError?: string | null;
}

export function RelationshipsManagementView({
  initialPage,
  initialSkillNames = {},
  initialSources = [],
  initialError = null,
}: RelationshipsManagementViewProps) {
  const sourcesMap = useMemo(() => buildSourcesMap(initialSources), [initialSources]);
  const [skillNames, setSkillNames] = useState<Record<string, string>>(initialSkillNames);
  const skillNamesRef = useRef(skillNames);

  useEffect(() => {
    skillNamesRef.current = skillNames;
  }, [skillNames]);

  const [sourceFilterLabel, setSourceFilterLabel] = useState("");
  const [targetFilterLabel, setTargetFilterLabel] = useState("");
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [selectedRel, setSelectedRel] = useState<SkillRelationshipItem | null>(null);
  const [drawerEditMode, setDrawerEditMode] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<SkillRelationshipItem | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ type: "success" | "error"; message: string } | null>(null);

  const fetcher = useCallback(
    ({
      limit,
      offset,
      search,
      filters,
    }: {
      limit: number;
      offset: number;
      search?: string;
      filters: RelationshipFilters;
    }) =>
      fetchSsksRelationshipsPage({
        limit,
        offset,
        search,
        source_skill_id: filters.source_skill_id || undefined,
        target_skill_id: filters.target_skill_id || undefined,
        relationship_type: filters.relationship_type || undefined,
        verification_status: filters.verification_status || undefined,
      }),
    [],
  );

  const catalogue = usePaginatedCatalogue<SkillRelationshipItem, RelationshipFilters>({
    initialPage,
    initialError,
    initialFilters: INITIAL_FILTERS,
    fetcher,
    errorFallback: "Failed to load canonical relationships from SSKS.",
  });

  // Resolve preferred skill names only for skill IDs visible on the current page.
  useEffect(() => {
    const missingIds = Array.from(
      new Set(
        catalogue.items.flatMap((rel) => [rel.source_skill_id, rel.target_skill_id]),
      ),
    ).filter((id) => !skillNamesRef.current[id]);

    if (missingIds.length === 0) return;

    let active = true;
    const resolveMissing = async () => {
      const results = await Promise.allSettled(
        missingIds.slice(0, 30).map((id) => fetchSsksSkillById(id)),
      );
      if (!active) return;
      const additions: Record<string, string> = {};
      results.forEach((res, idx) => {
        if (res.status === "fulfilled") {
          additions[missingIds[idx]] = res.value.preferred_name;
        }
      });
      if (Object.keys(additions).length > 0) {
        setSkillNames((prev) => ({ ...prev, ...additions }));
      }
    };

    void resolveMissing();
    return () => {
      active = false;
    };
  }, [catalogue.items]);

  const hasActiveFilters = Boolean(
    catalogue.searchInput ||
      catalogue.filters.source_skill_id ||
      catalogue.filters.target_skill_id ||
      catalogue.filters.relationship_type ||
      catalogue.filters.verification_status,
  );

  const handleResetFilters = () => {
    setSourceFilterLabel("");
    setTargetFilterLabel("");
    catalogue.resetAllFilters();
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget || isDeleting) return;
    setIsDeleting(true);
    setDeleteError(null);
    try {
      await deleteSsksRelationship(deleteTarget.relationship_id);
      if (selectedRel?.relationship_id === deleteTarget.relationship_id) {
        setSelectedRel(null);
      }
      setBanner({
        type: "success",
        message: `Deleted skill relationship (${deleteTarget.source_skill_id} → ${deleteTarget.target_skill_id}).`,
      });
      setDeleteTarget(null);
      catalogue.refresh();
    } catch (err) {
      setDeleteError(extractSsksErrorMessage(err, "Failed to delete relationship."));
    } finally {
      setIsDeleting(false);
    }
  };

  const renderSkillCell = (skillId: string) => {
    const name = skillNames[skillId];
    return (
      <div className="min-w-[140px] max-w-[230px]">
        <p className="truncate font-semibold text-[#141413]">{name || skillId}</p>
        <p className="mt-0.5 font-mono text-[11px] text-[#6b6979]">{skillId}</p>
      </div>
    );
  };

  const columns: DataTableColumn<SkillRelationshipItem>[] = [
    {
      key: "source",
      header: "Source Skill",
      render: (rel) => renderSkillCell(rel.source_skill_id),
    },
    {
      key: "type",
      header: "Relationship",
      render: (rel) => (
        <div className="inline-flex items-center gap-1.5">
          <StatusBadge
            tone="violet"
            label={formatRelationshipTypeLabel(rel.relationship_type)}
          />
          <ArrowRight className="size-3.5 text-[#8a877f]" aria-hidden="true" />
        </div>
      ),
    },
    {
      key: "target",
      header: "Target Skill",
      render: (rel) => renderSkillCell(rel.target_skill_id),
    },
    {
      key: "verification_status",
      header: "Verification",
      render: (rel) => <StatusBadge status={rel.verification_status} dot />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (rel) => (
        <div
          className="inline-flex items-center justify-end gap-1.5"
          onClick={(e) => e.stopPropagation()}
        >
          <Button
            variant="ghost"
            size="sm"
            aria-label={`View relationship ${rel.source_skill_id} to ${rel.target_skill_id}`}
            onClick={() => {
              setDrawerEditMode(false);
              setSelectedRel(rel);
            }}
            leftIcon={<Eye className="size-3.5" aria-hidden="true" />}
          >
            Details
          </Button>
          <Button
            variant="secondary"
            size="sm"
            aria-label={`Edit relationship ${rel.relationship_id}`}
            onClick={() => {
              setDrawerEditMode(true);
              setSelectedRel(rel);
            }}
            leftIcon={<Pencil className="size-3.5" aria-hidden="true" />}
          >
            Edit
          </Button>
          <Button
            variant="dangerOutline"
            size="sm"
            aria-label={`Delete relationship ${rel.relationship_id}`}
            onClick={() => {
              setDeleteError(null);
              setDeleteTarget(rel);
            }}
            leftIcon={<Trash2 className="size-3.5" aria-hidden="true" />}
          >
            Delete
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Shared Knowledge"
        title={
          <>
            Skill <em className="text-[#5b3df5]">Relationships</em>
          </>
        }
        description="Govern canonical skill-to-skill ontology relationships with server-side pagination, filtering, and verified provenance."
        breadcrumbs={[
          { label: "Control Centre", href: "/admin" },
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Relationships" },
        ]}
        actions={
          <>
            <Button
              variant="secondary"
              size="md"
              disabled={catalogue.isLoading}
              onClick={catalogue.refresh}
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
              New Relationship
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
        rows={catalogue.items}
        getRowKey={(rel) => rel.relationship_id}
        selectedRowKey={selectedRel?.relationship_id ?? null}
        onRowClick={(rel) => {
          setDrawerEditMode(false);
          setSelectedRel(rel);
        }}
        isLoading={catalogue.isLoading}
        loadingMessage="Loading skill relationships…"
        loadingRows={catalogue.pageSize}
        error={catalogue.error}
        errorTitle="Unable to load skill relationships"
        onRetry={catalogue.refresh}
        emptyTitle={hasActiveFilters ? "No matching relationships found" : "No skill relationships found"}
        emptyDescription={
          hasActiveFilters
            ? "No canonical skill relationships match the active filters."
            : "Create a canonical skill relationship to populate the SSKS knowledge graph."
        }
        emptyAction={
          hasActiveFilters ? (
            <Button variant="secondary" size="sm" onClick={handleResetFilters}>
              Clear filters
            </Button>
          ) : (
            <Button
              variant="primary"
              size="sm"
              onClick={() => setIsCreateOpen(true)}
              leftIcon={<Plus className="size-3.5" aria-hidden="true" />}
            >
              New Relationship
            </Button>
          )
        }
        caption="Canonical skill relationships"
        toolbar={
          <div className="space-y-2.5 border-b border-[#efebe3] bg-[#faf8f5]/80 px-4 py-3.5 sm:px-5">
            <FilterBar
              searchValue={catalogue.searchInput}
              onSearchChange={catalogue.setSearchInput}
              searchPlaceholder="Search by skill ID (SK-…), type, or relationship ID…"
              searchAriaLabel="Search skill relationships"
              hasActiveFilters={hasActiveFilters}
              onReset={handleResetFilters}
              className="border-b-0 bg-transparent px-0 py-0 sm:px-0"
            >
              <SelectFilter
                ariaLabel="Filter by relationship type"
                value={catalogue.filters.relationship_type}
                onChange={(val) => catalogue.updateFilter("relationship_type", val)}
                options={[
                  { value: "", label: "All relationship types" },
                  ...SKILL_RELATIONSHIP_TYPE_OPTIONS,
                ]}
              />
              <SelectFilter
                ariaLabel="Filter by verification status"
                value={catalogue.filters.verification_status}
                onChange={(val) => catalogue.updateFilter("verification_status", val)}
                options={[
                  { value: "", label: "All verification states" },
                  ...VERIFICATION_STATUS_OPTIONS,
                ]}
              />
            </FilterBar>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <AsyncSkillCombobox
                value={catalogue.filters.source_skill_id}
                selectedLabel={sourceFilterLabel}
                onChange={(skill: SkillItem | null) => {
                  setSourceFilterLabel(skill?.preferred_name ?? "");
                  catalogue.updateFilter("source_skill_id", skill?.skill_id ?? "");
                }}
                placeholder="Filter by source skill…"
                ariaLabel="Filter by source skill"
              />
              <AsyncSkillCombobox
                value={catalogue.filters.target_skill_id}
                selectedLabel={targetFilterLabel}
                onChange={(skill: SkillItem | null) => {
                  setTargetFilterLabel(skill?.preferred_name ?? "");
                  catalogue.updateFilter("target_skill_id", skill?.skill_id ?? "");
                }}
                placeholder="Filter by target skill…"
                ariaLabel="Filter by target skill"
              />
            </div>
          </div>
        }
        footer={
          !catalogue.error && (
            <Pagination
              page={catalogue.page}
              pageSize={catalogue.pageSize}
              totalCount={catalogue.totalCount}
              itemCount={catalogue.items.length}
              hasNextPage={catalogue.hasNextPage}
              isLoading={catalogue.isLoading}
              itemLabel="relationships"
              onPageChange={catalogue.setPage}
              onPageSizeChange={catalogue.handlePageSizeChange}
            />
          )
        }
      />

      <RelationshipFormModal
        open={isCreateOpen}
        sources={initialSources}
        onClose={() => setIsCreateOpen(false)}
        onCreated={(created, resolvedNames) => {
          setSkillNames((prev) => ({ ...prev, ...resolvedNames }));
          setIsCreateOpen(false);
          setBanner({
            type: "success",
            message: `Created ${formatRelationshipTypeLabel(created.relationship_type)} relationship (${created.source_skill_id} → ${created.target_skill_id}).`,
          });
          catalogue.refresh();
        }}
      />

      <RelationshipDetailDrawer
        relationship={selectedRel}
        initialEditMode={drawerEditMode}
        skillNames={skillNames}
        sources={initialSources}
        sourcesMap={sourcesMap}
        onClose={() => setSelectedRel(null)}
        onUpdated={(updated) => {
          setSelectedRel(updated);
          catalogue.updateItemInPlace(
            (r) => r.relationship_id === updated.relationship_id,
            updated,
          );
          catalogue.refresh();
        }}
        onRequestDelete={(rel) => {
          setDeleteError(null);
          setDeleteTarget(rel);
        }}
      />

      <ConfirmationModal
        open={Boolean(deleteTarget)}
        variant="destructive"
        title="Delete canonical relationship?"
        description={
          deleteTarget ? (
            <div className="space-y-2">
              <p>
                This will permanently remove the{" "}
                <strong>{formatRelationshipTypeLabel(deleteTarget.relationship_type)}</strong> link
                between{" "}
                <span className="font-mono font-semibold text-[#1d1b24]">
                  {deleteTarget.source_skill_id}
                </span>{" "}
                and{" "}
                <span className="font-mono font-semibold text-[#1d1b24]">
                  {deleteTarget.target_skill_id}
                </span>
                .
              </p>
              <p>
                Future readiness assessments will no longer traverse this relationship.
              </p>
            </div>
          ) : (
            ""
          )
        }
        confirmLabel="Delete relationship"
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
    </div>
  );
}
