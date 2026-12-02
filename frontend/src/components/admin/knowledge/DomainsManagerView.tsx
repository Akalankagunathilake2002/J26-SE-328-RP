"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertCircle,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Edit3,
  Eye,
  Filter,
  Globe,
  Loader2,
  Plus,
  PowerOff,
  RotateCcw,
  Search,
} from "lucide-react";

import {
  fetchSsksDomains,
  fetchSsksRolesAll,
  fetchSsksSkillsAll,
  retireSsksDomain,
  type DomainItem,
} from "@/lib/ssksApi";
import {
  ENTITY_STATUS_OPTIONS,
  PAGE_SIZE_OPTIONS,
  buildQuerySuffix,
  formatKnowledgeError,
  getStatusBadgeClass,
  mapWithConcurrency,
  type KnowledgePageSize,
} from "./knowledgeHelpers";
import { KnowledgeWorkspaceNav } from "./KnowledgeWorkspaceNav";
import { DomainFormModal } from "./KnowledgeModals";
import { KnowledgeConfirmDialog } from "./KnowledgeConfirmDialog";

interface DomainCountEntry {
  skillCount: number | null;
  roleCount: number | null;
}

type DomainSortField = "domain_id" | "name" | "code";

export function DomainsManagerView({ initialDomains }: { initialDomains?: DomainItem[] }) {
  const router = useRouter();
  const urlParams = useSearchParams();

  const initialPage = Math.max(1, Number(urlParams.get("page") || "1") || 1);
  const rawLimit = Number(urlParams.get("limit") || "10");
  const initialPageSize: KnowledgePageSize = PAGE_SIZE_OPTIONS.includes(rawLimit as KnowledgePageSize)
    ? (rawLimit as KnowledgePageSize)
    : 10;

  const [domains, setDomains] = useState<DomainItem[]>(initialDomains ?? []);
  const [countMap, setCountMap] = useState<Record<string, DomainCountEntry>>({});
  const [searchInput, setSearchInput] = useState(urlParams.get("search") ?? "");
  const [debouncedSearch, setDebouncedSearch] = useState(urlParams.get("search") ?? "");
  const [statusFilter, setStatusFilter] = useState(urlParams.get("status") ?? "");
  const [pageSize, setPageSize] = useState<KnowledgePageSize>(initialPageSize);
  const [page, setPage] = useState(initialPage);
  const [sortField, setSortField] = useState<DomainSortField>("domain_id");
  const [sortAsc, setSortAsc] = useState(true);

  const [isLoading, setIsLoading] = useState(!initialDomains);
  const [errorInfo, setErrorInfo] = useState<{ title: string; message: string } | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [modalMode, setModalMode] = useState<"create" | "edit" | null>(null);
  const [editingDomain, setEditingDomain] = useState<DomainItem | null>(null);

  const [retireTarget, setRetireTarget] = useState<DomainItem | null>(null);
  const [isRetiring, setIsRetiring] = useState(false);
  const [retireError, setRetireError] = useState<string | null>(null);

  const fetchSeqRef = useRef(0);

  useEffect(() => {
    const timer = setTimeout(() => {
      const cleaned = searchInput.trim();
      setDebouncedSearch((prev) => {
        if (prev !== cleaned) setPage(1);
        return cleaned;
      });
    }, 250);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const currentFilterQuery = useMemo(
    () =>
      buildQuerySuffix({
        search: debouncedSearch || undefined,
        status: statusFilter || undefined,
        limit: pageSize !== 10 ? pageSize : undefined,
        page: page > 1 ? page : undefined,
      }),
    [debouncedSearch, statusFilter, pageSize, page],
  );

  useEffect(() => {
    router.replace(`/admin/knowledge/domains${currentFilterQuery}`, { scroll: false });
  }, [currentFilterQuery, router]);

  const loadDomains = useCallback(async () => {
    const reqId = ++fetchSeqRef.current;
    setIsLoading(true);
    setErrorInfo(null);
    try {
      const rows = await fetchSsksDomains();
      if (fetchSeqRef.current !== reqId) return;
      setDomains(rows);
      setIsLoading(false);

      // Compute associated skill/role counts via filtered queries since /ssks/domains lacks inline aggregate counts.
      const countResults = await mapWithConcurrency(rows, 3, async (d) => {
        const [skRes, rlRes] = await Promise.allSettled([
          fetchSsksSkillsAll({ domain_id: d.domain_id }),
          fetchSsksRolesAll({ domain_id: d.domain_id }),
        ]);
        return {
          domainId: d.domain_id,
          skillCount: skRes.status === "fulfilled" ? skRes.value.length : null,
          roleCount: rlRes.status === "fulfilled" ? rlRes.value.length : null,
        };
      });
      if (fetchSeqRef.current !== reqId) return;

      const nextCounts: Record<string, DomainCountEntry> = {};
      for (const r of countResults) {
        if (r.status === "fulfilled") {
          nextCounts[r.value.domainId] = {
            skillCount: r.value.skillCount,
            roleCount: r.value.roleCount,
          };
        }
      }
      setCountMap(nextCounts);
    } catch (err) {
      if (fetchSeqRef.current !== reqId) return;
      const formatted = formatKnowledgeError(err, "Failed to load canonical domains.");
      setDomains([]);
      setErrorInfo({ title: formatted.title, message: formatted.message });
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    // Defer async fetch start outside synchronous effect body to avoid cascading renders.
    const timer = setTimeout(() => {
      void loadDomains();
    }, 0);
    return () => clearTimeout(timer);
  }, [loadDomains]);

  const filteredAndSorted = useMemo(() => {
    const q = debouncedSearch.toLowerCase();
    const list = domains.filter((d) => {
      if (statusFilter && d.status !== statusFilter) return false;
      if (!q) return true;
      return (
        d.domain_id.toLowerCase().includes(q) ||
        d.name.toLowerCase().includes(q) ||
        d.code.toLowerCase().includes(q) ||
        (d.description && d.description.toLowerCase().includes(q))
      );
    });
    list.sort((a, b) => {
      const av = a[sortField].toLowerCase();
      const bv = b[sortField].toLowerCase();
      if (av < bv) return sortAsc ? -1 : 1;
      if (av > bv) return sortAsc ? 1 : -1;
      return 0;
    });
    return list;
  }, [domains, debouncedSearch, statusFilter, sortField, sortAsc]);

  const totalPages = Math.max(1, Math.ceil(filteredAndSorted.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const paginated = filteredAndSorted.slice((safePage - 1) * pageSize, safePage * pageSize);

  const toggleSort = (field: DomainSortField) => {
    if (sortField === field) {
      setSortAsc((prev) => !prev);
    } else {
      setSortField(field);
      setSortAsc(true);
    }
  };

  const handleConfirmRetire = async () => {
    if (!retireTarget) return;
    setIsRetiring(true);
    setRetireError(null);
    try {
      const retired = await retireSsksDomain(retireTarget.domain_id);
      setRetireTarget(null);
      setFeedback(`Retired domain "${retired.name}" (${retired.domain_id}).`);
      await loadDomains();
    } catch (err) {
      setRetireError(formatKnowledgeError(err, "Failed to retire domain.").message);
    } finally {
      setIsRetiring(false);
    }
  };

  const profileReturnParam = currentFilterQuery ? `?from=${encodeURIComponent(currentFilterQuery)}` : "";

  const retireCounts = retireTarget ? countMap[retireTarget.domain_id] : undefined;

  return (
    <div className="space-y-5">
      <KnowledgeWorkspaceNav
        breadcrumbs={[
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Domains" },
        ]}
      />

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d]">
        <div className="flex items-start gap-3">
          <div className="flex size-11 shrink-0 items-center justify-center rounded-xl border-2 border-ink bg-[#D0FFA4]">
            <Globe className="size-5.5 text-ink" />
          </div>
          <div>
            <h1 className="text-xl font-black text-ink">Canonical Industry Domains</h1>
            <p className="text-xs text-muted">
              Manage domain classifications and inspect linked skill and role coverage. (/ssks/domains returns all records without server pagination.)
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => {
            setEditingDomain(null);
            setModalMode("create");
          }}
          className="inline-flex items-center gap-1.5 rounded-xl border-2 border-ink bg-[#D0FFA4] px-4 py-2 text-xs font-black text-ink shadow-[3px_3px_0px_#0d0d0d] hover:bg-[#beff80] cursor-pointer"
        >
          <Plus className="size-4" />
          Create Domain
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

      {/* Search & Filters */}
      <div className="rounded-2xl border-2 border-ink bg-white p-4 shadow-[4px_4px_0px_#0d0d0d] space-y-3">
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
          <div className="relative sm:col-span-2">
            <Search className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by Domain ID, name, or code..."
              className="w-full rounded-lg border-2 border-ink bg-[#FAF8F5] py-2 pl-9 pr-3 text-xs font-medium text-ink focus:bg-white focus:outline-none"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border-2 border-ink bg-[#FAF8F5] px-2.5 py-2 text-xs font-bold text-ink"
          >
            <option value="">All Statuses</option>
            {ENTITY_STATUS_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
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
            {(searchInput || statusFilter) && (
              <button
                type="button"
                onClick={() => {
                  setSearchInput("");
                  setDebouncedSearch("");
                  setStatusFilter("");
                  setPage(1);
                }}
                className="rounded-lg border border-ink bg-[#FAF8F5] px-2.5 py-1 text-xs font-bold text-ink cursor-pointer"
              >
                Clear Filters
              </button>
            )}
            <button
              type="button"
              onClick={() => void loadDomains()}
              className="inline-flex items-center gap-1 rounded-lg border border-ink bg-white px-2.5 py-1 text-xs font-bold text-ink cursor-pointer"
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
            <span>Loading canonical domains...</span>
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
              onClick={() => void loadDomains()}
              className="mt-2 inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-3.5 py-1.5 text-xs font-black text-ink cursor-pointer"
            >
              <RotateCcw className="size-3.5" />
              Retry
            </button>
          </div>
        ) : paginated.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-sm font-black text-ink">No canonical domains matched your filter criteria.</p>
            <p className="text-xs text-muted">Try adjusting your search or status filter.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b-2 border-ink bg-[#FAF8F5] text-[10px] font-black uppercase tracking-wider text-muted">
                  <th className="px-3.5 py-3">
                    <button
                      type="button"
                      onClick={() => toggleSort("domain_id")}
                      className="inline-flex items-center gap-1 hover:text-ink cursor-pointer"
                    >
                      Domain ID <ArrowUpDown className="size-3" />
                    </button>
                  </th>
                  <th className="px-3.5 py-3">
                    <button
                      type="button"
                      onClick={() => toggleSort("name")}
                      className="inline-flex items-center gap-1 hover:text-ink cursor-pointer"
                    >
                      Name <ArrowUpDown className="size-3" />
                    </button>
                  </th>
                  <th className="px-3 py-3">
                    <button
                      type="button"
                      onClick={() => toggleSort("code")}
                      className="inline-flex items-center gap-1 hover:text-ink cursor-pointer"
                    >
                      Code <ArrowUpDown className="size-3" />
                    </button>
                  </th>
                  <th className="px-3 py-3">Description</th>
                  <th className="px-3 py-3">Skills</th>
                  <th className="px-3 py-3">Roles</th>
                  <th className="px-3 py-3">Status</th>
                  <th className="px-3.5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink/10">
                {paginated.map((dom) => {
                  const counts = countMap[dom.domain_id];
                  const profileHref = `/admin/knowledge/domains/${encodeURIComponent(dom.domain_id)}${profileReturnParam}`;
                  return (
                    <tr key={dom.domain_id} className="hover:bg-[#FAF8F5]">
                      <td className="px-3.5 py-3 font-mono font-bold text-ink whitespace-nowrap">
                        <Link href={profileHref} className="hover:underline">
                          {dom.domain_id}
                        </Link>
                      </td>
                      <td className="px-3.5 py-3 font-black text-ink">
                        <Link href={profileHref} className="hover:underline">
                          {dom.name}
                        </Link>
                      </td>
                      <td className="px-3 py-3 font-mono font-bold text-ink">{dom.code}</td>
                      <td className="px-3 py-3 text-muted max-w-[240px]">
                        <span className="line-clamp-2">{dom.description || "—"}</span>
                      </td>
                      <td className="px-3 py-3 font-mono font-bold text-ink">
                        {!counts ? "..." : counts.skillCount ?? "—"}
                      </td>
                      <td className="px-3 py-3 font-mono font-bold text-ink">
                        {!counts ? "..." : counts.roleCount ?? "—"}
                      </td>
                      <td className="px-3 py-3">
                        <span
                          className={`inline-block rounded border px-2 py-0.5 text-[10px] font-black ${getStatusBadgeClass(dom.status)}`}
                        >
                          {dom.status}
                        </span>
                      </td>
                      <td className="px-3.5 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <Link
                            href={profileHref}
                            className="inline-flex items-center gap-1 rounded border border-ink bg-white px-2 py-1 text-[11px] font-bold text-ink hover:bg-[#D0FFA4]/50"
                          >
                            <Eye className="size-3" />
                            Profile
                          </Link>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingDomain(dom);
                              setModalMode("edit");
                            }}
                            className="rounded border border-ink bg-white p-1 text-ink hover:bg-[#FFE66D]/50 cursor-pointer"
                            title="Edit domain"
                          >
                            <Edit3 className="size-3" />
                          </button>
                          {dom.status !== "RETIRED" && (
                            <button
                              type="button"
                              onClick={() => {
                                setRetireError(null);
                                setRetireTarget(dom);
                              }}
                              className="rounded border border-ink bg-white p-1 text-ink hover:bg-[#ffbaba] cursor-pointer"
                              title="Retire domain"
                            >
                              <PowerOff className="size-3" />
                            </button>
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

        <div className="flex flex-wrap items-center justify-between gap-2 border-t-2 border-ink bg-[#FAF8F5] px-4 py-3 text-xs">
          <span className="font-semibold text-muted">
            Showing {filteredAndSorted.length === 0 ? 0 : (safePage - 1) * pageSize + 1}–
            {Math.min(safePage * pageSize, filteredAndSorted.length)} of {filteredAndSorted.length} domains
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={safePage <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-2.5 py-1 font-bold text-ink disabled:opacity-40 cursor-pointer"
            >
              <ChevronLeft className="size-3.5" />
              Prev
            </button>
            <span className="font-bold text-ink">
              Page {safePage} of {totalPages}
            </span>
            <button
              type="button"
              disabled={safePage >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-2.5 py-1 font-bold text-ink disabled:opacity-40 cursor-pointer"
            >
              Next
              <ChevronRight className="size-3.5" />
            </button>
          </div>
        </div>
      </div>

      {modalMode && (
        <DomainFormModal
          mode={modalMode}
          initialDomain={editingDomain}
          onClose={() => setModalMode(null)}
          onSuccess={(saved) => {
            setModalMode(null);
            setFeedback(
              modalMode === "create"
                ? `Created domain "${saved.name}" (${saved.domain_id}).`
                : `Updated domain "${saved.name}" (${saved.domain_id}).`,
            );
            void loadDomains();
          }}
        />
      )}

      <KnowledgeConfirmDialog
        isOpen={retireTarget !== null}
        title="Retire Industry Domain"
        entitySummary={
          retireTarget ? `${retireTarget.domain_id} — ${retireTarget.name} (${retireTarget.code})` : ""
        }
        description="Retiring marks this domain RETIRED cleanly. SSKS uses soft retirement rather than deleting domains."
        warningNote={
          retireCounts
            ? `Currently linked to ${retireCounts.skillCount ?? "?"} canonical skill(s) and ${retireCounts.roleCount ?? "?"} canonical role(s). Existing associations remain intact.`
            : "Existing skill/role associations will remain preserved in the taxonomy."
        }
        confirmLabel="Confirm Retire"
        tone="warning"
        isProcessing={isRetiring}
        error={retireError}
        onCancel={() => setRetireTarget(null)}
        onConfirm={() => void handleConfirmRetire()}
      />
    </div>
  );
}
