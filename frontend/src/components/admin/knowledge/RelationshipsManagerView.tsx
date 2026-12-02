"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertCircle,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Edit3,
  Eye,
  Filter,
  GitBranch,
  Loader2,
  Plus,
  RotateCcw,
  Search,
  Trash2,
} from "lucide-react";

import {
  deleteSsksRelationship,
  fetchSsksRelationships,
  fetchSsksSkillById,
  fetchSsksSources,
  type KnowledgeSourceItem,
  type SkillRelationshipItem,
} from "@/lib/ssksApi";
import {
  PAGE_SIZE_OPTIONS,
  RELATIONSHIP_TYPE_OPTIONS,
  buildQuerySuffix,
  formatKnowledgeError,
  getRelationshipTypeBadgeClass,
  getVerificationBadgeClass,
  mapWithConcurrency,
  type KnowledgePageSize,
} from "./knowledgeHelpers";
import { KnowledgeWorkspaceNav } from "./KnowledgeWorkspaceNav";
import { RelationshipFormModal } from "./KnowledgeModals";
import { KnowledgeConfirmDialog } from "./KnowledgeConfirmDialog";

interface RelationshipsManagerViewProps {
  initialSources?: KnowledgeSourceItem[];
}

export function RelationshipsManagerView({
  initialSources = [],
}: RelationshipsManagerViewProps) {
  const router = useRouter();
  const urlParams = useSearchParams();

  const initialPage = Math.max(1, Number(urlParams.get("page") || "1") || 1);
  const rawLimit = Number(urlParams.get("limit") || "10");
  const initialPageSize: KnowledgePageSize = PAGE_SIZE_OPTIONS.includes(rawLimit as KnowledgePageSize)
    ? (rawLimit as KnowledgePageSize)
    : 10;

  const [sources, setSources] = useState<KnowledgeSourceItem[]>(initialSources);
  const [searchInput, setSearchInput] = useState(urlParams.get("search") ?? "");
  const [debouncedSearch, setDebouncedSearch] = useState(urlParams.get("search") ?? "");
  const [typeFilter, setTypeFilter] = useState(urlParams.get("relationship_type") ?? "");
  const [verificationFilter, setVerificationFilter] = useState(
    urlParams.get("verification_status") ?? "",
  );
  const [pageSize, setPageSize] = useState<KnowledgePageSize>(initialPageSize);
  const [page, setPage] = useState(initialPage);

  const [relationships, setRelationships] = useState<SkillRelationshipItem[]>([]);
  const [skillNameMap, setSkillNameMap] = useState<Record<string, string>>({});
  const [hasNextPage, setHasNextPage] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [errorInfo, setErrorInfo] = useState<{ title: string; message: string } | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [modalMode, setModalMode] = useState<"create" | "edit" | null>(null);
  const [editingRel, setEditingRel] = useState<SkillRelationshipItem | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<SkillRelationshipItem | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const fetchSeqRef = useRef(0);
  const skillCacheRef = useRef<Record<string, string>>({});

  useEffect(() => {
    if (initialSources.length === 0) {
      fetchSsksSources({ limit: 100 }).then(setSources).catch(() => {});
    }
  }, [initialSources.length]);

  useEffect(() => {
    const timer = setTimeout(() => {
      const cleaned = searchInput.trim();
      setDebouncedSearch((prev) => {
        if (prev !== cleaned) setPage(1);
        return cleaned;
      });
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const currentFilterQuery = useMemo(
    () =>
      buildQuerySuffix({
        search: debouncedSearch || undefined,
        relationship_type: typeFilter || undefined,
        verification_status: verificationFilter || undefined,
        limit: pageSize !== 10 ? pageSize : undefined,
        page: page > 1 ? page : undefined,
      }),
    [debouncedSearch, typeFilter, verificationFilter, pageSize, page],
  );

  useEffect(() => {
    router.replace(`/admin/knowledge/relationships${currentFilterQuery}`, { scroll: false });
  }, [currentFilterQuery, router]);

  const loadRelationships = useCallback(async () => {
    const reqId = ++fetchSeqRef.current;
    setIsLoading(true);
    setErrorInfo(null);
    try {
      const rows = await fetchSsksRelationships({
        limit: pageSize + 1,
        offset: (page - 1) * pageSize,
        relationship_type: typeFilter || undefined,
        verification_status: verificationFilter || undefined,
        search: debouncedSearch || undefined,
      });
      if (fetchSeqRef.current !== reqId) return;

      const hasMore = rows.length > pageSize;
      const visible = hasMore ? rows.slice(0, pageSize) : rows;
      setRelationships(visible);
      setHasNextPage(hasMore);
      setIsLoading(false);

      // Resolve preferred names only for skills visible on the current page.
      const missingSkillIds = Array.from(
        new Set(visible.flatMap((r) => [r.source_skill_id, r.target_skill_id])),
      ).filter((id) => !skillCacheRef.current[id]);

      if (missingSkillIds.length > 0) {
        const fetched = await mapWithConcurrency(missingSkillIds, 6, (id) => fetchSsksSkillById(id));
        if (fetchSeqRef.current !== reqId) return;
        const nextCache = { ...skillCacheRef.current };
        for (const r of fetched) {
          if (r.status === "fulfilled") {
            nextCache[r.value.skill_id] = r.value.preferred_name;
          }
        }
        skillCacheRef.current = nextCache;
      }
      setSkillNameMap({ ...skillCacheRef.current });
    } catch (err) {
      if (fetchSeqRef.current !== reqId) return;
      const formatted = formatKnowledgeError(err, "Failed to load canonical skill relationships.");
      setRelationships([]);
      setHasNextPage(false);
      setErrorInfo({ title: formatted.title, message: formatted.message });
      setIsLoading(false);
    }
  }, [pageSize, page, typeFilter, verificationFilter, debouncedSearch]);

  useEffect(() => {
    // Defer async fetch start outside synchronous effect body to avoid cascading renders.
    const timer = setTimeout(() => {
      void loadRelationships();
    }, 0);
    return () => clearTimeout(timer);
  }, [loadRelationships]);

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setIsDeleting(true);
    setDeleteError(null);
    try {
      await deleteSsksRelationship(deleteTarget.relationship_id);
      setDeleteTarget(null);
      setFeedback("Deleted canonical skill relationship.");
      await loadRelationships();
    } catch (err) {
      setDeleteError(formatKnowledgeError(err, "Failed to delete relationship.").message);
    } finally {
      setIsDeleting(false);
    }
  };

  const handleResetFilters = () => {
    setSearchInput("");
    setDebouncedSearch("");
    setTypeFilter("");
    setVerificationFilter("");
    setPage(1);
  };

  const detailReturnParam = currentFilterQuery ? `?from=${encodeURIComponent(currentFilterQuery)}` : "";

  return (
    <div className="space-y-5">
      <KnowledgeWorkspaceNav
        breadcrumbs={[
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Relationships" },
        ]}
      />

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d]">
        <div className="flex items-start gap-3">
          <div className="flex size-11 shrink-0 items-center justify-center rounded-xl border-2 border-ink bg-[#FFB4D6]">
            <GitBranch className="size-5.5 text-ink" />
          </div>
          <div>
            <h1 className="text-xl font-black text-ink">Canonical Skill Relationships</h1>
            <p className="text-xs text-muted">
              Manage directed edges in the canonical skill graph without altering candidate relationship workflows.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => {
            setEditingRel(null);
            setModalMode("create");
          }}
          className="inline-flex items-center gap-1.5 rounded-xl border-2 border-ink bg-[#D0FFA4] px-4 py-2 text-xs font-black text-ink shadow-[3px_3px_0px_#0d0d0d] hover:bg-[#beff80] cursor-pointer"
        >
          <Plus className="size-4" />
          Create Relationship
        </button>
      </div>

      {feedback && (
        <div className="flex items-center justify-between rounded-xl border-2 border-ink bg-[#d0ffa4] px-4 py-2.5 text-xs font-black text-ink">
          <span>{feedback}</span>
          <button type="button" onClick={() => setFeedback(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      {/* Search & Filter Bar */}
      <div className="rounded-2xl border-2 border-ink bg-white p-4 shadow-[4px_4px_0px_#0d0d0d] space-y-3">
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
          <div className="relative lg:col-span-2">
            <Search className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by Relationship UUID, Skill ID (e.g. SK-000899), or type..."
              className="w-full rounded-lg border-2 border-ink bg-[#FAF8F5] py-2 pl-9 pr-3 text-xs font-medium text-ink focus:bg-white focus:outline-none"
            />
          </div>

          <select
            value={typeFilter}
            onChange={(e) => {
              setTypeFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border-2 border-ink bg-[#FAF8F5] px-2.5 py-2 text-xs font-bold text-ink"
          >
            <option value="">All Relationship Types</option>
            {RELATIONSHIP_TYPE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>

          <select
            value={verificationFilter}
            onChange={(e) => {
              setVerificationFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border-2 border-ink bg-[#FAF8F5] px-2.5 py-2 text-xs font-bold text-ink"
          >
            <option value="">All Verification States</option>
            <option value="VERIFIED">VERIFIED</option>
            <option value="UNVERIFIED">UNVERIFIED</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
          <div className="flex items-center gap-2 text-muted">
            <Filter className="size-3.5" />
            <span>Page size:</span>
            <select
              value={pageSize}
              onChange={(e) => {
                setPageSize(Number(e.target.value) as KnowledgePageSize);
                setPage(1);
              }}
              className="rounded border border-ink bg-[#FAF8F5] px-2 py-1 text-xs font-black text-ink"
            >
              {PAGE_SIZE_OPTIONS.map((n) => (
                <option key={n} value={n}>
                  {n} rows
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-2">
            {(searchInput || typeFilter || verificationFilter) && (
              <button
                type="button"
                onClick={handleResetFilters}
                className="rounded-lg border border-ink bg-[#FAF8F5] px-2.5 py-1 text-xs font-bold text-ink hover:bg-white cursor-pointer"
              >
                Clear Filters
              </button>
            )}
            <button
              type="button"
              onClick={() => void loadRelationships()}
              className="inline-flex items-center gap-1 rounded-lg border border-ink bg-white px-2.5 py-1 text-xs font-bold text-ink hover:bg-[#FAF8F5] cursor-pointer"
            >
              <RotateCcw className="size-3" />
              Refresh
            </button>
          </div>
        </div>
      </div>

      {/* Table */}
      <div className="overflow-hidden rounded-2xl border-2 border-ink bg-white shadow-[4px_4px_0px_#0d0d0d]">
        {isLoading ? (
          <div className="flex items-center justify-center gap-2 p-10 text-xs font-bold text-muted">
            <Loader2 className="size-4 animate-spin text-ink" />
            <span>Loading canonical skill relationships...</span>
          </div>
        ) : errorInfo ? (
          <div className="p-8 text-center space-y-2 bg-[#ffbaba]/30">
            <div className="inline-flex items-center gap-1.5 text-sm font-black text-ink">
              <AlertCircle className="size-4 text-red-700" />
              <span>{errorInfo.title}</span>
            </div>
            <p className="text-xs font-medium text-ink/90">{errorInfo.message}</p>
            <button
              type="button"
              onClick={() => void loadRelationships()}
              className="mt-2 inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-3.5 py-1.5 text-xs font-black text-ink cursor-pointer"
            >
              <RotateCcw className="size-3.5" />
              Retry
            </button>
          </div>
        ) : relationships.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-sm font-black text-ink">No relationships matched the active filters.</p>
            <p className="text-xs text-muted">
              Try adjusting your search or clearing relationship filters.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b-2 border-ink bg-[#FAF8F5] text-[10px] font-black uppercase tracking-wider text-muted">
                  <th className="px-3.5 py-3">Relationship ID</th>
                  <th className="px-3.5 py-3">Source Skill</th>
                  <th className="px-3 py-3">Type</th>
                  <th className="px-3.5 py-3">Target Skill</th>
                  <th className="px-3 py-3">Status</th>
                  <th className="px-3.5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink/10">
                {relationships.map((rel) => {
                  const detailHref = `/admin/knowledge/relationships/${encodeURIComponent(rel.relationship_id)}${detailReturnParam}`;
                  const srcName = skillNameMap[rel.source_skill_id];
                  const tgtName = skillNameMap[rel.target_skill_id];
                  return (
                    <tr key={rel.relationship_id} className="hover:bg-[#FAF8F5]">
                      <td className="px-3.5 py-3 font-mono text-[11px] font-bold text-ink whitespace-nowrap">
                        <Link href={detailHref} className="hover:underline" title={rel.relationship_id}>
                          {rel.relationship_id.slice(0, 8)}…
                        </Link>
                      </td>
                      <td className="px-3.5 py-3">
                        <Link
                          href={`/admin/knowledge/skills/${encodeURIComponent(rel.source_skill_id)}`}
                          className="font-black text-ink hover:underline block"
                        >
                          {srcName || rel.source_skill_id}
                        </Link>
                        <span className="font-mono text-[10px] text-muted">
                          {rel.source_skill_id}
                        </span>
                      </td>
                      <td className="px-3 py-3 whitespace-nowrap">
                        <span
                          className={`inline-flex items-center gap-1 rounded border border-ink px-2 py-0.5 text-[10px] font-black ${getRelationshipTypeBadgeClass(rel.relationship_type)}`}
                        >
                          <ArrowRight className="size-3" />
                          {rel.relationship_type}
                        </span>
                      </td>
                      <td className="px-3.5 py-3">
                        <Link
                          href={`/admin/knowledge/skills/${encodeURIComponent(rel.target_skill_id)}`}
                          className="font-black text-ink hover:underline block"
                        >
                          {tgtName || rel.target_skill_id}
                        </Link>
                        <span className="font-mono text-[10px] text-muted">
                          {rel.target_skill_id}
                        </span>
                      </td>
                      <td className="px-3 py-3">
                        <span
                          className={`inline-block rounded border px-2 py-0.5 text-[10px] font-black ${getVerificationBadgeClass(rel.verification_status)}`}
                        >
                          {rel.verification_status}
                        </span>
                      </td>
                      <td className="px-3.5 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <Link
                            href={detailHref}
                            className="inline-flex items-center gap-1 rounded border border-ink bg-white px-2 py-1 text-[11px] font-bold text-ink hover:bg-[#FFB4D6]/40"
                          >
                            <Eye className="size-3" />
                            Details
                          </Link>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingRel(rel);
                              setModalMode("edit");
                            }}
                            className="rounded border border-ink bg-white p-1 text-ink hover:bg-[#FFE66D]/50 cursor-pointer"
                            title="Edit relationship"
                          >
                            <Edit3 className="size-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setDeleteError(null);
                              setDeleteTarget(rel);
                            }}
                            className="rounded border border-ink bg-white p-1 text-ink hover:bg-[#ffbaba] cursor-pointer"
                            title="Delete relationship"
                          >
                            <Trash2 className="size-3" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t-2 border-ink bg-[#FAF8F5] px-4 py-3 text-xs">
          <span className="font-semibold text-muted">
            Page {page} · Showing{" "}
            {relationships.length === 0
              ? "0"
              : `${(page - 1) * pageSize + 1}–${(page - 1) * pageSize + relationships.length}`}{" "}
            (total count not returned by SSKS endpoint)
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1 || isLoading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-2.5 py-1 font-bold text-ink disabled:opacity-40 cursor-pointer"
            >
              <ChevronLeft className="size-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={!hasNextPage || isLoading}
              onClick={() => setPage((p) => p + 1)}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-2.5 py-1 font-bold text-ink disabled:opacity-40 cursor-pointer"
            >
              Next
              <ChevronRight className="size-3.5" />
            </button>
          </div>
        </div>
      </div>

      {modalMode && (
        <RelationshipFormModal
          mode={modalMode}
          initialRelationship={editingRel}
          sources={sources}
          onClose={() => setModalMode(null)}
          onSuccess={(saved) => {
            setModalMode(null);
            setFeedback(
              modalMode === "create"
                ? `Created ${saved.relationship_type} relationship (${saved.source_skill_id} -> ${saved.target_skill_id}).`
                : `Updated relationship (${saved.relationship_id.slice(0, 8)}).`,
            );
            void loadRelationships();
          }}
        />
      )}

      <KnowledgeConfirmDialog
        isOpen={deleteTarget !== null}
        title="Delete Skill Relationship"
        entitySummary={
          deleteTarget
            ? `${skillNameMap[deleteTarget.source_skill_id] || deleteTarget.source_skill_id} (${deleteTarget.source_skill_id}) -> [${deleteTarget.relationship_type}] -> ${skillNameMap[deleteTarget.target_skill_id] || deleteTarget.target_skill_id} (${deleteTarget.target_skill_id})`
            : ""
        }
        description="Deleting permanently removes this canonical edge from the SSKS skill relationship graph."
        warningNote="If you want to keep the edge record for audit history without using it in verified graph exports, edit its verification status to UNVERIFIED instead."
        confirmLabel="Delete Relationship"
        tone="danger"
        isProcessing={isDeleting}
        error={deleteError}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void handleConfirmDelete()}
      />
    </div>
  );
}
